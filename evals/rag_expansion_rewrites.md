# The twelve rewrites, kept next to the table

Generated from `evals/rag_eval.json`. The left column is the question as the user wrote it.
The rewrite column is what the model produced when asked for the circular's vocabulary.
`Replace` is where BM25 landed on the rewrite alone; `Append` is where it landed on the
question with the rewrite appended.

| Question | Rewrite the model produced | Replace | Append |
| --- | --- | --- | --- |
| How long does a bank have to reverse a failed UPI transfer when the beneficiary account was not credited? | complainant, turnaround time, auto-reversal, grounds, Ombudsman, Regulated Entity, sub-clause | miss | top-1 |
| What is the timeline to reverse a UPI payment to a merchant when the transaction confirmation was not received? | complainant, turnaround time, auto-reversal, grounds, Ombudsman, Regulated Entity, sub-clause | miss | top-1 |
| When can a complainant approach the Ombudsman because the bank did not reply in time? | complainant Ombudsman turnaround time maintainability sub-clause | miss | top-5 |
| What compensation is payable per day for a delay in auto-reversal of a failed UPI transaction? | complainant, compensation, maintainability, grounds, auto-reversal, turnaround time, Ombudsman, Regulated Entity, sub-clause | miss | top-5 |
| How long does a complainant have to accept the Award in full and final settlement? | complainant, Award, turnaround time, full and final settlement | top-1 | top-1 |
| What is the turnaround time when an IMPS transfer is debited but the beneficiary account is not credited? | turnaround time IMPS transfer complainant Ombudsman Regulated Entity sub-clause auto-reversal | top-5 | top-1 |
| My UPI transfer to a friend's account failed and the money never arrived. How long can the bank take to put it back? | complainant, maintainability, grounds, auto-reversal, turnaround time, Ombudsman, Regulated Entity, sub-clause | miss | top-1 |
| I paid a shop by UPI and they say they never got the confirmation. When should my money come back? | complainant, maintainability, grounds, auto-reversal, turnaround time, Ombudsman, Regulated Entity, sub-clause | miss | top-1 |
| The bank has been silent on my complaint for a month. Can I go to the RBI yet? | complainant,RBI,turnaround time,Ombudsman,Regulated Entity | miss | miss |
| How much does the bank pay me for each day it sits on a failed payment refund? | complainant, maintainability, grounds, auto-reversal, turnaround time, Ombudsman, Regulated Entity, sub-clause | miss | top-5 |
| After the Ombudsman decides in my favour, how long do I have to accept the money? | complainant, turnaround time, Ombudsman, Regulated Entity, auto-reversal, maintainability, grounds | miss | miss |
| Money left my account for an IMPS transfer and the other bank never credited it. What is the deadline? | complainant, maintainability, grounds, auto-reversal, turnaround time, Ombudsman, Regulated Entity, sub-clause | miss | top-1 |
