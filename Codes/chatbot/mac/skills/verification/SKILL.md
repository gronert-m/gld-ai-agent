---
name: verification
description: Record task acceptance checks and distinguish tested results from assertions.
---

Use set_task_objective before verification, preserving the user's requested
outcome and all acceptance criteria. Expectations are caller-supplied, not proof
of user intent. An objective is fixed once recorded; changed requirements need a
new task. Do not omit hard requirements merely because no validator supports them.

Use record_verification with deterministic to run a configured server validator.
Use model_assertion for judgment or unsupported checks; assertions stay
not_checked regardless of confidence. Evidence source labels and notes are also
caller claims, not independent proof. Search candidate checks prove identity only;
XLSX checks prove requested literals/plain numeric totals; DOCX checks inspect
top-level body text only; PDF checks prove page count only. None proves rendering.

Inspect verification before reporting an outcome. Stale evidence must be checked
again. Report failed and not_checked criteria explicitly. completed means only
the recorded checks passed and the host approved the exact objective and checks.
Model claims cannot approve an objective or override a revoked workspace grant.
blocked and stopped come from the host's actual
execution state, not a model's declaration. Never convert uncertainty into a pass.
