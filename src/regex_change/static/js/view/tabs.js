// Evidence tabs with a roving tabindex (Differences, Trace and Metrics; Automata is added when it
// is built). A tab can be disabled (aria-disabled): arrow keys skip it and activating it only
// calls onBlocked, so it never opens an empty panel.
import { $, isDisabled, setDisabled } from '../dom.js';

export function initTabs(onBlocked) {
  const list = $('tabs');
  const tabs = Array.from(list.querySelectorAll('[role="tab"]'));
  function select(tab, focus) {
    if (isDisabled(tab)) return;
    for (const t of tabs) {
      const on = t === tab;
      t.setAttribute('aria-selected', String(on));
      t.tabIndex = on ? 0 : -1;
      $(t.getAttribute('aria-controls')).hidden = !on;
    }
    if (focus) tab.focus();
  }
  const selected = () => tabs.find((t) => t.getAttribute('aria-selected') === 'true');
  // The next enabled tab in a direction (wraps); `from` itself when it is the only one.
  function step(from, delta) {
    for (let k = 1; k <= tabs.length; k += 1) {
      const candidate = tabs[(from + delta * k + tabs.length * k) % tabs.length];
      if (!isDisabled(candidate)) return candidate;
    }
    return tabs[from];
  }
  for (const tab of tabs) {
    tab.addEventListener('click', () => {
      if (isDisabled(tab)) {
        if (onBlocked) onBlocked(tab.id);
      } else select(tab, false);
    });
  }
  list.addEventListener('keydown', (e) => {
    const i = tabs.indexOf(document.activeElement);
    if (i < 0) return;
    const enabled = tabs.filter((t) => !isDisabled(t));
    const moves = {
      ArrowRight: () => step(i, 1),
      ArrowLeft: () => step(i, -1),
      Home: () => enabled[0],
      End: () => enabled[enabled.length - 1],
    };
    if (!Object.hasOwn(moves, e.key) || enabled.length === 0) return;
    e.preventDefault();
    select(moves[e.key](), true);
  });
  select(tabs[0], false);
  return {
    select: (id, focus) => select($(id), focus),
    // Disabling the selected tab falls back to the first enabled one.
    setTabDisabled(id, on) {
      const tab = $(id);
      setDisabled(tab, on);
      if (on && selected() === tab) select(tabs.find((t) => !isDisabled(t)), false);
    },
  };
}
