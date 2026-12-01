---
title: "Regex-Change: A Formal Regular Expression Equivalence and Change Analysis Tool"
subtitle: "Complete Project Report"
project: "regex-change (Python package regex_change)"
date: "15 November 2026"
repository_head: "ef99dae (branch main)"
---

<!-- Editable source of Regex_Change_Complete_Project_Report.pdf.
     Build: .venv\Scripts\python.exe docs\final_report\build_report.py
     Diagrams: docs\final_report\diagrams\make_diagrams.py (regenerates *.svg).
     Screenshots in figures/ were captured from the real application on 2026-11-15. -->

# About This Report {.unnumbered}

This report documents the finished **regex-change** project as it exists in the repository at commit `ef99dae` on branch `main` (15 November 2026). It was written by reading the source code, the approved requirement documents and the recorded verification evidence, and by running a small number of cheap commands (`compare`, `trace`, `export`, `check-cases`, a few HTTP requests against a local server, and screenshot capture). No production code was changed.

**How claims are sourced.** Three kinds of material appear in this report, and they are marked as such:

- **Exact implementation output.** Tokens, ASTs, automaton tables, CLI text, JSON and screenshots that were produced by the real program during the writing of this report. These are labelled *exact*.
- **Recorded evidence.** Test totals, benchmark numbers, review verdicts and known issues are quoted from the project's own evidence files (`TESTING_AND_VERIFICATION_REPORT.md`, `docs/FINAL_ENGINEERING_REPORT.md`, `docs/KNOWN_ISSUES.md`, `docs/evidence/T01.md`–`T09.md`). The full test suite was **not** re-run for this report.
- **Educational illustrations.** Some figures (for example the Thompson construction fragments) explain a general idea. They are labelled *illustration* and do not claim to be program output.

**Conventions.** Source positions (spans) are zero-based and half-open, `[start, end)`, as in the code. File paths are relative to the repository root. Regular expressions are written in `code font`. The empty string is written `""`; it is a real string and is different from "no string" (`null`).

# Chapter 1 — Introduction

## 1.1 What regex-change is

regex-change is a local tool that answers one question precisely:

> *If I change a regular expression from an old version to a new version, which strings does the change add, and which strings does it remove?*

The user gives two patterns, for example old `ab*` and new `ab+`. The tool compiles both into finite automata, compares them with an exhaustive search, and reports:

- a **relation**: *equivalent*, *expanded*, *narrowed* or *changed*;
- for each direction, either the **shortest, lexicographically first example string** (a *witness*) or a **proof that no such string exists**;
- or, if a resource limit was reached first, the honest status **INCONCLUSIVE**, which claims nothing.

For `ab*` → `ab+` the exact answer is: *narrowed*; nothing was added (proved); the string `"a"` was removed. The tool is offered through a command-line interface (CLI), a small HTTP API bound to `127.0.0.1`, and a browser interface called the "Tracing Paper" workspace.

The project calls its patterns the **ASCII full-match dialect** (`ascii-fullmatch-v1`): a small, precisely defined subset of regular-expression syntax over the 128 ASCII characters, where a pattern must match the *whole* input string. It is deliberately **not** PCRE-compatible; unsupported syntax produces a clear diagnostic instead of a silent misinterpretation.

## 1.2 Why the project was created

The project's requirement sources (`docs/SRS.md`, "U1") record the user's goal as a software-only tool, built on its *own* algorithms, with learning value and real technical depth. The engineering rules in `CLAUDE.md` make this concrete: the lexer, parser, AST, Thompson NFA, subset-construction DFA, minimization and product search must be implemented in the project itself; production code must not delegate them to a regular-expression or automata library. Python's `re` module is used **only in tests** as an independent oracle.

So the project has two aims at once: to be a useful change-review tool, and to be a complete, inspectable application of compiler-construction and automata theory.

## 1.3 The real-world problem

Regular expressions are used to validate input (identifiers, codes, dates), to route requests, to filter logs and to parse data. They are short, but their meaning is not obvious, and small edits can change the set of accepted strings in surprising ways. Consider these edits (all results below are exact outputs of the tool, see Chapter 8 for the commands):

| Old | New | What a reviewer may think | What actually happens |
|---|---|---|---|
| `\d+` | `\d*` | "same thing, just more relaxed" | *expanded*: the empty string `""` is now accepted |
| `a{1,3}` | `a{2,3}` | "minor tweak" | *narrowed*: `"a"` is no longer accepted |
| `a\|b` | `[ab]` | "is this a behaviour change?" | *equivalent*: proved identical |
| `a\|b` | `b\|c` | "swapped a letter" | *changed*: adds `"c"`, removes `"a"` |

These pairs are the built-in examples of the web interface (`src/regex_change/static/js/examples.js`).

## 1.4 Why regular-expression changes can be dangerous

An edit that **broadens** a validation pattern can let malformed or hostile input through (for example accepting the empty string where a value was required). An edit that **narrows** a pattern can silently reject valid data that used to be accepted, breaking users or integrations. Both mistakes are easy to make because:

1. the accepted set of a pattern is usually **infinite**, so it cannot be inspected by listing;
2. quantifiers, classes and alternation interact (for example `*` versus `+` differ only on zero repetitions);
3. reviewers read the *syntax*, but the risk lies in the *language* (the set of accepted strings).

## 1.5 Why testing a few strings is insufficient

Unit tests with hand-picked strings only check the strings someone thought of. If two patterns differ on a string nobody tried, the tests still pass. The project's requirements state this directly: *"Sampling never proves equivalence"* (NFR-001). A test suite can show that a difference exists, but it can never show that no difference exists, because there are infinitely many strings.

## 1.6 How formal language analysis helps

Every pattern in the dialect describes a **regular language**, and every regular language is recognised by a **finite automaton**. Two finite automata can be compared *completely* by exploring the finitely many pairs of their states. If no reachable pair has one side accepting and the other rejecting, the two languages are provably equal; if such a pair is found, the path to it spells a concrete counterexample. regex-change implements exactly this idea, and adds a breadth-first order that makes the counterexample the *shortest* and *alphabetically first* one.

## 1.7 Project objectives

From the approved SRS (`docs/SRS.md`, approved 2026-11-14 in `docs/APPROVAL.md`):

1. Tokenize and parse the documented dialect with source spans, and reject unsupported syntax explicitly (FR-001, FR-002).
2. Build a Thompson ε-NFA, a complete subset-construction DFA and a minimized DFA (FR-003–FR-005).
3. Use a product breadth-first search to find the shortest, lexicographically first *added* and *removed* witnesses, and report equivalence or inclusion **only** when justified by a completed search (FR-006, FR-007).
4. Trace an input through both automata (FR-008); draw bounded graphs with a table fallback (FR-009).
5. Export and re-check versioned regression cases (FR-010).
6. Provide CLI workflows and an accessible local web workflow (FR-011, FR-012).
7. Enforce resource budgets and return an honest INCONCLUSIVE status when they are hit (FR-013), with a stable structured report (FR-014).

## 1.8 Intended users

The SRS defines a single role: **one local developer** reviewing a change to a regular expression. There are no accounts, logins, administrators, notifications or cloud features. Secondary audiences are students and teachers of compiler construction, who can use the Trace and Automata views to see each stage of the pipeline.

## 1.9 Scope and limitations (summary)

In scope: the ASCII full-match dialect, the full compile-and-compare pipeline, CLI, loopback HTTP API, browser UI, case export and re-checking. Out of scope (SRS "Exclusions"): Unicode, backreferences, lookaround, flags, capture extraction, search (non-anchored) mode, `^`/`$` anchors, ReDoS analysis, native code, AI integration, shared users and hosting. Results are exact only when the search finishes inside fixed budgets; otherwise the answer is INCONCLUSIVE. Verification was carried out on one Windows 11 machine with CPython 3.15.2 and Chrome; continuous integration has never run. Chapter 10 lists all limitations in detail.

# Chapter 2 — Background and Compiler Construction Concepts

This chapter explains each concept from first principles, then says exactly where it appears in regex-change.

## 2.1 Regular expressions

A **regular expression** is a compact notation for a set of strings. Its building blocks are: single characters (`a`), concatenation (`ab`: `a` then `b`), alternation (`a|b`: either), and repetition (`a*`: zero or more `a`). Practical syntaxes add shorthands such as classes `[a-z]`, `\d` (a digit), and bounded repeats `a{2,4}`.

**In regex-change.** The supported grammar is defined in `docs/LANGUAGE_SPEC.md`:

```text
pattern       := alternation
alternation   := concatenation ("|" concatenation)*
concatenation := repetition*
repetition    := atom quantifier?
atom          := literal | escape | "." | class | "(" alternation ")"
quantifier    := "*" | "+" | "?" | "{m}" | "{m,n}" | "{m,}"
```

Precedence is quantifier > concatenation > alternation. Groups `( )` only group; they capture nothing. An empty pattern, empty group or empty alternative means ε (the empty string).

## 2.2 Formal languages

An **alphabet** Σ is a finite set of symbols; in regex-change Σ is the ASCII codes 0–127. A **string** is a finite sequence of symbols, including the empty string ε (written `""`). A **language** is any set of strings. The language of a pattern *P*, written L(P), is the set of strings *P* matches.

**Full-match semantics.** regex-change asks whether the *whole* string belongs to L(P). There is no "find a match somewhere inside" mode, which is why `^` and `$` are rejected as unnecessary and unsupported. For example, L(`ab*`) = { a, ab, abb, abbb, … } and `"xab"` is not in it.

## 2.3 Lexical analysis

A **lexer** (scanner) reads raw characters and groups them into **tokens**, the smallest meaningful units, each with its position in the source. Lexers usually ignore layout and recognise keywords; in a regex lexer the interesting work is escapes, character classes and quantifiers.

**In regex-change.** `src/regex_change/language/lexer.py` is a *mode-aware, pull-based* lexer: the parser asks for one token at a time, and the lexer behaves differently inside `[...]` (where `*`, `+`, `.` are literal) and outside. Token types are in `language/tokens.py`: `Punct` (`(`, `)`, `|`, `]`, class hyphen, end-of-pattern), `CharTok` (one literal code), `SetTok` (a predefined set such as `.` or `\d`), `QuantTok` (`*`, `+`, `?`, `{m,n}`) and `ClassOpenTok` (`[` or `[^`). Whitespace is literal in patterns.

## 2.4 Syntax analysis

A **parser** checks that the token sequence follows the grammar and builds a structured representation. A **recursive-descent** parser has one function per grammar rule; each function consumes tokens and calls the functions of its sub-rules.

**In regex-change.** `language/parser.py` has `_alternation`, `_sequence`, `_repetition`, `_atom` and `_class`, mirroring the grammar. Recursion happens only through groups, and the group nesting depth (limit 32) is checked *before* descending, so stack depth stays bounded. Sequences, alternatives and classes are parsed with loops.

## 2.5 Abstract Syntax Trees (AST)

An **AST** is a tree that keeps the meaning of the source and drops incidental syntax. Each node is an operation (concatenate, choose, repeat) or a leaf (a character set).

**In regex-change.** `language/ast.py` defines six immutable node types (frozen dataclasses), each carrying a source `span`:

| Node | Meaning |
|---|---|
| `Empty` | ε, matches only `""` |
| `CharSet(codes)` | exactly one character whose code is in the frozenset `codes` (literals, `.`, escapes and classes all become this) |
| `Concat(children)` | two or more nodes in sequence |
| `Alternation(children)` | choice between two or more nodes |
| `Repeat(child, min, max)` | `max = None` means unbounded |
| `Group(child)` | kept only for spans and the depth check; captures nothing |

Turning every character-like construct into a `CharSet` is an important design choice: later stages only ever see one uniform "one character from this set" leaf.

## 2.6 Finite automata

A **finite automaton** is a machine with finitely many *states*, one *start* state, some *accepting* states, and *transitions* labelled with input symbols. It reads a string one symbol at a time, following transitions; the string is accepted if the machine ends in an accepting state. Finite automata recognise exactly the regular languages, which is why regular expressions can be compiled into them.

## 2.7 Nondeterministic Finite Automata (NFA)

In an **NFA** a state may have several transitions on the same symbol, or **ε-transitions** that move without reading anything. The NFA accepts a string if *some* path accepts it. NFAs are easy to build from expressions, piece by piece.

The **ε-closure** of a set of states is that set plus every state reachable by ε-moves alone.

**In regex-change.** `automata/nfa.py` builds a Thompson ε-NFA (Section 5.5). States are integers; `epsilon[s]` lists ε-targets and `labeled[s]` lists `(codes, target)` edges where `codes` is a non-empty set of ASCII codes. `closure_of_valid` computes ε-closure iteratively with a stack.

## 2.8 Deterministic Finite Automata (DFA)

In a **DFA** every state has **exactly one** transition for each symbol and there are no ε-moves. Running a DFA is a simple table lookup per character. A DFA is **complete** if no transition is missing; a common way to complete it is a rejecting **sink** (dead) state that loops to itself on every symbol.

**In regex-change.** `automata/dfa.py` builds a complete DFA over all 128 codes by subset construction; missing transitions go to an explicit rejecting sink (the DFA state for the empty set of NFA states). `automata/models.py` stores transitions compactly over **symbol classes** (Section 5.6).

## 2.9 State transitions

A transition function δ(q, c) = q′ says "in state q, on character c, go to state q′". For a DFA this is a table with one row per state and one column per symbol (or per class of symbols that behave identically).

**In regex-change.** `DFA.table[state][class_index]` holds targets; `DFA.class_of[code]` maps each ASCII code to its class; `DFA.step(state, code)` and `DFA.row(state)` give the full 128-code view.

## 2.10 Automata minimization

Two DFA states are **equivalent** if, for every possible remaining input, both accept or both reject. Merging equivalent states yields the **minimal DFA**, which is unique for a given language up to renaming the states. **Hopcroft's algorithm** finds it by *partition refinement*: start with {accepting, rejecting}, and keep splitting groups whose members disagree about which group a symbol leads to.

**In regex-change.** `automata/minimize.py` implements Hopcroft refinement over symbol classes, then coarsens the classes and renumbers states canonically, so two patterns with equal languages produce *equal* `MinimizedDFA` values (Section 5.7).

## 2.11 Language equivalence and inclusion

- **Equivalence:** L(old) = L(new).
- **Inclusion:** L(old) ⊆ L(new) holds exactly when the difference L(old) − L(new) is empty (SRS glossary).

regex-change computes two **directional differences**:

- **added** = L(new) − L(old): strings the new pattern accepts but the old one rejects;
- **removed** = L(old) − L(new): strings the old pattern accepts but the new one rejects.

## 2.12 Product automata

The **product** of two DFAs runs both at once. Its states are pairs (p, q): p a state of the first DFA, q of the second. On character c the pair moves to (δ₁(p,c), δ₂(q,c)). A pair where the new side accepts and the old side rejects witnesses *added*; the reverse witnesses *removed*.

**In regex-change.** The product is never built as a table. `analysis/compare.py:search_product` explores it on the fly, encoding a pair as the integer `old_state * width + new_state`.

## 2.13 Breadth-First Search (BFS)

**BFS** explores a graph level by level using a FIFO queue: first the start, then everything one step away, then two steps, and so on. Its key property is that the first time a node is reached, it is reached by a *shortest* path.

**In regex-change.** The product search is a BFS that also expands characters in ascending ASCII order. This makes the first witness found the *shortlex-least* one: shortest first, and among equally short strings the one that is smallest character by character (Section 5.9).

## 2.14 Witness and counterexample generation

A **witness** (or counterexample) is a concrete string that belongs to exactly one of the two languages. It is the evidence behind a "changed", "expanded" or "narrowed" verdict and can be pasted straight into a regression test. In regex-change each discovered product pair remembers its parent pair and the character used; following these links back to the start pair spells the witness (`_reconstruct` in `compare.py`). Witnesses are re-used by the Trace tab and in exported case bundles.

# Chapter 3 — Problem Statement and Proposed Solution

## 3.1 Limitations of manual regex testing

Manual testing with a handful of strings has three structural weaknesses:

1. **Coverage is unknowable.** The accepted set is usually infinite; any finite list covers almost none of it.
2. **Bias.** People test the strings they intended to change, not the ones they did not think about (empty strings, boundary counts, characters at class edges).
3. **No negative proof.** Passing tests can never establish "nothing else changed".

## 3.2 Unintentional broadening

A broadened pattern accepts strings it previously rejected. Example (exact): old `\d+`, new `\d*` → *expanded*, added witness `""`. A validator using the new pattern would accept an empty value. The danger is that the extra strings are often exactly the edge cases (empty, too long, unexpected characters) that validation was meant to block.

## 3.3 Unintentional narrowing

A narrowed pattern rejects strings it previously accepted. Example (exact): old `a{1,3}`, new `a{2,3}` → *narrowed*, removed witness `"a"`. Existing data or clients that relied on the old behaviour fail.

## 3.4 Why developers need counterexamples

A bare "the patterns differ" is not actionable. A **specific string** lets the developer decide immediately whether the difference was intended, reproduce it, and keep it as a regression test. Because regex-change returns the *shortest* witness, the example is usually small and easy to understand.

## 3.5 How regex-change addresses these issues

1. It parses both patterns with a strict, documented grammar and rejects anything it does not support, with a positioned diagnostic.
2. It compiles each pattern to a minimal DFA using its own implementations of the textbook algorithms.
3. It explores the product of the two DFAs exhaustively (within budgets), finding the shortlex-least witness for each direction or proving the direction empty.
4. It classifies the relation from the two directions and reports it with metrics, graphs and a reason.
5. If any budget is exhausted it says INCONCLUSIVE and never guesses.
6. It can export the witnesses and a set of representative strings as a versioned regression-case bundle and re-check it later.

## 3.6 What makes the project technically distinctive

The following properties are verified in the source code:

- **Complete own pipeline.** Lexer → recursive-descent parser → validated immutable AST → Thompson ε-NFA → subset DFA with explicit sink → Hopcroft minimization → product BFS. No regex or automata library is imported by production code (checked by an AST-based forbidden-import test in `tests/test_smoke.py`; it catches literal module names only, see ISS-003).
- **Symbol classes.** The 128-character alphabet is partitioned into classes of characters that every edge treats identically, so construction and search work per class instead of per character (Sections 5.6, 5.9).
- **Canonical minimized DFAs.** Equal languages give equal `MinimizedDFA` objects (Section 5.7).
- **Shortlex-least witnesses with a written correctness argument** in the `compare.py` module docstring, and **safe pruning** of pairs that cannot produce an unresolved witness.
- **Honesty enforced by types.** `ComparisonReport.__post_init__` refuses to construct a report that claims more than the search established (Section 5.11).
- **Budgets checked during allocation**, not after (Section 5.13), and a hard 5-second process-level timeout for web requests.

The project explicitly makes **no** claim of PCRE compatibility, originality of the algorithms (they are classical), formal verification or business demand (`CLAUDE.md`, `docs/FINAL_ENGINEERING_REPORT.md`).

## 3.7 The comparison outcomes, as implemented

The relation is computed by `_derive` in `src/regex_change/analysis/report.py` from two **complete** directions. Let *A* = added (new − old) and *R* = removed (old − new):

| Relation | Condition in code | `equivalent` | `old_subset_new` | `new_subset_old` |
|---|---|---|---|---|
| `equivalent` | A empty and R empty | true | true | true |
| `expanded` | A non-empty, R empty | false | true | false |
| `narrowed` | A empty, R non-empty | false | false | true |
| `changed` | A non-empty and R non-empty | false | false | false |
| *(status `INCONCLUSIVE`)* | a budget stopped the search before both directions were resolved | null | null | null |

Here "empty" means the direction is `complete: true` with `witness: null` (proved empty); "non-empty" means `complete: true` with a string witness.

**Note on the count "five".** The request for this report mentions five comparison relations. In the code there are **four relations** (`Relation = Literal["equivalent", "expanded", "narrowed", "changed"]`) plus a fifth **outcome**, the status `INCONCLUSIVE`, under which `relation` is `null`. An invalid pattern is a sixth kind of response (`status: "INVALID"`, CLI exit 2, HTTP 422), but it is an *error*, never a verdict (SRS: "Invalid syntax is an error, not a verdict").

## 3.8 Proven results versus INCONCLUSIVE

A **COMPLETE** result is a mathematical statement about two regular languages, justified by an exhaustive search:

- "added: none (proved)" means *every* reachable product pair was examined (or pruned for a sound reason) and none had new-accepts/old-rejects;
- a witness string is checked by construction: the path really drives the old DFA to a rejecting state and the new DFA to an accepting one.

An **INCONCLUSIVE** result means a limit (NFA states, DFA states, product pairs or the 2-second deadline; on the web also the 5-second worker timeout) was reached first. Then:

- `relation`, `equivalent`, `old_subset_new` and `new_subset_old` are all `null`;
- each direction is either *unknown* (`complete: false`, `witness: null`) or, if a witness had already been found, kept as a **verified** witness, because BFS order guarantees no shorter or smaller witness can exist (Section 5.9);
- a fixed-text `reason` explains which limit was hit and where.

INCONCLUSIVE is never reported as "equivalent". The README states it plainly: *"Limits turn the result into INCONCLUSIVE and never into a claim of equivalence."*

# Chapter 4 — System Requirements and Architecture

## 4.1 Functional requirements

The approved functional requirements (`docs/SRS.md`, priorities P0 critical / P1 high) and where they are implemented:

| ID | Requirement (abridged) | Main implementation |
|---|---|---|
| FR-001 P0 | Tokenize and parse dialect with spans; reject unsupported syntax | `language/lexer.py`, `parser.py` |
| FR-002 P0 | Validate AST, ranges, repeat bounds, nesting before expansion | `language/validation.py` |
| FR-003 P0 | Thompson ε-NFA and ε-closure | `automata/nfa.py` |
| FR-004 P0 | Subset-construction DFA with rejecting sink | `automata/dfa.py` |
| FR-005 P1 | Minimize DFA, report before/after counts | `automata/minimize.py` |
| FR-006 P0 | Product BFS, shortest lexicographically first witnesses | `analysis/compare.py` |
| FR-007 P0 | Report equivalence/inclusion only after completed search | `analysis/report.py` |
| FR-008 P1 | Trace input, one state per prefix | `automata/trace.py` |
| FR-009 P1 | Bounded NFA/DFA/minimized graphs, table fallback | `analysis/graphs.py`, `static/js/view/automata.js` (fallback partial, ISS-019) |
| FR-010 P1 | Export/import versioned JSON cases | `analysis/cases.py` |
| FR-011 P0 | CLI: compare, trace, export, check-cases, serve | `cli.py` |
| FR-012 P1 | Accessible local web workflow | `web.py`, `static/` |
| FR-013 P0 | Budgets and honest INCONCLUSIVE | `analysis/budget.py`, `worker.py` |
| FR-014 P1 | Stable structured HTTP/CLI report | `analysis/report.py` |

## 4.2 Non-functional requirements

| ID | Requirement | Status according to recorded evidence |
|---|---|---|
| NFR-001 Correctness | hand-checked fixtures, differential/property tests | met locally (Chapter 9) |
| NFR-002 Resource control | budgets during expansion; worker timeout 5 s; 1 worker | implemented; no OS memory cap (ISS-016) |
| NFR-003 Determinism | canonical ids and ordering; identical semantic JSON | implemented (`canonical_json`) |
| NFR-004 Portability | Python ≥ 3.12; Windows/Linux verified in CI | **not met**: CI never ran; only Windows + CPython 3.15.2 tested |
| NFR-005 Security | loopback, bounded input, no eval/exec, safe rendering, Host/Origin checks | implemented; security audit PASS |
| NFR-006 Accessibility | labels, keyboard, focus, non-colour status, table fallback | measured in Chrome on Windows only |
| NFR-007 Quality | ruff, format, mypy, pytest, build, pip check | all pass locally |
| NFR-008 Performance target | 95% of demo corpus within 2 s on a documented machine | met on one machine for the project's own corpus |

## 4.3 Supported regex syntax and dialect

Summary of `docs/LANGUAGE_SPEC.md` (dialect `ascii-fullmatch-v1`):

| Construct | Meaning in regex-change |
|---|---|
| Literal | printable ASCII 32–126; whitespace is literal; case-sensitive |
| `.` | any ASCII character except line feed (LF, code 10) |
| `[abc]`, `[a-z]`, `[^a-z]` | classes; `^` negates only right after `[`; ranges need ascending single-character endpoints |
| `\d` `\w` `\s` | `[0-9]`, `[A-Za-z0-9_]`, space/tab/LF/CR/FF/VT |
| `\D` `\W` `\S` | ASCII complements of the above |
| `\n` `\r` `\t` `\xHH` | control characters; `\xHH` limited to `\x00`–`\x7F` |
| `\` + metacharacter or `-` | literal (`\.`, `\*`, `\-`, …) |
| `( … )` | grouping only, no capture |
| `\|` | alternation |
| `*` `+` `?` `{m}` `{m,n}` `{m,}` | quantifiers; m, n in 0..100, m ≤ n |
| empty pattern / group / alternative | ε |

**Rejected with a diagnostic** (examples from the spec): lookaround `(?=a)`, backreference `(a)\1`, inline flags `(?i)a`, anchors `^a$`, `\b`, non-ASCII literals, descending ranges `[z-a]`, malformed bounds `a{,3}`, stacked quantifiers `a*?` and `a++`, empty classes `[]`, unknown escapes `\q`.

Diagnostic codes (`language/validation.py:Code`): `syntax_error`, `unsupported_syntax`, `unknown_escape`, `invalid_escape`, `invalid_range`, `invalid_bound`, `repeat_too_large`, `non_ascii`, `control_char`, `pattern_too_long`, `nesting_too_deep`, `invalid_ast`.

## 4.4 System components

![Figure 4.1: Implemented component architecture (drawn from the module structure of src/regex_change).](diagrams/architecture.svg)

The application is a **layered Python monolith** (`docs/architecture/ARCHITECTURE.md`):

| Layer | Files | Responsibility |
|---|---|---|
| Language front end | `language/tokens.py`, `lexer.py`, `parser.py`, `ast.py`, `validation.py` | text → validated AST or diagnostics |
| Automata | `automata/models.py`, `nfa.py`, `dfa.py`, `minimize.py`, `trace.py` | AST → NFA → DFA → minimized DFA; tracing |
| Analysis | `analysis/budget.py`, `compare.py`, `report.py`, `graphs.py`, `cases.py` | budgets, product search, report, graph JSON, case bundles |
| CLI adapter | `cli.py`, `__main__.py` | argument parsing, text/JSON output, exit codes, files |
| HTTP adapter | `web.py` | FastAPI app, request guards, static files, uvicorn server |
| Worker | `worker.py` | one child process per analysis, timeout, cleanup |
| Browser UI | `static/index.html`, `static/js/*.js`, `static/js/view/*.js`, `static/css/*.css` | Tracing Paper workspace |

The core packages (`language`, `automata`, `analysis`) have no dependency on HTTP. Runtime third-party dependencies are only FastAPI, Starlette, Pydantic and uvicorn for the web adapter (`pyproject.toml`).

## 4.5 Data flow

![Figure 4.2: Processing pipeline for one comparison.](diagrams/pipeline.svg)

1. The user supplies two pattern strings (CLI arguments or JSON body).
2. `compare._validate` parses **both** sides; if either is invalid, all diagnostics of both sides are raised together as `InvalidPatternsError`.
3. For each side in the order old, new: Thompson NFA → subset DFA → minimization, all under one shared `Budget`.
4. `search_product` explores the product of the two minimized DFAs.
5. A `ComparisonReport` is built (COMPLETE or INCONCLUSIVE) with metrics, bounded graph JSON for each side and stage, and the limits in force.
6. The adapter serializes it with `canonical_json` (sorted keys, compact, ASCII) and returns it, or renders it as text.

## 4.6 CLI architecture

`cli.py` uses `argparse` with five subcommands. Each command collects its stdout text and writes it once at the end; a closed pipe keeps the command's own exit code. Output files are created exclusively unless `--force` is given, in which case content is written to a temporary file and moved into place with `os.replace`. All output is ASCII; user strings are quoted and escaped. Unexpected exceptions exit 4 with one sanitized line naming only the exception class. Details and examples are in Chapter 8.

## 4.7 HTTP API architecture

`web.py` builds a FastAPI application served by uvicorn on **127.0.0.1 only** (default port 8765, no host option). A pure-ASGI guard class in front of the app checks the `Host` header, `Origin` and `Sec-Fetch-Site` for POSTs, `Content-Type`, `Content-Length` and the body size (32 KiB) **before** JSON parsing, with a 10-second body timeout. Routes:

| Method and path | Purpose |
|---|---|
| `GET /` | the UI page |
| `GET /static/<file>` | only files in the explicit allowlist `web.STATIC_ASSETS` |
| `GET /favicon.ico` | SVG icon |
| `GET /api/dialect` | dialect name and limits |
| `POST /api/compare` | `{old, new}` → ComparisonReport |
| `POST /api/trace` | `{pattern, input}` → trace payload |
| `POST /api/export` | `{old, new}` → case bundle attachment (COMPLETE only) |

OpenAPI/docs pages, access logs and proxy headers are disabled. Every response carries a strict Content-Security-Policy (with Trusted Types required), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`, `Cache-Control: no-store` and same-origin CORP/COOP headers. No CORS headers are ever sent.

## 4.8 Worker-process model

![Figure 4.3: Life cycle of an HTTP analysis request (web.py and worker.py).](diagrams/worker_seq.svg)

Automata construction can be expensive, so the web adapter never runs it in the server's event loop. `worker.py`:

- starts a **fresh process per request** with the `multiprocessing` `"spawn"` method (works on Windows);
- allows **one** active job: a process-wide lock is taken without waiting; if it is held, the request fails immediately with `WorkerBusy` → HTTP 429 with `Retry-After: 1` (nothing is queued);
- enforces a **5-second wall-clock timeout**: the child is `terminate()`d, joined briefly, then `kill()`ed and joined again; only after this cleanup is an INCONCLUSIVE payload with reason `"worker timeout"` returned;
- passes results as plain JSON-compatible dicts; an exception in the child crosses the boundary only as a bare error marker, which becomes HTTP 500 `{"status":"ERROR","message":"internal error"}` with no stack trace.

Inside the child, the normal cooperative 2-second `Budget` still applies; the 5-second limit is the hard outer bound.

## 4.9 Web interface architecture

The UI is plain HTML, CSS and JavaScript ES modules; there is no build step and no Node runtime dependency. `app.js` wires state (`store.js`), API calls (`api.js`) and views (`view/band.js`, `diff.js`, `trace.js`, `automata.js`, `metrics.js`, `tabs.js`, `menu.js`, `dialogs.js`, `toast.js`, `fields.js`). Pure logic used by views is in testable modules (`logic.js`, `trace-logic.js`, `graph-logic.js`, `format.js`) that are exercised by Node unit tests (`tests/ui/*.test.mjs`). All text is inserted with `textContent`; SVG graphs are built with `createElementNS`. The UI calls only the four API routes listed above.

## 4.10 Security boundaries

| Boundary | Protection (verified in code or evidence) |
|---|---|
| Network | bind 127.0.0.1 only; Host must be `127.0.0.1:PORT` or `localhost:PORT` |
| Cross-site requests | POST Origin must be the same local origin; `Sec-Fetch-Site` must be `same-origin` or `none` |
| Request body | JSON only, strict UTF-8 without BOM, exact keys, string values, ≤ 32 KiB measured before parsing |
| Computation | analysis in a child process with a 5 s hard timeout and a single slot |
| Patterns as data | no `eval`/`exec`; patterns are parsed by the project's own parser; no shell |
| Output rendering | `textContent` only; CSP forbids inline script and requires Trusted Types |
| Error messages | fixed texts; never echo request content; no stack traces |
| Files | static files from an allowlist only (path traversal gives 404); CLI never overwrites without `--force` |
| Privacy | no outbound calls; nothing stored server-side; browser stores only the theme choice |

## 4.11 Resource limits

All values come from code constants (`analysis/budget.py`, `language/validation.py`, `analysis/graphs.py`, `automata/trace.py`, `worker.py`, `web.py`) and are reported by `GET /api/dialect`:

| Limit | Value | Kind of failure |
|---|---|---|
| Pattern length | 256 characters per side | validation error (exit 2 / 422) |
| Group nesting depth | 32 | validation error |
| Repeat bound | 100 | validation error |
| NFA states | 5000 per side | INCONCLUSIVE |
| DFA states (sink counted) | 2000 per side | INCONCLUSIVE |
| Product pairs | 100000 | INCONCLUSIVE |
| Analysis deadline | 2 seconds per request (monotonic clock) | INCONCLUSIVE |
| Worker timeout (web) | 5 seconds wall clock | INCONCLUSIVE "worker timeout" |
| Concurrent workers | 1 | HTTP 429 |
| HTTP body | 32768 bytes | HTTP 413 |
| Trace input | 4096 characters | validation error |
| Case bundle | ≤ 100 cases, ≤ 4096 characters per case, ≤ 3 MiB file | bundle error |
| Diagram | ≤ 150 states and ≤ 1000 edges | graph omitted with a reason; verdict unaffected |

A request can lower budgets (tests do this) but never raise them: `Budget` rejects values above the defaults.

# Chapter 5 — Internal Working and Algorithms

This chapter follows two user-supplied patterns through the whole pipeline. The running example is old `ab*`, new `ab+`. All tables marked *exact* were printed by the real engine via its public functions.

## 5.1 Stage 1 — Input validation

**Purpose.** Reject inputs that are too long or contain characters the dialect does not allow, before any parsing.

**Files.** `language/validation.py` (`check_source`), called first by `parser.parse`; `analysis/compare.py` (`_validate`) and `analyze_patterns` (type checks).

**Input / output.** A Python `str` → nothing (success) or `PatternError` with one or more `Diagnostic` records `{code, message, side, start, end}`.

**Algorithm.**

```text
check_source(pattern):
    if len(pattern) > 256: fail pattern_too_long, span [256, 257)
    for each index, ch:
        if ord(ch) >= 128:          record non_ascii
        elif ord(ch) < 32 or == 127: record control_char
    keep at most 20 character diagnostics + 1 summary record
    if any: raise PatternError(all of them)
```

**Constraints.** Only exact `str` objects are accepted (subclasses could override `len`). Messages never contain raw control or non-ASCII characters; they are rendered as `\xHH` or `U+XXXX`. `compare._validate` parses *both* sides and reports the diagnostics of both together, tagged `side: "old"` / `"new"`. Invalidity does not depend on timing or budgets.

## 5.2 Stage 2 — Tokenization

**Purpose.** Turn characters into tokens with spans.

**File.** `language/lexer.py` (`Lexer.next_token`), token classes in `language/tokens.py`.

**Algorithm.** The lexer keeps an index and an `_in_class` flag.

- Outside a class: `\` starts an escape; `(?` is rejected as unsupported; `(`, `)`, `|` become `Punct`; `*`, `+`, `?` become `QuantTok`; `{` starts a bound that must be `{m}`, `{m,n}` or `{m,}` with decimal digits; unescaped `}` or `]` is a syntax error; `^` and `$` are rejected as unsupported anchors; `[` or `[^` opens a class; `.` becomes `SetTok(DOT)`; anything else becomes `CharTok`.
- Inside a class: `]` closes, an unescaped `-` becomes `Punct(HYPHEN)`, an unescaped `[` is an error, escapes work as outside, and other characters are literals.
- Escapes: metacharacters and `-` are quoted; `\n \r \t` map to codes 10, 13, 9; `\d \w \s \D \W \S` become `SetTok`; `\xHH` must have two hex digits and be ≤ `\x7F`; digits (backreferences), anchor escapes (`\b \B \A \z \Z \G`) and unknown escapes are rejected with specific codes.

**Worked example (exact).** For `ab*`:

```text
CharTok  code=97 ('a')        span [0,1)
CharTok  code=98 ('b')        span [1,2)
QuantTok min=0 max=None       span [2,3)
Punct    EOF                  span [3,3)
```

**Data structures.** Frozen, slotted dataclasses. Bounds are lexed but not yet range-checked; the parser does that.

**Complexity.** Linear in pattern length (at most 256 characters).

## 5.3 Stage 3 — Parsing

**Purpose.** Check grammar and build the AST.

**File.** `language/parser.py` (`_Parser`, `parse`).

**Algorithm (derived from the source).**

```text
alternation(depth):  seqs = [sequence(depth)]
                     while token is '|': advance; seqs.append(sequence(depth))
                     return seqs[0] if one else Alternation(seqs)
sequence(depth):     items = []
                     while token not in {'|', ')', EOF}: items.append(repetition(depth))
                     return Empty if none, the item if one, else Concat(items)
repetition(depth):   if token is a quantifier: fail "quantifier has nothing to repeat"
                     atom = atom(depth)
                     if token is a quantifier:
                         check bounds (<= 100, min <= max); advance
                         if next token is also a quantifier: fail stacked quantifiers
                         return Repeat(atom, min, max)
                     return atom
atom(depth):         CharTok  -> CharSet({code})
                     SetTok   -> CharSet(codes)
                     '[' ...  -> class()         (union of chars, ranges and set escapes;
                                                  negation = ALL_ASCII minus the union)
                     '('      -> check depth+1 <= 32; alternation(depth+1); expect ')'
```

Errors are reported at the earliest position: unmatched `(` or `)`, empty class, descending range, set escape used as a range endpoint, stray hyphen, and so on.

**Constraint.** `parse` finally calls `validate(node, len(pattern))` (Stage 4).

## 5.4 Stage 4 — AST construction and validation

**Purpose.** Produce an immutable, well-formed tree and enforce structural limits.

**Files.** `language/ast.py`, `language/validation.py` (`validate`).

![Figure 5.1: Tokens and AST for "ab*" (exact engine output).](diagrams/lexparse.svg)

**Worked example (exact).**

```text
Concat                 span [0,3)
  CharSet {a}          span [0,1)
  Repeat min=0 max=None span [1,3)
    CharSet {b}        span [1,2)
```

**Validation algorithm.** An *iterative* post-order walk with memoisation by object identity. It checks node types, spans (child spans inside parent spans, inside the source), `CharSet` codes in 0..127, at least two children for `Concat`/`Alternation`, and repeat bounds. It enforces an expanded-tree size of at most 1024 nodes (a subtree shared *k* times counts *k* times, so a DAG cannot smuggle a huge expression), height ≤ 256 and group depth ≤ 32, and reports cycles. These defensive limits matter for hand-built ASTs; parser output stays far below them.

## 5.5 Stage 5 — Automata construction (Thompson NFA)

**Purpose.** Convert the AST to an ε-NFA.

**File.** `automata/nfa.py` (`_Builder`, `build_nfa`).

![Figure 5.2: Thompson fragments as implemented (illustration).](diagrams/thompson.svg)

**Algorithm.** One fragment per AST node, each with a fresh start and accept state:

| Node | Fragment built by `_Builder` |
|---|---|
| `Empty`, or `Repeat` with max = 0 | two states joined by ε |
| `CharSet` | two states joined by one labelled edge (an empty set adds no edge, so it matches nothing) |
| `Concat` | children chained by ε edges; no new states |
| `Alternation` | new start and accept, ε to and from every child |
| `Group` | transparent |
| `Repeat{m,n}` | *m* mandatory copies, then *n − m* nested optional copies: `c{0,3}` → `(c(c(c)?)?)?` |
| `Repeat{m,}` | *m* copies followed by a starred copy (`*` = `{0,}`, `+` = `{1,}`, `?` = `{0,1}`) |

Every copy is rebuilt from the child AST, so bounded repeats really multiply states.

**Budget.** `new_state` calls `budget.admit("nfa_states", state + 1, side)` **before** allocating, so the attempt to create state 5001 raises `BudgetExceeded("nfa_states")`. A pattern like `((a{100}){100}){100}` (valid, under 256 characters) therefore stops after about 5000 allocations instead of trying to build a million states (ISS-005, resolved).

**Worked example (exact).** NFA for `ab*`: 6 states, start 0, accept 5.

```text
state 0: --a--> 1
state 1: eps -> 2
state 2: eps -> 3, eps -> 5        (star: enter loop or skip)
state 3: --b--> 4
state 4: eps -> 3, eps -> 5        (repeat or leave)
state 5: accept
```

![Figure 5.3: Exact Thompson NFA for "ab*".](diagrams/nfa_ab_star.svg)

For `ab+` the NFA has 8 states: one mandatory copy of `b` (states 2–3) followed by a starred copy (states 4–7).

**ε-closure.** Iterative: a `seen` set and a stack; pop a state, push unseen ε-targets. Linear in the number of states and ε-edges visited.

**Complexity.** The number of states is proportional to the size of the AST after repeat expansion (every `CharSet` contributes 2, every `Alternation` and star 2, each `Empty` 2), bounded by 5000.

## 5.6 Stage 6 — Determinization (subset construction)

**Purpose.** Build a complete DFA over all 128 codes.

**File.** `automata/dfa.py` (`symbol_classes`, `build_dfa`).

**Symbol classes.** First, the alphabet is partitioned into the coarsest classes that every edge label either fully contains or fully avoids:

```text
symbol_classes(nfa):
    blocks = [ {0..127} ]
    for each distinct edge label L (in sorted order):
        split every block B into (B ∩ L) and (B − L) when both are non-empty
    return blocks sorted by smallest code
```

For `ab*` and `ab+` the classes are `[^ab]`, `a`, `b` — three columns instead of 128.

**Subset construction.**

```text
start = closure({nfa.start});   ids = {start: 0};   queue = [0]
while queue:
    check deadline
    S = subsets[pop front]
    moves[k] = { t : s in S, edge (labels, t) of s covers class k }   for each class k
    for each class k in ascending order:
        T = closure(moves[k])  (or the empty set)
        if T is new: admit("dfa_states", next id); assign id; enqueue
        row[k] = id(T)
    table.append(row)
accepting = { i : nfa.accept in subsets[i] };   sink = id(empty set) if it exists
```

**Canonical ids.** States are numbered in BFS discovery order, expanding classes in ascending smallest-code order. This is why the sink is usually state **1** in small examples: the first class (containing code 0) leads almost every start state to the empty set.

**Worked example (exact).** DFA for `ab*` (classes `[^ab]`, `a`, `b`):

| DFA state | NFA subset | on `[^ab]` | on `a` | on `b` | role |
|---|---|---|---|---|---|
| 0 | {0} | 1 | 2 | 1 | start |
| 1 | {} | 1 | 1 | 1 | sink |
| 2 | {1, 2, 3, 5} | 1 | 1 | 3 | accepting |
| 3 | {3, 4, 5} | 1 | 1 | 3 | accepting |

**Complexity.** In the worst case subset construction can create exponentially many states (2ⁿ subsets of *n* NFA states). regex-change does not hide this: the 2000-state budget turns it into an INCONCLUSIVE result (`ARCHITECTURE.md`: "Potential exponential DFA growth is managed by honest failure, not hidden approximation"). Within the budget, cost is roughly (DFA states × classes) closures.

## 5.7 Stage 7 — Automata minimization

**Purpose.** Merge equivalent states; produce a canonical minimal DFA.

**File.** `automata/minimize.py` (`_reachable`, `_refine`, `minimize`).

**Algorithm (four steps, all iterative).**

1. **Reachability.** Drop states not reachable from the start (only matters for hand-built input).
2. **Hopcroft refinement over symbol classes.**

    ```text
    inverse[c][t] = { s : table[s][c] = t }
    blocks = [accepting, rejecting]  (non-empty ones);  work = [smaller block]
    while work:
        A = pop(work)
        for each class c:
            touched = predecessors of A on c, grouped by their current block
            for each block B with touched part X, X != B:
                move X out of B into a new block
                if B was in work: add new block to work
                else: add the smaller of (B − X, X) to work
    ```

   Moving only the touched members makes a split cost O(|X|). The documented cost is O(classes × states × log states).
3. **Class coarsening.** Merge input classes whose columns agree in every minimal state.
4. **Canonical numbering.** BFS from the start block in ascending class order.

Finally the unique dead state (a rejecting state that cannot reach acceptance) is identified by a reverse search from the accepting states; it becomes `sink`. If more than one dead state remained, the code raises an internal error (unreachable by construction).

**Canonical identity.** The minimal complete DFA of a language is unique up to renaming, and steps 3–4 depend only on that automaton, so **patterns with equal languages yield equal `MinimizedDFA` values** — same classes, table, accepting set and sink.

**Worked example (exact).** Minimizing `ab*`: blocks `{0}`, `{1}`, `{2,3}` → 3 states.

![Figure 5.4: Subset DFA (left) and minimized DFA (right) for "ab*" (exact tables).](diagrams/dfa_ab_star.svg)

| Min state | on `[^ab]` | on `a` | on `b` | role |
|---|---|---|---|---|
| 0 | 1 | 2 | 1 | start |
| 1 | 1 | 1 | 1 | dead (sink) |
| 2 | 1 | 1 | 2 | accepting |

For `ab+` the DFA has 5 states and the minimized DFA 4 (DFA states 3 and 4 merge).

![Figure 5.5: Minimized DFA for "ab+" (exact table).](diagrams/min_ab_plus.svg)

## 5.8 Stage 8 — Language comparison set-up

**Purpose.** Prepare the two minimized DFAs for a joint search.

**Files.** `analysis/compare.py` (`analyze_patterns`), `automata/dfa.py` (`joint_classes`).

`analyze_patterns` runs Stages 5–7 for the old side and then the new side, keeping each finished product in a mutable `_Side` record so that metrics survive even if a later stage trips a budget. `joint_classes(old, new)` partitions 0..127 by the pair (old class, new class); characters in one joint class move both DFAs identically, so the search needs only one **representative** per joint class — its smallest code. Each DFA's rows are re-indexed by these representatives.

## 5.9 Stage 9 — Product-state exploration

**Purpose.** Find the shortlex-least added and removed witnesses, or prove a direction empty.

**File.** `analysis/compare.py` (`search_product`).

**Pseudocode (derived from the source).**

```text
search_product(old, new, budget):
    reps   = smallest code of each joint class (ascending)
    start  = (old.start, new.start);  admit pair 1;  seen = {start}
    examine(start)                    # "" is tested before any expansion
    queue  = [start]
    while queue and (added unknown or removed unknown):
        (o, n) = pop front;  every 256 pops: check deadline
        for rep in reps (ascending):
            (o2, n2) = (old.step(o, rep), new.step(n, rep))
            if (o2, n2) in seen: continue
            want_added   = added unknown   and n2 is not new's dead state
            want_removed = removed unknown and o2 is not old's dead state
            if not (want_added or want_removed): continue     # pruned
            admit("product_pairs", |seen| + 1)                # may raise BudgetExceeded
            seen.add((o2, n2)); parent[(o2,n2)] = (o,n); via[(o2,n2)] = rep
            examine((o2, n2))
            if both witnesses known: stop
            queue.append((o2, n2))

examine(o, n):
    if n accepting and o rejecting and added unknown:   added   = reconstruct path
    if o accepting and n rejecting and removed unknown: removed = reconstruct path
```

If the loop ends normally, every unresolved direction is **proved empty**. If both witnesses are found, *changed* is proved even though the product was not exhausted.

**Why the first witness is the shortlex-least (summary of the proof in the module docstring).** Let least(P) be the shortlex-smallest string that drives the product to pair P. FIFO order gives shortest first; expanding representatives in ascending order and letting the first discovery become the parent makes discovery order equal to the shortlex order of least(P), by induction on depth. The witness for a direction is least() of the *first discovered* pair satisfying it. Consequently a witness found before a budget trips is final, which is why an INCONCLUSIVE report may still carry a verified witness.

**Why pruning is safe.** In a minimized DFA the only state that cannot reach acceptance is its sink, and the sink is absorbing. A pair is skipped only when no unresolved direction could still be witnessed from it, and every pair reachable from a skipped pair is also skippable. So pruning never changes which pair is first discovered for a direction still being searched. (The language spec says "exhaust reachable product"; ISS-010 records that it should mention this pruning, which is equivalent in substance.)

**Worked example (exact; 3 pairs admitted).** Joint classes `[^ab]`, `a`, `b`, representatives `\x00`, `a`, `b`.

![Figure 5.6: Product BFS for "ab*" × "ab+" (exact run).](diagrams/product.svg)

| Step | Pair (old, new) | Old accepts | New accepts | Event |
|---|---|---|---|---|
| start | (0, 0) | no | no | examined; nothing |
| expand (0,0) on `\x00` | (1, 1) | — | — | pruned (both dead) |
| expand (0,0) on `a` | (2, 2) | yes | no | admitted; **removed = "a"** |
| expand (0,0) on `b` | (1, 1) | — | — | pruned |
| expand (2,2) on `\x00`, `a` | (1, 1) | — | — | pruned |
| expand (2,2) on `b` | (2, 3) | yes | yes | admitted (new side can still accept) |
| expand (2,3) on `\x00`, `a` | (1, 1) | — | — | pruned |
| expand (2,3) on `b` | (2, 3) | — | — | already seen |
| queue empty | | | | **added proved empty** |

`visited_pairs = 3`, matching the CLI output in Section 6.

**Complexity.** At most |Q_old| × |Q_new| pairs, each expanded over the joint classes (≤ 128), so O(|Q_old|·|Q_new|·k) time and memory for parents; in practice bounded by the 100000-pair budget and the deadline.

## 5.10 Stage 10 — Witness generation

`_reconstruct(key, parent, via)` walks parent links from the satisfying pair back to the start, collecting the representative codes, reverses them and joins them as characters. The empty string is produced when the start pair itself satisfies a direction (for example `\d+` → `\d*` gives added `""`). Witness length is bounded by the number of visited pairs; the docstring documents that one witness serializes to at most about 600 KB in the worst case. A witness is stored in a `Direction(complete, witness)` value object, which refuses a witness on an incomplete direction and non-ASCII witnesses.

## 5.11 Stage 11 — Verdict classification

`ComparisonReport.complete` derives the relation and booleans with `_derive` (table in Section 3.7). `ComparisonReport.inconclusive` sets all four to `None`. The constructor's `__post_init__` enforces the honesty rules:

- `COMPLETE` requires both directions complete, relation and booleans exactly equal to `_derive`'s result, no reason and `metrics.partial = false`;
- `INCONCLUSIVE` requires relation and all booleans `None`, a non-empty ASCII reason and `metrics.partial = true`.

So it is impossible, by construction, to build a report that claims equivalence without a completed search. The `reason` text is assembled only from the limit kind, the limit value and the pipeline stage, never from user input, for example: *"the DFA state budget (limit 2000) was exhausted during compilation of the old pattern; the comparison is inconclusive and no relation is claimed"*.

## 5.12 Stage 12 — Report generation

**Files.** `analysis/report.py`, `analysis/graphs.py`, `analysis/cases.py`.

- **Report.** `to_dict()` gives the schema of `docs/architecture/API.md`: `schema_version "1.0"`, `dialect "ascii-fullmatch-v1"`, `status`, `relation`, the three booleans, `added`, `removed`, `metrics` (per side `nfa_states`, `dfa_states`, `minimized_states`; `visited_pairs`; `partial`), `diagnostics`, `graphs`, `limits`, `reason`. `canonical_json` uses sorted keys, compact separators and `ensure_ascii`, and excludes elapsed time, so identical inputs give byte-identical JSON (NFR-003).
- **Graphs.** `graph_json` produces, per side and stage, `{kind, omitted, reason, states, start, accepting, sink, edges}`. Edges with the same endpoints are grouped and labelled with a readable character-set description (for example `any except a`, `epsilon`); labels are printable ASCII with escapes. A graph with more than 150 states or 1000 edges is omitted with a fixed reason; this never affects the verdict.
- **Case bundles.** `build_bundle` (COMPLETE analyses only) lists the added witness, the removed witness and up to 20 representative strings of length 0–3 enumerated in shortlex order over the joint-class representatives, each with `old_accepts`/`new_accepts` computed by the minimized DFAs and an origin such as `model:removed_witness`. `load_bundle` parses strictly as data (size ≤ 3 MiB before decoding, strict UTF-8, no duplicate keys, no NaN, exact keys and types); `check_bundle` re-compiles the patterns and re-checks every expectation.

## 5.13 Budgets and the INCONCLUSIVE path

**File.** `analysis/budget.py`.

One `Budget` is created per request, so its deadline covers both compilations and the search. Counted kinds are `nfa_states`, `dfa_states` and `product_pairs`, tracked per `(kind, side)`. The **trip rule** (decision D-009): a limit of *N* allows *N* units; `admit(kind, N+1)` raises `BudgetExceeded` before unit *N+1* exists. The deadline is checked every 256 admissions and at explicit points in each algorithm (worklist iterations, closures, refinement pops, every 256 dequeued product pairs). The clock fails closed: a non-finite or backwards reading makes `elapsed()` infinite, so the deadline trips rather than never tripping. Budgets are immutable after construction and cannot be raised above the defaults.

`analyze_patterns` catches `BudgetExceeded` from any stage, keeps the metrics and graphs of finished stages (`null` for the rest), and builds an INCONCLUSIVE report with any verified witness retained.

## 5.14 Tracing

**File.** `automata/trace.py`. `trace(automaton, text)` returns one state per prefix (`len(text) + 1` states, the start first) and whether the final state accepts. Input must be an exact `str` of at most 4096 characters, all ASCII (controls allowed). The CLI and HTTP trace use the **minimized** DFA, so state numbers match `graphs.<side>.minimized` in the compare report (decision D-078). Exact example: `ab+` on `"abb"` gives states `0 → 2 → 3 → 3`, accepted.

# Chapter 6 — Complete Worked Example

All values in this chapter are **exact implementation output** captured on 2026-11-15 unless marked as an illustration.

## 6.1 The patterns

- Original (old) pattern: `ab*` — an `a` followed by zero or more `b`.
- Modified (new) pattern: `ab+` — an `a` followed by one or more `b`.

Intuition: the only string the old pattern accepts and the new one does not is `"a"` (zero `b`s). The tool must *prove* this.

## 6.2 Tokens

| Old `ab*` | New `ab+` |
|---|---|
| `CharTok 97 [0,1)` | `CharTok 97 [0,1)` |
| `CharTok 98 [1,2)` | `CharTok 98 [1,2)` |
| `QuantTok min=0 max=None [2,3)` | `QuantTok min=1 max=None [2,3)` |
| `Punct EOF [3,3)` | `Punct EOF [3,3)` |

## 6.3 ASTs

```text
old: Concat [0,3)                         new: Concat [0,3)
       CharSet {a} [0,1)                         CharSet {a} [0,1)
       Repeat min=0 max=None [1,3)               Repeat min=1 max=None [1,3)
         CharSet {b} [1,2)                         CharSet {b} [1,2)
```

## 6.4 Automata construction

| Stage | Old `ab*` | New `ab+` |
|---|---|---|
| Thompson NFA | 6 states (start 0, accept 5) | 8 states (start 0, accept 7) |
| Symbol classes | `[^ab]`, `a`, `b` | `[^ab]`, `a`, `b` |
| Subset DFA | 4 states, accepting {2, 3}, sink 1 | 5 states, accepting {3, 4}, sink 1 |
| Minimized DFA | 3 states, accepting {2}, sink 1 | 4 states, accepting {3}, sink 1 |

New side NFA (exact):

```text
0 --a--> 1;  1 eps-> 2;  2 --b--> 3;  3 eps-> 4;  4 eps-> 5, 7;
5 --b--> 6;  6 eps-> 5, 7;  7 accept
```

New side subset DFA (exact; columns `[^ab]`, `a`, `b`):

| State | NFA subset | `[^ab]` | `a` | `b` | role |
|---|---|---|---|---|---|
| 0 | {0} | 1 | 2 | 1 | start |
| 1 | {} | 1 | 1 | 1 | sink |
| 2 | {1, 2} | 1 | 1 | 3 | |
| 3 | {3, 4, 5, 7} | 1 | 1 | 4 | accepting |
| 4 | {5, 6, 7} | 1 | 1 | 4 | accepting |

Minimization merges new-side states 3 and 4 (blocks `{0}`, `{1}`, `{2}`, `{3,4}`). The old side's tables are in Section 5.6–5.7.

## 6.5 Product exploration and witness

The product search (Section 5.9, Figure 5.6) admits three pairs: (0,0), (2,2), (2,3). Pair (2,2) is reached by `a`; there the old DFA accepts and the new rejects, so **removed = `"a"`**. The queue then empties without ever meeting a pair where the new side accepts and the old side rejects, so **added is proved empty**.

## 6.6 Final relationship and the tool's output

CLI (exact, exit code 1 because the language changed):

```text
$ python -m regex_change compare --old "ab*" --new "ab+"
Comparison (dialect ascii-fullmatch-v1: ASCII only, whole-string match)
old pattern: "ab*"
new pattern: "ab+"
status: COMPLETE
relation: narrowed - new accepts only strings old accepts, but fewer
added (accepted by new, rejected by old): none (proved)
removed (accepted by old, rejected by new): "a" (1 char)
old automata: NFA 6 states, DFA 4 states, minimized 3 states
new automata: NFA 8 states, DFA 5 states, minimized 4 states
visited product pairs: 3
```

JSON report (exact, `--json`, `graphs` and `limits` abbreviated here):

```json
{"added":{"complete":true,"witness":null},
 "diagnostics":[],"dialect":"ascii-fullmatch-v1","equivalent":false,
 "metrics":{"new":{"dfa_states":5,"minimized_states":4,"nfa_states":8},
            "old":{"dfa_states":4,"minimized_states":3,"nfa_states":6},
            "partial":false,"visited_pairs":3},
 "new_subset_old":true,"old_subset_new":false,"reason":null,
 "relation":"narrowed","removed":{"complete":true,"witness":"a"},
 "schema_version":"1.0","status":"COMPLETE", "graphs":{...}, "limits":{...}}
```

## 6.7 Explanation of the verdict

Added is empty and removed is non-empty, so by `_derive` the relation is **narrowed**: L(new) ⊂ L(old). `new_subset_old` is true and `old_subset_new` is false. This is a proof, not a sample: the search examined every product pair from which an unresolved difference could still be reached. A user can confirm it on the Trace tab: tracing `"a"` ends in old state 2 (accepting) and new state 2 (not accepting).

## 6.8 Second example — an INCONCLUSIVE result

The built-in example `[ab]*a[ab]{11}` → `[ab]*a[ab]{12}` asks about "the 12th / 13th character from the end is `a`". Its DFA needs about 2¹² states, more than the 2000-state budget. Exact output (exit code 3):

```text
$ python -m regex_change compare --old "[ab]*a[ab]{11}" --new "[ab]*a[ab]{12}"
status: INCONCLUSIVE
relation: unknown - a limit was reached, so no relation is claimed
reason: the DFA state budget (limit 2000) was exhausted during compilation of the old
        pattern; the comparison is inconclusive and no relation is claimed
added (accepted by new, rejected by old): unknown (search incomplete)
removed (accepted by old, rejected by new): unknown (search incomplete)
old automata: NFA 28 states, DFA not built, minimized not built
new automata: NFA not built, DFA not built, minimized not built
visited product pairs: 0
```

(The reason line is wrapped here for the page.) The old NFA finished (28 states), the old DFA tripped its budget, and the new side was never compiled. Nothing is claimed about the relation; in the web UI the regression-case download is disabled for this result.

# Chapter 7 — User Interface and User Experience

The screenshots in this chapter were captured from the real application (`python -m regex_change serve --port 8791`) with headless Chrome through Playwright on 2026-11-15: full-window views at 1280×900 CSS pixels, and Figures 7.5–7.8 as crops of the tab panel at 1100 pixels wide. The design concept is named **"Tracing paper"** in `docs/UI_UX_BLUEPRINT.md` (section 3): warm off-white paper, near-black ink, the old pattern in blue and the new pattern in red, like two sheets laid over each other.

![Figure 7.1: UI navigation and states (drawn from static/js).](diagrams/ui_nav.svg)

## 7.1 Main comparison workspace

![Figure 7.2: Empty workspace on first load.](figures/ui-01-empty.png)

The header holds the brand mark, a **dialect badge** (`ascii-fullmatch-v1`, opens the "Dialect and limits" sheet from `GET /api/dialect`), the **theme** button and the **keyboard shortcuts** button. Below are the two pattern sheets, the action row and the verdict band. Before any comparison the band shows "No comparison yet — Lift one sheet off the other." with quick example buttons.

## 7.2 Old and new pattern inputs

Each sheet has a labelled text input (`maxlength=256`, spell-check and autocorrect off) and a live counter such as `3/256`. **Examples** opens a keyboard-navigable menu of the six built-in pairs (equivalent, expanded, narrowed, changed, inconclusive and invalid). **Swap** (Alt+S) exchanges the two patterns. If an input changes after a comparison, a "Patterns changed since the last comparison. Press Compare." notice appears and previous results are marked stale.

## 7.3 Compare operation and verdict display

**Compare** (Ctrl+Enter, or Cmd+Enter on macOS) sends `POST /api/compare`. The verdict band (`aria-live="polite"`) shows a "Comparing…" state and then the result. Each verdict has a word, an icon shape and a text line, so status is not conveyed by colour alone.

![Figure 7.3: Narrowed verdict and the Differences tab for ab* → ab+.](figures/ui-02-narrowed-diff.png)

![Figure 7.4: Equivalent verdict for a|b → [ab].](figures/ui-09-equivalent.png)

## 7.4 Differences tab and witness representation

The Differences tab has one row per direction: **Added** (new accepts, old rejects) and **Removed** (old accepts, new rejects). Each row shows one of four states derived from the report (decision D-071): a proved witness ("shortest example, proved"), "None, proved", "Unknown" (direction incomplete), or a proved witness inside an INCONCLUSIVE result. The empty string is shown explicitly and announced as "empty string"; control characters are shown escaped, and **Copy** gives escaped text while **Copy raw** pastes the characters themselves. **Trace this** opens the Trace tab with the witness filled in.

## 7.5 Trace tab

![Figure 7.5: Trace tab result area — "abb" traced through both patterns (cropped to the result panel).](figures/ui-03-trace.png)

The user types an input (up to 4096 ASCII characters; an empty box traces `""`), sees an escaped view and quick chips (witnesses, empty string), and presses **Trace** (Ctrl+Enter). The UI sends `POST /api/trace` twice, first for the old pattern and then for the new one. A summary ("Both accept", "Only old accepts", …) is followed by a per-side table: step, consumed character, minimized-DFA state, and a final accept/reject line. Long traces are windowed (200 rows with "Show all"). **Show in Automata** opens the Minimized DFA of that side with the state highlighted.

## 7.6 Automata tab, graph visualization and table fallback

![Figure 7.6: Automata tab — old side, minimized DFA graph (cropped to the tab panel).](figures/ui-04-automata-graph.png)

Segmented controls choose the side (Old/New) and the stage (NFA, DFA, Minimized DFA). The graph is an SVG built with `createElementNS` from the report's `graphs` data: circles for states, double rings for accepting states, a dashed outline labelled "dead" for the sink, a "start" arrow, and edge labels with parallel edges merged using " | ". A text summary states the number of states and edges, the start, accepting and dead states. Note: in the captured graph the "dead" tag below state 1 overlaps the loop label of state 2; this is a cosmetic layout overlap in the real application, not a data error.

![Figure 7.7: The same automaton as a transition table ("Show as table"; tab panel).](figures/ui-05-automata-table.png)

**Show as table** switches to an accessible transition table (State, Role, "On characters → next state"). The UI mirrors the diagram limits (150 states, 1000 edges). If a stage was not built (INCONCLUSIVE) it shows "Not built"; if the server omitted a large graph it shows "Omitted: reason". For omitted stages there is **no table fallback**, because the server sends no states or edges (ISS-019, open).

## 7.7 Metrics tab

![Figure 7.8: Metrics tab (tab panel) for ab* → ab+.](figures/ui-06-metrics.png)

A "States per stage" table (NFA, DFA, minimized; old and new) plus product pairs visited, and a "Limits used" table with progress bars against the allowed values; "limit reached" is shown in text. "not built" means the report has `null` for that stage.

## 7.8 Export functionality

**Download report JSON** saves the last report (always available after a comparison). **Download regression cases** calls `POST /api/export` and saves `regex-change-cases.json`; it is disabled for INCONCLUSIVE results with the explanation "an inconclusive result cannot become trusted test cases". An explanatory line reminds the user that the cases are generated from the model and are not an independent proof of intent.

## 7.9 Invalid-pattern handling

![Figure 7.9: Invalid pattern — lookahead is not supported.](figures/ui-08-invalid.png)

A 422 response puts the band into "Not compared — Fix … first", keeps exactly what the user typed, and shows each diagnostic under the relevant field with its 1-based column range and message.

## 7.10 INCONCLUSIVE states

![Figure 7.10: INCONCLUSIVE result with reason and "Unknown" directions.](figures/ui-07-inconclusive.png)

The band uses a dashed, hatched style and a question-mark icon with the label "Could not prove — a limit was reached", the word **Inconclusive**, the sentence "No relation is claimed", and the server's reason. Both directions show "Unknown. The search stopped before it could tell."

## 7.11 Keyboard navigation and accessibility

Implemented features (from `static/index.html` and `static/js`): a "Skip to the workspace" link; real `<label>` elements; ARIA tabs with arrow-key navigation (`view/tabs.js`); a menu button with arrow keys, Escape and Tab handling (`view/menu.js`); native `<dialog>` sheets with focus trapping and focus return (`view/dialogs.js`, defect ISS-025 fixed); global shortcuts Ctrl/Cmd+Enter (compare or trace), Alt+S (swap) and `?` (shortcuts sheet); polite live regions for the verdict, trace and toasts; scrollable graph regions that are keyboard-focusable; and non-colour status cues. Recorded evidence (T08d/T08e) measured contrast, focus visibility, 320 px reflow, text-spacing and forced colours **in Chrome on Windows only**; no screen reader, axe or Lighthouse run was performed (ISS-020).

## 7.12 Theme selection

![Figure 7.11: Dark theme with a "changed" verdict (a|b → b|c).](figures/ui-10-changed-dark.png)

The theme button cycles **System → Light → Dark**. The choice is the only value the page stores (`localStorage` key `regex-change-theme`); `theme-init.js` applies it before first paint to avoid a flash.

![Figure 7.12: Dialect and limits sheet (dark theme).](figures/ui-11-dialect-dark.png)

# Chapter 8 — CLI and HTTP API

## 8.1 Launching the application

On the development machine (Windows), the simplest way is to double-click **`run.bat`** in the project folder. It uses the project's `.venv`, starts the web interface on `http://127.0.0.1:8765/`, opens the browser, and reports if the server is already running. Press Ctrl+C in its window to stop. By hand:

```text
.venv\Scripts\python.exe -m regex_change serve            (default port 8765)
.venv\Scripts\python.exe -m regex_change serve --port 8766
```

Use `127.0.0.1`, not `localhost`: the server listens on IPv4 only (ISS-017). `python -m regex_change` is recommended over the `regex-change.exe` launcher, which Windows Application Control blocked intermittently on this machine (ISS-012).

## 8.2 CLI commands and options

```text
regex-change compare --old PATTERN --new PATTERN [--json] [--output FILE] [--force]
regex-change trace   --pattern PATTERN --input TEXT [--json]
regex-change export  --old PATTERN --new PATTERN --output FILE [--force]
regex-change check-cases FILE
regex-change serve   [--port PORT]
```

Text output is ASCII; user strings are quoted and escaped; the empty string is shown as `"" (empty string)`; a missing witness is `none (proved)` or `unknown (search incomplete)`. Diagnostics are printed as `<side> column(s) A-B [code]: message` with 1-based columns.

## 8.3 Exit codes

| Command | 0 | 1 | 2 | 3 | 4 |
|---|---|---|---|---|---|
| compare | equivalent | language changed (expanded/narrowed/changed) | invalid pattern, usage, output file problem | INCONCLUSIVE | internal error |
| trace | traced (accepted or not) | — | invalid pattern/input/usage | limit | internal |
| export | bundle written | — | invalid/usage/output | INCONCLUSIVE (no file written) | internal |
| check-cases | all cases match | at least one mismatch | unreadable/malformed bundle or invalid pattern | limit | internal |
| serve | stopped by Ctrl+C/signal | — | invalid or unavailable port | — | internal |

## 8.4 Sample outputs (exact)

Equivalent, exit 0:

```text
$ python -m regex_change compare --old "a|b" --new "[ab]"
status: COMPLETE
relation: equivalent - both patterns accept exactly the same strings
added (accepted by new, rejected by old): none (proved)
removed (accepted by old, rejected by new): none (proved)
old automata: NFA 6 states, DFA 4 states, minimized 3 states
new automata: NFA 2 states, DFA 3 states, minimized 3 states
visited product pairs: 2
```

Changed, exit 1: `relation: changed`, added `"c"`, removed `"a"`, 4 product pairs.

Invalid, exit 2:

```text
$ python -m regex_change compare --old "(?=a)" --new "a"
regex-change: error: invalid pattern(s); nothing was compared
  old (as typed): "(?=a)"
  old columns 1-2 [unsupported_syntax]: '(?' constructs (non-capturing groups,
  lookaround, inline flags) are not supported; plain '(...)' groups capture nothing
```

Trace, exit 0:

```text
$ python -m regex_change trace --pattern "ab+" --input "abb"
status: COMPLETE
states (minimized DFA, one per prefix): 0 -> 2 -> 3 -> 3
result: accepted (the whole input matches)

$ python -m regex_change trace --pattern "ab+" --input "abb" --json
{"accepted":true,"dialect":"ascii-fullmatch-v1","input_length":3,"pattern_valid":true,
 "reason":null,"schema_version":"1.0","states":[0,2,3,3],"status":"COMPLETE"}
```

Export and re-check, both exit 0:

```text
$ python -m regex_change export --old "ab*" --new "ab+" --output cases.json
wrote 21 case(s) to "cases.json"
relation: narrowed
note: the expectations were generated from the model of these two patterns; they are
not independent proof of intended behaviour. Review every case before relying on it.

$ python -m regex_change check-cases cases.json
checked 21 case(s) from "cases.json"
result: all 21 case(s) match
```

The bundle begins with the removed witness, then representatives in shortlex order over the representative codes `\x00`, `a`, `b`:

```json
{"schema_version":"1.0","dialect":"ascii-fullmatch-v1","old":"ab*","new":"ab+",
 "cases":[{"input":"a","old_accepts":true,"new_accepts":false,"origin":"model:removed_witness"},
          {"input":"","old_accepts":false,"new_accepts":false,"origin":"model:representative"},
          {"input":"\u0000","old_accepts":false,"new_accepts":false,"origin":"model:representative"},
          ... 18 more ...]}
```

(The real file is indented with two spaces; it is compacted here.)

## 8.5 HTTP endpoints, requests and responses

Request bodies must be strict UTF-8 JSON objects with exactly the endpoint's keys, each a string. Responses are the same canonical JSON the CLI prints. Observed during the writing of this report against a local server on port 8791:

| Request | Status | Body (abridged) |
|---|---|---|
| `GET /api/dialect` | 200 | `{"dialect":"ascii-fullmatch-v1","limits":{"case_count":100,…,"worker_timeout_seconds":5.0},"schema_version":"1.0"}` |
| `POST /api/compare {"old":"ab*","new":"ab+"}` | 200 | full ComparisonReport (`relation":"narrowed"`) |
| `POST /api/compare {"old":"^a","new":"a"}` | 422 | `{"diagnostics":[{"code":"unsupported_syntax","start":0,"end":1,"side":"old",…}],"status":"INVALID",…}` |
| `POST /api/compare {"old":"a"}` | 422 | `invalid_request`: "request body is missing the field new" |
| POST with `Content-Type: text/plain` | 415 | `{"message":"content type must be application/json","status":"ERROR"}` |
| POST with `Origin: http://evil.example` | 403 | `{"message":"forbidden","status":"ERROR"}` |
| GET with `Host: example.com` | 400 | `{"message":"bad request","status":"ERROR"}` |
| `POST /api/trace {"pattern":"ab+","input":"abb"}` | 200 | `{"accepted":true,…,"states":[0,2,3,3],"status":"COMPLETE"}` |
| `POST /api/export {"old":"ab*","new":"ab+"}` | 200 | bundle, header `content-disposition: attachment; filename="regex-change-cases.json"` |

## 8.6 Error handling

| Code | Meaning (from `docs/architecture/API.md`, implemented in `web.py`) |
|---|---|
| 200 | COMPLETE or INCONCLUSIVE result (a worker timeout is INCONCLUSIVE with reason "worker timeout") |
| 400 | bad or repeated Host; malformed or conflicting Content-Length |
| 403 | POST with a foreign Origin or a cross-site `Sec-Fetch-Site` |
| 404 / 405 | unknown path / wrong method |
| 408 | body not complete within 10 s |
| 413 | body above 32 KiB, checked before parsing |
| 415 | POST not `application/json` |
| 422 | invalid pattern, invalid trace input, or invalid request shape |
| 429 | another analysis is running (`Retry-After: 1`) |
| 500 | unexpected failure; fixed body, no stack trace |
| 503 | more than 16 concurrent connections (uvicorn) |

Every non-422 error body is `{"status":"ERROR","message":<fixed text>}`; messages never echo request content. The extra codes 400, 403, 404, 405, 408, 415 and 503 were added during development and approved by the user for documentation on 2026-11-14 after verification.

## 8.7 Worker timeout handling and resource limits

See Section 4.8 and Table 4.11. In short: one analysis at a time, a fresh spawned process, a 5-second hard timeout with terminate → kill → join cleanup before answering, and the cooperative 2-second analysis budget inside. The release code review notes that the 5 seconds include process start-up, so a heavily loaded machine may answer "worker timeout" for work that would fit the budget — safe, never a false verdict.

## 8.8 Localhost-only deployment

The server binds a socket to `127.0.0.1` itself (`web.bind_socket`) and has no host option. There is no hosting, container, database or deployment configuration, by design (SRS "Reliability/deployment": "Local serve command only. No production hosting/deployment.").

## 8.9 How the frontend talks to the backend

`static/js/api.js` uses `fetch` with same-origin URLs and JSON bodies to `GET /api/dialect`, `POST /api/compare`, `POST /api/trace` and `POST /api/export`. The browser automatically sends the same-origin `Origin` and `Sec-Fetch-Site` headers that the guard expects. The CSP's `connect-src 'self'` prevents the page from contacting any other origin. For export, the client checks the response status (or the `Content-Disposition` header) before saving, because an INCONCLUSIVE export returns a report with HTTP 200 and no attachment.

# Chapter 9 — Testing and Quality Assurance

All numbers in this chapter are quoted from the project's evidence files. They were **not** re-run while writing this report. Separate runs are reported separately; their totals must not be added together.

## 9.1 Test environment

One machine: Windows 11 Home 10.0.26300, CPython 3.15.2, Node 24.19.0, Chrome 157, Playwright 1.65.2 (`TESTING_AND_VERIFICATION_REPORT.md`, 2026-11-15). Nothing was run on Linux, macOS, Python 3.12–3.14, Firefox, Safari or WebKit.

## 9.2 Test organisation

| Directory | Files | Kind |
|---|---|---|
| `tests/unit/` | 14 | lexer, parser, validation, fixtures, NFA, DFA, minimize, trace, budget, compare, report, graphs, cases, oracle cross-checks |
| `tests/integration/` | 6 | CLI, web, worker, static files, CSS classes, UI logic |
| `tests/qa/` | 6 | acceptance tests for tasks T02–T07 |
| `tests/browser/` | 9 test files + conftest | real-browser tests (Chrome or Playwright Chromium) |
| `tests/ui/` | 5 Node tests + 1 Python | UI logic in Node (`*.test.mjs`) and contrast modelling |
| `tests/test_smoke.py` | 1 | smoke test |

**Oracle and property testing.** `tests/unit/test_automata_oracle.py` compares the DFA, a direct NFA simulation and Python `re` (tests only) on every string over the test alphabet up to length 5, and uses Hypothesis for generated cases. Hypothesis is also used in the NFA, DFA, minimize, trace, compare and fixture tests.

## 9.3 Recorded full-suite results

| Run | Environment | Result |
|---|---|---|
| MAIN, working tree (release-check) | dev `.venv` | **3477 passed, 3 skipped**, exit 0, 476 s |
| DevOps, clean clone of `c8b85b2` | dev `.venv` | 3477 passed, 3 skipped, exit 0, 491 s |
| Fresh venv without lock file (fastapi 0.163.0), clean run | scratch venv | **3478 passed, 1 failed, 3 skipped**, 0 errors, 750 s |
| Earlier T09 run | dev `.venv` | 3474 passed, 3 skipped |
| `tests/unit` subset | scratch venv | 1123 passed, 16 s |

The 3 skips are POSIX-only tests (two FIFO tests and one permission-bit test) that cannot run on Windows. The 3477 count includes more than 71 real-Chrome browser tests and 27 Node UI-logic tests. A first run in the fresh venv was contaminated by concurrent mutation checks and is explicitly **not counted**. The one failure in the fresh-venv run is the timing test ISS-034 (Section 9.10).

## 9.4 Unit, integration, CLI and API testing

Unit tests cover each pipeline stage, including hand-checked fixtures from `docs/acceptance-cases.json`, budget trip rules and the report invariants. CLI tests in `tests/integration/test_cli.py` and `tests/qa/test_t06_acceptance.py` check exit codes, output formats and file handling; web and worker tests (`test_web.py`, `test_worker.py`, `test_t07_web_acceptance.py`) check the HTTP status codes, guards, timeouts and single-slot behaviour. Live HTTP probes recorded in the release-check: good compare 200; bad Host 400; bad Origin 403; cross-site `Sec-Fetch-Site` 403; `text/plain` 415; Content-Length 32769 → 413; chunked 40000 bytes → 413; `/static/../pyproject.toml` 404; unsupported syntax 422; `(.{0,100}){19}` vs `{18}` 200 in 1.12 s; stalled body 408.

## 9.5 Browser end-to-end testing

`tests/browser/` drives the real UI in headless Chrome: core compare flow and state (T08a), trace (T08b), automata (T08c), accessibility (T08a/T08d), follow-up behaviour (T08b), user journeys including a keyboard journey and privacy checks (T08e), and hostile labels (release). `test_release_hostile_labels.py` feeds labels containing `< > & " '` and markup-like text through every side and stage of the Automata tab: 2 passed, and the test was shown to fail under two deliberate mutations of `automata.js` (then reverted). This closed ISS-006.

## 9.6 Security testing

Security audit (independent, static, frozen `c8b85b2`): **PASS**, no high or medium findings; lows: no OS memory cap on the worker, mutable CI action tags, unpinned runtime dependency floors. `pip-audit` reported "No known vulnerabilities found". A T08e static crawl checks that the JavaScript contains no `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval` or `new Function`, and that the CSP is on every asset.

## 9.7 Accessibility testing

Recorded (T08a, T08d, T08e): labels, keyboard operation, focus visibility, contrast (modelled from CSS in `tests/ui/test_t08d_contrast.py`), 320 px reflow, WCAG 1.4.12 text spacing and forced colours, all in Chrome on Windows. **Not performed:** screen readers, axe, Lighthouse, real Windows High Contrast, other browsers, touch devices (ISS-020, ISS-026).

## 9.8 Performance testing

`scripts/benchmark.py --installed --runs 5` (DevOps): in-process median 0.99 ms; HTTP median 120 ms, p95 186 ms; **90/90 samples COMPLETE and within 2 s**. A later short run (`--runs 2 --no-http`): p95 3.56 ms, 36/36 COMPLETE within 2 s. The project states these are for one machine and its own small demo corpus and are **not a general performance claim**. The near-budget pair used by ISS-034 takes 1.20–1.73 s when the machine is idle.

## 9.9 Packaging verification and independent reviews

- `python -m build` produced a wheel (55 entries, including `py.typed` and 26 static files; no tests, docs or scripts) and an sdist (72 entries). A wheel-only install in a fresh venv passed `pip check`; `scripts/wheel_smoke.py` reported 23 PASS (run through `python -m regex_change` because the launcher was blocked in that venv, ISS-012).
- ruff, ruff format (60 files), mypy on `src` (23 files), `pip check`, `scripts/verify.py`, `scripts/check_environment.py`: all exit 0.
- Code review (static, independent): **PASS** with four low findings; a second review of the new test, the dialog focus fix and the T08d/T08e tests: **PASS** with 10 low findings (ISS-033).
- Requirements audit: every FR/NFR mapped; it judged the project **not release-ready** because of CI (NFR-004), the FR-009 omitted-stage fallback, the missing LICENSE and stale docs (the stale docs were then fixed).

## 9.10 Known flaky test and unverified environments

- **ISS-034 (medium, test robustness):** `test_near_budget_pair_completes_end_to_end_with_default_budget` deliberately uses the real 2-second deadline. It failed in both fresh-venv full runs while the machine had about 37% background CPU load, and passed in the earlier full runs, 6/6 isolated runs and the unit subset. The product behaved correctly (it returned INCONCLUSIVE, never a false verdict). A decision between weakening the test and changing the approved budget is left to the user.
- **Unverified:** CI (never executed), Linux, macOS, Python 3.12–3.14, Firefox, Safari, WebKit, screen readers, a memory-peak probe, and an end-to-end trace of a witness longer than 4096 characters (ISS-009).

## 9.11 Release decision

`docs/FINAL_ENGINEERING_REPORT.md` (2026-11-15) records **CONDITIONAL PASS**: complete and verified locally against the approved scope, but not unconditionally releasable because CI never ran (NFR-004) and the fresh-dependency run had the ISS-034 failure. The user then chose to **finalize for local use only** (`KNOWN_ISSUES_AND_REMAINING_WORK.md`, "Local-use finalization"); the open conditions remain conditions for any public release.

# Chapter 10 — Limitations and Future Scope

## 10.1 Supported dialect versus PCRE

regex-change supports a deliberately small dialect. It has no backreferences, lookahead/lookbehind, inline flags, non-capturing group syntax `(?:…)`, lazy or possessive quantifiers, anchors, word boundaries, Unicode classes or capture extraction. Patterns written for PCRE, JavaScript or Python `re` must be translated; unsupported syntax is rejected with a diagnostic rather than approximated. Backreferences in particular take regular expressions beyond regular languages, so the automata approach could not decide them anyway.

## 10.2 ASCII and whole-string semantics

The alphabet is ASCII 0–127; non-ASCII characters in patterns, trace inputs or bundles are rejected. Matching is always whole-string. A pattern that a developer uses with `re.search` (substring search) has different semantics; to compare search-style patterns the user must make the surrounding context explicit (for example `.*(…).*`, remembering that `.` excludes line feed).

## 10.3 Resource budgets and INCONCLUSIVE outcomes

Some short patterns have very large DFAs (the "k-th character from the end" family in Section 6.8 needs about 2ᵏ states). Such comparisons return INCONCLUSIVE once the 2000-state, 5000-state, 100000-pair or 2-second limits are reached. The limits cannot be raised by a request in v0.1. They are operational guardrails, not a formal performance or memory-safety proof (`LANGUAGE_SPEC.md`). There is no memory budget; the measured peak on an adversarial pattern was 23.4 MB (ISS-007), and the web worker has no OS memory cap (ISS-016).

## 10.4 Performance limitations

Pure Python is used for inspectability, not speed. Performance was measured only on one machine for the project's own corpus. Timing near the 2-second deadline varies with machine load (ISS-034), and the 5-second web timeout includes process start-up.

## 10.5 Platform and browser verification coverage

Verified only on Windows 11 with CPython 3.15.2 and Chrome 157. The CI workflow (`.github/workflows/ci.yml`) has never run because no remote exists (ISS-002, ISS-029). Linux, macOS, Python 3.12–3.14 and other browsers are unverified, although NFR-004 asks for Windows/Linux CI verification.

## 10.6 Known issues still open (selection)

| ID | Severity | Summary |
|---|---|---|
| ISS-002 / ISS-029 | medium | CI never executed |
| ISS-012 | medium | console launcher intermittently blocked by Windows Application Control |
| ISS-019 | low | no transition-table fallback for omitted graph stages (FR-009 partial) |
| ISS-020 / 026 | low–medium | accessibility measured in Chrome on Windows only |
| ISS-030 | low | no LICENSE file |
| ISS-034 | medium | near-budget timing test fails under background load |
| ISS-009 | open part | end-to-end trace of a witness longer than 4096 characters not verified |
| ISS-010, 011, 013 | low (docs) | documentation precision items (pruning note, `limits`/`graphs` shape, output-file notes) |
| ISS-015, 017, 018, 023 | low (accepted) | single worker slot, `localhost`/IPv6 mismatch, no write timeout, 16-connection cap |
| ISS-021, 022 | low | no print stylesheet; tight tabs at 320 px with text-spacing override |
| ISS-032, 033 | low | scripts lint findings; review low findings |

The authoritative register is `docs/KNOWN_ISSUES.md`.

## 10.7 Restrictions of the local deployment

Single user on one machine; one analysis at a time; IPv4 loopback only; no persistence (reports and cases are saved only when the user downloads them); no authentication (not needed for a loopback tool, but any local process can use the port, ISS-015).

## 10.8 Documentation discrepancies found while writing this report

| Location | Discrepancy | Reality (verified) |
|---|---|---|
| `docs/architecture/ARCHITECTURE.md` | lists modules as "Proposed modules (future implementation, not shipped application)" | all listed modules exist and are implemented, plus `analysis/graphs.py` |
| `README.md` | "T09 (release validation) is in progress" | T09 local parts are complete; CI part not run; project finalized for local use |
| `docs/SRS.md` NFR-004 | "Windows/Linux installation and execution verified in CI" | CI never ran (acknowledged in KNOWN_ISSUES) |
| `docs/LANGUAGE_SPEC.md` | "Exhaust reachable product to prove no witness" | the search also prunes provably useless pairs; equivalent in substance (ISS-010) |
| `ComparisonReport.diagnostics` | field exists in the schema | always `[]` in reports; diagnostics appear in the INVALID envelope instead (D-043, ISS-008) |
| Request for this report | asks for an "SDS" and "five relations" | there is no separate SDS file (design lives in `ARCHITECTURE.md`, `API.md`, `UI_UX_BLUEPRINT.md`, `DECISIONS.md`); there are four relations plus the INCONCLUSIVE status |

## 10.9 Future scope (not implemented)

The following are possible improvements. **None of them is implemented.** Several would change approved scope or architecture and would need explicit approval (`CLAUDE.md`).

1. Run CI on Linux, Windows and macOS and Python 3.12–3.14; pin CI action SHAs; add a dependency constraints file.
2. Provide a transition-table fallback for omitted graph stages (needs an API/engine change, ISS-019).
3. Add a LICENSE.
4. Make the near-budget timing test robust, or revisit the budget (ISS-034).
5. Screen-reader, axe and multi-browser accessibility passes; a print stylesheet.
6. An optional memory budget or OS-level limit for the worker.
7. Dialect extensions such as a search mode, Unicode, or `(?:…)` syntax (SRS: requires an explicit scope change and new tests).
8. Faster implementations (for example a compiled backend), which the SRS currently excludes.

# Chapter 11 — Conclusion

**Problem solved.** regex-change answers, with proof, how a change to a regular expression changes the set of strings it accepts — something a handful of hand-picked tests can never establish. It reports *equivalent*, *expanded*, *narrowed* or *changed*, gives the shortest, alphabetically first example string for each direction or proves that none exists, and says INCONCLUSIVE instead of guessing when a limit is reached.

**What was implemented.** A complete compiler-style pipeline written within the project: a mode-aware lexer, a recursive-descent parser producing an immutable span-carrying AST, structural validation, Thompson ε-NFA construction with ε-closure, subset construction over symbol classes with an explicit sink, Hopcroft minimization with canonical numbering, a pruned product breadth-first search with shortlex-least witness reconstruction, deterministic JSON reports, bounded graph data, tracing, and strict regression-case export and re-checking. These are exposed through a five-command CLI, a hardened loopback HTTP API with a process-isolated worker, and an accessible browser workspace.

**Compiler concepts applied.** Lexical analysis, syntax analysis, ASTs, semantic validation with diagnostics, intermediate representations (NFA, DFA), optimisation (minimization), and analysis by graph search — the same layering found in compilers, applied to regular languages.

**What the evidence shows.** On one Windows 11 machine with CPython 3.15.2 and Chrome 157, the full suite recorded 3477 passed and 3 skipped (POSIX-only), including oracle cross-checks against Python `re`, property tests, CLI/HTTP acceptance tests and real-browser tests; a fresh-dependency run recorded one timing-test failure (ISS-034) with correct product behaviour. Static code review and security audit passed. The evidence does **not** cover other operating systems, Python versions or browsers, and CI has never run.

**Educational and practical contribution.** Educationally, every stage of the textbook pipeline can be seen running on the user's own patterns through the Trace and Automata views and the JSON report. Practically, a developer can check a regex edit before merging it, get a concrete counterexample, and keep the result as a regression-case bundle.

**Current status.** Finalized for **local use** on the development computer (decision recorded 2026-11-15), with a CONDITIONAL PASS release decision whose open conditions (CI, FR-009 fallback, LICENSE, launcher blocking, ISS-034) apply only to a public release.

# Appendix A — Project Directory Structure

```text
regex-change-environment/
├── run.bat                      Windows launcher (uses .venv, python -m regex_change serve)
├── pyproject.toml               package metadata, dependencies, tool settings
├── requirements-dev.lock        pinned development dependencies
├── README.md, HOW_TO_RUN.md, INSTALLATION.md
├── IMPLEMENTATION_REPORT.md, TESTING_AND_VERIFICATION_REPORT.md,
│   KNOWN_ISSUES_AND_REMAINING_WORK.md, FEATURE_IMPLEMENTATION_MATRIX.md,
│   TECHNICAL_CHANGELOG.md
├── src/regex_change/
│   ├── __main__.py, cli.py, web.py, worker.py
│   ├── language/   tokens.py lexer.py parser.py ast.py validation.py
│   ├── automata/   models.py nfa.py dfa.py minimize.py trace.py
│   ├── analysis/   budget.py compare.py report.py graphs.py cases.py
│   └── static/     index.html  css/  img/  js/  js/view/
├── tests/          unit/ integration/ qa/ browser/ ui/ test_smoke.py
├── scripts/        verify.py check_environment.py benchmark.py wheel_smoke.py run_local.py ...
└── docs/
    ├── SRS.md LANGUAGE_SPEC.md APPROVAL.md DECISIONS.md KNOWN_ISSUES.md ...
    ├── architecture/ ARCHITECTURE.md API.md
    ├── evidence/     T01.md ... T09.md PACKAGE_VALIDATION.md
    └── final_report/ this report (Markdown, PDF, build script, diagrams/, figures/)
```

# Appendix B — Installation and Running

Requirements: Python 3.12 or newer (verified only with CPython 3.15.2 on Windows).

```text
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

Then double-click `run.bat`, or run `.venv\Scripts\python.exe -m regex_change serve` and open `http://127.0.0.1:8765/`. Troubleshooting (from `HOW_TO_RUN.md`): if port 8765 is in use, run `run.bat 8766`; if `localhost` does not load, use `127.0.0.1`; "Another comparison is running" means the single worker slot is busy.

# Appendix C — Important Commands

| Purpose | Command |
|---|---|
| Compare | `python -m regex_change compare --old "ab*" --new "ab+"` |
| Compare as JSON to a file | `python -m regex_change compare --old OLD --new NEW --json --output report.json` |
| Trace | `python -m regex_change trace --pattern "ab+" --input "abb"` |
| Export cases | `python -m regex_change export --old OLD --new NEW --output cases.json` |
| Re-check cases | `python -m regex_change check-cases cases.json` |
| Serve UI | `python -m regex_change serve [--port PORT]` |
| Lint / format / types | `python -m ruff check .`, `python -m ruff format --check .`, `python -m mypy src` |
| Structure checks | `python scripts/verify.py`, `python scripts/check_environment.py` |
| Tests | `python -m pytest` (full suite took about 8 minutes on the test machine) |
| Rebuild this report | `.venv\Scripts\python.exe docs\final_report\build_report.py` |

PowerShell and CMD quoting: wrap patterns in double quotes; inside CMD, `|`, `^`, `&`, `<` and `>` are safe within double quotes.

# Appendix D — Regex Syntax Quick Reference

| Write | Matches |
|---|---|
| `abc` | exactly "abc" |
| `a\|b` | "a" or "b" |
| `a*` `a+` `a?` | zero or more, one or more, zero or one "a" |
| `a{3}` `a{2,4}` `a{2,}` | exactly 3, 2 to 4, at least 2 (bounds ≤ 100) |
| `.` | any ASCII character except line feed |
| `[a-z0-9_]` `[^ ]` | class; negated class |
| `\d` `\w` `\s` `\D` `\W` `\S` | digit, word character, whitespace, and complements |
| `\.` `\*` `\(` `\[` `\-` | literal metacharacters |
| `\n` `\r` `\t` `\x41` | control characters and hex codes up to `\x7F` |
| `(ab)+` | grouping (no capture) |
| `` (empty) | the empty string only |

# Appendix E — Key API Examples

```text
GET  /api/dialect
POST /api/compare  Content-Type: application/json   {"old":"\\d+","new":"\\d*"}
POST /api/trace    Content-Type: application/json   {"pattern":"ab+","input":"abb"}
POST /api/export   Content-Type: application/json   {"old":"ab*","new":"ab+"}
```

Note that a backslash inside a JSON string must itself be escaped (`"\\d+"` is the pattern `\d+`). Non-browser clients may omit `Origin`; if they send one it must be `http://127.0.0.1:PORT` or `http://localhost:PORT`.

# Appendix F — Glossary

| Term | Meaning |
|---|---|
| Alphabet | the symbols strings are made of; here ASCII codes 0–127 |
| AST | abstract syntax tree; the parsed structure of a pattern |
| BFS | breadth-first search; explores a graph level by level |
| Canonical | numbered in a fixed, input-independent order so equal things compare equal |
| DFA | deterministic finite automaton; one transition per state and symbol |
| Dead state / sink | rejecting state from which acceptance is unreachable |
| ε (epsilon) | the empty string; an ε-move consumes no input |
| ε-closure | all states reachable by ε-moves alone |
| Full match | the whole input must match, not a substring |
| INCONCLUSIVE | a limit stopped the analysis before a proof; nothing is claimed |
| Language | the set of strings a pattern accepts |
| Minimization | merging equivalent DFA states into the smallest DFA |
| NFA | nondeterministic finite automaton, may have ε-moves and choices |
| Product automaton | runs two automata in parallel on pairs of states |
| Shortlex order | shorter strings first, then character-by-character code order |
| Symbol class | set of characters that every transition treats the same way |
| Witness | a string accepted by exactly one of the two patterns |

# Appendix G — References

Project sources (all in the repository):

1. `docs/SRS.md` — Software Requirements Specification v0.1, approved 2026-11-14.
2. `docs/LANGUAGE_SPEC.md` — ASCII full-match dialect v1.
3. `docs/architecture/ARCHITECTURE.md` v0.1 and `docs/architecture/API.md` v1.
4. `docs/APPROVAL.md`, `docs/DECISIONS.md`, `docs/UI_UX_BLUEPRINT.md`.
5. `docs/KNOWN_ISSUES.md`, `KNOWN_ISSUES_AND_REMAINING_WORK.md`.
6. `TESTING_AND_VERIFICATION_REPORT.md`, `docs/FINAL_ENGINEERING_REPORT.md`, `docs/evidence/T01.md`–`T09.md`.
7. Source code under `src/regex_change/` at commit `ef99dae`.

Background literature for the classical algorithms named in the code (standard textbook and original sources; listed for orientation, not quoted):

8. K. Thompson, "Programming Techniques: Regular expression search algorithm," *Communications of the ACM*, 11(6), 1968.
9. M. O. Rabin and D. Scott, "Finite Automata and Their Decision Problems," *IBM Journal of Research and Development*, 3(2), 1959 (subset construction).
10. J. E. Hopcroft, "An n log n algorithm for minimizing states in a finite automaton," in *Theory of Machines and Computations*, Academic Press, 1971.
11. A. V. Aho, M. S. Lam, R. Sethi and J. D. Ullman, *Compilers: Principles, Techniques, and Tools*, 2nd ed., Addison-Wesley, 2006.
12. J. E. Hopcroft, R. Motwani and J. D. Ullman, *Introduction to Automata Theory, Languages, and Computation*, 3rd ed., Addison-Wesley, 2006.

# Appendix H — Git and Verification Information

| Item | Value |
|---|---|
| Branch / HEAD at time of writing | `main` / `ef99dae` ("Local use: add run.bat launcher with run_local.py helper and HOW_TO_RUN.md; no production code changed") |
| Previous commits | `842407f` release verification; `a8a4a14` hostile-label browser test; `fd4d902` release-check docs; `ba721c3` benchmark fix |
| Release-check code reviewed | frozen `c8b85b2` (code identical to later HEADs for `src/`, per the evidence) |
| Remote | none; nothing was pushed or published |
| Scope approval | 2026-11-14, "Approve as written" (`docs/APPROVAL.md`) |
| Release decision | CONDITIONAL PASS, then finalized for local use, 2026-11-15 |
| This report | generated 2026-11-15 into `docs/final_report/`; only documentation files were added; no production source file was modified |
