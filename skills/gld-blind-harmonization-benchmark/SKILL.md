---
name: gld-blind-harmonization-benchmark
description: Use when testing Agentic AI GLD harmonization by recreating a survey report or harmonization do-file without looking at the current harmonized do-file, then comparing afterward to identify skill gaps, report gaps, and current-code issues.
---

# GLD Blind Harmonization Benchmark

Use this skill for model-improvement exercises where the agent must recreate a GLD report and/or do-file from raw evidence before seeing the existing harmonized answer.

This is not the normal production workflow. Its purpose is to test whether the current skill stack can reproduce or improve an existing harmonization without answer leakage.

## Non-Negotiable Blind Boundary

During the blind phase, do not open, read, search, summarize, tabulate, or quote:

- Current harmonized do-files in `Programs/`.
- Current harmonized datasets in `Data/Harmonized/`.
- Quality-check outputs derived from the current harmonized dataset.
- Current issue notes, CSD text, or comparison notes that reveal the existing harmonized coding choices.
- Prior agent notes that summarize the existing harmonized do-file for the same survey-year.

Allowed blind-phase sources:

- Raw data and raw-data metadata profiles.
- Questionnaires, codebooks, technical documentation, official reports, and sampling notes.
- GLD dictionary, manual, template, and standard helper files.
- Crosswalk helper files, classification checks, and official classification documentation.
- Prior-year harmonizations only if the exercise explicitly allows an inherit/recycle benchmark. If not explicitly allowed, quarantine prior-year harmonized code too.

If the boundary is accidentally broken, stop and record the contamination in the Work note. Do not describe the output as blind.

## Workflow

1. Define benchmark scope.
   - Record country, year, survey, whether this is scratch or recycle/inherit, and which prior-year materials are allowed.
   - Record where blind outputs will be saved. Prefer the survey `Work/` folder.

2. Create the blind report.
   - Use only allowed sources.
   - Apply the relevant report skills for variable availability, weights and observations, labor status, employment status and sector, wage, migration, education, classifications, and subnational representativeness.
   - Save as `Work/{ISO3}_{YEAR}_blind_report.md` unless the user asks to overwrite a report.

3. Create the blind draft do-file.
   - Use the blind report, GLD do-file template, and relevant coding skills.
   - Save as `Work/{ISO3}_{YEAR}_blind_draft.do` or another clearly marked scratch file.
   - Save the blind output dataset to `Work/`, not the production harmonized data folder.
   - Add a header comment stating that the file was drafted before opening the current harmonized do-file.

4. Run the blind draft.
   - Run the do-file in Stata.
   - Save logs in `Work/`.
   - Fix only errors that can be resolved from allowed blind-phase evidence.

5. Unlock the current version only after the blind output exists.
   - Open the current harmonized do-file and harmonized output only after the blind draft has been created and run.
   - Compare variable construction, nonmissing counts, distributions, labels, and key derived variables.

6. Classify differences.
   - `current better`: existing harmonization follows stronger evidence or GLD convention.
   - `blind better`: blind draft follows raw evidence or GLD convention more cleanly.
   - `skill gap`: the report or code skill missed a rule that should be generalized.
   - `report gap`: the blind report lacked evidence needed for correct coding.
   - `judgment difference`: both choices are defensible and need human sign-off.
   - `source ambiguity`: raw data or documentation is insufficient.

7. Refine the system.
   - Update skills when the issue is generalizable.
   - Update the report template or report section when evidence was missing.
   - Recommend current do-file changes only when the blind result is better and evidence supports the change.

## Required Outputs

Keep these in the survey `Work/` folder:

- Blind report.
- Blind draft do-file.
- Blind draft run log.
- Blind output dataset.
- Comparison note.

Use this comparison table in the note:

| Block/variable | Blind result | Current result | Difference | Classification | Recommended action |
|---|---|---|---|---|---|

## Production Guardrail

Do not open a pull request from a blind draft by default. A blind draft becomes production work only after the user explicitly asks to convert the benchmark findings into production code changes.
