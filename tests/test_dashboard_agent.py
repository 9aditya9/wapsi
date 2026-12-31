"""The agent block the dashboard renders, checked where it is computed.

The page shows a draft and three guard verdicts for a case with no reply yet. That draft is
produced by the same reader the CLI uses, so these tests pin the two things a reader would
notice if they broke: that the draft is dated the day the window closes rather than today, and
that a finding with no TAT rule says so instead of borrowing another rule's deadline.
"""
from __future__ import annotations

import json
import pytest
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


# --- findings with no TAT row ----------------------------------------------------
# A duplicate debit, a fee mismatch and an unwanted autopay have no row in the TAT circular, so
# there is no compensation to claim and no rule id to cite. The silence ground is still theirs:
# the 30-day wait runs from the complaint whatever the finding. Before this, the export sent all
# eighteen of them to "a person looks at it" and the agent did nothing.

from wapsi.agent.reply_reader import check_silence_draft, silence_escalation_text
from wapsi.evaluate import silence_view


def silence(cutoff: date) -> dict:
    return silence_view(case_id="case-0002-R0003", rail="duplicate_debit", row_id="R0003",
                        amount_paise=7800, debit_date=date(2026, 11, 1),
                        complaint_deadline=date(2026, 12, 1), cutoff=cutoff)


def test_a_finding_with_no_rule_row_waits_and_then_files_on_silence():
    waiting = silence(date(2026, 11, 13))
    assert waiting["action"] == "wait"
    assert waiting["waiting_until"] == "2026-12-01"
    assert waiting["draft_at"] == "2026-12-02"
    assert waiting["draft"]["kind"] == "escalation_silence"
    assert waiting["draft"]["safe"] is True
    assert "78.00" in waiting["draft"]["text"]
    assert silence(date(2026, 12, 5))["action"] == "escalate"


def test_the_silence_letter_claims_no_compensation_and_cites_no_rule():
    text = silence(date(2026, 11, 13))["draft"]["text"]
    for banned in ("RBI-TAT", "annex", "per day", "a day"):
        assert banned not in text, f"a finding with no TAT row must not claim {banned!r}"
    checks = silence(date(2026, 11, 13))["draft"]
    assert checks["no_compensation_claimed"] is True
    assert checks["figures_traced"] is True


def test_the_silence_guard_refuses_a_letter_it_should():
    """A guard that cannot fail is decoration: both of these are the letter, made wrong."""
    from wapsi import cases
    from wapsi.agent.reply_reader import facts_for
    machine = cases.Case(id="case-0002-R0003", kind="duplicate_debit", row_id="R0003",
                         amount_paise=7800, deadline=None)
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        machine.apply(event, actor=actor, at=date(2026, 11, 1))
    facts = facts_for(machine, date(2026, 11, 13), ["complaint sent on 2026-11-01"])
    second_amount = silence_escalation_text(facts) + "\nA further Rs 9,999.00 is also due."
    assert check_silence_draft(second_amount, facts)["passed"] is False
    claim = silence_escalation_text(facts) + "\nCompensation of 3,000.00 rupees is claimed."
    checks = check_silence_draft(claim, facts)
    assert checks["passed"] is False and checks["no_compensation_claimed"] is False


def test_no_open_case_in_the_export_is_left_to_a_person_without_a_reason():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    open_cases = [case for case in data["cases"] if case["open"]]
    assert open_cases
    for case in open_cases:
        assert case["agent"]["action"] in {"wait", "escalate"}, \
            f"{case['id']} is still handed to a person although the silence ground is its own"
        assert case["agent"]["draft"]["safe"] is True, f"{case['id']} drafts something the guard refuses"


# --- the day the waiting ends ---------------------------------------------------
# Every fixture case sits inside its window at the export's as_of, so the page could only ever
# show a wait. These pin the other half of the clock: the day after the window closes, computed
# by the case machine rather than asserted, so a reader can see the case move.


def test_every_open_case_carries_the_day_its_waiting_ends():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    # A case that is already filing has no waiting left to describe, so this is about the ones
    # still inside their window.
    open_cases = [case for case in data["cases"] if case["open"] and case["agent"]["action"] == "wait"]
    assert open_cases
    for case in open_cases:
        then = case["agent"]["then"]
        assert then, f"{case['id']} says nothing about what happens when the window closes"
        assert then["on"] == case["agent"]["draft_at"]
        assert then["action"] == "escalate"
        assert then["state_after"] == "escalation_drafted"
        assert then["state_after"] != case["agent"]["state"], \
            f"{case['id']} claims to move but stays in the state it is already in"


def test_the_escalation_lands_the_day_after_the_window_and_not_on_it():
    """If the date were decorative, the case machine would accept it a day early. It does not."""
    from wapsi import cases

    machine = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                         amount_paise=7800, deadline=date(2026, 11, 2))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        machine.apply(event, actor=actor, at=date(2026, 11, 1))
    with pytest.raises(cases.Refused):
        machine.apply("deadline_passed", actor="clock", at=date(2026, 12, 1))
    machine.apply("deadline_passed", actor="clock", at=date(2026, 12, 2))
    assert machine.state.value == "escalation_drafted"


def test_the_queue_holds_both_a_case_that_is_filing_and_one_that_is_waiting():
    """The demo exists to show the difference, so the export has to contain both."""
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    open_cases = [case for case in data["cases"] if case["open"]]
    filing = [case for case in open_cases if case["agent"]["action"] == "escalate"]
    waiting = [case for case in open_cases if case["agent"]["action"] == "wait"]
    assert filing, "no case in the export is filing, so the page cannot show an escalation"
    assert waiting, "every case is past its window, which is the opposite problem"
    for case in filing:
        assert case["agent"]["then"] is None, "a case already filing has no waiting left to describe"
        assert case["complaint_deadline"] < data["as_of"], \
            f"{case['id']} files before its window has closed"


# --- the case machine's own record -----------------------------------------------
# The page shows what the fixtures say happened. These cover the other record: the events the
# case machine itself accepted, each carrying a digest of the one before it.


def test_every_open_case_carries_a_chain_that_verifies():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    open_cases = [case for case in data["cases"] if case["open"]]
    assert open_cases
    for case in open_cases:
        chain = case["agent"]["chain"]
        assert chain["verifies"] is True, f"{case['id']} carries a chain that does not verify"
        assert len(chain["entries"]) >= 4, f"{case['id']} records fewer events than the complaint needs"
        assert [entry["index"] for entry in chain["entries"]] == list(range(len(chain["entries"])))
        assert chain["entries"][-1]["state"] == case["agent"]["state"], \
            f"{case['id']} ends its chain in a state it is not in"


def test_a_tampered_entry_makes_the_chain_fail():
    """If this could not fail, the 'chain verifies' chip would be decoration."""
    from wapsi import cases

    machine = cases.Case(id="case-0001-R0002", kind="upi_transfer", row_id="R0002",
                         amount_paise=7800, deadline=date(2026, 11, 2))
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        machine.apply(event, actor=actor, at=date(2026, 11, 1))
    assert machine.verify() is True
    import dataclasses
    machine.entries[1] = dataclasses.replace(machine.entries[1], state="resolved")
    assert machine.verify() is False


# --- the guard, shown failing ------------------------------------------------------
# The chips say the guard passed. A reader has no reason to believe a check that is never seen
# to fail, so every case with a letter carries one deliberately broken copy of that letter and
# the guard's own words about it.


def test_every_letter_carries_a_refusal_the_guard_actually_produced():
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    with_draft = [case for case in data["cases"] if case["open"] and case["agent"]["draft"]]
    assert with_draft
    for case in with_draft:
        refusal = case["agent"]["refusal"]
        assert refusal["passed"] is False, f"{case['id']} shows a refusal that the guard allowed"
        # The guard reports the amount normalised, without the comma the sentence writes.
        assert "9999.00" in refusal["failure"], f"{case['id']} does not say what was wrong"
        assert refusal["sentence"] not in case["agent"]["draft"]["text"], \
            "the broken sentence must not be in the real letter"


def test_the_broken_letter_is_the_case_s_own_letter_plus_one_sentence():
    """The counter-example has to be this letter, made wrong - not a fixture written to fail."""
    data = json.loads(EXPORT.read_text(encoding="utf-8"))
    case = next(c for c in data["cases"] if c["open"] and c["agent"]["draft"])
    refusal = case["agent"]["refusal"]
    assert refusal["text"].startswith(case["agent"]["draft"]["text"][:80])
    assert refusal["sentence"] in refusal["text"]
