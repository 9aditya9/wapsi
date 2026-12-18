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

# Statements print these fields the way a bank prints them, not the way the fixtures write them.
STATUS_ALIASES = {"posted": "posted", "success": "posted", "successful": "posted", "completed": "posted",
                  "failed": "failed", "failure": "failed", "unsuccessful": "failed", "declined": "failed",
                  "pending": "pending", "processing": "pending", "in progress": "pending"}
RAIL_ALIASES = {"upi transfer": "upi_transfer", "upi_transfer": "upi_transfer", "imps": "other", "neft": "other",
                "rtgs": "other", "card": "other", "atm": "other", "pos": "other",
                "upi merchant": "upi_merchant", "upi_merchant": "upi_merchant",
                "upi autopay": "upi_autopay", "upi mandate": "upi_autopay", "upi_autopay": "upi_autopay",
                "fee": "bank_fee", "fees": "bank_fee", "charges": "bank_fee", "bank fee": "bank_fee",
                "bank charges": "bank_fee", "service charge": "bank_fee", "service charges": "bank_fee",
                "bank_fee": "bank_fee", "other": "other"}
# A statement says UPI; the evidence is what tells a transfer from a merchant payment.
RAIL_FAMILIES = {"upi"}
FAMILY_BY_EVIDENCE = {"beneficiary_not_credited": "upi_transfer",
                      "merchant_confirmation_not_received": "upi_merchant"}
EVIDENCE_PHRASES = {
    "beneficiary_not_credited": (
        "beneficiary_not_credited", "beneficiary account not credited", "beneficiary not credited",
        "beneficiary account was not credited", "not credited to beneficiary", "amount not credited to beneficiary",
        "credit not received by beneficiary"),
    "merchant_confirmation_not_received": (
        "merchant_confirmation_not_received", "merchant confirmation not received",
        "confirmation not received at merchant", "confirmation not received at merchant location",
        "no confirmation from merchant", "merchant did not confirm", "confirmation pending at merchant"),
}
MERCHANT_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9 &._'/-]{0,39}")
CODE_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,27}")


def _phrase(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


DOMESTIC_TRUE = frozenset({"yes", "true", "y", "1"})
DOMESTIC_FALSE = frozenset({"no", "false", "n", "0"})


def canonical_domestic(value: str) -> bool:
    phrase = _phrase(value)
    if phrase in DOMESTIC_TRUE:
        return True
    if phrase in DOMESTIC_FALSE:
        return False
    raise ValueError


def canonical_status(value: str) -> str:
    status = STATUS_ALIASES.get(_phrase(value))
    if status is None:
        raise ValueError
    return status


def canonical_evidence(value: str) -> str:
    """Evidence is a remark field. Recognised phrases map to a canonical kind, anything else
    becomes "other": the text is dropped rather than echoed, and it never decides anything."""
    phrase = _phrase(value)
    if not phrase:
        return ""
    for canonical, forms in EVIDENCE_PHRASES.items():
        if phrase in {_phrase(form) for form in forms}:
            return canonical
    return "other"


def rail_from_merchant(merchant: str, status: str) -> str:
    """A statement prints UPI and says nothing else; the merchant field tells the two apart.

    An empty field is a person-to-person transfer. An MCC code or a brand name is a
    merchant payment. Anything that could be either is refused rather than guessed,
    because the deadline depends on the answer.
    """
    name = merchant.strip()
    if not name:
        return "upi_transfer"
    if re.fullmatch(r"MCC\d{4}", name, re.IGNORECASE):
        return "upi_merchant"
    if any(character.islower() for character in name):
        return "upi_transfer"
    if name.isupper() and len(name) >= 4:
        return "upi_merchant"
    if status == "failed":
        raise ValueError
    return "upi_transfer"


def canonical_rail(value: str, merchant: str, status: str, mandate: str = "") -> str:
    phrase = _phrase(value)
    if phrase in RAIL_FAMILIES:
        # A mandate code only exists for a mandate, so it settles the rail before the
        # merchant field gets a say.
        if mandate.strip():
            return "upi_autopay"
        return rail_from_merchant(merchant, status)
    rail = RAIL_ALIASES.get(phrase)
    if rail is None:
        raise ValueError
    return rail
MAX_BYTES = 2_000_000


class LayoutError(ValueError):
    """Unrecognized or inconsistent layout; do not expose input values."""


FLAG_DATE = re.compile(r"(\d{1,2})[- ]([A-Za-z]{3})[a-z]*[- ](\d{4})")
MONTHS = {name: number for number, name in enumerate(
    "jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}


def flagged_on(text: str) -> date | None:
    """A statement can carry the date the customer flagged a mandate, in free text."""
    lowered = text.casefold()
    if "flag" not in lowered and "unwanted" not in lowered:
        return None
    match = FLAG_DATE.search(text)
    if not match:
        return None
    month = MONTHS.get(match.group(2).casefold())
    if not month:
        return None
    try:
        return date(int(match.group(3)), month, int(match.group(1)))
    except ValueError:
        return None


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
    mandate_flagged_on: date | None = None


@dataclass(frozen=True)
class Statement:
    coverage_start: date
    coverage_end: date
    rows: tuple[Transaction, ...]


def parse_text(text: str) -> Statement:
    """Read either the enveloped fixture layout or a plain CSV with the same columns.

    A real bank export will never carry our banner, so the envelope is optional. What is
    not optional is the column set: an unknown layout is refused rather than guessed at.
    """
    lines = [line.strip() for line in text.replace("\f", "\n").splitlines() if line.strip()]
    if not lines:
        raise LayoutError("Empty statement")
    if any("\x00" in line for line in lines):
        raise LayoutError("Statement contains an unreadable byte sequence")
    enveloped = lines[0] == BANNER
    if enveloped:
        if len(lines) < 6 or lines[3].split(",") != HEADER:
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
        records = lines[5:-1]
    else:
        if lines[0].split(",") != HEADER:
            raise LayoutError("Unsupported statement layout")
        if len(lines) > 10_001:
            raise LayoutError("Too many records")
        start = end = None
        records = lines[1:]
    rows: list[Transaction] = []
    references: dict[str, str] = {}
    merchants: dict[str, str] = {}
    seen: set[str] = set()
    try:
        parsed = list(csv.reader(records))
    except csv.Error:
        raise LayoutError("Unreadable synthetic statement record") from None
    for lineno, parts in enumerate(parsed, 6):
        try:
            if len(parts) != len(HEADER):
                raise ValueError
            x = dict(zip(HEADER, parts, strict=True))
            row_id = x["row_id"]
            day = date.fromisoformat(x["date"])
            amount = x["amount_paise"]
            if not re.fullmatch(r"R[0-9]{4,8}", row_id) or row_id in seen:
                raise ValueError
            if (enveloped and not start <= day <= end) or not re.fullmatch(r"[1-9][0-9]{0,11}", amount):
                raise ValueError
            if x["direction"] not in DIRECTIONS:
                raise ValueError
            domestic = canonical_domestic(x["domestic"])
            status = canonical_status(x["status"])
            evidence = canonical_evidence(x["evidence"])
            rail = canonical_rail(x["rail"], x["merchant_code"], status, x["mandate_code"])
            if (x["fee_code"] and not CODE_PATTERN.fullmatch(x["fee_code"])) or (
                x["mandate_code"] and not CODE_PATTERN.fullmatch(x["mandate_code"])):
                raise ValueError
            # A merchant field can carry a name, so it is aliased rather than passed through.
            if x["merchant_code"] and not MERCHANT_PATTERN.fullmatch(x["merchant_code"]):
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
            merchant = merchants.setdefault(x["merchant_code"].strip().casefold(), f"MER-{len(merchants)+1:04d}") \
                if x["merchant_code"].strip() else ""
            rows.append(Transaction(row_id, day, x["direction"], rail, status, int(amount),
                                    alias, merchant, x["fee_code"].strip().upper(),
                                    x["mandate_code"].strip().upper(), reversal,
                                    domestic, evidence, flagged_on(x["evidence"])))
        except (ValueError, KeyError):
            raise LayoutError(f"Invalid synthetic transaction at logical line {lineno}") from None
    if not enveloped:
        if not rows:
            raise LayoutError("Statement has no transactions")
        start = min(row.date for row in rows)
        end = max(row.date for row in rows)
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
