"""Runs the front-end logic tests (tests/ui/*.test.mjs) with ``node --test``.

The reports fed to ``validateReport`` come from the real engine (``compare_patterns`` and the
worker's timeout payload), so the UI's invariant check is tested against every shape the
server can produce. The trace payloads fed to ``validateTrace`` come from the real worker job
(``execute_job("trace", ...)``), including an INCONCLUSIVE one and the worker timeout.
Skipped with a reason when node is not installed.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from regex_change.analysis.compare import compare_patterns
from regex_change.worker import execute_job, timeout_payload

ROOT = Path(__file__).resolve().parents[2]
UI_TESTS = ROOT / "tests" / "ui"
NODE = shutil.which("node")
PAIRS = [
    ("a|b", "[ab]"),
    ("\\d+", "\\d*"),
    ("a{1,3}", "a{2,3}"),
    ("a|b", "b|c"),
    ("[ab]*a[ab]{11}", "[ab]*a[ab]{12}"),
    ("", ""),
    ("a", ""),
    ("", "a"),
]


def real_reports() -> list[dict[str, object]]:
    reports: list[dict[str, object]] = []
    for old, new in PAIRS:
        report = compare_patterns(old, new).to_dict()
        label = "inconclusive" if report["status"] == "INCONCLUSIVE" else f"{old}->{new}"
        reports.append({"label": label, "report": report})
    outcome = timeout_payload("compare", {"old": "a", "new": "b"})
    reports.append({"label": "worker timeout", "report": outcome.payload})
    return reports


TRACES = [
    ("a+", "aab"),
    ("a+", ""),
    ("a+", "b"),
    ("", ""),
    ("a|b", "a"),
    ("[ab]*", "abba"),
    (".*", "a\nb\x00\x7f \\"),
    ("a{3}", "aaaa"),
    ("a*", "a" * 4096),
    ("[ab]*a[ab]{11}", "abab"),  # the DFA budget stops the trace: INCONCLUSIVE
]


def real_traces() -> list[dict[str, object]]:
    """Real worker trace payloads plus the minimized graph of the same pattern (compare report).

    The UI labels the dead state from the compare report's minimized graph, so the real
    payloads let the node tests check that trace state ids belong to that graph.
    """
    traces: list[dict[str, object]] = []
    for pattern, text in TRACES:
        kind, payload = execute_job("trace", {"pattern": pattern, "input": text})
        assert kind == "trace"
        report = compare_patterns(pattern, pattern).to_dict()
        graphs = report["graphs"]
        assert isinstance(graphs, dict)
        sides = {"old": graphs["old"], "new": graphs["new"]}
        traces.append(
            {"label": f"{pattern!r} on {len(text)} chars", "pattern": pattern, "input": text,
             "payload": payload, "report": {"graphs": sides}}
        )  # fmt: skip
    outcome = timeout_payload("trace", {"pattern": "a", "input": "ab"})
    traces.append(
        {"label": "worker timeout", "pattern": "a", "input": "ab", "payload": outcome.payload,
         "report": {"graphs": None}}
    )  # fmt: skip
    return traces


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_node_ui_logic_tests_pass(tmp_path: Path) -> None:
    assert NODE is not None
    reports = tmp_path / "reports.json"
    reports.write_text(json.dumps(real_reports()), encoding="utf-8")
    traces = tmp_path / "traces.json"
    traces.write_text(json.dumps(real_traces()), encoding="utf-8")
    env = dict(os.environ, REAL_REPORTS=str(reports), REAL_TRACES=str(traces))
    done = subprocess.run(  # noqa: S603 - fixed argv, test-owned directory
        [NODE, "--test", "--test-reporter=tap", *map(str, sorted(UI_TESTS.glob("*.test.mjs")))],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
        env=env,
        cwd=ROOT,
    )
    assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-2000:]
    passed = re.search(r"^# pass (\d+)", done.stdout, re.MULTILINE)
    failed = re.search(r"^# fail (\d+)", done.stdout, re.MULTILINE)
    skipped = re.search(r"^# skipped (\d+)", done.stdout, re.MULTILINE)
    assert passed
    assert failed
    assert skipped
    assert int(failed.group(1)) == 0
    assert int(skipped.group(1)) == 0, "a UI logic test was skipped"
    assert int(passed.group(1)) >= 40


def test_ui_graph_limits_and_label_rules_match_the_server() -> None:
    """The Automata tab mirrors the server's diagram limits and escaped-space label rule."""
    from regex_change.analysis.graphs import (
        DIAGRAM_EDGE_LIMIT,
        DIAGRAM_STATE_LIMIT,
        EPSILON_LABEL,
        describe_codes,
        render_code,
    )

    text = (ROOT / "src" / "regex_change" / "static" / "js" / "graph-logic.js").read_text(
        encoding="utf-8"
    )

    def constant(name: str) -> str:
        match = re.search(rf"export const {name} = ([^;]+);", text)
        assert match, name
        return match.group(1).strip().strip("'")

    assert int(constant("STATE_LIMIT")) == DIAGRAM_STATE_LIMIT
    assert int(constant("EDGE_LIMIT")) == DIAGRAM_EDGE_LIMIT
    assert constant("EPSILON") == EPSILON_LABEL
    # the merge delimiter " | " is unambiguous only if no server label contains a raw space
    assert constant("LABEL_JOIN") == " | "
    assert render_code(32) == "\\x20"
    labels = [describe_codes(frozenset(range(128))), describe_codes(frozenset({32, 124}))]
    labels += [describe_codes(frozenset({c})) for c in range(128)]
    assert all(" " not in label for label in labels)
