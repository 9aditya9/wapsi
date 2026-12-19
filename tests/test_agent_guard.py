"""The guardrail refuses money the tools did not return."""
from wapsi.agent import guard


def test_an_amount_the_tools_returned_passes():
    evidence = ['{"owed_paise": 110000}', 'compensation 1,100.00 rupees']
    passed, offenders = guard.check("The bank owes you 1,100.00 rupees for eleven days.", evidence)
    assert passed and offenders == []


def test_an_invented_amount_fails():
    evidence = ['{"owed_paise": 110000}']
    passed, offenders = guard.check("The bank owes you 1,800.00 rupees.", evidence)
    assert not passed and offenders == ["1800.00"]


def test_the_same_amount_written_differently_is_traced():
    evidence = ["₹1,80,000.50 credited"]
    passed, _ = guard.check("A credit of Rs. 180000.50 was seen.", evidence)
    assert passed


def test_dates_and_clause_numbers_are_not_amounts():
    assert guard.amounts_in("Annex 4(a), effective 2019-10-15, T+5 days, rule RBI-TAT-UPI-4B") == []


def test_an_answer_with_no_money_is_clean():
    passed, offenders = guard.check("The deadline has not passed; nothing is claimed yet.", [])
    assert passed and offenders == []

EVIDENCE = ['{"rule_id": "RBI-TAT-UPI-4A", "annex_row": "4(a)", "owed_paise": 110000}']


def test_a_citation_the_tools_returned_resolves():
    passed, offenders = guard.check_answer(
        "Under RBI-TAT-UPI-4A, annex 4(a), the bank owes 1,100.00 rupees.", EVIDENCE)
    assert passed and offenders == {"money": [], "citations": []}


def test_an_annex_row_that_does_not_exist_fails_the_run():
    passed, offenders = guard.check_answer(
        "Under RBI-TAT-UPI-4A, annex 4(c), the bank owes 1,100.00 rupees.", EVIDENCE)
    assert not passed and offenders["citations"] == ["annex4c"]


def test_an_invented_rule_id_fails_the_run():
    passed, offenders = guard.check_answer("Rule ID 456789 says the deadline passed.", EVIDENCE)
    assert not passed and "rule456789" in offenders["citations"]


def test_a_draft_with_no_citation_is_not_a_citation_failure():
    passed, offenders = guard.check_answer("The deadline has not passed yet.", EVIDENCE)
    assert passed and offenders["citations"] == []
