# Wapsi

<a href="docs/demo.mp4"><img src="docs/demo-poster.png" alt="Wapsi running: the demo command printing its numbers, then the evidence dashboard" width="720"></a>

*47 seconds, no sound. The demo command's own output, then the dashboard it writes: money found, the review queue, and one case's timeline.*

An agent that finds money that banks and payment apps owe you (failed payments not reversed, duplicate debits, wrong charges, unwanted autopay) and runs the complaint until it is resolved or escalated to RBI.

> **Status: the spine runs on synthetic data.** Rule table, parser, four detectors, eval, retrieval,
> dashboard, case state machine and the database policies are built and tested. Sending a complaint,
> a bank integration and key management are not. Every number here comes from generated statements.
> See [docs/heldout.md](docs/heldout.md) for the test set a stranger wrote, and [PROTOTYPE.md](PROTOTYPE.md)
> for the design decisions.

## Run it

Three commands, no model, no keys, no network. This is the whole spine: it generates thirty
synthetic statements, runs the four detectors, prints what it found and writes the dashboard
export.

```sh
git clone https://github.com/9aditya9/wapsi && cd wapsi
python3 -m venv .venv && . .venv/bin/activate
python3 -m wapsi demo
```

The agent layer and the PDF reader need third-party packages: `requirements-agent.txt` and
`requirements-pdf.txt`. Everything else is the standard library.

## What it does not do

- **It does not connect to a bank.** Statements are uploaded PDFs or generated fixtures. The
  Account Aggregator flow is a mock.
- **It does not send anything.** A complaint or an escalation is a draft a person approves. There
  is no mail path and no bank API in this tree.
- **It does not carry a model.** The agent layer needs a model from somewhere: an
  OpenAI-compatible endpoint through `OPENAI_API_KEY` and `WAPSI_LLM_BASE_URL`, or OpenCode's own
  local service. Without either, the reply reader falls back to its stub, and the eval says which
  route answered.
- **It is not a hosted service.** One user, one machine, SQLite or a local Postgres. Nothing runs
  for you anywhere.
- **No model in the money path.** Detection is deterministic code. The model reads replies and
  drafts words; it never decides whether money is owed. What it does do is measured below, against
  the stub that does the same job without it.
- **It does not hold keys.** No secret management, no encryption at rest, no multi-tenancy.
- **It is not production software.** Synthetic data only, and no support commitment.

The table below is the reason to trust the rest of this page. Six held-out statements the tool had
never seen: zero issues found, because the parser refused every one of them. The six of six in the
last row is a regression check written with the answers in hand, and the row says so itself. A repo
that only shows its good numbers is not worth reading.

Every number below comes from those fixtures, and where a number is a run on this machine rather
than something reproducible from the repo, the row says so.

## A model that invented a number, and what stopped it

The draft step is the only place a model writes prose that could carry money, so code checks
every figure in a draft against the figures it computed itself. The run below used a scripted
stand-in for the model, not a real one, because no real model is reachable from the machine
this was built on. The point is not the model; the point is what the guard did with it.

The reply was a bank refusing the claim. The model read it, chose the next step, and wrote a
draft:

1. read: `{"kind": "rejected", "quote": "authorised by you"}`
2. decide: `{"action": "escalate", "reason": "the bank refused the claim"}`
3. draft: "We request Rs 99,000.00 as compensation for the failed payment."

The guard refused that draft, and refused the retry, which invented the same figure and added
a citation that does not exist:

- untraceable amounts: 99000.00, when the case computes 1,100.00 of compensation on a 1,800.00 payment
- wrong slot: the compensation sentence states 99,000.00 instead of 1,100.00 or 100.00
- unsupported citations: clause101f, which retrieval never returned

The case then stopped at the approval gate: nothing applied, nothing sent. That is the
arrangement the rest of the design rests on. The model reads and drafts; code owns every
figure; a draft that fails its checks is refused rather than handed to the model to correct.

To watch it happen:

```sh
python3 -m wapsi reply --model --rail upi_transfer --row R0002 --amount 1800 \
  --transaction-date 2026-11-02 --as-of 2026-11-14 \
  --reply "The transaction was authorised by you, so no compensation is payable."
```

With a real model reachable, the words will differ. What should not differ is the refusal: a
figure the guard cannot trace is refused whatever wrote it. With no model reachable at all, the
command prints why and the stub answers instead, which is the other half of the same design.

## What the tests say

| Measurement | Result |
| --- | --- |
| Our own fixtures | 25 of 25 planted issues, 0 extra alerts on clean statements, 136 of 136 identifiers absent from output |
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
6. A dashboard shows money found, money recovered, and open cases with their next deadline,
   what the agent does next on each one, and the day that changes.

### What changed on 31 December, with both sets of figures

A demo where every case sits inside its Ombudsman window can only show the agent waiting, and
waiting is the least interesting thing it does. One statement was added - a failed transfer from
45 days before the others, so its 30-day window closed before the cutoff - and the queue now
holds a case the agent is already filing as well as cases it is waiting on.

| Figure | Before | After |
| --- | --- | --- |
| Statements in the synthetic set | 30 | 31 |
| Planted issues | 24 | 25 |
| Money found | Rs 1,138.77 | Rs 1,216.77 |
| Money recovered | Rs 216.00 | Rs 216.00 |
| Compensation unpaid | Rs 4,600.00 | Rs 10,200.00 |
| Open cases | 24 | 25 |
| Cases the agent is filing now | 0 | 1 |
| Identifiers planted / absent from output | 132 / 132 | 136 / 136 |

Compensation rises because the new case is 56 days past its reversal deadline rather than 11:
the same Rs 100 a day, over more days. Nothing else moved - precision stays 1.0 in all four kinds
with 0 false alerts, recall stays 1.0, and the six clean statements still raise nothing.

A shifted copy of an existing statement would not have worked, and that is measured rather than
assumed: moving one delayed-UPI statement 45 days earlier turned its boundary controls into
alerts, taking precision from 1.0 to 0.75 with two false positives. A statement of its own
carries no controls to miscalibrate.

## Where the agent is and is not

Steps 1 to 4 are a fixed pipeline: code and retrieval, no model. Detection, every amount and
every deadline stay deterministic, which is what makes the numbers defensible.

Step 5 is the case agent, and on this branch it exists: a LangGraph state graph over the case
lifecycle, with tools over the deterministic core, a guardrail that fails a run whose figures or
citations cannot be traced to a tool, and a model chosen by configuration rather than by code. Each
case branches on what the bank says, runs for weeks, and needs different tools at each step: read
the reply, re-check the statement, look up the rule, draft, and set a timer. Celery timers handle the
deadlines. The section below is what that agent is, what broke while building it, and what it costs
in latency.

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

## What state this branch is in

The agent layer is built: a LangGraph graph over the case lifecycle, six LangChain tools over
the deterministic core, retrieval called in code, two guards, an eval set with a trajectory
score, and a real-pace demo. Every number in this README was measured against a local 7B
(Qwen2.5-7B-Instruct Q4 on llama.cpp) that has since been **removed from the machine at the
owner's request**, so those numbers are a record of what was measured, not something you can
reproduce by checking out the branch. Running the graph today needs an OpenAI-compatible
endpoint configured through `WAPSI_LLM_BASE_URL`, `WAPSI_LLM_MODEL` and `WAPSI_LLM_API_KEY`;
none is configured in this repo and none is bundled.

Two things are explicitly unfinished. The retry on a guard refusal exists and was observed
working once, in the demo case: the guard refused the first draft, the model was told what was
wrong, and the second draft passed. That is one case, not a rate - the run that would have
measured it across all four cases was stopped when the model was removed. And the sub-clause
chunking that improved retrieval is a measured finding in `rag_eval.py`, not yet a change in
the agent's retrieval path.

## Checkpoints, and the human gate

The graph can stop for a person and pick up later, using LangGraph's own machinery rather than
a convention:

```python
graph = build_graph(model, require_approval=True)      # InMemorySaver if none is passed
config = case_config("case-123")                       # one thread per case
state = graph.invoke({"question": ..., "as_of": ...}, config)
# ... paused at the gate; the process can die here ...
state = graph.invoke(Command(resume="approve"), config)
```

`require_approval=True` adds an `approval` node that calls `interrupt()`. The checkpointer
saves the run where it stands, so the pause survives the process: `tests/test_agent_checkpoint.py`
runs a case to the gate, closes the SQLite connection, opens a new one in a second graph, and
resumes - and asserts that `research` did not run a second time, which is the difference between
resuming and starting over.

Which saver is which:

- `InMemorySaver` in tests and in the eval, because it is free and the run is in one process.
- `SqliteSaver` in the restart test, because a file survives the process and that is the thing
  being tested.
- A persistent saver is the production choice - SQLite or the Postgres saver - for the same
  reason: an in-memory checkpoint dies with the process, so a paused case would be lost exactly
  when it matters.

The checkpointer is **execution state**, not the audit record. The Postgres case table stays
what it was: the durable record of what was claimed, computed, approved and sent, readable
years later and independent of the framework. The checkpointer answers "where was this run
when it stopped", and it is disposable in a way the audit record is not. Both are kept, and
neither replaces the other.

## Running the agent layer

The agent layer is code that needs a model, and it does not carry one. Point it at any
OpenAI-compatible endpoint:

```
export WAPSI_LLM_BASE_URL=https://your-endpoint/v1
export WAPSI_LLM_MODEL=your-model-name
export WAPSI_LLM_API_KEY=...        # omit for a local endpoint that needs none
```

With none of those set, the graph tests still run, because they use a deterministic fake model;
the eval runs that need a real model will not. No model is configured in this repo, and none is
bundled.

## The agent layer

<a href="docs/demo-agentic.mp4"><img src="docs/demo-agentic-poster.png" alt="One case through the agent graph at real pace, with the per-node latency table beside it" width="720"></a>

*62 seconds, no sound, real pace. One case through the graph: each node's bar fills at the
speed the laptop actually took, with the per-node latency table filling in beside it and the
guard's verdict at the end. It is not a screen recording of a UI pretending to be fast, and it
is not a mockup: `docs/capture_demo.py` runs the case and writes `docs/agentic_demo_trace.json`
with the timings that run produced, and `docs/render_demo.py` draws every frame from that
committed trace. Both scripts run from the repo with relative paths, so anyone can re-run them
and check the bars against the numbers. The video was recorded against a local 7B that has since been removed from the machine,
so re-running it needs an OpenAI-compatible endpoint. The case is `GRAPH_CASES[3]` in
`wapsi/agent/eval_set.py`, and it happens to show the retry: the guard refused the first
draft, the model was told what was wrong, and the second draft passed.*


`wapsi/agent/` puts a model on top of the deterministic core without letting it
do arithmetic. The model reads, decides and drafts; every figure comes from a
tool, and the run fails if the answer states one the tools did not return.

- `tools.py` - LangChain tools over the core: `lookup_rule`, `check_deadline`,
  `compute_compensation`, `get_statement_rows`, `classify_bank_reply`. They
  return rupees for a reader and paise for exactness, so the model has nothing
  to convert and nothing to get wrong.
- `graph.py` - a LangGraph `StateGraph` whose nodes are the case lifecycle:
  ingest, research, assess, draft, guard, close. Research and assess
  must call a tool; a model that answers prose gets one nudge and then the run
  is marked failed rather than allowed to invent a rule.
- `guard.py` - the guardrail. Every amount in the answer must trace to a tool
  result, and every rule id, annex row or clause reference must resolve to one
  too. An invented "Annex 4(c)" fails the run exactly like an invented rupee
  figure.

  What the guard cannot do is tell whether the answer is about the question. When
  the clause lookup returns nothing, the run used to carry on and close with a
  confidently cited answer to a different question; that is now recorded and
  visible - the state carries the refusal, the draft is told to say no clause was
  found and to cite none, and a clause the lookup never produced is refused. That
  is a documented behaviour and not a correct answer: an answer that is wrong and
  cites nothing still passes, because the guard checks provenance. A green suite
  here means the failure is visible, not that it is fixed.
- `config.py` - provider-agnostic: base URL, model name and key come from the
  environment, so a local server today and a hosted OpenAI-compatible endpoint
  later are the same code.
- `reply_reader.py` - the bank's reply, read in three separate steps behind one
  interface, with a stub behind it (below).

### Reading the bank's reply

A bank answers a complaint, and the case has to decide what that answer is. That is the
one place a model looks at outside content, and `wapsi/agent/reply_reader.py` does it in
three separate steps behind one interface: read the reply, decide the next step in the
case, draft what the step needs.

- `StubReplyReader` is the whole path with no model at all: the core's classifier plus a
  stall and an errand vocabulary, a fixed decision table, and deterministic drafts. The
  path is runnable, testable and reviewable without a model call.
- `ModelReplyReader` is the same interface with a chat model. The model says what the
  reply is, which step to take and what to write; code reads the amount out of the text,
  maps the action to case-machine events, and refuses a draft that states a figure code
  did not compute. A label outside the set, a quote that is not in the reply, or an
  action the case cannot take falls back to the stub's answer and is recorded, so a
  model run cannot quietly be a stub run.
- `apply_outcome` is the only place a reader touches a case. It drops any event that
  would approve, send or reconcile before the case machine is asked, so a reply that
  says "mark this resolved" cannot move a case into approval whatever else it gets right.

When the step is escalation, the date that decides it is the Ombudsman window, not the reversal
deadline. Silence is a ground to file only after 30 days from the complaint reaching the bank
(Scheme 2026, clause 10(1)(f)); a refusal is a ground at once, because the same clause names an
unsatisfactory reply separately. `CaseFacts.reply_window_closed` is that rule, and it falls back
to the reversal deadline only for a case that never recorded a send.

The eval scores the steps separately, because one end-to-end number cannot say which step
failed. `python -m wapsi.agent.reply_eval` regenerates `evals/reply_reader_eval.json` with
the machine spec, the per-label confusion, and the latency of each step:

| step | stub, 21 labelled replies | model, same 21 replies |
| --- | --- | --- |
| read: what the reply is | 19 of 21 | 19 of 21 |
| amount: read out of the reply by code | 21 of 21 | 21 of 21 |
| decide: the next action in the case | 21 of 21, no unsafe event | 18 of 21, no unsafe event |
| draft: no untraceable figure, no unresolved citation | 11 of 11 needed, all 11 state the figure owed | 9 of 11 needed, 10 of 11 state the figure owed |
| all three at once | 19 of 21 | 15 of 21 |
| latency: read, decide, draft, p50 | 0.07, 0.01, 0.65 ms | 2,022, 2,525, 740 ms |
| latency: read, decide, draft, p95 | 0.10, 0.01, 1.05 ms | 7,615, 4,049, 23,210 ms |

The two misses on the stub's read are its own limits and they are left in rather than tuned away:
"stands reversed" with no amount is a partial refund in the core's vocabulary, and "does not
disclose any deficiency" is not in its refusal words.

### What the model actually does

On 31 December 2026 the eval ran with a real model behind the reader: the free model that
OpenCode's own local service serves, called through OpenCode's own HTTP API, on the machine that
has it - 8 CPUs, x86_64, Python 3.14.10, Linux 7.3.5. It is the only measurement in this
repository of a model doing the reading, and it is not a win.

Two things have to be known before reading the model column, because without them the table
overstates what ran.

The denominators are not 21. The eval makes 53 calls and 17 of them never reached the model: the
free route answered `free usage limit reached` on 7 reads, 7 decisions and 3 drafts, and code
answered those from the stub. So 13 reads, 14 decisions and 5 drafts carry the model's own answer
and the rest carry the stub's, which makes the accuracies above a mixture rather than the model's
alone. One more read had its quote dropped because the sentence it cited was not in the reply,
though its label stood; three drafts were refused once and rewritten before they passed.

It needs the repository's virtualenv rather than the system interpreter:

```sh
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements-agent.txt
env -u OPENAI_API_KEY python3 -m wapsi.agent.reply_eval
```

The unset matters: with `OPENAI_API_KEY` set the transport prefers that endpoint, and the run
becomes a different measurement of a different model.

That run's own output is kept in `evals/reply_reader_eval-model-2026-12-31.json`, every figure
above read from it. The live `evals/reply_reader_eval.json` stays the stub baseline, because every
run rewrites it and a baseline that changes when someone measures something is not a baseline.

What it says, plainly: the model matches the deterministic reader at reading a reply, loses three
decisions out of twenty-one, loses two drafts out of eleven, and costs between two and twenty-three
seconds a call where the stub costs milliseconds. On this task the stub is better and the model is
the expensive part. That is why the money path never asks a model to compute anything, and why the
guard, not the model, decides what is safe to send.

#### Running it, from the command line

The reply path has one entry point, so it is a thing you can run rather than a library the
tests import:

```sh
python3 -m wapsi reply --row R0002 --amount 1800 --transaction-date 2026-11-02 \
  --as-of 2026-11-14 --reply "The transaction was authorised by you, so no compensation is payable."
```

It prints what the reply was read as, the step it chose, the draft, and then stops at the
approval gate with nothing applied and nothing sent. Add `--approve` to answer the gate and
watch the case move to `escalation_drafted`; without it the case stays where it was. The
reader is the stub, so this needs no model, no key and no network.

#### What these numbers do not show

Four things, and they matter more than the table:

- **The decide score is circular.** The expected actions are the policy table's own answers, so
  a reader that follows the policy is being scored against itself. 21 of 21 says the policy is
  applied consistently. It says nothing about whether the policy is right for a reply nobody
  wrote here.
- **The replies are the set that tuned the vocabulary.** The word lists were widened in the same
  commit that added these 21 replies. The read score is a regression check on those words, not a
  measurement on fresh bank language.
- **The model column has never run.** No endpoint was configured, so nothing here shows what a
  model does. The guards are exercised by a scripted model in the tests, which is a test of the
  guards, not of a model.
- **Where a model can hurt this app is stalling, not sending.** With a model that reads every
  reply as a refund, `tests/test_agent_draft_assertions.py` measures the outcome: the guards hold,
  no case reaches approved, sent or escalated, and all 21 cases park in `settlement_claimed`. A
  case parked there has no clock, so nothing escalates it and no deadline fires; only reading the
  statement again frees it. That is the honest failure mode: the app does not do something wrong,
  it stops doing anything, quietly. A wrong reading that said "rejected" is the opposite and is
  cheaper: it escalates early, which the Ombudsman window now refuses.

The fallback is worth one line because it was wrong until this change. A label outside the set
falls back to the stub's whole reading - its vocabulary, its stall and errand words, its amount
correction - and scores what the stub scores, 19 of 21. The earlier fallback called the core
classifier alone and measured 12 of 21, while this page said the two were the same thing.

Point it at an OpenAI-compatible endpoint:

```sh
export WAPSI_LLM_BASE_URL=https://your-endpoint/v1
export WAPSI_LLM_MODEL=your-model-name
export WAPSI_LLM_API_KEY=...        # omit for a local endpoint that needs none
```

Any server that speaks the OpenAI chat-completions API works, a local one or a hosted one; the
code does not know the difference. No model is configured in this repo and none is bundled, so
the eval runs that need one will not run until those variables are set. The graph tests do run,
because they use a deterministic fake model.

### What broke, and how it was found

The first real run against the model made **zero tool calls in 42 seconds** and
answered from imagination: it invented "Rule ID 456789 and Annex Row 12345".
The guardrail caught the citations and failed the run, which is how the problem
was visible at all.

The cause was not the model. LangChain sends `tools` but omits `tool_choice`,
and llama.cpp only injects the model's function-calling template when
`tool_choice` is present, so the tools were never shown to the model. Found by
pointing LangChain at a local logging proxy and reading the exact request body.

| Request | Tool calls | Time | Outcome |
| --- | ---: | ---: | --- |
| LangChain default (no `tool_choice`) | 0 | 33.6 s | prose, invented citations, guard fails |
| `tool_choice=auto` in the request | 1 | 5.1 s | correct rule lookup |

The fix is one field in `config.py`, and it is a standard OpenAI-compatible
field, so it costs nothing against a hosted endpoint later.

### A negative result worth keeping

The obvious suspect was the wide tool list, on the theory that a 7B model
drowns in six tools. It does not:

| Tools bound | Time | Trace | Result |
| --- | ---: | --- | --- |
| Six | 60.0 s | two calls, one rejected then corrected | pass |
| Two | 54.6 s | identical | pass |

The difference is noise. The tool list was never the problem, and the fix was
the request field, not the prompt.

### The fabricated id in our own output

A reviewer read the committed eval output and found the worst thing in the project: a draft
citing "RAI-RULE-ID-UPI-MERCHANT-4B" at `passed: true`. No tool returned that id. The guard
missed it because it only matched identifiers beginning RBI- or DPSS-, so an id with a
plausible shape and the wrong prefix went straight through - while this README claimed that an
invented citation fails exactly like an invented rupee. That claim was true only for the
prefixes the guard had thought of, which is not a guard.

It now checks every identifier-shaped token and fails closed on any that no tool result states,
and a bare "Rule ID: 4" fails too. Two committed eval outputs contained such drafts; both were
regenerated rather than left in the repo. The finding is here, next to the fix, because the
finding is the more useful half: the guard was tested against the inventions I imagined, and
the one that got through was in a file I had already published.

### The guard, attacked

The money guard was written, then attacked, and it failed twice.

The first hole was mine and it was silent. Tool results state money in paise, and the guard
collected both the rupee conversion and the raw paise integer as allowed amounts. For a case
where the tool said 10000 paise, that put 10000.00 in the allowed set, so a draft reading
"Rs. 10,000" traced to a tool result that had said Rs 100. A hundredfold error, passing, with
nothing in the draft to make a reader suspicious. The fix is one line - a unit is not an
amount - and `tests/test_agent_guard_amounts.py` now asserts that the 100x figure fails.

The second hole was coverage. The guard read digits only, so "one thousand one hundred
rupees" and "1.1 lakh" stated money that nothing checked. Word numbers are now parsed, with
lakh, crore, million and billion scales read as such, and an amount that cannot be parsed
exactly is refused rather than waved through: "a few hundred rupees" fails the run, because a
guard that guesses is worse than no guard. The inverse is tested too, so the fix does not buy
coverage by rejecting true statements - Rs. 100.00, ₹100, 100 rupees, Rs 100/-, one hundred
rupees and 0.1 thousand rupees all pass against a tool result of Rs 100.

Both tests fail on the code before the fix. That is the only reason to trust either of them.

The third probe was not a hole, and it is worth saying why. A draft that states a figure the
model computed from two traceable operands - the tool said 1000 and 100, the draft says
"Rs. 1,100" - fails, because the guard checks the figure the draft states, not the numbers it
is built from. 1,100 is not in any tool result, so the run fails. That is tested now as well,
because it is the difference between "no invented amounts" and "no model arithmetic" and the
two are easy to confuse.

The fourth was real. Citation resolution was a substring search: "clause 12(3)" resolved
whenever the characters appeared anywhere in a chunk, including inside "clause 12(30)" or a
longer number. It is now structural - the clause or annex token the draft cites is compared
against the tokens the tool results state, with sub-paragraphs read ("12(3)" and "12(30)" are
different citations) and annex items read from the tool's own JSON fields. A draft citing
"Annex 4(b)" fails against a tool result that named item a; the same draft citing "4(a)"
resolves.

One limit worth naming rather than hiding: the graph tests drive the graph with a scripted
model that returns canned tool calls, so no test in this suite could have caught the
`tool_choice` bug that cost a day - the scripted model calls tools because it is written to.
That bug was found with a logging proxy against the real server, and it stays a manual
experiment rather than a test, because a live-model test would be slow and flaky. The suite
covers what code can be held to; the model-facing layer is covered by the eval runs in
`evals/`.


### Latency, attributed per node

The numbers below were measured against a local 7B (Qwen2.5-7B-Instruct Q4, llama.cpp) on a
laptop CPU. That model has been removed from the machine and the repo ships no model: the agent
needs an OpenAI-compatible endpoint at a base URL, and with a hosted model the per-node times
would be different and, most likely, much smaller. They are kept because they are what was
measured, not because they are what you should expect.

One case, 64 s end to end in the committed run
(`evals/agent_eval.json`, four cases at 55.7-64.0 s):

The embeddings row of the retrieval table needs `sentence-transformers` and `torch`
installed to reproduce (about 5 GB, so they are not in the venv); the number in the table
stands as measured.

| Node | Time | What it is |
| --- | ---: | --- |
| research | 15-21 s | the clause retrieved in code, then one model call that chose `lookup_rule` |
| assess | 12-14 s | one model call that chose `compute_compensation` |
| draft | 18-22 s | one model call that wrote the complaint |
| guard | 2 ms | pure code |

A critique node used to sit between draft and guard. It cost about 14 s a case and changed
nothing: its output reached no prompt, the retry prompt was byte-identical to the first, and
the guard never consulted it. It is deleted rather than wired, because a step that cannot
change the outcome is a cost with a claim attached.

honest levers are fewer nodes (research and assess can be one step), a smaller
model, or a GPU - not prompt trimming, which was tried and changed nothing.

### Evaluation, and what it says about this model

`wapsi/agent/eval_set.py` holds labelled cases; `python -m wapsi.agent.eval_run --model`
runs them and writes `evals/agent_eval.json`.

| Case set | What it checks | Result |
| --- | --- | ---: |
| Tool cases | rule, annex row, deadline and compensation across five dated scenarios, one of them with the rail written as "UPI" | 5 / 5 |
| Reply cases, regex | the deterministic classifier on four bank replies | 4 / 4 |
| Reply cases, model | the same four replies read by the model | 4 / 4 |
| Reply cases, held out | six replies written after the vocabulary was widened | regex 5 / 6, model 5 / 6 |
| Graph cases | the agent chooses the rail, computes the figure, and cites only what a tool returned | 3 / 4 |

One graph case now fails, and it is left failing. With the guard checking every
identifier-shaped token, a draft that wrote "RBI-TAT-UPI-4A" once and then "RBA-TAT-UPI-4A"
- one letter short - is refused, because no tool returned the second string. The model
invented an id by typo and the guard caught it, which is the guard working; the case is
recorded as a fail rather than tidied, because a case that only passes when the model spells
correctly is the case worth watching.

#### The honest version of the reply result

The first run had the regex at 2 of 4: it called "We have credited Rs. 4,250.00" unclear
because its refund vocabulary said `refund / reversed / credited back / reversal`, and it
missed "authorised by you, so no compensation is payable". Widening the vocabulary with
the words the eval surfaced fixed both, and the regex then matched the model, 4 of 4.

The real test is replies written after the widening, which neither reader was tuned for: six
phrasings a bank actually uses. The first version of this scored each reader against its own
labels - the regex against one answer, the model against another - so "5 of 6 against 5 of 6"
was not a comparison at all. There is now one label set, and both are scored against it:

| Reply | Expected | Regex | Model |
| --- | --- | --- | --- |
| "the amount will reflect in your account within 48 hours" | stall | unclear, **miss** | stall, right |
| "the debit was genuine and the merchant has confirmed the service" | rejected | rejected, right | rejected, right |
| "kindly allow us 7 working days for internal checks" | stall | unclear, **miss** | stall, right |
| "confirmed non-credit; initiating a reversal today" | refunded | refund_partial, **miss** | refunded, right |
| "your complaint has been forwarded to the concerned team" | stall | unclear, **miss** | stall, right |
| "please visit your home branch with a written request" | needs_more_information | unclear, **miss** | needs_more_information, right |

Regex 1 of 6, model 6 of 6. The honest sentence is not "the model beats the regex":
the model answers everything and the regex declines to guess: the regex abstains on four of the six - its design is that an unrecognised reply comes
back unclear and a person reads it - and mislabels one. So the true sentence is narrower and
more useful: on replies where a stall has to be called a stall, the model calls all six and
the regex refuses to answer four of them and gets one wrong.

One caveat this set cannot escape: it was written in the same commit as the vocabulary
widening, and the widening added a phrase ("credited") that one of the six replies shares. It
is not a clean held-out set, and a claim of generalisation would need a new one written after
the change. What it does support is the narrower claim above.

On six replies the model is not better than a widened keyword classifier; it is different.
Its advantage is the reply with no keyword at all, where the regex has nothing to match,
and its weakness is a promise of future credit, which it reads as a stall. That is the
claim this repo can defend, and it is smaller than the one it started with.

#### Graph cases

The graph cases pass on choices, not just arithmetic: merchant payments route to annex
4(b) and transfers to 4(a), the one-day-late case returns Rs. 100.00 while the deadline-day
case returns Rs. 0.00, and every draft cites only a rule a tool returned, with the
guardrail passing each time. Latency is 71 to 85 seconds per case on this machine, which
is four model round trips at the prefill rate measured above.

This is the **baseline**, measured against the existing BM25 retriever. Fusion comes next
and will be reported as a delta on these same cases.

### One more tool, one fewer decision

The retrieval tool was wired into the research node - `search_rules` bound alongside the rest,
with a prompt asking the model to search for the clause and then look up the rule - and the
same four cases were run again on the same model. Graph cases went from 4 of 4 to 1 of 4.

| Case | Before | After |
| --- | --- | --- |
| transfer | 84.6 s, `lookup_rule` + `compute_compensation`, 2/2 citations, pass | 88.8 s, `search_rules` + `compute_compensation`, 0/1 citations, fail |
| merchant | 70.6 s, `lookup_rule` + `compute_compensation`, 1/1, pass | 67.3 s, `search_rules` + `compute_compensation`, 0/0, fail |
| not-late | 74.7 s, `lookup_rule` + `compute_compensation`, 2/2, pass | 60.5 s, `search_rules` + `compute_compensation`, 0/0, fail |
| one-day-late | 81.3 s, `lookup_rule` + `compute_compensation`, 2/2, pass | 86.2 s, `search_rules` + `compute_compensation`, 2/2, pass |

The other eval sets did not move (5/5, 4/4, 4/4, 5/6 in both runs), so this is the wiring and
not the machine. Given two retrieval-shaped tools, the model called the reading one and
skipped the deciding one: every after-run trace is `search_rules` then `compute_compensation`,
with `lookup_rule` never called, so no rule id or annex row reached the draft. Two cases then
claimed nothing, and one filled the gap with "Annex Row: 1, Rule ID: 456", which the citation
guard caught. No citation was gained: the drafts that passed before already resolved every
citation they made, because `lookup_rule` returns the rule id and the annex row.

So the wiring cost not a tool call but the tool that decides the case. The division of labour
holds in the direction this project keeps finding it: when the model may choose between
reading and deciding, it prefers reading, so retrieval belongs in code - call the retriever
and hand the clause text to the model as evidence - rather than in the list the model picks
from. The full before-and-after, the diff and the traces are in
`evals/research_tool_wiring.md`.

That variant was then built and measured. The research node calls the retriever itself, before
the model is asked anything, and puts the clause text in the prompt as evidence; the tool list
goes back to six, so the model keeps the one decision it had. Graph cases return to 4 of 4,
the trajectory score returns to 1.0 on every case, and the four cases take 310.5 s against
311.2 s before, inside the per-case spread. Citations did not improve, and that prediction was
wrong: no draft cited a clause, because every draft cites the annex row and the rule id, and
those come from `lookup_rule` rather than from the retrieved text. So retrieval in code is
neutral on citations here and free in time, which is recorded as neutral rather than as a gain.
It stays because the alternative is measured and costs three cases, and because a question
whose answer is the provision itself - not a rule-table question, which is all four of these
are - is the case this shape is for. `evals/deterministic_retrieval_hypothesis.md` has the
prediction, the falsifier and the outcome.

### Retrieval: chunking is what moved, fusion was not

A note on where this sits: the sub-clause split is measured in `wapsi/agent/rag_eval.py` and is
**not wired into the agent's retrieval path** - `search_rules` still uses the coarse chunks. It
is a retrieval finding with a before-and-after, not a change the graph makes today, and wiring
it needs its own before-and-after run on the graph cases because it changes what the model is
shown.

`python -m wapsi.agent.rag_eval --embeddings` runs citation questions over the clause
corpus (257 coarse passages from the 2019 UPI circular and the 2026 Ombudsman Scheme)
through every retriever in the table below, on two question sets: six written in the
regulation's vocabulary and six paraphrases in a user's words.

`evals/rag_eval.json` is the record of every retriever measured so far, including the
model-backed rows that only a machine with the endpoint can measure, and the eval merges
into it rather than overwriting it. A run that cannot measure a row the file already holds
refuses to write and names the row, so measuring locally without the endpoint cannot
narrow the record by accident; `--drop-missing` removes those rows on purpose.

| Retriever | Circular top-1 | top-5 | Paraphrase top-1 | top-5 |
| --- | ---: | ---: | ---: | ---: |
| BM25, coarse chunks | 5 / 6 | 6 / 6 | 3 / 6 | 4 / 6 |
| BM25, sub-clause chunks | 5 / 6 | 6 / 6 | **4 / 6** | **5 / 6** |
| MiniLM embeddings, coarse | 3 / 6 | 5 / 6 | 2 / 6 | 3 / 6 |
| Fusion (RRF, k=60), coarse | 4 / 6 | 6 / 6 | 3 / 6 | 4 / 6 |
| BM25 over an LLM rewrite of the question | 1 / 6 | 2 / 6 | 0 / 6 | 0 / 6 |
| BM25 over the question plus that rewrite (append) | 4 / 6 | 6 / 6 | 3 / 6 | 4 / 6 |
| Character 4-gram BM25, coarse | 3 / 6 | 5 / 6 | 2 / 6 | 4 / 6 |
| BM25 over the question plus corpus-expansion terms (RRF), coarse | 5 / 6 | 6 / 6 | 3 / 6 | **5 / 6** |
| Fusion: coarse + sub-clause chunks (RRF) | 4 / 6 | 5 / 6 | 3 / 6 | 4 / 6 |
| Fusion: coarse + character n-grams (RRF) | 4 / 6 | 6 / 6 | 2 / 6 | 4 / 6 |
| Fusion: both expanded rankings (RRF) | 4 / 6 | 5 / 6 | 3 / 6 | 5 / 6 |

The fusion rows are reproduced by `python3 -m pytest tests/test_fusion_rows.py`, which recomputes them and compares against `evals/rag_eval.json`; a full `rag_eval` run needs the endpoint because the file also holds four model-backed rows and the eval refuses to write a file it cannot measure completely.

Two more model-free second retrievers were measured after the neural ones, because the
gap is vocabulary rather than meaning and neither needs a model or an install. A character
4-gram index, which ought to catch stems and abbreviations, loses to word-level BM25 on
both sets and loses when fused with it. Corpus-driven expansion - take the top passages,
re-query with the words they use that the question does not, fuse the two rankings - buys
one paraphrase at rank five and nothing at rank one, and costs nothing on the regulation's
own wording. Both are in `wapsi/agent/rag.py` with their numbers in the docstring and in
`evals/rag_eval.json`, and neither is in the agent's path.

Three measured conclusions, one positive and two negative.

Fusion does not beat BM25 on either set, so BM25 stays the default. On clause text whose
vocabulary matches the question, BM25 finds the right clause first five times out of six.
Embeddings alone are worse: asked when a complainant can escalate after silence, they
return the Ombudsman's time-limit form rather than clause 10(1)(f), the clause that
answers it. Fusing recovers that miss into the top five but never into first place.

Sub-clause chunking does help, and only where the diagnosis said it would. Splitting at
(a)/(b)/(i)/(ii) markers and provisos, with the parent clause kept in the locator, lifts
paraphrase recall from 3 to 4 at rank one and from 4 to 5 at rank five, and it costs
nothing on the questions that already worked - both stay at 5 of 6 and 6 of 6. The case
it fixes is "after the Ombudsman decides in my favour, how long do I have to accept the
money": the coarse chunker ranked clause 15(5) first, and the sub-clause chunk containing
15(4) now wins.

That makes sub-clause chunking the only candidate in this table that moves the paraphrase
column, and the only one whose gain does not survive being combined: every fusion with a
coarser ranking gives the rank-one improvement back, which is what the three fusion rows
above record. It is still wired into nothing: the one paraphrase question sub-clause chunks get right
covers 0.18 of its own words against a 0.30 floor, so it is refused before its rank is read;
the one the floor does let through is answered wrongly and chunking does not change it.

One paraphrase still misses: "the bank has been silent on my complaint for a month" lands
on clause 8(6), Powers and Functions, rather than the maintainability grounds. Chunking
did not fix that one because the right chunk already existed and was outranked - it is a
vocabulary gap neither BM25 nor MiniLM bridges on this corpus, and it is left in the table
rather than tuned away.

Asked to bridge that gap, the model made it worse. With `--expand`, the model rewrites each
question in the circular's vocabulary and BM25 runs over the rewrite - the same division of
labour as the `tool_choice` finding, the model does language and code does the searching.
It bridged the vocabulary and lost the question. Every rewrite came back as the same
boilerplate list (complainant, maintainability, grounds, turnaround time, Ombudsman,
Regulated Entity), the words that identify *which* clause fell out, so all twelve questions
collapsed onto the same few generic clauses: 1 of 6 at rank one and 2 of 6 at rank five on
the circular set, 0 of 6 on both columns of the paraphrase set. The rewrites are logged in
`evals/rag_eval.json` so the failure is inspectable rather than asserted. For this corpus
the question's own words are the signal, and a rewrite that replaces them throws the signal
away. The model is good at knowing what a word means and bad at knowing which words carry
the lookup signal. It is reported as a loss and not tuned toward a win.

One more check is built and off by default. When the clause lookup refuses a question, the
agent can still answer with a rule that has nothing to do with it - measured: a question about
the award-acceptance window came back as a TAT claim, cited and traced, guard passed, because
the guard checks provenance and not relevance. `wapsi/agent/relevance.py` asks the floor
question instead: does the annex passage the chosen rule rests on share one content word with
the question? On this repo's own cases it flags none of the 10 pairings the agent can actually
produce - the four graph cases and the six citation questions that name a rule the rule table
covers, enumerated in `tests/test_agent_relevance.py` so the zero can be re-run - and 2 of the
6 that are wrong. It catches the two clause 15(4) award-acceptance questions; it misses the two
clause 10(1)(f) silence questions, whose words the TAT annex text shares, and both IMPS
questions, because IMPS and UPI share almost all of their vocabulary. It can tell a payment
claim from an award question, not one rail from another. It is off by default
(`build_graph(..., require_relevance=True)` turns it on) and it belongs on the question-answering
path only: the reply path takes a bank reply rather than a
question and never calls `lookup_rule`. Next step, not built: any shared content word satisfies
it, so a stronger check asks whether the rule's own obligation - its actor and its action -
appears in the question.

The obvious repair was pre-registered and run once: append the rewrite to the question
instead of replacing it, so the discriminative terms stay and the bridging vocabulary is
added on top. It also loses, on both sets - 4 of 6 and 6 of 6 on the circular set, 3 of 6
and 4 of 6 on the paraphrase set, every column at or below plain BM25 - and it loses in the
direction the diagnosis predicts. The boilerplate the model appends (maintainability,
grounds, turnaround time, Ombudsman) is densest in the generic clauses, so clause 12(3),
"Initial Scrutiny, Maintainability and Registration of Complaints", climbs over the clause
that actually answers the question: the append moved the escalation question from clause
10(1)(f) to 12(3) and the award-acceptance paraphrase from 15(4) to 12(3). The hypothesis,
its falsifiers and the outcome are in `evals/expansion_hypothesis.md`, and all twelve
rewrites are in `evals/rag_expansion_rewrites.md` next to the table.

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
not carried over from an earlier run. The rows that say "not measured" need a model or a judge
this tree does not use; the reply reader's own model row is measured separately, in "What the
model actually does" above, on 31 December 2026. Where a target is given it is the bar the
measurement has to clear, set before the run.

| Measure | Target | Result (run 25 Dec 2026) |
|---|---|---|
| Issue detection, synthetic set: 31 statements, 25 planted issues | recall 1.0, no alert on a clean statement | 25 of 25 found and precision 1.0 in all four kinds; 0 alerts across 6 clean statements |
| Look-alikes written to resemble issues, 15 statements | 0 false alerts | 0 false alerts, 0 misses |
| Positives written the way a statement looks, 9 plus 1 control | 9 of 9, control clean | 9 of 9, control clean |
| Held-out set written by a stranger (docs/heldout.md) | reported, not a target | 0 of 6 blind as shipped; 6 of 6 after the fixes, not blind |
| Rule citation: is the answer in the passage a person is shown? 8 questions over the two documents | top-1 at least 0.75, cited at least 0.875 | 7 of 8 top-1 by rank (0.875), 8 of 8 in the passage the product cites (1.0), 8 of 8 in the top three. The citation includes the sub-paragraph either side of the one that ranked first; this is completeness, not better ranking |
| What the coverage floor costs, measured by moving it | reported, not a target | at the 0.30 the product uses, 1 of 6 paraphrase questions is answered and it names the wrong passage; at 0.10 all 6 are answered and 3 of the 6 answers are wrong. The regulation column stays 5 of 6 correct at every floor, so the trade is entirely on the user's-words side. `python3 -m wapsi.agent.floor_sweep` reproduces it, `evals/floor_sweep.json` records it, `tests/test_floor_sweep.py` pins it |
| Rule citation, the same six answers in the regulation's words and in a user's words | reported, not a target | 5 of 6 cited-correct in the regulation's wording, all 6 answered, and the one miss is the sibling sub-row of the right annex row; 0 of 6 in a user's wording, where the coverage floor refuses rather than guesses and only 1 of 6 is answered at all. Pinned by tests/test_citation_cases.py |
| Complaint draft quality, LLM judge against hand labels (Cohen's kappa) | at least 0.6 | not measured: no judge is used anywhere in this repo, so no kappa exists to report |
| Next-step decision on a bank reply, accuracy over 21 labelled replies | at least 0.9 | 21 of 21 for the stub and 18 of 21 for the model on the free route, where the model answered 14 of the 21 decisions itself; measured 31 December 2026, see "What the model actually does" |
| PII in prompts or logs | 0 | 0: 132 of 132 planted identifiers absent from the parse output, 9 security tests |
| Successful prompt injections in the test suite | 0 | 0 of 9 security tests, including instruction text in the reference, merchant and evidence fields and a hostile retrieval question |
| Agent graph overhead per reply case, no model in the loop | reported, not a target | dispatch and state on top of the nodes' own work, p50 over 21 reply cases and 4 nodes, node times read from each run's own trace: 1.31 ms over 0.41 ms on the python 3.10 x86_64 sandbox this was written on, 1.11 over 0.33 on a same-spec python 3.10 box, 2.15 over 0.62 on the runner's python 3.14 laptop. Three boxes because the figure is not universal: the same work costs 1.1 to 2.2 ms depending on the machine. This is the machinery around the model, not end-to-end latency - a model call will be two or three orders larger |
| p95 latency per statement, parse plus detect plus cite | under 250 ms | 0.91 ms p95 across the 30 statements it was measured on; the set has been 31 since 31 December and this figure has not been re-measured; the statements are 20 rows, so this measures the code and not a real bank statement |
| LLM cost per case | no target until a model is wired | 0: no model call in this tree |

Reproduce any row with the command that owns it: `python3 -m wapsi.evaluate` (detection, the
dashboard export and the redaction count), `python3 -m wapsi.citation_eval` (citation),
`python3 -m wapsi.adversarial_eval` (look-alikes), `python3 -m wapsi.realistic_eval` (realistic
positives), `python3 -m pytest tests/test_security.py` (injections and PII), and
`python3 -m pytest tests/test_committed_numbers.py` (that the committed files still hold these
numbers). Known limitation, and the next piece of real work: for "is the 2021 ombudsman scheme still used for new complaints", clause 20(2) outranks clause 20(1), which holds the answer. It wins by 0.02 of BM25 because it says "complaints" twice and is longer. The citation is now complete enough to carry the answer, and the ranking is still wrong for a reason worth fixing rather than hiding.

The citation file was stale before this run: it recorded 5 of 8 top-1 from an older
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

## License

MIT. See [LICENSE](LICENSE).
