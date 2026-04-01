## Case Study: AI-Assisted Harmonization of COD 2004 and COD 2012

### 1. Why this case is informative

COD 2004 and COD 2012 provide a useful test case for AI-assisted harmonization because they are related surveys, but not a routine pair of cleanly comparable rounds in a stable series. From a GLD perspective, they required substantial onboarding work: navigating the multiple datasets representing different modules of the survey, identifying the relevant datasets for GLD harmonization, reconstructing sampling and reporting domains from dispersed documentation, and resolving inconsistencies between questionnaire flow, raw variables, and derived source-data indicators. As such, this case is informative not only for assessing whether AI can accelerate coding, but also for assessing whether it can support the more demanding front end of harmonization in a novel-survey setting.

### 2. Starting conditions

The available materials included raw survey files, questionnaires, and a substantial body of technical documentation, particularly for 2004. While this harmonization has an I2D2 counterpart, the do files there were not used to guide this harmonization. 

Even so, the starting point remained operationally incomplete. The relevant Phase 1 employment content had to be identified within a broader 1-2-3 structure; the documentation was distributed across multiple reports rather than consolidated in a single methodological reference; some concepts were more clearly defined in the questionnaire than in the microdata; and some derived variables in the raw files raised additional interpretation questions rather than resolving them. For these reasons, the exercise was better understood as a novel-survey onboarding case than as a routine update of an already established GLD series.

### 3. Division of labor between AI and harmonizer

The AI was used to support the main stages of the GLD workflow: inspection of the survey package, organization of the GLD file structure, use of the canonical do-file template, identification of source files and merge keys, conservative harmonization of supported variables, issue logging, quality-check support, and drafting of Country Survey Details documentation. The harmonizer retained responsibility for methodological judgment, including interpretation of survey structure, adjudication of ambiguous mappings, validation of whether coding choices were defensible under GLD standards, and approval of final comparability claims.

In practice, the interaction was iterative. The AI handled a substantial share of survey intake, first-pass coding, discrepancy tracing, and documentation. The harmonizer, in turn, reviewed outputs, challenged assumptions, redirected attention to relevant source materials or skills where needed, and resolved cases where the survey did not admit a purely mechanical treatment.

### 4. What the AI did

#### 4.1 Survey intake and source identification

The AI reviewed the raw survey folders, questionnaires, and technical documentation for both rounds, confirmed the GLD folder structure, and set up the harmonization files using the standard template. It identified the raw datasets relevant for Phase 1 employment harmonization, inspected identifiers and merge keys, and assembled the person-level working structure required for subsequent coding.

#### 4.2 Reconstruction of survey structure

The AI reconstructed the role of the 1-2-3 system and clarified that GLD harmonization would rely only on Phase 1, the employment phase. It also reviewed the technical documentation to understand sampling design, reporting domains, and the distinction between the Kinshasa rollout and the later provinces rollout in 2004, as well as the more integrated design used in 2012. This step was important because the structure of the surveys was not transparent from file names or raw datasets alone.

#### 4.3 Conservative first-pass harmonization

Using the questionnaire and raw data jointly, the AI produced first-pass harmonizations for identifiers, weights, survey-design variables, demographics, education, labor variables, wages, industry, occupation, and subnational geography. Unsupported GLD variables were left missing rather than filled through weak or speculative mappings. The objective at this stage was to produce a defensible and reviewable baseline, rather than an artificially complete harmonization.

#### 4.4 Investigation of labor-status discrepancies

A substantial share of the work involved investigating discrepancies between GLD labor-status coding and the derived labor-status variable contained in the raw data. The AI compared questionnaire-based labor coding against downstream module population and the survey’s own derived status, identified groups of observations where the first-pass logic diverged, and traced several of those discrepancies to questionnaire routing and temporary-absence logic. It also surfaced edge cases in which job-module responses existed without a clean screening path, making clear that the constraint was conceptual interpretation rather than code syntax alone.

#### 4.5 Classification and coding work

The AI investigated classification systems rather than assuming them ex ante. It determined the relevant ISIC treatment for industry and, after closer inspection of the occupation variables, concluded that the 2012 occupation codes were aligned with grouped 3-digit ISCO-88 categories. It also revised wage coding by incorporating interval-based wage responses into `wage_no_compen` using conservative bracket rules. For geography, it standardized subnational identifiers across rounds while preserving the fact that the delivered microdata reflected the earlier 11-province structure.

#### 4.6 Quality-check interpretation and issue logging

The AI supported quality review by documenting harmonization decisions, identifying mismatches between questionnaire content and the delivered raw data, and recording residual limitations in the issue log. It also helped distinguish between findings that pointed to genuine harmonization problems and those that were better treated as survey limitations or residual edge cases requiring explicit documentation.

#### 4.7 CSD drafting and documentation support

The AI drafted and revised the COD Country Survey Details note, including explanations of the 1-2-3 survey structure, the differences between the 2004 and 2012 sampling approaches, the defensible level of geographic disaggregation, and the interpretation of uneven interview timing in 2012. This required not only formatting support, but also synthesis of technical documentation into language that would be useful for downstream GLD users.

### 5. Where human judgment remained essential

Human judgment remained essential wherever the survey required interpretation rather than extraction. This included decisions about how much weight to assign to the derived labor-status variable relative to questionnaire responses, whether occupation and industry mappings were sufficiently defensible, how conservative the harmonization should be when the raw data were less detailed than the questionnaire, and what could legitimately be claimed in the Country Survey Details note regarding sampling, comparability, and reporting domains. The harmonizer also remained responsible for validating mappings, reviewing AI-generated explanations, and approving the final documentation and comparability statements.

### 6. Outputs produced

The process produced survey-specific harmonization do-files for COD 2004 and COD 2012, issue logs, updated technical-document folders, revised survey notes, and a combined COD Country Survey Details note. It also produced a more robust reference package for future work on related rounds, including clarified treatment of geography, labor-status interpretation, occupation coding, wage handling, and interview timing.

### 7. What this case demonstrates

This case suggests that agentic AI can make a material contribution to novel-survey harmonization by supporting source intake, documentation synthesis, conservative first-pass coding, discrepancy tracing, structured issue logging, and user-facing documentation. At the same time, it also clarifies the limits of that contribution. The AI did not replace methodological judgment, decide ambiguous cases on its own authority, or eliminate the need for human validation. The broader lesson is that novel-survey handling is not simply a coding exercise. It is an onboarding and interpretation problem, and AI is most useful when it operates as a structured analytical assistant within that process.

### 8. Lessons for the GLD operating model

The COD case suggests three implications for the GLD operating model. First, reusable skills matter. Where explicit skills existed for wages, occupation, labor status, commenting, subnational identifiers, quality-check interpretation, and CSD drafting, they improved consistency and made review more concrete. Second, the human-AI division of labor should be organized around comparative advantage: AI can perform large volumes of structured inspection, synthesis, and first-pass harmonization quickly, while human review should concentrate on ambiguity, defensibility, and final approval. Third, the returns to this model are cumulative. Once a difficult survey family has been understood and documented, later harmonization becomes less an exercise in rediscovery and more one of controlled updating, which is precisely the setting in which AI assistance is likely to yield the highest returns.
