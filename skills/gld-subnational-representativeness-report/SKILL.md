---
name: gld-subnational-representativeness-report
description: Use when adding or recreating the Subnational ID section of a GLD intake/report Markdown file. Focuses on how the official survey report presents estimates geographically, what subnational level the survey appears representative for, and how raw geography aligns with the country's administrative structure.
---

# GLD Subnational Representativeness Report

## Purpose

Create a concise report section explaining the recommended subnational ID and survey representativeness level.

The emphasis is not merely which raw geography variable exists. The key question is: at what geographic level does the official report present estimates?

Use alongside:

- `gld_subnational_ids` for GLD `subnatid1`, `subnatid2`, `subnatid3`, and `subnatidsurvey` coding conventions.

## Placement

Add the section after `# Intake materials` or after `# Variable availability status`, depending on the report flow. If a report already has a geography paragraph in `# Weights and observations`, keep this section near that discussion.

Use this top-level heading:

```markdown
# Subnational ID
```

## Required evidence

Use three sources:

- official survey report or statistical release
- raw data geography variables and labels
- external administrative reference, preferably Statoids, to identify the country's administrative structure and relevant excluded units

The official report is the priority evidence for representativeness. Raw geography alone is not enough to claim survey representativeness.

If raw geography labels, administrative names, official-report geography labels, methodology text, or source categories are not in English, preserve the original wording and add a separate English translation in the report. For tables, add the English translation column immediately after the original raw-label, geography-label, or source-text column. This is the only permitted extra column when the table format says to use exactly the listed columns.

## Step 1: Describe country administrative structure

Start with a short paragraph:

```markdown
The [country] administrative structure is organized into [first-level units]. [Mention regions/provinces/states, autonomous areas, capital city status, or other special units.] [Mention any relevant administrative changes, territorial-control issues, or excluded administrative units.]
```

Rules:

- Use an external administrative reference such as Statoids for the general structure.
- Mention excluded units when they matter for survey interpretation.
- Do not overdo administrative history; include only what affects survey geography or coverage.
- If administrative structure changed near the survey year, state the timing and why it matters.

## Step 2: Describe official-report estimate geography

Read the official report and answer:

- Does it present estimates nationally only?
- Does it present estimates by urban/rural?
- Does it present estimates by first administrative level, such as region/province/state?
- Does it present estimates by first administrative level crossed with urban/rural?
- Does it present estimates by lower administrative levels?
- Are some tables more detailed than others?

Use concise prose:

```markdown
The official report details estimates by [national / urban-rural / region / region-by-urban-rural / other]. This suggests the published representativeness level is [recommended level], although [caveat if applicable].
```

## Step 3: Compare to raw geography

Check raw data geography variables and list observed units.

Use this table when helpful:

```markdown
| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|
```

If the raw data include an urban/rural variable, say whether it can be crossed with the recommended geography level.

## Step 4: State recommended GLD subnational fields

Use this table:

```markdown
| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` | [raw variable / missing] | [reason] |
| `subnatid2` | [raw variable / missing] | [reason] |
| `subnatid3` | [raw variable / missing] | [reason] |
| `subnatidsurvey` | [e.g., `subnatid1`, `urban`, `subnatid1 + urban`, blank] | [official-report representativeness evidence] |
```

When a recommended `subnatid*` field can be coded with both codes and names, state that the GLD string should use the `zero-padded code - name` format, for example `01 - Atlantida`.

Do not fill `subnatidsurvey` mechanically. It should reflect official-report representativeness, not just the deepest raw geography available.

## Step 5: Add `subnatid_prev` relevance paragraph

Add a short paragraph on whether a previous subnational classification needs to be recorded.

The paragraph should answer:

- What was the last major administrative-division change relevant to the country?
- When did it happen?
- Is it relevant for this survey year?
- Should `subnatid1_prev`, `subnatid2_prev`, or `subnatid3_prev` be coded?

Use an external administrative reference such as Statoids when possible.

Example:

```markdown
For `subnatid_prev`, the last major change to [country]'s first-level administrative structure was [change] in [year]. Because this occurred [N] years before the [survey year] survey, it is not relevant for the current-year harmonization, and `subnatid1_prev` can remain missing.
```

If the change happened close to the survey year or affects comparability with earlier rounds, state the affected units and recommend which `subnatid*_prev` field should be coded.

## Output skeleton

```markdown
# Subnational ID

The [country] administrative structure is organized into [description]. [Mention excluded units or relevant changes with source.]

The official report details estimates by [geographic level]. [Interpret representativeness.]

| Raw geography variable | Level represented | Observed units | Notes |
|---|---|---:|---|

| GLD field | Recommended coding | Rationale |
|---|---|---|
| `subnatid1` |  |  |
| `subnatid2` |  |  |
| `subnatid3` |  |  |
| `subnatidsurvey` |  |  |

For `subnatid_prev`, [short paragraph on last major administrative change and whether it matters for this survey year.]
```

## Guardrails

- Do not infer representativeness only from the presence of a raw geography variable.
- Do not assume urban/rural crossing is representative unless the official report or methodology supports it.
- Do not invent administrative names not present in raw labels or an external reference.
- If the official report is only an indicators release and lacks methodology, say so.
- If the official report presents tables by region but not by region crossed with urban/rural, recommend `subnatidsurvey = subnatid1`, not `subnatid1 + urban`.
- Do not code `subnatid*_prev` just because the country has historical administrative changes. Code it only when the change is relevant to the survey year or series comparison.
