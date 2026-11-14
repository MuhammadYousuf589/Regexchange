"""T08a QA: stale results, live-region stability, busy/error paths, swap and shortcuts."""

from __future__ import annotations

import json
import threading
import urllib.request
from typing import Any

from conftest import Server

INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")


def visible_text(ui: Any, selector: str) -> str:
    return str(ui.page.locator(selector).inner_text())


# ------------------------------------------------------------------ stale behaviour


def test_editing_a_field_marks_result_as_previous(ui: Any) -> None:
    ui.compare("a|b", "[ab]")
    assert "Proved" in ui.band_text()
    ui.new.click()
    ui.page.keyboard.press("End")
    ui.page.keyboard.type("x")
    band = ui.band_text()
    assert "Previous result" in band
    assert "Proved" not in band
    # the claim itself is worded as history
    assert "Previously" in band
    diff = visible_text(ui, "#panel-diff")
    assert "Previously" in diff
    assert "None, proved" not in diff
    why = visible_text(ui, "#export-why")
    assert "previously compared" in why.lower()
    assert "a|b" in why
    assert "[ab]" in why
    assert ui.page.locator("#stale").is_visible()
    # putting the text back makes the result current again
    ui.page.keyboard.press("Backspace")
    assert "Proved" in ui.band_text()
    assert "Previous result" not in ui.band_text()
    assert not ui.page.locator("#stale").is_visible()


def test_stale_inconclusive_keeps_no_proof_wording(ui: Any) -> None:
    ui.compare(*INCONC)
    ui.old.click()
    ui.page.keyboard.type("z")
    band = ui.band_text()
    assert "Previous result" in band
    assert "Proved" not in band


def _typed_mutations(ui: Any) -> list[str]:
    """Mutation records on the verdict live region while typing (after the first stale flip)."""
    ui.compare("a|b", "[ab]")
    ui.page.evaluate(
        """() => { window.__m = []; const b = document.getElementById('band');
        new MutationObserver(r => { for (const x of r) window.__m.push(x.type + ':' +
          (x.attributeName || '') + ':' + x.target.nodeName); })
          .observe(b, {subtree: true, childList: true, characterData: true, attributes: true}); }"""
    )
    ui.new.click()
    ui.page.keyboard.press("End")
    ui.page.keyboard.type("x")  # first edit: flips to "previous result" once
    ui.page.wait_for_timeout(200)
    ui.page.evaluate("() => { window.__m = []; }")
    ui.page.keyboard.type("abcdefghijklmnopqrstuvwxyz", delay=10)
    ui.page.wait_for_timeout(300)
    return list(ui.page.evaluate("window.__m"))


def test_typing_does_not_change_live_region_content(ui: Any) -> None:
    records = _typed_mutations(ui)
    content = [r for r in records if r.startswith(("childList", "characterData"))]
    assert content == []


def test_typing_causes_no_live_region_mutation_records_at_all(ui: Any) -> None:
    assert _typed_mutations(ui) == []


def test_stale_pill_wording_after_swap(ui: Any) -> None:
    ui.compare("a|b", "b|c")
    ui.page.get_by_role("button", name="Swap").click()
    assert "Previous result" in ui.band_text()
    assert ui.old.input_value() == "b|c"
    assert ui.new.input_value() == "a|b"


# ------------------------------------------------------------------ busy and errors


def test_compare_while_busy_gives_feedback(make_page: Any) -> None:
    u = make_page()
    u.open()
    held: list[Any] = []
    gate = threading.Event()

    def hold(route: Any) -> None:
        if gate.is_set():
            route.fallback()
        else:
            held.append(route)

    u.page.route("**/api/compare", hold)
    u.fill("a|b", "[ab]")
    u.compare_btn.click()
    u.page.wait_for_timeout(200)
    assert "Comparing" in u.band_text()
    assert u.compare_btn.get_attribute("aria-disabled") == "true"
    u.page.keyboard.press("Control+Enter")
    u.page.wait_for_timeout(200)
    toast = u.page.locator("#toasts").inner_text()
    assert "already running" in toast
    assert len(held) == 1  # no second request was started
    gate.set()
    held[0].continue_()
    u.settle()
    assert "Equivalent" in u.band_text()


def test_forced_429_shows_friendly_busy_toast_and_restores_previous_result(
    make_page: Any,
) -> None:
    u = make_page()
    u.open()
    u.compare("a|b", "[ab]")
    u.page.route(
        "**/api/compare",
        lambda route: route.fulfill(
            status=429,
            headers={"Retry-After": "1", "Content-Type": "application/json"},
            body='{"status":"ERROR","message":"busy"}',
        ),
    )
    u.fill("a|b", "b|c")
    u.compare_btn.click()
    toast = u.page.locator("#toasts")
    toast.get_by_text("Another comparison is running").wait_for()
    text = toast.inner_text()
    assert "429" not in text
    assert "HTTP" not in text
    retry = toast.get_by_role("button", name="Retry")
    assert retry.is_visible()
    # the earlier result is back on screen, honestly marked as previous
    u.page.wait_for_timeout(100)
    band = u.band_text()
    assert "Equivalent" in band
    assert "Previous result" in band
    assert "Proved" not in band
    # Retry works once the server is free
    u.page.unroute("**/api/compare")
    retry.click()
    u.settle()
    u.wait_js("() => document.getElementById('band').innerText.includes('Changed')")
    assert "Proved" in u.band_text()


def test_forced_500_503_and_network_failure_are_friendly_with_retry(make_page: Any) -> None:
    u = make_page()
    u.open()
    cases = [
        (
            lambda r: r.fulfill(
                status=500,
                content_type="application/json",
                body='{"status":"ERROR","message":"internal error"}',
            ),
            "unexpectedly",
        ),
        (
            lambda r: r.fulfill(status=503, content_type="text/plain", body="Service Unavailable"),
            "too many open connections",
        ),
        (lambda r: r.abort(), "Could not reach the local server"),
        (
            lambda r: r.fulfill(status=200, content_type="application/json", body="{not json"),
            "does not understand",
        ),
    ]
    u.fill("a|b", "[ab]")
    for handler, phrase in cases:
        u.page.route("**/api/compare", handler)
        u.compare_btn.click()
        u.wait_js("() => document.getElementById('band').classList.contains('failed')")
        band = u.band_text()
        assert phrase in band, band
        title_and_line = band.split("Technical detail")[0]
        assert "HTTP" not in title_and_line
        assert "Traceback" not in band
        retry = u.band.get_by_role("button", name="Try again")
        assert retry.is_visible()
        u.page.unroute("**/api/compare")
        retry.click()
        u.settle()
        assert "Equivalent" in u.band_text()
        assert u.page.evaluate("document.activeElement !== null")
    assert u.probe.page_errors == []


def test_real_concurrent_burst_never_breaks_the_ui(make_page: Any, server: Server) -> None:
    u = make_page()
    u.open()
    results: list[int] = []

    def hammer() -> None:
        body = json.dumps({"old": INCONC[0], "new": INCONC[1]}).encode()
        req = urllib.request.Request(  # noqa: S310
            server.base + "/api/compare",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310
                results.append(r.status)
        except urllib.error.HTTPError as exc:
            results.append(exc.code)

    threads = [threading.Thread(target=hammer) for _ in range(6)]
    for t in threads:
        t.start()
    u.fill(*INCONC)
    u.compare_btn.click()
    u.wait_js(
        "() => { const b = document.getElementById('band');"
        " return b.getAttribute('aria-busy') === 'false' && (!b.classList.contains('idle')"
        " || document.getElementById('toasts').innerText.length > 0); }"
    )
    for t in threads:
        t.join(timeout=40)
    band = u.band_text()
    toast = u.page.locator("#toasts").inner_text()
    # either a real result, or a friendly busy toast; never a raw error or jargon
    assert "HTTP" not in band + toast
    assert "Traceback" not in band + toast
    assert ("Inconclusive" in band) or ("Another comparison is running" in toast), (band, toast)
    assert set(results) <= {200, 429}
    assert u.probe.page_errors == []


# ------------------------------------------------------------------ swap and shortcuts


def test_swap_button_and_alt_s(ui: Any) -> None:
    ui.fill("one", "two")
    ui.page.get_by_role("button", name="Swap").click()
    assert (ui.old.input_value(), ui.new.input_value()) == ("two", "one")
    ui.old.click()
    ui.page.keyboard.press("Alt+s")
    assert (ui.old.input_value(), ui.new.input_value()) == ("one", "two")
    assert ui.page.locator("#count-old").inner_text().startswith("3/")


def test_ctrl_enter_compares_from_field(ui: Any) -> None:
    ui.fill("a|b", "[ab]")
    ui.old.click()
    ui.page.keyboard.press("Control+Enter")
    ui.settle()
    assert "Equivalent" in ui.band_text()


def test_alt_s_and_ctrl_enter_ignored_while_dialog_open(ui: Any) -> None:
    ui.fill("one", "two")
    ui.page.get_by_role("button", name="Dialect and limits", exact=False).click()
    dlg = ui.page.get_by_role("dialog", name="Dialect and limits")
    assert dlg.is_visible()
    before = len([r for r in ui.probe.requests if "/api/compare" in r])
    ui.page.keyboard.press("Alt+s")
    ui.page.keyboard.press("Control+Enter")
    ui.page.wait_for_timeout(300)
    assert (ui.old.input_value(), ui.new.input_value()) == ("one", "two")
    assert len([r for r in ui.probe.requests if "/api/compare" in r]) == before
    ui.page.keyboard.press("Escape")
    assert not dlg.is_visible()


def test_no_state_persisted_outside_theme_key(ui: Any) -> None:
    ui.compare("a|b", "b|c")
    ui.page.get_by_role("button", name="Examples").click()
    ui.page.get_by_role("menuitem", name="a{1,3}").click()
    ui.settle()
    ui.page.get_by_role("button", name="Theme", exact=False).click()
    data = ui.page.evaluate(
        """async () => {
          const dbs = indexedDB.databases ? await indexedDB.databases() : [];
          return {local: Object.entries(localStorage), session: Object.entries(sessionStorage),
                  cookie: document.cookie, dbs: dbs.map(d => d.name),
                  caches: await caches.keys()}; }"""
    )
    assert [k for k, _ in data["local"]] == ["regex-change-theme"]
    assert data["session"] == []
    assert data["cookie"] == ""
    assert data["dbs"] == []
    assert data["caches"] == []
    blob = json.dumps(data)
    assert "a|b" not in blob
    assert "b|c" not in blob
    assert "a{1,3}" not in blob
    cookies = ui.page.context.cookies()
    assert cookies == []
