"""DeepSeek compatibility, hybrid car-import consultation, and split STT tests."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from aiogram import Bot
from aiogram.types import Update
from aiohttp import web
from aiohttp.test_utils import TestServer
from openai import AsyncOpenAI
from pydantic import ValidationError

from bot.assistant import Consultant, Sessions
from bot.knowledge import DOCUMENTS, retrieve
from bot.server import resolve_stt_client
from bot.telegram import dispatcher
from bot.tools import Car, LeadStore, calculate_car_cost


FIT = DOCUMENTS["fit"]["car"]


def completion(message, finish_reason="stop"):
    return {
        "id": "chat-ds",
        "object": "chat.completion",
        "created": 1700000000,
        "model": "deepseek-chat",
        "choices": [{"index": 0, "message": message, "finish_reason": finish_reason}],
        "usage": {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
    }


class DeepSeekPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.incoming, self.handlers = [], []

        async def provider(request):
            body = await request.json()
            self.incoming.append(body)
            item = self.handlers.pop(0)
            if callable(item):
                return item(body)
            return web.json_response(item)

        upstream = web.Application()
        upstream.router.add_post("/v1/chat/completions", provider)
        self.server = TestServer(upstream)
        await self.server.start_server()
        self.addAsyncCleanup(self.server.close)
        self.sdk = AsyncOpenAI(base_url=str(self.server.make_url("/v1")), api_key="test", max_retries=0)
        self.addAsyncCleanup(self.sdk.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.leads = LeadStore(Path(tmp.name) / "leads.sqlite3")

    async def test_hybrid_allows_general_car_import_answers_and_blocks_offtopic(self):
        self.handlers += [
            completion({"role": "assistant", "content": "Для зимы во Владивостоке часто берут Toyota Prius или Subaru XV, ориентир от 1,4 млн ₽."}),
            completion({"role": "assistant", "content": "Из минусов — низкий клиренс у Prius на заснеженных дворах."}),
            completion({"role": "assistant", "content": "Миллиарды планет."}),
        ]
        service = Consultant(self.sdk, "deepseek-chat", self.leads, (25, 40), mode="hybrid")
        first = await service.chat("u1", "Какой гибрид лучше привезти для зимы во Владивостоке?")
        self.assertIn("Toyota Prius", first["answer"])
        self.assertIn("1,4 млн", first["answer"])
        second = await service.chat("u1", "Какие у него минусы?")
        self.assertIn("клиренс", second["answer"])
        offtopic = await service.chat("u2", "Сколько планет во Вселенной?")
        self.assertIn("нет подтверждённых", offtopic["answer"])

    async def test_strict_mode_keeps_kb_only_gating(self):
        self.handlers += [
            completion({"role": "assistant", "content": "Suzuki Jimny — рамный внедорожник от 1,5 млн ₽."}),
            completion({"role": "assistant", "content": "Toyota Prius стоит примерно 1,4 млн ₽."}),
        ]
        service = Consultant(self.sdk, "deepseek-chat", self.leads, mode="strict")
        unmatched = await service.chat("u1", "Расскажи про Suzuki Jimny")
        self.assertIn("нет подтверждённых", unmatched["answer"])
        suppressed = await service.chat("u2", "Расскажи про Toyota Prius")
        self.assertNotIn("1,4 млн", suppressed["answer"])
        self.assertIn("Toyota", suppressed["answer"])

    async def test_forced_tool_choice_falls_back_to_auto_on_400(self):
        def reject_forced(body):
            if body.get("tool_choice") != "auto":
                return web.json_response({"error": {"message": "tool_choice object unsupported"}}, status=400)
            return web.json_response(completion({
                "role": "assistant", "content": None,
                "tool_calls": [{
                    "id": "call-ds-1", "type": "function",
                    "function": {"name": "calculate_car_cost", "arguments": json.dumps(FIT)},
                }],
            }, finish_reason="tool_calls"))

        total = calculate_car_cost(**FIT)["total"]
        self.handlers += [
            reject_forced,
            reject_forced,
            completion({"role": "assistant", "content": f"Итого {total} ₽. Утильсбор и СБКТС не включены."}),
        ]
        service = Consultant(self.sdk, "deepseek-chat", self.leads)
        res = await service.chat("u1", "Сколько выйдет Honda Fit 2021?")
        self.assertEqual(len(self.incoming), 3)
        self.assertIsInstance(self.incoming[0]["tool_choice"], dict)
        self.assertEqual(self.incoming[1]["tool_choice"], "auto")
        self.assertEqual(res["tools"][0]["result"]["total"], total)

    async def test_reasoner_uses_auto_tool_choice_and_preserves_reasoning_content(self):
        total = calculate_car_cost(**FIT)["total"]
        self.handlers += [
            completion({
                "role": "assistant",
                "content": "",
                "reasoning_content": "Нужно вызвать calculate_car_cost для Honda Fit 2021.",
                "tool_calls": [{
                    "id": "call-r1", "type": "function",
                    "function": {
                        "name": "calculate_car_cost",
                        "arguments": json.dumps({
                            "price_jpy_or_krw": "860 000",
                            "engine_cc": 1317.0,
                            "year": "2021",
                            "country": "Япония",
                        }, ensure_ascii=False),
                    },
                }],
            }, finish_reason="tool_calls"),
            completion({"role": "assistant", "content": f"Итог: {total} ₽. Без утильсбора и хранения."}),
        ]
        service = Consultant(self.sdk, "deepseek-reasoner", self.leads)
        res = await service.chat("u1", "Сколько выйдет Honda Fit 2021?")
        self.assertEqual(self.incoming[0]["tool_choice"], "auto")
        assistant_turn = self.incoming[1]["messages"][-2]
        self.assertEqual(assistant_turn["reasoning_content"], "Нужно вызвать calculate_car_cost для Honda Fit 2021.")
        self.assertEqual(res["tools"][0]["result"]["total"], total)


class DeepSeekHelpersAndKBTests(unittest.IsolatedAsyncioTestCase):
    def test_car_soft_number_coercion(self):
        car = Car(price_jpy_or_krw="1 100 000", engine_cc=1500.0, year="2021", country="Япония")
        self.assertEqual(car.model_dump(), {"price_jpy_or_krw": 1100000, "engine_cc": 1500, "year": 2021, "country": "Japan"})
        for bad in [
            dict(price_jpy_or_krw=True, engine_cc=1500, year=2021, country="Japan"),
            dict(price_jpy_or_krw=1000000, engine_cc=1500.5, year=2021, country="Japan"),
            dict(price_jpy_or_krw="abc", engine_cc=1500, year=2021, country="Japan"),
        ]:
            with self.assertRaises(ValidationError):
                Car(**bad)

    async def test_resolve_stt_client_for_deepseek_and_groq(self):
        llm = AsyncOpenAI(api_key="ds-key", base_url="https://api.deepseek.com/v1", max_retries=0)
        self.addAsyncCleanup(llm.close)
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(resolve_stt_client(llm, "ds-key", "https://api.deepseek.com/v1", 40))
            self.assertIsNone(resolve_stt_client(llm, "or-key", "https://openrouter.ai/api/v1", 40))
            self.assertIs(resolve_stt_client(llm, "gq-key", "https://api.groq.com/openai/v1", 40), llm)
        with patch.dict(os.environ, {"STT_API_KEY": "groq-key", "STT_BASE_URL": "https://api.groq.com/openai/v1"}, clear=True):
            separate = resolve_stt_client(llm, "ds-key", "https://api.deepseek.com/v1", 40)
            self.assertIsNotNone(separate)
            self.assertIsNot(separate, llm)
            await separate.close()
        with patch.dict(os.environ, {"STT_ENABLED": "false"}, clear=True):
            self.assertIsNone(resolve_stt_client(llm, "gq-key", "https://api.groq.com/openai/v1", 40))

    async def test_telegram_without_stt_handles_voice_cleanly(self):
        bot = Bot(token="100:test")
        self.addAsyncCleanup(bot.session.close)
        bot.session = AsyncMock()
        assistant = AsyncMock()
        assistant.sessions = Sessions()
        dp = dispatcher(assistant, stt_client=None)
        self.addAsyncCleanup(dp.fsm.close)

        async def feed(payload):
            await dp.feed_update(bot, Update.model_validate({"update_id": 1, "message": {
                "message_id": 1, "date": 1700000000, "chat": {"id": 101, "type": "private"},
                "from": {"id": 101, "is_bot": False, "first_name": "Test"}, **payload,
            }}))
            return bot.session.await_args.args[1].text

        start_text = await feed({"text": "/start"})
        self.assertIn("APEX AUTO", start_text)
        self.assertNotIn("OGG", start_text)
        with patch.object(bot, "download") as download:
            voice_reply = await feed({"voice": {"file_id": "f1", "file_unique_id": "u1", "duration": 3, "mime_type": "audio/ogg"}})
        download.assert_not_called()
        self.assertIn("текстом", voice_reply)

    def test_expanded_kb_topics_without_warranty_regression(self):
        self.assertEqual([d["id"] for d in retrieve("Какие гарантии и договор?")], ["warranty", "contract"])
        self.assertIn("auctions", {d["id"] for d in retrieve("Что значит оценка R в аукционнике USS?")})
        self.assertIn("sanctions", {d["id"] for d in retrieve("Какие сейчас санкции на авто из Японии 1.9 л?")})
        self.assertIn("util", {d["id"] for d in retrieve("Сколько стоит льготный утильсбор и СБКТС?")})
