"""Refuse an agent answer that states money the tools did not return.

This is the answer to "how do you stop an LLM inventing a number": the graph
collects every tool result, and before an answer leaves the run, every amount
in it is matched against those results. A figure that cannot be traced fails
the run instead of reaching a bank.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import json
import re

# A number only counts as money when it is written as money: a currency marker
# before it, or "rupees"/"paise" after it. Dates and clause numbers are not
# amounts, and treating them as such would fail good answers.
_AMOUNT = re.compile(
    r"(?:₹|₨|rs\.?|inr)\s*(?P<before>\d[\d,]*(?:\.\d{1,2})?)"
    r"|(?P<after>\d[\d,]*(?:\.\d{1,2})?)\s*(?:rupees?|paise|inr)",
    re.IGNORECASE,
)


def normalise(value: str) -> str:
    """Return the amount as a two-place decimal string, or "" if unparseable."""
    try:
        return f"{Decimal(value.replace(',', '')).quantize(Decimal('0.01'))}"
    except (InvalidOperation, AttributeError):
        return ""


def amounts_in(text: str) -> list[str]:
    """Every amount the text states, normalised and de-duplicated in order."""
    found: list[str] = []
    for match in _AMOUNT.finditer(text or ""):
        value = normalise(match.group("before") or match.group("after") or "")
        if value and value not in found:
            found.append(value)
    return found


def _paise_fields(payload: object, found: set[str]) -> None:
    """Collect money a tool stated in paise, as rupees and as the raw number."""
    if isinstance(payload, dict):
        for key, value in payload.items():
            if isinstance(key, str) and "paise" in key.casefold() and isinstance(value, (int, float)):
                found.add(normalise(str(int(value) / 100)))
                found.add(normalise(str(int(value))))
            else:
                _paise_fields(value, found)
    elif isinstance(payload, list):
        for item in payload:
            _paise_fields(item, found)


def evidence_amounts(item: object) -> set[str]:
    """Every amount a tool result states, in rupees, including paise fields."""
    found: set[str] = set()
    text = item if isinstance(item, str) else str(item)
    found.update(amounts_in(text))
    try:
        _paise_fields(json.loads(text), found)
    except (ValueError, TypeError):
        pass
    return found


def untraceable(text: str, evidence: list[str]) -> list[str]:
    """Amounts stated in `text` that no tool result in `evidence` returned."""
    seen: set[str] = set()
    for item in evidence:
        seen.update(evidence_amounts(item))
    return [amount for amount in amounts_in(text) if amount not in seen]


def check(text: str, evidence: list[str]) -> tuple[bool, list[str]]:
    """Return (passed, offending amounts)."""
    offenders = untraceable(text, evidence)
    return (not offenders), offenders


# A citation is only allowed if the retriever or a tool actually returned it.
# Rule ids, annex rows, clause and paragraph references all count: an invented
# "Annex 4(c)" is as damaging as an invented amount.
_RULE_ID = re.compile(r"\bRBI[-/][A-Z0-9./-]{3,}\b|\bDPSS\.[A-Za-z0-9./-]{3,}\b", re.IGNORECASE)
_ANNEX = re.compile(r"\b(?:annex(?:ure)?)[_\s]*(?:row[_\s]*)?([0-9]+[_\s]*\([_\s]*[a-z][_\s]*\)|[0-9]+[a-z]?)(?![0-9])", re.IGNORECASE)
_RULE_REF = re.compile(r"\brule\s*(?:id|no\.?|number)?\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9./-]{2,})", re.IGNORECASE)
_CLAUSE = re.compile(r"\b(?:clause|paragraph|para|section)\s*([0-9]+(?:\.[0-9]+)*)\b", re.IGNORECASE)


def _normalise_citation(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.casefold())


def citations_in(text: str) -> list[str]:
    """Every citation the text makes, normalised and de-duplicated in order."""
    found: list[str] = []

    def add(value: str) -> None:
        key = _normalise_citation(value)
        if key and key not in found:
            found.append(key)

    for match in _RULE_ID.finditer(text or ""):
        add(match.group(0))
    for match in _ANNEX.finditer(text or ""):
        add("annex" + _normalise_citation(match.group(1)))
    for match in _RULE_REF.finditer(text or ""):
        if re.search(r"\d", match.group(1)):
            add(_normalise_citation(match.group(1)))
    for match in _CLAUSE.finditer(text or ""):
        add("clause" + _normalise_citation(match.group(1)))
    return found


def unresolved_citations(text: str, evidence: list[str]) -> list[str]:
    """Citations in `text` that no tool result or retrieved chunk supports."""
    supported: set[str] = set()
    for item in evidence:
        supported.update(citations_in(str(item)))
        supported.add(_normalise_citation(str(item)))
    missing = []
    for citation in citations_in(text):
        if citation in supported:
            continue
        # "annex4a" is supported by a chunk that states "4(a)" in its text.
        tail = citation.replace("annex", "").replace("clause", "")
        if tail and any(tail in item for item in supported):
            continue
        missing.append(citation)
    return missing


def check_answer(text: str, evidence: list[str],
                 citation_evidence: list[str] | None = None) -> tuple[bool, dict[str, list[str]]]:
    """Return (passed, {"money": [...], "citations": [...]}) for an agent answer.

    `citation_evidence` lets a retrieved clause support a citation without
    widening the money check: a clause that happens to state an amount must not
    turn into a licence to quote it, because the figure for a case is computed,
    not read off the regulation.
    """
    money = untraceable(text, evidence)
    citations = unresolved_citations(text, evidence + list(citation_evidence or []))
    return (not money and not citations), {"money": money, "citations": citations}
