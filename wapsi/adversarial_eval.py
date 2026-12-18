"""Score the detectors on both synthetic sets and print the two numbers side by side."""
from __future__ import annotations

import json
from dataclasses import asdict
from datetime import date
from pathlib import Path

from .detectors import KINDS, Tariff, detect
from .fixtures import CUTOFF, TARIFFS, UNWANTED, fixture
from .lookalikes import variants, render
from .statement import parse_text


def _policy(tariffs, unwanted) -> dict:
    return {"tariffs": tuple(Tariff(t["code"], date.fromisoformat(t["start"]), date.fromisoformat(t["end"]),
                                    t["allowed_paise"]) for t in tariffs),
            "unwanted": {key: date.fromisoformat(day) for key, day in unwanted.items()}}


def planted() -> dict:
    expected = found = 0
    per_kind: dict[str, dict[str, int]] = {}
    for kind in KINDS:
        counts = {"expected": 0, "found": 0}
        for index in range(6):
            text, labels = fixture(index, kind)
            leads = detect(parse_text(text), CUTOFF, **_policy(TARIFFS, UNWANTED))
            expected += len(labels)
            counts["expected"] += len(labels)
            hit = {(lead.kind, lead.row_id) for lead in leads}
            matched = sum(1 for label in labels if (label["kind"], label["row_id"]) in hit)
            found += matched
            counts["found"] += matched
        per_kind[kind] = counts
    return {"expected": expected, "found": found, "recall": round(found / max(1, expected), 3), "per_kind": per_kind}


def adversarial() -> dict:
    results = []
    false_positives = missed = 0
    for variant in variants():
        leads = detect(parse_text(render(variant)), variant["as_of"],
                       **_policy(variant["tariffs"], variant["unwanted"]))
        expected = variant["expect"]
        false_positives += max(0, len(leads) - expected)
        missed += max(0, expected - len(leads))
        results.append({"name": variant["name"], "targets": variant["targets"], "why": variant["why"],
                        "expected": expected, "actual": len(leads),
                        "kinds": [lead.kind for lead in leads]})
    return {"variants": len(results), "false_positives": false_positives, "missed": missed,
            "false_positive_rate": round(false_positives / max(1, len(results)), 3), "results": results}


def score() -> dict:
    return {"planted": planted(), "adversarial": adversarial()}


def main() -> None:
    out = Path(__file__).resolve().parents[1] / "evals" / "adversarial.json"
    result = score()
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    plant, adv = result["planted"], result["adversarial"]
    print(f"planted set:     {plant['found']} of {plant['expected']} planted issues found (recall {plant['recall']})")
    print(f"adversarial set: {adv['false_positives']} false positives and {adv['missed']} misses "
          f"across {adv['variants']} look-alikes")
    for row in adv["results"]:
        mark = "clean" if row["actual"] == row["expected"] else ("FLAGGED" if row["actual"] > row["expected"] else "MISSED")
        print(f"  {mark:8} {row['name']:38} {row['targets']}")
    print(f"wrote {out.relative_to(out.parents[1])}")


if __name__ == "__main__":
    main()
