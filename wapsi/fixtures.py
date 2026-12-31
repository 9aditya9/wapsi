"""Synthetic scenarios and independent planted tags; never reads real data."""
from __future__ import annotations

import csv
import io
import json
from datetime import date, timedelta
from pathlib import Path

from .statement import BANNER, HEADER

DAY = date(2026, 11, 1)
CUTOFF = DAY + timedelta(days=12)
TARIFFS = [{"code": "FEE_MONTHLY", "start": DAY.isoformat(), "end": CUTOFF.isoformat(), "allowed_paise": 2000}]
UNWANTED = {"MANDATE_LABS": (DAY + timedelta(days=2)).isoformat()}


def fixture(index: int, kind: str) -> tuple[str, list[dict[str, str]]]:
    """Each labelled issue is chosen by scenario, not by the detector."""
    rows: list[list[str]] = []
    labels: list[dict[str, str]] = []

    def row(*, plus=0, direction="debit", rail="upi_merchant", status="posted", amount=7800,
            ref="", merchant="SHOP_LABS", fee="", mandate="", link="", domestic="yes", evidence=""):
        key = f"R{len(rows)+1:04d}"
        rows.append([key, (DAY + timedelta(days=plus)).isoformat(), direction, rail, status,
                     str(amount), ref, merchant, fee, mandate, link, domestic, evidence, "fixture-person@synthetic"])
        return key

    row(plus=1, ref=f"DEMO-BASE-{index}")
    if kind == "delayed_upi":
        rail = ("upi_transfer", "upi_merchant")[index % 2]
        evidence = {"upi_transfer": "beneficiary_not_credited", "upi_merchant": "merchant_confirmation_not_received"}[rail]
        target = row(status="failed", rail=rail, evidence=evidence, ref=f"DEMO-LATE-{index}")
        if index % 3 == 1:
            row(direction="reversal", plus=8, rail=rail, link=target)
        if index % 3 == 2:
            row(direction="reversal", plus=2, rail=rail, amount=3000, link=target)
        labels.append({"kind": kind, "row_id": target})
    elif kind == "duplicate_debit":
        row(ref=f"DEMO-DUP-{index}")
        target = row(ref=f"DEMO-DUP-{index}")
        labels.append({"kind": kind, "row_id": target})
    elif kind == "fee_mismatch":
        target = row(plus=4, rail="bank_fee", amount=2001 + (index * 70), fee="FEE_MONTHLY")
        labels.append({"kind": kind, "row_id": target})
    elif kind == "unwanted_autopay":
        target = row(plus=7, rail="upi_autopay", mandate="MANDATE_LABS", amount=3201 + index)
        labels.append({"kind": kind, "row_id": target})
    elif kind != "clean":
        raise ValueError("Unknown synthetic scenario")

    # Boundary controls, even in positive fixtures.
    on_time = row(plus=2, rail="upi_transfer", status="failed", evidence="beneficiary_not_credited")
    row(plus=3, rail="upi_transfer", direction="reversal", link=on_time)
    row(rail="upi_transfer", status="failed", evidence="beneficiary_not_credited", domestic="no")
    row(plus=12, rail="upi_transfer", status="failed", evidence="beneficiary_not_credited")
    # Inside its deadline, so it is a control rather than a claim: the evidence phrase is
    # no longer what keeps a failed payment quiet.
    row(plus=11, status="failed", rail="upi_merchant", evidence="")
    # Same reference and merchant, but well outside the duplicate tolerance: a control,
    # not a second leg. The tolerance is a rupee, so this sits at five.
    row(ref=f"DEMO-BASE-{index}", plus=1, amount=8400)
    # A refunded fee of a different code, so it cannot join a planted fee group.
    refunded = row(plus=4, rail="bank_fee", amount=4000, fee="FEE_REFUND")
    row(plus=5, rail="bank_fee", direction="reversal", link=refunded, amount=4000)
    row(plus=7, rail="bank_fee", amount=2000, fee="FEE_MONTHLY")
    row(plus=7, rail="bank_fee", amount=8000, fee="FEE_UNKNOWN")
    row(plus=2, rail="upi_autopay", mandate="MANDATE_LABS")
    row(plus=5, rail="upi_autopay", mandate="MANDATE_OTHER")
    out = io.StringIO()
    out.write(f"{BANNER}\nHolder: Synthetic Person\nAccount: SYNTHETIC-000-20\n")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    out.write(f"Coverage: {DAY} to {CUTOFF}\n")
    writer.writerows(rows)
    out.write("END OF SYNTHETIC STATEMENT\n")
    return out.getvalue(), labels


# A statement from before the others, so the demo contains a case whose Ombudsman window has
# already closed at the cutoff. Without it every case sits inside its window and the dashboard
# can only describe an escalation instead of showing one.
#
# It is a statement of its own rather than a shifted copy of an existing one, and that is
# measured, not assumed: moving one delayed-UPI statement 45 days earlier turned its boundary
# controls into alerts - precision fell from 1.0 to 0.75 with two false positives - because those
# controls are calibrated against the cutoff. A separate statement leaves the rest of the set
# exactly as it was, and this one carries no controls to miscalibrate.
PAST_WINDOW_DAY = DAY - timedelta(days=45)


def past_window_statement() -> tuple[str, list[dict[str, str]]]:
    """One failed transfer from 45 days before DAY: its 30-day window closed before the cutoff."""
    key = "R0001"
    row = [key, PAST_WINDOW_DAY.isoformat(), "debit", "upi_transfer", "failed", "7800",
           "DEMO-PAST-WINDOW", "SHOP_LABS", "", "", "", "yes", "beneficiary_not_credited",
           "fixture-person@synthetic"]
    out = io.StringIO()
    out.write(f"{BANNER}\nHolder: Synthetic Person\nAccount: SYNTHETIC-000-20\n")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADER)
    out.write(f"Coverage: {PAST_WINDOW_DAY} to {CUTOFF}\n")
    writer.writerow(row)
    out.write("END OF SYNTHETIC STATEMENT\n")
    return out.getvalue(), [{"kind": "delayed_upi", "row_id": key}]


def make_pdf(text: str) -> bytes:
    """Render this fixture as a single fixed-layout PDF with selectable text."""
    def escape(line: str) -> str:
        return line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    body = ("BT /F1 7 Tf 12 TL 30 555 Td\n" + "\n".join(
        f"({escape(line)}) Tj T*" for line in text.splitlines()) + "\nET").encode("ascii")
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 940 590] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Courier >>",
               f"<< /Length {len(body)} >>\nstream\n".encode() + body + b"\nendstream"]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend(f"{i} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(pdf)
    pdf.extend(b"xref\n0 6\n0000000000 65535 f \n")
    pdf.extend("".join(f"{offset:010d} 00000 n \n" for offset in offsets).encode())
    pdf.extend(f"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(pdf)


def generate(destination: Path, *, copies: int = 6) -> Path:
    if copies < 1 or copies > 100:
        raise ValueError("copies must be between 1 and 100")
    destination.mkdir(parents=True, exist_ok=False)
    records = []
    for group in ("delayed_upi", "duplicate_debit", "fee_mismatch", "unwanted_autopay", "clean"):
        for i in range(copies):
            stem = f"{group}-{i:03d}"
            text, labels = fixture(i, group)
            (destination / f"{stem}.txt").write_text(text, encoding="ascii")
            if i == 0:
                (destination / f"{stem}.pdf").write_bytes(make_pdf(text))
            records.append({"file": f"{stem}.txt", "group": group, "labels": labels})
    text, labels = past_window_statement()
    (destination / "past-window-000.txt").write_text(text, encoding="ascii")
    records.append({"file": "past-window-000.txt", "group": "delayed_upi", "labels": labels})
    manifest = destination / "labels.json"
    manifest.write_text(json.dumps({"as_of": CUTOFF.isoformat(), "tariffs": TARIFFS,
                                    "unwanted": UNWANTED, "statements": records}, indent=2) + "\n")
    return manifest
