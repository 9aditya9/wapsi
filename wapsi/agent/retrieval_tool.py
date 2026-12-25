"""A retrieval tool over the clause-level corpus.

The existing BM25 retriever is the first retriever; embeddings and fusion come
after the baseline is measured, so the eval can show a delta rather than a
number with nothing behind it.
"""
from __future__ import annotations

import json

from langchain_core.tools import tool

from wapsi import retrieval


@tool
def search_rules(question: str) -> str:
    """Search the RBI circular and the Ombudsman Scheme for the clause that answers a question.

    Returns the clause locator, the document it came from and its text. If no
    clause is well enough supported the tool says so instead of guessing, and
    then nothing may be cited.
    """
    found = retrieval.cite(question)
    if not found.get("found"):
        return json.dumps({"found": False, "reason": found.get("reason", "")})
    return json.dumps({
        "found": True,
        "locator": found["locator"],
        "source": found.get("source", ""),
        "text": found["text"][:600],
    })
