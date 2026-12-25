"""The reply path as a graph: durable at every step, and gated by a person.

The point of the gate is that a draft of an escalation does not reach anyone until the
user has seen it, and that the pause survives the process. The restart test is the one
that proves it: a second graph, a second connection, and the reply is not read twice.
"""
from __future__ import annotations

import sqlite3
import tempfile
from datetime import date
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from wapsi import cases
from wapsi.agent.graph import case_config
from wapsi.agent.reply_graph import build_reply_graph, initial_state
from wapsi.agent.reply_reader import StubReplyReader, facts_for

DAY = date(2026, 11, 2)
LATE = date(2026, 11, 14)
REPLY = "The transaction was authorised by you."


def facts():
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", DAY))
    case.apply("draft_ready", actor="agent", at=DAY)
    case.apply("approve", actor="user", at=DAY)
    case.apply("send", actor="agent", at=DAY)
    case.apply("record_sent", actor="agent", at=DAY)
    return facts_for(case, LATE, ["complaint sent"])


def nodes(state) -> list[str]:
    return [entry["node"] for entry in state.get("trace", [])]


def test_the_run_pauses_at_the_gate_holding_the_draft():
    graph = build_reply_graph(StubReplyReader())
    paused = graph.invoke(initial_state(facts(), REPLY), case_config("reply-pause"))

    assert "__interrupt__" in paused
    assert paused["draft"]["kind"] == "escalation"
    assert paused["step"]["action"] == "escalate"
    assert "close" not in nodes(paused)
    assert paused["__interrupt__"][0].value["awaiting"] == "approval"


def test_an_approval_closes_the_run_and_a_refusal_fails_it():
    graph = build_reply_graph(StubReplyReader())
    config = case_config("reply-approve")
    graph.invoke(initial_state(facts(), REPLY), config)
    done = graph.invoke(Command(resume="approve"), config)
    assert done["approval"] == "approve" and not done.get("failed")
    assert nodes(done)[-1] == "close"

    graph2 = build_reply_graph(StubReplyReader())
    config2 = case_config("reply-refuse")
    graph2.invoke(initial_state(facts(), REPLY), config2)
    refused = graph2.invoke(Command(resume="no"), config2)
    assert refused["failed"] and "approval refused" in refused["failure"]


def test_a_new_process_resumes_from_the_checkpoint_instead_of_reading_again():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "reply.sqlite"
        config = case_config("reply-restart")

        conn = sqlite3.connect(path, check_same_thread=False)
        first = build_reply_graph(StubReplyReader(), checkpointer=SqliteSaver(conn))
        paused = first.invoke(initial_state(facts(), REPLY), config)
        assert "__interrupt__" in paused
        reads_before = nodes(paused).count("read")
        conn.close()

        conn2 = sqlite3.connect(path, check_same_thread=False)
        second = build_reply_graph(StubReplyReader(), checkpointer=SqliteSaver(conn2))
        done = second.invoke(Command(resume="approve"), config)
        conn2.close()

        assert nodes(done)[-1] == "close"
        assert nodes(done).count("read") == reads_before


def test_without_the_gate_the_graph_closes_straight_away():
    graph = build_reply_graph(StubReplyReader(), require_approval=False)
    state = graph.invoke(initial_state(facts(), REPLY), case_config("reply-nogate"))
    assert "approval" not in nodes(state)
    assert nodes(state)[-1] == "close"


def test_a_draft_that_fails_the_guard_fails_the_run():
    class Inventing(StubReplyReader):
        name = "inventing"

        def draft(self, facts, reply, reading, step):
            from wapsi.agent.reply_reader import Draft
            return Draft("DRAFT. The bank owes Rs. 4,250.00.", "escalation", failed=True,
                         failure="untraceable amounts: 4250.00", checks={"passed": False})

    graph = build_reply_graph(Inventing(), require_approval=False)
    state = graph.invoke(initial_state(facts(), REPLY), case_config("reply-invented"))
    assert state["failed"]
    assert "4250.00" in state["failure"]
