// Classic script loaded in <head>: applies the stored theme before first paint (no flash).
// Only the theme name is ever read from storage; see js/theme.js for the writer.
(function () {
  'use strict';
  try {
    var mode = window.localStorage.getItem('regex-change-theme');
    if (mode === 'light' || mode === 'dark') {
      document.documentElement.setAttribute('data-theme', mode);
    }
  } catch (err) {
    // storage may be blocked: fall back to the system theme
  }
})();
