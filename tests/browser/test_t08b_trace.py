"""T08b QA: the Trace tab, black box in real Chrome against a real ``serve`` process.

Oracles: the real ``regex-change trace --json`` CLI and POST /api/trace / POST /api/compare
(graphs[side].minimized.sink). Locators use roles and labels; the few CSS hooks are noted.
"""

from __future__ import annotations

import json
import re
import subprocess
from typing import Any

import pytest
from conftest import PY, ROOT
from test_t08a_a11y import CONTRAST_JS, _set_theme, focused

INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")
BUSY = "The server is busy with another request"
EMPTY_LABEL = "⟨empty string⟩"
RESULT_READY = (
    "() => { const o = document.getElementById('trace-out');"
    " return o.getAttribute('aria-busy') === 'false' &&"
    " !!o.querySelector('h3, .tmsgbox'); }"
)


# ------------------------------------------------------------------ helpers


def cli_trace(pattern: str, text: str) -> dict[str, Any]:
    p = subprocess.run(
        [PY, "-m", "regex_change", "trace", "--pattern", pattern, "--input", text, "--json"],
        cwd=ROOT,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert p.returncode in (0, 1), p.stderr
    return dict(json.loads(p.stdout.decode("utf-8")))


def trace_box(ui: Any) -> Any:
    return ui.page.get_by_label("Input string to trace")


def trace_btn(ui: Any) -> Any:
    return ui.page.get_by_role("button", name=re.compile(r"^Trace (Ctrl|⌘)"))


def open_trace(ui: Any, old: str, new: str) -> None:
    ui.compare(old, new)
    ui.tab("Trace")
    trace_box(ui).wait_for()


def wait_result(ui: Any) -> None:
    ui.wait_js(RESULT_READY)


def run_trace(ui: Any, text: str) -> None:
    trace_box(ui).fill(text)
    trace_btn(ui).click()
    wait_result(ui)


def card(ui: Any, side: str) -> Any:
    name = "Old pattern" if side == "old" else "New pattern"
    return ui.page.locator("#trace-out .tside").filter(
        has=ui.page.get_by_role("heading", name=name)
    )


def strip_states(ui: Any, side: str) -> list[int]:
    rows = card(ui, side).get_by_role("table").get_by_role("row")
    out = []
    for i in range(1, rows.count()):  # row 0 is the header
        cells = rows.nth(i).get_by_role("cell").all_inner_texts()
        if len(cells) == 3:
            out.append(int(re.match(r"\d+", cells[2].strip()).group(0)))  # type: ignore[union-attr]
    return out


def record_traces(ui: Any) -> list[dict[str, Any]]:
    reqs: list[dict[str, Any]] = []

    def on_request(r: Any) -> None:
        if r.url.endswith("/api/trace") and r.method == "POST":
            reqs.append({"raw": r.post_data, "json": json.loads(r.post_data)})

    ui.page.on("request", on_request)
    return reqs


def out_text(ui: Any) -> str:
    return str(ui.page.locator("#trace-out").inner_text())


# ------------------------------------------------------------------ vs the CLI

CASES = [
    ("a+", "a*", "aa", "Both accept"),
    ("a+", "a*", "b", "Both reject"),
    ("a+", "a*", "", "New accepts, old rejects (added example)"),
    ("a{1,3}", "a{2,3}", "a", "Old accepts, new rejects (this is a removed example)"),
    ("a|b", "[ab]", "b", "Both accept"),
    ("[ab]*b", "[ab]*", "aba", "New accepts, old rejects (added example)"),
]


@pytest.mark.parametrize(("old", "new", "text", "summary"), CASES)
def test_trace_matches_cli(ui: Any, old: str, new: str, text: str, summary: str) -> None:
    open_trace(ui, old, new)
    run_trace(ui, text)
    assert summary in out_text(ui)
    for side, pattern in (("old", old), ("new", new)):
        expected = cli_trace(pattern, text)
        assert expected["status"] == "COMPLETE"
        assert strip_states(ui, side) == expected["states"]
        c = card(ui, side)
        word = "Accepted" if expected["accepted"] else "Rejected"
        other = "Rejected" if expected["accepted"] else "Accepted"
        assert word in c.inner_text()
        assert other not in c.inner_text()
        final = c.get_by_role("table").get_by_role("row").last.inner_text()
        assert ("final state, accepts" if expected["accepted"] else "final state, rejects") in final
        assert "start state" in c.get_by_role("table").get_by_role("row").nth(1).inner_text()
    # the heading names the input and takes focus
    assert ui.page.evaluate("document.activeElement.id") == "trace-h"
    assert ui.probe.page_errors == []


def test_strip_table_is_screen_reader_structured(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    run_trace(ui, "aab")
    table = card(ui, "old").get_by_role("table")
    assert table.locator("caption").inner_text().strip()
    headers = table.locator("th[scope='col']").all_inner_texts()
    assert [h.strip() for h in headers] == ["Step", "Consumed", "State"]
    # each state strip is a labelled, keyboard-reachable scroll region
    region = ui.page.get_by_role("region", name=re.compile("State strip, old side"))
    assert region.get_attribute("tabindex") == "0"


def test_dead_state_is_the_sink_of_the_minimized_graph(ui: Any, server: Any) -> None:
    status, body = server.post("/api/compare", {"old": "a+", "new": "b"})
    assert status == 200
    sink = json.loads(body)["graphs"]["old"]["minimized"]["sink"]
    assert isinstance(sink, int)
    open_trace(ui, "a+", "b")
    run_trace(ui, "b")
    expected = cli_trace("a+", "b")["states"]
    assert strip_states(ui, "old") == expected
    rows = card(ui, "old").get_by_role("table").get_by_role("row")
    last = rows.last.inner_text()
    assert expected[-1] == sink
    assert "dead state (no match possible)" in last
    assert "a dead state" in card(ui, "old").inner_text()
    # the start state of a+ is not dead
    assert "dead state" not in rows.nth(1).inner_text()


# ------------------------------------------------------------------ inconclusive


def test_inconclusive_trace_is_honest(ui: Any, server: Any) -> None:
    status, body = server.post("/api/trace", {"pattern": INCONC[0], "input": "ab"})
    assert status == 200
    expected = json.loads(body)
    assert expected["status"] == "INCONCLUSIVE"
    open_trace(ui, *INCONC)
    run_trace(ui, "ab")
    text = out_text(ui)
    assert text.count("Could not trace") == 2
    assert expected["reason"] in text
    assert not re.search(r"\b(Accepted|Rejected)\b", text)
    assert "final state" not in text
    assert ui.page.locator("#trace-out table").count() == 0
    assert "Cannot compare" in text
    for side in ("old", "new"):
        assert card(ui, side).get_by_role("table").count() == 0


def test_accept_reject_inconclusive_distinguishable_without_colour(ui: Any) -> None:
    js = """() => [...document.querySelectorAll('#trace-out p.tverdict')].map(e => {
      const c = getComputedStyle(e);
      return {text: e.innerText.replace(/\\s+/g, ' ').trim(), style: c.borderTopStyle,
              image: c.backgroundImage}; })"""
    open_trace(ui, "a+", "a*")
    run_trace(ui, "")
    rej_acc = ui.page.evaluate(js)  # old rejects, new accepts
    open_trace(ui, *INCONC)
    run_trace(ui, "ab")
    inc = ui.page.evaluate(js)
    rejected, accepted = rej_acc
    assert "✕" in rejected["text"]
    assert "Rejected" in rejected["text"]
    assert "✓" in accepted["text"]
    assert "Accepted" in accepted["text"]
    assert "?" in inc[0]["text"]
    assert "Could not trace" in inc[0]["text"]
    assert len({rejected["text"], accepted["text"], inc[0]["text"]}) == 3
    assert inc[0]["style"] == "dashed"
    assert inc[1]["style"] == "dashed"
    assert rejected["style"] != "dashed"
    assert accepted["style"] != "dashed"
    assert inc[0]["image"] != "none"  # hatched
    assert rejected["image"] == "none"
    assert accepted["image"] == "none"


# ------------------------------------------------------------------ Trace this


@pytest.mark.parametrize(
    ("old", "new", "witness"),
    [
        ("\\d+", "\\d*", ""),
        ("a", "a|\\n", "\n"),
        ("a", "a|\\x1b", "\x1b"),
        ("a", "a|\\r", "\r"),
    ],
)
def test_trace_this_places_exact_witness_and_orders_requests(
    ui: Any, old: str, new: str, witness: str
) -> None:
    reqs = record_traces(ui)
    ui.compare(old, new)
    row = ui.page.locator("#panel-diff div.wrow.added")
    row.get_by_role("button", name="Trace this").click()
    wait_result(ui)
    assert ui.page.get_by_role("tab", name="Trace").get_attribute("aria-selected") == "true"
    assert ui.page.evaluate("document.activeElement.id") == "trace-h"
    assert [r["json"]["pattern"] for r in reqs] == [old, new]  # old first, then new
    for r in reqs:
        assert r["json"]["input"] == witness
        assert r["json"] == {"pattern": r["json"]["pattern"], "input": witness}
        assert "\r" not in r["raw"]
        assert "\n" not in r["raw"]
    if witness == "":
        assert ui.page.locator("#trace-escaped").inner_text() == EMPTY_LABEL
        assert EMPTY_LABEL in ui.page.locator("#trace-h").inner_text()
    else:
        esc = ui.page.locator("#trace-escaped").inner_text()
        assert esc == "".join(f"\\x{ord(c):02x}" for c in witness)
    # the new pattern accepts the added witness and the old one rejects it
    assert "Rejected" in card(ui, "old").inner_text()
    assert "Accepted" in card(ui, "new").inner_text()
    assert "New accepts, old rejects" in out_text(ui)


def test_removed_trace_this_summary(ui: Any) -> None:
    ui.compare("a{1,3}", "a{2,3}")
    ui.page.locator("#panel-diff div.wrow.removed").get_by_role("button", name="Trace this").click()
    wait_result(ui)
    assert "Old accepts, new rejects" in out_text(ui)
    assert strip_states(ui, "old") == cli_trace("a{1,3}", "a")["states"]


def test_placed_cr_witness_does_not_leak_into_typed_text(ui: Any) -> None:
    reqs = record_traces(ui)
    ui.compare("a", "a|\\r")
    ui.page.locator("#panel-diff div.wrow.added").get_by_role("button", name="Trace this").click()
    wait_result(ui)
    assert all(r["json"]["input"] == "\r" for r in reqs)
    reqs.clear()
    # the user now types text that equals the witness modulo CR: it must send what was typed
    box = trace_box(ui)
    box.click()
    ui.page.keyboard.press("Control+a")
    ui.page.keyboard.press("Enter")
    assert box.input_value() == "\n"
    trace_btn(ui).click()
    wait_result(ui)
    assert [r["json"]["input"] for r in reqs] == ["\n", "\n"]
    # and a later, different edit is likewise sent as typed
    reqs.clear()
    run_trace(ui, "x")
    assert [r["json"]["input"] for r in reqs] == ["x", "x"]


# ------------------------------------------------------------------ the form


def test_ctrl_enter_in_trace_box_traces_and_does_not_compare(ui: Any) -> None:
    reqs = record_traces(ui)
    open_trace(ui, "a+", "a*")
    compares = len([r for r in ui.probe.requests if "/api/compare" in r])
    trace_box(ui).fill("aa")
    trace_box(ui).press("Control+Enter")
    wait_result(ui)
    assert len(reqs) == 2
    assert len([r for r in ui.probe.requests if "/api/compare" in r]) == compares
    assert "Both accept" in out_text(ui)
    # plain Enter only adds a new line
    trace_box(ui).press("Enter")
    assert trace_box(ui).input_value() == "aa\n"
    assert len(reqs) == 2


def test_escaped_view_and_counter_follow_the_limit(ui: Any, server: Any) -> None:
    limit = server.get_json("/api/dialect")["limits"]["trace_length"]
    assert limit == 4096
    open_trace(ui, "a+", "a*")
    assert ui.page.locator("#trace-count").inner_text() == f"0/{limit}"
    assert ui.page.locator("#trace-escaped").inner_text() == EMPTY_LABEL
    trace_box(ui).fill("a b\\\t")
    assert ui.page.locator("#trace-count").inner_text() == f"5/{limit}"
    esc = ui.page.locator("#trace-escaped").inner_text()
    assert "␣" in esc
    assert "\\\\" in esc
    assert "\\x09" in esc
    assert trace_box(ui).get_attribute("maxlength") == str(limit)
    trace_box(ui).click()
    ui.page.keyboard.press("Control+a")
    ui.page.keyboard.insert_text("a" * (limit + 500))
    assert len(trace_box(ui).input_value()) == limit
    assert ui.page.locator("#trace-count").inner_text() == f"{limit}/{limit}"


def test_max_length_input_bounded_dom_and_show_all_toggle(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    trace_box(ui).click()
    ui.page.keyboard.insert_text("a" * 4096)
    trace_btn(ui).click()
    wait_result(ui)
    assert ui.page.locator("#trace-out").inner_text().count("Accepted") == 2
    rows = ui.page.locator("#trace-out tbody tr")
    assert rows.count() < 600
    show_all = ui.page.get_by_role("button", name=re.compile(r"^Show all 4097 steps$"))
    assert show_all.count() == 2
    # every table keeps its structure while windowed
    for side in ("old", "new"):
        table = card(ui, side).get_by_role("table")
        assert table.locator("caption").count() == 1
        assert table.locator("th[scope='col']").count() == 3
    show_all.first.click()
    fewer = ui.page.get_by_role("button", name="Show fewer")
    fewer.wait_for()
    assert fewer.get_attribute("aria-expanded") == "true"
    assert card(ui, "old").get_by_role("table").locator("tbody tr").count() == 4097
    assert card(ui, "new").get_by_role("table").locator("tbody tr").count() < 600
    # the full strip equals the server's state sequence
    fewer.click()
    assert ui.page.get_by_role("button", name=re.compile(r"^Show all 4097 steps$")).count() == 2
    assert ui.page.locator("#trace-out tbody tr").count() < 600
    assert ui.probe.page_errors == []


def test_full_expanded_strip_equals_api_states(ui: Any, server: Any) -> None:
    text = "ab" * 300  # 601 rows, above the window cap
    open_trace(ui, "(a|b)+", "(ab)*")
    run_trace(ui, text)
    status, body = server.post("/api/trace", {"pattern": "(a|b)+", "input": text})
    assert status == 200
    expected = json.loads(body)["states"]
    ui.page.get_by_role("button", name=re.compile(r"^Show all 601 steps$")).first.click()
    assert strip_states(ui, "old") == expected


def test_non_ascii_input_is_plain_english_and_kept(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    box = trace_box(ui)
    box.fill("café")
    trace_btn(ui).click()
    ui.page.locator("#trace-input-msg").wait_for(state="visible")
    msg = ui.page.locator("#trace-input-msg").inner_text()
    assert "ASCII" in msg
    assert "position 4" in msg
    assert "HTTP" not in msg
    assert "422" not in msg
    assert box.input_value() == "café"
    assert box.get_attribute("aria-invalid") == "true"
    assert ui.page.evaluate("document.activeElement.id") == "trace-in"
    assert "Cannot compare" not in out_text(ui)
    # editing clears the message
    box.fill("caf")
    assert not ui.page.locator("#trace-input-msg").is_visible()


# ------------------------------------------------------------------ errors


def _fulfill_422(payload: str) -> Any:
    return lambda route, request: route.fulfill(
        status=422, content_type="application/json", body=payload
    )


def _good_trace_then(ui: Any, text: str) -> None:
    open_trace(ui, "a+", "a*")
    run_trace(ui, text)
    assert f"Trace result for {text}" in ui.page.locator("#trace-h").inner_text()


def test_forced_429_toast_and_retry_restores_previous_result(ui: Any) -> None:
    _good_trace_then(ui, "aa")
    ui.page.route(
        "**/api/trace",
        lambda route: route.fulfill(
            status=429,
            headers={"Retry-After": "1", "Content-Type": "application/json"},
            body='{"status":"ERROR","message":"busy"}',
        ),
    )
    trace_box(ui).fill("b")
    trace_btn(ui).click()
    toast = ui.page.locator("#toasts")
    toast.get_by_text(BUSY).wait_for()
    assert "429" not in toast.inner_text()
    assert "HTTP" not in toast.inner_text()
    retry = toast.get_by_role("button", name="Retry")
    assert retry.is_visible()
    # the earlier trace result is still on screen
    assert "Trace result for aa" in ui.page.locator("#trace-h").inner_text()
    assert "Both accept" in out_text(ui)
    ui.page.unroute("**/api/trace")
    retry.click()
    ui.wait_js("() => document.getElementById('trace-h')?.innerText.includes('b')")
    wait_result(ui)
    assert strip_states(ui, "old") == cli_trace("a+", "b")["states"]


def test_forced_500_and_network_failure_are_friendly_with_try_again(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    cases = [
        (
            lambda r: r.fulfill(
                status=500,
                content_type="application/json",
                body='{"status":"ERROR","message":"internal error"}',
            ),
            "unexpectedly",
        ),
        (lambda r: r.abort(), "Could not reach the local server"),
        (lambda r: r.fulfill(status=200, content_type="application/json", body="{nope"), ""),
    ]
    trace_box(ui).fill("aa")
    for handler, phrase in cases:
        ui.page.route("**/api/trace", handler)
        trace_btn(ui).click()
        ui.page.locator("#trace-out .tmsgbox").wait_for()
        box = ui.page.locator("#trace-out .tmsgbox").inner_text()
        assert phrase in box
        assert box.strip("! \n")
        for jargon in ("HTTP", "Traceback", "500", "undefined", "[object"):
            assert jargon not in box
        retry = ui.page.locator("#trace-out").get_by_role("button", name="Try again")
        assert retry.is_visible()
        ui.page.unroute("**/api/trace")
        retry.click()
        wait_result(ui)
        ui.page.locator("#trace-h").wait_for()
        assert "Both accept" in out_text(ui)
        trace_box(ui).fill("aa")
    assert ui.probe.page_errors == []


def test_422_with_pattern_side_diagnostic_never_shows_an_empty_error(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    for side in ("old", "new"):
        body = {
            "schema_version": "1.0",
            "dialect": "ascii-fullmatch-v1",
            "status": "INVALID",
            "diagnostics": [
                {
                    "code": "unsupported_syntax",
                    "message": "made up",
                    "side": side,
                    "start": 0,
                    "end": 1,
                }
            ],
        }
        ui.page.route(
            "**/api/trace",
            _fulfill_422(json.dumps(body)),
        )
        trace_box(ui).fill("aa")
        trace_btn(ui).click()
        ui.page.wait_for_timeout(700)
        boxes = [
            ui.page.locator("#trace-out .tmsgbox"),
            ui.page.locator("#trace-input-msg"),
            ui.page.locator("#toasts .toast"),
        ]
        texts = [
            b.nth(i).inner_text().strip("! \n")
            for b in boxes
            for i in range(b.count())
            if b.nth(i).is_visible()
        ]
        assert texts, f"no visible message at all for a 422 with side {side}"
        assert all(texts), f"an EMPTY error box was shown: {texts}"
        ui.page.unroute("**/api/trace")


def test_busy_trace_while_running_gives_feedback(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    held: list[Any] = []
    state = {"go": False}

    def hold(route: Any) -> None:
        if state["go"]:
            route.fallback()
        else:
            held.append(route)

    ui.page.route("**/api/trace", hold)
    trace_box(ui).fill("aa")
    trace_btn(ui).click()
    ui.page.wait_for_timeout(300)
    assert "Tracing" in out_text(ui)
    assert trace_btn(ui).get_attribute("aria-disabled") == "true"
    trace_box(ui).press("Control+Enter")
    ui.page.get_by_text("already running").first.wait_for()
    assert len(held) == 1
    state["go"] = True
    held[0].continue_()
    wait_result(ui)
    assert "Both accept" in out_text(ui)


# ------------------------------------------------------------------ stale


def test_stale_lede_and_traces_use_the_snapshot(ui: Any) -> None:
    reqs = record_traces(ui)
    open_trace(ui, "a+", "a*")
    lede = ui.page.locator("#trace-target")
    assert lede.inner_text().startswith("Tracing the compared patterns:")
    run_trace(ui, "aa")
    ui.old.click()
    ui.page.keyboard.press("End")
    ui.page.keyboard.type("x")
    text = lede.inner_text()
    assert text.startswith("Tracing the previously compared patterns:")
    assert "a+" in text
    assert "a*" in text
    assert "a+x" not in text
    reqs.clear()
    run_trace(ui, "a")
    assert [r["json"]["pattern"] for r in reqs] == ["a+", "a*"]
    assert "Both accept" in out_text(ui)


def test_trace_result_cleared_by_a_new_comparison(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    run_trace(ui, "aa")
    ui.compare("a|b", "b|c")
    ui.tab("Trace")
    assert ui.page.locator("#trace-h").count() == 0
    assert "Tracing the compared patterns:" in ui.page.locator("#trace-target").inner_text()
    assert "b|c" in ui.page.locator("#trace-target").inner_text()


def test_trace_disabled_before_any_result(ui: Any) -> None:
    tab = ui.page.get_by_role("tab", name="Trace")
    assert tab.get_attribute("aria-disabled") == "true"
    tab.click(force=True)
    ui.page.get_by_text("Run a comparison first, then trace").first.wait_for()
    assert tab.get_attribute("aria-selected") == "false"
    # failed compare (invalid) also disables it again after a good one
    ui.compare("a|b", "[ab]")
    assert tab.get_attribute("aria-disabled") in (None, "false")
    ui.fill("(?=a)", "a")
    ui.compare_btn.click()
    ui.wait_js("() => document.getElementById('band').classList.contains('invalid')")
    assert tab.get_attribute("aria-disabled") == "true"


# ------------------------------------------------------------------ storage, names


def test_trace_input_is_never_persisted(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    run_trace(ui, "zzTRACEzz")
    data = ui.page.evaluate(
        """async () => ({local: Object.entries(localStorage),
          session: Object.entries(sessionStorage), cookie: document.cookie,
          caches: await caches.keys(),
          dbs: indexedDB.databases ? (await indexedDB.databases()).map(d => d.name) : []})"""
    )
    assert "zzTRACEzz" not in json.dumps(data)
    assert [k for k, _ in data["local"]] in ([], ["regex-change-theme"])
    assert data["session"] == []
    assert data["cookie"] == ""
    assert data["dbs"] == []
    assert ui.page.context.cookies() == []


def test_accessible_names_do_not_collide(ui: Any) -> None:
    open_trace(ui, "a|b", "b|c")
    run_trace(ui, "a")
    for label in ("Old pattern", "New pattern", "Input string to trace"):
        assert ui.page.get_by_label(label).count() == 1, label
    assert ui.compare_btn.count() == 1
    assert trace_btn(ui).count() == 1
    assert ui.page.get_by_role("tab", name="Trace", exact=True).count() == 1
    assert ui.page.get_by_role("button", name="Swap").count() == 1
    ui.tab("Differences")
    assert ui.page.get_by_role("button", name="Trace this").count() == 2
    assert ui.page.get_by_label("Old pattern").count() == 1


# ------------------------------------------------------------------ keyboard, responsive


def test_keyboard_only_trace_journey(ui: Any) -> None:
    ui.old.click()
    ui.page.keyboard.type("a+")
    ui.page.keyboard.press("Tab")
    ui.page.keyboard.type("a*")
    ui.page.keyboard.press("Control+Enter")
    ui.settle()
    ui.page.get_by_role("tab", name="Differences").focus()
    ui.page.keyboard.press("ArrowRight")
    assert focused(ui)["id"] == "tab-trace"
    ui.page.keyboard.press("Tab")  # the tab panel
    ui.page.keyboard.press("Tab")
    f = focused(ui)
    while f["id"] != "trace-in":
        ui.page.keyboard.press("Tab")
        f = focused(ui)
        assert f["tag"] != "BODY"
    assert f["outlineWidth"] >= 2
    ui.page.keyboard.type("aa")
    ui.page.keyboard.press("Tab")
    f = focused(ui)
    while f["id"] != "btn-trace":
        ui.page.keyboard.press("Tab")
        f = focused(ui)
        assert f["tag"] != "BODY"
    assert f["outlineWidth"] >= 2
    assert f["outlineStyle"] != "none"
    ui.page.keyboard.press("Enter")
    wait_result(ui)
    assert focused(ui)["id"] == "trace-h"
    assert "Both accept" in out_text(ui)


@pytest.mark.parametrize("width", [320, 768, 1280])
def test_trace_responsive(make_page: Any, width: int) -> None:
    u = make_page(viewport={"width": width, "height": 900})
    u.open()
    open_trace(u, "a+", "a*")
    run_trace(u, "a" * 250)

    def overflow() -> int:
        return int(
            u.page.evaluate(
                "document.documentElement.scrollWidth - document.documentElement.clientWidth"
            )
        )

    assert overflow() <= 0
    targets = {
        "trace tab": u.page.get_by_role("tab", name="Trace", exact=True),
        "trace box": trace_box(u),
        "trace button": trace_btn(u),
        "show all": u.page.get_by_role("button", name=re.compile("^Show all")).first,
    }
    chips = u.page.locator("#trace-chips button")
    for i in range(chips.count()):
        targets[f"chip{i}"] = chips.nth(i)
    small = {}
    for name, loc in targets.items():
        box = loc.bounding_box()
        assert box is not None, name
        if box["height"] < 43.5 or box["width"] < 43.5:
            small[name] = (box["width"], box["height"])
    assert small == {}, small
    u.page.get_by_role("button", name=re.compile("^Show all")).first.click()
    assert overflow() <= 0
    u.tab("Differences")
    assert overflow() <= 0
    assert u.page.get_by_role("button", name="Trace this").first.bounding_box()["height"] >= 43.5  # type: ignore[index]
    assert u.probe.page_errors == []


# ------------------------------------------------------------------ contrast, console


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_wcag_contrast_in_trace_states(make_page: Any, theme: str) -> None:
    u = make_page(reduced_motion="reduce")
    u.open()
    _set_theme(u, theme)
    offenders: dict[str, Any] = {}

    def sweep(state: str) -> None:
        u.page.wait_for_timeout(350)
        found = u.page.evaluate(CONTRAST_JS)
        if found:
            offenders[state] = found

    open_trace(u, "a+", "a*")
    sweep("trace-empty-form")
    run_trace(u, "")
    sweep("trace-old-rejects-new-accepts")
    run_trace(u, "aa")
    sweep("trace-both-accept")
    open_trace(u, "a+", "b")
    run_trace(u, "b")
    sweep("trace-dead-state")
    run_trace(u, "a")
    sweep("trace-old-accepts-new-rejects")
    run_trace(u, "a" * 400)
    sweep("trace-windowed-strip")
    u.page.get_by_role("button", name=re.compile("^Show all")).first.click()
    sweep("trace-expanded-strip")
    run_trace(u, "café")
    sweep("trace-non-ascii-message")
    trace_box(u).fill("a")
    u.old.click()
    u.page.keyboard.type("x")
    sweep("trace-stale-lede")
    open_trace(u, *INCONC)
    run_trace(u, "ab")
    sweep("trace-could-not-trace")
    u.tab("Differences")
    sweep("differences-with-trace-this-buttons")
    assert offenders == {}, offenders


def test_trace_journey_has_no_console_or_page_errors(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    run_trace(ui, "aab")
    ui.tab("Differences")
    ui.page.get_by_role("button", name="Trace this").first.click()
    wait_result(ui)
    ui.tab("Metrics")
    ui.page.wait_for_timeout(300)
    noisy = [c for c in ui.probe.console if c[0] in ("error", "warning")]
    assert noisy == [], noisy
    assert ui.probe.page_errors == []
    assert ui.probe.failed == []
    assert ui.probe.bad_responses == []
    assert ui.probe.dialogs == []
