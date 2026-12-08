import time
from typing import Callable


class ConversationMemory:
    def __init__(
        self,
        max_turns: int = 6,
        ttl_seconds: int = 1800,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.max_turns = max_turns
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self._conversations: dict[str, dict] = {}

    def get(self, user_id: str) -> list[dict]:
        self._forget_expired()
        conversation = self._conversations.get(user_id)
        return list(conversation["messages"]) if conversation else []

    def add_exchange(self, user_id: str, user_text: str, reply_text: str) -> None:
        self._forget_expired()
        conversation = self._conversations.setdefault(user_id, {"messages": []})
        conversation["messages"].append({"role": "user", "content": user_text})
        conversation["messages"].append({"role": "assistant", "content": reply_text})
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
