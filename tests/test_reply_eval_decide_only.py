"""The decide-only mode, and the prompt arms it measures.

A whole-set decide number is only honest when every arm is measured the same way, and a full
pass is 63 calls while the free route's window holds about 30: both full runs stopped around
reply 14, so neither decide score was the model's alone. These tests pin the mode (one model
call per reply, none for read or draft, and a count that cannot read as the model's work) and
pin the baseline arm to the prompt the 31 December run used, so "unchanged" is a fact.
"""
import json
from datetime import date

import pytest

from wapsi.agent import reply_cases, reply_eval, reply_reader, transport

# The decide prompt exactly as it stood before the arms existed. The baseline arm must render
# this byte for byte, or the arm is not the run it is being compared with.
DECEMBER_PROMPT = (
    "Case: {rail}, {state}, {late}, {days_late} day(s) past the reversal deadline.\n"
    "The wait for the entity to deal with the complaint: {wait}\n"
    "The bank's reply was read as: {kind}.\n\n"
    "Reply:\n{reply}\n\n"
    "Choose the next step from exactly one of these actions:\n{actions}\n\n"
    "Answer with JSON only: {{\"action\": \"<action>\", \"reason\": \"<one sentence>\"}}."
)


class FakeChat:
    """A model that gives one fixed decide action and records every prompt it was sent."""

    def __init__(self, action="wait"):
        self.action = action
        self.prompts = []

    def invoke(self, messages):
        self.prompts.append(messages[-1][1])
        return transport.Reply(content=json.dumps({"action": self.action, "reason": "test"}))


def _facts_and_reading(text):
    instance = reply_eval._awaiting_case()
    as_of = date.fromisoformat(reply_cases.WINDOW_CLOSED_AS_OF)
    facts = reply_reader.facts_for(instance, as_of, ["complaint sent 2026-11-02"])
    return facts, reply_reader.stub_reading(facts, text, "stub")


def _prompt(arm):
    text = reply_cases.CASES[0]["text"]
    facts, reading = _facts_and_reading(text)
    allowed = reply_reader.allowed_actions(facts, reading)
    return facts, reading, allowed, text, reply_reader.decide_prompt(
        facts, reading, allowed, text, arm=arm)


def test_baseline_arm_is_the_prompt_the_december_run_used():
    facts, reading, allowed, text, got = _prompt("baseline")
    expected = DECEMBER_PROMPT.format(
        rail=facts.rail, state=facts.state,
        late="the deadline has passed" if facts.late else "the deadline has not passed",
        days_late=facts.figures.get("days_late", 0),
        wait=reply_reader.wait_state(facts, reading),
        kind=reading.kind, reply=text,
        actions="\n".join(f"- {action}: {reply_reader.ACTION_HELP[action]}" for action in allowed))
    assert got == expected
    assert "Apply these in order" not in got


def test_rule_arm_carries_the_rule_and_the_promise_arm_adds_one_sentence():
    _, _, _, _, baseline = _prompt("baseline")
    _, _, _, _, rule = _prompt("rule")
    _, _, _, _, promise = _prompt("rule-and-promise")
    assert "Apply these in order and stop at the first that fits" in rule
    assert "A promise to refund is not a refund" not in rule
    assert "A promise to refund is not a refund" in promise
    # The rule text is the only difference from the baseline arm, and the promise arm differs
    # from the rule arm by that one sentence and nothing else.
    assert rule.replace(reply_reader.DECIDE_RULES["rule"], "") == baseline
    assert promise.replace(reply_reader.DECIDE_RULES["rule-and-promise"], "") == baseline
    assert promise.count("A promise to refund is not a refund") == 1


def test_unknown_arm_raises_instead_of_measuring_the_baseline():
    text = reply_cases.CASES[0]["text"]
    facts, reading = _facts_and_reading(text)
    allowed = reply_reader.allowed_actions(facts, reading)
    with pytest.raises(ValueError):
        reply_reader.decide_prompt(facts, reading, allowed, text, arm="rule-and-promisses")


def test_decide_only_asks_the_model_once_per_reply_and_never_for_read_or_draft():
    chat = FakeChat("wait")
    result = reply_eval.run(
        reply_eval.DecideOnlyReader(reply_reader.ModelReplyReader(chat, name="fake")))
    total = len(reply_cases.CASES)
    assert len(chat.prompts) == total
    assert all("Choose the next step from exactly one of these actions" in prompt
               for prompt in chat.prompts)
    assert result["skipped_by_harness"]["read"] == total
    assert result["skipped_by_harness"]["draft"] == total
    assert result["skipped_by_harness"]["decide"] == 0
    assert result["answered_by_model"]["read"] == 0
    assert result["answered_by_model"]["draft"] == 0
    # Every decide step the model answered is credited to it, and no more.
    assert result["answered_by_model"]["decide"] == total - result["fallbacks"]["decide"]


def test_decide_only_keeps_the_stub_s_reading():
    """The reading is code's in this mode, so it must be exactly the stub's, not the model's."""
    chat = FakeChat("wait")
    decide_only = reply_eval.run(
        reply_eval.DecideOnlyReader(reply_reader.ModelReplyReader(chat, name="fake")))
    stub = reply_eval.run(reply_reader.StubReplyReader())
    assert decide_only["steps"]["read"]["passed"] == stub["steps"]["read"]["passed"]
    assert decide_only["steps"]["read"]["confusion"] == stub["steps"]["read"]["confusion"]
    assert decide_only["steps"]["amount"] == stub["steps"]["amount"]


def test_a_full_run_skips_nothing():
    result = reply_eval.run(reply_reader.StubReplyReader())
    assert result["skipped_by_harness"]["read"] == 0
    assert result["skipped_by_harness"]["draft"] == 0
    assert result["answered_by_model"]["read"] == len(reply_cases.CASES)


def test_decide_only_credits_a_refused_action_to_code_not_the_model():
    """A model action the case does not allow is replaced, so it is not an answer of the model's."""
    chat = FakeChat("claim_settled")
    result = reply_eval.run(
        reply_eval.DecideOnlyReader(reply_reader.ModelReplyReader(chat, name="fake")))
    assert result["rejections"].get("decide:action-not-allowed", 0) > 0
    assert result["answered_by_model"]["decide"] < len(reply_cases.CASES)


def test_rule_split_differs_from_the_rule_arm_by_the_rule_4_lines_only():
    """The fourth arm is a hypothesis: it must differ from the rule arm by exactly rule 4."""
    rule = reply_reader.DECIDE_RULES["rule"]
    split = reply_reader.DECIDE_RULES["rule-split"]
    assert split != rule
    assert "5. The reply cannot be read" in split
    assert "5. The reply cannot be read" not in rule
    assert "4. The reply only acknowledges or stalls" in split
    # It does not carry the promise sentence: that belongs to the third arm alone.
    assert "A promise to refund is not a refund" not in split


def test_every_arm_renders_inside_the_same_frame():
    """An arm changes the rule text and nothing else about the prompt."""
    _, _, _, _, baseline = _prompt("baseline")
    for arm in sorted(reply_reader.DECIDE_RULES):
        _, _, _, _, prompt = _prompt(arm)
        assert prompt.replace(reply_reader.DECIDE_RULES[arm], "") == baseline, arm
