"""A run that never called a tool stays failed.

The guardrail used to assign state["failed"] = not passed, which discarded the
failure an earlier node had recorded, so a model that answered without calling a
tool closed as done. The README said that run is marked failed; this is the test
that makes it true.
"""
from __future__ import annotations

from langchain_core.messages import AIMessage

from wapsi.agent.graph import build_graph


class NoToolModel:
    """A model that never asks for a tool, whatever it is asked."""

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        return AIMessage(content="The bank owes Rs. 0.00.")


def test_a_run_with_no_tool_call_is_marked_failed():
    graph = build_graph(NoToolModel())
    state = graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"})
    assert state["failed"]
    assert "without calling a tool" in state["failure"]
