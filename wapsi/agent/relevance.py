"""Does the rule the agent picked have anything to do with the question it was asked?

Measured reason this exists: asked "After the Ombudsman decides in my favour, how long do I
have to accept the money?", the graph retrieved nothing, picked the UPI transfer rail anyway
and answered with a TAT claim, fully cited and fully traced. The guard checks provenance, not
relevance, so nothing objected.

This is a floor, not a solution. The annex passage a rule rests on must share at least one
content word with the question, and that is all it asks. Measured on this repo's cases: 0 false
positives on the 10 pairings the agent can produce, and 2 of 6 wrong pairings caught: the two
clause 15(4) award-acceptance questions. It misses the two clause 10(1)(f) silence questions,
because "bank", "complaint" and "reply" appear in the TAT annex text as well, and it misses both
IMPS questions, because IMPS and UPI share almost all of their vocabulary - the check can tell a
payment claim from an award question, not one rail from another.

It belongs on the question-answering path only. The reply path takes a bank reply rather than a
question and never calls lookup_rule, so it has nothing to compare.

Next step, not built: any shared content word satisfies this, so a stronger check asks whether
the rule's own obligation - its actor and its action - appears in the question. That is harder
to satisfy by accident and needs a bigger labelled set to measure.
"""
from __future__ import annotations

import re

from wapsi import cases, retrieval

STOPWORDS = frozenset("""
the a an and or of to in on for with by is was were be been are as at from that this these
those it its if not no when what which who whom how does do did has have had can could should
would will my me i you your we our they their than then there here about into over under after
before during while so such
""".split())


def terms(text: str) -> set[str]:
    """Content words: four letters or more and not a stopword, so "what" cannot carry a match."""
    return {word for word in re.findall(r"[a-z0-9]+", text.lower())
            if len(word) >= 4 and word not in STOPWORDS}


def annex_text(annex_row: str) -> str:
    """The corpus passage a rule's annex row points at, or "" when it is not in the corpus."""
    match = re.match(r"(\d+)(?:\(([a-z])\))?", annex_row or "")
    if not match:
        return ""
    row, item = match.group(1), match.group(2)
    for passage in retrieval.corpus():
        if not passage.locator.startswith(f"annex row {row}"):
            continue
        if item and f"item {item}" not in passage.locator:
            continue
        return passage.text
    return ""


def rule_relates_to(question: str, rail: str) -> bool | None:
    """None when there is nothing to compare, so a caller can tell "no" from "unknown".

    Unknown is a rail the rule table does not cover, or a rule whose annex passage is not in
    the corpus. Neither is evidence that the rule is unrelated, and flagging them would make
    the check fire on every rail it has not been taught.
    """
    try:
        rule = cases.rule_for(rail)
    except Exception:  # cases.Refused for a rail outside the table
        return None
    text = annex_text(rule.get("annex_row", ""))
    if not text:
        return None
    return bool(terms(question) & terms(text))
