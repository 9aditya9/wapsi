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


# --- the reply half of the loop -------------------------------------------------
# The case page used to show only what happens if the bank stays silent. These pin the other
# half: the same case, three replies banks actually send, read by the same reader the CLI runs.


def test_a_case_carries_the_reply_half_of_the_loop():
    from wapsi.agent import reply_cases

    result = view(date(2026, 11, 13))
    branches = result["replies"]
    labelled = {row["id"]: row["text"] for row in reply_cases.CASES}
    assert [b["reply"] for b in branches] == [labelled["ack-looking-into-it"],
                                              labelled["rejected-no-deficiency"],
                                              labelled["needs-utr"]], \
        "the page has to read the labelled set's own replies, not a paraphrase of them"
    assert [b["label"] for b in branches] == ["acknowledgement", "rejected", "need_info"]


def test_the_same_reply_is_read_differently_once_this_case_s_clock_moves():
    """If the branch were static text, the clock could not change it. It does."""
    open_window = view(date(2026, 11, 13))
    closed_window = view(date(2026, 12, 5))
    ack_open = next(b for b in open_window["replies"] if b["label"] == "acknowledgement")
    ack_closed = next(b for b in closed_window["replies"] if b["label"] == "acknowledgement")
    assert ack_open["action"] == "wait"
    assert ack_closed["action"] == "escalate", "past the window an acknowledgement is a ground to file"
    refused = next(b for b in open_window["replies"] if b["label"] == "rejected")
    assert refused["action"] == "escalate", "a refusal escalates whatever the clock says"
    assert "deadline_passed" in refused["events"]
    assert refused["state_after"] != refused["state_before"], "the case has to move, not just be described"


def test_the_letter_on_a_reply_branch_is_this_case_s_own_and_passes_the_guard():
    result = view(date(2026, 11, 13))
    refused = next(b for b in result["replies"] if b["label"] == "rejected")
    assert refused["draft"] and refused["draft"]["safe"] is True
    assert refused["draft"]["figures_traced"] is True
    assert refused["draft"]["citations_resolved"] is True
    assert "78.00" in refused["draft"]["text"], "the branch draft is the case's letter, not a fixture's"
    ask = next(b for b in result["replies"] if b["label"] == "need_info")
    assert ask["draft"] and ask["draft"]["kind"] == "reply_to_bank"
    ack = next(b for b in result["replies"] if b["label"] == "acknowledgement")
    assert ack["draft"] is None, "an acknowledgement the clock is still covering needs nothing written"


def test_the_committed_export_carries_branches_for_every_case_that_has_a_draft_path():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    with_draft = [case for case in data["cases"] if case["agent"] and case["agent"]["draft"]]
    assert with_draft, "the export should have cases the agent drafts for"
    for case in with_draft:
        assert len(case["agent"]["replies"]) == 3, f"{case['id']} is missing the reply branches"
