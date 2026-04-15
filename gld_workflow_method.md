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

- Stop the workflow.
- Raise an alert on what is missing.
- Do not proceed with speculative mapping.

**Note to supervisor:** source package incomplete. Harmonization should not start until the missing materials are identified or requested.

#### Case B. Materials available

- Proceed to documentation and architecture review.

### 3.2 Documentation Strength: Labels and Questionnaire Alignment

#### Case A. Variables and categories have labels

- Use the labels as the first reading of the data.
- Check whether the questionnaire aligns with the variables and categories.
- If the questionnaire aligns, proceed normally.
- If the questionnaire does not fully align, use the variable labels together with questionnaire skip patterns and document the discrepancy.

#### Case B. Variables have no labels

- Treat the questionnaire as essential.
- Use the questionnaire to reconstruct variable meaning and skip logic.
- Document that the absence of labels increased interpretation risk.

**Guiding rule:** if labels are strong, they accelerate review. If labels are weak or missing, the questionnaire becomes the main source of truth.

### 3.3 Prior-Year Harmonization Review

Check whether a prior year harmonization exists and how close the current survey is to it.

#### Case A. Prior-year harmonization exists and is highly similar

Conditions may include:

- similar variable names
- similar file formats
- similar questionnaire structure
- similar category definitions

Recommended action:

- pattern the do file on the prior year
- update the year and raw data file names
- change variable names only where needed
- compare `describe`, variable definitions, labels, and summary values across the two survey years

#### Case B. Prior-year harmonization exists but only partially matches

Typical warning signs:

- categorical values changed
- wage information changed from numeric to intervals, or vice versa
- file structure looks similar but variable definitions shifted

Recommended action:

- use the prior year as a template, not as a blind copy
- compare variables, definitions, categories, and summary values carefully
- preserve the prior mapping structure when it is still the GLD standard
- make the necessary accommodations for changed categories or formats

#### Case C. Prior-year harmonization exists but the current mapping appears questionable

Recommended action:

- continue to use the existing prior-year mappings as they were done
- do not rewrite the historical harmonization in the new file
- document clearly why you disagree with some mappings

**Note to supervisor:** prior-year mapping may be contestable in some areas. Current year file follows GLD continuity, but the disagreement should be logged in the documentation.

#### Case D. No usable prior-year harmonization

- Proceed as a fresh harmonization case.
- Use the questionnaire, labels, and raw data structure as the main guides.

### 3.4 Raw Data Architecture

Before coding, determine which of the following cases applies:

- **Standalone file:** one main person-level file appears sufficient for most core variables.
- **Merge case:** key variables are split across household, person, labor, wage, or other modules and must be merged.
- **Selective-file case:** many files exist, but only one appears to contain the relevant person-level content for harmonization.
- **Append case:** files are repeated by month, quarter, wave, or region and must be appended before harmonization.

This determination should come from file names, variable names, labels, and the questionnaire.

### 3.5 Initial Entry into the Labor Module

The labor module is usually the first substantive module to inspect.

First, determine the minimum labor age:

- use the questionnaire if it states the minimum age directly
- if not, inspect the data and summarize age among respondents asked labor questions
- infer the minimum age from the lowest age observed in the labor universe

**Guiding rule:** minimum labor age is usually recoverable from either the questionnaire or the labor-question universe.

## 4. Variable Triage and Guiding Rules

This section is organized into mutually exclusive variable groups so the review is structured and complete.

### 4.1 Labor Force Status and Related Variables

#### 4.1.1 Derived labor status variables in the raw data

- Check whether the dataset already contains a derived labor status variable.
- Keep it in mind for orientation.
- Do **not** use it as the mapping source.

**Guiding rule:** raw derived status variables may be informative, but the final GLD logic should come from the questionnaire skip patterns and the GLD definition.

#### 4.1.2 Employed

Review the questionnaire skip patterns to understand how the survey defines employed persons.

Two major complexities must be checked:

1. **Own-consumption work**
   - If people whose work is mainly or entirely for own consumption are skipped out of the remaining labor questions after answering yes, this suggests an ICLS 19 treatment.
   - Flag the implied ICLS version and record it in the documentation.

2. **Job attachment for temporary absence**
   - Inspect how the questionnaire treats people temporarily absent from work in the past 7 days.
   - Determine whether job attachment is defined consistently with ILO guidance.
   - Recent ILO guidance considers some temporarily absent workers employed if they remain attached to the job under specific conditions, but many surveys deviate.

**Note to supervisor:** job attachment treatment should be reviewed whenever the skip pattern suggests a non-standard rule.

#### 4.1.3 Unemployed

The GLD standard follows the ILO definition:

- looking for work
- available to work

Main checks:

1. identify the questionnaire skip pattern for looking and availability
2. determine whether future starters are captured
3. if future starters are available to work, count them as unemployed
4. review whether the survey interacts availability with a "does not want to work" question

**Guiding rule:** the north star is the questionnaire skip pattern. Any non-standard logic should be documented for supervisor review.

#### 4.1.4 Not in the labor force

This includes individuals:

- above the minimum labor age
- not employed
- not unemployed

This category is residual after employed and unemployed are defined correctly.

#### 4.1.5 Underemployment

This applies only to the employed.

Standard logic:

- willing to work extra hours
- available to work extra hours

If the survey asks only willingness and not availability for extra hours:

- still code the variable
- document that the availability condition is not separately observed

#### 4.1.6 Potential labor force

This usually includes:

- not looking for work but available
- looking for work but not available

The questionnaire skip patterns do not always define this directly. In practice, the harmonizer may need to construct it from the available responses.

**Note to supervisor:** potential labor force often requires an analyst-defined construction rather than a direct questionnaire-defined category.

#### 4.1.7 `nlfreason`

This applies only to those not in the labor force.

Preferred approach:

1. start from the question on why the person is **not available**
2. use it where categories align with GLD reasons such as homemaker or student
3. identify remaining not-in-labor-force individuals not covered by that question
4. fill those remaining cases using the question on why they are **not looking**

**Guiding rule:** use the "why not available" question as the primary source, then backfill from "why not looking" for uncovered NILF cases.

### 4.2 Job Characteristics and Classifications

#### 4.2.1 `ocusec`

This captures whether employment is in the public or private sector.

- categories are usually straightforward
- map directly where the survey provides a clear sector distinction

#### 4.2.2 Industry

There are multiple industry outputs and each has a separate treatment.

##### `industry_orig`

- preserve the raw industry variable as closely as possible
- usually code this as string

##### `industrycat_isic`

The goal is to determine the classification system and normalize the raw values.

Recommended steps:

1. check materials to see whether the ISIC version is documented
2. determine the format and digit length used in the raw data
3. identify whether observations mix 4-digit and 3-digit formats
4. if codes are consistently 3 digits, add one zero at the back to make 4 digits
5. if codes are consistently 2 digits, add two zeroes at the back
6. if there is a mixed 3-digit problem and placement is unclear, test whether a zero before or after gives the valid match
7. use labels or any explicit activity-description variable to help decide the correct normalization
8. if neither or both zero-placement options match, inspect the number of observations involved
9. if only one or very few observations are affected, leave them missing and document the reason
10. allow letters where the survey uses letters, since GLD can also use letter-based classifications

Once normalized:

- run the ISIC check
- if all values match at 4 digits for a specific version, keep them and comment accordingly
- if not, create an `isic_2d` version by taking the first 2 digits and adding `00`
- if this gives a clean two-digit classification match, use it as the recoverable level
- if only a handful of outlier cases fail to match, set them to missing and document that they likely reflect typing issues

**Note to supervisor:** if classification version is not documented in the materials, the version assignment is partly inferential and should be flagged.

##### `industrycat10`

- map directly from the established ISIC 2-digit classification
- use the GLD mapping once provided

##### `industrycat4` and `industrycat3`

- do not touch these
- retain them as already formatted

#### 4.2.3 Occupation

Occupation follows the same general logic as industry, but with one extra rule.

Main principles:

- prefer the 4-digit occupation code when multiple occupation-code variables exist
- normalize and validate against the appropriate ISCO version
- iterate downward in the same way as industry if exact 4-digit mapping is not feasible

Additional rule:

- do not code `occup` if the only useful information is effectively single digit and the remaining digits are zeroes or not informative

**Guiding rule:** use the most detailed credible occupation code first, then degrade only when the data do not support full detail.

#### 4.2.4 `empstat`

- include a placeholder for this mapping
- contributing family workers should be considered unpaid workers

### 4.3 Duration, Firm Size, Earnings, and Hours

#### 4.3.1 `unempldur_l` and `unempldur_u`

There are three main cases:

1. **Range values provided**
   - use the lower and upper bounds directly

2. **Exact values provided**
   - use the exact value for both lower and upper bounds

3. **Month-year or date-based information provided**
   - determine the interview month and year
   - calculate elapsed time in months
   - use the derived duration as both lower and upper bounds unless the raw data imply a range

#### 4.3.2 `firmsize_l` and `firmsize_u`

- if the raw data provide ranges, use the lower and upper bounds
- if the raw data provide exact values, use the exact value for both fields

#### 4.3.3 Wage

Wage handling must be triaged into cases.

##### Case 1. Coverage by worker type

Check whether earnings information exists for:

- wage employees only
- self-employed, employers, or own-business income as well

GLD needs both wage earnings and business-income-type earnings when available.

##### Case 2. Time unit

Determine the wage reference period.

- identify whether the unit is hourly, daily, weekly, monthly, annual, or another unit
- determine whether the time unit varies across respondents
- populate `unitwage` accordingly

##### Case 3. Cash and in-kind earnings

Possible situations:

- one combined earnings variable already exists
- cash and in-kind are separate and need combining

Rules:

- if a combined variable exists, use it
- if cash and in-kind are separate, combine them when conceptually appropriate
- if the time unit differs and in-kind appears to be a one-off payment, do not count it
- if in-kind payment is regular, convert it to the same time unit as the cash wage before combining

##### Case 4. Wages provided only in ranges

- use the midpoint for all closed ranges
- for the top open-ended category, use the minimum value of that top range

##### Case 5. Mixed exact and range responses

This is common in some European surveys.

- exact values remain as given
- range values should use the GLD imputation methodology in Stata
- insert a placeholder in the code and documentation for the imputation procedure

**Note to supervisor:** mixed exact and interval wage reporting requires the approved imputation routine and should be flagged until the method is inserted.

#### 4.3.4 `whours`

`whours` should capture **actual hours worked in the past 7 days**, not usual hours.

Rules:

1. if both actual and usual hours exist, use actual hours
2. if only usual hours are available, use usual hours and document the substitution in both the do file comments and the documentation
3. if hours are given in ranges, use the midpoint
4. if `whours` is zero, confirm whether this reflects temporary absence from work rather than unemployment or unknown hours
5. triangulate zero hours with the temporary-absence variable

### 4.4 Education Placeholder

#### 4.4.1 `educat7`

- include a placeholder only at this stage
- full mapping will be completed once the relevant education structure is reviewed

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
