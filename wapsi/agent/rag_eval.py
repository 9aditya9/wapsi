"""Citation retrieval: does the right clause come back first?

Same questions for every retriever, so the comparison is a delta on one set.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from wapsi.agent import rag

CASES = [
    {"id": "transfer-reversal-timeline",
     "question": "How long does a bank have to reverse a failed UPI transfer when the beneficiary account was not credited?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "merchant-confirmation-timeline",
     "question": "What is the timeline to reverse a UPI payment to a merchant when the transaction confirmation was not received?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item b"},
    {"id": "ombudsman-no-reply",
     "question": "When can a complainant approach the Ombudsman because the bank did not reply in time?",
     "expect": "clause 10(1)(f)"},
    {"id": "compensation-payable",
     "question": "What compensation is payable per day for a delay in auto-reversal of a failed UPI transaction?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "award-acceptance-window",
     "question": "How long does a complainant have to accept the Award in full and final settlement?",
     "expect": "clause 15(4)"},
    {"id": "imps-reversal",
     "question": "What is the turnaround time when an IMPS transfer is debited but the beneficiary account is not credited?",
     "expect": "annex row 3 (Immediate Payment System (IMPS)) item a"},
]


def score(name: str, search) -> dict:
    rows, top1, top5 = [], 0, 0
    for case in CASES:
        hits = search(case["question"])
        locators = [hit.locator for hit in hits]
        hit1 = bool(locators) and locators[0].startswith(case["expect"])
        hit5 = any(locator.startswith(case["expect"]) for locator in locators[:5])
        top1 += hit1
        top5 += hit5
        rows.append({"id": case["id"], "top1": hit1, "top5": hit5, "got": locators[:3]})
    return {"retriever": name, "top1": top1, "top5": top5, "total": len(CASES), "rows": rows}


def main() -> None:
    result = {"bm25": score("bm25", lambda q: rag.bm25(q, 5))}
    if "--embeddings" in sys.argv:
        try:
            retriever = rag.EmbeddingRetriever.shared()
            result["embeddings"] = score("embeddings", lambda q: retriever.search(q, 5))
            result["fusion"] = score("fusion", lambda q: rag.fuse([rag.bm25(q, 10), retriever.search(q, 10)], 5))
        except Exception as error:
            result["embeddings_error"] = f"{type(error).__name__}: {error}"
    out = Path("evals/rag_eval.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2))
    for name, block in result.items():
        if isinstance(block, dict) and "top1" in block:
            print(f"{name:<11} top1 {block['top1']}/{block['total']}  top5 {block['top5']}/{block['total']}")
            for row in block["rows"]:
                mark = "OK " if row["top1"] else ("top5" if row["top5"] else "MISS")
                print(f"   {mark} {row['id']:<32} {row['got'][0] if row['got'] else '-'}")
        elif isinstance(block, str):
            print(name, block)


if __name__ == "__main__":
    main()
