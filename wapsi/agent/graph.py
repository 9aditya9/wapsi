"""The case lifecycle as a LangGraph state graph.

The graph is not a toy beside the case machine: its nodes are the states a case
already moves through, and its edges are the transitions the case machine
allows. The model decides what to look up, what to claim and how to word it;
the tools compute every figure and the guard refuses an untraceable one.
"""
from __future__ import annotations

import json
import time
from typing import Any, TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from wapsi.agent import guard, relevance
from wapsi.agent.retrieval_tool import search_rules
from wapsi.agent.tools import TOOLS

SYSTEM = (
    "You handle Indian bank complaint cases. State only figures a tool returned. "
    "Call a tool instead of calculating. If the deadline has not passed, say nothing is claimed."
)


def _rail_from(results: list[str]) -> str:
    """The rail a lookup_rule result names, or "" when no result named one."""
    for result in results:
        try:
            data = json.loads(result)
        except (TypeError, ValueError):
            continue
        if isinstance(data, dict) and data.get("rail"):
            return str(data["rail"])
    return ""


def _compact(evidence: list[str], limit: int = 3) -> str:
    """Keep the prompts short: prefill is the expensive half on a local model."""
    kept = []
    for item in evidence[:limit]:
        text = " ".join(str(item).split())
        kept.append(text[:300])
    return "\n".join(kept)


class CaseState(TypedDict, total=False):
    question: str
    as_of: str
    rail: str
    transaction_date: str
    already_paid_paise: int
    evidence: list[str]
    clauses: list[str]
    clause_missing: bool
    rail_unrelated: bool
    draft: str
    attempts: int
    approval: str
    trace: list[dict[str, Any]]
    tools_called: list[str]
    failed: bool
    step_failed: bool
    guard_failed: bool
    failure: str


def _record(state: CaseState, node: str, detail: str) -> None:
    state.setdefault("trace", []).append({"node": node, "detail": detail})


def _tool_call(model, messages, tools, called: list[str] | None = None):
    """Ask the model for tool calls, run them, and return (results, assistant_text).

    A tool that refuses bad arguments returns its error as the result, so the
    model can correct itself on the next step instead of the run dying.
    `called` collects the tool names in the order the model asked for them, so
    the eval can report what a node cost in tool calls, not only in seconds.
    """
    bound = model.bind_tools(tools)
    reply = bound.invoke(messages)
    results: list[str] = []
    for call in getattr(reply, "tool_calls", []) or []:
        name, args = call["name"], call.get("args", {})
        if called is not None:
            called.append(name)
        tool = next((item for item in tools if item.name == name), None)
        if tool is None:
            results.append(f"error: no tool named {name}")
            continue
        try:
            results.append(str(tool.invoke(args)))
        except Exception as error:  # the model gets the reason, not a traceback
            results.append(f"error: {type(error).__name__}: {error}")
    return results, (reply.content if isinstance(reply.content, str) else "")


def _require_tools(model, messages, tools, node: str, state: CaseState) -> list[str]:
    """Run the node's tool step, insisting on at least one tool call.

    The graph knows this step cannot be answered without a tool, so a model that
    volunteers prose instead gets one explicit nudge and then the run is marked
    failed rather than allowed to invent a rule.
    """
    called: list[str] = []
    results, _ = _tool_call(model, messages, tools, called)
    state.setdefault("tools_called", []).extend(called)
    if results:
        return results
    nudge = list(messages) + [
        ("user", "You did not call a tool. This step cannot be answered without one. "
                 "Call exactly one tool now, with arguments taken from the case."),
    ]
    called = []
    results, _ = _tool_call(model, nudge, tools, called)
    state.setdefault("tools_called", []).extend(called)
    if not results:
        state["step_failed"] = True
        state["failed"] = True
        state["failure"] = f"{node}: the model answered without calling a tool"
    return results


def case_config(case_id: str) -> dict:
    """The config that ties a case to its own checkpoint thread."""
    return {"configurable": {"thread_id": case_id}}


def build_graph(model, tools=None, max_attempts: int = 2, checkpointer=None,
                require_approval: bool = False, require_relevance: bool = False):
    """Compile the case graph around a LangChain chat model.

    With `require_approval`, the graph stops at a human gate using LangGraph's
    own `interrupt()` and a checkpointer, instead of stopping by convention: the
    run is durable at every node transition, and the approval is a resumable
    pause rather than a draft left sitting in a variable. The Postgres case
    table stays the audit record of what happened; the checkpointer is the
    execution state that makes the pause and the resume possible. They are
    different things and both are kept.
    """
    tools = tools or TOOLS
    by_name = {tool.name: tool for tool in tools}

    def ingest(state: CaseState) -> CaseState:
        _record(state, "ingest", f"question={state.get('question', '')[:120]}")
        return state

    def research(state: CaseState) -> CaseState:
        """One decision: which rule applies, and what does it entitle.

        The clause is retrieved in code, before the model speaks, because a
        measured experiment showed what happens when the model is offered a
        reader and a decider together: it prefers the reader and skips the rule
        lookup (4/4 down to 1/4 on the same cases). Retrieval is therefore not a
        choice the model makes. What it decides is which rule applies and what
        that rule entitles, and the tools still compute the figure.
        """
        retrieved = str(search_rules.invoke({"question": state["question"]}))
        state.setdefault("clauses", []).append(retrieved)
        # A refused lookup is a fact about the case, not a silence. It is recorded here and
        # acted on in the draft and the guard, because a run that carries on regardless
        # answers a different question with perfect provenance - measured: a question about
        # the award-acceptance window came back as a TAT claim, cited and traced, guard passed.
        try:
            state["clause_missing"] = not json.loads(retrieved).get("found")
        except ValueError:
            state["clause_missing"] = True
        _record(state, "research", "no clause found for this question"
                if state["clause_missing"] else "clause retrieved in code")
        messages = [
            ("system", SYSTEM),
            ("user", f"Case question: {state['question']}\nAs of {state['as_of']}. "
                     f"Relevant clause text:\n{_compact([retrieved], 1)}\n"
                     "Call lookup_rule with the rail, then call compute_compensation with the same rail, "
                     "the transaction date and the as-of date. Both in this turn if you can."),
        ]
        results = _require_tools(model, messages, tools, "research", state)
        state.setdefault("evidence", []).extend(results)
        _record(state, "research", f"tool results={len(results)}")
        if require_relevance:
            # Off by default and measured before it is trusted: see wapsi/agent/relevance.py
            # for the false-positive rate and the case it does not catch.
            rail = _rail_from(results)
            related = relevance.rule_relates_to(state["question"], rail) if rail else None
            state["rail_unrelated"] = related is False
            if state["rail_unrelated"]:
                _record(state, "research", f"the {rail} rule shares no term with the question")
        return state

    def assess(state: CaseState) -> CaseState:
        """The second decision: what does the rule entitle, computed by code.

        Kept separate from research after measuring the merge: one node that
        asks for both made the model call the same tool twice and cost the same
        wall time, so the split stays until the merge is shown to help.
        """
        messages = [
            ("system", SYSTEM),
            ("user", f"Question: {state['question']}\nAs of {state['as_of']}\n"
                     f"Tool results so far:\n" + _compact(state.get("evidence", [])) +
                     "\nCall compute_compensation with the rail you found, the transaction date "
                     "and the as-of date."),
        ]
        results = _require_tools(model, messages, tools, "assess", state)
        state.setdefault("evidence", []).extend(results)
        _record(state, "assess", f"tool results={len(results)}")
        return state

    def draft(state: CaseState) -> CaseState:
        # What may be cited depends on whether a clause was found: the instruction and the
        # paragraph below have to agree, or the model reads two rules at once and the guard
        # cannot tell which one it followed.
        citation = ("Cite no clause: no rule id, annex row or clause number may be presented as "
                    "the rule that answers the question."
                    if state.get("clause_missing") else "Cite the annex row and rule id.")
        messages = [
            ("system", SYSTEM),
            ("user", f"Question: {state['question']}\n"
                     f"Only these tool results are true:\n" + _compact(state.get("evidence", [])) +
                     f"\nWrite the short complaint or answer. {citation} "
                     "Do not state any amount that is not in the tool results."),
        ]
        if state.get("clause_missing"):
            messages.append(("user",
                             "No clause was found for this question. Say so plainly in the answer. "
                             "You may name the rule id the computation used as the source of the "
                             "figure, and you must not present it as the rule that answers the "
                             "question. Call the figure indicative only."))
        if state.get("failure"):
            # A re-draft after the guard refused the last one. The guard's own
            # complaint goes in the prompt, because asking again with the same
            # words is how the model repeats the same mistake.
            messages.append(("user", f"The previous draft was refused: {state['failure']}. "
                                     "Rewrite it without that error."))
        reply = model.invoke(messages)
        text = reply.content if isinstance(reply.content, str) else str(reply.content)
        state["draft"] = text
        _record(state, "draft", f"{len(text)} chars")
        return state

    def guardrail(state: CaseState) -> CaseState:
        passed, offenders = guard.check_answer(state.get("draft", ""), state.get("evidence", []),
                                               citation_evidence=state.get("clauses", []),
                                               clause_lookup_failed=bool(state.get("clause_missing")))
        # A node that already failed the run (a step that answered without
        # calling a tool) must stay failed: this line used to overwrite it, so a
        # run that never called a tool closed as done.
        state["guard_failed"] = not passed
        state["failed"] = (bool(state.get("step_failed")) or not passed
                           or bool(state.get("rail_unrelated")))
        if state.get("rail_unrelated"):
            existing = state.get("failure") or ""
            state["failure"] = "; ".join(part for part in (
                existing,
                "the rule the agent picked shares no term with the question, so a person "
                "should look at this case") if part)
        if not passed:
            state["attempts"] = state.get("attempts", 0) + 1
            parts = []
            if offenders["money"]:
                parts.append("untraceable amounts: " + ", ".join(offenders["money"]))
            if offenders["citations"]:
                parts.append("unsupported citations: " + ", ".join(offenders["citations"]))
            # Keep what an earlier node said: a run can fail for more than one
            # reason and the first one is often the real one.
            existing = state.get("failure") or ""
            state["failure"] = "; ".join(part for part in (existing, "; ".join(parts)) if part)
        _record(state, "guard", "pass" if passed else state["failure"])
        return state

    def approval(state: CaseState) -> CaseState:
        """The human gate, as a LangGraph interrupt rather than a convention.

        `interrupt()` raises out of the node and the checkpointer saves the run
        where it stands, so the process can die here and resume later with
        `Command(resume=...)`. Whatever the person answers comes back as the
        return value of the same call.
        """
        decision = interrupt({
            "awaiting": "approval",
            "draft": state.get("draft", ""),
            "failure": state.get("failure", ""),
        })
        answer = str(decision).strip().lower()
        state["approval"] = answer
        _record(state, "approval", f"decision={answer or 'empty'}")
        if answer not in {"approve", "approved", "yes", "send"}:
            state["failed"] = True
            existing = state.get("failure") or ""
            state["failure"] = "; ".join(part for part in (existing, "approval refused") if part)
        return state

    def close(state: CaseState) -> CaseState:
        _record(state, "close", "failed" if state.get("failed") else "done")
        return state

    def timed(name, fn):
        """Record how long each node took, so latency is attributed, not guessed."""
        def wrapped(state: CaseState) -> CaseState:
            start = time.monotonic()
            out = fn(state)
            elapsed_ms = int((time.monotonic() - start) * 1000)
            for entry in reversed(out.get("trace", [])):
                if entry.get("node") == name and "ms" not in entry:
                    entry["ms"] = elapsed_ms
                    break
            return out
        return wrapped

    graph = StateGraph(CaseState)
    nodes = [("ingest", ingest), ("research", research), ("assess", assess),
             ("draft", draft), ("guard", guardrail)]
    if require_approval:
        nodes.append(("approval", approval))
    nodes.append(("close", close))
    for name, node in nodes:
        graph.add_node(name, timed(name, node))
    graph.add_edge(START, "ingest")
    graph.add_edge("ingest", "research")
    graph.add_edge("research", "assess")
    graph.add_edge("assess", "draft")
    def revise_or_finish(state: CaseState) -> str:
        """One re-draft when the guard refused the last one, then stop.

        The retry exists for a spelling error in an id, which the guard is right
        to refuse and a model can fix when it is told what it got wrong. It does
        not loop: the second refusal closes the run as failed. A step failure -
        a node that answered without calling a tool - is not retried here,
        because asking again with the same prompt gets the same answer.
        """
        if state.get("guard_failed") and not state.get("step_failed") \
                and state.get("attempts", 0) < max_attempts:
            return "draft"
        if state.get("failed"):
            return "close"
        return "approval" if require_approval else "close"

    after_guard = "approval" if require_approval else "close"
    routes = {"draft": "draft", "close": "close"}
    if require_approval:
        routes["approval"] = "approval"
    graph.add_edge("draft", "guard")
    graph.add_conditional_edges("guard", revise_or_finish, routes)
    if require_approval:
        graph.add_edge("approval", "close")
    graph.add_edge("close", END)
    if require_approval and checkpointer is None:
        checkpointer = InMemorySaver()
    return graph.compile(checkpointer=checkpointer)
