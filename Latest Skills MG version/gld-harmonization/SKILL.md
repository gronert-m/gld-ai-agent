---
name: gld-harmonization
description: >-
  Step 3 code-production layer of the GLD pipeline. Use after
  gld-metadata-comparison and gld-identification have both passed human
  validation. Writes the Stata harmonization do-file in the survey GLD `Programs`
  folder and a structured mapping JSON. Uses the current GLD template, current
  schema, GLD Manual Files, and validated identification decisions. Makes
  remaining variable-level coding choices, but does not reopen validated big
  identification decisions unless they conflict with the current evidence.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# GLD Harmonization

Produce the survey-specific mapping and authorized code blocks, then
deterministically assemble and review the production Stata program.

This skill starts after two hard stops have already passed:

1. `gld-metadata-comparison`: source data and documentation alignment validated.
2. `gld-identification`: major concept decisions validated.

Stage 3 still makes many variable-level coding choices, such as which raw
variable maps to `marital`, `school`, or `vocational`. It makes those choices
from the current documentation, schema, manuals, and source metadata. It should
be flexible where surveys differ and deterministic where the same evidence should
lead to the same code.

## Required Inputs

- Standard GLD survey folder structure.
- Validated metadata comparison outputs, especially:
  - `Work/1 - Metadata Comparison/[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`
  - questionnaire/data alignment outputs where present.
- Validated identification packet:
  - `Work/2 - Identification/[CCC]_[YYYY]_[SurveyName]_Identification_Report.md`
  - `Work/2 - Identification/[CCC]_[YYYY]_[SurveyName]_Identification_Decisions.json`
  - filled reviewer notes in that report (`<<< ... >>>` items), consumed as overrides
  - `Work/2 - Identification/[CCC]_[YYYY]_[SurveyName]_Identification_Review_Approval.json`
    produced by `gld-identification-review`, with `status: approved`
- Current GLD template:
  <https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do>
- Current local `gld-schema`.
- Local `GLD Manual Files`.

If either validated upstream handoff is missing, or the Step 2 approval artifact
is invalid or not approved, stop before writing code. Verify it with
`scripts/check_identification_review_approval.py`.

## Authority Order

For every target variable, use this order:

1. Current GLD template and `gld-schema`.
2. Validated `gld-identification` decisions.
3. Current GLD manual definition.
4. Current survey questionnaire, codebook, labels, and value labels.
5. User review if unresolved.

Stage 3 is self-contained to the survey's own year folder. Cross-year precedent
comparison belongs to Step 4, `gld-prior-harmonization-comparison`; do not use
prior-year harmonizations as an input while writing Step 3.

## Cross-Year Precedent (Step 4)

Stage 3 harmonizes one survey from its own year folder only. It does not read or
compare against prior-year or other-country harmonizations. Reviewing and
reconciling a survey against the canonical previous version is the separate
`gld-prior-harmonization-comparison` skill. If current documentation cannot
resolve a coding choice, add a user review item rather than importing a prior
decision into Step 3.

## Outputs

See `references/output_contract.md`.

Write:

```text
<...>_GLD/Programs/<standard GLD program name>.do
<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_mapping.json
<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_Block_Payload.json
<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_Candidate.do
<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_Assembly_Manifest.json
<...>_GLD/Work/3 - Harmonization/Format Review/[CCC]_[YYYY]_[SurveyName]_Format_Review.json
<...>_GLD/Work/3 - Harmonization/Format Review/[CCC]_[YYYY]_[SurveyName]_Format_Review.md
<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_Harmonization_Summary.json
```

Do not author an unrestricted do-file. The section subskills supply code bodies
for a machine-readable block payload. The terminal code-format-review subskill
fetches the current template and mechanically creates the do-file while
preserving template tags, section order, labels, and cleanup logic.

`mapping.json` is the language-independent decision-lineage record: it states
which raw sources, conditions, and value maps produced each GLD target. It is not
a schema for the raw or harmonized dataset. Validate it with
`scripts/validate_mapping.py`.

## Section Subskills

Read the relevant subskill when writing each template section.

| Section | Subskill | Manual file |
|---|---|---|
| 2 Survey and ID | `subskills/survey-id` | Survey & ID module.md |
| 3 Geography | `subskills/geography` | Geography.md |
| 4 Demography | `subskills/demography` | Demography.md |
| 5 Migration | `subskills/migration` | Migration.md |
| 6 Education | `subskills/education` | Education.md |
| 7 Training | `subskills/training` | Training.md |
| 8 Labour | `subskills/labour` | Labor.md |
| Stata code review | `subskills/stata-review` | none |
| Terminal assembly/review | `subskills/code-format-review` | none |

Section 1 permits only the structured preamble, setup-local, and database-
assembly fields defined by the assembly contract. Section 9 is immutable
template scaffolding. Do not invent or rewrite the skeleton.

The paths constructed from the Section 1.2 setup locals should normally suffice
throughout the program. Reuse them in Section 1.3 instead of redefining the same
paths. If the standard paths genuinely do not work for a survey, Section 1.3 may
implement and briefly document the necessary survey-specific solution.

## Mandatory semantic preflight

Before assembly, require every categorical `value_map` row to record the raw
`label` and exact canonical `target_label` from the current template. Validate
those labels mechanically; do not infer target-code meanings from memory.

Follow `references/derivation_contract.json`. When a populated canonical parent
exists, derive its child from that parent (for example, international detailed
classification to broad classification). A child that declares `sources: []`
while its canonical parent is populated is rejected: the survey cannot both code
the detailed classification and build nothing from it. Depart only with a
`derivation_override` object recording `parent_target` (the canonical parent
being departed from), `reviewer`, and `reason` in free prose. An override whose
`parent_target` is not the contract's `preferred_parent` is rejected.

`sources: []` is still the right claim when the survey carries no item for the
concept, and it is honoured when the canonical parent is unbuilt too. What is
not accepted is a whole mapping in which no row names any source: that builds
nothing from anything and is not a harmonization.

Compare Step 1 raw names with generated targets. Declare every collision through
`source_name_collision`; the assembler performs the rename before block code.
Do not hand-code an undeclared rename.

## Coding Discipline

- Code in current template order.
- Keep every target value inside the current schema constraints.
- Use explicit `gen` then `replace` logic; avoid opaque one-liners when a mapping
  table is clearer.
- Preserve raw source variables until cleanup.
- Add short note blocks for non-obvious choices, compressed categories, or
  deviations from the manual.
- Add unresolved choices to `mapping.json.user_review_items`.

## Final Pass

After the mapping and block payload are complete, run the nested
`subskills/code-format-review` gate. Execute only into a fresh output location,
require a clean completed Stata log, and run `scripts/validate_step3_dataset.py`
before Step 3 is complete. This narrow gate checks schema ranges, nonmissing
string lengths, and canonical classification dependencies; Step 5 retains the
broader analytical checks.

The nested gate assembles a candidate from the live template, rejects any
structural drift, proves presentation formatting did not change executable
tokens, writes a JSON sidecar and short memo, and atomically promotes the
reviewed file as the sole production program.

`gld-harmonization-pipeline` now executes this stage as the first part of the
automatic Steps 3-6 chain. It revalidates the reviewed Step 1 and Step 2 inputs,
assembles and reviews the do-file, executes it, verifies the harmonized output,
then applies the dependency rules in `references/runner_contract.md`.

## Known Debt / Roadmap

- **Configuration (to tighten):** Steps 2 and 3 do not yet expose a central config
  file the way Step 1 does (`config.default.toml`). Paths (template URL, schema
  location) and thresholds are still implicit. This needs to be defined more
  tightly before batch/server runs.
- **Determinism self-check:** with no external golden reference, verify decision
  stability by running Step 3 twice on the same inputs and diffing the two
  `mapping.json` files on decision-bearing fields (`sources`, `value_map`,
  `universe`). Prose and notes may vary; the decisions should not.

