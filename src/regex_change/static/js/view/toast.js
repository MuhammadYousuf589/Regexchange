import { $, button, h } from '../dom.js';

// Short notice in the polite live region. With an action it stays until dismissed.
export function toast(message, action) {
  const element = h('div', { class: 'toast' }, h('p', { text: message }));
  const close = () => element.remove();
  if (action) {
    element.append(
      button(action.label, () => {
        close();
        action.run();
      }),
      button('Dismiss', close),
    );
  } else {
    window.setTimeout(close, 4500);
  }
  $('toasts').append(element);
}
