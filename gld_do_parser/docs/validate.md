# Corpus validation: are the saved blocks well formed and tied to GitHub?

Corpus validation checks the **JSONL corpus itself** after parsing. Imagine opening the finished collection and checking each entry: does it have the information needed to identify its source, are its line numbers sensible, and does it still point to the matching file in the GitHub catalog?

This differs from the [quality gate](quality_gates.md), which checks whether one run downloaded and processed its selected files correctly. The two checks cover different things, so `sample` and `full` run both before saving an updated corpus.

## What it checks

For each block in the candidate or saved corpus, validation checks that:

- The record has required fields such as source file, variable name, code text, line numbers, and SHA identifiers.
- Each `segment_id` is unique.
- The start and end line numbers are valid.
- The code text is present.
- The source path exists in the GitHub catalog and the record's Git blob SHA agrees with that catalog entry.
- Each corpus and catalog line is valid JSON.

A passed validation means the corpus is technically consistent with the catalog. It does not judge whether the Stata code defines the variable correctly; that requires substantive review.

## Where to find the result

During `sample` or `full`, validation runs automatically before the new corpus and state are saved. Its evidence is stored in that run:

```text
data/runs/<run_id>/corpus_validation.json
data/runs/<run_id>/corpus_validation_failures.jsonl
```

The JSON file gives the pass/fail result and failure count. The JSONL file lists any specific failed checks. If validation fails, the previous corpus and state stay in place so a faulty candidate cannot replace them.

## Recheck the current full corpus manually

This command is optional during normal use. It checks the current full corpus against the latest saved full catalog and writes its report under `data/reports/validation/`:

```powershell
py -3 scripts\validate_corpus.py
```

To check a different corpus, such as the sample, pass its path explicitly:

```powershell
py -3 scripts\validate_corpus.py --corpus data\corpus\gld_blocks_sample.jsonl
```