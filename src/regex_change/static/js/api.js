// Calls to the local HTTP API (docs/architecture/API.md). Every outcome is classified into a
// plain object; this module never throws for HTTP or network problems and never returns raw
// server text as anything but (length-capped) plain strings. Import-safe: no DOM access.
import { escapeControls } from './format.js';
import { capText } from './logic.js';
import { validateTrace } from './trace-logic.js';

const TIMEOUT_MS = 20000;
const RELATIONS = new Set(['equivalent', 'expanded', 'narrowed', 'changed']);

// Fixed, non-sensitive explanations. Server text is not shown for these statuses.
const FRIENDLY = new Map([
  [400, 'The local server refused the request. Reload the page from the address that regex-change serve printed.'],
  [403, 'The local server refused the request origin. Reload the page from the address that regex-change serve printed.'],
  [404, 'The server does not know this request. The page and the server may be different versions. Reload the page.'],
  [405, 'The server does not accept this kind of request. The page and the server may be different versions. Reload the page.'],
  [408, 'The request did not reach the server in time. Try again.'],
  [413, 'The request was too large for the server. Shorten the patterns and try again.'],
  [415, 'The server rejected the content type. The page and the server may be different versions. Reload the page.'],
  [500, 'The analysis failed unexpectedly on the server. Nothing was changed. Try again.'],
  [503, 'The server has too many open connections. Wait a moment and try again.'],
]);
const NETWORK = 'Could not reach the local server. Check that regex-change serve is still running, then try again.';
const TIMEOUT_COMPARE = 'The comparison took too long — try again.';
const TIMEOUT_EXPORT = 'The export took too long — try again.';
const TIMEOUT_TRACE = 'The trace took too long — try again.';
const UNEXPECTED = 'The server answered with something this page does not understand. Reload the page and try again.';
const UNKNOWN_STATUS = 'The server answered in a way this page did not expect. Try again.';

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);
const isCount = (value) => value === null || (Number.isInteger(value) && value >= 0);
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);

function parseJson(text) {
  try {
    return JSON.parse(text);
  } catch (err) {
    return undefined;
  }
}

function witnessOk(w) {
  if (!isObject(w) || typeof w.complete !== 'boolean') return false;
  if (w.witness === null) return true;
  // The server never attaches a witness to an incomplete direction, so that shape is rejected.
  return typeof w.witness === 'string' && w.complete === true;
}

function sideMetricsOk(m) {
  return isObject(m) && isCount(m.nfa_states) && isCount(m.dfa_states) && isCount(m.minimized_states);
}

// Relation and booleans a COMPLETE report must carry (mirrors analysis/report.py `_derive`).
function derive(added, removed) {
  const addedEmpty = added.witness === null;
  const removedEmpty = removed.witness === null;
  let relation = 'changed';
  if (addedEmpty && removedEmpty) relation = 'equivalent';
  else if (removedEmpty) relation = 'expanded';
  else if (addedEmpty) relation = 'narrowed';
  return { relation, equivalent: addedEmpty && removedEmpty, old_subset_new: removedEmpty, new_subset_old: addedEmpty };
}

// Accept only a report that obeys the server invariants; anything else is "unexpected" and is
// never rendered as a verdict.
export function validateReport(report) {
  if (!isObject(report)) return false;
  if (!hasOwn(report, 'reason') || !witnessOk(report.added) || !witnessOk(report.removed)) return false;
  const m = report.metrics;
  if (!isObject(m) || !sideMetricsOk(m.old) || !sideMetricsOk(m.new)) return false;
  if (!Number.isInteger(m.visited_pairs) || m.visited_pairs < 0 || typeof m.partial !== 'boolean') return false;
  if (report.status === 'COMPLETE') {
    if (!report.added.complete || !report.removed.complete) return false;
    if (report.reason !== null || m.partial !== false) return false;
    if (typeof report.relation !== 'string' || !RELATIONS.has(report.relation)) return false;
    const expected = derive(report.added, report.removed);
    return (
      report.relation === expected.relation &&
      report.equivalent === expected.equivalent &&
      report.old_subset_new === expected.old_subset_new &&
      report.new_subset_old === expected.new_subset_old
    );
  }
  if (report.status === 'INCONCLUSIVE') {
    if (report.relation !== null || report.equivalent !== null) return false;
    if (report.old_subset_new !== null || report.new_subset_old !== null) return false;
    return typeof report.reason === 'string' && report.reason.length > 0 && m.partial === true;
  }
  return false;
}

export function cleanDiagnostics(list) {
  if (!Array.isArray(list)) return [];
  const clean = [];
  for (const item of list) {
    if (!isObject(item) || typeof item.message !== 'string') continue;
    const side = item.side === 'old' || item.side === 'new' ? item.side : null;
    const spanOk = Number.isInteger(item.start) && Number.isInteger(item.end) && item.start >= 0 && item.end >= item.start;
    clean.push({
      code: typeof item.code === 'string' ? capText(item.code, 80) : '',
      message: capText(escapeControls(item.message)),
      side,
      start: spanOk ? item.start : 0,
      end: spanOk ? item.end : 0,
      hasSpan: spanOk && side !== null,
    });
  }
  return clean;
}

// Resolves to {response, text} or {failure: 'timeout' | 'network'}.
async function send(url, options) {
  const controller = new AbortController();
  let timedOut = false;
  const timer = globalThis.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, TIMEOUT_MS);
  try {
    const response = await fetch(url, {
      ...options,
      cache: 'no-store',
      credentials: 'same-origin',
      signal: controller.signal,
    });
    const text = await response.text();
    return { response, text };
  } catch (err) {
    return { failure: timedOut ? 'timeout' : 'network' };
  } finally {
    globalThis.clearTimeout(timer);
  }
}

function postJson(url, payload) {
  return send(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
}

function failed(answer, timeoutText) {
  if (answer.failure === 'timeout') return { kind: 'timeout', message: timeoutText };
  return { kind: 'network', message: NETWORK };
}

// Shared mapping of non-200 answers.
function classifyFailure(answer) {
  const { response, text } = answer;
  const status = response.status;
  if (status === 429) return { kind: 'busy' };
  if (status === 422) {
    const body = parseJson(text);
    const diagnostics = isObject(body) && body.status === 'INVALID' ? cleanDiagnostics(body.diagnostics) : [];
    if (diagnostics.length === 0) return { kind: 'error', status, message: UNEXPECTED };
    const pattern = diagnostics.filter((d) => d.side !== null);
    if (pattern.length === 0) return { kind: 'request-error', status, diagnostics };
    return { kind: 'invalid', status, diagnostics: pattern };
  }
  return { kind: 'error', status, message: FRIENDLY.get(status) || UNKNOWN_STATUS };
}

export async function compare(old, next) {
  const answer = await postJson('/api/compare', { old, new: next });
  if (answer.failure) return failed(answer, TIMEOUT_COMPARE);
  if (answer.response.status !== 200) return classifyFailure(answer);
  const report = parseJson(answer.text);
  if (!validateReport(report)) return { kind: 'error', status: 200, message: UNEXPECTED };
  return { kind: 'report', raw: answer.text, report };
}

// Returns {kind:'cases', text} only for a real attachment; an inconclusive report is not saved.
export async function exportCases(old, next) {
  const answer = await postJson('/api/export', { old, new: next });
  if (answer.failure) return failed(answer, TIMEOUT_EXPORT);
  if (answer.response.status !== 200) return classifyFailure(answer);
  const disposition = answer.response.headers.get('content-disposition') || '';
  if (/^\s*attachment\b/i.test(disposition)) {
    const bundle = parseJson(answer.text);
    if (!isObject(bundle) || !Array.isArray(bundle.cases)) return { kind: 'error', status: 200, message: UNEXPECTED };
    return { kind: 'cases', text: answer.text };
  }
  const report = parseJson(answer.text);
  if (isObject(report) && report.status === 'INCONCLUSIVE') return { kind: 'not-exportable' };
  return { kind: 'error', status: 200, message: UNEXPECTED };
}

// One pattern, one input. Resolves to {kind:'trace', trace} (a validated COMPLETE or INCONCLUSIVE
// answer), {kind:'bad-input', code, start}, {kind:'bad-pattern'}, or the shared failure kinds.
export async function trace(pattern, input) {
  const answer = await postJson('/api/trace', { pattern, input });
  if (answer.failure) return failed(answer, TIMEOUT_TRACE);
  if (answer.response.status === 422) {
    const body = parseJson(answer.text);
    const list = isObject(body) && body.status === 'INVALID' && Array.isArray(body.diagnostics) ? body.diagnostics.filter(isObject) : [];
    const bad = list.find((d) => d.side === 'input');
    if (bad) {
      const start = Number.isInteger(bad.start) && bad.start >= 0 ? bad.start : 0;
      return { kind: 'bad-input', code: typeof bad.code === 'string' ? bad.code : '', start };
    }
    if (list.some((d) => d.side === 'pattern')) return { kind: 'bad-pattern' };
  }
  if (answer.response.status !== 200) return classifyFailure(answer);
  const body = parseJson(answer.text);
  if (!validateTrace(body, input)) return { kind: 'error', status: 200, message: UNEXPECTED };
  return { kind: 'trace', trace: body };
}

export async function getDialect() {
  const answer = await send('/api/dialect', { method: 'GET' });
  if (answer.failure || answer.response.status !== 200) return null;
  const body = parseJson(answer.text);
  if (!isObject(body) || typeof body.dialect !== 'string' || !isObject(body.limits)) return null;
  return body;
}
