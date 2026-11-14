import { $, button, h } from '../dom.js';
import { classifyToast } from '../logic.js';

const SHOW_MS = 4500;
const live = []; // {message, action, element, timer}

function remove(entry) {
  window.clearTimeout(entry.timer);
  entry.element.remove();
  const i = live.indexOf(entry);
  if (i >= 0) live.splice(i, 1);
}

// Short notice in the polite live region. With an action it stays until dismissed.
// An identical message that is already visible is not stacked: its timer restarts and it is
// not announced a second time. The same text with a different action replaces the old toast.
export function toast(message, action) {
  const decision = classifyToast(live, message, action);
  if (decision.kind === 'refresh') {
    const entry = live[decision.index];
    if (!entry.action) {
      window.clearTimeout(entry.timer);
      entry.timer = window.setTimeout(() => remove(entry), SHOW_MS);
    }
    return;
  }
  if (decision.kind === 'replace') remove(live[decision.index]);
  const element = h('div', { class: 'toast' }, h('p', { text: message }));
  const entry = { message, action: action || null, element, timer: 0 };
  const close = () => remove(entry);
  if (action) {
    element.append(
      button(action.label, () => {
        close();
        action.run();
      }),
      button('Dismiss', close),
    );
  } else {
    entry.timer = window.setTimeout(close, SHOW_MS);
  }
  live.push(entry);
  $('toasts').append(element);
}
