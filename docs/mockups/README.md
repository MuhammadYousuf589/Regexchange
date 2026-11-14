# regex-change workspace mock (design milestone M1)

A clickable, single-file mockup of the main workspace, "Tracing paper" direction A from
`docs/UI_UX_BLUEPRINT.md` sections 3-8. It is a design reference and the seed for T08. It is
not part of the product and is not shipped in the wheel.

## How to open

Double-click `workspace.html`, or open it from any browser with File > Open. No server, no
build step, no network. System fonts only.

## What is simulated

There is no regex engine and no analysis in the page. A small fixture table labelled `MOCK DATA`
in the script drives everything. Field names mirror `ComparisonReport` in `docs/architecture/API.md`.

Fidelity: scenarios 1-4 and 6 are copied from real output of
`python -m regex_change compare --old A --new B --json` (status, relation, witnesses, `complete`
flags, per-stage state counts, visited pairs, reason text, and the graphs of scenario 1). Scenario 5
is an illustrative report shape. Trace state strips are always illustrative (labelled as such in the
Trace tab); a real trace comes from the trace endpoint.

| # | Examples menu entry | Result | Data |
|---|---|---|---|
| 1 | `a\|b` vs `[ab]` | COMPLETE, Equivalent, both directions "None, proved"; NFA/DFA/Minimized graphs | real |
| 2 | `\d+` vs `\d*` | COMPLETE, Expanded, added witness is the empty string chip | real |
| 3 | `a{1,3}` vs `a{2,3}` | COMPLETE, Narrowed, removed witness `a` | real |
| 4 | `[ab]*a[ab]{11}` vs `[ab]*a[ab]{12}` | INCONCLUSIVE, reason verbatim from the engine (DFA budget 2000 exhausted compiling the old pattern), both directions Unknown, no witness, metrics "not built" (only old NFA = 28) | real |
| 5 | `[ab]*` vs `[abc]*` (badge "illustrative") | INCONCLUSIVE, added shows a solid chip `c` labelled "shortest example, verified, overall result inconclusive", removed Unknown | illustrative: the server can build this shape (one proved witness, other side Unknown), no real pair has been reproduced |
| 6 | `a\|b` vs `b\|c` | COMPLETE, Changed, added `c`, removed `a` | real |

Also in the menu: `(?=a)` shows the 422 view (outlined field, wavy underline, plain-English message,
input kept, shape of the diagnostic is illustrative), and "Busy server (429)" shows a toast with Retry.
Any other typed pair shows "This mock does not know that pair", never a verdict. Any text containing
`(?=` shows the 422 view. Export buttons only show a toast; no file is written.

Scenario 5 shape: the added direction is `complete:true` with a proved witness and the removed
direction is `complete:false` with no witness (Unknown). The server cannot build a witness with
`complete:false`, so that combination is never shown. The chip is solid (the witness itself is
verified) and labelled "shortest example, verified, overall result inconclusive".

## Semantics to review

Proved, could-not-prove and verified-but-inconclusive evidence differ by shape and words, not colour alone.

- Proved: solid filled band, check glyph, word "Proved".
- Could not prove: dashed outline, hatched band, `?` glyph, reason line.
- Witness inside an INCONCLUSIVE report: solid chip labelled "shortest example, verified, overall
  result inconclusive"; the band stays dashed and hatched and the other direction says Unknown.
- "None, proved" (check mark) versus "Unknown" (dashed, hatched, `?`).
- Empty string is the chip with angle brackets around "empty string", distinct from None.
- Added uses `+`, removed uses the minus sign. Relations: Equivalent `=`, Expanded up-triangle,
  Narrowed down-triangle, Changed diamond; all five are demonstrated by scenarios 1-6.

## Notes for T08

- DOM is built only with `textContent` / `createElement(NS)` / `Node.append`; no `innerHTML`,
  no inline event attributes, no network URLs. The SVG namespace is read from the inline mark
  to keep the file free of URL strings.
- A few elements use `style.cssText` (bar widths). This is CSSOM, allowed under a strict CSP.
  The mock's own `<style>` and `<script>` are inline, so the real app's CSP needs the split
  into `app.css` / `app.js` from blueprint section 9.
- Theme is stored in `localStorage` key `rc-mock-theme` (blueprint decision D-D).
- The overlay on verdict is a registered 4px offset sheet edge (box-shadow, same radius), static,
  with only a short transition that reduced-motion removes.
- Verified by script only: HTML tag balance, unique ids, JS syntax (`node --check`), forbidden
  string grep. Not verified: visual rendering, real browser behaviour, screen-reader output,
  measured contrast (token pairs were chosen by hand to target 4.5:1 / 3:1).
