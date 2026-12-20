import unittest
from unittest.mock import AsyncMock

from aiogram import Bot
from aiogram.types import Update

from bot.assistant import Sessions
from bot.telegram import dispatcher


class TelegramTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.bot = Bot(token="100:test")
        self.addAsyncCleanup(self.bot.session.close)
        self.bot.session = AsyncMock()
        self.assistant = AsyncMock()
        self.assistant.sessions = Sessions()
        self.assistant.chat.return_value = {"answer": "Заявка принята.", "sources": []}
        self.dp = dispatcher(self.assistant)

    async def feed(self, text, chat_id=101):
        update = Update.model_validate({
            "update_id": 1,
            "message": {"message_id": 1, "date": 1700000000, "text": text,
                        "chat": {"id": chat_id, "type": "private"},
                        "from": {"id": chat_id, "is_bot": False, "first_name": "Test"}}
        })
        await self.dp.feed_update(self.bot, update)
        return self.bot.session.await_args.args[1].text

    async def test_confirmation_is_personal_and_single_use(self):
        self.assertIn("APEX AUTO", await self.feed("/start"))
        self.assertIn("/confirm", await self.feed("/lead Иван | 80000000000 | Honda Fit | 1 200 000"))
        self.assertIn("Нет активной", await self.feed("/confirm", 202))
        self.assistant.chat.assert_not_called()
        self.assertIn("Заявка принята", await self.feed("/confirm"))
        key, _, lead = self.assistant.chat.await_args.args
        self.assertEqual(key, "tg:101")
        self.assertEqual(lead.phone, "+70000000000")
        self.assertEqual(lead.budget, 1200000)
        self.assertIn("Нет активной", await self.feed("/confirm"))
        self.assistant.chat.assert_awaited_once()

    async def test_cancel_and_chat(self):
        await self.feed("/lead Иван | 80000000000 | Fit | 1200000")
        await self.feed("/cancel")
        self.assertIn("Нет активной", await self.feed("/confirm"))
        self.assistant.chat.return_value = {"answer": "До семи недель.", "sources": [{"title":"Сроки"}]}
        self.assertIn("База знаний: Сроки", await self.feed("Как долго ждать?"))
        self.assistant.chat.assert_awaited_once_with("tg:101", "Как долго ждать?", None)
