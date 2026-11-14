// Theme: system / light / dark. Only the theme name is stored, under one localStorage key.
import { $, h, icon } from './dom.js';

const KEY = 'regex-change-theme';
const MODES = ['system', 'light', 'dark'];
const MODE_ICON = { system: 'half', light: 'sun', dark: 'moon' };

function readMode() {
  try {
    const stored = window.localStorage.getItem(KEY);
    return MODES.includes(stored) ? stored : 'system';
  } catch (err) {
    return 'system';
  }
}

function writeMode(mode) {
  try {
    window.localStorage.setItem(KEY, mode);
  } catch (err) {
    // storage may be blocked; the choice then lasts for this page only
  }
}

export function initTheme() {
  let mode = readMode();
  const button = $('btn-theme');
  function apply() {
    if (mode === 'system') document.documentElement.removeAttribute('data-theme');
    else document.documentElement.setAttribute('data-theme', mode);
    const label = mode[0].toUpperCase() + mode.slice(1);
    button.replaceChildren(icon(MODE_ICON[mode]), h('span', { class: 'lbl', text: label }));
    button.setAttribute('aria-label', 'Theme: ' + mode + '. Activate to switch.');
  }
  button.addEventListener('click', () => {
    mode = MODES[(MODES.indexOf(mode) + 1) % MODES.length];
    writeMode(mode);
    apply();
  });
  apply();
}
