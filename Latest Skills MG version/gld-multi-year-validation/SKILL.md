---
name: gld-multi-year-validation
description: Deterministic Step 6 validation of a GLD country survey series across locally available harmonized waves. Use when Codex must discover exact CCC_YYYY_SurveyName series members, select canonical numeric GLD versions, compare category shares and wage distributions across waves, check variable coverage continuity, or produce the Step 6 CSV, JSON, Excel, and Markdown packet that decides whether later orchestration may advance.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Multi-Year Validation

Validate one exact GLD survey series and finalize a report even when individual checks fail.

## Year/survey self-containment

This skill reads harmonized microdata from multiple waves read-only, for
cross-wave comparison evidence only. Its outputs describe findings across the
series but never instruct edits to any individual wave's harmonization files;
fixing a defect found in one wave is a separate, explicit request to the user,
not an automatic instruction embedded in the Step 6 packet.

## Operating contract

- Accept the current `*_A_GLD` root after Step 5 has set `advance_to_step_6` to `true`.
- Derive the exact series identity from `CCC_YYYY_SurveyName`. Include only exact sibling waves whose year is less than or equal to the current wave's year; ignore future, malformed, and different-survey folders.
- Read microdata only from local `CCC_YYYY_SurveyName/*_A_GLD/Data/Harmonized` folders. Never use the cached GLD code corpus as a data source.
- Select the canonical folder within each wave using numeric `vermast`, then numeric `veralt`.
- Treat the R files in `../Survey series check agent` as methodological references only. Run the production workflow in Python.
- Use ages 15–64. Evaluate education on all people and use the highest common safe education classification for an adjacent pair.
- Continue independent checks after a check execution failure. Skip only checks that depend on the failed input and record why.
- Treat analytical `flagged` results as non-blocking. Treat execution or required-output `failed` results as blocking for the next orchestrated step.
- Record inaccessible CPI data as `not_accessible`, not `failed`.
- Produce no charts.
- Require `pandas`, `numpy`, `requests`, `openpyxl`, and `jsonschema`.

Read `references/multi_year_rules.json` before changing check definitions or thresholds. Read `references/output_contract.md` and `references/multi_year_output.schema.json` before changing outputs.

## Run

```powershell
python path\to\gld-multi-year-validation\scripts\run_multi_year_validation.py `
  --current-gld-root "C:\...\CCC_2024_LFS\CCC_2024_LFS_V01_M_V01_A_GLD"
```

Use `--series-root` only when the sibling `CCC_YYYY_SurveyName` folders are not under the current wave folder's parent directory.

Exit code `0` means Step 6 finalized without an execution failure. Exit code `2` means Step 6 finalized but later orchestration must not advance.

## Required outputs

Write stable `[CCC]_[YYYY]_[Survey]_Multi_Year_Validation` artifacts to `Work/6 - Multi Year Validation`:

- `_Wave_Manifest.csv`
- `_Checks.csv`
- `_Comparisons.csv`
- `_Findings.csv`
- `_External_Access.csv`
- `_Summary.json`
- `_Report.md`
- `.xlsx`, containing the five tables

Validate the packet with:

```powershell
python path\to\gld-multi-year-validation\scripts\validate_multi_year_output.py path\to\..._Summary.json
```

## Result semantics

- `passed`: the check ran and produced no analytical finding.
- `flagged`: the check ran and produced reviewable evidence.
- `not_applicable`: the check cannot apply to the available series or variables.
- `not_accessible`: an external dependency such as CPI was unavailable.
- `failed`: the check or required output could not execute correctly.

Always render the report. If Check 2 fails, still run Check 3 when it is independent. If Check 3 depends on Check 2, record Check 3 as unavailable because of that dependency rather than silently omitting it.
