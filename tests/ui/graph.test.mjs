// Automata tab logic (js/graph-logic.js): report reading, omitted / missing handling, edge
// merging, deterministic layered layout and the transition-table model. Pure functions only.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import {
  EDGE_LIMIT,
  LABEL_JOIN,
  LABEL_KEEP,
  STAGES,
  STATE_LIMIT,
  capLabel,
  drawnLabel,
  hasState,
  highlightMessage,
  isStateId,
  layoutGraph,
  mergeEdges,
  normalizeGraph,
  num,
  readStage,
  roleText,
  stageMessage,
  summaryText,
  tableRows,
} from '../../src/regex_change/static/js/graph-logic.js';

const graph = (extra) => ({
  kind: 'dfa',
  omitted: false,
  reason: null,
  states: [0, 1, 2, 3],
  start: 0,
  accepting: [2],
  sink: 3,
  edges: [
    { from: 0, to: 1, label: 'a' },
    { from: 0, to: 3, label: '[^a]' },
    { from: 1, to: 1, label: 'b' },
    { from: 1, to: 2, label: 'c' },
    { from: 2, to: 1, label: 'a' },
    { from: 2, to: 3, label: '[^a]' },
    { from: 3, to: 3, label: 'any' },
  ],
  ...extra,
});

const reportWith = (side) => ({ graphs: { old: side, new: null } });

test('readStage: missing graphs are "Not built", never invented', () => {
  for (const report of [null, {}, { graphs: null }, { graphs: { old: null, new: null } }, reportWith({ nfa: null })]) {
    for (const stage of STAGES) assert.deepEqual(readStage(report, 'old', stage), { kind: 'missing' });
  }
  assert.deepEqual(readStage(reportWith({ nfa: graph() }), 'new', 'nfa'), { kind: 'missing' });
  assert.match(stageMessage({ kind: 'missing' }), /^Not built/);
});

test('readStage: an omitted graph shows the server reason, escaped', () => {
  const omitted = { kind: 'dfa', omitted: true, reason: 'diagram omitted: 151 states exceed the diagram limit of 150 states', states: [], start: null, accepting: [], sink: null, edges: [] };
  const info = readStage(reportWith({ dfa: omitted }), 'old', 'dfa');
  assert.equal(info.kind, 'omitted');
  assert.match(info.reason, /151 states exceed the diagram limit of 150 states/);
  assert.match(stageMessage(info), /^Omitted: diagram omitted: 151 states/);
  assert.match(stageMessage(info), /neither the graph nor the table/);
  const control = readStage(reportWith({ dfa: { ...omitted, reason: 'bad\u0007\nreason' } }), 'old', 'dfa');
  assert.equal(control.reason, 'bad\\x07\\x0areason');
  assert.equal(readStage(reportWith({ dfa: { ...omitted, reason: null } }), 'old', 'dfa').reason, 'no reason was given');
});

test('readStage: ok graphs are copied and sorted; malformed ones are invalid', () => {
  const info = readStage(reportWith({ minimized: graph({ states: [3, 0, 2, 1], accepting: [2, 2] }) }), 'old', 'minimized');
  assert.equal(info.kind, 'ok');
  assert.deepEqual(info.graph.states, [0, 1, 2, 3]);
  assert.deepEqual(info.graph.accepting, [2]);
  const bad = [
    graph({ states: [0, 0, 1] }),
    graph({ start: 9 }),
    graph({ sink: 9 }),
    graph({ accepting: [9] }),
    graph({ edges: [{ from: 0, to: 9, label: 'a' }] }),
    graph({ edges: [{ from: 0, to: 1, label: 5 }] }),
    graph({ states: [0, 1.5] }),
    graph({ states: 'x' }),
    graph({ omitted: undefined }),
    graph({ states: Array.from({ length: STATE_LIMIT + 1 }, (_, i) => i) }),
    graph({ edges: Array.from({ length: EDGE_LIMIT + 1 }, () => ({ from: 0, to: 1, label: 'a' })) }),
  ];
  for (const raw of bad) {
    assert.equal(normalizeGraph(raw), null);
    assert.deepEqual(readStage(reportWith({ dfa: raw }), 'old', 'dfa'), { kind: 'invalid' });
  }
  assert.match(stageMessage({ kind: 'invalid' }), /not in the expected form/);
  const full = graph({ states: Array.from({ length: STATE_LIMIT }, (_, i) => i), start: 0, accepting: [], sink: null, edges: [] });
  assert.notEqual(normalizeGraph(full), null);
});

test('mergeEdges: parallel edges become one labelled edge, sorted, deduplicated', () => {
  const merged = mergeEdges([
    { from: 2, to: 1, label: 'x' },
    { from: 0, to: 1, label: 'b' },
    { from: 0, to: 1, label: 'epsilon' },
    { from: 0, to: 1, label: 'b' },
    { from: 0, to: 0, label: 'a' },
  ]);
  assert.deepEqual(merged, [
    { from: 0, to: 0, label: 'a', labels: ['a'] },
    { from: 0, to: 1, label: 'b | epsilon', labels: ['b', 'epsilon'] },
    { from: 2, to: 1, label: 'x', labels: ['x'] },
  ]);
  // the delimiter is a space-padded bar: the server escapes spaces, so it is never inside a label
  assert.equal(LABEL_JOIN, ' | ');
  assert.equal(drawnLabel(['b', 'epsilon']), 'b | ε');
  assert.deepEqual(mergeEdges([]), []);
});

test('capLabel keeps short labels and caps long ones with an ellipsis', () => {
  assert.equal(capLabel('abc'), 'abc');
  const long = 'x'.repeat(60);
  assert.equal(Array.from(capLabel(long)).length, 24);
  assert.ok(capLabel(long).endsWith('…'));
});

test('num never produces -0 and rounds to one decimal', () => {
  assert.equal(num(-0), '0');
  assert.equal(num(-0.04), '0');
  assert.equal(num(1.26), '1.3');
  assert.equal(num(5), '5');
});

test('layoutGraph golden value: one edge between two states (hand-computed)', () => {
  const tiny = normalizeGraph({ kind: 'dfa', omitted: false, states: [0, 1], start: 0, accepting: [1], sink: null, edges: [{ from: 0, to: 1, label: 'a' }] });
  assert.deepEqual(layoutGraph(tiny), {
    nodes: [
      { id: 0, x: '90', y: '90', nx: 90, ny: 90, layer: 0, start: true, accepting: false, sink: false },
      { id: 1, x: '240', y: '90', nx: 240, ny: 90, layer: 1, start: false, accepting: true, sink: false },
    ],
    edges: [{ from: 0, to: 1, label: 'a', text: 'a', loop: false, lx: '165', ly: '83', d: 'M110 90Q165 90 220 90', head: 'M220 90L210 94.5L210 85.5Z' }],
    startArrow: { d: 'M26 90L60 90', head: 'M70 90L60 94.5L60 85.5Z', tx: '24', ty: '82' },
    layers: 2,
    viewBox: '-18 26 316 128',
    width: 316,
    height: 128,
    offsetX: -18,
    offsetY: 26,
  });
});

test('layoutGraph layers go left to right by BFS and positions are unique', () => {
  const a = layoutGraph(graph());
  const layer = (id) => a.nodes.find((n) => n.id === id).layer;
  assert.equal(layer(0), 0);
  assert.equal(layer(1), 1);
  assert.equal(layer(3), 1); // 0 -> 3 directly
  assert.equal(layer(2), 2);
  const x = (id) => Number(a.nodes.find((n) => n.id === id).x);
  assert.ok(x(0) < x(1) && x(1) < x(2));
  // two nodes in the same layer never share a position
  const spots = new Set(a.nodes.map((n) => n.x + ',' + n.y));
  assert.equal(spots.size, a.nodes.length);
});

test('layoutGraph input order of states and edges does not change the picture', () => {
  const plain = graph();
  const shuffled = graph({ states: [3, 1, 0, 2], edges: [...plain.edges].reverse() });
  assert.notDeepEqual(shuffled.edges, plain.edges);
  const a = layoutGraph(normalizeGraph(plain));
  const b = layoutGraph(normalizeGraph(shuffled));
  assert.equal(JSON.stringify(a), JSON.stringify(b));
});

test('layoutGraph marks start, accepting, dead; loops and mutual edges are distinct paths', () => {
  const layout = layoutGraph(graph());
  const node = (id) => layout.nodes.find((n) => n.id === id);
  assert.equal(node(0).start, true);
  assert.equal(node(2).accepting, true);
  assert.equal(node(1).accepting, false);
  assert.equal(node(3).sink, true);
  assert.notEqual(layout.startArrow, null);
  const edge = (from, to) => layout.edges.find((e) => e.from === from && e.to === to);
  assert.equal(edge(1, 1).loop, true);
  assert.equal(edge(3, 3).loop, true);
  assert.equal(edge(1, 2).loop, false);
  assert.notEqual(edge(1, 2).d, edge(2, 1).d); // mutual edges are drawn as different curves
  assert.equal(layout.edges.length, 7);
  for (const e of layout.edges) {
    assert.match(e.d, /^M[-\d. ]+[QC][-\d. ]+$/);
    assert.match(e.head, /^M[-\d. ]+(L[-\d. ]+){2}Z$/);
    assert.ok(!/NaN|undefined|Infinity/.test(e.d + e.head + e.lx + e.ly));
  }
  assert.ok(layout.width > 0 && layout.height > 0);
  assert.equal(layout.viewBox.split(' ').length, 4);
});

test('layoutGraph still draws every unreachable state; isolated ones share one column; no start works', () => {
  const g = normalizeGraph(graph({ states: [0, 1, 2, 3, 4, 5], edges: [{ from: 0, to: 1, label: 'a' }, { from: 4, to: 5, label: 'b' }], accepting: [], sink: null }));
  const layout = layoutGraph(g);
  assert.equal(layout.nodes.length, 6);
  assert.deepEqual(layout.nodes.map((n) => n.id).sort(), [0, 1, 2, 3, 4, 5]);
  assert.equal(new Set(layout.nodes.map((n) => n.x + ',' + n.y)).size, 6);
  const node = (id) => layout.nodes.find((n) => n.id === id);
  assert.equal(node(0).layer, 0);
  assert.equal(node(1).layer, 1);
  // 4 -> 5 is a separate component: still left to right inside it, and not drawn on top of 0 -> 1
  assert.ok(node(5).layer > node(4).layer);
  // 2 and 3 have no edges at all: one shared column, stacked
  assert.equal(node(2).layer, node(3).layer);
  assert.notEqual(node(2).y, node(3).y);
  const none = layoutGraph({ ...g, start: null });
  assert.equal(none.startArrow, null);
  assert.equal(none.nodes.length, 6);
  const empty = layoutGraph({ kind: 'nfa', states: [], start: null, accepting: [], sink: null, edges: [] });
  assert.equal(empty.nodes.length, 0);
  assert.equal(empty.width, 0);
});

test('layoutGraph at the state limit stays finite and unique', () => {
  const states = Array.from({ length: STATE_LIMIT }, (_, i) => i);
  const edges = states.map((i) => ({ from: i, to: (i * 7 + 1) % STATE_LIMIT, label: 'a' }));
  const layout = layoutGraph(normalizeGraph(graph({ states, edges, accepting: [], sink: null })));
  assert.equal(layout.nodes.length, STATE_LIMIT);
  assert.equal(new Set(layout.nodes.map((n) => n.x + ',' + n.y)).size, STATE_LIMIT);
  assert.ok(Number.isFinite(layout.width) && Number.isFinite(layout.height));
  assert.ok(!/NaN/.test(JSON.stringify(layout)));
});

test('summaryText: states, merged edges, start, accepting, dead', () => {
  const text = summaryText('old', 'dfa', normalizeGraph(graph()));
  assert.match(text, /^Old side, DFA: 4 states, 7 edges \(parallel arrows merged\)\./);
  assert.match(text, /Start state 0\./);
  assert.match(text, /Accepting state 2\./);
  assert.match(text, /Dead state 3 /);
  const one = summaryText('new', 'nfa', normalizeGraph(graph({ states: [0], accepting: [], sink: null, edges: [] })));
  assert.match(one, /^New side, NFA: 1 state, 0 edges \(parallel arrows merged\)\./);
  assert.match(one, /No accepting states\./);
  const many = summaryText('old', 'dfa', normalizeGraph(graph({ states: Array.from({ length: 40 }, (_, i) => i), accepting: Array.from({ length: 30 }, (_, i) => i), sink: null, edges: [] })));
  assert.match(many, /Accepting states 0, 1,.* and 10 more\./);
});

test('tableRows: one row per state with roles and merged transitions', () => {
  const rows = tableRows(normalizeGraph(graph()));
  assert.equal(rows.length, 4);
  assert.deepEqual(rows[0], { id: 0, tags: ['start'], transitions: [{ label: 'a', labels: ['a'], to: 1 }, { label: '[^a]', labels: ['[^a]'], to: 3 }] });
  assert.deepEqual(rows[2].tags, ['accepting']);
  assert.deepEqual(rows[3].tags, ['dead']);
  const merged = tableRows(normalizeGraph(graph({ edges: [{ from: 0, to: 1, label: 'a' }, { from: 0, to: 1, label: 'epsilon' }] })));
  assert.deepEqual(merged[0].transitions, [{ label: 'a | epsilon', labels: ['a', 'epsilon'], to: 1 }]);
  assert.deepEqual(merged[1].transitions, []);
  assert.equal(roleText([]), 'ordinary state');
  assert.equal(roleText(['start', 'accepting']), 'start state, accepting state');
  assert.equal(roleText(['dead']), 'dead state');
});

test('highlightMessage: a state that is not in the minimized graph is said so', () => {
  const ok = { kind: 'ok', graph: normalizeGraph(graph()) };
  assert.equal(highlightMessage(2, ok), '');
  assert.match(highlightMessage(9, ok), /not a state of this minimized DFA/);
  assert.match(highlightMessage(2, { kind: 'omitted', reason: 'x' }), /not available/);
  assert.match(highlightMessage(2, { kind: 'missing' }), /not available/);
  assert.equal(hasState(ok.graph, 3), true);
  assert.equal(hasState(ok.graph, 4), false);
});

test('labels: control and bidi characters are escaped; a 100 KB label is cut', () => {
  const big = 'x'.repeat(100 * 1024);
  const g = normalizeGraph(
    graph({
      edges: [
        { from: 0, to: 1, label: 'a‮b\u0007\n' },
        { from: 1, to: 2, label: big },
      ],
    }),
  );
  assert.equal(g.edges[0].label, 'a\\u{202e}b\\x07\\x0a');
  assert.ok(!/[‮\u0007\n]/.test(g.edges[0].label)); // no raw control or bidi character is left
  assert.ok(Array.from(g.edges[1].label).length <= LABEL_KEEP + 20);
  assert.ok(g.edges[1].label.endsWith('(truncated)'));
  const layout = layoutGraph(g);
  assert.ok(Array.from(layout.edges[1].text).length <= 24);
  const rows = tableRows(g);
  assert.ok(Array.from(rows[1].transitions[0].label).length <= LABEL_KEEP + 20);
});

test('state ids must be safe non-negative integers', () => {
  assert.equal(isStateId(0), true);
  assert.equal(isStateId(2 ** 53 - 1), true);
  for (const bad of [-1, 1.5, 2 ** 53, Number.MAX_VALUE, Infinity, NaN, '1', null, undefined, 1n]) assert.equal(isStateId(bad), false);
  assert.equal(normalizeGraph(graph({ states: [0, 2 ** 53] })), null);
});

test('a self-loop label clears the node in the row above', () => {
  const g = normalizeGraph(graph({ states: [0, 1, 2], start: 0, accepting: [], sink: null, edges: [{ from: 0, to: 1, label: 'a' }, { from: 0, to: 2, label: 'b' }, { from: 2, to: 2, label: 'loop' }] }));
  const layout = layoutGraph(g);
  const loop = layout.edges.find((e) => e.loop);
  const owner = layout.nodes.find((n) => n.id === 2);
  const above = layout.nodes.find((n) => n.layer === owner.layer && n.ny < owner.ny);
  assert.ok(above, 'node 1 sits above node 2');
  // text baseline of the loop label is above the loop's node and below the bottom of the node above
  assert.ok(Number(loop.ly) < owner.ny - 20);
  assert.ok(Number(loop.ly) - 12 > above.ny + 20); // label top (12 px text) is below the upper node's bottom
});

test('real engine reports: every built graph is valid, laid out and tabulated (REAL_REPORTS)', (t) => {
  if (!process.env.REAL_REPORTS) return t.skip('REAL_REPORTS not set (run through pytest)');
  const reports = JSON.parse(readFileSync(process.env.REAL_REPORTS, 'utf8'));
  let drawn = 0;
  for (const { label, report } of reports) {
    for (const side of ['old', 'new']) {
      for (const stage of STAGES) {
        const info = readStage(report, side, stage);
        const built = report.graphs && report.graphs[side] && report.graphs[side][stage];
        if (!built) {
          assert.equal(info.kind, 'missing', label);
          continue;
        }
        assert.equal(info.kind, built.omitted ? 'omitted' : 'ok', label + ' ' + side + ' ' + stage);
        if (info.kind !== 'ok') continue;
        const layout = layoutGraph(info.graph);
        assert.equal(layout.nodes.length, info.graph.states.length, label);
        assert.deepEqual(layout, layoutGraph(info.graph), label);
        assert.equal(tableRows(info.graph).length, info.graph.states.length, label);
        assert.ok(!/NaN/.test(JSON.stringify(layout)), label);
        drawn += 1;
      }
    }
  }
  assert.ok(drawn > 0);
});
