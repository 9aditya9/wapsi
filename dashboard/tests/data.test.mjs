import test from 'node:test';
import assert from 'node:assert/strict';
import { agentBadge, checkpointLabel, loadDataset, queueOrder, validateDataset, currency, displayDate } from '../lib/data.mjs';

test('binds displayed data to the synthetic evaluation cases', async () => {
  const data = await loadDataset();
  assert.equal(data.synthetic, true);
  assert.equal(data.totals.found_paise, 121677);
  assert.equal(data.totals.recovered_paise, 21600);
  assert.equal(data.totals.delay_paise, 1020000);
  assert.equal(data.totals.open_cases, 25);
  assert.equal(currency(data.totals.recovered_paise), '₹216.00');
  assert.equal(displayDate('2026-11-13'), '13 Nov 2026');
  assert.throws(() => validateDataset({ ...data, synthetic: false }));
  assert.throws(() => validateDataset({ ...data, totals: { ...data.totals, open_cases: 99 } }));
});

test('prints the checkpoint date only when it differs from the window close', () => {
  const onWindowClose = { date: '2026-12-01', what: 'Escalate to the Ombudsman if no reply has arrived by this date' };
  const later = { date: '2026-12-10', what: 'Escalate to the Ombudsman, then follow up in writing' };
  // The row above already carries the window close, so the same date must not print a second time.
  assert.equal(checkpointLabel(onWindowClose, '2026-12-01'), onWindowClose.what);
  assert.doesNotMatch(checkpointLabel(onWindowClose, '2026-12-01'), /2026/);
  // A checkpoint on any other date has no row above it, so it has to carry its own date.
  assert.equal(checkpointLabel(later, '2026-12-01'), '10 Dec 2026 - Escalate to the Ombudsman, then follow up in writing');
  assert.equal(checkpointLabel(null, '2026-12-01'), 'settled, nothing due');
});

test('a reply branch the page cannot place is refused, and the real export carries three', async () => {
  const data = await loadDataset();
  const withBranches = data.cases.find(c => c.agent?.replies?.length);
  assert.ok(withBranches, 'the export should carry the reply half of the loop');
  const branches = withBranches.agent.replies;
  assert.equal(branches.length, 3);
  // the page says these decisions come from the case's own clock, so the export has to show a
  // reply that moves the case and one that does not
  assert.equal(branches.find(b => b.label === 'rejected').action, 'escalate');
  assert.ok(branches.some(b => b.action === 'wait' || b.action === 'ask_user'));
  const broken = structuredClone(withBranches);
  delete broken.agent.replies[0].state_after;
  assert.throws(() => validateDataset({
    ...data, cases: data.cases.map(c => (c.id === broken.id ? broken : c)),
  }), /reply branch/);
});

test('the day the waiting ends is carried, and a strip that claims no move is refused', async () => {
  const data = await loadDataset();
  const waiting = data.cases.filter(c => c.agent?.action === 'wait');
  assert.ok(waiting.length, 'the export should have cases still inside their window');
  for (const row of waiting) {
    assert.ok(row.agent.then, `${row.id} says nothing about the day it stops waiting`);
    assert.notEqual(row.agent.then.state_after, row.agent.state);
  }
  const broken = structuredClone(waiting[0]);
  broken.agent.then.state_after = broken.agent.state;
  assert.throws(() => validateDataset({
    ...data, cases: data.cases.map(c => (c.id === broken.id ? broken : c)),
  }), /next-step date/);
});

test('the queue says which cases the agent is already filing', async () => {
  const { agentBadge } = await import('../lib/data.mjs');
  assert.deepEqual(agentBadge({ action: 'escalate' }), { label: 'filing now', tone: 'urgent' });
  assert.equal(agentBadge({ action: 'wait' }), null, 'a date on every row says nothing');
  assert.deepEqual(agentBadge({ action: 'person_review' }), { label: 'needs a person', tone: 'quiet' });
  assert.equal(agentBadge(null), null);
  // and the real export has exactly one case the queue should mark
  const data = await loadDataset();
  const marked = data.cases.filter(c => agentBadge(c.agent)?.label === 'filing now');
  assert.equal(marked.length, 1);
});

test('the queue puts the case being filed at the top', async () => {
  const rows = [
    { id: 'b', next_review: '2026-11-14', agent: { action: 'wait' } },
    { id: 'c', next_review: '2026-11-14', agent: { action: 'person_review' } },
    { id: 'a', next_review: '2026-11-14', agent: { action: 'escalate' } },
    { id: 'd', next_review: '2026-11-12', agent: { action: 'wait' } },
  ];
  assert.deepEqual(queueOrder(rows).map(row => row.id), ['a', 'c', 'd', 'b']);
  assert.deepEqual(rows.map(row => row.id), ['b', 'c', 'a', 'd'], 'the input is not mutated');
  // and the real export leads with the filing case
  const data = await loadDataset();
  assert.equal(queueOrder(data.cases.filter(c => c.open))[0].agent.action, 'escalate');
});

test('every open case carries a chain that verifies, and a malformed chain is refused', async () => {
  const data = await loadDataset();
  const open = data.cases.filter(c => c.open);
  assert.ok(open.length);
  for (const row of open) {
    assert.equal(row.agent.chain.verifies, true, `${row.id} carries a chain that does not verify`);
    assert.ok(row.agent.chain.entries.length >= 4);
  }
  const broken = structuredClone(open[0]);
  broken.agent.chain.entries[1].index = 7;
  assert.throws(() => validateDataset({
    ...data, cases: data.cases.map(c => (c.id === broken.id ? broken : c)),
  }), /case chain/);
});

test('a guard counter-example that claims to have passed is refused', async () => {
  const data = await loadDataset();
  const withDraft = data.cases.find(c => c.open && c.agent?.refusal);
  assert.ok(withDraft, 'the export should carry a counter-example per letter');
  assert.equal(withDraft.agent.refusal.passed, false);
  const broken = structuredClone(withDraft);
  broken.agent.refusal.passed = true;
  assert.throws(() => validateDataset({
    ...data, cases: data.cases.map(c => (c.id === broken.id ? broken : c)),
  }), /counter-example/);
});
