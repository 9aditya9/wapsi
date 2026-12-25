"""The reply path as a graph, with the same human gate the complaint path has.

`reply_reader.py` decides what a reply is and what the case does next; this puts those
three steps into a LangGraph graph so the run is durable at every transition and the
draft waits at an `interrupt()` for a person, exactly as the complaint path does. The
graph never mutates a case: it proposes the events, the caller applies them with
`reply_reader.apply_outcome`, and the case machine is still the judge of what is legal.

The state is plain data on purpose. A checkpointer has to serialise it to resume a run
in another process, and a live `Case` object is neither serialisable nor something a
resumed run should hold a second copy of.
"""
from __future__ import annotations

import time
from datetime import date
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from wapsi.agent.reply_reader import (CaseFacts, Draft, Reading, Step, check_draft,
                                      escalation_text, policy_step, reply_to_bank_text)


class ReplyState(TypedDict, total=False):
    case_id: str
    rail: str
    row_id: str
    amount_paise: int
    deadline: str
    case_state: str
    as_of: str
    complaint_deadline: str | None
    history: list[str]
    figures: dict[str, Any]
    reply: str
    reading: dict[str, Any]
    step: dict[str, Any]
    draft: dict[str, Any]
    approval: str
    failed: bool
    failure: str
    trace: list[dict[str, Any]]


def facts_from_state(state: ReplyState) -> CaseFacts:
    """Rebuild the frozen facts a reader takes, from the plain data in the graph."""
    return CaseFacts(
        case_id=state["case_id"], rail=state["rail"], row_id=state["row_id"],
        amount_paise=int(state["amount_paise"]),
        deadline=date.fromisoformat(state["deadline"]), state=state["case_state"],
        as_of=date.fromisoformat(state["as_of"]), history=tuple(state.get("history", [])),
        figures=state["figures"],
        complaint_deadline=(date.fromisoformat(state["complaint_deadline"])
                            if state.get("complaint_deadline") else None))


def initial_state(facts: CaseFacts, reply: str) -> ReplyState:
    return {
        "case_id": facts.case_id, "rail": facts.rail, "row_id": facts.row_id,
        "amount_paise": facts.amount_paise, "deadline": facts.deadline.isoformat(),
        "case_state": facts.state, "as_of": facts.as_of.isoformat(),
        "complaint_deadline": (facts.complaint_deadline.isoformat()
                               if facts.complaint_deadline else None),
        "history": list(facts.history), "figures": facts.figures, "reply": reply,
    }


def _record(state: ReplyState, node: str, detail: str, ms: float | None = None) -> None:
    entry: dict[str, Any] = {"node": node, "detail": detail}
    if ms is not None:
        entry["ms"] = round(ms, 3)
    state.setdefault("trace", []).append(entry)


def step_from_state(state: ReplyState) -> Step:
    step = state["step"]
    return Step(action=step["action"], events=tuple(step["events"]),
                reason=step["reason"], reader=step["reader"])


def build_reply_graph(reader, checkpointer=None, require_approval: bool = True):
    """Compile the reply path around a reader.

    With `require_approval`, the run stops at `interrupt()` holding the draft, and the
    checkpointer saves it, so the pause survives the process. A refusal marks the run
    failed and the caller applies nothing.
    """

    def read(state: ReplyState) -> ReplyState:
        start = time.monotonic()
        reading = reader.read(facts_from_state(state), state["reply"])
        state["reading"] = {"kind": reading.kind, "amount_paise": reading.amount_paise,
                            "quote": reading.quote, "reader": reading.reader}
        _record(state, "read", f"{reading.kind}", (time.monotonic() - start) * 1000)
        return state

    def decide(state: ReplyState) -> ReplyState:
        start = time.monotonic()
        found = state["reading"]
        reading = Reading(kind=found["kind"], amount_paise=found["amount_paise"],
                          quote=found["quote"], reader=found["reader"])
        step = reader.decide(facts_from_state(state), state["reply"], reading)
        state["step"] = {"action": step.action, "events": list(step.events),
                         "reason": step.reason, "reader": step.reader}
        _record(state, "decide", f"{step.action}", (time.monotonic() - start) * 1000)
        return state

    def draft(state: ReplyState) -> ReplyState:
        start = time.monotonic()
        found = state["reading"]
        reading = Reading(kind=found["kind"], amount_paise=found["amount_paise"],
                          quote=found["quote"], reader=found["reader"])
        written = reader.draft(facts_from_state(state), state["reply"], reading,
                               step_from_state(state))
        state["draft"] = {"text": written.text, "kind": written.kind, "failed": written.failed,
                          "failure": written.failure, "checks": written.checks}
        if written.failed:
            # A draft that states a figure code did not compute does not go to a person
            # as if it were ready: the run is failed and the reason travels with it.
            state["failed"] = True
            state["failure"] = written.failure or "draft failed"
        _record(state, "draft", written.kind, (time.monotonic() - start) * 1000)
        return state

    def approval(state: ReplyState) -> ReplyState:
        decision = interrupt({
            "awaiting": "approval",
            "reply_reading": state.get("reading", {}),
            "step": state.get("step", {}),
            "draft": state.get("draft", {}),
        })
        answer = str(decision).strip().lower()
        state["approval"] = answer
        _record(state, "approval", f"decision={answer or 'empty'}")
        if answer not in {"approve", "approved", "yes"}:
            state["failed"] = True
            existing = state.get("failure") or ""
            state["failure"] = "; ".join(part for part in (existing, "approval refused") if part)
        return state

    def close(state: ReplyState) -> ReplyState:
        _record(state, "close", "failed" if state.get("failed") else "done")
        return state

    graph = StateGraph(ReplyState)
    nodes = [("read", read), ("decide", decide), ("draft", draft)]
    if require_approval:
        nodes.append(("approval", approval))
    nodes.append(("close", close))
    for name, node in nodes:
        graph.add_node(name, node)
    graph.add_edge(START, "read")
    graph.add_edge("read", "decide")
    graph.add_edge("decide", "draft")
    graph.add_edge("draft", "approval" if require_approval else "close")
    if require_approval:
        graph.add_edge("approval", "close")
    graph.add_edge("close", END)
    if require_approval and checkpointer is None:
        checkpointer = InMemorySaver()
    return graph.compile(checkpointer=checkpointer)
