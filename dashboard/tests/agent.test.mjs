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

test('a step the code replaced shows what the model said and why it was refused', async () => {
  const { replacedFor } = await import('../lib/agent.mjs');
  // the shape main described for the arm files: the model answered, code refused it, the stub
  // stood - and the row still reads "passed" because the case was decided correctly
  const row = {
    id: 'ack-promise-48-hours',
    decide: { expected: 'wait', got: 'wait', passed: true, events: [], applied: [], refused: [] },
    model_answers: [{ step: 'decide', answer: '{"action": "claim_settled", "reason": "the bank promised"}' }],
    rejections: [{ step: 'decide', code: 'action-not-allowed', detail: 'claim_settled is not allowed from awaiting_reply here' }],
    fallbacks: ['decide: the model chose an action this case does not allow; used the stub\'s answer'],
  };
  const replaced = replacedFor(row, 'decide');
  assert.equal(replaced.cause, 'action-not-allowed');
  assert.match(replaced.said, /claim_settled/);
  assert.match(replaced.detail, /not allowed/);
  // a step that was not replaced says nothing, and the page keeps its tick
  assert.equal(replacedFor(row, 'read'), null);
  // a fallback note alone still means the step was replaced: the note is the record of it
  assert.equal(replacedFor({ ...row, rejections: [] }, 'decide').cause, 'replaced');
  assert.equal(replacedFor({ ...row, rejections: [], fallbacks: [], model_answers: [] }, 'decide'), null);
});

test('every replaced step in the committed run is reported, not just the failed ones', async () => {
  const { loadRun, replacedFor } = await import('../lib/agent.mjs');
  const run = await loadRun();
  let replaced = 0;
  for (const row of run.rows) {
    for (const step of ['read', 'decide', 'draft']) {
      const one = replacedFor(row, step);
      if (!one) continue;
      replaced += 1;
      assert.ok(one.cause && one.detail, `${row.id} ${step} was replaced with no cause`);
    }
  }
  // the 31 December run had 21 transport replacements; the count is reported, not asserted to a
  // fixed number, because a later run will have a different one
  assert.ok(replaced > 0, 'the run should carry replacements to report');
});

test('a repeated replacement reason is spelled out once per reply and referenced after that', async () => {
  const { firstStepByReason } = await import('../lib/agent.mjs');
  const same = 'provider.free-limit: free usage limit reached';
  const row = {
    id: 'a',
    rejections: [{ step: 'read', code: 'transport', detail: same },
                 { step: 'decide', code: 'transport', detail: same },
                 { step: 'draft', code: 'transport', detail: 'connection refused' }],
    fallbacks: [], model_answers: [],
  };
  const first = firstStepByReason(row);
  assert.equal(first[`transport|${same}`], 'read', 'the full text belongs to the first step that has it');
  assert.equal(first['transport|connection refused'], 'draft', 'a different reason is its own first');
  // and the real run has one reply where read and decide carry the same paragraph
  const { loadRun } = await import('../lib/agent.mjs');
  const run = await loadRun();
  const twice = run.rows.find(r => firstStepByReason(r) &&
    Object.values(firstStepByReason(r)).length < Object.keys(firstStepByReason(r)).length + 1);
  assert.ok(twice, 'the run should contain a reply whose steps share a reason');
});

test('arm files are read when they exist, and nothing is invented when they do not', async () => {
  const { loadArms, validateArm } = await import('../lib/agent.mjs');
  const fs = await import('node:fs/promises');
  const os = await import('node:os');
  const path = await import('node:path');

  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'wapsi-arms-'));
  assert.deepEqual(await loadArms(dir), [], 'an empty directory yields no arms, not an error');

  const arm = {
    mode: 'decide-only', arm: 'rule', machine: { measured_at: '2027-01-02T05:40:00' },
    readers: {
      stub: { steps: { decide: { passed: 21, total: 21 } } },
      model: {
        reader: 'model:opencode:v2',
        steps: { decide: { passed: 20, total: 21 } },
        answered_by_model: { decide: 21 },
        rows: [{ id: 'ack-promise-48-hours', decide: { expected: 'wait', got: 'wait', passed: true },
                 model_answers: [{ step: 'decide', answer: '{"action":"claim_settled"}' }],
                 rejections: [{ step: 'decide', code: 'action-not-allowed', detail: 'not allowed' }] }],
      },
    },
  };
  await fs.writeFile(path.join(dir, 'reply_reader_eval-decide-only-rule-2027-01-02.json'),
    JSON.stringify(arm));
  const arms = await loadArms(dir);
  assert.equal(arms.length, 1);
  assert.equal(arms[0].arm, 'rule');
  assert.equal(arms[0].decided, 20);
  assert.equal(arms[0].answered, 21);
  assert.equal(arms[0].promiseRow.id, 'ack-promise-48-hours');
  assert.equal(arms[0].promiseRow.cause, 'action-not-allowed');

  // a file that claims an arm but carries no mode is refused rather than half-rendered
  assert.throws(() => validateArm({ ...arm, mode: undefined }), /decide-only/);
  // and the production full-run file, which has no mode, is not mistaken for an arm
  assert.throws(() => validateArm({ readers: { model: {} } }), /decide-only/);
});

test('an arm answer is read as the action it names, and prose is not forced into one', async () => {
  const { actionIn } = await import('../lib/agent.mjs');
  assert.equal(actionIn('{"action": "claim_settled", "reason": "x"}'), 'claim_settled');
  assert.equal(actionIn('Sure! Here is the JSON:\n{"action":"wait"}'), 'wait');
  assert.equal(actionIn('I would escalate this one.'), '');
  assert.equal(actionIn(''), '');
});

test('the four arms sort in the order they were designed', async () => {
  const { loadArms } = await import('../lib/agent.mjs');
  const fs = await import('node:fs/promises');
  const os = await import('node:os');
  const path = await import('node:path');
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 'wapsi-arm-order-'));
  const arm = name => ({
    mode: 'decide-only', arm: name, machine: { measured_at: '2027-01-02T05:40:00' },
    readers: { stub: { steps: { decide: { passed: 21, total: 21 } } },
      model: { reader: 'model:opencode:v2', steps: { decide: { passed: 20, total: 21 } },
        answered_by_model: { decide: 21 }, rows: [] } },
  });
  // written out of order on purpose
  for (const name of ['rule-split', 'rule', 'baseline', 'rule-and-promise']) {
    await fs.writeFile(path.join(dir, `reply_reader_eval-decide-only-${name}-2027-01-02.json`),
      JSON.stringify(arm(name)));
  }
  assert.deepEqual((await loadArms(dir)).map(a => a.arm),
    ['baseline', 'rule', 'rule-and-promise', 'rule-split']);
});
