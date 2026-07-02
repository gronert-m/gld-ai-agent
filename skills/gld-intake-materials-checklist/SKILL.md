---
name: gld-intake-materials-checklist
description: "Use when adding or reviewing the `# Intake materials` section at the beginning of a GLD survey report. This checklist classifies whether core survey materials are available: questionnaires, official report, methodology note, raw data labels, and prior harmonized datasets."
---

# GLD Intake Materials Checklist

Use this skill when the user asks for the `# Intake materials` section, the first materials-inventory section in the GLD survey report before variable availability, weights, or specialist notes.

This section is a quick materials inventory: it tells the reviewer (the human or agent checking the report) what evidence exists before reading the rest of the report. It is not a harmonization decision. The classification is a folder-evidence check: either the target-year material is present in the expected folder, partly present, or not found.

Terms used here:
- **Questionnaire**: the target survey instrument filed under `Doc/Questionnaires/` and named with a `Q-` detail prefix under the GFFS convention; its routing/skip patterns define section flow. The intake answer is `Yes` only when the file is actually present.
- **Official report / related publication**: the NSO's published statistical report; the authority for representativeness. A related publication is a nearby-year or same-survey-series report, bulletin, or methodology publication used only when the target-year official report is absent. The intake answer is `Yes` only when the target-year official report or bulletin is actually present.
- **Nearby survey/year**: same country+survey series, then all surveys in that country, then ~5 random surveys within 10 years across countries.
- **Prior harmonized dataset**: an existing GLD harmonization for the same country-year, the same survey series in prior years, or an earlier harmonized version of the same year.

## Bundled resources

- `assets/intake_materials_template.md` — the exact section template to copy and fill. Do not invent a different table format.
- `references/sources.md` — GLD Manual links and the conventional work-tree locations to inspect.

## Workflow

1. **Inspect the materials.** Look in the conventional work-tree locations (see `references/sources.md`): questionnaires, official report and methodology/technical notes, raw-file labels, and any prior harmonized folders. Confirm against the actual folder layout — discover filenames with `rg`/`find` rather than assuming paths.
2. **Classify each item.** Apply the classification rules below to assign `Yes`, `Partial yes`, or `No`. Use a "see it to believe it" rule: do not mark a material `Yes` unless the relevant file is present in the folder being reviewed.
3. **Fill the template.** Copy `assets/intake_materials_template.md` into the report and populate it. Place this section so it precedes the variable-availability section (defer exact ordering to gld-full-survey-report; place it after the last preceding section present).
4. **Validate** against the checklist below.

## Classification rules

Use only `Yes`, `Partial yes`, `No`.

- **Questionnaire** — `Yes`: questionnaire files for the target country-year present. `Partial yes`: only nearby-year, partial-module, or untranslated/questionable materials. `No`: none found.
- **Official report** — `Yes`: an official survey report or statistical bulletin for the target country-year. `Partial yes`: only a nearby-year report or related publication. `No`: none found.
- **Methodology note** — `Yes`: target-year materials include an actual sampling/methodology description (sample design, PSU, strata, clustering, stages of selection, rotation scheme, weighting methodology, fieldwork methodology, or related design details). `Partial yes`: such a description exists only in a related external or nearby-year document. `No`: none found. Operational questionnaire fields (enumeration area, household number, visit timing, refusal reasons) do not count as a methodology note by themselves.
- **Variable and value labels** — `Yes`: all or nearly all raw files have variable labels and relevant categorical variables have value labels. `Partial yes`: some raw files labeled and others not, or variable labels exist but value labels are incomplete. `No`: no useful labels.
- **Prior harmonized dataset** — `Yes`: a prior harmonized dataset for the same country-year, same survey series in prior years, or an earlier harmonized version in the same year. `Partial yes`: only a related but not directly comparable harmonization. `No`: none found.

## Notes guidance

Keep notes short and concrete: name key files/folders, flag nearby-year mismatch for `Partial yes`, summarize which files are labeled vs unlabeled, mention the relevant prior version/folders. Leave a note blank only when the response is self-explanatory.

## Validation

Before finalizing, confirm you:
- inspected questionnaire and technical/methodology locations
- inspected raw data files or metadata for variable and value labels
- checked for existing prior-harmonization folders and harmonized `.dta` files
- placed this section ahead of the variable-availability section in the report flow
