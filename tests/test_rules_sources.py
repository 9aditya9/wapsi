"""The rule table and the sentences it claims to come from, checked against each other.

`rules/verification.md` records the check against the two RBI documents. This test is what
keeps it true: every number in `rules/upi-tat.json` has to appear in the corpus table row it
cites, and the sentences the verification quotes have to be in the corpus. If someone edits a
deadline, a compensation figure, or the corpus, this fails rather than the record quietly
becoming wrong.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TAT_CORPUS = (ROOT / "rules" / "corpus" / "tat-2019.md").read_text(encoding="utf-8")
OMB_CORPUS = (ROOT / "rules" / "corpus" / "ombudsman-2026.md").read_text(encoding="utf-8")
RULE_TABLE = json.loads((ROOT / "rules" / "upi-tat.json").read_text(encoding="utf-8"))
VERIFICATION = (ROOT / "rules" / "verification.md").read_text(encoding="utf-8")


def flat(text: str) -> str:
    """Whitespace and curly quotes flattened, so a quote is compared by its words."""
    return " ".join(text.replace("\u2019", "'").replace("\u2018", "'")
                    .replace("\u201c", '"').replace("\u201d", '"').split())


TAT_FLAT = flat(TAT_CORPUS)
OMB_FLAT = flat(OMB_CORPUS)


def upi_rows() -> dict[str, list[str]]:
    """Rows 4(a) and 4(b) of the annex, located by the UPI heading rather than by position."""
    heading = TAT_CORPUS.find("Unified Payments Interface (UPI)")
    assert heading != -1, "the UPI section is not in the corpus"
    section = TAT_CORPUS[heading:]
    rows: dict[str, list[str]] = {}
    for label in ("a", "b"):
        pattern = re.compile(r"^\|\s*" + label + r"\s*\|", re.MULTILINE)
        match = pattern.search(section)
        assert match, f"UPI row 4({label}) not found"
        line = section[match.start():section.find("\n", match.start())]
        rows[label] = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return rows


def test_every_rule_row_matches_the_corpus_cell_it_cites():
    rows = upi_rows()
    for case in RULE_TABLE["cases"]:
        row_label = case["annex_row"].split("(")[-1].rstrip(")")
        cells = rows[row_label]
        timeline, compensation = cells[2], cells[3]
        assert f"T + {case['days']} day" in timeline, (
            f"{case['id']} says {case['days']} day(s); the corpus row says {timeline!r}")
        rupees = case["daily_compensation_paise"] / 100
        assert f"₹{rupees:.0f}/-" in compensation, (
            f"{case['id']} says ₹{rupees:.0f} a day; the corpus row says {compensation!r}")
        assert f"T + {case['days']} day" in compensation, (
            f"{case['id']} compensation starts after a different deadline than its reversal")


def test_the_source_line_names_the_document_the_corpus_came_from():
    assert RULE_TABLE["source"]["id"] == "RBI/2019-20/67"
    assert RULE_TABLE["source"]["reference"] == "DPSS.CO.PD No.629/02.01.014/2019-20"
    assert RULE_TABLE["source"]["effective_from"] == "2019-10-15"
    assert "RBI/2019-20/67" in TAT_FLAT
    assert "DPSS.CO.PD No.629/02.01.014/2019-20" in TAT_FLAT
    assert RULE_TABLE["source"]["url"] in VERIFICATION


def test_the_effective_date_sentence_is_the_one_quoted():
    assert "shall come into effect from October 15, 2019" in TAT_FLAT
    assert "shall come into effect from October 15, 2019" in flat(VERIFICATION)


def test_compensation_needs_no_claim():
    assert "without waiting for a complaint or claim from the customer" in TAT_FLAT
    assert "without waiting for a complaint or claim from the customer" in flat(VERIFICATION)


def test_a_reversal_means_funds_received_not_a_request():
    assert "R is the day on which the reversal is concluded and the funds are received" in TAT_FLAT
    assert "R is the day on which the reversal is concluded and the funds are received" in flat(VERIFICATION)


def test_the_credit_push_penalty_goes_to_the_beneficiary():
    assert "the penalty has to be paid to the beneficiary" in TAT_FLAT
    assert "the penalty has to be paid to the beneficiary" in flat(VERIFICATION)


def test_a_revoked_mandate_has_a_deadline_and_no_compensation():
    """Row 7(b): the code may not claim ₹100 a day for an autopay from this document."""
    nach = TAT_CORPUS.find("National Automated Clearing House (NACH)")
    assert nach != -1
    section = TAT_CORPUS[nach:]
    match = re.search(r"^\|\s*b\s*\|.*revocation.*$", section, re.MULTILINE)
    assert match, "the revoked-mandate row is not in the corpus"
    row = [cell.strip() for cell in match.group(0).strip().strip("|").split("|")]
    assert "revocation" in row[1].casefold()
    assert row[3] == "", f"the revoked-mandate row now carries a compensation figure: {row[3]!r}"
    assert "Customer's bank will be responsible" in row[2].replace("\u2019", "'")
    # And the code agrees: the autopay lead is a fixture rule with no estimate.
    source = (ROOT / "wapsi" / "detectors.py").read_text(encoding="utf-8")
    assert "FIXTURE-UNWANTED" in source
    assert "revocation is not established" in source


def test_the_ombudsman_wait_and_window_are_quoted_correctly():
    assert "within 30 days or within the time specified by the Reserve Bank" in OMB_FLAT
    assert "whichever is higher after the Regulated Entity received the complaint" in OMB_FLAT
    assert "within 90 days from the date on which the timeline specified in sub-clause (1)(f) expires" in OMB_FLAT
    assert "shall stand repealed as on July 01, 2026" in OMB_FLAT
    assert "It shall come into force with effect from July 1, 2026" in OMB_FLAT
    for sentence in ("within 30 days or within the time specified by the Reserve Bank",
                     "whichever is higher after the Regulated Entity received the complaint",
                     "within 90 days from the date on which the timeline specified in sub-clause (1)(f) expires",
                     "shall stand repealed as on July 01, 2026",
                     "It shall come into force with effect from July 1, 2026"):
        assert sentence in flat(VERIFICATION), f"the verification record does not quote: {sentence}"


def test_the_ombudsman_source_is_named_in_the_record():
    assert "rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf" in VERIFICATION
