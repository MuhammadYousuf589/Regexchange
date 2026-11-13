"""Versioned regression case bundles: export and strict import (FR-010, EXPORT-01).

Entry points::

    build_bundle(analysis, *, old, new) -> dict        # COMPLETE analysis only
    dump_bundle(bundle) -> str                          # deterministic ASCII JSON text
    load_bundle(data) -> Bundle                         # strict, data-only parsing
    check_bundle(bundle, budget=None) -> CheckResult    # re-evaluate pinned expectations
    oversized_witnesses(analysis) -> tuple[str, ...]    # witnesses excluded by the cap

Bundle schema (API.md "Case bundle"), exactly these keys, no others::

    {"schema_version": "1.0", "dialect": "ascii-fullmatch-v1", "old": str, "new": str,
     "cases": [{"input": str, "old_accepts": bool, "new_accepts": bool, "origin": str}]}

Case generation (``build_bundle``):

1. Directional witnesses of the report, ``added`` first then ``removed``, with origins
   ``model:added_witness`` / ``model:removed_witness``. A witness longer than 4096
   characters (possible per D-045) is left out; :func:`oversized_witnesses` names it so
   the CLI can print a warning. The empty-string witness ``""`` is kept as ``""``.
2. Up to 20 representative strings (origin ``model:representative``). The representative
   codes are the smallest code of every class of ``joint_classes(old_min, new_min)``,
   sorted ascending; strings of length 0..3 over those codes are enumerated in shortlex
   order (length first, then code by code) and each string not already present is added
   until 20 representatives have been added or the enumeration is exhausted. ``""`` is
   therefore always the first representative unless it is already a witness.

At most 2 + 20 = 22 cases are produced (budget: 100 cases, 4096 characters per case).
``old_accepts``/``new_accepts`` are computed with ``accepts`` on the two minimized DFAs.
Expectations are generated from the model of the two patterns; they are not independent
proof of business intent, which the ``model:`` origin prefix records in the data.

Import rules (``load_bundle``), checked in this order; every failure is a
:class:`BundleError` with a stable ``code`` and a message that never echoes raw content
(only paths such as ``cases[3].input``, counts and escaped, truncated key names):

- size: more than :data:`MAX_BUNDLE_BYTES` (3 MiB) is rejected *before* any decoding or
  JSON parsing. Justification: the largest legal bundle is 100 cases of 4096 ASCII
  characters; with worst-case JSON escaping (``\\u0000`` style, 6 bytes per character)
  that is 100 x 4096 x 6 = 2,457,600 bytes, plus two 256-character patterns (also at
  most 6 bytes per character) and per-case keys/origins (well under 30 KB in total).
  3 MiB = 3,145,728 bytes covers that with room for indentation, and rejects anything
  far larger before work proportional to its size is done.
- encoding: bytes must be valid UTF-8 (a UTF-8 byte order mark is rejected).
- JSON: standard JSON only; duplicate object keys, ``NaN``/``Infinity``/``-Infinity``,
  numbers that overflow to infinity (``1e999``), excessive nesting and over-long
  integers are rejected while parsing.
- schema: top level is an object with exactly the five keys; ``schema_version`` is the
  string ``"1.0"``; ``dialect`` is ``"ascii-fullmatch-v1"``; ``old``/``new`` are strings
  (their syntax is validated later by :func:`check_bundle`, so a bad pattern is an
  invalid-pattern error, not a schema error); ``cases`` is a list of 0..100 objects with
  exactly the four keys; ``input`` is a str of at most 4096 ASCII characters (all codes
  0..127 allowed); ``old_accepts``/``new_accepts`` are JSON booleans (``1``/``0`` are not
  booleans); ``origin`` is 1..64 printable ASCII characters (codes 32..126).

The data is only ever parsed as JSON: no dynamic imports, no external file references,
no network and no shell. Duplicate inputs are allowed (a user may pin them twice).
"""

from __future__ import annotations

import itertools
import json
import math
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final, NoReturn

from ..automata import MinimizedDFA, accepts, compile_pattern, joint_classes, minimize
from ..language import Diagnostic, PatternError, parse
from .budget import Budget
from .compare import Analysis, InvalidPatternsError
from .report import DIALECT, SCHEMA_VERSION

__all__ = [
    "BUNDLE_KEYS",
    "CASE_KEYS",
    "MAX_BUNDLE_BYTES",
    "MAX_CASES",
    "MAX_CASE_INPUT_LENGTH",
    "MAX_ORIGIN_LENGTH",
    "MAX_REPRESENTATIVES",
    "MAX_REPRESENTATIVE_LENGTH",
    "ORIGIN_ADDED",
    "ORIGIN_REMOVED",
    "ORIGIN_REPRESENTATIVE",
    "Bundle",
    "BundleError",
    "Case",
    "CaseResult",
    "CheckResult",
    "build_bundle",
    "check_bundle",
    "dump_bundle",
    "escape_ascii",
    "load_bundle",
    "oversized_witnesses",
]

MAX_BUNDLE_BYTES: Final = 3 * 1024 * 1024
MAX_CASES: Final = 100
MAX_CASE_INPUT_LENGTH: Final = 4096
MAX_ORIGIN_LENGTH: Final = 64
MAX_REPRESENTATIVES: Final = 20
MAX_REPRESENTATIVE_LENGTH: Final = 3

ORIGIN_ADDED: Final = "model:added_witness"
ORIGIN_REMOVED: Final = "model:removed_witness"
ORIGIN_REPRESENTATIVE: Final = "model:representative"

BUNDLE_KEYS: Final = ("schema_version", "dialect", "old", "new", "cases")
CASE_KEYS: Final = ("input", "old_accepts", "new_accepts", "origin")

_BACKSLASH: Final = chr(92)
_QUOTE: Final = chr(34)
_NAMED_ESCAPES: Final = {10: "n", 13: "r", 9: "t"}
_KEY_SNIPPET: Final = 32


def escape_ascii(text: str, *, limit: int | None = None) -> str:
    """Printable-ASCII rendering of ``text`` without surrounding quotes.

    Backslash and double quote are backslash-escaped; newline, carriage return and tab
    become backslash-n/-r/-t; other controls and DEL become backslash-x plus two hex
    digits; non-ASCII code points become backslash-u plus four (or backslash-U plus
    eight) hex digits. ``limit`` truncates the *source* text and appends ``...``.
    """
    truncated = limit is not None and len(text) > limit
    source = text[:limit] if truncated else text
    out: list[str] = []
    for char in source:
        code = ord(char)
        if char == _BACKSLASH or char == _QUOTE:
            out.append(_BACKSLASH + char)
        elif code in _NAMED_ESCAPES:
            out.append(_BACKSLASH + _NAMED_ESCAPES[code])
        elif code < 32 or code == 127:
            out.append(f"{_BACKSLASH}x{code:02x}")
        elif code > 0xFFFF:
            out.append(f"{_BACKSLASH}U{code:08x}")
        elif code > 127:
            out.append(f"{_BACKSLASH}u{code:04x}")
        else:
            out.append(char)
    if truncated:
        out.append("...")
    return "".join(out)


class BundleError(Exception):
    """A case bundle was rejected; ``code`` is stable, ``message`` never echoes raw data.

    Not a ``ValueError`` (same reasoning as D-043): adapters must not map unrelated
    internal ``ValueError`` faults to "malformed bundle".

    Codes: ``too_large``, ``encoding``, ``json``, ``duplicate_key``, ``invalid_constant``,
    ``schema``, ``version``, ``dialect``, ``too_many_cases``, ``input_too_long``,
    ``non_ascii_input``, ``origin``.
    """

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class Case:
    """One pinned expectation: whether each pattern full-matches ``input``."""

    input: str
    old_accepts: bool
    new_accepts: bool
    origin: str

    def to_dict(self) -> dict[str, object]:
        return {
            "input": self.input,
            "old_accepts": self.old_accepts,
            "new_accepts": self.new_accepts,
            "origin": self.origin,
        }


@dataclass(frozen=True, slots=True)
class Bundle:
    """A validated bundle (only :func:`load_bundle` should construct one from data)."""

    old: str
    new: str
    cases: tuple[Case, ...]
    schema_version: str = SCHEMA_VERSION
    dialect: str = DIALECT

    def to_dict(self) -> dict[str, object]:
        return {
            "schema_version": self.schema_version,
            "dialect": self.dialect,
            "old": self.old,
            "new": self.new,
            "cases": [case.to_dict() for case in self.cases],
        }


@dataclass(frozen=True, slots=True)
class CaseResult:
    """Outcome of re-evaluating one case; ``index`` is zero-based."""

    index: int
    case: Case
    old_actual: bool
    new_actual: bool

    @property
    def matches(self) -> bool:
        return (self.old_actual, self.new_actual) == (self.case.old_accepts, self.case.new_accepts)


@dataclass(frozen=True, slots=True)
class CheckResult:
    """All case outcomes in bundle order."""

    results: tuple[CaseResult, ...]

    @property
    def mismatches(self) -> tuple[CaseResult, ...]:
        return tuple(result for result in self.results if not result.matches)

    @property
    def ok(self) -> bool:
        return not self.mismatches


# --------------------------------------------------------------------------- export


def _minimized(analysis: Analysis) -> tuple[MinimizedDFA, MinimizedDFA]:
    if not isinstance(analysis, Analysis):
        raise TypeError("build_bundle expects an Analysis")
    if analysis.report.status != "COMPLETE":
        raise ValueError("only a COMPLETE analysis can be exported as a case bundle")
    old_min, new_min = analysis.old.minimized, analysis.new.minimized
    if old_min is None or new_min is None:  # pragma: no cover - COMPLETE implies both exist
        raise ValueError("COMPLETE analysis is missing a minimized automaton")
    return old_min, new_min


def oversized_witnesses(analysis: Analysis) -> tuple[str, ...]:
    """Names (``"added"``/``"removed"``) of witnesses too long to store as a case."""
    report = analysis.report
    names: list[str] = []
    for name, direction in (("added", report.added), ("removed", report.removed)):
        if direction.witness is not None and len(direction.witness) > MAX_CASE_INPUT_LENGTH:
            names.append(name)
    return tuple(names)


def _representatives(old_min: MinimizedDFA, new_min: MinimizedDFA) -> Iterator[str]:
    codes = sorted(min(cls) for cls in joint_classes(old_min, new_min))
    alphabet = [chr(code) for code in codes]
    for length in range(MAX_REPRESENTATIVE_LENGTH + 1):
        for combo in itertools.product(alphabet, repeat=length):
            yield "".join(combo)


def build_bundle(analysis: Analysis, *, old: str, new: str) -> dict[str, object]:
    """Bundle dict for a COMPLETE ``analysis`` of ``old`` -> ``new`` (see module docstring).

    ``old``/``new`` must be the pattern texts the analysis was made from (checked by
    re-parsing and comparing ASTs). Raises ``TypeError``/``ValueError`` otherwise.
    """
    if type(old) is not str or type(new) is not str:
        raise TypeError("patterns must be str")
    old_min, new_min = _minimized(analysis)
    try:
        same = parse(old) == analysis.old.ast and parse(new) == analysis.new.ast
    except PatternError:
        same = False
    if not same:
        raise ValueError("old/new do not match the analysed patterns")

    inputs: list[tuple[str, str]] = []
    seen: set[str] = set()
    report = analysis.report
    for origin, direction in ((ORIGIN_ADDED, report.added), (ORIGIN_REMOVED, report.removed)):
        witness = direction.witness
        if witness is None or len(witness) > MAX_CASE_INPUT_LENGTH or witness in seen:
            continue
        seen.add(witness)
        inputs.append((witness, origin))
    added_reps = 0
    for text in _representatives(old_min, new_min):
        if added_reps >= MAX_REPRESENTATIVES:
            break
        if text in seen:
            continue
        seen.add(text)
        inputs.append((text, ORIGIN_REPRESENTATIVE))
        added_reps += 1

    cases = [
        Case(text, accepts(old_min, text), accepts(new_min, text), origin).to_dict()
        for text, origin in inputs[:MAX_CASES]
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "dialect": DIALECT,
        "old": old,
        "new": new,
        "cases": cases,
    }


def dump_bundle(bundle: dict[str, object]) -> str:
    """Deterministic, ASCII-only JSON text (2-space indent, schema key order, final newline)."""
    return json.dumps(bundle, indent=2, ensure_ascii=True, allow_nan=False) + "\n"


# --------------------------------------------------------------------------- import


def _fail(code: str, message: str) -> NoReturn:
    raise BundleError(code, message)


def _no_duplicates(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            _fail(
                "duplicate_key",
                f'duplicate JSON key "{escape_ascii(key, limit=_KEY_SNIPPET)}"',
            )
        result[key] = value
    return result


def _no_constants(name: str) -> NoReturn:
    _fail("invalid_constant", f"JSON constant {escape_ascii(name, limit=16)} is not allowed")


def _finite_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        _fail("invalid_constant", "JSON number overflows to a non-finite value")
    return value


def _exact_keys(value: object, keys: tuple[str, ...], where: str) -> dict[str, object]:
    if type(value) is not dict:
        _fail("schema", f"{where} must be a JSON object")
    missing = [key for key in keys if key not in value]
    extra = sorted(key for key in value if key not in keys)
    if missing:
        _fail("schema", f"{where} is missing key(s): {', '.join(missing)}")
    if extra:
        names = ", ".join(f'"{escape_ascii(key, limit=_KEY_SNIPPET)}"' for key in extra[:5])
        more = f" and {len(extra) - 5} more" if len(extra) > 5 else ""
        _fail("schema", f"{where} has unexpected key(s): {names}{more}")
    return value


def _string(value: object, where: str) -> str:
    if type(value) is not str:
        _fail("schema", f"{where} must be a JSON string")
    return value


def _boolean(value: object, where: str) -> bool:
    if type(value) is not bool:
        _fail("schema", f"{where} must be a JSON boolean (true or false)")
    return value


def _case(value: object, index: int) -> Case:
    where = f"cases[{index}]"
    data = _exact_keys(value, CASE_KEYS, where)
    text = _string(data["input"], f"{where}.input")
    if len(text) > MAX_CASE_INPUT_LENGTH:
        _fail(
            "input_too_long",
            f"{where}.input has {len(text)} characters; the limit is {MAX_CASE_INPUT_LENGTH}",
        )
    for position, char in enumerate(text):
        if ord(char) > 127:
            _fail(
                "non_ascii_input",
                f"{where}.input has non-ASCII character U+{ord(char):04X} at position {position}",
            )
    old_accepts = _boolean(data["old_accepts"], f"{where}.old_accepts")
    new_accepts = _boolean(data["new_accepts"], f"{where}.new_accepts")
    origin = _string(data["origin"], f"{where}.origin")
    if not 1 <= len(origin) <= MAX_ORIGIN_LENGTH or not all(32 <= ord(c) <= 126 for c in origin):
        _fail(
            "origin",
            f"{where}.origin must be 1..{MAX_ORIGIN_LENGTH} printable ASCII characters",
        )
    return Case(text, old_accepts, new_accepts, origin)


def load_bundle(data: bytes | str) -> Bundle:
    """Parse and strictly validate bundle JSON (see module docstring for the rules)."""
    if isinstance(data, str):
        if len(data) > MAX_BUNDLE_BYTES:  # every character needs at least one byte
            _fail("too_large", f"bundle exceeds {MAX_BUNDLE_BYTES} bytes")
        try:
            raw = data.encode("utf-8")
        except UnicodeEncodeError:
            _fail("encoding", "bundle text is not valid Unicode")
    elif isinstance(data, bytes):
        raw = data
    else:
        raise TypeError("load_bundle expects bytes or str")
    if len(raw) > MAX_BUNDLE_BYTES:
        _fail("too_large", f"bundle exceeds {MAX_BUNDLE_BYTES} bytes")
    if raw.startswith(b"\xef\xbb\xbf"):
        _fail("encoding", "bundle must not start with a byte order mark")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        _fail("encoding", f"bundle is not valid UTF-8 (byte offset {exc.start})")
    try:
        value: object = json.loads(
            text,
            object_pairs_hook=_no_duplicates,
            parse_constant=_no_constants,
            parse_float=_finite_float,
        )
    except BundleError:
        raise
    except json.JSONDecodeError as exc:
        _fail("json", f"bundle is not valid JSON (line {exc.lineno}, column {exc.colno})")
    except RecursionError:
        _fail("json", "bundle JSON is nested too deeply")
    except ValueError:
        _fail("json", "bundle JSON contains an unsupported value")

    top = _exact_keys(value, BUNDLE_KEYS, "bundle")
    version = top["schema_version"]
    if type(version) is not str or version != SCHEMA_VERSION:
        _fail("version", f'schema_version must be the string "{SCHEMA_VERSION}"')
    dialect = top["dialect"]
    if type(dialect) is not str or dialect != DIALECT:
        _fail("dialect", f'dialect must be the string "{DIALECT}"')
    old = _string(top["old"], "old")
    new = _string(top["new"], "new")
    cases = top["cases"]
    if type(cases) is not list:
        _fail("schema", "cases must be a JSON array")
    if len(cases) > MAX_CASES:
        _fail("too_many_cases", f"bundle has {len(cases)} cases; the limit is {MAX_CASES}")
    return Bundle(old, new, tuple(_case(item, index) for index, item in enumerate(cases)))


# --------------------------------------------------------------------------- check


def _validate_patterns(old: str, new: str) -> None:
    diagnostics: list[Diagnostic] = []
    for side, pattern in (("old", old), ("new", new)):
        try:
            parse(pattern)
        except PatternError as exc:
            diagnostics.extend(d.with_side(side) for d in exc.diagnostics)
    if diagnostics:
        raise InvalidPatternsError(diagnostics)


def check_bundle(bundle: Bundle, budget: Budget | None = None) -> CheckResult:
    """Compile both patterns under one budget and re-evaluate every case.

    Raises :class:`InvalidPatternsError` (both sides' diagnostics) for invalid patterns and
    ``BudgetExceeded`` when a compile/minimize limit trips (the caller reports a limit,
    never a pass or a mismatch).
    """
    if not isinstance(bundle, Bundle):
        raise TypeError("check_bundle expects a Bundle")
    if budget is None:
        budget = Budget()
    elif not isinstance(budget, Budget):
        raise TypeError("budget must be a Budget")
    _validate_patterns(bundle.old, bundle.new)
    old_min = minimize(compile_pattern(bundle.old, budget, "old").dfa, budget, "old").minimized
    new_min = minimize(compile_pattern(bundle.new, budget, "new").dfa, budget, "new").minimized
    results = tuple(
        CaseResult(index, case, accepts(old_min, case.input), accepts(new_min, case.input))
        for index, case in enumerate(bundle.cases)
    )
    return CheckResult(results)
