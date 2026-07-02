<!--
Template for the "# Education" report section.
Copy this skeleton into the report and fill it from the questionnaire and raw data; use the
do-file only as a comparison/check. Do NOT change the listed table columns.
Replace [country - year] with the actual country and year (e.g. "Mongolia 2023").

Per-column guidance: each column note first describes GENERICALLY what belongs in the cell,
then gives a labelled country EXAMPLE. Examples illustrate the *shape* of an answer, never a
fixed answer to copy.

Counts are unweighted unless the user explicitly asks otherwise.
If a raw label is not in English, keep the original and add an English-translation column
immediately after the raw-label column (the only permitted extra column).
-->

# Education

## Education system

<!--
GENERIC country-context paragraph (before the dataset mapping) answering: the broad structure
of the country education system around the survey year; which levels correspond roughly to
primary, lower/secondary, upper/high school, vocational/post-secondary, and tertiary; any
national naming convention that affects mapping (e.g. "secondary" vs "high school"); and
whether the source is country-specific and relevant for the survey year. Cite the source if
looked up online.
-->

## Education age

<!--
GENERIC paragraph answering: the minimum education age in the questionnaire; the minimum
observed age with nonmissing education information in the raw data; whether the two agree; and
counts of any below-age education records or age-eligible people with missing education.
EXAMPLE shape: "The questionnaire asks education questions for household members aged 6 and
above. This is consistent with the raw data: the minimum age with nonmissing EDUC is 6. There
are 214 age-eligible respondents with missing education information."
If the questionnaire states no minimum age, say so and use the raw minimum observed age as data
evidence, not as a questionnaire rule.
-->

## Education information in the [country - year] dataset

<!--
GENERIC paragraph answering: which raw variable(s) capture highest educational attainment;
whether attainment is asked for all respondents, only current attendees, only non-attendees, or
through separate attendee/non-attendee variables; how separate variables are combined; any
important education sources not to ignore (completed grade, current grade, highest diploma,
literacy, attendance); and what the full raw education ladder looks like before mapping.
-->

| Raw educat variable | Raw variable code | Raw educ var label | `educat7` mapping |
|---|---|---|---|
<!--
Column guidance:
- Raw educat variable: GENERIC raw variable name. If two raw variables are needed, include both
  names across their respective rows. EXAMPLE: "EDUC_LEVEL".
- Raw variable code: GENERIC raw category code. EXAMPLE: "4".
- Raw educ var label: GENERIC raw value-label wording (translated if needed). EXAMPLE: "High school".
- educat7 mapping: GENERIC target GLD educat7 label (not just a number unless the user asks for
  numeric-only). EXAMPLE: "5 Secondary complete". If a category cannot be mapped cleanly, write
  "Missing / unresolved" and explain briefly.
Include one row per raw category used to construct educat7. Do not collapse raw categories in the
report table unless they are literally the same label and mapping.

GLD educat7 labels:
  1 No education
  2 Primary incomplete
  3 Primary complete
  4 Secondary incomplete
  5 Secondary complete
  6 Higher than secondary but not university
  7 University incomplete or complete
-->
