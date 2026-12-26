"""aiohttp application. Only public, explicitly named web assets are served."""
import asyncio
import json
import logging
import os
import re
import secrets
from collections import OrderedDict, deque
from contextlib import suppress
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit

from aiogram import Bot
from aiohttp import web
from dotenv import load_dotenv
from openai import AsyncOpenAI, OpenAIError
from pydantic import Field, ValidationError

from .assistant import Consultant, ModelError
from .knowledge import ROOT
from .telegram import TelegramSession, dispatcher
from .tools import Arguments, Lead, LeadStore

WEB = ROOT / "web"
STREAM = "application/x-ndjson"
COOKIE = "apex_session"
FRAME_ANCESTORS = web.AppKey("frame_ancestors", str)


def frame_ancestors(value: str) -> str:
    """Accept an explicit list of origins, without wildcards or CSP directives."""
    origins = []
    for token in value.replace(",", " ").split():
        if token in {"self", "'self'", "none", "'none'"}:
            origins.append("'" + token.strip("'") + "'")
            continue
        if not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?/?", token):
            raise ValueError("ALLOWED_FRAME_ANCESTORS expects 'self', 'none' or explicit HTTP(S) origins")
        if urlsplit(token).port == 0:  # parsing also rejects ports above 65535
            raise ValueError("Invalid origin port")
        origins.append(token.rstrip("/"))
    if "'none'" in origins and len(origins) > 1:
        raise ValueError("Use 'none' alone in ALLOWED_FRAME_ANCESTORS")
    return " ".join(origins) or "'self'"


class ChatRequest(Arguments):
    message: str = Field(min_length=1, max_length=1600)
    lead: Lead | None = None
    consent: bool = False
    new_session: bool = False


@web.middleware
async def headers(request, handler):
    res = await handler(request)
    if not res.prepared:
        res.headers.update({
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": (
                "default-src 'self'; object-src 'none'; base-uri 'none'; "
                f"frame-ancestors {request.app[FRAME_ANCESTORS]}"
            ),
            "Referrer-Policy": "no-referrer",
        })
        if request.path.startswith("/api/"):
            res.headers["Cache-Control"] = "no-store"
    return res


def create_app(assistant: Consultant | None = None) -> web.Application:
    app = web.Application(client_max_size=16_384, middlewares=[headers])
    app[FRAME_ANCESTORS] = frame_ancestors(os.getenv("ALLOWED_FRAME_ANCESTORS", ""))
    limits = OrderedDict()

    async def health(request):
        return web.json_response({"mode": "live" if assistant else "demo",
                                  "manager": bool(assistant and assistant.leads.manager and assistant.leads.bot)})

    async def chat(request):
        if request.content_type != "application/json":
            return web.json_response({"error": "Ожидается JSON."}, status=415)
        if not assistant:
            return web.json_response({"mode": "demo", "error": "ИИ не подключён."}, status=503)
        try:
            data = ChatRequest.model_validate_json(await request.read())
        except ValidationError:
            return web.json_response({"error": "Проверьте текст или поля заявки."}, status=400)
        if data.lead and not data.consent:
            return web.json_response({"error": "Подтвердите отправку заявки."}, status=400)

        now = monotonic()
        window = limits.pop(request.remote, deque(maxlen=20))
        limits[request.remote] = window
        if len(limits) > 4096:
            limits.popitem(last=False)
        if len(window) >= 20 and now - window[0] < 60:
            return web.json_response({"error": "Слишком много запросов. Подождите минуту."}, status=429)
        window.append(now)

        sid = request.cookies.get(COOKIE, "")
        if data.new_session or "web:" + sid not in assistant.sessions.items:
            sid = secrets.token_urlsafe(32)

        def set_cookie(res):
            res.set_cookie(COOKIE, sid, max_age=3600, httponly=True, samesite="Strict",
                           secure=request.secure, path="")  # Default to the browser-visible API directory.
            return res

        stream = None
        if STREAM in request.headers.get("Accept", ""):
            stream = set_cookie(web.StreamResponse(headers={
                "Content-Type": STREAM + "; charset=utf-8", "Cache-Control": "no-store",
                "X-Accel-Buffering": "no", "X-Content-Type-Options": "nosniff"
            }))
            await stream.prepare(request)

        async def emit(event: dict):
            if stream is not None:
                await stream.write((json.dumps(event, ensure_ascii=False) + "\n").encode())

        try:
            async with asyncio.timeout(65):
                result = await assistant.chat(
                    "web:" + sid, data.message, data.lead, emit, stream=stream is not None
                )
            if stream is None:
                return set_cookie(web.json_response(result))
            await emit({"type": "done", **result})
        except ConnectionResetError:
            raise
        except Exception as exc:
            # Provider exception text can contain prompts or secrets.
            logging.warning(
                "Chat request failed: %s (status=%s)",
                type(exc).__name__, getattr(exc, "status_code", None),
            )
            error = {"type": "error", "error": "Не удалось завершить запрос к ИИ."}
            if stream is None:
                status = 502 if isinstance(exc, (OpenAIError, ModelError, TimeoutError)) else 500
                return web.json_response(error, status=status)
            await emit(error)
        return stream

    app.router.add_get("/api/health", health)
    app.router.add_post("/api/chat", chat)

    async def asset(request):
        name = request.path.lstrip("/") or "index.html"
        return web.FileResponse(WEB / name)

    for name in ("", "index.html", "styles.css", "sandbox.css", "knowledge.js", "demo.js",
                 "sandbox.js", "inspector.js", "app.js"):
        app.router.add_get("/" + name, asset)
    app.router.add_static("/assets/", WEB / "assets", show_index=False)
    return app


def resolve_stt_client(
    llm_client: AsyncOpenAI, llm_key: str, llm_base: str, timeout: float
) -> AsyncOpenAI | None:
    """Use a separate Whisper provider when set; disable voice on chat-only gateways like DeepSeek."""
    enabled = os.getenv("STT_ENABLED", "").strip().lower()
    if enabled in {"0", "false", "no", "off"}:
        return None
    stt_key = os.getenv("STT_API_KEY", "").strip()
    stt_base = os.getenv("STT_BASE_URL", "").strip()
    if stt_key or stt_base:
        return AsyncOpenAI(
            api_key=stt_key or llm_key,
            base_url=stt_base or llm_base,
            timeout=timeout,
            max_retries=0,
        )
    host = (urlsplit(llm_base).hostname or "").lower()
    if host.endswith("deepseek.com") or host.endswith("openrouter.ai"):
        return None
    return llm_client


def configured_app() -> web.Application:
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not key:
        logging.info("No LLM key. Serving browser-only demo.")
        return create_app()
    model = os.getenv("OPENAI_MODEL") or "deepseek-chat"
    base = os.getenv("OPENAI_BASE_URL") or "https://api.deepseek.com/v1"
    timeout = float(os.getenv("OPENAI_TIMEOUT") or 40)
    mode = (os.getenv("LLM_MODE") or "hybrid").strip().lower()
    tool_choice_mode = (os.getenv("LLM_TOOL_CHOICE") or "forced").strip().lower()
    client = AsyncOpenAI(api_key=key, base_url=base, timeout=timeout, max_retries=0)
    stt_client = resolve_stt_client(client, key, base, timeout)
    token = os.getenv("TELEGRAM_BOT_TOKEN")
    bot = Bot(token, session=TelegramSession()) if token else None
    manager = int(os.getenv("MANAGER_CHAT_ID") or 0) or None
    path = Path(os.getenv("DB_PATH") or "data/leads.sqlite3")
    if (ROOT / path).resolve().is_relative_to(WEB):
        raise ValueError("DB_PATH must be outside the public web directory")
    leads = LeadStore(ROOT / path, bot, manager)
    rates = (os.getenv("INPUT_RUB_PER_MILLION"), os.getenv("OUTPUT_RUB_PER_MILLION"))
    prices = tuple(map(float, rates)) if all(rates) else None
    assistant = Consultant(
        client, model, leads, prices, mode=mode, tool_choice_mode=tool_choice_mode
    )
    app = create_app(assistant)

    async def poll():
        try:
            await dispatcher(assistant, stt_client=stt_client).start_polling(
                bot, handle_signals=False, close_bot_session=False, allowed_updates=["message", "callback_query"]
            )
        except Exception as exc:
            logging.error("Telegram polling stopped: %s", type(exc).__name__)

    async def lifecycle(application):
        task = None
        if bot:
            task = asyncio.create_task(poll())
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
                await bot.session.close()
            if stt_client is not None and stt_client is not client:
                await stt_client.close()
            await client.close()

    app.cleanup_ctx.append(lifecycle)
    return app


def main():
    load_dotenv(ROOT / ".env")
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    web.run_app(configured_app(), host=os.getenv("HOST") or "127.0.0.1",
                port=int(os.getenv("PORT") or 3000), access_log=None)
