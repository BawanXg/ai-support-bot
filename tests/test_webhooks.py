from app.meta import parse_messenger, parse_whatsapp, split_text
from tests.conftest import VERIFY_TOKEN, signed_post


def whatsapp_payload(text="What are your opening hours?", message_id="wamid.1"):
    return {
        "object": "whatsapp_business_account",
        "entry": [{"changes": [{"value": {
            "messaging_product": "whatsapp",
            "metadata": {"phone_number_id": "123"},
            "messages": [{"from": "15125550123", "id": message_id, "type": "text", "text": {"body": text}}],
        }}]}],
    }


def messenger_payload(text="Do you do group tours?", is_echo=False):
    return {
        "object": "page",
        "entry": [{"messaging": [{
            "sender": {"id": "psid-42"},
            "recipient": {"id": "page-1"},
            "message": {"mid": "m_1", "text": text, "is_echo": is_echo},
        }]}],
    }


# ---- parsing ---------------------------------------------------------------

def test_parse_whatsapp_text_message():
    [message] = parse_whatsapp(whatsapp_payload())
    assert (message.sender_id, message.text, message.message_id) == ("15125550123", "What are your opening hours?", "wamid.1")


def test_parse_whatsapp_ignores_status_updates_and_media():
    status_only = {"entry": [{"changes": [{"value": {"statuses": [{"status": "delivered"}]}}]}]}
    image = whatsapp_payload()
    image["entry"][0]["changes"][0]["value"]["messages"][0] = {"from": "1", "id": "x", "type": "image"}
    assert parse_whatsapp(status_only) == []
    assert parse_whatsapp(image) == []


def test_parse_messenger_skips_echoes():
    assert parse_messenger(messenger_payload())[0].sender_id == "psid-42"
    assert parse_messenger(messenger_payload(is_echo=True)) == []


def test_split_text_respects_limit():
    parts = split_text("word " * 1000, 100)
    assert all(len(part) <= 100 for part in parts)
    assert " ".join(parts).split() == ["word"] * 1000


# ---- verification (GET) ----------------------------------------------------

def test_verify_returns_challenge_for_correct_token(client):
    params = {"hub.mode": "subscribe", "hub.verify_token": VERIFY_TOKEN, "hub.challenge": "12345"}
    for url in ("/webhooks/whatsapp", "/webhooks/messenger"):
        response = client.get(url, params=params)
        assert response.status_code == 200
        assert response.text == "12345"


def test_verify_rejects_wrong_token(client):
    params = {"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "12345"}
    assert client.get("/webhooks/whatsapp", params=params).status_code == 403


# ---- receiving (POST) ------------------------------------------------------

def test_unsigned_webhook_is_rejected_and_not_answered(client, sender, fake_client):
    response = client.post("/webhooks/whatsapp", json=whatsapp_payload())
    assert response.status_code == 403
    assert sender.sent == []
    assert fake_client.beta.messages.calls == []


def test_signed_whatsapp_message_gets_a_reply(client, sender):
    response = signed_post(client, "/webhooks/whatsapp", whatsapp_payload())
    assert response.status_code == 200
    assert sender.sent == [("whatsapp", "15125550123", "Our office is open Monday to Friday from 9:00 to 17:30.")]


def test_duplicate_delivery_is_answered_once(client, sender):
    signed_post(client, "/webhooks/whatsapp", whatsapp_payload())
    signed_post(client, "/webhooks/whatsapp", whatsapp_payload())
    assert len(sender.sent) == 1


def test_signed_messenger_message_gets_a_reply(client, sender):
    response = signed_post(client, "/webhooks/messenger", messenger_payload())
    assert response.status_code == 200
    assert sender.sent[0][:2] == ("messenger", "psid-42")
