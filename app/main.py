"""FastAPI app: the HTTP endpoints for every channel.

    GET  /                     demo page with the chat widget
    POST /chat                 web chat (used by static/widget.js)
    GET  /webhooks/whatsapp    Meta's one-time verification
    POST /webhooks/whatsapp    incoming WhatsApp messages
    GET  /webhooks/messenger   Meta's one-time verification
    POST /webhooks/messenger   incoming Messenger messages
    GET  /health               for uptime checks

Run with:  uvicorn app.main:create_app --factory
"""

import json
import logging

import anthropic
from dotenv import load_dotenv
from fastapi import BackgroundTasks, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.assistant import SupportAssistant
from app.config import PROJECT_ROOT, Settings, load_settings
from app.knowledge import KnowledgeBase
from app.memory import ConversationMemory
from app.meta import IncomingMessage, MetaSender, parse_messenger, parse_whatsapp, verify_signature

log = logging.getLogger(__name__)
STATIC_DIR = PROJECT_ROOT / "static"


class ChatRequest(BaseModel):
    # A random id the widget stores in the browser, so each visitor has their own memory.
    session_id: str = Field(min_length=8, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    message: str = Field(min_length=1, max_length=1000)


class ChatResponse(BaseModel):
    reply: str
    handoff: bool


class SeenMessages:
    """Remembers recent message ids. Meta sometimes delivers the same webhook
    twice; without this the customer would get two answers."""

    def __init__(self, limit: int = 5000):
        self.limit = limit
        self._ids: set[str] = set()

    def is_new(self, message_id: str) -> bool:
        if not message_id:
            return True
        if message_id in self._ids:
            return False
        if len(self._ids) >= self.limit:
            self._ids.clear()
        self._ids.add(message_id)
        return True


def build_assistant(settings: Settings) -> SupportAssistant:
    knowledge = KnowledgeBase.from_directory(settings.knowledge_dir)
    log.info("Loaded %d knowledge chunks from %s", len(knowledge.chunks), settings.knowledge_dir)
    return SupportAssistant(
        # Reads ANTHROPIC_API_KEY from the environment.
        client=anthropic.AsyncAnthropic(),
        knowledge=knowledge,
        memory=ConversationMemory(settings.memory_max_turns, settings.memory_ttl_seconds),
        business_name=settings.business_name,
        model=settings.claude_model,
        effort=settings.claude_effort,
        max_tokens=settings.claude_max_tokens,
        top_k=settings.top_k_chunks,
    )


def create_app(
    settings: Settings | None = None,
    assistant: SupportAssistant | None = None,
    sender: MetaSender | None = None,
) -> FastAPI:
    """Build the app. Tests pass their own settings, assistant and sender."""
    if settings is None:
        load_dotenv()
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        settings = load_settings()
    if assistant is None:
        assistant = build_assistant(settings)
    if sender is None:
        sender = MetaSender(
            settings.graph_api_version,
            settings.whatsapp_token,
            settings.whatsapp_phone_number_id,
            settings.messenger_page_token,
        )

    app = FastAPI(title="AI Support Bot", docs_url=None, redoc_url=None)
    seen = SeenMessages()

    if settings.allowed_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.allowed_origins,
            allow_methods=["POST"],
            allow_headers=["Content-Type"],
        )
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    # ---- Web chat -------------------------------------------------------

    @app.get("/", include_in_schema=False)
    async def demo_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    async def health() -> dict:
        return {"status": "ok", "knowledge_chunks": len(assistant.knowledge.chunks)}

    @app.post("/chat", response_model=ChatResponse)
    async def chat(body: ChatRequest) -> ChatResponse:
        reply = await assistant.reply(f"web:{body.session_id}", body.message.strip())
        return ChatResponse(reply=reply.text, handoff=reply.handoff)

    # ---- Meta webhooks --------------------------------------------------

    def verify_subscription(mode: str | None, token: str | None, challenge: str | None):
        """Meta's one-time GET check: echo the challenge if the token matches."""
        token_ok = settings.meta_verify_token and token == settings.meta_verify_token
        if mode == "subscribe" and token_ok and challenge:
            return PlainTextResponse(challenge)
        return PlainTextResponse("Forbidden", status_code=403)

    async def read_signed_payload(request: Request) -> dict | None:
        """The JSON body, or None if the signature is wrong or the body is not JSON."""
        raw_body = await request.body()
        if not verify_signature(settings.meta_app_secret, raw_body, request.headers.get("x-hub-signature-256")):
            log.warning("Rejected webhook with a missing or invalid signature")
            return None
        try:
            payload = json.loads(raw_body)
        except ValueError:
            return None
        return payload if isinstance(payload, dict) else None

    async def answer_whatsapp(message: IncomingMessage) -> None:
        reply = await assistant.reply(f"whatsapp:{message.sender_id}", message.text)
        await sender.send_whatsapp(message.sender_id, reply.text)

    async def answer_messenger(message: IncomingMessage) -> None:
        reply = await assistant.reply(f"messenger:{message.sender_id}", message.text)
        await sender.send_messenger(message.sender_id, reply.text)

    @app.get("/webhooks/whatsapp")
    async def whatsapp_verify(
        mode: str | None = Query(None, alias="hub.mode"),
        token: str | None = Query(None, alias="hub.verify_token"),
        challenge: str | None = Query(None, alias="hub.challenge"),
    ):
        return verify_subscription(mode, token, challenge)

    @app.post("/webhooks/whatsapp")
    async def whatsapp_receive(request: Request, background: BackgroundTasks):
        payload = await read_signed_payload(request)
        if payload is None:
            return JSONResponse({"status": "rejected"}, status_code=403)
        for message in parse_whatsapp(payload):
            if seen.is_new(message.message_id):
                # Answer after responding: Meta expects a quick 200 and
                # re-sends the webhook if it does not get one.
                background.add_task(answer_whatsapp, message)
        return {"status": "ok"}

    @app.get("/webhooks/messenger")
    async def messenger_verify(
        mode: str | None = Query(None, alias="hub.mode"),
        token: str | None = Query(None, alias="hub.verify_token"),
        challenge: str | None = Query(None, alias="hub.challenge"),
    ):
        return verify_subscription(mode, token, challenge)

    @app.post("/webhooks/messenger")
    async def messenger_receive(request: Request, background: BackgroundTasks):
        payload = await read_signed_payload(request)
        if payload is None:
            return JSONResponse({"status": "rejected"}, status_code=403)
        for message in parse_messenger(payload):
            if seen.is_new(message.message_id):
                background.add_task(answer_messenger, message)
        return {"status": "ok"}

    return app
