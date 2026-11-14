// Pure decision logic (no DOM, import-safe) so it can be tested with `node --test`.

export const MAX_TEXT = 500;
export const MAX_ITEMS = 20;
export const TRUNCATED = '… (truncated)';

// Four witness states for one direction. Only `null` means "no witness"; "" is a real witness.
export function classifyWitness(direction) {
  if (direction.witness === null) {
    return { kind: direction.complete ? 'none-proved' : 'unknown', complete: direction.complete, empty: false };
  }
  return { kind: 'witness', complete: direction.complete, empty: direction.witness === '' };
}

// Printable ASCII 0x20..0x7e only: safe to put on the clipboard unchanged.
export const isPlainPrintable = (text) => /^[\x20-\x7e]*$/.test(text);

// A shown result is stale when the fields no longer hold the pair that was compared.
export function isStale(result, current) {
  return result !== null && result !== undefined && (current.old !== result.old || current.new !== result.new);
}

// Server strings are shown with a length cap (counted in code points).
export function capText(text, max = MAX_TEXT) {
  const chars = Array.from(String(text));
  return chars.length <= max ? chars.join('') : chars.slice(0, max).join('') + TRUNCATED;
}

export function capList(items, max = MAX_ITEMS) {
  return { shown: items.slice(0, max), more: Math.max(0, items.length - max) };
}

// One-based position text for a zero-based [start, end) span; one character reads "Position 3".
export function positionText(start, end, hasSpan) {
  if (end - start > 1) return 'Position ' + (start + 1) + '–' + end + ': ';
  return hasSpan ? 'Position ' + (start + 1) + ': ' : '';
}

// Wording while the fields no longer hold the compared pair: a stale proof must never read as
// a current one, so the pill drops "Proved" and its check glyph.
export const sealLabel = (complete, stale) => (stale ? 'Previous result' : complete ? 'Proved' : 'Could not prove');
export const sealShowsCheck = (complete, stale) => complete && !stale;
export const noneLabel = (stale) => (stale ? 'Previously: none, proved.' : 'None, proved.');

// State keys whose change rebuilds the verdict region (band, Differences, Metrics). Anything
// else (typing, busy, dialect) must never rebuild it.
export const VERDICT_KEYS = ['view', 'result', 'invalid', 'requestError', 'error'];

// Parts of the page that exist in a "current" and a "stale" wording (data-when) are shown
// one at a time: hidden when their wording does not match whether the result is stale.
export const isPartHidden = (when, stale) => (when === 'stale') !== stale;

// "Both patterns..." -> "Previously: both patterns..." for claims about a previous result.
export const previously = (text) => 'Previously: ' + text.charAt(0).toLowerCase() + text.slice(1);

// Caption under a witness chip. A witness inside an INCONCLUSIVE report is verified on its
// own but must not read like a proof of the relation.
export function chipCaption(inconclusive, empty, stale) {
  const base = inconclusive
    ? 'shortest example, verified — overall result inconclusive'
    : 'shortest example, proved' + (empty ? ' · 0 characters' : '');
  return stale ? previously(base) : base;
}

// Toast de-duplication. `live` lists the toasts on screen as {message, action}. The same text
// without an action refreshes the existing toast's timer (never stacks); the same text with the
// very same action object refreshes too; the same text with a different action replaces it;
// anything else is added.
export function classifyToast(live, message, action) {
  const index = live.findIndex((toast) => toast.message === message);
  if (index < 0) return { kind: 'add', index: -1 };
  const had = live[index].action || null;
  const next = action || null;
  if (had === null && next === null) return { kind: 'refresh', index };
  if (had === next) return { kind: 'refresh', index };
  return { kind: 'replace', index };
}

// Stale-state DOM work is needed only when the stale flag flips or the verdict region was just
// rebuilt (fresh nodes); otherwise typing must cause no DOM writes inside the live region.
export const shouldApplyStale = (last, stale, rebuilt) => rebuilt || last !== stale;
