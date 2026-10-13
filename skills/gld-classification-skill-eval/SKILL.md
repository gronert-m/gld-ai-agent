---
name: gld-classification-skill-eval
description: Use when beta-testing GLD industry and occupation classification skills against completed harmonizations. Runs a blind report-first evaluation where separate agents write raw-evidence industry and occupation classification analyses without seeing harmonized do-files or outputs, a separate builder agent converts those reports into candidate `industrycat_isic` and `occup_isco`, and a scorer computes exact-match rates against completed harmonized data and explains discrepancy sources.
---

# GLD Classification Skill Evaluation

Use this skill to test whether `gld_isic_industry`, `gld_isco_occupation`, and
`gld-classification-code-report` can reproduce completed GLD classification
coding decisions from raw evidence alone.

This is an evaluation workflow, not a harmonization workflow. Do not edit
production do-files. Do not treat the completed harmonization as truth without
review. The benchmark tells us where the skill agrees or deviates; the
discrepancy review tells us whether the skill, the benchmark, or the evidence
boundary needs improvement.

## Non-negotiable rule

Separate the blind analysis phase, blind builder phase, and scoring phase.

The blind analysis agents and blind builder agent must not see or inspect:

- harmonized do-files
- harmonized output data
- quality-check outputs
- prior comparison notes
- prior reports that reveal the completed `industrycat_isic` or `occup_isco`
- scorer outputs from this evaluation

The scorer may inspect harmonized output data. The scorer may inspect the
completed do-file only after computing match rates, and only to explain
discrepancies.

If this separation cannot be enforced, stop and say the evaluation is not clean.

## Required inputs

For each survey case, identify:

- ISO3, year, and survey acronym
- raw survey folder
- harmonized survey folder
- raw Stata file or assembled raw analysis file to use
- raw documentation folders, including questionnaire, codebook, methodology note,
  and classification annex if present
- harmonized data file containing completed `industrycat_isic` and `occup_isco`
- merge keys linking the blind candidate output to harmonized output
- the local paths to `gld_isic_industry`, `gld_isco_occupation`, and
  `gld-classification-code-report`

If merge keys are not known, infer them from raw and harmonized metadata. If they
cannot be inferred with confidence, mark the case `not scoreable` rather than
using row order silently.

## Case manifest

Before creating the blind case, write a short manifest in the evaluation folder:

```text
classification_eval/{ISO3}_{YEAR}_{SURVEY}/case_manifest.md
```

Use this exact structure:

```markdown
# Classification skill evaluation case manifest

- ISO3:
- Year:
- Survey:
- Raw folder:
- Harmonized folder:
- Raw data file for blind agent:
- Harmonized benchmark data file, withheld from blind agent:
- Completed do-file, withheld until after scoring:
- Raw merge keys to keep in candidate output:
- Harmonized merge keys for scoring:
- Expected candidate output path: blind_output/candidate_classification.csv
- Expected report path: scoring/{ISO3}_{YEAR}_{SURVEY}_classification_skill_eval.md
```

The blind agent may see the manifest only if the benchmark paths are removed or
redacted. The scorer uses the full manifest.

## Evaluation folder

Create an evaluation working folder outside the production survey folders, for
example:

```text
classification_eval/{ISO3}_{YEAR}_{SURVEY}/
```

Inside it, use this structure:

```text
blind_case/
blind_output/
scoring/
```

`blind_case/` may contain only raw data, raw documentation, helper code lists, and
the relevant skill files. It must not contain harmonized do-files, harmonized
data, QC outputs, or previous comparison notes.

`blind_output/` contains the blind industry report, blind occupation report,
candidate builder, and candidate output.

`scoring/` contains benchmark extracts, match outputs, and discrepancy summaries.

## Step 1: Build the blind case

Copy or symlink only allowed materials into `blind_case/`.

Allowed:

- raw data needed to identify industry and occupation variables
- questionnaires, codebooks, methodology notes, data dictionaries, and
  classification annexes
- ISIC/ISCO helper code lists
- `gld_isic_industry`
- `gld_isco_occupation`
- `gld-classification-code-report`

Prohibited:

- harmonized `Programs/`
- harmonized `Data/Harmonized/`
- harmonized `Work/Q*` or quality-check outputs
- prior report files that reveal final `industrycat_isic` or `occup_isco`
- logs or notes from earlier scoring runs

Before launching blind agents, list the contents of `blind_case/` and verify
that no prohibited path or filename is present. Save that listing in:

```text
scoring/blind_case_file_listing.txt
```

Do not put the full, unredacted case manifest inside `blind_case/`.

## Step 2: Run blind written-analysis agents

Use fresh agent contexts. Run two independent blind written-analysis agents:

- Industry Classification Analysis Agent
- Occupation Classification Analysis Agent

Give each agent only the blind case path and its own task. Do not provide the
completed do-file, harmonized data, expected answer, suspected issue, the other
agent's output, or any discrepancy theory.

If a fresh agent context is not available, do not claim a clean evaluation. You
may do a `contaminated dry run` for debugging, but label it as contaminated and
do not use it to estimate skill accuracy.

Industry agent prompt:

```text
You are testing the GLD industry classification skill on one survey case.

Use only the files inside:
{BLIND_CASE_PATH}

Use these skills from the blind case:
- gld_isic_industry
- gld-classification-code-report

Do not inspect harmonized do-files, harmonized outputs, QC outputs, prior reports,
or comparison notes. If any such files are present, stop and report contamination.

Task:
1. Identify the raw main-job industry variable.
2. Identify secondary-job industry evidence if present, but do not code secondary output.
3. Use raw data and documentation to determine `isic_version`.
4. Test plausible formatting hypotheses, including raw as stored, leading-zero
   padding, trailing-zero padding, first 4 digits, first two digits plus `00`,
   and first two digits after zero-padding plus `00` when relevant.
5. Use broad industry or section variables as
   triangulation evidence when present, but do not treat them as automatically
   authoritative.
6. Write `blind_output/industry_classification_report.md` using the report schema below.

Do not write or modify a production GLD harmonization do-file.
Do not produce candidate code.
```

Occupation agent prompt:

```text
You are testing the GLD occupation classification skill on one survey case.

Use only the files inside:
{BLIND_CASE_PATH}

Use these skills from the blind case:
- gld_isco_occupation
- gld-classification-code-report

Do not inspect harmonized do-files, harmonized outputs, QC outputs, prior reports,
or comparison notes. If any such files are present, stop and report contamination.

Task:
1. Identify the raw main-job occupation variable.
2. Identify secondary-job occupation evidence if present, but do not code secondary output.
3. Use raw data and documentation to determine `isco_version`.
4. Test plausible formatting hypotheses, including raw as stored, leading-zero
   padding, trailing-zero padding, first 4 digits, first two digits plus `00`,
   first two digits after zero-padding plus `00`, and 3-digit plus trailing `0`
   when relevant.
5. Use broad occupation or major-group variables as triangulation evidence when
   present, but do not treat them as automatically authoritative.
6. Write `blind_output/occupation_classification_report.md` using the report schema below.

Do not write or modify a production GLD harmonization do-file.
Do not produce candidate code.
```

## Blind written-report schema

Each written-analysis agent must use this exact structure, with the bracketed
classification replaced by Industry or Occupation:

```markdown
# Blind [Industry/Occupation] Classification Report

## Case
- ISO3:
- Year:
- Survey:
- Raw data file:
- Documentation inspected:

## Access boundary
- Prohibited materials found in blind case: yes/no
- If yes, list and stop:

## Raw source evidence
- Raw source variable:
- Secondary raw source variable, if inspected:
- Broad/section or broad/major-group variable used for triangulation:
- Documented classification evidence:

| Candidate configuration | Example | Version tested | Match evidence | Triangulation evidence | Assessment |
|---|---|---|---|---|---|

| Unresolved raw code | Candidate formatted code | Unweighted cases | Reason left missing |
|---|---|---:|---|

## Coding decision for candidate builder
- GLD variable to create: `candidate_industrycat_isic` or `candidate_occup_isco`
- Chosen classification version:
- Final candidate rule:
- Universe restriction:
- Invalid-code rule:
- Required output type: string
- Merge keys that must be preserved, if known:

## Evidence limits
- Any uncertainty that could change the coding:
```

## Step 3: Run the blind candidate-builder agent

Use a fresh agent context. Give the builder agent only:

- the blind case path
- `blind_output/industry_classification_report.md`
- `blind_output/occupation_classification_report.md`
- raw merge keys from the case manifest

Do not provide the completed do-file, harmonized data, expected answer,
discrepancy theory, or scorer outputs.

Builder prompt:

```text
You are converting blind GLD classification reports into a candidate builder for evaluation.

Use only:
- {BLIND_CASE_PATH}
- blind_output/industry_classification_report.md
- blind_output/occupation_classification_report.md

Use these raw merge keys in the candidate output:
{RAW_MERGE_KEYS}

Do not inspect harmonized do-files, harmonized outputs, QC outputs, prior reports,
comparison notes, or scorer outputs. If any such files are present, stop and
report contamination.

Task:
1. Read the two blind classification reports.
2. Implement exactly the coding decisions stated in those reports.
3. Do not reinterpret raw evidence unless a report is internally impossible to implement.
4. If a report is unclear, stop and write the ambiguity in `blind_output/builder_blockers.md`.
5. Produce a runnable candidate builder that creates exactly:
   - the raw merge keys listed above
   - `candidate_industrycat_isic`
   - `candidate_occup_isco`
6. The builder must write `blind_output/candidate_classification.csv`.
7. If the raw analysis file is person-level, output one row for every person
   record, not only employed records. Use missing candidate values outside the
   candidate universe.

Do not write or modify a production GLD harmonization do-file.
```

The builder agent must return:

```text
blind_output/candidate_builder.do
blind_output/builder_notes.md
```

If Stata is not available, the builder agent may write
`blind_output/candidate_builder.py` instead, but it must produce the same output
columns.

`blind_output/candidate_classification.csv` is created only after Step 4 runs the
candidate builder.

## Step 4: Run the candidate builder

Run the blind builder agent's candidate builder in the evaluation folder, not in the
production survey folders.

The candidate output must contain one row per raw person record when the raw
analysis file is person-level. If the source file is genuinely worker-level,
state that in `builder_notes.md` and explain the merge unit. It must contain:

```text
raw merge keys listed in the case manifest
candidate_industrycat_isic
candidate_occup_isco
```

The candidate output path must be:

```text
blind_output/candidate_classification.csv
```

Candidate variables must be strings. Preserve leading zeros. Use empty string or
missing for uncoded values, but normalize them consistently before scoring.

If the candidate builder cannot run, classify the case as `execution failure` and
record the error. Do not manually repair the candidate logic during scoring. If a
syntax-only repair is needed to inspect the candidate, make a copy, label the run
`contaminated dry run`, and do not use it for accuracy metrics.

## Step 5: Score against completed harmonized output

The scorer may now use the harmonized data. Extract only:

```text
merge keys
lstatus
industrycat_isic
occup_isco
```

Do not inspect the completed do-file before computing match rates.

Merge the candidate output to the harmonized extract using the declared merge
keys from the case manifest. Do not merge by row order. Report merge diagnostics:

- rows in candidate output
- rows in harmonized extract
- matched rows
- candidate-only rows
- harmonized-only rows

If matched rows are below 99 percent of the expected person records, stop and
resolve the merge before interpreting classification accuracy.

## Scoring definitions

Score only primary-job variables:

- `candidate_industrycat_isic` versus harmonized `industrycat_isic`
- `candidate_occup_isco` versus harmonized `occup_isco`

Do not score secondary-job industry or occupation in this evaluation.

Normalize both candidate and benchmark before comparison:

- convert numeric-looking values to strings
- trim spaces
- preserve leading zeros
- treat `""`, `.`, `.a`, `.b`, and Stata missing as missing

Default universe:

- use matched records with harmonized `lstatus == 1`
- if `lstatus` is missing or unavailable in the harmonized extract, use matched
  records where either candidate or benchmark classification is nonmissing and
  state that fallback universe

For each variable, compute:

```text
benchmark_nonmissing = count(benchmark is nonmissing in universe)
candidate_nonmissing = count(candidate is nonmissing in universe)
exact_matches = count(candidate == benchmark and benchmark is nonmissing)
substantive_match_rate = exact_matches / benchmark_nonmissing
full_agreement = count(candidate == benchmark, treating both missing as equal) / universe_count
candidate_missing_benchmark_nonmissing = count(candidate missing and benchmark nonmissing)
candidate_nonmissing_benchmark_missing = count(candidate nonmissing and benchmark missing)
```

If `benchmark_nonmissing == 0`, mark substantive match rate as not applicable.

Use unweighted counts for all scoring. Do not use survey weights.

## Step 6: Discrepancy review

After scoring, identify the largest discrepancy patterns for each variable.

Use this table:

```markdown
| Variable | Benchmark value | Candidate value | Unweighted cases | Share of benchmark nonmissing | Likely discrepancy source | Evidence |
|---|---|---:|---:|---:|---|---|
```

Classify likely discrepancy source using one of these labels:

- `wrong_raw_variable`
- `wrong_version`
- `leading_zero_rule`
- `trailing_zero_rule`
- `first4_vs_first2_rule`
- `raw_first2_vs_padded_first2_rule`
- `detailed_vs_collapsed_level`
- `invalid_code_treatment`
- `broad_variable_used_differently`
- `universe_restriction`
- `string_formatting`
- `merge_or_id_problem`
- `benchmark_may_need_review`
- `insufficient_raw_evidence`
- `other`

Only after the discrepancy table is created may the scorer open the completed
do-file. Use it only to explain how the benchmark was generated and why it
differs from the blind candidate.

## Step 7: Evaluation report

Write one Markdown report per survey case:

```text
scoring/{ISO3}_{YEAR}_{SURVEY}_classification_skill_eval.md
```

Use this structure:

```markdown
# Classification skill evaluation: {ISO3} {YEAR} {SURVEY}

## Clean-room status
- Blind case path:
- Prohibited materials in blind case: yes/no
- Industry analysis agent inspected benchmark materials: yes/no/unknown
- Occupation analysis agent inspected benchmark materials: yes/no/unknown
- Builder agent inspected benchmark materials: yes/no/unknown
- Evaluation status: clean / contaminated / not scoreable / execution failure

## Blind analysis artifacts
- Industry report:
- Occupation report:
- Candidate builder:
- Candidate output:

## Merge diagnostics
| Metric | Count |
|---|---:|

## Match summary
| Variable | Universe count | Benchmark nonmissing | Candidate nonmissing | Exact matches | Substantive match rate | Full agreement | Candidate missing, benchmark nonmissing | Candidate nonmissing, benchmark missing |
|---|---:|---:|---:|---:|---:|---:|---:|---:|

## Discrepancy patterns
| Variable | Benchmark value | Candidate value | Unweighted cases | Share of benchmark nonmissing | Likely discrepancy source | Evidence |
|---|---|---:|---:|---:|---|---|

## Interpretation
- Skill behavior:
- Benchmark behavior:
- Most likely reason for disagreement:
- Should the skill change? yes/no/uncertain
- Should the benchmark do-file be reviewed? yes/no/uncertain

## Recommended skill update
- None, or exact rule/text to add:
```

## Pass/fail bands

Use these bands for triage, not as automatic truth:

- `green`: substantive match rate is at least 98 percent and remaining
  discrepancies are explained
- `yellow`: substantive match rate is 90 to 98 percent, or a small number of
  rule ambiguities explains most discrepancies
- `red`: substantive match rate is below 90 percent, or the blind agent selected
  the wrong raw source, version, or formatting family
- `benchmark review`: the blind candidate appears better supported by raw
  evidence than the completed harmonized code
- `not scoreable`: merge keys or benchmark variables cannot be established
- `contaminated`: blind phase had access to prohibited benchmark materials

Score `industrycat_isic` and `occup_isco` separately. A case can be green for
one and red for the other.

## Iteration loop

After at least three clean cases, synthesize recurring discrepancy sources.

Update `gld_isic_industry`, `gld_isco_occupation`, or
`gld-classification-code-report` only when the same failure pattern is caused by
ambiguous or missing skill instructions.

Do not update production skills merely to reproduce a benchmark if the blind
agent's decision is better supported by raw data and documentation. In that case,
flag the completed do-file for review.

## Final response

When reporting back to the user, include:

- cases evaluated
- clean-room status for each case
- match rates for `industrycat_isic` and `occup_isco`
- top discrepancy source for each failed or yellow case
- exact recommended skill edits, if any

Do not paste long discrepancy tables into the final response unless the user asks.
