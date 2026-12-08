"""Shared test helpers. Nothing here touches the network or needs an API key:
the Anthropic client and the Graph API sender are replaced by fakes."""

import hashlib
import hmac
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.assistant import SupportAssistant
from app.config import PROJECT_ROOT, Settings
from app.knowledge import KnowledgeBase
from app.main import create_app
from app.memory import ConversationMemory

APP_SECRET = "test-app-secret"
VERIFY_TOKEN = "test-verify-token"


class FakeMessages:
    """Stands in for `client.beta.messages`. Records each request and returns
    a canned reply, or raises `error` if one is set."""

    def __init__(self):
        self.calls: list[dict] = []
        self.reply_text = "Our office is open Monday to Friday from 9:00 to 17:30."
        self.stop_reason = "end_turn"
        self.error: Exception | None = None

    async def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return SimpleNamespace(
            stop_reason=self.stop_reason,
            content=[SimpleNamespace(type="text", text=self.reply_text)],
        )


class FakeAnthropic:
    def __init__(self):
        self.beta = SimpleNamespace(messages=FakeMessages())


class FakeSender:
    """Stands in for MetaSender and records what would have been sent."""

    def __init__(self):
        self.sent: list[tuple[str, str, str]] = []

    async def send_whatsapp(self, to, text):
        self.sent.append(("whatsapp", to, text))

    async def send_messenger(self, recipient_id, text):
        self.sent.append(("messenger", recipient_id, text))


@pytest.fixture
def knowledge():
    return KnowledgeBase.from_directory(PROJECT_ROOT / "knowledge")


@pytest.fixture
def fake_client():
    return FakeAnthropic()


@pytest.fixture
def assistant(fake_client, knowledge):
    return SupportAssistant(
        client=fake_client,
        knowledge=knowledge,
        memory=ConversationMemory(max_turns=3, ttl_seconds=600),
        business_name="Harbor Lane Travel",
        model="claude-opus-5-5",
    )


@pytest.fixture
def sender():
    return FakeSender()


@pytest.fixture
def client(assistant, sender):
    settings = Settings(meta_app_secret=APP_SECRET, meta_verify_token=VERIFY_TOKEN)
    return TestClient(create_app(settings=settings, assistant=assistant, sender=sender))


def signed_post(client, url, payload, secret=APP_SECRET):
    """POST a JSON payload with a valid Meta signature, like Meta would."""
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(url, content=body, headers={"Content-Type": "application/json", "X-Hub-Signature-256": signature})
