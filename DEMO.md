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
Wapsi demo, all numbers from freshly generated fixtures
  statements generated: 31
  planted issues found: 25 of 25
  alerts on clean statements: 0 across 6
  identifiers absent from output: 136 of 136
  payments inside their deadline, no reversal yet: 30
  money found: 1216.77
  money recovered: 216.00
  compensation unpaid: 10200.00
  open cases: 25
  one case, end to end:
    case-28589c7b7b-R0002 delayed_upi, deadline 2026-11-02, found 78.00, compensation unpaid 1100.00
      2026-11-01 Debit recorded (R0002)
      2026-11-02 RBI reversal deadline in fixture (R0002)
      2026-11-03 Linked reversal posted (R0003)
      2026-11-13 Evidence flagged by detector (R0002)
  the agent on that case:
    waiting until 2026-12-01; files on 2026-12-02
    letter (escalation), guard passed:
      DRAFT, not sent. Requires the user's approval before it goes anywhere.
      Case case-28589c7b7b-R0002, row R0002, 78.00 rupees.
      Rule relied on: RBI-TAT-UPI-4A, annex 4(a).
      Reversal deadline: 2026-11-02. Days late: 30.
    the case figures above are at the 2026-11-13 cutoff; the letter is dated 2026-12-02, so its days late and compensation are larger
```

What to say while it runs: four detectors in plain code, no model in the path; every amount in paise; every identifier aliased before anything is written out. Then point at the last block: the agent's own next step on the case it just walked - waiting until 1 Dec 2026, filing on 2 Dec, with the letter it would file and the guard's verdict on it. The demo prints 1,100.00 of compensation for the case and 3,000.00 in the letter because the case is measured at the 13 Nov cutoff and the letter is dated 2 Dec; the output says so, because otherwise it reads as a mistake.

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
