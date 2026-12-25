"""Three retrievers over the clause corpus, and the fusion that combines them.

BM25 is the existing retriever. Embeddings are MiniLM over the same clause-level
passages. Fusion is reciprocal rank fusion, which needs no score calibration
between two retrievers that score on different scales.
"""
from __future__ import annotations

import collections
import math
import re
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


def _ngrams(text: str, n: int) -> list[str]:
    normalised = " " + " ".join(re.findall(r"[a-z0-9]+", text.lower())) + " "
    return [normalised[i:i + n] for i in range(len(normalised) - n + 1)]


def char_ngram_bm25(question: str, limit: int = 5, n: int = 4) -> list[Hit]:
    """BM25 over character n-grams of the same passages.

    Word-level BM25 cannot match "reversal" to "auto reversal (R)" only when the words
    differ outright; character n-grams overlap on the shared stem, so this was the cheapest
    second retriever to try and it needs no model. Measured on both question sets it loses
    to word-level BM25 (3 of 6 and 2 of 6 at rank one, against 5 and 3), and fused with it
    it loses too (4 and 2). It stays here as a measured negative, not as a retriever in the
    agent's path.
    """
    passages = retrieval.corpus()
    docs = [collections.Counter(_ngrams(item.text, n)) for item in passages]
    lengths = [sum(doc.values()) for doc in docs]
    average = sum(lengths) / len(lengths)
    document_frequency: collections.Counter = collections.Counter()
    for doc in docs:
        document_frequency.update(doc.keys())
    total = len(docs)

    def idf(gram: str) -> float:
        seen = document_frequency.get(gram, 0)
        return math.log((total - seen + 0.5) / (seen + 0.5) + 1.0)

    wanted = set(_ngrams(question, n))
    k1, b = 1.2, 0.75
    scored = []
    for index, doc in enumerate(docs):
        score = 0.0
        for gram in wanted:
            frequency = doc.get(gram, 0)
            if not frequency:
                continue
            denominator = frequency + k1 * (1 - b + b * lengths[index] / average)
            score += idf(gram) * (frequency * (k1 + 1)) / denominator
        if score > 0:
            scored.append((score, passages[index]))
    scored.sort(key=lambda pair: -pair[0])
    return [Hit(passage.locator, passage.text, round(score, 3))
            for score, passage in scored[:limit]]


def expansion_terms(question: str, seed: int = 3, extra: int = 6) -> list[str]:
    """The words a first pass found in the corpus that the question did not use.

    Pseudo-relevance feedback without a model: the top passages are assumed relevant, and
    the words they use that the question does not are the vocabulary bridge. Terms are
    ranked by how often the top passages use them times how rare they are in the corpus, so
    boilerplate that appears everywhere scores nothing.
    """
    passages = retrieval.corpus()
    document_frequency: collections.Counter = collections.Counter()
    for passage in passages:
        document_frequency.update(set(re.findall(r"[a-z0-9]+", passage.text.lower())))
    total = len(passages)

    def idf(word: str) -> float:
        return math.log((total + 1) / (document_frequency.get(word, 0) + 0.5))

    asked = set(re.findall(r"[a-z0-9]+", question.lower()))
    weight: collections.Counter = collections.Counter()
    for hit in bm25(question, seed):
        for word in re.findall(r"[a-z0-9]+", hit.text.lower()):
            if word in asked or len(word) < 4:
                continue
            weight[word] += 1
    ranked = sorted(weight.items(), key=lambda pair: -pair[1] * idf(pair[0]))
    return [word for word, _ in ranked[:extra]]


def corpus_expansion(question: str, limit: int = 5, seed: int = 3, extra: int = 6) -> list[Hit]:
    """A second ranking built from the corpus's own words, fused with the first.

    Measured: on the paraphrases it moves one more question into the top five (4 of 6 to 5
    of 6) and leaves rank one where it was; on the regulation's own wording it changes
    nothing (5 of 6 and 6 of 6 either way). A small, honest gain in recall, and no top-one
    gain at all, which is why it is reported rather than wired into the agent.
    """
    # Deeper candidate lists than the answer needs: fusion can only reorder what it is given,
    # and the paraphrase that this gains sits at rank five of the second list.
    first = bm25(question, limit * 2)
    second = bm25(question + " " + " ".join(expansion_terms(question, seed, extra)), limit * 2)
    return fuse([first, second], limit)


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
