// Pure trace logic (no DOM, import-safe) so it can be tested with `node --test`.
//
// Three outcomes of one side are kept strictly apart: accepted (true), rejected (false) and
// inconclusive (null). A null is never "rejected": it means no trace result is claimed.

import { escapeControls, visible } from './format.js';
import { TRUNCATED, capText } from './logic.js';

export const TRACE_CAP = 200; // rows drawn before "Show all N steps"
export const DEFAULT_TRACE_LIMIT = 4096;
// Largest state id accepted from the server. The DFA state limit is 2000, so real ids stay far
// below this; the bound only keeps absurd values (and unsafe integers) out of the page.
export const MAX_STATE_ID = 1000000;
export const UNEXPECTED_TEXT = 'The trace could not be completed. Nothing was changed. Try again.';

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);
const isStateId = (value) => Number.isSafeInteger(value) && value >= 0 && value <= MAX_STATE_ID;

// Escape only a capped head of the text, so a huge string is never escaped in full. The cap is
// in code points; a cut text ends with the truncation marker.
export function shownCapped(text, max) {
  const head = Array.from(text.slice(0, max * 2 + 2));
  const cut = head.length > max || text.length > max * 2 + 2;
  const shown = visible(head.slice(0, max).join(''));
  return cut ? shown + TRUNCATED : shown;
}

// True when the text has more than `limit` code points, without walking a huge string.
export const exceedsLimit = (text, limit) => text.length > limit * 2 || Array.from(text).length > limit;

// Holder for a placed witness whose raw CR the textarea cannot keep. Any edit clears it, so
// what the user typed always wins over what was placed.
export function createExactInput() {
  let exact = null;
  return {
    place(value) {
      exact = value;
    },
    clear() {
      exact = null;
    },
    resolve: (areaValue) => effectiveInput(exact, areaValue),
  };
}

// Run `work` with the busy flag held and ALWAYS released, even when it throws. Resolves to
// {ok:true, value} or {ok:false} (the error is not leaked into the page).
export async function runGuarded(setBusy, work) {
  setBusy(true);
  try {
    return { ok: true, value: await work() };
  } catch (error) {
    return { ok: false };
  } finally {
    setBusy(false);
  }
}

// Busy ownership: a run releases the flag only if it is still the one that took it.
export function createBusyOwner(setBusy) {
  let holder = null;
  return {
    set(id, on) {
      if (on) {
        holder = id;
        setBusy(true);
      } else if (holder === id) {
        holder = null;
        setBusy(false);
      }
    },
    holder: () => holder,
  };
}

// A plain-English, never-empty message for any failed trace outcome.
export function failureMessage(failure) {
  if (!isObject(failure)) return UNEXPECTED_TEXT;
  if (failure.kind === 'invalid' && Array.isArray(failure.diagnostics)) {
    const first = failure.diagnostics.find((d) => isObject(d) && typeof d.message === 'string' && d.message.trim() !== '');
    if (first) return 'The server did not accept a compared pattern: ' + capText(escapeControls(first.message)) + ' Run Compare again.';
    return 'The server did not accept a compared pattern. Run Compare again.';
  }
  if (failure.kind === 'request-error') return 'The server did not accept this request. Reload the page and try again.';
  if (typeof failure.message === 'string' && failure.message.trim() !== '') return capText(escapeControls(failure.message));
  return UNEXPECTED_TEXT;
}

// Retry action for a deferred run: it repeats the input of the run that failed.
export const retryFor = (input, focus, run) => ({ label: 'Retry', run: () => run(input, focus) });

export const placeProblem = (limit) => 'This example is longer than the limit of ' + limit + ' characters, so it was not placed in the box.';

// Browsers store a textarea's text with every CR and CRLF turned into LF.
export const normalizeNewlines = (text) => text.replace(/\r\n?/g, '\n');

// The text to trace. A witness placed programmatically may hold a raw CR that the textarea
// cannot keep; `exact` (the placed string) is used for as long as the box still shows it.
export function effectiveInput(exact, areaValue) {
  if (typeof exact === 'string' && normalizeNewlines(exact) === areaValue) return exact;
  return areaValue;
}

export function classifyTrace(trace) {
  if (trace.accepted === true) return 'accepted';
  if (trace.accepted === false) return 'rejected';
  return 'inconclusive';
}

// A trace answer must obey the server invariants (analysis/report.py `trace_payload`); anything
// else is "unexpected" and is never drawn as an accept or reject.
export function validateTrace(body, input) {
  if (!isObject(body) || body.pattern_valid !== true) return false;
  const length = Array.from(input).length;
  if (body.input_length !== length) return false;
  if (body.status === 'COMPLETE') {
    if (typeof body.accepted !== 'boolean' || body.reason !== null) return false;
    if (!Array.isArray(body.states) || body.states.length !== length + 1) return false;
    return body.states.every(isStateId);
  }
  if (body.status === 'INCONCLUSIVE') {
    if (body.accepted !== null || body.states !== null) return false;
    return typeof body.reason === 'string' && body.reason.length > 0;
  }
  return false;
}

// How the two sides relate: unknown (any inconclusive), same, removed (old accepts, new
// rejects) or added (new accepts, old rejects). Only two complete outcomes are ever compared.
export function summaryKind(oldKind, newKind) {
  if (oldKind === 'inconclusive' || newKind === 'inconclusive') return 'unknown';
  if (oldKind === newKind) return 'same';
  return oldKind === 'accepted' ? 'removed' : 'added';
}

// One line comparing the two sides.
export function traceSummary(oldKind, newKind) {
  const kind = summaryKind(oldKind, newKind);
  if (kind === 'unknown') return 'Cannot compare — at least one trace is inconclusive';
  if (kind === 'same') return oldKind === 'accepted' ? 'Both accept' : 'Both reject';
  return kind === 'removed' ? 'Old accepts, new rejects (this is a removed example)' : 'New accepts, old rejects (added example)';
}

// Which rows to draw: all of them, or the first cap-1 plus the final one with a gap between.
export function windowRows(total, expanded, cap = TRACE_CAP) {
  if (expanded || total <= cap) return { head: total, tail: 0, hidden: 0 };
  return { head: cap - 1, tail: 1, hidden: total - cap };
}

// One row per prefix: step 0 is the start; step i consumed input[i-1]. Code points, so a
// character outside the BMP (not valid trace input, but never mis-split) stays whole.
export function buildRows(input, states, dead) {
  const chars = Array.from(input);
  return states.map((state, step) => ({
    step,
    char: step === 0 ? null : chars[step - 1],
    state,
    start: step === 0,
    final: step === states.length - 1,
    dead: dead !== null && state === dead,
  }));
}

// Screen-reader word for characters whose escape is hard to hear; null when the escape is enough.
const SPOKEN = new Map([[' ', 'space'], ['\n', 'newline'], ['\t', 'tab'], ['\r', 'carriage return'], ['\\', 'backslash']]);
export function spokenChar(ch) {
  if (SPOKEN.has(ch)) return SPOKEN.get(ch);
  const code = ch.codePointAt(0);
  if (code < 32 || code === 127) return 'control character';
  return null;
}

// Dead state of a side: the minimized DFA's unique dead state (the trace runs on the minimized
// DFA, so its ids are those ids). Null when the report has no such graph or no dead state.
export function deadStateOf(report, side) {
  const graphs = isObject(report) ? report.graphs : null;
  const graph = isObject(graphs) && isObject(graphs[side]) ? graphs[side].minimized : null;
  return isObject(graph) && isStateId(graph.sink) ? graph.sink : null;
}

// Example chips: the current witnesses (null means none) and the empty string.
export function exampleChips(report) {
  const chips = [];
  const add = (label, witness) => {
    if (witness === null || witness === undefined) return;
    chips.push({ label: witness === '' ? label + ' (empty string)' : label, value: witness });
  };
  add('Added witness', report.added.witness);
  add('Removed witness', report.removed.witness);
  if (!chips.some((chip) => chip.value === '')) chips.push({ label: 'Empty string', value: '' });
  return chips;
}

// The counter text, e.g. "12/4096".
export const counterText = (input, limit) => Array.from(input).length + '/' + limit;

export const validLimit = (value) => (Number.isInteger(value) && value >= 1 ? value : DEFAULT_TRACE_LIMIT);

// Run the sides strictly one after the other (one worker slot on the server). Stops at the first
// answer that is not a trace. `send(side)` resolves to {kind, ...}; `isCurrent()` is false once
// a newer run replaced this one, so an out-of-order answer is dropped.
export async function runSides(send, sides, isCurrent) {
  const traces = {};
  for (const side of sides) {
    const outcome = await send(side);
    if (!isCurrent()) return { kind: 'stale' };
    if (outcome.kind !== 'trace') return { kind: 'stopped', side, outcome };
    traces[side] = outcome.trace;
  }
  return { kind: 'done', traces };
}

// Lede above the form: which patterns the trace uses.
export const targetLabel = (stale) => (stale ? 'Tracing the previously compared patterns: ' : 'Tracing the compared patterns: ');

// Plain-English text for a refused trace input, from the server's rule code.
export function inputProblem(code, start, limit) {
  if (code === 'trace_input_too_long') return 'The input is longer than the limit of ' + limit + ' characters. Shorten it and try again.';
  if (code === 'non_ascii_input') return 'This dialect only reads ASCII characters. The character at position ' + (start + 1) + ' is not supported. Your text is kept; edit or remove it and try again.';
  return 'The server did not accept this input. Your text is kept; edit it and try again.';
}
