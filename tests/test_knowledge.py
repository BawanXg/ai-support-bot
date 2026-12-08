from app.knowledge import KnowledgeBase, split_into_chunks, tokenize

SAMPLE = """# Cancellations

Intro text.

## Refund timeline

Refunds are paid within 14 days.

## Name changes

A name change costs 50 USD.
"""


def test_tokenize_lowercases_and_drops_stopwords():
    assert tokenize("What is the Refund policy?") == ["refund", "policy"]


def test_split_into_chunks_one_chunk_per_heading():
    chunks = split_into_chunks(SAMPLE, "cancel.md")
    assert [c.heading for c in chunks] == [
        "Cancellations",
        "Cancellations > Refund timeline",
        "Cancellations > Name changes",
    ]
    assert chunks[1].text == "Refunds are paid within 14 days."
    assert all(c.source == "cancel.md" for c in chunks)


def test_search_ranks_the_matching_section_first():
    kb = KnowledgeBase(split_into_chunks(SAMPLE, "cancel.md"))
    results = kb.search("how long does a refund take")
    assert results[0].heading == "Cancellations > Refund timeline"


def test_search_returns_nothing_for_unrelated_or_empty_queries():
    kb = KnowledgeBase(split_into_chunks(SAMPLE, "cancel.md"))
    assert kb.search("submarine") == []
    assert kb.search("the and of") == []


def test_demo_knowledge_answers_common_questions(knowledge):
    assert len(knowledge.chunks) > 10
    assert "opening hours" in knowledge.search("when are you open, opening hours")[0].heading.lower()
    assert "deposit" in knowledge.search("how much deposit do I pay")[0].heading.lower()


def test_search_respects_top_k(knowledge):
    assert len(knowledge.search("booking payment refund hotel flights", top_k=2)) == 2
