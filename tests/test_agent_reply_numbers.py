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
# The one run with a model behind the reader, kept as a record: the live file above is rewritten
# by every run and stays the stub baseline. The README quotes this one for its model column.
MODEL_RUN = EVAL.parent / "reply_reader_eval-model-2026-12-31.json"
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


def model_run() -> dict:
    return json.loads(MODEL_RUN.read_text(encoding="utf-8"))["readers"]["model"]


def test_the_scores_that_are_pinned_are_the_ones_the_readme_quotes():
    stub = committed_stub()
    model = model_run()
    readme = (EVAL.parents[1] / "README.md").read_text(encoding="utf-8")
    assert (f"| read: what the reply is | {stub['steps']['read']['passed']} of "
            f"{stub['steps']['read']['total']} |") in readme
    assert (f"| amount: read out of the reply by code | {stub['steps']['amount']['passed']} of "
            f"{stub['steps']['amount']['total']} |") in readme
    assert (f"| all three at once | {stub['whole_path']['passed']} of "
            f"{stub['whole_path']['total']} |") in readme
    # The model column is a mixture, so what the README may quote is the raw score and the
    # count of calls that reached the model. Both come from the run file, not from memory.
    assert (f"| read: what the reply is | {stub['steps']['read']['passed']} of "
            f"{stub['steps']['read']['total']} | {model['steps']['read']['passed']} of "
            f"{model['steps']['read']['total']} |") in readme
    assert (f"{model['answered_by_model']['read']} reads, "
            f"{model['answered_by_model']['decide']} decisions and "
            f"{model['answered_by_model']['draft']} drafts carry the model's own answer") in readme
    transport = sum(value for key, value in model["rejections"].items() if key.endswith(":transport"))
    assert f"{transport} of them never reached the model" in readme
