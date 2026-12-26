import Link from 'next/link';
import { currency, displayDate, loadDataset } from '../lib/data.mjs';

export const dynamic = 'force-dynamic';
const labels = {
  delayed_upi: 'Delayed UPI reversal', duplicate_debit: 'Possible duplicate debit',
  fee_mismatch: 'Possible tariff mismatch', unwanted_autopay: 'Unwanted autopay',
};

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
  const visible = data.cases.filter(item => showAll || item.open);
  const chosen = visible.find(item => item.id === params.case) || visible[0];
  return <main className="frame">
    <header className="hero">
      <div><p className="kicker">Payment evidence</p><h1>Wapsi</h1><p>See what was flagged, what reversed, and what to check next.</p></div>
      <div className="badge">Synthetic demo · {displayDate(data.as_of)}</div>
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
            <span><b>{labels[item.kind]}</b><small>{item.id}</small></span>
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
            <div><dt>Next checkpoint</dt><dd>{chosen.next_checkpoint
              ? (chosen.next_checkpoint.date === chosen.complaint_deadline
                ? chosen.next_checkpoint.what
                : `${displayDate(chosen.next_checkpoint.date)} - ${chosen.next_checkpoint.what}`)
              : 'settled, nothing due'}</dd></div>
            <div><dt>Compensation unpaid</dt><dd>{currency(chosen.illustrative_delay_paise)}</dd></div></dl>
          <ol className="timeline">{chosen.timeline.map((event, idx) => <li key={`${event.date}-${event.row}-${idx}`}>
            <time dateTime={event.date}>{displayDate(event.date)}</time><strong>{event.label}</strong><span>Evidence row {event.row}</span>
          </li>)}</ol>
          <p className="footnote">The next review date is a demo target. The Ombudsman window is the
            date escalation becomes legal: it runs 30 days from the complaint, not from the reversal deadline.</p>
        </> : <p className="empty">Select a case to see its evidence and dates.</p>}
      </article>
    </section>
  </main>;
}
