# Quality gate: did this run finish correctly?

The quality gate checks **one execution** of `sync_gld_corpus.py`. Think of it as the run's final checklist: did the files download, did their identities match GitHub, did parsing finish with an acceptable number of unresolved issues, and were automatic repairs recorded with their rule IDs?

This check is about the **run and its processing evidence**. It does not inspect every field and block in the saved corpus; that is the job of corpus validation, explained in [validate.md](validate.md).

## When it runs

The gate runs automatically at the end of `sample`, `full`, and `audit`. Its result is saved in that run's `quality_gate.json`. For `sample` and `full`, both the quality gate and corpus validation must pass before the new corpus and state are saved. An `audit` has no saved corpus to check, so it runs the quality gate only.

With the default setting `--max-issues 0`, even one unresolved parsing issue makes the gate fail. You can choose a different threshold explicitly, but the pilot's normal command uses zero.

## What it checks

- No source download failed.
- SHA-256 and Git blob SHA match the downloaded source bytes.
- The run's document summaries agree with its run summary.
- Each parsed file produced at least one segment.
- The number of unresolved parsing issues is within `--max-issues`.
- Each automatic recovery has an `AUTO-...` rule ID.

A passed gate means the run met these technical conditions. It does not prove that a variable's statistical definition is methodologically correct.

## Recheck an existing run

Normally you do not need another command because the sync command runs this check automatically. To rerun it later, replace `<run_id>` with the folder name under `data/runs/`:

```powershell
py -3 scripts\evaluate_run.py --run-dir data\runs\<run_id> --max-issues 0
```

The result is written back to that run as `quality_gate.json`.

## Suggested path to a full run

| Stage | What you do | Why |
|---|---|---|
| Automated tests | `py -3 -m unittest discover -s tests -t . -v` | Check parser and sync behavior locally. |
| Small sample | Run `sample` with `--sample-size 25` | Try the workflow on a manageable group. |
| Larger samples | Repeat with larger sample sizes | Confirm the rules hold across more files. |
| Full sync | Run `--mode full` | Build or update the complete corpus. |

Automatic recovery rules should be general, deterministic, and covered by tests. Structures the parser cannot resolve confidently remain issues for review.