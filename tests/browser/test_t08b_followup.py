"""T08b QA follow-up: accessible names, busy/in-flight toasts, over-limit witnesses, focus and
malformed trace responses. Helpers are shared with test_t08b_trace.py."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest
from test_t08a_a11y import focused
from test_t08b_trace import (
    BUSY,
    _good_trace_then,
    open_trace,
    out_text,
    record_traces,
    trace_box,
    trace_btn,
    wait_result,
)

COMPARE_RUNNING = "A comparison is running — wait for it to finish."


def toast_texts(ui: Any) -> list[str]:
    toasts = ui.page.locator("#toasts .toast")
    return [str(toasts.nth(i).inner_text()) for i in range(toasts.count())]


def hold(ui: Any, pattern: str, held: list[Any], state: dict[str, bool]) -> None:
    def handler(route: Any) -> None:
        if state["go"]:
            route.fallback()
        else:
            held.append(route)

    ui.page.route(pattern, handler)


def fulfill(status: int, body: str, headers: dict[str, str] | None = None) -> Any:
    return lambda route, request: route.fulfill(
        status=status,
        content_type="application/json",
        headers=headers or {},
        body=body,
    )


# ------------------------------------------------------------------ accessible names


def test_trace_this_buttons_have_distinct_accessible_names(ui: Any) -> None:
    ui.compare("a|b", "b|c")
    added = ui.page.get_by_role("button", name="Trace this added example: c")
    removed = ui.page.get_by_role("button", name="Trace this removed example: a")
    assert added.count() == 1
    assert removed.count() == 1
    assert added.inner_text().strip() == "Trace this"  # visible text unchanged
    assert removed.inner_text().strip() == "Trace this"
    assert ui.page.get_by_role("button", name="Trace this").count() == 2  # substring match
    ui.compare("\\d+", "\\d*")
    empty = ui.page.get_by_role("button", name="Trace this added example: empty string")
    assert empty.count() == 1
    ui.compare("a", "a|\\n")
    label = ui.page.get_by_role("button", name="Trace this added example:").get_attribute(
        "aria-label"
    )
    assert label == "Trace this added example: \\x0a"  # escaped, never a raw newline
    ui.compare("b", "b|a{60}")
    label = ui.page.get_by_role("button", name="Trace this added example:").get_attribute(
        "aria-label"
    )
    prefix = "Trace this added example: "
    assert label.startswith(prefix)
    assert "a" * 60 not in label
    assert "a" * 41 not in label  # capped at 40 characters (then a truncation marker)


# ------------------------------------------------------------------ busy and in-flight


def test_trace_and_chip_while_compare_loading_toast(ui: Any) -> None:
    reqs = record_traces(ui)
    open_trace(ui, "a+", "a*")
    held: list[Any] = []
    state = {"go": False}
    hold(ui, "**/api/compare", held, state)
    ui.compare_btn.click()
    ui.page.wait_for_timeout(300)
    assert len(held) == 1
    if trace_box(ui).is_visible():
        trace_box(ui).fill("aa")
        trace_box(ui).press("Control+Enter")
        ui.page.get_by_text(COMPARE_RUNNING).first.wait_for()
        chip = ui.page.locator("#trace-chips button").first
        # let the first toast expire on its own (identical toasts are de-duplicated)
        ui.page.locator("#toasts .toast").first.wait_for(state="hidden", timeout=10000)
        if chip.is_visible():
            chip.click()
            ui.page.get_by_text(COMPARE_RUNNING).first.wait_for()
    else:
        trace_btn(ui).click(force=True)
        ui.page.get_by_text(COMPARE_RUNNING).first.wait_for()
    assert reqs == []  # nothing was traced
    state["go"] = True
    held[0].continue_()
    ui.settle()


def test_trace_in_flight_toast_and_held_ctrl_enter_does_not_spam(ui: Any) -> None:
    reqs = record_traces(ui)
    open_trace(ui, "a+", "a*")
    held: list[Any] = []
    state = {"go": False}
    hold(ui, "**/api/trace", held, state)
    trace_box(ui).fill("aa")
    trace_box(ui).press("Control+Enter")
    ui.page.wait_for_timeout(300)
    assert len(held) == 1
    ui.page.keyboard.down("Control")
    for _ in range(12):
        ui.page.keyboard.press("Enter")  # stands in for the auto-repeat of a held Ctrl+Enter
    ui.page.keyboard.up("Control")
    ui.page.wait_for_timeout(200)
    texts = toast_texts(ui)
    assert any("Another request is already running." in t for t in texts), texts
    assert texts == ["Another request is already running."], texts  # exactly one toast
    assert len(held) == 1
    state["go"] = True
    held[0].continue_()
    wait_result(ui)
    assert len(reqs) == 2


# ------------------------------------------------------------------ over-limit witness


def test_witness_over_the_limit_is_not_placed(ui: Any, server: Any) -> None:
    limit = server.get_json("/api/dialect")["limits"]["trace_length"]
    status, body = server.post("/api/compare", {"old": "a", "new": "a|b"})
    assert status == 200
    report = json.loads(body)
    report["added"]["witness"] = "a" * 5000  # valid shape, longer than the trace limit
    crafted = json.dumps(report, separators=(",", ":"))
    reqs = record_traces(ui)
    ui.page.route("**/api/compare", fulfill(200, crafted))
    ui.compare("a", "a|b")
    message = (
        f"This example is longer than the limit of {limit} characters, "
        "so it was not placed in the box."
    )
    ui.page.get_by_role("button", name=re.compile(r"^Trace this added example")).click()
    ui.page.get_by_text(message).first.wait_for()
    assert reqs == []
    assert trace_box(ui).input_value() == ""
    # the example chip behaves the same
    ui.tab("Trace")
    chips = ui.page.locator("#trace-chips button")
    added = [chips.nth(i) for i in range(chips.count()) if "Added" in chips.nth(i).inner_text()]
    assert added
    ui.page.locator("#toasts").evaluate("e => e.replaceChildren()")
    ui.page.evaluate(
        "() => { const m = document.getElementById('trace-input-msg');"
        " m.hidden = true; m.replaceChildren(); }"
    )
    added[0].click()
    ui.page.get_by_text(message).first.wait_for()
    assert reqs == []
    assert trace_box(ui).input_value() == ""
    assert ui.probe.page_errors == []


# ------------------------------------------------------------------ focus


def test_focus_never_falls_to_body_after_try_again(ui: Any) -> None:
    open_trace(ui, "a+", "a*")
    trace_box(ui).fill("aa")
    ui.page.route("**/api/trace", fulfill(500, '{"status":"ERROR","message":"internal error"}'))
    trace_btn(ui).click()
    ui.page.locator("#trace-out .tmsgbox").wait_for()
    ui.page.locator("#trace-out").get_by_role("button", name="Try again").click()  # fails again
    ui.page.locator("#trace-out .tmsgbox").wait_for()
    ui.page.wait_for_timeout(300)
    assert focused(ui)["tag"] != "BODY"
    ui.page.unroute("**/api/trace")
    ui.page.locator("#trace-out").get_by_role("button", name="Try again").click()
    wait_result(ui)
    ui.page.wait_for_timeout(300)
    assert focused(ui)["id"] in ("trace-h", "btn-trace", "trace-in")
    assert "Both accept" in out_text(ui)


def test_focus_after_busy_retry_restore(ui: Any) -> None:
    _good_trace_then(ui, "aa")
    ui.page.route(
        "**/api/trace",
        fulfill(429, '{"status":"ERROR","message":"busy"}', {"Retry-After": "1"}),
    )
    trace_box(ui).fill("b")
    trace_btn(ui).click()
    ui.page.locator("#toasts").get_by_text(BUSY).wait_for()
    ui.page.wait_for_timeout(200)
    assert focused(ui)["tag"] != "BODY"
    ui.page.unroute("**/api/trace")
    ui.page.locator("#toasts").get_by_role("button", name="Retry").click()
    ui.wait_js("() => document.getElementById('trace-h')?.innerText.includes('b')")
    ui.page.wait_for_timeout(300)
    assert focused(ui)["id"] in ("trace-h", "btn-trace", "trace-in")


# ------------------------------------------------------------------ malformed responses

MALFORMED = [
    "{nope",
    "null",
    "[]",
    '{"status":"COMPLETE","accepted":true,"states":"zz"}',
    '{"status":"COMPLETE","accepted":true,"states":[0,{"a":1}]}',
    '{"status":"COMPLETE","accepted":"yes","states":[0]}',
]


@pytest.mark.parametrize("body", MALFORMED)
def test_malformed_trace_response_is_friendly_and_clears_busy(ui: Any, body: str) -> None:
    open_trace(ui, "a+", "a*")
    ui.page.route("**/api/trace", fulfill(200, body))
    trace_box(ui).fill("aa")
    trace_btn(ui).click()
    ui.page.locator("#trace-out .tmsgbox").wait_for()
    box = ui.page.locator("#trace-out .tmsgbox").inner_text()
    assert box.strip("! \n")
    for jargon in ("HTTP", "TypeError", "undefined", "[object", "NaN", "Traceback"):
        assert jargon not in box
    assert ui.page.locator("#trace-out").get_by_role("button", name="Try again").is_visible()
    # busy cleared: Compare and Trace are usable again
    assert ui.compare_btn.get_attribute("aria-disabled") in (None, "false")
    assert trace_btn(ui).get_attribute("aria-disabled") in (None, "false")
    assert ui.page.locator("#trace-out").get_attribute("aria-busy") == "false"
    ui.page.unroute("**/api/trace")
    ui.compare_btn.click()
    ui.settle()
    assert "Expanded" in ui.band_text()
    assert ui.page.get_by_text("already running").count() == 0
    assert ui.probe.page_errors == []
