"""Runs the front-end logic tests (tests/ui/*.test.mjs) with ``node --test``.

The reports fed to ``validateReport`` come from the real engine (``compare_patterns`` and the
worker's timeout payload), so the UI's invariant check is tested against every shape the
server can produce. Skipped with a reason when node is not installed.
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
from regex_change.worker import timeout_payload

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


@pytest.mark.skipif(NODE is None, reason="node is not installed")
def test_node_ui_logic_tests_pass(tmp_path: Path) -> None:
    assert NODE is not None
    reports = tmp_path / "reports.json"
    reports.write_text(json.dumps(real_reports()), encoding="utf-8")
    env = dict(os.environ, REAL_REPORTS=str(reports))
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
    assert int(passed.group(1)) >= 15
