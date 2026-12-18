"""Cite passages from the local RBI texts. Retrieval only: no model, no network."""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

CORPUS = Path(__file__).resolve().parents[1] / "rules" / "corpus"
SOURCES = {
    "tat-2019.md": "https://www.rbi.org.in/commonman/Upload/English/Notification/PDFs/NT6720092019.pdf",
    "ombudsman-2026.md": "https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf",
}
TOKEN = re.compile(r"[a-z0-9]+")
STOP = frozenset("a an and are as at be by for from has have in into is it its of on or that the their there this to was were which with within".split())
HEADING = re.compile(r"^\s*(?:#{1,6}\s*)?(\d{1,2})\.\s+(.+)$")
ANNEX_ROW = re.compile(r"^\|\s*(\d{1,2})\s*\|\s*\*\*(.+?)\*\*\s*\|")
ROW_ITEM = re.compile(r"^\|\s*([a-z])\s*\|")


@dataclass(frozen=True)
class Passage:
    source: str
    locator: str
    text: str
    url: str


def tokens(value: str) -> list[str]:
    return [word for word in TOKEN.findall(value.casefold()) if word not in STOP]


def chunk(name: str, document: str) -> list[Passage]:
    passages: list[Passage] = []
    heading = "opening"
    table_row = ""
    buffer: list[str] = []

    def flush():
        body = " ".join(part.strip() for part in buffer if part.strip())
        buffer.clear()
        if len(tokens(body)) >= 4:
            passages.append(Passage(name, table_row or heading, body, SOURCES[name]))

    for line in document.splitlines():
        stripped = line.strip()
        if not stripped:
            flush()
            continue
        if stripped.startswith("|"):
            flush()
            match = ANNEX_ROW.match(stripped)
            if match:
                table_row = f"annex row {match.group(1)} ({match.group(2)[:40]})"
            else:
                item = ROW_ITEM.match(stripped)
                if item and table_row:
                    table_row = f"{table_row} item {item.group(1)}"
            buffer.append(stripped.strip("| "))
            continue
        match = HEADING.match(stripped)
        if match:
            flush()
            heading = f"paragraph {match.group(1)}: {match.group(2)[:70]}" if name == "tat-2019.md" else f"clause {match.group(1)}: {match.group(2)[:70]}"
            table_row = ""
        buffer.append(stripped)
    flush()
    return passages


def corpus() -> list[Passage]:
    passages: list[Passage] = []
    for name in sorted(SOURCES):
        passages.extend(chunk(name, (CORPUS / name).read_text(encoding="utf-8")))
    return passages


class Index:
    """Small BM25 index over the local corpus; deterministic and offline."""

    def __init__(self, passages: list[Passage] | None = None, k1: float = 1.4, b: float = 0.75):
        self.passages = passages if passages is not None else corpus()
        self.k1, self.b = k1, b
        self.terms = [Counter(tokens(item.text)) for item in self.passages]
        self.lengths = [sum(row.values()) for row in self.terms]
        self.average = sum(self.lengths) / max(1, len(self.lengths))
        self.frequency = Counter(term for row in self.terms for term in row)

    def search(self, query: str, limit: int = 3) -> list[Passage]:
        if not isinstance(query, str) or not query.strip() or limit < 1:
            raise ValueError("Ask a non-empty question")
        wanted = tokens(query)
        if not wanted:
            raise ValueError("Ask a question with words in it")
        total = len(self.passages)
        scored = []
        for position, row in enumerate(self.terms):
            score = 0.0
            for term in wanted:
                if term not in row:
                    continue
                df = self.frequency[term]
                idf = math.log(1 + (total - df + 0.5) / (df + 0.5))
                norm = row[term] + self.k1 * (1 - self.b + self.b * self.lengths[position] / self.average)
                score += idf * row[term] * (self.k1 + 1) / norm
            if score:
                scored.append((score, position))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [self.passages[position] for _, position in scored[:limit]]


def cite(question: str) -> dict:
    """Return the single best-supported passage and its locator, or nothing."""
    best = Index().search(question, 1)
    if not best:
        return {"found": False}
    item = best[0]
    return {"found": True, "locator": item.locator, "source": item.source, "url": item.url, "text": item.text}
