# UI/UX and Product Blueprint v0.1 — PROPOSED, approval required

Scope: task T08 (FR-009, FR-012, NFR-006) of the approved SRS, plus the polish work around it.
Nothing here changes approved semantics, the dialect, or the architecture. Items that would
change an approved contract are listed under "Decisions" and are not assumed.

## 1. Product vision

regex-change answers one question a developer has when editing a regular expression:
**"What did my edit actually change?"** It proves whether the new pattern matches the same,
more, or fewer strings than the old one, and gives the shortest concrete example of each
difference. It is a local, offline, single-user tool (ASCII full-match dialect, not PCRE).

Differentiator: it gives a proof, or an honest INCONCLUSIVE, backed by its own automata code,
rather than a sample-based guess. The interface must make that honesty visible.

Users: one local developer role. No accounts, roles, database or hosting (SRS "Users and scope").

## 2. State of the project (verified from the repository, 2026-11-14)

| Area | State |
|---|---|
| Core (lexer, parser, NFA, DFA, minimize, trace, product BFS, report, cases) | Done, committed, T01-T06, 100% core coverage |
| CLI: compare, trace, export, check-cases | Done, committed |
| T07 HTTP API, worker process, `serve` | Implemented, uncommitted, not independently reviewed |
| T08 Web UI | Implemented since this snapshot (T08a-T08e, see the status table below); this row is the original pre-T08 state |
| T09 Release validation (CI matrix, clean install, browser journey, benchmark) | Not started |
| Open issues relevant to UI | ISS-006, ISS-009 (UI safety/accessibility), ISS-014 (extra HTTP codes not in approved API.md) |

Existing data the UI can use (already in `ComparisonReport`): status, relation, two witnesses
with completeness flags, per-side NFA/DFA/minimized counts, visited pairs, diagnostics with
zero-based spans, and bounded graph JSON (nfa/dfa/minimized per side, `omitted` + `reason`).

## 3. Experience concept: "Tracing paper"

A regex edit is a revision of a drawing. The UI treats the old pattern and the new pattern as
two overlaid sheets. The verdict is what shows when you lift one sheet off the other.

Principles
1. One canvas, one question. The whole product is a single workspace, not a dashboard.
2. Proof before decoration. Every colour and animation carries meaning (old / new / added / removed).
3. Honest states. COMPLETE, INCONCLUSIVE and invalid input look clearly different, never by colour alone.
4. Keyboard first. A developer can do the whole journey without a mouse.
5. Nothing leaves the machine. No network fonts, no analytics, no CDN.

## 4. Screen inventory and hierarchy

It is deliberately one page with panels and a few overlays. No router and no framework.

```
Workspace (/)
├─ Header bar: product mark · dialect badge (ascii-fullmatch-v1, opens Dialect sheet) · theme toggle · help
├─ Input stage: OLD field | NEW field (monospace, live syntax diagnostics, char counters /256)
│                 [Compare]  (Ctrl/Cmd+Enter)   [Swap]   [Examples ▾]
├─ Verdict band: relation (Equivalent / Expanded / Narrowed / Changed / Inconclusive) + one-sentence meaning
├─ Evidence tabs
│   ├─ Differences: Added witness · Removed witness (copy, "" shown as ⟨empty string⟩) → "Trace this"
│   ├─ Trace: input box + per-prefix state strip for old and new, final accept/reject
│   ├─ Automata: old | new, switch NFA / DFA / Minimized; transition-table fallback
│   └─ Metrics: states per stage, visited pairs, limits used
├─ Export bar: Download report JSON · Download regression cases · (disabled with reason when INCONCLUSIVE)
└─ Overlays: Dialect & limits sheet · Error/diagnostic detail · Keyboard shortcuts
```

Empty state (first open): two empty fields, a one-line explanation, and three clickable
examples (`a|b` vs `[ab]`; `\d+` vs `\d*`; a deliberately large one that ends INCONCLUSIVE).

## 5. Key journeys

1. **Check an edit (primary).** Open → paste old and new → diagnostics update as they type
   (debounced call to the API only on explicit Compare; diagnostics come from the response) →
   Compare → loading state with Cancel-not-needed (server enforces 5 s) → Verdict band animates
   in → read witnesses → "Trace this" jumps to Trace tab prefilled with the witness.
2. **Fix invalid syntax.** Compare → 422 → the offending field is outlined, the span is
   underlined in the field, message is plain English, typed input is preserved (SRS workflow).
3. **Inconclusive.** Verdict band says "Could not prove" with the reason (limit hit), partial
   witnesses are shown labelled "verified, but search incomplete"; export-cases disabled with explanation.
4. **Inspect automata.** Automata tab → graph; if `omitted`, show the reason and the transition table.
5. **Keep a regression suite.** Export cases → file download → later `check-cases` in CLI.
6. **Busy / timeout.** 429 → "Another comparison is running, retry"; timeout → INCONCLUSIVE view.

## 6. Wireframes (low fidelity)

Workspace, after a comparison:
```
┌──────────────────────────────────────────────────────────────────────────┐
│ ◧ regex-change            [ascii-fullmatch-v1 ⓘ]              ◐   ?      │
├──────────────────────────────────────────────────────────────────────────┤
│  OLD  ┌───────────────────────────┐   NEW ┌───────────────────────────┐  │
│       │ \d+                       │       │ \d*                       │  │
│       └───────────────────────────┘       └───────────────────────────┘  │
│       3/256                                3/256       [⇄ Swap] [Compare]│
├──────────────────────────────────────────────────────────────────────────┤
│  ▲ EXPANDED   The new pattern accepts everything the old one did, and more│
├──────────────────────────────────────────────────────────────────────────┤
│  Differences │ Trace │ Automata │ Metrics                                │
│  + Added    ⟨empty string⟩   [copy] [trace this]                         │
│  − Removed  none — proved empty                                          │
├──────────────────────────────────────────────────────────────────────────┤
│  [Download report]  [Download cases]                                     │
└──────────────────────────────────────────────────────────────────────────┘
```
Narrow screens (<720 px): fields stack, tabs become a segmented control, graph becomes horizontally scrollable with the table as default.

Automata tab: two graph canvases side by side, state circles (double ring = accepting, arrow = start,
sink drawn dimmed), edge labels collapsed to character-class text from the report; under each a
"Show as table" toggle.

## 7. Visual directions

**A. Tracing paper (recommended).** Warm off-white paper, near-black ink, graphite grey UI chrome.
Two inks carry meaning: indigo = old, vermilion = new; added = green-teal, removed = amber-red,
always paired with a glyph (+ / −) and a word. Dark theme = blueprint-dark slate with the same
semantic hues. Type: system UI font for chrome, system monospace for patterns and witnesses,
tabular numerals for metrics. Thin 1 px rules instead of cards; generous whitespace; one raised
surface (the verdict band). Motion: 150-200 ms ease-out, the two input sheets slide to overlay
slightly when a verdict arrives; `prefers-reduced-motion` disables it.

**B. Instrument panel.** Dark-first, high-contrast, oscilloscope-like traces, accent green.
Strong "tool" feel, but it leans toward the generic dark developer dashboard and has weaker
light-theme and print behaviour.

Why A: it is tied to the product's actual idea (overlay of two revisions), reads well for long
monospace strings, works in both themes, and avoids the dashboard look. It borrows Sketchbook's
canvas-first, low-chrome approach without copying its appearance.

## 8. Design system

- **Colour tokens** (CSS variables, light/dark): `--paper`, `--ink`, `--graphite-1..4`, `--old`, `--new`,
  `--added`, `--removed`, `--warn`, `--focus`. All text and non-text contrast checked to WCAG 2.2 AA (4.5:1 / 3:1).
- **Type scale** (rem): 0.75 / 0.875 / 1 / 1.25 / 1.75; line heights 1.4-1.6; pattern fields 1.0625 rem mono.
- **Spacing**: 4 px base, steps 4/8/12/16/24/32/48. **Radius**: 6 px controls, 10 px verdict band.
- **Components**: PatternField, DiagnosticMessage, VerdictBand, WitnessRow, Tabs, StateStrip (trace),
  GraphCanvas (SVG), TransitionTable, Metric, Button (primary/secondary/quiet), Toggle, Sheet, Toast, Badge.
- **States**: every component defines default, hover, focus-visible (2 px outline, never removed),
  disabled-with-reason, loading, error.
- **Motion**: duration tokens 120/180/240 ms; opacity/transform only; reduced-motion respected.
- **Icons**: small hand-written inline SVG set (about 10 glyphs); no icon library.
- **Accessibility**: labelled fields, `aria-live="polite"` verdict region, roving-tabindex tabs,
  graph has `role="img"` plus the table equivalent, no information by colour alone, 44 px touch targets.

## 9. Functional architecture (unchanged from approved ARCHITECTURE.md)

- **Frontend**: vanilla HTML/CSS/ES modules in `src/regex_change/static/`, no Node, no bundler,
  no framework. Files: `index.html`, `app.css`, `tokens.css`, `app.js`, `api.js`, `view/*.js`,
  `graph.js` (own layered layout, SVG built with `createElementNS` and `textContent` only).
- **State**: one small plain-object store with a render function per region; state = {old,new,
  request status, report, trace, activeTab, theme}. No persistence except theme in `localStorage` (see Decisions).
- **Backend**: existing FastAPI loopback adapter and worker process. Needed additions are only
  `GET /static/*` serving of the new assets (if not already served) and the decisions below.
- **Database / auth**: not applicable by SRS. Origin/Host checks already provide the local trust boundary.
- **Validation**: server side (already strict, extra fields rejected); client only mirrors limits for friendly counters.
- **Security**: no `innerHTML`, CSP `default-src 'self'` header, no external requests, user strings via `textContent`.
- **Performance**: single request per Compare; graphs rendered only when the Automata tab opens; layout capped by the 150-state limit.
- **Deployment**: none. `regex-change serve` on 127.0.0.1; wheel bundles static assets.

## 10. Implementation roadmap

0. Finish T07 first: freeze diff, independent review, security audit, QA, evidence file, commit (blocks T08 per ORCHESTRATION).
1. T08a Design tokens + shell + theme + PatternField + Compare flow with verdict band and error states.
2. T08b Witness rows, copy, trace tab and state strip, export downloads.
3. T08c Automata tab: graph layout/render, table fallback, omitted-graph handling.
4. T08d Accessibility and responsive pass, keyboard shortcuts, reduced motion, empty/loading/error polish.
5. T08e Browser journey tests + static safety tests (no innerHTML, CSP, no external URLs).
6. T09 CI matrix, clean install, benchmark, docs refresh (README, status, traceability, changelog).

Each step is one writer, then independent review and QA of the frozen diff, per ORCHESTRATION.

## 11. Quality standards and completion criteria

- ruff, format, mypy, pytest, build, pip check pass; coverage not reduced.
- Axe-style automated accessibility check plus manual keyboard-only run of every journey.
- Contrast verified for both themes; works at 320 px, 768 px, 1280 px; reduced-motion verified.
- Journeys 1-6 pass in a real browser against a real `serve` process; no mock data in the shipped UI.
- Verdict, witnesses and counts shown in the UI equal the CLI `--json` output for the acceptance fixtures.
- NFR-008 benchmark recorded. Module complete only when its workflow works end to end, not when the screen exists.

## 12. Risks and limitations

- Graph readability for 100+ states is poor; mitigated by the table fallback and the 150-state cap, not solved.
- A hand-written graph layout is more work than using a library but adds no dependency.
- Python 3.15.2 + one Windows machine so far; portability is unproven until T09 CI.
- "Premium" here means polish and clarity; no 3D, no glass effects, no illustrations beyond the empty state.

## 13. Decisions needed (see chat for recommendations)

D-A Visual direction (A recommended). D-B ISS-014 status codes. D-C Fonts: system stack vs bundled files.
D-D Client persistence scope. D-E Browser-test tooling dependency. D-F Order: commit T07 first.
D-G Whether to produce visual mockups (HTML or Figma) before coding.

## Implementation status (added after T08a, 2026-11-14)
The blueprint above is unchanged design text; this table records what exists. Source: docs/evidence/T08a.md.

| Roadmap step | Status |
|---|---|
| T08a tokens, shell, theme, pattern fields, Compare flow, verdict band, error states | Implemented and verified locally (Chrome, Windows) |
| T08b witness rows, copy, Trace tab and state strip, export downloads | Implemented and verified locally (Chrome, Windows): witness rows, copy and downloads (T08a); Trace tab with Trace this, per-side step table and summary (T08b, docs/evidence/T08b.md). A separate state strip is not claimed |
| T08c Automata tab, graphs, table fallback, omitted-graph handling | Implemented and verified locally (Chrome, Windows, docs/evidence/T08c.md): graphs, transition table, "Not built"/"Omitted: reason" states. Omitted stages have no table fallback (ISS-019); the blueprint journey line "show the reason and the transition table" is therefore only partly met |
| T08d accessibility and responsive pass, reduced motion, shortcut polish | Implemented and measured locally (Chrome 157, Windows, docs/evidence/T08d.md): contrast, 320 px reflow, target size, keyboard walk, reduced motion, forced-colors emulation, text spacing, structure checks. Not measured: screen reader, axe, other browsers, print, real High Contrast; no independent review of the T08d tests |
| T08e browser journey and static safety tests | Implemented and verified locally (Chrome 157, Windows, docs/evidence/T08e.md): 20 real-browser tests for journeys 1-6, privacy and static safety. Chrome only, 1280x900 headless; no independent review of the tests |
| Section 11 criteria | Measured (Chrome/Windows, T08d): contrast for light, dark and auto-dark (49 pairs pass); 320 px reflow (no horizontal scroll at 320x640 and 320x256); reduced motion; keyboard walk. NOT measured: axe-style automated check (no axe or Lighthouse run), 768 and 1280 px not separately claimed, screen reader, other browsers. Journeys 1-6 (T08e): now run as automated tests in Chrome/Windows (docs/evidence/T08e.md); the omitted-stage table line stays partly met (ISS-019) |
| Mockup (docs/mockups) | Design reference only; not shipped UI |
