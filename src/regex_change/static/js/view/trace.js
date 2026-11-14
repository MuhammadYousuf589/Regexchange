// Trace tab: runs one input through the OLD then the NEW pattern (two requests, one after the
// other, because the server has one worker slot) and shows, per side, accepted / rejected /
// inconclusive and the DFA state after every prefix. No mock data: everything comes from
// POST /api/trace. accepted === null is never drawn as a rejection.
import * as api from '../api.js';
import { $, button, h, setDisabled } from '../dom.js';
import { EMPTY_LABEL, escapeControls, pairText, shortText, visible } from '../format.js';
import { capText, isStale } from '../logic.js';
import {
  DEFAULT_TRACE_LIMIT,
  TRACE_CAP,
  UNEXPECTED_TEXT,
  buildRows,
  classifyTrace,
  counterText,
  createBusyOwner,
  createExactInput,
  deadStateOf,
  exampleChips,
  exceedsLimit,
  failureMessage,
  inputProblem,
  placeProblem,
  retryFor,
  runGuarded,
  runSides,
  shownCapped,
  spokenChar,
  summaryKind,
  targetLabel,
  traceSummary,
  validLimit,
  windowRows,
} from '../trace-logic.js';

const SIDES = ['old', 'new'];
const SIDE_LABEL = { old: 'Old pattern', new: 'New pattern' };
const BUSY_TEXT = 'The server is busy with another request. Wait a moment, then try again.';
const NEED_RESULT = 'Run a comparison first, then trace an input through both patterns.';
const COMPARE_RUNNING = 'A comparison is running — wait for it to finish.';
const OTHER_RUNNING = 'Another request is already running.';
const VERDICT_CLASS = { accepted: 'tverdict tacc', rejected: 'tverdict trej', inconclusive: 'tverdict tinc' };
const VERDICT_GLYPH = { accepted: '✓', rejected: '✕', inconclusive: '?' };
const VERDICT_WORD = { accepted: 'Accepted', rejected: 'Rejected', inconclusive: 'Could not trace' };
const SUMMARY_CLASS = { same: 'tsum tsame', removed: 'tsum tremoved', added: 'tsum tadded', unknown: 'tsum tunknown' };
const SUMMARY_GLYPH = { same: '=', removed: '−', added: '+', unknown: '?' };
const ROW_CLASS = { start: 'tstart', final: 'tfinal', dead: 'tdead' };
const HELP = 'State numbers are the DFA state numbers of each pattern after minimizing; they only mean something within one side. Step 0 is the start state, and each later step is the state after one more character. A dead state can never lead to a match. Show in Automata opens that state in the Minimized DFA graph.';

export function initTrace(deps) {
  const area = $('trace-in');
  let limit = DEFAULT_TRACE_LIMIT;
  const exact = createExactInput(); // a placed witness whose raw CR the textarea cannot keep
  const busy = createBusyOwner((on) => deps.setBusy(on));
  let ticket = 0;
  let owner = null; // the compare result the tab currently belongs to
  let view = { phase: 'idle', input: '', snapshot: null, traces: null, report: null, message: '', expanded: { old: false, new: false } };

  const currentInput = () => exact.resolve(area.value);
  // Why a trace cannot start right now, or null. A running compare is reported before "no result".
  function blockedReason() {
    const state = deps.state();
    if (state.busy || view.phase === 'loading') return state.view === 'loading' ? COMPARE_RUNNING : OTHER_RUNNING;
    if (state.view !== 'result' || state.result === null) return NEED_RESULT;
    return null;
  }
  const setText = (element, text) => {
    if (element.textContent !== text) element.textContent = text;
  };

  // ---------------------------------------------------------------- the form

  function renderForm() {
    const input = currentInput();
    const count = $('trace-count');
    setText(count, counterText(input, limit));
    count.classList.toggle('near', Array.from(input).length >= limit - 16);
    setText($('trace-escaped'), input === '' ? EMPTY_LABEL : shownCapped(input, 600));
  }

  function showInputMessage(text) {
    const box = $('trace-input-msg');
    box.replaceChildren();
    if (text === null) {
      box.hidden = true;
      area.removeAttribute('aria-invalid');
      return;
    }
    box.append(h('span', { class: 'bang', 'aria-hidden': 'true', text: '!' }), h('span', { text }));
    box.hidden = false;
    area.setAttribute('aria-invalid', 'true');
  }

  // Puts a value in the box. A value over the limit is not placed (it would be escaped and
  // counted in full); a plain message says so. Returns whether it was placed.
  function place(value) {
    if (exceedsLimit(value, limit)) {
      showInputMessage(placeProblem(limit));
      deps.toast(placeProblem(limit));
      return false;
    }
    exact.place(value);
    area.value = value;
    showInputMessage(null);
    renderForm();
    return true;
  }

  // Chip and "Trace this": check the guards first, then place, then run.
  function placeAndTrace(value) {
    const why = blockedReason();
    if (why !== null) {
      deps.toast(why);
      return;
    }
    if (place(value)) traceInput(value, true);
  }

  function renderChips(report) {
    const row = $('trace-chips');
    row.replaceChildren();
    if (report === null) return;
    for (const chip of exampleChips(report)) {
      const text = chip.value === '' ? chip.label : chip.label + ': ' + shownCapped(chip.value, 40);
      row.append(button(text, () => placeAndTrace(chip.value)));
    }
  }

  function renderTarget(state) {
    const target = $('trace-target');
    if (state.result === null) {
      setText(target, '');
      return;
    }
    setText(target, targetLabel(isStale(state.result, deps.values())) + pairText(state.result.old, state.result.new));
  }

  // ---------------------------------------------------------------- result drawing

  function stripRows(rows, accepting, shown, side) {
    const nodes = [];
    const { head, tail, hidden } = shown;
    const draw = (row) => nodes.push(rowNode(row, accepting, side));
    rows.slice(0, head).forEach(draw);
    if (hidden > 0) nodes.push(h('tr', { class: 'tgap' }, h('td', { colspan: '3', text: '… ' + hidden + ' steps hidden; use Show all to see them …' })));
    if (tail > 0) draw(rows[rows.length - 1]);
    return nodes;
  }

  // State ids are minimized-DFA ids (D-078): the link opens that stage, never the plain DFA.
  function showLink(row, side) {
    const link = button('Show in Automata', () => deps.showInAutomata(side, row.state));
    link.classList.add('tlink');
    link.setAttribute('aria-label', 'Show state ' + row.state + ' in Automata (' + side + ' side, step ' + row.step + ', minimized DFA)');
    return link;
  }

  function rowNode(row, accepting, side) {
    const classes = [];
    for (const key of ['start', 'final', 'dead']) if (row[key]) classes.push(ROW_CLASS[key]);
    const tags = [];
    if (row.start) tags.push(h('span', { class: 'ttag', text: 'start state' }));
    if (row.dead) tags.push(h('span', { class: 'ttag tdeadtag', text: 'dead state (no match possible)' }));
    if (row.final && accepting) tags.push(h('span', { class: 'ttag tfinyes' }, h('span', { 'aria-hidden': 'true', text: '✓ ' }), 'final state, accepts'));
    if (row.final && !accepting) tags.push(h('span', { class: 'ttag tfinno' }, h('span', { 'aria-hidden': 'true', text: '✕ ' }), 'final state, rejects'));
    let consumed;
    if (row.char === null) {
      consumed = h('td', {}, h('span', { class: 'tnone', text: '(nothing yet)' }));
    } else {
      const spoken = spokenChar(row.char);
      consumed = h('td', {}, h('code', { class: 'tch', text: visible(row.char) }), spoken ? h('span', { class: 'sr', text: ' (' + spoken + ')' }) : null);
    }
    return h(
      'tr',
      { class: classes.join(' ') },
      h('td', { class: 'num', text: String(row.step) }),
      consumed,
      h('td', {}, h('span', { class: 'sid', text: String(row.state) }), ...tags.flatMap((tag) => [' ', tag]), ' ', showLink(row, side)),
    );
  }

  function strip(side, trace, report, input) {
    const rows = buildRows(input, trace.states, deadStateOf(report, side));
    const total = rows.length;
    const label = SIDE_LABEL[side];
    // Not worded "old pattern" / "new pattern": those names belong to the two pattern fields.
    const regionLabel = 'State strip, ' + side + ' side, ' + total + ' rows';
    const body = h('tbody', {});
    let expanded = view.expanded[side];
    const draw = () => body.replaceChildren(...stripRows(rows, trace.accepted, windowRows(total, expanded), side));
    const table = h(
      'table',
      { class: 'tstrip' },
      h('caption', { text: label + ': DFA state after each prefix of the input' }),
      h('thead', {}, h('tr', {}, h('th', { scope: 'col', class: 'num', text: 'Step' }), h('th', { scope: 'col', text: 'Consumed' }), h('th', { scope: 'col', text: 'State' }))),
      body,
    );
    draw();
    const region = h('div', { class: 'tscroll', role: 'region', tabindex: '0', 'aria-label': regionLabel }, table);
    const nodes = [region];
    if (total > TRACE_CAP) {
      const toggle = button('Show all ' + total + ' steps', () => {
        expanded = !expanded;
        view.expanded[side] = expanded;
        toggle.textContent = expanded ? 'Show fewer' : 'Show all ' + total + ' steps';
        toggle.setAttribute('aria-expanded', String(expanded));
        draw();
      });
      toggle.setAttribute('aria-expanded', String(expanded));
      if (expanded) toggle.textContent = 'Show fewer';
      nodes.push(h('div', { class: 'wact' }, toggle));
    }
    return nodes;
  }

  function sideCard(side, trace, report, input, pattern) {
    const kind = classifyTrace(trace);
    const card = h(
      'div',
      { class: 'tside ' + side },
      h('h4', { class: 'tshead' }, h('span', { class: 'dot', 'aria-hidden': 'true' }), SIDE_LABEL[side]),
      h('p', { class: 'tpat' }, h('code', { text: pattern === '' ? EMPTY_LABEL : shortText(pattern) })),
      h('p', { class: VERDICT_CLASS[kind] }, h('span', { class: 'tglyph', 'aria-hidden': 'true', text: VERDICT_GLYPH[kind] }), h('strong', { text: VERDICT_WORD[kind] })),
    );
    if (kind === 'inconclusive') {
      card.append(
        h('p', { class: 'treason', text: 'Reason: ' + capText(escapeControls(trace.reason)) }),
        h('p', { class: 'tnote', text: 'No state strip is shown: nothing was traced, so this is neither an accept nor a reject.' }),
      );
      return card;
    }
    const final = trace.states[trace.states.length - 1];
    const dead = deadStateOf(report, side) === final;
    card.append(h('p', { class: 'tfinalline', text: 'Ended in state ' + final + (trace.accepted ? ', which accepts the input.' : dead ? ', a dead state: no match is possible.' : ', which does not accept the input.') }));
    card.append(...strip(side, trace, report, input));
    return card;
  }

  function resultNodes() {
    const { input, snapshot, traces, report } = view;
    const kinds = { old: classifyTrace(traces.old), new: classifyTrace(traces.new) };
    const kind = summaryKind(kinds.old, kinds.new);
    const shown = input === '' ? EMPTY_LABEL : shownCapped(input, 80);
    const heading = h('h3', { class: 'tresh', id: 'trace-h', tabindex: '-1' }, 'Trace result for ', h('code', { text: shown }));
    const summary = h('p', { class: SUMMARY_CLASS[kind] }, h('span', { class: 'tglyph', 'aria-hidden': 'true', text: SUMMARY_GLYPH[kind] }), h('strong', { text: traceSummary(kinds.old, kinds.new) }));
    const grid = h('div', { class: 'tgrid' }, ...SIDES.map((side) => sideCard(side, traces[side], report, input, snapshot[side])));
    return [heading, summary, h('p', { class: 'thelp', text: HELP }), grid];
  }

  // Total: the message span is never empty.
  function messageBlock(text, retry) {
    const shown = typeof text === 'string' && text.trim() !== '' ? text : UNEXPECTED_TEXT;
    const nodes = [h('p', { class: 'tmsgbox' }, h('span', { class: 'bang', 'aria-hidden': 'true', text: '!' }), h('span', { text: shown }))];
    if (retry) nodes.push(h('div', { class: 'quick' }, button('Try again', retry)));
    return nodes;
  }

  function renderOut() {
    const out = $('trace-out');
    let nodes;
    switch (view.phase) {
      case 'loading':
        nodes = [h('p', { class: 'tloading' }, h('span', { class: 'spin', 'aria-hidden': 'true' }), h('span', { id: 'trace-progress', text: 'Tracing the old pattern…' }))];
        break;
      case 'done':
        nodes = resultNodes();
        break;
      case 'error':
        nodes = messageBlock(view.message, () => traceInput(view.input, true));
        break;
      case 'bad-pattern':
        nodes = messageBlock('One of the compared patterns was not accepted by the server this time. Run Compare again, then trace.', null);
        break;
      default:
        nodes = [h('p', { class: 'empty', text: 'Run a trace to see whether each pattern accepts the input, and which state it is in after every character.' })];
    }
    out.setAttribute('aria-busy', view.phase === 'loading' ? 'true' : 'false');
    // A focused control inside the output ("Show all", "Try again") is about to be replaced:
    // focus moves to the result heading, or to the Trace button when there is no heading.
    const hadFocus = out.contains(document.activeElement);
    out.replaceChildren(...nodes);
    if (hadFocus) ($('trace-h') || $('btn-trace')).focus();
  }

  // ---------------------------------------------------------------- running a trace

  function announce(text) {
    const live = $('trace-live');
    live.textContent = '';
    window.setTimeout(() => {
      live.textContent = text;
    }, 30);
  }

  async function traceInput(input, focus) {
    const why = blockedReason();
    if (why !== null) {
      deps.toast(why);
      return;
    }
    const run = deps.state().result;
    const mine = ++ticket;
    const snapshot = { old: run.old, new: run.new };
    const previous = view;
    view = { phase: 'loading', input, snapshot, traces: null, report: run.report, message: '', expanded: { old: false, new: false } };
    showInputMessage(null);
    renderOut();
    const progress = (side) => {
      const element = document.getElementById('trace-progress');
      if (element) element.textContent = 'Tracing the ' + side + ' pattern…';
    };
    // The busy flag is always released (even if something throws), and only by the run that took it.
    const guarded = await runGuarded(
      (on) => busy.set(mine, on),
      () =>
        runSides(
          (side) => {
            progress(side);
            return api.trace(snapshot[side], input);
          },
          SIDES,
          () => mine === ticket && owner === run,
        ),
    );
    if (mine !== ticket || owner !== run) return; // replaced meanwhile: this answer is dropped
    const outcome = guarded.ok ? guarded.value : { kind: 'stopped', side: 'old', outcome: { kind: 'error', message: UNEXPECTED_TEXT } };
    if (outcome.kind === 'stale') return;
    try {
      finish(outcome, previous, input, focus);
    } catch (error) {
      view = { ...view, phase: 'error', traces: null, message: UNEXPECTED_TEXT };
      renderOut();
    }
  }

  function finish(outcome, previous, input, focus) {
    if (outcome.kind === 'done') {
      view = { ...view, phase: 'done', traces: outcome.traces };
      renderOut();
      const kinds = { old: classifyTrace(outcome.traces.old), new: classifyTrace(outcome.traces.new) };
      announce('Trace finished. ' + traceSummary(kinds.old, kinds.new) + '. Old pattern: ' + VERDICT_WORD[kinds.old].toLowerCase() + '. New pattern: ' + VERDICT_WORD[kinds.new].toLowerCase() + '.');
      if (focus) $('trace-h').focus();
      return;
    }
    const failure = outcome.outcome;
    if (failure.kind === 'busy' || failure.kind === 'bad-input') {
      view = previous; // a refused or deferred trace leaves the earlier result as it was
      renderOut();
      if (failure.kind === 'busy') {
        deps.toast(BUSY_TEXT, retryFor(input, focus, traceInput));
      } else {
        showInputMessage(inputProblem(failure.code, failure.start, limit));
        area.focus();
      }
      return;
    }
    if (failure.kind === 'bad-pattern') view = { ...view, phase: 'bad-pattern' };
    else view = { ...view, phase: 'error', message: failureMessage(failure) };
    renderOut();
    announce(view.phase === 'error' ? view.message : 'A compared pattern was not accepted.');
  }

  // ---------------------------------------------------------------- wiring

  area.addEventListener('input', () => {
    exact.clear(); // an edit always wins over a placed witness, even if the text looks the same
    showInputMessage(null);
    renderForm();
  });
  area.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
      e.preventDefault();
      e.stopPropagation(); // the page-wide Ctrl+Enter is Compare
      if (!e.repeat) traceInput(currentInput(), false); // a held key must not start repeated traces
    }
  });
  $('btn-trace').addEventListener('click', () => traceInput(currentInput(), true));
  renderForm();
  renderOut();

  return {
    // Called when the verdict region changes: a new result owns the tab and clears old traces.
    onVerdict(state) {
      if (state.view === 'loading') return;
      const run = state.view === 'result' ? state.result : null;
      deps.tabs.setTabDisabled('tab-trace', run === null);
      if (run === owner) return;
      owner = run;
      ticket += 1;
      exact.clear();
      view = { phase: 'idle', input: '', snapshot: null, traces: null, report: null, message: '', expanded: { old: false, new: false } };
      renderChips(run === null ? null : run.report);
      renderTarget(state);
      renderOut();
    },
    // Cheap: only the pattern line and the Trace button state change while typing.
    onChrome(state) {
      renderTarget(state);
      setDisabled($('btn-trace'), state.busy);
    },
    setLimit(value) {
      limit = validLimit(value);
      area.setAttribute('maxlength', String(limit));
      renderForm();
    },
    blocked: () => deps.toast(NEED_RESULT),
    // "Trace this" on a witness: the exact string goes into the box, then the trace runs.
    traceWitness(value) {
      const why = blockedReason();
      if (why !== null) {
        deps.toast(why);
        return;
      }
      deps.tabs.select('tab-trace', false);
      placeAndTrace(value);
    },
  };
}
