---
name: stata-app-location
description: Use when a task needs the local Stata app path or a working command-line launch pattern on this machine, especially before running GLD harmonization or quality-check do-files in batch mode.
---

# Stata App Location

Use this skill when you need to run a Stata do-file locally and want the
machine-specific Stata location first.

## Canonical Stata path on this machine

Use:

`/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp`

This is the working console launcher for batch Stata runs.

The matching GUI binary is:

`/Applications/Stata/StataMP.app/Contents/MacOS/StataMP`

## Launch rule

For batch runs, prefer:

```bash
'/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp' -b do '/full/path/to/file.do'
```

This is the path pattern already reflected in the local shell history through:

```bash
export STATA_EXE="/Applications/Stata/StataMP.app/Contents/MacOS/StataMP"
```

## Practical guidance

- Prefer the canonical `/Applications/Stata/...` install, not copied app bundles
  in `Downloads` or `Documents`.
- Use the lowercase `stata-mp` binary for console batch execution.
- Use the uppercase `StataMP` binary only when a GUI launch is needed.
- If a task is about GLD quality checks, first confirm the survey-specific
  Q-checks do-file points to the right helper, data, and output paths, then run
  the copied checks file from the survey `Work` folder.

## What to avoid

- Do not assume copied app bundles in `Downloads` or `Documents` are the active
  or stable Stata install.
- Do not guess the Stata location when the canonical `/Applications/Stata/...`
  path is available.
