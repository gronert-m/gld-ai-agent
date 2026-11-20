# GLD Metadata Comparison

Step 1 of a GLD harmonization: check that a survey's data agrees with its documentation before harmonizing. Produces one consolidated Markdown report, a JSON sidecar, and `[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`. See [SKILL.md](SKILL.md) for the full contract.

## Layout

```text
gld-metadata-comparison/
|-- SKILL.md
|-- README.md
|-- config.default.toml
|-- references/
|   |-- source_data_schema_contract.md
|-- scripts/
|   |-- common.py
|   |-- read_data.py
|   |-- parse_ddi.py
|   |-- parse_questionnaire.py
|   |-- check_equivalence.py
|   |-- compare.py
|   |-- build_report.py
|   |-- run_review.py
```

## Quick start

```powershell
python scripts/run_review.py `
    --master-dir "<...>/BOL_2024_ECE/BOL_2024_ECE_V01_M" `
    --out-dir    "<...>/BOL_2024_ECE/BOL_2024_ECE_V01_M_V01_A_GLD/Work/1 - Metadata Comparison" `
    --country BOL --year 2024 --survey ECE
```

The command writes (all prefixed with `[CCC]_[YYYY]_[SurveyName]_`):

- `[CCC]_[YYYY]_[SurveyName]_Metadata_Comparison.md`
- `[CCC]_[YYYY]_[SurveyName]_Metadata_Comparison.json`
- `[CCC]_[YYYY]_[SurveyName]_source_data_schema.json`

## Documentation tiers

The orchestrator auto-detects how much documentation exists:

- DDI: a `Doc/Technical/*.xml` codebook, with full data-vs-DDI comparison.
- Questionnaire: no DDI, but a `Doc/Questionnaires/*.pdf`; parse the PDF into a variable dictionary and check data variables by code lookup.
- Scarce: neither; write a data profile and `MANUAL REVIEW REQUIRED`.

`[CCC]_[YYYY]_[SurveyName]_source_data_schema.json` is always written from the reviewed data files and is the bridge to `gld-identification` (located downstream by the `*_source_data_schema.json` suffix). Step 1 always stops for human approval; run `gld-metadata-review` on the completed report before Step 2.

## Determinism

All core comparison logic is deterministic, including questionnaire parsing. The generation date is the only intentionally varying field in the report.
