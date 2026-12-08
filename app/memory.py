"""Short per-user conversation memory, kept in the process's RAM.

Each user keeps only their last few exchanges, and a conversation that has been
quiet for longer than the TTL is forgotten. This keeps prompts small and means
no chat history is stored anywhere permanent. It is lost on restart, and it is
per process: run a single worker, or move this to Redis if you need more.
"""

import time
from typing import Callable


class ConversationMemory:
    def __init__(
        self,
        max_turns: int = 6,
        ttl_seconds: int = 1800,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_turns = max_turns  # one turn = one user message + one reply
        self.ttl_seconds = ttl_seconds
        self.clock = clock  # injectable so tests can move time forward
        self._conversations: dict[str, dict] = {}

    def get(self, user_id: str) -> list[dict]:
        """The user's recent messages, oldest first, in Claude's message format."""
        self._forget_expired()
        conversation = self._conversations.get(user_id)
        return list(conversation["messages"]) if conversation else []

    def add_exchange(self, user_id: str, user_text: str, reply_text: str) -> None:
        """Remember one question and its answer."""
        self._forget_expired()
        conversation = self._conversations.setdefault(user_id, {"messages": []})
        conversation["messages"].append({"role": "user", "content": user_text})
        conversation["messages"].append({"role": "assistant", "content": reply_text})
        # Drop whole exchanges from the front, so history always starts with a user message.
        conversation["messages"] = conversation["messages"][-self.max_turns * 2:]
        conversation["updated"] = self.clock()

    def clear(self, user_id: str) -> None:
        self._conversations.pop(user_id, None)

    def _forget_expired(self) -> None:
        now = self.clock()
        expired = [
            user_id
            for user_id, conversation in self._conversations.items()
            if now - conversation.get("updated", now) > self.ttl_seconds
        ]
        for user_id in expired:
            del self._conversations[user_id]
