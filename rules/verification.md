# Verified against the two source documents

Checked on 25 December 2026. Both documents were fetched from RBI's own site and read as
text, not taken from reporting about them. Every figure the code uses is listed with the
sentence it comes from. Nothing here was changed to fit the code: the code was already
right, and this file is the record of the check plus the two things the check found.

Text copies live beside this file: `rules/corpus/tat-2019.md` and
`rules/corpus/ombudsman-2026.md`. `tests/test_rules_sources.py` pins every row below to
those files, so a number cannot drift away from the sentence it came from without a test
failing.

## 1. Failed transactions: RBI/2019-20/67, DPSS.CO.PD No.629/02.01.014/2019-20, 20 September 2019

Source: https://www.rbi.org.in/commonman/Upload/English/Notification/PDFs/NT6720092019.pdf
(fetched 25 December 2026, 350 KB PDF, 197 lines of extracted text)

| Figure in the code | Locator | The sentence it comes from | Verdict |
| --- | --- | --- | --- |
| Applies from 2019-10-15 (`upi-tat.json` `source.effective_from`) | Paragraph 7 | "This directive is issued under Section 10(2) read with Section 18 of the Payment and Settlement Systems Act, 2007 (Act 51 of 2007) and shall come into effect from October 15, 2019." | Matches |
| Compensation is not conditional on a claim | Paragraph 5 | "Wherever financial compensation is involved, the same shall be effected to the customer's account suo moto, without waiting for a complaint or claim from the customer." | Matches |
| A failed transaction is one not attributable to the customer | Annex, General Instruction 2 | "A 'failed transaction' is a transaction which has not been fully completed due to any reason not attributable to the customer such as failure in communication links, non-availability of cash in an ATM, time-out of sessions, etc." | Matches |
| T is the calendar date of the transaction | Annex, General Instruction 4 | "T is the day of transaction and refers to the calendar date." | Matches |
| Only a concluded reversal counts, not a request or a pending credit | Annex, General Instruction 5 | "R is the day on which the reversal is concluded and the funds are received by the issuer / originator." | Matches |
| Both parties in India | Annex, General Instruction 7 | "Domestic transactions i.e., those where both the originator and beneficiary are within India are covered under this framework." | Matches |
| On a credit-push transfer the penalty is owed to the beneficiary, so the statement holder is not necessarily the recipient | Annex, General Instruction 1(a) | "If the transaction is a 'credit-push' funds transfer and the beneficiary account is not credited while the debit to originator has been effected, then credit is to be effected within the prescribed time period failing which the penalty has to be paid to the beneficiary" | Matches |
| UPI transfer: reversal by T+1, Rs 100 a day beyond it (`RBI-TAT-UPI-4A`, `days: 1`, `daily_compensation_paise: 10000`) | Annex table, row 4(a) | "Account debited but the beneficiary account is not credited (transfer of funds). If unable to credit the beneficiary account, auto reversal (R) by the Beneficiary bank latest on T + 1 day. Rs 100/- per day if delay is beyond T + 1 day." | Matches |
| UPI merchant payment: reversal within T+5, Rs 100 a day beyond it (`RBI-TAT-UPI-4B`, `days: 5`, `daily_compensation_paise: 10000`) | Annex table, row 4(b) | "Account debited but transaction confirmation not received at merchant location (payment to merchant). Auto-reversal within T + 5 days. Rs 100/- per day if delay is beyond T + 5 days." | Matches |

### What the check found in this document

**Row 7(b) sets no compensation, and that matters for the autopay detector.** The NACH row
for "Account debited despite revocation of debit mandate with the bank by the customer" reads:
"Customer's bank will be responsible for such debit. Resolution to be completed within T + 1
day." The compensation column is empty. So the circular gives a deadline for a revoked
mandate but no Rs 100 a day, and an autopay finding cannot claim compensation from this
document. The code already refuses to: `detect()` labels that lead `FIXTURE-UNWANTED`, carries
no estimate, and its summary says the debit is what was taken and revocation is not
established. That is now backed by the empty cell rather than by caution. Anyone who wants to
add Rs 100 a day to an autopay claim has to find a document that says so, and this table is
where they will look first.

## 2. Ombudsman: Reserve Bank - Integrated Ombudsman Scheme, 2026

Source: https://rbidocs.rbi.org.in/rdocs/content/pdfs/SCHEME16012026_A.pdf
(fetched 25 December 2026, 17 pages, 41,151 characters of extracted text)

| Figure in the code | Locator | The sentence it comes from | Verdict |
| --- | --- | --- | --- |
| In force from 2026-07-01 | Clause 1(2) | "It shall come into force with effect from July 1, 2026." | Matches |
| The 2021 scheme is repealed on that date, and older complaints keep the old rules | Clauses 20(1) and 20(2) | "The Reserve Bank - Integrated Ombudsman Scheme, 2021, shall stand repealed as on July 01, 2026." / "The adjudication of complaints under the Reserve Bank - Integrated Ombudsman Scheme, 2021, received before July 01, 2026, appeals arising from decisions made under the said Scheme, and the execution of Awards issued thereunder shall continue to be governed by the provisions of the Reserve Bank - Integrated Ombudsman Scheme, 2021..." | Matches |
| The entity must be complained to first, with proof | Clause 10(1)(e) | "the Complainant had first made a complaint in writing or through any other mode to the Regulated Entity concerned, where proof of having made a complaint can be produced by the Complainant, before making a complaint under the Scheme" | Matches |
| Copying RBI is not a complaint | Clause 10(1)(a) | "the complaint is addressed to the RBI Ombudsman directly. However, it does not include a communication in which the Reserve Bank is merely endorsed/marked in copy (whether by e-mail or in physical form)" | Matches |
| The wait before filing is 30 days after the entity received the complaint, or the RBI/NPCI/card-network timeline, whichever is higher | Clause 10(1)(f) | "the Complainant has not received any reply within 30 days or within the time specified by the Reserve Bank, National Payments Corporation of India, or under Card Network guidelines, if any, whichever is higher after the Regulated Entity received the complaint; or the Complainant is not satisfied with the reply / resolution provided by the Regulated Entity" | Matches |
| The filing window is 90 days from the later of that deadline or the entity's last communication | Clause 10(1)(g) | "the complaint is made to the RBI Ombudsman within 90 days from the date on which the timeline specified in sub-clause (1)(f) expires or the date of the last communication from the concerned Regulated Entity, whichever is later" | Matches |

### What the check found in this document

**The 30 days run from the complaint reaching the entity, not from the transaction.** Clause
10(1)(f) makes the wait start when "the Regulated Entity received the complaint", and takes
the higher of 30 days and any RBI/NPCI/card-network timeline. The case machine's escalation
is currently driven by the reversal deadline instead: `Case.deadline` is the transaction date
plus T+1 or T+5 from the 2019 circular, and `next_checkpoint` returns that same date with
"Escalate if no reply has arrived by the deadline". Read against this clause, a case that
escalates on that date would be filing a complaint the Ombudsman can reject as not yet
maintainable. The README already describes the correct behaviour ("After 30 days it drafts the
RBI CMS complaint"), so this is the code disagreeing with the document, not the plan
disagreeing with it. Fixed separately in the escalation-timing change, which adds the
complaint deadline and a test that a case cannot escalate early.

## What this check does not cover

- The corpus files are a transcription of the two PDFs. The comparison here is code against
  corpus, and corpus against the fetched PDF text for the sentences quoted above. It is not a
  diff of the whole document.
- The circular has been amended in other respects since 2019 and NPCI issues its own UPI
  circulars. Neither was in scope: the code applies the 2019 TAT framework and nothing else,
  and the rule table says so.
- The bank's published fee schedule is per-bank and not in either document. The fee detector
  reads it as an input, which is why `fee_mismatch` has no RBI rule id.
