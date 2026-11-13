# Proposal runtime boundary

> **Integration status:** connected for the harmonization run (build B1).
> The default `harmonization "<survey-folder>"` command calls this boundary
> for each carded variable of the 10 agents after the model submits a valid
> proposal. The final do-file is not connected.

`proposal_runtime.py` is the application-facing boundary for one model proposal.
It connects the existing components in a fixed order:

1. `proposal_transport.decode_submission` parses the model tool call and runs
   the complete local output-schema and reference validation.
   The controller durably records that accepted proposal before the fallible
   local stages begin.
2. `template_adapter.render_proposal` compiles the validated construction into
   the target block of the pinned official GLD template.
3. A caller-owned executor calculates the validated proposal against the
   approved assembly and returns the result columns, saved-result fingerprint,
   and the revisions of any materialized dependency columns. In the connected
   `lstatus` flow, restricted local Python interprets the validated proposal;
   the rendered Stata block is saved for review and is not run.
4. `checker_layer.check_result` checks row stability, input preservation,
   construction fidelity, dependency revisions, the variable contract, and
   variable-family rules.
5. `approve_result` creates an approval-store identity only after the human
   explicitly chooses `approve`.

The runtime never executes model-written Python or Stata. The model submits a
restricted proposal object; all executable text comes from the local adapter.
For the connected labor-status flow, the owning controller supplies a restricted
local Python executor. It applies supported proposal operations to read-only
column views from the confirmed assembly and allocates only the proposed output
and explicit preservation aliases. It returns the result plus its fingerprint.
The executor and the checker walk ordered routes with one shared class,
`checker_layer.RouteDiagnostics`. They therefore give the same result for the
same rows. A route that tests only a skipped question does not stop a later
route. An asked question without an answer still stops the routes. The
runtime itself does not choose a Stata binary or start a subprocess. The
rendered Stata block is saved for review and later template assembly; this flow
does not run it.

Submissions that fail the local schema/reference checks never reach the
renderer. A schema-valid construction that the adapter cannot safely compile
is kept as an accepted proposal and receives a value-free local-failure receipt
before the executor; the review can then request a new agent attempt.

The labor-status flow is the exception (2026-09-29). It passes
`render_required=False`, because its executor does not read the Stata block.
When the adapter raises `UnsupportedConstruction`, the saved block is one Stata
comment with the reason, `PreparedProposal.render_note` holds the reason, and the
run continues with the executor's numbers. The card shows the reason as one
note. A `TemplateError`, which is a fault of the pinned template, still stops the
run. The section run passes `render_required=False` for an unresolved proposal
only, because a person cannot approve its card (build B1, 2026-10-01). Every
other caller keeps the default and still gets the failure receipt.

## Trusted inputs

The caller must provide the expected survey ID, exact approved assembly
revision, current shared-payload SHA-256, the exact output schema embedded in
the variable task, the assembly column inventory, every column of that assembly
in `before`, source storage types when needed, and the approved-dependency store.
Each approved dependency record has this shape:

```json
{
  "survey_id": "GEO_2024_LFS",
  "input_revision": {
    "assembly_manifest": {"ref": "assembly-plan.json", "sha256": "..."},
    "assembled_dataset": {"ref": "assembled.dta", "sha256": "...", "size": 123}
  },
  "shared_payload_sha256": "64-character lowercase sha256",
  "result_revision": "64-character lowercase sha256",
  "approval_scope": "complete"
}
```

A proposal that references another GLD output must name it in `dependencies`
and carry the approved result fingerprint in `dependency_revisions`. CHANGED
(2026-09-30, build B1): in a model session the transport fills that pin from
the trusted approvals of the payload, so the model does not copy it. The
executor gets the approved column and its revision from the approved columns
of the run (`approved_columns.py`), and the checker gets the names of the
other approved columns that the executor took (the context key
`approved_columns`). The adapter and checker compare that pin with the trusted
approval store. A result
generated earlier in the same unapproved batch does not satisfy the dependency.
The upstream result must be reviewed first; the downstream proposal is then
rebuilt against its approved revision. Its approval must match the downstream
survey and assembly. The approval retains the exact upstream shared-payload hash
as provenance, so a DEM approval can feed a LAB proposal without requiring both
sections to have the same payload.

`approval_scope` is required and has one of two identity values: `complete` or
`routing_only`. Only `complete` is accepted by a downstream payload, adapter,
runtime, or checker. A routing-only approval remains auditable but cannot be
used as an executable dependency.

`shared_payload_sha256` in an approval identity is provenance for the exact
payload that generated the upstream proposal. Downstream code validates its
SHA-256 shape but does not compare it with its own section payload hash. Each
proposal is still required to match its own current `shared_payload_sha256` and
the exact task output schema before rendering.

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
generating shared-payload revision, and saved result revision. Its nested
`identity` is the exact record that a later proposal may
receive through `approved_dependencies`.

The review record also has a more detailed top-level `approval_scope`. For
`lstatus`, `complete_lstatus_result` maps to nested identity scope `complete`,
while `lstatus_routing_pending_labor_age_rule` maps to `routing_only`. The
detailed value explains what the person approved; the nested value is the fixed
dependency gate.

No checker report sets `approved: true` by itself. This keeps deterministic
validation and the human decision as separate audit events.

The pinned template applies `age < minlaborage` after constructing `lstatus`.
The restricted executor applies that same rule only when reviewed `age` and
`minlaborage` dependency columns and their approved revisions are available.
In the current connected run they are not available, so the console labels
the distribution as preliminary, flags the age rule as pending, and records an
approval as `lstatus_routing_pending_labor_age_rule`. That approval accepts the
routing proposal; it is not evidence that the final age-gated output has been
calculated. The final workflow must rerun and check the rule after those two
upstream variables are approved.

CHANGED (2026-10-05, option B): the LS fill gives the lstatus proposal, and
the labor-age rule runs in the local stage of the LS run
(`section_run._execute_lstatus`, which was `lstatus_pilot`). The card of
lstatus waits for age and minlaborage while one of them is decided and not
approved. A saved result with the rule pending gets a free copy with the
rule when both are approved. The rule and the approval scopes above do not
change.

The labor-status controller now owns the terminal review screen and approval
persistence. It saves only an aggregate labor-status distribution and checker
report; respondent-level result rows remain in memory. A current-attempt pointer
lets the same payload resume local execution or review without another model
session when an accepted proposal already exists. A schema-valid proposal that
the restricted runtime cannot use gets a value-free local failure receipt with
an allowlisted reason and safe corrective text. That text is automatically sent
with any human retry instructions. The note typed after the `s` key (spawn agent) is saved
verbatim and may contain arbitrary content, so it must not contain
respondent-level values. Each `s` decision starts another billable session and continues;
approve or skip ends the command, while end-of-input pauses review with exit 2.
Attempt directories and named artifacts are create-once, although a later
approval or retry can supersede a saved skip. The controller stops after the
labor-status decision. There is still no survey-level loop for the remaining
variables or final do-file.
