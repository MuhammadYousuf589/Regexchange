// Pure text helpers (no DOM, import-safe).
import { capText } from './logic.js';

export const EMPTY_LABEL = '⟨empty string⟩';

export const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

// Make spaces, control characters, non-ASCII (including bidi controls) and, by default,
// backslashes visible, so a real newline (shown \x0a) differs from the text \x0a (shown \\x0a).
export function visible(text, options) {
  const escapeBackslash = !options || options.backslash !== false;
  const markSpace = !options || options.space !== false;
  return Array.from(text, (ch) => {
    const code = ch.codePointAt(0);
    if (ch === ' ') return markSpace ? '␣' : ' ';
    if (ch === '\\') return escapeBackslash ? '\\\\' : '\\';
    if (code < 32 || code === 127) return '\\x' + code.toString(16).padStart(2, '0');
    if (code > 126) return '\\u{' + code.toString(16) + '}';
    return ch;
  }).join('');
}

// Server text for display: control, non-ASCII and bidi characters become visible escapes.
export const escapeControls = (text) => visible(text, { backslash: false, space: false });

// Escaped before / marked / after parts of a pattern echo. Indexes are code points, so the
// underline follows the escaping (escaped text is built per part, never re-indexed).
export function escapedParts(text, start, end, options) {
  const chars = Array.from(text);
  const part = (a, b) => visible(chars.slice(a, b).join(''), options);
  return [part(0, start), part(start, end), part(end, chars.length)];
}

// Python reports spans in code points; JavaScript strings index UTF-16 units.
export function toUnitIndex(text, codePointIndex) {
  let units = 0;
  let seen = 0;
  for (const ch of text) {
    if (seen >= codePointIndex) break;
    units += ch.length;
    seen += 1;
  }
  return units;
}

export const isModMac = () => /Mac|iPhone|iPad/.test(globalThis.navigator ? navigator.platform || '' : '');

// Short, escaped form of server- or user-controlled text for display (cap in code points).
export const shortText = (value) => capText(escapeControls(String(value)), 60);

// Escaped clipboard text: spaces stay spaces; backslash is doubled and control, non-ASCII and
// bidi characters become \xNN or \u{N}, so the text can be read back unambiguously.
export const escapedCopy = (value) => visible(value, { space: false });

// Witness as displayed: visible escapes, capped. Copying always uses the full value.
export const shownWitness = (value) => capText(visible(value));

export const pairText = (old, next) => shortText(old) + ' → ' + shortText(next);
