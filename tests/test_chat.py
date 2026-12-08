import anthropic
import httpx2

from app.assistant import ERROR_MESSAGE, HANDOFF_MARKER, HANDOFF_MESSAGE

SESSION = "session-abc123"


def test_chat_returns_reply(client, fake_client):
    response = client.post("/chat", json={"session_id": SESSION, "message": "What are your opening hours?"})
    assert response.status_code == 200
    assert response.json() == {"reply": "Our office is open Monday to Friday from 9:00 to 17:30.", "handoff": False}

    request = fake_client.beta.messages.calls[0]
    assert request["model"] == "claude-opus-5-5"
    assert "ONLY the information" in request["system"]
    # The relevant knowledge section was sent along with the question.
    assert "Opening hours" in request["messages"][-1]["content"]


def test_chat_remembers_the_conversation(client, fake_client):
    client.post("/chat", json={"session_id": SESSION, "message": "first question"})
    client.post("/chat", json={"session_id": SESSION, "message": "second question"})
    messages = fake_client.beta.messages.calls[1]["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert messages[0]["content"] == "first question"


def test_chat_flags_handoff_and_hides_the_marker(client, fake_client):
    fake_client.beta.messages.reply_text = f"{HANDOFF_MARKER} Te pondré en contacto con nuestro equipo."
    data = client.post("/chat", json={"session_id": SESSION, "message": "¿Pueden reservar mi dentista?"}).json()
    assert data == {"reply": "Te pondré en contacto con nuestro equipo.", "handoff": True}


def test_refusal_becomes_handoff(client, fake_client):
    fake_client.beta.messages.stop_reason = "refusal"
    data = client.post("/chat", json={"session_id": SESSION, "message": "something odd"}).json()
    assert data == {"reply": HANDOFF_MESSAGE, "handoff": True}


def test_api_error_returns_friendly_message(client, fake_client):
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    fake_client.beta.messages.error = anthropic.APIConnectionError(request=request)
    data = client.post("/chat", json={"session_id": SESSION, "message": "hello"}).json()
    assert data == {"reply": ERROR_MESSAGE, "handoff": False}


def test_chat_validates_input(client):
    assert client.post("/chat", json={"session_id": SESSION, "message": ""}).status_code == 422
    assert client.post("/chat", json={"session_id": "bad id!", "message": "hi"}).status_code == 422
    assert client.post("/chat", json={"session_id": SESSION, "message": "x" * 1001}).status_code == 422


def test_demo_page_and_health(client):
    assert "widget.js" in client.get("/").text
    assert client.get("/health").json()["status"] == "ok"
