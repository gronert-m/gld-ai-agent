---
name: gld-language-style
description: Use when drafting or revising GLD reports, Country Survey Details, coding issue notes, GLD versus GMD or SARMD comparison notes, review comments, or any user-facing GLD documentation. Keeps prose plain, evidence-bound, concrete, and aligned with GLD house style, with no em-dashes or over-polished AI register.
---

# GLD Language Style

## Purpose

Write GLD documentation for a smart, busy reader who needs to understand the data, not the agent's workflow.

The prose should sound like practical survey documentation. It should be clear enough for a report-to-code agent, but still readable to a data user.

## Core Voice

- Use plain, neutral, explanatory prose.
- Front-load the point, then give the evidence.
- Prefer concrete survey facts, variable names, counts, years, and questionnaire meanings over abstract summaries.
- Keep caveats tied to evidence. Say `not identified in the available materials` rather than guessing.
- Vary sentence length. Uniform medium-length sentences often sound generated.
- Stop when the point is made. Do not add a closing summary that repeats the opening.

## CSD And Report Texture

For Country Survey Details and report sections:

- Write for users of the harmonized data, not for coders reading a diff.
- State survey facts first: what the survey is, what it covers, where the data are, sampling, representativeness, and major caveats.
- Include a caveat only when it affects interpretation, comparability, or availability of a GLD variable.
- Keep implementation detail out of CSD intros unless it changes how users should interpret the harmonized data.
- Use tables when they make mappings, years, or classification systems easier to read.
- Do not manufacture balance. If one issue matters and another does not, say so through emphasis and length.

Good CSD caveat rhythm:

```text
The issue is [short statement]. In the questionnaire or raw data, [category or variable meaning]. The GLD [coding or documentation choice]. This means [practical consequence for users].
```

## GLD Versus GMD Or SARMD Notes

This is the canonical home of the GLD-versus-comparator template. Other GLD skills (`gld_csd`, `gld-coding-issue-notes`, `gld-report-review`) point here rather than restating it.

When comparing GLD with GMD, SARMD, an older GLD version, or another source, explain the difference by meaning, not by code alone.

Use this order:

1. State the practical issue.
2. Explain the questionnaire categories or raw variable meanings.
3. State the GLD or preferred coding.
4. State the comparator coding or observed comparator treatment.
5. Explain the consequence.

Do not write only:

```text
GLD uses X, while GMD uses Y.
```

Write:

```text
The GMD coding of [variable] in [survey/year] leaves [group] uncoded. In the questionnaire, [code] means [plain meaning]. The GLD codes [group] as [mapping]. GMD, by contrast, [comparator treatment], which means [practical consequence].
```

If there is no comparator, use:

```text
The issue in [variable] for [survey/year] is [short statement]. In the questionnaire, [code or category meaning]. The GLD [coding choice]. This means [practical consequence or caveat].
```

## Word Choice

Use the plain word.

- Use `use`, not `utilize`.
- Use `show`, not `demonstrate`, unless the stronger word is warranted.
- Use `help`, not `facilitate`.
- Use `about`, not `approximately`, unless precision matters.
- Use `variable`, not `field`, when referring to a data column.
- Use `given`, not `delivered`.

Avoid connective-tissue filler unless it genuinely changes the argument:

- `moreover`
- `furthermore`
- `additionally`
- `notably`
- `importantly`
- `it is worth noting`
- `that said`
- `plays a crucial role`
- `testament to`
- `navigate the landscape`
- `delve into`
- `underscore`
- `leverage` as a verb
- `robust` when it only means good
- `holistic`
- `multifaceted`
- `seamless`

Filler rewrite example:

```text
Bad:  Moreover, it is worth noting that the weights play a crucial role in producing robust national estimates, and additionally the survey leverages a multifaceted sampling design.
Good: The raw weights expand the sample to national totals. The survey uses a stratified two-stage design.
```

## Punctuation And Shape

- Do not use em-dashes. Use commas, parentheses, colons, or separate sentences.
- Do not force rule-of-three phrasing. Use one, two, or four items if that is what the evidence supports.
- Use semicolons rarely. Most semicolons in GLD documentation should be separate sentences.
- Do not use bold-word bullet soup to make ordinary prose look structured.
- Use bullets for real lists, not as a substitute for thinking through paragraph order.

## Evidence And Stance

- Match confidence to evidence.
- Do not hedge and boost in the same sentence. Write `this suggests` or `this shows`, not `this clearly suggests`.
- If evidence is thin, say why: `This is suggestive rather than conclusive because only four observations are affected.`
- If a claim is inferred, say what it is inferred from.
- If source text is not in English, show the original wording and add an English translation.
- Do not hide uncertainty in vague language. Name the missing document, variable, or count.

## Avoid

- `Let us dive in`
- `Here is the key takeaway`
- `In conclusion`
- `There are several factors to consider`
- code narration with no interpretation
- local path explanations in user-facing CSD text
- claims about classifications, representativeness, or questionnaire intent without evidence

## Final Check

Before finalizing GLD prose:

- The main point appears before supporting detail.
- Every important claim is tied to evidence or marked as not identified.
- The text explains people, categories, or survey concepts, not just variable names.
- No em-dashes remain.
- No filler transition is doing work that a direct sentence could do better.
- The paragraph would make sense to a non-coder who uses harmonized survey data.
