# GLD template adapter

`template_adapter.py` converts a locally validated proposal to Stata construction
commands inside the matching official template block. It makes no model call,
does not execute Stata, and does not turn a proposal into a human approval.

The vendored official template and its source commit/hash are in `templates/`.
The adapter checks the pinned bytes before using the default template. Standard
variable labels, value-label definitions, note tags, cleanup statements and
housekeeping come only from that template. `canonical_label` is never used to
replace a standard label.

```python
from template_adapter import render_proposal, render_template

# Display one variable's exact tagged block.
trusted = {
    "available_columns": assembled_columns,
    "expected_survey_id": survey_id,
    "expected_input_revision": verified_input_revision,
    "expected_shared_payload_sha256": verified_shared_payload_sha256,
    "proposal_schema": exact_task_output_schema,
    "approved_dependencies": {
        # Only an already human-approved result can satisfy a dependency.
        "age": {"survey_id": survey_id,
                "input_revision": verified_input_revision,
                "shared_payload_sha256": generating_age_payload_sha256,
                "result_revision": approved_age_result_sha256,
                "approval_scope": "complete"},
    },
    "column_types": assembled_column_types,
}
block = render_proposal(proposal, **trusted)

# Fill several blocks in the original template.
batch_trusted = dict(trusted)
batch_trusted["proposal_schemas"] = {p["variable"]: schema_by_variable[p["variable"]]
                                      for p in proposals}
batch_trusted.pop("proposal_schema")
draft = render_template(proposals, **batch_trusted)
```

The trusted identity, payload revision, inventory and dependency arguments are
required. Every proposal in a batch must match the expected survey, verified
input revision, current shared-payload SHA-256, and its exact task output schema. The adapter
uses `available_columns`, rather than proposal-authored source declarations, to
decide whether a target already exists. An existing target requires verified
retention or an explicit collision-free preservation alias; an unresolved card
cannot overwrite it.

An executable `gld_variable` or `derived_source` dependency must precede its
consumer in the official template. `dependencies` contains only GLD outputs the
proposal actually reads, and `dependency_revisions` contains exactly the same
names. For each name, `approved_dependencies` must carry the same lowercase
SHA-256 result revision, as well as the same trusted survey and input revision.
It must also carry `approval_scope`, with either `complete` or `routing_only` as
the recorded value. The adapter accepts only `complete`; `routing_only` records
a real but preliminary human approval and cannot authorize downstream code.
The approval's `shared_payload_sha256` records the exact
upstream payload that generated it and must be a valid SHA-256, but it does not
need to equal the downstream section payload. This permits reviewed results to
cross section boundaries while retaining their generating-payload provenance.

A proposal elsewhere in the same batch does not satisfy this gate. The upstream
result must first be reviewed and approved; the downstream proposal is then
generated against that approved result revision. This prevents a changed or
unreviewed upstream proposal from silently changing downstream code. Use an
empty mapping when the proposal has no dependencies.

In the current `harmonization` front door, restricted local Python interprets
the validated `lstatus` proposal against read-only assembly columns. This
adapter still renders the matching Stata block, but the block is saved for the
terminal review and later template assembly rather than executed. Because
reviewed `age` and `minlaborage` are not yet materialized, the displayed
`lstatus` distribution is preliminary routing output and its nested approval
scope is `routing_only`.

The returned full template is a **draft**, not a runnable completed survey file.
The owning workflow must still fill dataset assembly, paths and metadata. Always
render from the original template, not an earlier generated draft. Only the
single generator statement for each supplied target is replaced. Omitted and
deferred blocks stay byte-for-byte unchanged. An explicit unresolved proposal
receives a missing placeholder while retaining its labels and cleanup.

Supported constructions:

- Verified retention, direct copying and explicit numeric/string conversion.
- Recodes with missing defaults, plus the contract's preserve-original-code case.
- Fixed documented values, arithmetic, min/max, floor, round and string concatenation.
- Single-choice question-to-column bindings, Boolean conditions and ordered routes.
- Closed/open-top interval imputation and explicit approved crosswalk rows.

Numeric missing values and declared source missing codes are blank in ordinary
condition tests, as in the executor. A test for a listed value or a range is 0 on
a blank, and a `ne` or `not_in` test is 1. A null item in an `in` list matches
only a blank. AND/OR use three-valued logic. An earlier unknown route, from an
unresolved condition or a question without a matched binding, prevents a later
route from supplying a default classification.
A compiled condition has four states: 1 true, 0 false, `.` unknown and -1 not
applicable. The adapter computes each question's `applies_if` state once, into
a temporary variable named `gld_asked<n>`. It uses the rule only when every
question that the rule names has a matched binding, as the executor does. Inside `applies_if`, a skipped
earlier question has no answer. There, an `eq` or `in` test is 0, and an `ne`,
`not_in` or literal-null `eq` test is 1. An `in` list with a null is 1 there,
and a `not_in` list with a null is 0. In a route, a skipped question stays -1.
The adapter tests an unknown state with `>= .`, because Stata refuses
`missing()` inside `missing()`. These rules match `checker_layer.absent_answer`.
Concatenation
needs `column_types` to identify string columns; arithmetic requires numeric
inputs, and result types must match their targets. Source literals, recode codes,
crosswalk codes and questionnaire stored-code maps are checked against the same
trusted types. It does not guess ID widths. A nonmissing questionnaire value
outside the complete reviewed stored-code map reads as blank, as in the executor,
and overlapping single-choice mappings are rejected. A null in an `in` or
`not_in` list on a question matches a blank answer, as in the executor and the
checker: `in [1, null]` is true for 1 and for a blank, and `not_in [2, null]` is
false for a blank.
Crosswalks are supplied explicitly as a dictionary keyed by the proposal's
`crosswalk_reference`, containing `source_codes`/`target` rows. The adapter rejects
overlapping mappings under Stata equality (including `1` versus `1.0` and `0`
versus `-0.0`), rejects Boolean source codes, and validates target codes against
the contract.

Donor-mean imputation, group calculations, weight normalization, date arithmetic,
multi-response storage and other underspecified operations raise
`UnsupportedConstruction`. They require explicit execution definitions rather
than an interpretation of free-text evidence. The caller must show that error;
it must not convert it to a successful all-missing result. The labor-status
caller shows the reason as one card note and keeps the numbers of its Python
executor, which does not read the block. Every other caller still stops.
Complex string values requiring Stata macro/delimiter escaping also fail
explicitly.

An existing target is never silently dropped. Verified retention can update it
in place; a reconstruction needs an explicit preservation name before replacement.
Generated comparison requests still need the independent checker to compute and
report comparisons.

`automatic_derivatives()` exposes only the six formula-backed variables named by
the schema source registry. Each record carries the pinned template provenance,
an exact formula hash, parsed parent variables and `has_formula`. The separate
`derivative_diagnostics()` helper also describes the four historical placeholder
blocks (`njobs`, `subnatidsurvey`, `t_hours_others`, and `t_hours_total`) without
promoting them to automatic constructions.

Run unit tests with Python containing `jsonschema`:

```sh
python -m unittest discover -s Codes/harmonization/tests -p 'test_template_adapter*.py'
```

Set `GLD_STATA_EXE` to a Stata console executable to also run the optional
synthetic execution test. It checks measured values and a completion sentinel;
Stata's process exit status alone is not treated as proof that all assertions ran.
