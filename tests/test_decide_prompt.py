"""What the model is told before it chooses the next step.

The prompt is text, so it cannot cause an illegal step - allowed_actions() decides that. It
can still mislead: the prompt used to state only that the reversal deadline had passed, while
escalating was withheld until the entity's 30 days from the complaint ran out, so the model
followed the prompt into an action that was refused and the policy had to answer for it. These
tests read the prompt as the model does, and check it agrees with what the code allows.
"""
from datetime import date

from wapsi import cases
from wapsi.agent.reply_reader import (ACTION_HELP, Reading, allowed_actions, decide_prompt,
                                      facts_for)

SENT = date(2026, 11, 2)
INSIDE = date(2026, 11, 20)
AFTER = date(2026, 12, 5)
ACK = Reading(kind="acknowledgement", amount_paise=None, quote="", reader="test")
REFUSED = Reading(kind="rejected", amount_paise=None, quote="", reader="test")


def facts_at(as_of: date):
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", SENT))
    case.apply("draft_ready", actor="agent", at=SENT)
    case.apply("approve", actor="user", at=SENT)
    case.apply("send", actor="agent", at=SENT)
    case.apply("record_sent", actor="agent", at=SENT)
    return facts_for(case, as_of, ["complaint sent 2026-11-02"])


def test_inside_the_wait_the_prompt_says_escalating_is_not_available_and_lists_no_escalate():
    facts = facts_at(INSIDE)
    allowed = allowed_actions(facts, ACK)
    prompt = decide_prompt(facts, ACK, allowed, "We are looking into it.")
    assert "escalate" not in allowed
    assert "an escalation on silence cannot be filed yet" in prompt
    assert "- escalate:" not in prompt
    # The old wording, which is what made the model choose it.
    assert "the deadline has passed and the claim is being ignored or refused" not in prompt


def test_a_refusal_inside_the_wait_says_the_refusal_is_the_ground():
    facts = facts_at(INSIDE)
    allowed = allowed_actions(facts, REFUSED)
    prompt = decide_prompt(facts, REFUSED, allowed, "Your request is rejected.")
    assert "escalate" in allowed
    assert "a refusal is its own ground to escalate" in prompt
    assert "- escalate:" in prompt


def test_after_the_wait_the_prompt_says_it_has_run_out():
    facts = facts_at(AFTER)
    allowed = allowed_actions(facts, ACK)
    prompt = decide_prompt(facts, ACK, allowed, "We are looking into it.")
    assert "escalate" in allowed
    assert "2026-12-02" in prompt and "can be filed" in prompt


def test_the_escalate_line_does_not_promise_the_reversal_deadline_is_the_reason():
    # The action's own description is what the model reads next to the option.
    assert "reversal deadline" not in ACTION_HELP["escalate"]
    assert "refused" in ACTION_HELP["escalate"]


class CapturingModel:
    """A model that records what it was asked and answers with one action."""

    def __init__(self, answer='{"action": "wait", "reason": "the clock is still running"}'):
        self.answer = answer
        self.prompts: list[str] = []

    def invoke(self, messages):
        self.prompts.append(messages[-1][1])
        return self.answer


def test_the_model_is_asked_with_the_reply_and_the_wait_in_the_same_prompt():
    from wapsi.agent.reply_reader import ModelReplyReader

    model = CapturingModel()
    step = ModelReplyReader(model).decide(facts_at(INSIDE), "We are looking into it.", ACK)
    assert step.action == "wait"
    assert "We are looking into it." in model.prompts[-1]
    assert "cannot be filed yet" in model.prompts[-1]


def test_a_model_that_follows_the_old_wording_still_cannot_escalate():
    # The guard is code, not text: even answering "escalate" inside the wait falls back to
    # the policy, and the fallback is recorded rather than hidden.
    from wapsi.agent.reply_reader import ModelReplyReader

    reader = ModelReplyReader(CapturingModel('{"action": "escalate", "reason": "ignore the wait"}'))
    step = reader.decide(facts_at(INSIDE), "We are looking into it.", ACK)
    assert step.action == "wait"
    assert any("not allowed here" in note for note in reader.fallbacks)


def test_a_case_with_no_complaint_date_and_no_deadline_passed_does_not_crash():
    # Built by hand, outside the case machine: complaint_deadline None and as_of before the
    # reversal deadline. The prompt has to read it as "the wait has not run out", not raise.
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", SENT))
    case.apply("draft_ready", actor="agent", at=SENT)
    facts = facts_for(case, SENT, ["nothing sent yet"])
    assert facts.complaint_deadline is None
    allowed = allowed_actions(facts, ACK)
    prompt = decide_prompt(facts, ACK, allowed, "We are looking into it.")
    assert "has not run out yet" in prompt
