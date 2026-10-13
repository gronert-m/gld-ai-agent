# References — education

Canonical sources for the education section. Prefer linking to these over restating them.

## GLD Manual (authoritative for `educat7` and the downstream education variables)

- Education module: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Education.md
- GLD data dictionary (definitions and labels for `educat7`, `educat5`, `educat4`):
  https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md

## GLD `educat7` labels (for quick reference)

`1 No education`, `2 Primary incomplete`, `3 Primary complete`, `4 Secondary incomplete`,
`5 Secondary complete`, `6 Higher than secondary but not university`,
`7 University incomplete or complete`.

`educat5` and `educat4` are downstream GLD variables derived from `educat7`; this section maps
`educat7` only and does not propose separate survey-specific mappings for `educat5`/`educat4`.

## Country education-system background

Use a credible country-specific source for the survey year (official report, questionnaire,
national education documentation, or UNESCO/UIS). Wikipedia is acceptable for background context
when official sources are not readily available, but the actual mapping must still be grounded in
the questionnaire wording and raw response options. Cite the source if looked up online.

## Evidence rule

Document the mapping from questionnaire and raw data together; use do-file education coding only
as a comparison/check.
