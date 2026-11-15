"""Release-check (ISS-006/ISS-009): hostile graph labels render as text in the Automata tab.

Black box in real Chrome against a real ``serve`` process. The oracle is POST /api/compare:
for ``<b>&"'`` vs ``["&'<>]+`` the engine really produces edge labels that contain the HTML
metacharacters < > & " ' (single characters, ``any except <`` and the class ``["&'<>]``).
Every label must appear literally in the drawn graph and in the transition table, and no
element may be created from label text.
"""

from __future__ import annotations

from typing import Any

from test_t08c_automata import PANEL, STAGES, open_automata, pick, view_btn

HOSTILE = ("<b>&\"'", "[<>&\"']+")
META = set("<>&\"'")


def _labels(graph: dict[str, Any]) -> set[str]:
    return {str(e["label"]) for e in graph["edges"] if e["label"] != "epsilon"}


def _no_element_from_label_text(ui: Any) -> None:
    # A <b> element would only exist if label or pattern text had been parsed as HTML.
    assert ui.page.locator("b").count() == 0
    assert ui.page.locator(PANEL + " foreignObject, " + PANEL + " script").count() == 0
    assert ui.probe.page_errors == []
    assert [m for m in ui.probe.console if m[0] == "error"] == []


def test_hostile_labels_are_drawn_literally_in_graph_and_table(ui: Any) -> None:
    report = open_automata(ui, *HOSTILE)
    seen_meta: set[str] = set()
    for side in ("old", "new"):
        for stage in STAGES:
            graph = report["graphs"][side][stage]
            labels = _labels(graph)
            seen_meta |= {ch for label in labels for ch in label if ch in META}
            pick(ui, side, stage)
            drawn = "\n".join(ui.page.locator(PANEL + " svg .glabel").all_text_contents())
            for label in labels:
                assert label in drawn, (side, stage, label)
            view_btn(ui).click()
            table = str(ui.page.locator(PANEL + " table").first.inner_text())
            for label in labels:
                assert label in table, (side, stage, label)
            view_btn(ui).click()
            _no_element_from_label_text(ui)
    # Guard against a vacuous pass: the engine really produced every metacharacter.
    assert seen_meta == META


# Labels an HTML parser would NOT treat as text: "[<b]" would open a <b> element and "[&lt]"
# would decode to "[<]". Only a text sink keeps them byte for byte.
MARKUP = ("[<b]x", "[&lt]x")
MARKUP_LABELS = {"old": "[<b]", "new": "[&lt]"}
LEAF_CHILDREN = (
    "sel => Array.from(document.querySelectorAll(sel)).map(e => e.childElementCount)"
    ".reduce((a, b) => a + b, 0)"
)


def test_markup_like_labels_stay_text_in_graph_title_and_table(ui: Any) -> None:
    report = open_automata(ui, *MARKUP)
    for side, expected in MARKUP_LABELS.items():
        for stage in STAGES:
            assert expected in _labels(report["graphs"][side][stage])  # oracle, not vacuous
            pick(ui, side, stage)
            texts = ui.page.locator(PANEL + " svg .glabel").all_text_contents()
            assert expected in texts, (side, stage, texts)
            titles = "\n".join(ui.page.locator(PANEL + " svg g > title").all_text_contents())
            assert f" on {expected}" in titles, (side, stage)
            assert ui.page.evaluate(LEAF_CHILDREN, PANEL + " svg .glabel") == 0
            view_btn(ui).click()
            table = str(ui.page.locator(PANEL + " table").first.inner_text())
            assert expected in table, (side, stage)
            assert ui.page.locator(PANEL + " table code.tch").count() > 0
            assert ui.page.evaluate(LEAF_CHILDREN, PANEL + " table code.tch") == 0
            view_btn(ui).click()
            _no_element_from_label_text(ui)
