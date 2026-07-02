# References — adjacent-year reuse report

Canonical sources for this section. Prefer linking to these over restating them.

## GLD Manual (authoritative for variable construction by block)

Use these to identify the raw variables and coding blocks a GLD variable
requires. Construction evidence must come from the reference report or reference
do-file; the Manual gives the concept definitions.

- Labor module: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md
- Education: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Education.md
- Geography: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Geography.md
- Migration: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Migration.md
- Demography: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Demography.md
- GLD data dictionary: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md
- Survey & ID module: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md
- Validation and quality checks: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Validation%20and%20quality%20checks.md

## Companion skills

- `gld-language-style` — open before writing; finding first, then evidence.
- `gld-labor-status-report`, `gld-employment-blocks` — open when labor-status
  reuse is risky.
- `gld-report-pr-workflow` — the branch/commit/push/draft-PR discipline for
  publishing the reuse artifacts. Use it rather than restating git steps here.

## Evidence rule

Raw data is the evidence for raw-variable availability. Never use harmonized
target-year output as evidence for raw-variable availability or reuse status.
Unweighted counts for mapping decisions, route checks, and raw cross-tabs;
weighted counts only for distribution, coverage, or comparability checks.
