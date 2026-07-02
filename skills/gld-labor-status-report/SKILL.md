---
name: gld-labor-status-report
description: Use when adding or recreating the labor-status section of a GLD intake/report Markdown file. Produces minimum labor age, employment building blocks, and unemployment logic using questionnaire flow, raw data counts, and GLD labor-status conventions.
---

# GLD Labor Status Report

Create a human-readable labor-status section for a GLD survey report. This skill is for the report note, not for writing the harmonization code. It summarizes whether the labor-status construction is understandable, internally additive, and aligned with the questionnaire logic.

Use alongside:
- `gld-employment-blocks` for questionnaire skip-pattern logic and additive employment blocks.
- `gld_labor_status` for GLD `lstatus`, temporary absence, future starters, and ILO/ICLS interpretation.

Terms used here:
- **Microdata / raw data**: the record-level survey file in the `_M` folder, one row per person or household, before any GLD harmonization.
- **Questionnaire**: the survey instrument; its routing/skip patterns define the labor-module universe and the order of the employment blocks.
- **Retained**: present in the questionnaire and kept in the raw dataset.
- **Justified (fallback)**: backed by documented evidence (reconstruct -> cross-tab -> off-diagonal review), not convenience.
- **Future starter**: a person not employed in the reference period who has already found a job or arranged a business start for a future date and is tested under the survey's unemployment route.

## Bundled resources

- `assets/labor_status_section_template.md` — the section skeleton to copy and fill, including the optional summary-comparison and mismatch-review tables. Do not invent a different table format.
- `references/sources.md` — GLD Manual `Labor.md` + data dictionary, and the ILO/ICLS concept sources.

## Placement

Add the section after the last preceding section present in the report. The canonical section order and the heading-to-skill map are owned by `gld-full-survey-report`; defer to it rather than hardcoding a neighboring section here.

Use the top-level heading `# Labor status`, then these subsections unless the user asks otherwise: `## Minimum labor age`, `## Employment`, `## Unemployment`. Do not add a not-in-labor-force subsection by default; not in labor force is the residual group after employment and unemployment unless the user explicitly asks to inspect `nlfreason` or potential labor force.

## Required evidence

Use the actual survey materials and raw data — do not rely only on the do-file. Collect: the questionnaire labor-module universe and age range; the first labor-screening question observed in raw data; the raw age variable; employment screening questions and skip patterns; market-orientation questions for own-use agriculture/fishing/livestock/household production if present; temporary-absence questions, reasons, expected duration/return, and pay/job-attachment tests; job-search questions and reference period; future-starter questions if present; the availability question and timing; any survey-derived labor-status or unemployment variables already present in the raw dataset (as comparison variables only unless a fallback is justified); and the do-file `lstatus` logic as a comparison/check only.

All counts are unweighted unless the user explicitly asks for weighted counts.

If raw categories, value labels, questionnaire wording, skip-pattern labels, or codebook labels are not in English, preserve the original and add a separate English translation. In tables, place the English-translation column immediately after the original questionnaire-logic/raw-meaning/raw-label column — the only permitted extra column.

## Judgment: reconstruct first, then compare

Build employment from questionnaire routing into the main-job, job-count, occupation, or equivalent employed branch. Make the blocks mutually exclusive, order them by questionnaire flow, count each block, and include a total row equal to the sum of the blocks. If own-use production is asked, describe whether it is counted or excluded; if market orientation is asked, state sale versus own/family use; treat temporary absence by the questionnaire route and job-attachment tests, not by assumption. Do not replace the employment table with a tabulation of a raw summary labor-status variable.

Describe unemployment from the non-employed route. The default ILO comparison is: not employed + looking for work or future starter + available to work, using the survey's own reference periods (the job-search period; the availability window in which the person is or was available, e.g. the past four weeks or the next two weeks; and the future-starter expected start). If the survey is consistent with the ILO-style rule, say so briefly; if not, flag the difference and give counts. Keep the future-starter row even if it is zero. If future starters cannot be reconstructed because raw variables are not retained, say so; a retained derived unemployment indicator may be used to infer future starters only if the note states that explicitly.

<!-- NOTE (preserved logic): the summary-variable guardrail below is harmonization decision logic (reconstruct -> fallback). Preserve exactly; do not alter the decision tree. -->

If the raw data include a summary labor or activity-status variable (such as `CONDACT`), do not use it as the primary construction. First reconstruct the employed and unemployed buckets from the questionnaire route and retained raw variables:
- constructed employed: any reconstructed employment block is true
- constructed unemployed: not constructed employed, meets the reconstructed unemployment route
- constructed residual/not in labor force: labor-module eligible, not constructed employed, not constructed unemployed
- constructed missing/unclear: questionnaire route cannot be evaluated from retained variables

Use the summary variable only as a diagnostic comparison against the reconstructed buckets, or as a fallback when the route cannot be reconstructed from retained raw variables, or when documented edge cases cannot be reconstructed without the official derived status. The comparison is mandatory whenever a summary variable is retained: fill the summary-comparison and mismatch-review tables in the asset template. Treat diagonal cells as agreement and off-diagonal cells as audit groups that need explanation before deciding whether the summary variable, the reconstruction, or both need adjustment. Do not label a summary category as wrong only because it differs from the reconstructed rule. The reconstruction and comparison may be expressed as pseudo-code — define each employment block, set a combined any-employment indicator, derive the unemployment route, then cross-tab that against the summary or raw `ilo_lstatus` variable — and need not be written in Stata.

If recommending a fallback to the summary variable, the report must state: which questionnaire-route variables are missing or insufficient; the strict reconstructed rule and count; the summary-variable rule and count; the full cross-tab; the mismatch count, affected groups, and raw-response patterns behind each off-diagonal cell; why the fallback is necessary; and the exact code-ready rule and any correction. If route variables are retained and the additive blocks reconcile, use the reconstructed buckets. If the route cannot be reconstructed and fallback is not justified, mark the labor-status rule as `hold`.

## Validation

Before finalizing, confirm: minimum labor age matches the questionnaire or the mismatch is flagged; employment blocks are mutually exclusive; the employment total equals the sum of component rows; own-use / mainly-own-consumption production is addressed if asked; unemployment is counted only after employment is excluded; the future-starter row is present even if zero; the availability row uses the correct raw availability variable; derived unemployment is used only when retained raw variables cannot reconstruct the route; any use of a raw summary labor-status variable is supported by the cross-tab and off-diagonal review above; and the final unemployed count is explained if it differs from a strict search-and-availability reconstruction.

## Example: GEO 2023 LFS labor section

<!-- NOTE: survey-specific prose retained ONLY as a labelled example. The general rules above are survey-agnostic; this block illustrates the shape of one filled-in answer and must not be treated as a default for other surveys. -->

For GEO 2023 LFS the labor section used: minimum labor age 15; first labor question `A1`; market-oriented family agricultural/fishery production from `A1_5` and `A1_6`; work, business, and unpaid household help from `A2`, `A3`, `A4`; temporary absence from `A6`, `A7`, `A8`, `A9`; own/family-use agricultural production as an additional exclusion check; looking for work from `G3` search-method variables; availability from the raw variable that identifies availability to work; and future starters inferred from the raw variable `Unemployed` because the future-starter questionnaire questions were not kept in the raw data. For other surveys, replace these example raw names with that survey's own variables and reconstruct the blocks from that survey's own questionnaire.
