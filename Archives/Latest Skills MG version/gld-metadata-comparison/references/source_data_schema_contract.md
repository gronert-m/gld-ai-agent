# Source Data Schema Contract

`gld-metadata-comparison` must write a complete source-data schema for the
survey data files it reviewed.

## Output File

```text
<...>_GLD/Work/1 - Metadata Comparison/
  [CCC]_[YYYY]_[SurveyName]_source_data_schema.json
```

Downstream steps locate it by the `*_source_data_schema.json` suffix.

## Purpose

This file is the machine-readable description of the raw survey data. It is the
main bridge from metadata comparison to `gld-identification`.

It is not sufficient to open the Step 2 gate by itself. Step 2 also requires the
approved `[CCC]_[YYYY]_[SurveyName]_Metadata_Review_Approval.json` produced by
`gld-metadata-review` from the completed Step 1 report.

## Structure

```json
{
  "schema_version": "source-data-schema-draft-1",
  "survey": {"countrycode": "CCC", "year": "YYYY", "survey": "SURVEY"},
  "units": [
    {
      "unit_id": "person_or_file_key",
      "authoritative_file": "file.dta",
      "data_files": ["file.dta", "file.csv"],
      "source": {
        "kind": "data",
        "path": "full/original/path/file.dta",
        "format": "dta",
        "n_obs": 0,
        "n_vars": 0,
        "n_households": null,
        "n_adults": null,
        "age_var": null,
        "quarter_key": null
      },
      "variables": [
        {
          "name": "raw_variable",
          "order": 0,
          "label": "Variable label",
          "type": "numeric",
          "value_labels": {"1": "Yes", "2": "No"},
          "range": {"min": 1, "max": 2},
          "n_valid": 0,
          "n_missing": 0,
          "universe": ""
        }
      ]
    }
  ]
}
```

## Notes

- `unit_id` follows the same unit key used by the metadata-comparison pairing
  logic.
- `authoritative_file` is the file read for metadata when multiple formats exist;
  priority is `.dta`, then `.sav`, then `.csv`.
- `variables` uses the normalized metadata schema from `scripts/common.py`.
- This file describes the data as received. It is not the GLD target schema and
  should not contain harmonized variables.
