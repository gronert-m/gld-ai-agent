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

**Note to supervisor:** source package incomplete. Harmonization should not start until the missing materials are identified or requested.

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

**Note to supervisor:** variable labels and questionnaire logic do not fully align. Harmonization relies on skip-pattern interpretation.

#### Case C. Variables do not have labels

**Action**

- Treat the questionnaire as essential.
- Use the questionnaire to reconstruct variable meaning and skip logic.
- Document that the absence of labels increased interpretation risk.

**Note to supervisor:** labels are missing. Interpretation depends primarily on questionnaire reading.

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

**Note to supervisor:** prior-year mapping may be contestable in some areas. Current-year file follows GLD continuity, but the disagreement should be logged in the documentation.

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

#### Case B. People whose work is mainly or entirely for own consumption are skipped out of the remaining labor questions

**Action**

- Treat this as evidence that the questionnaire is using an ICLS 19-type treatment.
- Flag the implied ICLS version.
- Code according to the questionnaire logic and document the treatment.

**Note to supervisor:** own-consumption work appears to be treated in a way consistent with ICLS 19. This should be recorded in the ICLS note.

#### Case C. Temporarily absent workers are routed through a job-attachment screen

**Action**

- Inspect the skip pattern carefully to understand the implied job-attachment definition.
- Determine whether the questionnaire treatment is consistent with ILO guidance.
- Code according to the survey logic, but document the implied definition separately.

**Note to supervisor:** temporary-absence treatment may deviate from current ILO guidance on job attachment. Skip-pattern logic should be reviewed.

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

#### Case B. Future starters are explicitly identified

Typical pattern:

- the questionnaire captures people who are not currently looking because they already found a job that will start in the future
- the survey also captures whether these future starters are available to work

**Action**

- If future starters are available to work, count them as unemployed.
- Document clearly that the unemployment definition includes future starters based on the questionnaire structure.

#### Case C. Availability is not asked uniformly because of interaction with a "does not want to work" question

Typical pattern:

- some respondents who looked for work may not be asked availability because the questionnaire routes them through a question such as "does not want to work"
- this creates interaction between willingness and availability that may affect GLD unemployment coding

**Action**

- Trace the skip pattern carefully.
- Apply the GLD rule that unemployed must satisfy looking and available.
- Document in the supervisor note how the survey structure affects this determination.

#### Case D. Questionnaire logic is incomplete, unusual, or not fully aligned with the ILO standard

Typical pattern:

- the skip pattern does not cleanly identify looking and availability
- the survey appears to use a non-standard logic for future starters or willingness to work
- the unemployment treatment implied by the questionnaire is unclear

**Action**

- Use the questionnaire as the north star.
- Reconstruct the intended routing as carefully as possible.
- Document the full reasoning in the questionnaire note for supervisor review.

**Guiding rule:** the north star is always the questionnaire skip pattern. Any interaction involving future starters, willingness to work, or partial availability logic must be documented for the supervisor.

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

#### Case B. Survey captures willingness to work extra hours but not availability to work extra hours

**Action**

- Code using willingness only.
- Document that the availability condition is not separately observed.

**Note to supervisor:** underemployment is based on willingness only because extra-hours availability is not separately asked.

#### Case C. Survey does not have a usable extra-hours question

**Action**

- Leave the variable unconstructed.
- Document that the input needed for underemployment is not available.

#### 4.1.6 Potential labor force

This usually includes people who are not looking but available, or looking but not available.

#### Case A. Both components are directly observable

**Action**

- Construct potential labor force directly from the available responses.

#### Case B. Only one component is directly observable

**Action**

- Construct only if the missing side can be credibly inferred from the questionnaire routing.
- Otherwise leave the unresolved cases unclassified for this variable.

**Note to supervisor:** potential labor force is only partially observable and requires judgment.

#### Case C. Potential labor force is not directly defined and requires analyst construction

**Action**

- Build the variable from the best available combination of looking and availability responses.
- Record the construction logic clearly.

**Note to supervisor:** potential labor force is analyst-defined here rather than questionnaire-defined.

#### 4.1.7 `nlfreason`

This applies only to those not in the labor force.

#### Case A. The survey asks why the person is not available and the categories align with GLD reasons

**Action**

- Use the "why not available" question as the primary source.

#### Case B. Some NILF persons are not covered by the "why not available" question but do answer why they are not looking

**Action**

- Start with the "why not available" source.
- Backfill the remaining NILF cases using the "why not looking" responses.

#### Case C. The survey has only a usable "why not looking" question

**Action**

- Use the "why not looking" source.
- Document that the preferred "why not available" source does not exist or is not usable.

#### Case D. NILF persons remain uncovered after using both sources

**Action**

- Leave the residual cases missing.
- Document who is uncovered and why.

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

**Note to supervisor:** public-private sector mapping required category collapsing or left some categories unresolved.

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

**Note to supervisor:** ISIC version was inferred from successful code matching rather than from source documentation.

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

**Note to supervisor:** industry normalization could not be resolved mechanically for all cases.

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

- Insert a placeholder for the mapping.
- Treat contributing family workers as unpaid workers.

#### Case B. Employee-status categories are not yet fully reviewed

**Action**

- Leave the placeholder in place and complete the mapping later.

### 4.3 Duration, Firm Size, Earnings, and Hours

#### 4.3.1 `unempldur_l` and `unempldur_u`

#### Case A. Unemployment duration is provided as range values

**Action**

- Use the lower and upper bounds directly.

#### Case B. Unemployment duration is provided as exact values

**Action**

- Use the exact value for both lower and upper bounds.

#### Case C. Unemployment duration is provided using month-year or date information

**Action**

- Determine the interview month and year.
- Calculate elapsed time in months.
- Use the derived duration as both lower and upper bounds unless the raw data imply a range.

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
- Insert the GLD Stata imputation placeholder for those who report wages in ranges.
- Document that the approved imputation routine must be applied later.

**Note to supervisor:** mixed exact and interval wage reporting requires the approved imputation routine. Placeholder inserted pending the standard Stata method.

#### 4.3.4 `whours`

`whours` should capture actual hours worked in the past 7 days, not usual hours.

#### Case A. Both actual hours and usual hours are available

**Action**

- Use actual hours.

#### Case B. Only usual hours are available

**Action**

- Use usual hours.
- Add a comment in the do file.
- Record the substitution in the documentation.

**Note to supervisor:** actual hours are unavailable, so usual hours are used as a substitute.

#### Case C. Hours are provided in ranges

**Action**

- Use the midpoint.

#### Case D. `whours` equals zero

**Action**

- Confirm whether zero reflects temporary absence from work in the past 7 days.
- Triangulate with the temporary-absence variable.
- Do not treat zero hours as valid actual hours without checking the absence logic.

#### Case E. Zero hours appears to reflect unemployment, missingness, or unknown hours rather than temporary absence

**Action**

- Do not preserve the zero mechanically.
- Review the routing and the temporary-absence information first.

### 4.4 Education Placeholder

#### 4.4.1 `educat7`

#### Case A. Education mapping has not yet been fully reviewed

**Action**

- Insert a placeholder only.
- Complete the mapping once the education structure is reviewed.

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
