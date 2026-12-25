"""A refused clause lookup has to show up in the answer, not vanish.

Measured before this existed: asked "After the Ombudsman decides in my favour, how long do I
have to accept the money?", retrieval returned nothing, the graph carried on, and the run
closed with "Under RBI-TAT-UPI-4A (annex 4(a)) the bank owes 1,100.00 rupees" - a TAT claim in
answer to a question about clause 15(4), cited and traced, guard passed. Provenance was
perfect and the answer was about something else. These tests hold the three places that now
have to agree: the state records the refusal, the draft is told about it, and the guard
refuses a clause the lookup never produced.
"""
from datetime import date

from langchain_core.messages import AIMessage

from wapsi.agent import guard
from wapsi.agent.graph import build_graph

REFUSED = "After the Ombudsman decides in my favour, how long do I have to accept the money?"


class Scripted:
    """Calls the two deterministic tools, then answers with the draft it is given."""

    def __init__(self, draft: str):
        self.draft = draft
        self.prompts: list[str] = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        parts = [m[1] if isinstance(m, tuple) else getattr(m, "content", "") for m in messages]
        prompt = "\n".join(str(part) for part in parts)
        self.prompts.append(prompt)
        if "lookup_rule" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "lookup_rule", "args": {"rail": "upi_transfer"}, "id": "c1"},
                {"name": "compute_compensation",
                 "args": {"rail": "upi_transfer", "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c2"}])
        if "compute_compensation" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "compute_compensation",
                 "args": {"rail": "upi_transfer", "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c3"}])
        if "Write the short complaint" in prompt:
            return AIMessage(content=self.draft)
        return AIMessage(content="PASS")


HONEST = ("No clause was found for this question, so I cannot say which rule applies. "
          "For reference, the computation for RBI-TAT-UPI-4A gives 1,100.00 rupees, indicative only.")


def run(draft):
    model = Scripted(draft)
    state = build_graph(model).invoke({"question": REFUSED, "as_of": "2026-11-30"})
    return state, model


def test_the_refused_lookup_is_recorded_in_the_state_and_the_trace():
    state, _ = run(HONEST)
    assert state["clause_missing"] is True
    details = [step["detail"] for step in state["trace"] if step["node"] == "research"]
    assert "no clause found for this question" in details


def test_the_draft_is_told_to_state_no_rule_and_to_call_the_figure_indicative():
    _, model = run(HONEST)
    drafting = [prompt for prompt in model.prompts if "Write the short complaint" in prompt]
    assert drafting and "No clause was found for this question" in drafting[0]
    assert "indicative only" in drafting[0]


def test_the_draft_instruction_and_the_paragraph_do_not_contradict_each_other():
    # The base instruction used to end "Cite the annex row and rule id" while the paragraph
    # below it forbade exactly that, and a model reading both does something the guard cannot
    # catch, because a rule id in the tool results is allowed.
    _, model = run(HONEST)
    drafting = [prompt for prompt in model.prompts if "Write the short complaint" in prompt][0]
    assert "Cite the annex row and rule id." not in drafting
    assert "Cite no clause" in drafting
    # And the distinction it was trying to make is stated rather than implied.
    assert "as the source of the figure" in drafting
    assert "must not present it as the rule that answers the question" in drafting


def test_an_honest_answer_with_the_rule_id_and_no_clause_passes():
    state, _ = run(HONEST)
    assert not state.get("failed")
    assert state["guard_failed"] is False
    assert "1,100.00" in state["draft"]


def test_a_clause_the_lookup_never_returned_is_refused():
    state, _ = run("Under clause 15(4) the bank owes 1,100.00 rupees.")
    assert state["failed"] is True
    assert "unsupported citations" in state["failure"]


def test_a_lookup_that_found_a_clause_is_unchanged():
    # The same refusal logic must not fire on the ordinary path.
    model = Scripted(HONEST)
    state = build_graph(model).invoke({"question": "How long for a UPI reversal?",
                                       "as_of": "2026-11-30"})
    assert state.get("clause_missing") is False


def test_the_guard_refuses_a_clause_only_when_the_lookup_failed():
    # No amount in this text, so only the citation check can decide it.
    text = "Under clause 15(4) the bank must reverse the payment."
    passed, offenders = guard.check_answer(text, ["RBI-TAT-UPI-4A"],
                                           citation_evidence=['{"found": false}'],
                                           clause_lookup_failed=True)
    assert not passed and offenders["citations"] == ["clause154"]
    passed_again, offenders_again = guard.check_answer(
        text, ["RBI-TAT-UPI-4A", "clause 15(4)"], citation_evidence=['{"found": false}'],
        clause_lookup_failed=False)
    assert passed_again and offenders_again == {"money": [], "citations": []}


def test_a_confidently_wrong_but_uncited_answer_still_passes_the_guard():
    # The boundary of what this patch does. It converts a silence into a documented behaviour:
    # the run says no clause was found and cites nothing. It does not make the answer correct.
    # An answer that is wrong and cites nothing passes, because the guard checks provenance.
    state, _ = run("The bank owes 1,100.00 rupees and you should accept whatever it offers.")
    assert state["clause_missing"] is True
    assert not state.get("failed")
    assert state["guard_failed"] is False
