# Project structure

This guide is a map of the project: where the code lives, where each run writes its results, and which files you normally open. The detailed rules for each step are in the linked guides at the end.

## Main folders

- `config/`: example settings for the GitHub source.
- `core/`: shared Python code used by the commands.
- `scripts/`: commands you run from PowerShell.
- `tests/`: automatic checks for the parser and sync workflow.
- `notebooks/`: notebook for searching parsed variables and code.
- `docs/`: guides for using and understanding the project.
- `data/`: generated corpus, state, catalogs, and run results.
- `logs/`: small summaries of command executions.

The `.do` source files stay in GitHub. The downloader reads each needed file temporarily while parsing it and does not save a local source copy.

## Main Python files

| File | What it does |
|---|---|
| `scripts/sync_gld_corpus.py` | Main command for `sample`, `full`, or `audit`; downloads, parses, validates, and records a run. |
| `scripts/validate_corpus.py` | Optional manual recheck of a saved corpus. |
| `scripts/evaluate_run.py` | Optional manual recheck of one run's quality gate. |
| `scripts/query_corpus.py` | Search the corpus from PowerShell. |
| `scripts/analyze_issues.py` | Group parsing issues from a run to help investigate them. |
| `core/parser_core.py` | Finds variable blocks, records source details, and applies safe tag recovery rules. |
| `core/validation_core.py` | Checks the shape and source identity of corpus records. |
| `core/quality_gates.py` | Checks whether a run meets its acceptance conditions. |
| `core/corpus_query.py` | Search helpers used by the script and notebook. |

## Generated files under `data/`

| Location | What it contains |
|---|---|
| `data/catalogs/gld_do_catalog_current.jsonl` | Latest full-sync inventory of `.do` files on GitHub. |
| `data/state/processed_files.jsonl` | Files already included in the full corpus. |
| `data/state/processed_sample_files.jsonl` | Files already included in the accumulating sample. |
| `data/corpus/gld_blocks_current.jsonl` | Parsed blocks for the full flow. |
| `data/corpus/gld_blocks_sample.jsonl` | Parsed blocks for the sample flow. |
| `data/runs/sync_<run_id>/` | Evidence from one `sample`, `full`, or `audit` run. |
| `data/reports/validation/` | Output from the optional manual corpus check. |
| `data/reports/issue_analysis/` | Grouped issue-pattern reports. |

The `sample` and `full` flows have separate corpora and state files. Running one does not update the other's corpus or state. `audit` updates neither.

## Files inside a run

Every execution creates a folder such as `data/runs/sync_20260928T103015123456_EDT/`. Its files describe what the command saw and did:

| File | What it tells you |
|---|---|
| `run_summary.json` | Mode, number of files, parsed blocks, unresolved issues, automatic recoveries, and check statuses. Start here for a quick overview. |
| `catalog.jsonl` | GitHub's full `.do` inventory at the commit used for this run. |
| `changes.jsonl` | Per-file status: `new`, `unchanged`, `modified`, `deleted`, or `renamed`. |
| `sample.jsonl` | Which files were selected for processing in this run. In `full` and `audit`, it lists the target files. |
| `document_summary.jsonl` | One parsing summary per successfully processed `.do`, including SHA checks and segment counts. |
| `parsing_issues.jsonl` | Structures the parser could not resolve automatically. Empty means no unresolved issues were recorded. |
| `tag_recovery_log.jsonl` | Each automatic recovery, including its rule type, family, reason, and identifier. |
| `failures.jsonl` | Download or parse failures. Empty means none were recorded. |
| `quality_gate.json` | Pass/fail result for the run. Produced by all three modes. |
| `corpus_validation.json` | Pass/fail result for the candidate corpus in `sample` and `full`; `audit` marks this not applicable. |
| `corpus_validation_failures.jsonl` | Details of corpus validation failures; normally empty when validation passes. |

`sample` and `full` save a new corpus and state only after the integrated checks pass. An `audit` has no persistent corpus output, but still saves its run evidence. See [Synchronization](sync.md), [Quality gates](quality_gates.md), and [Validation](validate.md) for what those checks mean.

## Logs and generated outputs

The `logs/` folder has one small JSON log per command execution. It records the run ID, status, input mode, output paths, and summary metrics. Use it to locate the run folder; open the run files above to inspect details.

Files under `data/` and `logs/` are generated outputs and are ignored by Git. Source code and documentation are kept under `config/`, `core/`, `scripts/`, `tests/`, `notebooks/`, and `docs/`.

