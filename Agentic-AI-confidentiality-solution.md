# Can agentic AI accelerate GLD harmonization without exposing confidential microdata?

## GLD harmonization is high-value but labor-intensive

GLD harmonization is labor-intensive because harmonizers must manually interpret survey questionnaires, codebooks, variable labels, skip patterns, and country-specific data structures.

Agentic AI could accelerate this process by helping harmonizers:

- identify candidate variables for GLD concepts
- interpret questionnaire logic
- map raw variables to GLD variables
- draft first-pass Stata code
- generate evidence logs and review checklists
- flag ambiguous cases for human judgment

## The main constraint is data governance

The current operating model creates two constraints. First, the World Bank does not yet have a fully available approved agentic AI subscription or API workflow for this type of work. Second, confidential survey microdata cannot be uploaded to public or unapproved AI systems.

**AI can help with GLD harmonization, but it should not see row-level confidential data.** A naive approach would either violate data governance rules or make the AI too disconnected from the actual survey structure to be useful.

## A metadata-only workflow solves the core tension

The practical solution is to build a **metadata-only AI workflow**.

Instead of sending raw microdata to AI, a local script runs inside the secure World Bank environment and produces a disclosure-controlled metadata package. The AI then works from this metadata, questionnaire logic, and GLD harmonization rules.

The raw data stays secure. The AI sees only structured descriptions of the data.

## The workflow has four components

1. **Local metadata extraction**

   A script runs inside the secure environment and creates a survey metadata file with:

   - variable names
   - variable labels
   - value labels
   - storage types
   - formats
   - missingness
   - number of distinct values
   - numeric ranges, where disclosure-safe
   - rule-based tags such as binary, categorical, continuous, ID-like, weight-like, or date-like

2. **Questionnaire logic extraction**

   A second input summarizes the relevant questionnaire flow, especially for labor status:

   - who is asked each question
   - what each question measures
   - response categories
   - skip patterns
   - employment, job search, and availability logic

3. **AI-assisted GLD mapping**

   The AI uses the metadata, questionnaire logic, and GLD rules to produce:

   - candidate GLD variable mappings
   - confidence levels
   - evidence notes
   - uncertainty flags
   - draft Stata code
   - QC checks for human review

4. **Human validation**

   The harmonizer reviews the AI output, checks the raw data locally, resolves ambiguities, and finalizes the harmonized code.

## Division of labor

The workflow should separate facts from judgment.

| Layer | Produced by | Role |
|---|---|---|
| Factual metadata | Local code | Extract variable names, labels, value labels, types, missingness, ranges |
| Rule-based tags | Local code | Identify binary, categorical, continuous, ID-like, weight-like, date-like variables |
| Semantic interpretation | AI | Suggest GLD domains, candidate mappings, evidence, confidence, and uncertainty |
| Final harmonization | Human | Validate mappings, inspect raw data, run checks, finalize code |


## Governing principles

- **No row-level data to AI**
- **Metadata-only by design**
- **Facts before interpretation**
- **AI recommends; humans decide**
- **Every mapping needs evidence**
- **Uncertainty should be flagged, not guessed**
- **Disclosure control should be built into the extractor**
- **The full workflow should leave an audit trail**

## Minimum viable product

Start with one already-harmonized labor force survey.

The MVP should test whether AI can reproduce the core GLD labor-status mapping using only:

```text
survey_metadata.csv
value_labels.csv
questionnaire_labor_logic.md
gld_mapping_instructions.md
