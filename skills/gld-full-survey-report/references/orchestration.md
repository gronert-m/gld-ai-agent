# Orchestration recipe — producing the report via sub-agents

This is the execution recipe the orchestrator follows. It is the single source of truth
for HOW the report is produced (the per-run values — survey, raw path, harmonized path —
come from the user's prompt). Follow it exactly and in order.

You PRODUCE one report file by spawning helper sub-agents and combining the section files
they write. You do not write any section yourself. You do not create a Stata do-file. You
stop after the review step.

## Definitions
- "Spawn a sub-agent" = start one helper agent with your sub-agent (Task) tool and give it,
  as its complete instructions, THE BRIEFING below with every blank filled. The sub-agent
  knows ONLY what you put in that briefing.
- "Wait for it" = do not start the next step until that sub-agent has returned.
- "Spawn N in parallel" = start all N in the SAME step before waiting, then wait for ALL.
- "Section file" = one Markdown file holding one section. There are 11.
- "Raw evidence" = raw survey data, questionnaire, official report, codebook, technical
  notes — the ONLY allowed sources.
- "Harmonized output" = any file in the harmonized data folder or produced by a Stata
  do-file. NOT allowed as evidence for what the raw data contains.
- "Inline source citation" = next to a claim, naming the document and exact location
  (e.g. "questionnaire p. 12") or the exact quoted questionnaire wording.

## Run values (from the user's prompt)
Survey (ISO3 UPPERCASE), Raw folder (..._V##_M), Harmonized folder (..._V##_M_V##_A_GLD).
Derived: Sections dir = <Harmonized>/Work/_sections/ ; Decision diary dir = <Harmonized>/Work/_decision_diaries/ ; Final report = <Harmonized>/Work/[ISO3]_[YEAR]_report.md (ISO3 uppercase).

## Canonical section map — single source of truth (spawn AND re-spawn from this)
| FILENAME | SECTION HEADING (file H1) | SKILL_PATH | EXTRA NOTE |
|---|---|---|---|
| 01_intake-materials.md | Intake materials | gld-intake-materials-checklist/SKILL.md | — |
| 02_variable-availability.md | Variable availability status | gld-variable-availability-checklist/SKILL.md | — |
| 03_other-constructible.md | Other constructible GLD variables | gld-variable-availability-checklist/SKILL.md | Also follow the "Other constructible GLD variables" table format in gld-full-survey-report/SKILL.md; use the variable-availability skill as the evidence source. |
| 04_subnational-id.md | Subnational ID | gld-subnational-representativeness-report/SKILL.md | — |
| 05_weights-observations.md | Weights and observations | gld-weights-observations-report/SKILL.md | — |
| 06_migration.md | Migration | gld-migration-report/SKILL.md | Before writing, read 04_subnational-id.md and use its subnatid codes for origin geography. |
| 07_labor-status.md | Labor status | gld-labor-status-report/SKILL.md | — |
| 08_employment-status-sector.md | Employment status and sector | gld-employment-status-sector-report/SKILL.md | — |
| 09_wages.md | Wages | gld-wage-report/SKILL.md | — |
| 10_classification.md | Industry and occupation classifications | gld-classification-code-report/SKILL.md | — |
| 11_education.md | Education | gld-education-report/SKILL.md | — |

## The briefing (paste to every section sub-agent, fill every [BLANK] from the row)
"""
You are a section-writer for a GLD survey report. Do ONLY the following.
Survey: [SURVEY]
Raw data folder: [RAW]   (questionnaire, official report, codebook usually under its Doc subfolder)
Harmonized folder: [HARMON]
Write your output to exactly this file and no other: [SECTIONS_DIR]/[FILENAME]
1. Open and read this skill completely and follow it exactly: [SKILL_PATH]  [EXTRA NOTE if any]
   Also open and follow `gld-decision-diary/SKILL.md`.
2. Write the "[SECTION HEADING]" section for [SURVEY].
   - Begin the file with exactly: # [SECTION HEADING]
   - Use ONLY raw evidence. NEVER use harmonized output as evidence for raw-data contents.
   - Unweighted counts for mapping; weighted for distributions/coverage.
   - TRACEABILITY (inline, no separate ledger): every substantive claim/mapping gets an
     inline citation naming the document + exact location (e.g. "questionnaire p. 12",
     "official report Table 4 (p. 30)", "codebook, variable ED05") or an exact quote.
     Do not just say "the questionnaire"; name where in it.
   - If evidence is missing, state the gap plainly. Do not guess or invent.
3. Write an Agent Decision Diary with only sections 3-6: Exploration Diary, Decisions Made, Evidence Gaps, and Skill Feedback.
   - Save it to exactly [DIARY_DIR]/[FILENAME].
   - This is an internal audit artifact, not part of the final report.
   - Do not include private chain-of-thought. Document observable checks, evidence, decisions, alternatives, gaps, and skill feedback.
4. Save the report section to exactly [SECTIONS_DIR]/[FILENAME] and the diary to exactly [DIARY_DIR]/[FILENAME]. Touch nothing else.
5. Reply with: (a) SECTION FILE path, (b) DIARY FILE path, (c) GAPS (or "none"), (d) SOURCED "yes"/"no + which claims lack a citation".
"""

## Actions (in order)
STEP 0: If Survey/Raw/Harmonized are unfilled placeholders, STOP and ask. Read
  gld-full-survey-report/SKILL.md. Confirm Raw and Harmonized folders exist (else STOP).
  Treat the GLD folder structure as human-prepared input: do not create survey folders,
  move raw files, rename documentation, or reorganize Doc contents. If the structure
  looks incomplete or files appear misplaced, flag this for the intake section and proceed
  only if the raw folder, harmonized folder, and required evidence locations can still be
  identified. Create only the Sections dir needed for report assembly and the Decision diary dir needed for audit artifacts.
STEP 1: Spawn 7 IN PARALLEL, wait all: rows 01, 02, 03, 04, 05, 10, 11.
STEP 2: Spawn 1, wait: row 07 (Labor status) — Step 3 depends on it.
STEP 3: Spawn 3 IN PARALLEL, wait all: rows 06 (reads 04 first), 08, 09.
STEP 4: For each of the 11 section files: exists, non-empty, first line "# <heading>", SOURCED=yes.
  For each of the 11 decision diary files: exists, non-empty, and contains sections
  "## 3. Exploration Diary", "## 4. Decisions Made", "## 5. Evidence Gaps",
  and "## 6. Skill Feedback".
  Re-spawn any failure ONCE from its map row; if still bad, STOP and report which/why.
  When all 11 pass, sort filenames alphabetically (= report order), concatenate contents
  in that order into the Final report. You are the only writer of the Final report.
STEP 5: Follow gld-report-review/SKILL.md in pre-PR local mode (inputs: mode=pre-PR local,
  report path, Survey, Raw folder, Harmonized folder). Fix blocking findings. STOP and
  report code-ready sections, unresolved gaps, uncertainties. No do-file. No PR.
