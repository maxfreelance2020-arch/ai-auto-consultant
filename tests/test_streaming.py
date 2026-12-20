"""Exercise the real SDK's SSE decoder and the server's NDJSON contract offline."""
import asyncio
import json
import unittest
from unittest.mock import Mock

import httpx
from aiohttp.test_utils import TestClient, TestServer
from openai import AsyncOpenAI

from bot.assistant import Consultant
from bot.knowledge import DOCUMENTS
from bot.server import STREAM, create_app
from bot.tools import LeadStore, calculate_car_cost


class ProviderStream(httpx.AsyncByteStream):
    def __init__(self, chunks):
        self.chunks = chunks

    async def __aiter__(self):
        for chunk in self.chunks:
            if isinstance(chunk, asyncio.Event):
                await asyncio.wait_for(chunk.wait(), 5)
                continue
            payload = {"id": "test", "model": "test", "object": "chat.completion.chunk",
                       "created": 1700000000, **chunk}
            yield ("data: " + json.dumps(payload, ensure_ascii=False) + "\n\n").encode()
        yield b"data: [DONE]\n\n"


def chunk(finish=None, **delta):
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


USAGE = {"choices": [], "usage": {"prompt_tokens": 40, "completion_tokens": 10, "total_tokens": 50}}


class StreamingTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests, self.streams = [], []

        async def handler(request):
            self.requests.append(json.loads(request.content))
            return httpx.Response(200, headers={"Content-Type": "text/event-stream; charset=utf-8"},
                                  stream=ProviderStream(self.streams.pop(0)))

        client = AsyncOpenAI(api_key="test", max_retries=0,
                             http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        self.addAsyncCleanup(client.close)
        self.assistant = Consultant(client, "test", Mock(spec=LeadStore), prices=(100, 200))
        self.web = TestClient(TestServer(create_app(self.assistant)))
        await self.web.start_server()
        self.addAsyncCleanup(self.web.close)

    async def post(self, question):
        return await self.web.post("/api/chat", json={"message": question}, headers={"Accept": STREAM})

    def history(self):
        return list(next(iter(self.assistant.sessions.items.values())).messages)

    async def test_first_delta_arrives_before_provider_finishes(self):
        release = asyncio.Event()
        self.streams.append([chunk(role="assistant", content="Добрый "), release,
                             chunk(content="день!"), chunk("stop"), USAGE])
        response = await self.post("Привет")
        try:
            self.assertEqual(json.loads(await response.content.readline())["type"], "sources")
            first = await asyncio.wait_for(response.content.readline(), 3)
            self.assertEqual(json.loads(first), {"type": "delta", "text": "Добрый "})
            self.assertFalse(self.history())
        finally:
            release.set()
        second, done = [json.loads(line) async for line in response.content]
        self.assertEqual(second, {"type": "delta", "text": "день!"})
        self.assertEqual(done["type"], "done")
        self.assertEqual(done["answer"], "Добрый день!")
        self.assertEqual(done["cost_rub"], 0.006)
        self.assertEqual(done["usage"], {"input": 40, "output": 10})
        self.assertTrue(self.requests[0]["stream"])
        self.assertTrue(self.requests[0]["stream_options"]["include_usage"])

    async def test_fragmented_tool_call_and_checked_final_answer(self):
        car = DOCUMENTS["fit"]["car"]
        args = json.dumps(car)
        self.streams += [[
            chunk(role="assistant", tool_calls=[{
                "id": "call_1", "index": 0, "type": "function",
                "function": {"name": "calculate_car_cost", "arguments": args[:12]},
            }]),
            chunk(tool_calls=[{"index": 0, "function": {"arguments": args[12:]}}]),
            chunk("tool_calls"), USAGE,
        ], [chunk(role="assistant", content="Стоимость "), chunk(content="1 ₽"), chunk("stop"), USAGE]]
        response = await self.post("Honda Fit 2021")
        events = [json.loads(line) async for line in response.content]
        self.assertEqual([e["type"] for e in events], ["sources", "tool", "delta", "delta", "done"])
        self.assertEqual(events[1]["tool"]["arguments"], car)
        self.assertEqual(events[-1]["cost_rub"], 0.012)
        self.assertEqual(len(self.requests), 2)
        followup = self.requests[1]["messages"]
        self.assertEqual(followup[-1]["tool_call_id"], "call_1")
        self.assertNotIn("index", followup[-2]["tool_calls"][0])
        total = calculate_car_cost(**car)["total"]
        final = events[-1]["answer"]
        self.assertIn(str(total), final.replace(" ", ""))
        self.assertNotIn("Стоимость 1 ₽", final)
        self.assertEqual(self.history()[-1]["content"], final)

    async def test_truncated_draft_does_not_enter_history(self):
        self.streams.append([chunk(role="assistant", content="Оборванный текст")])
        response = await self.post("Привет")
        events = [json.loads(line) async for line in response.content]
        self.assertEqual([e["type"] for e in events], ["sources", "delta", "error"])
        self.assertFalse(self.history())
