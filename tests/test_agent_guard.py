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
