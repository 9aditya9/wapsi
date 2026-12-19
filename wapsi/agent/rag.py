"""Three retrievers over the clause corpus, and the fusion that combines them.

BM25 is the existing retriever. Embeddings are MiniLM over the same clause-level
passages. Fusion is reciprocal rank fusion, which needs no score calibration
between two retrievers that score on different scales.
"""
from __future__ import annotations

from dataclasses import dataclass

from wapsi import retrieval


@dataclass(frozen=True)
class Hit:
    locator: str
    text: str
    score: float


def bm25(question: str, limit: int = 5) -> list[Hit]:
    ranked = retrieval.Index().search_scored(question, limit)
    return [Hit(passage.locator, passage.text, float(score)) for score, passage in ranked]


class EmbeddingRetriever:
    """MiniLM over clause passages, cached in memory after the first build."""

    _cache: dict[str, "EmbeddingRetriever"] = {}

    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name
        self.model = SentenceTransformer(model_name)
        self.passages = retrieval.corpus()
        self.matrix = self.model.encode([item.text for item in self.passages],
                                        normalize_embeddings=True, batch_size=64,
                                        show_progress_bar=False)

    @classmethod
    def shared(cls) -> "EmbeddingRetriever":
        if "default" not in cls._cache:
            cls._cache["default"] = cls()
        return cls._cache["default"]

    def search(self, question: str, limit: int = 5) -> list[Hit]:
        query = self.model.encode([question], normalize_embeddings=True, show_progress_bar=False)[0]
        scores = self.matrix @ query
        order = scores.argsort()[::-1][:limit]
        return [Hit(self.passages[index].locator, self.passages[index].text, float(scores[index]))
                for index in order]


def fuse(rankings: list[list[Hit]], limit: int = 5, k: int = 60) -> list[Hit]:
    """Reciprocal rank fusion: 1/(k + rank) summed across retrievers."""
    totals: dict[tuple[str, str], float] = {}
    seen: dict[tuple[str, str], Hit] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            key = (hit.locator, hit.text[:120])
            totals[key] = totals.get(key, 0.0) + 1.0 / (k + rank)
            seen.setdefault(key, hit)
    ordered = sorted(totals.items(), key=lambda item: -item[1])[:limit]
    return [Hit(seen[key].locator, seen[key].text, round(score, 6)) for key, score in ordered]


EXPANSION_PROMPT = (
    "Rewrite the question below as search terms in the vocabulary of Indian banking "
    "regulation: use words such as complainant, maintainability, grounds, auto-reversal, "
    "turnaround time, Ombudsman, Regulated Entity, sub-clause. Output only the search "
    "terms on one line, no explanation.\n\nQuestion: {question}"
)


def expand(question: str, model) -> tuple[str, str]:
    """Ask the model for the regulation's words, then let BM25 do the searching.

    The model does language, code does the ranking: the expansion is logged so a
    reader can see exactly what it turned the question into.
    """
    reply = model.invoke([("user", EXPANSION_PROMPT.format(question=question))])
    text = (reply.content or "").strip().splitlines()[0] if reply.content else ""
    return text[:400], question


def expand_append(question: str, model) -> tuple[str, str]:
    """Append the model's rewrite to the question instead of replacing it.

    Pre-registered variant: the failure of the replace-rewrite was that it dropped
    the discriminative terms, so appending should keep them and add the bridging
    vocabulary on top.
    """
    reply = model.invoke([("user", EXPANSION_PROMPT.format(question=question))])
    text = (reply.content or "").strip().splitlines()[0] if reply.content else ""
    return f"{question} {text[:400]}".strip(), question
