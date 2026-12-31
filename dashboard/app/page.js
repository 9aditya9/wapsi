import Link from 'next/link';
import { agentBadge, checkpointLabel, currency, displayDate, loadDataset, queueOrder } from '../lib/data.mjs';

export const dynamic = 'force-dynamic';
const labels = {
  delayed_upi: 'Delayed UPI reversal', duplicate_debit: 'Possible duplicate debit',
  fee_mismatch: 'Possible tariff mismatch', unwanted_autopay: 'Unwanted autopay',
};

const ACTED = {
  wait: 'Waits', escalate: 'Files the escalation', ask_user: 'Asks for it',
  claim_settled: 'Treats the claim as settled', read_by_person: 'Sends it to a person',
};
const words = value => String(value ?? '').replaceAll('_', ' ');
// The draft's internal name is not a sentence: say what the letter is instead of printing
// "escalation_silence" at a reader.
const DRAFT_WORDS = {
  escalation: 'an escalation letter', escalation_silence: 'an escalation letter, no compensation',
  reply_to_bank: 'a reply to the bank', reply_to_bank_silence: 'a reply to the bank',
};

// The other half of the loop: the case page used to show only what happens if the bank stays
// silent. These are the reader's own answers for three replies banks actually send, run against
// this case's facts, so the decision a reply changes is visible next to the one it does not.
function ReplyBranches({ branches }) {
  if (!branches?.length) return null;
  return <div className="branches" aria-label="What the agent does when the bank answers">
    <p className="kicker">If the bank answers</p>
    <ul className="branch-list">
      <li className="branch-head" aria-hidden="true">
        <span>The bank says</span><span>The agent reads it as</span><span>So the case does</span>
      </li>
      {branches.map(branch => <li key={branch.reply_id}>
        <span className="said">&ldquo;{branch.reply}&rdquo;</span>
        <span className="read"><b>{words(branch.label)}</b></span>
        <span className="does"><b>{ACTED[branch.action] || words(branch.action)}</b>
          {branch.state_after !== branch.state_before &&
            <small>case moves to {words(branch.state_after)}</small>}
          {branch.draft &&
            <small>{DRAFT_WORDS[branch.draft.kind] || words(branch.draft.kind)},
              guard {branch.draft.safe ? 'passed' : 'refused'}</small>}
        </span>
      </li>)}
    </ul>
    <p className="footnote">The deterministic reader on this case&rsquo;s own facts: no model call,
      so these are the code&rsquo;s answers. The model&rsquo;s measured numbers are on
      <Link href="/agent"> the model page</Link>.</p>
  </div>;
}

function AgentNext({ agent, chosen }) {
  if (!agent) return null;
  const check = (label, ok) => <span className={ok ? 'chip ok' : 'chip bad'}>{label}</span>;
  return <section className="agent-next" aria-label="What the agent does next">
    <p className="kicker">What the agent does next</p>
    {agent.action === 'person_review'
      ? <p className="next-line">{agent.reason}.</p>
      : <>
        <p className="next-line">
          {agent.action === 'escalate'
            ? <>The window closed on <b>{displayDate(agent.waiting_until)}</b>, so it files now.</>
            : <>Waiting on the bank until <b>{displayDate(agent.waiting_until)}</b>. If it stays
                silent, this is the letter it files on <b>{displayDate(agent.draft_at)}</b>.</>}
        </p>
        {agent.then && <p className="next-then">On <b>{displayDate(agent.then.on)}</b> it stops
          waiting: the case moves from {words(agent.state)} to {words(agent.then.state_after)}, and
          the letter above is what it files that day.</p>}
        <pre className="draft-text">{agent.draft.text}</pre>
        <div className="checks">
          {check('figures traced', agent.draft.figures_traced)}
          {check('citations resolved', agent.draft.citations_resolved)}
          {/* A finding with no TAT row has no owed figure to state, and a chip claiming one
              would be the page asserting something the letter does not say. */}
          {agent.draft.kind === 'escalation_silence'
            ? check('no compensation claimed', agent.draft.no_compensation_claimed)
            : check('states the owed figure', agent.draft.states_owed_figure)}
          <span className="chip quiet">not sent, a person approves</span>
        </div>
        {agent.refusal && <p className="refusal">
          <span className="chip bad">the guard, shown failing</span> Add one sentence to this
          letter - <q>{agent.refusal.sentence}</q> - and it refuses it: {agent.refusal.failure}.
          That is the check working, not a hypothetical.</p>}
        <ReplyBranches branches={agent.replies} />
      </>}
  </section>;
}

function Metric({ title, value, text }) {
  return <section className="metric"><h2>{title}</h2><strong>{value}</strong><p>{text}</p></section>;
}

export default async function Page({ searchParams }) {
  let data;
  try { data = await loadDataset(); }
  catch {
    return <main className="frame"><h1>Wapsi</h1><p className="warning" role="alert">No valid synthetic evidence export. From the repo root, run <code>python3 -m wapsi.evaluate --out evals</code> and reload.</p></main>;
  }
  const params = await searchParams;
  const showAll = params.view === 'all';
  const visible = queueOrder(data.cases.filter(item => showAll || item.open));
  const chosen = visible.find(item => item.id === params.case) || visible[0];
  return <main className="frame">
    <header className="hero">
      <div><p className="kicker">Payment evidence</p><h1>Wapsi</h1><p>See what was flagged, what reversed, and what to check next.</p></div>
      <div className="nav-links">
        <Link href="/agent">What the model did</Link>
        <div className="badge">Synthetic demo · {displayDate(data.as_of)}</div>
      </div>
    </header>
    <p className="warning">Fixture data only. These amounts are not a claim, and no complaint was sent.</p>
    <div className="metrics">
      <Metric title="Money found" value={currency(data.totals.found_paise)} text="Flagged principal or fee excess, including principal already reversed." />
      <Metric title="Money recovered" value={currency(data.totals.recovered_paise)} text="Posted reversals observed in the fixtures. Nothing was sent or recovered by Wapsi." />
      <Metric title="Compensation unpaid" value={currency(data.totals.delay_paise)} text="Illustrative delay compensation at Rs 100 a day past the deadline. Nothing has been claimed." />
      <Metric title="Open cases" value={data.totals.open_cases} text="Synthetic cases that still need a review." />
    </div>
    <section className="workbench">
      <div className="queue">
        <div className="panel-heading"><div><p className="kicker">Review queue</p><h2>Cases</h2></div><Link href={showAll ? '/' : '/?view=all'}>{showAll ? 'Open only' : 'All cases'}</Link></div>
        <div className="case-list" aria-label="Synthetic cases">
          {visible.map(item => <Link key={item.id} className={chosen?.id === item.id ? 'case selected' : 'case'}
             aria-current={chosen?.id === item.id ? 'true' : undefined}
             href={`/?${showAll ? 'view=all&' : ''}case=${encodeURIComponent(item.id)}#case-detail`}>
            <span><b>{labels[item.kind]}</b>
              {(() => {
                const badge = agentBadge(item.agent);
                return badge ? <span className={`case-badge ${badge.tone}`}>{badge.label}</span> : null;
              })()}
              <small>{item.id}</small></span>
            <span className="case-due"><b>{item.open ? displayDate(item.next_review) : 'Settled in fixtures'}</b><small>{item.open ? 'Next review' : 'Principal and compensation'}</small></span>
          </Link>)}
          {!visible.length && <p className="empty">Nothing in this view.</p>}
        </div>
      </div>
      <article className="detail" id="case-detail">
        {chosen ? <>
          <p className="kicker">Case timeline</p><h2>{labels[chosen.kind]}</h2>
          <p className="summary">{chosen.summary}</p>
          <dl><div><dt>Reference</dt><dd>{chosen.rule}</dd></div><div><dt>Next demo review</dt><dd>{displayDate(chosen.next_review)}</dd></div>
            {/* No row at all when there is no deadline: "Not set" says nothing and pushes the dates that matter down. */}
            {chosen.reversal_deadline && <div><dt>Reversal deadline</dt><dd>{displayDate(chosen.reversal_deadline)}</dd></div>}
            <div><dt>Ombudsman window closes</dt><dd>{displayDate(chosen.complaint_deadline)}</dd></div>
            <div><dt>Next checkpoint</dt><dd>{checkpointLabel(chosen.next_checkpoint, chosen.complaint_deadline)}</dd></div>
            <div><dt>Compensation unpaid</dt><dd>{currency(chosen.illustrative_delay_paise)}</dd></div></dl>
          <AgentNext agent={chosen.agent} chosen={chosen} />
          <p className="kicker happened">What happened</p>
          <ol className="timeline">{chosen.timeline.map((event, idx) => <li key={`${event.date}-${event.row}-${idx}`}>
            <time dateTime={event.date}>{displayDate(event.date)}</time><strong>{event.label}</strong><span>Evidence row {event.row}</span>
          </li>)}</ol>
          <p className="kicker happened">The case machine&rsquo;s record
            <span className={chosen.agent.chain.verifies ? 'chip ok' : 'chip bad'}>
              {chosen.agent.chain.verifies ? 'chain verifies' : 'chain broken'}
            </span></p>
          <ol className="timeline machine">{chosen.agent.chain.entries.map(entry => <li key={entry.index}>
            <time dateTime={entry.at}>{displayDate(entry.at)}</time>
            <strong>{words(entry.event)}</strong>
            <span>{entry.actor} &rarr; {words(entry.state)}</span>
          </li>)}</ol>
          <p className="footnote">The case machine accepted these events and nothing else: each
            one carries a digest of the event before it, so the history above is not a summary
            written after the fact. Nothing here was sent.</p>
          <p className="footnote">The next review date is a demo target. The Ombudsman window is the
            date escalation becomes legal: it runs 30 days from the complaint, not from the reversal deadline.</p>
        </> : <p className="empty">Select a case to see its evidence and dates.</p>}
      </article>
    </section>
  </main>;
}
