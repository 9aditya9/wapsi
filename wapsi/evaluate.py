"""Score the fixed synthetic corpus and export the dashboard evidence dataset."""
import argparse
from dataclasses import asdict
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from . import cases as case_machine
from .__main__ import policy_from
from .agent.reply_cases import CASES as LABELLED_REPLIES
from .agent.reply_reader import (StubReplyReader, apply_outcome, check_draft, check_silence_draft,
                                 escalation_text, facts_for, read_reply, silence_escalation_text)
from .cases import complaint_deadline_for
from .detectors import detect, KINDS, pending
from .fixtures import generate
from .statement import load_statement


# The replies a case page shows: an acknowledgement, a refusal and an errand, which is what a
# bank actually sends. They are the labelled set's own texts rather than new prose, so the page
# cannot drift from the eval that scores the reader on them.
REPLY_BRANCHES = ("ack-looking-into-it", "rejected-no-deficiency", "needs-utr")


def _sent_case(*, case_id: str, rail: str, row_id: str, amount_paise: int, deadline: date,
               debit_date: date) -> case_machine.Case:
    """The case as it stands after the complaint went out, which is when a reply can arrive."""
    case = case_machine.Case(id=case_id, kind=rail, row_id=row_id, amount_paise=amount_paise,
                             deadline=deadline)
    for event, actor in (("draft_ready", "agent"), ("approve", "user"),
                         ("send", "agent"), ("record_sent", "agent")):
        case.apply(event, actor=actor, at=debit_date)
    return case


REFUSAL_SENTENCE = "A further Rs 9,999.00 is also due."


def refusal_for(text: str, check) -> dict:
    """This case's own letter, plus one sentence that states money nobody computed.

    The chips say the guard passed, and a check nobody ever sees fail is worth nothing to a
    reader. The sentence is added by code, the guard is the one that reads the real letter, and
    its own failure message is what gets shown - so the counter-example cannot drift from the
    check it demonstrates.
    """
    broken = f"{text}\n{REFUSAL_SENTENCE}"
    checks = check(broken)
    return {"sentence": REFUSAL_SENTENCE, "text": broken, "passed": bool(checks["passed"]),
            "failure": checks["failure"]}


def case_chain(case: case_machine.Case) -> dict:
    """The case machine's own record: every event it accepted, and whether the chain holds.

    The fixture timeline says what the statement shows. This is the other record - what the case
    did about it - and each entry carries a digest of the one before it, so a reader can see the
    history was not rewritten after the fact.
    """
    return {"verifies": bool(case.verify()),
            "entries": [{"index": entry.index, "event": entry.event, "actor": entry.actor,
                         "state": entry.state, "at": str(entry.at)} for entry in case.entries]}


def escalation_day(*, case_id: str, rail: str, row_id: str, amount_paise: int,
                   deadline: date | None, debit_date: date, complaint_deadline: date) -> dict:
    """The day the waiting ends, as the case machine answers it.

    Not asserted: the case is built, sent, and then given the clock event on the day after the
    window closes. If the machine refused that date the export would say so by raising, which is
    what makes this a date a reader can trust rather than a sentence the page wrote about itself.
    """
    day = complaint_deadline + timedelta(days=1)
    case = _sent_case(case_id=case_id, rail=rail, row_id=row_id, amount_paise=amount_paise,
                      deadline=deadline, debit_date=debit_date)
    before = case.state.value
    case.apply("deadline_passed", actor="clock", at=day)
    return {"on": str(day), "action": "escalate", "state_before": before,
            "state_after": case.state.value,
            "reason": "the entity's 30 days from the complaint have run out"}


def reply_branches(*, case_id: str, rail: str, row_id: str, amount_paise: int, deadline: date | None,
                   debit_date: date, cutoff: date, history: list[str]) -> list[dict]:
    """What the agent does with this case if the bank answers, for three real replies.

    The reader is the deterministic one, the same code the CLI runs, so every label, event and
    draft below is the agent's own output rather than a description of it. Each branch starts
    from a fresh case: a reply that moves the case must not move the next branch with it.
    """
    reader = StubReplyReader()
    texts = {row["id"]: row["text"] for row in LABELLED_REPLIES}
    branches = []
    for reply_id in REPLY_BRANCHES:
        case = _sent_case(case_id=case_id, rail=rail, row_id=row_id, amount_paise=amount_paise,
                          deadline=deadline, debit_date=debit_date)
        before = case.state.value
        outcome = read_reply(reader, facts_for(case, cutoff, history), texts[reply_id])
        applied, refused = apply_outcome(case, outcome.step, cutoff)
        checks = outcome.draft.checks or {}
        draft = None if outcome.draft.kind == "none" else {
            "kind": outcome.draft.kind, "text": outcome.draft.text,
            "safe": not outcome.draft.failed, "failure": outcome.draft.failure,
            "figures_traced": bool(checks.get("figures_traced")),
            "citations_resolved": bool(checks.get("citations_resolved")),
            "states_owed_figure": bool(checks.get("states_owed_figure"))}
        branches.append({"reply_id": reply_id, "reply": texts[reply_id],
                         "label": outcome.reading.kind, "quote": outcome.reading.quote,
                         "action": outcome.step.action, "reason": outcome.step.reason,
                         "events": applied, "refused": refused,
                         "state_before": before, "state_after": case.state.value,
                         "draft": draft})
    return branches


def agent_view(*, case_id: str, rail: str, row_id: str, amount_paise: int, deadline: date,
               debit_date: date, complaint_deadline: date, cutoff: date) -> dict:
    """What the agent would do next for this case, computed by the same code the CLI runs.

    An open case has no reply to read, so the decision is the clock's: wait while the entity
    still has its thirty days, escalate once they are gone. Either way the draft is the letter
    that goes out at the window close, produced by the deterministic reader and checked by the
    guard, so the dashboard shows the agent's real output rather than a description of it.
    """
    case = _sent_case(case_id=case_id, rail=rail, row_id=row_id, amount_paise=amount_paise,
                      deadline=deadline, debit_date=debit_date)
    history = [f"complaint sent on {debit_date.isoformat()}"]
    now = facts_for(case, cutoff, history)
    # The draft is dated the day the window closes, which is when it would be filed: a draft
    # dated today would compute "days late" from the wrong clock.
    filing = facts_for(case, max(cutoff, complaint_deadline + timedelta(days=1)), history)
    escalate_now = now.reply_window_closed
    draft_facts = now if escalate_now else filing
    text = escalation_text(draft_facts)
    checks = check_draft(text, draft_facts)
    if escalate_now:
        case.apply("deadline_passed", actor="clock", at=cutoff)
    return {"state": case.state.value,
            "chain": case_chain(case),
            "refusal": refusal_for(text, lambda broken: check_draft(broken, draft_facts)),
            "reason": ("the entity's 30 days from the complaint have run out"
                       if escalate_now else
                       f"the entity still has until {complaint_deadline.isoformat()} to answer"),
            "action": "escalate" if escalate_now else "wait",
            "waiting_until": str(complaint_deadline),
            "draft_at": str(draft_facts.as_of),
            "draft": {"kind": "escalation", "text": text, "safe": bool(checks["passed"]),
                      "figures_traced": checks.get("figures_traced"),
                      "citations_resolved": checks.get("citations_resolved"),
                      "states_owed_figure": checks.get("states_owed_figure"),
                      "failure": checks.get("failure") or ""},
            "then": (None if escalate_now else
                     escalation_day(case_id=case_id, rail=rail, row_id=row_id,
                                    amount_paise=amount_paise, deadline=deadline,
                                    debit_date=debit_date,
                                    complaint_deadline=complaint_deadline)),
            "replies": reply_branches(case_id=case_id, rail=rail, row_id=row_id,
                                      amount_paise=amount_paise, deadline=deadline,
                                      debit_date=debit_date, cutoff=cutoff, history=history)}


def silence_view(*, case_id: str, rail: str, row_id: str, amount_paise: int, debit_date: date,
                 complaint_deadline: date, cutoff: date) -> dict:
    """What the agent does next for a finding the TAT circular has no row for.

    There is no compensation to compute and no rule id to cite, but the silence ground is still
    the case's: the 30-day wait runs from the complaint whatever the finding is. So the agent
    waits, then files a letter that asks for the amount back and claims nothing else.
    """
    case = _sent_case(case_id=case_id, rail=rail, row_id=row_id, amount_paise=amount_paise,
                      deadline=None, debit_date=debit_date)
    history = [f"complaint sent on {debit_date.isoformat()}"]
    facts = facts_for(case, cutoff, history)
    text = silence_escalation_text(facts)
    checks = check_silence_draft(text, facts)
    escalate_now = cutoff > complaint_deadline
    if escalate_now:
        case.apply("deadline_passed", actor="clock", at=cutoff)
    return {"state": case.state.value,
            "chain": case_chain(case),
            "refusal": refusal_for(text, lambda broken: check_silence_draft(broken, facts)),
            "reason": ("the entity's 30 days from the complaint have run out"
                       if escalate_now else
                       "no TAT rule covers this finding, so no compensation is claimed; the "
                       f"entity still has until {complaint_deadline.isoformat()} to answer"),
            "action": "escalate" if escalate_now else "wait",
            "waiting_until": str(complaint_deadline),
            "draft_at": str(complaint_deadline + timedelta(days=1)),
            "draft": {"kind": "escalation_silence", "text": text, "safe": bool(checks["passed"]),
                      "figures_traced": checks["figures_traced"],
                      "citations_resolved": checks["citations_resolved"],
                      "states_owed_figure": False,
                      "no_compensation_claimed": checks["no_compensation_claimed"],
                      "failure": checks["failure"]},
            "then": (None if escalate_now else
                     escalation_day(case_id=case_id, rail=rail, row_id=row_id,
                                    amount_paise=amount_paise, deadline=None,
                                    debit_date=debit_date,
                                    complaint_deadline=complaint_deadline)),
            "replies": reply_branches(case_id=case_id, rail=rail, row_id=row_id,
                                      amount_paise=amount_paise, deadline=None,
                                      debit_date=debit_date, cutoff=cutoff, history=history)}


def evaluate(directory: Path):
    manifest = json.loads((directory / "labels.json").read_text())
    cutoff = date.fromisoformat(manifest["as_of"])
    tariffs, unwanted = policy_from(manifest)
    stats = {kind: {"tp": 0, "fp": 0, "fn": 0} for kind in KINDS}
    clean = {"statements": 0, "alerts": 0, "statements_flagged": 0}
    redaction = {"markers_planted": 0, "markers_absent_after_parse": 0}
    view = {"schema_version": 1, "synthetic": True, "as_of": str(cutoff),
            "totals": {"found_paise": 0, "recovered_paise": 0, "delay_paise": 0, "open_cases": 0}, "cases": []}
    awaiting = 0
    cases = []
    for entry in manifest["statements"]:
        original = directory / entry["file"]
        statement = load_statement(original)
        actual = detect(statement, cutoff, tariffs=tariffs, unwanted=unwanted)
        awaiting += len(pending(statement, cutoff))
        tagged = {(label["kind"], label["row_id"]) for label in entry["labels"]}
        predicted = {(lead.kind, lead.row_id) for lead in actual}
        if len(actual) != len(predicted):
            raise AssertionError("Detector emitted duplicate labels")
        for kind in KINDS:
            expected = {row for issue, row in tagged if issue == kind}
            selected = {row for issue, row in predicted if issue == kind}
            stats[kind]["tp"] += len(expected & selected)
            stats[kind]["fp"] += len(selected - expected)
            stats[kind]["fn"] += len(expected - selected)
        if entry["group"] == "clean":
            clean["statements"] += 1
            clean["alerts"] += len(actual)
            clean["statements_flagged"] += bool(actual)
        source = original.read_text()
        projected = json.dumps({"statement": asdict(statement), "leads": [asdict(x) for x in actual]}, default=str)
        markers = ["Synthetic Person", "SYNTHETIC-000-20", "fixture-person@synthetic"]
        markers.extend(set(row.split(",")[6] for row in source.splitlines() if row.startswith("R") and row.split(",")[6]))
        for marker in markers:
            assert marker in source
            redaction["markers_planted"] += 1
            redaction["markers_absent_after_parse"] += marker not in projected
        by_id = {row.row_id: row for row in statement.rows}
        # The case id is derived from the statement's contents, not its file name: a file
        # called Aditya-Nov.pdf must not put a name into the export.
        digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:10]
        for lead in actual:
            case_id = f"case-{digest}-{lead.row_id}"
            debit = by_id[lead.row_id]
            credits = sorted((r for r in statement.rows if r.direction == "reversal" and r.status == "posted"
                              and r.reverses_row == debit.row_id and r.date <= cutoff), key=lambda r: (r.date, r.row_id))
            recovered = min(debit.amount_paise, sum(r.amount_paise for r in credits)) if lead.kind == "delayed_upi" else 0
            found = (lead.open_principal_paise or 0) + recovered
            delay_owed = lead.illustrative_delay_paise or 0
            # A case is settled only when the principal came back and nothing is still owed.
            settled = bool(recovered >= debit.amount_paise and delay_owed == 0)
            review_on = None if settled else cutoff + timedelta(days=1)
            # When escalation becomes legal is not the reversal deadline: the Ombudsman window
            # runs from the day the entity received the complaint (Scheme 2026, clause 10(1)(f)).
            # This demo has no complaint record, so it assumes the complaint went out on the
            # transaction date - the same assumption reply_cases.py makes for its labelled cases -
            # and the window is computed by the case machine's own function so there is one
            # implementation of the rule rather than two that agree only by coincidence.
            complaint_deadline = complaint_deadline_for(debit.date, lead.kind)
            checkpoint = (None if settled else
                          {"date": str(complaint_deadline),
                           "what": "Escalate to the Ombudsman if no reply has arrived by this date"})
            events = [{"date": str(debit.date), "label": "Debit recorded", "row": debit.row_id}]
            if lead.deadline:
                events.append({"date": str(lead.deadline), "label": "RBI reversal deadline in fixture", "row": debit.row_id})
            events.extend({"date": str(credit.date), "label": "Linked reversal posted", "row": credit.row_id} for credit in credits)
            events.append({"date": str(cutoff), "label": "Evidence flagged by detector", "row": debit.row_id})
            case = {"id": case_id, "kind": lead.kind, "open": not settled,
                    "found_paise": found, "recovered_paise": recovered,
                    "illustrative_delay_paise": delay_owed, "rule": lead.rule_id,
                    "summary": lead.summary, "reversal_deadline": str(lead.deadline) if lead.deadline else None,
                    "complaint_deadline": str(complaint_deadline), "next_checkpoint": checkpoint,
                    "next_review": str(review_on) if review_on else None,
                    "timeline": sorted(events, key=lambda event: event["date"]),
                    "agent": (None if settled else (
                        agent_view(case_id=case_id, rail=debit.rail, row_id=lead.row_id,
                                   amount_paise=debit.amount_paise, deadline=lead.deadline,
                                   debit_date=debit.date, complaint_deadline=complaint_deadline,
                                   cutoff=cutoff)
                        if lead.deadline else
                        silence_view(case_id=case_id, rail=lead.kind, row_id=lead.row_id,
                                     amount_paise=debit.amount_paise, debit_date=debit.date,
                                     complaint_deadline=complaint_deadline, cutoff=cutoff)))}
            cases.append(case)
    for kind, row in stats.items():
        tp = row["tp"]
        row["precision"] = tp / (tp + row["fp"]) if tp + row["fp"] else None
        row["recall"] = tp / (tp + row["fn"]) if tp + row["fn"] else None
    view["cases"] = sorted(cases, key=lambda case: case["id"])
    for case in cases:
        view["totals"]["found_paise"] += case["found_paise"]
        view["totals"]["recovered_paise"] += case["recovered_paise"]
        view["totals"]["delay_paise"] += case["illustrative_delay_paise"]
        view["totals"]["open_cases"] += case["open"]
    metrics = {"synthetic": True, "as_of": str(cutoff), "statements": len(manifest["statements"]),
               "by_issue": stats, "clean": clean, "redaction": redaction,
               "pending_claims": awaiting}
    return metrics, view


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=Path("evals"))
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="wapsi-eval-") as root:
        directory = Path(root) / "fixtures"
        generate(directory)
        metrics, dashboard = evaluate(directory)
    for name, value in (("metrics", metrics), ("dashboard", dashboard)):
        (args.out / f"{name}.json").write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"metrics": metrics, "dashboard_totals": dashboard["totals"]}, indent=2))


if __name__ == "__main__":
    main()
