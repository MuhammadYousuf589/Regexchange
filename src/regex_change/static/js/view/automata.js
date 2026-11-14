// Automata tab: the NFA, DFA and minimized DFA the server sent in report.graphs, as an SVG graph
// (role="img" with a text summary) or as a real transition table. No mock data: a stage the
// report does not have says "Not built" or "Omitted: reason" and nothing is drawn.
// Trace state ids are minimized-DFA ids (D-078), so "Show in Automata" opens that stage.
import { $, button, h, replaceKeepingFocus, setDisabled, sv } from '../dom.js';
import { EPSILON, LABEL_JOIN, SIDES, SIDE_NAME, STAGES, STAGE_NAME, highlightMessage, isStateId, layoutGraph, readStage, roleText, stageMessage, summaryText, tableRows } from '../graph-logic.js';
import { capList, capText } from '../logic.js';
import { emptyNote, staleNote } from '../shared.js';

const NEED_RESULT = 'Run a comparison first to see the automata.';
const SIDE_SHORT = { old: 'Old', new: 'New' }; // button text; the group is labelled "Pattern side"
const CANVAS_CLASS = { old: 'gcanvas old', new: 'gcanvas new' };
const NODE_CLASS = { plain: 'gnode', dead: 'gnode gdead' };
const LEGEND = 'Reading the graph: a circle is a state; a double ring is an accepting state; the arrow marked "start" enters the start state; a dashed outline marked "dead" is a dead state that can never lead to a match. Each arrow is labelled with the characters it takes. Parallel arrows are merged into one label.';
const NARROW = '(max-width: 719px)';
const TITLE_CAP = 300; // code points of a tooltip

function seg(label, run) {
  const element = button(label, run);
  element.classList.add('seg');
  return element;
}

export function initAutomata(deps) {
  const panel = $('panel-automata');
  let owner; // undefined until the first verdict, then the compare result (or null) shown here
  let model = null;
  let controls = null; // { sides: {side: button}, stages: {stage: button}, view: button }
  let bodyBox = null;

  const freshModel = () => ({
    side: 'old',
    stage: 'minimized',
    mode: window.matchMedia && window.matchMedia(NARROW).matches ? 'table' : 'graph',
    mark: null, // { side, state }: set by "Show in Automata", always on the minimized stage
  });

  let announceTimer = null;
  function announce(text) {
    const live = $('automata-live');
    live.textContent = '';
    if (announceTimer !== null) window.clearTimeout(announceTimer); // only the newest text is spoken
    announceTimer = window.setTimeout(() => {
      announceTimer = null;
      live.textContent = text;
    }, 30);
  }

  // Labels of one merged arrow, epsilon in italics, parts cut at 20 (the report JSON has all).
  function labelNodes(labels) {
    const { shown, more } = capList(labels, 20);
    const nodes = [];
    shown.forEach((part, i) => {
      if (i > 0) nodes.push(LABEL_JOIN);
      nodes.push(part === EPSILON ? h('i', { class: 'aeps', title: 'epsilon move (no character consumed)', text: 'ε (epsilon)' }) : h('code', { class: 'tch', text: part }));
    });
    if (more > 0) nodes.push(' … and ' + more + ' more labels');
    return nodes;
  }

  // ---------------------------------------------------------------- drawing

  function marked() {
    return model.mark !== null && model.mark.side === model.side && model.stage === 'minimized' ? model.mark.state : null;
  }

  function graphSvg(graph, layout, summary) {
    const mark = marked();
    const svg = sv('svg', { class: 'gsvg', role: 'img', 'aria-label': summary, viewBox: layout.viewBox, width: layout.width, height: layout.height, focusable: 'false' });
    svg.append(sv('title', { text: summary }));
    for (const edge of layout.edges) {
      svg.append(
        sv('g', {}, sv('title', { text: capText(edge.from + ' to ' + edge.to + ' on ' + edge.label, TITLE_CAP) }), sv('path', { class: 'gedge', d: edge.d }), sv('path', { class: 'garrow', d: edge.head }), sv('text', { class: 'glabel', x: edge.lx, y: edge.ly, text: edge.text })),
      );
    }
    if (layout.startArrow !== null) {
      const s = layout.startArrow;
      svg.append(sv('g', {}, sv('path', { class: 'gedge', d: s.d }), sv('path', { class: 'garrow', d: s.head }), sv('text', { class: 'gtag', x: s.tx, y: s.ty, text: 'start' })));
    }
    for (const node of layout.nodes) {
      const tags = [];
      if (node.start) tags.push('start');
      if (node.accepting) tags.push('accepting');
      if (node.sink) tags.push('dead');
      const group = sv('g', { class: node.sink ? NODE_CLASS.dead : NODE_CLASS.plain, 'data-state': String(node.id) }, sv('title', { text: 'State ' + node.id + ': ' + roleText(tags) + (mark === node.id ? ' (selected)' : '') }));
      if (mark === node.id) group.append(sv('circle', { class: 'ghalo', cx: node.x, cy: node.y, r: 31 }));
      group.append(sv('circle', { class: 'gring', cx: node.x, cy: node.y, r: 20 }));
      if (node.accepting) group.append(sv('circle', { class: 'gacc', cx: node.x, cy: node.y, r: 15 }));
      group.append(sv('text', { class: 'gnum', x: node.x, y: node.y, text: String(node.id) }));
      if (node.sink) group.append(sv('text', { class: 'gtag', x: node.x, y: String(Number(node.y) + 36), text: 'dead' }));
      svg.append(group);
    }
    return svg;
  }

  function tableNode(graph, side, stage) {
    const mark = marked();
    const body = h('tbody', {});
    let markedRow = null;
    for (const row of tableRows(graph)) {
      const tr = h('tr', {});
      const stateCell = h('th', { scope: 'row' }, h('span', { class: 'sid', text: String(row.id) }));
      const roleCell = h('td', {});
      for (const tag of row.tags) roleCell.append(h('span', { class: 'ttag', text: tag === 'dead' ? 'dead state' : tag }), ' ');
      if (mark === row.id) {
        tr.classList.add('ahl');
        roleCell.append(h('span', { class: 'ttag', text: 'selected from the trace' }));
        markedRow = tr;
      }
      if (row.tags.length === 0 && mark !== row.id) roleCell.append(h('span', { class: 'tnone', text: '—' }));
      const moves = h('td', {});
      if (row.transitions.length === 0) moves.append(h('span', { class: 'tnone', text: 'none' }));
      row.transitions.forEach((t, i) => {
        if (i > 0) moves.append(' ');
        moves.append(h('span', { class: 'amove' }, ...labelNodes(t.labels), ' → ', h('span', { class: 'sid', text: String(t.to) })));
      });
      tr.append(stateCell, roleCell, moves);
      body.append(tr);
    }
    const table = h(
      'table',
      { class: 'atable' },
      h('caption', { text: SIDE_NAME[side] + ', ' + STAGE_NAME[stage] + ': transitions of every state' }),
      h('thead', {}, h('tr', {}, h('th', { scope: 'col', text: 'State' }), h('th', { scope: 'col', text: 'Role' }), h('th', { scope: 'col', text: 'On characters → next state' }))),
      body,
    );
    return { table, markedRow };
  }

  function renderBody(announceIt, focusHeading) {
    const { side, stage } = model;
    const info = readStage(owner.report, side, stage);
    const title = SIDE_NAME[side] + ': ' + STAGE_NAME[stage];
    const heading = h('h3', { class: 'ahead', id: 'automata-h', tabindex: '-1', text: title });
    const nodes = [heading];
    let summary = title + '. ' + stageMessage(info);
    const mark = marked();
    if (info.kind !== 'ok') {
      nodes.push(h('p', { class: 'amsg', text: stageMessage(info) }));
    } else {
      summary = summaryText(side, stage, info.graph);
      nodes.push(h('p', { class: 'asummary', text: summary }), h('p', { class: 'alegend', text: LEGEND }));
    }
    if (model.mark !== null && model.mark.side === side && stage === 'minimized') {
      const problem = highlightMessage(model.mark.state, info);
      nodes.push(problem === '' ? h('p', { class: 'asummary', text: 'Selected from the trace: state ' + model.mark.state + ' (marked with a halo in the graph and a "selected" tag in the table).' }) : h('p', { class: 'amsg', text: problem }));
    }
    let scrollTarget = null;
    if (info.kind === 'ok') {
      if (model.mode === 'graph') {
        const layout = layoutGraph(info.graph);
        const region = h('div', { class: CANVAS_CLASS[side] + ' ascroll', role: 'region', tabindex: '0', 'aria-label': 'Graph of ' + title + ', scrolls inside this region' }, graphSvg(info.graph, layout, summary));
        nodes.push(region);
        const node = layout.nodes.find((n) => n.id === mark);
        scrollTarget = () => {
          if (!node) return;
          region.scrollLeft = Math.max(0, node.nx - layout.offsetX - region.clientWidth / 2);
          region.scrollTop = Math.max(0, node.ny - layout.offsetY - region.clientHeight / 2);
        };
      } else {
        const { table, markedRow } = tableNode(info.graph, side, stage);
        nodes.push(h('div', { class: 'ascroll', role: 'region', tabindex: '0', 'aria-label': 'Transition table of ' + title + ', scrolls inside this region' }, table));
        scrollTarget = () => {
          if (markedRow) markedRow.scrollIntoView({ block: 'nearest' });
        };
      }
    }
    replaceKeepingFocus(bodyBox, nodes, heading);
    if (scrollTarget) scrollTarget();
    if (focusHeading) heading.focus();
    // With the heading focused, its text is read already: only the mark is announced then.
    const markText = mark !== null ? 'State ' + mark + ' is marked.' : '';
    if (announceIt) announce(focusHeading ? markText || summary : (summary + ' ' + markText).trim());
    syncControls(info.kind === 'ok');
  }

  // ---------------------------------------------------------------- controls

  function syncControls(hasGraph) {
    for (const side of SIDES) controls.sides[side].setAttribute('aria-pressed', String(model.side === side));
    for (const stage of STAGES) controls.stages[stage].setAttribute('aria-pressed', String(model.stage === stage));
    controls.view.textContent = model.mode === 'graph' ? 'Show as table' : 'Show as graph';
    setDisabled(controls.view, !hasGraph);
  }

  function choose(patch) {
    model = { ...model, ...patch };
    renderBody(true, false);
  }

  function buildPanel() {
    controls = { sides: {}, stages: {}, view: null };
    const group = (label, items) => h('div', { class: 'agroup', role: 'group', 'aria-label': label }, ...items);
    const sideButtons = SIDES.map((side) => {
      controls.sides[side] = seg(SIDE_SHORT[side], () => choose({ side }));
      return controls.sides[side];
    });
    const stageButtons = STAGES.map((stage) => {
      controls.stages[stage] = seg(STAGE_NAME[stage], () => choose({ stage }));
      return controls.stages[stage];
    });
    controls.view = seg('Show as table', () => {
      if (controls.view.getAttribute('aria-disabled') === 'true') return;
      choose({ mode: model.mode === 'graph' ? 'table' : 'graph' });
    });
    bodyBox = h('div', { class: 'abody', id: 'automata-body' });
    panel.replaceChildren(
      staleNote('Previous result — patterns changed, press Compare.'),
      h('p', { class: 'lede', text: 'The automata built for each pattern. State numbers here are the numbers the trace uses in the Minimized DFA.' }),
      h('div', { class: 'acontrols' }, group('Pattern side', sideButtons), group('Automaton stage', stageButtons), controls.view),
      h('p', { class: 'sr', id: 'automata-live', role: 'status', 'aria-live': 'polite' }),
      bodyBox,
    );
  }

  function showEmpty() {
    controls = null;
    bodyBox = null;
    replaceKeepingFocus(panel, [emptyNote()], panel);
  }

  return {
    onVerdict(state) {
      if (state.view === 'loading') return;
      const run = state.view === 'result' ? state.result : null;
      deps.tabs.setTabDisabled('tab-automata', run === null);
      if (run === owner) return;
      owner = run;
      model = null;
      if (run === null) {
        showEmpty();
        return;
      }
      model = freshModel();
      buildPanel();
      renderBody(false, false);
    },
    blocked: () => deps.toast(NEED_RESULT),
    // From a trace row: the Minimized DFA of that side with the state marked (D-078).
    show(side, stateId) {
      if (!owner) {
        deps.toast(NEED_RESULT);
        return;
      }
      if (!SIDES.includes(side) || !isStateId(stateId)) {
        deps.toast('That state number cannot be shown.');
        return;
      }
      model = { ...model, side, stage: 'minimized', mark: { side, state: stateId } };
      deps.tabs.select('tab-automata', false);
      renderBody(true, true);
    },
  };
}
