"""Evidence leads, not eligibility determinations. All arithmetic is in paise."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .statement import Statement, Transaction

KINDS = ("delayed_upi", "duplicate_debit", "fee_mismatch", "unwanted_autopay")
# Two legs of one payment can differ by rounding; a rupee is not a different payment.
DUPLICATE_TOLERANCE_PAISE = 100
RULE_PATH = Path(__file__).resolve().parents[1] / "rules" / "upi-tat.json"


@dataclass(frozen=True)
class Lead:
    kind: str
    row_id: str
    related_rows: tuple[str, ...]
    rule_id: str
    summary: str
    open_principal_paise: int | None = None
    illustrative_delay_paise: int | None = None
    deadline: date | None = None


@dataclass(frozen=True)
class Tariff:
    code: str
    start: date
    end: date
    allowed_paise: int


def _duplicate_leads(rows: list[Transaction]) -> list[Lead]:
    """One lead per extra leg: the first leg is the anchor, each later leg is a claim."""
    if len(rows) < 2:
        return []
    first, *others = rows
    return [Lead("duplicate_debit", row.row_id, (first.row_id,), "FIXTURE-DUPLICATE",
                 "Multiple posted debits share the same reference, merchant and near-identical amount; verify with the provider.",
                 row.amount_paise) for row in others]


@dataclass(frozen=True)
class Pending:
    kind: str
    row_id: str
    deadline: date
    days_until_deadline: int
    summary: str


def pending(statement: Statement, as_of: date) -> list[Pending]:
    """Failed payments with no reversal yet whose deadline has not passed.

    The detectors report claims that are already late. A payment that failed two days
    ago, with a T+5 deadline, is not a claim yet, and saying nothing about it hides the
    case until it is late. This reports it as pending instead.
    """
    table = json.loads(RULE_PATH.read_text(encoding="utf-8"))
    effective = date.fromisoformat(table["source"]["effective_from"])
    rules = {item["kind"]: item for item in table["cases"]}
    credited: dict[str, int] = defaultdict(int)
    for row in statement.rows:
        if row.direction == "reversal" and row.status == "posted" and row.date <= as_of:
            credited[row.reverses_row] += row.amount_paise
    found: list[Pending] = []
    for row in statement.rows:
        if row.direction != "debit" or row.status != "failed" or not row.domestic or row.date > as_of:
            continue
        if row.date < effective:
            continue
        rule = rules.get(row.rail)
        if not rule or row.evidence != rule["evidence"]:
            continue
        if credited[row.row_id] >= row.amount_paise:
            continue
        deadline = row.date + timedelta(days=rule["days"])
        if deadline >= as_of:
            found.append(Pending("delayed_upi", row.row_id, deadline, (deadline - as_of).days,
                                 "Deadline not yet reached and no reversal seen; nothing to claim yet."))
    return sorted(found, key=lambda item: (item.deadline, item.row_id))


def detect(statement: Statement, as_of: date, *, tariffs: tuple[Tariff, ...] = (),
           unwanted: dict[str, date] | None = None) -> list[Lead]:
    table = json.loads(RULE_PATH.read_text(encoding="utf-8"))
    effective = date.fromisoformat(table["source"]["effective_from"])
    rules = {item["kind"]: item for item in table["cases"]}
    # A claim can arise in the last days of a statement and surface months later, so the
    # cut-off is the as-of date, not the end of the statement's coverage.
    cutoff = as_of
    reversals: dict[str, list[Transaction]] = defaultdict(list)
    compensation: dict[str, int] = defaultdict(int)
    for row in statement.rows:
        if row.date > cutoff or row.status != "posted":
            continue
        if row.direction == "reversal":
            reversals[row.reverses_row].append(row)
        elif row.direction == "compensation":
            compensation[row.reverses_row] += row.amount_paise

    duplicate_groups: dict[tuple, list[Transaction]] = defaultdict(list)
    fee_groups: dict[tuple, list[Transaction]] = defaultdict(list)
    leads: list[Lead] = []
    for row in statement.rows:
        if row.direction != "debit" or row.date > cutoff:
            continue
        credits = sorted(reversals[row.row_id], key=lambda r: (r.date, r.row_id))
        outstanding = max(0, row.amount_paise - sum(r.amount_paise for r in credits))
        if row.status == "failed" and row.domestic and row.date >= effective:
            rule = rules.get(row.rail)
            # The evidence phrase is corroboration, not a precondition: the circular sets a
            # deadline for a failed payment, and says nothing about what a statement prints.
            if rule:
                deadline = row.date + timedelta(days=rule["days"])
                settled_date = None
                covered = 0
                for credit in credits:
                    covered += credit.amount_paise
                    if covered >= row.amount_paise:
                        settled_date = credit.date
                        break
                delay = max(0, ((settled_date or cutoff) - deadline).days)
                owed = delay * rule["daily_compensation_paise"]
                unpaid = max(0, owed - compensation.get(row.row_id, 0))
                if delay and (outstanding or unpaid):
                    estimate = unpaid or None
                    leads.append(Lead("delayed_upi", row.row_id, tuple(r.row_id for r in credits), rule["id"],
                                      "Synthetic evidence indicates a late or outstanding reversal; recipient and outstanding compensation are not established.",
                                      outstanding, estimate, deadline))
        if row.status != "posted" or not outstanding:
            continue
        if row.rail in {"upi_merchant", "upi_transfer"} and row.reference and row.merchant_code and not credits:
            # The rail is not part of the key: one payment can be recorded on two rails.
            duplicate_groups[(row.date, row.reference, row.merchant_code)].append(row)
        if row.rail == "bank_fee" and row.fee_code:
            fee_groups[(row.date, row.fee_code)].append(row)
        statement_flags = {}
        for other in statement.rows:
            if other.mandate_code and other.mandate_flagged_on:
                known = statement_flags.get(other.mandate_code)
                statement_flags[other.mandate_code] = other.mandate_flagged_on if known is None else min(known, other.mandate_flagged_on)
        flagged_on = (unwanted or {}).get(row.mandate_code) or statement_flags.get(row.mandate_code)
        if row.rail == "upi_autopay" and flagged_on is not None and flagged_on < row.date:
            leads.append(Lead("unwanted_autopay", row.row_id, tuple(r.row_id for r in credits), "FIXTURE-UNWANTED",
                              "Debit after the fixture user marked this mandate unwanted; the debit is what was taken, revocation is not established.",
                              outstanding))
    for rows in duplicate_groups.values():
        ordered = sorted(rows, key=lambda row: (row.amount_paise, row.row_id))
        cluster: list[Transaction] = []
        for row in ordered:
            if cluster and row.amount_paise - cluster[0].amount_paise > DUPLICATE_TOLERANCE_PAISE:
                leads.extend(_duplicate_leads(cluster))
                cluster = []
            cluster.append(row)
        leads.extend(_duplicate_leads(cluster))
    for (day, code), rows in fee_groups.items():
        matching = [t for t in tariffs if t.code == code and t.start <= day <= t.end]
        if len(matching) != 1:
            continue
        charged = sum(row.amount_paise for row in rows)
        if charged > matching[0].allowed_paise:
            ordered = sorted(rows, key=lambda row: row.row_id)
            # One charge can be split across rows, so the group is the unit of the claim and
            # the first row carries it; the other rows are evidence that it was split.
            leads.append(Lead("fee_mismatch", ordered[0].row_id, tuple(r.row_id for r in ordered[1:]),
                              "FIXTURE-TARIFF",
                              "Charges on this date exceed the fictional tariff in total; check the real schedule and applicability.",
                              charged - matching[0].allowed_paise))
    return sorted(leads, key=lambda item: (item.kind, item.row_id))
