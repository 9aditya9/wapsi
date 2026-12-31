import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';

const kinds = new Set(['delayed_upi', 'duplicate_debit', 'fee_mismatch', 'unwanted_autopay']);
const actions = new Set(['wait', 'escalate', 'ask_user', 'claim_settled', 'read_by_person']);
const label = value => typeof value === 'string' && value.length > 0 && value.length <= 40;
const strings = value => Array.isArray(value) && value.length <= 12 &&
  value.every(item => typeof item === 'string' && item.length > 0 && item.length <= 60);
const dateLike = value => typeof value === 'string' && /^\d{4}-\d\d-\d\d$/.test(value);
const money = value => Number.isSafeInteger(value) && value >= 0;
const boundedText = value => typeof value === 'string' && value.length > 0 && value.length <= 500;

export function validateDataset(input) {
  if (!input || input.schema_version !== 1 || input.synthetic !== true || !dateLike(input.as_of) ||
      !Array.isArray(input.cases) || input.cases.length > 1000) {
    throw new Error('Expected the Wapsi synthetic evidence export.');
  }
  const found = new Set();
  const totals = { found_paise: 0, recovered_paise: 0, delay_paise: 0, open_cases: 0 };
  for (const row of input.cases) {
    if (!row || !boundedText(row.id) || found.has(row.id) || !kinds.has(row.kind) || typeof row.open !== 'boolean' ||
        !money(row.found_paise) || !money(row.recovered_paise) || row.recovered_paise > row.found_paise ||
        !money(row.illustrative_delay_paise) ||
        !boundedText(row.rule) || !boundedText(row.summary) ||
        !(row.reversal_deadline === null || dateLike(row.reversal_deadline)) ||
        !dateLike(row.complaint_deadline) ||
        !(row.next_checkpoint === null ||
          (row.next_checkpoint && dateLike(row.next_checkpoint.date) && boundedText(row.next_checkpoint.what))) ||
        !(row.open ? dateLike(row.next_review) : row.next_review === null) ||
        !Array.isArray(row.timeline) || row.timeline.length === 0 || row.timeline.length > 80 ||
        row.timeline.some(event => !event || !dateLike(event.date) || !boundedText(event.label) || !boundedText(event.row))) {
      throw new Error('Invalid case in the synthetic evidence export.');
    }
    const agent = row.agent;
    if (agent !== null && agent !== undefined) {
      // The agent block is computed by the same code the CLI runs; the page refuses a shape it
      // cannot render rather than showing half of one.
      if (!['wait', 'escalate', 'person_review'].includes(agent.action) ||
          !dateLike(agent.waiting_until) || !boundedText(agent.reason) ||
          !(agent.draft === null ||
            (boundedText(agent.draft.text) && typeof agent.draft.safe === 'boolean' &&
             [agent.draft.figures_traced, agent.draft.citations_resolved, agent.draft.states_owed_figure]
               .every(value => typeof value === 'boolean') &&
             (agent.draft.no_compensation_claimed === undefined ||
              typeof agent.draft.no_compensation_claimed === 'boolean')))) {
        throw new Error(`Invalid agent view in the synthetic evidence export: ${row.id}`);
      }
      // The guard shown failing on this letter. A refusal that could not be produced would be
      // a sentence, not a check, so the shape is enforced and the page renders the guard's own
      // failure text rather than one it wrote.
      const refusal = agent?.refusal;
      if (refusal !== undefined &&
          (!refusal || typeof refusal.passed !== 'boolean' || refusal.passed === true ||
           !boundedText(refusal.failure) || !boundedText(refusal.sentence) ||
           !boundedText(refusal.text) || refusal.text.length > 4000)) {
        throw new Error(`Invalid guard counter-example in the synthetic evidence export: ${row.id}`);
      }
      // The case machine's own record. A chain that does not verify is rendered as broken
      // rather than refused: hiding it would be the page pretending the history is clean.
      const chain = agent?.chain;
      if (chain !== undefined &&
          (!chain || typeof chain.verifies !== 'boolean' || !Array.isArray(chain.entries) ||
           chain.entries.length > 40 ||
           chain.entries.some((entry, position) => !entry || entry.index !== position ||
             !label(entry.event) || !label(entry.actor) || !label(entry.state) ||
             !dateLike(entry.at)))) {
        throw new Error(`Invalid case chain in the synthetic evidence export: ${row.id}`);
      }
      // The day the waiting ends: a case that says it will move has to say where to, and the
      // page refuses a shape it cannot place rather than drawing a half strip.
      const then = agent?.then;
      if (then !== undefined && then !== null &&
          (!dateLike(then.on) || !actions.has(then.action) || !label(then.state_before) ||
           !label(then.state_after) || !boundedText(then.reason) ||
           then.state_after === then.state_before)) {
        throw new Error(`Invalid next-step date in the synthetic evidence export: ${row.id}`);
      }
      // The reply half of the loop. A branch the page cannot fully render is refused here rather
      // than drawn half-way: a reader has to see where the case lands, not just what it read.
      const branches = agent?.replies;
      if (branches !== undefined && (!Array.isArray(branches) || branches.length > 5 ||
          branches.some(branch => !branch || !label(branch.reply_id) || !boundedText(branch.reply) ||
            !label(branch.label) || typeof branch.quote !== 'string' || !actions.has(branch.action) ||
            !boundedText(branch.reason) || !strings(branch.events) || !strings(branch.refused) ||
            !label(branch.state_before) || !label(branch.state_after) ||
            !(branch.draft === null ||
              (boundedText(branch.draft.text) && label(branch.draft.kind) &&
               typeof branch.draft.safe === 'boolean' &&
               [branch.draft.figures_traced, branch.draft.citations_resolved,
                branch.draft.states_owed_figure].every(value => typeof value === 'boolean') &&
               (branch.draft.no_compensation_claimed === undefined ||
                typeof branch.draft.no_compensation_claimed === 'boolean')))))) {
        throw new Error(`Invalid reply branch in the synthetic evidence export: ${row.id}`);
      }
    }
    found.add(row.id);
    totals.found_paise += row.found_paise;
    totals.recovered_paise += row.recovered_paise;
    totals.delay_paise += row.illustrative_delay_paise;
    totals.open_cases += Number(row.open);
  }
  if (!money(totals.found_paise) || !money(totals.recovered_paise) || !money(totals.delay_paise) || !input.totals ||
      Object.keys(totals).some(key => totals[key] !== input.totals[key])) {
    throw new Error('Export totals do not match the displayed cases.');
  }
  return { ...input, totals };
}

export async function loadDataset() {
  const path = process.env.WAPSI_DATASET || resolve(process.cwd(), '../evals/dashboard.json');
  return validateDataset(JSON.parse(await readFile(path, 'utf8')));
}

/**
 * What a queue row should say about the agent, so a reader can tell at a glance which cases are
 * already being filed rather than clicked into one at a time. A waiting case gets nothing: every
 * row would carry the same word and the review date beside it already says the date.
 */
export function agentBadge(agent) {
  if (!agent) return null;
  if (agent.action === 'escalate') return { label: 'filing now', tone: 'urgent' };
  if (agent.action === 'wait') return null;
  return { label: 'needs a person', tone: 'quiet' };
}

/**
 * The queue is read top-down, so the row the agent is filing comes first, then anything that
 * needs a person, then the waits by their next review. Without this the one case that is moving
 * sat below the fold in a list sorted by id, which made the badge pointless.
 */
export function queueOrder(cases) {
  const rank = agent => (agent?.action === 'escalate' ? 0 : agent?.action === 'person_review' ? 1 : 2);
  return [...cases].sort((a, b) => rank(a.agent) - rank(b.agent) ||
    String(a.next_review ?? '').localeCompare(String(b.next_review ?? '')) || a.id.localeCompare(b.id));
}

export const currency = paise => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', minimumFractionDigits: 2,
}).format(paise / 100);

export function checkpointLabel(checkpoint, complaintDeadline) {
  if (!checkpoint) return 'settled, nothing due';
  return checkpoint.date === complaintDeadline
    ? checkpoint.what
    : `${displayDate(checkpoint.date)} - ${checkpoint.what}`;
}

export function displayDate(value) {
  return value ? new Intl.DateTimeFormat('en-IN', {
    timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric',
  }).format(new Date(`${value}T12:00:00Z`)) : 'Not set';
}
