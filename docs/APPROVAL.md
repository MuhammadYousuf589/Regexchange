# Approval record
SRS v0.1 / language specification v1 / architecture v0.1: APPROVED AS WRITTEN.
Approved by: the project user, in the Claude Code session on 2026-11-14, answering the
consolidated scope question with "Approve as written" (no changes requested).
Scope covered: docs/SRS.md v0.1, docs/LANGUAGE_SPEC.md (ascii-fullmatch-v1),
docs/architecture/ARCHITECTURE.md v0.1, docs/architecture/API.md v1, tasks T01-T09.
Changes to approved semantics or architecture still require a new explicit approval.
Proceed independently within this scope without per-task re-approval.

## Scope change 2026-12-01: public demo hosting
Requested by: the project user, in the Claude Code session on 2026-12-01. After being told that
public hosting was outside the approved scope and that Render was recommended over Vercel, the
user answered "but teacher say deploy and send live link." and then "one click deploy.".
Covered: optional `serve --public` mode and a Render Blueprint (render.yaml, DEPLOY.md), D-091.
Not covered: accounts, databases, shared users or any other SRS exclusion. Local behaviour unchanged.
