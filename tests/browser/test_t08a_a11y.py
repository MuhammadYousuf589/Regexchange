"""T08a QA: keyboard, dialogs, tabs, theme, responsive layout, motion, ARIA and contrast."""

from __future__ import annotations

import re
from typing import Any

import pytest

INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")

FOCUS_JS = """() => { const e = document.activeElement; if (!e) return null;
  const cs = getComputedStyle(e);
  return {id: e.id, tag: e.tagName, role: e.getAttribute('role'),
          label: e.getAttribute('aria-label') || (e.innerText || '').trim().slice(0, 30),
          outlineWidth: parseFloat(cs.outlineWidth), outlineStyle: cs.outlineStyle,
          outlineColor: cs.outlineColor, inDialog: !!e.closest('dialog')}; }"""


def focused(ui: Any) -> dict[str, Any]:
    return dict(ui.page.evaluate(FOCUS_JS))


# ------------------------------------------------------------------ Examples menu


def test_examples_menu_keyboard(ui: Any) -> None:
    btn = ui.page.get_by_role("button", name="Examples")
    menu = ui.page.get_by_role("menu", name="Examples")
    btn.focus()
    ui.page.keyboard.press("Enter")
    assert btn.get_attribute("aria-expanded") == "true"
    assert menu.is_visible()
    items = ui.page.get_by_role("menuitem")
    n = items.count()
    assert n >= 5
    labels = [focused(ui)["label"]]
    ui.page.keyboard.press("ArrowDown")
    labels.append(focused(ui)["label"])
    assert labels[0] != labels[1]
    ui.page.keyboard.press("ArrowUp")
    assert focused(ui)["label"] == labels[0]
    ui.page.keyboard.press("End")
    last = focused(ui)["label"]
    assert last != labels[0]
    ui.page.keyboard.press("ArrowDown")  # wraps
    assert focused(ui)["label"] == labels[0]
    ui.page.keyboard.press("Home")
    assert focused(ui)["label"] == labels[0]
    ui.page.keyboard.press("Escape")
    assert not menu.is_visible()
    assert btn.get_attribute("aria-expanded") == "false"
    assert focused(ui)["id"] == "ex-btn"
    # ArrowDown on the closed trigger opens it; Enter on an item runs the example
    ui.page.keyboard.press("ArrowDown")
    assert menu.is_visible()
    ui.page.keyboard.press("Enter")
    ui.settle()
    assert ui.old.input_value() == "a|b"
    assert ui.new.input_value() == "[ab]"
    assert "Equivalent" in ui.band_text()
    assert not menu.is_visible()


# ------------------------------------------------------------------ dialogs


def test_dialect_dialog_limits_focus_and_dismissal(ui: Any, server: Any) -> None:
    limits = server.get_json("/api/dialect")["limits"]
    badge = ui.page.get_by_role("button", name=re.compile("^Dialect and limits"))
    badge.click()
    dlg = ui.page.get_by_role("dialog", name="Dialect and limits")
    assert dlg.is_visible()
    # every real limit value is listed
    cells = [t.strip() for t in dlg.get_by_role("cell").all_inner_texts()]
    shown_numbers = []
    for c in cells:
        m = re.match(r"^-?\d+(\.\d+)?", c)
        if m:
            shown_numbers.append(float(m.group(0)))
    for key, value in limits.items():
        if isinstance(value, (int, float)):
            assert float(value) in shown_numbers, (key, value, cells)
    assert "ascii-fullmatch-v1" in dlg.inner_text() or "ASCII" in dlg.inner_text()
    # focus stays trapped inside in both directions
    assert focused(ui)["inDialog"]
    for _ in range(12):
        ui.page.keyboard.press("Tab")
        assert focused(ui)["inDialog"], focused(ui)
    for _ in range(12):
        ui.page.keyboard.press("Shift+Tab")
        assert focused(ui)["inDialog"], focused(ui)
    ui.page.keyboard.press("Escape")
    assert not dlg.is_visible()
    assert focused(ui)["id"] == "btn-dialect"
    # reopen and close with the Close button
    badge.click()
    dlg.get_by_role("button", name="Close").click()
    assert not dlg.is_visible()
    assert focused(ui)["id"] == "btn-dialect"
    # backdrop click closes
    badge.click()
    assert dlg.is_visible()
    ui.page.mouse.click(3, 3)
    assert not dlg.is_visible()
    assert focused(ui)["id"] == "btn-dialect"


def test_shortcuts_sheet_via_question_mark(ui: Any) -> None:
    dlg = ui.page.get_by_role("dialog", name="Keyboard shortcuts")
    ui.old.click()
    ui.page.keyboard.type("?")
    assert ui.old.input_value() == "?"
    assert not dlg.is_visible()
    ui.page.evaluate("() => document.activeElement.blur()")
    ui.page.keyboard.press("?")
    assert dlg.is_visible()
    text = dlg.inner_text()
    assert "Enter" in text
    assert "Alt" in text
    ui.page.keyboard.press("Escape")
    assert not dlg.is_visible()
    ui.page.get_by_role("button", name="Keyboard shortcuts").click()
    assert dlg.is_visible()
    ui.page.keyboard.press("Escape")
    assert focused(ui)["id"] == "btn-help"


# ------------------------------------------------------------------ tabs


def test_tabs_only_built_ones_with_roving_tabindex(ui: Any) -> None:
    tabs = ui.page.get_by_role("tab")
    assert [t.strip() for t in tabs.all_inner_texts()] == [
        "Differences",
        "Trace",
        "Automata",
        "Metrics",
    ]
    assert ui.page.get_by_role("tablist", name="Evidence").is_visible()
    diff, trace, metrics = tabs.nth(0), tabs.nth(1), tabs.nth(3)
    assert tabs.nth(2).get_attribute("aria-disabled") == "true"  # Automata: no result yet
    assert diff.get_attribute("aria-selected") == "true"
    assert diff.get_attribute("tabindex") == "0"
    assert trace.get_attribute("aria-disabled") == "true"
    assert trace.get_attribute("aria-selected") == "false"
    assert metrics.get_attribute("tabindex") == "-1"
    # no result yet: arrows skip the disabled Trace tab
    diff.focus()
    ui.page.keyboard.press("ArrowRight")
    assert focused(ui)["id"] == "tab-metrics"
    assert metrics.get_attribute("aria-selected") == "true"
    assert metrics.get_attribute("tabindex") == "0"
    assert diff.get_attribute("tabindex") == "-1"
    assert ui.page.get_by_role("tabpanel", name="Metrics").is_visible()
    assert not ui.page.get_by_role("tabpanel", name="Differences").is_visible()
    ui.page.keyboard.press("ArrowLeft")  # skips Trace again
    assert focused(ui)["id"] == "tab-diff"
    ui.page.keyboard.press("End")
    assert focused(ui)["id"] == "tab-metrics"
    ui.page.keyboard.press("Home")
    assert focused(ui)["id"] == "tab-diff"
    # clicking the disabled tab explains why and does not switch
    trace.click(force=True)
    ui.page.get_by_text(
        "Run a comparison first, then trace an input through both patterns."
    ).first.wait_for()
    assert trace.get_attribute("aria-selected") == "false"
    assert diff.get_attribute("aria-selected") == "true"
    # with a result the design order is Differences, Trace, Automata, Metrics
    ui.compare("a|b", "[ab]")
    assert trace.get_attribute("aria-disabled") in (None, "false")
    assert tabs.nth(2).get_attribute("aria-disabled") in (None, "false")
    diff.focus()
    ui.page.keyboard.press("ArrowRight")
    assert focused(ui)["id"] == "tab-trace"
    assert trace.get_attribute("aria-selected") == "true"
    assert trace.get_attribute("tabindex") == "0"
    assert diff.get_attribute("tabindex") == "-1"
    assert ui.page.get_by_role("tabpanel", name="Trace").is_visible()
    ui.page.keyboard.press("ArrowRight")
    assert focused(ui)["id"] == "tab-automata"
    ui.page.keyboard.press("ArrowRight")
    assert focused(ui)["id"] == "tab-metrics"
    ui.page.keyboard.press("ArrowRight")  # wraps
    assert focused(ui)["id"] == "tab-diff"
    ui.page.keyboard.press("End")
    assert focused(ui)["id"] == "tab-metrics"
    ui.page.keyboard.press("ArrowLeft")
    assert focused(ui)["id"] == "tab-automata"
    ui.page.keyboard.press("ArrowLeft")
    assert focused(ui)["id"] == "tab-trace"
    # only the selected tab is a Tab stop
    ui.page.keyboard.press("Shift+Tab")
    assert focused(ui)["id"] != "tab-diff"


# ------------------------------------------------------------------ theme


def _theme_state(ui: Any) -> dict[str, Any]:
    return dict(
        ui.page.evaluate(
            """() => ({attr: document.documentElement.getAttribute('data-theme'),
            keys: Object.keys(localStorage), val: localStorage.getItem('regex-change-theme'),
            label: document.getElementById('btn-theme').getAttribute('aria-label'),
            text: document.getElementById('btn-theme').innerText.trim(),
            bg: getComputedStyle(document.documentElement).backgroundColor})"""
        )
    )


def test_theme_toggle_cycles_and_persists_only_its_key(make_page: Any) -> None:
    u = make_page()
    u.open()
    btn = u.page.get_by_role("button", name=re.compile("^Theme"))
    s0 = _theme_state(u)
    assert s0["attr"] is None
    assert s0["text"] == "System"
    assert s0["keys"] == []
    seen = [s0["bg"]]
    for expected_attr, expected_text in (("light", "Light"), ("dark", "Dark"), (None, "System")):
        btn.click()
        s = _theme_state(u)
        assert s["attr"] == expected_attr
        assert s["text"] == expected_text
        assert s["keys"] == ["regex-change-theme"]
        assert s["val"] == (expected_attr or "system")
        seen.append(s["bg"])
    assert seen[1] != seen[2]  # light and dark really differ
    btn.click()
    btn.click()  # dark
    u.page.reload()
    u.page.get_by_label("Old pattern").wait_for()
    assert _theme_state(u)["attr"] == "dark"
    assert _theme_state(u)["text"] == "Dark"
    u.compare("a|b", "b|c")
    assert _theme_state(u)["keys"] == ["regex-change-theme"]


def test_no_flash_of_wrong_theme(make_page: Any) -> None:
    u = make_page()
    u.page.add_init_script(
        """(() => { localStorage.setItem('regex-change-theme', 'dark');
        window.__t = {at: null, bodyThen: null};
        new MutationObserver(() => { if (window.__t.at === null && document.documentElement &&
          document.documentElement.getAttribute('data-theme')) {
            window.__t.at = performance.now(); window.__t.bodyThen = !!document.body; } })
          .observe(document, {attributes: true, subtree: true, childList: true});
        window.__paint = null;
        new PerformanceObserver(l => { for (const e of l.getEntries())
          if (window.__paint === null) window.__paint = e.startTime; })
          .observe({type: 'paint', buffered: true}); })()"""
    )
    u.open()
    u.page.wait_for_timeout(300)
    info = u.page.evaluate("({t: window.__t, paint: window.__paint})")
    assert info["t"]["at"] is not None
    assert info["t"]["bodyThen"] is False  # set from <head>, before the body exists
    assert info["paint"] is None or info["t"]["at"] < info["paint"]


@pytest.mark.parametrize("scheme", ["dark", "light"])
def test_prefers_color_scheme_honoured_and_explicit_choice_wins(
    make_page: Any, scheme: str
) -> None:
    u = make_page(color_scheme=scheme)
    u.open()
    bg = u.page.evaluate("getComputedStyle(document.documentElement).backgroundColor")
    r, g, b = (int(x) for x in re.findall(r"\d+", bg)[:3])
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    assert (lum < 0.3) if scheme == "dark" else (lum > 0.7), bg
    assert _theme_state(u)["attr"] is None
    # explicit choice beats the OS preference
    btn = u.page.get_by_role("button", name=re.compile("^Theme"))
    btn.click()  # light
    bg2 = u.page.evaluate("getComputedStyle(document.documentElement).backgroundColor")
    r, g, b = (int(x) for x in re.findall(r"\d+", bg2)[:3])
    assert (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255 > 0.7


# ------------------------------------------------------------------ keyboard-only journey


def test_keyboard_only_journey_and_focus_rings(make_page: Any) -> None:
    u = make_page()
    u.open()
    order: list[dict[str, Any]] = []
    u.page.keyboard.press("Tab")
    for _ in range(14):
        f = focused(u)
        order.append(f)
        if f["id"] == "btn-compare":
            break
        u.page.keyboard.press("Tab")
    ids = [f["id"] for f in order]
    expected = [
        "btn-dialect",
        "btn-theme",
        "btn-help",
        "old",
        "new",
        "ex-btn",
        "btn-swap",
        "btn-compare",
    ]
    positions = [ids.index(i) for i in expected]
    assert positions == sorted(positions), ids
    assert order[0]["tag"] == "A"  # skip link first
    for f in order:
        assert (f["outlineStyle"] != "none", f["outlineWidth"] >= 2) == (True, True), f
    # type with the keyboard only, compare with Enter
    u.page.keyboard.press("Shift+Tab")
    u.page.keyboard.press("Shift+Tab")
    u.page.keyboard.press("Shift+Tab")
    u.page.keyboard.press("Shift+Tab")
    assert focused(u)["id"] == "old"
    u.page.keyboard.type("a{1,3}")
    u.page.keyboard.press("Tab")
    u.page.keyboard.type("a{2,3}")
    for _ in range(3):
        u.page.keyboard.press("Tab")
    assert focused(u)["id"] == "btn-compare"
    u.page.keyboard.press("Enter")
    u.settle()
    assert "Narrowed" in u.band_text()
    # continue: tab to the tab strip, switch with arrows, reach the export buttons
    seen = []
    for _ in range(24):
        u.page.keyboard.press("Tab")
        f = focused(u)
        if f["tag"] == "BODY":  # tabbed past the last control, out of the document
            break
        seen.append(f["id"] or f["label"])
        assert (f["outlineStyle"] != "none", f["outlineWidth"] >= 2) == (True, True), f
    assert "tab-diff" in seen
    assert any("Download report" in str(s) or s == "btn-report" for s in seen), seen
    u.page.get_by_role("tab", name="Differences").focus()
    u.page.keyboard.press("ArrowRight")
    assert focused(u)["id"] == "tab-trace"
    u.page.keyboard.press("ArrowRight")
    assert focused(u)["id"] == "tab-automata"
    u.page.keyboard.press("ArrowRight")
    assert focused(u)["id"] == "tab-metrics"
    assert u.page.get_by_role("row").filter(has_text="Minimized DFA").first.is_visible()


# ------------------------------------------------------------------ responsive


@pytest.mark.parametrize("width", [320, 768, 1280])
def test_responsive_no_overflow_and_touch_targets(make_page: Any, width: int) -> None:
    u = make_page(viewport={"width": width, "height": 900})
    u.open()
    u.compare("a|b", "b|c")

    def overflow() -> int:
        return int(
            u.page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
        )

    assert overflow() <= 0
    u.tab("Metrics")
    assert overflow() <= 0
    u.tab("Differences")
    controls = {
        "badge": u.page.get_by_role("button", name=re.compile("^Dialect and limits")),
        "theme": u.page.get_by_role("button", name=re.compile("^Theme")),
        "help": u.page.get_by_role("button", name="Keyboard shortcuts"),
        "examples": u.page.get_by_role("button", name="Examples"),
        "swap": u.page.get_by_role("button", name="Swap"),
        "compare": u.compare_btn,
        "old": u.old,
        "new": u.new,
        "tab-diff": u.page.get_by_role("tab", name="Differences"),
        "tab-metrics": u.page.get_by_role("tab", name="Metrics"),
        "report": u.page.get_by_role("button", name="Download report JSON"),
        "cases": u.page.get_by_role("button", name="Download regression cases"),
        "copy": u.page.get_by_role("button", name="Copy", exact=True).first,
    }
    small = {}
    for name, loc in controls.items():
        box = loc.bounding_box()
        assert box is not None, name
        if box["height"] < 43.5 or box["width"] < 43.5:
            small[name] = (box["width"], box["height"])
    assert small == {}, small
    # segmented control below 720 px, plain underlined tabs above
    tabs_style = u.page.evaluate(
        "(() => { const c = getComputedStyle(document.getElementById('tabs'));"
        " return {display: c.display, border: parseFloat(c.borderTopWidth)}; })()"
    )
    if width < 720:
        assert tabs_style["display"] == "grid"
        assert tabs_style["border"] > 0
    else:
        assert tabs_style["display"] == "flex"
        assert tabs_style["border"] == 0
    # overlays do not overflow either
    u.page.get_by_role("button", name="Examples").click()
    assert overflow() <= 0
    u.page.keyboard.press("Escape")
    controls["badge"].click()
    dlg = u.page.get_by_role("dialog", name="Dialect and limits")
    box = dlg.bounding_box()
    assert box is not None
    assert box["x"] >= -0.5
    assert box["x"] + box["width"] <= width + 0.5
    u.page.keyboard.press("Escape")
    # fields stack on narrow screens
    old_box, new_box = u.old.bounding_box(), u.new.bounding_box()
    assert old_box is not None
    assert new_box is not None
    if width < 720:
        assert new_box["y"] > old_box["y"] + old_box["height"] - 1
    assert u.probe.page_errors == []


# ------------------------------------------------------------------ reduced motion


def test_reduced_motion_removes_transitions_and_animations(make_page: Any) -> None:
    u = make_page(reduced_motion="reduce")
    u.open()
    u.compare("a|b", "b|c")
    bad = u.page.evaluate(
        """() => { const out = []; for (const e of document.querySelectorAll('body, body *')) {
          const c = getComputedStyle(e);
          const t = c.transitionDuration.split(',').some(x => parseFloat(x) > 0);
          const a = c.animationName !== 'none' && c.animationDuration.split(',')
            .some(x => parseFloat(x) > 0);
          if (t || a) out.push(e.tagName + '.' + e.className + ' ' + c.transitionDuration + ' '
            + c.animationName); } return out; }"""
    )
    assert bad == [], bad[:10]
    band = u.page.evaluate(
        "(() => { const c = getComputedStyle(document.getElementById('band'));"
        " return [c.transitionDuration, c.animationName]; })()"
    )
    assert band[1] == "none"
    assert all(float(x.rstrip("s")) == 0 for x in band[0].split(","))
    # the loading spinner is the one thing that animates normally; with reduce it must not
    u.page.route("**/api/compare", lambda r: r.abort())
    u.compare_btn.click()
    u.wait_js("() => document.getElementById('band').classList.contains('failed')")


# ------------------------------------------------------------------ ARIA


def test_aria_structure(ui: Any) -> None:
    assert ui.page.locator("#band").get_attribute("aria-live") == "polite"
    assert ui.band.is_visible()
    assert ui.page.get_by_label("Old pattern").is_visible()
    assert ui.page.get_by_label("New pattern").is_visible()
    # counters are associated with the fields
    desc = ui.old.get_attribute("aria-describedby") or ""
    assert "count-old" in desc
    for name in ("Dialect and limits", "Keyboard shortcuts"):
        ui.page.get_by_role("button", name=re.compile(name)).first.click()
        assert ui.page.get_by_role("dialog", name=name).is_visible()
        ui.page.keyboard.press("Escape")
    # main landmark, a heading, skip link target
    assert ui.page.get_by_role("main").count() == 1
    assert ui.page.get_by_role("heading", level=1).count() == 1
    skip = ui.page.get_by_role("link", name=re.compile("Skip"))
    skip.focus()
    ui.page.keyboard.press("Enter")
    assert focused(ui)["id"] == "main"
    # tabs wire to their panels
    for tab_id, panel_id in (("tab-diff", "panel-diff"), ("tab-metrics", "panel-metrics")):
        assert ui.page.locator("#" + tab_id).get_attribute("aria-controls") == panel_id
        assert ui.page.locator("#" + panel_id).get_attribute("aria-labelledby") == tab_id


def test_disabled_exports_expose_reason(ui: Any) -> None:
    def check(button_name: str, must_contain: str) -> None:
        btn = ui.page.get_by_role("button", name=button_name)
        assert btn.get_attribute("aria-disabled") == "true"
        ids = (btn.get_attribute("aria-describedby") or "").split()
        assert ids
        text = " ".join(ui.page.locator("#" + i).inner_text() for i in ids)
        assert must_contain.lower() in text.lower(), text

    check("Download report JSON", "comparison")
    check("Download regression cases", "comparison")
    ui.compare(*INCONC)
    btn = ui.page.get_by_role("button", name="Download report JSON")
    assert btn.get_attribute("aria-disabled") in (None, "false")
    check("Download regression cases", "inconclusive")


# ------------------------------------------------------------------ contrast

CONTRAST_JS = """() => {
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const g = cv.getContext('2d', {willReadFrequently: true});
  const rgba = (css) => { g.clearRect(0, 0, 1, 1); g.fillStyle = '#000'; g.fillStyle = css;
    g.fillRect(0, 0, 1, 1); const d = g.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2], d[3] / 255]; };
  const over = (top, bottom) => { const a = top[3];
    return [0, 1, 2].map(i => top[i] * a + bottom[i] * (1 - a)).concat([1]); };
  const lin = (v) => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ratio = (a, b) => { const x = lum(a), y = lum(b);
    return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const bgOf = (el) => { const chain = []; for (let e = el; e; e = e.parentElement) chain.push(e);
    let base = rgba(getComputedStyle(document.documentElement).backgroundColor);
    if (base[3] === 0) base = rgba(getComputedStyle(document.body).backgroundColor);
    if (base[3] < 1) base = over(base, [255, 255, 255, 1]);
    for (const e of chain.reverse()) { const c = rgba(getComputedStyle(e).backgroundColor);
      if (c[3] > 0) base = over(c, base); } return base; };
  const opacityOf = (el) => { let o = 1; for (let e = el; e; e = e.parentElement)
    o *= parseFloat(getComputedStyle(e).opacity); return o; };
  const out = []; const seen = new Set();
  const roots = [...document.querySelectorAll('body *')];
  for (const el of roots) {
    if (['SCRIPT', 'STYLE', 'svg', 'path', 'SVG'].includes(el.tagName)) continue;
    if (!el.checkVisibility({checkOpacity: false, checkVisibilityCSS: true})) continue;
    if (el.closest('[aria-disabled="true"], :disabled')) continue;
    const own = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim());
    if (!own) continue;
    const cs = getComputedStyle(el); const bg = bgOf(el);
    let fg = rgba(cs.color); const op = opacityOf(el);
    fg = [fg[0], fg[1], fg[2], fg[3] * op]; fg = over(fg, bg);
    const size = parseFloat(cs.fontSize); const bold = parseInt(cs.fontWeight, 10) >= 700;
    const large = size >= 24 || (size >= 18.66 && bold);
    const r = ratio(fg, bg); const need = large ? 3 : 4.5;
    if (r < need) { const key = el.tagName + '.' + el.className + '|' + r.toFixed(2);
      if (!seen.has(key)) { seen.add(key);
        out.push({el: el.tagName + '.' + el.className, text: el.innerText.trim().slice(0, 40),
          ratio: Math.round(r * 100) / 100, need, fg: cs.color, size}); } }
  }
  return out; }"""

PLACEHOLDER_JS = """() => { const el = document.getElementById('old');
  const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const g = cv.getContext('2d', {willReadFrequently: true});
  const rgba = (css) => { g.clearRect(0, 0, 1, 1); g.fillStyle = css; g.fillRect(0, 0, 1, 1);
    const d = g.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2], d[3] / 255]; };
  const lin = (v) => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const p = rgba(getComputedStyle(el, '::placeholder').color);
  let bg = rgba(getComputedStyle(document.documentElement).backgroundColor);
  const sheet = rgba(getComputedStyle(document.getElementById('sheet-old')).backgroundColor);
  if (sheet[3] > 0) bg = sheet;
  const f = p.map((v, i) => i < 3 ? v * p[3] + bg[i] * (1 - p[3]) : 1);
  const x = lum(f), y = lum(bg);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }"""

FOCUS_RING_JS = """() => { const cv = document.createElement('canvas'); cv.width = cv.height = 1;
  const g = cv.getContext('2d', {willReadFrequently: true});
  const rgba = (css) => { g.clearRect(0, 0, 1, 1); g.fillStyle = css; g.fillRect(0, 0, 1, 1);
    const d = g.getImageData(0, 0, 1, 1).data; return [d[0], d[1], d[2]]; };
  const lin = (v) => { v /= 255;
    return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
  const lum = (c) => 0.2126 * lin(c[0]) + 0.7152 * lin(c[1]) + 0.0722 * lin(c[2]);
  const ring = rgba(getComputedStyle(document.activeElement).outlineColor);
  const bg = rgba(getComputedStyle(document.documentElement).backgroundColor);
  const x = lum(ring), y = lum(bg); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); }"""


def _set_theme(ui: Any, mode: str) -> None:
    btn = ui.page.get_by_role("button", name=re.compile("^Theme"))
    for _ in range(3):
        if (btn.get_attribute("aria-label") or "").lower().startswith("theme: " + mode):
            return
        btn.click()
    raise AssertionError("could not select theme " + mode)


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_wcag_contrast_in_every_verdict_state(make_page: Any, theme: str) -> None:
    u = make_page(reduced_motion="reduce")
    u.open()
    _set_theme(u, theme)
    offenders: dict[str, list[dict[str, Any]]] = {}

    def sweep(state: str) -> None:
        u.page.wait_for_timeout(350)  # let colour transitions finish before sampling
        found = u.page.evaluate(CONTRAST_JS)
        if found:
            offenders[state] = found

    sweep("idle")
    u.compare("a|b", "b|c")
    sweep("complete-changed")
    u.tab("Metrics")
    sweep("complete-metrics")
    u.tab("Differences")
    u.old.click()
    u.page.keyboard.type("x")
    sweep("stale")
    u.compare("\\d+", "\\d*")
    sweep("complete-expanded-empty-witness")
    u.compare("a", "a|\\n")
    sweep("control-char-witness-and-warning")
    u.compare(*INCONC)
    sweep("inconclusive")
    u.tab("Metrics")
    sweep("inconclusive-metrics")
    u.tab("Differences")
    u.fill("(?=a)", "a")
    u.compare_btn.click()
    u.wait_js("() => document.getElementById('band').classList.contains('invalid')")
    sweep("invalid-with-diagnostic")
    u.page.get_by_role("button", name="Examples").click()
    sweep("examples-menu-open")
    u.page.keyboard.press("Escape")
    u.page.get_by_role("button", name=re.compile("^Dialect and limits")).click()
    sweep("dialect-dialog")
    u.page.keyboard.press("Escape")
    u.page.get_by_role("button", name="Keyboard shortcuts").click()
    sweep("keys-dialog")
    u.page.keyboard.press("Escape")
    assert u.page.evaluate("document.documentElement.getAttribute('data-theme')") == theme
    assert offenders == {}, offenders


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_placeholder_and_focus_ring_contrast(make_page: Any, theme: str) -> None:
    u = make_page()
    u.open()
    _set_theme(u, theme)
    assert float(u.page.evaluate(PLACEHOLDER_JS)) >= 4.5
    for loc in (u.compare_btn, u.old, u.page.get_by_role("tab", name="Differences")):
        loc.focus()
        u.page.keyboard.press("Shift+Tab")
        u.page.keyboard.press("Tab")
        assert float(u.page.evaluate(FOCUS_RING_JS)) >= 3.0
