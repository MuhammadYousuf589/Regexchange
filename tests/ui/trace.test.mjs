// Trace tab logic: outcome classification, response validation, summary wording, windowing,
// escaping, sequencing and the api.trace failure mapping (with a stubbed fetch).
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { trace as apiTrace } from '../../src/regex_change/static/js/api.js';
import { visible } from '../../src/regex_change/static/js/format.js';
import { TRUNCATED, classifyToast } from '../../src/regex_change/static/js/logic.js';
import {
  MAX_STATE_ID,
  TRACE_CAP,
  UNEXPECTED_TEXT,
  buildRows,
  classifyTrace,
  counterText,
  createBusyOwner,
  createExactInput,
  deadStateOf,
  effectiveInput,
  exampleChips,
  exceedsLimit,
  failureMessage,
  inputProblem,
  normalizeNewlines,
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
  validateTrace,
  windowRows,
} from '../../src/regex_change/static/js/trace-logic.js';

const complete = (input, states, accepted) => ({
  schema_version: '1.0', dialect: 'ascii-fullmatch-v1', status: 'COMPLETE', pattern_valid: true,
  accepted, states, input_length: Array.from(input).length, reason: null,
});
const inconclusive = (input, reason = 'DFA state budget exceeded (limit 2000); no trace result is claimed') => ({
  schema_version: '1.0', dialect: 'ascii-fullmatch-v1', status: 'INCONCLUSIVE', pattern_valid: true,
  accepted: null, states: null, input_length: Array.from(input).length, reason,
});

test('accepted true, false and null are three different outcomes; null is never a rejection', () => {
  assert.equal(classifyTrace(complete('a', [0, 1], true)), 'accepted');
  assert.equal(classifyTrace(complete('a', [0, 1], false)), 'rejected');
  assert.equal(classifyTrace(inconclusive('a')), 'inconclusive');
  assert.notEqual(classifyTrace(inconclusive('a')), 'rejected');
  // undefined / missing accepted must not read as a rejection either
  assert.equal(classifyTrace({ accepted: undefined }), 'inconclusive');
  assert.equal(classifyTrace({}), 'inconclusive');
  assert.equal(classifyTrace({ accepted: 0 }), 'inconclusive');
  assert.equal(classifyTrace({ accepted: 'false' }), 'inconclusive');
});

test('validateTrace accepts the shapes the server produces', () => {
  assert.ok(validateTrace(complete('', [0], false), ''));
  assert.ok(validateTrace(complete('ab', [0, 1, 2], true), 'ab'));
  assert.ok(validateTrace(inconclusive('ab'), 'ab'));
  assert.ok(validateTrace(inconclusive(''), ''));
});

test('validateTrace rejects status and accepted mismatches', () => {
  const ok = complete('ab', [0, 1, 2], true);
  const bad = (patch, input = 'ab') => !validateTrace({ ...ok, ...patch }, input);
  assert.ok(bad({ accepted: null })); // COMPLETE needs a boolean
  assert.ok(bad({ accepted: 'true' }));
  assert.ok(bad({ accepted: 1 }));
  assert.ok(bad({ states: [0, 1] })); // length must be input_length + 1
  assert.ok(bad({ states: [0, 1, 2, 3] }));
  assert.ok(bad({ states: null }));
  assert.ok(bad({ states: [0, 1, '2'] }));
  assert.ok(bad({ states: [0, 1, -1] }));
  assert.ok(bad({ states: [0, 1, 1.5] }));
  assert.ok(bad({ reason: 'x' })); // COMPLETE carries no reason
  assert.ok(bad({ pattern_valid: false }));
  assert.ok(bad({ input_length: 3 })); // not the length that was sent
  assert.ok(bad({ status: 'INVALID' }));
  assert.ok(bad({ status: 'complete' }));
  const inc = inconclusive('ab');
  const badInc = (patch) => !validateTrace({ ...inc, ...patch }, 'ab');
  assert.ok(badInc({ accepted: false })); // INCONCLUSIVE needs null
  assert.ok(badInc({ accepted: true }));
  assert.ok(badInc({ states: [0, 1, 2] }));
  assert.ok(badInc({ reason: '' }));
  assert.ok(badInc({ reason: null }));
  assert.ok(badInc({ pattern_valid: false }));
  for (const junk of [null, undefined, 'x', 3, [], []]) assert.ok(!validateTrace(junk, 'ab'));
});

test('summary wording covers every pair and an inconclusive side never compares', () => {
  assert.equal(traceSummary('accepted', 'accepted'), 'Both accept');
  assert.equal(traceSummary('rejected', 'rejected'), 'Both reject');
  assert.equal(traceSummary('accepted', 'rejected'), 'Old accepts, new rejects (this is a removed example)');
  assert.equal(traceSummary('rejected', 'accepted'), 'New accepts, old rejects (added example)');
  const cannot = 'Cannot compare — at least one trace is inconclusive';
  for (const other of ['accepted', 'rejected', 'inconclusive']) {
    assert.equal(traceSummary('inconclusive', other), cannot);
    assert.equal(traceSummary(other, 'inconclusive'), cannot);
  }
  assert.equal(summaryKind('inconclusive', 'rejected'), 'unknown');
  assert.equal(summaryKind('accepted', 'rejected'), 'removed');
  assert.equal(summaryKind('rejected', 'accepted'), 'added');
  assert.equal(summaryKind('rejected', 'rejected'), 'same');
});

test('row windowing keeps the first rows and the final row, never thousands of nodes by default', () => {
  assert.deepEqual(windowRows(1, false), { head: 1, tail: 0, hidden: 0 });
  assert.deepEqual(windowRows(TRACE_CAP, false), { head: TRACE_CAP, tail: 0, hidden: 0 });
  assert.deepEqual(windowRows(TRACE_CAP + 1, false), { head: TRACE_CAP - 1, tail: 1, hidden: 1 });
  const big = windowRows(4097, false);
  assert.equal(big.head + big.tail, TRACE_CAP);
  assert.equal(big.hidden, 4097 - TRACE_CAP);
  assert.deepEqual(windowRows(4097, true), { head: 4097, tail: 0, hidden: 0 });
  for (const total of [1, 2, 199, 200, 201, 500, 4097]) {
    const w = windowRows(total, false);
    assert.equal(w.head + w.tail + w.hidden, total); // every row is drawn, tail-kept or counted as hidden
    assert.ok(w.head + w.tail <= TRACE_CAP, 'never more than the cap in the DOM: ' + total);
    assert.equal(w.hidden > 0, total > TRACE_CAP);
    assert.equal(w.tail, total > TRACE_CAP ? 1 : 0); // the final row is always kept when rows are hidden
  }
});

test('rows: step 0 is the start, the last step is final, the dead state is marked', () => {
  const rows = buildRows('ab', [0, 2, 1], 1);
  assert.equal(rows.length, 3);
  assert.deepEqual(rows[0], { step: 0, char: null, state: 0, start: true, final: false, dead: false });
  assert.deepEqual(rows[1], { step: 1, char: 'a', state: 2, start: false, final: false, dead: false });
  assert.deepEqual(rows[2], { step: 2, char: 'b', state: 1, start: false, final: true, dead: true });
  const single = buildRows('', [0], null);
  assert.equal(single.length, 1);
  assert.ok(single[0].start && single[0].final && !single[0].dead);
  assert.ok(buildRows('a', [0, 0], null).every((row) => !row.dead)); // no sink: nothing is labelled dead
  assert.equal(buildRows('\n', [0, 1], null)[1].char, '\n');
});

test('control characters and spaces are legible in the escaped view and for screen readers', () => {
  assert.equal(visible('a\nb'), 'a\\x0ab');
  assert.equal(visible('\x00\x7f \\'), '\\x00\\x7f␣\\\\');
  assert.equal(spokenChar(' '), 'space');
  assert.equal(spokenChar('\n'), 'newline');
  assert.equal(spokenChar('\t'), 'tab');
  assert.equal(spokenChar('\r'), 'carriage return');
  assert.equal(spokenChar('\\'), 'backslash');
  assert.equal(spokenChar('\x01'), 'control character');
  assert.equal(spokenChar('\x7f'), 'control character');
  assert.equal(spokenChar('a'), null);
});

test('a placed witness keeps its raw CR even though the textarea stores LF', () => {
  assert.equal(normalizeNewlines('a\r\nb\rc\nd'), 'a\nb\nc\nd');
  assert.equal(effectiveInput('a\rb', 'a\nb'), 'a\rb'); // box still shows the placed text
  assert.equal(effectiveInput('a\rb', 'a\nbX'), 'a\nbX'); // edited: the typed text wins
  assert.equal(effectiveInput(null, 'a\nb'), 'a\nb');
  assert.equal(effectiveInput('', ''), ''); // the empty witness stays the empty string
  assert.equal(effectiveInput('x', ''), '');
  assert.equal(effectiveInput('\x00\x1f', '\x00\x1f'), '\x00\x1f');
});

test('dead state comes from the minimized graph and is absent when the graph is', () => {
  const graphs = { old: { minimized: { sink: 1 }, dfa: { sink: 5 } }, new: { minimized: { sink: null } } };
  assert.equal(deadStateOf({ graphs }, 'old'), 1); // not the unminimized dfa sink
  assert.equal(deadStateOf({ graphs }, 'new'), null);
  assert.equal(deadStateOf({}, 'old'), null);
  assert.equal(deadStateOf({ graphs: null }, 'old'), null);
  assert.equal(deadStateOf({ graphs: { old: { minimized: { sink: -1 } } } }, 'old'), null);
  assert.equal(deadStateOf({ graphs: { old: { minimized: { sink: '1' } } } }, 'old'), null);
  assert.equal(deadStateOf(null, 'old'), null);
});

test('example chips use the witnesses that exist and keep "" distinct from none', () => {
  const report = (added, removed) => ({ added: { witness: added }, removed: { witness: removed } });
  assert.deepEqual(exampleChips(report('ab', 'c')), [
    { label: 'Added witness', value: 'ab' },
    { label: 'Removed witness', value: 'c' },
    { label: 'Empty string', value: '' },
  ]);
  assert.deepEqual(exampleChips(report(null, null)), [{ label: 'Empty string', value: '' }]);
  assert.deepEqual(exampleChips(report('', 'x')), [
    { label: 'Added witness (empty string)', value: '' },
    { label: 'Removed witness', value: 'x' },
  ]);
});

test('counter, limit and lede wording', () => {
  assert.equal(counterText('', 4096), '0/4096');
  assert.equal(counterText('a\nb', 4096), '3/4096');
  assert.equal(validLimit(100), 100);
  assert.equal(validLimit(0), 4096);
  assert.equal(validLimit('9'), 4096);
  assert.equal(validLimit(undefined), 4096);
  assert.equal(targetLabel(false), 'Tracing the compared patterns: ');
  assert.equal(targetLabel(true), 'Tracing the previously compared patterns: ');
  assert.match(inputProblem('non_ascii_input', 4, 4096), /ASCII/);
  assert.match(inputProblem('non_ascii_input', 4, 4096), /position 5/);
  assert.match(inputProblem('trace_input_too_long', 4096, 4096), /4096/);
  assert.ok(inputProblem('something_else', 0, 4096).length > 0);
});

test('runSides runs the sides strictly one after the other and stops at the first failure', async () => {
  const log = [];
  let active = 0;
  let overlap = false;
  const send = async (side) => {
    active += 1;
    overlap = overlap || active > 1;
    log.push('start ' + side);
    await new Promise((resolve) => setTimeout(resolve, 5));
    log.push('end ' + side);
    active -= 1;
    return { kind: 'trace', trace: { side } };
  };
  const done = await runSides(send, ['old', 'new'], () => true);
  assert.equal(overlap, false);
  assert.deepEqual(log, ['start old', 'end old', 'start new', 'end new']);
  assert.deepEqual(done, { kind: 'done', traces: { old: { side: 'old' }, new: { side: 'new' } } });

  const calls = [];
  const failing = async (side) => {
    calls.push(side);
    return { kind: 'busy' };
  };
  const stopped = await runSides(failing, ['old', 'new'], () => true);
  assert.deepEqual(calls, ['old']); // the second request is never sent
  assert.deepEqual(stopped, { kind: 'stopped', side: 'old', outcome: { kind: 'busy' } });

  const second = async (side) => (side === 'old' ? { kind: 'trace', trace: 1 } : { kind: 'network' });
  assert.equal((await runSides(second, ['old', 'new'], () => true)).side, 'new');
});

test('runSides drops an out-of-order answer', async () => {
  let current = true;
  const sent = [];
  const send = async (side) => {
    sent.push(side);
    current = false; // a newer run replaced this one while the request was in flight
    return { kind: 'trace', trace: {} };
  };
  assert.deepEqual(await runSides(send, ['old', 'new'], () => current), { kind: 'stale' });
  assert.deepEqual(sent, ['old']);
});

test('real worker trace payloads validate, and their state ids belong to the minimized graph', (t) => {
  if (!process.env.REAL_TRACES) return t.skip('REAL_TRACES not set (run through pytest)');
  const traces = JSON.parse(readFileSync(process.env.REAL_TRACES, 'utf8'));
  const seen = new Set();
  for (const { label, input, payload, report } of traces) {
    assert.equal(validateTrace(payload, input), true, label);
    const kind = classifyTrace(payload);
    seen.add(kind);
    if (kind === 'inconclusive') {
      assert.equal(payload.states, null, label);
      continue;
    }
    // the same pattern was compared with itself, so both sides' graphs describe this trace
    for (const side of ['old', 'new']) {
      const graph = report.graphs[side].minimized;
      const where = label + ' (' + side + ')';
      for (const state of payload.states) assert.ok(graph.states.includes(state), where + ': state ' + state);
      assert.equal(payload.states[0], graph.start, where);
      const final = payload.states[payload.states.length - 1];
      assert.equal(graph.accepting.includes(final), payload.accepted, where);
      const dead = deadStateOf(report, side);
      assert.equal(dead, graph.sink, where);
      if (dead !== null && final === dead) assert.equal(payload.accepted, false, where);
      // the dead state is absorbing: once entered, the trace never leaves it
      const first = dead === null ? -1 : payload.states.indexOf(dead);
      if (first >= 0) assert.ok(payload.states.slice(first).every((state) => state === dead), where);
    }
  }
  for (const needed of ['accepted', 'rejected', 'inconclusive']) assert.ok(seen.has(needed), 'missing real shape: ' + needed);
  assert.ok(traces.some((entry) => entry.input === '' && entry.payload.states && entry.payload.states.length === 1));
  assert.ok(traces.some((entry) => entry.input.length === 4096 && entry.payload.states.length === 4097));
});

test('busy is always released, even when the work throws', async () => {
  const calls = [];
  const setBusy = (on) => calls.push(on);
  const failed = await runGuarded(setBusy, async () => {
    throw new Error('boom');
  });
  assert.deepEqual(failed, { ok: false });
  assert.deepEqual(calls, [true, false]);
  calls.length = 0;
  const sync = await runGuarded(setBusy, () => {
    throw new TypeError('sync throw');
  });
  assert.equal(sync.ok, false);
  assert.deepEqual(calls, [true, false]);
  calls.length = 0;
  const fine = await runGuarded(setBusy, async () => 42);
  assert.deepEqual(fine, { ok: true, value: 42 });
  assert.deepEqual(calls, [true, false]);
  // a throwing send inside runSides is caught by the guard too
  calls.length = 0;
  const viaSides = await runGuarded(setBusy, () =>
    runSides(
      async () => {
        throw new Error('network layer bug');
      },
      ['old', 'new'],
      () => true,
    ),
  );
  assert.equal(viaSides.ok, false);
  assert.deepEqual(calls, [true, false]);
});

test('busy is released only by the run that took it', () => {
  const calls = [];
  const owner = createBusyOwner((on) => calls.push(on));
  owner.set(1, true);
  owner.set(2, false); // a different run must not clear it
  assert.deepEqual(calls, [true]);
  assert.equal(owner.holder(), 1);
  owner.set(1, false);
  assert.deepEqual(calls, [true, false]);
  assert.equal(owner.holder(), null);
  owner.set(1, false); // already released: no second release
  assert.deepEqual(calls, [true, false]);
});

test('failure messages are never empty and never show raw server text unescaped', () => {
  const inputs = [
    undefined, null, 'x', 7, [], {}, { kind: 'mystery' }, { kind: 'error' }, { kind: 'error', message: '' },
    { kind: 'error', message: '   ' }, { kind: 'invalid' }, { kind: 'invalid', diagnostics: [] },
    { kind: 'invalid', diagnostics: [{ side: 'old' }] }, { kind: 'invalid', diagnostics: [null, 3] },
    { kind: 'request-error' }, { kind: 'timeout', message: '' }, { kind: 'network' },
  ];
  for (const failure of inputs) {
    const text = failureMessage(failure);
    assert.equal(typeof text, 'string');
    assert.ok(text.trim().length > 0, JSON.stringify(failure));
  }
  assert.equal(failureMessage({ kind: 'mystery' }), UNEXPECTED_TEXT);
  assert.equal(failureMessage({ kind: 'error', message: 'Could not reach it.' }), 'Could not reach it.');
  // a trace 422 that names the old/new side (a pattern problem) shows its diagnostic text, escaped and capped
  const invalid = failureMessage({ kind: 'invalid', diagnostics: [{ side: 'old', message: 'bad \x00 token' }] });
  assert.match(invalid, /bad \\x00 token/);
  assert.match(invalid, /Run Compare again/);
  assert.ok(failureMessage({ kind: 'invalid', diagnostics: [{ side: 'new', message: 'z'.repeat(5000) }] }).length < 700);
  assert.ok(!/HTTP|\b\d{3}\b/.test(failureMessage({ kind: 'request-error' })));
});

test('api.trace turns a 422 that names the old or new side into a message-bearing failure', async () => {
  const body = { status: 'INVALID', diagnostics: [{ code: 'syntax_error', message: 'unmatched (', side: 'old', start: 0, end: 1 }] };
  stub(422, body);
  const outcome = await apiTrace('(', 'a');
  assert.equal(outcome.kind, 'invalid');
  assert.match(failureMessage(outcome), /unmatched \(/);
});

test('placed witness lifecycle: an edit always wins, including a retype of the same text', () => {
  const exact = createExactInput();
  assert.equal(exact.resolve('a\nb'), 'a\nb');
  exact.place('a\rb'); // "Trace this" on a witness with a raw CR; the box holds a\nb
  assert.equal(exact.resolve('a\nb'), 'a\rb');
  assert.equal(exact.resolve('a\nbc'), 'a\nbc'); // text differs: typed text
  exact.clear(); // the input event: select-all + Enter produces the same normalised text
  assert.equal(exact.resolve('a\nb'), 'a\nb');
  exact.place('x\r');
  exact.clear(); // a new compare result clears it as well
  assert.equal(exact.resolve('x\n'), 'x\n');
  exact.place('');
  assert.equal(exact.resolve(''), '');
  exact.clear();
  assert.equal(exact.resolve('q'), 'q');
});

test('capping happens before escaping and long text is never escaped in full', () => {
  assert.equal(shownCapped('abc', 10), 'abc');
  assert.equal(shownCapped('a\nb', 10), 'a\\x0ab');
  assert.equal(shownCapped('x'.repeat(10), 10), 'x'.repeat(10)); // exactly at the cap: not cut
  assert.equal(shownCapped('x'.repeat(11), 10), 'x'.repeat(10) + TRUNCATED);
  const control = shownCapped('\n'.repeat(30), 5);
  assert.equal(control, '\\x0a'.repeat(5) + TRUNCATED); // escape expansion cannot exceed cap characters
  assert.equal(shownCapped('', 5), '');
  const huge = 'q'.repeat(5_000_000);
  const start = process.hrtime.bigint();
  assert.equal(shownCapped(huge, 40), 'q'.repeat(40) + TRUNCATED);
  assert.ok(Number(process.hrtime.bigint() - start) / 1e6 < 50, 'must not walk the whole string');
  assert.equal(shownCapped('😀'.repeat(50), 4), '\\u{1f600}'.repeat(4) + TRUNCATED);
});

test('over-limit values are detected cheaply and refused with a plain message', () => {
  assert.equal(exceedsLimit('a'.repeat(4096), 4096), false);
  assert.equal(exceedsLimit('a'.repeat(4097), 4096), true);
  assert.equal(exceedsLimit('😀'.repeat(4096), 4096), false); // limit counts code points
  assert.equal(exceedsLimit('x'.repeat(20_000_000), 4096), true);
  assert.equal(exceedsLimit('', 4096), false);
  assert.match(placeProblem(4096), /longer than the limit of 4096/);
});

test('state ids must be safe integers within the bound', () => {
  const ok = (states, input) => validateTrace(complete(input, states, true), input);
  assert.ok(ok([0, MAX_STATE_ID], 'a'));
  assert.ok(!ok([0, MAX_STATE_ID + 1], 'a'));
  assert.ok(!ok([0, Number.MAX_SAFE_INTEGER], 'a'));
  assert.ok(!ok([0, 2 ** 53], 'a'));
  assert.ok(!ok([0, 1e21], 'a'));
  assert.ok(!ok([0, Infinity], 'a'));
  assert.ok(!ok([0, NaN], 'a'));
  assert.ok(!ok([0, -0.5], 'a'));
  const graph = (sink) => ({ graphs: { old: { minimized: { sink } } } });
  assert.equal(deadStateOf(graph(MAX_STATE_ID), 'old'), MAX_STATE_ID);
  assert.equal(deadStateOf(graph(MAX_STATE_ID + 1), 'old'), null);
  assert.equal(deadStateOf(graph(2 ** 53), 'old'), null);
  assert.equal(deadStateOf(graph(Number.MAX_SAFE_INTEGER), 'old'), null);
  assert.equal(deadStateOf(graph(1.5), 'old'), null);
  assert.equal(deadStateOf(graph(Infinity), 'old'), null);
});

test('toast de-duplication: identical text never stacks, a different action replaces', () => {
  const a = { label: 'Retry', run: () => {} };
  const b = { label: 'Retry', run: () => {} };
  assert.deepEqual(classifyToast([], 'x', null), { kind: 'add', index: -1 });
  const live = [{ message: 'Another request is already running.', action: null }];
  for (let press = 0; press < 12; press += 1) {
    assert.deepEqual(classifyToast(live, 'Another request is already running.', undefined), { kind: 'refresh', index: 0 });
  }
  assert.equal(classifyToast(live, 'other text', null).kind, 'add');
  const withAction = [{ message: 'busy', action: a }];
  assert.equal(classifyToast(withAction, 'busy', a).kind, 'refresh'); // same action object
  assert.deepEqual(classifyToast(withAction, 'busy', b), { kind: 'replace', index: 0 }); // new Retry replaces
  assert.equal(classifyToast(withAction, 'busy', null).kind, 'replace'); // plain text must not hide the Retry toast
  assert.equal(classifyToast([{ message: 'busy', action: null }], 'busy', a).kind, 'replace');
  assert.deepEqual(classifyToast([{ message: 'a', action: null }, { message: 'b', action: null }], 'b', null), { kind: 'refresh', index: 1 });
});

test('the Retry action repeats the input and focus choice of the run that was deferred', () => {
  const runs = [];
  const action = retryFor('ab\n', true, (input, focus) => runs.push([input, focus]));
  assert.equal(action.label, 'Retry');
  action.run();
  action.run();
  assert.deepEqual(runs, [['ab\n', true], ['ab\n', true]]);
  const second = retryFor('', false, (input, focus) => runs.push([input, focus]));
  second.run();
  assert.deepEqual(runs[2], ['', false]); // the empty string stays the empty string
});

// ---------------------------------------------------------------- api.trace with a stub fetch

function stub(status, body, throws) {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, options });
    if (throws) throw new Error('offline');
    return { status, text: async () => (typeof body === 'string' ? body : JSON.stringify(body)), headers: new Map() };
  };
  return calls;
}

test('api.trace posts the pattern and the exact input, then returns a validated trace', async () => {
  const input = 'a\r\n\x00';
  const calls = stub(200, complete(input, [0, 1, 2, 3, 3], false));
  const outcome = await apiTrace('a.*', input);
  assert.equal(outcome.kind, 'trace');
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, '/api/trace');
  assert.deepEqual(JSON.parse(calls[0].options.body), { pattern: 'a.*', input });
  assert.equal(calls[0].options.method, 'POST');
});

test('api.trace keeps inconclusive as its own outcome and refuses inconsistent answers', async () => {
  stub(200, inconclusive('ab'));
  assert.equal((await apiTrace('x', 'ab')).trace.accepted, null);
  stub(200, { ...complete('ab', [0, 1, 2], true), accepted: null });
  assert.equal((await apiTrace('x', 'ab')).kind, 'error');
  stub(200, { ...inconclusive('ab'), accepted: false });
  assert.equal((await apiTrace('x', 'ab')).kind, 'error');
  stub(200, 'not json');
  assert.equal((await apiTrace('x', 'ab')).kind, 'error');
});

test('api.trace maps refusals, busy and failures to plain kinds', async () => {
  const invalid = (side, code, start) => ({ status: 'INVALID', diagnostics: [{ code, message: 'm', side, start, end: start + 1 }] });
  stub(422, invalid('input', 'non_ascii_input', 3));
  assert.deepEqual(await apiTrace('a', 'abcé'), { kind: 'bad-input', code: 'non_ascii_input', start: 3 });
  stub(422, invalid('pattern', 'syntax_error', 0));
  assert.deepEqual(await apiTrace('(', 'a'), { kind: 'bad-pattern' });
  stub(422, { status: 'INVALID', diagnostics: [{ code: 'invalid_request', message: 'm', side: null, start: 0, end: 0 }] });
  assert.equal((await apiTrace('a', 'a')).kind, 'request-error');
  stub(422, 'garbage');
  assert.equal((await apiTrace('a', 'a')).kind, 'error');
  stub(429, { status: 'BUSY' });
  assert.deepEqual(await apiTrace('a', 'a'), { kind: 'busy' });
  for (const status of [500, 503, 408]) {
    stub(status, { status: 'ERROR', message: 'x' });
    const outcome = await apiTrace('a', 'a');
    assert.equal(outcome.kind, 'error');
    assert.ok(!/HTTP|\b\d{3}\b/.test(outcome.message), outcome.message);
  }
  stub(0, '', true);
  const net = await apiTrace('a', 'a');
  assert.equal(net.kind, 'network');
  assert.ok(!/HTTP|\b\d{3}\b/.test(net.message));
});

test('api.trace reports a slow request as a timeout in plain words', async () => {
  const realSet = globalThis.setTimeout;
  globalThis.setTimeout = (fn) => realSet(fn, 0); // make the 20 s guard fire at once
  globalThis.fetch = (url, options) =>
    new Promise((resolve, reject) => {
      options.signal.addEventListener('abort', () => reject(new Error('aborted')));
    });
  try {
    const outcome = await apiTrace('a', 'a');
    assert.equal(outcome.kind, 'timeout');
    assert.match(outcome.message, /took too long/);
  } finally {
    globalThis.setTimeout = realSet;
  }
});
