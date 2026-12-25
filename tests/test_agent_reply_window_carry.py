"""The complaint date has to survive the trip through the graph.

Scheme 2026 clause 10(1)(f) counts the 30-day wait from the day the entity received the
complaint, not from the day the payment failed. The reader knows that, and the graph hands
it the frozen facts: if the carry-through is dropped the reader falls back to the reversal
deadline, which is a different date by up to a month, and a case that is still inside the
wait escalates as if the wait were over. Nothing else in the suite notices, so this test
pins the date in the state and pins the decision it changes.
"""
from __future__ import annotations

from datetime import date

from wapsi import cases
from wapsi.agent.graph import case_config
from wapsi.agent.reply_graph import build_reply_graph, initial_state
from wapsi.agent.reply_reader import StubReplyReader, facts_for

SENT = date(2026, 11, 2)
ACKNOWLEDGEMENT = "We are looking into it and will revert shortly."


def facts_at(as_of: date):
    case = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=180000, deadline=cases.deadline_for("upi_transfer", SENT))
    case.apply("draft_ready", actor="agent", at=SENT)
    case.apply("approve", actor="user", at=SENT)
    case.apply("send", actor="agent", at=SENT)
    case.apply("record_sent", actor="agent", at=SENT)
    return facts_for(case, as_of, ["complaint sent 2026-11-02"])


def test_the_complaint_date_reaches_the_graph_state():
    frozen = facts_at(date(2026, 11, 20))
    state = initial_state(frozen, ACKNOWLEDGEMENT)
    assert state["complaint_deadline"] == "2026-12-02"
    # And the reversal deadline is a different date, which is why the two cannot be swapped.
    assert state["deadline"] == "2026-11-03"


def test_inside_the_wait_an_acknowledgement_waits_even_though_the_reversal_is_late():
    # 2026-11-20 is past the reversal deadline and inside the 30-day wait from the complaint.
    # Without the carry-through the reader compares against 2026-11-03 and escalates.
    graph = build_reply_graph(StubReplyReader(), require_approval=False)
    state = graph.invoke(initial_state(facts_at(date(2026, 11, 20)), ACKNOWLEDGEMENT),
                         case_config("reply-window-open"))
    assert state["step"]["action"] == "wait"
    assert "escalation_drafted" not in str(state.get("draft", {}))


def test_after_the_wait_the_same_reply_escalates():
    graph = build_reply_graph(StubReplyReader(), require_approval=False)
    state = graph.invoke(initial_state(facts_at(date(2026, 12, 5)), ACKNOWLEDGEMENT),
                         case_config("reply-window-closed"))
    assert state["step"]["action"] == "escalate"
