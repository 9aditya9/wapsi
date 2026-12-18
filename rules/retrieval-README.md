# Citing the rule, not remembering it

`wapsi/retrieval.py` is a small offline BM25 index over the two local RBI texts in `rules/corpus/`. It returns the passage that best matches a question, with the source document, a paragraph or clause locator and the canonical URL. There is no model, no network call and no generated wording, so the same question always returns the same citation.

This is retrieval, not legal advice. A locator is where the sentence lives, not proof that the sentence answers a particular person's case. The corpus is a snapshot of two documents; a newer circular or an amendment will not appear until the files are replaced.

Run `python3 -m wapsi.citation_eval` to write `evals/citations.json`. It checks whether the top-ranked passage contains the expected answer string for eight hand-written questions, and whether the top three do. That measures ranking on a tiny question set, not recall over every rule in the circulars.
