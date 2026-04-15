# GLD Harmonization Workflow Method

## 1. Introduction

This document codifies the working method used to approach GLD harmonization before and during variable mapping. Its purpose is to help the team diagnose an incoming survey package, decide the right opening approach, and apply consistent guiding rules across variables.

This is not a full harmonization manual. It is an operating note for how to think through a new survey package the right way before coding deeply.

The method follows four principles:

1. Start with the evidence available in the source materials.
2. Use the questionnaire skip patterns as the main guide for labor concepts.
3. Reuse prior harmonization when justified, but document disagreements.
4. Keep the logic simple, disciplined, and well documented for supervisor review.

## 2. Non-Negotiable Implementation Rules

These rules apply to all do file preparation and must not be changed.

- Do not change the template.
- Only create within the HTML tags, not outside them.
- The only exceptions outside the HTML tags are loading the dataset and adding comments.
- Do not add unnecessary checks outside the HTML tags.
- In the end, the do file keeps the variables that are non-missing.
- Do not change that final behavior.

**Operational implication:** whenever a harmonizer proposes extra logic, the first question is whether it belongs inside the existing HTML-tag structure. If not, it should not be added unless it falls under dataset loading or comments.

## 3. Intake and Pre-Harmonization Routing

This section determines the opening approach before variable-level coding begins.

### 3.1 Entry Gate: Are the Materials Available?

Minimum materials include:

- raw data files
- questionnaire
- codebook or variable labels, if available
- clear survey identity, including country, year, and source
- prior-year harmonization, if available

#### Case A. Materials not available

**Action**

- Stop the workflow.
- Raise an alert on what is missing.
- Do not proceed with speculative mapping.

#### Case B. Materials available

**Action**

- Proceed to documentation and architecture review.

### 3.2 Documentation Strength: Labels and Questionnaire Alignment

#### Case A. Variables and categories have labels and align with the questionnaire

**Action**

- Use the labels as the first reading of the data.
- Proceed with normal review using the questionnaire as confirmation.

#### Case B. Variables and categories have labels but do not fully align with the questionnaire

**Action**

- Use the variable labels together with the questionnaire skip patterns.
- Do not assume the labels alone are sufficient.
- Record the discrepancy in the documentation.

#### Case C. Variables do not have labels

**Action**

- Treat the questionnaire as essential.
- Use the questionnaire to reconstruct variable meaning and skip logic.
- Document that the absence of labels increased interpretation risk.

### 3.3 Prior-Year Harmonization Review

Check whether a prior year harmonization exists and how close the current survey is to it.

#### Case A. Prior-year harmonization exists and is highly similar

Typical signals:

- similar variable names
- similar file formats
- similar questionnaire structure
- similar category definitions

**Action**

- Pattern the do file on the prior year.
- Update the year and raw data file names.
- Change variable names only where needed.
- Compare `describe`, variable definitions, labels, and summary values across the two survey years.

#### Case B. Prior-year harmonization exists but only partially matches

Typical warning signs:

- categorical values changed
- wage information changed from numeric to intervals, or vice versa
- file structure looks similar but variable definitions shifted

**Action**

- Use the prior year as a template, not as a blind copy.
- Compare variables, definitions, categories, and summary values carefully.
- Preserve the prior mapping structure when it is still the GLD standard.
- Make the necessary accommodations for changed categories or formats.

#### Case C. Prior-year harmonization exists but the current reviewer disagrees with some old mappings

**Action**

- Continue to use the existing prior-year mappings as they were done.
- Do not rewrite the historical harmonization in the new file.
- Document clearly why you disagree with some mappings.


#### Case D. No usable prior-year harmonization

**Action**

- Proceed as a fresh harmonization case.
- Use the questionnaire, labels, and raw data structure as the main guides.

### 3.4 Raw Data Architecture

Before coding, determine which of the following cases applies.

#### Case A. Standalone file

**Action**

- Treat the main person-level file as the base file for harmonization.
- Confirm that the core variables needed for labor and background characteristics are present there.

#### Case B. Merge case

**Action**

- Identify household, person, labor, wage, or other modules that must be merged.
- Determine the candidate merge keys early.
- Do not begin variable mapping before the merge structure is understood.

#### Case C. Selective-file case

**Action**

- Determine which file is the relevant person-level analytical file.
- Ignore auxiliary files unless later needed for a specific variable.

#### Case D. Append case

**Action**

- Determine the period structure, such as month, quarter, wave, or region.
- Append the files first before beginning harmonization.
- Document the period logic used.

### 3.5 Initial Entry into the Labor Module

The labor module is usually the first substantive module to inspect.

#### Case A. Minimum labor age is stated in the questionnaire

**Action**

- Use the questionnaire value directly.

#### Case B. Minimum labor age is not stated in the questionnaire

**Action**

- Inspect the data and summarize age among respondents asked labor questions.
- Infer the minimum age from the labor-question universe.

**Guiding rule:** minimum labor age is usually recoverable from either the questionnaire or the labor-question universe.

## 4. Variable Triage and Guiding Rules

This section is organized by variable group. Each variable is written as a set of cases followed by the required action and any documentation note.

### 4.1 Labor Force Status and Related Variables

The cases below are evidence-based. They were expanded after scanning the GLD `_A_GLD/Programs/*.do` harmonization files across the country folders available in the local GLD repository. Do not add a new case to this workflow unless it is supported by an actual do-file example, questionnaire evidence, or supervisor decision.

#### 4.1.1 Derived labor status variable in the raw data

#### Case A. A derived labor status variable exists in the dataset

**Action**

- Keep the variable in mind for orientation only.
- Do not use it as the mapping source.

#### Case B. No derived labor status variable exists

**Action**

- Proceed directly from questionnaire logic and skip patterns.

**Guiding rule:** raw derived status variables may be informative, but the final GLD logic should come from the questionnaire skip patterns and the GLD definition.

#### 4.1.2 Employed

#### Case A. Standard employed routing is clear from the questionnaire

**Action**

- Use the questionnaire skip pattern to identify who is treated as employed.
- Base the coding on the survey routing, not on any raw derived status variable.

**Observed GLD examples**

- Thailand LFS files code employment from current work, return-to-work, and receipt/payment indicators, for example `wk_7day`, `return`, and `receive`.
- Kenya 2022 KCHS constructs employment from wage work, self-employment, farm work, unpaid family work, apprenticeship, volunteering, and temporary absence screens.

#### Case B. Temporary absence is part of the employed routing

**Action**

- Use the survey's job-attachment screen before coding temporary absence as employment.
- Check whether the screen uses absence duration, expected return, pay during absence, or another attachment condition.
- Document the condition used.

**Observed GLD examples**

- Kenya 2022 KCHS treats absence under three months as job attachment and documents that salary during longer absence was not available in the raw data.
- Brazil PNAD notes that the temporary-absence question changed across years, affecting comparability of "had work" status.

#### Case C. People whose work is mainly or entirely for own consumption are treated separately

**Action**

- Check whether own-consumption work is routed as employment, excluded from employment, or only flagged for a separate subsistence/own-use distinction.
- Do not exclude own-consumption or subsistence workers unless the questionnaire logic or existing harmonization explicitly supports that treatment.
- If own-consumption work changes the implied ICLS treatment, flag the implied ICLS version and document the treatment.

**Observed GLD example**

- Kenya 2022 KCHS identifies subsistence farmers from `d10` and creates an ICLS-19-style alternative employment marker, but the current `lstatus` still follows the broader survey employment union.

#### Case D. Raw derived labor status is used directly after minimal recoding

**Action**

- Use this only when the do-file or source documentation supports the raw status as already aligned with GLD categories.
- Still check the underlying questionnaire when reviewing or extending the harmonization.

**Observed GLD examples**

- South Africa QLFS uses `Status` directly for `lstatus` and recodes raw value 4 to GLD non-labor-force status.
- Chile CASEN examples use the raw `activ` variable directly as `lstatus`.

**Guiding rule:** for employed, the questionnaire skip pattern is the starting point. The two recurring issues that must always be checked are own-consumption work and job attachment for temporary absence.

#### 4.1.3 Unemployed

The GLD standard follows the ILO definition: the person must be looking for work and available to work. The correct way to approach this is by case, using the questionnaire skip pattern as the primary source of truth.

#### Case A. Standard unemployment identification through questionnaire skip patterns

Typical pattern:

- the questionnaire asks whether the person looked for work
- the questionnaire asks whether the person is available to work
- the skip pattern clearly treats those who are both looking and available as unemployed

**Action**

- Use the questionnaire logic directly.
- Code unemployed for those who satisfy both conditions.

**Observed GLD examples**

- Thailand 1999 LFS-Q4 uses `lookwk == 1 & available == 1`.
- Thailand 1993 LFS-Q3 and related files first assign unemployment using `lookwk == 1` and related availability conditions, then overwrite some cases to non-labor-force status; the review note must trace the final replacement order rather than reading one line in isolation.

#### Case B. Job search is not asked directly but can be inferred from search-method questions

Typical pattern:

- the questionnaire lists job-search methods
- a "no methods used" option or equivalent confirms the respondent did not search

**Action**

- Build a search indicator from the method items only when the questionnaire and raw data make the method list exhaustive.
- Check consistency between the search-method items and the "no method" response when both are available.
- Document that unemployment uses a derived search indicator, not a direct search question.

**Observed GLD example**

- Kenya 2022 KCHS derives `seek_work` from `d15__1-d15__15` search methods and validates it against `d15__16`, the no-method option.

#### Case C. Future starters are explicitly identified

Typical pattern:

- the questionnaire captures people who are not currently looking because they already found a job that will start in the future
- the survey also captures whether these future starters are available to work

**Action**

- If future starters are available to work, count them as unemployed.
- Document clearly that the unemployment definition includes future starters based on the questionnaire structure.

**Observed GLD example**

- Kenya 2022 KCHS identifies future starters from `d17 == 11` and counts them as unemployed only when they are available within the two-week window derived from `d18`.

#### Case D. Availability is captured as time until the person can start work, not as a yes/no availability question

Typical pattern:

- the survey asks how soon the person could start if offered a job
- the do-file derives an availability window from ordered categories

**Action**

- Define the availability window explicitly.
- Use the GLD/ILO availability requirement only for categories that fall within the accepted window.
- Document the time-window decision.

**Observed GLD example**

- Kenya 2022 KCHS derives `avail_work_2w` from `d18` because the source asks how long until the person could start work.

#### Case E. Availability is not asked uniformly because of interaction with a "does not want to work" question

Typical pattern:

- some respondents who looked for work may not be asked availability because the questionnaire routes them through a question such as "does not want to work"
- this creates interaction between willingness and availability that may affect GLD unemployment coding

**Action**

- Trace the skip pattern carefully.
- Apply the GLD rule that unemployed must satisfy looking and available.
- Document in the supervisor note how the survey structure affects this determination.

#### Case F. Unemployment is coded from raw status flags rather than explicit looking and availability variables

Typical pattern:

- the do-file uses raw active/inactive/unemployed indicators
- the source variables appear to be derived survey status variables

**Action**

- Treat this as a derived-status case.
- Verify that the underlying raw status definition is documented before using the pattern for a new survey.
- If the search and availability inputs cannot be recovered, document that the unemployment concept follows the source status.

**Observed GLD examples**

- Colombia GEIH files use `oci`, `dsi`, and `ini` to set employed, unemployed, and non-labor-force status.
- Zimbabwe 2019 LFS uses nonmissing main-job information for employment and `js1` or `js2` for unemployment.

#### Case G. Questionnaire logic is incomplete, unusual, or not fully aligned with the ILO standard

Typical pattern:

- the skip pattern does not cleanly identify looking and availability
- the survey appears to use a non-standard logic for future starters or willingness to work
- the unemployment treatment implied by the questionnaire is unclear

**Action**

- Use the questionnaire as the north star.
- Reconstruct the intended routing as carefully as possible.
- Document the full reasoning in the questionnaire note for supervisor review.

**Guiding rule:** the north star is always the questionnaire skip pattern. Any interaction involving search methods, future starters, willingness to work, start-work timing, or partial availability logic must be documented for the supervisor.

#### 4.1.4 Not in the labor force

#### Case A. Person is above the minimum labor age and is neither employed nor unemployed

**Action**

- Code as not in the labor force.

#### Case B. Person is below the minimum labor age

**Action**

- Do not include in the labor-force-status construction.

#### Case C. Person is above the minimum labor age but labor-force status cannot be fully resolved because of missing routing information

**Action**

- Do not force a residual NILF coding until the employed and unemployed logic is settled.
- Review the skip pattern and missingness carefully.

**Guiding rule:** not in the labor force is residual only after employed and unemployed are defined correctly for everyone in scope.

#### 4.1.5 Underemployment

This applies only to the employed.

#### Case A. Survey captures both willingness to work extra hours and availability to work extra hours

**Action**

- Code underemployment for employed persons who satisfy both conditions.

**Observed GLD examples**

- Kenya 2022 KCHS codes underemployment from wanting additional hours and being available, using `d32` and `d33`.
- Zimbabwe 2019 LFS codes underemployment from `wt15 == 1 & wt16 == 1`.

#### Case B. Survey captures willingness to work extra hours but not availability to work extra hours

**Action**

- Code using willingness only.
- Document that the availability condition is not separately observed.

**Observed GLD examples**

- Thailand LFS files code underemployment from desire/additional-hours questions such as `more_wk`, `more_hr`, or `add_hwk`.
- Mexico ENOE examples code underemployment from `p8a == 1 | p8a == 3`.

#### Case C. Survey captures ability to start extra work or readiness for extra work instead of a simple availability item

**Action**

- Use the readiness/start-work item only if it clearly refers to extra work or more hours.
- Document the exact item used.

**Observed GLD example**

- South Africa QLFS includes `Q425STARTXWRK == 1` together with more-hours responses.

#### Case D. Survey does not have a usable extra-hours question

**Action**

- Leave the variable unconstructed.
- Document that the input needed for underemployment is not available.

**Observed GLD examples**

- Indonesia Sakernas examples keep `underemployment` as a labeled missing placeholder.
- Georgia 2017 LFS notes that the questionnaire includes willingness and availability questions, but the variables are not in the raw dataset.

#### 4.1.6 Potential labor force

This usually includes people who are not looking but available, or looking but not available.

#### Case A. Both components are directly observable

**Action**

- Construct potential labor force directly from the available responses.
- After unemployment has been coded from the intersection of looking and availability, code potential labor force among non-labor-force persons from the non-overlapping cases: looking but not available, or available but not looking.

**Observed GLD examples**

- Thailand LFS examples code potential labor force from the two crossed cases: not looking but available, and looking but not available.
- Georgia 2022 LFS documents the same seeking-by-availability matrix and codes `potential_lf` from `seeking` and `_v9`.
- Bosnia and Herzegovina LFS codes unemployment from `active == 1 & passive == 1`, then codes `potential_lf` among `lstatus == 3` from `active == 1 | passive == 1`.
- Somalia SIHBS codes unemployment from `active == 1 & passive == 1`, then codes `potential_lf` among `lstatus == 3` from `active == 1 | passive == 1`.

#### Case B. Potential labor force includes business-starting concepts

**Action**

- Include business-starting cases only when the questionnaire explicitly treats starting or trying to start a business as part of the potential-labor-force logic.
- Document whether the case is "trying to start a business but not available" or "available but not trying to start a business."

**Observed GLD example**

- South Africa QLFS includes people trying to start a business in the `potential_lf` note and code.

#### Case C. The source has an official or derived potential-labor-force variable

**Action**

- Use the source variable only after checking that it is aligned with GLD categories.
- Document that the source variable is being used directly.

**Observed GLD example**

- Brazil PNADC uses `VD4003` for `potential_lf` and recodes value 2 to 0.

#### Case D. Only one component is directly observable

**Action**

- Construct only if the missing side can be credibly inferred from the questionnaire routing.
- Otherwise leave the unresolved cases unclassified for this variable.

#### Case E. Potential labor force is identified through a status-code category

**Action**

- Use the status code only when the codebook or do-file comments identify it as potential labor force.
- Document the status-code category used.

**Observed GLD example**

- India PLFS maps `cws == 82` to `potential_lf`.

#### Case F. No usable potential-labor-force input is available

**Action**

- Leave `potential_lf` missing.
- Do not set all non-labor-force persons to potential labor force unless the existing harmonization explicitly does so and the reviewer documents why.

**Observed GLD examples**

- Morocco ENE keeps `potential_lf` missing after applying the age and `lstatus != 3` restrictions.
- Some Mexico ENOE harmonizations set `potential_lf = 1` for all `lstatus == 3`; treat this as an existing-file pattern that requires explicit review before reuse.

#### 4.1.7 `nlfreason`

This applies only to those not in the labor force.

#### Case A. The survey asks why the person is not available and the categories align with GLD reasons

**Action**

- Use the "why not available" question as the primary source.

**Observed GLD example**

- Thailand LFS files use variables such as `re_unavail` or `RE_UNAVAIL` as the source for `nlfreason`.

#### Case B. Some NILF persons are not covered by the "why not available" question but do answer why they are not looking

**Action**

- Start with the "why not available" source.
- Backfill the remaining NILF cases using the "why not looking" responses.

**Observed GLD examples**

- Kosovo LFS starts from `P77`, then backfills missing values from `P86`.
- Zimbabwe 2019 LFS maps from both `js13` and `js14`.

#### Case C. The survey has only a usable "why not looking" question

**Action**

- Use the "why not looking" source.
- Document that the preferred "why not available" source does not exist or is not usable.

**Observed GLD examples**

- South Africa QLFS uses `Q35YNOTWRK`.
- Mexico ENOE examples use `p2e`.

#### Case D. `nlfreason` is embedded in a labor-status or current-week-status code

**Action**

- Recode the status categories only when the status codes distinguish student, housekeeper, retired, disabled, and other reasons clearly enough.
- Keep the variable missing for employed and unemployed persons.

**Observed GLD example**

- India PLFS derives `nlfreason` from `cws`, mapping status-code groups into the GLD reason categories.

#### Case E. Retirement is age-conditioned

**Action**

- Use the survey category and age rule together when the source category mixes retirement with another reason.
- Document the age threshold.

**Observed GLD example**

- Thailand LFS maps `reunwk == 4` to retired only for age 60 or older and to other for younger respondents.

#### Case F. NILF persons remain uncovered after using both sources

**Action**

- Leave the residual cases missing.
- Document who is uncovered and why.

**Observed GLD examples**

- Tunisia ENPE leaves `nlfreason` as a labeled missing placeholder.
- Colombia GEIH comments that a candidate variable asks reason for leaving the last job among inactive persons and therefore is not used.

**Guiding rule:** start with "why not available" because it usually aligns better with GLD categories, then fill the remaining NILF cases using "why not looking."

### 4.2 Job Characteristics and Classifications

#### 4.2.1 `ocusec`

This captures whether employment is in the public or private sector.

#### Case A. The survey has a clear public-private sector distinction

**Action**

- Map directly from the survey categories.

#### Case B. The survey uses a broader or ambiguous institutional category structure

**Action**

- Determine whether the categories can still be collapsed credibly into public and private.
- If yes, map and document the collapse.
- If no, leave unresolved cases missing.

#### 4.2.2 Industry

There are multiple industry outputs and each has a separate treatment.

##### `industry_orig`

#### Case A. Raw industry variable exists

**Action**

- Preserve the raw industry variable as closely as possible.
- Usually code this as string.

#### Case B. Raw industry information exists only through labels or descriptions

**Action**

- Reconstruct `industry_orig` from the most faithful available source.
- Document the source used.

##### `industrycat_isic`

#### Case A. The materials explicitly document the ISIC version and the raw codes already fit that version

**Action**

- Keep the codes in their normalized 4-digit form.
- Record the documented ISIC version.

#### Case B. The ISIC version is not documented but the raw codes are consistently 4 digits

**Action**

- Run the ISIC check against plausible versions.
- If all values match one version, keep it and document that the version was inferred from a full match.

#### Case C. The raw codes are consistently 3 digits

**Action**

- Add one zero at the back to create a 4-digit candidate.
- Run the ISIC check.
- Keep the version if the match is credible.

#### Case D. The raw codes are consistently 2 digits

**Action**

- Add two zeroes at the back to create a 4-digit candidate.
- Run the ISIC check.
- Keep the recoverable level if the match is credible.

#### Case E. The survey mixes 4-digit and 3-digit industry codes

**Action**

- Normalize the values observation by observation.
- Use labels or any explicit activity-description variable to help determine the correct normalization.
- If a 3-digit code needs a zero and placement is unclear, test whether adding the zero before or after gives the valid match.
- Use the option that gives the credible match.

#### Case F. Neither or both zero-placement options produce a clear result for the unresolved codes

**Action**

- Check the number of observations involved.
- If only one or very few observations are affected, leave them missing and document that they were treated as likely typing errors or unresolved outliers.
- If many observations are affected, escalate the classification issue.

#### Case G. The survey uses letters rather than digits

**Action**

- Keep the letter-based classification if it is the meaningful source format.
- Document that the survey uses letter-based industry coding and that this is acceptable in GLD.

#### Case H. Full 4-digit matching is not possible, but a clean 2-digit structure is recoverable

**Action**

- Create `isic_2d` by taking the first 2 digits and adding `00`.
- Use the 2-digit recoverable level where it gives a clean match.

#### Case I. A handful of outlier codes do not match while the rest do

**Action**

- Set the outliers to missing.
- Add a comment that they involve very few observations and are treated as likely typing issues.

##### `industrycat10`

#### Case A. A valid ISIC-based structure has been established

**Action**

- Map directly from the established ISIC 2-digit classification using the GLD mapping.

#### Case B. ISIC structure is not yet established

**Action**

- Do not create `industrycat10` yet.
- Resolve `industrycat_isic` first.

##### `industrycat4` and `industrycat3`

#### Case A. These variables already exist in the required GLD format

**Action**

- Do not touch them.
- Retain them as already formatted.

#### 4.2.3 Occupation

Occupation follows the same general logic as industry, with one additional restriction.

##### `occup`

#### Case A. Multiple occupation-code variables exist with different levels of detail

**Action**

- Prefer the 4-digit occupation code.
- Start the review from the most detailed credible variable.

#### Case B. The only useful information is effectively single-digit occupation

**Action**

- Do not code `occup` from that source.
- Document that the occupation detail is too coarse.

**Note to supervisor:** occupation detail is effectively one digit only, so `occup` is not coded from that source.

##### `occupcat_isco`

#### Case A. The materials document the ISCO version and the codes fit directly

**Action**

- Keep the normalized 4-digit occupation code and record the ISCO version.

#### Case B. The ISCO version is not documented but the 4-digit codes match one version cleanly

**Action**

- Use the matching version.
- Document that the version was inferred from the code match.

#### Case C. The raw occupation codes require the same kind of normalization as industry

**Action**

- Apply the same iterative normalization logic used for industry.
- Start from the 4-digit variable if available.
- If exact 4-digit mapping is not feasible, degrade only as needed.

#### Case D. A few occupation codes remain unmatched after normalization

**Action**

- Set the small number of outliers to missing.
- Document that they were treated as unresolved or likely input errors.

**Guiding rule:** occupation follows the same case logic as industry, but `occup` should not be coded when the only usable information is effectively one digit.

#### 4.2.4 `empstat`

#### Case A. Standard employee-status categories are available

**Action**

- Map paid employee, non-paid employee, employer, self-employed, and other/not classifiable from the source categories.
- Treat contributing family workers as unpaid workers.

**Observed GLD examples**

- Thailand LFS maps `STATUS` or `status` categories into paid employee, unpaid worker, employer, self-employed, and other.
- South Africa QLFS recodes `Q45WRK4WHOM`, with contributing family workers mapped to non-paid employee.
- India PLFS maps `cws` status codes, including codes 61, 62, and 21 as non-paid employee.

#### Case B. Employee-status classification requires multiple source variables

**Action**

- Build helper flags when one source item alone cannot separate employee, employer, self-employed, unpaid worker, and other.
- Document the decision tree clearly enough that a reviewer can trace each final GLD category.

**Observed GLD example**

- Mexico ENOE uses helper flags for paid employees, partners, and unpaid workers, then combines them with `p3h`, `p3d`, and related questions to classify `empstat`.

#### Case C. Source categories are broader than GLD categories or changed over time

**Action**

- Collapse only when the broader category maps credibly to a GLD class.
- Document comparability breaks or category changes across survey years.

**Observed GLD example**

- Brazil PNAD/PNADC notes comparability changes around public servants, military workers, domestic workers, formal/informal employees, and own-consumption/own-use production categories.

#### Case D. Employee-status categories are not yet fully reviewed

**Action**

- Leave the placeholder in place and complete the mapping later.

### 4.3 Duration, Firm Size, Earnings, and Hours

#### 4.3.1 `unempldur_l` and `unempldur_u`

#### Case A. Unemployment duration is provided as range values

**Action**

- Use the lower and upper bounds directly.

**Observed GLD examples**

- Thailand LFS maps `DR_UNEM` categories to lower bounds such as 0, 1, 3, 6, 9, and 11.9 months, and corresponding upper bounds such as 1, 2.9, 5.9, 8.9, and 11.9 months.
- South Africa QLFS maps `Q36TIMESEEK` to interval lower and upper bounds.
- Kosovo LFS maps `P80` categories to lower and upper duration brackets.

#### Case B. Unemployment duration is provided as exact values

**Action**

- Use the exact value for both lower and upper bounds.

**Observed GLD examples**

- Bosnia and Herzegovina LFS uses `trazenje` for both `unempldur_l` and `unempldur_u`.
- Brazil PNAD examples use the same observed month value for the upper bound when no separate range is available.

#### Case C. Unemployment duration is provided using month-year or date information

**Action**

- Determine the interview month and year.
- Calculate elapsed time in months.
- Use the derived duration as both lower and upper bounds unless the raw data imply a range.

#### Case D. Duration is reported in days or weeks and converted to months

**Action**

- Convert to months using a transparent rule.
- Document the conversion, including whether the code floors or ceilings the result.

**Observed GLD examples**

- Thailand LFS converts `dr_seek` from days to months, using `floor(dr_seek)/30` for the lower bound and `ceil(dr_seek)/30` for the upper bound.
- Colombia GEIH examples convert `p7250` using `int(p7250/4)`.

#### Case E. Only partial unemployment-duration categories are usable

**Action**

- Code only the observed lower or upper bracket that the raw category supports.
- Leave the unresolved side missing and document the limitation.

**Observed GLD example**

- Mexico ENOE examples use `p2b` to code limited duration buckets, including separate lower and upper bracket handling.

#### Case F. No usable unemployment-duration input is available

**Action**

- Leave both `unempldur_l` and `unempldur_u` missing.
- Do not fabricate a duration from unemployment status alone.

**Observed GLD examples**

- India PLFS keeps both unemployment-duration variables as labeled missing placeholders.
- Palestine LFS examples keep both duration variables missing.

#### 4.3.2 `firmsize_l` and `firmsize_u`

#### Case A. Firm size is provided in ranges

**Action**

- Use the lower and upper bounds directly.

#### Case B. Firm size is provided as an exact count

**Action**

- Use the exact value for both fields.

#### 4.3.3 Wage

Wage handling must always be triaged into cases.

#### Case A. Earnings information exists only for wage employees

**Action**

- Use the available wage-employee earnings variables.
- Check whether the survey also contains any usable business-income or profit information for employers or the self-employed.
- If not, document the limitation.

**Note to supervisor:** earnings information appears limited to wage employees.

#### Case B. Earnings information exists for both wage employees and the self-employed or employers

**Action**

- Capture both wage earnings and business-income-type earnings when available.
- Keep the two concepts distinct where needed and harmonize both into the GLD structure.

#### Case C. The time unit of wage is uniform across respondents

**Action**

- Record the time unit in `unitwage` directly.

#### Case D. The time unit of wage varies across respondents

**Action**

- Determine the time unit respondent by respondent.
- Populate `unitwage` accordingly.

#### Case E. The survey already provides a combined earnings variable that includes both cash and in-kind

**Action**

- Use the combined variable.

#### Case F. Cash and in-kind earnings are provided separately and should be combined

**Action**

- Combine them when conceptually appropriate.
- Make sure the time units are aligned before combining.

#### Case G. In-kind payment appears to be one-off while cash earnings are regular

**Action**

- Do not count the in-kind amount in the regular wage measure.
- Document that in-kind was excluded because it does not match the regular earnings concept.

#### Case H. In-kind payment is regular but reported in a different unit from cash earnings

**Action**

- Convert the in-kind amount to the same time unit as the cash wage.
- Then combine the two.

#### Case I. Wages are provided only in closed intervals or ranges

**Action**

- Use the midpoint for all closed ranges.
- For the top open-ended category, use the minimum value of that top range.

#### Case J. Some respondents report exact wages while others report wages in ranges

**Action**

- Keep the exact values as given.
- For respondents who only report a wage range, impute a point wage from observed exact wages reported by comparable workers.
- Recreate the survey wage brackets among exact-wage reporters, then compute weighted mean exact wages within donor cells such as wage bracket, industry, occupation, sex, and urban/rural area.
- Merge those donor-cell means back onto bracket-only respondents and use the donor-cell mean as `wage_no_compen`.
- Document the exact raw variables, bracket variable, donor-cell dimensions, and the share of non-missing wages that were imputed when available.

**Observed GLD examples**

- Georgia 2017 and 2018 LFS ask for an exact wage amount in `B17_2`, then ask for bracketed earnings in `B18` when respondents do not report the exact amount. Bracket-only respondents are assigned the weighted mean exact wage of workers in the same `B18` bracket, `industrycat10`, `occup`, `male`, and `urban` cell.
- Armenia 2018 LFS uses the same logic with exact wage `E14_1 + E14_2` and bracket variable `E15`; the do-file note reports that 20.71 percent of non-missing wage values were imputed with this method.

**Example from GEO 2018**

```stata
*<_wage_no_compen_>

/*<_wage_no_compen_note_>

Question B17 asks the specific amount of earnings whereas B18 asks the brackets of 
earnings in case that the respondents do not recall the exact amount. 

The idea here is classify those with codes into salary groups as per B18, then obtain the
average wage of them by (1) sex, (2) urb/rur area, (3) occupation, and (4) industry.

*<_wage_no_compen_note_>*/

     gen B17_2_help=B17_2
     replace B17_2_help=. if B17_2_help==0

     * First replace outliers by
     winsor2 B17_2_help, suffix(_w) cuts(1 99)

     * Create salary categories based on winsor values
     gen salary_cat=.
     replace salary_cat=1 if inrange(B17_2_help_w, 1, 100)
     replace salary_cat=2 if inrange(B17_2_help_w, 101, 200)
     replace salary_cat=3 if inrange(B17_2_help_w, 201, 400)
     replace salary_cat=4 if inrange(B17_2_help_w, 401, 600)
     replace salary_cat=5 if inrange(B17_2_help_w, 601, 800)
     replace salary_cat=6 if inrange(B17_2_help_w, 801, 1000)
     replace salary_cat=7 if inrange(B17_2_help_w, 1001, 1500)
     replace salary_cat=8 if inrange(B17_2_help_w, 1501, 2000)
     replace salary_cat=9 if inrange(B17_2_help_w, 2001, 99999999)

     preserve

     * Collapse exact wages into donor-cell means
     collapse (mean) B17_2_help_w [iw=weight], ///
          by(industrycat10 occup male urban salary_cat)

     rename B17_2_help_w wage_group_estimate
     rename salary_cat B18
     tempfile salary_helper
     save "`salary_helper'"

     restore
     merge m:1 industrycat10 occup male urban B18 ///
          using "`salary_helper'", keep(master matched) nogen

     gen wage_no_compen=.

     * Fill it first with values that are accurate
     replace wage_no_compen=B17_2 if B17_1==1 & B17_2!=0

     * Now add the categorised means
     replace wage_no_compen=wage_group_estimate ///
          if B17_1==77 & !missing(wage_group_estimate)

     replace wage_no_compen=. if lstatus!=1 & empstat!=1
     label var wage_no_compen "Last wage payment primary job 7 day recall"

*</_wage_no_compen_>
```

#### 4.3.4 `whours`

`whours` should capture actual hours worked in the past 7 days, not usual hours.

#### Case A. Both actual hours and usual hours are available

**Action**

- Use actual hours.

**Observed GLD examples**

- Thailand LFS uses actual main-job hours such as `MAIN_HR`, `hour_po`, or related hours variables.
- Brazil PNADC renames `V4039` to `whours` and restricts it to employed persons.

#### Case B. Only usual hours are available

**Action**

- Use usual hours.
- Add a comment in the do file.
- Record the substitution in the documentation.

**Note to supervisor:** actual hours are unavailable, so usual hours are used as a substitute.

#### Case C. Actual hours are available for some workers, but usual hours are used as a fallback when actual hours are missing or zero

**Action**

- Use actual hours first.
- Backfill from usual hours only where the do-file or questionnaire supports that substitution.
- Document that the variable is partly actual and partly usual hours.

**Observed GLD examples**

- Kosovo LFS uses `P47` for hours worked last week, then replaces missing or zero values with usual hours from `P46`.
- Mexico ENOE notes actual-hours and usual-hours variables and uses usual hours for selected cases where actual hours are not usable.

#### Case D. Hours are built by summing daily or component hours

**Action**

- Sum the relevant daily or component variables.
- Use the result only when the sum is positive and the person is employed.

**Observed GLD example**

- India PLFS constructs `whours` by summing seven daily actual-hours variables with `egen rowtotal`.

#### Case E. Hours are provided in ranges

**Action**

- Use the midpoint.

#### Case F. `whours` equals zero

**Action**

- Confirm whether zero reflects temporary absence from work in the past 7 days.
- Triangulate with the temporary-absence variable.
- Do not treat zero hours as valid actual hours without checking the absence logic.

**Observed GLD examples**

- Thailand and Indonesia LFS/Sakernas files commonly set zero reported hours to missing.

#### Case G. Zero hours appears to reflect unemployment, missingness, or unknown hours rather than temporary absence

**Action**

- Do not preserve the zero mechanically.
- Review the routing and the temporary-absence information first.

#### Case H. Implausibly high weekly hours are top-coded or treated as invalid

**Action**

- Apply the existing survey-specific cap only if it is already justified by the do-file or questionnaire review.
- Document the threshold.

**Observed GLD examples**

- Turkey HLFS sets `whours` to missing when `s56a_top > 84`.
- Egypt LFS sets `whours` to missing when `hrswk > 84`.

### 4.4 Education Variables

#### 4.4.1 `educat7`

`educat7` should be coded before `educat5` and `educat4`. The source used for `educat7` must be selected in the order below so that the cases remain mutually exclusive.

**Evidence basis**

- A full scan of the local GLD `_A_GLD/Programs/*.do` files found 1,927 eligible do-files.
- 1,852 files contained an `educat7` block and 75 did not.
- The observed `educat7` blocks grouped into six coding families: survey-producer derived categories, single ordered education variables, years-of-schooling thresholds with overrides, multi-question level/grade/completion routing, current-attendance plus completed-attainment routing, and missing/placeholder cases.

#### Case A. A survey-producer derived education category is available and documented

**Action**

- Use the derived source category only when the do-file comment, questionnaire, or metadata supports it as the survey's own education classification.
- Recode it to the GLD seven-level ladder.
- Document that the mapping relies on a survey-producer derived category rather than raw grade-by-grade responses.

**Observed GLD example**

- Brazil PNADC files use `VD3004`, with a note that it is a derived variable created by the survey producer. Values 1 through 5 map directly to `educat7` 1 through 5, while values 6 and 7 map to GLD tertiary (`educat7 == 7`).

#### Case B. A single ordered education-attainment variable is available

**Action**

- Use the ordered attainment variable directly.
- Recode simple categories or map detailed ranges/lists into the GLD seven-level ladder.
- Apply the education-module age restriction when used in the harmonization.
- Treat special categories such as unknown education, short courses, preschool, or non-comparable training as missing or as no education only when the do-file or questionnaire supports that treatment.

**Observed GLD examples**

- Armenia 2021 LFS generates `educat7 = B7`, then recodes `B7 == 6` to secondary complete, `B7 == 7` to post-secondary non-tertiary, and `B7 == 8/11` to tertiary.
- Tajikistan 2016 LFS generates `educat7 = q10` and recodes selected categories into GLD levels.
- Thailand LFS files generate `educat7` from variables such as `edcode_n`, `edcode`, or `RE_ED`; short courses and unknown education are left missing in the 2015 example.
- Colombia ENH maps the detailed `niveduc` ranges to GLD levels.
- Ethiopia 2021 LFS maps detailed `LF208` categories into all seven GLD levels, including category 6 for post-secondary non-tertiary.
- Sri Lanka 2013 LFS maps detailed `p10` categories into all seven GLD levels.

#### Case C. Years of schooling is the primary source, with education-level or qualification overrides

**Action**

- Use `educy` thresholds for primary incomplete, primary complete, secondary incomplete, secondary complete, and tertiary where the years scale is reliable.
- Use the raw level or qualification variable to separate categories that years alone cannot identify, especially post-secondary non-tertiary versus tertiary.
- Document any source categories that have no GLD equivalent.

**Observed GLD examples**

- Brazil PNAD files use `educy` thresholds and course/level variables such as `v0314` or `V603`; the notes state that GLD category 6 has no equivalent in those files.
- Namibia 2013 LFS uses `educy` thresholds, but uses `C03HighestGrade` to identify secondary complete and post-secondary non-tertiary cases before assigning remaining values above secondary to tertiary.

#### Case D. The source requires multiple education-route variables to identify level, grade, class, or completion

**Action**

- Combine the education-level variable with grade, class, completion, attendance, course, or certificate variables when no single attainment variable contains the full ladder.
- Use the completion detail to distinguish incomplete from complete primary or secondary when the level variable alone is too broad.
- Use the no-school or ever-attended flag only for the no-education category, not as a substitute for a full attainment ladder.
- Keep the coding rule line-by-line and document the questionnaire routing, because these cases are the easiest to misread.

**Observed GLD examples**

- Cameroon 2021 EESI uses `m15n` for education level and `m15c` for class or completion detail. For primary, `m15n == 1 & m15c < 15` is coded primary incomplete, while `m15n == 1 & m15c > 14 & m15c < 17` is coded primary complete; `m14 == 2` and `m15n == 0` are coded as no education.
- Cameroon 2005 EESI uses `m15` for level and `m17` to split primary incomplete from primary complete.
- Gambia 2018 LFS uses `ed4` for no education, `ed8_level` for the education level, and `ed8_grade` for grade within level; it separates primary incomplete, primary complete, secondary incomplete, secondary complete, post-secondary non-tertiary, and tertiary from those combined fields.
- Brazil 2005 PNAD uses multiple routed education variables (`V0602`, `V0603`, `V0604`, `V0605`, `V0606`, `V0607`, `V0608`, `V0609`, `V0610`, and `V0611`) to code each GLD education level, with notes about preschool, school, literacy classes, and adult literacy categories.

#### Case E. Current-attendance and completed-attainment variables are separate

**Action**

- Use the completed-attainment variable for respondents who are no longer attending or who report a completed level.
- Use the current-attendance level to identify incomplete levels for current students when the completed level alone would understate the current cycle.
- If the current level is lower than, or inconsistent with, the highest completed level, prioritize the highest completed level unless the questionnaire or do-file gives a different rule.
- If the current-attendance and completed-attainment variables are mutually exclusive, use the attendance-status variable to decide which source applies.
- Document inconsistencies and any fallback rule.

**Observed GLD examples**

- Albania LFS files classify respondents using both current education level (`q90`, `Q119`, or `Q124`, depending on year) and highest completed education (`q94`, `Q123`, or `Q128`). The notes say inconsistent cases are resolved by prioritizing the highest completed level.
- Bangladesh 2022 QLFS comments that `edu_03` describes the current level attended, `edu_04` describes the highest class or grade passed, and the two variables are mutually exclusive; `edu_02` distinguishes currently attending, attended in the past, and never attended.

#### Case F. No usable education-attainment source is available or the mapping has not been reviewed

**Action**

- Leave `educat7` missing only when no defensible ordered attainment, years, grade, or current/completed education source is available.
- Do not insert a permanent placeholder if any ordered attainment information exists.
- Add a supervisor note explaining which education source is missing, ambiguous, or not yet reviewed.

**Observed GLD examples**

- Several Zimbabwe LFS/QLFS files contain an empty `educat7` placeholder block.
- Placeholder or empty `educat7` blocks also appeared in the scan for selected Palestine, Tonga, Turkey, and South Africa files.

## 5. Documentation Protocol and Review Notes

Every important decision should be traceable to a source.

Preferred evidence sources include:

- questionnaire wording and skip patterns
- variable labels and category labels
- raw variable distributions and summary values
- prior-year harmonization structure
- classification-match tests for ISIC or ISCO

Documentation should record:

- what source was used
- what rule was applied
- what uncertainty remains
- whether supervisor review is needed

### 5.1 Required Documentation When Reusing Prior Year

If prior-year harmonization is reused:

- compare the old and new variables using `describe` and summary checks
- state where the current year follows the prior-year mapping
- state where the current year differs in variable definition, coding, or format
- if you disagree with the older mapping, still continue to use it for continuity and document the disagreement separately

### 5.2 Standard "Note to Supervisor" Triggers

A supervisor note should be added when any of the following occur:

- materials are incomplete
- labels are missing and the questionnaire must carry the interpretation
- questionnaire and variable labels do not align
- prior-year mapping appears questionable
- own-consumption work suggests a different ICLS treatment
- job attachment appears inconsistent with ILO guidance
- potential labor force requires analyst-defined construction
- industry or occupation classification version is inferred rather than documented
- mixed exact and interval wages require later imputation code
- actual hours are unavailable and usual hours are substituted

## 6. Summary of the Working Method

The workflow should be followed in this order:

1. confirm that the materials are available
2. assess labels and questionnaire alignment
3. review prior-year harmonization and decide whether to clone, adapt, or start fresh
4. identify the raw data architecture
5. enter the labor module first and determine the minimum labor age
6. map labor-force-status variables using questionnaire skip patterns
7. move to classification, wage, hours, and other variables using case-based rules
8. document all non-standard decisions and all disagreements with prior mappings

The north star is simple: **start from the questionnaire logic, use prior harmonization carefully, and document every place where judgment was required.**
