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


# Amounts written as words. A guard that only reads digits misses "one thousand
# one hundred rupees" and "1.1 lakh", which is a silent hole: the draft states
# money and nothing checks it. Words are parsed here, and a phrase that cannot be
# parsed exactly is refused rather than waved through, because a guard that
# guesses is worse than no guard.
_UNITS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
    "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40,
    "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}
_SCALES = {"hundred": 100, "thousand": 1000, "lakh": 100000, "lakhs": 100000,
           "lac": 100000, "lacs": 100000, "crore": 10000000, "crores": 10000000,
           "million": 1000000, "billion": 1000000000}
# Words that mean "some amount" rather than an amount. Refused, not ignored.
_VAGUE = {"few", "several", "many", "some", "couple", "hundreds", "thousands",
          "lakhs", "crores", "about", "around", "roughly", "approximately",
          "nearly", "almost"}

_WORDS_BEFORE = re.compile(r"\b((?:[A-Za-z]+[\s-]+){0,5}[A-Za-z]+)\s+(rupees?|paise|inr)\b", re.IGNORECASE)
_WORDS_AFTER = re.compile(r"(?:₹|\brs\.?|\binr)\s*((?:[A-Za-z]+[\s-]+){0,5}[A-Za-z]+)", re.IGNORECASE)
_SCALED = re.compile(r"\b(\d+(?:\.\d+)?)\s*(lakhs?|lacs?|crores?|million|billion)\b", re.IGNORECASE)


def _words_to_value(tokens: list[str]) -> int | None:
    """Parse English number words to an integer, or None if they are not a number."""
    total = 0
    current = 0
    seen = False
    for token in tokens:
        word = token.strip("-,.").casefold()
        if not word:
            continue
        if word in ("a", "an"):
            current += 1
            seen = True
        elif word in _UNITS:
            current += _UNITS[word]
            seen = True
        elif word in _SCALES:
            scale = _SCALES[word]
            if scale >= 1000:
                total += (current or 1) * scale
                current = 0
            else:
                current = (current or 1) * scale
            seen = True
        elif word == "and":
            continue
        else:
            return None
    return total + current if seen else None


def _word_amounts(text: str) -> list[str]:
    """Amounts written as words, plus a refusal marker for ambiguous ones."""
    found: list[str] = []
    for match in _WORDS_BEFORE.finditer(text or ""):
        phrase = match.group(1)
        unit = match.group(2).casefold()
        # "0.1 thousand rupees" and "1.1 lakh rupees" are digit-scaled amounts:
        # the scaled pattern reads them exactly, so the word parser must not read
        # "thousand" alone and call it a thousand rupees.
        prefix = (text or "")[:match.start(1)].rstrip()
        if prefix and (prefix[-1].isdigit() or prefix[-1] in ".,/"):
            continue
        tokens = phrase.replace("-", " ").split()
        if any(token.casefold().strip("-,.") in _VAGUE for token in tokens):
            found.append(f"ambiguous amount: {' '.join(tokens)}")
            continue
        for start in range(len(tokens)):
            value = _words_to_value(tokens[start:])
            if value is not None:
                rupees = value / 100 if unit.startswith("paise") else value
                found.append(normalise(str(rupees)))
                break
        else:
            found.append(f"ambiguous amount: {' '.join(tokens)}")
    for match in _SCALED.finditer(text or ""):
        found.append(normalise(str(float(match.group(1)) * _SCALES[match.group(2).casefold().rstrip('s')])))
    return found


def amounts_in(text: str) -> list[str]:
    """Every amount the text states, normalised and de-duplicated in order."""
    found: list[str] = []
    for match in _AMOUNT.finditer(text or ""):
        value = normalise(match.group("before") or match.group("after") or "")
        if value and value not in found:
            found.append(value)
    for value in _word_amounts(text):
        if value and value not in found:
            found.append(value)
    return found


def _paise_fields(payload: object, found: set[str]) -> None:
    """Collect money a tool stated in paise, as rupees only.

    The raw paise integer is deliberately not added. It used to be, and that let a
    draft state a figure a hundred times too large and pass: a tool result of
    10000 paise (Rs 100) put "10000.00" in the allowed set, so "Rs. 10,000" traced
    to it. A unit is not an amount.
    """
    if isinstance(payload, dict):
        for key, value in payload.items():
            if isinstance(key, str) and "paise" in key.casefold() and isinstance(value, (int, float)):
                found.add(normalise(str(int(value) / 100)))
            else:
                _paise_fields(value, found)
    elif isinstance(payload, list):
        for item in payload:
            _paise_fields(item, found)


# Only the figures a tool designated as quotable. A tool result can contain the
# gross, the amount already paid and the amount still owed; a draft that states
# the gross has stated a true number and the wrong one. The guard allows the
# figures the tool marked for quoting, not every figure it happened to return.
_MONEY_KEY = re.compile(r"^(owed_rupees|amount_rupees|daily_compensation_rupees|quote_rupees)$", re.IGNORECASE)


def _money_fields(payload: object, found: set[str]) -> None:
    """Read rupee fields by name: {"owed_rupees": "500.00"} states five hundred rupees.

    The text scan needs a currency marker next to the digits, and a JSON field
    carries its unit in the key instead, so the value alone would look like a
    bare number. A field named owed_rupees is an amount, and is read as one.
    """
    if isinstance(payload, dict):
        for key, value in payload.items():
            if isinstance(key, str) and _MONEY_KEY.match(key):
                if isinstance(value, (int, float)):
                    found.add(normalise(str(value)))
                elif isinstance(value, str):
                    amount = normalise(value.replace("Rs.", "").replace("Rs", "").strip())
                    if amount:
                        found.add(amount)
            _money_fields(value, found)
    elif isinstance(payload, list):
        for value in payload:
            _money_fields(value, found)


def evidence_amounts(item: object) -> set[str]:
    """Every amount a tool result states, in rupees, including paise fields."""
    found: set[str] = set()
    text = item if isinstance(item, str) else str(item)
    found.update(amounts_in(text))
    try:
        payload = json.loads(text)
    except (ValueError, TypeError):
        payload = None
    if payload is not None:
        _paise_fields(payload, found)
        _money_fields(payload, found)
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
# Any other identifier-shaped token is checked too, and fails unless a tool
# returned it. Restricting the check to ids that start RBI- or DPSS- meant a
# draft could cite "RAI-RULE-ID-UPI-MERCHANT-4B" - a fabricated id with a
# plausible shape - and the guard passed it, because it only recognised the
# prefixes it had thought of. An id the guard does not know is an id nobody
# verified.
_ID_TOKEN = re.compile(r"\b[A-Z][A-Z0-9]*(?:[-/][A-Z0-9]+){1,}\b")
_ANNEX = re.compile(
    r"\b(?:annex(?:ure)?)[_\s]*(?:row[_\s]*)?([0-9]+)[_\s]*"
    r"(?:\([_\s]*([a-z])[_\s]*\)|[^\n]{0,80}?\bitem[_\s]*([a-z])\b)?",
    re.IGNORECASE)
# Annexes are numbered in the circular but a draft may write them in roman
# numerals; either form has to be checkable, or "Annexure IX" is a free pass.
_ANNEX_ROMAN = re.compile(r"\b(?:annex(?:ure)?)[_\s]*(?:row[_\s]*)?([ivx]{1,5})\b", re.IGNORECASE)
_RULE_REF = re.compile(r"\brule\s*(?:id|no\.?|number)?\s*[:#]?\s*([A-Za-z0-9][A-Za-z0-9./()-]{0,})", re.IGNORECASE)
_CLAUSE = re.compile(
    r"\b(?:clause|paragraph|para|section)\s*([0-9]+(?:\.[0-9]+)*)"
    r"\s*(?:\(\s*([0-9a-z]+)\s*\))?"
    r"\s*(?:\(\s*([0-9a-z]+)\s*\))?",
    re.IGNORECASE)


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
    for match in _ID_TOKEN.finditer(text or ""):
        if any(char.isdigit() for char in match.group(0)):
            add(match.group(0))
    for match in _ANNEX_ROMAN.finditer(text or ""):
        add("annex" + _normalise_citation(match.group(1)))
    for match in _ANNEX.finditer(text or ""):
        row = match.group(1)
        item = match.group(2) or match.group(3) or ""
        add("annex" + _normalise_citation(row + item))
    for match in _RULE_REF.finditer(text or ""):
        value = match.group(1)
        if not re.search(r"\d", value):
            continue
        if "(" in value:
            # "rule 10(1)(f)" is a clause reference written with the wrong noun.
            add("clause" + _normalise_citation(value))
        else:
            add(_normalise_citation(value))
    for match in _CLAUSE.finditer(text or ""):
        sub = (match.group(2) or "") + (match.group(3) or "")
        add("clause" + _normalise_citation(match.group(1) + sub))
    return found


def _evidence_citations(item: object) -> set[str]:
    """Every citation a tool result states, including inside its JSON fields.

    A tool result is JSON, and the citation usually lives in a value: "annex_row":
    "4(a)". Reading only the serialised text would see the key and the value
    separated by quotes and punctuation, so each key and value is read too.
    """
    found: set[str] = set(citations_in(str(item)))

    def walk(node: object) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if isinstance(value, str):
                    found.update(citations_in(f"{key} {value}"))
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)
        elif isinstance(node, str):
            found.update(citations_in(node))

    try:
        payload = json.loads(item) if isinstance(item, str) else item
    except (ValueError, TypeError):
        payload = None
    if payload is not None:
        walk(payload)
    return found


def unresolved_citations(text: str, evidence: list[str]) -> list[str]:
    """Citations in `text` that no tool result or retrieved chunk supports.

    The comparison is exact on the extracted citation, not a substring search
    over the evidence text. Substring matching let "clause 12(3)" resolve because
    the characters "123" happened to appear inside a longer number or a
    cross-reference somewhere in the chunk, which is not what citing a clause
    means. Evidence states "annex row 4 ... item a" and a draft cites
    "Annex 4(a)"; both extract to the same token, so that still resolves.
    """
    supported: set[str] = set()
    for item in evidence:
        supported.update(_evidence_citations(item))
    missing = []
    for citation in citations_in(text):
        if citation in supported:
            continue
        missing.append(citation)
    return missing


def check_answer(text: str, evidence: list[str],
                 citation_evidence: list[str] | None = None,
                 clause_lookup_failed: bool = False) -> tuple[bool, dict[str, list[str]]]:
    """Return (passed, {"money": [...], "citations": [...]}) for an agent answer.

    `citation_evidence` lets a retrieved clause support a citation without
    widening the money check: a clause that happens to state an amount must not
    turn into a licence to quote it, because the figure for a case is computed,
    not read off the regulation.

    `clause_lookup_failed` says the retrieval step came back with nothing. A "clause N"
    citation then has nothing behind it by definition, so it is refused whatever the rest of
    the evidence says: the rule id and annex row a tool returned can still be cited, because
    those are provenance for the figure, but a clause the lookup never produced cannot.
    """
    money = untraceable(text, evidence)
    citations = unresolved_citations(text, evidence + list(citation_evidence or []))
    if clause_lookup_failed:
        unsupported = [cite for cite in citations_in(text) if cite.startswith("clause")]
        citations += [cite for cite in unsupported if cite not in citations]
    return (not money and not citations), {"money": money, "citations": citations}
