"""Sub-clause chunking over the same corpus.

The eval showed the two paraphrase misses are chunking failures: the answering
sentence sits inside a sub-clause that the coarse chunker treats as a sibling of
its parent. This splits at (a)/(b)/(i)/(ii) markers and at provisos, keeping the
parent clause in the locator so a citation still resolves to something a person
can find in the document.
"""
from __future__ import annotations

import re

from wapsi import retrieval

# (a) / (b) / (i) / (ii) / Provided that / Explanation
_MARKER = re.compile(r"(?m)(?=\((?:[a-z]{1,3}|[ivx]{1,5})\)\s|\bProvided that\b|\bExplanation\b)")


def _split(text: str) -> list[str]:
    parts = [part.strip() for part in _MARKER.split(text) if part.strip()]
    return parts or [text.strip()]


def fine_passages(passages: list[retrieval.Passage] | None = None) -> list[retrieval.Passage]:
    """Every coarse passage split into its sub-clauses, parents kept as metadata."""
    coarse = passages if passages is not None else retrieval.corpus()
    fine: list[retrieval.Passage] = []
    for passage in coarse:
        parts = _split(passage.text)
        if len(parts) <= 1:
            fine.append(passage)
            continue
        for index, part in enumerate(parts):
            marker = part.split(")")[0].lstrip("(") if part.startswith("(") else ""
            label = f"{passage.locator} part {index + 1}"
            if marker:
                label = f"{passage.locator} ({marker})"
            # The parent clause travels with the part so a reader can find it.
            fine.append(retrieval.Passage(
                source=passage.source,
                locator=label,
                text=f"{passage.locator}: {part}",
                url=passage.url,
                form=passage.form,
            ))
    return fine


def fine_index() -> retrieval.Index:
    return retrieval.Index(fine_passages())
