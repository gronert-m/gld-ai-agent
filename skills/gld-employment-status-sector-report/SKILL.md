---
name: gld-employment-status-sector-report
description: Use when adding or recreating the employment-status and sector section of a GLD intake/report Markdown file. Produces raw-code mapping tables for `empstat`, `ocusec`, `empstat_2`, and `ocusec_2`, and summarizes what secondary-activity information is available.
---

# GLD Employment Status And Sector Report

Create a concise, human-readable report section explaining how raw employment-status and employer/sector-ownership categories map to GLD `empstat` and `ocusec`. This skill documents the evidence behind the mapping; it does not perform harmonization coding.

<!-- NOTE: `gld_label_protection` is a companion skill in the broader GLD agent repo, not this directory. -->
Use `gld_label_protection` when editing do-files so standard GLD labels are not rewritten.

Secondary activity is not optional when the raw data contain it. The report must say whether secondary-job information exists and which secondary GLD variables it can support, especially `empstat_2` and `ocusec_2`.

Terms used here:
- **Microdata / raw data**: the record-level survey file in the `_M` folder, before any GLD harmonization.
- **Retained**: present in the questionnaire AND kept in the raw delivered data.

## Bundled resources

- `assets/employment_status_sector_section_template.md` — the section skeleton (secondary-activity, employment-status, and sector tables) to copy and fill. Do not invent a different table format.
- `references/sources.md` — GLD data dictionary and Labor module links, plus the `empstat`/`ocusec` label values.

## Placement

Add the section after the last preceding section present in the report. The canonical section order and the heading-to-skill map are owned by `gld-full-survey-report`; defer to it rather than hardcoding a neighboring section here.

Use the top-level heading `# Employment status and sector`, then exactly: `## Secondary activity information`, `## Employment status`, `## Sector of activity`.

## Required evidence

Use questionnaire and raw data together. Collect: the raw main-job employment-status variable; the raw secondary-job employment-status variable if present; the raw main-job sector/ownership variable; the raw secondary-job sector/ownership variable if present; the raw secondary-job trigger or routing variable if present; raw secondary-job industry/occupation/hours/earnings variables if present (so later sections know whether secondary counterparts should be coded); raw variable labels and value labels; questionnaire wording for the employment-status and sector/ownership questions if available; universe restrictions (e.g. employed only, or secondary-job holders only); and do-file coding as a comparison/check only.

All counts are unweighted unless the user explicitly asks otherwise.

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original and add a separate English translation. In mapping tables, place the English-translation column immediately after the original raw-label column — the only permitted extra column.

## Judgment

**Secondary activity.** Open with a short paragraph on whether the dataset has a secondary-job module, a secondary-job trigger, and which details are available. In the secondary-activity table include rows for the trigger, `empstat_2`, `ocusec_2`, secondary industry/occupation, secondary hours, and secondary earnings when present or explicitly absent. If secondary employment exists but a detail is absent, set the coding implication to `Leave missing`; if present, name the downstream GLD variable to code.

**Employment status.** Open with a paragraph naming which raw variable(s) map to `empstat` and `empstat_2`, whether the mapping is main job / secondary job / both, who is asked the question based on questionnaire routing and observed data, and whether any categories are corrected using another variable (e.g. local-unit employee count or incorporation status). Then fill the mapping table: include one row for each observed raw value-label category that is used, excluded, set to missing, or left unresolved in the `empstat` construction. If multiple variables are used to construct `empstat` or `empstat_2`, break down the raw categories for each source variable. If main and secondary jobs use separate raw variables with the same labels, include both variable names or state in the paragraph that the secondary variable follows the same mapping and supports `empstat_2`; use raw value-label wording (translated if needed); map to GLD `empstat` labels (not just numbers unless the user asks for numeric-only); state any condition/correction in the mapping cell; and say so explicitly when a category is set to missing or unresolved.

**Sector of activity.** Open with a paragraph naming which raw variable(s) map to `ocusec` and `ocusec_2`, whether the mapping is main job / secondary job / both, who is asked the question based on questionnaire routing and observed data, whether the questionnaire or value label distinguishes public / private / state-owned / NGO / international organization / foreign embassy / other ownership, and whether public and state-owned are distinguishable or combined. Then fill the mapping table on the same rules as `empstat`; if multiple variables are used to construct `ocusec` or `ocusec_2`, break down the raw categories for each source variable. If categories such as NGO, foreign embassy, or international organization are grouped with private, say so.

GLD `empstat`: `1 Paid employee`, `2 Non-paid employee`, `3 Employer`, `4 Self-employed`, `5 Other, workers not classifiable by status`. GLD `ocusec`: `1 Public Sector, Central Government, Army`, `2 Private, NGO`, `3 State owned`, `4 Public or State-owned, but cannot distinguish`.

## Validation

Before finalizing, confirm: all raw status and sector variables used for `empstat` and `ocusec` are listed or described; secondary-activity information is summarized, including whether `empstat_2` and `ocusec_2` can be coded; main-job and secondary-job variables are both considered when present; raw labels are shown, not only raw codes; raw labels are cross-checked against the questionnaire and, if value labels look inconsistent with the variable meaning, questionnaire/codebook labels are used and the inconsistency is noted; the universe is explicit, meaning the report states which respondents are asked the question and can have nonmissing values (for example, employed respondents only, wage employees only, employers/self-employed only, or secondary-job holders only) based on questionnaire routing and observed data; corrections or conditional recodes are visible in the mapping table; and standard GLD labels are preserved.
