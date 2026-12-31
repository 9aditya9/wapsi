import test from 'node:test';
import assert from 'node:assert/strict';
import { checkpointLabel, loadDataset, validateDataset, currency, displayDate } from '../lib/data.mjs';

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
