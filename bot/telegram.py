"""Private Telegram conversations share the same RAG and tool execution as /api/chat."""
import asyncio
import logging
import os
import secrets
from contextlib import asynccontextmanager, suppress
from io import BytesIO

from aiogram import Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
    Message, ReplyKeyboardMarkup, ReplyKeyboardRemove,
)
from aiogram.utils.chat_action import ChatActionSender
from aiohttp import ClientSession
from openai import OpenAIError
from pydantic import TypeAdapter

from .assistant import Consultant, ModelError
from .tools import Lead

MAX_VOICE_BYTES = 10 * 1024 * 1024
MAX_VOICE_SECONDS = 60
DRAFT_TTL = 600
CALC = "💰 Рассчитать авто"
CROSSOVER = "🚙 Подобрать кроссовер"
WARRANTY = "🛡 Гарантии и договор"
APPLY = "📝 Оставить заявку"
MENU = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text=CALC), KeyboardButton(text=CROSSOVER)],
    [KeyboardButton(text=WARRANTY), KeyboardButton(text=APPLY)],
], resize_keyboard=True)
CONTACT = ReplyKeyboardMarkup(keyboard=[
    [KeyboardButton(text="📱 Поделиться контактом", request_contact=True)],
    [KeyboardButton(text="/cancel")],
], resize_keyboard=True, one_time_keyboard=True)

HELP = """Я AI-консультант APEX AUTO. Помогу разобраться в привозе авто из Японии и Кореи во Владивосток и рассчитать бюджет.
Попробуйте «Сколько выйдет Honda Fit 2021?», спросите про аукционы и подбор или отправьте голосовое (OGG до 60 секунд и 10 МБ).
Цены и условия демонстрационные. Сообщения и аудио обрабатывает внешний ИИ.
Используйте тестовые данные. Не отправляйте личные данные в обычных сообщениях.
/lead — оформить заявку
/cancel — отменить заявку
/start — новый диалог"""
HELP_TEXT_ONLY = """Я AI-консультант APEX AUTO. Помогу разобраться в привозе авто из Японии и Кореи во Владивосток и рассчитать бюджет.
Попробуйте «Сколько выйдет Honda Fit 2021?» или задайте любой вопрос про аукционы, пошлины, санкции и подбор модели текстом.
Цены и условия демонстрационные. Сообщения обрабатывает внешний ИИ.
Используйте тестовые данные. Не отправляйте личные данные в обычных сообщениях.
/lead — оформить заявку
/cancel — отменить заявку
/start — новый диалог"""
_UNSET = object()
NO_DRAFT = "Нет активной заявки. Начните с /lead."
NAME = TypeAdapter(Lead.model_fields["name"].rebuild_annotation())
REQUEST = TypeAdapter(Lead.model_fields["car_request"].rebuild_annotation())


class LeadDraft(StatesGroup):
    name = State()
    phone = State()
    car_request = State()
    budget = State()
    confirmation = State()
    expired = State()


class DraftStorage(MemoryStorage):
    """Remove personal data even when a visitor abandons the form."""

    def __init__(self):
        super().__init__()
        self.timers = {}

    async def set_data(self, key, data):
        await super().set_data(key, data)
        if timer := self.timers.pop(key, None):
            timer.cancel()
        if data:
            self.timers[key] = asyncio.get_running_loop().call_later(DRAFT_TTL, self.expire, key)

    def expire(self, key):
        if timer := self.timers.pop(key, None):
            timer.cancel()
        self.storage[key].data.clear()
        # The next reply may still contain personal details. Do not send it to the LLM.
        self.storage[key].state = LeadDraft.expired.state

    async def close(self):
        for timer in self.timers.values():
            timer.cancel()
        self.timers.clear()
        self.storage.clear()


class TelegramSession(AiohttpSession):
    """Use the host's trusted certificates and standard HTTPS_PROXY/NO_PROXY."""

    async def create_session(self) -> ClientSession:
        if self._session is None or self._session.closed:
            self._session = ClientSession(trust_env=True)
        return self._session


class VoiceBuffer(BytesIO):
    """Also enforce the limit for downloads with missing or inaccurate metadata."""

    def write(self, data):
        if self.tell() + len(data) > MAX_VOICE_BYTES:
            raise OverflowError
        return super().write(data)


@asynccontextmanager
async def typing(message: Message):
    with suppress(TelegramAPIError, TimeoutError):
        await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING, request_timeout=3)
    async with ChatActionSender.typing(
        chat_id=message.chat.id, bot=message.bot, initial_sleep=4, interval=4
    ):
        yield


async def preview(message: Message, state: FSMContext, lead: Lead):
    # Bind each button to the specific draft shown, even if a newer one replaces it.
    token = secrets.token_urlsafe(12)
    await state.set_data({"lead": lead.model_dump(), "token": token})
    await state.set_state(LeadDraft.confirmation)
    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"lead:confirm:{token}"),
        InlineKeyboardButton(text="❌ Отменить", callback_data=f"lead:cancel:{token}"),
    ]])
    budget = format(lead.budget, ",").replace(",", " ")
    await message.answer(
        f"Проверьте заявку\n{lead.name} · {lead.phone}\n{lead.car_request} · {budget} ₽\n\n"
        "Подтверждая заявку кнопкой или командой /confirm, вы разрешаете передать эти данные "
        "провайдеру ИИ, сохранить в базе и отправить менеджеру (если подключён). "
        "Подтверждение доступно 10 минут. Отмена — /cancel.",
        reply_markup=keyboard, disable_web_page_preview=True,
    )


def parse_budget(text: str) -> int:
    amount = "".join(text.removesuffix("₽").split())
    if not amount.isdecimal():
        raise ValueError
    return int(amount)


def dispatcher(assistant: Consultant, stt_client=_UNSET) -> Dispatcher:
    router = Router()
    router.message.filter(F.chat.type == "private")
    voice_client = assistant.client if stt_client is _UNSET else stt_client
    stt_model = os.getenv("OPENAI_STT_MODEL") or "whisper-large-v3-turbo"
    audio_slots = asyncio.Semaphore(4)  # Bound memory when several users speak at once.

    async def reply(message: Message, text: str, lead: Lead | None = None):
        if len(text) > 1600:
            await message.answer("Сократите запрос до 1 600 символов.")
            return
        try:
            async with typing(message), asyncio.timeout(75):
                result = await assistant.chat(f"tg:{message.chat.id}", text, lead)
        except (OpenAIError, ModelError, TimeoutError) as exc:
            logging.warning(
                "Telegram AI failure: %s (status=%s)",
                type(exc).__name__, getattr(exc, "status_code", None),
            )
            await message.answer("Не удалось получить подтверждение от ИИ. Попробуйте ещё раз.", reply_markup=MENU)
            return
        except Exception as exc:
            logging.error("Telegram chat failure: %s", type(exc).__name__)
            await message.answer("Не удалось завершить запрос. Попробуйте позже.", reply_markup=MENU)
            return
        answer = result["answer"]
        if result["sources"]:
            answer += "\n\nБаза знаний: " + ", ".join(d["title"] for d in result["sources"])
        for start in range(0, len(answer), 3500):
            await message.answer(answer[start:start + 3500], reply_markup=MENU)

    @router.message(CommandStart())
    async def start(message: Message, state: FSMContext):
        await state.clear()
        assistant.sessions.items.pop(f"tg:{message.chat.id}", None)
        await message.answer(HELP if voice_client is not None else HELP_TEXT_ONLY, reply_markup=MENU)

    @router.message(Command("lead"))
    @router.message(F.text == APPLY)
    async def draft(message: Message, state: FSMContext, command: CommandObject | None = None):
        await state.clear()
        if command and command.args:
            try:
                name, number, request, amount = command.args.split("|")
                lead = Lead(name=name, phone=number, car_request=request, budget=parse_budget(amount.strip()))
            except ValueError:
                await message.answer("Проверьте заявку или начните пошагово командой /lead.")
                return
            await preview(message, state, lead)
            return
        await state.set_state(LeadDraft.name)
        await message.answer(
            "1/4 · Как вас зовут?\nИспользуйте тестовые данные. Для отмены отправьте /cancel.",
            reply_markup=ReplyKeyboardRemove(),
        )

    @router.message(Command("cancel"))
    async def cancel(message: Message, state: FSMContext):
        await state.clear()
        await message.answer("Черновик удалён.", reply_markup=MENU)

    @router.message(Command("confirm"))
    async def confirm(message: Message, state: FSMContext):
        if await state.get_state() != LeadDraft.confirmation:
            await message.answer(NO_DRAFT)
            return
        lead = Lead.model_validate(await state.get_value("lead"))
        await state.clear()
        await reply(message, "Оставить заявку", lead)

    @router.callback_query(F.message.chat.type == "private", F.data.startswith("lead:"))
    async def decide(query: CallbackQuery, state: FSMContext):
        token = await state.get_value("token")
        message = query.message
        if not (
            isinstance(message, Message) and token
            and query.data in (f"lead:confirm:{token}", f"lead:cancel:{token}")
        ):
            await query.answer("Эта заявка уже недоступна.", show_alert=True)
            return
        await query.answer()
        with suppress(TelegramAPIError):
            await message.edit_reply_markup(reply_markup=None)
        if query.data == f"lead:cancel:{token}":
            await cancel(message, state)
        else:
            await confirm(message, state)

    @router.message(LeadDraft.expired)
    async def expired(message: Message, state: FSMContext):
        await state.clear()
        await message.answer("Время заполнения истекло. Начните снова с /lead.", reply_markup=MENU)

    @router.message(LeadDraft.name)
    async def name_step(message: Message, state: FSMContext):
        try:
            name = NAME.validate_python((message.text or "").strip())
        except ValueError:
            await message.answer("Введите имя от 2 до 60 символов без цифр.")
            return
        await state.update_data(name=name)
        await state.set_state(LeadDraft.phone)
        await message.answer(
            "2/4 · Введите российский телефон вручную или поделитесь своим контактом.",
            reply_markup=CONTACT,
        )

    @router.message(LeadDraft.phone)
    async def phone_step(message: Message, state: FSMContext):
        if message.contact and message.contact.user_id != message.from_user.id:
            await message.answer("Отправьте свой контакт или введите номер вручную.")
            return
        number = message.contact.phone_number if message.contact else (message.text or "")
        try:
            phone = Lead.normalize_phone(number.strip())
        except ValueError:
            await message.answer("Проверьте номер. Пример для демо — +7 000 000-00-00.")
            return
        await state.update_data(phone=phone)
        await state.set_state(LeadDraft.car_request)
        await message.answer(
            "3/4 · Какой автомобиль ищете? Укажите модель, год и пожелания.",
            reply_markup=ReplyKeyboardRemove(),
        )

    @router.message(LeadDraft.car_request)
    async def request_step(message: Message, state: FSMContext):
        try:
            request = REQUEST.validate_python((message.text or "").strip())
        except ValueError:
            await message.answer("Опишите пожелания одной строкой от 2 до 300 символов.")
            return
        await state.update_data(car_request=request)
        await state.set_state(LeadDraft.budget)
        await message.answer("4/4 · Какой бюджет в рублях? Например, 1 500 000.")

    @router.message(LeadDraft.budget)
    async def budget_step(message: Message, state: FSMContext):
        try:
            budget = parse_budget((message.text or "").strip())
            lead = Lead(**await state.get_data(), budget=budget)
        except ValueError:
            await message.answer("Введите целое число рублей от 1 до 1 000 000 000.")
            return
        await preview(message, state, lead)

    @router.message(LeadDraft.confirmation)
    async def wait_for_decision(message: Message):
        await message.answer("Подтвердите заявку кнопкой выше или отправьте /cancel.")

    @router.message(F.voice)
    async def voice(message: Message):
        if voice_client is None:
            await message.answer(
                "Распознавание голосовых сейчас отключено. Напишите вопрос текстом — отвечу сразу.",
                reply_markup=MENU,
            )
            return
        clip = message.voice
        limit = "Отправьте голосовое сообщение в OGG до 60 секунд и 10 МБ."
        mime = (clip.mime_type or "audio/ogg").split(";")[0].lower()
        if (clip.duration > MAX_VOICE_SECONDS or (clip.file_size or 0) > MAX_VOICE_BYTES
                or mime not in {"audio/ogg", "audio/opus", "application/ogg"}):
            await message.answer(limit)
            return
        try:
            async with typing(message), asyncio.timeout(45), audio_slots:
                with VoiceBuffer() as buf:
                    await message.bot.download(clip, destination=buf)
                    audio = buf.getvalue()
                if not audio:
                    raise ValueError("Empty file")
                transcript = await voice_client.audio.transcriptions.create(
                    model=stt_model, file=("voice.ogg", audio, "audio/ogg"), language="ru"
                )
                del audio
                text = (transcript.text or "").strip()
        except OverflowError:
            await message.answer(limit)
            return
        except Exception as exc:
            logging.warning("Voice transcription failed: %s", type(exc).__name__)
            await message.answer("Не удалось распознать голос. Задайте вопрос текстом.")
            return
        if not text or len(text) > 1600:
            await message.answer("Не удалось выделить короткий вопрос. Запишите его заново или пришлите текст.")
            return
        await message.answer("🎤 Распознано: " + text, disable_web_page_preview=True)
        await reply(message, text)

    @router.message(F.text)
    async def chat(message: Message):
        if message.text == CALC:
            await message.answer(
                "Укажите страну, цену в JPY или KRW, год и объём двигателя в см³. "
                "Можно начать с примера «Сколько выйдет Honda Fit 2021?»."
            )
            return
        prompts = {CROSSOVER: "Подобрать кроссовер до 2 млн", WARRANTY: "Какие гарантии и договор?"}
        await reply(message, prompts.get(message.text, message.text))

    dp = Dispatcher(storage=DraftStorage(), events_isolation=SimpleEventIsolation())
    dp.include_router(router)
    return dp
