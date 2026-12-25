"""LangChain tools over Wapsi's deterministic core.

The agent chooses which tool to call and in what order; it never computes. Each
tool reads the rule table or the statement and returns JSON, and every figure
the agent is allowed to state comes back through one of them.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from langchain_core.tools import tool

from wapsi import cases
from wapsi.statement import load_statement


RAILS = ("upi_transfer", "upi_merchant")


def _as_date(value: str) -> date:
    return date.fromisoformat(value.strip())


def _rupees(paise: int) -> str:
    """The same amount written the way a person says it: 110000 -> '1,100.00'."""
    whole, _, fraction = f"{paise / 100:.2f}".partition(".")
    sign = "-" if whole.startswith("-") else ""
    digits = whole.lstrip("-")
    if len(digits) > 3:
        head, tail = digits[:-3], digits[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        digits = ",".join(groups + [tail])
    return f"{sign}{digits}.{fraction}"


def canonical_rail(value: str) -> tuple[str | None, str]:
    """Map the way a model names a rail onto the two the rule table has.

    A 7B model writes "UPI", "upi transfer" or the whole case phrase. Refusing
    those wastes a round trip, so they are read the obvious way and the payload
    says which rail was used and why.
    """
    text = (value or "").strip().casefold()
    if text in RAILS:
        return text, ""
    if "merchant" in text or "pos" in text or "qr" in text:
        return "upi_merchant", f"read {value!r} as upi_merchant"
    if any(word in text for word in ("transfer", "beneficiary", "p2p", "remit", "upi", "credit")):
        return "upi_transfer", f"read {value!r} as upi_transfer"
    return None, ""


def _rail_error(rail: str) -> str:
    return json.dumps({
        "error": f"unknown rail {rail!r}",
        "allowed": list(RAILS),
        "hint": "Use upi_transfer for a credit-push to a beneficiary, upi_merchant for a merchant payment.",
    })


@tool
def lookup_rule(rail: str) -> str:
    """Return the RBI turnaround rule for a rail.

    rail is "upi_transfer" (credit-push to a beneficiary) or "upi_merchant"
    (merchant payment). Returns the rule id, the annex row it rests on, the
    deadline in days and the daily compensation in paise.
    """
    resolved, note = canonical_rail(rail)
    if resolved is None:
        return _rail_error(rail)
    rail = resolved
    rule = cases.rule_for(rail)
    return json.dumps({
        "rail": rail,
        "rule_id": rule["id"],
        "annex_row": rule["annex_row"],
        "deadline_days": rule["days"],
        "daily_compensation_paise": rule["daily_compensation_paise"],
        "daily_compensation_rupees": _rupees(rule["daily_compensation_paise"]),
        "quote_rupees": _rupees(rule["daily_compensation_paise"]),
        "evidence": rule["evidence"],
        "amount_unit": "Rupees, written as daily_compensation_rupees. Quote that, not paise.",
    })


@tool
def check_deadline(rail: str, transaction_date: str, as_of: str) -> str:
    """Return the deadline a failed payment of this rail had, and whether it passed.

    Dates are ISO (YYYY-MM-DD). Nothing is claimed until the deadline passes.
    """
    resolved, note = canonical_rail(rail)
    if resolved is None:
        return _rail_error(rail)
    rail = resolved
    started = _as_date(transaction_date)
    today = _as_date(as_of)
    deadline = cases.deadline_for(rail, started)
    return json.dumps({
        "rail": rail,
        "transaction_date": started.isoformat(),
        "deadline": deadline.isoformat(),
        "days_past_deadline": max(0, (today - deadline).days),
        "late": today > deadline,
    })


@tool
def compute_compensation(rail: str, transaction_date: str, as_of: str,
                         already_paid_paise: int = 0) -> str:
    """Return the compensation owed for a late payment, in paise, computed by code.

    already_paid_paise is compensation the statement already shows credited; it
    is subtracted, never treated as settling the claim.
    """
    resolved, note = canonical_rail(rail)
    if resolved is None:
        return _rail_error(rail)
    rail = resolved
    started = _as_date(transaction_date)
    today = _as_date(as_of)
    rule = cases.rule_for(rail)
    deadline = cases.deadline_for(rail, started)
    days_late = max(0, (today - deadline).days)
    gross = days_late * rule["daily_compensation_paise"]
    owed = max(0, gross - max(0, int(already_paid_paise)))
    return json.dumps({
        "rail": rail,
        "rule_id": rule["id"],
        "deadline": deadline.isoformat(),
        "days_late": days_late,
        "daily_compensation_paise": rule["daily_compensation_paise"],
        "daily_compensation_rupees": _rupees(rule["daily_compensation_paise"]),
        "quote_rupees": _rupees(rule["daily_compensation_paise"]),
        "gross_paise": gross,
        "gross_rupees": _rupees(gross),
        "already_paid_paise": int(already_paid_paise),
        "owed_paise": owed,
        "owed_rupees": _rupees(owed),
        "amount_unit": "Rupees, written as owed_rupees. Quote that figure, never paise.",
    })


@tool
def get_statement_rows(statement_path: str, as_of: str) -> str:
    """Return the rows of a saved statement with the fields the detectors use.

    Reads the file the user saved. Returns at most forty rows, each with its id,
    date, amount in paise, direction, status and rail.
    """
    statement = load_statement(Path(statement_path))
    cutoff = _as_date(as_of)
    rows = [row for row in statement.rows if row.date <= cutoff][:40]
    return json.dumps({
        "account": getattr(statement, "account", ""),
        "coverage": [str(getattr(statement, "start", "")), str(getattr(statement, "end", ""))],
        "rows": [
            {
                "row_id": row.row_id,
                "date": row.date.isoformat(),
                "amount_paise": row.amount_paise,
                "direction": row.direction,
                "status": row.status,
                "rail": row.rail,
                "merchant": row.merchant,
                "reverses_row": row.reverses_row,
            }
            for row in rows
        ],
    })


@tool
def classify_bank_reply(text: str) -> str:
    """Classify a bank's reply to a complaint.

    Returns kind ("refunded", "rejected", "need_info" or "unclear") and, when the
    reply states one, the amount in paise. This is code, not judgement: a reply
    that says nothing recognisable comes back "unclear" and a person reads it.
    """
    return json.dumps(cases.classify_reply(text))


TOOLS = [lookup_rule, check_deadline, compute_compensation, get_statement_rows, classify_bank_reply]
