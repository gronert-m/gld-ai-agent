# Synchronization

This guide explains how the project turns GLD `.do` files from GitHub into a searchable corpus, while keeping GitHub as the source of truth. You normally only need to choose a mode (`sample`, `full`, or `audit`) and run one command; downloading, parsing, quality checks, and evidence files are handled automatically.

A few terms used below:

- **Catalog**: the current list of `.do` files found in the GLD GitHub repository.
- **State**: the small local record of files already processed, used to avoid processing the same file again.
- **Git blob SHA**: GitHub's identifier for the exact content of one file. If it changes, the file changed.
- **Run**: one execution of the workflow. Its evidence is saved in `data/runs/sync_<run_id>/`.

`scripts/sync_gld_corpus.py` reads the GitHub catalog and compares Git blob SHAs when needed. It does not create `raw_do/` or retain downloaded source files.

New run identifiers use Washington, DC time (`America/New_York`) and end in `EDT` or `EST`, for example `sync_20260928T103015123456_EDT`.

## Modes

| Mode | Purpose | Changes persistent current corpus? |
|---|---|---|
| `sample` | Create or incrementally extend a reproducible pilot subset. | Yes; writes `data/corpus/gld_blocks_sample.jsonl`. |
| `full` | Incrementally synchronize all GLD `.do` files. | Yes; writes `data/corpus/gld_blocks_current.jsonl`. |
| `audit` | Parse every eligible file temporarily to inventory patterns. | No; writes only run reports, issues, and metrics. |

`sample` records the seed, selected additions, catalog, parsing issues, automatic events, and run summary in `data/runs/<run_id>/`. Its first execution creates `data/corpus/gld_blocks_sample.jsonl`; later executions select only eligible files not already in `data/state/processed_sample_files.jsonl` and append them to that corpus.

Every `sample` and `full` command also runs the quality gate and validates the candidate corpus before persistence. Evidence is stored in the same run as `quality_gate.json`, `corpus_validation.json`, and `corpus_validation_failures.jsonl`. If either check fails, the command returns a failure and leaves the prior corpus and state unchanged. `audit` runs the quality gate only because it does not persist a corpus.

## Change rules

| GitHub comparison | Event | Action in full or tracked-sample sync |
|---|---|---|
| New path | `new` | Parse and add blocks. |
| Same path, different blob SHA | `modified` | Reparse and replace prior blocks. |
| Same bytes, but the filename is newly recognized | `eligibility_changed` | Parse it now that it matches a supported naming pattern. |
| Same path, same blob SHA | `unchanged` | Keep existing blocks. |
| Path no longer listed | `deleted` | Remove its blocks. |
| New path with an old blob SHA | `renamed` | Record rename and process under new path. |

Every full and sample run stores these events in `changes.jsonl`. The latest full identities are stored in `data/state/processed_files.jsonl`; the sample subset uses `data/state/processed_sample_files.jsonl`. In the GLD release model, `new` is expected. `modified`, `deleted`, and `renamed` are retained as exceptional integrity alerts and are counted as `exceptional_changes` in `run_summary.json`.

## Parsing behavior

The parser preserves documentation notes when their parent variable is unambiguous. It never edits source files. Ambiguous structures remain issues for human review; notes are optional and their absence is not an error.

### Automatic rule families

When the parser finds a recognizable problem in a `.do` file, it may repair the boundary automatically if the intended block is clear. These rules run during both `sample` and `full`; `audit` applies them too, but only reports the results without updating a corpus. Any repair is written to `tag_recovery_log.jsonl`. Problems the rules cannot resolve confidently are listed in `parsing_issues.jsonl` for review.

The log gives each repair a specific `recovery_type`, a broad `rule_family`, a reason, and an `AUTO-...` identifier. The table groups related repairs into five families:

| Family | Current variants |
|---|---|
| `block_comment_tag` | Documentation-note marker variants; tag-looking lines inside standalone `/* ... */` comments are ignored and logged. |
| `delimiter_omission` | Missing `>`, either required `_`, or an entire opening marker when neighboring tag boundaries and variable-specific code make the extent unambiguous. |
| `duplicate_marker` | Repeated opening or closing markers with no intervening code. |
| `inverted_marker` | Marker used as the opposite role, only when block boundaries are unambiguous. |
| `assembly_section` | Alternative valid section-1.3 headings. |

Examples include a supported alternative section heading, an incomplete documentation-note marker, a generic note inside a variable, or a missing opening tag where neighboring tags and code make the boundary clear. The log keeps the specific recovery type and reason so each repair can be traced.

## Scope

The standard harmonization filename is `COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD_ALL.do`. The parser also accepts two structured naming variants: `..._A_GLD.do` (recorded as `missing_all_suffix`) and `..._ALL_GLD.do` (recorded as `all_before_gld_missing_a_marker`). These retain their original filename and are labeled with `filename_status: accepted_variant` and `filename_variant` in the catalog and processed state. Panel/master/append scripts do not match these patterns and remain excluded. All .do files remain visible in the catalog. If the same normalized document appears more than once, the sync first looks for a matching version folder; if more than one copy matches, it uses the matching survey/year folder to choose one. Other copies stay listed but are marked ineligible with a reason. If the path does not identify one clear canonical copy, candidates remain eligible so the corpus validation can flag the ambiguity rather than silently discarding them.




