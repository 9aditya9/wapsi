"""The two model-free second retrievers, pinned where they were measured.

Neither is in the agent's path. The character n-gram index loses to word-level BM25 and the
corpus expansion buys recall without buying rank one, so both are reported in the eval and
left out of the answer. Pinning them means a future change to the corpus or the tokeniser
has to move these numbers deliberately, and the commit that moves them says why.
"""
from wapsi.agent import rag
from wapsi.agent.eval_set import CITATION_CASES, CITATION_PARAPHRASE_CASES


def score(cases, fn):
    top1 = top5 = 0
    for case in cases:
        hits = fn(case["question"])
        top1 += bool(hits) and (hits[0].locator.startswith(case["expect"]) or case["expect"] in hits[0].text)
        top5 += any(hit.locator.startswith(case["expect"]) or case["expect"] in hit.text for hit in hits)
    return top1, top5


def test_character_ngrams_lose_to_word_level_bm25():
    assert score(CITATION_CASES, lambda q: rag.bm25(q, 5)) == (5, 6)
    assert score(CITATION_CASES, lambda q: rag.char_ngram_bm25(q, 5)) == (3, 5)
    assert score(CITATION_PARAPHRASE_CASES, lambda q: rag.bm25(q, 5)) == (3, 4)
    assert score(CITATION_PARAPHRASE_CASES, lambda q: rag.char_ngram_bm25(q, 5)) == (2, 4)


def test_corpus_expansion_buys_one_paraphrase_at_rank_five_and_no_rank_one():
    assert score(CITATION_CASES, lambda q: rag.corpus_expansion(q, 5)) == (5, 6)
    assert score(CITATION_PARAPHRASE_CASES, lambda q: rag.corpus_expansion(q, 5)) == (3, 5)


def test_the_expansion_terms_are_the_corpus_words_the_question_did_not_use():
    question = CITATION_PARAPHRASE_CASES[0]["question"]
    terms = rag.expansion_terms(question)
    assert terms and all(len(term) >= 4 for term in terms)
    asked = {word.lower() for word in question.split()}
    assert not [term for term in terms if term in asked]
