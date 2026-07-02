<!--
Template for the "# Employment status and sector" report section.
Copy this skeleton into the report and fill it from the questionnaire and raw data; use the
do-file only as a comparison/check. Do NOT change the listed table columns.

Per-column guidance: each column note first describes GENERICALLY what belongs in the cell,
then gives a labelled country EXAMPLE. Examples illustrate the *shape* of an answer, never a
fixed answer to copy.

Counts are unweighted unless the user explicitly asks otherwise.
If a raw label is not in English, keep the original and add an English-translation column
immediately after the raw-label column (the only permitted extra column).
-->

# Employment status and sector

## Secondary activity information

<!-- GENERIC paragraph: whether a secondary-job module exists, whether there is a secondary-job
     trigger, and which secondary details are available. -->

| Secondary activity item | Raw variable(s) | Universe / trigger | Observed cases | Coding implication |
|---|---|---|---:|---|
<!--
Column guidance:
- Secondary activity item: GENERIC item. Include rows for the secondary-job trigger, empstat_2,
  ocusec_2, secondary industry/occupation, secondary hours, and secondary earnings when present
  or explicitly absent. EXAMPLE: "Secondary-job employment status (empstat_2)".
- Raw variable(s): GENERIC raw source name(s). EXAMPLE: "B7_status".
- Universe / trigger: GENERIC who is asked. EXAMPLE: "Holders of a second job (B1=yes)".
- Observed cases: GENERIC unweighted count. EXAMPLE: 1,830.
- Coding implication: GENERIC downstream action. If the detail is absent, use "Leave missing";
  if present, name the downstream GLD variable. EXAMPLE: "Code empstat_2".
-->

## Employment status

<!--
GENERIC paragraph answering: which raw variable(s) map to empstat; which (if any) map to
empstat_2; whether the mapping is for main job, secondary job, or both; whether the universe is
employed respondents only; and whether any categories are corrected using another variable
(e.g. local-unit employee count or incorporation status).
-->

| Raw empstat variable | Raw variable code | Raw variable label | GLD `empstat` / `empstat_2` mapping |
|---|---|---|---|
<!--
Column guidance:
- Raw empstat variable: GENERIC raw variable name. EXAMPLE: "B5_status".
- Raw variable code: GENERIC raw category code. EXAMPLE: "1".
- Raw variable label: GENERIC raw value-label wording (translated if needed). EXAMPLE: "Wage worker".
- GLD empstat / empstat_2 mapping: GENERIC target GLD label (not just a number unless the user asks
  for numeric-only), with any condition/correction stated. EXAMPLE: "1 Paid employee".
Include one row for each observed raw value-label category that is used, excluded, set to missing,
or left unresolved in the empstat construction. If multiple raw variables are used to construct
empstat or empstat_2, break down the observed categories separately for each source variable. If a
category is set to missing or unresolved, say so explicitly in the mapping cell.

GLD empstat labels:
  1 Paid employee
  2 Non-paid employee
  3 Employer
  4 Self-employed
  5 Other, workers not classifiable by status
-->

## Sector of activity

<!--
GENERIC paragraph answering: which raw variable(s) map to ocusec; which (if any) map to ocusec_2;
whether the mapping is for main job, secondary job, or both; whether the questionnaire/value label
distinguishes public, private, state-owned, NGO, international organization, foreign embassy, or
other ownership; and whether public and state-owned are distinguishable or combined.
-->

| Raw ocusec variable | Raw variable code | Raw variable label | GLD `ocusec` / `ocusec_2` mapping |
|---|---|---|---|
<!--
Column guidance:
- Raw ocusec variable: GENERIC raw variable name. EXAMPLE: "B6_sector".
- Raw variable code: GENERIC raw category code. EXAMPLE: "2".
- Raw variable label: GENERIC raw value-label wording (translated if needed). EXAMPLE: "Private firm".
- GLD ocusec / ocusec_2 mapping: GENERIC target GLD label, with grouping noted. EXAMPLE: "2 Private, NGO".
Include one row for each observed raw category used to construct ocusec or ocusec_2. If multiple
raw variables are used, break down the observed categories separately for each source variable. If
categories such as NGO, foreign embassy, or international organization are grouped with private,
say so. If a category is set to missing or unresolved, say so explicitly.

GLD ocusec labels:
  1 Public Sector, Central Government, Army
  2 Private, NGO
  3 State owned
  4 Public or State-owned, but cannot distinguish
-->
