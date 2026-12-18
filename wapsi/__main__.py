"""Run against intentionally synthetic files only."""
import argparse
from dataclasses import asdict
from datetime import date
import json
from pathlib import Path

from .detectors import Tariff, detect
from .fixtures import generate
from .statement import LayoutError, load_statement


def policy_from(casebook):
    return (tuple(Tariff(t["code"], date.fromisoformat(t["start"]), date.fromisoformat(t["end"]), t["allowed_paise"])
                  for t in casebook["tariffs"]),
            {key: date.fromisoformat(day) for key, day in casebook["unwanted"].items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    seed = commands.add_parser("generate", help="write fixtures and planted labels to a new directory")
    seed.add_argument("dir", type=Path)
    run = commands.add_parser("detect", help="show synthetic evidence leads as JSON")
    run.add_argument("statement", type=Path)
    run.add_argument("--policy", type=Path, required=True)
    args = parser.parse_args()
    try:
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
