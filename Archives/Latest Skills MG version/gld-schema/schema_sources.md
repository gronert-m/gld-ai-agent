# Schema Sources

The validation system separates the variable rulebook from the code that applies it.

## Runtime Truth Source

Use `gld_schema_seed.yaml` as the sole runtime schema. Consumers may accept a
`--schema` override for testing, but must not default to a generated duplicate.

## Source Inputs

Draft proposed updates from these sources and review them before promoting them
into the canonical seed:

1. `GLD_Harmonization_Template.do`
   - Primary source for the target variable list, variable order, broad sections, and intended generation types.
   - Variable blocks are marked with tags like `<_countrycode_>` and `</_countrycode_>`.
   - Final `keep`/`order` statements provide the target variable order.

2. `GLD_Dictionary_v01.xlsx`
   - Primary source for dictionary metadata.
   - Use it to enrich descriptions, universes, categories, and allowed values.

## Scope

The schema should describe variables and their expected properties only. It should not contain validation-runtime behavior such as external benchmark year selection, output file naming, API choices, or issue severity policy.

