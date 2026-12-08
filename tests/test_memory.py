from app.memory import ConversationMemory


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_keeps_only_the_last_turns():
    memory = ConversationMemory(max_turns=2, ttl_seconds=60)
    for i in range(3):
        memory.add_exchange("u1", f"question {i}", f"answer {i}")
    messages = memory.get("u1")
    assert len(messages) == 4
    assert messages[0] == {"role": "user", "content": "question 1"}


def test_forgets_after_ttl_and_keeps_users_apart():
    clock = FakeClock()
    memory = ConversationMemory(max_turns=5, ttl_seconds=60, clock=clock)
    memory.add_exchange("u1", "hi", "hello")
    assert memory.get("u2") == []
    clock.now += 30
    assert len(memory.get("u1")) == 2
    clock.now += 61
    assert memory.get("u1") == []
