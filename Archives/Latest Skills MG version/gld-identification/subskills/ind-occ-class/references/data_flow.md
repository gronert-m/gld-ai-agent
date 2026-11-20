# Classification Data Flow

This subskill does not assemble the person-level analysis dataset. The
identification step owns the household/person keys and any required append or
merge choices. Classification consumes the assembled survey data or the specific
source unit identified by that step.

## Inputs

The classification decision uses two kinds of inputs:

1. **Survey data already made readable for harmonization**
   - This may be an assembled person-level dataset, or a documented source unit
     when industry/occupation live in a specific file.
   - The ind-occ-class subskill reads candidate industry/occupation variables
     from that data, but it does not decide how multiple files should be joined.

2. **Observed-code extracts**
   - For deterministic matching, the ind-occ-class subskill writes a small
     intermediate CSV for each candidate raw variable.
   - This is not a raw survey input. It is a compact extract of observed source
     codes from the loaded data.

Recommended location:

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/intermediate/
  industry_<rawvar>_observed_codes.csv
  occupation_<rawvar>_observed_codes.csv
```

Required columns:

| Column | Required | Meaning |
|---|---|---|
| `code` | yes | Raw observed source code as stored or rendered from the data. |
| `count` | no | Unweighted number of observations with that raw code. If omitted, each row counts as one. |
| `label` | no | Value label or raw description for the code, when available. |

The extract should be made after applying the relevant source universe when that
universe is already clear. For example, main-job industry and occupation should
usually be extracted from records in the employed/person-level universe used by
the source question. If the universe is unclear, extract all nonmissing observed
codes and record the uncertainty in the report.


## Helper Universe Files

The deterministic matcher compares observed codes to local helper universe files,
but those files must come from the canonical GLD GitHub repository.

Canonical sources:

- ISIC helper universe:
  <https://raw.githubusercontent.com/worldbank/gld/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isic_codes.txt>
- ISCO helper universe:
  <https://raw.githubusercontent.com/worldbank/gld/main/Support/D%20-%20Q%20Checks/Single%20survey%20checks/Helper_programs_1.5/isco_codes.txt>

Cache them unchanged in the survey work folder before running the matcher:

```text
<...>_GLD/Work/2 - Identification/ind-occ-class/reference/
  isic_codes.txt
  isco_codes.txt
```

`classification_match.py` receives one of these cached files through
`--helper-csv`. The script intentionally does not decide where to download from;
the skill contract fixes the source so runs are auditable and can be repeated
offline from the cached files. The matcher detects UTF-8, Windows-1252, and
Latin-1 and records the encoding in its JSON output. If normalization is needed
for another encoding, retain the unchanged source beside a UTF-8 working copy
and write a local manifest with URL, checksum, encoding, transformation, and
row/value equality checks.

## Matcher Role

`scripts/classification_match.py` is only the deterministic matcher. It compares
an observed-code extract against `isic_codes.txt` or `isco_codes.txt` and writes
match results. It does not:

- load or merge raw survey files,
- choose the authoritative source variable,
- create a crosswalk,
- decide the final harmonization code by itself.

Those decisions are made in the report using the matcher output plus
documentation, labels, Stage 1 artifacts, and user-provided crosswalks when
needed.


