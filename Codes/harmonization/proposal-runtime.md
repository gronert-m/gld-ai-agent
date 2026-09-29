# Proposal runtime boundary

> **Integration status:** held. No product flow currently calls this module. It
> must remain outside the proposal-only pilot until an execution and human-review
> flow owns the executor, result display, approval persistence and survey loop.

`proposal_runtime.py` is the application-facing boundary for one model proposal.
It connects the existing components in a fixed order:

1. `proposal_transport.decode_submission` parses the model tool call and runs
   the complete local output-schema and reference validation.
2. `template_adapter.render_proposal` compiles the validated construction into
   the target block of the pinned official GLD template.
3. A caller-owned executor runs that rendered block against the approved
   assembly and returns the result columns, saved-result fingerprint, and the
   revisions of any materialized dependency columns.
4. `checker_layer.check_result` checks row stability, input preservation,
   construction fidelity, dependency revisions, the variable contract, and
   variable-family rules.
5. `approve_result` creates an approval-store identity only after the human
   explicitly chooses `approve`.

The runtime never executes model-written Python or Stata. The model submits a
restricted proposal object; all executable text comes from the local adapter.
The runtime itself does not choose a Stata binary or start a subprocess. The
owning PowerShell or application layer supplies the controlled executor and the
fingerprint of its saved output artifact.

Submissions that fail the local schema/reference checks never reach the
renderer. A schema-valid construction that the adapter cannot safely compile
is rejected before the executor.

## Trusted inputs

The caller must provide the expected survey ID, exact approved assembly
revision, current shared-payload SHA-256, current section-independent evidence
revision, assembly column inventory, every column of that assembly in `before`,
source storage types when needed, and the approved-dependency store.
Each approved dependency record has this shape:

```json
{
  "survey_id": "GEO_2024_LFS",
  "input_revision": {
    "assembly_manifest": {"ref": "assembly-plan.json", "sha256": "..."},
    "assembled_dataset": {"ref": "assembled.dta", "sha256": "...", "size": 123}
  },
  "shared_payload_sha256": "64-character lowercase sha256",
  "evidence_revision": "64-character lowercase sha256",
  "result_revision": "64-character lowercase sha256"
}
```

A proposal that references another GLD output must name it in `dependencies`
and repeat the approved result fingerprint in `dependency_revisions`. The
adapter and checker compare that pin with the trusted approval store. A result
generated earlier in the same unapproved batch does not satisfy the dependency.
The upstream result must be reviewed first; the downstream proposal is then
rebuilt against its approved revision. Its approval must match the downstream
survey, assembly, and `evidence_revision`. That evidence revision excludes
section assignment and dependency approvals, so a DEM approval can feed a LAB
proposal without a circular hash. It covers labels, questionnaire and profile
evidence, contracts, the pinned template, and restricted implementation, so a
change to any of those inputs invalidates the earlier approval.

`shared_payload_sha256` in an approval identity is provenance for the exact
payload that generated the upstream proposal. Downstream code validates its
SHA-256 shape but does not compare it with its own section payload hash. Each
proposal is still required to match its own current `shared_payload_sha256` and
`evidence_revision` before rendering.

The controlled executor separately returns the revisions of the dependency
columns actually materialized for this run. Their keys must exactly match the
proposal dependencies. The checker compares those current revisions with both
the proposal pins and the approval store, so a stale materialized column cannot
pass merely because a newer approval record exists.

## Promotion rule

Checker status `fail` or `blocked` is never promotable. Status `pass` and
`review` still require an explicit human approval. A `review` also requires a
separate acknowledgement that the human saw the findings. The approval audit
record binds the proposal revision, checker-report revision, checker status,
generating shared-payload revision, evidence revision, and saved result
revision. Its nested `identity` is the exact record that a later proposal may
receive through `approved_dependencies`.

No checker report sets `approved: true` by itself. This keeps deterministic
validation and the human decision as separate audit events.

This module is callable wiring under synthetic test coverage. It is not an active
product runtime and does not yet provide the PowerShell review screen, approval
persistence, an authenticated reviewer identity, or the survey-level loop that
submits every variable.
