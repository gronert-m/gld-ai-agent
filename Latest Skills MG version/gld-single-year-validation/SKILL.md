---
name: gld-single-year-validation
description: Deterministic Step 5 validation of one GLD harmonized country-survey-year. Use when Codex must run, maintain, or extend the bundled GLD single-year validation contract; compare a harmonized file with WDI or ILOSTAT; or produce validated CSV, JSON, Excel, and Markdown artifacts that decide whether orchestration may advance to Step 6.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Single-Year Validation

Validate exactly one harmonized GLD survey-year and finalize a human-readable report even when execution fails.

## Operating Contract

- Read exactly one supported data file from `Data/Harmonized`.
- Read the sole canonical schema from `../gld-schema/gld_schema_seed.yaml`.
- Write all artifacts to `Work/5 - Single Year Validation` with a stable `[CCC]_[YYYY]_[Survey]_Single_Year_Validation` prefix.
- Produce no charts.
- Require `pandas`, `requests`, `openpyxl`, and `jsonschema`.
- Treat analytical `flagged` findings as non-blocking for Step 6.
- Treat input, check-execution, or required-output failures as blocking. Still finalize available CSV, JSON, Excel, and Markdown artifacts and set `advance_to_step_6` to `false`.
- Record inaccessible WDI/ILOSTAT series as `not_accessible`; do not convert them into execution failures.
- Isolate external subcheck execution: record a code failure only against the affected registered checks and continue independent external checks.
- Use the closest external year and select the earlier year on an equal-distance tie.

## Run

```powershell
python path\to\gld-single-year-validation\scripts\run_single_year_validation.py --survey-root "C:\...\CCC_YYYY_SURVEY_V01_M_V01_A_GLD"
```

Exit code `0` means Step 5 finalized without an execution failure. Exit code `2` means Step 5 finalized but Step 6 must not run.

## Required Outputs

Write:

- `..._Checks.csv`: one row per registered check with `passed`, `flagged`, `not_applicable`, `not_accessible`, or `failed`.
- `..._Findings.csv`: detailed analytical findings, including weighted grouped statistics and the unweighted analytic sample size used for each group.
- `..._External_Access.csv`: one row per external-series access attempt.
- `..._Summary.json`: orchestration contract, including `advance_to_step_6`.
- `..._Report.md`: standalone human report, with grouped wage medians and their analytic sample sizes shown in tables when applicable.
- `...Single_Year_Validation.xlsx`: required workbook containing the three tables.

Validate a finalized packet with:

```powershell
python path\to\gld-single-year-validation\scripts\validate_single_year_output.py path\to\..._Summary.json
```

## Rule Authority

Read `references/validation_rules.json` before changing checks. It is the
machine-readable inventory of the Step 5 contract. Define variable lists,
universes, thresholds, and rule ownership inside this skill or the canonical
`gld-schema`; do not import them from external Stata check programs.

Do not reintroduce broad required-variable presence checks. Presence validation is limited to the subnational hierarchy. Record absent inputs for other checks as `not_applicable`.

## Implementation Map

- `scripts/gld_validation/io.py`: input discovery, Step 5 output folder, and prefix.
- `results.py`: findings, check ledger, run status, and advancement decision.
- `checks_identity.py`: folder, filename, embedded survey identity, and versions.
- `checks_format.py`: canonical order and schema-driven checks.
- `checks_logic.py`: core household, demography, education, and wage-pair logic.
- `checks_contract.py`: deterministic rules owned by the Step 5 contract.
- `checks_bivariate.py` and `checks_wage.py`: analytical plausibility.
- `checks_external.py` and `external.py`: live benchmarks and access evidence.

Read `references/validation_check_map.md` for check-family details and `references/validation_output.schema.json` before changing the output contract.

## Schema Maintenance

Generate proposed schema changes to a temporary review file. Promote accepted changes into `../gld-schema/gld_schema_seed.yaml`; never create a second runtime schema.

