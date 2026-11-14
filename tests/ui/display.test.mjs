// Display wording and escaping: stale variants, chip captions, capped/escaped text, clipboard form.
import assert from 'node:assert/strict';
import test from 'node:test';

import {
  escapedCopy,
  pairText,
  shortText,
  shownWitness,
} from '../../src/regex_change/static/js/format.js';
import { MAX_TEXT, TRUNCATED, chipCaption } from '../../src/regex_change/static/js/logic.js';

test('chip captions never let an inconclusive witness read as a proof of the relation', () => {
  assert.equal(chipCaption(false, false, false), 'shortest example, proved');
  assert.equal(chipCaption(false, true, false), 'shortest example, proved · 0 characters');
  assert.equal(chipCaption(true, false, false), 'shortest example, verified — overall result inconclusive');
  assert.equal(chipCaption(false, false, true), 'Previously: shortest example, proved');
  assert.ok(chipCaption(true, true, true).startsWith('Previously: '));
  assert.ok(!chipCaption(true, false, false).includes('proved'));
});

test('the displayed witness is escaped and capped, so a real newline differs from the text', () => {
  assert.equal(shownWitness('a\nb'), 'a\\x0ab');
  assert.equal(shownWitness('a\\x0ab'), 'a\\\\x0ab');
  assert.equal(shownWitness('z'.repeat(MAX_TEXT + 5)), 'z'.repeat(MAX_TEXT) + TRUNCATED);
});

test('escaped clipboard text keeps spaces and doubles backslashes (round-trip friendly)', () => {
  assert.equal(escapedCopy('a b\n\\'), 'a b\\x0a\\\\');
  assert.equal(escapedCopy('x y'), 'x y');
  assert.ok(!escapedCopy('x y').includes('␣'));
  assert.equal(escapedCopy('‮'), '\\u{202e}');
});

test('short text is escaped and capped to 60 characters', () => {
  assert.equal(shortText('v1‮'), 'v1\\u{202e}');
  assert.equal(shortText('q'.repeat(100)), 'q'.repeat(60) + TRUNCATED);
  assert.equal(shortText(12), '12');
  assert.equal(pairText('a|b', '[ab]'), 'a|b → [ab]');
  assert.equal(pairText('x'.repeat(70), 'y'), 'x'.repeat(60) + TRUNCATED + ' → y');
});
