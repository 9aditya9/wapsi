"""The reply eval's scores are pinned, the way the detection and citation numbers are.

`evals/reply_reader_eval.json` is rewritten by every run and carries the machine it ran on,
per-step latencies and the per-reply rows. That is why it sits outside
tests/test_committed_numbers.py: comparing the file byte for byte would fail on a different
machine for reasons that are not about the reader.

The scores are a different matter. They are the numbers a README quotes, and nothing checked
them, so a change to the reader could move them silently. This compares a fresh run's scores
against the committed file's scores and ignores everything that legitimately varies.
"""
from __future__ import annotations

import json
from pathlib import Path

from wapsi.agent.reply_eval import run
from wapsi.agent.reply_reader import StubReplyReader

EVAL = Path(__file__).resolve().parents[1] / "evals" / "reply_reader_eval.json"
# Everything a run can be scored on. Left out on purpose: machine (the box it ran on),
# latency_ms (depends on that box), rows (per-reply detail, not a score) and measured_at.
SCORED = ("reader", "cases", "steps", "fallbacks", "whole_path")


def scores(result: dict) -> dict:
    return {key: result[key] for key in SCORED}


def committed_stub() -> dict:
    return json.loads(EVAL.read_text(encoding="utf-8"))["readers"]["stub"]


def test_the_committed_reply_scores_are_what_the_reader_produces_now():
    committed = scores(committed_stub())
    fresh = scores(run(StubReplyReader()))
    assert json.dumps(fresh, sort_keys=True) == json.dumps(committed, sort_keys=True), (
        "evals/reply_reader_eval.json no longer holds the scores the stub produces; re-run "
        "`python3 -m wapsi.agent.reply_eval` and commit the result, then update the README "
        "numbers if they moved")


def test_the_scores_that_are_pinned_are_the_ones_the_readme_quotes():
    committed = committed_stub()
    readme = (EVAL.parents[1] / "README.md").read_text(encoding="utf-8")
    steps = committed["steps"]
    assert f"| read: what the reply is | {steps['read']['passed']}/21" in readme
    assert f"| amount: read out of the reply by code | {steps['amount']['passed']}/21" in readme
    assert f"| all three at once | {committed['whole_path']['passed']}/21" in readme
    assert "not measured: no model endpoint is reachable" in readme
