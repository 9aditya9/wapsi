# Pre-registered hypothesis: retrieve in code, not in the tool list

Written and committed before the run.

## What failed

`search_rules` added to the research node's tool list dropped graph cases from 4/4 to 1/4: the
model called the reader and skipped `lookup_rule`, so no rule id or annex row reached the
draft (`evals/research_tool_wiring.md`).

## The change

The clause is retrieved deterministically in the research node, before the model is asked
anything, and its text is put in front of the model as evidence. The tool list is back to the
six tools it had before the wiring, so the model keeps exactly the decision it had: which rule
applies and what it entitles.

The money guard is deliberately not widened by this. Retrieved clause text may support a
citation, because a draft that names "clause 10(1)(f)" should be allowed to, but an amount in
the draft must still be traceable to a tool result. A clause that states an amount is not a
licence to quote it, because the figure for a case is computed, not read off the regulation.

## Prediction, stated before the run

- graph cases stay at 4/4, since the decision the model makes is unchanged;
- citations do not get worse, and may improve: the clause text is now in the prompt, so a
  draft can cite the provision itself rather than only the annex row;
- wall time does not get worse, because BM25 over 257 passages costs milliseconds and no
  extra model turn is added.

## Falsifiers

Any graph case below 4/4 falsifies the architecture claim. A citation count no better than
the pre-wiring run, with time unchanged, means retrieval in code is neutral here and should be
described as neutral rather than as a gain. Time worse by more than run-to-run noise (the
pre-wiring cases ranged 70.6-84.6 s) means the extra prompt text is costing prefill, and that
is a trade to state plainly.

## Outcome

Run once, on the same four cases, same model, after this file was committed.

| | Before (tool in the list) | Wired as a tool (regression) | Retrieval in code |
| --- | ---: | ---: | ---: |
| Graph cases | 4 / 4 | 1 / 4 | 4 / 4 |
| Trajectory score, mean | 1.0 | 0.55 | 1.0 |
| Tool calls per case | lookup_rule + compute_compensation | search_rules + compute_compensation | lookup_rule + compute_compensation |
| Citations resolved / made | 2/2, 1/1, 2/2, 2/2 | 0/1, 0/0, 0/0, 2/2 | 2/2, 1/1, 2/2, 1/1 |
| Total wall time, four cases | 311.2 s | 302.8 s | 310.5 s |

Two of the three predictions held and one did not.

Held: the cases came back to 4/4 with a trajectory score of 1.0 on every case, because the
model's decision is the one it had before the wiring; and the wall time did not get worse
(310.5 s against 311.2 s, inside the 70.6-84.6 s per-case spread).

Did not hold: citations did not improve. No draft cited a clause; every draft cites the annex
row and the rule id, and those come from `lookup_rule`, not from the retrieved text. So on
these four cases retrieval in code is neutral on citations and free in time, and it is
recorded as neutral rather than as a gain.

Why it stays anyway: the alternative is measured and costs three cases, and this variant costs
nothing. It is the shape that survives a question the rule table cannot answer - one where the
provision itself is the answer - and the four graph cases are all rule-table questions, so they
cannot show that gain. A clause-level question set is what would test it, and it does not exist
yet. Until it does, the honest line is: neutral here, free, and the only variant that does not
spend a decision.
