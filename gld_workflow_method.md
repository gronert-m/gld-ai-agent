# GLD Harmonization Workflow Method

## 1. What this document is for

This document is an operating guide for approaching a new GLD harmonization case. It is designed to help the harmonizer:

- determine whether the case is ready to begin
- choose the right opening approach
- apply the correct variable-construction logic by case
- document exceptions, continuity choices, and unresolved issues

This is not a full harmonization manual. It is a decision-and-execution guide for the first pass of harmonization.

---

## 2. Non-negotiable implementation rules

These rules apply to all do-file preparation and must not be changed.

- Do not change the template.
- Only create within the HTML tags, not outside them.
- The only exceptions outside the HTML tags are loading the dataset and adding comments.
- Do not add unnecessary checks outside the HTML tags.
- In the end, the do file keeps the variables that are non-missing.
- Do not change that final behavior.

**Implication:** if a proposed step does not fit inside the existing HTML-tag structure, it should not be added unless it is dataset loading or a comment.

---

## 3. Use this workflow in order

### Step 1. Confirm the case is workable

Check whether the following are available:

- raw data files
- questionnaire
- codebook or variable labels, if available
- clear survey identity: country, year, source
- prior-year harmonization, if available

**If materials are missing**
- stop the workflow
- record what is missing
- do not proceed with speculative mapping

**If materials are available**
- proceed to Step 2

### Step 2. Assess documentation strength

Check whether:

- variables have labels
- categories have labels
- labels align with the questionnaire

**If labels exist and align**
- use labels as a first read of the data
- use questionnaire as confirmation

**If labels exist but do not fully align**
- use questionnaire skip patterns as the main guide
- document the discrepancy

**If labels do not exist**
- treat the questionnaire as essential
- reconstruct variable meaning from questionnaire and routing
- document the higher interpretation risk

### Step 3. Decide whether to reuse prior-year harmonization

Check whether a prior-year harmonization exists and whether it is close enough to reuse.

**If prior year is highly similar**
- pattern the do file on the prior year
- update year and raw data file names
- adjust variable names only where needed
- compare `describe`, variable definitions, labels, and summary values

**If prior year is only partially similar**
- use it as a template, not a blind copy
- compare variables, categories, and summary values carefully
- preserve the prior structure where still appropriate
- accommodate changes such as interval wage data or category shifts

**If current reviewer disagrees with old mappings**
- continue to use the prior mapping for continuity
- document the disagreement clearly

**If no usable prior year exists**
- proceed as a fresh case

### Step 4. Identify the raw-data handling approach

Determine which case applies:

- standalone file
- merge case
- selective-file case
- append case

**Standalone file**
- use the main person-level file as the base
- confirm core labor and background variables are present

**Merge case**
- identify the files that must be merged
- determine candidate merge keys early
- do not begin variable mapping before the merge logic is understood

**Selective-file case**
- identify the relevant person-level analytical file
- ignore auxiliary files unless later required

**Append case**
- identify the period structure: month, quarter, wave, region
- append first, then harmonize
- document the period logic used

### Step 5. Enter through the labor module

The labor module is usually the first substantive module to inspect.

**If minimum labor age is stated in the questionnaire**
- use it directly

**If minimum labor age is not stated**
- inspect age among respondents asked labor questions
- infer the minimum age from the labor-question universe

---

## 4. Apply variable logic by module

Use the sections below in the order shown. This follows the practical sequence of harmonization, not just the variable list.

### Module A. Labor force status

Use questionnaire wording and skip patterns as the main source of truth.

#### A1. Derived labor status in raw data

| Case | Action | Documentation |
|---|---|---|
| Derived labor status exists | Keep it in mind for orientation only; do not use it as the mapping source | None unless it materially conflicts with questionnaire logic |
| No derived labor status exists | Proceed directly from questionnaire logic and skip patterns | None |

#### A2. Employed

| Case | Action | Documentation |
|---|---|---|
| Standard employed routing is clear | Use questionnaire skip pattern to identify employment | None |
| Temporary absence is part of routing | Check job attachment logic before coding as employed | Record the attachment condition used |
| Own-consumption work is treated separately | Check whether it is included, excluded, or separately flagged | Record implied ICLS treatment if relevant |
| Raw derived labor status is used directly in an existing harmonization | Use only when supported by do-file or source documentation; still review the questionnaire | Record that source status is being followed |

#### A3. Unemployed

| Case | Action | Documentation |
|---|---|---|
| Standard looking + available logic is clear | Code unemployed directly from questionnaire logic | None |
| Search is inferred from search-method questions | Build search indicator only if method list is exhaustive | Record that search is derived rather than direct |
| Future starters are identified | Count as unemployed if available to work | Record that future starters are included |
| Availability is time-to-start rather than yes/no | Define the accepted availability window explicitly | Record the time-window rule |
| Availability interacts with “does not want to work” routing | Trace skip pattern carefully and apply GLD rule | Record how willingness affected availability logic |
| Unemployment is driven by source status flags | Use only when raw status concept is documented | Record that source status is being followed |
| Questionnaire logic is incomplete or unusual | Reconstruct as carefully as possible from routing | Record full reasoning |

#### A4. Not in the labor force

| Case | Action | Documentation |
|---|---|---|
| Person is above minimum age and neither employed nor unemployed | Code as NILF | None |
| Person is below minimum labor age | Exclude from labor-force-status construction | None |
| Routing is unresolved because employed/unemployed logic is incomplete | Do not force residual NILF coding | Record that NILF is pending final labor-status logic |

---

### Module B. Labor force supplements

#### B1. Underemployment

| Case | Action | Documentation |
|---|---|---|
| Willingness and availability for extra hours both exist | Code underemployment from both conditions | None |
| Only willingness exists | Code using willingness only | Record that availability is not observed separately |
| Readiness/start-work item exists instead of simple availability | Use only if clearly refers to extra work or extra hours | Record exact item used |
| No usable input exists | Leave unconstructed | Record missing source input |

#### B2. Potential labor force

| Case | Action | Documentation |
|---|---|---|
| Both components are observable | Code among NILF as looking-not-available or available-not-looking | None |
| Business-starting concepts are part of source logic | Include only when questionnaire supports it | Record how business-starting cases were treated |
| Official or derived source variable exists | Use only after checking alignment with GLD categories | Record direct use of source variable |
| Only one component is observable | Construct only if the missing side can be credibly inferred | Record inference logic |
| Potential labor force is embedded in a status code | Use only when codebook or do-file clearly identifies it | Record source code used |
| No usable input exists | Leave missing | Record absence of defensible source |

#### B3. `nlfreason`

| Case | Action | Documentation |
|---|---|---|
| “Why not available” exists and aligns with GLD | Use as primary source | None |
| Some NILF persons are uncovered by “why not available” but answer “why not looking” | Backfill remaining NILF cases from “why not looking” | Record backfill rule |
| Only “why not looking” is usable | Use it and document limitation | Record that preferred source is unavailable |
| Reason is embedded in a status code | Recode only if categories are clearly distinguishable | Record status-code source |
| Retirement is age-conditioned | Use category and age rule together | Record age threshold |
| Residual NILF persons remain uncovered | Leave missing | Record who remains uncovered |

---

### Module C. Job characteristics

#### C1. `ocusec`

| Case | Action | Documentation |
|---|---|---|
| Clear public-private split exists | Map directly | None |
| Categories are broader or ambiguous | Collapse only if credible; otherwise leave unresolved cases missing | Record collapse rule or unresolved cases |

#### C2. `empstat`

| Case | Action | Documentation |
|---|---|---|
| Standard categories are available | Map directly; contributing family workers count as unpaid workers | None |
| Multiple variables are required to classify status | Build helper flags and a clear decision tree | Record classification logic |
| Categories are broader or change over time | Collapse only when defensible | Record comparability break or category change |
| Mapping is not yet reviewed | Leave placeholder and complete later | Record that mapping remains pending |

---

### Module D. Classifications

#### D1. Industry

Use the sequence below:

1. preserve `industry_orig`
2. determine whether a valid ISIC structure is recoverable
3. map `industrycat10` only after ISIC structure is established
4. do not touch `industrycat4` and `industrycat3`

| Case | Action | Documentation |
|---|---|---|
| Materials explicitly document ISIC version and codes fit | Keep normalized 4-digit codes and record version | Record version |
| Version is undocumented but codes match one version cleanly | Use inferred version | Record inference basis |
| Codes are consistently 3 digits | Add one zero at back and test | Record normalization rule |
| Codes are consistently 2 digits | Add two zeroes at back and test | Record normalization rule |
| Survey mixes 4-digit and 3-digit codes | Normalize observation by observation | Record mixed-format handling |
| Zero placement is unclear | Test before/after placement and use credible match | Record unresolved outliers or escalation |
| Letters are used instead of digits | Keep letter-based structure if meaningful | Record letter-based coding |
| Only clean 2-digit recovery is possible | Use first 2 digits + `00` | Record 2-digit recovery rule |
| A few outliers remain unmatched | Set to missing | Record likely typing errors or unresolved cases |

#### D2. Occupation

Occupation follows the same general logic as industry, with one extra rule: do not code `occup` if the only useful information is effectively one digit.

| Case | Action | Documentation |
|---|---|---|
| Multiple code variables exist | Start with the 4-digit source | Record source selected |
| Only useful information is effectively one digit | Do not code `occup` | Record insufficient detail |
| ISCO version is documented and codes fit | Keep normalized 4-digit codes and record version | Record version |
| ISCO version is not documented but codes match one version | Use inferred version | Record inference basis |
| Codes require normalization | Apply the same iterative logic as industry | Record normalization rule |
| A few outliers remain unmatched | Set to missing | Record unresolved outliers |

---

### Module E. Duration, firm size, earnings, and hours

#### E1. `unempldur_l` and `unempldur_u`

| Case | Action | Documentation |
|---|---|---|
| Range values are provided | Use lower and upper bounds directly | None |
| Exact values are provided | Use exact value for both lower and upper | None |
| Month-year or date information is provided | Derive elapsed duration in months | Record interview date logic |
| Days or weeks are provided | Convert transparently to months | Record conversion rule |
| Only partial brackets are usable | Code only supported side and leave other side missing | Record limitation |
| No usable input exists | Leave both missing | Record missing source input |

#### E2. `firmsize_l` and `firmsize_u`

| Case | Action | Documentation |
|---|---|---|
| Firm size is reported in ranges | Use lower and upper bounds directly | None |
| Firm size is reported exactly | Use exact value for both fields | None |

#### E3. Wage

| Case | Action | Documentation |
|---|---|---|
| Earnings exist only for wage employees | Use available wage-employee earnings and note any absence of business-income variables | Record limitation |
| Earnings exist for both wage workers and self-employed/employers | Capture both concepts where needed | Record source variables used |
| Time unit is uniform | Populate `unitwage` directly | None |
| Time unit varies | Determine unit respondent by respondent | Record unit logic if non-trivial |
| Combined cash-plus-in-kind earnings exists | Use combined variable | None |
| Cash and in-kind are separate but compatible | Align units and combine | Record conversion rule if applied |
| In-kind is one-off | Exclude from regular wage concept | Record exclusion |
| In-kind is regular but in a different unit | Convert and combine | Record conversion rule |
| Wages are reported only in ranges | Use midpoint, and use lower bound for top open-ended category | Record top-category rule |
| Some respondents give exact values and others ranges | Keep exact values; use approved imputation placeholder for range cases | Record imputation placeholder and donor logic |

#### E4. `whours`

| Case | Action | Documentation |
|---|---|---|
| Actual and usual hours both exist | Use actual hours | None |
| Only usual hours exist | Use usual hours | Record substitution |
| Actual hours exist but usual hours are used as fallback | Use actual first, backfill only when supported | Record hybrid rule |
| Hours must be built from components | Sum relevant daily or component variables | Record components used |
| Hours are reported in ranges | Use midpoint | Record midpoint rule if needed |
| `whours` equals zero | Check temporary absence before treating zero as valid | Record absence logic |
| Zero reflects unemployment, missingness, or unknown hours | Do not preserve mechanically | Record reason zero was rejected |
| Hours are top-coded or invalid above threshold | Apply threshold only if justified | Record threshold |

---

### Module F. Education

#### F1. `educat7`

Code `educat7` before `educat5` and `educat4`.

| Case | Action | Documentation |
|---|---|---|
| Survey-producer derived education category exists and is documented | Use and recode to GLD ladder | Record use of derived source |
| Single ordered attainment variable exists | Map directly to GLD ladder | Record special-category treatment if needed |
| Years of schooling is primary source with overrides | Use `educy` thresholds and level/qualification overrides | Record source categories with no GLD equivalent |
| Multiple education-route variables are needed | Combine level, grade, completion, attendance, or certificate variables | Record decision logic clearly |
| Current-attendance and completed-attainment variables are separate | Use completed attainment where appropriate and attendance where it refines incomplete status | Record conflict-resolution rule |
| No defensible source exists | Leave missing | Record missing or ambiguous source |

---

## 5. Document only what matters for continuity and review

Documentation should answer four questions:

1. what source was used
2. what rule was applied
3. what uncertainty remains
4. what a later reviewer would need to know

### Required documentation when reusing prior year

- compare old and new variables using `describe` and summary checks
- state where the current year follows the prior mapping
- state where the current year differs in variable definition, coding, or format
- if you disagree with the older mapping, continue to use it for continuity and record the disagreement separately

### Standard escalation triggers

Escalate or flag for review when:

- materials are incomplete
- labels are missing and the questionnaire must carry interpretation
- questionnaire and variable labels do not align
- prior-year mapping appears questionable
- own-consumption work suggests a different ICLS treatment
- job attachment appears inconsistent with ILO guidance
- potential labor force requires analyst-defined construction
- industry or occupation version is inferred rather than documented
- mixed exact and interval wages require later imputation code
- actual hours are unavailable and usual hours are substituted

---

## 6. One-page summary

Follow the workflow in this order:

1. confirm materials
2. assess documentation strength
3. decide whether prior-year harmonization can be reused
4. identify the raw-data handling approach
5. enter through the labor module
6. code labor force status
7. code supplements, job characteristics, classifications, duration, earnings, hours, and education
8. document only non-standard decisions, continuity choices, and unresolved issues

**North star:** start from questionnaire logic, use prior harmonization carefully, and make every exception traceable.
