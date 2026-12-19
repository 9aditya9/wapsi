"""An identifier the guard does not recognise fails the run.

Found in a committed eval output: a draft cited "RAI-RULE-ID-UPI-MERCHANT-4B",
no tool returned it, and the guard passed it because it only checked ids that
begin RBI- or DPSS-. The rule is now that an id-shaped token resolves only if a
tool result states it.
"""
from __future__ import annotations

import json

from wapsi.agent import guard

EVIDENCE = [json.dumps({
    "rail": "upi_merchant",
    "rule_id": "RBI-TAT-UPI-4B",
    "annex_row": "annex row 4 (Unified Payments Interface (UPI)) item b",
    "owed_rupees": "500.00",
    "daily_compensation_rupees": "100.00",
})]


def test_a_fabricated_id_with_a_plausible_shape_fails():
    passed, offenders = guard.check_answer(
        "Under RAI-RULE-ID-UPI-MERCHANT-4B the bank owes Rs. 500.00.", EVIDENCE)
    assert not passed
    assert "rairuleidupimerchant4b" in offenders["citations"]


def test_the_real_id_still_resolves():
    passed, offenders = guard.check_answer(
        "Under RBI-TAT-UPI-4B the bank owes Rs. 500.00.", EVIDENCE)
    assert passed, offenders


def test_a_bare_rule_id_number_fails():
    passed, offenders = guard.check_answer("Rule ID: 4 applies. The bank owes Rs. 500.00.", EVIDENCE)
    assert not passed
    assert offenders["citations"]
