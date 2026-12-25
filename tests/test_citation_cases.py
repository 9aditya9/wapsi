"""The citation numbers are reproducible from this repo, or they are not evidence.

Six questions worded as the regulation words them, and the same six answers asked in a
user's words. Both run through retrieval.cite(), the function the agent's search_rules tool
calls, so the two columns describe the product and not a side experiment. The numbers are
pinned rather than reported: a change to the retriever has to move them on purpose, and the
commit that moves them says why.
"""
from wapsi import retrieval
from wapsi.agent import rag_eval
from wapsi.agent.eval_set import CITATION_CASES, CITATION_PARAPHRASE_CASES


def score(cases):
    rows = []
    for case in cases:
        found = retrieval.cite(case["question"])
        correct = bool(found.get("found")) and (
            found["locator"].startswith(case["expect"]) or case["expect"] in found["text"])
        rows.append((case["id"], bool(found.get("found")), correct, found.get("locator")))
    return rows


def test_the_questions_live_in_the_eval_set_and_not_beside_it():
    # One copy, imported by the eval, so nobody can quote a number from a private list.
    assert rag_eval.CASES is CITATION_CASES
    assert rag_eval.PARAPHRASE_CASES is CITATION_PARAPHRASE_CASES
    assert len(CITATION_CASES) == 6 and len(CITATION_PARAPHRASE_CASES) == 6
    assert all(case["expect"] for case in CITATION_CASES + CITATION_PARAPHRASE_CASES)


def test_the_circular_set_is_answered_six_times_and_five_are_right():
    rows = score(CITATION_CASES)
    assert sum(row[1] for row in rows) == 6
    assert sum(row[2] for row in rows) == 5


def test_the_one_miss_is_the_sibling_sub_row_of_the_right_annex_row():
    # The compensation question is answered by item a, which carries the rupees-per-day
    # figure; the citation lands on item b, the same annex row's header. That is a
    # sub-row ranking miss, not a wrong clause, and it is written down as one.
    misses = [row for row in score(CITATION_CASES) if not row[2]]
    assert [row[0] for row in misses] == ["compensation-payable"]
    assert misses[0][3].startswith("annex row 4 (Unified Payments Interface (UPI)) item b")


def test_the_paraphrase_set_is_refused_rather_than_guessed():
    # Zero of six, and only one is even returned: the coverage floor refuses a question
    # whose words do not appear in the regulation, which is the designed behaviour. When it
    # was lowered far enough to answer all six, three of the six answers were wrong, so the
    # floor stays and the vocabulary gap is the second retriever's job.
    rows = score(CITATION_PARAPHRASE_CASES)
    assert sum(row[1] for row in rows) == 1
    assert sum(row[2] for row in rows) == 0
