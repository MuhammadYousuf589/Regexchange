// Small pieces shared by several views.
import { h } from './dom.js';

export const RELATIONS = new Map([
  ['equivalent', { word: 'Equivalent', glyph: '=', line: 'Both patterns accept exactly the same strings.' }],
  ['expanded', { word: 'Expanded', glyph: '▲', line: 'The new pattern accepts everything the old one did, and more.' }],
  ['narrowed', { word: 'Narrowed', glyph: '▼', line: 'The new pattern accepts less: some strings the old one accepted are now rejected.' }],
  ['changed', { word: 'Changed', glyph: '◆', line: 'Each pattern accepts strings the other one rejects.' }],
  ['inconclusive', { word: 'Inconclusive', glyph: '?', line: 'No relation is claimed. A direction marked proved was verified on its own.' }],
]);

export const emptyNote = (text) => h('p', { class: 'empty', text: text || 'Run a comparison to see this panel.' });

// Hidden note shown inside a result view when the fields no longer match the compared pair.
export const staleNote = (text) => h('p', { class: 'stale-note', hidden: 'hidden', text });

// The same text in a "current" and a "stale" wording; app.js shows the one that applies.
export const variants = (current, stale, tag) => [
  h(tag || 'span', { 'data-when': 'current', text: current }),
  h(tag || 'span', { 'data-when': 'stale', hidden: 'hidden', text: stale }),
];
