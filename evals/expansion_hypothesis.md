# Pre-registered hypothesis: append the rewrite instead of replacing it

Written and committed before the run, so the result cannot be read as tuning.

## What failed

Replacing the question with the model's rewrite scored 1/6 top-1 and 2/6 top-5 on the
circular set, and 0/6 on both columns of the paraphrase set, against 5/6, 6/6, 4/6 and 5/6
for plain BM25 over sub-clause chunks. The logged rewrites show why: the model returned the
same boilerplate list of regulation words for almost every question, and the terms that
identify which clause is meant - IMPS, transfer reversal, merchant, award - did not survive
the rewrite.

## The hypothesis

If the loss comes from the rewrite replacing the discriminative terms, then appending the
rewrite to the question should keep those terms and add the bridging vocabulary on top.

Prediction, stated in advance:

- the circular set stays at 5/6 top-1 and 6/6 top-5, because the original terms are still
  in the query;
- the paraphrase set improves above 4/6 top-1 if the bridging vocabulary is doing the work
  the diagnosis said it could do;
- the known miss ("the bank has been silent on my complaint") is the case most likely to
  move.

Falsifiers: if the paraphrase set does not improve, the vocabulary gap is not the binding
constraint and expansion earns nothing. If the circular set drops, appending dilutes the
query the same way replacing did, and expansion loses on both counts. If the paraphrase set
improves while the circular set drops, that is a trade of the same shape as fusion, and it
loses.

Either way the row is reported as measured.

## Outcome

Run once, on both question sets, after this file was committed.

| Retriever | Circular top-1 | top-5 | Paraphrase top-1 | top-5 |
| --- | ---: | ---: | ---: | ---: |
| BM25, sub-clause chunks (baseline) | 5 / 6 | 6 / 6 | 4 / 6 | 5 / 6 |
| Append the rewrite | 4 / 6 | 6 / 6 | 3 / 6 | 4 / 6 |

The falsifier fired: the circular set dropped, so appending dilutes the query the same way
replacing did, and expansion loses on both counts. The paraphrase set did not improve, so
the vocabulary gap is not what a rewrite of this kind closes on this corpus.

The dilution has a direction, which is the useful part. The boilerplate the model appends -
maintainability, grounds, turnaround time, Ombudsman - is densest in the generic clauses, so
clause 12(3), "Initial Scrutiny, Maintainability and Registration of Complaints", outranks
the clause that answers the question. The escalation question moved from clause 10(1)(f) to
12(3); the award-acceptance paraphrase moved from 15(4) to 12(3); the known miss stayed a
miss, moving only from clause 8(6) to 14(2). Expansion as a retrieval technique is closed on
this corpus. It is not tuned further.
