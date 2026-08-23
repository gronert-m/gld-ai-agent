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
| `declared_target_universe_exempt` | no | The advisory half of the exemption. It records what the blocker let through and must never gain a `content_block` key. |
| every other registered rule | no | |

Two rules, and only two. The list is pinned by
`tests/test_content_block_channel.py::test_the_declared_blocking_set_is_exactly`, which
asserts the EXACT set so a third blocker cannot arrive unannounced.

This channel is one of exactly **two** blocking mechanisms in the pipeline. The other is
Step 3 semantic rejection inside `gld-harmonization`, which stops a run before Step 5 ever
starts. Nothing else halts anything, and a change that appears to need a third mechanism is
a design error, not a feature.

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

#### When a rule is applicable and its body still does not run

A ledger status is decided from the rule's `requires_all` / `requires_any` column lists,
and a rule that is applicable and produced no finding reads `passed`. When a check's real
guard is narrower than the columns its rule declares, `passed` becomes a claim that
something was verified when nothing was.

`hours_over_168` was that shape. Its rule declares `requires_any: [whours, whours_year]`,
but the body compares a PAIR — `whours` with `whours_2` — so a survey carrying only
`whours` was recorded `passed` for a comparison that never happened. It now declares
`not_applicable` for itself through the `CheckEvents` channel in `checks_contract.py`,
merged by the runner into `status_overrides` after real findings and real crashes are
decided, so a declared status can never mask either.

The body was deliberately **not** widened to test `whours` alone: that would change what a
shipped rule means and would newly flag surveys, and the single-column extreme case is
already covered — more strictly — by `wage_hours_distribution`'s `hours_extreme_tail` at
112 hours.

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
| `declared_target_universe_exempt` | `declared` | the same, where the declared universe is measurably empty | flag (advisory) |
| `wage_hours_distribution` | `distribution` | the raw, untrimmed wage and hours tails | flag |
| `missingness_profile` | `missingness` | the source's own missingness codes | flag — body pending |

`missingness_profile` is registered and its module `checks_missingness.py` is now wired
into the runner, but the module is a stub: it records `not_applicable` for itself and
returns no finding. The `PENDING_MODULES` pin that used to hold that row honest is empty.

Unpinning a rule is **two moves, not one**. Deleting the `PENDING_MODULES` entry alone
would make the row read `passed`, which is precisely the lie the pin exists to prevent, so
the arriving module has to declare its own status through `CheckEvents` in the same change.
The constant stays in the runner, empty, as the pattern for the next rule registered ahead
of its module.

Registration also gives the check a **crash channel**: an exception inside it is filed
under its family and becomes `failed`, which sets `execution_failed` and stops the run.
That is correct, and it means "flag only" describes a check's findings, not its failure
modes.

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

#### Universe gates: when an empty target is legitimately empty

A declared target whose universe is genuinely empty in this survey — `migrated_ref_time`
where nobody migrated — used to block, and the only switch was turning the whole checker
off. `universe_gates` on the rule narrows it instead.

The design constraint is that **the Step 3 mapping is written by the AI being checked**, so
any exemption field the mapping could carry is an exemption the mapping can use to silence
its own failure. The gates are therefore repo data, curated in a diff, and evaluated
against **this run's own harmonized data**: to be exempted, a target needs a real,
populated gate variable whose qualifying subset is empty in the shipped dataset. Prose
cannot fake that.

Applied only to `declared_target_all_missing`, never to `declared_target_absent` — a
universe argument cannot make a required GLD column absent. Fail-closed at every step:

| | Condition | Result |
|---|---|---|
| 1 | the target has no gate | block stands |
| 2 | the gate is malformed | block stands — a typo must never silence a blocker |
| 3 | the gate column is not in the data | block stands |
| 4 | the gate column is itself unpopulated | block stands — **the anti-forgery rule** |
| 5 | the gate is populated and nobody qualifies | **exempt**, and a `declared_target_universe_exempt` finding is emitted |
| 6 | the gate is populated and N > 0 qualify | block stands, message names N |

Step 4 is load-bearing. Without it, an empty mapping silences itself by gating one empty
column on another. Step 5's finding is equally load-bearing: an exemption that fires
silently is a hole, so every one of them is visible in the ledger and the findings CSV.

The evaluator is guard **G5** in `checks_declared.py` (`evaluate_gate`), read from the
registry through `artifacts.rule_options`. It is a narrowing of the existing content-block
channel on `declared_targets_populated`, which is unchanged — no new blocking mechanism.

The gate vocabulary is three forms and must not grow — `{"column", "equals"}`,
`{"column", "at_least"}`, `{"column", "nonmissing": true}`. Anything else is malformed,
which is row 2. **Measured: the `nonmissing` form is inert.** Its universe is "records where
the gate column has a value", so rows 4 and 5 are mutually exclusive and it can never
exempt anything. That is fail-closed and consistent, but a `nonmissing` gate is not a
safeguard; nothing in the seed uses one, and a test asserts that.

**The residual this does not close.** The gate column is not required to be a declared
target, so a mapping could in principle unlock an exemption by shipping a fabricated,
all-zero gate column. That is fabricating survey data rather than merely leaving a target
empty, and no Step 5 check can tell fabricated data from real data — the same limit applies
to every check in this skill. Requiring the gate column to be a declared target was
considered and not built: it would false-block a survey whose gate variable is legitimately
derived rather than declared, for a path that is strictly harder than the one it closes.

Every seeded gate mirrors a universe `checks_contract.py` already enforces in the other
direction: migration on `migrated_binary == 1`, training on `vocational == 1`, NLF and
unemployment on `lstatus`, secondary-job targets on `njobs >= 2`. Nothing is invented, and
the entries that were deliberately left out are listed in `universe_gates_not_seeded` with
the reason for each. Emptying `universe_gates` is a data-level kill switch that restores
the previous behaviour exactly.

The cost is honest and worth stating: this is a curated list and it will drift. A target
that grows a universe and does not get a gate will false-block. That failure is loud and
the fix is one line of data — which is the point — but somebody has to own the list.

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



