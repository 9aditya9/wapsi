"""The coverage floor's cost, pinned.

The floor is the reason the agent does not cite the wrong clause, and also the reason a question
asked in a user's words gets nothing back. Moving it shows the trade as a number: at the floor the
product uses, one paraphrase question of six is answered and it names the wrong passage; low enough to answer all
six, three of the six answers are wrong. That is why the floor stays where it is.
"""
from wapsi import retrieval
from wapsi.agent import floor_sweep


def test_the_product_floor_answers_one_paraphrase_and_it_names_the_wrong_passage():
    row = floor_sweep.sweep((retrieval.MIN_COVERAGE_SHARE,))["floors"][0]
    assert row["floor"] == 0.3
    assert row["regulation"] == {"answered": 6, "correct": 5, "cases": 6}
    assert row["paraphrase"] == {"answered": 1, "correct": 0, "cases": 6}


def test_low_enough_to_answer_every_paraphrase_gets_half_of_them_wrong():
    row = floor_sweep.sweep((0.10,))["floors"][0]
    assert row["paraphrase"] == {"answered": 6, "correct": 3, "cases": 6}
    assert row["regulation"] == {"answered": 6, "correct": 5, "cases": 6}


def test_the_floor_never_changes_the_regulation_column():
    # Every floor from 0.30 down answers all six regulation questions and gets five right, so the
    # trade is entirely on the paraphrase side and not a general loosening.
    for row in floor_sweep.sweep()["floors"]:
        assert row["regulation"] == {"answered": 6, "correct": 5, "cases": 6}, row["floor"]


def test_cite_without_a_floor_is_the_product_floor():
    question = "My UPI transfer failed and the money never arrived. How long can the bank take?"
    assert retrieval.cite(question) == retrieval.cite(question, floor=retrieval.MIN_COVERAGE_SHARE)


def test_the_committed_sweep_matches_a_fresh_run():
    import json
    from pathlib import Path
    committed = json.loads(Path("evals/floor_sweep.json").read_text())
    assert committed["floors"] == floor_sweep.sweep()["floors"]
