# Wapsi: synthetic detection prototype

The prototype flags four types of payment evidence in one generated statement layout. Nothing logs into a bank, moves money, files a complaint or calls a model. Do not use real statement files. The fictional tariff, user flag and failure evidence come from the fixture, not from a verified bank response. See [the rule notes](rules/README.md).

```sh
python3 -m wapsi generate /tmp/wapsi-demo   # destination must not exist
python3 -m wapsi detect /tmp/wapsi-demo/delayed_upi-000.txt --policy /tmp/wapsi-demo/labels.json
python3 -m unittest discover -s tests
```

For the included, single-page synthetic PDF, install `requirements-pdf.txt` in a virtual environment or use the `pdftotext` on your system. Substitute the generated `.pdf` for the `.txt` above. No general PDF statement support.

The parser drops the synthetic holder, account and UPI identifiers and aliases the original reference within each document. This is minimization for a known synthetic layout, not a general redaction guarantee or proof that live input is safe. Non-redacted source fixture files stay in their input directory. Cases have row IDs for evidence; suspected duplicates, tariffs and mandates need review. An estimated delay amount is not a payout promise.
