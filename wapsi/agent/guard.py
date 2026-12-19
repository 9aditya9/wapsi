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
