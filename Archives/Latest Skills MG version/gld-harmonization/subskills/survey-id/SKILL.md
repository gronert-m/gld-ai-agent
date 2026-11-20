---
name: gld-harmonization-survey-id
description: >-
  Stage 3 code-writing subskill for GLD template Section 2, Survey and ID.
  Writes constants and validated identifiers such as countrycode, survey, year,
  version fields, IDs, weights, classification versions, and interview timing.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Survey and ID

Write Section 2 of the GLD harmonization do-file.

## Mandatory Manual Review

Before harmonizing any Section 2 variable, you MUST read the complete canonical
[Survey & ID manual](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md).
Do not write or revise Survey and ID harmonization code if the manual cannot be
accessed; stop and report the blocker.

## Inputs

Use the validated `gld-identification` packet for:

- `hhid`, `pid`
- `weight`, `weight_q`, `weight_m`
- `isic_version`, `isco_version`
- other validated identification decisions that belong in the Survey and ID
  module

Use the file/folder name and `Create GLD Folders.R` convention for version
constants and output names.

## Variables

Follow the current template and schema for all Survey and ID variables, including
country/survey/year/version fields, IDs, weights, classification versions,
interview timing, and any current-template variables in this section.

## Coding Rules

- Treat validated identification decisions as fixed unless they conflict with the
  current schema or source evidence.
- Constants must be invariant across rows.
- `hhid` and `pid` must follow the validated construction and preserve uniqueness
  expectations from the identification report.
- Weight variables must follow the validated annual/quarterly/monthly decision;
  do not re-annualize differently in this stage.
- Classification version fields must match validated classification decisions.
- For remaining section variables not covered by identification, use metadata and
  manuals.

## Reference Lists

Use the canonical GLD country-code list for `countrycode` (ISO3):
<https://github.com/worldbank/gld/blob/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/ccodes.csv>

Stage 3 is self-contained to the survey's own year folder; do not copy values
from prior-year harmonizations.

## Output

Tagged Stata blocks plus mapping JSON records for each target variable.
