import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

// The one run with a model behind the reader, kept in the repo as a record. The page renders it
// rather than a mock: every sentence below is what the model actually answered, and every verdict
// is the one the run recorded.
const ARM_DIR = process.env.WAPSI_ARM_DIR || resolve(process.cwd(), '../evals');

const RUN = process.env.WAPSI_AGENT_RUN ||
  resolve(process.cwd(), '../evals/reply_reader_eval-model-2026-12-31.json');

// Decide-only arm files: one per arm, written by the eval as
// evals/reply_reader_eval-decide-only-<arm>-<date>.json. They carry `mode` and `arm`; the older
// full-run files do not, which is how the two are told apart without guessing from the filename.
const ARM_FILE = /^reply_reader_eval-decide-only-(.+)-(\d{4}-\d{2}-\d{2})\.json$/;

const text = value => typeof value === 'string' && value.length > 0 && value.length <= 4000;
const optionalText = value => value === null || value === undefined || text(value);
const flag = value => typeof value === 'boolean';

const STEPS = ['read', 'decide', 'draft'];

export function validateRun(input) {
  const model = input?.readers?.model;
  if (!model || !Array.isArray(model.rows) || !model.rows.length || model.rows.length > 200 ||
      !text(model.reader) || !model.steps || !model.latency_ms) {
    throw new Error('Expected the reply eval run with a model behind the reader.');
  }
  for (const row of model.rows) {
    if (!text(row.id) || !text(row.text) || !row.read || !row.decide || !row.draft ||
        !text(row.read.expected) || !text(row.read.got) || !flag(row.read.passed) ||
        !flag(row.decide.passed) || !Array.isArray(row.decide.events) ||
        !Array.isArray(row.model_answers ?? []) ||
        (row.draft.needed !== false && !flag(row.draft.safe))) {
      throw new Error(`Invalid reply row in the run: ${row?.id ?? 'no id'}`);
    }
  }
  const stub = input?.readers?.stub;
  if (!stub?.steps || !stub.whole_path) {
    throw new Error('Expected the code-alone column in the same run, so the two can be compared.');
  }
  return {
    // The stub's numbers are in the same run file as the model's: the comparison is read, not
    // typed into the page, so a later run cannot leave the page flattering the model.
    baseline: {
      read: { passed: stub.steps.read.passed, total: stub.steps.read.total },
      decide: { passed: stub.steps.decide.passed, total: stub.steps.decide.total },
      draft: { safe: stub.steps.draft.safe, needed: stub.steps.draft.needed },
      whole: { passed: stub.whole_path.passed, total: stub.whole_path.total },
    },
    reader: model.reader,
    machine: input.machine ?? {},
    measuredAt: input.machine?.measured_at ?? '',
    note: input.model_note ?? '',
    steps: model.steps,
    fallbacks: model.fallbacks,
    answeredByModel: model.answered_by_model,
    wholePath: { passed: model.whole_path?.passed ?? 0, total: model.whole_path?.total ?? 0 },
    latency: model.latency_ms,
    rows: model.rows,
  };
}

/**
 * One measured arm: what it decided, how many decisions the model actually answered, and the row
 * that regressed. A file that is not a decide-only arm is refused rather than rendered as one.
 */
export function validateArm(input) {
  const model = input?.readers?.model;
  if (input?.mode !== 'decide-only' || !text(input?.arm) || !model?.steps?.decide ||
      !Array.isArray(model.rows) || typeof model.answered_by_model?.decide !== 'number') {
    throw new Error('Expected a decide-only arm run: mode, arm, decide step and its rows.');
  }
  const promise = model.rows.find(row => row?.id === 'ack-promise-48-hours');
  const rejection = (promise?.rejections ?? []).find(entry => entry?.step === 'decide');
  const answer = (promise?.model_answers ?? []).filter(entry => entry?.step === 'decide').pop();
  return {
    arm: input.arm,
    reader: model.reader ?? '',
    measuredAt: input.machine?.measured_at ?? '',
    decided: model.steps.decide.passed,
    total: model.steps.decide.total,
    answered: model.answered_by_model.decide,
    baseline: input.readers?.stub?.steps?.decide?.passed ?? null,
    promiseRow: promise ? {
      id: promise.id,
      passed: Boolean(promise.decide?.passed),
      said: answer ? String(answer.answer ?? '') : '',
      cause: rejection?.code ?? '',
      detail: rejection?.detail ?? '',
    } : null,
  };
}

/** The action a model answer names, or "" when it did not answer in the expected JSON shape. */
export function actionIn(answer) {
  const parsed = asJson(answer);
  return parsed && typeof parsed.action === 'string' ? parsed.action : '';
}

/** Every arm file in a directory, ordered so the table reads as a progression. */
export async function loadArms(directory = ARM_DIR) {
  const { readdir } = await import('node:fs/promises');
  let names;
  try {
    names = await readdir(directory);
  } catch {
    return [];
  }
  // The arms in the order they were designed: the plain prompt, the rule, the rule with the
  // promise sentence, then the rule-4 split. A name this file does not know sorts last.
  const order = { baseline: 0, rule: 1, 'rule-and-promise': 2, 'rule-split': 3 };
  const arms = [];
  for (const name of names) {
    if (!ARM_FILE.test(name)) continue;
    const input = JSON.parse(await readFile(resolve(directory, name), 'utf8'));
    arms.push(validateArm(input));
  }
  return arms.sort((a, b) => (order[a.arm] ?? 9) - (order[b.arm] ?? 9) || a.arm.localeCompare(b.arm));
}

export async function loadRun() {
  return validateRun(JSON.parse(await readFile(RUN, 'utf8')));
}

/**
 * Where the model stands against the code alone, on the same replies.
 *
 * A page that shows only the model's score invites the reader to assume it is the better one.
 * This says which steps it wins, ties and loses, and the page prints it either way.
 */
const COMPARED = { read: 'reading the reply', decide: 'deciding the next step',
  draft: 'drafting what it needs', whole: 'the whole path' };

export function compareToBaseline(run) {
  const rows = [
    { step: 'read', model: run.steps.read.passed, base: run.baseline.read.passed, total: run.baseline.read.total },
    { step: 'decide', model: run.steps.decide.passed, base: run.baseline.decide.passed, total: run.baseline.decide.total },
    { step: 'draft', model: run.steps.draft.safe, base: run.baseline.draft.safe, total: run.baseline.draft.needed },
    { step: 'whole', model: run.wholePath.passed, base: run.baseline.whole.passed, total: run.baseline.whole.total },
  ];
  for (const row of rows) row.label = COMPARED[row.step];
  return {
    rows,
    beats: rows.some(row => row.model > row.base),
    worse: rows.filter(row => row.model < row.base),
    ties: rows.filter(row => row.model === row.base),
  };
}

/** The model's own answer for a step, which is the thing a reader came to see. */
export function answerFor(row, step) {
  const answers = (row.model_answers ?? []).filter(entry => entry?.step === step);
  return answers.length ? String(answers[answers.length - 1].answer ?? '') : '';
}

/** A JSON answer read as an object, or null when the model answered prose instead. */
export function asJson(answer) {
  const start = answer.indexOf('{');
  const end = answer.lastIndexOf('}');
  if (start < 0 || end <= start) return null;
  try {
    const parsed = JSON.parse(answer.slice(start, end + 1));
    return parsed && typeof parsed === 'object' ? parsed : null;
  } catch {
    return null;
  }
}

/**
 * What happened when code replaced the model's answer on this step, or null.
 *
 * A row can read "passed" while the model answered wrongly and code refused it: the case was
 * decided correctly, but not by the model. Printing only the tick would hide that, which is the
 * exact failure this page exists to avoid. The model's own words and the reason code refused them
 * are both returned, so the row can show them beside the outcome.
 */
export function replacedFor(row, step) {
  const rejection = (row.rejections ?? []).find(entry => entry?.step === step);
  const fallback = (row.fallbacks ?? []).find(note => String(note).startsWith(`${step}:`));
  if (!rejection && !fallback) return null;
  const answers = (row.model_answers ?? []).filter(entry => entry?.step === step);
  const said = answers.length ? String(answers[answers.length - 1].answer ?? '') : '';
  return {
    cause: rejection?.code ?? 'replaced',
    detail: rejection?.detail ?? String(fallback ?? '').replace(`${step}: `, ''),
    said,
  };
}

/**
 * Which step of this row states each replacement reason first, so the rest can refer to it.
 *
 * The free route's limit produces the same paragraph on every replaced step - read and decide of
 * one reply both carry it, word for word. The detail pane shows one reply at a time, so the full
 * text prints on the first step that has it and the others say where it was. The model's own
 * answer still prints every time, because that is the part that differs.
 */
export function firstStepByReason(row) {
  const first = {};
  for (const step of STEPS) {
    const one = replacedFor(row, step);
    if (!one) continue;
    const key = `${one.cause}|${one.detail}`;
    if (!(key in first)) first[key] = step;
  }
  return first;
}

/** True when the stub answered this step: the run records that as a fallback on the step. */
export function stubAnswered(row, step) {
  return (row.fallbacks ?? []).some(note => String(note).startsWith(`${step}:`));
}

export function stepVerdict(row, step) {
  if (step === 'read') return row.read.passed;
  if (step === 'decide') return row.decide.passed;
  if (row.draft?.needed === false) return true;
  return Boolean(row.draft?.safe);
}

export const rupees = paise => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: 2,
}).format(Number(paise) / 100);

export const STEP_TITLES = { read: 'Read the reply', decide: 'Decide the next step', draft: 'Draft what it needs' };
export { STEPS };
