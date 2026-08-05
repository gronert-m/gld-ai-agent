# Validation Check Map

## Contract and Statuses

Validate one file from `Data/Harmonized` and write the required packet to `Work/5 - Single Year Validation`.

Each registered check emits exactly one ledger status:

- `passed`: executed without a finding.
- `flagged`: produced one or more analytical findings; Step 6 may continue.
- `not_applicable`: required harmonized inputs or universe are absent.
- `not_accessible`: an external benchmark was attempted but could not be obtained; Step 6 may continue.
- `failed`: the input, check implementation, or required output failed; Step 6 must not run.

Detailed findings remain separate from the check ledger.

## Authority and Reconciliation

Use `validation_rules.json` as the machine-readable inventory and sole rule
registry for Step 5. Define every operational list, universe, threshold, and
rule within this skill or the canonical `gld-schema`. Presence validation is
limited to the subnational hierarchy.

## Check Families

### Input and identity

- Exactly one supported harmonized file.
- Folder, filename, country, year, survey name, master version, and alternative version agreement.

### Schema and structure

- Canonical relative variable order.
- Unexpected variables, types, all-missing values, invariants, patterns, widths, categorical values, and numeric ranges.
- Variables expected to vary and household-level invariance.

### Internal logic

- Subnational value hierarchy, household size, household heads, cross-sectional or person-wave PID uniqueness, and integer/range age.
- Migration and training universes.
- Education-years/age, education hierarchy and concordances, and three-digit ISCED. A populated higher-detail education variable with an absent, all-missing, or partly missing downstream variable is an error.
- Labour-status follow-up universes and NLF-reason completeness.
- Industry concordance, classification versions/universes, and original-to-harmonized alignment.
- Wage/unit pairing, job wage ordering, component/total relationships, weekly-hours constraints, and labour-income relationships.

### Analytical plausibility

- Existing demographic, education, labour, industry, occupation, and wage-distribution checks.
- Grouped weighted wage statistics record the unweighted analytic sample size used for each group and expose it in the human-readable report.
- Findings are advisory and non-blocking.

### External benchmarks

- Pull WDI and ILOSTAT live.
- Record every access attempt.
- Use closest absolute year distance and the earlier year on ties.
- Mark an external check `not_accessible` when no required benchmark can be obtained.

## Outputs

The JSON summary is the orchestration contract. CSV and Excel provide the complete check/finding/access tables. Markdown is a standalone human report and must be produced even when Step 5 blocks Step 6, except when the filesystem itself prevents output creation.



