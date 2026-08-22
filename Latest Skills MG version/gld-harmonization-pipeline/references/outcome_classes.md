# Outcome classes, and the two contracts that depend on them

This file explains `outcome_classes.json`, and closes with short notes on
`findings.schema.json` and `provenance.schema.json`. The three are authored
together because T3, T4, T5, T6 and T8 all land on the same two modules,
`run_pipeline.py` and `report.py`.

## The problem

The runner has four handlers of this shape:

```python
except Exception as exc:
    step3 = failed_stage(3, f"{type(exc).__name__}: {exc}")
```

They sit at `run_pipeline.py:127`, `:179`, `:188` and `:203`, and
`failed_stage` sets `execution_failed: True`. So a full disk, a response that
fails its JSON Schema, and a Stata run that died at `r(601)` all become one
string in one field, and all three tell the reader that the harmonization
failed to execute. Only one of them did.

The cost is not tidiness. `execution_failed` blocks Steps 4, 5 and 6, and
Step 6 is the only cross-year level-break detector in the system. A typo in
`--archive-root` currently costs you that check, and the packet says the data
was at fault.

## The five classes

Each class answers three questions the same way every time: what exit code,
does it set `execution_failed`, and can the host retry.

| id | what happened | exit | sets `execution_failed` | retryable |
|---|---|---:|---|---|
| `transport` | no response, or a response that is not parseable JSON | 3 | no | yes |
| `contract` | a response that breaks the interface: schema, task_id, input drift | 3 | no | yes |
| `semantic` | a valid response that says something analytically wrong | 2 | **no** | no |
| `execution` | something ran and failed | 2 | **yes** | no |
| `environment` | the machine could not supply what the run needs | 4 | no | yes |

**transport.** The handshake did not deliver. Nothing has been said about the
content because there is no content. A missing response file is the ordinary
pause, so it writes no rejection file. An unparseable one should write one, so
the host is told where the JSON broke instead of guessing.

**contract.** JSON arrived and it is well formed, but it is not the thing that
was asked for. Wrong `task_id`, a field the schema does not allow, or an input
file whose sha256 no longer matches what the task packet pinned. Nobody has
looked at whether the harmonization is any good. This class writes
`{task_id}_rejection.json` next to the task packet, shaped by
`$defs/rejection_file`, and exits 3, so a host can repair and retry against the
same task. Input drift stays a rejection. The runner must not quietly rebuild
the packet around the new file, because that is how a changed input becomes an
unrecorded input.

**semantic.** The response is on contract and the content is wrong. The survey
identity does not match the folder, a raw variable collides with a generated
GLD target with no declaration, `validate_mapping.py` rejects a target, the
format review does not pass, the Step 3 semantic gate rejects the dataset, or
the shipped decisions disagree with what a human approved in Step 2. A person
has to change a harmonization decision. Retrying the same bytes cannot help.

Semantic failures are counted. Each becomes a consolidated finding so the
reviewer sees what was wrong, not only that something was. The stage status
stays `failed` and downstream stages stay `blocked_by_prior_failure`, because a
rejected harmonization still leaves no dataset for Steps 4 to 6. But
`execution_failed` stays false. Nothing failed to execute.

**execution.** The only class that sets `execution_failed`. Stata exited
nonzero, the log carries an `r(nnn)`, the log has no end-of-do-file marker, the
harmonized folder does not hold exactly one dataset, or a validation sub-runner
died without finalizing its packet.

It is also the fail-safe. An exception the binding rules do not recognise lands
here with `reason_code: "unclassified"` and `classification: "default"`. That is
deliberate: an unknown failure should block publication, not pass quietly. The
`classification` field is what stops the fail-safe from hiding. If you see
`default` in a packet, the taxonomy has a gap and it should be filled.

**environment.** The archive root does not exist, a path is unreadable, the
disk is full, a permission was denied, the interpreter is too old. The run has
no opinion about the data, so it must not record one. Exit 4 is new and it
means exactly that: no verdict was produced.

There is one narrow exception. Where `pipeline_contract.md` already declares an
input nonblocking, which today is only the Step 4 country-context fetch, an
environment fault is recorded on the stage as `not_accessible` with
`advance: true` and the run continues. That exception must be named in the
stage. It is never inferred from the exception type.

## Exit codes

- **0** packet finalized, nothing failed and nothing was blocked.
- **1** reserved. An unhandled exception escaped the taxonomy. This is a runner
  defect, not a contract outcome. Today a malformed Step 3 response raises
  `jsonschema.ValidationError` outside the try block, `main()` catches only
  `(OSError, ValueError, PipelineError)`, and the run dies with a raw traceback
  and exit 1. Do not give 1 a meaning. Make it unreachable.
- **2** packet finalized carrying a stage failure, `semantic` or `execution`.
  The exit code deliberately does not separate them. Read `execution_failed` and
  the stage's `outcome.class`. Keeping both at 2 also keeps the existing
  contract meaning of 2 intact.
- **3** the run paused and a host must act: `transport`, `contract`, or the
  Step 1/2 review gate is pending.
- **4** environment fault. Nothing was finalized.

## Classifying an exception

`$defs`/`exception_binding` in the JSON is an ordered rule list, first match
wins. The one rule worth reading twice is `PipelineError`.

`PipelineError` is raised today for a `task_id` mismatch (contract), for an
identity mismatch (semantic), and for a Stata log error (execution). Its type
tells you nothing. So it must carry the class rather than have one inferred:
give it `outcome_class` and `reason_code` attributes at every raise site. A
`PipelineError` that arrives without them classifies as `execution` /
`unclassified` with `classification: "default"`, which is loud on purpose.

## Findings, in one page

`findings.schema.json` is the shape of a consolidated finding.

**Severity is not flattened.** Step 6 severity is a time-series-change severity.
Step 5 severity is a within-year contract severity. Step 3's is not a severity
at all: `report.py:25` hardcodes `"warning"` for every `user_review_item`, and
`report.py:38` does the same for every Step 4 prior-comparison difference. Both
of those tokens are invented at the point of consolidation.

So the contract keeps the producer's own token in `native_severity`, requires
`source_step` so a reader knows which vocabulary that token belongs to, and adds
one normalised integer `priority` (1 blocking, 2 high, 3 review, 4
informational) for sorting. Step 3 emits `user_review_item` and Step 4 emits
`prior_difference`, which is what they actually are. The mapping table is total
over the known tokens, and a pair that is not in it is a hard error. Never
default an unrecognised severity, because defaulting to `"warning"` is how an
error became indistinguishable from a note in the first place.

**The numbers are required.** `observed`, `expected` and `denominator` are
required keys with nullable values. `report.py` drops them today, so the
reviewer reads "Unemployment rate is outside the range of external benchmarks"
with no GLD value and no ILO value next to it. Step 5 emits all three as
columns. Step 6 keeps its numbers on the comparisons CSV instead, so a Step 6
finding gets them by joining on `(check_id, variable, year_from, year_to,
category)`. When no row matches, all three are null, and that is honest rather
than broken.

**Ids are content-addressed.** `finding_id` is `FIND-` plus the first 12 hex of
a sha256 over `(source_step, source_id, topic, occurrence)`, canonicalised
exactly as the schema spells out. `FIND-{index:03d}` was positional, so adding
one upstream finding renumbered every later id and a decision recorded last
week against FINAL-007 now points somewhere else. The positional number stays
available as `display_index`, for the Markdown layout only. Nothing records a
decision against it.

`occurrence` is the honest part. Two findings can share the same step, source id
and topic, so the id needs a tiebreaker. Its cost is that ids under one triple
shift if the count of findings under that same triple changes. They no longer
shift when an unrelated finding is added anywhere else, which was the actual
bug. Evidence text is deliberately not in the hash, so rewording a message does
not create a new finding.

**Columns are contracted.** The required column list for both findings CSVs is
in the schema as a `const` array, read from the real producers. Assert it and
fail loud. A missing column is a `contract` outcome, not a silently empty field.

## Provenance, and the timestamp rule

`provenance.schema.json` is `producer`, `model_id`, `instruction_set_sha256`,
`input_set_sha256`, `response_schema_id`, `template_sha256`, `run_id`,
`attempt`. Every key is required. `model_id` and `template_sha256` are nullable,
and null is a claim rather than an omission: "no model wrote this", "the
template was not pinned".

Both response schemas set `additionalProperties: false`, which means a host that
tried to record which model authored a mapping would be rejected by the schema
for trying. Adding the block therefore requires editing
`step3_agent_response.schema.json` and `step4_agent_response.schema.json`, not
just referencing this file.

`run_id` is derived from the intake fingerprint, never from a clock or a random
source. `attempt` starts at 1 and increments per response written against one
`task_id`, so a retry loop leaves a trace instead of none.

On timestamps. `pipeline_contract.md` bans them, and that ban is about
**derived** artifacts. Stage summaries, the pipeline summary, the report and the
workbook are computed from pinned inputs, so a wall-clock in one of them is
nondeterminism: two identical runs produce two different files and every hash
comparison downstream becomes noise.

An agent response is not derived. It is an external input that a host wrote at a
particular moment, and when it was written is a fact about the input, the same
kind of fact as its sha256. So `authored_at` is permitted, and only there. Two
rules keep it from leaking: it may not appear on any derived artifact, and it
must be excluded from every fingerprint, task id and content hash. Recording it
is provenance. Hashing it would be nondeterminism.
