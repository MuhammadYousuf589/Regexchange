# ruff: noqa: PT018
# (compound assertions are kept on purpose: each pairs two facts about one UI state)
"""T08e QA: end-to-end journeys 1-6, privacy and static safety, real Chrome, real ``serve``.

Black box: every action goes through the UI (clicks, typing, keys). Oracles are independent of the
page: the real ``regex-change compare --json`` CLI, the real ``check-cases`` CLI and the raw HTTP
responses. Nothing is mocked. Sample patterns are data only (argv lists, JSON, never a shell).

Fixtures come from conftest.py (session ``server``, module ``browser``, per-test contexts), so no
asyncio loop is left running for later tests.
"""

from __future__ import annotations

import json
import re
import subprocess
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest
from conftest import PY, ROOT, Server, cli_compare

INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")
OMITTED = ("[ab]*a[ab]{7}", "a")  # COMPLETE, but the diagrams are omitted by the 150-state limit
CTRL = (r"a|\n", "a")  # the removed example is the newline character
THEME_KEY = "regex-change-theme"

# ------------------------------------------------------------------ helpers


def is_clean(u: Any, *, invalid_422: bool = False) -> None:
    """No script error, console error, failed request or HTTP >= 400 happened on the page.

    ``invalid_422`` tolerates exactly the API's documented 422 for syntactically invalid
    patterns (and the browser's matching "Failed to load resource" console line), nothing else.
    """
    assert u.probe.page_errors == []
    errors = [c[1] for c in u.probe.console if c[0] == "error"]
    bad = list(u.probe.bad_responses)
    if invalid_422:
        errors = [e for e in errors if "status of 422" not in e]
        bad = [b for b in bad if b[0] != 422 or not b[1].endswith("/api/compare")]
    assert errors == []
    assert u.probe.failed == []
    assert bad == []
    assert u.probe.dialogs == []


def examples_pick(u: Any, label: str) -> None:
    """Open the Examples menu with the mouse and pick the item whose label starts with ``label``."""
    u.page.get_by_role("button", name="Examples").click()
    u.page.get_by_role("menuitem").filter(has_text=label).first.click()
    u.settle()


def download(u: Any, button: str, dest: Path) -> Path:
    with u.page.expect_download() as info:
        u.page.get_by_role("button", name=button).click()
    info.value.save_as(dest)
    return dest


def check_cases(path: Path) -> subprocess.CompletedProcess[bytes]:
    return subprocess.run(
        [PY, "-m", "regex_change", "check-cases", str(path)],
        cwd=ROOT,
        capture_output=True,
        timeout=120,
        check=False,
    )


def visible_panel(u: Any) -> Any:
    return u.page.get_by_role("tabpanel").locator("visible=true").first


def selected_tab(u: Any) -> str:
    return str(u.page.locator("[role=tab][aria-selected=true]").inner_text()).strip()


def active_id(u: Any) -> str:
    return str(u.page.evaluate("document.activeElement.id"))


def close_dialog(u: Any, opener: str) -> None:
    """Escape, then let the dialog's asynchronous ``close`` handler finish restoring focus.

    Journeys wait 200 ms so they test the rest of the flow deterministically; the race that
    used to steal focus (D-T08e-1, fixed) is covered by
    ``test_defect_focus_stolen_after_dialog_escape``.
    """
    u.page.keyboard.press("Escape")
    u.page.wait_for_timeout(200)
    assert active_id(u) == opener


def tab_until(u: Any, target: str, cap: int = 60) -> list[str]:
    """Press Tab until the element with id ``target`` has focus. Returns the ids visited."""
    seen: list[str] = []
    for _ in range(cap):
        if active_id(u) == target:
            return seen
        u.page.keyboard.press("Tab")
        seen.append(active_id(u))
    raise AssertionError(f"Tab never reached #{target}; visited {seen}")


def storage(u: Any) -> dict[str, Any]:
    return dict(
        u.page.evaluate(
            """() => ({
          local: Object.fromEntries(Object.entries(localStorage)),
          session: Object.fromEntries(Object.entries(sessionStorage)),
          cookie: document.cookie, url: location.href, hash: location.hash,
          search: location.search, title: document.title })"""
        )
    )


def trace_it(u: Any, text: str) -> None:
    u.page.get_by_label("Input string to trace").fill(text)
    u.page.get_by_role("button", name=re.compile(r"^Trace (Ctrl|⌘)")).click()
    u.wait_js(
        "() => { const o = document.getElementById('trace-out');"
        " return o.getAttribute('aria-busy') === 'false' && !!o.querySelector('h3, .tmsgbox'); }"
    )


# ------------------------------------------------------------------ journey 1: first-time user


def test_journey1_first_time_user_empty_to_example_to_evidence(ui: Any) -> None:
    pg = ui.page
    # empty state: nothing claimed, evidence tabs that need a result are blocked
    assert "idle" in (pg.locator("#band").get_attribute("class") or "")
    assert "Type an old and a new pattern" in ui.band_text()
    assert ui.old.input_value() == "" and ui.new.input_value() == ""
    assert pg.locator("#tab-trace").get_attribute("aria-disabled") == "true"
    assert pg.locator("#tab-automata").get_attribute("aria-disabled") == "true"
    assert "Run a comparison" in visible_panel(ui).inner_text()

    # example -> real compare
    examples_pick(ui, "a|b")  # first item matching: "a|b -> [ab]" is not the one we want
    pair = ("a|b", "b|c")
    ui.compare(*pair)
    rc, rep, _raw = cli_compare(*pair)
    assert rc == 1 and rep["equivalent"] is False
    assert rep["added"]["witness"] == "c" and rep["removed"]["witness"] == "a"
    band = ui.band_text()
    assert "Proved" in band and "Changed" in band and "exhaustive search finished" in band

    # Differences: both witnesses, exactly the CLI strings
    panel = visible_panel(ui).inner_text()
    assert re.search(r"Added\s+new accepts, old rejects\s+c\s+shortest example, proved", panel)
    assert re.search(r"Removed\s+old accepts, new rejects\s+a\s+shortest example, proved", panel)
    assert ui.old.input_value() == pair[0] and ui.new.input_value() == pair[1]

    # Trace this -> Trace tab, exact string traced, Accepted by old and Rejected by new
    pg.get_by_role("button", name=re.compile(r"^Trace this removed example")).click()
    ui.wait_js(
        "() => { const o = document.getElementById('trace-out');"
        " return o.getAttribute('aria-busy') === 'false' && !!o.querySelector('h3'); }"
    )
    assert selected_tab(ui) == "Trace"
    assert pg.get_by_label("Input string to trace").input_value() == "a"
    old_card = pg.locator("#trace-out .tside").filter(
        has=pg.get_by_role("heading", name="Old pattern")
    )
    new_card = pg.locator("#trace-out .tside").filter(
        has=pg.get_by_role("heading", name="New pattern")
    )
    assert "Accepted" in old_card.inner_text() and "Rejected" not in old_card.inner_text()
    assert "Rejected" in new_card.inner_text() and "Accepted" not in new_card.inner_text()

    # Show in Automata -> Automata tab with the minimized DFA, real graph
    old_card.get_by_role("button", name=re.compile(r"^Show state \d+ in Automata")).first.click()
    assert selected_tab(ui) == "Automata"
    pg.locator("#automata-h").wait_for()
    assert "Minimized DFA" in pg.locator("#automata-h").inner_text()
    assert pg.locator("#panel-automata svg.gsvg").count() >= 1
    assert "Not built" not in pg.locator("#panel-automata").inner_text()
    is_clean(ui)


# ------------------------------------------------------------------ journey 2: equivalent refactor


def test_journey2_equivalent_refactor_proved_and_cases_pass_cli(ui: Any, tmp_path: Path) -> None:
    pair = ("a|b", "[ab]")
    ui.compare(*pair)
    rc, rep, _ = cli_compare(*pair)
    assert rc == 0 and rep["equivalent"] is True
    band = ui.band_text()
    assert "Equivalent" in band and "Proved" in band and "Could not prove" not in band
    panel = visible_panel(ui).inner_text()
    assert panel.count("None, proved") == 2 and "Unknown" not in panel

    # regression cases: enabled, bundle names the compared pair, and the REAL CLI accepts it
    assert ui.page.get_by_role("button", name="Download regression cases").get_attribute(
        "aria-disabled"
    ) in (None, "false")
    path = download(ui, "Download regression cases", tmp_path / "cases.json")
    bundle = json.loads(path.read_text("utf-8"))
    assert bundle["old"] == pair[0] and bundle["new"] == pair[1]
    assert bundle["dialect"] == "ascii-fullmatch-v1" and len(bundle["cases"]) >= 1
    assert all(c["old_accepts"] == c["new_accepts"] for c in bundle["cases"])  # equivalent pair
    ok = check_cases(path)
    assert ok.returncode == 0, ok.stderr
    assert b"checked" in ok.stdout and b"mismatch" not in ok.stdout

    # the oracle is real: a tampered expectation makes the same CLI exit 1
    bad = json.loads(path.read_text("utf-8"))
    bad["cases"][0]["old_accepts"] = not bad["cases"][0]["old_accepts"]
    bad_path = tmp_path / "tampered.json"
    bad_path.write_text(json.dumps(bad), "utf-8")
    assert check_cases(bad_path).returncode == 1

    # the report download equals the CLI verdict for this pair
    saved = download(ui, "Download report JSON", tmp_path / "r.json")
    rep_ui = json.loads(saved.read_text("utf-8"))
    assert rep_ui["status"] == "COMPLETE" and rep_ui["relation"] == "equivalent"
    assert rep_ui["equivalent"] is rep["equivalent"] is True
    is_clean(ui)


# ------------------------------------------------------------------ journey 3: narrowing and copy


def test_journey3_narrowing_witness_copy_plain(ui: Any) -> None:
    pair = ("a{1,3}", "a{2,3}")
    ui.compare(*pair)
    rc, rep, _ = cli_compare(*pair)
    assert rc == 1 and rep["removed"]["witness"] == "a" and rep["added"]["witness"] is None
    assert "Narrowed" in ui.band_text()
    panel = visible_panel(ui)
    assert "None, proved" in panel.inner_text()  # added direction
    buttons = panel.get_by_role("button").all_inner_texts()
    assert buttons.count("Copy") == 1 and "Copy raw" not in buttons  # printable: one honest copy
    panel.get_by_role("button", name="Copy", exact=True).click()
    assert ui.page.evaluate("navigator.clipboard.readText()") == "a"
    is_clean(ui)


def test_journey3_narrowing_control_witness_escaped_vs_raw(ui: Any) -> None:
    ui.compare(*CTRL)
    rc, rep, _ = cli_compare(*CTRL)
    assert rc == 1 and rep["removed"]["witness"] == "\n"
    assert "Narrowed" in ui.band_text()
    panel = visible_panel(ui)
    buttons = panel.get_by_role("button").all_inner_texts()
    assert "Copy" in buttons and "Copy raw" in buttons
    # the visible row never shows a raw control character; it is an escape
    assert re.search(r"\\x0a|\\n|U\+000A|0x0a", panel.inner_text(), re.IGNORECASE)
    panel.get_by_role("button", name="Copy", exact=True).click()
    escaped = ui.page.evaluate("navigator.clipboard.readText()")
    assert escaped == "\\x0a" and "\n" not in escaped
    ui.page.get_by_role("button", name="Copy raw").click()
    raw = ui.page.evaluate("navigator.clipboard.readText()")
    assert raw in ("\n", "\r\n")  # Chrome on Windows normalises the clipboard newline
    assert raw != escaped
    is_clean(ui)


# ------------------------------------------------------------------ journey 4: INCONCLUSIVE


def test_journey4_inconclusive_never_proven_no_export_no_trace_not_built(
    ui: Any, tmp_path: Path
) -> None:
    pg = ui.page
    ui.compare(*INCONC)
    rc, rep, _ = cli_compare(*INCONC)
    assert rep["status"] == "INCONCLUSIVE" and rep["equivalent"] is None and rc != 0
    assert rep["added"]["complete"] is False and rep["removed"]["complete"] is False

    band = ui.band_text()
    assert "Could not prove" in band and "Inconclusive" in band and "No relation is claimed" in band
    for forbidden in ("Proved", "Equivalent", "Narrowed", "Expanded", "Changed", "identical"):
        assert not re.search(rf"\b{forbidden}\b", band), forbidden
    assert rep["reason"].split(";")[0][:30] in band  # the server's reason, not invented text
    panel = visible_panel(ui).inner_text()
    assert panel.count("Unknown") >= 2 and "None, proved" not in panel
    assert "shortest example, proved" not in panel

    # no case export; clicking it produces no download, the report stays available
    cases = pg.get_by_role("button", name="Download regression cases")
    assert cases.get_attribute("aria-disabled") == "true"
    assert "cannot become trusted test cases" in pg.locator("#export-why").inner_text()
    with pytest.raises(Exception, match="Timeout|timeout"), pg.expect_download(timeout=1500):
        cases.click()
    path = download(ui, "Download report JSON", tmp_path / "r.json")
    saved = json.loads(path.read_text("utf-8"))
    assert saved["status"] == "INCONCLUSIVE" and saved["equivalent"] is None

    # trace: could not trace, no accept/reject verdict, no strip
    ui.tab("Trace")
    trace_it(ui, "a")
    out = pg.locator("#trace-out").inner_text()
    assert out.count("Could not trace") == 2
    assert not re.search(r"\b(Accepted|Rejected)\b", out)
    assert "Cannot compare" in out and pg.locator("#trace-out table").count() == 0

    # automata: the stage that was never built says so, nothing is drawn
    ui.tab("Automata")
    pg.locator("#automata-h").wait_for()
    text = pg.locator("#panel-automata").inner_text()
    assert "Not built" in text and pg.locator("#panel-automata svg.gsvg").count() == 0
    pg.get_by_role("button", name="New", exact=True).click()
    assert "Not built" in pg.locator("#panel-automata").inner_text()
    assert pg.locator("#panel-automata svg.gsvg").count() == 0
    ui.tab("Metrics")
    assert "not built" in pg.locator("#panel-metrics").inner_text()
    is_clean(ui)


def test_journey4_omitted_graph_is_reported_not_drawn_and_result_still_proved(ui: Any) -> None:
    ui.compare(*OMITTED)
    rc, rep, _ = cli_compare(*OMITTED)
    assert rep["status"] == "COMPLETE" and rc == 1
    assert rep["graphs"]["old"]["minimized"]["omitted"] is True
    assert "Proved" in ui.band_text()
    ui.tab("Automata")
    ui.page.locator("#automata-h").wait_for()
    text = ui.page.locator("#panel-automata").inner_text()
    assert "Omitted:" in text and "Not built" not in text
    assert ui.page.locator("#panel-automata svg.gsvg").count() == 0
    is_clean(ui)


# ------------------------------------------------------------------ journey 5: invalid syntax

INVALID = [
    ("(?=a)", "a", "old"),
    ("a", r"(a)\1", "new"),
    ("[ab", "a", "old"),
    ("a", "a{2,1}", "new"),
]


@pytest.mark.parametrize(("old", "new", "side"), INVALID)
def test_journey5_invalid_syntax_span_input_kept_no_stale_success(
    ui: Any, old: str, new: str, side: str
) -> None:
    pg = ui.page
    rc, rep, _ = cli_compare(old, new)
    assert rc == 2 and rep["status"] == "INVALID"
    diag = next(d for d in rep["diagnostics"] if d["side"] == side)

    # first a real success, so a stale one could be shown wrongly
    ui.compare("a+", "a*")
    assert "Proved" in ui.band_text()
    ui.compare(old, new)
    band = ui.band_text()
    assert "Not compared" in band and "kept exactly as it was" in band
    for forbidden in ("Proved", "Equivalent", "Narrowed", "Expanded", "Previous result"):
        assert forbidden not in band, forbidden
    msg = pg.locator("#diag-" + side).inner_text()
    assert diag["message"] in msg
    m = re.search(r"Position (\d+)(?:–(\d+))?", msg)
    assert m and int(m.group(1)) == diag["start"] + 1, msg
    if m.group(2):
        assert int(m.group(2)) == diag["end"]
    # input preserved byte for byte and the other side is not accused
    assert ui.old.input_value() == old and ui.new.input_value() == new
    other = "new" if side == "old" else "old"
    other_diag = [d for d in rep["diagnostics"] if d["side"] == other]
    if not other_diag:
        assert pg.locator("#diag-" + other).inner_text().strip() == ""
    # no stale evidence or export from the earlier success
    assert "Run a comparison" in visible_panel(ui).inner_text()
    assert pg.locator("#tab-trace").get_attribute("aria-disabled") == "true"
    assert pg.locator("#tab-automata").get_attribute("aria-disabled") == "true"
    assert (
        pg.get_by_role("button", name="Download regression cases").get_attribute("aria-disabled")
        == "true"
    )
    # typing clears the diagnostic (it no longer describes the text), without a fake success
    ui.fill(old, new)
    ui.old.press("End")
    pg.keyboard.type("x")
    assert (
        pg.locator("#diag-" + side).inner_text().strip() == ""
        or pg.locator("#diag-" + side).is_hidden()
    )
    assert "Proved" not in ui.band_text()
    is_clean(ui, invalid_422=True)


def test_journey5_example_menu_invalid_item(ui: Any) -> None:
    examples_pick(ui, "(?=a)")
    assert ui.old.input_value() == "(?=a)" and ui.new.input_value() == "a"
    assert "Not compared" in ui.band_text()
    assert "Position" in ui.page.locator("#diag-old").inner_text()
    is_clean(ui, invalid_422=True)


# ------------------------------------------------------------------ journey 6: keyboard only


def test_journey6_keyboard_only_complete_flow(ui: Any) -> None:
    pg = ui.page
    kb = pg.keyboard
    # the page starts with nothing focused; Tab walks the real tab order
    assert pg.evaluate("document.activeElement === document.body")
    order = tab_until(ui, "btn-dialect")
    assert len(order) >= 1  # the skip link comes first, then the dialect badge

    # dialects dialog: Enter opens, focus moves into it, Escape closes and returns focus
    kb.press("Enter")
    assert pg.locator("#dlg-dialect").evaluate("d => d.open") is True
    assert pg.evaluate("document.activeElement.id") == "dlg-dialect-t"
    text = pg.locator("#dlg-dialect-b").inner_text()
    assert "full match" in text and "ASCII" in text and "limits" in text.lower()
    limits = ui.srv.get_json("/api/dialect")["limits"]
    biggest = max(v for v in limits.values() if isinstance(v, int))
    assert re.search(rf"{biggest:,}|{biggest}", text), (biggest, text[:400])
    assert "ascii-fullmatch-v1" in (pg.locator("#btn-dialect").get_attribute("aria-label") or "")
    close_dialog(ui, "btn-dialect")
    assert pg.locator("#dlg-dialect").evaluate("d => d.open") is False

    # theme toggle by keyboard persists only the theme key
    tab_until(ui, "btn-theme")
    before = pg.locator("#btn-theme").get_attribute("aria-label")
    kb.press("Enter")
    after = pg.locator("#btn-theme").get_attribute("aria-label")
    assert before != after and after.startswith("Theme: ")
    mode = after.split(":")[1].split(".")[0].strip()
    assert storage(ui)["local"] == {THEME_KEY: mode}

    # shortcuts dialog via keyboard
    tab_until(ui, "btn-help")
    kb.press("Space")
    assert pg.locator("#dlg-keys").evaluate("d => d.open") is True
    close_dialog(ui, "btn-help")

    # patterns typed on the keyboard, compared with Ctrl+Enter
    tab_until(ui, "old")
    kb.type("a|b")
    kb.press("Tab")
    assert active_id(ui) == "new"
    kb.type("b|c")
    assert (ui.old.input_value(), ui.new.input_value()) == ("a|b", "b|c")
    kb.press("Control+Enter")
    ui.settle()
    assert "Changed" in ui.band_text() and "Proved" in ui.band_text()

    # Examples menu by keyboard: arrows move, Enter picks, Escape would close
    tab_until(ui, "ex-btn")
    kb.press("Enter")
    assert pg.locator("#ex-btn").get_attribute("aria-expanded") == "true"
    kb.press("ArrowDown")
    kb.press("End")
    kb.press("Home")
    kb.press("Enter")  # first item: a|b -> [ab]
    ui.settle()
    assert ui.old.input_value() == "a|b" and ui.new.input_value() == "[ab]"
    assert "Equivalent" in ui.band_text()
    kb.press("Alt+s")  # swap by shortcut, then recompare by shortcut
    assert ui.old.input_value() == "[ab]" and ui.new.input_value() == "a|b"
    kb.press("Control+Enter")
    ui.settle()
    assert "Equivalent" in ui.band_text()

    # new pair typed on the keyboard (select all, overwrite), then tabs
    tab_until(ui, "old")
    kb.press("Control+a")
    kb.type("a|b")
    kb.press("Tab")
    kb.press("Control+a")
    kb.type("b|c")
    kb.press("Control+Enter")
    ui.settle()
    assert "Changed" in ui.band_text()
    # tabs: roving tabindex, arrows with wrap, Home/End
    tab_until(ui, "tab-diff")
    assert pg.locator("#tab-trace").get_attribute("tabindex") == "-1"
    seq = []
    for _ in range(5):
        kb.press("ArrowRight")
        seq.append(selected_tab(ui))
        assert active_id(ui) == pg.locator("[role=tab][aria-selected=true]").get_attribute("id")
    assert seq == ["Trace", "Automata", "Metrics", "Differences", "Trace"]
    kb.press("End")
    assert selected_tab(ui) == "Metrics"
    kb.press("Home")
    assert selected_tab(ui) == "Differences"
    kb.press("ArrowLeft")
    assert selected_tab(ui) == "Metrics"  # wraps backwards
    kb.press("Home")

    # trace by keyboard: Trace tab, type the removed example, Ctrl+Enter
    kb.press("ArrowRight")
    assert selected_tab(ui) == "Trace"
    tab_until(ui, "trace-in")
    kb.type("a")
    kb.press("Control+Enter")
    ui.wait_js(
        "() => { const o = document.getElementById('trace-out');"
        " return o.getAttribute('aria-busy') === 'false' && !!o.querySelector('h3'); }"
    )
    assert "Accepted" in pg.locator("#trace-out").inner_text()
    # Show in Automata is a real button reachable and activatable from the keyboard
    for _ in range(40):
        if str(pg.evaluate("document.activeElement.getAttribute('aria-label') || ''")).startswith(
            "Show state"
        ):
            break
        kb.press("Tab")
    else:
        raise AssertionError("Tab never reached a Show in Automata button")
    kb.press("Enter")
    assert selected_tab(ui) == "Automata"
    is_clean(ui)


def test_journey6_keyboard_shortcuts_ignored_while_dialog_open(ui: Any) -> None:
    kb = ui.page.keyboard
    ui.fill("a|b", "b|c")
    tab_until(ui, "btn-dialect")
    kb.press("Enter")
    kb.press("Control+Enter")  # must not compare behind the dialog
    ui.page.wait_for_timeout(400)
    assert "idle" in (ui.page.locator("#band").get_attribute("class") or "")
    close_dialog(ui, "btn-dialect")
    kb.press("Control+Enter")
    ui.settle()
    assert "Changed" in ui.band_text()


def test_defect_focus_stolen_after_dialog_escape(ui: Any) -> None:
    """Regression test for D-T08e-1 (fixed): Escape on a dialog, then Tab to the field and type.

    The dialog's queued ``close`` event used to move focus back to the opener after the user
    had already moved on, swallowing keystrokes (a timing race, about half of fast runs). The
    handler now restores focus only when nothing else holds it. The race is repeated 12 times.
    """
    pg = ui.page
    kb = pg.keyboard
    for attempt in range(12):
        pg.reload()
        pg.wait_for_selector("#old")
        tab_until(ui, "btn-help")
        kb.press("Space")
        kb.press("Escape")
        tab_until(ui, "old")
        kb.type("abc")
        assert ui.old.input_value() == "abc", (
            f"D-T08e-1 regressed on attempt {attempt}: field holds {ui.old.input_value()!r}"
        )


# ------------------------------------------------------------------ distinguishable states

GET_STYLE = """(el) => { const c = getComputedStyle(el);
  return {text: el.innerText.trim(), border: c.borderTopStyle, bw: c.borderTopWidth,
    bg: c.backgroundColor, bgimg: c.backgroundImage, color: c.color}; }"""


def test_proved_inconclusive_unknown_are_distinguishable_by_text_and_border(ui: Any) -> None:
    pg = ui.page
    ui.compare("a|b", "b|c")
    proved_seal = pg.locator("#band .seal:visible").first.evaluate(GET_STYLE)
    proved_none = pg.locator("#panel-diff .none").first
    # a changed pair has one proved witness row and one proved none? use the narrowing pair
    ui.compare("a{1,3}", "a{2,3}")
    proved_seal = pg.locator("#band .seal:visible").first.evaluate(GET_STYLE)
    none_row = pg.locator("#panel-diff .none:not(.unknown)").first
    proved_none_style = none_row.evaluate(GET_STYLE)
    del proved_none

    ui.compare(*INCONC)
    inc_seal = pg.locator("#band .seal:visible").first.evaluate(GET_STYLE)
    unknown_row = pg.locator("#panel-diff .none.unknown").first
    unk_style = unknown_row.evaluate(GET_STYLE)

    # semantic text differs and never overlaps
    assert proved_seal["text"].endswith("Proved") and inc_seal["text"].endswith("Could not prove")
    assert "?" in inc_seal["text"] and "?" not in proved_seal["text"]
    assert "None, proved" in proved_none_style["text"] and "proved" not in unk_style["text"]
    assert "Unknown" in unk_style["text"] and "Unknown" not in proved_none_style["text"]
    # visual: the border style carries the difference, not only colour
    assert proved_seal["border"] != inc_seal["border"]
    assert inc_seal["border"] == "dashed"
    assert unk_style["border"] == "dashed" and proved_none_style["border"] != "dashed"
    assert unk_style["bgimg"] != "none" and proved_none_style["bgimg"] == "none"
    # all three pairwise distinct as (text, border) signatures
    sigs = {
        (proved_seal["text"], proved_seal["border"]),
        (inc_seal["text"], inc_seal["border"]),
        (unk_style["text"][:7], unk_style["border"]),
    }
    assert len(sigs) == 3
    # same in dark theme
    for _ in range(3):
        if (pg.locator("#btn-theme").get_attribute("aria-label") or "").startswith("Theme: dark"):
            break
        pg.locator("#btn-theme").click()
    assert pg.locator("#band .seal:visible").first.evaluate(GET_STYLE)["border"] == "dashed"
    assert pg.locator("#panel-diff .none.unknown").first.evaluate(GET_STYLE)["border"] == "dashed"
    is_clean(ui)


# ------------------------------------------------------------------ privacy


def test_privacy_storage_cookies_url_and_network_after_all_journeys(
    make_page: Any, server: Server, tmp_path: Path
) -> None:
    u = make_page()
    u.open()
    secret_old, secret_new = "secret[xyz]+", "secret[xyz]*"
    # equivalent, narrowed, control witness, inconclusive, invalid, example, trace, copy, exports
    u.compare("a|b", "[ab]")
    download(u, "Download regression cases", tmp_path / "c.json")
    u.compare(secret_old, secret_new)
    u.tab("Trace")
    trace_it(u, "secretx")
    u.tab("Automata")
    u.page.locator("#automata-h").wait_for()
    u.tab("Metrics")
    u.tab("Differences")
    u.compare(*CTRL)
    u.page.get_by_role("button", name="Copy raw").click()
    u.compare(*INCONC)
    download(u, "Download report JSON", tmp_path / "r.json")
    u.compare("(?=a)", "a")
    examples_pick(u, "a{1,3}")
    u.page.locator("#btn-theme").click()
    u.page.locator("#btn-help").click()
    u.page.keyboard.press("Escape")
    u.page.locator("#btn-dialect").click()
    u.page.keyboard.press("Escape")
    u.compare(secret_old, secret_new)

    st = storage(u)
    assert set(st["local"]) == {THEME_KEY}, st["local"]
    assert st["local"][THEME_KEY] in ("light", "dark", "system")
    assert st["session"] == {} and st["cookie"] == ""
    assert u.page.context.cookies() == []
    assert st["url"] == server.base + "/" and st["hash"] == "" and st["search"] == ""
    assert "secret" not in st["title"]

    # nothing else persisted anywhere script can see
    dbs = u.page.evaluate("async () => (indexedDB.databases ? await indexedDB.databases() : [])")
    caches = u.page.evaluate("async () => (window.caches ? await caches.keys() : [])")
    assert dbs == [] and caches == []

    # network: only same-origin document, /static/* and /api/*; patterns only in POST bodies
    host = urlparse(server.base).netloc
    api_posts = 0
    for entry in u.probe.requests:
        method, url = entry.split(" ", 1)
        p = urlparse(url)
        assert p.scheme == "http" and p.netloc == host, entry
        assert p.path == "/" or p.path.startswith(("/static/", "/api/")), entry
        assert p.query == "" and p.fragment == "", entry
        assert "secret" not in url and "a%7Cb" not in url, entry
        if p.path.startswith("/api/") and method == "POST":
            api_posts += 1
        else:
            assert method == "GET", entry
    assert api_posts >= 8
    assert not [e for e in u.probe.requests if "/static/" not in e and "/api/" not in e][1:]
    is_clean(u, invalid_422=True)


def test_privacy_localstorage_is_empty_until_theme_is_chosen(ui: Any) -> None:
    ui.compare("a+", "a*")
    ui.tab("Trace")
    trace_it(ui, "aa")
    assert storage(ui)["local"] == {} and storage(ui)["cookie"] == ""


# ------------------------------------------------------------------ static safety over HTTP

ASSET_RE = re.compile(r"""(?:src|href)=["']([^"']+)["']""")
IMPORT_RE = re.compile(r"""(?:from\s+|import\s*\(?\s*)['"](\.{1,2}/[^'"]+)['"]""")


def _get(srv: Server, path: str) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(srv.base + path)  # noqa: S310
    with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
        return resp.status, {k.lower(): v for k, v in resp.headers.items()}, resp.read()


def _crawl_assets(srv: Server) -> dict[str, tuple[dict[str, str], str]]:
    """Fetch / and everything it (transitively) references under /static/, over HTTP."""
    found: dict[str, tuple[dict[str, str], str]] = {}
    status, headers, body = _get(srv, "/")
    assert status == 200
    found["/"] = (headers, body.decode("utf-8"))
    queue = [a for a in ASSET_RE.findall(found["/"][1]) if a.startswith("/static/")]
    while queue:
        path = queue.pop()
        if path in found:
            continue
        status, headers, body = _get(srv, path)
        assert status == 200, path
        text = body.decode("utf-8")
        found[path] = (headers, text)
        if path.endswith(".js"):
            base = path.rsplit("/", 1)[0]
            for rel in IMPORT_RE.findall(text):
                parts = base.split("/")
                for seg in rel.split("/"):
                    if seg == "..":
                        parts.pop()
                    elif seg != ".":
                        parts.append(seg)
                queue.append("/".join(parts))
        if path.endswith(".css"):
            for ref in re.findall(r"url\(['\"]?(/static/[^'\")]+)", text):
                queue.append(ref)
    return found


def test_static_assets_have_csp_and_no_unsafe_constructs(server: Server) -> None:
    assets = _crawl_assets(server)
    kinds = {p.rsplit(".", 1)[-1] for p in assets if "." in p}
    assert {"js", "css"} <= kinds and len(assets) >= 20, sorted(assets)
    for path, (headers, text) in assets.items():
        csp = headers.get("content-security-policy", "")
        assert "default-src 'self'" in csp, (path, csp)
        assert "unsafe-inline" not in csp and "unsafe-eval" not in csp, (path, csp)
        assert headers.get("x-content-type-options", "").lower() == "nosniff", path
        if path.endswith(".js"):
            for pat in (
                r"\.innerHTML\b",
                r"\bouterHTML\b",
                r"\binsertAdjacentHTML\b",
                r"\bdocument\.write",
                r"\beval\s*\(",
                r"\bnew\s+Function\b",
                r"\bFunction\s*\(",
                r"\bsetTimeout\s*\(\s*['\"`]",
                r"\bsetInterval\s*\(\s*['\"`]",
                r"\bimportScripts\b",
                r"\bsrcdoc\b",
            ):
                # comments may legitimately mention the banned names; scan code lines only
                code = "\n".join(
                    ln for ln in text.splitlines() if not ln.lstrip().startswith(("//", "*", "/*"))
                )
                code = re.sub(r"//[^\n'\"`]*$", "", code, flags=re.M)
                assert not re.search(pat, code), (path, pat)
            # the only storage write in the whole front end is the theme key
            assert not re.search(r"\b(sessionStorage|indexedDB|document\.cookie)\b", text), path
            for call in re.findall(r"\blocalStorage\.setItem\(\s*([A-Za-z_']+)", text):
                assert call in ("KEY", "'regex-change-theme'"), (path, call)
            for url in re.findall(r"https?://[^\s'\"`)]+", text):
                assert url.startswith(("http://www.w3.org/2000/svg", "http://127.0.0.1")), (
                    path,
                    url,
                )
        if path.endswith(".css"):
            assert not re.search(r"@import|https?://", text), path

    html = assets["/"][1]
    assert not re.search(r"<script(?![^>]*\bsrc=)", html, re.IGNORECASE)  # no inline script
    assert not re.search(r"<style\b", html, re.IGNORECASE)
    assert not re.search(r"\sstyle\s*=", html, re.IGNORECASE)
    assert not re.search(r"\son[a-z]+\s*=", html, re.IGNORECASE)  # no inline handlers
    assert not re.search(r"javascript:", html, re.IGNORECASE)
    for tag in re.findall(r"<(?:script|link|img|iframe)[^>]*>", html):
        for ref in re.findall(r"(?:src|href)=[\"']([^\"']+)", tag):
            assert ref.startswith("/static/") or ref.startswith("#"), tag


def test_static_404_and_api_responses_also_carry_csp(server: Server) -> None:
    _status, headers, _ = _get(server, "/api/dialect")
    assert "default-src 'self'" in headers.get("content-security-policy", "")
    with pytest.raises(urllib.error.HTTPError) as info:
        _get(server, "/static/does-not-exist.js")
    assert info.value.code == 404
    assert "default-src 'self'" in info.value.headers.get("Content-Security-Policy", "")


def test_dom_has_no_inline_handlers_or_inline_style_after_a_full_run(ui: Any) -> None:
    ui.compare("a|b", "b|c")
    ui.tab("Trace")
    trace_it(ui, "a")
    ui.tab("Automata")
    ui.page.locator("#automata-h").wait_for()
    bad = ui.page.evaluate(
        """() => { const out = [];
        for (const el of document.querySelectorAll('*')) {
          for (const a of el.attributes)
            if (/^on/i.test(a.name)) out.push(el.tagName + ' ' + a.name);
          if (el.tagName === 'SCRIPT' && !el.src) out.push('inline script');
          if (el.tagName === 'IFRAME' || el.tagName === 'OBJECT' || el.tagName === 'EMBED')
            out.push(el.tagName);
        }
        return out; }"""
    )
    assert bad == []
    csp_violations = [c for c in ui.probe.console if "Content Security Policy" in c[1]]
    assert csp_violations == []
    is_clean(ui)
