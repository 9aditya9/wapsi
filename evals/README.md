# Offline fixture evaluation

Run `python3 -m wapsi.evaluate --out evals` to regenerate the two JSON artifacts. Gold labels are planted by the generator. The detector is run without reading labels; predicted and labelled pairs are matched by issue kind and synthetic row ID. Precision is correct flags divided by all flags; recall is planted issues found divided by all planted issues. Missing denominator means `null`, not a perfect score.

The six clean statements include timing and policy boundary controls. The redaction count sums known fixture strings per document; it tests the fixed parser output, not OCR of arbitrary bank layouts or security of the source PDF. Each document uses the same synthetic holder/account/UPI markers plus independent reference values. The metrics are for this small deterministic suite, not estimates of accuracy on real statements.

`dashboard.json` is an export from the same run. Found means supported synthetic outstanding principal/excess plus any linked principal reversal already observed on that lead. Recovered counts only posted reversals linked to the original delayed-UPI debit, capped at that debit. It excludes illustrative compensation and does not imply any action was taken. If a late reversal repaid principal, its case is closed on the dashboard with respect to principal only. Next review is a synthetic queue target, not a complaint filing deadline. No complaint workflow is implemented.

`reply_reader_eval.json` is the reply reader's per-step score: what the reply is, what the
case does next, and whether the draft states only figures code computed. Each step is
scored on its own, because an end-to-end pass rate cannot say which step failed. Amounts
in it are read out of the reply by code, never by a reader. The stub column is measured;
the model column says "not measured" with the reason when no endpoint is configured. No
judge is used: every check is code-checkable, so no judge score appears.
