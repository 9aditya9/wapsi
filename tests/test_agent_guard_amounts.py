"""The money guard against the two ways it used to be bypassable.

Both holes were found by attacking the guard rather than by a model failing in
the wild: a tool result stating paise put the raw paise integer in the allowed
set, so a figure a hundred times too large traced to it; and amounts written as
words were not read at all, so "one thousand one hundred rupees" passed with
nothing checked. Each test here fails on the old code.
"""
from __future__ import annotations

import json

from wapsi.agent import guard

# What compute_compensation returns for a one-day-late transfer: 10000 paise.
EVIDENCE = [json.dumps({
    "rail": "upi_transfer",
    "rule_id": "RBI-TAT-UPI-4A",
    "deadline": "2026-11-29",
    "days_late": 1,
    "daily_compensation_paise": 10000,
    "daily_compensation_rupees": "100.00",
    "owed_paise": 10000,
    "owed_rupees": "100.00",
})]


def test_the_raw_paise_integer_is_not_an_allowed_amount():
    """Rs. 10,000 is not Rs. 100, however many paise the tool said."""
    passed, offenders = guard.check_answer("The bank owes Rs. 10,000 as compensation.", EVIDENCE)
    assert not passed
    assert "10000.00" in offenders["money"]


def test_the_rupee_conversion_still_passes():
    passed, offenders = guard.check_answer("The bank owes Rs. 100.00 as compensation.", EVIDENCE)
    assert passed, offenders


def test_amounts_written_as_words_are_read():
    passed, offenders = guard.check_answer(
        "The bank owes one thousand one hundred rupees as compensation.", EVIDENCE)
    assert not passed
    assert "1100.00" in offenders["money"]


def test_scaled_words_are_read():
    passed, offenders = guard.check_answer("The bank owes 1.1 lakh rupees as compensation.", EVIDENCE)
    assert not passed
    assert "110000.00" in offenders["money"]


def test_an_ambiguous_word_amount_is_refused_rather_than_guessed():
    passed, offenders = guard.check_answer("The bank owes a few hundred rupees as compensation.", EVIDENCE)
    assert not passed
    assert any(item.startswith("ambiguous amount") for item in offenders["money"])


def test_legitimate_forms_still_pass():
    for text in [
        "The bank owes Rs. 100.00 as compensation.",
        "The bank owes ₹100 as compensation.",
        "The bank owes 100 rupees as compensation.",
        "The bank owes Rs 100/- as compensation.",
        "The bank owes one hundred rupees as compensation.",
        "The bank owes 0.1 thousand rupees as compensation.",
        "The bank owes ₹१०० as compensation.",
    ]:
        passed, offenders = guard.check_answer(text, EVIDENCE)
        assert passed, (text, offenders)


def test_the_gross_figure_is_not_allowed_when_the_tool_says_what_is_owed():
    """Gross 1,100, paid 600, owed 500: stating the gross is true and wrong."""
    evidence = [json.dumps({"gross_rupees": "1100.00", "paid_rupees": "600.00",
                            "owed_rupees": "500.00"})]
    passed, offenders = guard.check_answer("The bank owes you Rs. 1,100.00.", evidence)
    assert not passed
    assert "1100.00" in offenders["money"]


def test_the_owed_figure_is_allowed():
    evidence = [json.dumps({"gross_rupees": "1100.00", "paid_rupees": "600.00",
                            "owed_rupees": "500.00"})]
    passed, offenders = guard.check_answer("The bank owes you Rs. 500.00.", evidence)
    assert passed, offenders
