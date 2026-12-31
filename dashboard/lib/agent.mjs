import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

// The one run with a model behind the reader, kept in the repo as a record. The page renders it
// rather than a mock: every sentence below is what the model actually answered, and every verdict
// is the one the run recorded.
const RUN = process.env.WAPSI_AGENT_RUN ||
  resolve(process.cwd(), '../evals/reply_reader_eval-model-2026-12-31.json');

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
  return {
    reader: model.reader,
    machine: input.machine ?? {},
    measuredAt: input.machine?.measured_at ?? '',
    note: input.model_note ?? '',
    steps: model.steps,
    fallbacks: model.fallbacks,
    answeredByModel: model.answered_by_model,
    latency: model.latency_ms,
    rows: model.rows,
  };
}

export async function loadRun() {
  return validateRun(JSON.parse(await readFile(RUN, 'utf8')));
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
