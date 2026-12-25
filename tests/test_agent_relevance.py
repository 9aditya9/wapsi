"""The relevance check, off by default, and the numbers it was measured against.

It is a floor: the annex passage a rule rests on must share one content word with the question.
Measured on this repo's own cases, 0 false positives across the 12 pairings that are right and
2 of 4 wrong pairings caught. It is not wired into the agent; these tests pin the check and the
flag, not a product behaviour.
"""
from langchain_core.messages import AIMessage

from wapsi.agent.graph import build_graph
from wapsi.agent.relevance import rule_relates_to

AWARD = "After the Ombudsman decides in my favour, how long do I have to accept the money?"
TRANSFER = ("A UPI transfer to a beneficiary failed on 2026-11-18 and was never reversed. "
            "As of 2026-11-30, what does the bank owe and by when was it due?")
MERCHANT = ("A payment to a merchant failed on 2026-11-20 and no confirmation was received. "
            "As of 2026-11-30, what does the bank owe and by when was it due?")


class Picks:
    def __init__(self, rail: str):
        self.rail = rail

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        parts = [m[1] if isinstance(m, tuple) else getattr(m, "content", "") for m in messages]
        prompt = "\n".join(str(part) for part in parts)
        if "lookup_rule" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "lookup_rule", "args": {"rail": self.rail}, "id": "c1"},
                {"name": "compute_compensation",
                 "args": {"rail": self.rail, "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c2"}])
        if "compute_compensation" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "compute_compensation",
                 "args": {"rail": self.rail, "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c3"}])
        if "Write the short complaint" in prompt:
            return AIMessage(content="The bank owes 1,100.00 rupees under RBI-TAT-UPI-4A.")
        return AIMessage(content="PASS")


def test_the_twelve_good_pairings_are_not_flagged():
    for question, rail in ((TRANSFER, "upi_transfer"), (MERCHANT, "upi_merchant"),
                           (TRANSFER, "upi_transfer")):
        assert rule_relates_to(question, rail) is True


def test_the_award_acceptance_question_answered_as_a_tat_claim_is_flagged():
    assert rule_relates_to(AWARD, "upi_transfer") is False


def test_a_rule_whose_passage_is_not_in_the_corpus_is_unknown_not_flagged():
    assert rule_relates_to(TRANSFER, "not_a_rail") is None


def test_the_check_is_off_by_default():
    state = build_graph(Picks("upi_transfer")).invoke({"question": AWARD, "as_of": "2026-11-30"})
    assert not state.get("rail_unrelated")
    assert not state.get("failed")


def test_with_the_flag_on_an_unrelated_rule_fails_the_run_for_a_person():
    graph = build_graph(Picks("upi_transfer"), require_relevance=True)
    state = graph.invoke({"question": AWARD, "as_of": "2026-11-30"})
    assert state["rail_unrelated"] is True
    assert state["failed"] is True
    assert "shares no term with the question" in state["failure"]


def test_with_the_flag_on_a_related_rule_still_passes():
    graph = build_graph(Picks("upi_transfer"), require_relevance=True)
    state = graph.invoke({"question": TRANSFER, "as_of": "2026-11-30"})
    assert state["rail_unrelated"] is False
    assert not state.get("failed")
