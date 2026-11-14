// Pattern fields: counters mirror the server limit, diagnostics are drawn from the response.
import { $, h } from '../dom.js';
import { escapedParts, toUnitIndex, visible } from '../format.js';
import { capList, positionText } from '../logic.js';

export const SIDES = ['old', 'new'];
let patternLimit = 256;

export function setPatternLimit(limit) {
  if (!Number.isInteger(limit) || limit < 1) return;
  patternLimit = limit;
  for (const side of SIDES) $(side).setAttribute('maxlength', String(limit));
  renderCounters();
}

export const values = () => ({ old: $('old').value, new: $('new').value });

export function renderCounters() {
  for (const side of SIDES) {
    const count = $(side).value.length;
    const element = $('count-' + side);
    element.textContent = count + '/' + patternLimit;
    element.classList.toggle('near', count >= patternLimit - 16);
  }
}

export function clearDiagnostics(side) {
  const box = $('diag-' + side);
  box.replaceChildren();
  box.hidden = true;
  $('sheet-' + side).classList.remove('bad');
  $(side).removeAttribute('aria-invalid');
  $(side).setAttribute('aria-describedby', 'count-' + side + ' diag-' + side);
}

// `sent` is the exact text the diagnostics refer to (the field may have been edited since).
// The echo shows control, non-ASCII and bidi characters as escapes (never raw), so displayed
// text cannot be reordered; backslashes and spaces stay as typed because it echoes a pattern.
const ECHO = { backslash: false, space: false };

export function showDiagnostics(side, diagnostics, sent) {
  const box = $('diag-' + side);
  const length = Array.from(sent).length;
  const first = diagnostics.find((d) => d.hasSpan && d.end > d.start && d.end <= length);
  const echo = h('p', { class: 'echo', 'aria-hidden': 'true' });
  if (first) {
    const [before, marked, after] = escapedParts(sent, first.start, first.end, ECHO);
    echo.append(before, h('mark', { text: marked }), after);
  } else {
    echo.append(visible(sent, ECHO));
  }
  const { shown, more } = capList(diagnostics);
  const ids = [];
  const messages = shown.map((d, i) => {
    const id = 'msg-' + side + '-' + i;
    ids.push(id);
    return h('p', { class: 'msg', id }, h('span', { class: 'bang', 'aria-hidden': 'true', text: '!' }), h('span', { text: positionText(d.start, d.end, d.hasSpan) + d.message }));
  });
  if (more > 0) messages.push(h('p', { class: 'msg' }, h('span', { text: '+' + more + ' more' })));
  box.replaceChildren(echo, ...messages);
  box.hidden = false;
  $('sheet-' + side).classList.add('bad');
  const input = $(side);
  input.setAttribute('aria-invalid', 'true');
  input.setAttribute('aria-describedby', 'count-' + side + ' ' + ids.join(' '));
  return first || null;
}

// Move focus to the field and select the offending span (zero-based [start, end) in code points).
export function focusSpan(side, sent, span) {
  const input = $(side);
  input.focus();
  if (span) input.setSelectionRange(toUnitIndex(sent, span.start), toUnitIndex(sent, span.end));
}
