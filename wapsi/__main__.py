"""Run against intentionally synthetic files only."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path

from .detectors import Tariff, detect, pending
from .fixtures import generate
from .statement import LayoutError, load_statement, parse_text


def policy_from(casebook):
    return (tuple(Tariff(t["code"], date.fromisoformat(t["start"]), date.fromisoformat(t["end"]), t["allowed_paise"])
                  for t in casebook["tariffs"]),
            {key: date.fromisoformat(day) for key, day in casebook["unwanted"].items()})


def demo(destination: Path | None = None) -> None:
    """One command, no arguments, deterministic output: the whole spine on fresh fixtures."""
    from tempfile import TemporaryDirectory
    from .evaluate import evaluate

    with TemporaryDirectory(prefix="wapsi-demo-") as root:
        directory = Path(destination) if destination else Path(root) / "fixtures"
        generate(directory)
        metrics, view = evaluate(directory)
    found = sum(row["tp"] for row in metrics["by_issue"].values())
    planted = sum(row["tp"] + row["fn"] for row in metrics["by_issue"].values())
    print("Wapsi demo, all numbers from freshly generated fixtures")
    print(f"  statements generated: {metrics['statements']}")
    print(f"  planted issues found: {found} of {planted}")
    print(f"  alerts on clean statements: {metrics['clean']['alerts']} across {metrics['clean']['statements']}")
    print(f"  identifiers absent from output: {metrics['redaction']['markers_absent_after_parse']} of {metrics['redaction']['markers_planted']}")
    print(f"  payments inside their deadline, no reversal yet: {metrics['pending_claims']}")
    totals = view["totals"]
    print(f"  money found: {totals['found_paise'] / 100:.2f}")
    print(f"  money recovered: {totals['recovered_paise'] / 100:.2f}")
    print(f"  compensation unpaid: {totals['delay_paise'] / 100:.2f}")
    print(f"  open cases: {totals['open_cases']}")
    # Show the case with the most compensation at stake: a duplicate with no deadline is a
    # poor illustration of what the tool is for.
    first = max(view["cases"], key=lambda case: (case["illustrative_delay_paise"], case["found_paise"]))
    print("  one case, end to end:")
    print(f"    {first['id']} {first['kind']}, deadline {first['reversal_deadline']}, "
          f"found {first['found_paise'] / 100:.2f}, compensation unpaid {first['illustrative_delay_paise'] / 100:.2f}")
    for event in first["timeline"]:
        print(f"      {event['date']} {event['label']} ({event['row']})")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    seed = commands.add_parser("generate", help="write fixtures and planted labels to a new directory")
    seed.add_argument("dir", type=Path)
    tour = commands.add_parser("demo", help="run the whole thing on freshly generated fixtures")
    tour.add_argument("--keep", type=Path, help="write the generated fixtures here instead of a temp directory")
    run = commands.add_parser("detect", help="show synthetic evidence leads as JSON")
    run.add_argument("statement", type=Path)
    run.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "demo":
            demo(args.keep)
            return
        if args.action == "generate":
            print(generate(args.dir))
            return
        casebook = json.loads(args.policy.read_text())
        tariffs, unwanted = policy_from(casebook)
        leads = detect(load_statement(args.statement), date.fromisoformat(casebook["as_of"]),
                       tariffs=tariffs, unwanted=unwanted)
        print(json.dumps([asdict(lead) for lead in leads], indent=2, default=str))
    except (LayoutError, FileExistsError) as e:
        parser.exit(2, f"Synthetic input not processed: {e}\n")


if __name__ == "__main__":
    main()
