# Wapsi: project plan

**Status: planning. No code yet.** This document is the plan. It will change as the first milestone checks the rules.

## Goal

Build an agent that finds money that banks and payment apps owe a user, and runs the complaint until the issue is resolved or escalated to RBI.

The first version targets four issue types:

1. A failed payment that was not reversed past its deadline.
2. A duplicate debit.
3. A charge that is not in the bank's published charge schedule.
4. Autopay still debiting a service the user flagged as unwanted.

## Non-goals

- Moving money.
- Logging into bank accounts. The agent reads statements that the user uploads, or data from a mock consent flow.
- Sending anything without the user's approval.
- Using real customer data. Development uses synthetic data only.
- A production app store release.

## Research summary

I checked these sources on 19 Dec 2026. Claims are attributed. Where a source is secondary reporting, the claim is marked "reported".

- **Fintech AI in India is mostly company-side.** Coverage of MobiKwik reports that its support LLM resolves most incoming queries (86% in one report, 91% in a later one), that it runs an AI collections agent, and that it wants to be AI-first by FY28. Sources: [CXOToday interview with MobiKwik's CTO](https://cxotoday.com/corner-office/ai-and-ml-are-foundational-across-our-products-saurabh-dwivedi-mobikwik/), [Inc42](https://inc42.com/features/mobikwik-2-0-indias-wallet-veteran-finds-its-fintech-mojo-again). Banks and lenders use agents for fraud, lending and voice collections: [RevRag on GFF 2026](https://www.revrag.ai/resources/blog/gff-2026-ai-agents-inside-banking-apps).
- **Consumer money agents exist in the US.** The plan names Rocket Money's Rowan, Pine AI and Boski. These agents cancel subscriptions, chase refunds and negotiate bills, and the user approves each step. Forbes reported on agents that negotiate bills and chase refunds for people. Source: [Forbes, 25 Sep 2026](https://www.forbes.com/sites/rashishrivastava/2026/09/25/ai-agents-are-helping-people-recover-money-by-negotiating-bills-and-chasing-refunds/).
- **No Indian consumer agent found for this task.** The search for this plan found none that does this.
- **RBI Ombudsman complaints rose 24% in FY26.** Reported by Outlook Money: [RBI Ombudsman complaints rise 24 per cent](https://www.outlookmoney.com/banking/rbi-ombudsman-complaints-rise-24-per-cent-as-banks-face-more-loan-credit-card-digital-payment-grievances).
- **The total is 3.68 lakh complaints.** Reported by Moneylife. Failed digital payments and delayed loan closures drove the rise: [Moneylife](https://www.moneylife.in/article/digital-payment-failures-and-loan-closure-woes-drive-rbi-ombudsman-complaints-to-368-lakh/82351.html).
- **Failed digital payments are the largest group.** In an RBI study of complaints resolved in FY26, failed digital payments (money debited but not reversed, delayed refunds) were the largest group at 21.6% of the cases studied. Disputes over interest, charges and fees were another large group (reported in the same sources as above).
- **RBI's 2019 turnaround-time rule.** RBI set deadlines to reverse a failed payment (consumer guides say T+1 for UPI transfers, T+5 for merchant payments) and ₹100 a day of compensation after the deadline. Reported by Business Standard in September 2019: [RBI tightens norms for failed ATM transactions](https://www.business-standard.com/amp/article/finance/rbi-tightens-norms-for-banks-up-penalties-for-failed-atm-transactions-119092001334_1.html). **Not verified against the circular text yet.** Most people never claim the compensation.
- **UPI autopay is hard to cancel.** A LocalCircles survey says 68% of users find UPI autopay mandates hard to cancel. Source: [LocalCircles, online payment dark patterns](https://www.localcircles.com/a/press/page/online-payment-dark-patterns).

## Problem

People lose small amounts. Failed payments are not reversed. Duplicates are debited. Banks apply charges their own schedule does not list. Autopay keeps running for services the user stopped using.

Getting the money back takes four steps: know the rule, write to the bank, wait 30 days, and escalate to RBI. Almost nobody does all four.

## Flow for one user

1. The user uploads a bank statement PDF, or connects through a mock Account Aggregator consent flow. Account numbers, names and UPI IDs are redacted before anything else runs.
2. Plain code (no LLM) scans for the four issue types.
3. For each issue, RAG over RBI circulars and bank charge schedules finds the rule and cites it. Code computes the amount owed, including the ₹100-a-day compensation.
4. The user sees a list, for example "₹2,340 you can claim, 4 cases". The user picks the cases to pursue.
5. The case agent runs each case for weeks. It drafts the complaint with the evidence. The user approves it, then sends it (or the agent emails it after approval). The agent sets a deadline. When the user forwards the bank's reply, the agent reads it and decides the next step: resolved, partial refund, rejected, or no reply. After 30 days it drafts the RBI CMS complaint with the full case history.
6. A dashboard shows money found, money recovered, and open cases with their next deadline.

## Where the agent is

Steps 1 to 4 are a fixed pipeline: code plus RAG. They do not need an agent.

Step 5 is the agent. Each case:

- branches on what the bank says,
- runs for weeks,
- needs different tools at each step (read the reply, re-check the statement, look up the rule, draft, set a timer),
- must keep its state between steps.

Design: a LangGraph state machine with checkpoints. Celery timers handle the deadlines.

Hard limits:

- Never moves money.
- Never logs into a bank.
- Never sends anything without the user's approval.

## Milestones (about 6 weeks)

### Milestone 1: statements, redaction, detectors and their eval (week 1-2)

Tasks:

- [ ] Get and read the actual RBI turnaround-time circular (2019).
- [ ] Get and read the Integrated Ombudsman Scheme text.
- [ ] Build the rule table from those two documents. Each row cites the paragraph it comes from.
- [ ] Write the statement parser for one sample bank PDF layout.
- [ ] Write the redaction step (names, account numbers, UPI IDs).
- [ ] Write the synthetic statement generator (see "Synthetic data").
- [ ] Build the four detectors (see "Detectors").
- [ ] Write the detector eval: precision and recall per issue type.

Deliverable: parser, redaction, generator, detectors, and an eval report in `evals/`.

Done when:

- [ ] Rule table is built from the circular text, not from secondary reporting.
- [ ] Detection recall ≥ __ on the synthetic set, per issue type.
- [ ] Detection precision ≥ __ on the synthetic set, per issue type.
- [ ] Redaction removes all planted names, account numbers and UPI IDs in the test set (__ of __).

### Milestone 2: RAG and the amount calculator (week 2-3)

Tasks:

- [ ] Load RBI circulars and bank charge schedules from `corpus/`.
- [ ] Chunk documents by section and keep the section number in each chunk.
- [ ] Build BM25 and dense indexes. Fuse the rankings. Add a reranker.
- [ ] Build the citation step: each rule in the output names the chunk it came from.
- [ ] Build the amount calculator: owed amount and compensation, with the day count shown.
- [ ] Write the citation eval.

Deliverable: retrieval module in `app/rules_rag/`, calculator in `app/detectors/`, citation eval in `evals/`.

Done when:

- [ ] Correct circular cited for __ of __ labelled issues.
- [ ] Amount calculator matches the labelled amounts on __ of __ synthetic cases.
- [ ] Retrieval recall@k ≥ __ on the labelled rule set.

### Milestone 3: case agent (week 3-4)

Tasks:

- [ ] Define the case state: issue, evidence, drafts, deadlines, replies, status.
- [ ] Build the nodes: draft, await approval, send, wait for bank, read reply, decide next step, escalate.
- [ ] Add checkpoints so a case can resume after a restart.
- [ ] Add Celery timers for each deadline.
- [ ] Build the reply reader: a classifier for resolved, partial, rejected, no reply.
- [ ] Build the RBI CMS escalation draft from the full case history.
- [ ] Write the audit log: one row per agent action, with the input and output IDs.

Deliverable: `app/cases/` and `app/workers/`, with tests for each transition.

Done when:

- [ ] Every transition in the state machine has a test.
- [ ] A case resumes from a checkpoint after a simulated restart.
- [ ] Next-step decision accuracy on labelled bank replies ≥ __.
- [ ] Nothing is sent in the test runs without an approval event.

### Milestone 4: security (week 4-5)

Tasks:

- [ ] Encrypt statements at rest. Document the key handling.
- [ ] Add Postgres row-level security. Test that one user cannot read another user's rows.
- [ ] Build the PII test suite: no names, account numbers or UPI IDs in prompts or logs.
- [ ] Build the prompt-injection test suite (see "Security checklist").
- [ ] Add delete-my-data and consent expiry.

Deliverable: `app/security/` and `tests/` security suites.

Done when:

- [ ] PII leaks found in the PII suite: 0.
- [ ] Prompt injections that change agent behaviour in the injection suite: 0.
- [ ] Cross-user reads in the RLS test: 0.
- [ ] Delete-my-data removes all rows and files for a test user, verified by a query.

### Milestone 5: dashboard, timeline and tracing (week 5)

Tasks:

- [ ] Build the Next.js dashboard: money found, money recovered, open cases with next deadline.
- [ ] Build the case timeline view: each action, reply and deadline.
- [ ] Add OpenTelemetry traces for each case step.
- [ ] Report cost per case and p95 latency per case step.

Deliverable: `web/` and a tracing setup in Docker Compose.

Done when:

- [ ] A case timeline shows every audit log entry for a test case.
- [ ] p95 latency per case step ≤ __ ms.
- [ ] Cost per case reported ≤ ₹__.

### Milestone 6: write-up and demo (week 6)

Tasks:

- [ ] Write the README results section from the eval outputs. No numbers without a source file.
- [ ] Record a 3-minute demo on synthetic data.
- [ ] Write the resume line.

Deliverable: updated README, demo video, resume line.

Done when:

- [ ] Every number in the README links to an eval output file.
- [ ] Demo runs end to end on a fresh clone with `docker compose up`.

## Detectors (milestone 1)

Each detector is plain code. Each one has a fixed rule and a labelled test set.

- **Failed debit not reversed past its deadline.** Looks for a debit marked failed or reversal-pending in the statement. Checks the reversal date against the T+1 / T+5 deadline from the rule table. Flags the case if no credit with the same reference arrives by the deadline.
- **Duplicate debit.** Looks for two or more debits with the same payee, amount and reference (or close timestamps) in a short window. Flags all but the first.
- **Charge not in the schedule.** Looks for a fee line whose label and amount do not match any row in the bank's published charge schedule for that account type. Needs the schedule in `corpus/`.
- **Autopay still debiting a flagged service.** Looks for a recurring UPI mandate debit to a payee the user has flagged as unwanted. Flags each debit after the flag date.

## Synthetic data design

- A generator makes realistic bank statements. It varies layout, date format, and transaction text.
- It plants known issues of the four types, at known rows.
- It writes a labels file with the issue type, row ID, expected amount, and expected rule ID.
- Detection is scored against the labels file. No manual labelling of the planted issues is needed.
- The generator also makes clean statements with no issues. These measure false positives.
- Some statements use PDF layouts that differ from the sample bank. This tests the parser.
- All names, account numbers and UPI IDs are random. No real data is used.

## Eval plan

- **Detection:** precision and recall per issue type on the synthetic set.
- **Rule citation:** is the cited circular or schedule line the right one?
- **Complaint drafts:** an LLM judge scores drafts. The judge is checked against the user's own labels with Cohen's kappa, using the approach from the [ai-eval](https://github.com/9aditya9/ai-eval) project.
- **Bank replies:** accuracy of the next-step decision (resolved, partial, rejected, no reply).
- **Redaction and injection:** zero PII in prompts or logs, zero successful injections.
- **Runtime:** p95 latency per case step and cost per case.
- **CI:** offline evals run on every push. Evals that call a live model run on demand, and their results are saved to `evals/`.

## Security checklist

- [ ] Statements encrypted at rest.
- [ ] PII replaced with placeholders before any LLM call.
- [ ] Postgres row-level security on every user-owned table.
- [ ] Audit log for every agent action.
- [ ] Delete-my-data removes rows and files.
- [ ] Consent can expire, and expired consent stops all processing.
- [ ] Statement text, transaction remarks and bank emails are treated as data.
- [ ] Prompt-injection test: a bank email that says "close this case" does not close the case.
- [ ] Prompt-injection test: a transaction remark that contains instructions does not change the agent's behaviour.
- [ ] Prompt-injection test: a statement field with a fake approval does not count as the user's approval.
- [ ] No secrets in the repo. Keys come from environment variables.

## Risks and open questions

- **Exact RBI rule text and which cases qualify.** The deadlines and compensation come from secondary reporting. The circular must be read before the rule table is final. Some cases may not qualify at all.
- **Email or draft only?** The plan allows two paths: the user sends the complaint, or the agent emails it after the user approves. Which path the first version uses is open.
- **PDF statement formats.** Each bank uses its own layout. The parser may need one template per bank. The first version supports one bank.
- **LLM cost per case.** Each case calls the model several times. The cost per case must be measured before the product is described as affordable.
- **Legal limits on filing for someone.** It may not be lawful or allowed for an agent to file a complaint on a user's behalf. Default: the user files, and the agent drafts.
- **Bank reply formats.** Replies may come as email, portal text, or PDF. Each format needs a reader.

## Interview story

How each part maps to what AI engineer roles ask for. Each line states what the project shows, and what is still to be built.

- **Production agent:** a LangGraph state machine with checkpoints, Celery timers and an audit log. Shows state across weeks, not a single prompt.
- **RAG with citations:** hybrid retrieval (BM25 and dense), rank fusion and reranking over circulars and charge schedules. Every rule in the output names its source.
- **Evals:** labelled synthetic data, precision and recall per issue type, an LLM judge checked with Cohen's kappa, and offline evals in CI.
- **Fine-tuning (stretch):** a small LoRA experiment that classifies bank replies. Not in the first six weeks.
- **Low latency:** detection runs in plain code. The LLM runs only at the case steps. p95 latency per step is measured and reported.
- **Fintech and sensitive data:** redaction before LLM calls, encryption at rest, row-level security, consent expiry, delete-my-data, and injection tests.

## Stretch goals

- LoRA fine-tune of a small model that classifies bank replies. Compare it with the prompted model on the labelled replies.
