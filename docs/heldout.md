# The held-out measurement

A second agent wrote twelve statements and a label file from the rule text and the
statement layout, without seeing this code. Six statements carry one planted issue
each; six are clean and built to look wrong. It ran on 19 December 2026.

Both numbers below stay in the record. A tool whose own fixtures say 100% and whose
stranger's fixtures say 0% is telling you something, and the something is worth more
than the 100%.

## Blind: as the tool shipped, files untouched

Predictions were written to a file before `labels.csv` or the fixture `README.md` was
opened, then scored.

| measure | result |
| --- | --- |
| statements read | 0 of 12 |
| planted issues found | 0 of 6 |
| false alerts on the 6 clean statements | 0, trivially: nothing was read |

Every statement was rejected with `Unsupported statement layout`. The held-out files
are a plain CSV in the same fourteen columns, with no banner, no holder and account
lines, no coverage line and no terminator. `parse_text` requires the envelope, so it
refused all twelve at its first check. The blind recall is zero and the cause is the
front door, not the detector.

## Adapted: detector given a reader

After the blind run, a mechanical adapter wrapped the same files in the envelope, mapped
statuses and rails, applied the fixture's own documented conventions, and supplied the
fee schedule from its README. This measures the detector given a correct reader. It is
not a product number, because a real deployment would need exactly that reader.

| measure | result |
| --- | --- |
| planted issues found | 5 of 6 |
| false alerts on the 6 clean statements | 0 |
| money exact | 4 of the 5 found |

| statement | planted | owed | tool said |
| --- | --- | --- | --- |
| S01 | missing reversal, R0003 | 290000 | 290000 |
| S02 | late reversal, R0001 | 70000 | nothing |
| S03 | duplicate debit, R0003 | 34900 | 34900 |
| S04 | fee above schedule, R0002 | 5400 | 5400 |
| S05 | unwanted mandate debit, R0006 | 29900 | kind found, amount 0 |
| S06 | late reversal short-paid, R0001 | 30000 | 30000 |

## What the misses and the gaps were

- **Layout.** The parser required an envelope no real bank export carries.
- **Transfer or merchant.** The format has no column that says which one a row is. The
  fixture author's convention is the only structural one they had to invent: an empty or
  personal merchant field is a transfer, a brand or MCC code is a merchant payment. The
  tool had no equivalent and leaned on an evidence phrase instead.
- **Evidence as a precondition.** The rule table required an evidence phrase before a
  deadline applied. The circular asks for no such thing, and S02 failed because of it: a
  failed merchant payment with a blank evidence field was skipped entirely.
- **Mandate flag date.** The fixture carries it inside the `evidence` text. The tool
  expects it as a separate input and could not read it.
- **Autopay amount.** The tool reported an unwanted mandate debit as evidence and
  computed no amount, while the bank owes the full debit.

## Conventions the fixture author had to invent

Written down by the author, because the format does not settle them:

1. The as-of date is the statement's last row date, not wall-clock today.
2. Transfer versus merchant payment is inferred from the merchant field: empty or a
   personal name means a transfer, a brand or MCC code means a merchant payment.
3. Days of delay run from the deadline to the day the principal comes back, so a
   reversal that never comes accrues to the as-of date.
4. The mandate flag date lives inside the `evidence` text of that mandate's rows.

Each of these is a question the product has to answer explicitly. Where the tool and the
fixture disagree, the disagreement is recorded above rather than smoothed away.

## Third run: after the fixes, no adapter

Not blind: these fixes were written knowing what the first two runs found, so this number
is a regression check, not a fresh measurement. Same twelve files, read directly, no
adapter code. One input was supplied, because a deployment needs it and the files do not
carry it: the bank's published fee schedule from the fixture README. The mandate flag dates
are read out of the statement itself.

| measure | result |
| --- | --- |
| statements read | 12 of 12 |
| planted issues found | 6 of 6 |
| false alerts on the 6 clean statements | 0 |
| money exact | 6 of 6 |

| statement | planted | owed | tool said |
| --- | --- | --- | --- |
| S01 | missing reversal, R0003 | 290000 | 290000 |
| S02 | late reversal, R0001 | 70000 | 70000 |
| S03 | duplicate debit, R0003 | 34900 | 34900 |
| S04 | fee above schedule, R0002 | 5400 | 5400 |
| S05 | unwanted mandate debit, R0006 | 29900 | 29900 |
| S06 | late reversal short-paid, R0001 | 30000 | 30000 |

What changed: the parser reads a plain CSV in the same columns with no envelope; the rail
is decided from the data (a mandate code means an autopay, an empty or personal merchant
field a transfer, a brand or MCC code a merchant payment, and a genuinely ambiguous failure
is refused); an evidence phrase is corroboration rather than a precondition; an unwanted
mandate debit reports what the debit took; domestic flags are read as true or false as well
as yes or no; and a mandate flag date printed in a remark is read from the statement.

What this does not show: the twelve files were still chosen by someone else, the fixes were
written with the answers in hand, and twelve statements is a small sample. The blind number
at the top of this file is the one that describes the tool as it shipped.

## Not in the repo

The twelve statements and their labels are not committed. This file records what they
measured; it does not reproduce them, so the next measurement can be a fresh one.
