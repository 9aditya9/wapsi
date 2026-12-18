import test from 'node:test';
import assert from 'node:assert/strict';
import { loadDataset, validateDataset, currency, displayDate } from '../lib/data.mjs';

test('binds displayed data to the synthetic evaluation cases', async () => {
  const data = await loadDataset();
  assert.equal(data.synthetic, true);
  assert.equal(data.totals.found_paise, 113877);
  assert.equal(data.totals.recovered_paise, 21600);
  assert.equal(data.totals.delay_paise, 460000);
  assert.equal(data.totals.open_cases, 24);
  assert.equal(currency(data.totals.recovered_paise), '₹216.00');
  assert.equal(displayDate('2026-11-13'), '13 Nov 2026');
  assert.throws(() => validateDataset({ ...data, synthetic: false }));
  assert.throws(() => validateDataset({ ...data, totals: { ...data.totals, open_cases: 99 } }));
});
