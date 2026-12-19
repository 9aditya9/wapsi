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
