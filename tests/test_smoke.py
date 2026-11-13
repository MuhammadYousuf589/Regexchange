"""T01 smoke tests: packaging, version and the no-regex/automata-library rule (CLAUDE.md)."""

from __future__ import annotations

import ast
import importlib
from pathlib import Path

import pytest

import regex_change

PACKAGE_DIR = Path(regex_change.__file__).resolve().parent

# Top-level module names production code must never import. Python ``re`` (and its
# private engine modules) is only allowed as an independent test oracle. ``fnmatch``
# translates globs into ``re`` patterns; parser generators would replace the own parser.
FORBIDDEN_TOP_LEVEL = frozenset(
    {
        # Python regex engine and its internals
        "re",
        "sre_compile",
        "sre_parse",
        "sre_constants",
        "_sre",
        "fnmatch",
        # third-party regex engines and bindings
        "regex",
        "re2",
        "pyre2",
        "pcre",
        "pcre2",
        "hyperscan",
        # automata libraries
        "automata",  # automata-lib
        "greenery",
        "interegular",
        "pyformlang",
        "FAdo",
        "pynini",
        "exrex",
        # parser generators / combinators
        "lark",
        "ply",
        "parsimonious",
        "pyparsing",
    }
)

SYS_MODULES_ACCESS = "sys.modules[...]"

_DYNAMIC_IMPORTERS = frozenset({"__import__", "import_module"})


def _top_level(name: str) -> str:
    return name.split(".", 1)[0]


def _is_forbidden(name: str) -> bool:
    return _top_level(name) in FORBIDDEN_TOP_LEVEL


def _module_name_argument(call: ast.Call) -> str | None:
    """Return the literal module name passed positionally or as ``name=``, if any."""
    candidates: list[ast.expr] = list(call.args[:1])
    candidates.extend(kw.value for kw in call.keywords if kw.arg == "name")
    for expr in candidates:
        if isinstance(expr, ast.Constant) and isinstance(expr.value, str):
            return expr.value
    return None


class _ImportScanner(ast.NodeVisitor):
    def __init__(self) -> None:
        self.found: list[str] = []
        self.importer_aliases: set[str] = set(_DYNAMIC_IMPORTERS)
        self.sys_aliases: set[str] = {"sys"}
        self.modules_aliases: set[str] = set()

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if _is_forbidden(alias.name):
                self.found.append(alias.name)
            if alias.name == "sys":
                self.sys_aliases.add(alias.asname or "sys")
        self.generic_visit(node)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and node.module:
            if _is_forbidden(node.module):
                self.found.append(node.module)
            for alias in node.names:
                bound = alias.asname or alias.name
                if node.module in {"importlib", "builtins"} and alias.name in _DYNAMIC_IMPORTERS:
                    self.importer_aliases.add(bound)
                if node.module == "sys" and alias.name == "modules":
                    self.modules_aliases.add(bound)
        self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name):
            is_importer = func.id in self.importer_aliases
        elif isinstance(func, ast.Attribute):
            is_importer = func.attr in _DYNAMIC_IMPORTERS
        else:
            is_importer = False
        if is_importer:
            name = _module_name_argument(node)
            if name is not None and _is_forbidden(name):
                self.found.append(name)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        value = node.value
        if (
            isinstance(value, ast.Attribute)
            and value.attr == "modules"
            and isinstance(value.value, ast.Name)
            and value.value.id in self.sys_aliases
        ) or (isinstance(value, ast.Name) and value.id in self.modules_aliases):
            self.found.append(SYS_MODULES_ACCESS)
        self.generic_visit(node)


def forbidden_imports(source: str, filename: str = "<string>") -> list[str]:
    """Return forbidden imports in ``source``: static, literal dynamic and sys.modules[...]."""
    scanner = _ImportScanner()
    scanner.visit(ast.parse(source, filename=filename))
    return scanner.found


def _production_files() -> list[Path]:
    return sorted(PACKAGE_DIR.rglob("*.py"))


def test_package_imports() -> None:
    module = importlib.import_module("regex_change")
    assert module is regex_change
    assert "__version__" in module.__all__


def test_version_string_format() -> None:
    version = regex_change.__version__
    assert isinstance(version, str)
    parts = version.split(".")
    assert len(parts) == 3
    assert all(p.isdigit() and (p == "0" or not p.startswith("0")) for p in parts)
    assert version == "0.1.0"


def test_package_ships_py_typed_marker() -> None:
    assert (PACKAGE_DIR / "py.typed").is_file()


def test_scan_covers_production_sources() -> None:
    files = _production_files()
    assert PACKAGE_DIR / "__init__.py" in files


@pytest.mark.parametrize(
    "path", _production_files(), ids=lambda p: p.relative_to(PACKAGE_DIR).as_posix()
)
def test_production_code_does_not_import_regex_or_automata_libraries(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    assert forbidden_imports(source, filename=str(path)) == []


@pytest.mark.parametrize("module", sorted(FORBIDDEN_TOP_LEVEL))
def test_scanner_detects_every_forbidden_module(module: str) -> None:
    assert forbidden_imports(f"import {module}") == [module]
    assert forbidden_imports(f"from {module} import thing") == [module]
    dynamic = f"import importlib\nimportlib.import_module({module!r})"
    assert forbidden_imports(dynamic) == [module]


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("import re", ["re"]),
        ("import re as r", ["re"]),
        ("import os, regex", ["regex"]),
        ("from re import fullmatch", ["re"]),
        ("import sre_parse", ["sre_parse"]),
        ("from automata.fa.dfa import DFA", ["automata.fa.dfa"]),
        ("import greenery", ["greenery"]),
        ("import pyformlang.regular_expression", ["pyformlang.regular_expression"]),
        ("from fnmatch import translate", ["fnmatch"]),
        ("from lark import Lark", ["lark"]),
        ("import ply.lex", ["ply.lex"]),
        ("def f():\n    import re\n", ["re"]),
        # dynamic imports: positional and keyword
        ("__import__('re')", ["re"]),
        ("__import__(name='re2')", ["re2"]),
        ("import builtins\nbuiltins.__import__('pcre')", ["pcre"]),
        ("import importlib\nimportlib.import_module('regex')", ["regex"]),
        ("import importlib\nimportlib.import_module(name='hyperscan')", ["hyperscan"]),
        ("import importlib as il\nil.import_module('pcre2')", ["pcre2"]),
        ("from importlib import import_module\nimport_module('pyre2')", ["pyre2"]),
        ("from importlib import import_module as im\nim('parsimonious')", ["parsimonious"]),
        ("from importlib import import_module as im\nim(name='pyparsing')", ["pyparsing"]),
        ("from builtins import __import__ as imp\nimp('re')", ["re"]),
        # sys.modules subscripts
        ("import sys\nsys.modules['re']", [SYS_MODULES_ACCESS]),
        ("import sys\nm = sys.modules[name]", [SYS_MODULES_ACCESS]),
        ("import sys as s\ns.modules['x'] = None", [SYS_MODULES_ACCESS]),
        ("from sys import modules\nmodules['re']", [SYS_MODULES_ACCESS]),
        ("from sys import modules as mods\ndel mods['x']", [SYS_MODULES_ACCESS]),
    ],
)
def test_scanner_detects_forbidden_imports(source: str, expected: list[str]) -> None:
    assert forbidden_imports(source) == expected


@pytest.mark.parametrize(
    "source",
    [
        "import os",
        "from . import re",
        "from .re import thing",
        "from .lark import thing",
        "import regex_change",
        "import reprlib",
        "import lark_helpers",
        "x = 're'",
        "# import re",
        # dynamic imports of allowed or non-literal names
        "import importlib\nimportlib.import_module('json')",
        "import importlib\nimportlib.import_module(name='json')",
        "from importlib import import_module as im\nim('os')",
        "import importlib\nimportlib.import_module(module_name)",
        "import importlib\nimportlib.import_module('.re', package='pkg')",
        "__import__('typing')",
        # unrelated `modules` subscripts and non-subscript sys.modules use
        "import sys\nprint(len(sys.modules))",
        "import sys\n'x' in sys.modules",
        "modules = {}\nmodules['re']",
        "class C:\n    modules = {}\nC.modules['re']",
        "other.modules['re']",
    ],
)
def test_scanner_allows_non_forbidden_imports(source: str) -> None:
    assert forbidden_imports(source) == []
