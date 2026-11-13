# Orchestration
The MAIN Claude conversation coordinates. project-manager supplies plans and status;
main dispatches supported custom agents and passes context/results explicitly. No daemon,
fake scheduler, hooks or assumption that files execute themselves. Default sequential flow
works without nested delegation or experimental agent teams. If agents unavailable, report
it and apply role instructions sequentially; do not call that independent agent review.

1. Read approval/status, obtain project-manager plan and requirements-auditor preflight.
2. Developer writes assigned code/direct tests. One writer only; QA writes extra tests after freeze.
3. Freeze diff. Independent code-reviewer and security-auditor read output and return findings.
4. Developer fixes; repeat relevant reviews and tests. No reviewer silently repairs production code.
5. QA independently tests acceptance/negative cases; DevOps runs build/CI/install checks.
6. Documentation engineer updates implemented reality; mentor teaches milestone.
7. Requirements auditor maps acceptance to evidence; MAIN verifies completion and updates state.
Continue dependency-ready tasks. Real ambiguity/permissions/limits become explicit blockers.
Do not run nine agents for a typo: use milestone review proportional to change. Preserve
independent algorithm/release review. Parallel read-only reviews may inspect frozen output.
No conflicting writes. No hidden extra user approval each task after scope is approved.

Handoff: task/requirement IDs, owned files, exact scope, frozen diff, acceptance criteria,
actual command/exit results, findings and blockers. Result PASS/FAIL/NOT_RUN with reason.
Worker completion alone is insufficient; main must inspect actual evidence.
