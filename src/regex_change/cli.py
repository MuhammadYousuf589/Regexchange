"""Command-line interface: compare, trace, export, check-cases, serve (FR-010, FR-011, CLI-01).

Synopsis (docs/architecture/API.md)::

    regex-change compare --old PATTERN --new PATTERN [--json] [--output FILE] [--force]
    regex-change trace --pattern PATTERN --input TEXT [--json]
    regex-change export --old PATTERN --new PATTERN --output FILE [--force]
    regex-change check-cases FILE
    regex-change serve [--port PORT] [--public]

``serve`` starts the local web adapter (:mod:`regex_change.web`, D-015) on
``http://127.0.0.1:PORT/`` (default port :data:`DEFAULT_PORT` = 8765). The host is fixed
to 127.0.0.1; there is no host option. PORT must be an integer 1..65535. The URL is
printed on stderr once the port is bound. Ctrl-C (or SIGTERM / Ctrl-Break) shuts the
server down cleanly and exits 0. An invalid PORT is a usage error (exit 2); a port that
cannot be bound (in use, not permitted) exits 2 with a one-line message; an unexpected
server failure exits 4. The web stack is imported only by ``serve``.

Exit codes
----------
compare: 0 equivalent, 1 change (expanded/narrowed/changed), 2 invalid (pattern
diagnostics, bad usage, output file exists without ``--force``, unwritable output),
3 inconclusive (a limit was reached; no relation is claimed), 4 internal failure.
trace: 0 traced (accepted or not), 2 invalid pattern/input/usage, 3 limit, 4 internal.
export: 0 bundle written, 2 invalid/usage/output problem, 3 inconclusive (no file is
written, D-012), 4 internal.
serve: 0 stopped by Ctrl-C/signal, 2 invalid port or port unavailable, 4 internal.
check-cases: 0 every case matches, 1 at least one mismatch, 2 unreadable file, malformed
bundle or invalid pattern in the bundle, 3 limit while compiling the bundle patterns,
4 internal. Usage errors (argparse) exit 2 with a usage line and no traceback. Any
unexpected exception exits 4 with one sanitized line on stderr (exception class name
only: no traceback and no echo of input). Ctrl-C also exits 4 ("interrupted").

Closed output pipe: stdout is collected while a command runs and written once at the end.
If the reader has gone away (``BrokenPipeError``, or ``EINVAL``/``EPIPE`` as Windows
reports it), stdout is pointed at the null device (the pattern from the Python
``signal`` documentation, so no "Exception ignored" message appears at exit) and the
command's own exit code is kept: the result was computed, only its display was cut
short. Any other error while writing stdout (for example a full disk) exits 4 with a
one-line message. Errors writing stderr are ignored.

Output
------
Human-readable text goes to stdout; errors, warnings and diagnostics go to stderr. All
output is ASCII. User strings (patterns, witnesses, inputs, paths) are always shown
quoted and escaped: backslash and double quote are escaped, newline/CR/tab appear as
backslash-n/r/t, other control characters as backslash-x plus two hex digits. The empty
string is shown as ``"" (empty string)``. A direction with no witness is shown as
``none (proved)`` when the search finished, ``unknown (search incomplete)`` otherwise.
Diagnostics are printed one per line as ``<side> column(s) A-B [code]: message`` with
1-based inclusive columns (counted on the original characters, not on the escaped text).

``--json`` (compare): stdout is ``canonical_json(report)`` (COMPLETE or INCONCLUSIVE,
API.md ComparisonReport). For invalid patterns stdout is the error object
``{"schema_version": "1.0", "dialect": "ascii-fullmatch-v1", "status": "INVALID",
"diagnostics": [{code, message, side, start, end}, ...]}`` (zero-based spans) and the exit
code is 2. Usage and output-file errors are always plain text on stderr.

``--json`` (trace): ``{"schema_version", "dialect", "status": "COMPLETE"|"INCONCLUSIVE",
"pattern_valid": true, "accepted": bool|null, "states": [int, ...]|null,
"input_length": int, "reason": str|null}``; ``states`` are minimized-DFA state ids, one
per prefix (``input_length + 1`` entries). Invalid pattern/input gives the INVALID error
object above; pattern diagnostics carry ``side: "pattern"`` and input problems
(``trace_input_too_long``, ``non_ascii_input``) carry ``side: "input"``. JSON is canonical
(sorted keys, compact, ASCII) followed by one newline. The payload builders live in
:mod:`regex_change.analysis.report` (``invalid_payload``, ``trace_payload``,
``canonical_dumps``) so the HTTP layer can reuse the exact shapes. In text mode an invalid
pattern and an invalid input are both echoed "as typed" (escaped, capped at 300
characters) above their diagnostics.

``--output FILE`` (compare): the text stdout would get (JSON with ``--json``, the
human-readable report otherwise) is written to FILE instead, and a confirmation goes to
stderr. The file always uses LF line endings; console output on Windows is translated to
CRLF by text mode, so the bytes differ only in line endings. Files are UTF-8 (content is
ASCII). Nothing is written for invalid patterns (exit 2).

Output files (compare ``--output``, export ``--output``): a file is never overwritten
without ``--force`` (exclusive create). With ``--force`` the content goes to a temporary
file in the same directory that is then moved over the target with ``os.replace``; on
POSIX the temporary file first gets the existing target's permission bits, or
``0o666 & ~umask`` for a new file (``mkstemp`` would otherwise leave ``0o600``); on Windows
permissions are left to the system. Targets that exist but are not regular files
(directories, FIFOs, devices) are refused with or without ``--force``, and on Windows so
are reserved device names (``CON PRN AUX NUL CONIN$ CONOUT$ COM1``-``COM9``
``LPT1``-``LPT9``, also with superscript digits 1-3, in any case, with any extension or
trailing colon/spaces) and device-namespace paths starting with two backslashes followed
by ``.`` or ``?`` and a backslash (exit 2). If writing fails or is interrupted (including
Ctrl-C), the temporary file, or the partially written new file of an exclusive create,
is removed.

export writes the case bundle of :mod:`regex_change.analysis.cases` and prints a
reminder that the expectations are generated from the model and need human review. A
witness longer than 4096 characters cannot be stored as a case (D-045); it is left out
and a warning says the bundle may not exercise the change. If the patterns differ but no
case in the bundle has different old/new expectations, a second warning says the bundle
does not capture the difference. Both are warnings only: the bundle is still written and
the exit code is 0, because the cases it holds are still correct pinned expectations.

check-cases reads FILE only if it is a regular file (checked with ``stat`` before
opening and ``fstat`` after opening, which uses ``O_NONBLOCK`` where available so a FIFO
swapped in cannot block); directories, FIFOs, devices and, on Windows, the reserved
device names and device-namespace paths listed above are refused with exit 2. At most
20 mismatches are listed (each input echo is capped at 300 characters), followed by a
count of the rest. A FILE name starting with ``-`` goes after ``--``:
``regex-change check-cases -- -cases.json``.

Arguments are data
------------------
Patterns and inputs come only from argv strings. Nothing is passed to a shell, evaluated,
glob-expanded or read from files (except the bundle FILE of check-cases, which is parsed
as JSON data only). A value that starts with ``-`` must use the ``=`` form, e.g.
``--old=-a`` or ``--input=-x``; ``--old=`` passes an empty pattern.

Quoting notes for documentation (shell behaviour, not this program's):

- POSIX shells: use single quotes, ``regex-change compare --old 'a|b' --new '[ab]'``.
- PowerShell: use single quotes (no ``$`` or backtick expansion inside them); write a
  literal single quote as two single quotes. Windows PowerShell 5.1 drops empty
  arguments and mangles embedded double quotes when calling native programs, so prefer
  ``--old=`` for an empty pattern there (PowerShell 7.3+ passes arguments as typed).
- CMD: use double quotes so ``| < > & ^`` are not interpreted; write a literal double
  quote as backslash plus double quote. ``%NAME%`` is still expanded inside quotes.
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import io
import os
import stat
import sys
import tempfile
from collections.abc import Mapping, Sequence
from typing import Final, NoReturn, TextIO

from .analysis.budget import Budget, BudgetExceeded
from .analysis.cases import (
    MAX_BUNDLE_BYTES,
    MAX_CASE_INPUT_LENGTH,
    BundleError,
    build_bundle,
    check_bundle,
    dump_bundle,
    escape_ascii,
    load_bundle,
    oversized_witnesses,
)
from .analysis.compare import InvalidPatternsError, analyze_patterns
from .analysis.report import (
    DIALECT,
    ComparisonReport,
    Direction,
    canonical_dumps,
    canonical_json,
    diagnostic_dict,
    invalid_payload,
    trace_payload,
)
from .automata import TraceInputError, check_trace_input, compile_pattern, minimize, trace
from .language import Diagnostic, PatternError, parse

__all__ = [
    "DEFAULT_PORT",
    "EXIT_CHANGED",
    "EXIT_INCONCLUSIVE",
    "EXIT_INTERNAL",
    "EXIT_INVALID",
    "EXIT_LIMIT",
    "EXIT_MISMATCH",
    "EXIT_OK",
    "is_windows_device_path",
    "main",
    "quote",
]

EXIT_OK: Final = 0
EXIT_CHANGED: Final = 1
EXIT_MISMATCH: Final = 1
EXIT_INVALID: Final = 2
EXIT_INCONCLUSIVE: Final = 3
EXIT_LIMIT: Final = 3
EXIT_INTERNAL: Final = 4

PROG: Final = "regex-change"
DEFAULT_PORT: Final = 8765
_ECHO_LIMIT: Final = 300
_MAX_MISMATCH_LINES: Final = 20

_BS: Final = chr(92)
_DEVICE_PREFIXES: Final = (_BS + _BS + "." + _BS, _BS + _BS + "?" + _BS)
_SUPERSCRIPT_DIGITS: Final = (chr(0xB9), chr(0xB2), chr(0xB3))
_RESERVED_NAMES: Final = frozenset(
    {"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
    | {f"{base}{digit}" for base in ("COM", "LPT") for digit in "123456789"}
    | {f"{base}{digit}" for base in ("COM", "LPT") for digit in _SUPERSCRIPT_DIGITS}
)

_RELATION_TEXT: Final = {
    "equivalent": "both patterns accept exactly the same strings",
    "expanded": "new accepts every string old accepts, and more",
    "narrowed": "new accepts only strings old accepts, but fewer",
    "changed": "each pattern accepts some string the other rejects",
}

_MODEL_NOTE: Final = (
    "note: the expectations were generated from the model of these two patterns; they are "
    "not independent proof of intended behaviour. Review every case before relying on it."
)


class _Failure(Exception):
    """Controlled early exit: ``message`` (already safe) goes to stderr."""

    def __init__(self, exit_code: int, message: str) -> None:
        super().__init__(message)
        self.exit_code = exit_code
        self.message = message


class _UsageError(Exception):
    def __init__(self, usage: str, message: str) -> None:
        super().__init__(message)
        self.usage = usage
        self.message = message


class _Parser(argparse.ArgumentParser):
    """argparse that reports usage errors to :func:`main` instead of exiting."""

    def error(self, message: str) -> NoReturn:
        raise _UsageError(self.format_usage(), message)


# --------------------------------------------------------------------------- rendering


def _printable(text: str) -> str:
    """Escape only characters outside printable ASCII (for argparse/OS messages)."""
    return "".join(c if 32 <= ord(c) <= 126 else escape_ascii(c) for c in text)


def quote(text: str, *, limit: int | None = None) -> str:
    """Quoted, escaped ASCII rendering; ``""`` becomes ``"" (empty string)``."""
    if text == "":
        return '"" (empty string)'
    return '"' + escape_ascii(text, limit=limit) + '"'


def _length(text: str) -> str:
    return f"{len(text)} char" + ("" if len(text) == 1 else "s")


def _witness(direction: Direction) -> str:
    if not direction.complete:
        return "unknown (search incomplete)"
    if direction.witness is None:
        return "none (proved)"
    if direction.witness == "":
        return quote("")
    return f"{quote(direction.witness)} ({_length(direction.witness)})"


def _columns(start: int, end: int) -> str:
    first = start + 1
    if end <= first:
        return f"column {first}"
    return f"columns {first}-{end}"


def _diagnostic_line(item: Mapping[str, object]) -> str:
    start, end = item["start"], item["end"]
    columns = _columns(start, end) if type(start) is int and type(end) is int else "?"
    return (
        f"  {item['side']} {columns} [{_printable(str(item['code']))}]: "
        f"{_printable(str(item['message']))}"
    )


def _say(stream: TextIO, text: str) -> None:
    line = text if text.endswith("\n") else text + "\n"
    if stream is sys.stderr:
        with contextlib.suppress(OSError, ValueError):
            stream.write(line)
            stream.flush()
        return
    stream.write(line)


def _report_invalid(
    diagnostics: Sequence[Diagnostic | Mapping[str, object]],
    sources: Mapping[str, str],
    *,
    as_json: bool,
    what: str,
) -> int:
    """Print diagnostics (JSON to stdout or text to stderr); returns exit 2."""
    payload = invalid_payload(diagnostics)
    if as_json:
        sys.stdout.write(canonical_dumps(payload) + "\n")
        return EXIT_INVALID
    items = payload["diagnostics"]
    if not isinstance(items, list):  # pragma: no cover - invalid_payload builds a list
        raise TypeError("diagnostics must be a list")
    lines = [f"{PROG}: error: {what}"]
    shown: set[str] = set()
    for item in items:
        side = str(item["side"])
        if side in sources and side not in shown:
            shown.add(side)
            lines.append(f"  {side} (as typed): {quote(sources[side], limit=_ECHO_LIMIT)}")
        lines.append(_diagnostic_line(item))
    _say(sys.stderr, "\n".join(lines))
    return EXIT_INVALID


def _size(name: str, value: int | None) -> str:
    return f"{name} not built" if value is None else f"{name} {value} states"


def _compare_text(old: str, new: str, report: ComparisonReport) -> str:
    metrics = report.metrics
    lines = [
        f"Comparison (dialect {DIALECT}: ASCII only, whole-string match)",
        f"old pattern: {quote(old)}",
        f"new pattern: {quote(new)}",
        f"status: {report.status}",
    ]
    if report.relation is not None:
        lines.append(f"relation: {report.relation} - {_RELATION_TEXT[report.relation]}")
    else:
        lines.append("relation: unknown - a limit was reached, so no relation is claimed")
        lines.append(f"reason: {_printable(report.reason or '')}")
    lines.append(f"added (accepted by new, rejected by old): {_witness(report.added)}")
    lines.append(f"removed (accepted by old, rejected by new): {_witness(report.removed)}")
    for side, sm in (("old", metrics.old), ("new", metrics.new)):
        lines.append(
            f"{side} automata: {_size('NFA', sm.nfa_states)}, {_size('DFA', sm.dfa_states)}, "
            f"{_size('minimized', sm.minimized_states)}"
        )
    lines.append(f"visited product pairs: {metrics.visited_pairs}")
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- files


def is_windows_device_path(path: str, *, windows: bool | None = None) -> bool:
    """True if ``path`` names a Windows device rather than a file (see module docstring).

    ``windows`` defaults to ``os.name == "nt"``; on other systems this is always false
    (the regular-file ``stat`` checks cover ``/dev`` entries there).
    """
    if windows is None:
        windows = os.name == "nt"
    if not windows:
        return False
    normalized = path.replace("/", _BS)
    if normalized.startswith(_DEVICE_PREFIXES):
        return True
    name = normalized.rsplit(_BS, 1)[-1]
    if len(name) >= 2 and name[1] == ":":  # drive-relative form such as C:CON
        name = name[2:]
    stem = name.split(".", 1)[0].split(":", 1)[0].rstrip(" ")
    return stem.upper() in _RESERVED_NAMES


def _device_failure(path: str, role: str) -> _Failure:
    return _Failure(
        EXIT_INVALID,
        f"{PROG}: error: {role} {quote(path, limit=_ECHO_LIMIT)} names a device, "
        "not a regular file",
    )


def _check_target(path: str, force: bool) -> None:
    """Fail early (exit 2) when ``path`` cannot be a fresh or replaceable output file."""
    shown = quote(path, limit=_ECHO_LIMIT)
    if path == "":
        raise _Failure(EXIT_INVALID, f"{PROG}: error: the output path is empty")
    if is_windows_device_path(path):
        raise _device_failure(path, "output path")
    if not os.path.lexists(path):
        return
    try:
        mode: int | None = os.stat(path).st_mode
    except OSError:
        mode = None  # dangling symbolic link: replaceable with --force
    if mode is not None and stat.S_ISDIR(mode):
        raise _Failure(EXIT_INVALID, f"{PROG}: error: output path {shown} is a directory")
    if mode is not None and not stat.S_ISREG(mode):
        raise _Failure(
            EXIT_INVALID, f"{PROG}: error: output path {shown} exists and is not a regular file"
        )
    if not force:
        raise _Failure(
            EXIT_INVALID,
            f"{PROG}: error: output file {shown} already exists; use --force to replace it",
        )


def _os_reason(exc: OSError) -> str:
    return _printable(exc.strerror or type(exc).__name__)


def _replacement_mode(path: str) -> int | None:
    """POSIX permission bits for a ``--force`` replacement; ``None`` on Windows."""
    if os.name == "nt":
        return None
    try:
        return stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        umask = os.umask(0)
        os.umask(umask)
        return 0o666 & ~umask


def _write_output(path: str, content: str, force: bool) -> None:
    """Exclusive create, or temp file + ``os.replace`` with ``force`` (see module doc)."""
    _check_target(path, force)
    shown = quote(path, limit=_ECHO_LIMIT)
    if not force:
        try:
            handle = open(path, "x", encoding="utf-8", newline="\n")
        except FileExistsError:
            raise _Failure(
                EXIT_INVALID,
                f"{PROG}: error: output file {shown} already exists; use --force to replace it",
            ) from None
        except OSError as exc:
            raise _Failure(
                EXIT_INVALID, f"{PROG}: error: cannot create {shown}: {_os_reason(exc)}"
            ) from None
        try:
            with handle:
                handle.write(content)
        except BaseException as exc:
            _remove_quietly(path)  # we created it exclusively, so it is ours to remove
            if isinstance(exc, OSError):
                raise _Failure(
                    EXIT_INVALID, f"{PROG}: error: cannot write {shown}: {_os_reason(exc)}"
                ) from None
            raise
        return
    directory = os.path.dirname(os.path.abspath(path))
    mode = _replacement_mode(path)
    try:
        fd, temp = tempfile.mkstemp(prefix=".regex-change-", suffix=".tmp", dir=directory)
    except OSError as exc:
        raise _Failure(
            EXIT_INVALID, f"{PROG}: error: cannot write next to {shown}: {_os_reason(exc)}"
        ) from None
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        if mode is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException as exc:
        _remove_quietly(temp)
        if isinstance(exc, OSError):
            raise _Failure(
                EXIT_INVALID, f"{PROG}: error: cannot replace {shown}: {_os_reason(exc)}"
            ) from None
        raise


def _remove_quietly(path: str) -> None:
    with contextlib.suppress(OSError):
        os.remove(path)


def _read_bundle_file(path: str) -> bytes:
    """Read at most ``MAX_BUNDLE_BYTES + 1`` bytes of a *regular* file (see module doc)."""
    shown = quote(path, limit=_ECHO_LIMIT)
    if path == "":
        raise _Failure(EXIT_INVALID, f"{PROG}: error: the bundle path is empty")
    if is_windows_device_path(path):
        raise _device_failure(path, "bundle path")
    not_regular = _Failure(EXIT_INVALID, f"{PROG}: error: {shown} is not a regular file")
    try:
        mode = os.stat(path).st_mode
    except OSError as exc:
        raise _Failure(
            EXIT_INVALID, f"{PROG}: error: cannot read {shown}: {_os_reason(exc)}"
        ) from None
    if stat.S_ISDIR(mode):
        raise _Failure(EXIT_INVALID, f"{PROG}: error: {shown} is a directory, not a bundle file")
    if not stat.S_ISREG(mode):
        raise not_regular
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOCTTY", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise _Failure(
            EXIT_INVALID, f"{PROG}: error: cannot read {shown}: {_os_reason(exc)}"
        ) from None
    try:
        handle = os.fdopen(fd, "rb")
    except BaseException:
        os.close(fd)
        raise
    with handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise not_regular
        try:
            return handle.read(MAX_BUNDLE_BYTES + 1)
        except OSError as exc:
            raise _Failure(
                EXIT_INVALID, f"{PROG}: error: cannot read {shown}: {_os_reason(exc)}"
            ) from None


# --------------------------------------------------------------------------- commands


def _cmd_compare(args: argparse.Namespace) -> int:
    old: str = args.old
    new: str = args.new
    output: str | None = args.output
    if output is not None:
        _check_target(output, args.force)
    try:
        analysis = analyze_patterns(old, new)
    except InvalidPatternsError as exc:
        return _report_invalid(
            exc.diagnostics,
            {"old": old, "new": new},
            as_json=args.json,
            what="invalid pattern(s); nothing was compared",
        )
    report = analysis.report
    content = canonical_json(report) + "\n" if args.json else _compare_text(old, new, report)
    if output is None:
        sys.stdout.write(content)
    else:
        _write_output(output, content, args.force)
        _say(sys.stderr, f"wrote report to {quote(output, limit=_ECHO_LIMIT)}")
    if report.status == "INCONCLUSIVE":
        return EXIT_INCONCLUSIVE
    return EXIT_OK if report.relation == "equivalent" else EXIT_CHANGED


def _cmd_trace(args: argparse.Namespace) -> int:
    pattern: str = args.pattern
    text: str = args.input
    diagnostics: list[Diagnostic | Mapping[str, object]] = []
    try:
        parse(pattern)
    except PatternError as exc:
        diagnostics.extend(d.with_side("pattern") for d in exc.diagnostics)
    try:
        check_trace_input(text)
    except TraceInputError as exc:
        diagnostics.append(diagnostic_dict(exc.code, exc.message, "input", exc.start, exc.end))
    if diagnostics:
        return _report_invalid(
            diagnostics,
            {"pattern": pattern, "input": text},
            as_json=args.json,
            what="invalid pattern or input; nothing was traced",
        )
    budget = Budget()
    try:
        compiled = compile_pattern(pattern, budget)
        minimized = minimize(compiled.dfa, budget).minimized
    except BudgetExceeded as exc:
        reason = f"{exc.message}; no trace result is claimed"
        if args.json:
            payload = trace_payload(
                status="INCONCLUSIVE",
                accepted=None,
                states=None,
                input_length=len(text),
                reason=reason,
            )
            sys.stdout.write(canonical_dumps(payload) + "\n")
        else:
            _say(
                sys.stdout,
                "\n".join(
                    [
                        f"Trace (dialect {DIALECT})",
                        f"pattern: {quote(pattern)}",
                        "status: INCONCLUSIVE",
                        f"reason: {_printable(reason)}",
                    ]
                ),
            )
        return EXIT_LIMIT
    result = trace(minimized, text)
    if args.json:
        payload = trace_payload(
            status="COMPLETE",
            accepted=result.accepted,
            states=result.states,
            input_length=len(text),
            reason=None,
        )
        sys.stdout.write(canonical_dumps(payload) + "\n")
        return EXIT_OK
    verdict = (
        "accepted (the whole input matches)"
        if result.accepted
        else "rejected (the whole input does not match)"
    )
    lines = [
        f"Trace (dialect {DIALECT}: ASCII only, whole-string match)",
        f"pattern: {quote(pattern)}",
        f"input: {quote(text)}" + ("" if text == "" else f" ({_length(text)})"),
        "status: COMPLETE",
        "states (minimized DFA, one per prefix): " + " -> ".join(map(str, result.states)),
        f"result: {verdict}",
    ]
    _say(sys.stdout, "\n".join(lines))
    return EXIT_OK


def _cmd_export(args: argparse.Namespace) -> int:
    old: str = args.old
    new: str = args.new
    output: str = args.output
    _check_target(output, args.force)
    try:
        analysis = analyze_patterns(old, new)
    except InvalidPatternsError as exc:
        return _report_invalid(
            exc.diagnostics,
            {"old": old, "new": new},
            as_json=False,
            what="invalid pattern(s); no bundle was written",
        )
    report = analysis.report
    if report.status != "COMPLETE":
        _say(
            sys.stderr,
            f"{PROG}: comparison is INCONCLUSIVE: {_printable(report.reason or '')}\n"
            "no bundle was written (cases are only exported for a completed comparison)",
        )
        return EXIT_INCONCLUSIVE
    bundle = build_bundle(analysis, old=old, new=new)
    cases = bundle["cases"]
    if not isinstance(cases, list):  # pragma: no cover - build_bundle always returns a list
        raise TypeError("bundle cases must be a list")
    for name in oversized_witnesses(analysis):
        direction = report.added if name == "added" else report.removed
        length = len(direction.witness or "")
        _say(
            sys.stderr,
            f"warning: the {name} witness has {length} characters, more than the "
            f"{MAX_CASE_INPUT_LENGTH}-character case limit; it was left out of the bundle, "
            "so the bundle may not exercise this change",
        )
    distinguishing = any(case["old_accepts"] != case["new_accepts"] for case in cases)
    if report.relation != "equivalent" and not distinguishing:
        _say(
            sys.stderr,
            "warning: the patterns differ, but no case in the bundle has different old and "
            "new expectations; the bundle does not capture the difference",
        )
    _write_output(output, dump_bundle(bundle), args.force)
    _say(
        sys.stdout,
        "\n".join(
            [
                f"wrote {len(cases)} case(s) to {quote(output, limit=_ECHO_LIMIT)}",
                f"relation: {report.relation}",
                _MODEL_NOTE,
            ]
        ),
    )
    return EXIT_OK


def _accept_word(value: bool) -> str:
    return "accepts" if value else "rejects"


def _cmd_check_cases(args: argparse.Namespace) -> int:
    path: str = args.file
    shown = quote(path, limit=_ECHO_LIMIT)
    data = _read_bundle_file(path)
    try:
        bundle = load_bundle(data)
    except BundleError as exc:
        raise _Failure(
            EXIT_INVALID,
            f"{PROG}: error: {shown} is not a valid case bundle [{exc.code}]: "
            f"{_printable(exc.message)}",
        ) from None
    try:
        result = check_bundle(bundle)
    except InvalidPatternsError as exc:
        return _report_invalid(
            exc.diagnostics,
            {"old": bundle.old, "new": bundle.new},
            as_json=False,
            what="the bundle contains invalid pattern(s); no case was checked",
        )
    except BudgetExceeded as exc:
        raise _Failure(
            EXIT_LIMIT,
            f"{PROG}: limit reached: {exc.message}; no case was checked and no result is claimed",
        ) from None
    total = len(result.results)
    lines = [
        f"checked {total} case(s) from {shown}",
        f"old pattern: {quote(bundle.old, limit=_ECHO_LIMIT)}",
        f"new pattern: {quote(bundle.new, limit=_ECHO_LIMIT)}",
    ]
    mismatches = result.mismatches
    for item in mismatches[:_MAX_MISMATCH_LINES]:
        case = item.case
        lines.append(
            f"mismatch: case {item.index + 1} [{case.origin}] input "
            f"{quote(case.input, limit=_ECHO_LIMIT)}: "
            f"expected old {_accept_word(case.old_accepts)}, new "
            f"{_accept_word(case.new_accepts)}; actual old {_accept_word(item.old_actual)}, "
            f"new {_accept_word(item.new_actual)}"
        )
    hidden = len(mismatches) - _MAX_MISMATCH_LINES
    if hidden > 0:
        lines.append(f"... and {hidden} more mismatch(es) not shown")
    bad = len(mismatches)
    if bad:
        lines.append(f"result: {bad} of {total} case(s) do not match")
    else:
        lines.append(f"result: all {total} case(s) match")
    _say(sys.stdout, "\n".join(lines))
    return EXIT_MISMATCH if bad else EXIT_OK


# --------------------------------------------------------------------------- entry


def _port(text: str) -> int:
    """argparse type for ``serve --port``: a decimal integer 1..65535."""
    if not (text.isascii() and text.isdigit()) or not 1 <= int(text) <= 65535:
        raise argparse.ArgumentTypeError("PORT must be an integer from 1 to 65535")
    return int(text)


def _public_settings(port: int | None) -> tuple[int, tuple[str, ...]]:
    """Port and host names for ``serve --public`` (D-091), read from the environment.

    Hosts: ``REGEX_CHANGE_PUBLIC_HOSTS`` (comma-separated), else ``RENDER_EXTERNAL_HOSTNAME``
    (set automatically by Render). Port: ``--port``, else ``PORT``, else the default.
    """
    from . import web

    raw = os.environ.get("REGEX_CHANGE_PUBLIC_HOSTS") or os.environ.get(
        "RENDER_EXTERNAL_HOSTNAME", ""
    )
    try:
        hosts = web.check_public_hosts(part for part in raw.split(",") if part.strip())
    except ValueError as exc:
        raise _Failure(EXIT_INVALID, f"{PROG}: error: {exc}") from None
    if not hosts:
        raise _Failure(
            EXIT_INVALID,
            f"{PROG}: error: --public needs REGEX_CHANGE_PUBLIC_HOSTS "
            "(or RENDER_EXTERNAL_HOSTNAME) to name the public host",
        )
    if port is None:
        env_port = os.environ.get("PORT")
        if env_port is None:
            port = DEFAULT_PORT
        else:
            try:
                port = _port(env_port)
            except argparse.ArgumentTypeError:
                raise _Failure(
                    EXIT_INVALID, f"{PROG}: error: PORT must be an integer from 1 to 65535"
                ) from None
    return port, hosts


def _cmd_serve(args: argparse.Namespace) -> int:
    from . import web  # the web stack is only needed here

    hosts: tuple[str, ...] = ()
    if args.public:
        port, hosts = _public_settings(args.port)
        bind = web.PUBLIC_BIND_HOST
    else:
        port = DEFAULT_PORT if args.port is None else args.port
        bind = web.HOST
    try:
        sock = web.bind_socket(port, bind)
    except OSError as exc:
        raise _Failure(
            EXIT_INVALID,
            f"{PROG}: error: cannot listen on {bind}:{port} "
            f"(port in use or not permitted): {_os_reason(exc)}",
        ) from None
    if hosts:
        _say(sys.stderr, f"{PROG}: public mode on {bind}:{port} for https://{hosts[0]}/")
    else:
        _say(sys.stderr, f"{PROG}: serving http://{web.HOST}:{port}/ (press Ctrl-C to stop)")
    try:
        if hosts:
            web.run_server(sock, port, hosts)
        else:
            web.run_server(sock, port)
    except KeyboardInterrupt:
        pass
    except SystemExit:  # uvicorn exits this way if its startup fails
        raise _Failure(EXIT_INTERNAL, f"{PROG}: internal error: the server failed") from None
    _say(sys.stderr, f"{PROG}: server stopped")
    return EXIT_OK


def _build_parser() -> _Parser:
    parser = _Parser(
        prog=PROG,
        description=(
            "Compare two patterns of the ASCII full-match dialect "
            f"({DIALECT}); not PCRE-compatible."
        ),
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")

    compare = commands.add_parser(
        "compare", help="compare an old and a new pattern", allow_abbrev=False
    )
    compare.add_argument("--old", required=True, metavar="PATTERN")
    compare.add_argument("--new", required=True, metavar="PATTERN")
    compare.add_argument("--json", action="store_true", help="print the JSON report")
    compare.add_argument("--output", metavar="FILE", help="write the report to FILE")
    compare.add_argument("--force", action="store_true", help="replace an existing FILE")
    compare.set_defaults(handler=_cmd_compare)

    trace_cmd = commands.add_parser(
        "trace", help="trace an input through a pattern", allow_abbrev=False
    )
    trace_cmd.add_argument("--pattern", required=True, metavar="PATTERN")
    trace_cmd.add_argument("--input", required=True, metavar="TEXT")
    trace_cmd.add_argument("--json", action="store_true", help="print JSON")
    trace_cmd.set_defaults(handler=_cmd_trace)

    export = commands.add_parser(
        "export", help="write a regression case bundle", allow_abbrev=False
    )
    export.add_argument("--old", required=True, metavar="PATTERN")
    export.add_argument("--new", required=True, metavar="PATTERN")
    export.add_argument("--output", required=True, metavar="FILE")
    export.add_argument("--force", action="store_true", help="replace an existing FILE")
    export.set_defaults(handler=_cmd_export)

    check = commands.add_parser(
        "check-cases",
        help="re-check a case bundle (use -- before a FILE starting with -)",
        allow_abbrev=False,
    )
    check.add_argument("file", metavar="FILE")
    check.set_defaults(handler=_cmd_check_cases)

    serve = commands.add_parser(
        "serve", help="serve the local web interface on 127.0.0.1", allow_abbrev=False
    )
    serve.add_argument(
        "--port",
        type=_port,
        default=None,
        metavar="PORT",
        help=f"TCP port on 127.0.0.1 (default {DEFAULT_PORT})",
    )
    serve.add_argument(
        "--public",
        action="store_true",
        help=(
            "hosting mode (e.g. Render): listen on 0.0.0.0, port from PORT, accept only the "
            "host named by REGEX_CHANGE_PUBLIC_HOSTS or RENDER_EXTERNAL_HOSTNAME"
        ),
    )
    serve.set_defaults(handler=_cmd_serve)
    return parser


def _run(argv: Sequence[str] | None) -> int:
    try:
        parser = _build_parser()
        try:
            args = parser.parse_args(list(argv) if argv is not None else None)
        except _UsageError as exc:
            _say(sys.stderr, exc.usage.rstrip("\n"))
            _say(sys.stderr, f"{PROG}: error: {_printable(exc.message)}")
            return EXIT_INVALID
        except SystemExit as exc:  # --help
            code = exc.code
            return code if isinstance(code, int) else EXIT_INVALID
        handler = args.handler
        return int(handler(args))
    except _Failure as exc:
        _say(sys.stderr, exc.message)
        return exc.exit_code
    except KeyboardInterrupt:
        _say(sys.stderr, f"{PROG}: interrupted; no result was produced")
        return EXIT_INTERNAL
    except Exception as exc:  # last-resort sanitized handler
        _say(
            sys.stderr,
            f"{PROG}: internal error ({type(exc).__name__}); no result was produced",
        )
        return EXIT_INTERNAL


def _is_closed_pipe(exc: OSError) -> bool:
    return isinstance(exc, BrokenPipeError) or exc.errno in (errno.EPIPE, errno.EINVAL)


def _discard_stdout() -> None:
    """Point file descriptor 1 at the null device so exit-time flushing cannot fail."""
    with contextlib.suppress(OSError, ValueError):
        devnull = os.open(os.devnull, os.O_WRONLY)
        try:
            os.dup2(devnull, sys.stdout.fileno())
        finally:
            os.close(devnull)


def _deliver(text: str, code: int) -> int:
    if not text:
        return code
    try:
        sys.stdout.write(text)
        sys.stdout.flush()
    except OSError as exc:
        if _is_closed_pipe(exc):
            _discard_stdout()
            return code
        _say(sys.stderr, f"{PROG}: cannot write output: {_os_reason(exc)}")
        _discard_stdout()
        return EXIT_INTERNAL
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return the exit code; never raises (see module docstring)."""
    buffer = io.StringIO()
    with contextlib.redirect_stdout(buffer):
        code = _run(argv)
    return _deliver(buffer.getvalue(), code)
