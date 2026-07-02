---
name: gld-subnational-representativeness-report
description: Use when adding or recreating the Subnational ID section of a GLD intake/report Markdown file. Focuses on how the official survey report presents estimates geographically, what subnational level the survey appears representative for, and how raw geography aligns with the country's administrative structure.
---

# GLD Subnational Representativeness Report

Create a concise `# Subnational ID` report section explaining the recommended subnational ID and the survey's representativeness level.

The key question is not merely which raw geography variable exists. It is: **at what geographic level does the official report present estimates?** Representativeness is judged from the official report, not assumed from a raw geography variable.

Terms used here:
- **Official report / related publication**: the NSO's published statistical report; the authority for representativeness.
- **Raw geography**: the geography variables and labels as they appear in the raw file, before harmonization.

## Bundled resources

- `assets/subnational_section_template.md` — the exact section skeleton (paragraphs + two tables) to copy and fill. Do not invent a different format.
- `references/admin-references.md` — GLD Geography manual link, durable administrative-structure references (ISO 3166-2 / NSO / Wikipedia admin-divisions list), and the `gld_subnational_ids` coding pointer.

## Workflow

Place this section after the last preceding section present in the report (canonical order owned by gld-full-survey-report). If a report already has a geography paragraph in the weights section, keep this section near that discussion.

1. **Describe country administrative structure.** Write a short paragraph on how the first level is organized (regions/provinces/states), special/autonomous/capital units, and any relevant administrative change or excluded unit. Use a durable admin reference (see `references/admin-references.md`); do not overdo administrative history.
2. **Describe official-report estimate geography.** Read the official report and determine whether it presents estimates nationally, by urban/rural, by first admin level, by first level crossed with urban/rural, or by lower levels — and whether some tables are more detailed than others. When the methodology text and the annex/results tables disagree on the level of geographic detail, the tables govern: representativeness is what the report actually estimates by, not what the methodology asserts. (Example: a survey whose methodology states significance at the province/admin1 level while the annex breaks results down by district/admin2 should be treated as representative at admin2.)
3. **Compare to raw geography.** List the raw geography variables and observed units in the coverage table. Note whether urban/rural can be crossed with the recommended level.
4. **State recommended GLD subnational fields** in the recommendation table. When a `subnatid*` field carries both codes and names, the GLD string uses `zero-padded code - name` format (e.g. `01 - Atlantida`).
5. **Add the `subnatid_prev` paragraph** on the last major administrative-division change and whether it is relevant to this survey year.

## Judgment and guardrails

- `subnatidsurvey` reflects official-report representativeness, not the deepest raw geography available. Do not fill it mechanically. If the report tabulates by region but not region-by-urban/rural, recommend `subnatidsurvey = subnatid1`, not `subnatid1 + urban`.
- Do not infer representativeness only from the presence of a raw geography variable.
- When methodology text and results tables conflict on geographic detail, trust the tables, not the methodology text.
- Do not assume urban/rural crossing is representative unless the official report or methodology supports it.
- Do not invent administrative names not present in raw labels or a durable admin reference.
- If the official report is only an indicators release and lacks methodology, say so.
- Code a `subnatid*_prev` field only when the administrative change is relevant to the survey year or series comparison — not merely because the country has historical changes.

## Translation

If raw geography labels, administrative names, official-report labels, methodology text, or source categories are not in English, preserve the original wording and add a separate English-translation column immediately after the original column (the only permitted extra column when a table specifies exact columns).
