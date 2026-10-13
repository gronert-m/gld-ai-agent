<!--
Template for the "# Wages" report section.
Copy this skeleton into the report and fill it from the questionnaire and raw data; use the
do-file only as a comparison/check. Do NOT change the listed table columns.

Per-column guidance: each column note first describes GENERICALLY what belongs in the cell,
then gives a labelled country EXAMPLE. Examples illustrate the *shape* of an answer, never a
fixed answer to copy.

Counts are unweighted unless the user explicitly asks otherwise.
If a raw label is not in English, keep the original and add an English-translation column
immediately after the raw-label/source-wording column (the only permitted extra column).
-->

# Wages

## Wage universe and concept

<!--
GENERIC paragraph answering: who is asked the wage question; main job / secondary job / both;
employees only or also employers/self-employed; earnings concept; time unit; currency and raw
monetary scale; whether in-kind/bonuses/business profits are included; and any adjacent non-wage
income sources (e.g. net business income) that should be included.
EXAMPLE shape: "The questionnaire asks paid employees about gross monthly cash earnings from the
main job. This supports coding wage_no_compen for paid employees. The question does not include
business profits. A separate net business income source is available and is included because it
is wage-adjacent and has a comparable monthly frequency."
-->

## Monetary unit and transformations

<!-- State the monetary unit before any coding rule. Mandatory even when no transformation is needed. -->

| Component | Raw variable | Currency | Raw scale/unit in source | Transformation for `wage_no_compen` / `wage_no_compen_2` | Evidence |
|---|---|---|---|---|---|
<!--
Column guidance:
- Component: GENERIC earnings component, main and secondary as separate rows when both exist.
  EXAMPLE: "Main-job cash earnings".
- Raw variable: GENERIC raw source name. EXAMPLE: "C12_amount".
- Currency: GENERIC stated currency, or "not stated" if absent. EXAMPLE: "local currency".
- Raw scale/unit in source: GENERIC scale. EXAMPLE: "thousand tugriks" / "cents" / "local currency units".
- Transformation: GENERIC action. EXAMPLE: "Use as reported" / "Multiply by 1,000" / "Divide by 100"
  / "Convert to local currency using [source/rate]" / "Exclude because scale/frequency not comparable".
  If the same transformation applies to wage_no_compen_2, say so explicitly here.
- Evidence: GENERIC source for the currency/scale. EXAMPLE: "value label states 'thousand MNT'".
If currency or scale is not stated, write "not stated" and add a hold or validation rule.
-->

## Exact and bracketed earnings

| Raw source | Meaning | Observed cases | Coding implication |
|---|---|---:|---|
<!--
Column guidance:
- Raw source: GENERIC raw variable. EXAMPLE: "C12_status".
- Meaning: GENERIC role. EXAMPLE: "Exact wage response status".
- Observed cases: GENERIC unweighted count. EXAMPLE: 14,902.
- Coding implication: GENERIC action. EXAMPLE: "Use exact value where status = reported".
-->

<!-- Include the bracket mapping table only when brackets exist: -->
| Raw bracket variable | Raw code | Raw label | Point value or imputation use |
|---|---:|---|---|
<!--
- Raw bracket variable: GENERIC name. EXAMPLE: "C13_bracket".
- Raw code: GENERIC bracket code. EXAMPLE: "3".
- Raw label: GENERIC bracket range label (translated if needed). EXAMPLE: "500,001-750,000".
- Point value or imputation use: GENERIC rule. EXAMPLE: "Impute from exact reporters in same bracket".
Do not automatically use midpoints; state whether bracket values are imputed from exact reporters
or converted to midpoint/lower bound. Do not invent an upper bound for an open-ended top bracket.
-->

## Proposed wage construction

The proposed construction is:

| Step | Rule |
|---|---|
<!--
Each Step is fixed; each Rule is GENERIC code-ready prose with a country EXAMPLE shape.
- Monetary unit and scale  -> EXAMPLE: "Multiply raw thousand-MNT amount by 1,000 to local currency units".
- Exact values             -> EXAMPLE: "Use C12_amount where C12_status = reported".
- Bracket-only values      -> EXAMPLE: "For bracket-only reporters, assign donor-cell mean of exact reporters".
- Donor cells / midpoint   -> EXAMPLE: "Donor cells = bracket x empstat; fall back to bracket midpoint if <10 donors".
- Business/self-employment income -> EXAMPLE: "Include net business income (monthly) for self-employed".
- In-kind income           -> EXAMPLE: "Exclude in-kind; frequency not reconcilable".
- Universe restriction     -> EXAMPLE: "Restrict to the approved wage/income universe".
- `unitwage`               -> EXAMPLE: "Set unitwage = monthly".
- Secondary-job earnings   -> EXAMPLE: "Code wage_no_compen_2 from C20 on the same rule" / "Not available".
- `unitwage_2`             -> EXAMPLE: "Set unitwage_2 = monthly" / "Leave missing".
-->
| Monetary unit and scale |  |
| Exact values |  |
| Bracket-only values |  |
| Donor cells / midpoint |  |
| Business/self-employment income |  |
| In-kind income |  |
| Universe restriction |  |
| `unitwage` |  |
| Secondary-job earnings |  |
| `unitwage_2` |  |

## Wage validation checks

| Check | Expected result |
|---|---|
<!--
- Check: fixed validation item (see SKILL.md for the required list).
- Expected result: GENERIC pass condition. EXAMPLE: "0 nonmissing wage_no_compen outside the approved universe".
-->
