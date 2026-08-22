# Pipeline hardening: reconciled task list

Branch `ai-build-fixtures`. Baseline = the original pipeline code, pushed unchanged, so every task below shows as a clean diff.

Two independent reviews of the first plan (a survey statistician and an AI-pipeline specialist) reached the same verdict from opposite directions: **the original plan audited the plumbing, not the numbers, and not the failure paths.** Both rejected its ranking. This list is the reconciliation. Every claim below was checked against the code.

## What the two reviews agreed on

1. **The Stata denylist should not be first.** Its failure is loud, recoverable, and version-controlled. The failures nobody guards produce a plausible `.dta` that passes every gate and ships as the country-year. Silent-and-published outranks loud-and-recoverable.
2. **The plan missed the biggest holes entirely.** The statistician: the Step 2 decisions are advisory, never binding. The specialist: there is no failure taxonomy, no provenance, and no evaluation.
3. **A schema is worthless if its violation lands in the same bucket as everything else.** Adding schemas without a failure taxonomy converts silent-wrong into loud-undifferentiated.
4. **The existing tests actively mislead.** The most thorough e2e test submits an empty harmonization and asserts exit 0.

## Where they disagreed, and how I ruled

- **Severity vocabulary.** Statistician wanted one enum; specialist argued three honestly-labelled vocabularies beat one that flattens a Step 3 review flag into a Step 5 contract violation. **Ruling: the specialist.** Keep the native token plus `source_step`, normalise only a priority ordering. Flattening loses information a reviewer needs.
- **`derivation_override`.** Statistician wanted a controlled vocabulary; specialist warned that forces the model to pick the nearest enum and lose the reason. **Ruling: the specialist.** Keep the prose, require it to co-occur with machine-checkable fields so the override is attributable. But adopt the statistician's finding that the real hole is the guard four lines up, not the prose.
- **`universe`.** Statistician ranks it top-five; original plan ranked it last. **Ruling: the statistician**, with their own cheaper remedy (a controlled vocabulary of universe *keys* plus a realized-missingness assertion, not a free-text parser).

---

## TIER 1 — silent corruption of the numbers, or a live break

### T1. Make the Step 3 semantic gate version-aware **(LIVE BUG)**
`gld-harmonization/scripts/validate_step3_dataset.py:38` hardcodes the ISIC **Rev.3** division bands `((1,5,1),(10,14,2),(15,37,3),...)` and applies them unconditionally. Verified: the file contains **zero** references to `isic_version`, though the seed schema allows `isic_2 | isic_3 | isic_3.1 | isic_4`. Under Rev.4, division 10 (food manufacturing) is `industrycat10 = 3`; this table demands 2. The check raises, `write_step3_response` fails, Step 3 fails, **Steps 4, 5 and 6 are all blocked.** A correct Rev-4 harmonization cannot pass. Step 5 already has the version-aware logic (`checks_bivariate._correct_isic4 / _correct_isic3`), so two gates in one pipeline disagree. Same shape for occupation: ISCO-88/08 first-digit logic applied to an ISCO-68 survey.
**Do:** take the versions as parameters, select the band table, and move every crosswalk out of Python literals into versioned data under `references/crosswalks/`. `isic_2` and `isco_1968` must produce an explicit `not_applicable` record, never a silent skip.

### T2. Bind the Step 2 decisions to Step 3
`gld-identification/references/identification_decisions.schema.json` types **all eight decision families** as bare `{"type":"object"}`. The pipeline hashes the file, requires `status == approved`, hands it to the model, and then **never opens it again**. Nothing asserts that the shipped `icls_v`, `isic_version`, `isco_version`, education ceiling, or weight variable match what a human approved. A human approves ICLS-19 and Step 3 can ship ICLS-13 with no artifact disagreeing.
**Do:** type the eight families; add an equality check in `write_step3_response` binding the approved decisions to the produced mapping.

### T3. Failure taxonomy and a rejection channel
Verified by running the CLI: a malformed Step 3 response raises `jsonschema.ValidationError` **outside** the try block, `main()` catches only `(OSError, ValueError, PipelineError)`, and the run dies with a **raw traceback and exit 1** — a code the contract does not define. A `task_id` mismatch exits **2 with no packet**, though exit 2 is documented as "packet finalized with an execution failure". The identical error at the Step 4 touchpoint instead becomes `failed_stage(4)` and blocks Step 6. One operator mistake, three different behaviours.
**Do:** five outcome classes (transport / contract / semantic / execution / environment), each routed distinctly; contract failures write a machine-readable `{task_id}_rejection.json` and exit 3 so a host can repair and retry; `execution_failed: True` reserved for genuine execution failures only.

### T4. Validate the Step 5 and Step 6 summaries
Both summaries are `load_json`'d raw into control flow. **Both schemas already exist** in the sibling skills and are simply never called. A truncated summary makes `step5.get("advance_to_step_6") is True` evaluate False and Step 6 is skipped with "Step 5 did not approve advancement" — a validation *failure* reported as a validation *decision*. Step 6 is the only cross-year level-break detector in the system, so this silently deletes the only check that would catch a redefined `lstatus`. (`is True` also declines on `"true"` or `1`.)

### T5. Stop discarding the numbers from findings
`report.py` reads `issue_id`, `evidence`, `recommended_action` from the Step 5 findings CSV. Step 5 emits `block, check_id, variable, severity, message, observed, expected, denominator, source, context_notes` — **none of those three.** So `observed`, `expected` and `denominator` are dropped: the reviewer sees "Unemployment rate is outside the range of external benchmarks" with no GLD value and no ILO value.
**Do:** preserve the numbers; enforce a required-column contract (the machinery exists in `validate_multi_year_output.py`); fail loud on an unknown severity rather than defaulting it.

### T6. Stable finding identifiers
`f"FINAL-{index:03d}"` is **positional**. Add one upstream finding and every later id renumbers, so a reviewer's decision recorded against FINAL-007 last week points at a different finding this week. Make the id a hash of `(source_step, source_id, topic)`.

---

## TIER 2 — the loop is open, or the run cannot be reproduced

### T7. Final review approval schema and checker
`report.py` writes `FINAL-nnn` decision blocks and a `## Review Approval` block, and **nothing parses them.** Nothing in the codebase can tell an approved packet from a rejected one, while Steps 1 and 2 both have dual-hashed approval gates. The checker must hash **both** the report Markdown and the summary JSON, exactly as `intake._ensure_review_gate` does, or it reproduces the sidecar-changed-after-approval hole intake explicitly defends against.
Note both reviewers landed on the same reframing: **these human decisions are the only labelled data in the system.** T7 is also the evaluation on-ramp.

### T8. Provenance, and schemas that permit it
`additionalProperties: false` on both response schemas means a host that wanted to record which model authored a mapping **would be rejected by the schema for trying.** Stage summaries record hashes of their outputs and nothing about what produced them.
**Do:** a required `provenance` block (`producer, model_id, instruction_set_sha256, response_schema_id, run_id, attempt`) at the envelope level; record the producing-context hashes in every stage summary. The contract's no-timestamps rule is about *derived* artifacts; a response is an external input and its wall-clock is provenance, not nondeterminism.

### T9. Pin the template into the Step 3 task
`_step3_authority_inputs` appends the template **only if `--template-file` was passed**. In production the template is fetched live over the network (`template_program.fetch_template` → `urlopen`), so identical inputs on two days can produce two different production programs, and the one artifact that determines tag structure and editable regions is **not pinned into the packet whose whole promise is pinned inputs.** The e2e test passes only because it supplies the file.

### T10. Verify the hashes that are already recorded
Step 3 writes sha256s for the mapping, block payload, production program and harmonized dataset. `reusable()` checks only `Path.is_file()`. Hand-edit the `.dta` between runs and the stage is still "reusable", so Steps 5/6 validate a dataset that no longer matches the reported harmonization. Hashes written but never checked are decoration.

### T11. Fix the tests that certify nothing
`test_pipeline_e2e.py` submits `"sources": []` for every target and `"blocks": []`, then asserts exit 0 — **the most thorough test in the repo certifies that a completely empty harmonization passes all six steps.** `test_pipeline.py` patches out all four stages. Neither reaches `_validate_stata_log`, which has **zero** coverage.

### T12. Close the Stata log-gate bypass
`stages.py:91`: `if "stata" not in Path(command[0]).name.casefold(): return` — a wrapper named anything else silently disables **all** log error checking, and both test suites pass `sys.executable`, so the gate never runs in any test. Constraining argv[0] in the schema is the wrong fix (it bakes vendor naming into a provider-neutral contract). Make log validation unconditional and let `stata_command.json` declare the log path.

---

## TIER 3 — real, but neither silent nor blocking

### T13. Type `value_map.from` / `.to`
They have a description and **no type at all** — they accept `null`, `{}`, `[]`. This is the recode table for every categorical target. Five-minute fix, real corruption risk.

### T14. Run-input preconditions
`--archive-root` defaults to a hardcoded personal Windows path (`C:\Users\wb529026\...`) inside a folder whose SKILL.md declares itself authoritative and immutable. Paths are unvalidated, and a typo surfaces as an analytical Step 4 failure that silently costs Step 6 — directly violating the contract's own "inaccessible context is nonblocking".

### T15. Stage summary and pipeline state schemas
Declared version strings with no schema files. The schema's real job here is to make `hashes` **required** for any stage claiming `completed` (see T10).

### T16. `derivation_override`, fixed at the right layer
The hole is not the prose. `validate_mapping.py` skips the check entirely when `sources` is empty: leave `industrycat_isic` with `sources: []` and no override is required, no error, no record. Deleting the two `.get("sources")` guards does more than any schema. Keep the prose; require it to carry the parent target and reviewer attribution.

### T17. Containment for agent-authored Stata (the reframed P1)
Real, but demoted by both reviewers. A token denylist over a macro-expanding language (`#delimit`, `` `macro' ``, `!`, `shell`, `winexec`, `python:`, `run`) gives false confidence. The machine-checkable property is the **effect**: execute with the survey root as the only writable path and diff the filesystem, failing on any write outside `Data/Harmonized` and the log. Denylist as defence in depth, never as the primary gate.

---

## TIER 4 — schema coverage is not correctness

Both reviewers insisted on this section. If every task above ships, a survey can **still** be published with unweighted estimates, an unmapped employment category, or a universe that silently dropped an age band. These need data checks, not schemas.

- **Weights.** `checks_external.py` and `checks_wage.py` do `df["weight"].fillna(1.0)`, and fall back to `Series(1.0)` when the column is absent — so a file with no weights yields fully **unweighted** rates that still pass the ILO ratio comparisons. Constrain weights in the seed, delete the fallbacks, re-run the population benchmark against the harmonized file.
- **Value-map completeness.** Step 1's `source_data_schema.json` carries every raw code and label; the pipeline extracts only `name` and discards the rest. `unmapped_raw_values` exists in the schema with **zero readers**. Every source code must appear in `value_map.from` or in `unmapped_raw_values`.
- **`universe`.** A **required** field whose only consumer is a text-diff. Nothing ties the declared universe to the Stata `if` condition that actually decides who is counted. Make it a vocabulary of universe keys and assert the realized missingness pattern against it.
- **Missing-value conventions.** All readers use `convert_missing` unset, so Stata extended missing `.a`–`.z` collapses to `NaN` and "out of universe" is indistinguishable from "refused". No sentinel detector exists; `whours == 99` sits inside the allowed range.
- **ICLS.** `icls_v` has no `allowed_values` in the seed while `lstatus_decision_check.py` enforces a four-value set. Two vocabularies for one concept; the binding one is unconstrained. `potential_lf` and `underemployment` appear in zero checks.

A `references/data_checks.md` should state plainly that a green schema run is not a correct harmonization.

---

## Execution

Shared contracts are authored **first** (the outcome-class enum, the provenance block, the findings contract), because T3, T4 and T5 all converge on `run_pipeline.py` and `report.py` and cannot be fanned out blind. Then agents work in parallel on disjoint file sets. Existing tests must keep passing except where T11 deliberately replaces a test that certifies nothing — and that replacement must be called out, not silently absorbed.
