"""A case the bank says it settled must not sit there forever.

A reply saying "credited" moves a case to settlement_claimed, and only the statement can
resolve it. That is right, and it is also a dead end when nobody re-reads the statement: the
case has no clock, nothing escalates it, and the product has quietly stopped working on it.
A wrong model reading every reply as a refund parked all 21 labelled cases there. So the
claim now sets a date to read the statement again, and the clock frees the case when it
passes, with the Ombudsman window still running underneath.
"""
from __future__ import annotations

from datetime import date, timedelta
import unittest

from wapsi.cases import (OMBUDSMAN_WAIT_DAYS, SETTLEMENT_RECHECK_DAYS, Case, Refused, State,
                         deadline_for)

DAY = date(2026, 11, 2)


def sent_case(kind: str = "upi_transfer") -> Case:
    case = Case(id=f"case-{kind}", kind=kind, row_id="R0001", amount_paise=180000,
                deadline=deadline_for(kind, DAY))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        case.apply(event, actor=actor, at=DAY)
    return case


class TheClaimSetsADate(unittest.TestCase):
    def test_the_bank_claiming_a_credit_sets_a_recheck(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        self.assertEqual(case.settlement_check, DAY + timedelta(days=2 + SETTLEMENT_RECHECK_DAYS))

    def test_the_checkpoint_is_the_recheck_not_today(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        when, why = case.next_checkpoint(DAY + timedelta(days=2))
        self.assertEqual(when, case.settlement_check)
        self.assertIn("statement", why)


class TheClockFreesIt(unittest.TestCase):
    def test_the_recheck_cannot_fire_early(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        with self.assertRaises(Refused) as caught:
            case.apply("recheck_passed", actor="clock", at=DAY + timedelta(days=3))
        self.assertIn("waits for the statement", str(caught.exception))
        self.assertIs(case.state, State.SETTLEMENT_CLAIMED)

    def test_the_day_after_the_recheck_the_case_comes_back(self):
        case = sent_case()
        claimed = DAY + timedelta(days=2)
        case.apply("settled_claimed", actor="bank", at=claimed)
        case.apply("recheck_passed", actor="clock", at=claimed + timedelta(days=SETTLEMENT_RECHECK_DAYS + 1))
        self.assertIs(case.state, State.AWAITING_REPLY)

    def test_a_case_that_came_back_is_escalated_by_the_ombudsman_window_not_sooner(self):
        case = sent_case()
        claimed = DAY + timedelta(days=2)
        case.apply("settled_claimed", actor="bank", at=claimed)
        case.apply("recheck_passed", actor="clock", at=claimed + timedelta(days=4))
        self.assertIs(case.state, State.AWAITING_REPLY)
        with self.assertRaises(Refused):
            case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=10))
        case.apply("deadline_passed", actor="agent", at=DAY + timedelta(days=OMBUDSMAN_WAIT_DAYS + 1))
        self.assertIs(case.state, State.ESCALATION_DRAFTED)

    def test_a_second_claim_sets_a_new_recheck(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        case.apply("recheck_passed", actor="clock", at=DAY + timedelta(days=6))
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=7))
        self.assertEqual(case.settlement_check, DAY + timedelta(days=7 + SETTLEMENT_RECHECK_DAYS))


class TheStatementStillWins(unittest.TestCase):
    def test_a_credit_that_posted_resolves_the_case_and_the_recheck_is_irrelevant(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        case.reconcile(credited_paise=180000, at=DAY + timedelta(days=3))
        self.assertIs(case.state, State.RESOLVED)
        with self.assertRaises(Refused):
            case.apply("recheck_passed", actor="clock", at=DAY + timedelta(days=30))

    def test_a_short_credit_still_sends_it_back_the_way_it_always_did(self):
        case = sent_case()
        case.apply("settled_claimed", actor="bank", at=DAY + timedelta(days=2))
        case.reconcile(credited_paise=40000, at=DAY + timedelta(days=3))
        self.assertIs(case.state, State.AWAITING_REPLY)


if __name__ == "__main__":
    unittest.main()
