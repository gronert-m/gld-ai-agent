---
name: gld-metadata-comparison
description: >-
  Verify that a survey's DATA agrees with its DOCUMENTATION before GLD
  harmonization. Auto-detects the documentation tier  DDI codebook, questionnaire
  PDF, or none  and adapts. With a DDI it checks variable presence & order,
  labels, categories, ranges, sample sizes and skip/universe. With only a
  questionnaire it parses the PDF into a machine-readable variable dictionary and
  checks each data variable against it (code, label, options). It also runs
  cross-format equivalence (CSV/SAV/DTA) and emits a data profile. Produces ONE
  consolidated Markdown report (+ JSON sidecar) and reusable artifacts
  (source data schema, questionnaire dictionary, per-variable alignment) for downstream steps.
  Disagreements are a HARD STOP via the "User Input Required" section.
---

## Authoritative and immutable source

Treat this skill folder as an authoritative, immutable implementation sourced from version control.

- Do not modify, patch, delete, overwrite, or generate files anywhere inside this skill folder during use.
- Normal outputs explicitly required by this skill are not source changes; write them only to the designated external survey or project workspace.
- Do not install or update dependencies automatically. If a dependency is missing, stop and report it.
- If the skill fails or needs unsupported behavior, stop and report the failure, the likely generic cause, and the proposed correction.
- A customization is allowed only when the user explicitly authorizes it, and it must be implemented outside this folder in a separate sibling folder named for the skill and scope, for example `gld-metadata-comparison-zaf-2021-qlfs`.
- Never use an authorized customization as permission to alter this authoritative folder. Upstream changes require a separate, explicit source-maintenance request.

## Year/survey self-containment

This skill's review artifacts describe and instruct only the current
`[CCC]_[YYYY]_[SurveyName]` survey-year being processed. Do not write review
text, reviewer notes, lessons learned, or instructions that direct changes to
any other survey-year's files (a prior year, a later year, or a different
country). If a review surfaces a defect or lesson relevant to another
survey-year, state it only as an observation in this survey-year's own report;
raising or fixing it in that other survey-year is a separate, explicit request
to the user, never an automatic instruction embedded in this report.

# GLD Metadata Comparison

## When to use this skill

Use it as **step 1 of a GLD harmonization**, after the raw data and
documentation have been placed in the standard GLD folder structure
created by [Create GLD Folders.R](https://github.com/worldbank/gld/blob/main/Support/C%20-%20Templates/Create%20GLD%20Folders.R) and before writing the
harmonization `.do` file. Trigger phrases: "check data vs questionnaire",
"metadata review", "are the data and documentation in agreement", "pre-harmonization check".

## What it guarantees

- **Deterministic:** same inputs + same config  same report body (only the
  generation date varies, and it is recorded explicitly). Questionnaire parsing
  is regex-based, so it is deterministic too  no LLM in the core pipeline.
- **Agnostic:** works whether there is one data file per quarter, per module,
  or split household/individual files; and whether documentation is a rich DDI
  codebook, only a questionnaire PDF, or nothing machine-readable. It degrades
  gracefully across the three tiers.
- **Auditable:** every finding is written to a JSON sidecar next to the report.

## Documentation tiers (important)

The tool auto-detects how much documentation exists and adapts. The hierarchy is
DDI  questionnaire  none:

| Tier | Trigger | What it does |
|---|---|---|
| **DDI** (rich) | a DDI XML is present in `Doc/Technical` | Full data-vs-DDI comparison per unit: order, labels, ranges, categories, universe/skip, N. |
| **Questionnaire** | no DDI, but a questionnaire PDF is in `Doc/Questionnaires` | Parse the questionnaire into a machine-readable **variable dictionary** (code  label  options), then check every data variable against it by code lookup. |
| **Scarce** | no DDI and no parseable questionnaire | Emit a **data profile** and a `MANUAL REVIEW REQUIRED` verdict (nothing to compare against automatically). |

Question codes  the combination of **block and number** (e.g. `M2`, `H1`,
`AP7`)  are assumed unique within a survey; implementers rely on this. So the
questionnaire tier stays agnostic to how the questionnaires are packaged:

- **How many?** If there is **one** questionnaire, it is taken to cover all data
  files. If there are **several**, they are still merged into **one combined
  dictionary** keyed by the unique question code.
- **What kind?** The tool inspects each questionnaire's title/filename for round
  markers (`Q1`, `T3`, `1T`, ) or module/phase tokens (`Phase1`, `Module2`, )
  to note the apparent structure (single / per-round / per-module) in the report.
- **Then just compare.** Each data file's variables are looked up in the combined
  dictionary by code regardless of how questionnaires split  no
  questionnaire-to-data pairing is needed. The assumption can break: a code may be
  **reused across modules** with different meanings (e.g. `E1` = a household asset
  in one phase, a business question in another). So all definitions of a code are
  kept; the one whose label best matches the data variable is chosen, and a reused
  code never hard-gates (its range issues are downgraded to flags).

### Questionnaire parsing

The parser reads the questionnaire's text and extracts, for each question, its
**code** (a block/section identifier plus a number, in whatever scheme the survey
uses  `M2`, `S1_03`, `Q12`, `P3`, ), its **label**, and its numbered
**response options**. What counts as a code and which option markers are
recognised are **configurable** (`config.default.toml`  `[questionnaire]`), so a
survey with a different convention is handled by config, not code changes.

It reads common layouts  one question per row, and matrix/grid layouts where
several codes share a block of option columns  but coverage inevitably depends
on the questionnaire's design, language and formatting. Anything the parser
cannot resolve is left option-less and **reported, never guessed**, so the
harmonizer sees exactly what was and was not extracted. Range checks apply only
to genuinely categorical items (a contiguous code list of 2 options), so
numeric/open variables are not falsely flagged.

**Determinism & fallback.** The regex pass is deterministic (same PDF + same
config  same dictionary). Questionnaires it cannot parse reliably  scanned
image PDFs with no text layer, unusual layouts, or non-PDF formats
(`.doc/.docx/.xlsx`)  are candidates for an LLM-assisted or manual pass, which
is flagged as non-deterministic in the report. Treat the parsed dictionary as a
strong first draft to be reviewed, not an oracle.

### Artifacts for downstream steps

The review always writes `[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`. This
is the machine-readable description of the raw survey data and is the main input
for `gld-identification`. Downstream steps locate it by the `*_source_data_schema.json`
suffix in `Work/1 - Metadata Comparison/`.

The questionnaire tier also writes reusable artifacts into the review folder -
the machine-readable codebook a scarce survey otherwise lacks:

- `Questionnaire_Dictionary.json` / `.md` - every parsed variable with label and
  options. **The downstream harmonization agent should use this** to map codes.
- `<unit>_questionnaire_alignment.csv` - per-variable data-questionnaire mapping
  (matched code, labels, options, observed range, status).

## The process (what the agent runs)

All logic lives in deterministic Python under `scripts/`. The agent's job is to
locate the folders, run the orchestrator, then read and relay the verdict.

```
python -B scripts/run_review.py \
    --master-dir "<CCC_YYYY_SURV>/<CCC_YYYY_SURV_V01_M>" \
    --out-dir    "<CCC_YYYY_SURV_V01_M_V01_A_GLD>/Work/1 - Metadata Comparison" \
    --country CCC --year YYYY --survey SURV
```

Steps performed by the orchestrator:

1. **Discover** data files (`Data/**/*.dta|.sav|.csv`) and DDI XML
   (`Doc/Technical/*.xml`); pair them by quarter/unit key.
2. **Cross-format equivalence** -- within each unit, compare raw codes first.
   If raw comparison fails and binary value labels exist, retry formatted labels.
   The report records which representation established equivalence.
3. **Read data metadata** from the authoritative file (`.dta` > `.sav` > `.csv`).
4. **Read documentation metadata** (DDI first, else questionnaire).
5. **Compare** across the dimensions listed below.
6. **Write** `[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`, the consolidated report, and the JSON sidecar to the review folder.

## Output location & name

- Folder: `<...>_GLD/Work/1 - Metadata Comparison/`
- Files (all prefixed with `[CCC]_[YYYY]_[SurveyName]_`):
  `[CCC]_[YYYY]_[SurveyName]_Metadata_Comparison.md`,
  `[CCC]_[YYYY]_[SurveyName]_Metadata_Comparison.json`, and
  `[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`

## Comparison dimensions & the gate

| Dimension | Default outcome on mismatch |
|---|---|
| Variable presence | DISAGREE (gate) |
| Variable order | FLAG (note) |
| Variable labels | DISAGREE if normalized text differs; FLAG if only raw differs |
| Value labels / categories | DISAGREE on code-set differences; FLAG on text differences |
| Ranges | DISAGREE if data falls outside documented range |
| Sample size (obs) | DISAGREE beyond tolerance (default 10%) |
| Skip / universe | FLAG beyond threshold (default 1%) |
| Cross-format equivalence | DISAGREE on any difference |

**Questionnaire tier** (when no DDI):

| Dimension | Default outcome |
|---|---|
| Variable found in questionnaire | FLAG if a data variable has no questionnaire entry (derived/unknown) |
| Observed values vs. options | DISAGREE if a categorical value exceeds the documented options |
| Undocumented code (e.g. `0`) | FLAG when data uses a code below the documented options (common non-response convention) |

**Gate rule:** Step 1 always stops for human review, regardless of documentation
tier or verdict. Any `DISAGREE` also produces an issue-specific `ITEM-nnn`
block. There is **no automatic remediation**. The reviewer completes every
`<<< ... >>>` placeholder, including the overall `Review Approval` block,
without changing item ids or field names. `gld-metadata-review` validates the
completed report and writes the approval JSON required by
`gld-identification` (Step 2).

### Skip / universe denominator

The skip check is count-based:
`numerator = |data valid N  documented valid N|`,
`denominator = 15+ population` if an age variable is detected, else total
observations. Both numerator and denominator are printed when flagged. The rate
is conservative (broad denominator), so a 1% flag is a fairly strict signal.

## Configuration

`config.default.toml` holds thresholds, detection keywords (age & household id),
CSV delimiter/decimal, and per-dimension severity. Copy and pass `--config` to
override per survey. The optional `universe  condition` cache (only for the
deeper "which records violate" tier, used when a DDI is absent) is written
**survey-specific**, into the survey's `1 - Metadata Comparison/` folder.

## Dependencies

Python 3.11+ with the packages listed in `requirements.txt`. Config is read
with the stdlib `tomllib`; XML with stdlib `xml.etree`. The runner reports a
missing dependency and stops; it never installs dependencies automatically.

## Notes on being agnostic

- Units are paired by a `<t>T<yyyy>` quarter key parsed from filenames; otherwise
  the filename stem is used. Unmatched units are reported as gates.
- Exactly one data unit and one DDI are paired unambiguously even when their names
  differ; the report records `singleton_fallback`. Never guess among multiple units.
- DDI categories marked `missing="Y"` are missing metadata, not substantive codes.
- DTA/SAV decoding uses the reader default, then the ordered `[binary]` fallbacks.
- Household IDs use an explicit override or conservative variable-name patterns;
  labels alone never identify a household ID.


