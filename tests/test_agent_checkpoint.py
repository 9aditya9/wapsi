"""The human gate as a LangGraph interrupt, and a resume after a real restart.

The case machine already had a manual version of this: a draft written to
Postgres, a stop, and a resume from the stored row. These tests exercise the
graph doing it with LangGraph's own checkpointer, including the case that
matters - the process dying at the gate and a new process picking the case up
from its last checkpoint instead of starting again.
"""
from __future__ import annotations

import sqlite3
import tempfile
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from wapsi.agent.graph import build_graph, case_config


def _graph(require_approval: bool = True, checkpointer=None):
    from tests.test_agent_graph import ScriptedModel as Fake

    return build_graph(Fake(), require_approval=require_approval, checkpointer=checkpointer)


def _nodes(state) -> list[str]:
    return [entry["node"] for entry in state.get("trace", [])]


def test_the_run_pauses_at_the_human_gate_and_resumes():
    graph = _graph()
    config = case_config("case-pause")

    paused = graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"}, config)
    assert "__interrupt__" in paused
    assert paused.get("draft")
    assert "close" not in _nodes(paused)
    assert paused["__interrupt__"][0].value["awaiting"] == "approval"

    done = graph.invoke(Command(resume="approve"), config)
    assert done["approval"] == "approve"
    assert not done.get("failed")
    assert _nodes(done)[-1] == "close"
    assert "approval" in _nodes(done)


def test_a_refusal_marks_the_run_failed_rather_than_sending():
    graph = _graph()
    config = case_config("case-refuse")
    graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"}, config)
    done = graph.invoke(Command(resume="no"), config)
    assert done["failed"]
    assert "approval refused" in done["failure"]


def test_a_new_process_resumes_from_the_checkpoint_instead_of_starting_over():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "checkpoints.sqlite"
        config = case_config("case-restart")

        # First process: run to the gate, then go away without resuming.
        conn = sqlite3.connect(path, check_same_thread=False)
        first = build_graph(_fake_model(), require_approval=True, checkpointer=SqliteSaver(conn))
        paused = first.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"}, config)
        assert "__interrupt__" in paused
        research_before = _nodes(paused).count("research")
        conn.close()

        # Second process: a new graph, a new connection, the same thread.
        conn2 = sqlite3.connect(path, check_same_thread=False)
        second = build_graph(_fake_model(), require_approval=True, checkpointer=SqliteSaver(conn2))
        done = second.invoke(Command(resume="approve"), config)
        conn2.close()

        assert done["approval"] == "approve"
        assert _nodes(done)[-1] == "close"
        # It continued from the checkpoint: research did not run a second time.
        assert _nodes(done).count("research") == research_before


def _fake_model():
    from tests.test_agent_graph import ScriptedModel as Fake

    return Fake()


def test_without_the_gate_the_graph_is_unchanged():
    graph = _graph(require_approval=False)
    state = graph.invoke({"question": "What does the bank owe?", "as_of": "2026-11-30"})
    assert "approval" not in _nodes(state)
    assert _nodes(state)[-1] == "close"
