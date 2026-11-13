# Research — inspected 2026-11-14
## Primary sources and relevance
- https://www.brics.dk/automaton/ — Aarhus University's automata library supports DFA/NFA
  and regular operations including intersection/complement. Established alternative.
- https://docs.python.org/3/library/re.html — fullmatch and regex syntax documentation.
  Use only supported common subset and explicit ASCII in bounded oracle tests.
- https://github.com/eendor/formal-languages/ — repository describes Python automata,
  minimization and difference witnesses. Direct conceptual overlap, not code to copy.
- https://code.claude.com/docs/en/sub-agents — project Markdown files, YAML frontmatter,
  required name/description, supported tool restrictions and inherited model.
- https://code.claude.com/docs/en/skills — .claude/commands files remain supported.
- https://code.claude.com/docs/en/setup — native Windows setup/authentication instructions.

These are inspected documentation/repository claims, not executed competitor benchmarks.
No verified customer interviews, adoption statistics or financial/hiring claims.
## Alternatives and product boundary
Sample-based regex playgrounds test examples. Exact comparison considers the full supported
language when search completes. Existing libraries and comparison tools already do related
work; do not claim the combination is globally new. Proposed value: understandable change
reports, source-aware diagnostics, traces and reusable test exports in one focused workflow.
Validate usefulness with 2–3 developers; obtain consent before retaining their patterns.
## Feasibility
Finite ASCII automata support exact comparison through product reachability. Subset DFA
construction can grow exponentially; product search multiplicatively. Strict limits and
honest inconclusive results are essential. No arbitrary regex flavor compatibility.
## Technology comparison
Python: inspectable algorithms and rapid tests; slower than Rust/C++ for large automata.
FastAPI: typed HTTP boundaries; Flask is an alternative with more manual schema work.
Vanilla JS: accessible local UI without a Node build. React adds unneeded toolchain.
No ORM, database, account service or external API is justified.
## Academic caveat
This is a compiler front end and language-analysis tool, not a native-code compiler.
Instructor acceptance of this category is not established. Do not silently add code generation.
