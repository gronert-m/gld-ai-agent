# Steps 3-6 pipeline contract

## Intake

Given one GLD altered-root folder, derive the exact
`CCC_YYYY_Survey_*` filenames and require the matching Step 1
report/comparison JSON and Step 2 report/decisions JSON. Run the review
validators on every invocation. Both overall statuses must be `approved`.

Approval artifacts hash both the Markdown and matching machine sidecar. A changed input invalidates downstream state and creates new task identifiers.

## Agent boundary

The runner never invokes an AI provider. When reasoning is required it writes a deterministic task packet containing:

- objective and task kind;
- input and instruction paths with SHA-256 hashes;
- exact response path;
- response schema path.

An automation host or agent writes the response and invokes the runner again. The runner rejects a mismatched task id, changed context, unknown fields, or invalid embedded artifacts.

## Dependencies

- Step 3 failure blocks Steps 4-6.
- After Step 3 succeeds, Step 4 and Step 5 are independent.
- Step 4 execution failure does not prevent Step 5.
- Step 6 requires successful Step 4 execution and Step 5 `advance_to_step_6: true`.
- Step 4 `no_prior`, analytical findings, and `not_accessible` context are nonblocking.

## Determinism

Use stable paths, sorted discovery, content hashes, atomic writes, JSON arrays rather than sets, no timestamps, no shell command strings, and no random identifiers. Derive task ids from the stage and input fingerprint.

## Final review

Write under `Work/Final Review`:

- `*_Pipeline_Summary.json`
- `*_Review_Report.md`
- `*_Review.xlsx`

The Markdown contains one `FINAL-nnn` response block per consolidated finding and an overall Review Approval block. These are the only human fields after Steps 3-6.
