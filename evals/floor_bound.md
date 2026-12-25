# The coverage floor is a bound, not just a result

Measured 25 Dec 2026, after the floor sweep landed. Written down because the next person will
otherwise re-litigate the floor without these numbers.

## What the floor is

`cite()` refuses a passage that covers less than 0.30 of the question's own terms (content
words, not stopwords). The share is computed on the passage that was ranked and followed,
before its neighbours are added for display.

## Why it is a bound

For each question, the highest coverage any passage in the corpus reaches, maximised over every
passage rather than taken from the top-ranked one:

| Question | Highest coverage any passage reaches |
| --- | ---: |
| transfer-reversal-timeline | 0.67 |
| merchant-confirmation-timeline | 0.84 |
| ombudsman-no-reply | 0.55 |
| compensation-payable | 0.66 |
| award-acceptance-window | 0.75 |
| imps-reversal | 0.54 |
| p-transfer-money-back | 0.19 |
| p-shop-no-confirmation | 0.14 |
| p-bank-silent-month | 0.13 |
| p-how-much-per-day | 0.35 |
| p-accept-award | 0.18 |
| p-imps-never-credited | 0.27 |

Five of the six paraphrase questions cannot clear 0.30 whatever the ranking does, because no
passage in the corpus covers 0.30 of the words they use. That is what makes it a bound and not a
result: a retriever that ranked those passages first would still be refused, so no retriever,
chunking scheme or fusion can make them answerable. The one that clears it, p-how-much-per-day
at 0.35, is answered and the answer is wrong - it cites annex row 5, the Aadhaar Enabled Payment System row, for a
question about a failed payment's daily compensation. The one chunking does get right,
p-accept-award, sits at 0.18 and is refused before its rank is read.

## What this does and does not say

It does not say the floor is too high. Lowering it to 0.10 answers all six paraphrases and three
of the six answers are wrong (`evals/floor_sweep.json`), which is the trade the floor exists to
refuse.

It does say that better ranking alone cannot fix the paraphrase column on this corpus. The
missing thing is a passage whose words cover the question, which is a vocabulary problem, and
that is why embeddings, the LLM rewrite and its append form, character n-grams, corpus expansion, sub-clause chunking and the three fusion pairings were measured and none was wired.

## Reproduce

```
python3 -m pytest tests/test_floor_sweep.py     # the sweep rows and the committed file
python3 -c "
from wapsi import retrieval
from wapsi.agent.eval_set import CITATION_PARAPHRASE_CASES
idx = retrieval.Index()
for case in CITATION_PARAPHRASE_CASES:
    print(case['id'], round(max(retrieval.coverage_of(case['question'], p) for p in idx.passages), 2))
"
```
