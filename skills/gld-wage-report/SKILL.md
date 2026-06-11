---
name: gld-wage-report
description: Use when adding or recreating the wage section of a GLD intake/report Markdown file. Produces a human-approved wage construction note for `wage_no_compen`, `unitwage`, `wage_no_compen_2`, and `unitwage_2`, including wage universe, questionnaire wording, currency, raw monetary scale, transformations, exact and bracket variables, imputation rule, missingness, and validation checks.
---

# GLD Wage Report

## Purpose

Create a concise, human-readable wage section for a GLD survey report.

This section is the bridge between raw wage availability and do-file coding. It should give the agent enough approved information to create `wage_no_compen` and, when secondary earnings are available, `wage_no_compen_2` consistently. A variable-availability row is not enough.

Use this skill together with `gld_wage_no_compen` when writing code.

## Placement

Add the section after `# Employment status and sector` and before `# Industry and occupation classifications`, unless the user gives another order.

Use this top-level heading:

```markdown
# Wages
```

Then include exactly:

```markdown
## Wage universe and concept
## Monetary unit and transformations
## Exact and bracketed earnings
## Proposed wage construction
## Wage validation checks
```

## Required evidence

Use questionnaire and raw data together.

Collect:

- questionnaire wording for wage, labor income, net business income, and in-kind income questions
- universe of the wage question, especially whether it is asked of paid employees only or all employed people
- raw employment-status variable and harmonized `empstat` mapping
- exact wage response-status variable, if any
- exact wage amount variable, if any
- bracket wage variable, if any
- secondary-job exact earnings, bracket earnings, and pay-period variables, if any
- value labels and bracket boundaries
- refusal, don't know, cannot define, zero, and missing codes
- currency of each monetary amount, as stated in the questionnaire, codebook, value label, variable label, or official report
- raw scale of each monetary variable, such as units, thousands, hundreds, cents, or another multiplier
- whether each raw monetary variable must be multiplied, divided, deflated, converted across currencies, netted, or otherwise transformed
- whether different components use different monetary units or scales
- wage reference unit, such as last month, last payment, weekly, or annual
- whether the same reference unit applies to secondary-job earnings
- whether earnings include bonuses, premiums, in-kind payments, profits, net business income, or other adjacent labor-income sources
- counts of exact reporters, bracket reporters, refusals, and wage-eligible missing cases
- counts of secondary-job earnings reporters and secondary-job holders when secondary earnings are available

All counts should be unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, bracket labels, or codebook labels are not in English, preserve the original wording and add a separate English translation in the report. For wage tables, add the English translation column immediately after the original raw-label or source-wording column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Section 1: Wage universe and concept

Start with a short paragraph that answers:

- Who is asked the wage question?
- Is the wage question for the main job, secondary job, or both?
- Does the question cover employees only, or also employers/self-employed?
- What earnings concept is asked?
- What is the time unit?
- What is the currency and raw monetary scale?
- Does the wage concept include in-kind payments, bonuses, or business profits?
- Are there adjacent non-wage income sources, such as net business income, that should be included?

Use plain language:

```markdown
The questionnaire asks [raw universe] about [earnings concept] for [job/reference period]. This supports coding `wage_no_compen` for [approved GLD universe]. The question [does/does not] include business profits or self-employment income. [If applicable: a separate net business income / self-employment income source is available and is included because it is wage-adjacent and has a comparable frequency.]
```

## Section 2: Monetary unit and transformations

State the monetary unit before any coding rule. This section is mandatory even when no transformation is needed.

Use this table:

```markdown
| Component | Raw variable | Currency | Raw scale/unit in source | Transformation for `wage_no_compen` / `wage_no_compen_2` | Evidence |
|---|---|---|---|---|---|
```

Examples of `Raw scale/unit in source`:

- `local currency units`
- `thousand tugriks`
- `cents`
- `nominal local currency`
- `USD`
- `monthly amount already in local currency`

Examples of `Transformation for wage_no_compen`:

- `Use as reported`
- `Multiply by 1,000`
- `Divide by 100`
- `Convert to local currency using [source/rate]`
- `Convert gross to net using [rule]`
- `Exclude because scale/frequency is not comparable`

Include separate rows for main-job and secondary-job earnings when both exist. If the same transformation applies to `wage_no_compen_2`, say so explicitly in the transformation column.

If the source does not state the currency or scale, write `not stated` and add a hold or validation rule. Do not assume that an amount is in units when labels say thousands or when observed values are implausibly small.

## Section 3: Exact and bracketed earnings

Describe the raw variables and show the response-status counts.

Use this table:

```markdown
| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|
```

Then show the bracket mapping table when brackets exist:

```markdown
| Raw bracket variable | Raw code | Raw label | Point value or imputation use |
|---|---:|---|---|
```

Rules:

- If both exact and bracket values exist, do not automatically use midpoints. State whether bracket values will be imputed from exact reporters or converted to midpoint/lower bound.
- If secondary-job exact and bracket values exist, state the `wage_no_compen_2` rule separately from the main-job rule.
- If the top bracket is open-ended, do not invent an upper bound unless the user explicitly approves it.
- If exact values and bracket values are both present, identify which exact reporters can be assigned to the same bracket structure for donor means.

## Section 4: Proposed wage construction

State the approved rule in code-ready prose.

Include:

- exact value rule
- monetary unit and scale transformation
- zero handling
- refusal and missing handling
- bracket-only rule
- donor cells or midpoint rule
- business/self-employment income rule, if available
- in-kind inclusion or exclusion rule
- wage universe restriction
- `unitwage` rule
- secondary-job wage rule and `unitwage_2` rule, if secondary earnings are available

Use this format:

```markdown
The proposed construction is:

| Step | Rule |
|---|---|
| Monetary unit and scale |  |
| Exact values |  |
| Bracket-only values |  |
| Donor cells / midpoint |  |
| Business/self-employment income |  |
| In-kind income |  |
| Universe restriction |  |
| `unitwage` |  |
| Secondary-job earnings |  |
| `unitwage_2` |  |
```

## Section 5: Wage validation checks

Include the checks that code generation must run after coding.

Use this table:

```markdown
| Check | Expected result |
|---|---|
```

Required checks:

- nonmissing `wage_no_compen` among employed
- nonmissing `wage_no_compen` by employment status
- nonmissing `wage_no_compen` outside approved wage/income universe
- nonmissing `unitwage` when `wage_no_compen` is missing
- nonmissing `wage_no_compen_2` among secondary-job holders, when secondary earnings are available
- nonmissing `unitwage_2` when `wage_no_compen_2` is missing
- wage distribution looks like monetary amounts, not response codes
- wage distribution looks like the intended monetary scale after transformations, not raw thousands/cents or unconverted currency
- every multiplication, division, currency conversion, or netting step is documented in the report and mirrored in the do-file note
- bracket-only imputations are based on valid exact-wage donors
- included cash, in-kind, wage, and business-income components have compatible frequencies

## Output skeleton

```markdown
# Wages

## Wage universe and concept

[Concise paragraph on questionnaire universe, wage concept, reference period, and whether the source is employee wage or broader labor income.]

## Monetary unit and transformations

| Component | Raw variable | Currency | Raw scale/unit in source | Transformation for `wage_no_compen` / `wage_no_compen_2` | Evidence |
|---|---|---|---|---|---|

## Exact and bracketed earnings

| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|

| Raw bracket variable | Raw code | Raw label | Point value or imputation use |
|---|---:|---|---|

## Proposed wage construction

The proposed construction is:

| Step | Rule |
|---|---|
| Monetary unit and scale |  |
| Exact values |  |
| Bracket-only values |  |
| Donor cells / midpoint |  |
| Business/self-employment income |  |
| In-kind income |  |
| Universe restriction |  |
| `unitwage` |  |
| Secondary-job earnings |  |
| `unitwage_2` |  |

## Wage validation checks

| Check | Expected result |
|---|---|
```

## Guardrails

- Do not code `wage_no_compen` from availability alone.
- Do not code `wage_no_compen` before identifying the currency, raw monetary scale, and all required transformations.
- If the questionnaire, codebook, or raw label says amounts are in thousands, cents, or another scaled unit, the report must state the multiplier/divisor and the do-file must apply it.
- If monetary scale is unclear, mark the wage construction as hold or add an explicit validation requirement; do not silently use the raw amount.
- Include wage-adjacent sources such as net business income, self-employment income, or employer income when they are available and their frequency/concept is comparable.
- Do not include business or self-employment income if the concept is not interpretable or the frequency cannot be reconciled.
- Include in-kind payments only when the frequency matches cash income or can be converted without assumptions.
- If in-kind frequency differs and cannot be reconciled, document it in the report and do-file note but do not include it.
- Do not set `unitwage` nonmissing for people with missing `wage_no_compen`, unless the user explicitly asks for unit to preserve source information.
- Do not set `unitwage_2` nonmissing for people with missing `wage_no_compen_2`, unless the user explicitly asks for unit to preserve source information.
- Do not use `&` when the restriction means outside either labor-status or employment-status universe. Use `|`, for example: `replace wage_no_compen = . if lstatus != 1 | empstat != 1`.
- Do not use bracket codes directly as wage amounts.
- Do not invent top-bracket upper bounds.
