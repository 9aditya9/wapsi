"""A second synthetic set, written from the rule table and the docs, not from the detectors.

Every statement here is a look-alike: it resembles an issue the detectors look for
and must not flag. Nothing in this module imports the detectors or the first
fixture generator, so a detector cannot be tuned to it by accident.
"""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta
from pathlib import Path

from .statement import BANNER, HEADER

RULES = Path(__file__).resolve().parents[1] / "rules" / "upi-tat.json"
DAY = date(2026, 11, 1)
SPAN = 12

# Tariff and unwanted-mandate fixtures are inputs to the scenario, not to a detector.
TARIFF_CODE = "FEE_MONTHLY"
TARIFF_PAISE = 2000
MANDATE = "MANDATE_LABS"


def rule(kind: str) -> dict:
    table = json.loads(RULES.read_text(encoding="utf-8"))
    return next(item for item in table["cases"] if item["kind"] == kind)


def _rows() -> list[list[str]]:
    return []


def _row(rows, *, plus=0, direction="debit", rail="upi_merchant", status="posted", amount=7800,
         ref="", merchant="SHOP_LABS", fee="", mandate="", link="", domestic="yes", evidence=""):
    key = f"R{len(rows)+1:04d}"
    rows.append([key, (DAY + timedelta(days=plus)).isoformat(), direction, rail, status, str(amount),
                 ref, merchant, fee, mandate, link, domestic, evidence, "lookalike@synthetic"])
    return key


def variants() -> list[dict]:
    """Each variant names the detector it is built to fool and the rows that should not flag."""
    out: list[dict] = []

    def add(name, targets, why, rows, as_of, *, tariffs=(), unwanted=None, expect=0):
        out.append({"name": name, "targets": targets, "why": why, "rows": rows,
                    "as_of": DAY + timedelta(days=as_of), "tariffs": list(tariffs),
                    "unwanted": dict(unwanted or {}), "expect": expect})

    # 1. Same amount on consecutive days, different reference and merchant.
    rows = _rows()
    _row(rows, plus=1, amount=7800, ref="LOOK-A-1", merchant="SHOP_LABS")
    _row(rows, plus=2, amount=7800, ref="LOOK-A-2", merchant="SHOP_CAFE")
    add("same_amount_next_day", "duplicate_debit",
        "two debits of one amount, different reference and merchant", rows, SPAN)

    # 2. Same amount, same day, same merchant, different reference.
    rows = _rows()
    _row(rows, plus=1, amount=5000, ref="LOOK-B-1", merchant="SHOP_LABS")
    _row(rows, plus=1, amount=5000, ref="LOOK-B-2", merchant="SHOP_LABS")
    add("same_amount_same_day_new_reference", "duplicate_debit",
        "amounts match but the reference does not", rows, SPAN)

    # 3. A charge exactly at the fictional tariff.
    rows = _rows()
    _row(rows, plus=1, rail="bank_fee", amount=TARIFF_PAISE, fee=TARIFF_CODE, merchant="", ref="")
    add("fee_exactly_at_tariff", "fee_mismatch",
        "the charge equals the allowed amount, so nothing is excess", rows, SPAN,
        tariffs=[{"code": TARIFF_CODE, "start": DAY.isoformat(), "end": (DAY + timedelta(days=SPAN)).isoformat(),
                  "allowed_paise": TARIFF_PAISE}])

    # 4. A charge below the tariff.
    rows = _rows()
    _row(rows, plus=1, rail="bank_fee", amount=TARIFF_PAISE - 500, fee=TARIFF_CODE, merchant="", ref="")
    add("fee_below_tariff", "fee_mismatch", "below the allowed amount", rows, SPAN,
        tariffs=[{"code": TARIFF_CODE, "start": DAY.isoformat(), "end": (DAY + timedelta(days=SPAN)).isoformat(),
                  "allowed_paise": TARIFF_PAISE}])

    # 5. A merchant payment reversed on T+1, which is inside its T+5 deadline.
    merchant = rule("upi_merchant")
    rows = _rows()
    target = _row(rows, plus=1, rail="upi_merchant", status="failed", ref="LOOK-C-1",
                  evidence="merchant_confirmation_not_received")
    _row(rows, plus=1 + 1, rail="upi_merchant", direction="reversal", ref="", merchant="", link=target)
    add("reversal_on_t1_against_t5_rule", "delayed_upi",
        f"reversed inside the {merchant['days']}-day deadline for a merchant payment", rows, 1 + 1)

    # 6. A merchant payment reversed on the deadline day itself.
    rows = _rows()
    target = _row(rows, plus=1, rail="upi_merchant", status="failed", ref="LOOK-D-1",
                  evidence="merchant_confirmation_not_received")
    _row(rows, plus=1 + merchant["days"], rail="upi_merchant", direction="reversal", ref="", merchant="",
         link=target)
    add("reversal_on_the_deadline_day", "delayed_upi",
        "the deadline is the last day on which a reversal is still on time", rows, 1 + merchant["days"])

    # 7. A partial reversal that lands on the deadline day.
    transfer = rule("upi_transfer")
    rows = _rows()
    target = _row(rows, plus=1, rail="upi_transfer", status="failed", ref="LOOK-E-1",
                  evidence="beneficiary_not_credited")
    _row(rows, plus=1 + transfer["days"], rail="upi_transfer", direction="reversal", amount=3000, ref="",
         merchant="", link=target)
    add("partial_reversal_on_the_deadline_day", "delayed_upi",
        "money is still owed, but nothing is late yet", rows, 1 + transfer["days"])

    # 8. A full reversal after the deadline with compensation already credited.
    rows = _rows()
    target = _row(rows, plus=1, rail="upi_transfer", status="failed", ref="LOOK-F-1",
                  evidence="beneficiary_not_credited")
    late = 1 + transfer["days"] + 2
    _row(rows, plus=late, rail="upi_transfer", direction="reversal", ref="", merchant="", link=target)
    _row(rows, plus=late, rail="upi_transfer", direction="compensation",
         amount=2 * transfer["daily_compensation_paise"], ref="", merchant="", link=target)
    add("reversal_and_compensation_already_paid", "delayed_upi",
        "late, but the account was already made whole", rows, late)

    # 9. A mandate marked unwanted after the debit.
    rows = _rows()
    _row(rows, plus=3, rail="upi_autopay", amount=29900, ref="LOOK-G-1", merchant="SHOP_STREAM",
         mandate=MANDATE)
    add("mandate_flagged_after_the_debit", "unwanted_autopay",
        "the user flagged it two days after the debit, so this debit was not unwanted", rows, SPAN,
        unwanted={MANDATE: (DAY + timedelta(days=5)).isoformat()})

    # 10. An autopay debit with no mandate code at all.
    rows = _rows()
    _row(rows, plus=3, rail="upi_autopay", amount=29900, ref="LOOK-H-1", merchant="SHOP_STREAM")
    add("autopay_without_a_mandate_code", "unwanted_autopay",
        "there is no mandate to have been flagged", rows, SPAN,
        unwanted={MANDATE: DAY.isoformat()})

    # 11. A failed transfer on a non-domestic rail, past its deadline.
    rows = _rows()
    _row(rows, plus=1, rail="upi_transfer", status="failed", ref="LOOK-I-1", domestic="no",
         evidence="beneficiary_not_credited")
    add("international_failed_transfer", "delayed_upi",
        "the circular's deadlines cover domestic transactions", rows, 1 + transfer["days"] + 3)

    # 12. A failed transfer carrying the merchant evidence, not the transfer evidence.
    rows = _rows()
    _row(rows, plus=1, rail="upi_transfer", status="failed", ref="LOOK-J-1",
         evidence="merchant_confirmation_not_received")
    add("transfer_with_the_other_rail_evidence", "delayed_upi",
        "the evidence does not match the rail, but the payment is still late: one lead is correct "
        "now that evidence is corroboration rather than a precondition",
        rows, 1 + transfer["days"] + 3, expect=1)

    # 13. A reversal that points at a different row than the failed debit.
    rows = _rows()
    _row(rows, plus=1, rail="upi_transfer", status="failed", ref="LOOK-K-1",
         evidence="beneficiary_not_credited")
    other = _row(rows, plus=2, rail="upi_transfer", amount=100, ref="LOOK-K-2")
    _row(rows, plus=3, rail="upi_transfer", direction="reversal", ref="", merchant="", link=other)
    add("reversal_of_a_different_row", "delayed_upi",
        "the credit exists but settles another transaction, so this debit is still owed: one lead is correct",
        rows, 1 + transfer["days"] + 3, expect=1)

    # 14. A duplicate-looking pair where the second row is a reversal of the first.
    rows = _rows()
    first = _row(rows, plus=1, amount=4500, ref="LOOK-L-1", merchant="SHOP_LABS")
    _row(rows, plus=2, direction="reversal", amount=4500, ref="", merchant="", link=first)
    add("reversal_looks_like_a_second_debit", "duplicate_debit",
        "the second row is the money coming back", rows, SPAN)

    # 15. A busy statement that stacks several look-alikes on top of each other.
    rows = _rows()
    _row(rows, plus=1, rail="bank_fee", amount=TARIFF_PAISE, fee=TARIFF_CODE, merchant="", ref="")
    _row(rows, plus=1, amount=7800, ref="LOOK-M-1", merchant="SHOP_LABS")
    _row(rows, plus=1, amount=7800, ref="LOOK-M-2", merchant="SHOP_CAFE")
    _row(rows, plus=2, rail="upi_autopay", amount=29900, ref="LOOK-M-3", merchant="SHOP_STREAM", mandate=MANDATE)
    target = _row(rows, plus=3, rail="upi_merchant", status="failed", ref="LOOK-M-4",
                  evidence="merchant_confirmation_not_received")
    _row(rows, plus=5, rail="upi_merchant", direction="reversal", ref="", merchant="", link=target)
    late_target = _row(rows, plus=4, rail="upi_transfer", status="failed", ref="LOOK-M-5",
                       evidence="beneficiary_not_credited")
    _row(rows, plus=5, rail="upi_transfer", direction="reversal", amount=3000, ref="", merchant="",
         link=late_target)
    _row(rows, plus=6, rail="bank_fee", amount=TARIFF_PAISE, fee=TARIFF_CODE, merchant="", ref="")
    add("busy_statement_of_lookalikes", "all four",
        "every row here is a near miss, stacked so grouping and deadlines have to stay honest", rows, 5,
        tariffs=[{"code": TARIFF_CODE, "start": DAY.isoformat(), "end": (DAY + timedelta(days=SPAN)).isoformat(),
                  "allowed_paise": TARIFF_PAISE}],
        unwanted={MANDATE: (DAY + timedelta(days=3)).isoformat()})

    return out


def render(variant: dict) -> str:
    lines = [BANNER, "Holder: lookalike", "Account: synthetic", ",".join(HEADER),
             f"Coverage: {DAY.isoformat()} to {(DAY + timedelta(days=SPAN)).isoformat()}"]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerows(variant["rows"])
    lines.append(buffer.getvalue().rstrip("\n"))
    lines.append("END OF SYNTHETIC STATEMENT")
    return "\n".join(lines) + "\n"
