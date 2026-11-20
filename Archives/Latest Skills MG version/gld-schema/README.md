# GLD Shared Schema

This folder is the **single source of truth** for the machine-readable GLD data
dictionary. Every stage of the GLD pipeline references these files — do not copy
or fork them into individual skills.

## Consumers

| Stage | Skill | How it uses the schema |
|---|---|---|
| 1. Metadata comparison | `gld-metadata-comparison` | Optional cross-check of documented variables against the canonical dictionary. |
| 3. Harmonization | `gld-harmonization` | Target contract: every harmonized variable must conform to the type, range, and allowed values defined here. |
| 5. Single-year validation | `gld-single-year-validation` | Drives order, format, range, allowed-value, and related logic checks. |

## Files

| File | Purpose |
|---|---|
| `gld_schema_seed.yaml` | Canonical, hand-curatable GLD schema (JSON-compatible). The only runtime schema used by pipeline stages. |
| `schema_sources.md` | Explains where the schema is generated from and how to refresh it. |

## Canonical harmonization template (online)

The GLD harmonization template is **not vendored**; reference it online:

<https://raw.githubusercontent.com/worldbank/gld/refs/heads/main/Support/C%20-%20Templates/GLD_Harmonization_Template.do>

## Template ↔ schema relationship

The Stata template and the machine-readable schema are two forms of the same
dictionary contract:

- The online template is the human/Stata **source**: it defines variable order,
  labels, value-label sets, and the fixed recode logic (e.g. `educat5`/`educat4`
  from `educat7`, `industrycat4` from `industrycat10`, `occup_skill` from `occup`).
- `gld_schema_seed.yaml` is the **derived machine form** used for validation.

## Structure

Each entry under `variables` describes one dictionary variable:

- `type` — `numeric` or `string`
- `invariant` — value must be constant across the file
- `allowed_values` / `range` / `min` / `max` — value constraints
- `pattern` / `storage_width` — string constraints

`variable_order` records the canonical dictionary order (used to check ordering).

## Reviewing template inventory changes

The inventory generator in the validation skill reads only the online template:

```powershell
python ..\gld-single-year-validation\scripts\generate_schema.py --out .\gld_schema.review.json
```

Its output is a draft variable inventory, not a replacement schema. Reconcile
template additions or order changes with the definitions already owned by
`gld_schema_seed.yaml` and the relevant skill contracts. Review every change
before promotion and do not retain a second runtime schema beside the canonical
seed.
