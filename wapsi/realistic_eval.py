"""What the pipeline does with positives written the way a statement looks."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .detectors import Tariff, detect
from .realistic import AS_OF, cases
from .statement import LayoutError, parse_text

# The bank's published schedule, as the fixture user would have it: the monthly fee is
# listed under the code the statement prints, MNTFEE, at 2000 paise.
TARIFFS = (Tariff("FEE_MONTHLY", date(2026, 11, 1), AS_OF, 2000),
           Tariff("MNTFEE", date(2026, 11, 1), AS_OF, 2000))


def score() -> dict:
    results = []
    detected = missed = rejected = 0
    for case in cases():
        outcome, detail, kinds = "detected", "", []
        try:
            leads = detect(parse_text(case["text"]), AS_OF, tariffs=TARIFFS)
            kinds = [f"{lead.kind} {lead.row_id}" for lead in leads]
            if case["control"]:
                outcome = "flagged" if kinds else "clean"
            elif kinds:
                detected += 1
            else:
                outcome, missed = "missed", missed + 1
                detail = "parsed, but no lead came out"
        except LayoutError as error:
            outcome, rejected = "rejected by the parser", rejected + 1
            detail = str(error)
        results.append({"name": case["name"], "truth": case["truth"], "outcome": outcome,
                        "leads": kinds, "detail": detail, "control": case["control"],
                        "why_this_is_realistic": case["note"]})
    positives = [row for row in results if not row["control"]]
    control = [row for row in results if row["control"]]
    return {"cases": len(results), "positives": len(positives), "detected": detected,
            "missed": missed, "rejected": rejected,
            "recall": round(detected / max(1, len(positives)), 2),
            "controls": len(control), "controls_flagged": sum(row["outcome"] == "flagged" for row in control),
            "results": results}


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "evals" / "realistic.json"
    result = score()
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"realistic positives: {result['detected']} of {result['positives']} found "
          f"(recall {result['recall']}), {result['missed']} missed, {result['rejected']} rejected before detection; "
          f"{result['controls_flagged']} of {result['controls']} controls flagged")
    for row in result["results"]:
        print(f"  {row['outcome']:22} {row['name']:34} truth: {row['truth']}")
    print(f"wrote {out.relative_to(out.parents[1])}")


if __name__ == "__main__":
    main()
