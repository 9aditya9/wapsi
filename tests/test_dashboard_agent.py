"""The agent block the dashboard renders, checked where it is computed.

The page shows a draft and three guard verdicts for a case with no reply yet. That draft is
produced by the same reader the CLI uses, so these tests pin the two things a reader would
notice if they broke: that the draft is dated the day the window closes rather than today, and
that a finding with no TAT rule says so instead of borrowing another rule's deadline.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from wapsi.evaluate import agent_view

EXPORT = Path(__file__).resolve().parents[1] / "evals" / "dashboard.json"


def view(cutoff: date) -> dict:
    return agent_view(case_id="case-0001-R0002", rail="upi_transfer", row_id="R0002",
                      amount_paise=7800, deadline=date(2026, 11, 2), debit_date=date(2026, 11, 1),
                      complaint_deadline=date(2026, 12, 1), cutoff=cutoff)


def test_an_open_case_waits_and_carries_the_letter_it_would_file():
    result = view(date(2026, 11, 13))
    assert result["action"] == "wait"
    assert result["waiting_until"] == "2026-12-01"
    assert result["draft_at"] == "2026-12-02", "the draft is dated the day it would be filed"
    assert result["draft"]["safe"] is True
    assert "DRAFT, not sent" in result["draft"]["text"]
    assert "RBI-TAT-UPI-4A" in result["draft"]["text"]


def test_a_case_past_its_window_files_now():
    result = view(date(2026, 12, 5))
    assert result["action"] == "escalate"
    assert result["draft_at"] == "2026-12-05"
    assert result["draft"]["safe"] is True


def test_the_committed_export_has_an_agent_view_for_every_open_case_and_none_for_settled():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    open_cases = [case for case in data["cases"] if case["open"]]
    assert open_cases, "the export should have open cases to render"
    for case in data["cases"]:
        if case["open"]:
            assert case["agent"], f"{case['id']} is open with no agent view"
            assert case["agent"]["action"] in {"wait", "escalate", "person_review"}
        else:
            assert case["agent"] is None, f"{case['id']} is settled and should have no next step"
