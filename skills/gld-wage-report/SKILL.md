---
name: gld-wage-report
description: Use when adding or recreating the wage section of a GLD intake/report Markdown file. Produces a human-approved wage construction note for `wage_no_compen`, `unitwage`, `wage_no_compen_2`, and `unitwage_2`, including wage universe, questionnaire wording, currency, raw monetary scale, transformations, exact and bracket variables, imputation rule, missingness, and validation checks.
---

# GLD Wage Report

Create a concise, human-readable wage section for a GLD survey report. This section is the bridge between raw wage availability and do-file coding: it gives the agent enough approved information to create `wage_no_compen` and, when secondary earnings are available, `wage_no_compen_2` consistently. A variable-availability row is not enough. Use this skill together with `gld_wage_no_compen` when writing code.

Terms used here:
- **Microdata / raw data**: the record-level survey file as delivered, before any GLD harmonization.
- **Retained**: present in the questionnaire AND kept in the raw delivered data.

## Bundled resources

- `assets/wage_section_template.md` — the section skeleton (universe paragraph, monetary-unit table, exact/bracket tables, proposed-construction table, validation table) to copy and fill. Do not invent a different table format.
- `references/sources.md` — GLD Manual Labor module and data dictionary links.

## Placement

Add the section after the last preceding section present in the report. The canonical section order and the heading-to-skill map are owned by `gld-full-survey-report`; defer to it rather than hardcoding a neighboring section here.

Use the top-level heading `# Wages`, then exactly: `## Wage universe and concept`, `## Monetary unit and transformations`, `## Exact and bracketed earnings`, `## Proposed wage construction`, `## Wage validation checks`.

## Required evidence

Use questionnaire and raw data together. Collect: questionnaire wording for wage, labor income, net business income, and in-kind income questions; the universe of the wage question (especially whether it is asked of paid employees only or all employed people); the raw employment-status variable and harmonized `empstat` mapping; the exact wage response-status, exact wage amount, and bracket wage variables if any; secondary-job exact earnings, bracket earnings, and pay-period variables if any; value labels and bracket boundaries; refusal/don't-know/cannot-define/zero/missing codes; the currency of each monetary amount as stated in the questionnaire, codebook, value label, variable label, or official report; the raw scale of each monetary variable (units, thousands, hundreds, cents, or another multiplier); whether each raw monetary variable must be multiplied, divided, deflated, currency-converted, netted, or otherwise transformed; whether components use different units or scales; the wage reference unit (last month, last payment, weekly, annual); whether the same reference unit applies to secondary-job earnings; whether earnings include bonuses, premiums, in-kind payments, profits, net business income, or other adjacent labor-income sources; counts of exact reporters, bracket reporters, refusals, and wage-eligible missing cases; and counts of secondary-job earnings reporters and secondary-job holders when secondary earnings are available.

All counts are unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, bracket labels, or codebook labels are not in English, preserve the original and add a separate English translation. In wage tables, place the English-translation column immediately after the original raw-label/source-wording column — the only permitted extra column.

## Judgment

**Universe and concept.** State who is asked the wage question, whether it covers main job / secondary job / both, whether it is employees only or also employers/self-employed, the earnings concept and time unit, the currency and raw monetary scale, and whether in-kind/bonuses/business profits and adjacent non-wage income sources should be included.

**Monetary unit and transformations.** State the monetary unit before any coding rule — this is mandatory even when no transformation is needed. Include separate rows for main-job and secondary-job earnings when both exist, and say explicitly when the same transformation applies to `wage_no_compen_2`. If the source does not state currency or scale, write `not stated` and add a hold or validation rule; do not assume an amount is in units when labels say thousands or when observed values are implausibly small.

**Exact and bracketed earnings.** Show response-status counts and, when brackets exist, the bracket mapping. If both exact and bracket values exist, do not automatically use midpoints: state whether bracket values will be imputed from exact reporters or converted to midpoint/lower bound, and identify which exact reporters can be assigned to the same bracket structure for donor means. State the `wage_no_compen_2` rule separately when secondary exact/bracket values exist. If the top bracket is open-ended, do not invent an upper bound unless the user explicitly approves it.

**Proposed construction.** State the approved rule in code-ready prose covering the exact-value rule, monetary unit/scale transformation, zero handling, refusal/missing handling, bracket-only rule, donor cells or midpoint rule, business/self-employment income rule, in-kind inclusion/exclusion rule, wage universe restriction, `unitwage` rule, and the secondary-job wage and `unitwage_2` rules when secondary earnings are available.

## Guardrails

- Do not code `wage_no_compen` from availability alone, or before identifying the currency, raw monetary scale, and all required transformations.
- If the questionnaire, codebook, or raw label says amounts are in thousands, cents, or another scaled unit, state the multiplier/divisor and apply it in the do-file. If monetary scale is unclear, mark the construction as hold or add an explicit validation requirement; do not silently use the raw amount.
- Include wage-adjacent sources (net business income, self-employment income, employer income) when available and their frequency/concept is comparable; do not include business/self-employment income when the concept is uninterpretable or the frequency cannot be reconciled.
- Include in-kind payments only when the frequency matches cash income or can be converted without assumptions; otherwise document but exclude.
- Do not set `unitwage` (or `unitwage_2`) nonmissing for people with missing `wage_no_compen` (or `wage_no_compen_2`), unless the user explicitly asks to preserve source information.
- Do not use bracket codes directly as wage amounts, and do not invent top-bracket upper bounds.
- Blank `wage_no_compen` for anyone **outside the approved wage universe** — match the restriction to the universe documented in this section; do not hardcode an employees-only rule. When excluding people who fall outside *either* of two conditions, combine the conditions with `|`, not `&`:
  - employed-only universe: `replace wage_no_compen = . if lstatus != 1`
  - paid-employees-only universe: `replace wage_no_compen = . if lstatus != 1 | empstat != 1`
  - universe that also includes employers/self-employed: restrict on `lstatus` and the *approved* `empstat` set (e.g. `inlist(empstat, ...)`), not `empstat != 1`

## Wage validation checks

Include in the validation table the checks that code generation must run after coding: nonmissing `wage_no_compen` among employed; nonmissing `wage_no_compen` by employment status; nonmissing `wage_no_compen` outside the approved wage/income universe; nonmissing `unitwage` when `wage_no_compen` is missing; nonmissing `wage_no_compen_2` among secondary-job holders when secondary earnings are available; nonmissing `unitwage_2` when `wage_no_compen_2` is missing; wage distribution looks like monetary amounts, not response codes; wage distribution looks like the intended monetary scale after transformations, not raw thousands/cents or unconverted currency; every multiplication/division/currency-conversion/netting step is documented in the report and mirrored in the do-file note; bracket-only imputations are based on valid exact-wage donors; and included cash, in-kind, wage, and business-income components have compatible frequencies.
