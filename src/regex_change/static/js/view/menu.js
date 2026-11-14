// Examples menu: a button that opens a role="menu" list (arrow keys, Home/End, Esc, focus return).
import { $, h, icon } from '../dom.js';
import { EXAMPLES, labelOf } from '../examples.js';

export function initMenu(onPick) {
  const trigger = $('ex-btn');
  const menu = $('ex-menu');
  $('ex-caret').append(icon('caret'));
  const items = () => Array.from(menu.querySelectorAll('[role="menuitem"]'));

  function close(returnFocus) {
    menu.hidden = true;
    trigger.setAttribute('aria-expanded', 'false');
    if (returnFocus) trigger.focus();
  }
  function open() {
    menu.hidden = false;
    trigger.setAttribute('aria-expanded', 'true');
    items()[0].focus();
  }

  for (const example of EXAMPLES) {
    const item = h(
      'button',
      { type: 'button', role: 'menuitem', tabindex: '-1', class: 'mi' },
      h('span', { class: 'pat', text: labelOf(example) }),
      h('span', { class: 'res', text: example.result }),
    );
    item.addEventListener('click', () => {
      close(true);
      onPick(example);
    });
    menu.append(item);
  }

  trigger.addEventListener('click', () => (menu.hidden ? open() : close(true)));
  trigger.addEventListener('keydown', (e) => {
    if (e.key === 'ArrowDown' && menu.hidden) {
      e.preventDefault();
      open();
    }
  });
  menu.addEventListener('keydown', (e) => {
    const list = items();
    const i = list.indexOf(document.activeElement);
    const moves = { ArrowDown: (i + 1) % list.length, ArrowUp: (i + list.length - 1) % list.length, Home: 0, End: list.length - 1 };
    if (Object.hasOwn(moves, e.key)) {
      e.preventDefault();
      list[moves[e.key]].focus();
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close(true);
    } else if (e.key === 'Tab') {
      close(false);
    }
  });
  document.addEventListener('click', (e) => {
    if (!menu.hidden && !menu.contains(e.target) && !trigger.contains(e.target)) close(false);
  });
}
