// regex-change workspace: wires the real API to the views. No mock data lives here.
//
// Rendering rules (a11y): the verdict region (band, Differences, Metrics) is rebuilt only when
// view / result / invalid / requestError / error change. Typing, swapping or toggling the
// busy flag only touches counters, the stale marker and aria-disabled flags, so focused
// controls are never destroyed and the live region is not re-announced per keystroke.
import * as api from './api.js';
import { $, downloadLink, icon, isDisabled, setDisabled } from './dom.js';
import { QUICK, labelOf } from './examples.js';
import { escapedCopy, pairText, shortText, visible } from './format.js';
import { VERDICT_KEYS, isPartHidden, isStale, shouldApplyStale } from './logic.js';
import { createStore } from './store.js';
import { initTheme } from './theme.js';
import { renderBand } from './view/band.js';
import { initDialogs } from './view/dialogs.js';
import { renderDiff } from './view/diff.js';
import { SIDES, clearDiagnostics, focusSpan, renderCounters, setPatternLimit, showDiagnostics, values } from './view/fields.js';
import { renderMetrics } from './view/metrics.js';
import { initMenu } from './view/menu.js';
import { initAutomata } from './view/automata.js';
import { initTabs } from './view/tabs.js';
import { toast } from './view/toast.js';
import { initTrace } from './view/trace.js';

const REPORT_FILE = 'regex-change-report.json';
const CASES_FILE = 'regex-change-cases.json';
const BUSY_TEXT = 'Another comparison is running. Wait a moment, then try again.';

const store = createStore({
  view: 'idle', // idle | loading | result | invalid | request-error | error
  busy: false, // one request in flight at a time (compare or export)
  result: null, // { report, raw, old, new } for the last successful compare
  invalid: null, // { sides, diagnostics, sent } for the last 422 on patterns
  requestError: null,
  error: null,
  dialect: null,
});
let ticket = 0;
let trace = null; // the Trace tab controller, created in init()
let automata = null; // the Automata tab controller, created in init()

// ---------------------------------------------------------------- rendering

const actions = {
  compare: () => compare(),
  loadExample: (example) => loadExample(example),
  quickExamples: QUICK.map((example) => ({ ...example, label: labelOf(example) })),
};

let verdictRebuilt = true; // fresh nodes in the verdict region have not had the stale state applied
let lastStale = false;

function renderVerdict(state) {
  renderBand(state, actions);
  renderDiff(state, copyText, (value) => trace.traceWitness(value));
  renderMetrics(state);
  trace.onVerdict(state);
  automata.onVerdict(state);
  verdictRebuilt = true;
}

// Writes only what changes: typing with an unchanged stale flag must not touch the DOM inside
// the live region at all (no mutation records), and a flip is applied as a single batch.
const setHidden = (element, hidden) => {
  if (element.hidden !== hidden) element.hidden = hidden;
};

function updateStale(state) {
  const stale = state.view === 'result' && isStale(state.result, values());
  setHidden($('stale'), !stale);
  if (!shouldApplyStale(lastStale, stale, verdictRebuilt)) return;
  lastStale = stale;
  verdictRebuilt = false;
  for (const id of ['band', 'panel-diff', 'panel-automata', 'panel-metrics']) $(id).classList.toggle('stale', stale);
  for (const note of document.querySelectorAll('.stale-note')) setHidden(note, !stale);
  // Wording that differs between a current and a previous result (pill, "None, proved").
  for (const part of document.querySelectorAll('[data-when]')) setHidden(part, isPartHidden(part.getAttribute('data-when'), stale));
}

function renderExport(state) {
  const report = $('btn-report');
  const cases = $('btn-cases');
  const result = state.view === 'result' ? state.result.report : null;
  const complete = result !== null && result.status === 'COMPLETE';
  setDisabled(report, result === null || state.busy);
  setDisabled(cases, !complete || state.busy);
  let why;
  if (state.busy) why = 'Working…';
  else if (result === null) why = 'Run a comparison to enable export.';
  else if (!complete) why = 'Regression cases are disabled: an inconclusive result cannot become trusted test cases. The report JSON is still available.';
  else why = 'Regression cases are built from the last compared pair and are generated from the model, not an independent proof of intent. Review them before use.';
  if (result !== null && !state.busy && isStale(state.result, values())) {
    why = 'Exports use the previously compared patterns: ' + pairText(state.result.old, state.result.new) + ' (escaped, capped). Press Compare to refresh.';
  }
  $('export-why').textContent = why;
}

// Cheap and non-destructive: safe to run on every keystroke and busy toggle.
function renderChrome(state) {
  renderExport(state);
  renderCounters();
  updateStale(state);
  setDisabled($('btn-compare'), state.busy);
  trace.onChrome(state);
}

// ---------------------------------------------------------------- compare flow

// Draw 422 diagnostics on the fields that still hold the text they were computed for.
function applyInvalid(invalid, focus) {
  let focused = false;
  for (const side of invalid.sides) {
    if (values()[side] !== invalid.sent[side]) continue; // edited meanwhile: spans no longer apply
    const span = showDiagnostics(side, invalid.diagnostics.filter((d) => d.side === side), invalid.sent[side]);
    if (focus && !focused) {
      focusSpan(side, invalid.sent[side], span);
      focused = true;
    }
  }
}

async function compare() {
  if (store.state.busy) {
    toast('A comparison is already running.');
    return;
  }
  const sent = values();
  const { view, result, invalid, requestError, error } = store.state;
  const previous = { view, result, invalid, requestError, error };
  for (const side of SIDES) clearDiagnostics(side);
  const mine = ++ticket;
  store.set({ view: 'loading', busy: true });
  const outcome = await api.compare(sent.old, sent.new);
  if (mine !== ticket) return; // out-of-order answer: ignore
  switch (outcome.kind) {
    case 'report':
      store.set({ view: 'result', busy: false, result: { report: outcome.report, raw: outcome.raw, old: sent.old, new: sent.new } });
      break;
    case 'invalid': {
      const sides = SIDES.filter((side) => outcome.diagnostics.some((d) => d.side === side));
      const next = { sides, diagnostics: outcome.diagnostics, sent };
      applyInvalid(next, true);
      store.set({ view: 'invalid', busy: false, result: null, invalid: next });
      break;
    }
    case 'request-error':
      store.set({ view: 'request-error', busy: false, result: null, requestError: { messages: [...new Set(outcome.diagnostics.map((d) => d.message))] } });
      break;
    case 'busy':
      store.set({ ...previous, busy: false });
      if (previous.view === 'invalid') applyInvalid(previous.invalid, false);
      toast(BUSY_TEXT, { label: 'Retry', run: compare });
      break;
    default:
      store.set({ view: 'error', busy: false, result: null, error: { message: outcome.message, status: outcome.status } });
  }
}

function loadExample(example) {
  if (store.state.busy) {
    toast('A comparison is already running.');
    return;
  }
  $('old').value = example.old;
  $('new').value = example.new;
  for (const side of SIDES) clearDiagnostics(side);
  renderChrome(store.state);
  compare();
}

function swap() {
  const a = $('old');
  const b = $('new');
  const keep = a.value;
  a.value = b.value;
  b.value = keep;
  for (const side of SIDES) clearDiagnostics(side);
  renderChrome(store.state);
}

// ---------------------------------------------------------------- copy and downloads

// mode: 'plain' printable ASCII (copied as is), 'escaped' (visible() form), 'raw' (as is, warned).
function copyText(value, mode) {
  const text = mode === 'escaped' ? escapedCopy(value) : value;
  let done;
  if (mode === 'escaped') done = () => toast('Copied escaped text');
  else if (mode === 'raw') done = () => toast('Copied raw text');
  else done = () => toast(value === '' ? 'Copied the empty string.' : 'Copied "' + visible(value) + '".');
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, () => toast('Copy was blocked by the browser.'));
  else toast('Copy is not available here.');
}

function download(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  const link = downloadLink(url, name);
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadReport() {
  const { state } = store;
  if (isDisabled($('btn-report')) || state.view !== 'result') return;
  download(REPORT_FILE, state.result.raw);
  toast('Saved ' + REPORT_FILE + '.');
}

async function downloadCases() {
  const { state } = store;
  if (isDisabled($('btn-cases')) || state.view !== 'result' || state.busy) return;
  const { old, new: next } = state.result;
  store.set({ busy: true });
  const outcome = await api.exportCases(old, next);
  store.set({ busy: false });
  switch (outcome.kind) {
    case 'cases':
      download(CASES_FILE, outcome.text);
      toast('Saved ' + CASES_FILE + ' for ' + pairText(old, next) + '.');
      break;
    case 'not-exportable':
      toast('No regression cases were saved: the comparison is inconclusive.');
      break;
    case 'busy':
      toast(BUSY_TEXT, { label: 'Retry', run: downloadCases });
      break;
    case 'invalid':
    case 'request-error':
      toast('The server rejected these patterns. Run Compare again.');
      break;
    default:
      toast(outcome.message);
  }
}

// ---------------------------------------------------------------- dialect

async function loadDialect() {
  const dialect = await api.getDialect();
  store.set({ dialect });
  if (dialect !== null) {
    $('badge-text').textContent = shortText(dialect.dialect);
    $('btn-dialect').setAttribute('aria-label', 'Dialect and limits: ' + shortText(dialect.dialect));
    setPatternLimit(dialect.limits.pattern_length);
    trace.setLimit(dialect.limits.trace_length);
  }
}

// ---------------------------------------------------------------- start

function init() {
  initTheme();
  const tabs = initTabs((id) => (id === 'tab-automata' ? automata.blocked() : trace.blocked()));
  automata = initAutomata({ toast, tabs });
  trace = initTrace({ state: () => store.state, values, toast, tabs, setBusy: (busy) => store.set({ busy }), showInAutomata: (side, id) => automata.show(side, id) });
  initMenu(loadExample);
  $('swap-ico').append(icon('swap'));
  $('btn-help').append(icon('keys'));
  const dialogs = initDialogs(() => store.state.dialect, loadDialect);
  $('btn-dialect').addEventListener('click', dialogs.openDialect);
  $('btn-help').addEventListener('click', dialogs.openKeys);
  $('btn-swap').addEventListener('click', swap);
  $('btn-compare').addEventListener('click', () => compare());
  $('btn-report').addEventListener('click', downloadReport);
  $('btn-cases').addEventListener('click', downloadCases);
  for (const side of SIDES) {
    $(side).addEventListener('input', () => {
      clearDiagnostics(side);
      renderChrome(store.state); // counters, stale marker and button state only
    });
  }
  document.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      if (dialogs.anyOpen()) return;
      e.preventDefault();
      compare();
    } else if (e.altKey && e.code === 'KeyS') {
      if (dialogs.anyOpen()) return;
      e.preventDefault();
      swap();
    } else if (e.key === '?' && !/^(INPUT|TEXTAREA)$/.test(e.target.tagName) && !dialogs.anyOpen()) {
      e.preventDefault();
      dialogs.openKeys();
    }
  });
  store.subscribe(renderVerdict, VERDICT_KEYS);
  store.subscribe(renderChrome);
  renderVerdict(store.state);
  renderChrome(store.state);
  loadDialect();
}

init();
