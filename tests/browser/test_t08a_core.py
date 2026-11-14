"""T08a QA: page load, verdicts vs the real CLI, invalid input, downloads, hostile data.

Black box: real ``serve`` subprocess, real Chrome, roles and labels. Oracle for every verdict is
the REAL ``python -m regex_change compare --json`` output. Patterns are data only.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path
from typing import Any

import pytest
from conftest import PY, ROOT, cli_compare

EMPTY_LABEL = "⟨empty string⟩"
INCONC = ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}")
VALID_EXAMPLES = [
    ("a|b", "[ab]"),
    ("\\d+", "\\d*"),
    ("a{1,3}", "a{2,3}"),
    ("a|b", "b|c"),
    INCONC,
]
_cli_cache: dict[tuple[str, str], tuple[int, dict[str, Any], str]] = {}


def oracle(old: str, new: str) -> tuple[int, dict[str, Any], str]:
    if (old, new) not in _cli_cache:
        _cli_cache[(old, new)] = cli_compare(old, new)
    return _cli_cache[(old, new)]


def shown(text: str) -> str:
    """Expected on-screen form of a witness: spaces, backslashes and controls made visible."""
    out = []
    for ch in text:
        code = ord(ch)
        if ch == " ":
            out.append("␣")
        elif ch == "\\":
            out.append("\\\\")
        elif code < 32 or code == 127:
            out.append(f"\\x{code:02x}")
        elif code > 126:
            out.append(f"\\u{{{code:x}}}")
        else:
            out.append(ch)
    return "".join(out)


def row_text(ui: Any, kind: str) -> str:
    """Text of the Added/Removed row in the Differences panel."""
    return str(ui.page.locator("#panel-diff div.wrow." + kind).inner_text())


# ------------------------------------------------------------------ page load


def test_page_loads_clean_under_csp(ui: Any, server: Any) -> None:
    ui.page.wait_for_load_state("networkidle")
    noisy = [c for c in ui.probe.console if c[0] in ("error", "warning")]
    assert noisy == [], noisy
    assert ui.probe.page_errors == []
    assert ui.probe.failed == []
    assert ui.probe.bad_responses == []
    assert any("favicon" in r for r in ui.probe.requests), ui.probe.requests
    # the CSP is really in force on the document
    with urllib.request.urlopen(server.base + "/", timeout=10) as resp:  # noqa: S310
        csp = resp.headers.get("Content-Security-Policy", "")
    assert "default-src 'self'" in csp
    assert "unsafe-inline" not in csp
    # only same-origin requests were made
    assert all(r.split(" ", 1)[1].startswith(server.base) for r in ui.probe.requests)


def test_dialect_badge_shows_real_dialect(ui: Any, server: Any) -> None:
    dialect = server.get_json("/api/dialect")["dialect"]
    badge = ui.page.get_by_role("button", name=re.compile("^Dialect and limits"))
    assert dialect in badge.inner_text()
    assert dialect == "ascii-fullmatch-v1"


# ------------------------------------------------------------------ verdicts vs CLI


def assert_direction(ui: Any, kind: str, direction: dict[str, Any]) -> None:
    text = row_text(ui, kind)
    w = direction["witness"]
    if w is None and direction["complete"]:
        assert "None, proved" in text, text
        assert "Unknown" not in text
        assert EMPTY_LABEL not in text
    elif w is None:
        assert "Unknown" in text, text
        assert "None, proved" not in text
        assert EMPTY_LABEL not in text
    elif w == "":
        assert EMPTY_LABEL in text, text
        assert "None" not in text
        assert "Unknown" not in text
    else:
        assert shown(w) in text, (shown(w), text)
        assert EMPTY_LABEL not in text


def assert_metrics(ui: Any, report: dict[str, Any]) -> None:
    ui.tab("Metrics")
    panel = ui.page.locator("#panel-metrics").get_by_role("table", name="States per stage")
    m = report["metrics"]

    def cells(label: str) -> list[str]:
        row = panel.get_by_role("row").filter(
            has=ui.page.get_by_role("rowheader", name=label, exact=True)
        )
        return [str(t).strip() for t in row.get_by_role("cell").all_inner_texts()]

    def fmt(v: Any) -> str:
        return "not built" if v is None else str(v)

    assert cells("NFA") == [fmt(m["old"]["nfa_states"]), fmt(m["new"]["nfa_states"])]
    assert cells("DFA") == [fmt(m["old"]["dfa_states"]), fmt(m["new"]["dfa_states"])]
    assert cells("Minimized DFA") == [
        fmt(m["old"]["minimized_states"]),
        fmt(m["new"]["minimized_states"]),
    ]
    assert cells("Product pairs visited") == [fmt(m["visited_pairs"])]
    ui.tab("Differences")


@pytest.mark.parametrize(("old", "new"), VALID_EXAMPLES)
def test_example_matches_cli(ui: Any, old: str, new: str) -> None:
    code, report, _ = oracle(old, new)
    assert code in (0, 1, 3)
    ui.page.get_by_role("button", name="Examples").click()
    ui.page.get_by_role("menuitem", name=f"{old} → {new}").click()
    ui.settle()
    band = ui.band_text()
    if report["status"] == "COMPLETE":
        assert report["relation"].capitalize() in band
        assert "Proved" in band
        for other in {"Equivalent", "Expanded", "Narrowed", "Changed"} - {
            report["relation"].capitalize()
        }:
            assert other not in band
    else:
        assert "Inconclusive" in band
        assert "Could not prove" in band
        assert "Proved" not in band
        assert report["reason"] in band
        assert report["relation"] is None
    assert_direction(ui, "added", report["added"])
    assert_direction(ui, "removed", report["removed"])
    assert_metrics(ui, report)
    assert ui.probe.page_errors == []


def test_empty_string_witness_vs_none(ui: Any) -> None:
    _, report, _ = oracle("\\d+", "\\d*")
    assert report["added"]["witness"] == ""
    ui.compare("\\d+", "\\d*")
    added, removed = row_text(ui, "added"), row_text(ui, "removed")
    assert EMPTY_LABEL in added
    assert "None" not in added
    assert "None, proved" in removed
    assert EMPTY_LABEL not in removed
    # copying the empty string puts exactly "" on the clipboard
    ui.page.evaluate("navigator.clipboard.writeText('sentinel')")
    ui.page.locator("div.wrow.added").get_by_role("button", name="Copy", exact=True).click()
    ui.wait_js("() => navigator.clipboard.readText().then(t => t === '')")


def test_inconclusive_never_shows_a_relation_and_blocks_cases(ui: Any, server: Any) -> None:
    _, report, _ = oracle(*INCONC)
    assert report["status"] == "INCONCLUSIVE"
    ui.compare(*INCONC)
    assert "Proved" not in ui.band_text()
    main_text = ui.page.locator("main").inner_text()
    for word in ("Equivalent", "Expanded", "Narrowed", "Changed"):
        assert word not in main_text
    assert row_text(ui, "added").count("Unknown") == 1
    assert row_text(ui, "removed").count("Unknown") == 1
    btn = ui.page.get_by_role("button", name="Download regression cases")
    assert btn.get_attribute("aria-disabled") == "true"
    why_id = btn.get_attribute("aria-describedby")
    why = ui.page.locator("#" + str(why_id))
    assert why.is_visible()
    assert "inconclusive" in why.inner_text().lower()
    # clicking the disabled control does nothing: no export request
    before = len([r for r in ui.probe.requests if "/api/export" in r])
    btn.click(force=True)
    ui.page.wait_for_timeout(300)
    assert len([r for r in ui.probe.requests if "/api/export" in r]) == before
    # the report download still works and equals the server's body
    with ui.page.expect_download() as d:
        ui.page.get_by_role("button", name="Download report JSON").click()
    body = Path(d.value.path()).read_text("utf-8")
    status, server_body = server.post("/api/compare", {"old": INCONC[0], "new": INCONC[1]})
    assert status == 200
    assert body == server_body


def test_proved_and_inconclusive_differ_without_colour(ui: Any) -> None:
    js = """() => { const b = document.getElementById('band'); const cs = getComputedStyle(b);
      return {style: cs.borderTopStyle, width: parseFloat(cs.borderTopWidth),
              image: cs.backgroundImage, text: b.innerText}; }"""
    ui.compare("a|b", "[ab]")
    proved = ui.page.evaluate(js)
    ui.compare(*INCONC)
    unproven = ui.page.evaluate(js)
    assert proved["style"] == "solid"
    assert unproven["style"] == "dashed"
    assert "Proved" in proved["text"]
    assert "Proved" not in unproven["text"]
    assert "Could not prove" in unproven["text"]
    assert "?" in unproven["text"]
    assert "Could not prove" not in proved["text"]
    assert proved["image"] == "none"
    assert unproven["image"] != "none"
    assert unproven["width"] >= proved["width"]


# ------------------------------------------------------------------ invalid input

INVALID = [
    ("(?=a)", "old"),
    ("\\p", "old"),
    ("\\b", "old"),
    ("\\1", "old"),
    ("café", "old"),
    ("(?=a)", "new"),
    ("café", "new"),
]


@pytest.mark.parametrize(("pattern", "side"), INVALID)
def test_invalid_syntax_plain_english(ui: Any, pattern: str, side: str) -> None:
    old, new = (pattern, "a") if side == "old" else ("a", pattern)
    args = [PY, "-m", "regex_change", "compare", "--old", old, "--new", new, "--json"]
    p = subprocess.run(args, cwd=ROOT, capture_output=True, check=False, timeout=60)
    assert p.returncode == 2
    diag = json.loads(p.stdout.decode("utf-8"))["diagnostics"][0]
    assert diag["side"] == side
    ui.fill(old, new)
    ui.compare_btn.click()
    ui.wait_js("() => document.getElementById('band').classList.contains('invalid')")
    band = ui.band_text()
    assert "Not compared" in band
    assert "HTTP" not in band
    assert "422" not in band
    field = ui.old if side == "old" else ui.new
    assert field.input_value() == pattern  # input preserved
    assert field.get_attribute("aria-invalid") == "true"
    # focus moved onto the offending field, with the offending span selected
    assert ui.page.evaluate("document.activeElement.id") == side
    sel = ui.page.evaluate(
        "(id) => [document.getElementById(id).selectionStart,"
        " document.getElementById(id).selectionEnd]",
        side,
    )
    assert sel == [diag["start"], diag["end"]]
    sheet = ui.page.locator("#sheet-" + side)
    text = sheet.inner_text()
    assert "HTTP" not in text
    if diag["message"].isascii():
        assert diag["message"] in text
    assert "Position" in text
    assert sheet.locator("mark").count() == 1
    other_field = ui.new if side == "old" else ui.old
    assert other_field.get_attribute("aria-invalid") is None
    assert ui.probe.page_errors == []


# ------------------------------------------------------------------ limits


def test_length_limit_prevented_in_ui(ui: Any, server: Any) -> None:
    limit = server.get_json("/api/dialect")["limits"]["pattern_length"]
    ui.old.click()
    ui.page.keyboard.insert_text("a" * (limit + 50))
    assert len(ui.old.input_value()) == limit
    assert ui.page.locator("#count-old").inner_text() == f"{limit}/{limit}"
    ui.new.click()
    ui.page.keyboard.insert_text("a" * (limit - 1))
    ui.compare_btn.click()
    ui.settle()
    assert all(s != 413 for s, _ in ui.probe.bad_responses)
    assert "Could not compare" not in ui.band_text()
    assert "HTTP" not in ui.band_text()


def test_32kib_body_not_reachable_from_ui(ui: Any, server: Any) -> None:
    limits = server.get_json("/api/dialect")["limits"]
    limit, body_cap = limits["pattern_length"], limits["http_body_bytes"]
    # worst case the UI can send: two full fields of characters that JSON-escape to 2+ bytes
    assert 2 * limit * 6 + 40 < body_cap
    ui.old.click()
    ui.page.keyboard.insert_text("\\" * (limit * 3))
    assert len(ui.old.input_value()) == limit
    status, _ = server.post("/api/compare", {"old": "a" * (body_cap + 1), "new": "a"})
    assert status == 413


# ------------------------------------------------------------------ downloads


def test_report_download_equals_server_and_cli(ui: Any, server: Any) -> None:
    _, _, cli_raw = oracle("a|b", "b|c")
    ui.compare("a|b", "b|c")
    with ui.page.expect_download() as d:
        ui.page.get_by_role("button", name="Download report JSON").click()
    assert d.value.suggested_filename.endswith(".json")
    body = Path(d.value.path()).read_text("utf-8")
    status, server_body = server.post("/api/compare", {"old": "a|b", "new": "b|c"})
    assert status == 200
    assert body == server_body
    assert body == cli_raw.rstrip("\r\n")


def test_cases_download_accepted_by_check_cases(ui: Any, tmp_path: Path) -> None:
    ui.compare("a{1,3}", "a{2,3}")
    btn = ui.page.get_by_role("button", name="Download regression cases")
    assert btn.get_attribute("aria-disabled") in (None, "false")
    with ui.page.expect_download() as d:
        btn.click()
    target = tmp_path / "cases.json"
    d.value.save_as(str(target))
    bundle = json.loads(target.read_text("utf-8"))
    assert bundle["old"] == "a{1,3}"
    assert bundle["new"] == "a{2,3}"
    assert bundle["cases"]
    p = subprocess.run(
        [sys.executable, "-m", "regex_change", "check-cases", str(target)],
        cwd=ROOT,
        capture_output=True,
        check=False,
        timeout=60,
    )
    assert p.returncode == 0, p.stdout + p.stderr


# ------------------------------------------------------------------ control characters


def test_control_character_witness_escaped_with_two_copy_modes(ui: Any) -> None:
    _, report, _ = oracle("a", "a|\\n")
    assert report["added"]["witness"] == "\n"
    ui.compare("a", "a|\\n")
    row = ui.page.locator("div.wrow.added")
    text = row.inner_text()
    assert row.locator(".chip .val").inner_text() == "\\x0a"
    copy = row.get_by_role("button", name="Copy", exact=True)
    raw = row.get_by_role("button", name="Copy raw", exact=True)
    assert copy.is_visible()
    assert raw.is_visible()
    assert re.search(r"control|non-printable", text, re.I), text  # visible warning
    ui.page.evaluate("navigator.clipboard.writeText('sentinel')")
    copy.click()
    ui.wait_js("() => navigator.clipboard.readText().then(t => t !== 'sentinel')")
    escaped = ui.page.evaluate("navigator.clipboard.readText()")
    assert escaped == "\\x0a"
    assert not re.search(r"[\x00-\x1f\x7f]", escaped)
    raw.click()
    # Chrome on Windows returns the OS clipboard form (CRLF) from readText: normalise only that.
    ui.wait_js(
        "() => navigator.clipboard.readText().then(t => t.replace('\\r\\n', '\\n') === '\\n')"
    )


def test_printable_witness_has_plain_copy_only(ui: Any) -> None:
    ui.compare("a|b", "b|c")
    row = ui.page.locator("div.wrow.added")
    assert row.get_by_role("button", name="Copy raw").count() == 0
    row.get_by_role("button", name="Copy", exact=True).click()
    ui.wait_js("() => navigator.clipboard.readText().then(t => t === 'c')")


# ------------------------------------------------------------------ hostile data


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<img src=x onerror=alert(1)>", "</script>"),
        ("</script>", "<img src=x onerror=alert(1)>"),
        ("<img src=x onerror=alert(1)>(?=a)", "a"),  # invalid: echoed back
    ],
)
def test_markup_in_patterns_is_text_only(ui: Any, old: str, new: str) -> None:
    scripts_before = ui.page.locator("script").count()
    ui.fill(old, new)
    ui.compare_btn.click()
    ui.wait_js(
        "() => { const b = document.getElementById('band');"
        " return b.getAttribute('aria-busy') === 'false' && !b.classList.contains('idle'); }"
    )
    ui.page.wait_for_timeout(400)
    assert ui.probe.dialogs == []
    assert ui.probe.page_errors == []
    assert ui.page.locator("main img").count() == 0
    assert ui.page.locator("script").count() == scripts_before
    assert ui.page.evaluate("document.querySelectorAll('[onerror]').length") == 0
    text = ui.page.locator("main").inner_text()
    assert "<img" in text or "</script>" in text
    assert ui.old.input_value() == old


@pytest.mark.parametrize(
    "path",
    [
        "/static/..%2fweb.py",
        "/static/..%5cweb.py",
        "/static/%252e%252e/web.py",
        "/static/js/..%2f..%2f..%2fweb.py",
        "/static/js/",
        "/static//js/app.js",
        "/static/js/app.js%00.png",
        "/%2e%2e/pyproject.toml",
        "/pyproject.toml",
        "/static/../../pyproject.toml",
        "/src/regex_change/web.py",
        "/static/js/nope.js",
    ],
)
def test_hostile_static_urls_return_404_json(ui: Any, path: str) -> None:
    res = ui.page.evaluate(
        "async (p) => { const r = await fetch(p); return [r.status, r.headers.get('content-type'),"
        " await r.text()]; }",
        path,
    )
    status, ctype, body = res
    assert status == 404, res
    assert "json" in (ctype or "")
    assert json.loads(body)["status"] == "ERROR"
    assert "import " not in body
    assert "def " not in body
    assert "[project]" not in body


def test_static_assets_served_with_correct_types(ui: Any) -> None:
    res = ui.page.evaluate(
        "async () => { const out = {}; for (const p of ['/static/js/app.js',"
        " '/static/css/app.css', '/static/img/favicon.svg']) { const r = await fetch(p);"
        " out[p] = [r.status, r.headers.get('content-type')]; } return out; }"
    )
    assert res["/static/js/app.js"][0] == 200
    assert "javascript" in res["/static/js/app.js"][1]
    assert res["/static/css/app.css"][0] == 200
    assert "css" in res["/static/css/app.css"][1]
    assert res["/static/img/favicon.svg"][0] == 200
    assert "svg" in res["/static/img/favicon.svg"][1]
