---
name: gld-education-report
description: Use when adding or recreating the education section of a GLD intake/report Markdown file. Produces country education-system context, education age evidence, and a raw education-category to `educat7` mapping table, including cases where attendees and non-attendees use separate raw education variables.
---

# GLD Education Report

Create a concise, human-readable education section for a GLD survey report. This skill documents the evidence behind the education mapping; it does not perform harmonization coding. Use `gld-education-levels` when deciding how to code `educat7`.

Map `educat7` first: it is the variable this section constructs. `educat5` and `educat4` are downstream GLD variables given by `educat7`, so do not propose separate survey-specific mappings for them.

Terms used here:
- **Microdata / raw data**: the record-level survey file as delivered, before any GLD harmonization.
- **Derived variable**: created by combining two or more directly observable variables (e.g. education grade + year-in-grade -> detailed attainment).
- **Retained**: present in the questionnaire AND kept in the raw delivered data.

## Bundled resources

- `assets/education_section_template.md` — the section skeleton (education-system paragraph, education-age paragraph, and the `educat7` mapping table) to copy and fill. Do not invent a different table format.
- `references/sources.md` — GLD Manual `Education.md` and data dictionary links, the `educat7` label values, and country-background guidance.

## Placement

Add the section after the last preceding section present in the report. The canonical section order and the heading-to-skill map are owned by `gld-full-survey-report`; defer to it rather than hardcoding a neighboring section here.

Use the top-level heading `# Education`, then exactly: `## Education system`, `## Education age`, `## Education information in the [country - year] dataset` (replace `[country - year]` with the actual country and year, e.g. `Mongolia 2023`).

## Required evidence

Use questionnaire and raw data together. Collect: country education-system context from a credible source (official report, questionnaire, national education documentation, UNESCO/UIS, or Wikipedia when sufficient); the questionnaire universe for education questions; the raw age variable; the minimum age with nonmissing education information; all raw variables that contribute to highest educational attainment; value labels for each raw education variable; the exact wording of the attainment question (especially whether it asks highest completed, highest attended, current level, or diploma/credential); the full ordered list of education categories before mapping any individual category; whether the raw variable is asked of everyone / only current attendees / only non-attendees / another subgroup; school-attendance variables if they determine which education variable applies; and do-file education coding as a comparison/check only.

All counts are unweighted unless the user explicitly asks otherwise. If country education-system context is looked up online, cite the source in the report.

If raw categories, value labels, questionnaire wording, or codebook labels are not in English, preserve the original and add a separate English translation. In mapping tables, place the English-translation column immediately after the original raw-label column — the only permitted extra column.

## Judgment

**Education system.** Open with a short country-context paragraph (broad structure around the survey year; which levels correspond roughly to primary, lower/secondary, upper/high school, vocational/post-secondary, tertiary; any national naming convention that affects mapping such as `secondary` vs `high school`; and whether the source is country-specific and relevant for the survey year). Use this to interpret the raw ladder, not to override the questionnaire or raw data. Wikipedia is acceptable for background when official sources are not readily available, but the mapping must still be grounded in the questionnaire wording and raw response options.

**Education age.** State the minimum education age in the questionnaire, the minimum observed age with nonmissing education in the raw data, whether they agree, and counts of any below-age education records or age-eligible people with missing education. If the questionnaire states no minimum age, say so and use the raw minimum observed age as data evidence, not as a questionnaire rule.

**Dataset mapping.** Open with a paragraph naming which raw variable(s) capture highest educational attainment, whether attainment is asked for all respondents / only attendees / only non-attendees / through separate attendee and non-attendee variables, how separate variables are combined, any important sources not to ignore (completed grade, current grade, highest diploma, literacy, attendance), and what the full raw education ladder implies. Then fill the `educat7` mapping table: one row per raw category used to construct `educat7`; if two raw variables are needed, include both names across their respective rows; use raw value-label wording (translated if needed); map to GLD `educat7` labels (not just numbers unless the user asks for numeric-only); write `Missing / unresolved` and explain briefly where a category cannot be mapped cleanly; and do not collapse raw categories unless they are literally the same label and mapping.

GLD `educat7`: `1 No education`, `2 Primary incomplete`, `3 Primary complete`, `4 Secondary incomplete`, `5 Secondary complete`, `6 Higher than secondary but not university`, `7 University incomplete or complete`.

## Full-ladder mapping rule

<!-- NOTE (preserved logic): this is harmonization mapping logic (how raw ladder categories map onto educat7). Preserve exactly; do not alter the mapping heuristics. -->

Do not map each raw category independently. First inspect the complete ordered response scale and decide what kind of ladder the survey uses. If the raw categories are broad completed levels (for example: None, Primary, Secondary, High school, Technical vocational, Specialized secondary, Undergraduate, Postgraduate, Master, Doctor), the source is not separately identifying primary incomplete versus primary complete. In that setting:
- `Primary` usually maps to `Primary complete`
- `Secondary` usually maps to `Secondary incomplete` or lower secondary
- `High school` usually maps to `Secondary complete` or upper secondary
- post-secondary vocational or specialized secondary usually maps to `Higher than secondary but not university`
- tertiary categories map to `University incomplete or complete`

Use `Primary incomplete` only when the full response set or another raw variable explicitly supports that distinction, such as an incomplete-primary label, a completed grade below the primary-completion grade, or current attendance without completion.

## Validation

Before finalizing, confirm: all raw education variables used for `educat7` are listed; attendees and non-attendees are both accounted for if they have separate education questions; country education-system context is briefly stated before the mapping table; the education-age statement uses questionnaire evidence when available; the raw minimum age with nonmissing education is checked from the data; the full ordered raw education ladder is inspected before assigning any category; every raw category has an `educat7` mapping or an explicit unresolved/missing note; the mapping table uses raw labels, not only codes; broad completed-level labels are not mapped mechanically to incomplete categories; and the section does not propose survey-specific mappings for `educat5` or `educat4`.
