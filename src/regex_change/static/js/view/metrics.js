// Metrics tab: real numbers from report.metrics. null in the report is shown as "not built".
import { $, h, replaceKeepingFocus } from '../dom.js';
import { emptyNote, staleNote } from '../shared.js';

const show = (value) => (value === null || value === undefined ? 'not built' : String(value));

function largest(a, b) {
  const values = [a, b].filter((v) => v !== null);
  return values.length ? Math.max(...values) : null;
}

function stageRow(label, a, b) {
  return h('tr', {}, h('th', { scope: 'row', text: label }), h('td', { class: 'num', text: show(a) }), h('td', { class: 'num', text: show(b) }));
}

function limitRow(label, used, allowed) {
  const cells = [h('th', { scope: 'row', text: label }), h('td', { class: 'num', text: show(used) }), h('td', { class: 'num', text: show(allowed) })];
  let share = h('td', { text: 'not built' });
  if (used !== null && Number.isFinite(allowed) && allowed > 0) {
    const bar = h('progress', { class: 'share', max: String(allowed), value: String(Math.min(used, allowed)), 'aria-label': label + ' used of allowed' });
    share = h('td', {}, bar, used >= allowed ? h('span', { class: 'hit', text: ' limit reached' }) : null);
  }
  return h('tr', {}, ...cells, share);
}

export function renderMetrics(state) {
  const panel = $('panel-metrics');
  if (state.view !== 'result') {
    replaceKeepingFocus(panel, [emptyNote()], panel);
    return;
  }
  const report = state.result.report;
  const m = report.metrics;
  const stages = h(
    'div',
    { class: 'tablewrap' },
    h(
      'table',
      {},
      h('caption', { text: 'States per stage' }),
      h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Stage' }), h('th', { scope: 'col', class: 'num', text: 'Old' }), h('th', { scope: 'col', class: 'num', text: 'New' }))),
      h(
        'tbody',
        {},
        stageRow('NFA', m.old.nfa_states, m.new.nfa_states),
        stageRow('DFA', m.old.dfa_states, m.new.dfa_states),
        stageRow('Minimized DFA', m.old.minimized_states, m.new.minimized_states),
        h('tr', {}, h('th', { scope: 'row', text: 'Product pairs visited' }), h('td', { class: 'num', colspan: '2', text: show(m.visited_pairs) })),
      ),
    ),
  );
  const nodes = [staleNote('Previous result — patterns changed, press Compare.'), h('p', { class: 'lede', text: 'Values come from the comparison report. "not built" means the report has null for that stage.' }), stages];
  const limits = report.limits;
  if (limits && typeof limits === 'object') {
    nodes.push(
      h(
        'div',
        { class: 'tablewrap' },
        h(
          'table',
          {},
          h('caption', { text: 'Limits used' }),
          h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'Limit' }), h('th', { scope: 'col', class: 'num', text: 'Used' }), h('th', { scope: 'col', class: 'num', text: 'Allowed' }), h('th', { scope: 'col', text: 'Share' }))),
          h(
            'tbody',
            {},
            limitRow('NFA states, largest', largest(m.old.nfa_states, m.new.nfa_states), limits.nfa_states),
            limitRow('DFA states, largest', largest(m.old.dfa_states, m.new.dfa_states), limits.dfa_states),
            limitRow('Product pairs visited', m.visited_pairs, limits.product_pairs),
          ),
        ),
      ),
    );
  }
  replaceKeepingFocus(panel, nodes, panel);
}
