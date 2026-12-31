import assert from 'node:assert/strict';
import { test } from 'node:test';
import { answerFor, asJson, loadRun, stepVerdict, stubAnswered, validateRun } from '../lib/agent.mjs';

const row = (over = {}) => ({
  id: 'reversal-started',
  text: 'The beneficiary bank has confirmed non-credit; we are initiating a reversal today.',
  read: { expected: 'refund_partial', got: 'refund_partial', passed: true },
  decide: { expected: 'claim_settled', got: 'escalate', passed: false, events: ['deadline_passed'], reason: 'x' },
  draft: { needed: false },
  fallbacks: [],
  model_answers: [{ step: 'read', answer: '{"kind": "refund_partial"}' }],
  ...over,
});

const run = (rows = [row()]) => ({
  machine: { measured_at: '2026-12-31T10:19:36+0530' },
  model_note: 'note',
  readers: {
    model: {
      reader: 'model:opencode:v2', rows, steps: { read: {}, decide: {}, draft: {} },
      latency_ms: { read: {}, decide: {}, draft: {} }, fallbacks: {}, answered_by_model: {},
    },
  },
});

test('the committed run loads and every row is usable', async () => {
  const loaded = await loadRun();
  assert.ok(loaded.rows.length > 0);
  assert.equal(loaded.reader, 'model:opencode:v2');
});

test('a run without rows is refused rather than rendered empty', () => {
  assert.throws(() => validateRun({ readers: { model: { reader: 'x', rows: [] } } }));
  assert.throws(() => validateRun({}));
});

test('a row missing its verdict is refused', () => {
  const broken = row();
  delete broken.decide.passed;
  assert.throws(() => validateRun(run([broken])), /Invalid reply row/);
});

test('a step the stub answered is named as such, and a step it did not is not', () => {
  const stubbed = row({ fallbacks: ['read: the model did not answer (TransportError); used the stub'] });
  assert.equal(stubAnswered(stubbed, 'read'), true);
  assert.equal(stubAnswered(stubbed, 'decide'), false);
});

test('a step that needs no draft is not a failure', () => {
  assert.equal(stepVerdict(row(), 'draft'), true);
  assert.equal(stepVerdict(row({ draft: { needed: true, safe: false } }), 'draft'), false);
});

test('the answer shown is the last one the model gave for that step', () => {
  const two = row({ model_answers: [{ step: 'draft', answer: 'first' }, { step: 'draft', answer: 'second' }] });
  assert.equal(answerFor(two, 'draft'), 'second');
  assert.equal(answerFor(two, 'read'), '');
});

test('a JSON answer is read as an object and prose is not', () => {
  assert.deepEqual(asJson('here: {"kind": "rejected"} done'), { kind: 'rejected' });
  assert.equal(asJson('no object here'), null);
  assert.equal(asJson('{"broken": '), null);
});

test('the page compares the model with the code alone, and does not flatter it', async () => {
  const { compareToBaseline, loadRun } = await import('../lib/agent.mjs');
  const run = await loadRun();
  // the same run file, read on both sides: the stub's numbers are in it, not typed into the page
  assert.deepEqual(run.baseline.read, { passed: 19, total: 21 });
  assert.deepEqual(run.baseline.decide, { passed: 21, total: 21 });
  assert.deepEqual(run.baseline.draft, { safe: 11, needed: 11 });
  assert.deepEqual(run.baseline.whole, { passed: 19, total: 21 });
  const verdict = compareToBaseline(run);
  assert.equal(verdict.beats, false, 'on this run the model does not beat the code on any step');
  assert.deepEqual(verdict.worse.map(row => row.step), ['decide', 'draft', 'whole']);
  assert.deepEqual(verdict.ties.map(row => row.step), ['read']);
  // every compared step needs a readable label: the page prints these, and "whole" has no entry
  // in STEP_TITLES, which crashed the page the first time this rendered
  for (const row of verdict.rows) assert.ok(row.label && !row.label.includes('_'), row.step);
});
