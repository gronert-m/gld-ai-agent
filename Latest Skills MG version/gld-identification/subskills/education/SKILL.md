---
name: gld-identification-education
description: >-
  GLD identification subskill for deciding the highest education attainment
  mapping supported by a survey. Produces a compact table of GLD educat# levels,
  raw variables, conditions, and notes; does not write harmonization code.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Education Identification

Identify the highest GLD education attainment variable that can be safely mapped
from the survey, and document the raw variables and conditions needed for that
mapping.

This subskill does not write Stata code. It produces the decision table that the
later education harmonization subskill will translate into code.

## Scope

The main target is the highest supported `educat#` variable:

- `educat7` when the raw education ladder supports seven GLD levels.
- `educat5` when the raw education ladder is too compressed for `educat7` but
  supports five levels.
- `educat4` when only a four-level education mapping is defensible.

If the survey has six usable education levels, treat `educat5` as the highest
safe GLD target unless documentation supports a defensible seven-level split.

## Sources

Use the validated metadata-comparison outputs, questionnaire/codebook wording,
raw variable labels and value labels, and any education documentation in the
survey materials.

Official reference:

- GLD Education manual: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Education.md

## Decision Rules

- Inspect the full ordered raw education ladder before mapping any single code.
- Prefer the most detailed plausible target: examine whether `educat7` can be
  constructed before settling on `educat5`, and similarly examine `educat5`
  before settling on `educat4`. Treat uncertainty in particular categories as
  a human-review question rather than automatically downgrading the entire
  mapping.
- Examine all plausible education variables jointly. Treat detailed raw
  variables, derived classifications, qualification variables, attendance
  variables, and completion indicators as potentially complementary sources
  of detail, routing, interpretation, or validation rather than assuming they
  are alternatives.
- Prefer variables that ask highest completed/attained education.
- Establish whether categories mean attended, completed, highest grade passed,
  or highest qualification obtained. Do not infer completion from a category
  name when the questionnaire wording is weaker.
- Use documentation and relationships among available survey variables to map
  national vocational or qualification levels above/below completed secondary.
  If particular categories remain ambiguous, present the most detailed
  otherwise-plausible mapping and identify those choices for human review.
  Choose a lower safe target only when the unresolved ambiguity prevents a
  defensible distinction between required target levels.
- A source-derived education variable may be used when it is identified as
  derived, its values are validated, and the underlying raw variables remain
  documented for audit and downstream reconstruction.
- If current attendees and non-attendees use different variables, list both and
  state the conditions that determine which source applies.
- Do not force `educat7` when adjacent GLD levels cannot be safely separated.
- Do not separately decide lower-detail variables once a higher-detail variable
  is supported. `educat5` and `educat4` are derived deterministically by the
  template from `educat7`; only code a lower-detail variable directly from raw
  data when the higher-detail target (`educat7`, then `educat5`) genuinely cannot
  be built. State explicitly which level is the highest safe target so
  harmonization knows which levels are template-derived.
- Serialize the downstream contract implied by the highest safe target: educat7 requires educat5 and educat4; educat5 requires educat4; educat4 has no lower target. A lower target must never depend on an unavailable higher target.
- Record uncertainty as a note, not as invented precision.

## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag educat7 --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Output

Write:

```text
<...>_GLD/Work/2 - Identification/education/
  [CCC]_[YYYY]_[SurveyName]_education_report.md
  [CCC]_[YYYY]_[SurveyName]_education_decision.json
```

Use `references/report_contract.md` for the exact compact report shape.



