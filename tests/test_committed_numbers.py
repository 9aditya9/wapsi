"""The committed eval files are the numbers the code produces, not numbers from an older run.

A repo whose README quotes a measurement and whose committed JSON was written before the last
change is telling a reviewer two different things. This test runs each eval and compares the
result to the file in `evals/`, so a number cannot go stale quietly. It caught one:
`evals/citations.json` held 5 of 8 top-1 from an older corpus while the code answers 7 of 8.
"""
from __future__ import annotations

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from wapsi.adversarial_eval import score as adversarial_score
from wapsi.citation_eval import evaluate as citation_evaluate
from wapsi.evaluate import evaluate as detection_evaluate
from wapsi.fixtures import generate
from wapsi.realistic_eval import score as realistic_score

EVALS = Path(__file__).resolve().parents[1] / "evals"


def committed(name: str) -> object:
    return json.loads((EVALS / name).read_text(encoding="utf-8"))


def same(fresh: object, name: str) -> None:
    assert json.dumps(fresh, sort_keys=True) == json.dumps(committed(name), sort_keys=True), (
        f"evals/{name} is not what the code produces now; re-run the eval and commit the result")


def test_the_committed_detection_numbers_are_current():
    with TemporaryDirectory(prefix="wapsi-numbers-") as root:
        directory = Path(root) / "fixtures"
        generate(directory)
        metrics, dashboard = detection_evaluate(directory)
    same(metrics, "metrics.json")
    same(dashboard, "dashboard.json")


def test_the_committed_citation_numbers_are_current():
    same(citation_evaluate(), "citations.json")


def test_the_committed_lookalike_numbers_are_current():
    same(adversarial_score(), "adversarial.json")


def test_the_committed_realistic_numbers_are_current():
    same(realistic_score(), "realistic.json")
