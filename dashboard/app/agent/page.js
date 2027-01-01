import Link from 'next/link';
import { STEP_TITLES, STEPS, actionIn, answerFor, asJson, compareToBaseline, firstStepByReason, loadArms, loadRun, replacedFor, stepVerdict, stubAnswered } from '../../lib/agent.mjs';

export const dynamic = 'force-dynamic';

const pct = (passed, total) => `${passed} of ${total}`;
const sameText = (a, b) => String(a).replace(/\s+/g, ' ').trim().toLowerCase() ===
  String(b).replace(/\s+/g, ' ').trim().toLowerCase();

function Chip({ ok, children }) {
  return <span className={ok ? 'chip ok' : 'chip bad'}>{children}</span>;
}

function Dots({ row }) {
  return <span className="dots" aria-hidden="true">
    {STEPS.map(step => <i key={step} className={stepVerdict(row, step) ? 'on' : 'off'} />)}
  </span>;
}

// The decide step, arm by arm. Rendered only when the arm files exist: an empty table with a
// promise of numbers is worse than no table, and the run file the page already shows is real.
function Arms({ arms }) {
  if (!arms.length) return null;
  const promise = arm => {
    if (!arm.promiseRow) return 'not in this arm';
    if (!arm.promiseRow.cause) return arm.promiseRow.passed ? 'passed' : 'missed';
    const said = actionIn(arm.promiseRow.said);
    return <>the model said {said ? <b>{said.replaceAll('_', ' ')}</b> : 'something else'}, code
      refused it ({arm.promiseRow.cause}), and the stub's answer stood</>;
  };
  return <section className="arms" aria-label="The decide step measured arm by arm">
    <p className="kicker">The decide step, one arm at a time</p>
    <div className="arm-grid" role="table">
      <div className="arm-row head" role="row">
        <span role="columnheader">Arm</span><span role="columnheader">Decided</span>
        <span role="columnheader">Answered by model</span><span role="columnheader">The promise reply</span>
      </div>
      {arms.map(arm => <div className="arm-row" role="row" key={arm.arm}>
        <span role="rowheader">{arm.arm}</span>
        <span>{arm.decided} of {arm.total}</span>
        <span>{arm.answered} of {arm.total}</span>
        <span className={arm.promiseRow?.cause ? 'regressed' : ''}>{promise(arm)}</span>
      </div>)}
    </div>
    <p className="footnote">One window per arm, the decide question only, read and draft from code in
      every arm. Production stays on the baseline prompt until a table like this justifies changing it.</p>
  </section>;
}

function Step({ row, step, index, firstStepFor }) {
  // A step that needs nothing has no answer to judge: "code answered" on it reads like a failure
  // when the truth is that there was nothing to do.
  const needed = step !== 'draft' || row.draft?.needed !== false;
  const answered = needed && !stubAnswered(row, step);
  const verdict = stepVerdict(row, step);
  const answer = answerFor(row, step);
  const parsed = asJson(answer);
  const body = () => {
    if (step === 'read') return <>
      <p className="step-lead">The reply is <b>{row.read.got.replaceAll('_', ' ')}</b>
        {row.read.passed ? ' and that is the label it carries' : `, where the labelled answer is ${row.read.expected.replaceAll('_', ' ')}`}.</p>
      {parsed?.quote && !sameText(parsed.quote, row.text) &&
        <blockquote className="quote">{parsed.quote}</blockquote>}
    </>;
    if (step === 'decide') return <>
      <p className="step-lead">Next step: <b>{row.decide.got.replaceAll('_', ' ')}</b>
        {row.decide.passed ? '' : ` (the labelled answer is ${row.decide.expected.replaceAll('_', ' ')})`}.</p>
      {row.decide.reason && <p className="reason">{row.decide.reason}</p>}
      {row.decide.events.length > 0 && <p className="events">Applied to the case: {row.decide.events.join(', ')}</p>}
    </>;
    if (row.draft.needed === false) return <p className="step-lead">No draft is needed for this step.</p>;
    return <>
      {row.draft.safe
        ? <p className="step-lead">A draft was written and the guard passed it: every figure traced, every citation resolved.</p>
        : <p className="step-lead">The guard refused this draft: {row.draft.failure || 'a check failed'}.</p>}
      {answer && <pre className="draft-text">{answer}</pre>}
    </>;
  };
  const replaced = replacedFor(row, step);
  return <li className={verdict ? 'step ok' : 'step bad'}>
    <div className="step-head">
      <span className="step-n">{index + 1}</span>
      <h3>{STEP_TITLES[step]}</h3>
      {!needed ? <span className="chip quiet">not needed</span>
        : answered ? <Chip ok={verdict}>{verdict ? 'passed' : 'missed'}</Chip>
        : <Chip ok={false}>code answered</Chip>}
    </div>
    {/* One explanation per replacement: when the run recorded a cause, the block below carries it
        with the detail, and a second yellow note saying the same thing is noise. */}
    {needed && !answered && !replaced && <p className="stub-note">The free route dropped this call, so the stub answered and this is its work, not the model's.</p>}
    {replaced && <div className="replaced">
      <p><span className="chip quiet">code replaced the model here</span>
        <b>{replaced.cause}</b>{replaced.detail
          ? (firstStepFor?.[`${replaced.cause}|${replaced.detail}`] === step
            ? <> - {replaced.detail.length > 200 ? `${replaced.detail.slice(0, 200)}...` : replaced.detail}</>
            : <> - the same reason as above, spelled out once on this page</>)
          : null}</p>
      {replaced.said && <p className="said">The model answered: <code>{replaced.said.slice(0, 400)}</code></p>}
      {!replaced.said && <p className="said">The model did not answer at all, so code answered this step.</p>}
    </div>}
    {body()}
  </li>;
}

export default async function Page({ searchParams }) {
  let run;
  try { run = await loadRun(); }
  catch {
    return <main className="frame"><h1>What the model did</h1>
      <p className="warning" role="alert">No reply eval run with a model in it. From the repo root,
        run <code>env -u OPENAI_API_KEY python3 -m wapsi.agent.reply_eval</code> on a machine that
        has a model, and point <code>WAPSI_AGENT_RUN</code> at the file it writes.</p></main>;
  }
  const params = await searchParams;
  const chosen = run.rows.find(row => row.id === params.case) || run.rows[0];
  const { steps } = run;
  const firstStepFor = firstStepByReason(chosen);
  const arms = await loadArms();
  const baseline = run.baseline;
  const verdict = compareToBaseline(run);
  return <main className="frame">
    <header className="hero">
      <div><p className="kicker">Agent trace</p><h1>What the model did</h1>
        <p>One reply at a time: what it read, what it decided, what it wrote, and what the guard said.</p></div>
      <div className="badge">{run.reader} · {run.measuredAt.slice(0, 10)}</div>
    </header>
    <p className="warning">Synthetic replies. A draft here is not sent: a person approves it before anything leaves.
      Where the free route dropped a call, code answered that step and the step says so.</p>

    <section className="agent-facts">
      <div><span>Read</span><b>{pct(steps.read.passed, steps.read.total)}</b>
        <small>{run.answeredByModel.read} answered by the model; the code alone reads {pct(baseline.read.passed, baseline.read.total)}</small></div>
      <div><span>Decided</span><b>{pct(steps.decide.passed, steps.decide.total)}</b>
        <small>{run.answeredByModel.decide} answered by the model; the code alone decides {pct(baseline.decide.passed, baseline.decide.total)}</small></div>
      <div><span>Drafts safe</span><b>{pct(steps.draft.safe, steps.draft.needed)}</b>
        <small>{run.answeredByModel.draft} answered by the model; the code alone drafts {pct(baseline.draft.safe, baseline.draft.needed)}</small></div>
      <div><span>Latency p50</span><b>{(run.latency.read.p50 / 1000).toFixed(1)}s</b><small>to read one reply; the stub takes 0.07 ms</small></div>
    </section>

    <p className="baseline-verdict">
      <span className="chip bad">the code alone still wins</span>
      On these {run.rows.length} replies the model {verdict.beats ? 'beats' : 'does not beat'} the
      deterministic reader on any step: {verdict.ties.length
        ? `it ties on ${verdict.ties.map(row => row.label).join(', ')}`
        : 'it ties on nothing'}
      {verdict.worse.length
        ? `, and is behind on ${verdict.worse.map(row => `${row.label} (${row.model} of ${row.total} against ${row.base} of ${row.total})`).join(', ')}`
        : ''}.
      The model is wired, held to the same guard, and measured on the same replies; the numbers say
      what they say, and the next thing to change is the prompt or the labelled set, not the table.
    </p>

    <Arms arms={arms} />

    <section className="workbench">
      <div className="queue">
        <div className="panel-heading"><div><p className="kicker">Replies</p><h2>{run.rows.length} in the run</h2></div>
          <Link href="/">Evidence</Link></div>
        <div className="case-list" aria-label="Replies in the run">
          {run.rows.map(row => <Link key={row.id} className={chosen.id === row.id ? 'case selected' : 'case'}
             aria-current={chosen.id === row.id ? 'true' : undefined}
             href={`/agent?case=${encodeURIComponent(row.id)}#trace`}>
            <span><b>{row.read.expected.replaceAll('_', ' ')}</b><small>{row.id}</small></span>
            <Dots row={row} />
          </Link>)}
        </div>
      </div>
      <article className="detail" id="trace">
        <p className="kicker">The bank said</p>
        <blockquote className="reply-text">{chosen.text}</blockquote>
        <ol className="trace">{STEPS.map((step, index) => <Step key={step} row={chosen} step={step} index={index} firstStepFor={firstStepFor} />)}</ol>
        <p className="footnote">{run.note}</p>
      </article>
    </section>
  </main>;
}
