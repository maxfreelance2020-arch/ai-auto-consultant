"""Private Telegram conversations share the same RAG and tool execution as /api/chat."""
import asyncio
import logging
from time import monotonic

from aiogram import Dispatcher, F, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.filters import Command, CommandStart
from aiogram.types import Message
from aiohttp import ClientSession
from openai import OpenAIError

from .assistant import Consultant, ModelError
from .tools import Lead

HELP = """Я AI-консультант APEX AUTO. Помогу оценить ввоз авто во Владивосток.
Попробуйте «Сколько выйдет Honda Fit 2021?» или «Какие гарантии и договор?».
Цены и условия демонстрационные. Сообщения обрабатывает внешний ИИ.
Не отправляйте личные данные в обычных сообщениях.
/lead — оформить заявку
/cancel — отменить заявку
/start — новый диалог"""

LEAD_HELP = """Пришлите команду в формате
/lead Имя | Телефон | Что ищете | Бюджет в рублях
Используйте тестовые данные. Подтверждение потребуется отдельно."""


class TelegramSession(AiohttpSession):
    """Use the host's trusted certificates and standard HTTPS_PROXY/NO_PROXY."""

    async def create_session(self) -> ClientSession:
        if self._session is None or self._session.closed:
            self._session = ClientSession(trust_env=True)
        return self._session


def dispatcher(assistant: Consultant) -> Dispatcher:
    router = Router()
    router.message.filter(F.chat.type == "private")
    drafts = {}

    async def reply(message: Message, lead: Lead | None = None):
        try:
            async with asyncio.timeout(65):
                result = await assistant.chat(f"tg:{message.chat.id}", message.text, lead)
        except (OpenAIError, ModelError, TimeoutError):
            await message.answer("Не удалось получить подтверждение от ИИ. Попробуйте ещё раз.")
            return
        except Exception as exc:
            logging.error("Telegram chat failure: %s", type(exc).__name__)
            await message.answer("Не удалось завершить запрос. Попробуйте позже.")
            return
        answer = result["answer"]
        if result["sources"]:
            answer += "\n\nБаза знаний: " + ", ".join(d["title"] for d in result["sources"])
        for start in range(0, len(answer), 3500):
            await message.answer(answer[start:start + 3500])

    @router.message(CommandStart())
    async def start(message: Message):
        drafts.pop(message.chat.id, None)
        assistant.sessions.items.pop(f"tg:{message.chat.id}", None)
        await message.answer(HELP)

    @router.message(Command("lead"))
    async def draft(message: Message):
        now = monotonic()
        for key in [k for k, (_, expiry) in drafts.items() if expiry < now]:
            del drafts[key]
        drafts.pop(message.chat.id, None)
        try:
            name, number, request, amount = message.text.split(maxsplit=1)[1].split("|")
            lead = Lead(name=name, phone=number, car_request=request, budget=int(amount.replace(" ", "")))
        except (IndexError, ValueError):
            await message.answer(LEAD_HELP)
            return
        drafts[message.chat.id] = (lead, now + 600)
        await message.answer(
            f"{lead.name} · {lead.phone}\n{lead.car_request} · {lead.budget} ₽\n"
            "Команда /confirm в течение 10 минут подтверждает передачу этих данных "
            "провайдеру ИИ, сохранение в базе и отправку менеджеру (если подключён). "
            "Отмена — /cancel."
        )

    @router.message(Command("confirm"))
    async def confirm(message: Message):
        pending = drafts.pop(message.chat.id, None)
        if not pending or pending[1] < monotonic():
            await message.answer("Нет активной заявки. Начните с /lead.")
            return
        await reply(message, pending[0])

    @router.message(Command("cancel"))
    async def cancel(message: Message):
        drafts.pop(message.chat.id, None)
        await message.answer("Черновик удалён.")

    @router.message(F.text)
    async def chat(message: Message):
        if len(message.text) > 1600:
            await message.answer("Сократите запрос до 1 600 символов.")
        else:
            await reply(message)

    dp = Dispatcher()
    dp.include_router(router)
    return dp
