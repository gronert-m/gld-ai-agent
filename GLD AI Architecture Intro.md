# AI-Assisted Harmonization for the GLD: Architecture and Roadmap

**Global Labor Database (GLD) — Technical Background Document**
*For internal discussion and partner communication*

---
## Rationale

**The Global Labor Database is a high-value asset of the World Bank**, but its production model remains labor-intensive. Harmonization requires careful reading of questionnaires and codebooks, interpretation of survey-specific concepts and skip patterns, mapping of national variables into GLD standards, generation of Stata code, and repeated rounds of checking and correction. Much of this work is structured and rule-based, but it is still carried out largely through consultant time. As a result, production speed and consistency remain constrained by the availability of experienced harmonizers.

**This creates a classic productivity problem**. Senior technical capacity is scarce and should be concentrated where it adds the most value: resolving conceptual ambiguities, refining harmonization rules, diagnosing quality issues, and improving the usability of GLD for operational and research teams. At present, however, a substantial share of that capacity is absorbed by repetitive tasks that are necessary but not the highest-value use of expert time. AI assistance creates the possibility of shifting that frontier. Rather than only accelerating production, it can reallocate effort toward higher-return activities that improve the quality, consistency, and strategic usefulness of the database.

**The case for AI is particularly strong in the GLD setting because harmonization is not an open-ended problem**. It is governed by a formal manual, standardized templates, established folder and versioning conventions, and quality checks that provide an objective basis for validation. In other words, the task combines large amounts of documentation with clear output requirements and verifiable standards. These are precisely the conditions under which AI can be used as a disciplined assistant rather than a source of uncontrolled judgment.

**The objective is therefore not to replace human judgment**. It is to codify and operationalize that judgment more systematically. By embedding standing GLD knowledge and survey-specific context into the workflow, AI can help reduce avoidable variation across consultants, shorten production time for both new and recurring surveys, and improve the consistency with which known rules and prior decisions are applied. The human role remains central in resolving edge cases, validating interpretation, and approving final outputs. What changes is that expert oversight is applied more selectively, where it matters most.

**Over time, this model could also strengthen GLD as an institution**. It would reduce dependence on tacit individual knowledge, improve onboarding of new contributors, and make the harmonization process more cumulative, with lessons from prior corrections feeding directly into future work. In that sense, the value proposition is not only efficiency. It is also resilience, consistency, and greater return on the Bank’s investment in a global public data infrastructure.

---

## What We Are Building

The GLD harmonization workflow is well-defined, formally documented, and produces verifiable outputs. These properties make it unusually well-suited for AI assistance. The goal is not to replace human judgment, but to encode the knowledge of a senior consultant permanently — so that every harmonization benefits from that knowledge regardless of who is doing the work.

The system is organized around two layers: a **standing context** (what the AI always knows) and a **job context** (what is loaded for a specific survey). This distinction maps onto the difference between knowledge that is stable across all harmonizations and knowledge that is specific to a country, survey, or year.

---

## Layer 1: The Standing Context (the "Agent")

This layer is always present. It encodes everything a consultant needs to internalize before starting any harmonization. It does not change between jobs.

**What goes here:**

| Component | Source | Role |
|---|---|---|
| GLD Manual | `Support/A – Guides and Documentation` | Defines all variables, coding rules, and edge case logic |
| Harmonization template | `Support/C – Templates/GLD_Harmonization_Template.do` | Defines the structure every harmonization must follow |
| Quality check logic | `Support/D – Q Checks` | Encodes what a passing harmonization looks like |
| Folder creation conventions | `Support/C – Templates/Create_GLD_Folders.R` | Versioning rules (V01_M_V01_A etc.), folder structure |
| Coding standards | Embedded in manual | Variable naming, value labels, missing value conventions |

**What this layer does in practice:**
- Knows the definition of every GLD variable (including infrequently used ones like migration)
- Knows when a variable is optional vs. required
- Knows what a quality check failure means and what typically causes it
- Enforces consistent naming and versioning without reminders

---

## Layer 2: The Job Context (the "Skill")

This layer is loaded fresh for each survey. It contains everything specific to the country, survey, and year at hand.

**What goes here:**

| Component | Source | Role |
|---|---|---|
| Country survey details | `GLD/[Country]/[Survey]/` on GitHub | Documents what the survey covers, known quirks, past decisions |
| Raw data documentation | NSO codebook / questionnaire | Maps the NSO's variable names and codes to GLD conventions |
| Harmonization history | Prior versions in GitHub (`V01_M_V01_A`, `V01_M_V02_A`, etc.) | Shows what was done before, what errors were caught and why |
| First-year reference | The validated first year of a series | Template for subsequent years when questionnaire is stable |

**What this layer does in practice:**
- Tells the AI what this specific NSO calls its employment status variable
- Surfaces past error corrections so they are not repeated
- Flags variables that were problematic in prior years
- For series work: pre-populates the new year from the validated prior year

---

## The Workflow

The workflow below shows where AI enters the process. But the more important question is what this architecture changes in operational terms. The gain is not simply that AI can draft code quickly. It is that the path from raw survey package to validated harmonization becomes shorter, more structured, and less dependent on how much routine work must be absorbed by senior technical staff.

```
New survey arrives
       │
       ▼
Load standing context (always on)
       │
       ▼
Load job context (country + survey + history)
       │
       ▼
┌─────────────────────────────────────────────┐
│  FIRST YEAR OF A SERIES (or novel survey)   │
│  - AI handles standard variables            │
│  - AI flags variables needing attention     │
│  - Consultant resolves flagged items        │
│  - Iterative quality checks with AI         │
│  - Human approval                           │
└─────────────────────────────────────────────┘
       │
       ▼
┌─────────────────────────────────────────────┐
│  SUBSEQUENT YEARS IN A SERIES               │
│  - Validated first year loaded as reference │
│  - AI handles most of the harmonization     │
│  - Consultant reviews and approves          │
│  - Quality checks run automatically         │
└─────────────────────────────────────────────┘
       │
       ▼
Approved → SharePoint + GitHub integration
```

---

## What this means in practice

The operational value of AI assistance in the GLD workflow should be assessed against time to validated completion, rather than against the speed with which a first draft of code can be produced. In many cases, AI may generate an initial coding block in minutes. The binding constraint in harmonization, however, lies in the broader expert workflow: locating and reviewing source materials, interpreting survey-specific concepts and skip patterns, validating code against raw data, documenting decisions, and resolving issues surfaced by quality checks.

Viewed in this way, the workflow described above is not simply a sequence of tasks. It is a mechanism for reallocating effort within the production process. AI can compress the parts of the workflow that are repetitive, document-intensive, and rule-based, while preserving a central role for human judgment in interpretation, exception handling, and final approval. The relevant comparison, therefore, is not between human and machine, but between the current production model and one in which expert time is used more selectively, where it contributes the greatest value.

The table below breaks the harmonization process into the main workstreams and distinguishes between the current model and an AI-assisted model. The purpose is not to suggest that AI eliminates the need for expert review. Rather, it is to show where time is currently spent, what forms of effort can be compressed, and where human oversight remains indispensable.

| GLD harmonization workstream | What drives time today | Human-intensive time | AI contribution | Human role after AI | AI-assisted time |
|---|---|---:|---|---|---:|
| 1. Source preparation and survey intake | Locating raw files, questionnaires, reports, prior harmonizations, and confirming the survey package is complete and correctly organized | 1–3 hrs | Inventories files, identifies missing materials, and sets up the GLD folder structure and naming | Confirm completeness and resolve missing or ambiguous source materials | 0.5–1.5 hrs |
| 2. Survey understanding and harmonization setup | Reading documentation, identifying universes and skip patterns, understanding sample design and reference periods, and initializing the do-file correctly | 2–4 hrs | Extracts relevant questionnaire sections, summarizes survey structure, and prepares the template or prior-year do-file scaffold | Validate interpretation of the questionnaire and confirm setup assumptions | 0.75–2 hrs |
| 3. Data assembly and core harmonization | Identifying the correct source files, validating merge keys, and mapping standard variables such as IDs, geography, demographics, weights, and education | 2–5 hrs | Proposes merge structure, checks key uniqueness, and drafts routine variable mappings quickly | Review ambiguous mappings and confirm that survey-specific quirks are handled correctly | 1–2.5 hrs |
| 4. Labor module harmonization | Reconstructing labor-status logic, employment characteristics, industry, occupation, and wages from survey-specific concepts and raw code structures | 4–8 hrs | Produces first-pass coding, compares classification versions, applies fallback rules, and flags unresolved cases with counts | Review judgment-heavy areas such as job attachment, annual status, wages, and classification edge cases | 1.5–4 hrs |
| 5. Documentation, QC, and finalization | Writing do-file notes, updating issue logs and survey notes, rerunning code, interpreting QC outputs, and resolving final issues | 2–4 hrs | Drafts documentation, accelerates debugging, summarizes QC findings, and distinguishes likely issues from acceptable gaps | Approve final documentation, resolve remaining exceptions, and sign off the survey | 1–2 hrs |

These ranges should be understood as indicative rather than fixed. Their purpose is to illustrate the channel through which AI changes the workflow: not by removing the need for expertise, but by reducing the time devoted to preparation, first-pass coding, and iterative review. This also helps clarify why the distinction between a standing context and a job context is operationally important. The architecture is effective precisely because it separates stable rules from survey-specific interpretation, allowing each type of knowledge to be brought to bear where it is most useful.

---

## Why This Division Works

The boundary between the two layers reflects a real distinction in the work:

- **Stable knowledge** (the manual, the template, the quality checks) changes rarely and applies universally. It belongs in the standing context so it is never forgotten, misremembered, or inconsistently applied.

- **Survey-specific knowledge** (what this NSO calls things, what went wrong last time, what the questionnaire looks like) is unique to each job. Loading it fresh per survey means the AI is always working from the actual documentation, not a generalized assumption.

The standing context is what makes junior consultants consistent. The job context is what makes them accurate.

---

## What This Changes

| Today | With AI assistance |
|---|---|
| 3.5–5 days per survey | Est. 40% reduction for first-year surveys |
| Subsequent years in a series: similar effort | Est. 60–70% reduction once first year validated |
| Quality depends on consultant experience | Quality checks are systematic, not consultant-dependent |
| Error corrections happen post-publication | Iterative checking catches issues earlier |
| Onboarding new consultants takes months | Standing context encodes senior knowledge from day one |

---

## What This Is Not

This is not a generic AI assistant applied to a data problem. The GLD has properties that make it unusually well-suited for this approach:

- **A formal specification**: the manual defines what correct output looks like
- **Verifiable ground truth**: the quality checks and correction history provide an objective evaluation standard
- **Structured versioning**: the folder and naming conventions make the full history machine-readable
- **A clear human-in-the-loop role**: approval, judgment on edge cases, and sign-off remain with the consultant

This means the system can be evaluated rigorously — not just "does it seem reasonable" but "does it pass the quality checks and match the manual."

---

## Open Questions for Development

1. **Manual as living document**: As the standing context improves, how do updates to the GLD manual propagate into the AI system? The manual should be the single source of truth.

2. **Handling truly novel surveys**: When a survey has no history and unusual structure, the job context is thin. What is the right escalation path?

3. **Language**: NSO documentation is often not in English. Does the system need multilingual capability, or is the consultant always the translation layer?

4. **Tooling**: The harmonization is done in Stata. The AI should generate, review, and check Stata code — not just prose descriptions of what to do.

---

*Document version: draft for internal discussion*
*Repository: github.com/worldbank/gld*
