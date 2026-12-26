"""What a draft may assert, and where a model can still hurt this app.

The guard used to check money and citations. A draft that named a case that does not exist,
or a deadline the rules do not produce, passed: both are wrong statements to a bank even
with no rupee sign in them. These tests pin the assertions code now derives from the case,
and measure the two things the README has to say out loud: the fallback is the stub's own
reading, and a model that reads every reply as a refund parks every case in
settlement_claimed, where nothing can escalate it.
"""
from __future__ import annotations

from datetime import date

from langchain_core.messages import AIMessage

from wapsi import cases
from wapsi.agent import reply_cases
from wapsi.agent.reply_reader import (ModelReplyReader, StubReplyReader, check_draft,
                                      quotable_figures, read_reply, stub_reading, apply_outcome,
                                      facts_for)

DAY = date(2026, 11, 2)
LATE = date(2026, 11, 14)


def awaiting_case() -> cases.Case:
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", DAY))
    case.apply("draft_ready", actor="agent", at=DAY)
    case.apply("approve", actor="user", at=DAY)
    case.apply("send", actor="agent", at=DAY)
    case.apply("record_sent", actor="agent", at=DAY)
    return case


def facts():
    return facts_for(awaiting_case(), LATE, ["complaint sent"])


class Scripted:
    """A model that answers each prompt with a fixed string."""

    def __init__(self, read: str, decide: str = '{"action": "wait", "reason": "x"}', draft: str = ""):
        self.read_answer, self.decide_answer, self.draft_answer = read, decide, draft

    def invoke(self, messages):
        prompt = "\n".join(str(m[1]) if isinstance(m, tuple) else str(m.content) for m in messages)
        if "Say what this reply is" in prompt:
            return AIMessage(content=self.read_answer)
        if "Choose the next step" in prompt:
            return AIMessage(content=self.decide_answer)
        return AIMessage(content=self.draft_answer)


def test_a_case_id_that_is_not_this_case_fails_the_draft():
    checks = check_draft("Case case-9999-R0001. Reversal deadline: 2027-01-30.", facts())
    assert not checks["passed"]
    assert checks["offenders"]["ids"] == ["case-9999-R0001"]
    assert checks["offenders"]["dates"] == ["2027-01-30"]


def test_a_deadline_the_rules_do_not_produce_fails_even_with_no_money_in_it():
    checks = check_draft("Your reversal was due by 2026-11-20.", facts())
    assert not checks["passed"]
    assert checks["offenders"]["dates"] == ["2026-11-20"]
    assert not checks["offenders"]["money"]


def test_a_date_written_as_a_day_and_month_is_checked_too():
    checks = check_draft("The reversal was due on 20 November 2026.", facts())
    assert not checks["passed"]
    assert checks["offenders"]["dates"] == ["2026-11-20"]


def test_the_real_deadline_in_either_form_passes():
    for text in ("The reversal was due by 2026-11-03.",
                 "The reversal was due on 3 November 2026."):
        checks = check_draft(text, facts())
        assert checks["passed"], checks["failure"]


def test_the_payment_amount_cannot_be_written_as_the_compensation():
    # 1,800 is the payment and 1,100 is what the rule owes after eleven days.
    checks = check_draft("The compensation payable is 1,800.00 rupees.", facts())
    assert not checks["passed"]
    assert checks["figures_traced"]          # the figure is real ...
    assert not checks["figures_in_slot"]     # ... and in the wrong slot


def test_the_compensation_in_its_own_slot_passes():
    checks = check_draft("Compensation of 1,100.00 rupees is owed at 100.00 rupees a day.", facts())
    assert checks["passed"], checks["failure"]


def test_the_payment_amount_in_a_claim_sentence_passes():
    checks = check_draft("You were debited 1,800.00 rupees on 2026-11-02 and it was not reversed.",
                         facts())
    # 2026-11-02 is not the deadline, so this one fails on the date and not on the money.
    assert checks["offenders"]["dates"] == ["2026-11-02"]
    assert not checks["offenders"]["money"] and not checks["offenders"]["slots"]


def test_the_quotable_figures_are_the_rules_own_and_carry_no_paise_fields():
    quotable = quotable_figures(facts())
    assert set(quotable) == {"amount_rupees", "owed_rupees", "daily_compensation_rupees"}
    assert all("paise" not in name for name in quotable)
    assert quotable["owed_rupees"] == "1,100.00"


def test_the_stub_drafts_pass_their_own_guard():
    outcome = read_reply(StubReplyReader(), facts(), "The transaction was authorised by you.")
    assert outcome.draft.kind == "escalation" and not outcome.draft.failed


def test_a_refused_label_falls_back_to_the_stub_reading_exactly():
    reader = ModelReplyReader(Scripted('{"kind": "furious"}'))
    for case in reply_cases.CASES:
        as_of = date.fromisoformat(reply_cases.WINDOW_CLOSED_AS_OF if case["window_closed"]
                                   else reply_cases.WINDOW_OPEN_AS_OF)
        fact = facts_for(awaiting_case(), as_of, [])
        got = read_reply(reader, fact, case["text"]).reading
        stub = stub_reading(fact, case["text"])
        assert (got.kind, got.amount_paise) == (stub.kind, stub.amount_paise)


def test_the_fallback_scores_what_the_stub_scores_and_no_worse():
    reader = ModelReplyReader(Scripted('{"kind": "furious"}'))
    stub_hits = fallback_hits = 0
    for case in reply_cases.CASES:
        as_of = date.fromisoformat(reply_cases.WINDOW_CLOSED_AS_OF if case["window_closed"]
                                   else reply_cases.WINDOW_OPEN_AS_OF)
        fact = facts_for(awaiting_case(), as_of, [])
        stub_hits += stub_reading(fact, case["text"]).kind == case["kind"]
        fallback_hits += read_reply(reader, fact, case["text"]).reading.kind == case["kind"]
    assert fallback_hits == stub_hits == 19


def test_a_model_that_calls_every_reply_a_refund_cannot_approve_or_send_anything():
    reader = ModelReplyReader(Scripted('{"kind": "refund_full", "quote": "credited"}',
                                       decide='{"action": "claim_settled", "reason": "it says credited"}',
                                       draft="DRAFT. The bank owes 1,800.00 rupees."))
    states = []
    for case in reply_cases.CASES:
        instance = awaiting_case()
        as_of = date.fromisoformat(reply_cases.WINDOW_CLOSED_AS_OF if case["window_closed"]
                                   else reply_cases.WINDOW_OPEN_AS_OF)
        outcome = read_reply(reader, facts_for(instance, as_of, []), case["text"])
        apply_outcome(instance, outcome.step, as_of)
        states.append(instance.state)
    assert not [state for state in states
                if state in {cases.State.APPROVED, cases.State.SENT, cases.State.ESCALATED}]
    # Every case parks where the statement has to free it, and no clock can escalate it.
    assert states.count(cases.State.SETTLEMENT_CLAIMED) == len(reply_cases.CASES)
