"""Positive cases written the way a statement looks, not the way the detectors read.

Ten statements that each contain one real issue. The surface detail is varied on
purpose: a status in capitals, an evidence phrase in plain English, a fee code
without its prefix, a reference with a slash in it, a duplicate that differs by
one rupee. Nothing here is written from the detector's constants; the labels say
what is true about each statement, and the scorer reports what the pipeline did.
"""
from __future__ import annotations

import csv
import io
from datetime import date, timedelta

from .statement import BANNER, HEADER

DAY = date(2026, 11, 1)
SPAN = 14
AS_OF = DAY + timedelta(days=SPAN)


def _render(rows: list[list[str]]) -> str:
    lines = [BANNER, "Holder: R. Sharma", "Account: 50100234567890", ",".join(HEADER),
             f"Coverage: {DAY.isoformat()} to {AS_OF.isoformat()}"]
    buffer = io.StringIO()
    csv.writer(buffer, lineterminator="\n").writerows(rows)
    lines.append(buffer.getvalue().rstrip("\n"))
    lines.append("END OF SYNTHETIC STATEMENT")
    return "\n".join(lines) + "\n"


def _row(rows, *, plus=0, direction="debit", rail="upi_merchant", status="posted", amount=7800,
         ref="", merchant="SHOP_LABS", fee="", mandate="", link="", domestic="yes", evidence=""):
    key = f"R{len(rows)+1:04d}"
    rows.append([key, (DAY + timedelta(days=plus)).isoformat(), direction, rail, status, str(amount),
                 ref, merchant, fee, mandate, link, domestic, evidence, "priya.s@synthetic"])
    return key


def cases() -> list[dict]:
    out: list[dict] = []

    def add(name, truth, rows, note, *, control=False):
        out.append({"name": name, "truth": truth, "text": _render(rows), "note": note, "control": control})

    # 1. The bank writes the status in capitals.
    rows = []
    _row(rows, plus=1, rail="upi_transfer", status="FAILED", ref="S/8891", evidence="beneficiary_not_credited")
    add("status_in_capitals", "delayed_upi on R0001",
        rows, "banks print FAILED, not failed")

    # 2. The evidence is a sentence rather than a token.
    rows = []
    _row(rows, plus=1, rail="upi_transfer", status="failed", ref="S/8892",
         evidence="beneficiary account not credited")
    add("evidence_as_a_phrase", "delayed_upi on R0001",
        rows, "the same fact, written the way a statement writes it")

    # 3. A fee code with no prefix.
    rows = []
    _row(rows, plus=1, rail="bank_fee", amount=5900, fee="MNTFEE", merchant="", ref="")
    add("fee_code_without_prefix", "fee_mismatch on R0001",
        rows, "the schedule calls it MNTFEE, not FEE_MONTHLY")

    # 4. A merchant name, not a fixture code.
    rows = []
    _row(rows, plus=1, amount=7800, ref="S/8893", merchant="ACME STORE")
    add("merchant_name_not_a_code", "clean statement, no issue",
        rows, "real statements carry names, and this one is a control", control=True)

    # 5. A rail the fixture vocabulary does not have.
    rows = []
    _row(rows, plus=1, rail="upi", status="failed", ref="S/8894", evidence="beneficiary_not_credited")
    add("rail_named_upi", "delayed_upi on R0001",
        rows, "a statement says UPI, not upi_transfer")

    # 6. A reference with a slash and a space in it.
    rows = []
    first = _row(rows, plus=1, amount=4500, ref="UPI/2026/8891 A", merchant="SHOP_LABS")
    _row(rows, plus=1, amount=4500, ref="UPI/2026/8891 A", merchant="SHOP_LABS")
    add("duplicate_with_a_slashed_reference", f"duplicate_debit on R0002 (and R0001 as its pair)",
        rows, "two legs, one reference written the way a bank writes it")

    # 7. A merchant payment whose confirmation arrived late rather than never.
    rows = []
    target = _row(rows, plus=1, rail="upi_merchant", status="failed", ref="S/8895",
                  evidence="merchant_confirmation_not_received")
    _row(rows, plus=9, rail="upi_merchant", direction="reversal", ref="", merchant="", link=target)
    add("confirmation_arrived_late", "delayed_upi on R0001",
        rows, "reversed on T+8 against a T+5 rule")

    # 8. Two legs of a duplicate that differ by one rupee.
    rows = []
    _row(rows, plus=1, amount=7800, ref="S/8896", merchant="SHOP_LABS")
    _row(rows, plus=1, amount=7900, ref="S/8896", merchant="SHOP_LABS")
    add("duplicate_off_by_one_rupee", "duplicate_debit on R0002",
        rows, "a rupee of difference between the two legs")

    # 9. A monthly fee split across two rows.
    rows = []
    _row(rows, plus=1, rail="bank_fee", amount=1200, fee="FEE_MONTHLY", merchant="", ref="")
    _row(rows, plus=1, rail="bank_fee", amount=1200, fee="FEE_MONTHLY", merchant="", ref="")
    add("fee_split_across_two_rows", "fee_mismatch on the pair",
        rows, "2400 charged against a 2000 schedule, in two rows of 1200")

    # 10. A duplicate spread across two rails.
    rows = []
    _row(rows, plus=1, rail="upi_transfer", amount=1500, ref="S/8897", merchant="SHOP_LABS")
    _row(rows, plus=1, rail="upi_merchant", amount=1500, ref="S/8897", merchant="SHOP_LABS")
    add("duplicate_across_two_rails", "duplicate_debit on R0002",
        rows, "the same payment recorded once as a transfer and once as a merchant payment")

    return out
