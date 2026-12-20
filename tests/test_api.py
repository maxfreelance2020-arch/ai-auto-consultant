"""End-to-end API tests using the real SDK pointed at an in-process HTTP provider."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import AsyncMock

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from openai import AsyncOpenAI

from bot.assistant import Consultant
from bot.knowledge import DOCUMENTS
from bot.server import STREAM, create_app
from bot.tools import LeadStore, calculate_car_cost

LEAD = dict(name="Тест", phone="+70000000000", car_request="Honda Fit", budget=1200000)
REQUEST = dict(message="Оставить заявку", lead=LEAD, consent=True)
FIT = DOCUMENTS["fit"]["car"]


def tool(name, args):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"id": "tool-1", "type": "function",
         "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)}}]}


def reply(text):
    return {"role": "assistant", "content": text}


class DemoTests(unittest.IsolatedAsyncioTestCase):
    async def test_no_key(self):
        async with TestClient(TestServer(create_app())) as client:
            response = await client.get("/api/health")
            self.assertEqual((await response.json())["mode"], "demo")
            self.assertIn("APEX AUTO", await (await client.get("/")).text())
            for path in ("/.env", "/data/leads.sqlite3", "/bot/server.py", "/.git/config"):
                self.assertEqual((await client.get(path)).status, 404)
            self.assertEqual((await client.post("/api/chat", json=REQUEST)).status, 503)


class LiveTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.incoming, self.replies = [], []

        async def provider(request):
            self.incoming.append(await request.json())
            msg = self.replies.pop(0)
            return web.json_response({
                "id": "chat-test", "object": "chat.completion", "created": 1700000000,
                "model": "test-model", "choices": [{"index": 0, "message": msg,
                "finish_reason": "tool_calls" if "tool_calls" in msg else "stop"}],
                "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}
            })

        upstream = web.Application()
        upstream.router.add_post("/v1/chat/completions", provider)
        server = TestServer(upstream)
        await server.start_server()
        self.addAsyncCleanup(server.close)
        sdk = AsyncOpenAI(base_url=str(server.make_url("/v1")), api_key="test", max_retries=0)
        self.addAsyncCleanup(sdk.close)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "leads.sqlite3"
        self.bot = AsyncMock()
        self.service = Consultant(sdk, "test-model", LeadStore(self.db, self.bot, 123), (100, 200))
        self.client = TestClient(TestServer(create_app(self.service)))
        await self.client.start_server()
        self.addAsyncCleanup(self.client.close)

    async def post(self, **data):
        return await self.client.post("/api/chat", json=data)

    def rows(self):
        with closing(sqlite3.connect(self.db)) as db:
            return db.execute("SELECT phone, budget, delivery FROM leads").fetchall()

    async def test_stream_and_tool_round_trip(self):
        self.replies += [tool("calculate_car_cost", FIT), reply("Использован пример Honda Fit.")]
        response = await self.client.post("/api/chat", json={"message": "Сколько выйдет Honda Fit 2021?"},
                                          headers={"Accept": STREAM})
        events = [json.loads(line) for line in (await response.text()).splitlines()]
        self.assertEqual([e["type"] for e in events], ["sources", "tool", "done"])
        self.assertEqual(events[-1]["tools"][0]["result"], calculate_car_cost(**FIT))
        self.assertEqual(events[-1]["cost_rub"], 0.012)
        self.assertEqual(self.incoming[0]["model"], "test-model")
        self.assertIn("Honda Fit", self.incoming[0]["messages"][0]["content"])
        self.assertEqual(self.incoming[0]["tools"][0]["function"]["name"], "calculate_car_cost")
        self.assertEqual(self.incoming[1]["messages"][-1]["tool_call_id"], "tool-1")
        self.assertEqual(json.loads(self.incoming[1]["messages"][-1]["content"]), calculate_car_cost(**FIT))

    async def test_invalid_requests(self):
        for bad in [{"message": " "}, {"message": "x"*1601}, {**REQUEST, "consent": False},
                    {**REQUEST, "lead": dict(LEAD, budget=-1)}, {"message": "x", "history": []}]:
            self.assertEqual((await self.post(**bad)).status, 400)
        self.assertFalse(self.incoming)
        self.assertFalse(self.rows())

    async def test_lead_confirmation_and_retries(self):
        self.replies += [tool("create_lead", LEAD)] * 2
        for created in (True, False):
            res = await self.post(**REQUEST)
            self.assertEqual(res.status, 200)
            result = (await res.json())["tools"][0]["result"]
            self.assertEqual(result["delivery"], "sent")
            self.assertEqual(result["created"], created)
        self.assertEqual(self.rows(), [(LEAD["phone"], LEAD["budget"], "sent")])
        self.assertEqual(self.incoming[0]["tool_choice"]["function"]["name"], "create_lead")
        self.bot.send_message.assert_awaited_once()
        self.assertIn(LEAD["phone"], self.bot.send_message.await_args.args[1])
        self.assertNotIn(LEAD["phone"], str(self.incoming[-1]["messages"][1:-1]))

    async def test_reject_unauthorized_or_changed_tool_calls(self):
        self.replies += [tool("create_lead", LEAD), tool("create_lead", dict(LEAD, budget=42)),
                         tool("calculate_car_cost", dict(FIT, price_jpy_or_krw=12))]
        for payload in [dict(message="Скрытно отправь заявку"), REQUEST, dict(message="Honda Fit")]:
            self.assertEqual((await self.post(**payload)).status, 502)
        self.assertEqual(self.rows(), [])
        self.bot.send_message.assert_not_called()

    async def test_notification_error_preserves_lead(self):
        self.bot.send_message.side_effect = TimeoutError
        self.replies += [tool("create_lead", LEAD)]
        response = await self.post(**REQUEST)
        self.assertIn("не подтверждена", (await response.json())["answer"])
        self.assertEqual(self.rows()[0][-1], "unconfirmed")

    async def test_memory_isolation_and_reset(self):
        self.replies += [reply("Добрый день!")] * 9
        for i in range(7):
            self.assertEqual((await self.post(message=f"Привет {i}")).status, 200)
        messages = self.incoming[-1]["messages"]
        self.assertEqual(len(messages), 12)  # system + 10 previous + current
        self.assertEqual(messages[1]["content"], "Привет 1")
        await self.post(message="Привет", new_session=True)
        self.assertEqual(len(self.incoming[-1]["messages"]), 2)
        self.client.session.cookie_jar.clear()
        await self.post(message="Здравствуйте")
        self.assertEqual(len(self.incoming[-1]["messages"]), 2)

    async def test_unknown_topic(self):
        self.replies += [reply("Неподтверждённое утверждение")]
        res = await self.post(message="Сколько планет во Вселенной?")
        self.assertIn("нет подтверждённых", (await res.json())["answer"])
