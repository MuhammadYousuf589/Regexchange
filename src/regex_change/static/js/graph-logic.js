// Automata tab logic: no DOM, import-safe, deterministic. Reads the graphs the server put in the
// compare report (graphs.<side>.nfa | dfa | minimized), validates them, merges parallel edges,
// computes a layered left-to-right layout and builds the transition table model.
// Nothing is invented: a missing stage is "Not built", an omitted one shows the server's reason.
import { escapeControls } from './format.js';
import { capText } from './logic.js';

export const STATE_LIMIT = 150; // mirrors limits.diagram_states
export const EDGE_LIMIT = 1000; // mirrors limits.diagram_edges
export const SIDES = ['old', 'new'];
// Not worded "Old pattern" / "New pattern": those names belong to the two pattern fields.
export const SIDE_NAME = { old: 'Old side', new: 'New side' };
export const STAGES = ['nfa', 'dfa', 'minimized'];
export const STAGE_NAME = { nfa: 'NFA', dfa: 'DFA', minimized: 'Minimized DFA' };
export const LABEL_CAP = 24; // characters of an edge label drawn in the graph
// Characters of one edge label kept at all (titles, table cells). The server's labels are short
// printable ASCII; anything longer is cut and marked, the full text stays in the report JSON.
export const LABEL_KEEP = 200;
// Joins merged labels. The server escapes the space character (\x20) inside labels, so a raw
// " | " can never occur inside one label and the join is unambiguous.
export const LABEL_JOIN = ' | ';
export const EPSILON = 'epsilon'; // the server's label for an NFA epsilon move; drawn as ε
export const ACCEPT_LIST_CAP = 20;

// Layout constants (SVG user units).
export const RADIUS = 20;
const COL_W = 150;
const ROW_H = 96; // loop arcs and their labels (about 62 units high) must clear the node above
const PAD_X = 90;
const PAD_Y = 90;
const ARROW = 10;
const MARGIN = 24;

const isObject = (value) => typeof value === 'object' && value !== null && !Array.isArray(value);
export const isStateId = (value) => Number.isSafeInteger(value) && value >= 0;
const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

// One number, one decimal, never "-0": coordinates are strings that compare equal run to run.
export function num(value) {
  const rounded = Math.round(value * 10) / 10;
  return String(rounded === 0 ? 0 : rounded);
}

// ---------------------------------------------------------------- reading the report

// The stage a viewer asked for: {kind:'missing'|'omitted'|'invalid'|'ok', ...}.
export function readStage(report, side, stage) {
  const graphs = isObject(report) ? report.graphs : null;
  const sideGraphs = isObject(graphs) ? graphs[side] : null;
  const raw = isObject(sideGraphs) ? sideGraphs[stage] : null;
  if (!isObject(raw)) return { kind: 'missing' };
  if (raw.omitted === true) {
    const reason = typeof raw.reason === 'string' && raw.reason.trim() !== '' ? raw.reason : 'no reason was given';
    return { kind: 'omitted', reason: capText(escapeControls(reason)) };
  }
  const graph = normalizeGraph(raw);
  return graph === null ? { kind: 'invalid' } : { kind: 'ok', graph };
}

// A defensive copy, or null when the payload does not have the documented shape.
export function normalizeGraph(raw) {
  if (!isObject(raw) || raw.omitted !== false) return null;
  if (!Array.isArray(raw.states) || raw.states.length > STATE_LIMIT) return null;
  if (!Array.isArray(raw.edges) || raw.edges.length > EDGE_LIMIT) return null;
  if (!Array.isArray(raw.accepting)) return null;
  if (!raw.states.every(isStateId)) return null;
  const states = [...raw.states].sort((a, b) => a - b);
  const known = new Set(states);
  if (known.size !== states.length) return null;
  const inGraph = (id) => known.has(id);
  const start = raw.start === null || raw.start === undefined ? null : raw.start;
  const sink = raw.sink === null || raw.sink === undefined ? null : raw.sink;
  if (start !== null && !inGraph(start)) return null;
  if (sink !== null && !inGraph(sink)) return null;
  if (!raw.accepting.every(inGraph)) return null;
  const edges = [];
  for (const edge of raw.edges) {
    if (!isObject(edge) || !inGraph(edge.from) || !inGraph(edge.to) || typeof edge.label !== 'string') return null;
    // Control, non-ASCII and bidi characters become visible escapes; length is capped.
    edges.push({ from: edge.from, to: edge.to, label: capText(escapeControls(edge.label), LABEL_KEEP) });
  }
  const accepting = [...new Set(raw.accepting)].sort((a, b) => a - b);
  return { kind: typeof raw.kind === 'string' ? raw.kind : '', states, start, accepting, sink, edges };
}

export const hasState = (graph, id) => graph.states.includes(id);

// ---------------------------------------------------------------- merging parallel edges

// One edge per (from, to): labels joined with " | " in first-seen order, duplicates dropped.
// `labels` keeps the parts so a view can draw epsilon differently from a character label.
export function mergeEdges(edges) {
  const groups = new Map();
  for (const edge of edges) {
    const key = edge.from + '>' + edge.to;
    if (!groups.has(key)) groups.set(key, { from: edge.from, to: edge.to, labels: [] });
    const group = groups.get(key);
    if (!group.labels.includes(edge.label)) group.labels.push(edge.label);
  }
  return [...groups.values()]
    .sort((a, b) => a.from - b.from || a.to - b.to)
    .map((group) => ({ from: group.from, to: group.to, label: group.labels.join(LABEL_JOIN), labels: group.labels }));
}

// Text drawn on an arrow: epsilon shows as the symbol ε.
export const drawnLabel = (labels) => capLabel(labels.map((part) => (part === EPSILON ? 'ε' : part)).join(LABEL_JOIN));

export const capLabel = (label) => {
  const chars = Array.from(label);
  return chars.length > LABEL_CAP ? chars.slice(0, LABEL_CAP - 1).join('') + '…' : label;
};

// ---------------------------------------------------------------- layered layout

// BFS layers from the start state (then from the lowest unreached state, one layer further
// right, so unreachable states are still drawn). Order inside a layer is discovery order.
export function assignLayers(graph, merged) {
  const out = new Map(graph.states.map((id) => [id, []]));
  for (const edge of merged) out.get(edge.from).push(edge.to);
  const layerOf = new Map();
  const columns = [];
  const place = (id, layer) => {
    layerOf.set(id, layer);
    while (columns.length <= layer) columns.push([]);
    columns[layer].push(id);
  };
  const touched = new Set();
  for (const edge of merged) {
    touched.add(edge.from);
    touched.add(edge.to);
  }
  const roots = graph.start === null ? graph.states : [graph.start, ...graph.states];
  const isolated = [];
  for (const root of roots) {
    if (layerOf.has(root)) continue;
    if (!touched.has(root) && root !== graph.start) {
      isolated.push(root); // no edge at all: shares one extra column with the other such states
      continue;
    }
    const base = columns.length === 0 ? 0 : columns.length;
    place(root, base);
    const queue = [root];
    for (let head = 0; head < queue.length; head += 1) {
      const id = queue[head];
      for (const next of out.get(id)) {
        if (layerOf.has(next)) continue;
        place(next, layerOf.get(id) + 1);
        queue.push(next);
      }
    }
  }
  const shared = columns.length; // one column to the right of everything else
  for (const id of isolated) place(id, shared);
  return { layerOf, columns };
}

function unit(dx, dy) {
  const length = Math.hypot(dx, dy) || 1;
  return [dx / length, dy / length];
}

// A small filled triangle whose tip is (tx, ty) and which points along (ux, uy).
function arrowHead(tx, ty, ux, uy) {
  const bx = tx - ux * ARROW;
  const by = ty - uy * ARROW;
  const px = -uy * (ARROW * 0.45);
  const py = ux * (ARROW * 0.45);
  return 'M' + num(tx) + ' ' + num(ty) + 'L' + num(bx + px) + ' ' + num(by + py) + 'L' + num(bx - px) + ' ' + num(by - py) + 'Z';
}

// Pure function of the graph: same input, same output (all numbers are rounded strings).
export function layoutGraph(graph) {
  const merged = mergeEdges(graph.edges);
  const { layerOf, columns } = assignLayers(graph, merged);
  const pos = new Map();
  columns.forEach((ids, layer) => ids.forEach((id, row) => pos.set(id, { x: PAD_X + layer * COL_W, y: PAD_Y + row * ROW_H })));
  const pairs = new Set(merged.map((edge) => edge.from + '>' + edge.to));
  const accepting = new Set(graph.accepting);
  const box = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  const grow = (x, y, pad) => {
    box.minX = Math.min(box.minX, x - pad);
    box.minY = Math.min(box.minY, y - pad);
    box.maxX = Math.max(box.maxX, x + pad);
    box.maxY = Math.max(box.maxY, y + pad);
  };

  const nodes = graph.states.map((id) => {
    const { x, y } = pos.get(id);
    grow(x, y, RADIUS + 14);
    return { id, x: num(x), y: num(y), nx: x, ny: y, layer: layerOf.get(id), start: id === graph.start, accepting: accepting.has(id), sink: id === graph.sink };
  });

  const edges = merged.map((edge) => {
    const a = pos.get(edge.from);
    const b = pos.get(edge.to);
    const text = drawnLabel(edge.labels);
    if (edge.from === edge.to) {
      const sx = a.x - 9;
      const ex = a.x + 9;
      const sy = a.y - 17.9;
      const cx1 = a.x - 30;
      const cx2 = a.x + 30;
      const cy = a.y - 62;
      const [ux, uy] = unit(ex - cx2, sy - cy);
      const lx = a.x;
      const ly = a.y - 58;
      grow(lx, ly, 60);
      return {
        from: edge.from, to: edge.to, label: edge.label, text, loop: true, lx: num(lx), ly: num(ly - 4),
        d: 'M' + num(sx) + ' ' + num(sy) + 'C' + num(cx1) + ' ' + num(cy) + ' ' + num(cx2) + ' ' + num(cy) + ' ' + num(ex) + ' ' + num(sy + 0.1),
        head: arrowHead(ex, sy + 0.1, ux, uy),
      };
    }
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const length = Math.hypot(dx, dy);
    const [nx, ny] = unit(-dy, dx);
    let bend = 0;
    if (pairs.has(edge.to + '>' + edge.from)) bend = 26;
    else if (layerOf.get(edge.to) - layerOf.get(edge.from) !== 1) bend = Math.min(40 + length * 0.15, 140);
    const mx = (a.x + b.x) / 2 + nx * bend * 2;
    const my = (a.y + b.y) / 2 + ny * bend * 2;
    const [u1x, u1y] = unit(mx - a.x, my - a.y);
    const [u2x, u2y] = unit(b.x - mx, b.y - my);
    const p0x = a.x + u1x * RADIUS;
    const p0y = a.y + u1y * RADIUS;
    const tipX = b.x - u2x * RADIUS;
    const tipY = b.y - u2y * RADIUS;
    const peakX = 0.25 * p0x + 0.5 * mx + 0.25 * tipX;
    const peakY = 0.25 * p0y + 0.5 * my + 0.25 * tipY;
    grow(peakX, peakY, 40);
    return {
      from: edge.from, to: edge.to, label: edge.label, text, loop: false, lx: num(peakX), ly: num(peakY - 7),
      d: 'M' + num(p0x) + ' ' + num(p0y) + 'Q' + num(mx) + ' ' + num(my) + ' ' + num(tipX) + ' ' + num(tipY),
      head: arrowHead(tipX, tipY, u2x, u2y),
    };
  });

  let startArrow = null;
  if (graph.start !== null) {
    const s = pos.get(graph.start);
    const tx = s.x - RADIUS;
    grow(tx - 50, s.y, 14);
    startArrow = { d: 'M' + num(tx - 44) + ' ' + num(s.y) + 'L' + num(tx - ARROW) + ' ' + num(s.y), head: arrowHead(tx, s.y, 1, 0), tx: num(tx - 46), ty: num(s.y - 8) };
  }

  const minX = nodes.length === 0 ? 0 : box.minX - MARGIN;
  const minY = nodes.length === 0 ? 0 : box.minY - MARGIN;
  const width = nodes.length === 0 ? 0 : Math.ceil(box.maxX + MARGIN - minX);
  const height = nodes.length === 0 ? 0 : Math.ceil(box.maxY + MARGIN - minY);
  return { nodes, edges, startArrow, layers: columns.length, viewBox: [num(minX), num(minY), width, height].join(' '), width, height, offsetX: minX, offsetY: minY };
}

// ---------------------------------------------------------------- text alternatives

const listStates = (ids) => {
  const shown = ids.slice(0, ACCEPT_LIST_CAP).join(', ');
  return ids.length > ACCEPT_LIST_CAP ? shown + ' and ' + (ids.length - ACCEPT_LIST_CAP) + ' more' : shown;
};

// The text summary: state count, edge count (merged), start, accepting states, dead state.
export function summaryText(side, stage, graph) {
  const edgeCount = mergeEdges(graph.edges).length;
  const parts = [SIDE_NAME[side] + ', ' + STAGE_NAME[stage] + ': ' + plural(graph.states.length, 'state') + ', ' + plural(edgeCount, 'edge') + ' (parallel arrows merged).'];
  parts.push(graph.start === null ? 'No start state.' : 'Start state ' + graph.start + '.');
  parts.push(graph.accepting.length === 0 ? 'No accepting states.' : (graph.accepting.length === 1 ? 'Accepting state ' : 'Accepting states ') + listStates(graph.accepting) + '.');
  if (graph.sink !== null) parts.push('Dead state ' + graph.sink + ' (it can never reach an accepting state).');
  return parts.join(' ');
}

// Why there is no graph, in words: Not built / Omitted: reason / unreadable.
export function stageMessage(info) {
  switch (info.kind) {
    case 'missing':
      return 'Not built. The comparison stopped before this automaton was constructed, so there is nothing to draw and no table.';
    case 'omitted':
      return 'Omitted: ' + info.reason + '. The server sent no states or edges for this stage, so neither the graph nor the table can be shown. The comparison result is not affected.';
    case 'invalid':
      return 'The graph data for this stage was not in the expected form, so it is not shown.';
    default:
      return '';
  }
}

// One row per state: id, role tags and the merged outgoing transitions (label then target).
export function tableRows(graph) {
  const merged = mergeEdges(graph.edges);
  return graph.states.map((id) => {
    const tags = [];
    if (id === graph.start) tags.push('start');
    if (graph.accepting.includes(id)) tags.push('accepting');
    if (id === graph.sink) tags.push('dead');
    return { id, tags, transitions: merged.filter((edge) => edge.from === id).map((edge) => ({ label: edge.label, labels: edge.labels, to: edge.to })) };
  });
}

// Plain wording for a state's role, used for tooltips and accessible names.
export const roleText = (tags) => (tags.length === 0 ? 'ordinary state' : tags.map((tag) => (tag === 'dead' ? 'dead state' : tag + ' state')).join(', '));

// Message when the state a trace row pointed at cannot be shown.
export function highlightMessage(id, info) {
  if (info.kind !== 'ok') return 'State ' + id + ' cannot be marked because the minimized DFA is not available.';
  return hasState(info.graph, id) ? '' : 'State ' + id + ' is not a state of this minimized DFA.';
}
