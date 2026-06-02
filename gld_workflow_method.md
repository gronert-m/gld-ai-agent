# GLD Harmonization Operating Guide

## 1. What this guide does

This guide sets out a disciplined way to approach GLD harmonization. It does three things:

1. decides whether an incoming survey package is ready to be worked on
2. selects the right opening approach before deep coding begins
3. applies variable-specific rules in a consistent order

This is **not** a full harmonization manual. It is a working guide for how to think through a new survey package, how to choose the starting path, and how to handle the main GLD variables once work begins.

The method follows four principles:

1. start from the evidence available in the source materials
2. use questionnaire wording and skip patterns as the main guide for labor concepts
3. reuse prior harmonization when justified, but record disagreements
4. keep the logic simple, disciplined, and well documented

## 2. Non-negotiable implementation rules

These rules apply to all do-file preparation and must not be changed.

- Do not change the template.
- Only create within the HTML tags, not outside them.
- The only exceptions outside the HTML tags are loading the dataset and adding comments.
- Do not add unnecessary checks outside the HTML tags.
- In the end, the do file keeps the variables that are non-missing.
- Do not change that final behavior.

**Operating implication:** whenever a harmonizer proposes extra logic, the first question is whether it belongs inside the existing HTML-tag structure. If not, it should not be added unless it falls under dataset loading or comments.

## 3. Workflow at a glance

Follow the work in this order:

1. confirm that the survey package is workable
2. decide the opening approach
3. enter through the labor module
4. construct variables by module
5. document every non-standard decision, unresolved issue, and disagreement with prior mappings

## 4. Stage I. Decide the opening approach

### 4.1 Confirm that the minimum materials are available

The minimum materials are:

- raw data files
- questionnaire
- codebook or variable labels, if available
- clear survey identity, including country, year, and source
- prior-year harmonization, if available

#### Case 1. Minimum materials are missing

**Action**

- Stop the workflow.
- Raise an alert on what is missing.
- Do not proceed with speculative mapping.

#### Case 2. Minimum materials are available

**Action**

- Proceed to documentation review, prior-year review, and architecture review.

### 4.2 Assess documentation strength

This step determines how much weight can be placed on variable labels and how much must be reconstructed from the questionnaire.

#### Case 1. Variables and categories have labels and align with the questionnaire

**Action**

- Use the labels as the first reading of the data.
- Use the questionnaire as confirmation.

#### Case 2. Variables and categories have labels but do not fully align with the questionnaire

**Action**

- Use the variable labels together with the questionnaire skip patterns.
- Do not assume the labels alone are sufficient.
- Record the discrepancy in the documentation.

#### Case 3. Variables do not have labels

**Action**

- Treat the questionnaire as essential.
- Use the questionnaire to reconstruct variable meaning and skip logic.
- Record that the absence of labels increased interpretation risk.

### 4.3 Decide whether prior-year harmonization can be reused

This step determines whether the current case should be cloned, adapted, or treated as fresh work.

#### Case 1. No usable prior-year harmonization exists

**Action**

- Proceed as a fresh harmonization case.
- Use the questionnaire, labels, and raw data structure as the main guides.

#### Case 2. A prior-year harmonization exists and is highly similar

Typical signals include:

- similar variable names
- similar file formats
- similar questionnaire structure
- similar category definitions

**Action**

- Pattern the do file on the prior year.
- Update the year and raw data file names.
- Change variable names only where needed.
- Compare `describe`, variable definitions, labels, and summary values across the two survey years.

#### Case 3. A prior-year harmonization exists but only partially matches

Typical warning signs include:

- categorical values changed
- wage information changed from numeric to intervals, or vice versa
- file structure looks similar but variable definitions shifted

**Action**

- Use the prior year as a template, not as a blind copy.
- Compare variables, definitions, categories, and summary values carefully.
- Preserve the prior mapping structure when it is still the GLD standard.
- Make the necessary accommodations for changed categories or formats.

### 4.4 Rule when the current reviewer disagrees with prior mappings

This is not a separate entry-path case. It is a standing rule that applies whenever prior-year mappings are reused.

**Action**

- Continue to use the existing prior-year mappings as they were done.
- Do not rewrite the historical harmonization in the new file.
- Document clearly why you disagree with some mappings.

### 4.5 Identify the raw-data architecture

Before coding, determine which one of the following architectures applies.

#### Case 1. Standalone-file case

**Action**

- Treat the main person-level file as the base file for harmonization.
- Confirm that the core variables needed for labor and background characteristics are present there.

#### Case 2. Merge case

**Action**

- Identify household, person, labor, wage, or other modules that must be merged.
- Determine the candidate merge keys early.
- Do not begin variable mapping before the merge structure is understood.

#### Case 3. Selective-file case

**Action**

- Determine which file is the relevant person-level analytical file.
- Ignore auxiliary files unless later needed for a specific variable.

#### Case 4. Append case

**Action**

- Determine the period structure, such as month, quarter, wave, or region.
- Append the files first before beginning harmonization.
- Document the period logic used.

### 4.6 Enter through the labor module and determine the minimum labor age

The labor module is usually the first substantive module to inspect.

#### Case 1. Minimum labor age is stated in the questionnaire

**Action**

- Use the questionnaire value directly.

#### Case 2. Minimum labor age is not stated in the questionnaire

**Action**

- Inspect the data and summarize age among respondents asked labor questions.
- Infer the minimum age from the labor-question universe.

**Guiding rule:** minimum labor age is usually recoverable from either the questionnaire or the labor-question universe.

## 5. Stage II. Construct variables by module

### 5.1 Labor force status and related variables

The cases below are evidence-based. They were expanded after scanning the GLD `_A_GLD/Programs/*.do` harmonization files across the country folders available in the local GLD repository. Do not add a new case to this workflow unless it is supported by an actual do-file example, questionnaire evidence, or a supervisor decision.

#### 5.1.1 Derived labor-status variable in the raw data

This is an orientation step. It tells you whether the raw data already contain a survey-side labor-status variable.

#### Case 1. A derived labor-status variable exists in the dataset

**Action**

- Keep the variable in mind for orientation only.
- Do not use it as the mapping source unless a later variable-specific rule explicitly allows it.

#### Case 2. No derived labor-status variable exists

**Action**

- Proceed directly from questionnaire logic and skip patterns.

**Guiding rule:** raw derived status variables may be informative, but the final GLD logic should come from the questionnaire skip patterns and the GLD definition.

#### 5.1.2 Employed

Start by deciding the main source of the employed definition. Then check the two recurring complications: temporary absence and own-consumption work.

##### Step 1. Choose the source of the employed definition

###### Case 1. A raw derived labor-status variable can be used directly after minimal recoding

Use this route only when the do-file or source documentation supports the raw status as already aligned with GLD categories.

**Action**

- Use the raw status only when the source documentation or existing do-file supports that choice.
- Still check the underlying questionnaire when reviewing or extending the harmonization.

**Observed GLD examples**

- South Africa QLFS uses `Status` directly for `lstatus` and recodes raw value 4 to GLD non-labor-force status.
- Chile CASEN examples use the raw `activ` variable directly as `lstatus`.

###### Case 2. The employed definition must be reconstructed from the questionnaire

**Action**

- Use the questionnaire skip pattern to identify who is treated as employed.
- Base the coding on the survey routing, not on any raw derived status variable.

**Observed GLD examples**

- Thailand LFS files code employment from current work, return-to-work, and receipt/payment indicators, for example `wk_7day`, `return`, and `receive`.
- Kenya 2022 KCHS constructs employment from wage work, self-employment, farm work, unpaid family work, apprenticeship, volunteering, and temporary absence screens.

##### Step 2. Check whether temporary absence affects the employed definition

###### Case 1. Temporary absence is part of the employed routing

**Action**

- Use the survey's job-attachment screen before coding temporary absence as employment.
- Check whether the screen uses absence duration, expected return, pay during absence, or another attachment condition.
- Document the condition used.

**Observed GLD examples**

- Kenya 2022 KCHS treats absence under three months as job attachment and documents that salary during longer absence was not available in the raw data.
- Brazil PNAD notes that the temporary-absence question changed across years, affecting comparability of "had work" status.

###### Case 2. Temporary absence is not part of the employed routing

**Action**

- No temporary-absence adjustment is needed beyond the standard employed logic.

##### Step 3. Check whether own-consumption work changes the employed definition

###### Case 1. People whose work is mainly or entirely for own consumption are treated separately

**Action**

- Check whether own-consumption work is routed as employment, excluded from employment, or only flagged for a separate subsistence or own-use distinction.
- Do not exclude own-consumption or subsistence workers unless the questionnaire logic or existing harmonization explicitly supports that treatment.
- If own-consumption work changes the implied ICLS treatment, flag the implied ICLS version and document the treatment.

**Observed GLD example**

- Kenya 2022 KCHS identifies subsistence farmers from `d10` and creates an ICLS-19-style alternative employment marker, but the current `lstatus` still follows the broader survey employment union.

###### Case 2. Own-consumption work does not create a separate treatment

**Action**

- No separate own-consumption adjustment is needed.

**Guiding rule:** for employed, the questionnaire skip pattern is the starting point. The two recurring issues that must always be checked are own-consumption work and job attachment for temporary absence.

#### 5.1.3 Unemployed

The GLD standard follows the ILO definition: the person must be looking for work and available to work. The work should be organized in two stages:

1. choose the source of the unemployment definition
2. apply the relevant adjustments for future starters, availability timing, and willingness routing

##### Step 1. Choose the source of the unemployment definition

###### Case 1. Unemployment is coded from raw status flags rather than explicit looking and availability variables

This is a derived-status case.

**Action**

- Treat this as a derived-status route.
- Verify that the underlying raw status definition is documented before using the pattern for a new survey.
- If the search and availability inputs cannot be recovered, document that the unemployment concept follows the source status.

**Observed GLD examples**

- Colombia GEIH files use `oci`, `dsi`, and `ini` to set employed, unemployed, and non-labor-force status.
- Zimbabwe 2019 LFS uses nonmissing main-job information for employment and `js1` or `js2` for unemployment.

###### Case 2. The questionnaire asks job search and availability directly

This is the standard route.

**Action**

- Use the questionnaire logic directly.
- Code unemployed for those who satisfy both conditions.

**Observed GLD examples**

- Thailand 1999 LFS-Q4 uses `lookwk == 1 & available == 1`.
- Thailand 1993 LFS-Q3 and related files first assign unemployment using `lookwk == 1` and related availability conditions, then overwrite some cases to non-labor-force status. The review note must trace the final replacement order rather than reading one line in isolation.

###### Case 3. Job search is not asked directly but can be inferred from search-method questions

**Action**

- Build a search indicator from the method items only when the questionnaire and raw data make the method list exhaustive.
- Check consistency between the search-method items and the "no method" response when both are available.
- Document that unemployment uses a derived search indicator, not a direct search question.

**Observed GLD example**

- Kenya 2022 KCHS derives `seek_work` from `d15__1-d15__15` search methods and validates it against `d15__16`, the no-method option.

###### Case 4. Questionnaire logic is incomplete, unusual, or not fully aligned with the ILO standard

**Action**

- Use the questionnaire as the north star.
- Reconstruct the intended routing as carefully as possible.
- Document the full reasoning in the questionnaire note for review.

##### Step 2. Apply the relevant adjustments

These adjustments do not replace the main route. They refine it when the questionnaire structure requires it.

###### Adjustment A. Future starters are explicitly identified

Typical pattern:

- the questionnaire captures people who are not currently looking because they already found a job that will start in the future
- the survey also captures whether these future starters are available to work

**Action**

- If future starters are available to work, count them as unemployed.
- Document clearly that the unemployment definition includes future starters based on the questionnaire structure.

**Observed GLD example**

- Kenya 2022 KCHS identifies future starters from `d17 == 11` and counts them as unemployed only when they are available within the two-week window derived from `d18`.

###### Adjustment B. Availability is captured as time until the person can start work, not as a yes or no availability question

Typical pattern:

- the survey asks how soon the person could start if offered a job
- the do-file derives an availability window from ordered categories

**Action**

- Define the availability window explicitly.
- Use the GLD or ILO availability requirement only for categories that fall within the accepted window.
- Document the time-window decision.

**Observed GLD example**

- Kenya 2022 KCHS derives `avail_work_2w` from `d18` because the source asks how long until the person could start work.

###### Adjustment C. Availability is not asked uniformly because of interaction with a "does not want to work" question

Typical pattern:

- some respondents who looked for work may not be asked availability because the questionnaire routes them through a question such as "does not want to work"
- this creates interaction between willingness and availability that may affect GLD unemployment coding

**Action**

- Trace the skip pattern carefully.
- Apply the GLD rule that unemployed must satisfy looking and available.
- Document how the survey structure affects this determination.

**Guiding rule:** the north star is always the questionnaire skip pattern. Any interaction involving search methods, future starters, willingness to work, start-work timing, or partial availability logic must be documented.

#### 5.1.4 Not in the labor force

This variable is residual, but only after employed and unemployed have been defined correctly.

#### Case 1. Person is below the minimum labor age

**Action**

- Do not include the person in the labor-force-status construction.

#### Case 2. Person is above the minimum labor age and is neither employed nor unemployed

**Action**

- Code as not in the labor force.

#### Case 3. Person is above the minimum labor age but labor-force status cannot be fully resolved because of missing routing information

**Action**

- Do not force a residual NILF coding until the employed and unemployed logic is settled.
- Review the skip pattern and missingness carefully.

**Guiding rule:** not in the labor force is residual only after employed and unemployed are defined correctly for everyone in scope.

#### 5.1.5 Underemployment

This applies only to the employed. Choose the route based on how the survey captures willingness and availability for extra work.

#### Case 1. The survey captures both willingness to work extra hours and availability to work extra hours

**Action**

- Code underemployment for employed persons who satisfy both conditions.

**Observed GLD examples**

- Kenya 2022 KCHS codes underemployment from wanting additional hours and being available, using `d32` and `d33`.
- Zimbabwe 2019 LFS codes underemployment from `wt15 == 1 & wt16 == 1`.

#### Case 2. The survey captures willingness to work extra hours but not availability to work extra hours

**Action**

- Code using willingness only.
- Document that the availability condition is not separately observed.

**Observed GLD examples**

- Thailand LFS files code underemployment from desire or additional-hours questions such as `more_wk`, `more_hr`, or `add_hwk`.
- Mexico ENOE examples code underemployment from `p8a == 1 | p8a == 3`.

#### Case 3. The survey captures ability to start extra work or readiness for extra work instead of a simple availability item

**Action**

- Use the readiness or start-work item only if it clearly refers to extra work or more hours.
- Document the exact item used.

**Observed GLD example**

- South Africa QLFS includes `Q425STARTXWRK == 1` together with more-hours responses.

#### Case 4. The survey does not have a usable extra-hours question

**Action**

- Leave the variable unconstructed.
- Document that the input needed for underemployment is not available.

**Observed GLD examples**

- Indonesia Sakernas examples keep `underemployment` as a labeled missing placeholder.
- Georgia 2017 LFS notes that the questionnaire includes willingness and availability questions, but the variables are not in the raw dataset.

#### 5.1.6 Potential labor force

This usually includes people who are not looking but available, or looking but not available. Choose the main route first, then apply the business-starting adjustment when relevant.

##### Step 1. Choose the main route

###### Case 1. The source has an official or derived potential-labor-force variable

**Action**

- Use the source variable only after checking that it is aligned with GLD categories.
- Document that the source variable is being used directly.

**Observed GLD example**

- Brazil PNADC uses `VD4003` for `potential_lf` and recodes value 2 to 0.

###### Case 2. Both looking and availability components are directly observable

**Action**

- Construct potential labor force directly from the available responses.
- After unemployment has been coded from the intersection of looking and availability, code potential labor force among non-labor-force persons from the non-overlapping cases: looking but not available, or available but not looking.

**Observed GLD examples**

- Thailand LFS examples code potential labor force from the two crossed cases: not looking but available, and looking but not available.
- Georgia 2022 LFS documents the same seeking-by-availability matrix and codes `potential_lf` from `seeking` and `_v9`.
- Bosnia and Herzegovina LFS codes unemployment from `active == 1 & passive == 1`, then codes `potential_lf` among `lstatus == 3` from `active == 1 | passive == 1`.
- Somalia SIHBS codes unemployment from `active == 1 & passive == 1`, then codes `potential_lf` among `lstatus == 3` from `active == 1 | passive == 1`.

###### Case 3. Potential labor force is identified through a status-code category

**Action**

- Use the status code only when the codebook or do-file comments identify it as potential labor force.
- Document the status-code category used.

**Observed GLD example**

- India PLFS maps `cws == 82` to `potential_lf`.

###### Case 4. Only one component is directly observable

**Action**

- Construct only if the missing side can be credibly inferred from the questionnaire routing.
- Otherwise leave the unresolved cases unclassified for this variable.

###### Case 5. No usable potential-labor-force input is available

**Action**

- Leave `potential_lf` missing.
- Do not set all non-labor-force persons to potential labor force unless the existing harmonization explicitly does so and the reviewer documents why.

**Observed GLD examples**

- Morocco ENE keeps `potential_lf` missing after applying the age and `lstatus != 3` restrictions.
- Some Mexico ENOE harmonizations set `potential_lf = 1` for all `lstatus == 3`; treat this as an existing-file pattern that requires explicit review before reuse.

##### Step 2. Apply the business-starting adjustment when relevant

###### Adjustment. Potential labor force includes business-starting concepts

**Action**

- Include business-starting cases only when the questionnaire explicitly treats starting or trying to start a business as part of the potential-labor-force logic.
- Document whether the case is "trying to start a business but not available" or "available but not trying to start a business."

**Observed GLD example**

- South Africa QLFS includes people trying to start a business in the `potential_lf` note and code.

#### 5.1.7 `nlfreason`

This applies only to those not in the labor force. Choose the main source first, then apply the retirement-age adjustment if needed, and then decide what to do with residual uncovered cases.

##### Step 1. Choose the main source

###### Case 1. The survey asks why the person is not available and the categories align with GLD reasons

**Action**

- Use the "why not available" question as the primary source.

**Observed GLD example**

- Thailand LFS files use variables such as `re_unavail` or `RE_UNAVAIL` as the source for `nlfreason`.

###### Case 2. Some NILF persons are not covered by the "why not available" question but do answer why they are not looking

**Action**

- Start with the "why not available" source.
- Backfill the remaining NILF cases using the "why not looking" responses.

**Observed GLD examples**

- Kosovo LFS starts from `P77`, then backfills missing values from `P86`.
- Zimbabwe 2019 LFS maps from both `js13` and `js14`.

###### Case 3. The survey has only a usable "why not looking" question

**Action**

- Use the "why not looking" source.
- Document that the preferred "why not available" source does not exist or is not usable.

**Observed GLD examples**

- South Africa QLFS uses `Q35YNOTWRK`.
- Mexico ENOE examples use `p2e`.

###### Case 4. `nlfreason` is embedded in a labor-status or current-week-status code

**Action**

- Recode the status categories only when the status codes distinguish student, housekeeper, retired, disabled, and other reasons clearly enough.
- Keep the variable missing for employed and unemployed persons.

**Observed GLD example**

- India PLFS derives `nlfreason` from `cws`, mapping status-code groups into the GLD reason categories.

##### Step 2. Apply the retirement-age adjustment when needed

###### Adjustment. Retirement is age-conditioned

**Action**

- Use the survey category and age rule together when the source category mixes retirement with another reason.
- Document the age threshold.

**Observed GLD example**

- Thailand LFS maps `reunwk == 4` to retired only for age 60 or older and to other for younger respondents.

##### Step 3. Handle residual uncovered cases

###### Case 1. NILF persons remain uncovered after using both sources

**Action**

- Leave the residual cases missing.
- Document who is uncovered and why.

**Observed GLD examples**

- Tunisia ENPE leaves `nlfreason` as a labeled missing placeholder.
- Colombia GEIH comments that a candidate variable asks reason for leaving the last job among inactive persons and therefore is not used.

**Guiding rule:** start with "why not available" because it usually aligns better with GLD categories, then fill the remaining NILF cases using "why not looking."

### 5.2 Job characteristics and classifications

#### 5.2.1 `ocusec`

This captures whether employment is in the public or private sector.

#### Case 1. The survey has a clear public-private distinction

**Action**

- Map directly from the survey categories.

#### Case 2. The survey uses a broader or ambiguous institutional-category structure

**Action**

- Determine whether the categories can still be collapsed credibly into public and private.
- If yes, map and document the collapse.
- If no, leave unresolved cases missing.

#### 5.2.2 Industry

Industry has several outputs. Handle them in the order below.

##### A. `industry_orig`

###### Case 1. A raw industry variable exists

**Action**

- Preserve the raw industry variable as closely as possible.
- Usually code this as string.

###### Case 2. Raw industry information exists only through labels or descriptions

**Action**

- Reconstruct `industry_orig` from the most faithful available source.
- Document the source used.

##### B. `industrycat_isic`

Work in two stages:

1. determine the raw code format and normalize it
2. resolve residual unmatched cases

###### Stage 1. Determine the raw code format and normalize it

**Case 1. The materials explicitly document the ISIC version and the raw codes already fit that version**

**Action**

- Keep the codes in their normalized 4-digit form.
- Record the documented ISIC version.

**Case 2. The ISIC version is not documented but the raw codes are consistently 4 digits**

**Action**

- Run the ISIC check against plausible versions.
- If all values match one version, keep it and document that the version was inferred from a full match.

**Case 3. The raw codes are consistently 3 digits**

**Action**

- Add one zero at the back to create a 4-digit candidate.
- Run the ISIC check.
- Keep the version if the match is credible.

**Case 4. The raw codes are consistently 2 digits**

**Action**

- Add two zeroes at the back to create a 4-digit candidate.
- Run the ISIC check.
- Keep the recoverable level if the match is credible.

**Case 5. The survey mixes 4-digit and 3-digit industry codes**

**Action**

- Normalize the values observation by observation.
- Use labels or any explicit activity-description variable to help determine the correct normalization.
- If a 3-digit code needs a zero and placement is unclear, test whether adding the zero before or after gives the valid match.
- Use the option that gives the credible match.

**Case 6. The survey uses letters rather than digits**

**Action**

- Keep the letter-based classification if it is the meaningful source format.
- Document that the survey uses letter-based industry coding and that this is acceptable in GLD.

###### Stage 2. Resolve residual unmatched cases

**Case 1. Full 4-digit matching is not possible, but a clean 2-digit structure is recoverable**

**Action**

- Create `isic_2d` by taking the first 2 digits and adding `00`.
- Use the 2-digit recoverable level where it gives a clean match.

**Case 2. A handful of outlier codes do not match while the rest do**

**Action**

- Set the outliers to missing.
- Add a comment that they involve very few observations and are treated as likely typing issues.

**Case 3. Neither or both zero-placement options produce a clear result for unresolved codes**

**Action**

- Check the number of observations involved.
- If only one or very few observations are affected, leave them missing and document that they were treated as likely typing errors or unresolved outliers.
- If many observations are affected, escalate the classification issue.

##### C. `industrycat10`

###### Case 1. A valid ISIC-based structure has been established

**Action**

- Map directly from the established ISIC 2-digit classification using the GLD mapping.

###### Case 2. ISIC structure is not yet established

**Action**

- Do not create `industrycat10` yet.
- Resolve `industrycat_isic` first.

##### D. `industrycat4` and `industrycat3`

###### Case 1. These variables already exist in the required GLD format

**Action**

- Do not touch them.
- Retain them as already formatted.

#### 5.2.3 Occupation

Occupation follows the same general logic as industry, with one additional restriction: do not code `occup` when the only usable information is effectively single-digit.

##### A. Choose the source variable for `occup`

###### Case 1. Multiple occupation-code variables exist with different levels of detail

**Action**

- Prefer the 4-digit occupation code.
- Start the review from the most detailed credible variable.

###### Case 2. The only useful information is effectively single-digit occupation

**Action**

- Do not code `occup` from that source.
- Document that the occupation detail is too coarse.

##### B. Build `occupcat_isco`

###### Case 1. The materials document the ISCO version and the codes fit directly

**Action**

- Keep the normalized 4-digit occupation code and record the ISCO version.

###### Case 2. The ISCO version is not documented but the 4-digit codes match one version cleanly

**Action**

- Use the matching version.
- Document that the version was inferred from the code match.

###### Case 3. The raw occupation codes require the same kind of normalization as industry

**Action**

- Apply the same iterative normalization logic used for industry.
- Start from the 4-digit variable if available.
- If exact 4-digit mapping is not feasible, degrade only as needed.

###### Case 4. A few occupation codes remain unmatched after normalization

**Action**

- Set the small number of outliers to missing.
- Document that they were treated as unresolved or likely input errors.

**Guiding rule:** occupation follows the same case logic as industry, but `occup` should not be coded when the only usable information is effectively one digit.

#### 5.2.4 `empstat`

Choose the route based on how much detail is available in the source categories.

#### Case 1. Standard employee-status categories are available

**Action**

- Map paid employee, non-paid employee, employer, self-employed, and other or not classifiable from the source categories.
- Treat contributing family workers as unpaid workers.

**Observed GLD examples**

- Thailand LFS maps `STATUS` or `status` categories into paid employee, unpaid worker, employer, self-employed, and other.
- South Africa QLFS recodes `Q45WRK4WHOM`, with contributing family workers mapped to non-paid employee.
- India PLFS maps `cws` status codes, including codes 61, 62, and 21 as non-paid employee.

#### Case 2. Employee-status classification requires multiple source variables

**Action**

- Build helper flags when one source item alone cannot separate employee, employer, self-employed, unpaid worker, and other.
- Document the decision tree clearly enough that a reviewer can trace each final GLD category.

**Observed GLD example**

- Mexico ENOE uses helper flags for paid employees, partners, and unpaid workers, then combines them with `p3h`, `p3d`, and related questions to classify `empstat`.

#### Case 3. Source categories are broader than GLD categories or changed over time

**Action**

- Collapse only when the broader category maps credibly to a GLD class.
- Document comparability breaks or category changes across survey years.

**Observed GLD example**

- Brazil PNAD or PNADC notes comparability changes around public servants, military workers, domestic workers, formal or informal employees, and own-consumption or own-use production categories.

#### Case 4. Employee-status categories are not yet fully reviewed

**Action**

- Leave the placeholder in place and complete the mapping later.

### 5.3 Duration, firm size, earnings, and hours

#### 5.3.1 `unempldur_l` and `unempldur_u`

Choose the route based on how unemployment duration is recorded.

#### Case 1. Unemployment duration is provided as range values

**Action**

- Use the lower and upper bounds directly.

**Observed GLD examples**

- Thailand LFS maps `DR_UNEM` categories to lower bounds such as 0, 1, 3, 6, 9, and 11.9 months, and corresponding upper bounds such as 1, 2.9, 5.9, 8.9, and 11.9 months.
- South Africa QLFS maps `Q36TIMESEEK` to interval lower and upper bounds.
- Kosovo LFS maps `P80` categories to lower and upper duration brackets.

#### Case 2. Unemployment duration is provided as exact values

**Action**

- Use the exact value for both lower and upper bounds.

**Observed GLD examples**

- Bosnia and Herzegovina LFS uses `trazenje` for both `unempldur_l` and `unempldur_u`.
- Brazil PNAD examples use the same observed month value for the upper bound when no separate range is available.

#### Case 3. Unemployment duration is provided using month-year or date information

**Action**

- Determine the interview month and year.
- Calculate elapsed time in months.
- Use the derived duration as both lower and upper bounds unless the raw data imply a range.

#### Case 4. Duration is reported in days or weeks and converted to months

**Action**

- Convert to months using a transparent rule.
- Document the conversion, including whether the code floors or ceilings the result.

**Observed GLD examples**

- Thailand LFS converts `dr_seek` from days to months, using `floor(dr_seek)/30` for the lower bound and `ceil(dr_seek)/30` for the upper bound.
- Colombia GEIH examples convert `p7250` using `int(p7250/4)`.

#### Case 5. Only partial unemployment-duration categories are usable

**Action**

- Code only the observed lower or upper bracket that the raw category supports.
- Leave the unresolved side missing and document the limitation.

**Observed GLD example**

- Mexico ENOE examples use `p2b` to code limited duration buckets, including separate lower and upper bracket handling.

#### Case 6. No usable unemployment-duration input is available

**Action**

- Leave both `unempldur_l` and `unempldur_u` missing.
- Do not fabricate a duration from unemployment status alone.

**Observed GLD examples**

- India PLFS keeps both unemployment-duration variables as labeled missing placeholders.
- Palestine LFS examples keep both duration variables missing.

#### 5.3.2 `firmsize_l` and `firmsize_u`

Choose the route based on how firm size is recorded.

#### Case 1. Firm size is provided in ranges

**Action**

- Use the lower and upper bounds directly.

#### Case 2. Firm size is provided as an exact count

**Action**

- Use the exact value for both fields.

#### 5.3.3 Wage

Wage handling is not a single decision. It requires four separate decisions:

1. whose earnings are covered
2. what the time unit is
3. how cash and in-kind earnings are treated
4. whether the value is exact, ranged, or mixed

##### A. Decide whose earnings are covered

###### Case 1. Earnings information exists only for wage employees

**Action**

- Use the available wage-employee earnings variables.
- Check whether the survey also contains any usable business-income or profit information for employers or the self-employed.
- If not, document the limitation.

###### Case 2. Earnings information exists for both wage employees and the self-employed or employers

**Action**

- Capture both wage earnings and business-income-type earnings when available.
- Keep the two concepts distinct where needed and harmonize both into the GLD structure.

##### B. Decide the time unit

###### Case 1. The time unit of wage is uniform across respondents

**Action**

- Record the time unit in `unitwage` directly.

###### Case 2. The time unit of wage varies across respondents

**Action**

- Determine the time unit respondent by respondent.
- Populate `unitwage` accordingly.

##### C. Decide how to treat cash and in-kind earnings

###### Case 1. The survey already provides a combined earnings variable that includes both cash and in-kind

**Action**

- Use the combined variable.

###### Case 2. Cash and in-kind earnings are provided separately and should be combined

**Action**

- Combine them when conceptually appropriate.
- Make sure the time units are aligned before combining.

###### Case 3. In-kind payment appears to be one-off while cash earnings are regular

**Action**

- Do not count the in-kind amount in the regular wage measure.
- Document that in-kind was excluded because it does not match the regular earnings concept.

###### Case 4. In-kind payment is regular but reported in a different unit from cash earnings

**Action**

- Convert the in-kind amount to the same time unit as the cash wage.
- Then combine the two.

##### D. Decide how to treat the reported value

###### Case 1. Wages are provided only as closed intervals or ranges

**Action**

- Use the midpoint for all closed ranges.
- For the top open-ended category, use the minimum value of that top range.

###### Case 2. Some respondents report exact wages while others report wages in ranges

**Action**

- Keep the exact values as given.
- For respondents who only report a wage range, impute a point wage from observed exact wages reported by comparable workers.
- Recreate the survey wage brackets among exact-wage reporters, then compute weighted mean exact wages within donor cells such as wage bracket, industry, occupation, sex, and urban or rural area.
- Merge those donor-cell means back onto bracket-only respondents and use the donor-cell mean as `wage_no_compen`.
- Document the exact raw variables, bracket variable, donor-cell dimensions, and the share of non-missing wages that were imputed when available.

**Observed GLD examples**

- Georgia 2017 and 2018 LFS ask for an exact wage amount in `B17_2`, then ask for bracketed earnings in `B18` when respondents do not report the exact amount. Bracket-only respondents are assigned the weighted mean exact wage of workers in the same `B18` bracket, `industrycat10`, `occup`, `male`, and `urban` cell.
- Armenia 2018 LFS uses the same logic with exact wage `E14_1 + E14_2` and bracket variable `E15`. The do-file note reports that 20.71 percent of non-missing wage values were imputed with this method.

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

#### 5.3.4 `whours`

`whours` should capture actual hours worked in the past 7 days, not usual hours. Work through the decision in three steps:

1. select the source
2. handle zero values
3. handle implausibly high values

##### Step 1. Select the source

###### Case 1. Both actual hours and usual hours are available

**Action**

- Use actual hours.

**Observed GLD examples**

- Thailand LFS uses actual main-job hours such as `MAIN_HR`, `hour_po`, or related hours variables.
- Brazil PNADC renames `V4039` to `whours` and restricts it to employed persons.

###### Case 2. Only usual hours are available

**Action**

- Use usual hours.
- Add a comment in the do file.
- Record the substitution in the documentation.

###### Case 3. Actual hours are available for some workers, but usual hours are used as a fallback when actual hours are missing or zero

**Action**

- Use actual hours first.
- Backfill from usual hours only where the do-file or questionnaire supports that substitution.
- Document that the variable is partly actual and partly usual hours.

**Observed GLD examples**

- Kosovo LFS uses `P47` for hours worked last week, then replaces missing or zero values with usual hours from `P46`.
- Mexico ENOE notes actual-hours and usual-hours variables and uses usual hours for selected cases where actual hours are not usable.

###### Case 4. Hours are built by summing daily or component hours

**Action**

- Sum the relevant daily or component variables.
- Use the result only when the sum is positive and the person is employed.

**Observed GLD example**

- India PLFS constructs `whours` by summing seven daily actual-hours variables with `egen rowtotal`.

###### Case 5. Hours are provided in ranges

**Action**

- Use the midpoint.

##### Step 2. Handle zero values

###### Case 1. `whours` equals zero and zero reflects temporary absence from work in the past 7 days

**Action**

- Confirm the absence logic using the temporary-absence variable before deciding how to treat zero hours.

###### Case 2. `whours` equals zero but zero appears to reflect unemployment, missingness, or unknown hours rather than temporary absence

**Action**

- Do not preserve the zero mechanically.
- Review the routing and the temporary-absence information first.

**Observed GLD examples**

- Thailand and Indonesia LFS or Sakernas files commonly set zero reported hours to missing.

##### Step 3. Handle implausibly high values

###### Case 1. Implausibly high weekly hours are top-coded or treated as invalid

**Action**

- Apply the existing survey-specific cap only if it is already justified by the do-file or questionnaire review.
- Document the threshold.

**Observed GLD examples**

- Turkey HLFS sets `whours` to missing when `s56a_top > 84`.
- Egypt LFS sets `whours` to missing when `hrswk > 84`.

### 5.4 Education variables

#### 5.4.1 `educat7`

`educat7` should be coded before `educat5` and `educat4`. Select the source in the order below so that the cases remain mutually exclusive.

**Evidence basis**

- A full scan of the local GLD `_A_GLD/Programs/*.do` files found 1,927 eligible do-files.
- 1,852 files contained an `educat7` block and 75 did not.
- The observed `educat7` blocks grouped into six coding families: survey-producer derived categories, single ordered education variables, years-of-schooling thresholds with overrides, multi-question level or grade or completion routing, current-attendance plus completed-attainment routing, and missing or placeholder cases.

#### Case 1. A survey-producer derived education category is available and documented

**Action**

- Use the derived source category only when the do-file comment, questionnaire, or metadata supports it as the survey's own education classification.
- Recode it to the GLD seven-level ladder.
- Document that the mapping relies on a survey-producer derived category rather than raw grade-by-grade responses.

**Observed GLD example**

- Brazil PNADC files use `VD3004`, with a note that it is a derived variable created by the survey producer. Values 1 through 5 map directly to `educat7` 1 through 5, while values 6 and 7 map to GLD tertiary (`educat7 == 7`).

#### Case 2. A single ordered education-attainment variable is available

**Action**

- Use the ordered attainment variable directly.
- Recode simple categories or map detailed ranges or lists into the GLD seven-level ladder.
- Apply the education-module age restriction when used in the harmonization.
- Treat special categories such as unknown education, short courses, preschool, or non-comparable training as missing or as no education only when the do-file or questionnaire supports that treatment.

**Observed GLD examples**

- Armenia 2021 LFS generates `educat7 = B7`, then recodes `B7 == 6` to secondary complete, `B7 == 7` to post-secondary non-tertiary, and `B7 == 8/11` to tertiary.
- Tajikistan 2016 LFS generates `educat7 = q10` and recodes selected categories into GLD levels.
- Thailand LFS files generate `educat7` from variables such as `edcode_n`, `edcode`, or `RE_ED`; short courses and unknown education are left missing in the 2015 example.
- Colombia ENH maps the detailed `niveduc` ranges to GLD levels.
- Ethiopia 2021 LFS maps detailed `LF208` categories into all seven GLD levels, including category 6 for post-secondary non-tertiary.
- Sri Lanka 2013 LFS maps detailed `p10` categories into all seven GLD levels.

#### Case 3. Years of schooling is the primary source, with education-level or qualification overrides

**Action**

- Use `educy` thresholds for primary incomplete, primary complete, secondary incomplete, secondary complete, and tertiary where the years scale is reliable.
- Use the raw level or qualification variable to separate categories that years alone cannot identify, especially post-secondary non-tertiary versus tertiary.
- Document any source categories that have no GLD equivalent.

**Observed GLD examples**

- Brazil PNAD files use `educy` thresholds and course or level variables such as `v0314` or `V603`; the notes state that GLD category 6 has no equivalent in those files.
- Namibia 2013 LFS uses `educy` thresholds, but uses `C03HighestGrade` to identify secondary complete and post-secondary non-tertiary cases before assigning remaining values above secondary to tertiary.

#### Case 4. The source requires multiple education-route variables to identify level, grade, class, or completion

**Action**

- Combine the education-level variable with grade, class, completion, attendance, course, or certificate variables when no single attainment variable contains the full ladder.
- Use the completion detail to distinguish incomplete from complete primary or secondary when the level variable alone is too broad.
- Use the no-school or ever-attended flag only for the no-education category, not as a substitute for a full attainment ladder.
- Keep the coding rule line by line and document the questionnaire routing, because these cases are the easiest to misread.

**Observed GLD examples**

- Cameroon 2021 EESI uses `m15n` for education level and `m15c` for class or completion detail. For primary, `m15n == 1 & m15c < 15` is coded primary incomplete, while `m15n == 1 & m15c > 14 & m15c < 17` is coded primary complete; `m14 == 2` and `m15n == 0` are coded as no education.
- Cameroon 2005 EESI uses `m15` for level and `m17` to split primary incomplete from primary complete.
- Gambia 2018 LFS uses `ed4` for no education, `ed8_level` for the education level, and `ed8_grade` for grade within level; it separates primary incomplete, primary complete, secondary incomplete, secondary complete, post-secondary non-tertiary, and tertiary from those combined fields.
- Brazil 2005 PNAD uses multiple routed education variables (`V0602`, `V0603`, `V0604`, `V0605`, `V0606`, `V0607`, `V0608`, `V0609`, `V0610`, and `V0611`) to code each GLD education level, with notes about preschool, school, literacy classes, and adult literacy categories.

#### Case 5. Current-attendance and completed-attainment variables are separate

**Action**

- Use the completed-attainment variable for respondents who are no longer attending or who report a completed level.
- Use the current-attendance level to identify incomplete levels for current students when the completed level alone would understate the current cycle.
- If the current level is lower than, or inconsistent with, the highest completed level, prioritize the highest completed level unless the questionnaire or do-file gives a different rule.
- If the current-attendance and completed-attainment variables are mutually exclusive, use the attendance-status variable to decide which source applies.
- Document inconsistencies and any fallback rule.

**Observed GLD examples**

- Albania LFS files classify respondents using both current education level (`q90`, `Q119`, or `Q124`, depending on year) and highest completed education (`q94`, `Q123`, or `Q128`). The notes say inconsistent cases are resolved by prioritizing the highest completed level.
- Bangladesh 2022 QLFS comments that `edu_03` describes the current level attended, `edu_04` describes the highest class or grade passed, and the two variables are mutually exclusive; `edu_02` distinguishes currently attending, attended in the past, and never attended.

#### Case 6. No usable education-attainment source is available or the mapping has not been reviewed

**Action**

- Leave `educat7` missing only when no defensible ordered attainment, years, grade, or current or completed education source is available.
- Do not insert a permanent placeholder if any ordered attainment information exists.
- Add a review note explaining which education source is missing, ambiguous, or not yet reviewed.

**Observed GLD examples**

- Several Zimbabwe LFS or QLFS files contain an empty `educat7` placeholder block.
- Placeholder or empty `educat7` blocks also appeared in the scan for selected Palestine, Tonga, Turkey, and South Africa files.

## 6. Documentation and review requirements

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
- whether review is needed

### 6.1 Required documentation when reusing prior year

If prior-year harmonization is reused:

- compare the old and new variables using `describe` and summary checks
- state where the current year follows the prior-year mapping
- state where the current year differs in variable definition, coding, or format
- if you disagree with the older mapping, still continue to use it for continuity and document the disagreement separately

### 6.2 Standard review triggers

A review note should be added when any of the following occur:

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

## 7. Core message

The method is simple:

1. start with the materials that are actually available
2. decide the opening approach before coding
3. enter through the labor module
4. use questionnaire logic as the main source for labor concepts
5. reuse prior harmonization carefully
6. document every place where judgment was required
