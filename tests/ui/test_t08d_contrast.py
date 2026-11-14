"""T08d: WCAG 2.2 contrast audit computed from the real design tokens (no browser needed).

Parses css/tokens.css (light, explicit dark, and the prefers-color-scheme dark block), then checks
every text/background and meaningful non-text pair that css/app.css actually uses. Text and
text-like glyphs need 4.5:1; borders, rings, strokes and focus indicators need 3:1
(WCAG 1.4.3 / 1.4.11 / 2.4.11). Run with ``-s`` to print the ranked ratio table.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "src" / "regex_change" / "static" / "css"
TOKENS = (STATIC / "tokens.css").read_text(encoding="utf-8")

Rgba = tuple[float, float, float, float]


def _decls(block: str) -> dict[str, str]:
    return {
        m.group(1): m.group(2).strip() for m in re.finditer(r"--([\w-]+)\s*:\s*([^;]+);", block)
    }


def _block(selector: str, text: str = TOKENS) -> str:
    """Body of the first rule whose selector is exactly ``selector`` (no nested braces)."""
    m = re.search(re.escape(selector) + r"\s*\{([^{}]*)\}", text)
    assert m, selector
    return m.group(1)


def _color(value: str) -> Rgba:
    value = value.strip()
    if value.startswith("#"):
        h = value[1:]
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), 1.0)
    m = re.fullmatch(r"rgba?\(([^)]*)\)", value)
    assert m, value
    parts = [p.strip() for p in m.group(1).split(",")]
    alpha = float(parts[3]) if len(parts) == 4 else 1.0
    return (float(parts[0]), float(parts[1]), float(parts[2]), alpha)


def _over(top: Rgba, bottom: Rgba) -> Rgba:
    a = top[3]
    return (
        top[0] * a + bottom[0] * (1 - a),
        top[1] * a + bottom[1] * (1 - a),
        top[2] * a + bottom[2] * (1 - a),
        1.0,
    )


def _lin(v: float) -> float:
    v /= 255
    return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4  # sRGB (IEC 61966-2-1)


def _lum(c: Rgba) -> float:
    return 0.2126 * _lin(c[0]) + 0.7152 * _lin(c[1]) + 0.0722 * _lin(c[2])


def ratio(a: Rgba, b: Rgba) -> float:
    x, y = _lum(a), _lum(b)
    return (max(x, y) + 0.05) / (min(x, y) + 0.05)


COLOUR_KEYS = (
    "paper surface ink g1 g2 edge rule hatch hover old new added removed danger focus".split()
)


def themes() -> dict[str, dict[str, Rgba]]:
    light = _decls(_block(":root"))
    dark = _decls(_block(':root[data-theme="dark"]'))
    media = re.search(r"@media \(prefers-color-scheme: dark\)\s*\{(.*)\}\s*$", TOKENS, re.S)
    assert media
    auto_dark = _decls(_block(':root:not([data-theme="light"])', media.group(1)))
    # The two dark blocks must define exactly the same tokens with the same values: a token
    # present in one and missing from the other (a silent fall-back to the light value) fails.
    assert set(auto_dark) == set(dark), (
        "dark token sets differ: only explicit "
        + repr(sorted(set(dark) - set(auto_dark)))
        + ", only auto "
        + repr(sorted(set(auto_dark) - set(dark)))
    )
    assert auto_dark == dark, "prefers-color-scheme dark block drifted from the explicit dark theme"
    assert set(dark) <= set(light), sorted(set(dark) - set(light))
    missing_dark = [k for k in COLOUR_KEYS if k not in dark]
    assert missing_dark == [], (
        f"colour tokens with no dark value (would reuse light): {missing_dark}"
    )
    colour_keys = COLOUR_KEYS
    out = {}
    for name, d in (
        ("light", light),
        ("dark", {**light, **dark}),
        ("auto-dark", {**light, **auto_dark}),
    ):
        out[name] = {k: _color(d[k]) for k in colour_keys}
    return out


# (label, foreground, background, minimum). A background written "hatch/paper" means the
# translucent token composited over that surface; "hover/surface" likewise.
TEXT_PAIRS: list[tuple[str, str, str]] = [
    ("body text on paper", "ink", "paper"),
    ("body text on surface", "ink", "surface"),
    ("muted g1 on paper (lede, notes)", "g1", "paper"),
    ("muted g1 on surface (captions, chip class)", "g1", "surface"),
    ("muted g2 on paper (disabled, tnone)", "g2", "paper"),
    ("muted g2 on surface (counts, placeholder)", "g2", "surface"),
    ("muted g2 on hover/surface (menu result line)", "g2", "hover/surface"),
    ("old label on surface", "old", "surface"),
    ("new label on surface", "new", "surface"),
    ("old label on paper (Trace side head)", "old", "paper"),
    ("new label on paper", "new", "paper"),
    ("added tag on paper", "added", "paper"),
    ("removed tag on paper", "removed", "paper"),
    ("removed count.near on surface", "removed", "surface"),
    ("danger message on surface", "danger", "surface"),
    ("danger message on paper", "danger", "paper"),
    ("PROVEN band: paper on ink", "paper", "ink"),
    ("PROVEN seal: ink on paper", "ink", "paper"),
    ("primary button hover: paper on g1", "paper", "g1"),
    ("INCONCLUSIVE band: ink on hatch/paper", "ink", "hatch/paper"),
    ("INCONCLUSIVE reason chip: ink on paper", "ink", "paper"),
    ("Unknown (tunknown): ink on hatch/surface", "ink", "hatch/surface"),
    ("Unknown glyph: ink on paper", "ink", "paper"),
    ("stale band: ink on surface", "ink", "surface"),
    ("hover rows: ink on hover/surface", "ink", "hover/surface"),
    ("hover tab/menu: ink on hover/paper", "ink", "hover/paper"),
    ("toast text: paper on ink", "paper", "ink"),
    ("segmented pressed: paper on ink", "paper", "ink"),
    ("graph label/number: ink on surface", "ink", "surface"),
    ("graph tag: g1 on surface", "g1", "surface"),
]

# Non-text: UI component boundaries, state indicators, graph strokes, focus (3:1).
NONTEXT_PAIRS: list[tuple[str, str, str]] = [
    ("focus ring on paper", "focus", "paper"),
    ("focus ring on surface", "focus", "surface"),
    ("toast focus ring: paper on ink", "paper", "ink"),
    ("control border (edge) on paper", "edge", "paper"),
    ("control border (edge) on surface", "edge", "surface"),
    ("old graph stroke/sheet rule on surface", "old", "surface"),
    ("new graph stroke/sheet rule on surface", "new", "surface"),
    ("old stroke on paper", "old", "paper"),
    ("new stroke on paper", "new", "paper"),
    ("added border on paper", "added", "paper"),
    ("removed border on paper", "removed", "paper"),
    ("danger border on paper", "danger", "paper"),
    ("danger border on surface", "danger", "surface"),
    ("Unknown/INCONCLUSIVE dashed ink border on hatch/paper", "ink", "hatch/paper"),
    ("graph halo (ink) on surface", "ink", "surface"),
    ("progress bar fill (ink) on surface", "ink", "surface"),
    ("input underline (edge) on surface", "edge", "surface"),
    ("old stroke at dead-state dim 0.8 on surface", "old@0.8", "surface"),
    ("new stroke at dead-state dim 0.8 on surface", "new@0.8", "surface"),
]

# Dimmed (opacity 0.8) graph text is text: it needs 4.5:1.
DIM_TEXT_PAIRS: list[tuple[str, str, str]] = [
    ("dead-state number (ink@0.8) on surface", "ink@0.8", "surface"),
    ("dead-state tag (g1@0.8) on surface", "g1@0.8", "surface"),
]


def _resolve(spec: str, t: dict[str, Rgba], backdrop: Rgba | None = None) -> Rgba:
    if "/" in spec:
        top, under = spec.split("/")
        return _over(t[top], t[under])
    if "@" in spec:
        name, alpha = spec.split("@")
        c = t[name]
        base = backdrop if backdrop is not None else t["surface"]
        return _over((c[0], c[1], c[2], float(alpha)), base)
    return t[spec]


def measure(theme: str) -> list[tuple[float, float, str, str]]:
    t = themes()[theme]
    rows = []
    for need, pairs in ((4.5, TEXT_PAIRS + DIM_TEXT_PAIRS), (3.0, NONTEXT_PAIRS)):
        for label, fg, bg in pairs:
            b = _resolve(bg, t)
            f = _resolve(fg, t, b)
            rows.append((ratio(f, b), need, label, theme))
    return rows


def test_dark_block_in_media_query_matches_explicit_dark() -> None:
    themes()  # asserts equality internally


@pytest.mark.parametrize("theme", ["light", "dark", "auto-dark"])
def test_every_used_pair_meets_wcag_aa(theme: str) -> None:
    rows = measure(theme)
    failures = [f"{label}: {r:.2f} < {need}" for r, need, label, _ in rows if r < need]
    assert failures == [], failures


def test_status_chips_remain_distinct_by_more_than_colour() -> None:
    """PROVEN (solid fill + solid border), INCONCLUSIVE (dashed + hatch), Unknown (dashed +
    hatch + ?-glyph) must differ in text/border style, not only in token colour. The CSS must
    keep those non-colour cues."""
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert re.search(r"\.band\.proved\s*\{[^}]*background:\s*var\(--ink\)", css)
    assert re.search(r"\.band\.unproven\s*\{[^}]*dashed", css)
    assert re.search(r"\.band\.stale\s*\{[^}]*dotted", css)
    assert re.search(r"\.none\.unknown\s*\{[^}]*dashed", css)


def test_input_underline_uses_the_3_to_1_edge_token_not_the_decorative_rule() -> None:
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    m = re.search(r"\.sheet input\s*\{[^}]*border-bottom:\s*1px solid var\(--(\w+)\)", css)
    assert m
    assert m.group(1) == "edge"


_COLOUR_PROPS = re.compile(
    r"^(color|background(-color|-image)?|border(-(top|right|bottom|left))?(-color)?|outline(-color)?"
    r"|fill|stroke|caret-color|accent-color|text-decoration(-color)?)$"
)

# Colour tokens that app.css paints with but no TEXT/NONTEXT pair measures, with the reason.
# `rule` is the hairline divider (decorative, 1.4.11 exempts purely decorative lines); a new
# entry here needs the same justification, so the set is asserted exactly.
UNPAIRED_COLOUR_TOKENS = {"rule"}


def _css_colour_token_uses() -> tuple[set[str], set[str]]:
    """(tokens used in colour-bearing properties, local custom properties app.css defines)."""
    css = re.sub(r"/\*.*?\*/", "", (STATIC / "app.css").read_text(encoding="utf-8"), flags=re.S)
    used: set[str] = set()
    local: set[str] = set()
    for m in re.finditer(r"([\w-]+)\s*:\s*([^;{}]+)", css):
        prop, value = m.group(1), m.group(2)
        if prop.startswith("--"):
            local.add(prop[2:])
        elif _COLOUR_PROPS.match(prop):
            used.update(re.findall(r"var\(--([\w-]+)", value))
    return used, local


def test_every_colour_token_painted_by_app_css_is_audited() -> None:
    used, local = _css_colour_token_uses()
    assert {"ink", "paper", "edge", "focus"} <= used, used  # the parser really found the uses
    unknown = used - set(COLOUR_KEYS) - local
    assert unknown == set(), (
        f"app.css paints with tokens the audit does not know: {sorted(unknown)}"
    )
    # local aliases (--c) may only point at audited tokens
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    for m in re.finditer(r"--(\w+)\s*:\s*var\(--([\w-]+)\)", css):
        assert m.group(2) in COLOUR_KEYS or m.group(2) in local, m.group(0)
    # the pair tables name only real tokens, and every painted token is measured or excused
    paired: set[str] = set()
    for _label, fg, bg in TEXT_PAIRS + NONTEXT_PAIRS + DIM_TEXT_PAIRS:
        for spec in (fg, bg):
            paired.update(re.findall(r"[a-z][a-z0-9]*", spec))  # "hatch/paper", "old@0.8"
    assert paired <= set(COLOUR_KEYS), sorted(paired - set(COLOUR_KEYS))
    painted_unpaired = (used & set(COLOUR_KEYS)) - paired
    assert painted_unpaired == UNPAIRED_COLOUR_TOKENS, sorted(painted_unpaired)


def test_forced_colors_block_present() -> None:
    css = (STATIC / "app.css").read_text(encoding="utf-8")
    assert "@media (forced-colors: active)" in css


def test_print_table(capsys: pytest.CaptureFixture[str]) -> None:
    rows = [r for th in ("light", "dark") for r in measure(th)]
    rows.sort(key=lambda r: r[0] - r[1])
    with capsys.disabled():
        print("\nWorst 10 contrast pairs (ratio, required, pair, theme):")
        for r, need, label, theme in rows[:10]:
            print(f"  {r:6.2f}  need {need}  {label}  [{theme}]")
    assert len(rows) > 40
