// Evidence tabs with a roving tabindex. Only tabs that exist in index.html are managed
// (Differences and Metrics in T08a; Trace and Automata are added when they are built).
import { $ } from '../dom.js';

export function initTabs() {
  const list = $('tabs');
  const tabs = Array.from(list.querySelectorAll('[role="tab"]'));
  function select(tab, focus) {
    for (const t of tabs) {
      const on = t === tab;
      t.setAttribute('aria-selected', String(on));
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute('aria-controls')).hidden = !on;
    }
    if (focus) tab.focus();
  }
  for (const tab of tabs) tab.addEventListener('click', () => select(tab, false));
  list.addEventListener('keydown', (e) => {
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    const moves = { ArrowRight: (i + 1) % tabs.length, ArrowLeft: (i + tabs.length - 1) % tabs.length, Home: 0, End: tabs.length - 1 };
    if (!Object.hasOwn(moves, e.key)) return;
    e.preventDefault();
    select(tabs[moves[e.key]], true);
  });
  select(tabs[0], false);
}
