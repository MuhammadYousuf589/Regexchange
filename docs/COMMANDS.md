# Commands
Project-local .claude/commands Markdown is a supported compatibility format.
Not OS-shell commands; invoke inside Claude. No personal ChatGPT skills installed.
If /review is shadowed, ask explicitly to follow .claude/commands/review.md.
/start-project: Follow CLAUDE.md startup protocol. Inspect repo, approval and tools. Obtain one consolidated approval if missing. Then project-manager planning, auditor preflight and sequential implementation/review/test loop; continue eligible tasks.
/next-task: Read approval/plan/status/issues. Use project-manager to identify next dependency-ready task, requirement IDs, owned files, acceptance and blockers. Report only; do not implement.
/implement: Task ID is $ARGUMENTS; absent means earliest eligible. Require scope approval. Delegate developer with owned files and contracts; follow ORCHESTRATION review/fix/test/evidence loop. Do not change scope.
/review: Use code-reviewer on task $ARGUMENTS or frozen current diff. Read Git status/diff and tests. Evidence-backed findings only; no implementation edits or fabricated test runs.
/project-test: Use qa-engineer on task $ARGUMENTS or changed requirements. Execute acceptance/negative checks; release uses python scripts/verify.py --application. Record commands/exit codes and pending browser/OS checks.
/security-audit: Use security-auditor on task $ARGUMENTS or current diff. Main runs necessary bounded reproductions; record evidence, severity, impact and fixes; no security certification claim.
/requirements-check: Use requirements-auditor for $ARGUMENTS or release. Map SRS IDs to concrete files/tests/evidence; report missing behavior and unauthorized changes as PASS/FAIL/NOT_RUN.
/explain: Use technical-mentor on task $ARGUMENTS or latest milestone. Explain actual code and tests simply with example and one optional understanding question.
/project-status: Read approval/plan/status/issues/evidence. Report verified completed, current, blocked and next task. Do not implement or invent percentages.
/release-check: Use independent reviewer/auditor/QA/DevOps per ORCHESTRATION. Run full checks, clean install, inspect actual Windows/Linux CI and real browser evidence. Record blockers; do not deploy or publish.
