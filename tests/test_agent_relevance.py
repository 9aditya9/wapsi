"""The relevance check, off by default, and the numbers it was measured against.

It is a floor: the annex passage a rule rests on must share one content word with the question.
Measured on this repo's own cases: none flagged out of the 10 pairings the agent can produce,
and 2 of 6 wrong pairings caught. Both sets are enumerated below rather than counted here, so the
numbers in the README, the commit and the module docstring have one source. It is not wired into
the agent; these tests pin the check and the flag, not a product behaviour.
"""
from langchain_core.messages import AIMessage

from wapsi.agent.graph import build_graph
from wapsi.agent.eval_set import CITATION_CASES, CITATION_PARAPHRASE_CASES, GRAPH_CASES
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


# Every pairing the agent can produce, so the "none of 10" can be re-run rather than taken on
# trust: the four graph cases and the six citation questions that name a rule the table covers.
# Only the two rails the rule table covers can reach this check, so the two IMPS questions
# are not here: they were measured against their annex row directly and are correct, but the
# agent has no IMPS rail to pick, so the check can never see them.
RULE_FOR_EXPECT = {
    "annex row 4 (Unified Payments Interface (UPI)) item a": "upi_transfer",
    "annex row 4 (Unified Payments Interface (UPI)) item b": "upi_merchant",
}


def good_pairings():
    pairs = [(case["question"], case["rail_expected"]) for case in GRAPH_CASES]
    for case in CITATION_CASES + CITATION_PARAPHRASE_CASES:
        rail = RULE_FOR_EXPECT.get(case["expect"])
        if rail:
            pairs.append((case["question"], rail))
    return pairs


def test_every_good_pairing_the_agent_can_produce_is_enumerated():
    # Ten is the number the README and the commit quote for the rail path: four graph cases and
    # six citation questions. If a case is added this fails, and the number has to be
    # re-measured rather than quietly meaning something else.
    assert len(good_pairings()) == 10


def test_the_ten_good_pairings_are_not_flagged():
    for question, rail in good_pairings():
        assert rule_relates_to(question, rail) is True, (question, rail)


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


def wrong_pairings():
    """Every question whose answer is not this rail's rule, paired with upi_transfer.

    Six of them: two clause 15(4) award-acceptance questions, two clause 10(1)(f) silence
    questions, and the two IMPS questions, which the agent can only answer with a UPI rail
    because the rule table has no IMPS row.
    """
    return [(case["question"], "upi_transfer")
            for case in CITATION_CASES + CITATION_PARAPHRASE_CASES
            if case["expect"] not in RULE_FOR_EXPECT]


def test_the_six_wrong_pairings_are_enumerated_and_two_are_caught():
    pairs = wrong_pairings()
    assert len(pairs) == 6
    flagged = [question for question, rail in pairs if rule_relates_to(question, rail) is False]
    assert len(flagged) == 2
    # It catches the two clause 15(4) award-acceptance questions. It misses the two clause
    # 10(1)(f) silence questions, whose words the TAT annex text shares, and it misses both IMPS
    # questions because IMPS and UPI share almost all of their vocabulary: the check can tell a
    # payment claim from an award question, not one rail from another.
    assert all("accept" in question.lower() for question in flagged)
