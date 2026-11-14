// Verdict band. COMPLETE is a solid "Proved" band; INCONCLUSIVE is a dashed, hatched
// "Could not prove" band with the server's reason. Never distinguished by colour alone.
// The band is rebuilt only when the verdict state changes (see app.js), never per keystroke.
import { $, button, h, icon, replaceKeepingFocus } from '../dom.js';
import { escapeControls, plural } from '../format.js';
import { capList, capText, previously, sealLabel, sealShowsCheck } from '../logic.js';
import { RELATIONS, staleNote, variants } from '../shared.js';

function result(report) {
  const done = report.status === 'COMPLETE';
  const rel = RELATIONS.get(done ? report.relation : 'inconclusive');
  // Both pills exist; app.js shows exactly one (data-when) as the fields match or not.
  const sealFor = (stale) => {
    const glyph = sealShowsCheck(done, stale)
      ? icon('check')
      : stale
        ? null
        : h('span', { class: 'qmark', 'aria-hidden': 'true', text: '?' });
    const seal = h('span', { class: 'seal', 'data-when': stale ? 'stale' : 'current' }, glyph, sealLabel(done, stale));
    if (stale) seal.hidden = true;
    return seal;
  };
  const pairs = report.metrics.visited_pairs;
  const facts = done
    ? 'Search complete. ' + plural(pairs, 'state pair') + ' visited.'
    : 'Search stopped early. A direction marked Unknown could not be decided.';
  const text = h(
    'div',
    {},
    h('p', { class: 'kicker' }, sealFor(false), sealFor(true), done ? 'exhaustive search finished' : 'a limit was reached'),
    h('h2', { class: 'word', text: rel.word }),
    h('p', { class: 'line' }, ...variants(rel.line, previously(rel.line))),
  );
  if (!done) text.append(h('p', { class: 'reason', text: 'Reason: ' + capText(escapeControls(report.reason)) }));
  text.append(h('p', { class: 'facts' }, ...variants(facts, previously(facts))));
  return {
    cls: done ? 'proved' : 'unproven',
    nodes: [
      staleNote('Previous result — patterns changed, press Compare.'),
      h('div', { class: 'bandgrid' }, h('span', { class: 'relglyph', 'aria-hidden': 'true', text: rel.glyph }), text),
    ],
  };
}

function failure(title, line, extra) {
  return {
    cls: 'failed',
    nodes: [
      h(
        'div',
        { class: 'bandgrid' },
        h('span', { class: 'relglyph', 'aria-hidden': 'true', text: '!' }),
        h('div', {}, h('p', { class: 'kicker', text: 'Not compared' }), h('p', { class: 'word', text: title }), h('p', { class: 'line', text: line }), ...extra),
      ),
    ],
  };
}

function messageList(messages) {
  const { shown, more } = capList(messages);
  const items = shown.map((m) => h('li', { text: m }));
  if (more > 0) items.push(h('li', { text: '+' + more + ' more' }));
  return h('ul', {}, ...items);
}

function build(state, actions) {
  switch (state.view) {
    case 'loading':
      return {
        cls: 'loading',
        nodes: [h('div', { class: 'bandgrid' }, h('span', { class: 'spin', 'aria-hidden': 'true' }), h('p', { class: 'word', text: 'Comparing…' }))],
      };
    case 'result':
      return result(state.result.report);
    case 'invalid': {
      const sides = state.invalid.sides;
      const which = sides.length > 1 ? 'both patterns' : 'the ' + sides[0] + ' pattern';
      return {
        cls: 'invalid',
        nodes: [
          h(
            'div',
            { class: 'bandgrid' },
            h('span', { class: 'relglyph', 'aria-hidden': 'true', text: '!' }),
            h(
              'div',
              {},
              h('p', { class: 'kicker', text: 'Not compared' }),
              h('p', { class: 'word', text: 'Fix ' + which + ' first' }),
              h('p', { class: 'line', text: 'It is not valid in this dialect, or uses syntax it does not support. What you typed is kept exactly as it was.' }),
            ),
          ),
        ],
      };
    }
    case 'request-error':
      return failure('The request was not accepted', 'The server rejected the request itself.', [messageList(state.requestError.messages)]);
    case 'error':
      return failure('Could not compare', state.error.message, [
        state.error.status ? h('p', { class: 'facts', text: 'Technical detail: HTTP status ' + state.error.status }) : null,
        h('div', { class: 'quick' }, button('Try again', actions.compare)),
      ]);
    default: {
      const quick = h('div', { class: 'quick' });
      for (const example of actions.quickExamples) quick.append(button(example.label, () => actions.loadExample(example)));
      return {
        cls: 'idle',
        nodes: [
          h('p', { class: 'kicker', text: 'No comparison yet' }),
          h('p', { class: 'word', text: 'Lift one sheet off the other.' }),
          h('p', { class: 'line', text: 'Type an old and a new pattern, then press Compare. regex-change proves whether the edit made the pattern accept the same, more or fewer strings, or says honestly that it could not.' }),
          quick,
        ],
      };
    }
  }
}

export function renderBand(state, actions) {
  const band = $('band');
  const { cls, nodes } = build(state, actions);
  replaceKeepingFocus(band, nodes, $('btn-compare'));
  band.className = 'band ' + cls;
  band.setAttribute('aria-busy', state.view === 'loading' ? 'true' : 'false');
  $('stage').classList.toggle('overlaid', state.view === 'result');
}
