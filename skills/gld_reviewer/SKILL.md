---
name: gld_reviewer
description: "Use when the user wants a reviewer-style audit of GLD harmonizations: inspect harmonized outputs for odd values and year-to-year breaks, inspect do-files for template/structure irregularities, and trace serious issues back to raw data and questionnaires."
---

# GLD Reviewer

Use this skill when the user asks to review a country or survey rather than to harmonize it from scratch.

## Review mindset

Prioritize findings:

- bugs
- methodological risks
- suspicious year-to-year changes
- GLD compliance problems
- missing documentation that affects interpretation

Do not lead with a summary. Lead with concrete issues.

## Review workflow

### 1. Start from the harmonized output

Inspect the saved `.dta` first.

Check:

- presence and nonmissingness of core GLD variables
- obvious code-like values in variables that should be amounts
- suspicious all-missing or dropped variables
- adult versus child `lstatus` coverage
- strange distributions in wage, geography, education, or occupation

### 2. Compare across years when a series exists

Look for sharp breaks in:

- employment, unemployment, and non-LF shares
- wage coverage
- education distributions
- urban share
- presence or absence of metadata fields

Not every break is a bug, but every large break should be explained.

### 3. Inspect the do-file structure

Check GLD compliance:

- unresolved preamble placeholders
- broken or removed HTML-style tags
- edits outside tagged blocks
- stripped labels or note blocks
- version-control misuse
- blocks that are coded in one place and overwritten later

### 4. Trace back to raw data

If something looks wrong in the harmonized output:

- inspect the raw variable distribution
- inspect the questionnaire wording or skip pattern
- decide whether the problem is:
  - a coding bug
  - a source-data limitation
  - a defensible but undocumented approximation

## Typical high-value findings

- wage variable contains response codes instead of amounts
- geography variable says one thing in the do-file and another in the saved data
- metadata fields left blank in some years but not others
- derived unemployment differs from reconstructed unemployment because future starters are missing
- occupation or industry codes are being forced into a classification they do not support

## Output style

Report findings with:

- severity first
- file and line references where possible
- a short explanation of why it matters
- open questions only after the findings

If no serious issue is found, say that explicitly and note any residual uncertainty.
