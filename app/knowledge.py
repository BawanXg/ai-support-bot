import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "how", "i", "if", "in", "is", "it", "me", "my", "of", "on", "or",
    "our", "the", "to", "we", "what", "when", "where", "which", "who", "will",
    "with", "you", "your",
}

HEADING = re.compile(r"^(#{1,6})\s+(.*)$")


def tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    return [word for word in words if word not in STOPWORDS]


@dataclass
class Chunk:
    source: str
    heading: str
    text: str
    tokens: list[str] = field(default_factory=list, repr=False)


def split_into_chunks(markdown: str, source: str) -> list[Chunk]:
    chunks: list[Chunk] = []
    title = ""
    heading = ""
    lines: list[str] = []

    def flush() -> None:
        body = "\n".join(lines).strip()
        if body:
            full_heading = f"{title} > {heading}" if heading and heading != title else title or heading
            chunks.append(Chunk(source=source, heading=full_heading, text=body))

    for line in markdown.splitlines():
        match = HEADING.match(line)
        if match:
            flush()
            lines = []
            level, text = len(match.group(1)), match.group(2).strip()
            if level == 1:
                title = text
                heading = ""
            else:
                heading = text
        else:
            lines.append(line)
    flush()

    for chunk in chunks:
        chunk.tokens = tokenize(chunk.heading + " " + chunk.text)
    return chunks


class KnowledgeBase:

    def __init__(self, chunks: list[Chunk], k1: float = 1.5, b: float = 0.75):
        self.chunks = chunks
        self.k1 = k1
        self.b = b
        self.avg_length = sum(len(c.tokens) for c in chunks) / len(chunks) if chunks else 0.0
        self.doc_freq: Counter[str] = Counter()
        for chunk in chunks:
            self.doc_freq.update(set(chunk.tokens))

    @classmethod
    def from_directory(cls, directory: Path) -> "KnowledgeBase":
        chunks: list[Chunk] = []
        for path in sorted(Path(directory).glob("*.md")):
            chunks.extend(split_into_chunks(path.read_text(encoding="utf-8"), path.name))
        return cls(chunks)

    def _idf(self, word: str) -> float:
        n = len(self.chunks)
        df = self.doc_freq.get(word, 0)
        return math.log(1 + (n - df + 0.5) / (df + 0.5))

    def score(self, query_tokens: list[str], chunk: Chunk) -> float:
        counts = Counter(chunk.tokens)
        length_norm = 1 - self.b + self.b * len(chunk.tokens) / (self.avg_length or 1)
        total = 0.0
        for word in set(query_tokens):
            tf = counts.get(word, 0)
            if tf:
                total += self._idf(word) * tf * (self.k1 + 1) / (tf + self.k1 * length_norm)
        return total

    def search(self, query: str, top_k: int = 4) -> list[Chunk]:
        query_tokens = tokenize(query)
        if not query_tokens:
            return []
        scored = [(self.score(query_tokens, chunk), chunk) for chunk in self.chunks]
        scored = [pair for pair in scored if pair[0] > 0]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in scored[:top_k]]
