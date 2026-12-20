"""Feed Telegram updates through the actual dispatcher without network credentials."""
import asyncio
import os
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.enums import ChatAction
from aiogram.methods import AnswerCallbackQuery, SendChatAction, SendMessage
from aiogram.types import Update

from bot.assistant import Sessions
from bot.telegram import MAX_VOICE_BYTES, dispatcher

CLIP = {"file_id": "test", "file_unique_id": "u1", "duration": 3, "mime_type": "audio/ogg"}


class TelegramV2Tests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = Bot(token="100:test")
        self.addAsyncCleanup(self.bot.session.close)
        self.bot.session = AsyncMock()
        self.assistant = AsyncMock()
        self.assistant.sessions = Sessions()
        self.assistant.chat.return_value = {"answer": "Готово", "sources": []}
        self.stt = self.assistant.client.audio.transcriptions.create
        self.stt.return_value = SimpleNamespace(text=" Сколько выйдет Honda Fit? ")
        self.dp = dispatcher(self.assistant)
        self.addAsyncCleanup(self.dp.fsm.close)

    async def feed(self, text=None, *, user=101, callback=None, **fields):
        author = {"id": user, "is_bot": False, "first_name": "Test"}
        message = {"message_id": 1, "date": 1700000000, "chat": {"id": user, "type": "private"},
                   "from": author, "text": text, **fields}
        if callback:
            update = {"callback_query": {"id": "cb", "from": author, "chat_instance": "private",
                                         "message": message, "data": callback}}
        else:
            update = {"message": message}
        await self.dp.feed_update(self.bot, Update.model_validate({"update_id": 1, **update}))
        return self.bot.session.await_args.args[1]

    def sent(self, method):
        return [call.args[1] for call in self.bot.session.await_args_list if isinstance(call.args[1], method)]

    async def test_keyboard_and_manual_lead(self):
        start = await self.feed("/start")
        menu = [button.text for row in start.reply_markup.keyboard for button in row]
        self.assertEqual(menu, ["💰 Рассчитать авто", "🚙 Подобрать кроссовер",
                                "🛡 Гарантии и договор", "📝 Оставить заявку"])
        self.assertIn("1/4", (await self.feed(menu[-1])).text)
        self.assertIn("имя", (await self.feed("123")).text)
        phone = await self.feed("Тест")
        self.assertTrue(phone.reply_markup.keyboard[0][0].request_contact)
        self.assertIn("номер", (await self.feed("123")).text)
        self.assertIn("3/4", (await self.feed("8 (000) 000-00-00")).text)
        self.assertIn("4/4", (await self.feed("Honda Fit")).text)
        self.assertIn("целое", (await self.feed("0")).text)
        summary = await self.feed("1 500 000 ₽")
        confirm, cancel = summary.reply_markup.inline_keyboard[0]
        self.assertEqual([confirm.text, cancel.text], ["✅ Подтвердить", "❌ Отменить"])
        self.assistant.chat.assert_not_called()
        result = await self.feed(callback=confirm.callback_data)
        self.assertEqual(result.text, "Готово")
        key, _, lead = self.assistant.chat.await_args.args
        self.assertEqual(key, "tg:101")
        self.assertEqual(lead.model_dump(), {"name": "Тест", "phone": "+70000000000",
                                             "car_request": "Honda Fit", "budget": 1500000})
        self.assertEqual(self.sent(SendChatAction)[0].action, ChatAction.TYPING)
        self.assertIsInstance(await self.feed(callback=confirm.callback_data), AnswerCallbackQuery)
        self.assistant.chat.assert_awaited_once()

    async def test_contact_and_inline_cancellation(self):
        await self.feed("/lead")
        await self.feed("Тест")
        contact = {"phone_number": "70000000000", "first_name": "Test"}
        self.assertIn("свой контакт", (await self.feed(contact=dict(contact, user_id=202))).text)
        self.assertIn("3/4", (await self.feed(contact=dict(contact, user_id=101))).text)
        await self.feed("Kia")
        summary = await self.feed("1000000")
        self.assertIn("+70000000000", summary.text)
        cb = summary.reply_markup.inline_keyboard[0][1].callback_data
        self.assertIn("удалён", (await self.feed(callback=cb)).text)
        self.assertIn("Нет активной", (await self.feed("/confirm")).text)
        self.assistant.chat.assert_not_called()

    async def test_stale_buttons_and_duplicate_confirmation(self):
        first = await self.feed("/lead Иван | 70000000000 | Mazda | 1200000")
        second = await self.feed("/lead Иван | 70000000000 | Toyota | 1500000")
        stale = first.reply_markup.inline_keyboard[0][0].callback_data
        button = second.reply_markup.inline_keyboard[0][0].callback_data
        self.assertTrue((await self.feed(callback=stale)).show_alert)
        self.assertTrue((await self.feed(callback=button, user=202)).show_alert)
        self.assistant.chat.assert_not_called()
        await asyncio.gather(self.feed(callback=button), self.feed(callback=button))
        self.assistant.chat.assert_awaited_once()
        self.assertEqual(self.assistant.chat.await_args.args[2].car_request, "Toyota")

    async def test_timeout_and_voice_in_form_do_not_leak_data(self):
        await self.feed("/lead")
        await self.feed("Тест")
        await self.feed(voice=CLIP)
        self.stt.assert_not_called()
        context = self.dp.fsm.get_context(bot=self.bot, chat_id=101, user_id=101)
        self.dp.storage.expire(context.key)
        self.assertEqual(await context.get_data(), {})
        self.assertIn("истекло", (await self.feed("70000000000")).text)
        self.assistant.chat.assert_not_called()

    async def test_voice_and_typing(self):
        for model in ["", "whisper-1"]:
            with self.subTest(model=model), patch.dict(os.environ, {"OPENAI_STT_MODEL": model}):
                self.dp = dispatcher(self.assistant)
                self.addAsyncCleanup(self.dp.fsm.close)
                with patch.object(self.bot, "download", side_effect=self.download) as download:
                    await self.feed(voice=CLIP)
                download.assert_awaited_once()
                self.stt.assert_awaited_with(model=model or "whisper-large-v3-turbo",
                                             file=("voice.ogg", b"OggS", "audio/ogg"), language="ru")
                self.assertEqual(self.sent(SendMessage)[-2].text, "🎤 Распознано: Сколько выйдет Honda Fit?")
                self.assistant.chat.assert_awaited_with("tg:101", "Сколько выйдет Honda Fit?", None)
                self.assertEqual(self.sent(SendChatAction)[-1].action, ChatAction.TYPING)

    @staticmethod
    async def download(clip, *, destination):
        destination.write(b"OggS")

    async def test_audio_limits_and_stt_failure(self):
        with patch.object(self.bot, "download", side_effect=self.download) as download:
            for attrs in [{"file_size": MAX_VOICE_BYTES + 1}, {"duration": 61}, {"mime_type": "video/mp4"}]:
                self.assertIn("OGG", (await self.feed(voice=dict(CLIP, **attrs))).text)
            download.assert_not_called()
            with patch("bot.telegram.MAX_VOICE_BYTES", 3):
                self.assertIn("OGG", (await self.feed(voice=CLIP)).text)
            self.stt.assert_not_called()
            self.stt.side_effect = TimeoutError
            self.assertIn("текстом", (await self.feed(voice=CLIP)).text)
            self.assistant.chat.assert_not_called()
