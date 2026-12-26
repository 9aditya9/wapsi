"""The Ombudsman window has one implementation, and the longer-rule branch is proven.

Scheme 2026 clause 10(1)(f) counts the 30-day wait from the day the entity received the complaint.
The case machine applies that on record_sent and the dashboard export applies it to a detected
lead, and both call the same function: a second copy of the rule would agree today and drift the
day a complaint is recorded later than the debit.
"""
from datetime import date, timedelta
from unittest import mock

from wapsi import cases
from wapsi.cases import OMBUDSMAN_WAIT_DAYS, complaint_deadline_for, rule_days


def test_the_wait_is_thirty_days_for_a_kind_whose_rule_is_shorter():
    assert rule_days("upi_transfer") < OMBUDSMAN_WAIT_DAYS
    assert complaint_deadline_for(date(2026, 11, 2), "upi_transfer") == date(2026, 12, 2)


def test_a_kind_with_no_rule_row_still_gets_the_full_wait():
    # duplicate_debit, fee_mismatch and unwanted_autopay have no TAT row, so rule_days is 0.
    assert rule_days("duplicate_debit") == 0
    assert complaint_deadline_for(date(2026, 11, 2), "duplicate_debit") == date(2026, 12, 2)


def test_the_longer_rule_wins_when_it_exceeds_the_wait():
    # No kind in the table is slower than 30 days today, so the max never fires in production.
    # This proves the branch rather than assuming it, by making the rule slower than the wait.
    with mock.patch.object(cases, "rule_days", return_value=45):
        assert complaint_deadline_for(date(2026, 11, 2), "upi_transfer") == date(2026, 12, 17)


def test_the_case_machine_and_the_export_compute_the_same_date():
    case = cases.Case(id="case-1-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=date(2026, 11, 3))
    case.apply("draft_ready", actor="agent", at=date(2026, 11, 2))
    case.apply("approve", actor="user", at=date(2026, 11, 2))
    case.apply("send", actor="agent", at=date(2026, 11, 2))
    case.apply("record_sent", actor="agent", at=date(2026, 11, 2))
    assert case.complaint_deadline == complaint_deadline_for(date(2026, 11, 2), "upi_transfer")
    assert case.complaint_deadline == date(2026, 12, 2)
