"""What the coverage floor costs, measured by moving it rather than argued about.

`cite()` refuses a passage that answers too little of the question. That refusal is why the agent
does not cite the wrong clause, and it is also why a question asked in a user's words comes back
with nothing. This sweeps the floor over both question sets so the trade is a number instead of a
preference: how many questions get answered, and how many of those answers are right.

Run it with `python3 -m wapsi.agent.floor_sweep`. It writes evals/floor_sweep.json.
"""
from __future__ import annotations

import json
from pathlib import Path

from wapsi import retrieval
from wapsi.agent.eval_set import CITATION_CASES, CITATION_PARAPHRASE_CASES

FLOORS = (0.30, 0.25, 0.20, 0.15, 0.10)


def sweep(floors=FLOORS) -> dict:
    rows = []
    for floor in floors:
        row = {"floor": floor}
        for name, cases in (("regulation", CITATION_CASES), ("paraphrase", CITATION_PARAPHRASE_CASES)):
            answered = correct = 0
            for case in cases:
                found = retrieval.cite(case["question"], floor=floor)
                if not found.get("found"):
                    continue
                answered += 1
                correct += (found["locator"].startswith(case["expect"])
                            or case["expect"] in found["text"])
            row[name] = {"answered": answered, "correct": correct, "cases": len(cases)}
        rows.append(row)
    return {"floors": rows,
            "note": "answered is how many questions cite() returned a passage for at that floor; "
                    "correct is how many of those name the passage the answer is in. The product "
                    "uses 0.30, the first row."}


def main() -> None:
    result = sweep()
    out = Path("evals/floor_sweep.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n")
    for row in result["floors"]:
        reg, para = row["regulation"], row["paraphrase"]
        print(f"floor {row['floor']:.2f}: regulation {reg['correct']}/{reg['cases']} correct "
              f"({reg['answered']} answered), paraphrase {para['correct']}/{para['cases']} correct "
              f"({para['answered']} answered)")


if __name__ == "__main__":
    main()
