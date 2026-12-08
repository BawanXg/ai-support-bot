"""Meta platform helpers: WhatsApp Cloud API and Facebook Messenger.

Both channels work the same way:
1. Meta calls GET on the webhook once, to check we own it (verify token).
2. Meta POSTs every new message, signed with the app secret.
3. We reply by calling the Graph API with an access token.
"""

import hashlib
import hmac
import logging
from dataclasses import dataclass

import httpx

log = logging.getLogger(__name__)

WHATSAPP_MAX_LENGTH = 4096
MESSENGER_MAX_LENGTH = 2000


def verify_signature(app_secret: str, body: bytes, signature_header: str | None) -> bool:
    """Check the X-Hub-Signature-256 header Meta sends with every webhook.

    Without this check, anyone who finds the webhook URL could post fake
    messages and make the bot spend API credit and message strangers.
    No app secret configured means nothing can be verified, so we refuse.
    """
    if not app_secret or not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    received = signature_header.removeprefix("sha256=")
    # compare_digest takes the same time whether or not the strings match.
    return hmac.compare_digest(expected, received)


@dataclass
class IncomingMessage:
    sender_id: str   # WhatsApp phone number or Messenger page-scoped id
    text: str
    message_id: str  # used to ignore Meta's duplicate deliveries


def parse_whatsapp(payload: dict) -> list[IncomingMessage]:
    """Pull the text messages out of a WhatsApp webhook payload.

    Payloads that only report delivery status (sent, delivered, read) and
    non-text messages (images, voice notes) are skipped.
    """
    messages = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                if message.get("type") != "text":
                    continue
                text = message.get("text", {}).get("body", "").strip()
                if text:
                    messages.append(IncomingMessage(message["from"], text, message.get("id", "")))
    return messages


def parse_messenger(payload: dict) -> list[IncomingMessage]:
    """Pull the text messages out of a Messenger webhook payload.

    Echoes (copies of messages the page itself sent) are skipped, otherwise
    the bot would answer its own replies.
    """
    messages = []
    for entry in payload.get("entry", []):
        for event in entry.get("messaging", []):
            message = event.get("message", {})
            if message.get("is_echo"):
                continue
            text = message.get("text", "").strip()
            if text:
                messages.append(IncomingMessage(event["sender"]["id"], text, message.get("mid", "")))
    return messages


def split_text(text: str, limit: int) -> list[str]:
    """Split a long reply into pieces under the platform's length limit,
    breaking at line ends or spaces where possible."""
    parts = []
    while len(text) > limit:
        cut = text.rfind("\n", 0, limit)
        if cut <= 0:
            cut = text.rfind(" ", 0, limit)
        if cut <= 0:
            cut = limit
        parts.append(text[:cut].rstrip())
        text = text[cut:].lstrip()
    if text:
        parts.append(text)
    return parts


class MetaSender:
    """Sends replies through the Graph API."""

    def __init__(
        self,
        graph_api_version: str,
        whatsapp_token: str,
        whatsapp_phone_number_id: str,
        messenger_page_token: str,
    ):
        self.base_url = f"https://graph.facebook.com/{graph_api_version}"
        self.whatsapp_token = whatsapp_token
        self.whatsapp_phone_number_id = whatsapp_phone_number_id
        self.messenger_page_token = messenger_page_token

    async def send_whatsapp(self, to: str, text: str) -> None:
        url = f"{self.base_url}/{self.whatsapp_phone_number_id}/messages"
        for part in split_text(text, WHATSAPP_MAX_LENGTH):
            body = {
                "messaging_product": "whatsapp",
                "to": to,
                "type": "text",
                "text": {"body": part},
            }
            await self._post(url, self.whatsapp_token, body, channel="WhatsApp")

    async def send_messenger(self, recipient_id: str, text: str) -> None:
        url = f"{self.base_url}/me/messages"
        for part in split_text(text, MESSENGER_MAX_LENGTH):
            body = {
                "recipient": {"id": recipient_id},
                "messaging_type": "RESPONSE",
                "message": {"text": part},
            }
            await self._post(url, self.messenger_page_token, body, channel="Messenger")

    async def _post(self, url: str, token: str, body: dict, channel: str) -> None:
        headers = {"Authorization": f"Bearer {token}"}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.post(url, json=body, headers=headers)
        except httpx.HTTPError as error:
            log.error("%s send failed: %s", channel, error)
            return
        if response.status_code >= 400:
            # Meta's error body says what is wrong (expired token, missing permission...).
            log.error("%s send failed (%s): %s", channel, response.status_code, response.text[:500])
