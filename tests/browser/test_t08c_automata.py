"""T08c: the Automata tab, black box in real Chrome against a real ``serve`` process.

Oracle: POST /api/compare (report.graphs). Real engine cases are used for every state:
``a|b`` vs ``[ab]`` (all stages built), ``[ab]*a[ab]{7}`` vs ``a`` (old DFA and minimized DFA
really are omitted by the 150-state diagram limit) and ``[ab]*a[ab]{11}`` vs ``[ab]*a[ab]{12}``
(really INCONCLUSIVE: the old DFA and the whole new side were never built).
"""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from test_t08a_a11y import _set_theme, focused
from test_t08b_trace import open_trace, run_trace

COMPLETE = ("a|b", "[ab]")
OMITTED = ("[ab]*a[ab]{7}", "a")
INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")
STAGES = {"nfa": "NFA", "dfa": "DFA", "minimized": "Minimized DFA"}
PANEL = "#panel-automata"


def report_for(ui: Any, old: str, new: str) -> dict[str, Any]:
    status, text = ui.srv.post("/api/compare", {"old": old, "new": new})
    assert status == 200
    return dict(json.loads(text))


def open_automata(ui: Any, old: str, new: str) -> dict[str, Any]:
    ui.compare(old, new)
    ui.tab("Automata")
    ui.page.locator("#automata-h").wait_for()
    return report_for(ui, old, new)


def stage_btn(ui: Any, stage: str) -> Any:
    return ui.page.get_by_role("group", name="Automaton stage").get_by_role(
        "button", name=STAGES[stage], exact=True
    )


def side_btn(ui: Any, side: str) -> Any:
    return ui.page.get_by_role("group", name="Pattern side").get_by_role(
        "button", name=side.capitalize(), exact=True
    )


def view_btn(ui: Any) -> Any:
    return ui.page.get_by_role("button", name=re.compile("^Show as (table|graph)$"))


def pick(ui: Any, side: str, stage: str) -> None:
    side_btn(ui, side).click()
    stage_btn(ui, stage).click()
    expected = f"{'Old' if side == 'old' else 'New'} side: {STAGES[stage]}"
    ui.wait_js("(t) => (document.getElementById('automata-h') || {}).textContent === t", expected)


def merged_edges(graph: dict[str, Any]) -> int:
    return len({(e["from"], e["to"]) for e in graph["edges"]})


def svg_label(ui: Any) -> str:
    return str(ui.page.locator(PANEL + " svg.gsvg").get_attribute("aria-label"))


def node_ids(ui: Any) -> list[int]:
    return [
        int(v)
        for v in ui.page.locator(PANEL + " svg g[data-state]").evaluate_all(
            "els => els.map(e => e.getAttribute('data-state'))"
        )
    ]


# ------------------------------------------------------------------ availability


def test_tab_is_disabled_until_a_result_exists(ui: Any) -> None:
    tab = ui.page.get_by_role("tab", name="Automata")
    assert tab.get_attribute("aria-disabled") == "true"
    tab.click(force=True)
    ui.page.get_by_text("Run a comparison first to see the automata.").first.wait_for()
    assert tab.get_attribute("aria-selected") == "false"
    ui.compare(*COMPLETE)
    assert tab.get_attribute("aria-disabled") == "false"
    tab.click()
    assert tab.get_attribute("aria-selected") == "true"
    assert ui.page.get_by_role("tabpanel", name="Automata").is_visible()


# ------------------------------------------------------------------ graph and summary


def test_graph_matches_the_report_for_every_side_and_stage(ui: Any) -> None:
    report = open_automata(ui, *COMPLETE)
    assert stage_btn(ui, "minimized").get_attribute("aria-pressed") == "true"  # the default
    assert side_btn(ui, "old").get_attribute("aria-pressed") == "true"
    for side in ("old", "new"):
        for stage in STAGES:
            pick(ui, side, stage)
            graph = report["graphs"][side][stage]
            assert not graph["omitted"]
            label = svg_label(ui)
            n = len(graph["states"])
            assert f": {n} state{'' if n == 1 else 's'}, " in label
            assert f"{merged_edges(graph)} edge" in label
            assert f"Start state {graph['start']}." in label
            if graph["accepting"]:
                assert ", ".join(str(a) for a in graph["accepting"]) in label
            svg = ui.page.locator(PANEL + " svg.gsvg")
            assert svg.get_attribute("role") == "img"
            assert node_ids(ui) == graph["states"]
            assert ui.page.locator(PANEL + " svg .gacc").count() == len(graph["accepting"])
            dead = ui.page.locator(PANEL + " svg .gdead")
            assert dead.count() == (0 if graph["sink"] is None else 1)
            if graph["sink"] is not None:
                assert "dead" in str(dead.text_content())
            # the summary is also plain visible text, not only an attribute
            assert label in str(ui.page.locator(PANEL + " .asummary").first.inner_text())
            assert ui.page.locator(PANEL + " svg .glabel").count() == merged_edges(graph)


def test_graph_scrolls_inside_a_labelled_region(ui: Any) -> None:
    open_automata(ui, *COMPLETE)
    region = ui.page.get_by_role("region", name=re.compile("^Graph of Old side: Minimized DFA"))
    assert region.get_attribute("tabindex") == "0"
    assert "scrolls" in str(region.get_attribute("aria-label"))
    region.focus()
    assert focused(ui)["tag"] == "DIV"


def test_svg_has_no_inline_style_script_or_external_reference(ui: Any) -> None:
    open_automata(ui, *COMPLETE)
    bad = ui.page.evaluate(
        "(() => { const out = [];"
        " const banned = ['SCRIPT', 'FOREIGNOBJECT', 'IMAGE', 'USE'];"
        " for (const el of document.querySelectorAll('#panel-automata *')) {"
        " for (const a of el.attributes) { if (a.name === 'style' || a.name.startsWith('on')"
        " || a.name === 'href' || a.name === 'src') out.push(el.tagName + '@' + a.name); }"
        " if (banned.includes(el.tagName.toUpperCase())) out.push(el.tagName); }"
        " return out; })()"
    )
    assert bad == []
    assert ui.probe.page_errors == []
    assert [m for m in ui.probe.console if m[0] == "error"] == []


# ------------------------------------------------------------------ transition table


def test_transition_table_is_a_real_table_matching_the_graph(ui: Any) -> None:
    report = open_automata(ui, *COMPLETE)
    pick(ui, "old", "dfa")
    graph = report["graphs"]["old"]["dfa"]
    view_btn(ui).click()
    assert view_btn(ui).inner_text().strip() == "Show as graph"
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 0
    table = ui.page.get_by_role("table", name=re.compile("Old side, DFA"))
    headers = table.get_by_role("columnheader").all_inner_texts()
    assert [h.strip() for h in headers] == ["State", "Role", "On characters → next state"]
    rows = table.locator("tbody tr")
    assert rows.count() == len(graph["states"])
    for i, state in enumerate(graph["states"]):
        row = rows.nth(i)
        assert row.get_by_role("rowheader").inner_text().strip() == str(state)
        text = str(row.inner_text())
        if state == graph["start"]:
            assert "start" in text
        if state in graph["accepting"]:
            assert "accepting" in text
        if state == graph["sink"]:
            assert "dead state" in text
        for edge in graph["edges"]:
            if edge["from"] == state:
                assert edge["label"] in text
    view_btn(ui).click()
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 1
    assert ui.page.get_by_role("table", name=re.compile("Old side, DFA")).count() == 0


def test_epsilon_moves_are_drawn_distinctly_in_graph_and_table(ui: Any) -> None:
    report = open_automata(ui, *COMPLETE)
    nfa = report["graphs"]["old"]["nfa"]
    assert any(e["label"] == "epsilon" for e in nfa["edges"])
    pick(ui, "old", "nfa")
    labels = ui.page.locator(PANEL + " svg .glabel").all_text_contents()
    assert any("ε" in label for label in labels)
    assert not any("epsilon" in label for label in labels)
    view_btn(ui).click()
    eps = ui.page.locator(PANEL + " .atable .aeps")
    assert eps.count() >= 1
    assert eps.first.inner_text().strip() == "ε (epsilon)"


def test_view_toggle_is_keyboard_operable(ui: Any) -> None:
    open_automata(ui, *COMPLETE)
    view_btn(ui).focus()
    ui.page.keyboard.press("Enter")
    assert ui.page.get_by_role("table").count() >= 1
    assert view_btn(ui).inner_text().strip() == "Show as graph"
    ui.page.keyboard.press("Space")
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 1
    stage_btn(ui, "nfa").focus()
    ui.page.keyboard.press("Enter")
    assert stage_btn(ui, "nfa").get_attribute("aria-pressed") == "true"
    assert stage_btn(ui, "minimized").get_attribute("aria-pressed") == "false"


def test_narrow_screens_start_with_the_table(make_page: Any) -> None:
    u = make_page(viewport={"width": 390, "height": 800})
    u.open()
    open_automata(u, *COMPLETE)
    assert u.page.locator(PANEL + " svg.gsvg").count() == 0
    assert u.page.get_by_role("table").count() >= 1
    assert view_btn(u).inner_text().strip() == "Show as graph"


# ------------------------------------------------------------------ omitted and not built


def test_omitted_stage_shows_the_reason_and_draws_nothing(ui: Any) -> None:
    report = open_automata(ui, *OMITTED)
    reason = report["graphs"]["old"]["dfa"]["reason"]
    assert "exceed the diagram limit of 150 states" in reason
    pick(ui, "old", "dfa")
    text = str(ui.page.locator(PANEL + " .amsg").inner_text())
    assert text.startswith("Omitted: " + reason)
    assert ui.page.locator(PANEL + " svg").count() == 0
    assert ui.page.locator(PANEL + " table").count() == 0
    assert view_btn(ui).get_attribute("aria-disabled") == "true"
    view_btn(ui).click(force=True)  # a disabled toggle does nothing
    assert ui.page.locator(PANEL + " .amsg").count() == 1
    pick(ui, "old", "minimized")
    assert "Omitted:" in str(ui.page.locator(PANEL + " .amsg").inner_text())
    # the NFA of the same side and the other side are still drawn
    pick(ui, "old", "nfa")
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 1
    assert view_btn(ui).get_attribute("aria-disabled") == "false"
    pick(ui, "new", "minimized")
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 1


def test_inconclusive_result_says_not_built_and_never_invents_a_graph(ui: Any) -> None:
    report = open_automata(ui, *INCONC)
    assert report["status"] == "INCONCLUSIVE"
    assert report["graphs"]["new"] is None
    assert report["graphs"]["old"]["dfa"] is None
    tab = ui.page.get_by_role("tab", name="Automata")
    assert tab.get_attribute("aria-disabled") == "false"
    pick(ui, "old", "nfa")  # this one really was built
    assert ui.page.locator(PANEL + " svg.gsvg").count() == 1
    for side, stage in (("old", "dfa"), ("old", "minimized"), ("new", "nfa"), ("new", "minimized")):
        pick(ui, side, stage)
        assert str(ui.page.locator(PANEL + " .amsg").inner_text()).startswith("Not built")
        assert ui.page.locator(PANEL + " svg").count() == 0
        assert ui.page.locator(PANEL + " table").count() == 0
        assert view_btn(ui).get_attribute("aria-disabled") == "true"


def test_empty_state_before_any_result_and_after_an_invalid_pattern(ui: Any) -> None:
    assert "Run a comparison" in str(ui.page.locator(PANEL).text_content())  # hidden panel
    ui.compare(*COMPLETE)
    ui.tab("Automata")
    assert ui.page.locator("#automata-h").count() == 1
    ui.compare("(", "a")  # invalid pattern: no result any more
    tab = ui.page.get_by_role("tab", name="Automata")
    assert tab.get_attribute("aria-disabled") == "true"
    assert tab.get_attribute("aria-selected") == "false"


def test_stale_note_appears_when_patterns_change(ui: Any) -> None:
    open_automata(ui, *COMPLETE)
    note = ui.page.locator(PANEL + " .stale-note")
    assert not note.is_visible()
    ui.old.fill("a|b|c")
    note.wait_for(state="visible")
    assert "Previous result" in str(note.inner_text())


# ------------------------------------------------------------------ Show in Automata


def show_link(ui: Any, side: str, step: int) -> Any:
    pattern = rf"^Show state \d+ in Automata \({side} side, step {step}, minimized DFA\)$"
    return ui.page.get_by_role("button", name=re.compile(pattern))


@pytest.mark.parametrize("side", ["old", "new"])
def test_trace_link_opens_the_minimized_stage_and_marks_the_state(ui: Any, side: str) -> None:
    old, new = "a+", "a*b"
    open_trace(ui, old, new)
    run_trace(ui, "aab")
    report = report_for(ui, old, new)
    link = show_link(ui, side, 2)
    label = str(link.get_attribute("aria-label"))
    state = int(re.search(r"Show state (\d+)", label).group(1))  # type: ignore[union-attr]
    # a state id of a trace is a minimized-DFA id: it must exist in that graph
    assert state in report["graphs"][side]["minimized"]["states"]
    # start on another stage and side so the jump has to switch both
    ui.tab("Automata")
    pick(ui, "new" if side == "old" else "old", "nfa")
    ui.tab("Trace")
    link = show_link(ui, side, 2)
    link.click()
    assert ui.page.get_by_role("tab", name="Automata").get_attribute("aria-selected") == "true"
    assert stage_btn(ui, "minimized").get_attribute("aria-pressed") == "true"
    assert side_btn(ui, side).get_attribute("aria-pressed") == "true"
    assert focused(ui)["id"] == "automata-h"
    halos = ui.page.locator(PANEL + " svg .ghalo")
    assert halos.count() == 1
    marked = halos.locator("xpath=..").get_attribute("data-state")
    assert marked == str(state)
    # the live region is filled a moment after the jump (cleared first so it is re-announced)
    ui.wait_js(
        "(t) => document.getElementById('automata-live').textContent.includes(t)",
        f"State {state} is marked.",
    )
    assert "Selected from the trace" in str(ui.page.locator(PANEL).inner_text())
    # the same mark in the table view
    view_btn(ui).click()
    row = ui.page.locator(PANEL + " tr.ahl")
    assert row.count() == 1
    assert row.get_by_role("rowheader").inner_text().strip() == str(state)
    assert "selected from the trace" in str(row.inner_text())
    # the mark belongs to that side's minimized graph only
    stage_btn(ui, "dfa").click()
    assert ui.page.locator(PANEL + " .ahl, " + PANEL + " .ghalo").count() == 0


def test_trace_link_into_an_omitted_minimized_graph_says_it_cannot_be_marked(ui: Any) -> None:
    # Real flow: the old minimized DFA (257 states) is omitted by the diagram limit, but the
    # trace still works, so its rows still offer the link. It must not pretend to mark anything.
    old, new = OMITTED
    open_trace(ui, old, new)
    run_trace(ui, "aab")
    report = report_for(ui, old, new)
    assert report["graphs"]["old"]["minimized"]["omitted"] is True
    show_link(ui, "old", 3).click()
    assert ui.page.get_by_role("tab", name="Automata").get_attribute("aria-selected") == "true"
    assert stage_btn(ui, "minimized").get_attribute("aria-pressed") == "true"
    assert side_btn(ui, "old").get_attribute("aria-pressed") == "true"
    texts = ui.page.locator(PANEL + " .amsg").all_inner_texts()
    assert any("cannot be marked" in t for t in texts), texts
    assert any(t.startswith("Omitted:") for t in texts), texts
    assert ui.page.locator(PANEL + " .ghalo").count() == 0
    assert ui.page.locator(PANEL + " svg").count() == 0
    assert ui.page.locator(PANEL + " table").count() == 0
    assert "Selected from the trace" not in str(ui.page.locator(PANEL).inner_text())
    # the other side was built, so its link does mark a state
    ui.tab("Trace")
    show_link(ui, "new", 1).click()
    assert ui.page.locator(PANEL + " svg .ghalo").count() == 1


def test_trace_ids_are_minimized_ids_not_plain_dfa_ids(ui: Any) -> None:
    # (a|b)c: the DFA has 5 states, the minimized DFA 4, and the numbering differs. The trace
    # of "ac" ends in minimized state 3, which accepts; DFA state 3 does NOT accept (4 does).
    old, new = "(a|b)c", "(a|b)d"
    open_trace(ui, old, new)
    run_trace(ui, "ac")
    report = report_for(ui, old, new)
    graphs = report["graphs"]["old"]
    assert len(graphs["minimized"]["states"]) < len(graphs["dfa"]["states"])
    status, text = ui.srv.post("/api/trace", {"pattern": old, "input": "ac"})
    assert status == 200
    final = json.loads(text)["states"][-1]
    assert final in graphs["minimized"]["states"]
    assert final in graphs["minimized"]["accepting"]
    assert final not in graphs["dfa"]["accepting"]  # same id, different meaning in the DFA
    link = show_link(ui, "old", 2)
    assert f"Show state {final} in Automata" in str(link.get_attribute("aria-label"))
    link.click()
    marked = ui.page.locator(PANEL + " svg .ghalo").locator("xpath=..").get_attribute("data-state")
    assert marked == str(final)
    assert "accepting" in str(
        ui.page.locator(PANEL + f" svg g[data-state='{final}']").locator("title").text_content()
    )
    # the same id on the plain DFA stage: no mark, and it is not an accepting state there
    stage_btn(ui, "dfa").click()
    ui.wait_js("() => document.getElementById('automata-h').textContent === 'Old side: DFA'")
    assert ui.page.locator(PANEL + " .ghalo").count() == 0
    title = ui.page.locator(PANEL + f" svg g[data-state='{final}']").locator("title")
    assert "accepting" not in str(title.text_content())
    assert "selected" not in str(title.text_content())


# ------------------------------------------------------------------ responsive, themes


@pytest.mark.parametrize("width", [320, 768, 1280])
def test_no_horizontal_page_overflow_and_graph_scrolls_inside(make_page: Any, width: int) -> None:
    u = make_page(viewport={"width": width, "height": 900})
    u.open()
    open_automata(u, "[ab]*a[ab]{4}", "[ab]*a[ab]{3}")
    for mode in ("graph", "table"):
        if view_btn(u).inner_text().strip() == (
            "Show as table" if mode == "table" else "Show as graph"
        ):
            view_btn(u).click()
        overflow = u.page.evaluate(
            "document.documentElement.scrollWidth - document.documentElement.clientWidth"
        )
        assert overflow <= 0, (mode, overflow)
    region = u.page.locator(PANEL + " .ascroll")
    box = region.bounding_box()
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= width + 0.5
    if width == 320:
        pick(u, "old", "minimized")
        if view_btn(u).inner_text().strip() == "Show as graph":
            view_btn(u).click()
        scrolls = u.page.evaluate(
            "(() => { const r = document.querySelector('#panel-automata .ascroll');"
            " return r.scrollWidth > r.clientWidth; })()"
        )
        assert scrolls  # wide graph: the region scrolls, the page does not
    small = {}
    for name, loc in {
        "old": side_btn(u, "old"),
        "new": side_btn(u, "new"),
        "nfa": stage_btn(u, "nfa"),
        "dfa": stage_btn(u, "dfa"),
        "min": stage_btn(u, "minimized"),
        "view": view_btn(u),
    }.items():
        b = loc.bounding_box()
        assert b is not None, name
        if b["height"] < 43.5 or b["width"] < 43.5:
            small[name] = (b["width"], b["height"])
    assert small == {}, small


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_both_themes_keep_ink_and_surface_distinct_and_pressed_state_visible(
    make_page: Any, theme: str
) -> None:
    u = make_page(reduced_motion="reduce")
    u.open()
    _set_theme(u, theme)
    open_automata(u, *COMPLETE)
    probe = u.page.evaluate(
        "(() => { const q = (s) => document.querySelector(s);"
        " const ring = getComputedStyle(q('#panel-automata .gring'));"
        " const on = getComputedStyle(q('#panel-automata .seg[aria-pressed=\"true\"]'));"
        " const off = getComputedStyle(q('#panel-automata .agroup .seg[aria-pressed=\"false\"]'));"
        " return { fill: ring.fill, stroke: ring.stroke, onBg: on.backgroundColor,"
        " offBg: off.backgroundColor, onUnderline: on.textDecorationLine,"
        " offUnderline: off.textDecorationLine }; })()"
    )
    assert probe["fill"] != probe["stroke"]
    assert probe["onBg"] != probe["offBg"]
    assert probe["onUnderline"] != probe["offUnderline"]  # not colour alone
    assert u.probe.page_errors == []


def test_drawing_and_switching_creates_no_console_errors(ui: Any) -> None:
    open_automata(ui, *COMPLETE)
    for side in ("old", "new"):
        for stage in STAGES:
            pick(ui, side, stage)
    assert ui.probe.page_errors == []
    assert [m for m in ui.probe.console if m[0] in ("error", "warning")] == []
