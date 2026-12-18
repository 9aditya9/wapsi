"""Evidence leads, not eligibility determinations. All arithmetic is in paise."""
from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .statement import Statement, Transaction

KINDS = ("delayed_upi", "duplicate_debit", "fee_mismatch", "unwanted_autopay")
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


def detect(statement: Statement, as_of: date, *, tariffs: tuple[Tariff, ...] = (),
           unwanted: dict[str, date] | None = None) -> list[Lead]:
    table = json.loads(RULE_PATH.read_text(encoding="utf-8"))
    effective = date.fromisoformat(table["source"]["effective_from"])
    rules = {item["kind"]: item for item in table["cases"]}
    cutoff = min(as_of, statement.coverage_end)
    reversals: dict[str, list[Transaction]] = defaultdict(list)
    compensation: set[str] = set()
    for row in statement.rows:
        if row.date > cutoff or row.status != "posted":
            continue
        if row.direction == "reversal":
            reversals[row.reverses_row].append(row)
        elif row.direction == "compensation":
            compensation.add(row.reverses_row)

    duplicate_groups: dict[tuple, list[Transaction]] = defaultdict(list)
    leads: list[Lead] = []
    for row in statement.rows:
        if row.direction != "debit" or row.date > cutoff:
            continue
        credits = sorted(reversals[row.row_id], key=lambda r: (r.date, r.row_id))
        outstanding = max(0, row.amount_paise - sum(r.amount_paise for r in credits))
        if row.status == "failed" and row.domestic and row.date >= effective:
            rule = rules.get(row.rail)
            if rule and row.evidence == rule["evidence"]:
                deadline = row.date + timedelta(days=rule["days"])
                settled_date = None
                covered = 0
                for credit in credits:
                    covered += credit.amount_paise
                    if covered >= row.amount_paise:
                        settled_date = credit.date
                        break
                delay = max(0, ((settled_date or cutoff) - deadline).days)
                if delay and (outstanding or row.row_id not in compensation):
                    estimate = None if row.row_id in compensation else delay * rule["daily_compensation_paise"]
                    leads.append(Lead("delayed_upi", row.row_id, tuple(r.row_id for r in credits), rule["id"],
                                      "Synthetic evidence indicates a late or outstanding reversal; recipient and outstanding compensation are not established.",
                                      outstanding, estimate, deadline))
        if row.status != "posted" or not outstanding:
            continue
        if row.rail in {"upi_merchant", "upi_transfer"} and row.reference and row.merchant_code and not credits:
            duplicate_groups[(row.date, row.rail, row.reference, row.merchant_code, row.amount_paise)].append(row)
        if row.rail == "bank_fee" and row.fee_code:
            matching = [t for t in tariffs if t.code == row.fee_code and t.start <= row.date <= t.end]
            if len(matching) == 1 and outstanding > matching[0].allowed_paise:
                leads.append(Lead("fee_mismatch", row.row_id, tuple(r.row_id for r in credits), "FIXTURE-TARIFF",
                                  "Charge exceeds the fictional tariff; check the real schedule and applicability.",
                                  outstanding - matching[0].allowed_paise))
        flagged_on = (unwanted or {}).get(row.mandate_code)
        if row.rail == "upi_autopay" and flagged_on is not None and flagged_on < row.date:
            leads.append(Lead("unwanted_autopay", row.row_id, tuple(r.row_id for r in credits), "FIXTURE-UNWANTED",
                              "Debit after the fixture user marked this mandate unwanted; revocation and entitlement are not established."))
    for rows in duplicate_groups.values():
        ordered = sorted(rows, key=lambda row: row.row_id)
        if len(ordered) >= 2:
            first, *others = ordered
            for row in others:
                leads.append(Lead("duplicate_debit", row.row_id, (first.row_id,), "FIXTURE-DUPLICATE",
                                  "Multiple posted debits share the same reference and amount; verify with the provider.", row.amount_paise))
    return sorted(leads, key=lambda item: (item.kind, item.row_id))
