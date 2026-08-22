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

### The content-block channel

`execution_failed` means a check, the input contract, or an output write crashed. It does
not describe data that is simply wrong, and a run whose data is wrong used to be merely
noted while Step 6 went ahead.

The summary therefore carries a second, distinct boolean, `content_block`, alongside the
list `content_blocking_checks`:

- `advance_to_step_6` = `not execution_failed and not content_block`. It is no longer the
  strict inverse of `execution_failed`.
- A content block never sets `execution_failed`. Labelling a semantic fault as an
  execution fault is the mistake this channel exists to prevent.
- The run `status` enum and the process exit code are unchanged. A content block reports
  `completed_with_findings` and exits `2`, both of which the pipeline runner already
  accepts.

Blocking is an **explicit opt-in per rule**, carried by `"content_block": true` in
`validation_rules.json` — never "any finding of severity error", because every other
error-severity finding in this skill is advisory. A rule blocks only when it also lands
on `flagged` or `failed`. Removing that one field from a rule is the kill switch: the
check still runs and still reports, it stops halting.

| Rule | `content_block` |
|---|---|
| `survey_weight_usable` | yes |
| every other registered rule | no |

## Authority and Reconciliation

Use `validation_rules.json` as the machine-readable inventory and sole rule
registry for Step 5. Define every operational list, universe, threshold, and
rule within this skill or the canonical `gld-schema`. Presence validation is
limited to the subnational hierarchy.

## Check Families

### Survey weight (`weight`)

Runs before every other family and depends on nothing but the dataframe, so it cannot be
skipped on a survey whose country or year metadata is missing.

- `survey_weight_usable` (**blocks Step 6**): the `weight` column is absent, has no usable
  numeric value, contains a value at or below zero, or is exactly `1.0` for every record.
  The last is the fingerprint of a weight that was imputed rather than harmonized.
- `survey_weight_advisory` (reports only): the weight is a single constant non-unit value,
  which may be a legitimate self-weighting design; or some rows have no usable weight, in
  which case the exact count of rows dropped from the weighted sums is reported.

No weighted statistic in this skill substitutes a value for a missing weight. Rows with an
unusable weight are dropped from weighted sums, medians, and sample sizes.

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



