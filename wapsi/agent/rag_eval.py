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


# The same six answers asked in a user's words rather than the regulation's.
PARAPHRASE_CASES = [
    {"id": "p-transfer-money-back",
     "question": "My UPI transfer to a friend's account failed and the money never arrived. How long can the bank take to put it back?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "p-shop-no-confirmation",
     "question": "I paid a shop by UPI and they say they never got the confirmation. When should my money come back?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item b"},
    {"id": "p-bank-silent-month",
     "question": "The bank has been silent on my complaint for a month. Can I go to the RBI yet?",
     "expect": "clause 10(1)(f)"},
    {"id": "p-how-much-per-day",
     "question": "How much does the bank pay me for each day it sits on a failed payment refund?",
     "expect": "annex row 4 (Unified Payments Interface (UPI)) item a"},
    {"id": "p-accept-award",
     "question": "After the Ombudsman decides in my favour, how long do I have to accept the money?",
     "expect": "clause 15(4)"},
    {"id": "p-imps-never-credited",
     "question": "Money left my account for an IMPS transfer and the other bank never credited it. What is the deadline?",
     "expect": "annex row 3 (Immediate Payment System (IMPS)) item a"},
]


def score(name: str, search, cases=None) -> dict:
    cases = cases or CASES
    rows, top1, top5 = [], 0, 0
    for case in cases:
        hits = search(case["question"])
        locators = [hit.locator for hit in hits]
        hit1 = bool(locators) and locators[0].startswith(case["expect"])
        hit5 = any(locator.startswith(case["expect"]) for locator in locators[:5])
        top1 += hit1
        top5 += hit5
        rows.append({"id": case["id"], "top1": hit1, "top5": hit5, "got": locators[:3]})
    return {"retriever": name, "top1": top1, "top5": top5, "total": len(cases), "rows": rows}


def fine_bm25(question: str, limit: int = 5) -> list[rag.Hit]:
    from wapsi.agent import chunking
    from wapsi import retrieval as core

    global _FINE
    if "_FINE" not in globals():
        _FINE = chunking.fine_index()
    ranked = _FINE.search_scored(question, limit)
    return [rag.Hit(passage.locator, passage.text, float(score)) for score, passage in ranked]


def expanded_score(name: str, model, cases, fn=None) -> dict:
    rows, top1, top5 = [], 0, 0
    for case in cases:
        expanded, _ = (fn or rag.expand)(case["question"], model)
        hits = rag.bm25(expanded, 5)
        locators = [hit.locator for hit in hits]
        hit1 = bool(locators) and locators[0].startswith(case["expect"])
        hit5 = any(locator.startswith(case["expect"]) for locator in locators[:5])
        top1 += hit1
        top5 += hit5
        rows.append({"id": case["id"], "top1": hit1, "top5": hit5,
                     "expanded": expanded, "got": locators[:3]})
    return {"retriever": name, "top1": top1, "top5": top5, "total": len(cases), "rows": rows}


def main() -> None:
    result = {"bm25": score("bm25", lambda q: rag.bm25(q, 5))}
    result["bm25_paraphrase"] = score("bm25_paraphrase", lambda q: rag.bm25(q, 5), PARAPHRASE_CASES)
    result["bm25_fine"] = score("bm25_fine", lambda q: fine_bm25(q, 5))
    result["bm25_fine_paraphrase"] = score("bm25_fine_paraphrase", lambda q: fine_bm25(q, 5), PARAPHRASE_CASES)
    if "--embeddings" in sys.argv:
        try:
            retriever = rag.EmbeddingRetriever.shared()
            result["embeddings"] = score("embeddings", lambda q: retriever.search(q, 5))
            result["fusion"] = score("fusion", lambda q: rag.fuse([rag.bm25(q, 10), retriever.search(q, 10)], 5))
            result["embeddings_paraphrase"] = score("embeddings_paraphrase",
                                                    lambda q: retriever.search(q, 5), PARAPHRASE_CASES)
            result["fusion_paraphrase"] = score("fusion_paraphrase",
                                                lambda q: rag.fuse([rag.bm25(q, 10), retriever.search(q, 10)], 5),
                                                PARAPHRASE_CASES)
        except Exception as error:
            result["embeddings_error"] = f"{type(error).__name__}: {error}"
    if "--expand" in sys.argv:
        from wapsi.agent.config import ModelConfig
        model = ModelConfig.from_env().chat()
        result["bm25_expanded"] = expanded_score("bm25_expanded", model, CASES)
        result["bm25_expanded_paraphrase"] = expanded_score("bm25_expanded_paraphrase", model, PARAPHRASE_CASES)
    if "--expand-append" in sys.argv:
        from wapsi.agent.config import ModelConfig
        model = ModelConfig.from_env().chat()
        result["bm25_expanded_append"] = expanded_score(
            "bm25_expanded_append", model, CASES, fn=rag.expand_append)
        result["bm25_expanded_append_paraphrase"] = expanded_score(
            "bm25_expanded_append_paraphrase", model, PARAPHRASE_CASES, fn=rag.expand_append)
    out = Path("evals/rag_eval.json")
    previous = {}
    if out.exists():
        try:
            previous = json.loads(out.read_text())
        except (ValueError, OSError):
            previous = {}
    # The file records every retriever measured so far, including the model-backed rows
    # that only a machine with the endpoint can measure. A run that cannot measure them
    # all would narrow that record without saying so, so it refuses instead: a row that
    # costs minutes to produce must not disappear because someone measured locally.
    unmeasured = [key for key in previous if key not in result]
    if unmeasured and "--drop-missing" not in sys.argv:
        print(
            "refusing to write evals/rag_eval.json: this run could not measure "
            + ", ".join(unmeasured)
            + "\nThe file holds every retriever measured so far. Configure the endpoint and pass"
            " --expand / --expand-append to measure those rows too, or pass --drop-missing to"
            " remove them on purpose.",
            file=sys.stderr,
        )
        raise SystemExit(1)
    out.parent.mkdir(parents=True, exist_ok=True)
    merged = result if "--drop-missing" in sys.argv else {**previous, **result}
    out.write_text(json.dumps(merged, indent=2))
    for name, block in result.items():
        if isinstance(block, dict) and "top1" in block:
            print(f"{name:<11} top1 {block['top1']}/{block['total']}  top5 {block['top5']}/{block['total']}")
            for row in block["rows"]:
                mark = "OK " if row["top1"] else ("top5" if row["top5"] else "MISS")
                print(f"   {mark} {row['id']:<32} {row['got'][0] if row['got'] else '-'}")
                if row.get("expanded"):
                    print(f"        expanded: {row['expanded'][:120]}")
        elif isinstance(block, str):
            print(name, block)


if __name__ == "__main__":
    main()
