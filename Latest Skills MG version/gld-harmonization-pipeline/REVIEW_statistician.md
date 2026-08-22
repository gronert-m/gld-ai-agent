# Survey statistician's review: real-world messiness in NSO survey documentation

**Reviewer stance:** thirty years of opening folders sent by national statistical offices and trying to turn what is in them into a harmonised labour force dataset. I have read `document_taxonomy.yaml`, `gffs_folder_schema.yaml`, `Doc_Folder_Naming_Convention.md`, `ai_classifier_output.schema.json`, `extraction_segment.yaml`, `Codes/extract_embedded_docs.py`, the workplan, and the revised Phase 1 live-classifier plan.

## Bottom line up front

The deterministic half of this design is genuinely good. Never overwrite, copy-verify-remove, block the batch on anything that could destroy a file, a frozen schema that halts on a stray field: that is the right safety model and I would not touch it.

The classification half rests on an assumption that is false for most of the folders I have opened. It assumes **one file equals one document equals one type equals one folder**. In real NSO documentation, the single most common object is a compound file: a report with the questionnaire in the annex, a methodology note with sampling and weighting and the coding rules in it, a questionnaire pack with four instruments stapled together. The design has exactly one lever for this, the blocking flag `file_bundles_multiple_documents`, which routes the file to a human and stops there. That lever is both too blunt (it will fire on a large share of files and defeat the aim of aggressive auto-filing) and structurally unreliable (the Phase 1 page policy of "first five pages plus the last page" means the model will usually not see the annex that would make it fire).

Three concrete defects I would fix before anything else, because they are code-level, not judgement-level:

1. **The taxonomy cannot file a document into `Questionnaires` unless it is literally a questionnaire.** The workplan's own draft taxonomy (section 7.1) had five Questionnaires types. The implemented taxonomy has one. The only escape hatch that permits auto-filing, `other`, has `destination: Technical` hard-coded. So a data layout, a skip-logic diagram, or a show card, all of which `Doc_Folder_Naming_Convention.md` explicitly names as `Questionnaires` files (it gives `ETH_2022_LFS_DataLayout.xlsx` and `ETH_2022_LFS_SkipLogic.pdf` as examples), cannot be produced by this pipeline at all. They will be filed to `Technical` as `Other-01`. The tool contradicts its own naming convention.

2. **Nothing checks that the document belongs to the year on the folder.** `survey_identifier` is echoed from the folder and the model is forbidden to change it. A 2019 questionnaire dropped into the 2024 folder comes out as `GEO_2024_LFS_Q-Main.pdf`, with `certainty: sure`, and looks authoritative forever. There is no field in the schema for the document's own stated year and no blocking condition for a mismatch.

3. **The extractor's "extract only when the type is missing" rule is keyed on type alone.** In `extract_embedded_docs.py`, `if seg.type_code in standalone_types: skip`. Questionnaires come in modules. The presence of any standalone questionnaire suppresses extraction of every other module. In the real GEO 2024 folder, where a main and a demographic questionnaire already exist, an embedded income module in the annual report would be silently skipped.

Everything below expands on this. Part A is the composition cases. Part B answers the five design questions. Part C ranks. Part D is the go-live list.

---

# Part A. The composition cases

For each: what it looks like, what the current design does, what goes wrong, what I recommend.

## A1. Annual/statistical report with the questionnaire in an annex

**In practice.** The most common single object in an NSO folder. A 120-page "Labour Force Survey 2024" report: chapters of results, then Annex A methodology, Annex B the questionnaire in full, Annex C the ISIC code list used. Very often this is the *only* copy of the instrument the NSO ever published. Georgia, Armenia, Ethiopia, Ghana, Nepal, Vietnam: I have seen this pattern in all of them.

**Current design.** The model sees pages 1 to 5 and the last page. Pages 1 to 5 are a cover, a foreword by the Director General, a table of contents, a list of tables. The last page is a back cover or a contact address. Nothing in that window says "questionnaire". The model returns `type_code: annual_report`, `destination: Technical`, `certainty: sure`, no blocking flag. The file is auto-filed as `GEO_2024_LFS_AR-Main.pdf`.

**What goes wrong.** The most damaging outcome in this whole review. `Doc/Questionnaires` ends up empty. A harmonizer opens the folder, sees no instrument, and concludes the NSO did not supply one. They then either stop and email (weeks of delay) or guess the question wording and reference period from the variable labels. Guessing the reference period or the ILO activity threshold produces a wrong `lstatus` and `empstat` universe for an entire country-year. Nobody catches it because there is no error, only a plausible number.

**Recommendation.** Two things. (a) Always read the table of contents and the PDF bookmark outline, not just the first five pages. `pypdf` exposes `reader.outline` deterministically and for free; a ToC page and a bookmark tree are the cheapest and strongest bundling signal that exists, and the current page policy throws both away. (b) Add a `contains[]` content map to the classifier output, with page ranges, so the answer is `type=annual_report, contains=[{questionnaire, 88-140}, {methodology, 72-80}, {industry_classification_isic, 141-150}]`. That single change converts this from a silent loss into a recorded fact.

## A2. Methodology report that is really four documents

**In practice.** "LFS 2024: Methodology and Concepts". Chapter 1 concepts and definitions (ICLS-19 employment, unemployment, potential labour force). Chapter 2 sample design and frame. Chapter 3 weighting and calibration. Chapter 4 questionnaire design rationale and reference periods. Chapter 5 estimation and sampling errors. Annex: the coding index.

**Current design.** `methodology` and `sampling` are separate taxonomy types with `Methodology-` and `Sampling-` prefixes and both go to `Technical`. The model must pick one. If both fit equally the instruction is to return `unknown`, which routes to a human. So either it picks `methodology` and calls itself sure (losing the fact that this is where the sample design lives), or it declares a tie and dumps a perfectly classifiable document on a reviewer.

**What goes wrong.** Mostly cost, not damage. The file is in `Technical` either way. But the harmonizer's real question is never "which of these two prefixes". It is "where is the weighting formula" and "which ICLS standard is this survey on". Filed under either prefix, that is invisible until someone reads 80 pages.

**Recommendation.** Primary type `methodology` with `contains=[sampling, concepts_definitions, weighting]`. Do not force a tie into `unknown` when both candidates share a destination and neither choice can hurt. Add a rule: a tie between two types with the same destination and no downstream consequence resolves to the first listed type with `certainty: sure` and the alternative recorded, rather than to `unknown`. This is one of the few places where I would make the tool *less* cautious, because the caution buys nothing.

## A3. A single PDF that is four quarterly bulletins concatenated

**In practice.** The NSO sends `LFS_2024_bulletins.pdf`, 60 pages, being Q1, Q2, Q3 and Q4 press bulletins one after another. Or a "quarterly report" that is actually the Q4 bulletin with a cumulative annual section bolted on the front.

**Current design.** The model sees page 1 (the Q1 cover). It reads "Quarter 1 2024", returns `quarterly_report`, descriptor `Q1`, `certainty: sure`. Filed as `GEO_2024_LFS_QR-Q1.pdf`.

**What goes wrong.** The filename actively lies. Someone looking for Q3 data will not open a file called `QR-Q1`. This is a mis-file, not a loss, and the consequence is cosmetic for harmonization (nobody harmonizes from a bulletin) but it is exactly the kind of confident-wrong the design claims to bound. It also shows the fragility of a descriptor derived from page 1 alone.

**Recommendation.** Accept a small imperfection here, but fix the descriptor. When `contains[]` shows more than one segment of the *same* type, the descriptor should become a range or a neutral label (`Q1-Q4`, or `All`), and the file should stay `quarterly_report`. Do not split concatenated bulletins; nobody needs them separately. This is the clearest case in the whole review where "accept the imperfection" is the right answer, provided the descriptor is not falsely specific.

## A4. The questionnaire pack

**In practice.** One PDF: cover sheet and household roster, then the individual module, then a migration module, then the show cards, then eight pages of interviewer instructions. Often scanned. Often 200 pages because the same instrument is repeated in two languages.

**Current design.** `questionnaire`, descriptor `Main`, `certainty: sure`, filed to `Questionnaires`. Which is not wrong.

**What goes wrong.** Not much, and this is worth saying plainly: a questionnaire pack kept as one file is *fine*. The workplan even says so ("Do not enumerate all modules contained in a single questionnaire", section 14.2). The risk is the opposite one: an over-eager model raises `file_bundles_multiple_documents` because it correctly sees several documents, and a reviewer then splits an instrument that should have stayed whole. The second risk is the show cards and the interviewer instructions: if they are the *only* copy, they are now buried inside a file named `Q-Main`.

**Recommendation.** Explicit rule in the prompt: modules of one instrument, plus its show cards and its own instructions, are one questionnaire and must not raise the bundling flag. Record them in `contains[]` and stop. Never extract a module from an instrument pack unless a human asks.

## A5. Codebook that doubles as a data layout

**In practice.** An Excel file with columns: variable name, position, width, format, label, value codes, value labels, universe. That is a codebook and a record layout in the same object. This is the normal form of a codebook, not an edge case, especially for older fixed-width ASCII deliveries.

**Current design.** This is a designed-in trap. `codebook.exclude_when` says "It maps questionnaire items to variables, rather than describing the final variables and their values." A file that does both satisfies `include_when` and `exclude_when` at once. Two types fit equally, so the instruction is `unknown`, which is `auto_file: never` and blocking condition `classified_unknown`. Except that `data_layout` is not in the schema enum, so the "other type" the model would tie against does not exist. The realistic outcome is `codebook`, `certainty: sure`, filed to `Technical`.

**What goes wrong.** The GFFS rules say a variable-mapping document belongs in `Questionnaires`. The tool will put every one of them in `Technical`. That is a systematic destination error affecting a document type that appears in most folders, and it is a moderately costly one because the harmonizer looks in `Questionnaires` for the question-to-variable bridge.

**Recommendation.** Restore `data_layout` (prefix `DataLayout-`, destination `Questionnaires`) from the workplan. Merge `variable_map` into it; the workplan itself asks whether they are distinguishable and my answer is no, they are not, do not try. Then make the boundary a **primary-purpose** rule that a model can actually apply: if the document is organised by *variable* and its purpose is to read the data file, it is a `codebook` (Technical); if it is organised by *question* or carries record positions for reading a raw file, it is `data_layout` (Questionnaires); if it does both, prefer `data_layout` and set `contains=[codebook]`, because the Questionnaires side is where a harmonizer looks first and the cost of a false negative there is higher.

## A6. "Technical report" that is a results report with methodology appendices

**In practice.** Half the documents titled "Technical Report" in NSO folders are results publications. The other half are genuine methodology write-ups. The title tells you nothing.

**Current design.** `annual_report.default_when` says: no month or quarter named, treat as annual. So a document titled "LFS 2024 Technical Report" with no frequency word gets `AR-` and is called an annual report. There is no generic `report` type in the implemented taxonomy, even though the workplan's draft had one (`report`, prefix `Report-`).

**What goes wrong.** Mislabelled frequency. Cosmetic on its own. But it compounds: a five-yearly survey's single report, a one-off thematic report on youth employment, a sampling error study, an evaluation report, all get stamped `AR-`. Over a country's folder tree you end up with several files claiming to be *the* annual report of the same year, which then trips `duplicate_proposed_filename` and blocks the batch.

**Recommendation.** Add back `report` / `Report-` / Technical, and change the annual default from "assume annual" to "assume generic report unless the document itself says annual, or the survey is known to publish annually". Cheap, removes a systematic labelling error and a source of avoidable batch stops.

## A7. Multilingual: one file, two languages

**In practice.** A bilingual questionnaire where each page has the national language on the left and English on the right, or where the whole instrument is repeated back to back (pages 1 to 40 Georgian, 41 to 80 English). Ethiopia, Georgia, Armenia, most of francophone and lusophone Africa.

**Current design.** `language` is a single scalar with an enum of ten codes. The model must pick one or null. Deterministic code adds a suffix only when two otherwise equal files differ by language, which never triggers here because there is one file.

**What goes wrong.** Little damage, some loss of information. A back-to-back bilingual file may also trip `file_bundles_multiple_documents` if the model reads it as two documents, sending a perfectly good instrument to a reviewer.

**Recommendation.** Make `language` an array. Do not add a suffix when a single file carries several languages; record `languages: [ka, en]` in the audit. Add a prompt rule that the same instrument repeated in another language inside one file is one document, not a bundle.

## A8. Multilingual: parallel files per language

**In practice.** `Kitiba_LFS_EN.pdf` and `Kitiba_LFS_PT.pdf`, the same household questionnaire twice.

**Current design.** This is what the language suffix was designed for and it works, as long as the language is in the enum. The enum has ten codes: en, es, fr, ar, hi, bn, id, am, ka, hy. Portuguese, Russian, Vietnamese, Turkish, Thai, Swahili, Urdu, Nepali, Khmer, Chinese, Serbian, Mongolian and Sinhala are all absent, and `additionalProperties: false` means the model must return null.

**What goes wrong.** Two Portuguese/English files both resolve to `GEO_2024_LFS_Q-Household.pdf`, `duplicate_proposed_filename` fires, and that is a `block_batch`. The entire run stops because of a missing two-letter code. Safe, but it will happen on the first Brazil, Mozambique, Russia or Vietnam survey the tool sees.

**Recommendation.** Replace the closed enum with a validated ISO 639-1 pattern (`^[a-z]{2}$`) and keep `languages.yaml` as the suffix lookup with a documented fallback (uppercase the code). The enum buys almost nothing and costs a batch stop. This is a five-minute fix.

## A9. Draft versus final, v1 versus v2

**In practice.** `Questionnaire_draft_Feb2024.pdf` and `Questionnaire_final.pdf` in the same delivery. Or `Manual_v1.doc` and `Manual_v2.doc`. NSOs send what is on the shared drive, not what is curated.

**Current design.** There is no version field anywhere in the schema. The only differentiator available is the free-text `descriptor`, which the model invents. The descriptor rules (workplan section 13) explicitly discourage adding detail that is merely available. So both files get `Q-Main`, `duplicate_proposed_filename` fires, `block_batch`, whole run stops.

**What goes wrong.** Guaranteed batch halt on a very common situation, and the reviewer has no guidance on how to resolve it because the naming convention has no version token for Doc files (the `V##` token is for folders and data, not documents).

**Recommendation.** This is a genuine gap in GFFS, not just in the tool. Two options and I prefer the second. (a) Allow a `-Draft` / `-Final` descriptor suffix. (b) Better: add a `supersession` outcome. A draft instrument is not harmonization material; the harmonizer wants the instrument that was fielded. Let the model return `is_superseded_candidate: true` with evidence, and have deterministic code route both files to a human with the pair shown side by side rather than blocking the whole batch. A per-file route beats a batch stop for something this routine.

## A10. Scanned copy and digital copy of the same instrument

**In practice.** `Q_household.pdf` (born-digital, 900 KB) and `Q_household_scan.pdf` (image scan, 40 MB), identical content.

**Current design.** Identical classification, identical proposed name, `duplicate_proposed_filename`, `block_batch`. `readability_status` will differ (`machine_readable` vs `image_scan`) but nothing in the pipeline uses that difference to break the tie.

**What goes wrong.** Another avoidable batch stop, on a pair where the right answer is obvious to anyone: keep both, prefer the machine-readable one.

**Recommendation.** Cheap deterministic tiebreak: when two files of the same type, descriptor and language collide and their `readability_status` differs, append `-Scan` to the image one and file both. No model involvement needed. Turns a batch stop into a non-event.

## A11. A document from a different year than the folder

**In practice.** Constant. An NSO sends the 2024 microdata with the 2019 questionnaire because the instrument "has not changed" (it has, at least in the ICLS-19 transition years). Or a 2022 methodology report sits in the 2024 folder because it is the most recent one written. Or the folder is `GEO_2024_LFS` and the report inside is `GEO_2023_report.pdf` because it was filed by mistake.

**Current design.** `survey_identifier` is echoed from the folder and the model is explicitly told not to invent or change it. There is no field for the document's own year. `file_unrelated_to_survey` is the only lever and it does not apply, because a 2019 LFS questionnaire is emphatically *related* to the 2024 LFS. Result: `GEO_2024_LFS_Q-Main.pdf`, `certainty: sure`.

**What goes wrong.** This is my number-two most costly failure, and arguably number one for silence. A questionnaire relabelled with the wrong year is worse than a missing questionnaire, because a missing one makes a harmonizer ask questions and a wrong one makes them confident. LFS instruments change: the ICLS-19 transition redefined employment (own-consumption production out of employment), reference periods move, industry coding moves from ISIC Rev.3 to Rev.4, occupation from ISCO-88 to ISCO-08, new questions on informality appear. Harmonizing 2024 data against a 2019 instrument produces wrong `empstat`, wrong `industrycat_isic`, and no error message anywhere.

**Recommendation.** Non-negotiable. Add `document_year_stated` (integer or null) and `document_round_stated` (string or null) to the schema, with required evidence when non-null. Add blocking condition `document_year_mismatch` with action `route_to_human_review` when `document_year_stated` differs from the folder year. This is one new field, one new condition, and it catches the failure mode that would do the most damage per occurrence.

## A12. A document covering several survey rounds

**In practice.** "LFS Methodology 2016 to 2024", or a time-series report covering ten years, or a master-sample document shared by the LFS and the household budget survey. The correct home is the survey programme, not one round.

**Current design.** Stamped with the folder's identifier, filed. No way to record that it spans rounds.

**What goes wrong.** Low damage. It is genuinely useful in the 2024 folder even if it also belongs in 2019. The only harm is the implication of exclusivity.

**Recommendation.** Accept the imperfection. Let `document_year_stated` be null when a range is stated and add a note to the audit. Do not build multi-year machinery for this.

## A13. Fieldwork instruments that are not questionnaires

**In practice.** The GEO 2024 example already shows one: `LFS-Refusal-Sheet.pdf`. The full family: household listing forms, enumeration area listing, control/contact sheets, call-record sheets, non-response forms, back-check and quality-control forms, sample selection forms, show cards, flash cards, calendar aids, respondent consent leaflets.

**Current design.** None of these is a `questionnaire` (they are not put to respondents as survey questions), and none matches any other type. So: `other`, prefix `Other-`, destination **Technical** (hard-coded), `auto_file: allowed`. `GEO_2024_LFS_Other-01.pdf`.

**What goes wrong.** Two things. First, the destination is wrong by the project's own rules: GFFS says a file "necessary to understand how the questionnaire relates to the data" and "documents survey flow" goes to `Questionnaires`, and a refusal sheet plus a control sheet are precisely how you reconstruct the response-rate universe and the non-response structure. Second, `Other-01` erases what the file is. Two years later nobody knows what `Other-03.pdf` was.

This is the case where the taxonomy's single Questionnaires type bites hardest, and where the hard-coded `other → Technical` mapping turns a judgement error into a structural one. The model *cannot* put it in the right place even if it wants to.

**Recommendation.** High priority. (a) Make `other`'s destination model-chosen, not hard-coded, validated against the two allowed values. (b) Add `field_instrument` / prefix `Form-` / destination `Questionnaires`, covering refusal sheets, listing forms, control and call sheets, show cards. (c) Add `questionnaire_support` / `QSupport-` / `Questionnaires` as the Questionnaires-side escape hatch, exactly as the workplan's own draft taxonomy had it. Without (a) plus (c), the tool has no legal path to file anything into `Questionnaires` except a literal questionnaire.

## A14. Publication artefacts

**In practice.** Press releases, four-page summary brochures, PowerPoint decks presented at the data launch, statistical yearbook chapters, infographics, "key indicators" one-pagers.

**Current design.** A press release names no month or quarter on its face more often than not, so `annual_report.default_when` fires and it becomes `AR-`. A deck may become `other`. All go to `Technical`, which is correct.

**What goes wrong.** Very little of substance. A press release wearing the `AR-` prefix is untidy. The one real risk is collision: two press releases plus a real annual report all claiming `AR-Main` triggers `duplicate_proposed_filename` and a batch stop.

**Recommendation.** Add `press_release` / `PR-`, `presentation` / `Slides-`, and `tabulations` / `Tables-`, all Technical, all safe to auto-file. These are the highest-volume, lowest-risk documents in the folder and they should be the first thing the tool files without asking anyone. Getting them out of the `AR-` bucket also removes collision pressure from the one prefix where collisions actually block the batch.

## A15. Files that are not documents at all

**In practice.** A `.dta` or `.sav` dropped in `Doc` by mistake. A `.do` file. A zip of the microdata. A logo `.png`. `Thumbs.db`. An Excel file of tabulated results that is really data. I would put the probability of at least one of these appearing in a given delivery at better than one in three.

**Current design.** `destination` is an enum of exactly `Questionnaires`, `Technical`, null. There is no "belongs somewhere else in GFFS" outcome. `file_unrelated_to_survey` does not fit, because a `.dta` of the survey microdata is the most related file in existence. So the likely outcome is `other`, Technical, `auto_file: allowed`, renamed and moved.

**What goes wrong.** A microdata file gets renamed to `GEO_2024_LFS_Other-02.dta` and moved into `Doc/Technical`. The move is copy-verify-then-remove, so the original is gone from where anyone would look for it, and the harmonization pipeline that expects `Data/Stata/GEO_2024_LFS_raw_*.dta` does not see it. That is a real, recoverable-but-painful data-handling incident produced by a system that was otherwise carefully built not to lose files.

**Recommendation.** Add a `misplaced_file` outcome (a `type_code`, not a destination) with `auto_file: never`, plus a blocking condition `file_belongs_in_other_gffs_folder` routing to a human with the suggested GFFS destination. Trigger it deterministically on extension for the obvious cases (`.dta`, `.sav`, `.sas7bdat`, `.do`, `.sps`, `.R`, `.py`, `.zip`) before the model is even called, which also saves the API cost. This is cheap and it closes the only path I can see by which this tool moves a data file.

## A16. A filled-in questionnaire with real respondent answers

**In practice.** Rarer but it happens: an NSO sends a completed specimen form to show how the instrument was used, occasionally with a real household's name and address on the cover, or a scanned listing sheet with names.

**Current design.** Classified `questionnaire`, `certainty: sure`, auto-filed. Nothing looks at disclosure.

**What goes wrong.** Personal data enters a shared repository unnoticed. The whole point of the mandatory `Where is this data from - ReadMe.txt` is to record the confidentiality classification, and a system that auto-files PII into the folder it governs undercuts that.

**Recommendation.** Add a boolean `contains_personal_data` flag to the classifier output with `auto_file: never` when true, and mention it in the prompt as something to look for on scanned instruments and listing forms. Low frequency, high consequence, near-zero cost.

## A17. Interviewer manual that is the only source of question wording

**In practice.** Common in CAPI surveys. The instrument is a CAPI program, so the paper "questionnaire" does not exist; the interviewer manual reproduces every question, its wording, its skips, its probes, and the coding instructions. That manual *is* the instrument documentation.

**Current design.** `manual` / `Manual-` / Technical. Correct by the taxonomy, and no bundling flag fires because it genuinely is a manual.

**What goes wrong.** `Doc/Questionnaires` is empty again, and the only document that carries the question wording is in the other folder under a name that does not suggest it.

**Recommendation.** Cover it with `contains[]`: `type=manual, contains=[questionnaire]`. Then add a **folder-level** check that I think is the single most valuable safety net in this whole review: after a batch, if `Doc/Questionnaires` is empty but some file was classified with `questionnaire` in its `contains[]`, raise a folder-level flag and write a pointer line into the Technical ReadMe. That converts "empty questionnaire folder" from an invisible outcome into a visible one.

## A18. CAPI / electronic instrument artefacts

**In practice.** `.dcf` (CSPro dictionary, already handled), `.fmf` and `.ent` (CSPro forms), Blaise `.bla`, ODK/SurveyCTO XLSForm `.xlsx`, Survey Solutions JSON exports, a `.qsf`. In a CAPI survey these are the instrument.

**Current design.** `.dcf` maps to `codebook`. The others hit `readability.py`, which the Phase 1 plan notes still has `SUPPORTED_EXTENSIONS = {'.pdf'}`, so they are force-rated `unsupported`, which forces `type_code: unreadable` and routes to a human. Which is, accidentally, the safe outcome.

**What goes wrong.** Nothing dangerous, but a lot of human review on files that a human also cannot easily read. And note the trap: an XLSForm is a `.xlsx`, so once the converter widens support it will be read as a spreadsheet and may well be classified `codebook` or an ISIC code list on the basis of its sheet headers, which are `survey`, `choices`, `settings`. That would be a confident-wrong.

**Recommendation.** Add `electronic_instrument` / `Q-CAPI-` or `QSupport-CAPI` / `Questionnaires`. Add a deterministic pre-check: an `.xlsx` whose sheet names include `survey` and `choices` is an XLSForm, full stop, no model call needed. Deterministic extension and structure checks should run *before* the model on every format where they are decisive, both for accuracy and for cost.

## A19. Classification correspondence tables (crosswalks)

**In practice.** "National Occupation Classification to ISCO-08 correspondence", "ISIC Rev.3.1 to Rev.4 concordance". These appear as a two-column Excel sheet and they are, for harmonization purposes, more valuable than the code lists themselves.

**Current design.** No type. Best case the model calls it `occupation_classification_isco`, which then *requires* a `classification_version` token by the schema's `allOf` rule, and the model will supply `ISCO-2008-` because ISCO-08 appears on the sheet. Filed as `GEO_2024_LFS_ISCO-2008-Correspondence.xlsx`, which reads as if it were the ISCO code list.

**What goes wrong.** A crosswalk masquerading as a code list. Moderately costly: someone builds `occup_isco` from what they think is the official code list and is actually a mapping table with a different structure.

**Recommendation.** Add `classification_correspondence` / `Concord-` / Technical, and let it carry an optional pair of version tokens in the descriptor. This is a real type, not a nicety; every harmonization that changes classification vintage needs one.

## A20. Concepts and definitions notes

**In practice.** A four-page "Concepts and definitions used in the LFS" sheet, or the definitions section of a metadata page printed to PDF. Employment, unemployment, the reference week, the job-search period, the availability criterion, the age range, the informality definition.

**Current design.** Probably `methodology`, possibly `other`. Both go to Technical, so no destination error.

**What goes wrong.** Nothing structural, but this is the highest value-per-page document in the entire folder for a labour harmonizer and it is invisible under `Methodology-Other`.

**Recommendation.** Add `concepts_definitions` / `Concepts-` / Technical. If I could add exactly one new type to this taxonomy, it would be this one, because it is what a harmonizer reads first and it is currently unnamed.

## A21. Quality report / response-rate and sampling-error documentation

**In practice.** Standard in the EU LFS/SILC world and increasingly elsewhere: response rates by stratum, non-response bias analysis, coefficients of variation, design effects, coverage errors, imputation rates.

**Current design.** `methodology` or `sampling` or `other`. Technical either way.

**What goes wrong.** Nothing structural. But design effects and CVs are what tell a user whether a subnational estimate is publishable, and burying that under `Other-04` is a real loss of usability.

**Recommendation.** Add `quality_report` / `Quality-` / Technical. Medium priority.

## A22. Data processing, editing and imputation specification

**In practice.** "Data editing and imputation rules", "coding manual for industry and occupation", "consistency checks applied". Sometimes a spreadsheet of edit rules.

**Current design.** `other` or `manual`. Technical.

**What goes wrong.** The industry/occupation coding manual in particular explains how open answers became codes, including how "don't know" and out-of-scope answers were treated. That directly determines what the `industry_orig` and `occup_orig` values mean.

**Recommendation.** Add `data_processing` / `Processing-` / Technical. Medium priority.

## A23. Access, licence and correspondence documents

**In practice.** A signed data user agreement, a microdata licence, the email chain with the NSO explaining what was sent, an embargo note. These often *are* the source of the `Where is this data from - ReadMe.txt` content.

**Current design.** `other`, Technical, auto-filed as `Other-0n`.

**What goes wrong.** Not much for harmonization, but these documents carry the confidentiality classification, and the ReadMe is supposed to record it. There is no link between the two.

**Recommendation.** Add `access_licence` / `Access-` / Technical, and have the pipeline surface such a file to whoever fills in the ReadMe. Low priority but easy.

## A24. Errata and revision notes

**In practice.** "Revised estimates for Q2 2024", "Correction notice: Table 4". Small, easy to misread as a report.

**Current design.** `annual_report` via the no-frequency default, or `other`.

**What goes wrong.** Cosmetic, but an errata classified `AR-` when a real annual report is also present is another `duplicate_proposed_filename` batch stop.

**Recommendation.** Fold into the generic `report` type once it exists. Accept the imperfection otherwise.

## A25. Documents whose filename contradicts their content

**In practice.** The real GEO folder already shows the flavour: `LFS-Demographic-Questionnarie.pdf` (typo), `LFS--Main-Questionnaire.pdf` (double hyphen), `GEO_2024_report.pdf` (which report?). Elsewhere: `annual_report_final_FINAL_v3(1).pdf`, a file named `questionnaire.pdf` that contains the tabulation plan, a `.pdf` that is actually a `.docx` renamed.

**Current design.** Good. The model reads content, not filename, which is exactly right, and the deterministic layer preserves the extension. This is a case the design handles well.

**What goes wrong.** One residual risk: extension preserved from a mislabelled file means a `.docx` renamed to `.pdf` gets filed with a `.pdf` extension that does not match its bytes.

**Recommendation.** Sniff the magic bytes in the readability step and flag a mismatch. Minor.

## A26. The very large scanned instrument

**In practice.** A 300-page scanned questionnaire, or a 400-page report where page one is a blank cover sheet and the title page is page three.

**Current design.** Page policy is first five plus last. A blank cover plus a foreword plus a ToC eats the window. Cost per file for a multimodal read of a large scan is also non-trivial.

**What goes wrong.** Either a weak classification on thin evidence, or a false `sure` from a foreword.

**Recommendation.** Make the page policy content-aware rather than positional: first N pages, plus the PDF outline/bookmarks, plus any page whose text matches a ToC pattern, plus a mid-document sample, plus the last page. Also add a blunt heuristic worth its weight: a file classified `questionnaire` with more than roughly 150 pages, or classified `annual_report` with more than roughly 80 pages, should be treated as a bundling candidate and have its `contains[]` checked, because at those lengths a single-document file is the exception.

---

# Part B. The five design questions

## B1. Primary type plus secondary content flags: yes, and it is the highest-value change on this list

**What it costs.** One optional array in the output schema. No change to filename assembly (the filename is still built from the primary type). No change to the destination logic. No change to the blocking conditions. A slightly longer prompt and a modest number of extra output tokens. Some extra reading of the document, which is the real cost, and which is mostly recovered by reading the ToC instead of guessing.

**What it buys.** Three things.

First, it fixes the design's central falsehood without disturbing the deterministic machinery. The reason `file_bundles_multiple_documents` is such a blunt instrument is that the schema gives the model nowhere to *put* the observation "this report also contains the questionnaire" except a hard stop. Give it a place to put that observation and the blocking flag can be reserved for its proper job: files that are genuinely several separate documents stapled together and should be split.

Second, it directly answers your harmonizer question. Yes, it helps them find the methodology buried in a report, but the framing understates it. What a harmonizer does on day one of a new country-year is a scavenger hunt: where is the employment definition, where is the reference period, where is the ISIC revision, where is the weighting, where is the exact wording of the activity question. A `contains[]` map across the folder is a searchable index of that scavenger hunt. Today that index does not exist anywhere and every harmonizer rebuilds it by hand.

Third, it is free plumbing for the extractor. `extraction_segment.yaml` needs exactly `(type_code, first_page, last_page, descriptor)`. If `contains[]` carries page ranges, the classifier output *is* the extraction segment list. Today that hand-off is manual and undefined: a human is supposed to open the bundled file and mark page ranges, which nobody will do at volume. Make `contains[]` the segment proposal and the extractor becomes usable.

**Concrete shape I would specify:**

```
contains: [
  { type_code: "questionnaire", first_page: 88, last_page: 140,
    descriptor: "Household", is_complete: true, evidence: "Annex B, titled 'Survey questionnaire'" },
  { type_code: "sampling", first_page: 72, last_page: 80, is_complete: true },
  { type_code: "industry_classification_isic", first_page: 141, last_page: 150, is_complete: false }
]
```

`is_complete` matters and is the field people forget. A report annex often carries an abridged or reformatted version of the instrument, not the field version. Extracting an abridged annex and naming it `Q-Main.pdf` tells a harmonizer "this is the instrument" when it is a reproduction. `is_complete: false` is what stops that.

Keep `contains[]` **out of** the certainty gate. The primary type and destination decide whether a file auto-files; `contains[]` is descriptive metadata that never affects the filename, so a wrong entry costs nothing and a missing entry costs only what it costs today. That asymmetry is what makes this safe to add without loosening the safety model at all.

## B2. When a report embeds the questionnaire and no standalone exists: cross-reference always, split rarely, and only with a human in the loop

**What a harmonizer actually needs**, stated plainly: they need to *find and read* the instrument. They do not need it to be a separate file. A one-line pointer saying "questionnaire: `GEO_2024_LFS_AR-Main.pdf`, pages 88 to 140" delivers most of the value at a fraction of the risk.

**Why I would not split by default.** Three reasons from practice.

1. A page-range cut produces a derived artefact whose provenance is thin. It will be named like an authoritative instrument (`GEO_2024_LFS_Q-Main.pdf`) and, once named, nobody will remember it was cut out of a report. If the annex was abridged, the derived file is now actively misleading and looks more official than the source.
2. Annex questionnaires are frequently reformatted for print: skip instructions dropped, show cards omitted, interviewer notes stripped, response codes compressed into prose. The very things a harmonizer needs are the things that get cut for typesetting.
3. The cut is mechanically fragile. The extractor as written adds no language suffix, breaks entirely on the templated `ISIC-R#-` and `ISCO-####-` prefixes (its own docs admit it would produce `GEO_2024_LFS_ISCO-####-Main.pdf`), and skips on type-level presence rather than module-level. Splitting is not a mature enough mechanism to run unsupervised.

**What I would do instead, in order:**

1. **Always** record the embedded document in `contains[]` with its page range. Always. Zero risk.
2. **Always** write a pointer into `Doc/Technical/Where is this data from - ReadMe.txt` under Additional Information, in a fixed machine-readable form, for example `EMBEDDED: questionnaire -> GEO_2024_LFS_AR-Main.pdf pp.88-140`. That file is mandatory, it is the first thing a harmonizer opens, and it is currently the only place in GFFS designed to carry free-form context. Use it.
3. **Raise a folder-level flag when `Doc/Questionnaires` would end up empty** while some file in the folder reports `questionnaire` in `contains[]`. This is the check that catches the number-one failure. It is deterministic, it needs no model judgement, and it costs one loop over the batch results.
4. **Offer** the split as a reviewer action, prefilled from `contains[]`, defaulting to off. When it runs, the descriptor must record provenance rather than hide it. I would name the output something like `GEO_2024_LFS_Q-Main-FromReport.pdf` and write the source file and page range into the audit. Yes, that departs from the tidy naming; tidiness is worth less than provenance here.
5. Fix the extractor's skip rule before any of this: key `standalone_types` on `(type_code, descriptor, language)`, not on `type_code` alone.

## B3. Is the two-folder split sufficient? No, but the fix is inside the folders, not new folders

GFFS gives you two folders and that is not yours to change, so I am not going to argue for a third. But I will say precisely where two folders forces a bad choice, and in most of those places the problem turns out to be the taxonomy, not the folder count.

**Where it genuinely bites:**

1. **The compound file.** One file, one folder, and a report containing the instrument must go to `Technical`. This is the only place where two folders is intrinsically insufficient, because the object genuinely belongs in both. No taxonomy change fixes it. Only the cross-reference (B2) mitigates it. This is the real bite.

2. **The Questionnaires-side dead end.** Everything that supports the instrument but is not the instrument, meaning data layouts, skip-logic diagrams, show cards, refusal sheets, listing forms, XLSForms, has no type, and the escape hatch `other` is hard-coded to `Technical`. This looks like a folder problem and is actually a taxonomy plus code problem. Restore `questionnaire_support`, add `data_layout`, add `field_instrument`, and un-hard-code `other`'s destination, and this bite disappears. The workplan already specified four of these types and the implementation dropped them; I would treat that as a regression to be reverted rather than a new design decision.

3. **The interviewer manual in a CAPI survey.** Genuinely belongs in both. Mitigated by `contains[]`, not solvable.

4. **The codebook/data-layout hybrid.** Genuinely spans both. Resolved by a primary-purpose rule (A5) plus `contains[]`.

**Where it does not bite at all:** the entire Technical side. Reports, methodology, sampling, classifications, quality, processing, press releases, decks, licences: one folder, no ambiguity, no consequence to getting the prefix slightly wrong. That is roughly two thirds of a typical folder by file count and it is where aggressive auto-filing is completely safe.

So my answer is: the two-folder split is workable, and three of the four bites are self-inflicted through a taxonomy that shrank between the workplan and the implementation.

## B4. Missing types

Grouped by how strongly I would push. Destination and suggested prefix given for each. Everything below is a type I would expect to physically find in NSO folders, not a theoretical category.

**Tier 1, restore or add before go-live.** These fix structural defects, not just tidiness.

| type_code | prefix | destination | Why |
|---|---|---|---|
| `questionnaire_support` | `QSupport-` | Questionnaires | The Questionnaires-side escape hatch. Without it nothing but a literal questionnaire can reach that folder. Was in the workplan, dropped. |
| `data_layout` | `DataLayout-` | Questionnaires | Named in the naming convention's own examples. Merge `variable_map` into it. Was in the workplan, dropped. |
| `skip_logic` | `SkipLogic-` | Questionnaires | Named in the naming convention's own examples. Was in the workplan, dropped. |
| `field_instrument` | `Form-` | Questionnaires | Refusal sheets, listing forms, control and call sheets, show cards. The GEO example already contains one. |
| `report` | `Report-` | Technical | Removes the "no frequency word therefore annual" default and the collision pressure on `AR-`. Was in the workplan, dropped. |
| `concepts_definitions` | `Concepts-` | Technical | Highest harmonization value per page of any document in the folder. |
| (outcome) `misplaced_file` | none | none, never auto-filed | Stops the pipeline from renaming and moving a `.dta`. |

**Tier 2, add soon, real documents with real value.**

| type_code | prefix | destination | Why |
|---|---|---|---|
| `classification_correspondence` | `Concord-` | Technical | ISIC R3 to R4, national to ISCO. Distinct from a code list, and currently masquerades as one. |
| `quality_report` | `Quality-` | Technical | Response rates, CVs, design effects, non-response analysis. |
| `data_processing` | `Processing-` | Technical | Editing, imputation, and the industry/occupation coding manual. |
| `electronic_instrument` | `Q-CAPI-` | Questionnaires | XLSForm, CSPro forms, Blaise, Survey Solutions. Increasingly the actual instrument. |
| `press_release` | `PR-` | Technical | High volume, zero risk, currently pollutes `AR-`. |

**Tier 3, nice to have, low cost.**

`presentation` / `Slides-` / Technical. `tabulations` / `Tables-` / Technical. `access_licence` / `Access-` / Technical. `training_material` / `Training-` / Technical. `sampling_frame` / `Frame-` / Technical (separate from `sampling` when the document is a census or master-sample description rather than this survey's design).

**One thing I would not add:** a separate `weighting` type. Weighting always travels with sampling and splitting them creates a boundary the model cannot hold. Keep it inside `sampling` and surface it through `contains[]`.

## B5. The costliest misclassification, and what is merely cosmetic

You want to auto-file aggressively. Good. But the current gate is a single global rule (all deterministic checks pass, plus `certainty: sure`), applied identically to a press release and to the survey instrument. That is the wrong shape. The cost of being wrong varies by an order of magnitude across types, so the gate should too.

**Costliest, ranked.**

**1. The instrument that is present but invisible.** A questionnaire swallowed by a report that was filed to `Technical`, with no pointer, leaving `Doc/Questionnaires` empty. Everything a harmonizer produces flows from the question wording: the activity threshold, the reference period, the search-and-availability criteria, the skip pattern that defines the universe of each variable, the level at which industry and occupation were coded. Without the instrument they either stall for weeks or reconstruct it from variable labels. Reconstruction produces wrong universes for `lstatus` and `empstat` across an entire country-year, silently, and those wrong numbers then enter cross-country comparisons where nobody can see the cause. This is the failure that should shape the design.

**2. The wrong-round instrument filed as if it were this round's.** Worse than absence in one specific way: absence prompts a question, whereas a confidently mislabelled 2019 questionnaire in the 2024 folder stops anyone from asking. Instruments change more than NSOs admit, and the ICLS-19 transition years changed the employment definition itself. There is currently no field and no check for this.

**3. A wrong ISIC or ISCO version token.** `ISIC-R3-` mislabelled `ISIC-R4-`. The schema *forces* a token whenever the ISIC or ISCO type is chosen, which means the model is structurally pushed to produce one even when the document never states its revision, and a filename that asserts a revision is treated downstream as authoritative. `industrycat_isic`, `industrycat10` and `industrycat4` all depend on the mapping being the right vintage. A wrong token produces a plausible but wrong industry distribution.

**4. A microdata or program file renamed and moved into `Doc/Technical`.** Low frequency, high blast radius, and it is the one path by which this otherwise careful system can make a data file hard to find.

**5. A `data_layout` or hybrid codebook filed to `Technical` instead of `Questionnaires`.** Costs time, not correctness. The file is findable, just in the wrong place.

**Merely cosmetic, and safe to auto-file aggressively.** I would not spend a single minute of human review on any of these:

- `AR-` versus `QR-` versus `MR-` versus `Report-` on a results publication. Nobody harmonizes from a results report. If the frequency label is wrong, the world continues.
- Press release versus brochure versus deck versus yearbook excerpt. All Technical, all reference material.
- Descriptor wording: `Main` versus `MainFindings` versus `Findings` versus `Report2024`.
- `Other-01` versus `Other-02` ordering and numbering.
- Language suffixes on anything that is not an instrument.
- `methodology` versus `sampling` when the document is plainly one write-up covering both. Same folder, same reader, no consequence.
- Whether a `.dcf` lives under Doc or Data. Leave it where it is and stop discussing it.

**The policy I would actually implement.** Add `auto_file_risk: low | high` to each taxonomy type and make the gate two-tier:

- **Low risk** (`annual_report`, `quarterly_report`, `monthly_report`, `report`, `press_release`, `presentation`, `tabulations`, `access_licence`, `quality_report`, `other` when destination is Technical): auto-file on `sure`, and I would go further and auto-file some of these even on `unsure`, because the worst case is a slightly wrong prefix on a reference document. This is where your aggression belongs and it is probably 60 percent of the files.
- **High risk** (`questionnaire`, `data_layout`, `field_instrument`, `codebook`, `industry_classification_isic`, `occupation_classification_isco`, `classification_correspondence`, `sampling`): auto-file only when `sure` **and** the supporting evidence is verbatim. For the ISIC/ISCO types specifically, `certainty` must be forced to `unsure` unless an evidence entry with `decision: classification_version` quotes the revision token as it appears in the document. No verbatim revision in the text, no confident revision in the filename.

That split gives you more aggression than you have today on the majority of files, and more caution exactly where a mistake is expensive. A single global `sure` threshold cannot do both.

---

# Part C. Recommendations ranked by impact

1. **`contains[]` content map with page ranges** on the classifier output, excluded from the certainty gate, feeding both the harmonizer's index and the extractor's segment list. Fixes the design's central assumption at near-zero risk.
2. **Empty-Questionnaires folder-level check** plus an `EMBEDDED:` pointer line written into the mandatory Technical ReadMe. Deterministic, cheap, catches the costliest failure.
3. **Restore the Questionnaires-side types** (`questionnaire_support`, `data_layout`, `skip_logic`, `field_instrument`) and **stop hard-coding `other` to Technical**. Without this the tool cannot obey its own naming convention.
4. **`document_year_stated` plus a `document_year_mismatch` blocking condition.** One field, one condition, catches the silent-and-authoritative failure.
5. **Tiered auto-file risk per type**, with evidence-gated `sure` for `classification_version` and for `questionnaire`. More aggression where it is free, more caution where it is not.
6. **Bundling-aware document handover:** read the PDF outline and the ToC pages, not just the first five pages plus the last. Without this the bundling flag will not fire on the files where it matters and `contains[]` will be empty for the exact documents that need it.
7. **Fix the extractor's skip key** to `(type_code, descriptor, language)` and give it a language suffix. It is currently unsafe for the multi-module case that is the norm.
8. **Add `misplaced_file`** with deterministic extension pre-checks for `.dta`, `.sav`, `.do`, `.zip` and friends, run before the model call.
9. **Add Tier 2 types**: `concepts_definitions`, `classification_correspondence`, `quality_report`, `data_processing`, `press_release`, `report`, `electronic_instrument`.
10. **Widen `language` from a closed ten-value enum to a validated ISO 639-1 pattern**, and make it an array. Removes a guaranteed batch stop on the first Portuguese, Russian or Vietnamese survey.
11. **Deterministic duplicate tiebreaks** before the batch stop: differing `readability_status` gets a `-Scan` suffix; a draft/final pair routes as a per-file pair rather than halting the run.
12. **`contains_personal_data` flag** with `auto_file: never`.
13. **Change the "no frequency word therefore annual" default** to a generic report.
14. **Page-count heuristics** as a bundling backstop (a 300-page "questionnaire" or a 200-page "annual report" is a bundling candidate).
15. **Magic-byte extension check** in the readability step.

---

# Part D. Go-live list

## The five I would insist on

1. **Restore the Questionnaires-side taxonomy and un-hard-code `other`'s destination.** Right now the tool cannot file a data layout, a skip-logic diagram, a show card or a refusal sheet where its own governing document says they go. This is not a judgement call the model gets wrong; it is a path that does not exist in the code. It is also a regression from the workplan's own section 7.1 rather than a new requirement.

2. **`contains[]`, plus the empty-Questionnaires folder check, plus the ReadMe pointer line.** Together these turn "the instrument was in the report and nobody noticed" from the default outcome into a flagged one. If you ship only one thing from this review, ship this.

3. **Document-year capture and mismatch blocking.** A questionnaire stamped with the wrong year is the failure that does damage quietly and at scale. One field, one blocking condition.

4. **Evidence-gated confidence on `classification_version`, and tiered auto-file risk by type.** The schema currently compels a revision token whenever an ISIC or ISCO type is chosen, which manufactures false precision on exactly the field where precision matters. And the single global `sure` gate is simultaneously too cautious for press releases and too permissive for instruments.

5. **A bundling-aware handover (outline plus ToC) and the extractor skip-key fix.** The design leans on `file_bundles_multiple_documents` as its only answer to compound files, then adopts a page policy that all but guarantees the flag will not fire, and an extractor whose skip rule misses every multi-module case. Either fix both or stop relying on the flag.

## What I would happily let slide

- The `annual_report` default for reports with no frequency word. Add `report` when convenient; the mislabelling is cosmetic on its own.
- `data_layout` versus `variable_map`. Merge them and never revisit. The workplan asked whether they are distinguishable; they are not.
- Descriptor wording, `Other-0n` numbering, and the exact prefix for publication artefacts.
- Concatenated quarterly bulletins staying as one file, as long as the descriptor is not falsely specific.
- Bilingual single-file questionnaires kept as one file with no suffix.
- Documents spanning multiple survey rounds. Rare enough, and useful in whichever folder they land.
- `.dcf` living under Doc rather than Data. Settled enough.
- `methodology` versus `sampling` on a document that is honestly both. Same folder, same reader, no consequence.
- Whether the interviewer manual sits in Technical. It should, as long as `contains[]` records that it carries the question wording.

## One closing note on the safety model

The deterministic layer is the best part of this design and I want to be clear that my criticism does not touch it. Never overwrite, copy-verify-remove, block the batch on anything that could destroy a file, a frozen schema that halts on a stray field, and an AI that can never emit a filename or move a file: that is a properly bounded design and it is why the failures I have described are mis-filings and omissions rather than data loss.

But notice where the remaining risk actually sits. Every serious failure in this review is a case where the system does something **quietly and confidently**: an instrument invisible inside a report, a 2019 questionnaire wearing a 2024 name, a Rev.3 code list labelled Rev.4. None of these trip a blocking condition, because blocking conditions were designed around file operations, which is where the team's attention naturally went. The next round of safety work belongs on the semantic side: the checks that ask "does the folder now tell the truth about this survey", not "did the move succeed". The empty-Questionnaires check in item 2 is the smallest useful example of that class, and I would build outward from it.
