// Differences tab: one row per direction. Witness handling is deliberately strict:
// "" (empty string) is a real witness and is never treated as missing; only null is "none".
// The server can only produce three direction states: proved witness, proved none, Unknown
// (an incomplete direction never carries a witness; validateReport rejects that).
import { $, button, h, icon, replaceKeepingFocus } from '../dom.js';
import { EMPTY_LABEL, escapedCopy, shownWitness } from '../format.js';
import { chipCaption, classifyWitness, isPlainPrintable, noneLabel, previously } from '../logic.js';
import { emptyNote, staleNote, variants } from '../shared.js';
import { shownCapped } from '../trace-logic.js';

function noneProved() {
  return h(
    'p',
    { class: 'none proved' },
    h('span', { class: 'okmark' }, icon('check')),
    h(
      'span',
      {},
      h('strong', { text: noneLabel(false), 'data-when': 'current' }),
      h('strong', { text: noneLabel(true), 'data-when': 'stale', hidden: 'hidden' }),
      ' ',
      ...variants('No string differs in this direction.', 'No string differed in this direction.'),
    ),
  );
}

function unknown() {
  return h(
    'p',
    { class: 'none unknown' },
    h('span', { class: 'qmark', 'aria-hidden': 'true', text: '?' }),
    h('span', {}, h('strong', { text: 'Unknown.' }), ' The search stopped before it could tell.'),
  );
}

function witnessChip(w, state, inconclusive) {
  const value = h('span', { class: 'val', text: state.empty ? EMPTY_LABEL : shownWitness(w.witness) });
  if (state.empty) value.setAttribute('aria-label', 'empty string');
  const caption = variants(chipCaption(inconclusive, state.empty, false), chipCaption(inconclusive, state.empty, true));
  return h('span', { class: 'chip' + (state.empty ? ' blank' : '') }, value, h('span', { class: 'cl' }, ...caption));
}

// Printable witnesses copy as they are. Anything with control, non-ASCII or other
// non-printable characters copies escaped by default; copying raw is a separate, warned action.
function copyActions(value, copy) {
  if (isPlainPrintable(value)) return [button('Copy', () => copy(value, 'plain'))];
  return [
    button('Copy', () => copy(value, 'escaped')),
    button('Copy raw', () => copy(value, 'raw')),
    h('span', {
      class: 'rawwarn',
      text: 'This example has control or non-printable characters. Copy gives escaped text (\\xNN or \\u{N} for special characters, a doubled backslash for a backslash, spaces unchanged); Copy raw pastes the characters themselves.',
    }),
  ];
}

function row(kind, w, copy, inconclusive, traceIt) {
  const added = kind === 'added';
  const tag = h(
    'div',
    { class: 'wtag' },
    h('span', { class: 'wglyph', 'aria-hidden': 'true', text: added ? '+' : '−' }),
    h('div', {}, h('strong', { text: added ? 'Added' : 'Removed' }), h('span', { class: 'wdef', text: added ? 'new accepts, old rejects' : 'old accepts, new rejects' })),
  );
  const body = h('div', {});
  const state = classifyWitness(w);
  if (state.kind === 'none-proved') body.append(noneProved());
  else if (state.kind === 'unknown') body.append(unknown());
  else {
    const trace = button('Trace this', () => traceIt(w.witness));
    // Visible text stays "Trace this"; the name starts with it and tells the two rows apart.
    trace.setAttribute('aria-label', 'Trace this ' + kind + ' example: ' + (state.empty ? 'empty string' : shownCapped(w.witness, 40)));
    body.append(witnessChip(w, state, inconclusive), h('div', { class: 'wact' }, trace, ...copyActions(w.witness, copy)));
  }
  return h('div', { class: 'wrow ' + kind }, tag, body);
}

export function renderDiff(state, copy, traceIt) {
  const panel = $('panel-diff');
  if (state.view !== 'result') {
    replaceKeepingFocus(panel, [emptyNote()], panel);
    return;
  }
  const report = state.result.report;
  const inconclusive = report.status !== 'COMPLETE';
  const lede = inconclusive
    ? 'The search stopped early. Only rows marked Unknown are undecided; a missing example there is not proof that none exists.'
    : 'Each direction was searched exhaustively.';
  replaceKeepingFocus(
    panel,
    [
      staleNote('Previous result — patterns changed, press Compare.'),
      h('p', { class: 'lede' }, ...variants(lede, previously(lede))),
      row('added', report.added, copy, inconclusive, traceIt),
      row('removed', report.removed, copy, inconclusive, traceIt),
    ],
    panel,
  );
}
