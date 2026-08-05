# Output Contract

Stage 3 produces the do-file and a language-agnostic decision-lineage mapping.
Execution of the do-file also produces the harmonized dataset. These are distinct
artifacts with distinct validation gates.

## Output Location

The reviewed Stata do-file is atomically promoted to the survey GLD-level `Programs` folder using the
standard program name created for that GLD-level folder. Most historical files use
an `_ALL.do` suffix, but some do not; follow the current folder/template naming
rather than hard-coding the suffix:

```text
<CCC_YYYY_SURVEY_V##_M_V##_A_GLD>/Programs/<standard GLD program name>.do
```

The structured mapping is written to the Work area:

```text
<CCC_YYYY_SURVEY_V##_M_V##_A_GLD>/Work/3 - Harmonization/<CCC_YYYY_SURVEY>_mapping.json
```

The same Work folder also contains `<prefix>_Block_Payload.json`,
`<prefix>_Candidate.do`, `<prefix>_Assembly_Manifest.json`, and
`<prefix>_Harmonization_Summary.json`. The format-review JSON and short Markdown
memo are written below it in `Format Review/`, as defined in
`../subskills/code-format-review/references/assembly_contract.md`.

## 1. Tagged Stata Do-File

- Start from the current online template:
  <https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do>
- Keep section headers, variable order, labels, notes, and `*<_var_>` tags unless
  the current template itself changes them.
- Step 3 subskills write survey-specific code to the block payload. The
  deterministic assembler alone replaces authorized placeholder bodies.
- Keep nonapplicable variables present but all missing unless the template cleanup
  removes them.
- Section 9 is byte-for-byte inherited from the live template before
  presentation formatting and may not be edited or repaired.

## 2. Structured Mapping JSON

This file documents raw-to-GLD transformation decisions. It is neither the
source-data schema nor the schema of the executed harmonized dataset.

One record per harmonized target variable:

```json
{
  "schema_version": "gld-harmonization-mapping-draft-1",
  "survey": {"countrycode": "CCC", "year": 0, "survey": "SURVEY"},
  "variables": [
    {
      "target": "marital",
      "block": "4. Demography",
      "sources": ["raw_marital"],
      "value_map": [
        {"from": "code 1", "to": 1, "label": "Married in source", "target_label": "Married"}
      ],
      "universe": "all individuals unless raw universe is narrower",
      "unmapped_raw_values": [],
      "note": "Short rationale or limitation.",
      "confidence": "high|medium|low"
    }
  ],
  "user_review_items": []
}
```

`confidence: low` or any unresolved issue must also appear in
`user_review_items`. Categorical mappings require the exact current-template
`target_label`. Populated dependent targets must follow
`references/derivation_contract.json` unless `derivation_override` records an
approved exception.

Validate this artifact with `scripts/validate_mapping.py --require-complete`.
Completeness means one record for every variable in the ordered `gld-schema`
except the closed template-derived set (`educat5`, `educat4`, `industrycat4`,
their industry twins, `occup_skill`, its occupation twins, and `laborincome`).
Separately, the
automatic runner must execute the do-file, confirm the expected dataset exists in
`Data/Harmonized`, and validate its basic structure and values against the
shared `gld-schema` before Step 4.
