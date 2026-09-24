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

3. The reviewed GLADA knowledge in the `GLD-Harmonization` repository
   - Secondary source for construction steps, evidence checks, universe rules,
     common mistakes, and escalation conditions.
   - Review the live cards in `app/prompts/report_sections/` before archived
     skills. The live cards contain later decisions in several areas.
   - Promote only rules that agree with the current GLD manual, dictionary,
     template, and variable page. A newer explicit GLD rule takes precedence
     over conflicting GLADA guidance.
   - Do not promote report layouts, model routing, status symbols, file paths,
     benchmark-fetch policy, or assembler mechanics into a variable schema.

## Source precedence

Use the current GLD manual, dictionary, and harmonization template as the
authority for variable meaning, output values, and storage contracts. Use an
explicit newer GLD variable-page decision next. Use GLADA to fill operational
gaps only after those checks. Record rejected conflicts so an older GLADA rule
does not return in a later refresh.

## Reviewed GLADA conflicts

The September 2026 review rejected these older or narrower GLADA rules:

- Do not force every household to have exactly one harmonized head. Preserve
  reported multiple heads and use the current `relationharm` replacement rule.
- Do not use `migrated_ref_time = 99` for an unknown period. Code 99 means an
  explicitly unrestricted or lifetime period.
- Do not require `educat7` when the source supports only `educat5` or
  `educat4`. Use the most detailed supported GLD classification.
- Do not reduce the supported ISIC and ISCO version lists to the shorter GLADA
  prompt lists.
- Do not require a numeric `wave`; preserve the current string contract.
- Do not require a geography name when only a defensible source code exists,
  or a code when the source provides only a defensible name.
- Do not apply one universal temporary-absence threshold. Follow the survey
  questions and the applicable ICLS standard.

## Scope

The schema should describe variables and their expected properties only. It should not contain validation-runtime behavior such as external benchmark year selection, output file naming, API choices, or issue severity policy.
