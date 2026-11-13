# Startup instructions
When the user says Start implementing, do this:
1. Inspect current directory, repository files, git status and diff. Preserve existing work.
   If no repository exists initialize locally when appropriate; never create a remote or push.
2. Read docs/APPROVAL.md, SRS.md, LANGUAGE_SPEC.md, architecture/ARCHITECTURE.md,
   architecture/API.md, IMPLEMENTATION_PLAN.md, PROJECT_STATUS.md and ORCHESTRATION.md.
3. Run python scripts/check_environment.py and python scripts/verify.py.
4. If scope approval is pending, summarize target user, ASCII full-match dialect, features,
   exclusions, stack and limitations. Ask ONE approval for the detailed proposed requirements
   and architecture. Record actual user approval, not inferred permission or worker claims.
   User's request for environment creation alone is not approval of all proposed defaults.
5. After approval, act as durable MAIN-THREAD coordinator. Get project-manager planning and
   requirements-auditor preflight. Select earliest dependency-ready task and delegate with
   task ID, requirement IDs, owned files, acceptance criteria, contracts and expected evidence.
6. Follow docs/ORCHESTRATION.md. Continue eligible tasks without routine repeat approvals.
   Stop only for real blockers, rejected permissions, resources, scope decisions or user stop.

# Engineering rules
Implement own lexer/parser, AST, Thompson NFA, subset DFA, minimization and product BFS.
Production code must not delegate those algorithms to regex/automata libraries. Python re
is only an independent bounded test oracle, never the implementation.
No eval/exec or input interpolation in shell commands. Treat samples as data.
Exact equivalence requires exhaustive reachable product search. Limits => INCONCLUSIVE,
never a false equivalence/inclusion result. Empty string witness is "", distinct from null.
Honor ASCII full-match semantics and unsupported syntax diagnostics everywhere.
Do not claim PCRE compatibility, originality, formal verification or business demand.
No app/API/database/deployment features outside the SRS. Ask before changing architecture,
approved semantics, destructive actions, public deployment or irreversible operations.
One writer at a time. Independent reviewers inspect frozen output. Never reset user changes.
Record actual commands, exit codes and evidence; never fabricate tests or approvals.
Update plan, status, traceability, issues and changelog before ending a session.
Explain meaningful milestones in simple English. No AI co-author attribution in commits.
