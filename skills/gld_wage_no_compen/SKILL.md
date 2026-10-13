---
name: gld_wage_no_compen
description: Use when creating, reviewing, or debugging GLD `wage_no_compen`, `unitwage`, `wage_no_compen_2`, and `unitwage_2` coding, especially when survey earnings are reported as exact amounts or as intervals. Helps decide how to code point wages, interval wages, secondary-job earnings, and top-coded maximum brackets in a consistent GLD way.
---

# GLD wage_no_compen

Use this skill when the user asks how to code `wage_no_compen`, `unitwage`, `wage_no_compen_2`, or `unitwage_2`, or when a GLD harmonization do-file contains wage variables reported as exact amounts, intervals, or multiple compensation components.

## Bundled resources
- `references/sources.md` — GLD Manual Labor module + data dictionary links (authority for the wage variable definitions and universe).

Terms used here:
- **Raw / delivered data**: the record-level survey file (one row per person or household) as delivered, before any GLD harmonization.
- **Retained**: present in the questionnaire AND kept in the delivered raw data. A question can be asked but not retained (e.g. an exact amount asked first but only the bracket kept in the file).

## Output goal

This skill should produce one of two outcomes:

- a cleared wage construction for `wage_no_compen` and `unitwage`
- a cleared secondary-job wage construction for `wage_no_compen_2` and `unitwage_2`, when secondary earnings are available
- a hold decision that leaves wage variables missing until the wage universe, question wording, or imputation rule is approved

Do not treat a variable-availability table as enough evidence to code wages. Wages require a specialist decision because the same raw module may mix employee wages, employer income, self-employment profits, exact values, bracket values, and nonresponse codes.

## First step: identify what wage information is available

Before coding `wage_no_compen`, identify exactly what wage information the survey provides in the questionnaire and what is actually retained in the delivered raw data.

Check whether the source contains:

- separate main-job and secondary-job earnings questions
- income information for employees only
- income information for employers and the self-employed as well
- exact numeric wages only
- wage ranges or brackets only
- both exact numeric wages and wage ranges
- cash earnings only
- in-kind earnings only
- both cash and in-kind earnings
- the currency of each monetary amount
- the raw monetary scale of each amount, such as local currency units, thousands, cents, or another multiplier
- monetary transformations needed before coding, such as multiplying, dividing, currency conversion, inflation adjustment, or netting

Be explicit about the universe of the source wage variable. A survey may collect labor income for all employed persons, including employees, employers, and the self-employed. If the questionnaire has wage-adjacent income such as net business income, self-employment income, employer income, or profits from own-account work, include it in the harmonized wage/income construction when the concept and frequency can be made comparable. Document which worker groups are included.

Also verify whether the questionnaire flow matches the raw data. A survey may ask first for an exact amount and only ask for a bracket when the respondent cannot provide one, while the delivered raw file may retain only the bracketed version.

This identification step comes first. Do not choose a wage methodology until you know whether the source supports exact wages, brackets, or both.

If the survey has a secondary-job module, explicitly decide whether `wage_no_compen_2` and `unitwage_2` can be coded. Do not leave secondary earnings out of the construction merely because the primary wage block is complete.

## Required wage sign-off table

Before writing code, prepare a short sign-off table. This can be a Markdown table in the report, issue log, or Work note.

| Item | Evidence | Decision |
|---|---|---|
| Wage universe | Who is asked the earnings question: paid employees only, all employed, self-employed, employers, unpaid workers, or a subset | Code all approved wage/labor-income groups with comparable concepts and frequencies; hold if unclear |
| Wage concept | Exact wage, salary, labor income, net business income, business profit, gross earnings, cash only, in-kind, or total compensation | Decide which components enter `wage_no_compen` and which are documented but excluded |
| Currency and raw scale | Currency and whether raw amounts are recorded in units, thousands, cents, or another scale | Apply and document the multiplier/divisor/conversion before coding |
| Transformations | Multiplication, division, currency conversion, gross-to-net, net-to-gross, or deflation/inflation adjustments | Mirror the approved report rule exactly in the do-file |
| Reference unit | Daily, weekly, monthly, annual, last payment, usual payment, or mixed | Code `unitwage`; do not change GLD labels |
| Secondary earnings | Whether secondary-job exact amounts, brackets, and units exist | Code `wage_no_compen_2` and `unitwage_2` when the concept and frequency are clear; otherwise hold or leave missing |
| Exact values | Raw variable, valid amount range, zero treatment, nonresponse codes | Use exact values directly when valid |
| Brackets | Raw bracket variable, bracket boundaries, open top code | Impute from exact donors or use midpoint/lower bound |
| Imputation | Donor pool, donor cells, fallback cells, winsorization, weights | Approve or hold |
| Missingness | Missing wage among wage-eligible workers and reason if known | Document large or structured gaps |

If any row cannot be filled from the questionnaire, raw data, or a human sign-off, do not invent a wage rule. Leave `wage_no_compen` missing and document the hold.

## Core rule

`wage_no_compen` should be a numeric wage amount for the primary job, using the most defensible information available in the source. `wage_no_compen_2` follows the same principle for the secondary job when secondary earnings are observed and the universe is secondary-job holders.

Before assigning any amount, verify the currency and raw scale. If the questionnaire, codebook, variable label, value label, or official report states that amounts are reported in thousands, cents, or another scaled unit, apply the required multiplier or divisor in the `wage_no_compen` block and document it in the note. Do not silently use raw amounts when the scale is unclear or when values are implausibly small for the stated currency.

For this GLD workflow, `wage_no_compen` may combine employee wages with wage-adjacent income sources such as net business income, self-employment income, employer income, or own-account profits when the survey collects those concepts and the frequency is comparable. Do not restrict mechanically to paid employees when the questionnaire collects a comparable income measure for non-wage workers. Do not combine components when the concept or frequency is not interpretable.

When wages are split into cash and in-kind components:

- first verify whether the source applies to employees only or to all employed persons
- combine cash and in-kind only when they are reported for the same frequency or can be converted to the same frequency without adding assumptions
- if cash and in-kind frequencies differ and cannot be reconciled, use the cash/comparable component only
- document excluded in-kind components in the do-file note and the report
- document clearly how cash, in-kind, wage, and business-income components were handled

Do not assume the raw wage variable is an amount just because the questionnaire asks about earnings. Always verify whether the received variable contains:

- actual monetary values
- bracket codes
- response-status codes
- separate cash and in-kind components
- scaled monetary values, for example values recorded in thousands rather than base currency units

If the raw variable behaves like a code rather than an amount, stop and inspect the source before harmonizing.

If the raw variable behaves like a scaled amount, for example a plausible wage distribution only after multiplying by 1,000, record the evidence and apply the transformation.

## Decision tree

### Case 1: only exact numeric wages are provided

If the delivered data retain only exact numeric wage values:

- use the exact numeric wage directly
- apply any approved currency or scale transformation first, for example multiply by 1,000 when the source stores values in thousands
- clean obvious invalid values conservatively
- document any treatment of zeros, refusals, or top-coding if relevant

### Case 2: only wage ranges or brackets are provided

If the delivered data retain only wage intervals or brackets:

- convert each closed bracket to its midpoint
- code the highest open-ended bracket at its lower bound
- keep the result numeric
- document that the raw data do not retain exact reported wages

For a closed interval:

- lower bound = `a`
- upper bound = `b`
- code `wage_no_compen = (a + b) / 2`

Examples:

- `0-99` -> `49.5`
- `100-199` -> `149.5`
- `200-299` -> `249.5`

For an open-ended top bracket:

- `500+` -> `500`
- `1000 or more` -> `1000`

Do not invent an upper bound for the maximum category.

## Labels versus survey reference period

Do not change the standard GLD labels for `wage_no_compen`, `unitwage`, or related wage variables merely because the underlying survey asks about monthly, weekly, or other earnings periods. Keep the standard GLD variable labels unless the user explicitly decides otherwise.

Use `unitwage`, note blocks, and CSD language to explain the actual earnings reference period and unit used in the source survey.

### Case 3: both exact numeric wages and wage ranges are provided

If the delivered data retain both exact numeric wages and wage ranges, use the exact wages as the donor pool and impute point wages for bracket-only respondents.

Recommended workflow:

1. Keep exact numeric wages for respondents who report them.
2. Clean obvious invalid exact values conservatively, for example impossible codes or zeros that clearly mean nonresponse.
3. If appropriate, winsorize extreme exact wages to reduce the influence of outliers.
4. Recreate the questionnaire wage brackets from the exact wage distribution so exact reporters can be assigned to the same bracket structure as bracket-only respondents.
5. Build donor cells using the bracket and other relevant worker characteristics, typically combinations such as:
   - wage bracket
   - sex
   - urban/rural area
   - occupation
   - industry
6. Compute the mean exact wage within each donor cell.
7. Assign that donor-cell mean to respondents who only report a bracket.
8. Construct final `wage_no_compen` as:
   - exact wage for exact reporters
   - donor-cell mean for bracket-only reporters

This method is preferred to simple midpoint coding when both exact wages and brackets are available, because it uses observed wages from comparable workers rather than treating every respondent in the same bracket as identical.

If donor cells are too sparse:

- simplify the cell definition conservatively
- or fall back to midpoint coding if the donor-based method is not defensible
- document the choice clearly

## Recommended Stata pattern for exact plus bracket wages

Use this pattern only after the wage sign-off table clears the universe and imputation rule.

```stata
/* <_wage_no_compen_note>
	The questionnaire collects an exact wage amount and, when respondents cannot
	report an exact amount, a wage bracket. Exact reported wages are used
	directly. Bracket-only respondents are imputed from mean exact wages among
	comparable workers in approved donor cells.
</_wage_no_compen_note> */

*<_wage_no_compen_>
gen double wage_no_compen = .

gen double wage_exact = raw_exact_wage
replace wage_exact = . if wage_exact == 0
replace wage_exact = . if inlist(wage_exact, .a, .b)

* Optional only if approved: winsorize exact wages before donor means.
winsor2 wage_exact, suffix(_w) cuts(1 99)

gen wage_bracket = raw_wage_bracket

preserve
keep if wage_eligible == 1 & !missing(wage_exact_w) & !missing(wage_bracket)
collapse (mean) wage_donor_mean = wage_exact_w [iw=weight], by(wage_bracket industrycat10 occup male urban)
tempfile wage_donors
save `wage_donors'
restore

merge m:1 wage_bracket industrycat10 occup male urban using `wage_donors', keep(master match) nogen

replace wage_no_compen = wage_exact if wage_eligible == 1 & exact_report_flag == 1 & !missing(wage_exact)
replace wage_no_compen = wage_donor_mean if wage_eligible == 1 & bracket_report_flag == 1 & missing(wage_no_compen) & !missing(wage_donor_mean)
replace wage_no_compen = . if wage_eligible != 1
label var wage_no_compen "Last wage payment primary job 7 day recall"
*</_wage_no_compen_>
```

Replace placeholders such as `raw_exact_wage`, `raw_wage_bracket`, `exact_report_flag`, `bracket_report_flag`, and `wage_eligible` with survey-specific variables after verifying the questionnaire.

Do not copy the donor cells mechanically. `industrycat10 occup male urban wage_bracket` is a common starting point, but the final cell structure must be approved and must have enough exact-wage donors.

## Business income and in-kind components

If the survey includes wage-adjacent income for non-wage workers, build a component table before coding:

| Component | Worker group | Raw variable | Currency | Raw scale | Frequency | Transformation | Include? | Reason |
|---|---|---|---|---|---|---|---|---|
| Cash wage | Employees |  |  |  |  |  | Yes / No |  |
| In-kind wage | Employees |  |  |  |  |  | Yes / No |  |
| Net business income | Employers / self-employed |  |  |  |  |  | Yes / No |  |
| Farm or own-account profit | Own-account / agricultural workers |  |  |  |  |  | Yes / No |  |

Use these rules:

- include net business income or adjacent self-employment income when it is observed and has a comparable frequency
- apply each component's approved monetary scale transformation before combining
- do not combine components that use different currencies or scales until they are converted to a common basis
- include in-kind earnings when the frequency matches the cash wage frequency, or when the questionnaire gives a defensible conversion
- exclude in-kind earnings when the frequency differs from cash and cannot be converted cleanly
- document any excluded adjacent income source in the wage note so future users know the source exists
- if employee wage and business income are both included, state clearly that `wage_no_compen` is closer to main-job labor income than employee wages only

## `unitwage` and `unitwage_2` rule

Code `unitwage` only for observations with a nonmissing `wage_no_compen`, unless the user explicitly wants a unit for missing wages as an auxiliary source variable. Code `unitwage_2` only for observations with a nonmissing `wage_no_compen_2`. If multiple included components have different frequencies, do not combine them until they are converted to one common unit. A common safe pattern is:

```stata
*<_unitwage_>
gen byte unitwage = .
replace unitwage = 5 if !missing(wage_no_compen)
label var unitwage "Last wages' time unit primary job 7 day recall"
label define lblunitwage 1 "Daily" 2 "Weekly" 3 "Every two weeks" 4 "Bimonthly" 5 "Monthly" 6 "Trimester" 7 "Biannual" 8 "Annually" 9 "Hourly" 10 "Other", replace
label values unitwage lblunitwage
*</_unitwage_>
```

Treat as suspicious if `unitwage` is nonmissing for many people with missing `wage_no_compen`.

Treat as suspicious if `unitwage_2` is nonmissing for many people with missing `wage_no_compen_2`, or if `wage_no_compen_2` is nonmissing when the respondent has no secondary job.

## Questionnaire vs raw-data fidelity check

Before coding `wage_no_compen`, compare the questionnaire wording to the delivered raw variable.

This matters because the questionnaire may ask first for an exact point value and only ask for an interval when the respondent cannot provide the exact amount, while the raw file may retain only the interval version.

When that happens:

- treat it as a source-data limitation
- do not assume the raw wage variable fully reflects the questionnaire flow
- document the mismatch explicitly in the do-file note

Typical pattern:

- questionnaire: exact amount first, interval as fallback
- raw file: interval only
- harmonization: derive `wage_no_compen` from intervals and state why

Also check monetary scale explicitly:

- questionnaire/codebook: amount in thousand local currency
- raw file: numeric values such as `1500`
- harmonization: multiply by `1000` if the target is local currency units, and state the transformation in the report and do-file note

## Comments and notes

If interval-to-point conversion or donor-based imputation is used, add a short GLD-style note near the variable explaining:

- what type of wage information the questionnaire collects
- what type of wage information the delivered raw data retain
- how cash and in-kind components were handled, if relevant
- currency and raw monetary scale
- all transformations applied, including multiplication, division, currency conversion, or netting
- whether exact wages are used directly
- whether brackets are converted to midpoints
- whether bracket-only respondents are imputed from comparable exact reporters
- how the top open-ended bracket is coded

Example pattern when only brackets are retained:

```stata
/* <_wage_no_compen_note>
	The questionnaire asks first for an exact wage amount and then for an
	interval if the respondent cannot report the exact value. The delivered
	raw variable retains only the interval version, so the harmonized wage
	must be derived from brackets rather than exact reported amounts. Closed
	intervals are converted to their midpoint, while the highest open-ended
	category is coded at its lower bound.
</_wage_no_compen_note> */
```

Example pattern when both exact wages and brackets are retained:

```stata
/* <_wage_no_compen_note>
	The questionnaire collects exact wages and, when respondents cannot report
	them, a wage bracket. Exact reported wages are used directly. For bracket-
	only respondents, the harmonized wage is imputed from the mean exact wage
	of comparable workers in the same wage bracket, sex, area, occupation, and
	industry group. The highest open-ended bracket is not given an artificial
	upper bound.
</_wage_no_compen_note> */
```

## Validation

- `wage_no_compen` should stay numeric
- exact reported wages should remain unchanged when they are used directly
- midpoint values should match the questionnaire brackets exactly
- donor-based imputations should be based on exact-wage donor cells, not on already-imputed midpoint values, unless no better method is possible
- top-coded brackets should use the lower end only unless the user explicitly chooses another method
- `wage_no_compen` should be missing outside the approved wage/income universe
- use `|`, not `&`, when blanking values outside either labor-status or employment-status universe; for example `replace wage_no_compen = . if lstatus != 1 | !inlist(empstat, approved_codes)`
- `unitwage` should normally be missing whenever `wage_no_compen` is missing
- any mismatch between questionnaire intent and raw delivered wage variable should be documented in the note

Before signing off on the wage coding, inspect the saved harmonized output:

- nonmissing `wage_no_compen` among employed
- nonmissing `wage_no_compen` by employment status
- nonmissing `wage_no_compen` outside the approved wage/income universe
- `unitwage` distribution
- count of nonmissing `unitwage` when `wage_no_compen` is missing
- top observed wage values
- whether the wage distribution looks like monetary amounts or response codes
- whether imputations are behaving as expected when both exact and bracket wages exist

Useful checks:

```stata
count if lstatus == 1
count if lstatus == 1 & empstat == 1
count if lstatus == 1 & empstat == 1 & !missing(wage_no_compen)
count if lstatus == 1 & empstat == 1 & missing(wage_no_compen)
tab empstat if lstatus == 1 & !missing(wage_no_compen), missing
count if !missing(unitwage) & missing(wage_no_compen)
tab unitwage if !missing(wage_no_compen), missing
summ wage_no_compen if lstatus == 1 & empstat == 1, detail
```

Treat the result as suspicious if `wage_no_compen` mostly takes tiny integer values such as `1`, `2`, `9`, or other values that look more like survey codes than earnings.

If the wage variable is suspicious:

- re-check the raw wage question and raw value distribution
- do not populate `unitwage` mechanically
- document the issue clearly
