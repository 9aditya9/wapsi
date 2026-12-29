"""What the model column says it measured, derived from the run rather than assumed.

The first attempt to fill the model column produced the stub's numbers with a model attached:
the client's shapes were wrong, so no question reached a model and every answer was replaced by
code. A file that then said "every score is this model's own" would have been false, so the
sentence is computed from the fallback counts and these tests pin the three cases.
"""
from __future__ import annotations

from wapsi.agent.reply_eval import model_note


def result(read: int = 0, decide: int = 0, draft: int = 0, cases_with_any: int = 0,
           cases: int = 21) -> dict:
    return {"cases": cases,
            "fallbacks": {"read": read, "decide": decide, "draft": draft,
                          "cases_with_any": cases_with_any}}


def test_no_replacements_means_the_scores_are_the_models():
    note = model_note("model:opencode:v2", result())
    assert "code replaced none" in note
    assert "the model's own" in note
    assert "latency" not in note


def test_every_replacement_means_the_column_measured_latency():
    note = model_note("model:opencode:v2", result(21, 21, 11, 21))
    assert "measures latency, not accuracy" in note
    assert "the stub's" in note
    assert "the model's own" not in note


def test_a_partial_run_is_reported_as_a_mixture():
    note = model_note("model:opencode:v2", result(3, 2, 1, 5))
    assert "mixture" in note
    assert "latency, not accuracy" not in note
