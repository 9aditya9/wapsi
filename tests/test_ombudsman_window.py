"""The wait before an Ombudsman complaint, and the two deadlines it is confused with.

Scheme 2026 clause 10(1)(f) starts the wait when the regulated entity received the
complaint. The 2019 circular's T+1 and T+5 are when the money was due, and they are a
different date. Before this, the case machine escalated on the reversal deadline, which
would have filed complaints the Ombudsman can reject as not yet maintainable.
"""
from __future__ import annotations

from datetime import date, timedelta
import unittest

from wapsi.cases import (OMBUDSMAN_WAIT_DAYS, Case, Refused, State, deadline_for,
                         escalation_draft, rule_for)

DAY = date(2026, 11, 2)


def a_case(kind: str = "upi_transfer") -> Case:
    return Case(id=f"case-{kind}", kind=kind, row_id="R0001", amount_paise=290000,
                deadline=deadline_for(kind, DAY) if kind in {"upi_transfer", "upi_merchant"} else DAY + timedelta(days=30))


def sent_case(kind: str = "upi_transfer") -> Case:
    case = a_case(kind)
    case.apply("draft_ready", actor="agent", at=DAY)
    case.apply("approve", actor="user", at=DAY)
    case.apply("send", actor="agent", at=DAY)
    case.apply("record_sent", actor="agent", at=DAY)
    return case


class TheWindowStartsWhenTheEntityReceivedTheComplaint(unittest.TestCase):
    def test_sending_sets_a_thirty_day_window(self):
        case = sent_case()
        self.assertEqual(case.complaint_deadline, DAY + timedelta(days=OMBUDSMAN_WAIT_DAYS))

    def test_the_window_is_not_the_reversal_deadline(self):
        case = sent_case("upi_transfer")
        self.assertEqual(case.deadline, DAY + timedelta(days=1))
        self.assertEqual(case.complaint_deadline, DAY + timedelta(days=30))

    def test_a_five_day_rail_still_gets_the_thirty_day_wait(self):
        case = sent_case("upi_merchant")
        self.assertEqual(case.deadline, DAY + timedelta(days=5))
        self.assertEqual(case.complaint_deadline, DAY + timedelta(days=30))

    def test_a_kind_with_no_tat_row_still_gets_the_thirty_day_wait(self):
        case = sent_case("duplicate_debit")
        self.assertEqual(case.complaint_deadline, DAY + timedelta(days=30))

    def test_the_checkpoint_is_the_window_not_the_reversal_deadline(self):
        case = sent_case()
        when, why = case.next_checkpoint(DAY + timedelta(days=2))
        self.assertEqual(when, DAY + timedelta(days=30))
        self.assertIn("Ombudsman", why)


class SilenceIsNotAGroundUntilTheWindowCloses(unittest.TestCase):
    def test_escalating_on_the_reversal_deadline_is_refused(self):
        case = sent_case()
        with self.assertRaises(Refused) as caught:
            case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=2))
        self.assertIn("10(1)(f)", str(caught.exception))
        self.assertIs(case.state, State.AWAITING_REPLY)

    def test_escalating_on_the_last_day_of_the_window_is_still_early(self):
        case = sent_case()
        with self.assertRaises(Refused):
            case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=30))

    def test_escalating_the_day_after_the_window_is_allowed(self):
        case = sent_case()
        case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=31))
        self.assertIs(case.state, State.ESCALATION_DRAFTED)

    def test_a_refusal_is_its_own_ground_and_does_not_wait_for_the_window(self):
        case = sent_case()
        case.apply("refused", actor="bank", at=DAY + timedelta(days=2))
        self.assertIs(case.state, State.REJECTED)
        case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=2))
        self.assertIs(case.state, State.ESCALATION_DRAFTED)


class TheDraftIsProducedForEveryKind(unittest.TestCase):
    def test_a_rail_with_a_rule_cites_it(self):
        case = sent_case()
        case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=31))
        text = escalation_draft(case, ["complaint sent on 2026-11-02"])
        self.assertIn("RBI-TAT-UPI-4A", text)
        self.assertIn("annex 4(a)", text)

    def test_a_kind_with_no_rule_says_so_instead_of_crashing(self):
        case = sent_case("duplicate_debit")
        case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=31))
        text = escalation_draft(case, ["complaint sent on 2026-11-02"])
        self.assertIn("none in the rule table", text)
        self.assertNotIn("annex", text)

    def test_an_unknown_kind_raises_a_named_refusal_not_a_stop_iteration(self):
        with self.assertRaises(Refused) as caught:
            rule_for("something_else")
        self.assertIn("the table covers", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
