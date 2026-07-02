# References — weights & observations

Canonical sources for this section. Prefer linking to these over restating them.

## WDI population indicators (World Bank API)

Use `SP.POP.TOTL` for total population. Use subgroup indicators only to interpret large gaps.

| Indicator | Meaning |
|---|---|
| `SP.POP.TOTL` | Total population |
| `SP.POP.0014.TO` | Population ages 0–14 |
| `SP.POP.1564.TO` | Population ages 15–64 |
| `SP.POP.65UP.TO` | Population ages 65+ |
| `SP.POP.TOTL.MA.IN` | Male population |
| `SP.POP.TOTL.FE.IN` | Female population |
| `SP.URB.TOTL` | Urban population |
| `SP.RUR.TOTL` | Rural population |

API base: `https://api.worldbank.org/v2/country/{ISO3}/indicator/{INDICATOR}?date={year}&format=json`

## GLD Manual (authoritative for weights & survey concepts)

- Survey & ID module: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20%26%20ID%20module.md
- GLD data dictionary: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md
- Validation and quality checks: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Validation%20and%20quality%20checks.md

## Evidence rule

Weighted totals use the **raw** survey weight as delivered, never a harmonized, imputed, rescaled, or do-file-created weight.
