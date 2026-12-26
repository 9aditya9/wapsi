"""Score the fixed synthetic corpus and export the dashboard evidence dataset."""
import argparse
from dataclasses import asdict
from datetime import date, timedelta
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .__main__ import policy_from
from .cases import complaint_deadline_for
from .detectors import detect, KINDS, pending
from .fixtures import generate
from .statement import load_statement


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
                    "timeline": sorted(events, key=lambda event: event["date"])}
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
