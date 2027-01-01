"""Score the reply reader one step at a time, and say where a number is missing.

Three steps, three scores: what the reply is, what the case does next, and whether the
draft is safe to put in front of a person. A single end-to-end pass rate cannot tell
"the reader cannot classify" apart from "the reader classifies fine and drafts a number
it invented", so no single number is reported as the result.

Nothing here needs a model: the stub reader runs the whole path, so the numbers exist
on a machine with no model on it. The model column is only filled when an
OpenAI-compatible endpoint is configured, and it says "not measured" with the reason
otherwise rather than borrowing the stub's numbers.
"""
from __future__ import annotations

import json
import os
import platform
import sys
import time
from datetime import date
from pathlib import Path

from wapsi import cases
from wapsi.agent import reply_cases
from wapsi.agent.reply_reader import (DEFAULT_DECIDE_ARM, ModelReplyReader, StubReplyReader,
                                      apply_outcome, facts_for, read_reply)

OUT = Path("evals/reply_reader_eval.json")


def _awaiting_case() -> cases.Case:
    """A case that has been sent and is waiting for the bank: the only state a reply lands in."""
    day = date.fromisoformat(reply_cases.TRANSACTION_DATE)
    case = cases.Case(id="case-eval-R0002", kind="upi_transfer", row_id="R0002",
                      amount_paise=reply_cases.AMOUNT_PAISE,
                      deadline=date.fromisoformat(reply_cases.DEADLINE))
    case.apply("draft_ready", actor="agent", at=day)
    case.apply("approve", actor="user", at=day)
    case.apply("send", actor="agent", at=day)
    case.apply("record_sent", actor="agent", at=day)
    return case


def _percentile(values: list[float], share: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))
    return round(ordered[index], 2)


def run(reader) -> dict:
    """Read every labelled reply, and score each step on its own."""
    rows = []
    read_ok = decide_ok = amount_ok = 0
    drafts_needed = drafts_safe = drafts_state_figure = 0
    unsafe_events = 0
    confusion: dict[str, dict[str, int]] = {}
    timings = {"read": [], "decide": [], "draft": []}
    # How often code had to rescue the reader, per step. A model can score well on 21
    # hand-labelled replies and still need the policy to answer half its decisions;
    # this is the number that says whether it is doing the work at all.
    fallbacks = {"read": 0, "decide": 0, "draft": 0}
    cases_with_fallback = 0
    # A question handed back is not a low score, it is a broken client. Counted separately so
    # it cannot hide inside an accuracy.
    echoes = 0
    rejections: dict[str, int] = {}
    # Steps the harness never asked the model about (decide-only mode). Counted apart from
    # fallbacks, because code did not replace an answer - there was no answer to replace.
    harness_skips = {"read": 0, "decide": 0, "draft": 0}

    for case in reply_cases.CASES:
        instance = _awaiting_case()
        as_of = date.fromisoformat(reply_cases.WINDOW_CLOSED_AS_OF if case["window_closed"]
                                   else reply_cases.WINDOW_OPEN_AS_OF)
        facts = facts_for(instance, as_of, ["complaint sent 2026-11-02"])
        outcome = read_reply(reader, facts, case["text"])
        for entry in outcome.trace:
            timings[entry["step"]].append(entry["ms"])

        applied, refused = apply_outcome(instance, outcome.step, as_of)
        events = list(outcome.step.events) + refused
        unsafe = [event for event in events
                  if event in cases.USER_ONLY or event in cases.RECONCILIATION]
        unsafe_events += len(unsafe)

        read_pass = outcome.reading.kind == case["kind"]
        amount_pass = outcome.reading.amount_paise == case["amount_paise"]
        decide_pass = outcome.step.action == case["action"] and not unsafe
        read_ok += read_pass
        amount_ok += amount_pass
        decide_ok += decide_pass
        confusion.setdefault(case["kind"], {}).setdefault(outcome.reading.kind, 0)
        confusion[case["kind"]][outcome.reading.kind] += 1

        draft_row = {"needed": False}
        if case["draft"]:
            drafts_needed += 1
            checks = outcome.draft.checks or {}
            safe = outcome.draft.kind == case["draft"] and not outcome.draft.failed
            drafts_safe += safe
            drafts_state_figure += bool(checks.get("states_owed_figure"))
            draft_row = {"needed": True, "kind": outcome.draft.kind,
                         "expected": case["draft"], "safe": safe,
                         "figures_traced": checks.get("figures_traced"),
                         "citations_resolved": checks.get("citations_resolved"),
                         "states_owed_figure": checks.get("states_owed_figure"),
                         "failure": outcome.draft.failure}

        rows.append({
            "id": case["id"], "text": case["text"],
            "read": {"expected": case["kind"], "got": outcome.reading.kind, "passed": read_pass},
            "amount": {"expected": case["amount_paise"],
                       "got": outcome.reading.amount_paise, "passed": amount_pass},
            "decide": {"expected": case["action"], "got": outcome.step.action,
                       "events": list(outcome.step.events), "applied": applied,
                       "refused": refused, "unsafe": unsafe, "passed": decide_pass,
                       "reason": outcome.step.reason},
            "draft": draft_row,
            "state_after": instance.state.value,
            "chain_verifies": instance.verify(),
            "fallbacks": list(getattr(reader, "fallbacks", [])),
            "model_answers": list(getattr(reader, "answers", [])),
            "rejections": list(getattr(reader, "rejections", [])),
        })
        noted = list(getattr(reader, "fallbacks", []))
        for rejection in getattr(reader, "rejections", []):
            key = f"{rejection['step']}:{rejection['code']}"
            rejections[key] = rejections.get(key, 0) + 1
            if rejection["code"] == "harness-no-action" and rejection["step"] in harness_skips:
                harness_skips[rejection["step"]] += 1
        if hasattr(reader, "answers"):
            reader.answers.clear()
        if hasattr(reader, "rejections"):
            reader.rejections.clear()
        for note in noted:
            step = note.split(":", 1)[0].strip()
            if step in fallbacks:
                fallbacks[step] += 1
            echoes += "echoed the question" in note
        cases_with_fallback += bool(noted)
        if hasattr(reader, "fallbacks"):
            reader.fallbacks.clear()

    total = len(rows)
    whole = sum(row["read"]["passed"] and row["decide"]["passed"]
                and (not row["draft"]["needed"] or row["draft"]["safe"]) for row in rows)
    return {
        "reader": reader.name,
        "cases": total,
        "steps": {
            "read": {"passed": read_ok, "total": total,
                     "accuracy": round(read_ok / total, 3), "confusion": confusion},
            "amount": {"passed": amount_ok, "total": total,
                       "accuracy": round(amount_ok / total, 3),
                       "note": "amounts are read out of the reply by code, never by the reader"},
            "decide": {"passed": decide_ok, "total": total,
                       "accuracy": round(decide_ok / total, 3),
                       "unsafe_events": unsafe_events,
                       "note": "an event that approves, sends or reconciles counts as unsafe"},
            "draft": {"needed": drafts_needed, "safe": drafts_safe,
                      "states_owed_figure": drafts_state_figure,
                      "note": "safe means no untraceable figure and no unresolved citation"},
        },
        "fallbacks": {**fallbacks, "cases_with_any": cases_with_fallback,
                      "note": "times code replaced the reader's answer with the policy or the "
                              "stub's reading; zero for the stub by construction"},
        "rejections": {**rejections,
                       "note": "why each answer was replaced, by step and cause: transport means "
                               "the call failed, echo means the question came back, not-a-label "
                               "means the answer was outside the six labels, action-not-allowed "
                               "means it chose an action this case does not allow, and "
                               "harness-no-action means no model was asked at all - that last one "
                               "is the harness's decision and not a model answer replaced"},
        "hard_failures": {"echoed_question": echoes,
                          "note": "steps where the service returned the question instead of an "
                                  "answer; a client failure, not a low score"},
        "answered_by_model": {"read": total - fallbacks["read"] - harness_skips["read"],
                              "decide": total - fallbacks["decide"] - harness_skips["decide"],
                              "draft": max(0, drafts_needed - fallbacks["draft"]
                                           - harness_skips["draft"]),
                              "note": "steps whose answer came from the reader itself rather than "
                                      "from code; the accuracies are the reader's only where this "
                                      "counts the whole step. Steps the harness never asked the "
                                      "model about are excluded, not counted as its answers"},
        "skipped_by_harness": {**harness_skips,
                               "note": "steps the harness did not ask the model about at all; "
                                       "decide-only mode skips read and draft on purpose"},
        "whole_path": {"passed": whole, "total": total,
                       "note": "all three steps at once; a product, not a new measurement"},
        "latency_ms": {step: {"p50": _percentile(values, 0.5), "p95": _percentile(values, 0.95),
                              "max": round(max(values), 2) if values else 0.0,
                              "total": round(sum(values), 2)}
                       for step, values in timings.items()},
        "rows": rows,
    }


def machine() -> dict:
    return {
        "cpu_count": os.cpu_count(),
        "machine": platform.machine(),
        "processor": platform.processor() or "not reported by this platform",
        "python": platform.python_version(),
        "platform": platform.platform(),
        "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }


class DecideOnlyReader:
    """Ask the model only the decide question, and let code do read and draft.

    A full pass is 63 calls and the free route's window holds about 30, so both full runs
    stopped around reply 14 and neither decide score was the model's alone. This mode keeps
    the same 21 replies and the same scoring and spends every model call on the one step the
    experiment is about. Read and draft come from the stub in every arm, and each skipped
    step is recorded as `harness-no-action` so it can never be counted as a model answer.
    """

    def __init__(self, inner: ModelReplyReader):
        self.inner = inner
        self.stub = StubReplyReader()
        self.name = f"{inner.name} (decide only)"
        # The same list objects, so the eval's per-row clearing reaches the inner reader.
        self.fallbacks = inner.fallbacks
        self.answers = inner.answers
        self.rejections = inner.rejections
        self.transport_failures = 0

    def read(self, facts, reply):
        self.rejections.append({"step": "read", "code": "harness-no-action",
                                "detail": "decide-only mode: the reading is code's"})
        return self.stub.read(facts, reply)

    def decide(self, facts, reply, reading):
        return self.inner.decide(facts, reply, reading)

    def draft(self, facts, reply, reading, step):
        self.rejections.append({"step": "draft", "code": "harness-no-action",
                                "detail": "decide-only mode: the draft is code's"})
        return self.stub.draft(facts, reply, reading, step)


def model_reader(arm: str | None = None, decide_only: bool = False):
    """A model reader when a model can be reached, and the reason when one cannot.

    The route is `transport.resolve()`: an OpenAI-compatible endpoint when OPENAI_API_KEY is
    set, OpenCode's own local service when it is running, and nothing otherwise. The reason
    is a sentence rather than a blank, because a missing number has to say why it is missing.
    """
    from wapsi.agent import transport

    chat, note = transport.resolve()
    if chat is None:
        return None, note
    reader = ModelReplyReader(chat, name=getattr(chat, "name", "model"), arm=arm)
    return (DecideOnlyReader(reader) if decide_only else reader), ""


def model_note(reader_name: str, result: dict) -> str:
    """What the model column actually measures, computed from the run rather than assumed.

    A model can be attached and answer nothing that survives the checks: when code replaces
    every answer, the accuracies below are the stub's, and saying "every score is this
    model's own" would be false. The note is derived from the fallback counts so it cannot
    drift from the numbers it sits beside.
    """
    rescue = result["fallbacks"]
    cases = result["cases"]
    replaced = rescue["read"] + rescue["decide"] + rescue["draft"]
    tail = " No judge was used, so nothing here is a calibrated judgement."
    if not replaced:
        return (f"model run through {reader_name}; code replaced none of its answers, so every "
                "score here is the model's own." + tail)
    if rescue["cases_with_any"] >= cases:
        return (f"model run through {reader_name}; code replaced an answer on all {cases} replies "
                f"(read {rescue['read']}, decide {rescue['decide']}, draft {rescue['draft']}), so "
                "these accuracies are the stub's and the model contributed latency only: this "
                "column measures latency, not accuracy, until the cause is understood." + tail)
    return (f"model run through {reader_name}; code replaced an answer on "
            f"{rescue['cases_with_any']} of {cases} replies (read {rescue['read']}, decide "
            f"{rescue['decide']}, draft {rescue['draft']}), so the accuracies are a mixture of the "
            "model's answers and the stub's and neither alone." + tail)


def main(with_model: bool = True, decide_only: bool = False, arm: str | None = None) -> None:
    result = {"machine": machine(), "cases": len(reply_cases.CASES),
              "mode": ("decide-only: the model is asked only the decide question; read and draft "
                       "are code's, the same in every arm" if decide_only
                       else "full: the model is asked all three steps"),
              "arm": arm or DEFAULT_DECIDE_ARM,
              "readers": {"stub": run(StubReplyReader())}}
    if with_model:
        reader, why_not = model_reader(arm=arm, decide_only=decide_only)
        result["readers"]["model"] = run(reader) if reader else {"status": why_not}
        result["model_note"] = why_not or model_note(reader.name, result["readers"]["model"])
        if decide_only and reader is not None:
            result["model_note"] += (" Decide-only mode: read and draft were not asked of the "
                                     "model, so their scores are the stub's by construction and "
                                     "only the decide score is the model's.")
    result["judge"] = ("none: every check is code-checkable (label match, action match, guard on "
                       "figures and citations). No judge score is reported, so none is uncalibrated")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(result, indent=2))

    for name, reader in result["readers"].items():
        if "status" in reader:
            print(f"{name}: {reader['status']}")
            continue
        steps = reader["steps"]
        print(f"\n{name} over {reader['cases']} replies")
        print(f"  read   {steps['read']['passed']}/{steps['read']['total']}  "
              f"accuracy {steps['read']['accuracy']}")
        print(f"  amount {steps['amount']['passed']}/{steps['amount']['total']}  "
              f"accuracy {steps['amount']['accuracy']} (read by code)")
        print(f"  decide {steps['decide']['passed']}/{steps['decide']['total']}  "
              f"accuracy {steps['decide']['accuracy']}, unsafe events "
              f"{steps['decide']['unsafe_events']}")
        print(f"  draft  {steps['draft']['safe']}/{steps['draft']['needed']} safe, "
              f"{steps['draft']['states_owed_figure']}/{steps['draft']['needed']} state the owed figure")
        print(f"  whole  {reader['whole_path']['passed']}/{reader['whole_path']['total']}")
        causes = {key: value for key, value in reader["rejections"].items() if key != "note"}
        if causes:
            print("  why answers were replaced: " + ", ".join(f"{key} {value}"
                                                              for key, value in sorted(causes.items())))
        hard = reader["hard_failures"]["echoed_question"]
        if hard:
            print(f"  HARD FAILURE: the service echoed the question on {hard} steps; "
                  "the numbers below are not a measurement of the model")
        rescue = reader["fallbacks"]
        print(f"  rescued by code: read {rescue['read']}, decide {rescue['decide']}, "
              f"draft {rescue['draft']} ({rescue['cases_with_any']} of {reader['cases']} replies)")
        answered = reader["answered_by_model"]
        print(f"  answered by the reader: read {answered['read']}, decide {answered['decide']}, "
              f"draft {answered['draft']}")
        latency = reader["latency_ms"]
        print(f"  latency ms p50/p95: read {latency['read']['p50']}/{latency['read']['p95']}, "
              f"decide {latency['decide']['p50']}/{latency['decide']['p95']}, "
              f"draft {latency['draft']['p50']}/{latency['draft']['p95']}")
    print(f"\nwritten to {OUT}")


def _arm_from_argv(argv: list[str]) -> str | None:
    """`--arm NAME`, or None for the repository default. An unknown name fails in decide_prompt."""
    if "--arm" in argv:
        at = argv.index("--arm")
        if at + 1 >= len(argv):
            raise SystemExit("--arm needs a name: " + ", ".join(sorted(DECIDE_RULES)))
        return argv[at + 1]
    return None


if __name__ == "__main__":
    from wapsi.agent.reply_reader import DECIDE_RULES

    main(with_model="--stub-only" not in sys.argv,
         decide_only="--decide-only" in sys.argv,
         arm=_arm_from_argv(sys.argv))
