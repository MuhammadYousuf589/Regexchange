// Stale-result wording rules (data-when variants and "Previously" phrasing).
import assert from 'node:assert/strict';
import test from 'node:test';

import { isPartHidden, previously, shouldApplyStale } from '../../src/regex_change/static/js/logic.js';

test('exactly one wording of a data-when pair is visible at any time', () => {
  for (const stale of [false, true]) {
    const hidden = ['current', 'stale'].map((when) => isPartHidden(when, stale));
    assert.equal(hidden.filter((x) => !x).length, 1, 'stale=' + stale);
  }
  assert.equal(isPartHidden('current', false), false);
  assert.equal(isPartHidden('stale', false), true);
  assert.equal(isPartHidden('current', true), true);
  assert.equal(isPartHidden('stale', true), false);
});

test('claims about a previous result are phrased in the past', () => {
  assert.equal(previously('Both patterns accept exactly the same strings.'), 'Previously: both patterns accept exactly the same strings.');
  assert.equal(previously('Search complete. 2 state pairs visited.'), 'Previously: search complete. 2 state pairs visited.');
  assert.equal(previously('Each direction was searched exhaustively.'), 'Previously: each direction was searched exhaustively.');
});

test('stale DOM work happens only when the flag flips or the region was rebuilt', () => {
  assert.equal(shouldApplyStale(false, false, false), false, 'typing with no change: no writes');
  assert.equal(shouldApplyStale(true, true, false), false, 'typing while stale: no writes');
  assert.equal(shouldApplyStale(false, true, false), true, 'flip to stale: one batch');
  assert.equal(shouldApplyStale(true, false, false), true, 'flip back: one batch');
  assert.equal(shouldApplyStale(false, false, true), true, 'fresh nodes need the state applied');
  assert.equal(shouldApplyStale(true, true, true), true);
});
