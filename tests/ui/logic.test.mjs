// UI logic tests for the static front end. Run with `node --test tests/ui` (see
// tests/integration/test_ui_logic.py, which also feeds real engine reports through REAL_REPORTS).
// Only import-safe pure modules are loaded: no DOM is needed.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { cleanDiagnostics, validateReport } from '../../src/regex_change/static/js/api.js';
import { assertAllowedAttributes, isAllowedAttribute } from '../../src/regex_change/static/js/dom.js';
import {
  escapeControls,
  escapedParts,
  toUnitIndex,
  visible,
} from '../../src/regex_change/static/js/format.js';
import {
  MAX_ITEMS,
  MAX_TEXT,
  TRUNCATED,
  VERDICT_KEYS,
  capList,
  capText,
  classifyWitness,
  isPlainPrintable,
  isStale,
  noneLabel,
  positionText,
  sealLabel,
  sealShowsCheck,
} from '../../src/regex_change/static/js/logic.js';
import { createStore } from '../../src/regex_change/static/js/store.js';

const clone = (value) => JSON.parse(JSON.stringify(value));
const metrics = (partial) => ({
  old: { nfa_states: 6, dfa_states: 4, minimized_states: 3 },
  new: { nfa_states: 6, dfa_states: 4, minimized_states: 3 },
  visited_pairs: 2,
  partial,
});
const done = (witness) => ({ complete: true, witness });

function complete(added, removed) {
  const addedNone = added === null;
  const removedNone = removed === null;
  let relation = 'changed';
  if (addedNone && removedNone) relation = 'equivalent';
  else if (removedNone) relation = 'expanded';
  else if (addedNone) relation = 'narrowed';
  return {
    status: 'COMPLETE', relation, equivalent: addedNone && removedNone,
    old_subset_new: removedNone, new_subset_old: addedNone,
    added: done(added), removed: done(removed), metrics: metrics(false), reason: null,
  };
}

const inconclusive = (added = { complete: false, witness: null }) => ({
  status: 'INCONCLUSIVE', relation: null, equivalent: null, old_subset_new: null, new_subset_old: null,
  added, removed: { complete: false, witness: null }, metrics: metrics(true), reason: 'a limit was reached',
});

const SHAPES = {
  equivalent: complete(null, null),
  expanded: complete('', null),
  narrowed: complete(null, 'a'),
  changed: complete('c', 'a'),
  inconclusive: inconclusive(),
  'inconclusive with a proved witness on one side': inconclusive({ complete: true, witness: 'c' }),
};

// ------------------------------------------------------------------ validateReport

test('validateReport accepts every report shape', () => {
  for (const [name, report] of Object.entries(SHAPES)) assert.equal(validateReport(report), true, name);
});

test('validateReport accepts the real engine reports (REAL_REPORTS)', (t) => {
  if (!process.env.REAL_REPORTS) return t.skip('REAL_REPORTS not set (run through pytest)');
  const reports = JSON.parse(readFileSync(process.env.REAL_REPORTS, 'utf8'));
  const seen = new Set();
  for (const { label, report } of reports) {
    assert.equal(validateReport(report), true, label);
    seen.add(report.status === 'COMPLETE' ? report.relation : label);
  }
  for (const needed of ['equivalent', 'expanded', 'narrowed', 'changed', 'inconclusive', 'worker timeout']) {
    assert.ok(seen.has(needed), 'missing real shape: ' + needed);
  }
});

const MUTATIONS = {
  'COMPLETE with an incomplete added direction': (r) => { r.added.complete = false; },
  'COMPLETE with an incomplete removed direction': (r) => { r.removed.complete = false; },
  'COMPLETE with a reason': (r) => { r.reason = 'x'; },
  'COMPLETE with partial metrics': (r) => { r.metrics.partial = true; },
  'COMPLETE with null relation': (r) => { r.relation = null; },
  'COMPLETE with an unknown relation': (r) => { r.relation = 'bigger'; },
  'COMPLETE with an inherited relation key': (r) => { r.relation = 'constructor'; },
  'COMPLETE relation contradicting witnesses': (r) => { r.relation = 'changed'; },
  'COMPLETE equivalent flag flipped': (r) => { r.equivalent = !r.equivalent; },
  'COMPLETE old_subset_new flipped': (r) => { r.old_subset_new = !r.old_subset_new; },
  'COMPLETE new_subset_old flipped': (r) => { r.new_subset_old = !r.new_subset_old; },
  'COMPLETE with null boolean': (r) => { r.equivalent = null; },
  'missing reason key': (r) => { delete r.reason; },
  'non-integer visited_pairs': (r) => { r.metrics.visited_pairs = 1.5; },
  'null visited_pairs': (r) => { r.metrics.visited_pairs = null; },
  'negative visited_pairs': (r) => { r.metrics.visited_pairs = -1; },
  'string visited_pairs': (r) => { r.metrics.visited_pairs = '2'; },
  'missing partial': (r) => { delete r.metrics.partial; },
  'non-boolean witness complete': (r) => { r.added.complete = 'yes'; },
  'incomplete direction carrying a witness': (r) => { r.added = { complete: false, witness: 'x' }; },
  'numeric witness': (r) => { r.added.witness = 5; },
  'missing metrics': (r) => { delete r.metrics; },
  'bad side metrics': (r) => { r.metrics.old.nfa_states = -3; },
  'unknown status': (r) => { r.status = 'DONE'; },
  'lowercase status': (r) => { r.status = 'complete'; },
};

test('validateReport rejects every illegal COMPLETE combination', () => {
  for (const [name, mutate] of Object.entries(MUTATIONS)) {
    for (const base of ['equivalent', 'expanded', 'narrowed', 'changed']) {
      const report = clone(SHAPES[base]);
      mutate(report);
      // a mutation can be a no-op for a given base (e.g. already-null witness); skip those
      if (JSON.stringify(report) === JSON.stringify(SHAPES[base])) continue;
      assert.equal(validateReport(report), false, name + ' on ' + base);
    }
  }
});

const INCONCLUSIVE_MUTATIONS = {
  'incomplete added direction with a witness': (r) => { r.added = { complete: false, witness: 'c' }; },
  'incomplete removed direction with a witness': (r) => { r.removed = { complete: false, witness: '' }; },
  'relation set': (r) => { r.relation = 'equivalent'; },
  'equivalent false': (r) => { r.equivalent = false; },
  'old_subset_new set': (r) => { r.old_subset_new = true; },
  'new_subset_old set': (r) => { r.new_subset_old = false; },
  'empty reason': (r) => { r.reason = ''; },
  'null reason': (r) => { r.reason = null; },
  'non-string reason': (r) => { r.reason = 7; },
  'partial false': (r) => { r.metrics.partial = false; },
  'missing reason key': (r) => { delete r.reason; },
};

test('validateReport rejects every illegal INCONCLUSIVE combination', () => {
  for (const [name, mutate] of Object.entries(INCONCLUSIVE_MUTATIONS)) {
    const report = clone(SHAPES.inconclusive);
    mutate(report);
    assert.equal(validateReport(report), false, name);
  }
});

test('validateReport rejects non-objects', () => {
  for (const value of [null, undefined, 3, 'x', [], [SHAPES.equivalent], true]) assert.equal(validateReport(value), false);
});

// ------------------------------------------------------------------ witnesses

test('classifyWitness separates null, empty string and text in all four states', () => {
  assert.deepEqual(classifyWitness({ complete: true, witness: null }), { kind: 'none-proved', complete: true, empty: false });
  assert.deepEqual(classifyWitness({ complete: false, witness: null }), { kind: 'unknown', complete: false, empty: false });
  assert.deepEqual(classifyWitness({ complete: true, witness: '' }), { kind: 'witness', complete: true, empty: true });
  assert.deepEqual(classifyWitness({ complete: true, witness: 'a' }), { kind: 'witness', complete: true, empty: false });
  assert.deepEqual(classifyWitness({ complete: true, witness: '0' }), { kind: 'witness', complete: true, empty: false });
});

test('isPlainPrintable allows only 0x20..0x7e', () => {
  assert.equal(isPlainPrintable(''), true);
  assert.equal(isPlainPrintable('a b~'), true);
  for (const bad of ['\n', '\x1b', '\x00', '\x7f', 'é', '‮', 'a\tb']) assert.equal(isPlainPrintable(bad), false);
});

// ------------------------------------------------------------------ escaping

test('visible distinguishes a real newline from the text \\x0a', () => {
  assert.equal(visible('\n'), '\\x0a');
  assert.equal(visible('\\x0a'), '\\\\x0a');
  assert.notEqual(visible('\n'), visible('\\x0a'));
  assert.equal(visible('\\'), '\\\\');
});

test('visible escapes spaces, control, bidi and astral characters', () => {
  assert.equal(visible('a b'), 'a␣b');
  assert.equal(visible('\x1b\x00\x7f'), '\\x1b\\x00\\x7f');
  assert.equal(visible('‮'), '\\u{202e}');
  assert.equal(visible('⁦‏؜'), '\\u{2066}\\u{200f}\\u{61c}');
  assert.equal(visible('\u{1f600}'), '\\u{1f600}');
  assert.ok(!/[^\x20-\x7e]/.test(visible('x‮y\n\x00\u{1f600}')));
});

test('echo escaping keeps backslashes and spaces but still hides bidi and control characters', () => {
  const echo = { backslash: false, space: false };
  assert.equal(visible('\\d+ x', echo), '\\d+ x');
  assert.equal(visible('a‮b\n', echo), 'a\\u{202e}b\\x0a');
  assert.equal(escapeControls('bad‮'), 'bad\\u{202e}');
});

test('escapedParts underline indexes follow code points and the escaping', () => {
  const text = 'a\u{1f600}‮b';
  const [before, mark, after] = escapedParts(text, 1, 3);
  assert.equal(before, 'a');
  assert.equal(mark, '\\u{1f600}\\u{202e}');
  assert.equal(after, 'b');
  assert.deepEqual(escapedParts('(?=a)', 0, 2, { backslash: false, space: false }), ['', '(?', '=a)']);
});

test('toUnitIndex converts code points to UTF-16 units', () => {
  assert.equal(toUnitIndex('ab', 1), 1);
  assert.equal(toUnitIndex('a\u{1f600}b', 1), 1);
  assert.equal(toUnitIndex('a\u{1f600}b', 2), 3);
  assert.equal(toUnitIndex('a\u{1f600}b', 3), 4);
  assert.equal(toUnitIndex('ab', 99), 2);
});

test('positionText is one-based and one character reads Position N', () => {
  assert.equal(positionText(2, 3, true), 'Position 3: ');
  assert.equal(positionText(0, 2, true), 'Position 1–2: ');
  assert.equal(positionText(4, 4, true), 'Position 5: ');
  assert.equal(positionText(0, 0, false), '');
});

// ------------------------------------------------------------------ caps

test('capText and capList bound server-controlled strings', () => {
  assert.equal(capText('abc'), 'abc');
  const exact = 'x'.repeat(MAX_TEXT);
  assert.equal(capText(exact), exact);
  const long = capText('y'.repeat(MAX_TEXT + 50));
  assert.equal(long, 'y'.repeat(MAX_TEXT) + TRUNCATED);
  assert.equal(Array.from(capText('\u{1f600}'.repeat(MAX_TEXT + 1))).length, MAX_TEXT + Array.from(TRUNCATED).length);
  const many = Array.from({ length: MAX_ITEMS + 7 }, (_, i) => i);
  assert.deepEqual([capList(many).shown.length, capList(many).more], [MAX_ITEMS, 7]);
  assert.deepEqual(capList([1, 2]), { shown: [1, 2], more: 0 });
});

test('cleanDiagnostics caps and escapes messages and validates spans', () => {
  const [a, b, c] = cleanDiagnostics([
    { code: 'x', message: 'm'.repeat(2000), side: 'old', start: 1, end: 3 },
    { code: 'x', message: 'bad‮', side: 'sideways', start: -1, end: 2 },
    { code: 'x', message: 'ok', side: 'new', start: 5, end: 2 },
  ]);
  assert.equal(a.message.endsWith(TRUNCATED), true);
  assert.equal(a.hasSpan, true);
  assert.equal(b.message, 'bad\\u{202e}');
  assert.equal(b.side, null);
  assert.equal(b.hasSpan, false);
  assert.equal(c.hasSpan, false);
  assert.deepEqual(cleanDiagnostics('nope'), []);
  assert.deepEqual(cleanDiagnostics([null, 5, { message: 3 }]), []);
});

// ------------------------------------------------------------------ h() allowlist

test('attribute allowlist rejects style, handlers, href, src and unknown names', () => {
  for (const bad of ['style', 'onclick', 'onerror', 'ONLOAD', 'href', 'src', 'srcdoc', 'innerHTML', 'formaction', 'xlink:href', 'aria-', 'data-']) {
    assert.throws(() => assertAllowedAttributes({ [bad]: 'x' }), /not allowed/, bad);
  }
  for (const good of ['class', 'id', 'role', 'type', 'scope', 'colspan', 'tabindex', 'title', 'for', 'hidden', 'max', 'value', 'download', 'viewBox', 'd', 'aria-label', 'aria-hidden', 'data-x']) {
    assert.equal(isAllowedAttribute(good), true, good);
  }
  assert.doesNotThrow(() => assertAllowedAttributes({ class: 'a', text: 'hello', 'aria-live': 'polite' }));
  assert.doesNotThrow(() => assertAllowedAttributes(undefined));
});

// ------------------------------------------------------------------ store / render gating

test('keyed listeners run only when their keys really change', () => {
  const store = createStore({ view: 'idle', busy: false, result: null, error: null });
  let verdict = 0;
  let chrome = 0;
  store.subscribe(() => { verdict += 1; }, ['view', 'result', 'invalid', 'requestError', 'error']);
  store.subscribe(() => { chrome += 1; });
  store.set({ busy: true });
  store.set({ busy: false });
  assert.deepEqual([verdict, chrome], [0, 2], 'busy toggles must not rebuild the verdict region');
  store.set({ view: 'idle' });
  assert.equal(verdict, 0, 'writing an unchanged value is not a change');
  store.set({ view: 'loading', busy: true });
  assert.equal(verdict, 1);
  const result = { report: {}, old: 'a', new: 'b' };
  store.set({ view: 'result', result, busy: false });
  assert.equal(verdict, 2);
  store.set({ result });
  assert.equal(verdict, 2, 'same object identity is not a change');
  store.set({ result: { ...result } });
  assert.equal(verdict, 3);
});

test('only verdict state rebuilds the verdict region; busy, dialect and typing never do', () => {
  for (const key of ['view', 'result', 'invalid', 'requestError', 'error']) assert.ok(VERDICT_KEYS.includes(key), key);
  for (const key of ['busy', 'dialect']) assert.ok(!VERDICT_KEYS.includes(key), key);
  const store = createStore({ view: 'result', busy: false, dialect: null, result: { old: 'a', new: 'b' } });
  let verdict = 0;
  store.subscribe(() => { verdict += 1; }, VERDICT_KEYS);
  store.set({ busy: true });
  store.set({ dialect: { dialect: 'x' } });
  store.set({ busy: false });
  assert.equal(verdict, 0);
  store.set({ view: 'loading' });
  assert.equal(verdict, 1);
});

// ------------------------------------------------------------------ stale detection

test('isStale compares the shown pair with the current fields', () => {
  const result = { old: '\\d+', new: '\\d*' };
  assert.equal(isStale(result, { old: '\\d+', new: '\\d*' }), false);
  assert.equal(isStale(result, { old: '\\d+', new: '\\d+' }), true);
  assert.equal(isStale(result, { old: '\\d*', new: '\\d+' }), true, 'swap makes the result stale');
  assert.equal(isStale(result, { old: '\\d+ ', new: '\\d*' }), true);
  assert.equal(isStale(null, { old: 'a', new: 'b' }), false);
  assert.equal(isStale({ old: '', new: '' }, { old: '', new: '' }), false);
});

test('a stale proof never reads as a current proof', () => {
  assert.equal(sealLabel(true, false), 'Proved');
  assert.equal(sealShowsCheck(true, false), true);
  assert.equal(sealLabel(true, true), 'Previous result');
  assert.equal(sealShowsCheck(true, true), false);
  assert.equal(sealLabel(false, false), 'Could not prove');
  assert.equal(sealLabel(false, true), 'Previous result');
  assert.equal(sealShowsCheck(false, false), false);
  assert.equal(noneLabel(false), 'None, proved.');
  assert.equal(noneLabel(true), 'Previously: none, proved.');
  assert.ok(!/^proved/i.test(sealLabel(true, true)));
});
