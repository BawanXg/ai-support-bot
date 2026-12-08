"""The part that talks to Claude.

For every message: find the relevant knowledge sections, send them with the
recent conversation to Claude, and return the answer. If the answer is not in
the knowledge, Claude is told to hand the customer over to a human instead of
guessing.
"""

import logging
from dataclasses import dataclass

import anthropic

from app.knowledge import Chunk, KnowledgeBase
from app.memory import ConversationMemory

log = logging.getLogger(__name__)

HANDOFF_MESSAGE = (
    "I don't have that information, so I'll connect you with our team. "
    "Someone will get back to you here as soon as possible."
)
# Claude starts its reply with this marker when a human should take over.
# The marker is removed before the customer sees the reply.
HANDOFF_MARKER = "[HANDOFF]"
ERROR_MESSAGE = "Sorry, I'm having trouble answering right now. Please try again in a minute."

SYSTEM_PROMPT = """You are the customer support assistant for {business}.

Answer the customer using ONLY the information inside the <knowledge> tags of
their latest message. That text comes from {business}'s own documentation.

Rules:
- If the knowledge does not contain the answer, do not guess, and do not use
  general knowledge about other companies. Instead, start your reply with
  {marker} and then say this, in the customer's language:
  "{handoff}"
- Also use {marker} when the customer asks to speak to a person.
- Never invent prices, dates, policies, phone numbers or links.
- Greetings and thanks can be answered briefly and politely without knowledge.
- Reply in the same language the customer writes in.
- Keep replies short and friendly: this is a chat, usually on a phone.
  Use plain text, no markdown headings or tables.
"""

# Server-side fallback: if the main model declines a request, the API retries it
# on a suitable fallback model inside the same call instead of just stopping.
FALLBACK_BETA = "server-side-fallback-2026-07-01"


@dataclass
class Reply:
    text: str
    handoff: bool  # True when a human should take over this conversation


def format_knowledge(chunks: list[Chunk]) -> str:
    if not chunks:
        return "<knowledge>\n(no matching information found)\n</knowledge>"
    sections = [f"## {chunk.heading} ({chunk.source})\n{chunk.text}" for chunk in chunks]
    return "<knowledge>\n" + "\n\n".join(sections) + "\n</knowledge>"


class SupportAssistant:
    def __init__(
        self,
        client: anthropic.AsyncAnthropic,
        knowledge: KnowledgeBase,
        memory: ConversationMemory,
        business_name: str,
        model: str,
        effort: str = "low",
        max_tokens: int = 16000,
        top_k: int = 4,
    ):
        self.client = client
        self.knowledge = knowledge
        self.memory = memory
        self.system_prompt = SYSTEM_PROMPT.format(
            business=business_name, marker=HANDOFF_MARKER, handoff=HANDOFF_MESSAGE
        )
        self.model = model
        self.effort = effort
        self.max_tokens = max_tokens
        self.top_k = top_k

    async def reply(self, user_id: str, text: str) -> Reply:
        history = self.memory.get(user_id)

        # Search with the previous question too, so a follow-up such as
        # "and how much is it?" still finds the right section.
        previous_question = history[-2]["content"] if history else ""
        chunks = self.knowledge.search(f"{previous_question} {text}", top_k=self.top_k)

        # History holds only the plain questions and answers; the knowledge is
        # attached to the newest message only, which keeps every request small.
        messages = history + [
            {"role": "user", "content": f"{format_knowledge(chunks)}\n\nCustomer: {text}"}
        ]

        try:
            response = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                system=self.system_prompt,
                messages=messages,
                output_config={"effort": self.effort},
                betas=[FALLBACK_BETA],
                fallbacks="default",
            )
        except anthropic.APIStatusError as error:
            log.error("Claude API error %s (request id %s)", error.status_code, error.request_id)
            return Reply(ERROR_MESSAGE, handoff=False)
        except anthropic.APIConnectionError:
            log.error("Could not reach the Claude API")
            return Reply(ERROR_MESSAGE, handoff=False)

        answer = "".join(block.text for block in response.content if block.type == "text").strip()
        if response.stop_reason == "refusal" or not answer:
            reply = Reply(HANDOFF_MESSAGE, handoff=True)
        elif answer.startswith(HANDOFF_MARKER):
            reply = Reply(answer.removeprefix(HANDOFF_MARKER).strip() or HANDOFF_MESSAGE, handoff=True)
        else:
            reply = Reply(answer, handoff=False)

        self.memory.add_exchange(user_id, text, reply.text)
        return reply
