"""T08d: accessibility and responsive measurements in real Chrome (no axe, no screen reader).

Everything here is measured from computed styles, geometry, the DOM and Chrome's accessibility
tree. Chrome is the only engine used. Sample patterns are data only.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from test_t08a_a11y import INCONC, _set_theme
from test_t08b_trace import run_trace

TABS = ("Differences", "Trace", "Automata", "Metrics")
PAIR = ("a|b", "b|c")

SHOW_JS_VISIBLE = """(el) => el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})"""

# interactive controls that a pointer or keyboard user can reach, visible, not in a closed dialog
INTERACTIVE_JS = """() => {
  const sel = 'button, a[href], input, textarea, select, summary, [role=tab], [role=menuitem],'
    + ' [tabindex]:not([tabindex="-1"])';
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
    if (el.closest('dialog:not([open])')) continue;
    const r = el.getBoundingClientRect();
    out.push({id: el.id, tag: el.tagName, cls: String(el.className).slice(0, 40),
      role: el.getAttribute('role'),
      label: (el.getAttribute('aria-label') || el.innerText || '').trim().slice(0, 30),
      w: r.width, h: r.height, x: r.left, y: r.top});
  }
  return out; }"""

# One identity function for both the expected tab order and the walked order, so the two lists
# are directly comparable: the id when there is one, else tag|class|accessible-ish label.
KEY_JS = """const key = (el) => el.id || (el.tagName + '|' + String(el.className) + '|' +
    (el.getAttribute('aria-label') || el.innerText || '').trim().slice(0, 30));"""

TABBABLE_JS = (
    "() => {\n"
    + KEY_JS
    + """
  const sel = 'button, a[href], input, textarea, select, summary, [tabindex]';
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (el.closest('dialog:not([open])')) continue;
    if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
    if (el.disabled || el.tabIndex < 0) continue;
    out.push(key(el));
  }
  return out; }"""
)

# Effective focus indication of document.activeElement: the outline (the app styles focus with
# an outline only; a box-shadow is deliberately not accepted because it cannot be told apart from
# a resting shadow without comparing against the unfocused state) and its contrast against the
# nearest opaque background behind the ring.
FOCUS_INFO_JS = (
    "() => {\n"
    + KEY_JS
    + """
  const el = document.activeElement; if (!el || el === document.body) return null;
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const g = cv.getContext('2d', {willReadFrequently: true});
  const rgba = (css) => { g.clearRect(0, 0, 1, 1); g.fillStyle = '#000'; g.fillStyle = css;
    g.fillRect(0, 0, 1, 1); const d = g.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2], d[3] / 255]; };
  // translucent colours are composited over their backdrop before any luminance is taken
  const over = (t, b) => [0, 1, 2].map(i => t[i] * t[3] + b[i] * (1 - t[3])).concat([1]);
  const lin = (v) => { v /= 255;
    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (a, b) => { const x = lum(a), y = lum(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const bgAt = (node) => { const chain = [];
    for (let e = node; e; e = e.parentElement) chain.push(e);
    let base = [255, 255, 255, 1];
    for (const e of chain.reverse()) { const c = rgba(getComputedStyle(e).backgroundColor);
      if (c[3] > 0) base = over(c, base); } return base; };
  const cs = getComputedStyle(el);
  const hasOutline = cs.outlineStyle !== 'none' && parseFloat(cs.outlineWidth) > 0;
  const bg = bgAt(el.parentElement || el);
  if (bg[3] !== 1) throw new Error('background behind the focus ring is not opaque');
  const ring = hasOutline ? over(rgba(cs.outlineColor), bg) : null;
  return {id: el.id, key: key(el), tag: el.tagName, hasOutline,
    width: parseFloat(cs.outlineWidth), style: cs.outlineStyle,
    ratio: ring ? ratio(ring, bg) : null, inDialog: !!el.closest('dialog')}; }"""
)

DUP_IDS_JS = """() => { const seen = {}; const dup = [];
  for (const e of document.querySelectorAll('[id]')) { if (seen[e.id]) dup.push(e.id);
    seen[e.id] = 1; } return dup; }"""

REF_JS = """() => { const bad = [];
  for (const attr of ['aria-controls', 'aria-labelledby', 'aria-describedby', 'aria-owns',
      'aria-activedescendant']) {
    for (const e of document.querySelectorAll('[' + attr + ']')) {
      for (const id of e.getAttribute(attr).split(/\\s+/).filter(Boolean))
        if (!document.getElementById(id)) bad.push(attr + '=' + id + ' on ' + (e.id || e.tagName));
    } }
  for (const l of document.querySelectorAll('label[for]'))
    if (!document.getElementById(l.getAttribute('for'))) bad.push('label for=' + l.htmlFor);
  return bad; }"""

HEADINGS_JS = """() => [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role=heading]')]
  .filter(e => e.checkVisibility({checkOpacity: false, checkVisibilityCSS: true}) ||
    e.classList.contains('sr'))
  .filter(e => !e.closest('dialog:not([open])'))
  .map(e => ({level: e.getAttribute('aria-level') ? parseInt(e.getAttribute('aria-level'), 10)
    : parseInt(e.tagName.slice(1), 10), text: e.textContent.trim().slice(0, 40)}))"""

LIVE_JS = """() => [...document.querySelectorAll(
    '[aria-live], [role=status], [role=alert], [role=log]')]
  .map(e => ({id: e.id, role: e.getAttribute('role'), live: e.getAttribute('aria-live'),
    nestedInLive: !!(e.parentElement && e.parentElement.closest(
      '[aria-live], [role=status], [role=alert], [role=log]')),
    text: e.textContent.trim()}))"""


def show(u: Any, tab: str) -> None:
    """Make a real result visible on the named tab."""
    u.compare(*PAIR)
    u.tab(tab)
    if tab == "Trace":
        run_trace(u, "a")
    elif tab == "Automata":
        u.page.locator("#automata-h").wait_for()
    elif tab == "Metrics":
        u.page.get_by_role("row").filter(has_text="Minimized DFA").first.wait_for()
    u.page.wait_for_timeout(100)


def overflow(u: Any) -> int:
    return int(
        u.page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
    )


# ------------------------------------------------------------------ reflow


@pytest.mark.parametrize("tab", TABS)
@pytest.mark.parametrize("size", [(320, 640), (320, 256)], ids=["320x640", "320x256-zoom400"])
def test_reflow_320_no_horizontal_page_scroll(
    make_page: Any, tab: str, size: tuple[int, int]
) -> None:
    u = make_page(viewport={"width": size[0], "height": size[1]})
    u.open()
    show(u, tab)
    assert overflow(u) <= 0
    # nothing escapes the viewport except inside an intentional scroll container (tables/graphs)
    escaped = u.page.evaluate(
        """() => { const out = []; const W = document.documentElement.clientWidth;
        for (const el of document.querySelectorAll('body *')) {
          if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
          if (el.closest('svg') && el.tagName.toLowerCase() !== 'svg') continue;
          if (el.closest('.ascroll, .tscroll, .tablewrap, .sr, .skip')) continue;
          const r = el.getBoundingClientRect();
          if (r.width > 0 && (r.right > W + 0.5 || r.left < -0.5))
            out.push(el.tagName + '.' + el.className + ' ' + Math.round(r.left) + '..' +
              Math.round(r.right)); } return out.slice(0, 15); }"""
    )
    assert escaped == [], escaped
    assert u.probe.page_errors == []


# ------------------------------------------------------------------ target size (WCAG 2.2 2.5.8)


@pytest.mark.parametrize("tab", TABS)
@pytest.mark.parametrize("width", [320, 1280])
def test_target_size_minimum_24(make_page: Any, tab: str, width: int) -> None:
    u = make_page(viewport={"width": width, "height": 800})
    u.open()
    show(u, tab)
    controls = u.page.evaluate(INTERACTIVE_JS)
    assert len(controls) >= 8
    small = [c for c in controls if (c["w"] < 24 or c["h"] < 24) and c["cls"] != "skip"]
    assert small == [], small


def test_target_size_open_menu_and_toast(make_page: Any) -> None:
    u = make_page(viewport={"width": 320, "height": 640})
    u.open()
    u.page.get_by_role("button", name="Examples").click()
    items = u.page.evaluate(INTERACTIVE_JS)
    assert [c for c in items if c["role"] == "menuitem"], "menu items missing"
    assert [c for c in items if c["w"] < 24 or c["h"] < 24] == []


# ------------------------------------------------------------------ focus visible, order, traps


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("tab", TABS)
def test_tab_walk_focus_visible_order_no_trap(make_page: Any, tab: str, theme: str) -> None:
    u = make_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce")
    u.open()
    _set_theme(u, theme)
    show(u, tab)
    expected = u.page.evaluate(TABBABLE_JS)
    assert (
        u.page.evaluate(
            "[...document.querySelectorAll('[tabindex]')].filter(e => e.tabIndex > 0).length"
        )
        == 0
    ), "positive tabindex"
    u.page.evaluate("() => { window.scrollTo(0, 0); document.querySelector('.skip').focus(); }")
    visited: list[str] = []
    bad: list[Any] = []
    left_document = False
    for _ in range(len(expected) + 12):
        u.page.keyboard.press("Tab")
        info = u.page.evaluate(FOCUS_INFO_JS)
        if info is None:  # focus left the page content (browser chrome): not trapped
            left_document = True
            break
        visited.append(info["key"])
        if not info["hasOutline"]:
            bad.append(("no outline focus indicator", info))
        elif info["width"] < 2 or info["ratio"] < 3.0:
            bad.append(("weak ring", info))
    assert left_document, "keyboard trap suspected, visited: " + repr(visited)
    assert bad == [], bad
    # every tabbable control was reached exactly once, in DOM order (no positive tabindex): the
    # walk started on the skip link, so it is the one expected stop that is not in `visited`.
    assert expected[0].startswith("A|skip|"), expected[0]
    assert visited == expected[1:], (expected, visited)
    # only the selected tab is a stop of the roving tab strip
    assert sum(1 for v in visited if v.startswith("tab-")) == 1, visited


def test_shift_tab_reverses_and_dialog_has_no_escape_trap(ui: Any) -> None:
    ui.page.keyboard.press("Tab")
    first = ui.page.evaluate("document.activeElement.className")
    assert first == "skip"
    ui.page.keyboard.press("Tab")
    ui.page.keyboard.press("Shift+Tab")
    assert ui.page.evaluate("document.activeElement.className") == "skip"
    ui.page.get_by_role("button", name="Keyboard shortcuts").click()
    ui.page.keyboard.press("Escape")
    assert ui.page.evaluate("document.activeElement.id") == "btn-help"


# ------------------------------------------------------------------ reduced motion


def test_reduced_motion_durations_and_scroll_behavior(make_page: Any) -> None:
    u = make_page(reduced_motion="reduce")
    u.open()
    show(u, "Differences")
    bad = u.page.evaluate(
        """() => { const out = [];
        for (const e of document.querySelectorAll('html, body, body *')) {
          for (const pseudo of [null, '::before', '::after']) {
            const c = getComputedStyle(e, pseudo);
            const max = (s) => Math.max(...s.split(',').map(x => parseFloat(x) || 0));
            if (max(c.transitionDuration) + max(c.transitionDelay) > 0.01 ||
                (c.animationName !== 'none' && max(c.animationDuration) > 0.01) ||
                c.scrollBehavior === 'smooth')
              out.push(e.tagName + '.' + e.className + (pseudo || '')); } }
        return out.slice(0, 10); }"""
    )
    assert bad == [], bad


def test_motion_is_enabled_without_reduce_preference(make_page: Any) -> None:
    """Guards the guard: without the preference the CSS really does animate."""
    u = make_page(reduced_motion="no-preference")
    u.open()
    d = u.page.evaluate(
        "getComputedStyle(document.getElementById('btn-compare')).transitionDuration"
    )
    assert float(d.split(",")[0].rstrip("s")) > 0


# ------------------------------------------------------------------ forced colors


def test_forced_colors_status_focus_and_graph(make_page: Any) -> None:
    u = make_page(forced_colors="active")
    u.open()
    assert u.page.evaluate("matchMedia('(forced-colors: active)').matches")
    u.compare(*PAIR)
    changed_text = u.band_text()
    proved = u.page.evaluate(
        "(() => { const c = getComputedStyle(document.getElementById('band')); return {s:"
        " c.borderTopStyle, w: parseFloat(c.borderTopWidth)}; })()"
    )
    u.compare("a|b", "[ab]")
    equal_text = u.band_text()
    equal_style = u.page.evaluate(
        "getComputedStyle(document.getElementById('band')).borderTopStyle"
    )
    u.compare(*INCONC)
    inc_text = u.band_text()
    inc_style = u.page.evaluate("getComputedStyle(document.getElementById('band')).borderTopStyle")
    # states differ by words, and the INCONCLUSIVE one by a dashed border as well
    assert len({changed_text, equal_text, inc_text}) == 3
    assert "Inconclusive" in inc_text or "INCONCLUSIVE" in inc_text.upper()
    assert inc_style == "dashed"
    assert equal_style != "dashed"
    assert proved["s"] == "solid", proved  # the proved band keeps a real (solid) border
    unknown = u.page.locator(".none.unknown").first
    assert unknown.is_visible()
    assert (
        u.page.evaluate("getComputedStyle(document.querySelector('.none.unknown')).borderTopStyle")
        == "dashed"
    )
    assert "Unknown" in unknown.inner_text()
    assert unknown.locator(".qmark").inner_text() == "?"  # the glyph cue, not only the colour
    # focus indicator survives forced colors: a 2px+ outline with 3:1 against what is behind it
    u.old.focus()
    u.page.keyboard.press("Shift+Tab")
    u.page.keyboard.press("Tab")
    ring = u.page.evaluate(FOCUS_INFO_JS)
    assert ring is not None, ring
    assert ring["hasOutline"], ring
    assert ring["width"] >= 2, ring
    assert ring["ratio"] >= 3.0, ring
    # selected tab is distinguishable without its fill colour
    sel = u.page.evaluate(
        """() => { const s = document.querySelector('[role=tab][aria-selected=true]');
        const o = document.querySelector(
          '[role=tab][aria-selected=false]:not([aria-disabled=true])');
        const a = getComputedStyle(s), b = getComputedStyle(o);
        return {fw: [a.fontWeight, b.fontWeight], bb: [a.borderBottomColor, b.borderBottomColor],
          bs: [a.borderBottomStyle, b.borderBottomStyle]}; }"""
    )
    assert sel["fw"][0] != sel["fw"][1] or sel["bb"][0] != sel["bb"][1], sel
    # graph: strokes are painted (numeric readability is measured in the graph-paint test below)
    u.compare(*PAIR)
    u.tab("Automata")
    u.page.locator("#automata-h").wait_for()
    g = u.page.evaluate(
        """() => { const ring = document.querySelector('#panel-automata .gring');
        const edge = document.querySelector('#panel-automata .gedge');
        const cr = getComputedStyle(ring), ce = getComputedStyle(edge);
        return {ringStroke: cr.stroke, edgeStroke: ce.stroke}; }"""
    )
    assert g["edgeStroke"] not in ("none", "rgba(0, 0, 0, 0)"), g
    assert g["ringStroke"] not in ("none", "rgba(0, 0, 0, 0)"), g


GRAPH_PAINT_JS = """() => {
  // luminance is only meaningful for opaque colours: refuse (fail the test) on translucent paint
  const rgb = (s) => { const n = (s.match(/[\\d.]+/g) || []).map(Number);
    if (n.length < 3) throw new Error('not a colour: ' + s);
    if (n.length > 3 && n[3] < 1) throw new Error('translucent colour: ' + s);
    return n.slice(0, 3); };
  const lin = (v) => { v /= 255;
    return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (a, b) => { const x = lum(rgb(a)), y = lum(rgb(b));
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const q = (s) => getComputedStyle(document.querySelector('#panel-automata ' + s));
  const canvas = q('.ascroll').backgroundColor;
  return {
    numOnRing: ratio(q('.gnum').fill, q('.gring').fill),
    labelOnCanvas: ratio(q('.glabel').fill, canvas),
    tagOnCanvas: ratio(q('.gtag').fill, canvas),
    edgeOnCanvas: ratio(q('.gedge').stroke, canvas),
    ringOnCanvas: ratio(q('.gring').stroke, canvas),
    arrowOnCanvas: ratio(q('.garrow').fill, canvas),
    ringFillOnCanvas: ratio(q('.gring').fill, canvas) }; }"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_forced_colors_graph_paint_stays_readable(make_page: Any, scheme: str) -> None:
    u = make_page(
        forced_colors="active", color_scheme=scheme, viewport={"width": 900, "height": 900}
    )
    u.open()
    u.compare(*PAIR)
    u.tab("Automata")
    u.page.locator("#automata-h").wait_for()
    u.page.locator("#panel-automata .gring").first.wait_for()
    m = u.page.evaluate(GRAPH_PAINT_JS)
    assert m["numOnRing"] >= 4.5, m
    assert m["labelOnCanvas"] >= 4.5, m
    assert m["tagOnCanvas"] >= 4.5, m
    for k in ("edgeOnCanvas", "ringOnCanvas", "arrowOnCanvas"):
        assert m[k] >= 3.0, (k, m)


# ------------------------------------------------------------------ text spacing (WCAG 1.4.12)

SPACING_CSS = (
    "*{line-height:1.5 !important;letter-spacing:.12em !important;word-spacing:.16em !important}"
    "p{margin-bottom:2em !important}"
)

CLIP_JS = """() => { const out = [];
  const sel = 'button, label, [role=tab], .band *, .stale, .lede, .why, .chip, .badge, kbd,'
    + ' .seal, .word, .line, .msg, .count, h1, h2, h3, th, td, caption, .tesc, .tsum, .tverdict';
  for (const el of document.querySelectorAll(sel)) {
    if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
    if (el.closest('.sr, .skip, svg, dialog:not([open])')) continue;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect(); if (r.width === 0) continue;
    const clipsX = ['hidden', 'clip'].includes(cs.overflowX);
    const clipsY = ['hidden', 'clip'].includes(cs.overflowY);
    if ((clipsX && el.scrollWidth > el.clientWidth + 1) ||
        (clipsY && el.scrollHeight > el.clientHeight + 1))
      out.push('clipped ' + el.tagName + '.' + el.className + ' ' + (el.textContent || '').trim()
        .slice(0, 25));
    // text drawn outside its own control box (visual overflow into a neighbour)
    if (el.matches('button, [role=tab], .badge, .seal, .chip')) {
      const rg = document.createRange(); rg.selectNodeContents(el);
      for (const b of rg.getClientRects()) {
        if (b.width > 0 && (b.right > r.right + 1 || b.left < r.left - 1))
          out.push('spills ' + el.tagName + '.' + el.className + ' ' + (el.textContent || '')
            .trim().slice(0, 25)); } }
  } return [...new Set(out)].slice(0, 20); }"""


@pytest.mark.parametrize("tab", TABS)
@pytest.mark.parametrize("width", [320, 1280])
def test_text_spacing_override_does_not_clip_or_break_reflow(
    make_page: Any, tab: str, width: int
) -> None:
    # The app CSP (style-src 'self') blocks injected <style>; bypass it for this test context
    # only, so the user-style simulation is possible. The production policy is untouched.
    u = make_page(viewport={"width": width, "height": 900}, bypass_csp=True)
    u.open()
    show(u, tab)
    u.page.add_style_tag(content=SPACING_CSS)
    u.page.wait_for_timeout(100)
    assert (
        u.page.evaluate("getComputedStyle(document.getElementById('btn-compare')).letterSpacing")
        != "normal"
    )
    assert overflow(u) <= 0
    assert u.page.evaluate(CLIP_JS) == []


# ------------------------------------------------------------------ landmarks, headings, names


@pytest.mark.parametrize("tab", TABS)
def test_headings_have_one_h1_and_no_skipped_levels(ui: Any, tab: str) -> None:
    show(ui, tab)
    heads = ui.page.evaluate(HEADINGS_JS)
    assert [h for h in heads if h["level"] == 1].__len__() == 1, heads
    assert heads[0]["level"] == 1
    for prev, cur in zip(heads, heads[1:], strict=False):
        assert cur["level"] <= prev["level"] + 1, (prev, cur)


def test_document_language_title_and_landmarks(ui: Any) -> None:
    show(ui, "Differences")
    assert ui.page.evaluate("document.documentElement.lang") == "en"
    assert ui.page.title().strip() != ""
    assert ui.page.evaluate("document.querySelectorAll('main, [role=main]').length") == 1
    assert ui.page.evaluate("document.querySelectorAll('header.top').length") == 1
    names = ui.page.evaluate(
        """() => { const out = [];
        for (const e of document.querySelectorAll('section, nav, aside, form, [role=region],'
            + ' [role=navigation], [role=complementary], [role=search]')) {
          if (!e.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
          const lb = e.getAttribute('aria-labelledby');
          const name = e.getAttribute('aria-label') ||
            (lb ? (document.getElementById(lb) || {}).textContent : '') || '';
          out.push(name.trim()); } return out; }"""
    )
    assert names, names
    assert all(n for n in names), names
    assert len(names) == len(set(names)), names
    # the main landmark is not nested in a labelled region of the same kind and has a heading
    assert ui.page.evaluate("document.querySelector('main h1') !== null")


def test_skip_link_moves_focus_to_main_and_is_visible_when_focused(ui: Any) -> None:
    ui.page.keyboard.press("Tab")
    box = ui.page.locator(".skip").bounding_box()
    assert box is not None
    assert box["y"] >= 0
    assert box["x"] >= 0
    ui.page.keyboard.press("Enter")
    assert ui.page.evaluate("document.activeElement.id") == "main"
    assert ui.page.url.endswith("#main")
    ui.page.keyboard.press("Tab")
    inside = ui.page.evaluate("!!document.activeElement.closest('main')")
    assert inside, "first Tab after the skip link must land inside main"


@pytest.mark.parametrize("tab", TABS)
def test_ids_references_and_tab_panel_relations(ui: Any, tab: str) -> None:
    show(ui, tab)
    assert ui.page.evaluate(DUP_IDS_JS) == []
    assert ui.page.evaluate(REF_JS) == []
    rel = ui.page.evaluate(
        """() => [...document.querySelectorAll('[role=tab]')].map(t => {
          const p = document.getElementById(t.getAttribute('aria-controls'));
          return {tab: t.id, panel: p && p.id, role: p && p.getAttribute('role'),
            back: p && p.getAttribute('aria-labelledby'), hidden: p && p.hidden,
            sel: t.getAttribute('aria-selected')}; })"""
    )
    assert len(rel) == 4
    for r in rel:
        assert r["panel"], r
        assert r["role"] == "tabpanel", r
        assert r["back"] == r["tab"], r
        assert r["hidden"] == (r["sel"] != "true"), r
    assert sum(1 for r in rel if r["sel"] == "true") == 1
    assert ui.page.evaluate("document.querySelectorAll('[role=tablist]').length") == 1


@pytest.mark.parametrize("tab", TABS)
def test_live_regions_not_nested_or_duplicated(ui: Any, tab: str) -> None:
    show(ui, tab)
    regs = ui.page.evaluate(LIVE_JS)
    assert regs, "expected live regions"
    assert [r for r in regs if r["nestedInLive"]] == [], regs
    ids = [r["id"] for r in regs]
    assert len(ids) == len(set(ids)), ids
    assert all(ids), ids
    # no element carries two live semantics that would announce twice
    assert [r for r in regs if r["role"] == "status" and r["live"] not in (None, "polite")] == []
    texts = [r["text"] for r in regs if r["text"]]
    assert len(texts) == len(set(texts)), texts
    # the verdict and the toast tray are the only app-wide regions on the shell
    shell = {r["id"] for r in regs} & {"band", "toasts"}
    assert shell == {"band", "toasts"}


def test_every_control_has_an_accessible_name_in_chrome_tree(ui: Any) -> None:
    """Uses Chrome's real accessibility tree (aria_snapshot), on every tab and with open UI."""
    unnamed_roles = "button|link|tab|textbox|menuitem|combobox|checkbox|img|progressbar|region"
    pattern = re.compile(r"^\s*- (" + unnamed_roles + r")(\s+\[[^\]]*\])*:?\s*$", re.M)
    problems: list[str] = []
    for tab in TABS:
        show(ui, tab)
        snap = ui.page.locator("body").aria_snapshot()
        problems += [f"{tab}: {m.group(0).strip()}" for m in pattern.finditer(snap)]
    ui.page.get_by_role("button", name="Examples").click()
    snap = ui.page.locator("body").aria_snapshot()
    problems += [f"menu: {m.group(0).strip()}" for m in pattern.finditer(snap)]
    ui.page.keyboard.press("Escape")
    for name in ("Dialect and limits", "Keyboard shortcuts"):
        ui.page.get_by_role("button", name=re.compile(name)).first.click()
        snap = ui.page.get_by_role("dialog").aria_snapshot()
        problems += [f"dialog: {m.group(0).strip()}" for m in pattern.finditer(snap)]
        ui.page.keyboard.press("Escape")
    assert problems == [], problems


def test_dom_controls_named_by_dom_rules(ui: Any) -> None:
    show(ui, "Differences")
    bad = ui.page.evaluate(
        """() => { const out = [];
        for (const el of document.querySelectorAll('button, a[href], input, textarea, select,'
            + ' [role=tab], [role=menuitem], progress, [role=img]')) {
          if (el.closest('dialog:not([open])')) continue;
          if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
          let name = el.getAttribute('aria-label') || '';
          const lb = el.getAttribute('aria-labelledby');
          if (!name && lb) name = lb.split(/\\s+/).map(i => (document.getElementById(i) || {})
            .textContent || '').join(' ');
          if (!name && el.labels && el.labels.length) name = el.labels[0].textContent;
          if (!name) name = el.textContent;
          if (!name || !name.trim()) out.push(el.tagName + '#' + el.id + '.' + el.className); }
        return out; }"""
    )
    assert bad == [], bad
