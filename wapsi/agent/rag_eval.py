"""Citation retrieval: does the right clause come back first?

Same questions for every retriever, so the comparison is a delta on one set.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from wapsi.agent import rag
from wapsi.agent.eval_set import CITATION_CASES as CASES, CITATION_PARAPHRASE_CASES as PARAPHRASE_CASES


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
    # Two model-free second retrievers, measured rather than assumed. Both are in rag.py
    # with their result written into the docstring: the n-gram index loses outright, the
    # corpus expansion buys one paraphrase at rank five and nothing at rank one.
    result["char_ngram"] = score("char_ngram", lambda q: rag.char_ngram_bm25(q, 5))
    result["char_ngram_paraphrase"] = score("char_ngram_paraphrase",
                                            lambda q: rag.char_ngram_bm25(q, 5), PARAPHRASE_CASES)
    result["corpus_expansion"] = score("corpus_expansion", lambda q: rag.corpus_expansion(q, 5))
    result["corpus_expansion_paraphrase"] = score("corpus_expansion_paraphrase",
                                                  lambda q: rag.corpus_expansion(q, 5),
                                                  PARAPHRASE_CASES)
    # Fusion, which is the cheap way to combine two retrievers and, on this corpus, never
    # better than the better of the two it combines: worth having measured rather than
    # asserted, since reciprocal rank fusion is the obvious next thing anyone would try.
    for name, first, second in (
            ("fusion_coarse_fine", rag.bm25, fine_bm25),
            ("fusion_coarse_char", rag.bm25, rag.char_ngram_bm25),
            ("fusion_coarse_expansion_fine", rag.corpus_expansion, fine_bm25)):
        result[name] = score(name, lambda q, a=first, b=second: rag.fuse([a(q, 10), b(q, 10)], 5))
        result[f"{name}_paraphrase"] = score(
            f"{name}_paraphrase", lambda q, a=first, b=second: rag.fuse([a(q, 10), b(q, 10)], 5),
            PARAPHRASE_CASES)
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
