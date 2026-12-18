"""Read the fixed synthetic CSV/PDF-export text layout, never a live statement."""
from __future__ import annotations

import csv
import re
import subprocess
from dataclasses import dataclass
from datetime import date
from pathlib import Path

HEADER = (
    "row_id,date,direction,rail,status,amount_paise,reference,merchant_code,fee_code,"
    "mandate_code,reverses_row,domestic,evidence,upi_id"
).split(",")
BANNER = "WAPSI SYNTHETIC STATEMENT V1"
DIRECTIONS = {"debit", "reversal", "compensation"}
RAILS = {"upi_transfer", "upi_merchant", "upi_autopay", "bank_fee", "other"}
STATUSES = {"posted", "failed", "pending"}
EVIDENCE = {"", "beneficiary_not_credited", "merchant_confirmation_not_received"}
MAX_BYTES = 2_000_000


class LayoutError(ValueError):
    """Unrecognized or inconsistent layout; do not expose input values."""


@dataclass(frozen=True)
class Transaction:
    row_id: str
    date: date
    direction: str
    rail: str
    status: str
    amount_paise: int
    reference: str
    merchant_code: str
    fee_code: str
    mandate_code: str
    reverses_row: str
    domestic: bool
    evidence: str


@dataclass(frozen=True)
class Statement:
    coverage_start: date
    coverage_end: date
    rows: tuple[Transaction, ...]


def parse_text(text: str) -> Statement:
    lines = [line.strip() for line in text.replace("\f", "\n").splitlines() if line.strip()]
    if len(lines) < 6 or lines[0] != BANNER or lines[3].split(",") != HEADER:
        raise LayoutError("Unsupported statement layout")
    if not lines[1].startswith("Holder: ") or not lines[2].startswith("Account: "):
        raise LayoutError("Missing synthetic statement header")
    m = re.fullmatch(r"Coverage: (\d{4}-\d{2}-\d{2}) to (\d{4}-\d{2}-\d{2})", lines[4])
    if not m:
        raise LayoutError("Missing statement coverage dates")
    try:
        start, end = (date.fromisoformat(s) for s in m.groups())
    except ValueError:
        raise LayoutError("Invalid statement coverage dates") from None
    if start > end:
        raise LayoutError("Invalid statement coverage order")
    if lines[-1] != "END OF SYNTHETIC STATEMENT" or len(lines) > 10_006:
        raise LayoutError("Missing statement terminator or too many records")
    rows: list[Transaction] = []
    references: dict[str, str] = {}
    seen: set[str] = set()
    for lineno, parts in enumerate(csv.reader(lines[5:-1]), 6):
        try:
            if len(parts) != len(HEADER):
                raise ValueError
            x = dict(zip(HEADER, parts, strict=True))
            row_id = x["row_id"]
            day = date.fromisoformat(x["date"])
            amount = x["amount_paise"]
            if not re.fullmatch(r"R[0-9]{4,8}", row_id) or row_id in seen:
                raise ValueError
            if not start <= day <= end or not re.fullmatch(r"[1-9][0-9]{0,11}", amount):
                raise ValueError
            if (x["direction"] not in DIRECTIONS or x["rail"] not in RAILS or
                x["status"] not in STATUSES or x["domestic"] not in {"yes", "no"} or x["evidence"] not in EVIDENCE):
                raise ValueError
            for name in ("merchant_code", "fee_code", "mandate_code"):
                if not re.fullmatch(r"[A-Z0-9_-]{0,28}", x[name]):
                    raise ValueError
            # Only synthetic fixture codes enter policy matching or downstream evidence.
            if (x["merchant_code"] and not x["merchant_code"].startswith("SHOP_")) or (
                x["fee_code"] and not x["fee_code"].startswith("FEE_")) or (
                x["mandate_code"] and not x["mandate_code"].startswith("MANDATE_")):
                raise ValueError
            raw_ref = x["reference"]
            if len(raw_ref) > 70 or any(ord(c) < 32 for c in raw_ref):
                raise ValueError
            normalized = raw_ref.strip().upper()
            alias = references.setdefault(normalized, f"REF-{len(references)+1:04d}") if normalized else ""
            reversal = x["reverses_row"]
            if reversal and not re.fullmatch(r"R[0-9]{4,8}", reversal):
                raise ValueError
            if (x["direction"] != "debit") != bool(reversal):
                raise ValueError
            seen.add(row_id)
            rows.append(Transaction(row_id, day, x["direction"], x["rail"], x["status"], int(amount),
                                    alias, x["merchant_code"], x["fee_code"], x["mandate_code"], reversal,
                                    x["domestic"] == "yes", x["evidence"]))
        except (ValueError, KeyError):
            raise LayoutError(f"Invalid synthetic transaction at logical line {lineno}") from None
    index = {row.row_id: row for row in rows}
    for row in rows:
        if row.reverses_row:
            parent = index.get(row.reverses_row)
            if parent is None or parent.direction != "debit" or parent.date > row.date or parent.rail != row.rail:
                raise LayoutError("Invalid linked reversal or compensation row")
    return Statement(start, end, tuple(rows))


def load_statement(path: Path) -> Statement:
    if not path.is_file() or path.stat().st_size > MAX_BYTES:
        raise LayoutError("Statement is missing or exceeds the synthetic fixture limit")
    if path.suffix.lower() == ".pdf":
        try:
            try:
                text = subprocess.run(["pdftotext", "-raw", str(path.resolve()), "-"],
                                      check=True, capture_output=True, text=True, timeout=8).stdout
            except FileNotFoundError:
                from pypdf import PdfReader
                from pypdf.errors import PyPdfError
                try:
                    pages = PdfReader(path, strict=True).pages
                    if len(pages) != 1:
                        raise LayoutError("Only the single-page synthetic PDF layout is supported")
                    text = pages[0].extract_text()
                except PyPdfError:
                    raise LayoutError("Invalid synthetic PDF") from None
        except (ImportError, OSError, subprocess.SubprocessError, UnicodeError, ValueError):
            raise LayoutError("Unsupported synthetic PDF or missing PDF extractor") from None
        if len(text) > MAX_BYTES:
            raise LayoutError("Extracted statement exceeds the synthetic fixture limit")
    elif path.suffix.lower() in {".txt", ".csv"}:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            raise LayoutError("Could not read synthetic statement") from None
    else:
        raise LayoutError("Use the supported synthetic PDF or text export")
    return parse_text(text)
