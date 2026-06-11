---
name: gld-labor-status-report
description: Use when adding or recreating the labor-status section of a GLD intake/report Markdown file after the weights and observations section. Produces minimum labor age, employment building blocks, and unemployment logic using questionnaire flow, raw data counts, and GLD labor-status conventions.
---

# GLD Labor Status Report

## Purpose

Create a human-readable labor-status section for a GLD survey report.

This skill is for the report note, not for writing the harmonization code. It should summarize whether the labor-status construction is understandable, internally additive, and aligned with the questionnaire logic.

Use alongside:

- `gld-employment-blocks` for questionnaire skip-pattern logic and additive employment blocks.
- `gld_labor_status` for GLD `lstatus`, temporary absence, future starters, and ILO/ICLS interpretation.

## Placement

Add the section after `# Weights and observations`.

Use this top-level heading:

```markdown
# Labor status
```

Then include exactly these subsections unless the user asks otherwise:

```markdown
## Minimum labor age
## Employment
## Unemployment
```

Do not add a not-in-labor-force subsection by default. Not in labor force is the residual group after employment and unemployment unless the user explicitly asks to inspect `nlfreason` or potential labor force.

## Required evidence

Use the actual survey materials and raw data. Do not rely only on the do-file.

Collect:

- questionnaire labor-module universe and age range
- first labor-screening question observed in raw data
- raw age variable
- employment screening questions and skip patterns
- market-orientation questions for own-use agriculture, fishing, livestock, or household production, if present
- temporary absence questions, reasons, expected duration/return, and pay/job-attachment tests
- job-search questions and reference period
- future-starter questions, if present
- availability question and timing
- derived raw labor-status or unemployment variables, if retained, as comparison variables only unless fallback is justified
- do-file `lstatus` logic only as a comparison/check

All counts should be unweighted unless the user explicitly asks for weighted counts.

If raw categories, value labels, questionnaire wording, skip-pattern labels, or codebook labels are not in English, preserve the original wording and add a separate English translation in the report. For labor-status tables, add the English translation column immediately after the original questionnaire-logic, raw-meaning, or raw-label column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Derived Status Comparison Guardrail

If the raw data include a summary labor or activity-status variable, such as `CONDACT`, do not use it as the primary labor-status construction. First reconstruct the employed and unemployed buckets from the questionnaire route and retained raw variables.

The comparison is mandatory. Build a constructed labor-status diagnostic from the additive buckets:

- constructed employed: any reconstructed employment block is true
- constructed unemployed: not constructed employed, meets the reconstructed unemployment route
- constructed residual/not in labor force: labor-module eligible, not constructed employed, and not constructed unemployed
- constructed missing/unclear: questionnaire route cannot be evaluated from retained variables

Use the summary labor variable only as:

- a diagnostic comparison against the reconstructed buckets
- a fallback when the questionnaire route cannot be reconstructed from retained raw variables
- a fallback when documented edge cases cannot be reconstructed without the official derived status

If recommending a fallback to the summary labor variable, the report must state:

- which questionnaire-route variables are missing or insufficient
- the strict reconstructed rule and count
- the summary-variable rule and count
- the full cross-tab between the summary labor variable and constructed labor-status diagnostic
- the mismatch count, affected groups, and raw-response patterns behind each off-diagonal cell
- why the fallback is necessary
- the exact code-ready rule and any correction, such as invalid occupation recoding

If questionnaire route variables are retained and the additive blocks reconcile, use the reconstructed buckets. If the route cannot be reconstructed and fallback is not justified, mark the labor-status rule as `hold`.

Use this comparison table when a summary labor variable is retained:

```markdown
Summary labor-status comparison:

| Summary labor status | Constructed employed | Constructed unemployed | Constructed residual/not LF | Constructed missing/unclear | Total |
|---|---:|---:|---:|---:|---:|
| [Summary category/code] | N | N | N | N | N |
```

Then summarize the off-diagonal cells:

```markdown
Mismatch review:

| Mismatch group | Raw questionnaire pattern | Cases | Interpretation | Coding implication |
|---|---|---:|---|---|
| Summary employed, reconstructed not employed | [Key raw responses] | N | [Why this is flagged] | [Use buckets / use summary fallback / hold] |
```

Do not label a summary category as wrong only because it differs from the reconstructed rule. Use the mismatch table to show whether the summary variable appears to be capturing a valid questionnaire edge case, whether the reconstruction is missing a route, or whether the summary variable appears inconsistent with retained questionnaire responses.

In the report prose, treat diagonal cells in the comparison table as agreement between the summary variable and the reconstructed buckets. Treat off-diagonal cells as audit groups that need explanation before deciding whether the summary variable, the reconstruction, or both need adjustment.

## Section 1: Minimum labor age

Answer:

- What age group is supposed to receive labor questions, based on the questionnaire?
- What is the minimum observed age with nonmissing labor-module information in the raw data?
- Are questionnaire universe and raw data consistent?
- How many age-eligible respondents are missing the first labor question?
- Are any below-minimum-age respondents observed in the labor module?

Use concise prose.

Example pattern:

```markdown
## Minimum labor age

The main labor questionnaire is for household members aged XX years and above. This is consistent with the raw data: the minimum age with nonmissing `RAW_FIRST_LABOR_QUESTION` is XX, no person below age XX has nonmissing `RAW_FIRST_LABOR_QUESTION`, and N people age XX+ have observed `RAW_FIRST_LABOR_QUESTION`. There are N people age XX+ with missing `RAW_FIRST_LABOR_QUESTION`; these are the high-missingness age-eligible records described in the observations section.
```

If the questionnaire and raw data are inconsistent, state the inconsistency plainly and give the count.

## Section 2: Employment

Derive employment from questionnaire routing into the main-job module, job-count module, occupation module, or equivalent employed branch.

Rules:

- Make blocks mutually exclusive.
- Order blocks according to questionnaire flow.
- Add counts for each block.
- Include a total row that equals the sum of the employment blocks.
- If own-use production is asked, describe whether it is counted or excluded.
- If market-orientation is asked, explicitly mention sale versus own/family use.
- Treat temporary absence according to the questionnaire route and job-attachment tests, not by assumption.

Use this table:

```markdown
## Employment

The employment definition follows the questionnaire route into the [main-job/job-count/occupation] module. [Add one sentence on market orientation or temporary absence only if relevant.]

| Employment block | Questionnaire logic | Cases |
|---|---|---:|
| [Block name] | [Raw question condition in plain language, with variable names where useful.] | N |
| Total employed from employment blocks | Sum of mutually exclusive employment blocks above. | N |
```

Do not replace this table with a tabulation of a raw summary labor-status variable. If a summary variable is retained, add the required summary labor-status comparison and mismatch review after the reconstructed employment and unemployment buckets.

If own/family-use production is excluded, add:

```markdown
Additional own-consumption check:

| Own-use production check | Cases |
|---|---:|
| Own/family-use [agricultural/livestock/fishing/household] production not counted as employment | N |
```

Do not include non-employed or not-in-labor-force buckets in the employment table.

## Section 3: Unemployment

Describe unemployment from the questionnaire non-employed route.

Default ILO comparison:

```text
not employed
+ looking for work or future starter
+ available to work
```

Use the survey's reference periods and timing:

- search period, such as last 4 weeks
- availability timing, such as next 2 weeks
- future-starter expected start period, if asked

If the survey is consistent with the ILO-style rule, say so briefly. If it is not consistent, flag the difference and give counts.

Use this table:

```markdown
## Unemployment

The questionnaire unemployment route is conceptually consistent with the ILO rule: a person is unemployed if not employed, either looked for work/tried to start a business or is a future starter, and is available to work. [Adjust this sentence if the survey differs.]

| Unemployment component | Cases |
|---|---:|
| Looking for work / tried to start business in [reference period] | N |
| Future starters | N |
| Looking for work or future starter | N |
| Available to work within [availability period] | N |
| Looking for work or future starter and available to work | N |
```

If there are no future-starter questions or no future starters, keep the future-starter row and set it to `0`.

If future starters cannot be reconstructed because raw variables are not retained, say so and explain the evidence. If a raw derived unemployment indicator is retained and justified by the questionnaire, it may be used to infer future starters, but the note must say that explicitly.

Example:

```markdown
In the received raw data, `G1` and `G2` are not retained, so future starters cannot be fully reconstructed from observed questionnaire variables alone. The raw file retains a derived `Unemployed` indicator, which captures N available future starters with no observed search-method response. The final count below equals the retained raw `Unemployed` indicator.
```

## Quality checks before writing

Before adding the section, verify:

- minimum labor age matches the questionnaire or the mismatch is flagged
- employment blocks are mutually exclusive
- employment block total equals the sum of component rows
- own-use or mainly-own-consumption production is addressed if asked
- unemployment is counted only after employment is excluded
- future-starter row is present even if zero
- availability row uses the correct raw availability variable
- derived unemployment is used only when the retained raw variables cannot reconstruct the questionnaire route
- any use of a raw summary labor-status variable is supported by the fallback evidence required above
- if a summary labor-status variable is available, the reconstructed buckets are cross-tabbed against it and off-diagonal mismatch groups are reviewed before any fallback is recommended
- final unemployed count is explained if it differs from a strict search-and-availability reconstruction

## GEO 2023 pattern

For GEO 2023 LFS, the labor section used:

- minimum labor age: 15
- first labor question: `A1`
- market-oriented family agricultural/fishery production from `A1_5` and `A1_6`
- work, business, and unpaid household help from `A2`, `A3`, and `A4`
- temporary absence from `A6`, `A7`, `A8`, and `A9`
- own/family-use agricultural production as an additional exclusion check
- looking for work from `G3` search-method variables
- availability from the retained raw availability variable
- future starters inferred from retained raw `Unemployed` because `G1` and `G2` were not retained

This pattern is an example only. For other surveys, reconstruct the blocks from that survey's questionnaire.
