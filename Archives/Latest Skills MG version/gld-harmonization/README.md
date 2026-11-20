# GLD Harmonization

Code-writing stage of the GLD pipeline. It runs after metadata comparison and
GLD identification have both been human-validated.

```text
1. gld-metadata-comparison
2. gld-identification
3. gld-harmonization (here)
4. gld-prior-harmonization-comparison
5. gld-single-year-validation
6. gld-multi-year-validation
```

## Layout

```text
gld-harmonization/
  SKILL.md
  README.md
  references/
    template_structure.md
    tagging_conventions.md
    output_contract.md
    mapping.schema.json
  subskills/
    survey-id/       # Section 2
    geography/       # Section 3
    demography/      # Section 4
    migration/       # Section 5
    education/       # Section 6
    training/        # Section 7
    labour/          # Section 8
    code-format-review/ # Terminal deterministic assembly and promotion gate
```

## Inputs

- Human-validated metadata-comparison outputs.
- Human-validated `gld-identification` packet.
- Raw microdata in the standard GLD folder structure.

## Outputs

- Block payload and candidate -> `Work/3 - Harmonization`.
- Reviewed do-file -> `<...>_GLD/Programs/<standard GLD program name>.do`.
- Assembly manifest and format-review JSON/Markdown -> `Work/3 - Harmonization`.
- Mapping -> `<...>_GLD/Work/3 - Harmonization/[CCC]_[YYYY]_[SurveyName]_mapping.json` -
  language-agnostic mapping, validated against `references/mapping.schema.json`.

The mapping records raw-to-target decisions; it is not a data schema. The
implemented `gld-harmonization-pipeline` orchestrator executes Steps 3-6,
resumes across schema-constrained task/response boundaries, and writes the
combined third human-review packet.
