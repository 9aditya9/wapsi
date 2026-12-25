"""The graph runs end to end with a scripted model, and the guard catches invention.

CI and the unit tests use this fake so they stay fast and keyless; the demo and
the published eval run a real local model.
"""
from datetime import date

from langchain_core.messages import AIMessage

from wapsi.agent.graph import build_graph
from wapsi.agent.tools import TOOLS


class ScriptedModel:
    """Answers each node's prompt with a tool call or fixed text."""

    def __init__(self, invent: str | None = None):
        self.invent = invent
        self.calls: list[str] = []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        # Match against the whole conversation, not the last message: a retry
        # appends the guard's complaint, so the original instruction is no longer
        # the final message and a last-message matcher falls through to "PASS".
        parts = []
        for message in messages:
            parts.append(message[1] if isinstance(message, tuple) else getattr(message, "content", ""))
        prompt = "\n".join(str(part) for part in parts)
        self.calls.append(prompt[:40])
        if "lookup_rule" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "lookup_rule", "args": {"rail": "upi_transfer"}, "id": "c1"},
                {"name": "compute_compensation",
                 "args": {"rail": "upi_transfer", "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c2"},
            ])
        if "compute_compensation" in prompt:
            return AIMessage(content="", tool_calls=[
                {"name": "compute_compensation",
                 "args": {"rail": "upi_transfer", "transaction_date": "2026-11-18",
                          "as_of": "2026-11-30"}, "id": "c3"},
            ])
        if "Write the short complaint" in prompt:
            amount = self.invent or "1,100.00"
            return AIMessage(content=f"Under RBI-TAT-UPI-4A (annex 4(a)) the bank owes {amount} rupees.")
        return AIMessage(content="PASS")


def test_the_graph_runs_and_the_guard_passes_a_traced_amount():
    model = ScriptedModel()
    graph = build_graph(model)
    state = graph.invoke({"question": "What does the bank owe for a failed UPI transfer?",
                          "as_of": "2026-11-30"})
    assert not state.get("failed")
    assert "1,100.00" in state["draft"]
    nodes = [step["node"] for step in state["trace"]]
    assert nodes[0] == "ingest" and "guard" in nodes and nodes[-1] == "close"
    assert any("owed_paise" in item for item in state["evidence"])


def test_the_guard_stops_an_invented_amount_and_the_run_fails():
    model = ScriptedModel(invent="1,800.00")
    graph = build_graph(model)
    state = graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"})
    assert state["failed"]
    assert "1800.00" in state["failure"]


def test_the_tools_compute_from_the_rule_table():
    deadline = next(tool for tool in TOOLS if tool.name == "check_deadline")
    assert '"deadline": "2026-11-19"' in deadline.invoke(
        {"rail": "upi_transfer", "transaction_date": "2026-11-18", "as_of": "2026-11-30"})
    pay = next(tool for tool in TOOLS if tool.name == "compute_compensation")
    result = pay.invoke({"rail": "upi_transfer", "transaction_date": "2026-11-18",
                         "as_of": "2026-11-30"})
    assert '"owed_paise": 110000' in result


def test_the_graph_has_no_critique_step():
    """The critique node changed nothing and cost a model call, so it was removed."""
    model = ScriptedModel()
    graph = build_graph(model)
    state = graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"})
    nodes = [step["node"] for step in state["trace"]]
    assert "critique" not in nodes
    assert nodes[-1] == "close"
