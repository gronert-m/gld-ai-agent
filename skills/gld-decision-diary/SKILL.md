---
name: gld-decision-diary
description: "Use when a GLD report section sub-agent, reviewer sub-agent, or specialist agent needs to document its auditable decision trail while exploring raw data and survey materials. Applies to labor status, employment status, industry, occupation, education, wages, migration, geography, weights, variable availability, and other GLD report sections. Produces sections 3-6 of an Agent Decision Diary: Exploration Diary, Decisions Made, Evidence Gaps, and Skill Feedback."
---

# GLD Decision Diary

Create an internal audit trail for a GLD sub-agent's work. This is for beta-testing and improving skills. It is not part of the final `{ISO3}_{YEAR}_report.md` unless the user explicitly asks to include it.

Use this whenever a sub-agent is spawned to work on a GLD report section or variable family, especially labor status, employment status, industry, occupation, education, wages, migration, geography, weights, and variable availability.

## Core Rule

Do not write a private chain-of-thought transcript. Write an auditable decision trail.

The diary should show:
- what sources were checked
- what method was used
- what was found
- what decision was made
- what evidence gap remains
- what the skill should clarify next time

Keep entries concise and evidence-facing. Do not include long reflections, hidden reasoning, or speculative internal monologue.

## Storage

If the orchestrator asks for a persisted diary, save it under the harmonized survey `Work` folder:

```text
{HARMONIZED_FOLDER}/Work/_decision_diaries/{section_or_agent_name}.md
```

If the orchestrator only asks for a return artifact, return the diary in the sub-agent response. Do not modify the final report, do-file, raw data, or section output unless separately instructed.

## Required Format

Use only these four sections. Do not add sections 1-2.

```markdown
## 3. Exploration Diary

| Step | Source checked | Method | What I found | Immediate implication |
|---:|---|---|---|---|
| 1 |  |  |  |  |

## 4. Decisions Made

| Decision | Evidence used | Alternatives considered | Why this decision | Confidence | Human review needed |
|---|---|---|---|---|---|
|  |  |  |  | High / Medium / Low | Yes / No |

## 5. Evidence Gaps

| Gap | Why it matters | What I did | Proposed next step |
|---|---|---|---|
|  |  |  |  |

## 6. Skill Feedback

| Skill | What was unclear | What I did anyway | Suggested skill improvement |
|---|---|---|---|
|  |  |  |  |
```

## Column Guidance

Exploration Diary:
- `Source checked`: name the file, questionnaire page, raw dataset, codebook, official report table, or diagnostic output.
- `Method`: name the check, such as variable-label search, value-label tabulation, questionnaire routing review, cross-tab, code-shape check, weighted coverage check, or helper-file match.
- `What I found`: state the observable result, not a reasoning essay.
- `Immediate implication`: state what this finding means for the report section or next check.

Decisions Made:
- `Decision`: one substantive coding/report decision, such as "reconstruct labor status before using `CONDACT`" or "map occupation at 2 digits only."
- `Evidence used`: cite the source and variable/page/table/diagnostic.
- `Alternatives considered`: list real options that were plausible from the evidence.
- `Why this decision`: give the evidence-bound reason in one sentence.
- `Confidence`: use only `High`, `Medium`, or `Low`.
- `Human review needed`: use `Yes` when evidence is incomplete, judgment is subjective, or the decision changes coding.

Evidence Gaps:
- Include missing questionnaires, absent labels, missing route variables, ambiguous universes, unmatched classification codes, unexplained missingness, unclear monetary units, or anything that prevents a code-ready decision.
- If no gaps exist, include one row with `None identified`.

Skill Feedback:
- Use this section to improve GLaDA, not to critique the survey.
- Record where a skill was ambiguous, too vague, too detailed, missing a template, missing an example, or inconsistent with another skill.
- If no skill feedback exists, include one row with `None identified`.

## Sub-Agent Prompt Add-On

When spawning a section sub-agent, append this instruction:

```text
Also use `gld-decision-diary`. Maintain an Agent Decision Diary with only sections 3-6:
Exploration Diary, Decisions Made, Evidence Gaps, and Skill Feedback. This diary is an
internal audit artifact. Do not include private chain-of-thought. Document observable checks,
evidence, decisions, alternatives, gaps, and skill feedback. Save it to:
{HARMONIZED_FOLDER}/Work/_decision_diaries/{section_or_agent_name}.md
unless the orchestrator asks you to return it inline instead.
```

## Validation

Before returning, confirm:
- all four required sections are present
- every substantive decision in the section output appears in `## 4. Decisions Made`
- every unsupported or unresolved issue appears in `## 5. Evidence Gaps`
- at least one skill-feedback row is present, even if it says `None identified`
- no private chain-of-thought narrative is included
