"""NFR-008 benchmark: small demo corpus, repeated runs, honest numbers (stdlib only).

NFR-008 (docs/SRS.md): "95% of documented small demo corpus within 2s excluding process start
on a documented machine". The SRS does not list the corpus, so this script documents it: the
valid cases of docs/acceptance-cases.json plus DEMO_PAIRS below. Nothing here tunes the engine.

Two workloads, each run N times per pair (default 20, plus one discarded warm-up):

* in-process: regex_change.analysis.compare.compare_patterns (engine only).
* http: POST /api/compare against a real `python -m regex_change serve` subprocess on a free
  loopback port (includes the per-request worker process; excludes server start-up).

Usage: python scripts/benchmark.py [--runs N] [--no-http] [--json] [--installed]
Only samples whose status is COMPLETE and that finish within 2 s count towards the 95% target;
a non-COMPLETE sample is a failure, never "fast". Corpus pairs the API rejects as invalid
patterns are skipped and listed (they are not performance samples). With --installed the
script does not touch sys.path or PYTHONPATH, so it measures whatever regex_change is
installed (for example a wheel); run it as `python -I scripts/benchmark.py --installed`.
A result on one machine is not a general performance claim.

Exit codes: 0 target met; 1 a corpus pair was not COMPLETE (or any other failure);
3 every pair was COMPLETE but the 95% within 2 s target was missed.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import socket
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]

TARGET_SECONDS = 2.0
TARGET_FRACTION = 0.95
EXIT_NOT_COMPLETE = 1
EXIT_MISSES_TARGET = 3

# Small demo pairs (old, new) beyond the acceptance fixtures: typical review-style edits.
DEMO_PAIRS: list[tuple[str, str]] = [
    ("[0-9]+", "\\d+"),
    ("[A-Za-z0-9_]+@[a-z]+\\.com", "[A-Za-z0-9_.]+@[a-z]+\\.(com|org)"),
    ("\\d{3}-\\d{4}", "\\d{3}-?\\d{4}"),
    ("(ab)*", "(ab)+"),
    ("a{1,10}", "a{1,12}"),
    ("(a|b)*abb", "(a|b)*abb(a|b)?"),
    ("[a-f0-9]{8}", "[a-f0-9]{8,16}"),
    ("https?://[a-z.]+", "https://[a-z.]+"),
    (".*foo.*", ".*foo"),
    ("", "a*"),
    ("[^a]", "[b-z]"),
    ("(a|ab)(c|bcd)", "abcd|ac|abc"),
]


def corpus() -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    path = ROOT / "docs" / "acceptance-cases.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
        pairs.extend((str(c["old"]), str(c["new"])) for c in data["cases"])
    pairs.extend(DEMO_PAIRS)
    return pairs


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    index = max(0, math.ceil(fraction * len(ordered)) - 1)
    return ordered[index]


Sample = tuple[float, str]  # (seconds, status)


def summarize(name: str, samples: list[Sample]) -> dict[str, Any]:
    if not samples:
        raise SystemExit(f"benchmark failed: workload {name!r} produced no valid samples")
    times = [t for t, _ in samples]
    complete_fast = sum(1 for t, status in samples if status == "COMPLETE" and t <= TARGET_SECONDS)
    within = complete_fast / len(samples)
    not_complete = sum(1 for _, status in samples if status != "COMPLETE")
    return {
        "workload": name,
        "samples": len(samples),
        "min_s": min(times),
        "median_s": statistics.median(times),
        "p95_s": percentile(times, TARGET_FRACTION),
        "max_s": max(times),
        "fraction_within_2s": within,
        "non_complete_samples": not_complete,
        "meets_nfr008_on_this_machine": within >= TARGET_FRACTION and not_complete == 0,
    }


def bench_in_process(pairs: list[tuple[str, str]], runs: int) -> dict[str, Any]:
    from regex_change.analysis.compare import InvalidPatternsError, compare_patterns

    samples: list[Sample] = []
    per_pair: list[dict[str, Any]] = []
    skipped: list[tuple[str, str]] = []
    for old, new in pairs:
        try:
            compare_patterns(old, new)  # warm-up, discarded
        except InvalidPatternsError:
            skipped.append((old, new))
            continue
        times = []
        for _ in range(runs):
            t0 = time.perf_counter()
            report = compare_patterns(old, new)
            elapsed = time.perf_counter() - t0
            times.append(elapsed)
            samples.append((elapsed, str(report.status)))
        per_pair.append(
            {"old": old, "new": new, "status": report.status, "median_s": statistics.median(times)}
        )
    result = summarize("in-process compare_patterns", samples)
    result["skipped_invalid_pairs"] = skipped
    result["slowest_pairs"] = sorted(per_pair, key=lambda p: -p["median_s"])[:3]
    result["non_complete"] = [p for p in per_pair if p["status"] != "COMPLETE"]
    return result


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def bench_http(pairs: list[tuple[str, str]], runs: int, installed: bool) -> dict[str, Any]:
    port = free_port()
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0  # type: ignore[attr-defined]
    if installed:
        # Measure the installed package only: isolated mode, no PYTHONPATH, cwd outside the repo.
        argv = [sys.executable, "-I", "-m", "regex_change", "serve", "--port", str(port)]
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        cwd: Path | str = tempfile.gettempdir()
    else:
        argv = [sys.executable, "-m", "regex_change", "serve", "--port", str(port)]
        env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
        cwd = ROOT
    proc = subprocess.Popen(  # noqa: S603 - fixed argv, no shell
        argv,
        cwd=cwd,
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=flags,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                urllib.request.urlopen(base + "/api/dialect", timeout=5).read()  # noqa: S310
                break
            except OSError:
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise SystemExit("server did not start") from None
                time.sleep(0.2)

        def post(old: str, new: str) -> str | None:
            """Status of one compare, or None when the API rejects the patterns (HTTP 422)."""
            req = urllib.request.Request(  # noqa: S310
                base + "/api/compare",
                data=json.dumps({"old": old, "new": new}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                    return str(json.loads(resp.read())["status"])
            except urllib.error.HTTPError as exc:
                if exc.code == 422:
                    return None
                raise

        samples: list[Sample] = []
        non_complete: list[tuple[str, str, str]] = []
        skipped: list[tuple[str, str]] = []
        for old, new in pairs:
            if post(old, new) is None:  # warm-up, discarded
                skipped.append((old, new))
                continue
            for _ in range(runs):
                t0 = time.perf_counter()
                status = post(old, new) or "INVALID"
                samples.append((time.perf_counter() - t0, status))
                if status != "COMPLETE":
                    non_complete.append((old, new, status))
        result = summarize("http POST /api/compare (worker per request)", samples)
        result["non_complete"] = non_complete[:3]
        result["skipped_invalid_pairs"] = skipped
        return result
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def machine_info() -> dict[str, Any]:
    return {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "cpu_count": os.cpu_count(),
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=20, help="timed repetitions per pair")
    parser.add_argument("--no-http", action="store_true", help="skip the HTTP workload")
    parser.add_argument("--json", action="store_true", help="print one JSON document")
    parser.add_argument(
        "--installed",
        action="store_true",
        help="measure the installed package: no sys.path insert, no PYTHONPATH override",
    )
    args = parser.parse_args()
    if args.runs < 1:
        parser.error("--runs must be >= 1")
    if not args.installed:
        sys.path.insert(0, str(ROOT / "src"))
    import regex_change

    package_file = Path(regex_change.__file__).resolve()
    if args.installed and ROOT in package_file.parents:
        raise SystemExit(f"--installed, but regex_change was imported from the repo: {package_file}")
    pairs = corpus()
    results = [bench_in_process(pairs, args.runs)]
    if not args.no_http:
        results.append(bench_http(pairs, args.runs, args.installed))
    report = {
        "nfr": "NFR-008",
        "target": "95% of corpus COMPLETE and within 2 s, excluding process start",
        "corpus_pairs": len(pairs),
        "regex_change_imported_from": str(package_file),
        "runs_per_pair": args.runs,
        "machine": machine_info(),
        "results": results,
    }
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print(f"NFR-008 benchmark: {len(pairs)} pairs x {args.runs} runs (+1 warm-up each)")
        print(f"  regex_change imported from: {package_file}")
        for key, value in report["machine"].items():  # type: ignore[attr-defined]
            print(f"  {key}: {value}")
        for r in results:
            print(f"- {r['workload']} ({r['samples']} samples)")
            print(
                f"    min {r['min_s'] * 1000:.2f} ms  median {r['median_s'] * 1000:.2f} ms  "
                f"p95 {r['p95_s'] * 1000:.2f} ms  max {r['max_s'] * 1000:.2f} ms"
            )
            print(
                f"    COMPLETE and within 2 s: {r['fraction_within_2s'] * 100:.1f}% "
                f"(non-COMPLETE samples: {r['non_complete_samples']}) -> "
                f"{'meets' if r['meets_nfr008_on_this_machine'] else 'MISSES'} the proposed "
                "target on this machine"
            )
            if r["skipped_invalid_pairs"]:
                print(f"    skipped (rejected as invalid, not pooled): {r['skipped_invalid_pairs']}")
            if r["non_complete"]:
                print(f"    non-COMPLETE results: {r['non_complete']}")
        print("Measured on one machine; not a general performance claim.")
    if any(r["non_complete_samples"] for r in results):
        return EXIT_NOT_COMPLETE
    return 0 if all(r["meets_nfr008_on_this_machine"] for r in results) else EXIT_MISSES_TARGET


if __name__ == "__main__":
    raise SystemExit(main())
