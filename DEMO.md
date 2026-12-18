# A three-minute demo

Everything here runs on a fresh clone, offline, with no keys, no accounts and no data. Python 3.11 or newer. The only optional dependency is `pypdf`, needed for the PDF fixture and nothing else.

```sh
git clone https://github.com/9aditya9/wapsi && cd wapsi
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-pdf.txt      # optional, only for the PDF fixture
```

## 0:00 · What it is, in one sentence

> Wapsi finds money a bank owes you under the RBI's failed-payment rules, and runs the complaint without ever sending anything you have not approved.

Say what it is not, before anyone asks: synthetic data only, no bank access, no money moves, nothing is filed.

## 0:20 · The whole spine, one command

```sh
python3 -m wapsi demo
```

Expected output, all of it from freshly generated fixtures:

```
statements generated: 30
planted issues found: 24 of 24
alerts on clean statements: 0 across 6
identifiers absent from output: 132 of 132
payments inside their deadline, no reversal yet: 30
money found: 1138.77
money recovered: 216.00
compensation unpaid: 4600.00
open cases: 24
```

What to say while it runs: four detectors in plain code, no model in the path; every amount in paise; every identifier aliased before anything is written out.

## 0:50 · The part that makes it credible

Open `docs/heldout.md`. Say the short version:

> Our own fixtures scored 100%, which proves the wiring and nothing else. So a second agent wrote twelve statements from the rule text, without seeing the code. Blind, we found 0 of 6: every statement was refused, because the parser demanded an envelope no bank export carries. That is the number that describes what shipped. With a reader written afterwards we found 5 of 6, and after the fixes, 6 of 6 with money exact. That last number is not blind, and the file says so.

This is the strongest three minutes you have. Do not skip to the good number.

## 1:40 · The case, and the approval gate

```sh
python3 -m unittest tests.test_cases -v
```

Point at three things in `wapsi/cases.py`:

- `send` exists only as a transition out of `approved`, and `approve` accepts only the user.
- a bank writing "we have settled this" moves the case to `settlement_claimed`, not resolved; only a credit found in the statement resolves it.
- every transition appends a hash-chained entry, and `verify()` notices an edited one.

Then the line worth saying out loud: a hostile bank email cannot close a case, and there is no send path in the module at all.

## 2:20 · The database

```sh
sh db/smoke.sh        # needs docker
```

Read the markers out loud: `A_SEES=1`, `A_READS_B_BY_ID=0`, `A_DECRYPTS_B=nothing`, `NO_SESSION=0`, `PLAINTEXT_IN_COLUMN=0`, and `SUPERUSER_SEES=2`.

> That last line is the point. My first version of this test passed while proving nothing, because it connected as a superuser, which bypasses row level security. The control is now a test: drop `SET ROLE` and the suite goes red.

## 2:50 · The dashboard

```sh
docker compose up --build --wait     # http://127.0.0.1:3000
```

Money found, money recovered, compensation unpaid, open cases, then one case with its timeline. Say that the next-review date is a demo follow-up, not an Ombudsman deadline.

## If someone asks what is missing

Sending and filing, a real bank or Account Aggregator integration, key management and rotation for the encryption key, TLS in transit, and the application path that writes statements into the database. The pipeline writes JSON files today; the database has policies and a smoke test, not a caller.

## If someone asks about the diagrams

They are not in the demo. The main one is drawn three ways and the direction is not chosen yet.
