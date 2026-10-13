---
name: gld-employment-blocks
description: Use when explaining, reviewing, or documenting how a GLD survey identifies employed and unemployed people from a labor questionnaire. Especially useful when the user asks for mutually exclusive employment building blocks, questionnaire skip-pattern logic, temporary absence treatment, unpaid family work, unemployment definitions, or differences between questionnaire logic and do-file lstatus coding.
---

<!-- REVIEW: this skill's DIRECTORY is named with hyphens (`gld-employment-blocks`) while related logic skills use underscores (`gld_labor_status`, `gld_migration`, etc.). Naming convention is inconsistent across the family. Not renamed per spec (directory naming is flagged, not changed). -->
# GLD Employment Blocks

## Bundled resources
- `references/sources.md` — GLD Manual Labor module link (authority for the employment/unemployment concepts below).

## Core Rule

Derive employment and unemployment definitions from the questionnaire flow first.
Do not start from a generic ILO definition or from a preconceived GLD template.
Do not start from a raw summary labor or activity-status variable, such as `CONDACT`, when the questionnaire-route variables are retained.

Treat the labor module as a decision tree:

1. Identify every route that sends a respondent into the employed/job module.
2. Make those routes mutually exclusive and ordered.
3. Identify the non-employed route into unemployment and non-LF questions.
4. Compare the questionnaire-derived logic with any retained summary labor variable and the do-file.
5. Explain any difference plainly.

A summary labor variable is a diagnostic or fallback variable, not the default construction. If it exists, compare it to the reconstructed employment plus unemployment buckets before making a final recommendation. Use it for final `lstatus` only if the comparison shows that the questionnaire route cannot be reconstructed from retained variables, or if documented edge cases cannot be handled without the official derived status.

## Required Inputs

Use whichever are available:

- labor questionnaire or form, especially the activity-status and occupation/job sheets
- data dictionary or variable labels/value labels
- harmonization do-file, especially `lstatus`, `potential_lf`, `nlfreason`, `unempldur_l`, and `unempldur_u`
- raw data, if available, including raw variable labels and value labels, to check whether the reconstructed blocks match any survey-derived labor-status or activity-status variable already present in the raw dataset

If both questionnaire and raw data exist, use both. The questionnaire gives the intended flow; the raw data tests whether the flow matches the retained variables.

## Workflow

### 1. Locate the Labor Screening Questions

Find questions covering:

- worked at least one hour in the reference period
- received or expected pay/profit, money, or in-kind compensation
- follow-up questions signifying economic activities not covered by the first general work, business, or one-hour question, especially if the questionnaire routing treats those responses as employed by sending respondents to industry, occupation, job-count, or other job-module questions
- temporary absence from a job or business
- absence reason
- pay or profit during absence
- expected return or absence duration
- unpaid family work
- market orientation of unpaid family/agricultural work, when asked
- desire to work
- availability
- job search or business-start attempt
- reason for not searching
- search method
- duration of search

Record question numbers and value meanings. Keep the raw wording short but concrete.

### 2. Define Employment Blocks From Skip Logic

Build mutually exclusive blocks in questionnaire order. A block is employed when the questionnaire routes the respondent to the job/occupation module or a job-count question.

Use this template:

| Block | Questionnaire logic | Interpretation |
|---|---|---|
| 1. Direct work for pay/profit | `Q1 == yes` and `Q2 == paid/profit` | Worked at least one hour and received or will receive pay/profit. |
| 2. Additional paid/profit activity | If not block 1, `Q3` in valid activity categories | Did an economic activity for pay/profit that the first general work question may not capture. |
| 3. Temporary absence: protected reason | If not above, absence question is yes and reason routes to job module | Had a job/business and was absent for a questionnaire-recognized employed reason. |
| 4. Temporary absence: still paid | If not above, absent and receiving pay/profit | Job attachment is retained through payment/profit during absence. |
| 5. Temporary absence: short return/duration | If not above, absent and return/duration is within the questionnaire's employed route | Job attachment is retained through expected return or short duration. |
| 6. Unpaid family market work | If not above, unpaid family work and market-oriented production | Helped in family economic activity producing mainly for sale. |

Adapt the block names and conditions to the survey. Do not invent a block if the questionnaire does not support it.

### 3. Check Temporary Absence Carefully

Do not assume every temporary absence is employed.

Job-attachment decision rule (this rule is fixed and does not change between surveys; only the questionnaire wording for duration varies). A temporarily absent person retains employment if either:

- they continued to receive pay or profit during the absence, or
- they have a job or business to return to and the absence is within the employed-duration threshold — commonly three months or less, or an assured short expected return.

Use the skip arrows to find which test applies:

- If an absence reason jumps directly to the job module, treat it as employed.
- If an absence reason goes to a pay/profit test, use that next test.
- If a no-pay absence goes to a return/duration question, apply the duration threshold above to the questionnaire's return/duration categories.
- If the route goes to desire/search/availability questions, do not code that route as employed unless the survey's derived status clearly does so.

Be conservative with duration brackets. Distinguish the common questionnaire wording (the bracket boundaries, which vary by survey) from the decision rule (the threshold, which does not). When a bracket straddles the threshold — for example brackets of "less than 2 months" and "2 to 4 months" against a three-month cutoff — count only brackets that fall entirely within the threshold as retaining employment; the straddling "2 to 4 months" bracket reaches beyond three months, so do not treat it as employed. State the threshold and the bracket decision explicitly.

### 4. Define unemployment among people not identified as employed

Start only after no employment block applies to the person.

Identify:

- desire or willingness to work, if asked
- availability timing, meaning the time span when the individual will be or has been available to work (for example, the past four weeks or the next two weeks)
- search during the stated reference period
- whether any raw variable explicitly identifies future starters, meaning people who did not search because they already found a job or arranged a business start for a future date
- active search method
- search duration

State the survey's unemployment route in questionnaire terms, for example:

```text
not employed
+ available last week
+ searched or tried to establish a business/farm in the last four weeks
+ routed to search method and search duration
```

If the survey includes future starters or people reopening a business, describe whether they are included by the questionnaire or by the derived status variable.

### 5. Compare With Summary Variables And The Do-File

Inspect whether the do-file:

- reconstructs `lstatus` from the questionnaire questions
- directly recodes a raw derived variable such as `CONDACT`
- applies corrections, such as moving invalid occupation cases from employed to non-LF
- applies `minlaborage`

If the raw data include a summary labor variable, reconstruct the questionnaire buckets first and compare them with that summary variable. The comparison should cover employed, unemployed, and residual/not-in-labor-force status, not only an employed yes/no flag:

```stata
gen any_emp_block = emp_direct_paid | emp_listed_paid | emp_abs_reason | emp_abs_paid | emp_abs_return | emp_fam_sale
gen any_unemp_block = !any_emp_block & AVAILABLE == 1 & (SEARCHED == 1 | FUTURE_STARTER == 1)
gen byte constructed_lstatus = .
replace constructed_lstatus = 1 if any_emp_block == 1
replace constructed_lstatus = 2 if any_emp_block == 0 & any_unemp_block == 1
replace constructed_lstatus = 3 if any_emp_block == 0 & any_unemp_block == 0 & LABOR_ELIGIBLE == 1
tab DERIVED_STATUS constructed_lstatus, missing
```

Then review the off-diagonal cells. For each mismatch group, tabulate the underlying raw screening, absence, search, availability, occupation, and job-module variables enough to tell whether the summary status is capturing a valid route, the reconstruction missed a route, or the summary status is inconsistent with retained questionnaire responses.

If the report recommends using a derived survey variable, say so directly and document why the reconstructed route is insufficient:

- missing questionnaire-route variables
- strict reconstructed count
- derived-status count
- full cross-tab between derived status and constructed status
- mismatch count, affected groups, and raw-response patterns behind off-diagonal cells
- edge cases that require the derived status
- any correction applied after using the derived status

### 6. Validate Against Raw Data When Possible

If Stata/raw data are available, create quick block flags and compare to the survey-derived status:

```stata
gen emp_direct_paid = Q501 == 1 & Q502 == 1
gen emp_listed_paid = inrange(Q503, 1, 9)
gen emp_abs_reason = Q504 == 1 & inlist(Q505, 1, 2, 3, 4)
gen emp_abs_paid = Q504 == 1 & !inlist(Q505, 1, 2, 3, 4) & Q506 == 1
gen emp_abs_return = Q504 == 1 & !inlist(Q505, 1, 2, 3, 4) & Q506 != 1 & inlist(Q507, 1, 2)
gen emp_fam_sale = Q508 == 1 & Q508A == 1
gen any_emp_block = emp_direct_paid | emp_listed_paid | emp_abs_reason | emp_abs_paid | emp_abs_return | emp_fam_sale

tab DERIVED_STATUS any_emp_block, missing
```

Adapt question names and categories to the actual survey.

For unemployment, compare a strict reconstructed rule to the derived status:

```stata
gen unemp_strict = DERIVED_STATUS != 1 & AVAILABLE == 1 & SEARCHED == 1
tab DERIVED_STATUS unemp_strict, missing
```

If the strict rule misses derived unemployed people, inspect the missed cases before deciding the do-file is wrong.

## Output Template

Use this structure when answering the user:

1. State which questionnaire/year you used.
2. Give a concise employment-block table with mutually exclusive blocks.
3. State how the do-file codes `lstatus`.
4. Explain the unemployment route in questionnaire terms.
5. State whether the do-file differs from a strict reconstruction and why.

Avoid dumping all question text. Include enough wording to understand each block.

## HND EPHPM Pattern

For Honduras EPHPM 2023, the questionnaire sends employed people to `CA519` through these blocks:

| Block | Questionnaire logic | Interpretation |
|---|---|---|
| 1. Direct work for pay/profit | `CA501 == 1` and `CA502 == 1` | Worked at least one hour last week and received or will receive pay/profit. |
| 2. Additional paid/profit activity | If not block 1, `CA503` in `1/9` | Did an economic activity for pay/profit that the first general work question may not capture. |
| 3. Temporary absence: protected reason | If not above, `CA504 == 1` and `CA505` in `1/4` | Absent because of vacation/holiday, employer training, maternity leave, illness, or accident. |
| 4. Temporary absence: still paid | If not above, `CA504 == 1`, not block 3, and `CA506 == 1` | Absent but still receiving pay/profit. |
| 5. Temporary absence: short expected duration | If not above, `CA504 == 1`, not paid, and `CA507` in `1/2` | Already returned/will return this week, or absence is three months or less. |
| 6. Unpaid family work for market production | If not above, `CA508 == 1` and `CA508A == 1` | Helped a family member in an economic activity/business/farm without pay, mainly producing for sale. |

For HND EPHPM, do not start the report from `CONDACT`. First reconstruct the six employment blocks above, reconstruct unemployment from the non-employed branch, build a constructed labor-status diagnostic, and cross-tab it with `CONDACT`.

If the report recommends using the survey-derived activity status, it must show why the reconstructed route is insufficient and state the exact final rule:

```stata
gen byte lstatus = CONDACT
replace lstatus = 3 if lstatus == 1 & OCUPAOP == 99 & O01_CODIGO == 999999
```

For 2021 and 2025, the occupation-code variable names differ. Check the actual do-file before quoting the correction.

The HND unemployment branch is among people not employed and is based mainly on desire/willingness, availability, search during the last four weeks, search method, and search duration. If the report recommends `CONDACT == 2`, it must first show the strict reconstructed unemployment rule, the cross-tab with `CONDACT`, and the off-diagonal groups that justify relying on the survey-derived status.
