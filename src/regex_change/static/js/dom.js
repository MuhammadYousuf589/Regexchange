// Small DOM helpers. All dynamic text goes through textContent or Node.append(string),
// never through markup strings. Attributes are checked against an ALLOWLIST: anything not
// listed (including style, event handlers, href, src) makes h()/sv() throw.
// Nothing here touches `document` at import time, so the module can be imported in tests.

export const $ = (id) => document.getElementById(id);

const ALLOWED_ATTRS = new Set([
  'class', 'id', 'role', 'type', 'scope', 'colspan', 'tabindex', 'title', 'for', 'name',
  'open', 'hidden', 'max', 'value', 'download', 'focusable', 'viewBox',
  'd', 'cx', 'cy', 'r', 'rx', 'ry', 'x', 'y', 'x1', 'y1', 'x2', 'y2', 'width', 'height',
]);
const ALLOWED_PREFIXES = ['aria-', 'data-'];

export function isAllowedAttribute(name) {
  return ALLOWED_ATTRS.has(name) || ALLOWED_PREFIXES.some((prefix) => name.startsWith(prefix) && name.length > prefix.length);
}

export function assertAllowedAttributes(attrs) {
  for (const key of Object.keys(attrs || {})) {
    if (key !== 'text' && !isAllowedAttribute(key)) throw new Error('attribute not allowed: ' + key);
  }
}

// SVG namespace read lazily from the inline brand mark, so no URL string is needed in source.
let svgNamespace = null;
const svgNs = () => {
  if (svgNamespace === null) svgNamespace = document.getElementById('mark').namespaceURI;
  return svgNamespace;
};

function apply(element, attrs, kids) {
  for (const [key, value] of Object.entries(attrs || {})) {
    if (key === 'text') element.textContent = value;
    else element.setAttribute(key, String(value));
  }
  for (const kid of kids) {
    if (kid !== null && kid !== undefined && kid !== false) element.append(kid);
  }
  return element;
}

export function h(tag, attrs, ...kids) {
  assertAllowedAttributes(attrs);
  return apply(document.createElement(tag), attrs, kids);
}

export function sv(tag, attrs, ...kids) {
  assertAllowedAttributes(attrs);
  return apply(document.createElementNS(svgNs(), tag), attrs, kids);
}

// The only place an href is ever set: a same-document blob URL for a file download.
export function downloadLink(blobUrl, filename) {
  const link = document.createElement('a');
  link.setAttribute('href', blobUrl);
  link.setAttribute('download', filename);
  return link;
}

const ICONS = {
  check: [['path', { d: 'M4 12.5l5 5L20 6.5' }]],
  caret: [['path', { d: 'M6 9l6 6 6-6' }]],
  close: [['path', { d: 'M6 6l12 12M18 6L6 18' }]],
  swap: [['path', { d: 'M7 4L3 8l4 4M3 8h14M17 20l4-4-4-4M21 16H7' }]],
  sun: [
    ['circle', { cx: 12, cy: 12, r: 4 }],
    ['path', { d: 'M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9L7 7M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1' }],
  ],
  moon: [['path', { d: 'M20 14.5A8 8 0 1 1 9.5 4a6.5 6.5 0 0 0 10.5 10.5z' }]],
  half: [
    ['circle', { cx: 12, cy: 12, r: 8 }],
    ['path', { d: 'M12 4a8 8 0 0 1 0 16z', class: 'fill' }],
  ],
  keys: [
    ['rect', { x: 2, y: 6, width: 20, height: 12, rx: 2 }],
    ['path', { d: 'M6 10h.01M10 10h.01M14 10h.01M18 10h.01M7 14h10' }],
  ],
};

export function icon(name) {
  const svg = sv('svg', { class: 'ico', viewBox: '0 0 24 24', 'aria-hidden': 'true', focusable: 'false' });
  for (const [tag, attrs] of ICONS[name]) svg.append(sv(tag, attrs));
  return svg;
}

export function button(label, onClick, cls) {
  const element = h('button', { type: 'button', class: ('btn ' + (cls || '')).trim(), text: label });
  element.addEventListener('click', onClick);
  return element;
}

export const isDisabled = (element) => element.getAttribute('aria-disabled') === 'true';
export const setDisabled = (element, on) => element.setAttribute('aria-disabled', on ? 'true' : 'false');

// Replace a container's children; if focus was inside, move it to `fallback` instead of
// letting it fall to <body>.
export function replaceKeepingFocus(container, nodes, fallback) {
  const hadFocus = container.contains(document.activeElement) && document.activeElement !== container;
  container.replaceChildren(...nodes);
  if (hadFocus && fallback) fallback.focus();
}
