<!--
Template for the abridged adjacent-year reuse report. Copy this skeleton into
{ISO3}_{TARGET_YEAR}_adjacent_year_reuse_report.md in the target-year harmonized
Work folder. Use exactly this section order and these table columns.

Each cell shows [generic description of what belongs there]; any country name is
a labelled EXAMPLE only — replace it, never copy it.

Status palette (keep exactly — see SKILL.md, flagged not to alter):
  green        <span style="color:#1a9850">●</span>
  light green  <span style="color:#91cf60">●</span>
  yellow       <span style="color:#fee08b">●</span>
  red          <span style="color:#d73027">●</span>
The report table displays status as a colored circle, not as text. The CSV reuse
matrix uses the exact text labels: green, light green, yellow, red.
-->

# {ISO3} {TARGET_YEAR} Adjacent-Year Reuse Report

Reference year: {REFERENCE_YEAR}<br>
Target year: {TARGET_YEAR}<br>
Date: {DATE}

## 1. Inputs Checked

[Briefly state the raw files, reference do-file or report, and documents checked.]

Also state what was not inspected:

The existing {TARGET_YEAR} harmonization do-file was not inspected. This report
compares the {TARGET_YEAR} raw data with the {REFERENCE_YEAR} raw data and the
variables required by the {REFERENCE_YEAR} harmonization logic.

## 2. Overall Reuse Finding

[One short paragraph with the conclusion — finding first.]

<!-- EXAMPLE (replace): The {REFERENCE_YEAR} code is partly reusable for
{TARGET_YEAR}. The demographic, education, labor, main-job status,
classification, and main-job wage variables mostly match. The main exceptions
are {specific variables or blocks}, which require target-year-specific coding
before the do-file can be reused safely. -->

## 3. Raw Data Structure Comparison

| Item | Reference year | Target year |
|---|---:|---:|
| Observations | [N] | [N] |
| Variables | [N] | [N] |
| Common variable names | [N] | [N] |
| Variables only in reference year | [N] | [N] |
| Variables only in target year | [N] | [N] |
| Common variables with type differences | [N] | [N] |
| Common variables with label differences | [N] | [N] |

[One paragraph: is the raw data structure close enough for reuse?]

## 4. Key Variable Availability

Start with the GLD-variable reuse matrix covering EVERY GLD variable harmonized
in the reference year — not only the ones with problems. This is the main summary
table for the reuse decision.

| GLD variable | Reference-year raw source(s) | Target-year raw source(s) | Reuse status | Target-year implication |
|---|---|---|---|---|
| `weight` | [ref raw source(s)] | [target raw source(s)] | <span style="color:#1a9850">●</span> | [implication] |
<!-- one row per reference-year GLD variable; pick the circle matching the CSV
     reuse_status (green / light green / yellow / red) -->

Then the block-level summary. Focus on differences that affect harmonization.

| Block | Reference-year variables absent from target year | Reuse consequence |
|---|---|---|
| IDs and weights | [absent vars or none] | [consequence] |
| Geography | | |
| Migration | | |
| Labor status | | |
| Employment status and sector | | |
| Wages | | |
| Industry and occupation | | |
| Education | | |

## 5. Identifier and Weight Checks

[Concrete statements:]
- whether the reference-year person ID exists in the target year
- whether a target-year substitute is unique (state the tested candidate and the
  duplicate count if it fails)
- whether weights exist with comparable names and types
- whether there is any duplicate ID issue

## 6. Sensitive Variable Checks

Include only variables or blocks where reuse is risky.

<!-- EXAMPLE label only: for a target year built from an adjacent reference year,
     the risky block was often `lstatus`. Replace with this survey's risky block. -->

### Labor Status

The reference-year route-based labor-status rule was applied to the target raw
data where variables were available. The target year lacks `{missing_variable}`,
so that route could not be tested.

<!-- If any required labor-status route variable is missing, add a target-year
     reconstruction note here following gld-labor-status-report: minimum labor
     age, employment blocks, unemployment route, summary-variable comparison if
     available, and coding implication. -->

| Status from reference-year rule | Count |
|---|---:|
| Employed | [N] |
| Unemployed | [N] |
| Outside labor force | [N] |
| Missing | [N] |

Comparison against target-year summary activity variable:

| Summary activity category | Employed route | Unemployed route | Non-LF route | Missing route | Total |
|---|---:|---:|---:|---:|---:|
| [category] | | | | | |

[After each sensitive check, one short paragraph on the practical reuse
consequence.]
