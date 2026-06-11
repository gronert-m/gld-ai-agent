---
name: gld-education-levels
description: Use when harmonizing GLD education levels from a survey education-attainment variable, especially to create `educat7` and verify that downstream education variables remain consistent. `educat5` and `educat4` are givens and should not be mapped separately.
---

# GLD Education Levels

## Overview

Use this skill when a GLD do-file needs `educat7` from a raw education-attainment variable. The key rule is to map the ordered attainment variable into `educat7`.

Do not manually map or revise `educat5` and `educat4`. Treat them as given downstream GLD variables. If an existing approved template derives or labels them, preserve that code; do not create survey-specific recodes from the raw source.

## Workflow

### 1. Identify the raw attainment source

Look for the survey variable that captures the highest level completed or current highest attainment. Prefer the ordered attainment variable used in the questionnaire over looser summary variables.

If the raw file has multiple education variables:
- Use the one that best matches completed attainment.
- Keep questionnaire wording nearby when categories are ambiguous.
- Be conservative when the raw categories are broader than the questionnaire.

Before mapping, inspect the full ordered response ladder. Do not map each raw category in
isolation. The overall ladder often reveals whether the survey is using broad completed levels
or detailed incomplete/complete levels.

If the question asks for highest level successfully completed, or highest completed level,
bare labels such as `Primary`, `Secondary`, or `High school` usually mean completion of that
level. Do not treat `Primary` as `Primary incomplete` unless the response set or another raw
variable explicitly supports that distinction.

### 2. Code `educat7` first

Do not leave `educat7` as a placeholder if the survey has an ordered attainment variable. In GLD workflows, an all-missing `educat7` may later be dropped by cleanup code, which can hide a harmonization gap.

Map the survey categories into the standard seven-level GLD ladder as faithfully as the raw data allow:
- `1`: no education / less than primary
- `2`: primary incomplete
- `3`: primary complete
- `4`: lower secondary
- `5`: upper secondary
- `6`: post-secondary non-tertiary / short-cycle tertiary where appropriate
- `7`: tertiary or higher

If the survey does not support a clean distinction between adjacent GLD levels, use the most conservative level supported by the raw categories and document the approximation in the do-file notes and issue log.

### Completed-level ladder guardrail

When the raw categories are broad completed levels, for example:

```text
None, Primary, Secondary, High school, Technical vocational,
Specialized secondary, Undergraduate, Postgraduate, Master, Doctor
```

use the country education-system context and the full ladder to map the categories. A common
pattern is:

- `None` -> `No education`
- `Primary` -> `Primary complete`
- `Secondary` -> `Secondary incomplete` or lower secondary
- `High school` -> `Secondary complete` or upper secondary
- `Technical vocational` / `Specialized secondary` -> `Higher than secondary but not university`
- `Undergraduate` and above -> `University incomplete or complete`

Use `Primary incomplete` only when an incomplete-primary category, completed-grade evidence,
or current-attendance evidence supports it. Do not infer primary incompletion from the bare
label `Primary` in a highest-completed-level variable.

### 3. Do not map `educat5` and `educat4` separately

After `educat7` is coded, leave `educat5` and `educat4` to the standard GLD downstream logic already present in the approved template or project convention.

The important rule is:
- `educat7` is the survey-specific mapping target
- `educat5` and `educat4` are givens and should not be touched through survey-specific raw-data mappings

### 4. Treat detail gaps as detail gaps, not as a reason to skip coding

If exact years of schooling, ISCED detail, or completed-grade information are unavailable:
- still code `educat7` if ordered attainment exists
- do not manually remap `educat5` or `educat4`
- record the limitation in `educy`, `educat_isced`, or the harmonization notes as appropriate

Do not leave the whole GLD education ladder uncoded just because finer education variables are unavailable.

### 5. Final validation

Before finishing the survey:
- verify `educat7` is not all missing
- verify `educat5` and `educat4` were not manually remapped from the raw education source
- check whether the final cleanup block would drop any of these variables
- add a note if the coding is approximate because the raw categories are broader than GLD

## Practical checks

Useful end-of-workflow checks include:

```stata
tab educat7, m
tab educat5, m
tab educat4, m
count if !missing(educat7)
```

If `educat7` is entirely missing at the end, treat that as an unresolved harmonization problem unless the survey truly lacks an education-attainment source.

## Example use case

If a survey has a variable like `B7` for highest attained education:
- map `B7` into `educat7`
- leave `educat5` and `educat4` to the approved downstream GLD logic
- document any compressed categories, such as combined tertiary groups
- note separately if `educy` or ISCED cannot be recovered
