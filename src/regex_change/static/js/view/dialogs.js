// Native <dialog> sheets: dialect and limits (from GET /api/dialect) and keyboard shortcuts.
import { $, button, h, icon } from '../dom.js';
import { EMPTY_LABEL, isModMac, shortText } from '../format.js';
import { capText, chipCaption } from '../logic.js';
import { RELATIONS } from '../shared.js';

const LIMIT_LABELS = new Map(Object.entries({
  pattern_length: ['Pattern length', 'characters'],
  group_depth: ['Group depth', ''],
  repeat_bound: ['Repeat bound', ''],
  nfa_states: ['NFA states', ''],
  dfa_states: ['DFA states', ''],
  product_pairs: ['Product pairs', ''],
  deadline_seconds: ['Algorithm time', 's'],
  worker_timeout_seconds: ['Worker wall clock', 's'],
  http_body_bytes: ['Request body', 'bytes'],
  trace_length: ['Trace input', 'characters'],
  diagram_states: ['Drawn graph states', ''],
  diagram_edges: ['Drawn graph transitions', ''],
  concurrent_workers: ['Analyses at once', ''],
  case_count: ['Cases per export', ''],
  case_input_length: ['Case input length', 'characters'],
}));

let opener = null;

function open(dialog) {
  opener = document.activeElement;
  dialog.showModal();
  dialog.querySelector('h2').focus();
}

function trapFocus(dialog, e) {
  if (e.key !== 'Tab') return;
  const focusable = Array.from(dialog.querySelectorAll('button,[href],input,[tabindex="0"]')).filter((x) => !x.hidden && x.getAttribute('aria-disabled') !== 'true');
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable[focusable.length - 1];
  const heading = dialog.querySelector('h2');
  if (e.shiftKey && (document.activeElement === first || document.activeElement === heading)) {
    e.preventDefault();
    last.focus();
  } else if (!e.shiftKey && document.activeElement === last) {
    e.preventDefault();
    first.focus();
  }
}

function limitsTable(limits) {
  const rows = [];
  for (const [key, value] of Object.entries(limits)) {
    if (typeof value !== 'number' && typeof value !== 'string') continue;
    const [label, unit] = LIMIT_LABELS.get(key) || [capText(key, 60), ''];
    rows.push(h('tr', {}, h('th', { scope: 'row', text: label }), h('td', { text: shortText(value) + (unit ? ' ' + unit : '') })));
  }
  return h(
    'div',
    { class: 'tablewrap' },
    h('table', {}, h('caption', { text: 'Values come from GET /api/dialect on this server.' }), h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Limit' }), h('th', { scope: 'col', text: 'Value' }))), h('tbody', {}, ...rows)),
  );
}

function pair(glyph, title, text) {
  return [glyph, h('p', {}, h('strong', { text: title + '. ' }), text)];
}

function verdictGuide() {
  const rels = h('div', { class: 'key' });
  for (const rel of RELATIONS.values()) {
    rels.append(h('span', { class: 'relglyph', 'aria-hidden': 'true', text: rel.glyph }), h('p', {}, h('strong', { text: rel.word + '. ' }), rel.line));
  }
  const evidence = h(
    'div',
    { class: 'key' },
    ...pair(h('span', { class: 'seal solid' }, icon('check'), 'Proved'), 'Proved', 'The search finished. The result is a proof. Shown as a solid dark band.'),
    ...pair(h('span', { class: 'seal dashed' }, h('span', { class: 'qmark', 'aria-hidden': 'true', text: '?' }), 'Could not prove'), 'Could not prove', 'A limit was hit. No relation is claimed. Shown as a dashed, hatched band with the reason.'),
    ...pair(h('span', { class: 'chip' }, h('span', { class: 'val', text: 'abbb' }), h('span', { class: 'cl', text: chipCaption(true, false, false) })), 'Example in an inconclusive result', 'The string really is a difference and was verified, but the overall comparison is inconclusive, so it does not prove a relation.'),
    ...pair(h('span', { class: 'none proved' }, h('span', { class: 'okmark' }, icon('check')), h('strong', { text: 'None' })), 'None, proved', 'The search finished and found no difference in that direction.'),
    ...pair(h('span', { class: 'none unknown' }, h('span', { class: 'qmark', 'aria-hidden': 'true', text: '?' }), h('strong', { text: 'Unknown' })), 'Unknown', 'The search stopped. Nothing can be said for that direction.'),
    ...pair(h('span', { class: 'chip blank' }, h('span', { class: 'val', text: EMPTY_LABEL })), 'Empty string', 'The zero-length string is a real example. It is not the same as none.'),
  );
  return [h('h3', { text: 'Verdicts' }), rels, h('h3', { text: 'How evidence is marked' }), evidence];
}

export function initDialogs(getDialect, retryDialect) {
  for (const dialog of document.querySelectorAll('dialog')) {
    dialog.addEventListener('close', () => {
      // The close event is queued, so the user may already have moved focus on (Tab, typing).
      // Give focus back only if it was left with nothing, never take it from a control in use.
      const here = document.activeElement;
      const unclaimed = !here || here === document.body || here === document.documentElement || dialog.contains(here);
      if (unclaimed && opener && document.contains(opener)) opener.focus();
    });
    dialog.addEventListener('click', (e) => {
      if (e.target === dialog) dialog.close();
    });
    dialog.addEventListener('keydown', (e) => trapFocus(dialog, e));
    const close = dialog.querySelector('[data-close]');
    close.append(icon('close'));
    close.addEventListener('click', () => dialog.close());
  }

  function buildDialect() {
    const dialect = getDialect();
    const intro = h('p', { text: 'A string is accepted only if the whole string matches (full match, not a search). Text is ASCII only. This is not PCRE: unsupported syntax, such as lookahead, is reported with its position.' });
    const body = [intro, h('h3', { text: 'Limits' })];
    if (dialect === null) {
      body.push(
        h('p', { class: 'empty', text: 'The limits could not be loaded from the local server.' }),
        h('div', { class: 'quick' }, button('Try again', () => retryDialect().then(buildDialect))),
      );
    } else {
      body.push(limitsTable(dialect.limits));
    }
    body.push(...verdictGuide());
    $('dlg-dialect-b').replaceChildren(...body);
  }

  function openDialect() {
    buildDialect();
    open($('dlg-dialect'));
  }

  const mod = isModMac() ? '⌘' : 'Ctrl';
  const rows = [
    [mod + ' + Enter', 'Compare'],
    [mod + ' + Enter in the Trace box', 'Trace the input'],
    ['Alt + S', 'Swap old and new'],
    ['?', 'Open this list'],
    ['Esc', 'Close a sheet or menu'],
    ['← → Home End', 'Move between tabs'],
    ['↑ ↓', 'Move in the Examples menu'],
  ];
  $('dlg-keys-b').replaceChildren(
    h(
      'table',
      {},
      h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Keys' }), h('th', { scope: 'col', text: 'Action' }))),
      h('tbody', {}, ...rows.map(([k, a]) => h('tr', {}, h('td', {}, h('kbd', { text: k })), h('td', { text: a })))),
    ),
  );
  $('mod-key').textContent = mod + '+Enter';
  $('trace-mod').textContent = mod + '+Enter';

  return {
    openDialect,
    openKeys: () => open($('dlg-keys')),
    anyOpen: () => document.querySelector('dialog[open]') !== null,
  };
}
