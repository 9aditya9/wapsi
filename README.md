# Wapsi

<a href="docs/demo.mp4"><img src="docs/demo-poster.png" alt="Wapsi running: the demo command printing its numbers, then the evidence dashboard" width="720"></a>

*47 seconds, no sound. The demo command's own output, then the dashboard it writes: money found, the review queue, and one case's timeline.*

An agent that finds money that banks and payment apps owe you (failed payments not reversed, duplicate debits, wrong charges, unwanted autopay) and runs the complaint until it is resolved or escalated to RBI.

> **Status: the spine runs on synthetic data.** Rule table, parser, four detectors, eval, retrieval,
> dashboard, case state machine and the database policies are built and tested. Sending a complaint,
> a bank integration and key management are not. Every number here comes from generated statements.
> See [docs/heldout.md](docs/heldout.md) for the test set a stranger wrote, and [PROTOTYPE.md](PROTOTYPE.md)
> for the design decisions.

## What the tests say

| Measurement | Result |
| --- | --- |
| Our own fixtures | 24 of 24 planted issues, 0 extra alerts on clean statements, 132 of 132 identifiers absent from output |
| Hand-built look-alikes | 15 statements built to resemble issues, 0 false alerts |
| Realistic positives | 9 of 9, and the set is now saturated, so it can no longer discriminate |
| Held-out set, blind, as shipped | 0 of 6 issues found: every statement refused, because the parser demanded an envelope |
| Held-out set, after the fixes, no adapter | 6 of 6, money exact, 0 false alerts on 6 clean, and no longer blind |

The blind zero is the number that describes the tool as it shipped. The six is a regression check
written with the answers in hand. Both are recorded in [docs/heldout.md](docs/heldout.md).

"Wapsi" is a placeholder name.

## The problem

Small amounts go missing and people rarely notice. Wapsi looks for four cases:

- A payment fails and the money is not reversed on time.
- The same payment is debited twice.
- A bank applies a charge that is not in its published schedule.
- Autopay (UPI mandate) keeps debiting for a service the user stopped using.

Getting the money back means knowing the rule, writing to the bank, waiting 30 days, and escalating to RBI if the bank does not fix it. Almost nobody does all of that.

Public reporting gives some scale (sources are listed in PLAN.md):

- RBI Ombudsman complaints rose 24% in FY26, to 3.68 lakh (reported).
- In an RBI study of resolved complaints, failed digital payments were the largest group: money debited but not reversed, and delayed refunds (reported). Disputes over charges and fees were another large group (reported).
- A LocalCircles survey says 68% of users find UPI autopay mandates hard to cancel.
- RBI's 2019 turnaround-time circular sets deadlines to reverse a failed payment (T+1 and T+5) and ₹100 a day of compensation after the deadline. Most people never claim it.

These deadlines and the ₹100-a-day figure were checked against the circular itself on 25 December
2026, sentence by sentence, with the Ombudsman Scheme's 30-day and 90-day windows: the record is
[rules/verification.md](rules/verification.md), and `tests/test_rules_sources.py` fails if the rule
table drifts from the text it came from. Before that check the figures came from reporting about
the circular, which is why they are written down here with their locators.

## How it works for a user

1. You upload a bank statement PDF, or connect through a mock Account Aggregator consent flow. Account numbers, names and UPI IDs are redacted before anything else runs.
2. Plain code (no LLM) scans for issues: failed debits past their deadline, duplicates, charges not in the bank's published schedule, and autopay still debiting a service you flagged.
3. For each issue, retrieval over RBI circulars and bank charge schedules finds the rule and cites it. Code computes the amount owed, including the ₹100-a-day compensation.
4. You see a list, for example "₹2,340 you can claim, 4 cases". You pick the cases to pursue.
5. The agent runs each case for weeks. It drafts the complaint with the evidence. You approve it,
   and then you send it (or the agent emails it after your approval). It sets two dates, and they
   are not the same date: the reversal deadline from the circular, and the 30-day Ombudsman window
   that starts when the bank received the complaint (Scheme 2026, clause 10(1)(f)). When you
   forward the bank's reply, it reads the reply and decides the next step: resolved, partial
   refund, rejected, or no answer. Silence escalates only after that window closes; a refusal is
   its own ground and escalates at once.
6. A dashboard shows money found, money recovered, and open cases with their next deadline.

## Where the agent is and is not

Steps 1 to 4 are a fixed pipeline. They use code and RAG. There is no agent in those steps.

Step 5 is the case agent. Each case branches on what the bank says, runs for weeks, and needs different tools at each step: read the reply, re-check the statement, look up the rule, draft, and set a timer. The case must remember its state between steps. The case agent is a LangGraph state machine with checkpoints. Celery timers handle the deadlines.

Hard limits:

- It never moves money.
- It never logs into a bank account.
- It never sends anything without the user's approval.

Case state machine:

```
detected -> drafted -> awaiting approval -> sent -> waiting for bank
                                                          |   reversal deadline from the circular,
                                                          |   30-day Ombudsman window from the send
                         +--------------------------------+------------------+
                         |                                |                  |
                   reply: resolved             reply: partial/rejected   no reply by window
                         |                                |                  |
                         |                                +--------+---------+
                         |                                         v
                         |                      escalation draft for RBI CMS
                         |                                         |
                         |                     awaiting approval -> sent -> waiting for RBI
                         v                                         |
                       closed <------------------------------------+
```

## Sensitive data

Bank statements are the most sensitive input in this project. The plan sets these rules:

- Statements are encrypted at rest.
- PII is replaced with placeholders before any LLM call. This covers names, account numbers and UPI IDs.
- Each user sees only their own data. Postgres row-level security enforces this.
- Every agent action is written to an audit log.
- The user can delete all their data.
- Consent can expire.
- Text inside statements and bank emails is treated as data, never as instructions. There are injection tests for this, for example a bank email that says "close this case", and a transaction remark that contains instructions.
- Development uses synthetic data only. No real customer data is used.

## How it is measured

Every number in this table was produced by running the eval in this repo on 25 December 2026,
not carried over from an earlier run. The four rows that say "not measured" need a model, and
this tree makes no model call: the agent layer is on PR 21, not merged here. Where a target is
given it is the bar the measurement has to clear, set before the run.

| Measure | Target | Result (run 25 Dec 2026) |
|---|---|---|
| Issue detection, synthetic set: 30 statements, 24 planted issues | recall 1.0, no alert on a clean statement | 24 of 24 found and precision 1.0 in all four kinds; 0 alerts across 6 clean statements |
| Look-alikes written to resemble issues, 15 statements | 0 false alerts | 0 false alerts, 0 misses |
| Positives written the way a statement looks, 9 plus 1 control | 9 of 9, control clean | 9 of 9, control clean |
| Held-out set written by a stranger (docs/heldout.md) | reported, not a target | 0 of 6 blind as shipped; 6 of 6 after the fixes, not blind |
| Rule citation: does the top passage answer the question? 8 questions over the two documents | top-1 at least 0.75 | 7 of 8 top-1 (0.875), 8 of 8 in the top three |
| Complaint draft quality, LLM judge against hand labels (Cohen's kappa) | at least 0.6 | not measured: no model call in this tree |
| Next-step decision on a bank reply, accuracy over 21 labelled replies | at least 0.9 | not measured here: the reply reader is on PR 21; its stub scores 19 of 21 and its model row is not measured |
| PII in prompts or logs | 0 | 0: 132 of 132 planted identifiers absent from the parse output, 9 security tests |
| Successful prompt injections in the test suite | 0 | 0 of 9 security tests, including instruction text in the reference, merchant and evidence fields and a hostile retrieval question |
| p95 latency per statement, parse plus detect plus cite | under 250 ms | 0.91 ms p95 across 30 statements, and 5.8 ms for a one-page PDF parse; the statements are 20 rows, so this measures the code and not a real bank statement |
| LLM cost per case | no target until a model is wired | 0: no model call in this tree |

Reproduce any row with the command that owns it: `python3 -m wapsi.evaluate` (detection, the
dashboard export and the redaction count), `python3 -m wapsi.citation_eval` (citation),
`python3 -m wapsi.adversarial_eval` (look-alikes), `python3 -m wapsi.realistic_eval` (realistic
positives), `python3 -m pytest tests/test_security.py` (injections and PII), and
`python3 -m pytest tests/test_committed_numbers.py` (that the committed files still hold these
numbers). The citation file was stale before this run: it recorded 5 of 8 top-1 from an older
corpus, while the code and the corpus as committed answer 7 of 8.

The judge reuses the approach in [ai-eval](https://github.com/9aditya9/ai-eval). `.github/workflows/tests.yml` runs the suite on every push and pull request, on Python 3.10 and 3.12: the four offline evals are part of that suite, because `tests/test_committed_numbers.py` re-runs each one and compares it to the file in `evals/`, so a stale number fails CI rather than reaching this page. The nine Postgres tests skip in CI, which has no database, and `sh db/smoke.sh` is the job that covers them.

## Planned tech stack

| Area | Choice |
|---|---|
| Language | Python 3.12 |
| API | FastAPI |
| Database | PostgreSQL 16 with pgvector |
| Background jobs and timers | Celery with Redis |
| Agent | LangGraph (state machine with checkpoints) |
| LLM | OpenAI or Anthropic APIs, provider-swappable |
| Retrieval | Hybrid: BM25 and dense vectors, rank fusion, then rerank |
| Frontend | Next.js |
| Observability | OpenTelemetry |
| Local setup | Docker Compose |
| Tests | pytest |
| CI | GitHub Actions |

## Planned repo layout

```
wapsi/
├── app/
│   ├── api/          FastAPI routes
│   ├── ingest/       statement parsing and redaction
│   ├── detectors/    plain-code issue checks
│   ├── rules_rag/    retrieval over circulars and charge schedules
│   ├── cases/        case agent (LangGraph state machine)
│   ├── security/     encryption, access checks, audit log
│   └── workers/      Celery tasks and deadline timers
├── corpus/           public documents only: RBI circulars, bank charge schedules
├── data/synthetic/   generated statements with planted issues and labels
├── evals/            offline eval scripts and results
├── web/              Next.js dashboard
├── tests/            unit, security and prompt-injection tests
└── docs/
```

Nothing in this tree exists yet.

## Builds on

- [savings-plan](https://github.com/9aditya9/savings-plan), my BlackRock Hackathon project. It uses FastAPI, Celery, CSV parsing and OpenTelemetry. Wapsi reuses those parts.
- [ai-eval](https://github.com/9aditya9/ai-eval), an LLM judge with Cohen's kappa. Wapsi uses it for the complaint-draft evals.

## Disclaimer

- Synthetic data only during development.
- Not legal or financial advice.
- Not affiliated with RBI, NPCI or any bank.
- The user sends or approves every message. The agent does not file or send anything on its own.
