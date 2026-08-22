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

| Rule | `content_block` | Why it may stop a run |
|---|---|---|
| `survey_weight_usable` | yes | Every weighted rate in the packet would otherwise be an unweighted count wearing a population label. |
| `declared_targets_populated` | yes | The Step 3 mapping and the harmonized dataset contradict each other. No threshold, no tolerance. |
| every other registered rule | no | |

Two rules, and only two. The list is pinned by
`tests/test_content_block_channel.py::test_the_declared_blocking_set_is_exactly`, which
asserts the EXACT set so a third blocker cannot arrive unannounced.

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

### Output-side checks

Every other family compares the harmonized data against itself or against a schema, which
cannot catch a dataset that is internally consistent, sits inside every rate band, and is
still wrong. These families compare the finished data against something outside it:
artifacts produced earlier in the SAME run and already hash-pinned as Step 3 inputs.

- The Step 3 mapping, `Work/3 - Harmonization/*_mapping.json` — what the run CLAIMED it
  would produce.
- The Step 1 source-data schema, `Work/1 - Metadata Comparison/*_source_data_schema.json`
  — what the raw survey actually contained, including `units[].source.n_obs`.

Both are discovered by globbing the survey root (`gld_validation/artifacts.py`), so Step 5
still takes only `--survey-root`. Discovery NEVER raises and never decides anything about
the data: absent, ambiguous, unreadable or malformed all yield `not_applicable` with a
recorded reason. A standalone Step 5 run against a hand-built survey root therefore
behaves exactly as it did before these checks existed.

| Check | Family | Compares against | Disposition |
|---|---|---|---|
| `external_working_age_population` | `benchmark` | NSO override, else WDI `SP.POP.1564.TO` | flag |
| `source_n_conservation` | `conservation` | source row counts in the Step 1 schema | flag |
| `declared_targets_populated` | `declared` | the targets the Step 3 mapping declares | **blocks Step 6** |
| `wage_hours_distribution` | `distribution` | the raw, untrimmed wage and hours tails | flag |
| `missingness_profile` | `missingness` | the source's own missingness codes | flag — **not implemented yet** |

`missingness_profile` is registered but has no module behind it. Its ledger row is pinned
to `not_applicable` by `PENDING_MODULES` in `scripts/run_single_year_validation.py`, so it
cannot report `passed` for a check that never ran. It reports nothing until W2-E lands.

Only `declared_targets_populated` blocks, and the asymmetry is the point:

- A **level benchmark** is 5-25 percent noisy on correct data, an **N difference** is
  legitimate whenever a multi-unit source is merged, and an **extreme tail** is often a
  real high earner. Each of those is a judgement with a tunable threshold, and a judgement
  does not get to halt a run.
- A **declared target with no value** is not a judgement. Two artifacts of one run
  contradict each other, with nothing to tune. That is what makes it blockable.

Because it blocks, its scope is narrowed in the rule entry rather than in code:
`skip_empty_sources` puts Step 2 constants out of scope, and `exempt_targets` exempts the
reserved `subnatid*_prev` fields, which `subnatid_previous_populated` requires to be
entirely missing — without that exemption two shipped rules would demand opposite things
and a correct dataset would block. Deleting `"content_block"` from the rule is the kill
switch: the check keeps running and reporting, and stops halting.

The `wage_hours_distribution` family reads the RAW series on purpose. The wage family
winsorizes 1/99 before it computes anything, so it is structurally blind to a winsorization
that was declared in the mapping and never applied; this check sees that transformation by
its effect.

### External benchmarks

- Pull WDI and ILOSTAT live.
- Record every access attempt.
- Use closest absolute year distance and the earlier year on ties.
- Mark an external check `not_accessible` when no required benchmark can be obtained.

## Outputs

The JSON summary is the orchestration contract. CSV and Excel provide the complete check/finding/access tables. Markdown is a standalone human report and must be produced even when Step 5 blocks Step 6, except when the filesystem itself prevents output creation.



