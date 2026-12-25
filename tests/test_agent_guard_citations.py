"""Citations resolve structurally, and arithmetic is not a traceable figure.

Two claims the review pushed on. The first: a draft that states a figure the model
computed from two traceable operands must fail, because every figure has to come
from a tool, not from adding two that did. The second: a citation must resolve to
the clause the evidence names, not to the same characters appearing somewhere in
a chunk.
"""
from __future__ import annotations

import json

from wapsi.agent import guard

EVIDENCE = [json.dumps({
    "rail": "upi_transfer",
    "rule_id": "RBI-TAT-UPI-4A",
    "annex_row": "annex row 4 (Unified Payments Interface (UPI)) item a",
    "deadline_days": 1,
    "daily_compensation_paise": 10000,
    "daily_compensation_rupees": "100.00",
    "owed_paise": 10000,
    "owed_rupees": "100.00",
    "days_late": 10,
    "evidence": "Clause 10(1)(f) of the Ombudsman Scheme; Annex 4(a).",
})]


def test_a_sum_of_two_traceable_operands_still_fails():
    """1000 and 100 are both in the tool results; 1,100 is not, and the draft says it."""
    evidence = EVIDENCE + [json.dumps({"principal_paise": 100000, "fee_paise": 10000})]
    passed, offenders = guard.check_answer("The bank owes Rs. 1,100 as compensation.", evidence)
    assert not passed
    assert "1100.00" in offenders["money"]


def test_the_stated_figure_must_come_from_a_tool_result():
    passed, offenders = guard.check_answer("The bank owes Rs. 100.00 as compensation.", EVIDENCE)
    assert passed, offenders


def test_an_annex_item_citation_resolves_to_the_row_the_tool_named():
    passed, offenders = guard.check_answer("This rests on Annex 4(a).", EVIDENCE)
    assert passed, offenders


def test_a_citation_does_not_resolve_inside_a_longer_number():
    """The evidence never mentions clause 12(3); it mentions clause 12(30)."""
    evidence = [json.dumps({"evidence": "Clause 12(30) of the Scheme, and clause 1234."})]
    passed, offenders = guard.check_answer("Under clause 12(3) the bank must pay.", evidence)
    assert not passed
    assert offenders["citations"]


def test_ordinary_dates_and_deadlines_are_not_money():
    text = ("The deadline was T+1, that is 19/12/2026, and the bank pays Rs 100/day "
            "under rule 10(1)(f).")
    passed, offenders = guard.check_answer(text, EVIDENCE)
    assert passed, offenders


def test_bare_numbers_are_not_money():
    passed, offenders = guard.check_answer("The transaction reference is 1100 and 1000.", EVIDENCE)
    assert passed, offenders
