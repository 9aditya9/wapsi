"""Report whether the passage a user would be shown actually contains the answer.

Two measurements, because they are not the same question. `top1` is the best single passage
the index ranks first. `cited` is what `cite()` hands back, which is what the product shows a
person: the same passage, with the sub-paragraphs either side of it inside its clause. An
answer that runs across a sub-paragraph boundary is in the second and not the first, and
reporting only the first understates the product while reporting only the second hides the
ranking. Both are kept.
"""
import json
from pathlib import Path

from .retrieval import Index, cite

CASES = [
    ("how long does a bank have to reverse a UPI merchant payment", "T + 5"),
    ("UPI transfer beneficiary not credited auto reversal by beneficiary bank", "T + 1"),
    ("what is the compensation for each day of delay", "100"),
    ("when does the 2026 ombudsman scheme come into force", "July 1, 2026"),
    ("no reply from the bank how long before I can complain to the ombudsman", "30 days"),
    ("how many days do I have to file after the last reply", "90 days"),
    ("is the 2021 ombudsman scheme still used for new complaints", "stand repealed"),
    ("maximum compensation for consequential loss", "30 lakh"),
]


def evaluate():
    # No index parameter: cite() builds its own index, so an argument here would be accepted
    # and then ignored. The ranking columns below use this local index.
    index = Index()
    rows = []
    for question, expected in CASES:
        top = index.search(question, 1)
        shown = cite(question)
        rows.append({"question": question, "expected": expected,
                     "locator": top[0].locator if top else None,
                     "top1_contains_answer": bool(top and expected in top[0].text),
                     "top3_contains_answer": any(expected in item.text for item in index.search(question, 3)),
                     "cited_locator": shown.get("locator"),
                     "cited_found": bool(shown.get("found")),
                     "cited_contains_answer": bool(shown.get("found")) and expected in shown.get("text", "")})
    hit = sum(row["top1_contains_answer"] for row in rows)
    cited = sum(row["cited_contains_answer"] for row in rows)
    return {"cases": len(rows), "top1_hits": hit, "top1_rate": hit / len(rows),
            "cited_hits": cited, "cited_rate": cited / len(rows),
            "top3_hits": sum(row["top3_contains_answer"] for row in rows), "rows": rows}


if __name__ == "__main__":
    out = Path("evals/citations.json")
    result = evaluate()
    out.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps({key: result[key] for key in
                      ("cases", "top1_hits", "top1_rate", "cited_hits", "cited_rate", "top3_hits")},
                     indent=2))
