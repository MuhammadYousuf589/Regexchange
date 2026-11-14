"""Static cross-check between the CSS and the class names the page emits.

A broken comment once left the tab bar unstyled while every other test passed, so this pins:
the stylesheet's comments and braces are balanced, every class that index.html or a JS module
can emit has a CSS rule, and no CSS class is orphaned.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STATIC = ROOT / "src" / "regex_change" / "static"
CSS_FILES = [STATIC / "css" / "app.css", STATIC / "css" / "tokens.css"]

# Classes that carry tabs, band, chips and rows: each must be emitted and styled.
ESSENTIAL = {
    "tabs", "tab", "panel", "band", "proved", "unproven", "stale", "stale-note", "seal",
    "relglyph", "chip", "blank", "wrow", "added", "removed", "none", "unknown",
    "wact", "rawwarn", "menu", "mi", "toast", "toasts", "dhead", "dbody", "key", "btn",
    "primary", "quiet", "tside", "tverdict", "tacc", "trej", "tinc", "tsum", "tstrip", "tscroll",
    "tfinal", "tdead", "tstart",
}  # fmt: skip

CLASS_EXPRESSION = re.compile(r"class:\s*((?:'[^']*'|[\w.]+|\s*\+\s*|\([^()]*\))+)")
LITERAL = re.compile(r"'([^']*)'")
BAND_STATE = re.compile(r"cls:\s*([^,\n]+)")
CLASS_LIST = re.compile(r"classList\.(?:add|toggle|remove)\('([^']+)'")
BUTTON_EXTRA = re.compile(r"button\('[^']*',\s*[\w.]+,\s*'([a-z][\w-]*)'\)")
ROW_KIND = re.compile(r"\brow\('([a-z]+)',")  # 'wrow ' + kind
CONCAT_PREFIX = re.compile(r"'(btn|wrow|band|tside) '\s*\+")
# `const NAME_CLASS = { key: 'a b', ... }` lookup tables (trace view): every literal is emitted.
CLASS_TABLE = re.compile(r"\b[A-Z_]*CLASS\s*=\s*\{([^}]*)\}")


def css_text() -> str:
    return "\n".join(path.read_text(encoding="utf-8") for path in CSS_FILES)


def css_classes() -> set[str]:
    text = re.sub(r"/\*.*?\*/", "", css_text(), flags=re.DOTALL)
    return set(re.findall(r"\.([A-Za-z_][\w-]*)", text))


def emitted_classes() -> set[str]:
    found: set[str] = set()
    index = (STATIC / "index.html").read_text(encoding="utf-8")
    for match in re.finditer(r'class="([^"]+)"', index):
        found |= set(match.group(1).split())
    for path in STATIC.rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        for match in CLASS_EXPRESSION.finditer(text):
            for literal in LITERAL.findall(match.group(1)):
                found |= set(literal.split())
        for match in BAND_STATE.finditer(text):
            for literal in LITERAL.findall(match.group(1)):
                found |= set(literal.split())
        found |= set(CLASS_LIST.findall(text))
        found |= set(BUTTON_EXTRA.findall(text))
        found |= set(ROW_KIND.findall(text))
        found |= set(CONCAT_PREFIX.findall(text))
        for table in CLASS_TABLE.findall(text):
            for literal in LITERAL.findall(table):
                found |= set(literal.split())
    return found


def test_stylesheet_comments_and_braces_are_balanced() -> None:
    for path in CSS_FILES:
        text = path.read_text(encoding="utf-8")
        assert text.count("/*") == text.count("*/"), f"{path.name}: unterminated comment"
        depth = 0
        for char in re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL):
            depth += (char == "{") - (char == "}")
            assert depth >= 0, f"{path.name}: unbalanced braces"
        assert depth == 0, f"{path.name}: unbalanced braces"


def test_every_emitted_class_has_a_css_rule() -> None:
    missing = emitted_classes() - css_classes()
    assert not missing, f"classes emitted by the page but missing from the CSS: {sorted(missing)}"


def test_no_css_class_is_orphaned() -> None:
    orphans = css_classes() - emitted_classes()
    assert not orphans, f"CSS classes that nothing emits: {sorted(orphans)}"


def test_essential_classes_are_emitted_and_styled() -> None:
    assert ESSENTIAL <= emitted_classes(), sorted(ESSENTIAL - emitted_classes())
    assert ESSENTIAL <= css_classes(), sorted(ESSENTIAL - css_classes())


def test_trace_verdicts_are_three_distinct_styles_not_colour_alone() -> None:
    """accepted (filled), rejected (outlined) and inconclusive (dashed) must not look alike."""
    css = css_text()
    rules = {
        name: re.search(rf"\.tverdict\.{name}\s*\{{([^}}]*)\}}", css)
        for name in ("tacc", "trej", "tinc")
    }
    bodies = {}
    for name, match in rules.items():
        assert match is not None, name
        bodies[name] = match.group(1)
    assert len(set(bodies.values())) == 3
    assert "dashed" in bodies["tinc"]
    assert "repeating-linear-gradient" in bodies["tinc"]  # hatched like the INCONCLUSIVE band
    assert "dashed" not in bodies["trej"]
    assert "dashed" not in bodies["tacc"]
    assert "background: var(--ink)" in bodies["tacc"]
    assert "background" not in bodies["trej"]


def test_trace_tables_scroll_inside_their_region() -> None:
    css = css_text()
    region = re.search(r"\.tscroll\s*\{([^}]*)\}", css)
    assert region is not None
    assert "overflow: auto" in region.group(1)
    assert "max-height" in region.group(1)
    side = re.search(r"\.tside\s*\{([^}]*)\}", css)
    assert side is not None
    assert "min-width: 0" in side.group(1)  # lets the grid cell shrink so the table scrolls


def test_attribute_state_rules_exist() -> None:
    css = css_text()
    for selector in (
        '.tab[aria-selected="true"]',
        '.btn[aria-disabled="true"]',
        '.tab[aria-disabled="true"]',
        ":focus-visible",
        "prefers-reduced-motion",
        "max-width: 719px",
    ):
        assert selector in css, selector
    # data-when variants and stale notes rely on `hidden` winning over display rules
    assert re.search(r"\[hidden\]\s*\{\s*display:\s*none\s*!important", css)
    tab_rule = re.search(r"\.tab\s*\{([^}]*)\}", css)
    assert tab_rule is not None
    assert "min-height: 44px" in tab_rule.group(1)
    assert "2px solid transparent" in tab_rule.group(1)
