---
name: gld-identification-ind-occ-class
description: >-
  Cross-cutting identification helper for determining whether a survey's
  occupation and industry source classifications are in the GLD target families:
  ISCO for occupation and ISIC for industry. If they are, this subskill identifies
  the raw source variables, documents the evidence for the family/revision, and
  produces an industry/occupation classification decision report plus JSON sidecar consumed by later
  harmonization blocks. Part of the gld-identification skill.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

# Industry And Occupation Classification

Cross-cutting block. Decide whether the survey's occupation and industry source
classifications are already in the GLD target families, and if so which
revision/version they use. This must happen before coding labour industry and
occupation variables, because later variables depend on these choices.

This subskill is primarily an evidence and decision step. For ISCO/ISIC it does
not write the harmonization `.do` file directly. It produces a report and JSON
sidecar that `survey-id` and the Labour block use when writing
`isco_version`, `isic_version`, `occup_isco`, and `industrycat_isic`.
## Target Family Boundary

GLD codes industry and occupation only to ISIC and ISCO. If the survey source is
already ISIC/ISCO, this subskill determines the correct revision to document. If
the survey source is another system, such as a national classification or another
international/regional family, this subskill reports that finding and stops short
of inventing a conversion. A later harmonization step may code to ISIC/ISCO only
if the user provides or approves a crosswalk from the source system to a specific
ISIC or ISCO revision.

## Schema Variables Governed

`isco_version`, `isic_version`

Allowed values from the shared schema:

- `isco_version`: `isco_1968`, `isco_1988`, `isco_2008`
- `isic_version`: `isic_2`, `isic_3`, `isic_3.1`, `isic_4`

## Manual Reference

Use the GLD manual files from the `worldbank/gld` GitHub repository as the
canonical source. If a local clone or cached copy is used, it must correspond to
these files:

- Survey & ID module for `isco_version` and `isic_version`:
  <https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md>
- Labor manual for `occup_isco` and `industrycat_isic`:
  <https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md>

## Sources To Inspect

Use the accepted Stage 1 artifacts and survey materials, not older experimental
skills as runtime dependencies.

- Stage 1 `Questionnaire_Dictionary.json` and alignment CSVs when available.
- Metadata comparison report and JSON.
- Raw data metadata: variable names, labels, value labels, observed values, code
  lengths, and nonmissing counts.
- Questionnaire, codebook, DDI, technical notes, classifier instructions, annexes,
  and country-survey-details files.
- Shared GLD classification universes, copied from the canonical GitHub raw files
  into the survey ind-occ-class work folder before matching:
  - ISIC: <https://raw.githubusercontent.com/worldbank/gld/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isic_codes.txt>
  - ISCO: <https://raw.githubusercontent.com/worldbank/gld/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isco_codes.txt>
- User-provided crosswalks when the survey uses a non-ISIC/non-ISCO source classification.

## Data Handoff

This subskill assumes the survey data have already been made readable by the upstream metadata/data-prep process. The `ids` decision owns household/person keys, and the upstream data-prep process owns append or merge choices. This subskill should not invent file assembly rules.

For deterministic matching, create one observed-code extract per candidate raw
industry or occupation variable and store it in:

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/intermediate/
  industry_<rawvar>_observed_codes.csv
  occupation_<rawvar>_observed_codes.csv
```

These CSV files are intermediate extracts from the loaded/assembled data, not raw
survey inputs. Each extract must contain `code`; it may also contain `count` and
`label`. See `references/data_flow.md` for the input contract.
The helper universes passed to `classification_match.py` are also local files in
the ind-occ-class work folder, but they are not survey-created artifacts. They
should be cached copies of the canonical GitHub raw files listed above, stored as:

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/reference/
  isic_codes.txt
  isco_codes.txt
```

Preserve downloaded canonical files unchanged. The matcher detects UTF-8,
Windows-1252, and Latin-1 directly and records the detected encoding. If a
different encoding requires normalization, preserve the source file, write the
normalized working copy outside the skill folder, and record source URL,
checksum, detected encoding, transformation, and row/value equality in a local
normalization manifest.

## ISIC/ISCO Family And Version Workflow

1. **Find candidate variables.**
   Identify detailed industry and occupation variables first. Use names, labels,
   value labels, questionnaire text, DDI entries, and Stage 1 alignment artifacts.
   Keep broad industry/occupation variables for triangulation. Do not use them as
   the default source when a defensible detailed code exists.

2. **Document source evidence.**
   State whether the documentation explicitly names ISIC, ISCO, a national
   classification, another international or regional system, or an unspecified
   coding system. Explicit documentation is authoritative for the source family:
   do not override a documented national classification merely because its codes
   resemble ISIC/ISCO. If the source is not ISIC/ISCO, record the source family and
   whether a user-provided or documented crosswalk exists. If no documentation
   names the classification, mark the family decision as inferred.

3. **Inspect code shape.**
   For each candidate source variable, record storage type, nonmissing cases,
   distinct codes, observed code lengths, labels, and whether numeric storage may
   hide leading zeros.

4. **Run deterministic candidate matching when documentation is silent or as a
   diagnostic when documentation names ISIC/ISCO.**
   Use `scripts/classification_match.py` to compare observed candidate code
   transformations against the relevant GLD helper universe. Test plausible
   transformations before declaring codes invalid:
   - raw as stored
   - leading-zero padding to 4 digits
   - first four digits of longer codes
   - first two digits plus `00`
   - first two digits after 4-digit zero-padding plus `00`
   - for ISCO, 3-digit code plus trailing `0`
   - any documentation-supported transformation

   Report a proximity score for every plausible revision: both distinct-code
   match percentage and observation-weighted match percentage when counts exist.
   A score is evidence for human review, not an automatic family/version decision.

5. **Choose the compact decision.**
   For ISIC and ISCO separately, record only the chosen raw variable, whether it
   appears to be in the target family, the version if applicable, the best match
   statistics, evidence basis (`documentation`, `proximity`, or `mixed`),
   confidence, and whether user review is needed. When documentation is silent,
   surface the leading proximity candidates as a review item; allow the reviewer
   to select a revision, identify a national classification, leave unresolved,
   or provide a custom decision.

6. **Keep review items short.**
   Surface only issues that block or weaken the decision, such as no usable source
   variable, a non-ISIC/non-ISCO family without a crosswalk, or a weak best match

## ISIC Guidance

- `isic_version` must identify the family/revision used by the source code:
  `isic_2`, `isic_3`, `isic_3.1`, or `isic_4`.
- If source documentation names another system such as NACE or a national
  classification, report that the source is outside direct ISIC coding unless a
  user-provided or documented crosswalk maps it to a specific ISIC revision.
- Detailed `industrycat_isic` can keep 4-digit detail only when the observed codes
  are defensible in the selected ISIC universe. Otherwise later coding should fall
  back consistently to the first two digits plus `00`.
- Later `industrycat10` should derive from the same source chosen for
  `industrycat_isic`, unless the report documents why a separate broad source is
  more defensible.

## ISCO Guidance

- `isco_version` must identify the family/revision used by the source code:
  `isco_1968`, `isco_1988`, or `isco_2008`.
- Detailed `occup_isco` should be coded only when the raw occupation variable has
  more detail than a 1-digit major group.
- If exact detailed coding is not defensible for the survey as a whole, later
  coding should use a consistent first-two-digits plus `00` fallback for all
  nonmissing eligible cases.
- Do not invent occupation detail from labels, broad groups, or smoother
  distributions.


## Corpus Learning (Advisory, When In Doubt)

If this decision would otherwise be `confidence: low` or raise a review item, you
MAY consult the GLD corpus read-only for the range of past codings:
`py gld-identification/scripts/query_corpus_by_tag.py --tag occup_isco --country CCC --survey SURV`.
Never copy a prior decision; set `corpus_consulted: true`, record `corpus_evidence`,
and raise a review item. See `../../references/corpus_learning.md`.

## Outputs

Write both files to the survey Work area, preferably:

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/
  [CCC]_[YYYY]_[SurveyName]_ind_occ_class_report.md
  [CCC]_[YYYY]_[SurveyName]_ind_occ_class_decision.json
```

See `references/report_contract.md` for the short report structure and compact JSON sidecar fields. The JSON sidecar is a companion machine-readable file next to the
human-readable report. It lets later subskills consume the decision without
parsing prose.

## Common Pitfalls

- Do not guess a version from code ranges alone.
- Do not choose a version from a few examples. Use the full observed code set.
- Do not compare numeric codes without testing leading-zero restoration.
- Do not treat broad industry/occupation variables as automatically authoritative.
- Do not silently resolve documentation-vs-match contradictions.
- Do not create crosswalks as part of this subskill. Use only a documented or
  user-provided crosswalk, and record the target ISIC/ISCO revision it maps to.
- Do not make `survey-id` depend on older experimental skills; this subskill must
  be self-contained inside `gld-harmonization`.









