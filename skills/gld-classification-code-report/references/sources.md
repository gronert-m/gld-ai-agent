# References — industry and occupation classifications

Canonical sources for this section. Prefer linking to these over restating them.

## ISIC/ISCO universe check tool (authoritative match files)

The shared ISIC/ISCO universe files define which codes are valid for each
version. `gld_isic_check` / `gld_isco_check` compare candidate raw codes against
these files; the **helper-file match** is the share of raw industry/occupation
codes that match this universe for a candidate version+padding config.

- ISIC/ISCO universe check: https://github.com/worldbank/gld/tree/main/Support/Z%20-%20GLD%20Ecosystem%20Tools/ISIC%20ISCO%20universe%20check

## GLD Manual (authoritative for classification concepts)

- Labor module (industry/occupation, `industrycat_isic`, `occup_isco`, `isic_version`): https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md
- GLD data dictionary: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md

## Evidence rule

Code-level match rates (distinct codes), not observation-weighted rates, unless
the user explicitly asks for case-weighted analysis. All counts unweighted
unless the user asks otherwise.
