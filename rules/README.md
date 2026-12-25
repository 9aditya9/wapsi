# Rules used by the prototype

These are **synthetic review rules**, not a real user's eligibility decision or a promise of compensation. Every figure below was checked against the two source documents on 25 December 2026 and the sentence it comes from is recorded in [verification.md](verification.md); `tests/test_rules_sources.py` fails if the table and those sentences drift apart. We implement two domestic UPI failure rows only. Do not apply them to successful payments, other rails, a payment stopped by the customer, a duplicate, a fee, or an unwanted subscription. No workflow sends or files a complaint.

## Failed transactions

Primary source: RBI circular [RBI/2019-20/67, DPSS.CO.PD No.629/02.01.014/2019-20, September 20, 2019](https://www.rbi.org.in/commonman/Upload/English/Notification/PDFs/NT6720092019.pdf).

| Rule | Primary locator | Meaning |
| --- | --- | --- |
| Effective date | Circular paragraph 7 | Applies from October 15, 2019. |
| Eligibility | Annex, General Instructions 2 and 7 | Failure not attributable to the customer; domestic originator and beneficiary. A debit alone does not establish failure or lack of credit. |
| Date basis and reversal | Annex, General Instructions 4 and 5 | T is the transaction's calendar date. R means reversal concluded and the issuer/originator received the funds. Do not use a reversal request or pending credit as proof. |
| Transfer, beneficiary not credited | Annex table row 4(a) | If the beneficiary cannot be credited, auto-reversal by the beneficiary bank latest T+1. ₹100/day for delay beyond T+1. Annex General Instruction 1(a) addresses the beneficiary for credit-push delay, so Wapsi never says the statement holder is necessarily the compensation recipient. |
| Merchant confirmation not received | Annex table row 4(b) | Auto-reversal within T+5. ₹100/day for delay beyond T+5. |
| Automatic compensation | Circular paragraph 5 | Where compensation applies it is credited without waiting for a claim. A projected figure is not a new balance or proof that the amount is still owed. |

Fixtures provide domestic status, failure evidence and a fixed inclusive statement coverage date. The app does not infer those from a bare debit. Dates are already local calendar dates, not rounded from hours. Any estimate is an illustrative calculation through a qualifying reversal date or verified coverage date, capped at the fixed evaluation date. Separate principal from any illustrative delay amount. Don't turn either into a guaranteed claim.

## Ombudsman (reference only, not automated)

Primary source: [Reserve Bank – Integrated Ombudsman Scheme, 2026](https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf). Earlier source: [2021 Scheme](https://rbidocs.rbi.org.in/rdocs/content/pdfs/RBIOS2021_121121.pdf).

| Rule | Primary locator | Meaning |
| --- | --- | --- |
| Effective date and transition | 2026 clauses 1(2) and 20(1)–(2) | New scheme effective July 1, 2026. The 2021 scheme is repealed on that date; complaints received before then, associated appeals and execution of awards continue under the previous rules. |
| First raise the issue with the entity | 2026 clause 10(1)(e) | First complain to the regulated entity and retain proof. Merely copying RBI is not a substitute, clause 10(1)(a). |
| No reply or unsatisfactory reply | 2026 clause 10(1)(f) | For no reply, the wait is 30 days after receipt or the applicable longer RBI/NPCI/card-network deadline. An unsatisfactory reply or resolution is a separate path. |
| Filing window | 2026 clause 10(1)(g) | File within 90 days from the later of the clause 10(1)(f) deadline or the last communication from the regulated entity. Other conditions still apply. |

Fee and mandate findings use only the explicitly fictional tariff and the fixture user's explicit mandate flag. A flag is not proof of revocation, a policy breach or compensation eligibility. A duplicate match is an evidence lead, not an adjudication. Before real-world use, verify scope, current amendments, applicable payment-network rules, the specific bank schedule and the evidence for the individual case.
