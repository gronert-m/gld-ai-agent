# Steps 3-6 Runner Contract

The provider-neutral runner is implemented at
`gld-harmonization-pipeline/scripts/run_pipeline.py`. It automatically discovers
the human-edited Step 1 and Step 2 Markdown reports and their matching machine
sidecars, reruns both review validators, and writes the approval JSON artifacts
beside the reports. The human does not edit or move JSON files.

It performs these gates in order:

1. Create each Step 1 and Step 2 approval artifact only when absent. When
   present, verify it against both the reviewed Markdown and its matching
   comparison/decisions sidecar. A human Markdown edit creates a fresh approval;
   a machine-sidecar-only edit is a hard error that cannot silently replace a
   prior approval.
2. Provide the task with the local GLD manuals, canonical `gld-schema`, and all
   available Step 1 questionnaire dictionaries/alignment tables. Fetch the
   current online GLD template and small canonical code lists at their defined
   runtime gates.
3. Write decision-lineage `mapping.json` and the structured harmonization
   block payload. Do not write a free-form production do-file.
4. Validate `mapping.json` and the block payload.
5. Deterministically assemble a candidate from the fetched live template and
   record template, payload, and candidate hashes in an assembly manifest.
6. Run `subskills/code-format-review`. Require all tags, tag order, section
   order, immutable scaffolding, and Section 9 to match the template. Require
   identical before/after executable fingerprints. On success, atomically
   promote the sole production do-file; on failure leave it unchanged.
7. Validate the format-review JSON with `--require-passed`.
8. Execute the promoted Stata do-file.
9. Require successful exit and exactly the expected harmonized dataset in
   `Data/Harmonized`.
10. Confirm the harmonized output exists and is unambiguous. Step 5 performs the
   full single-year dataset-contract validation against `gld-schema`.
11. On Step 3 failure, block Steps 4-6 and finalize the combined report.
   Otherwise invoke
   `gld-prior-harmonization-comparison/scripts/compare_prior_harmonization.py`
   with the current survey id and altered GLD root.
12. Treat Step 4 `no_prior` as a successful no-op. For `compared`, fetch live
   Country Survey Details context, complete the schema-constrained assessment,
   render the final report/JSON, and validate the sidecar.
13. Run Step 5 independently of Step 4 after Step 3 succeeds. A Step 4 execution
   failure does not suppress the Step 5 results.
14. Run Step 6 only when Step 4 has no execution failure and Step 5 sets
   `advance_to_step_6` to `true`.
15. Finalize the combined Markdown, JSON, and Excel review packet under
   `Work/Final Review`, including failures and blocked stages.

`mapping.json` records how raw variables were transformed into GLD targets. It
is not the raw-data schema and not the harmonized dataset schema. Deeper
single-year quality checks remain in the later validation stage.

The runner uses deterministic task/response files whenever judgment is needed;
it contains no AI-service integration. Use the same command to resume after the
requested response file is written. The deterministic gates remain callable
directly for development and diagnosis:

```powershell
py gld-harmonization/scripts/check_identification_review_approval.py ...
py gld-harmonization/scripts/validate_mapping.py path/to/mapping.json
py gld-harmonization/subskills/code-format-review/scripts/assemble_harmonization_program.py ...
py gld-harmonization/subskills/code-format-review/scripts/review_harmonization_program.py ...
py gld-harmonization/subskills/code-format-review/scripts/validate_format_review.py ... --require-passed
```

See `gld-harmonization-pipeline/SKILL.md` and
`gld-harmonization-pipeline/references/pipeline_contract.md` for the executable
contract and dependency semantics.
