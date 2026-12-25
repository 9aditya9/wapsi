"""Fusion, measured rather than assumed.

Reciprocal rank fusion is the obvious way to combine two retrievers, so it was tried on this
corpus and it loses to the better of the two it combines, on both question sets. These numbers
are committed so the next person does not have to try it again to find that out, and pinned so a
corpus change has to move them deliberately.
"""
from wapsi.agent import rag, rag_eval
from wapsi.agent.eval_set import CITATION_CASES, CITATION_PARAPHRASE_CASES

FINE = rag_eval.fine_bm25


def score(cases, fn):
    top1 = top5 = 0
    for case in cases:
        hits = fn(case["question"])
        top1 += bool(hits) and (hits[0].locator.startswith(case["expect"]) or case["expect"] in hits[0].text)
        top5 += any(hit.locator.startswith(case["expect"]) or case["expect"] in hit.text for hit in hits)
    return top1, top5


def fused(a, b):
    return lambda question: rag.fuse([a(question, 10), b(question, 10)], 5)


def test_fusing_coarse_with_sub_clause_chunks_loses_to_sub_clause_alone():
    # Sub-clause alone is 5/6 and 6/6 on the circular set and 4/6 and 5/6 on the paraphrases.
    assert score(CITATION_CASES, fused(rag.bm25, FINE)) == (4, 5)
    assert score(CITATION_PARAPHRASE_CASES, fused(rag.bm25, FINE)) == (3, 4)


def test_fusing_coarse_with_character_ngrams_loses_to_coarse_alone():
    assert score(CITATION_CASES, fused(rag.bm25, rag.char_ngram_bm25)) == (4, 6)
    assert score(CITATION_PARAPHRASE_CASES, fused(rag.bm25, rag.char_ngram_bm25)) == (2, 4)


def test_fusing_the_two_expanded_rankings_loses_at_rank_one():
    assert score(CITATION_CASES, fused(rag.corpus_expansion, FINE)) == (4, 5)
    # The paraphrase top five is where expansion does its one good thing, and fusion keeps it.
    assert score(CITATION_PARAPHRASE_CASES, fused(rag.corpus_expansion, FINE)) == (3, 5)


def test_the_committed_eval_records_the_same_six_rows():
    import json
    from pathlib import Path
    data = json.loads(Path("evals/rag_eval.json").read_text())
    expected = {
        "fusion_coarse_fine": (4, 5), "fusion_coarse_fine_paraphrase": (3, 4),
        "fusion_coarse_char": (4, 6), "fusion_coarse_char_paraphrase": (2, 4),
        "fusion_coarse_expansion_fine": (4, 5), "fusion_coarse_expansion_fine_paraphrase": (3, 5),
    }
    for name, (top1, top5) in expected.items():
        assert (data[name]["top1"], data[name]["top5"]) == (top1, top5), name
