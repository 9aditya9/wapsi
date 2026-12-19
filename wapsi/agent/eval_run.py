"""Run the labelled cases and write the numbers the README quotes.

Tool cases and reply cases need no model. Graph cases run the real graph and
score the choices it made from its own trace, so a pass means the agent chose
correctly, not that the code can add.
"""
from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

from wapsi.agent import eval_set
from wapsi.agent.guard import check_answer, citations_in, unresolved_citations
from wapsi.agent.tools import TOOLS

OUT = Path("evals/agent_eval.json")


def run_tool_cases() -> dict:
    by_name = {tool.name: tool for tool in TOOLS}
    lookup, deadline, pay = by_name["lookup_rule"], by_name["check_deadline"], by_name["compute_compensation"]
    rows, passed = [], 0
    for case in eval_set.TOOL_CASES:
        rule = json.loads(lookup.invoke({"rail": case["rail"]}))
        due = json.loads(deadline.invoke({"rail": case["rail"], "transaction_date": case["transaction_date"],
                                          "as_of": case["as_of"]}))
        owed = json.loads(pay.invoke({"rail": case["rail"], "transaction_date": case["transaction_date"],
                                      "as_of": case["as_of"]}))
        checks = {
            "rule": rule.get("rule_id") == case["expect_rule"],
            "annex": rule.get("annex_row") == case["expect_annex"],
            "deadline": due.get("deadline") == case["expect_deadline"],
            "owed": owed.get("owed_rupees") == case["expect_owed_rupees"],
        }
        ok = all(checks.values())
        passed += ok
        rows.append({"id": case["id"], "passed": ok, "checks": checks,
                     "got": {"rule": rule.get("rule_id"), "annex": rule.get("annex_row"),
                             "deadline": due.get("deadline"), "owed": owed.get("owed_rupees")}})
    return {"total": len(rows), "passed": passed, "rows": rows}


def run_reply_cases() -> dict:
    classify = next(tool for tool in TOOLS if tool.name == "classify_bank_reply")
    rows, passed = [], 0
    for case in eval_set.REPLY_CASES:
        got = json.loads(classify.invoke({"text": case["text"]}))
        ok = got.get("kind") == case["expect_kind"]
        passed += ok
        rows.append({"id": case["id"], "passed": ok, "expected": case["expect_kind"], "got": got.get("kind")})
    return {"total": len(rows), "passed": passed, "rows": rows}


def run_graph_cases(model, tools) -> dict:
    from wapsi.agent.graph import build_graph

    graph = build_graph(model, tools=tools)
    rows = []
    for case in eval_set.GRAPH_CASES:
        start = time.monotonic()
        state = graph.invoke({"question": case["question"], "as_of": case["as_of"]})
        elapsed = time.monotonic() - start
        evidence = state.get("evidence", [])
        cited_rules = [json.loads(item).get("rule_id") for item in evidence
                       if isinstance(item, str) and item.startswith("{") and "rule_id" in item]
        owed = [json.loads(item).get("owed_rupees") for item in evidence
                if isinstance(item, str) and item.startswith("{") and "owed_rupees" in item]
        passed_guard, offenders = check_answer(state.get("draft", ""), evidence)
        checks = {
            "rule_chosen": case["expect_rule"] in cited_rules,
            "owed_computed": case["expect_owed_rupees"] in [value for value in owed if value],
            "guard": passed_guard and not state.get("failed"),
        }
        cited = citations_in(state.get("draft", ""))
        rows.append({
            "id": case["id"], "seconds": round(elapsed, 1), "checks": checks,
            "tools": state.get("tools_called", []),
            "citations_in_draft": len(cited),
            "citations_resolved": len(cited) - len(unresolved_citations(state.get("draft", ""), evidence)),
            "passed": all(checks.values()), "offenders": offenders,
            "trace": [(entry["node"], entry.get("ms", 0)) for entry in state.get("trace", [])],
            "draft": (state.get("draft") or "")[:400],
        })
    return {"total": len(rows), "passed": sum(row["passed"] for row in rows), "rows": rows}


MODEL_REPLY_PROMPT = (
    "Read this bank reply to a UPI complaint and classify it as exactly one of: "
    "refunded, rejected, needs_more_information, stall. "
    "A reply that promises to look into it without deciding anything is a stall. "
    "Answer with the single label and nothing else.\n\nReply:\n{text}"
)


def run_model_reply_cases(model) -> dict:
    rows, passed = [], 0
    for case in eval_set.MODEL_REPLY_CASES:
        start = time.monotonic()
        reply = model.invoke([("user", MODEL_REPLY_PROMPT.format(text=case["text"]))])
        text = (reply.content or "").strip().casefold()
        label = next((name for name in ("refunded", "rejected", "needs_more_information", "stall")
                      if name in text), text[:30])
        ok = label == case["expect"]
        passed += ok
        rows.append({"id": case["id"], "expected": case["expect"], "got": label,
                     "seconds": round(time.monotonic() - start, 1), "passed": ok})
    return {"total": len(rows), "passed": passed, "rows": rows}


def run_heldout(model) -> dict:
    """Regex and model on the same unseen replies, scored against the same labels."""
    classify = next(tool for tool in TOOLS if tool.name == "classify_bank_reply")
    rows = []
    regex_hits = model_hits = 0
    for case in eval_set.HELDOUT_REPLY_CASES:
        got_regex = json.loads(classify.invoke({"text": case["text"]})).get("kind")
        reply = model.invoke([("user", MODEL_REPLY_PROMPT.format(text=case["text"]))])
        text = (reply.content or "").strip().casefold()
        label = next((name for name in ("refunded", "rejected", "needs_more_information", "stall")
                      if name in text), text[:30])
        regex_ok = got_regex == case["expect_regex"]
        model_ok = label == case["expect_model"]
        regex_hits += regex_ok
        model_hits += model_ok
        rows.append({"id": case["id"], "regex": got_regex, "regex_ok": regex_ok,
                     "model": label, "model_ok": model_ok,
                     "expect_regex": case["expect_regex"], "expect_model": case["expect_model"]})
    return {"total": len(rows), "regex_passed": regex_hits, "model_passed": model_hits, "rows": rows}


def main(with_model: bool = False) -> None:
    result = {"tool_cases": run_tool_cases(), "reply_cases": run_reply_cases()}
    if with_model:
        from wapsi.agent.config import ModelConfig

        model = ModelConfig.from_env().chat()
        result["model_reply_cases"] = run_model_reply_cases(model)
        result["heldout_reply_cases"] = run_heldout(model)
        result["graph_cases"] = run_graph_cases(model, TOOLS)
    result["retrieval"] = "bm25" if not with_model else "bm25"
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))
    summary = {}
    for key, value in result.items():
        if not isinstance(value, dict):
            summary[key] = value
            continue
        summary[key] = {name: value[name] for name in ("total", "passed", "regex_passed", "model_passed")
                        if name in value}
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    import sys
    main(with_model="--model" in sys.argv)
