# References — labor status

Canonical sources for the labor-status section. Prefer linking to these over restating them.

## GLD Manual (authoritative for `lstatus` and labor concepts)

- Labor module: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Labor.md
- GLD data dictionary: https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md

## ILO / ICLS (authoritative for the employment and unemployment concepts)

The ILO/ICLS framework defines the standard employment-and-unemployment rule the GLD
labor-status construction follows (not employed + looking for work or future starter +
available to work, using the survey's own reference periods).

- ILO statistics on labour (resolutions adopted by the International Conference of Labour
  Statisticians): https://www.ilo.org/resource/19th-international-conference-labour-statisticians
- ILOSTAT concepts and definitions (employment, unemployment, labour force):
  https://ilostat.ilo.org/methods/concepts-and-definitions/

## Evidence rule

Reconstruct the employed and unemployed buckets from the questionnaire route and retained raw
variables first. Use a retained raw summary labor/activity-status variable only as a diagnostic
comparison, or as a fallback that is justified by documented evidence (reconstruct -> cross-tab
-> off-diagonal review).
