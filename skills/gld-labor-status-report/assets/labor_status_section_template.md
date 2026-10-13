<!--
Template for the "# Labor status" report section.
Copy this skeleton into the report and fill it from the questionnaire route, raw data,
and (only as a comparison/check) the do-file. Do NOT change the listed table columns.

Per-column guidance: each column note below first describes GENERICALLY what belongs in
the cell, then gives a labelled country EXAMPLE. The examples are illustrations of the
*shape* of an answer, never a fixed answer to copy.

Counts are unweighted unless the user explicitly asks for weighted counts.
If a raw label is not in English, keep the original and add an English-translation column
immediately after the raw-label/raw-meaning column (the only permitted extra column).
-->

# Labor status

## Minimum labor age

<!--
GENERIC: state the questionnaire labor-module age range, the minimum observed age with a
nonmissing first labor question in the raw data, whether the two agree, the count of
age-eligible people missing the first labor question, and whether any below-minimum-age
people appear in the labor module.
EXAMPLE (illustrative shape only): "The main labor questionnaire is for household members
aged 15 and above. This is consistent with the raw data: the minimum age with nonmissing
A1 is 15, no person below 15 has nonmissing A1, and 41,302 people aged 15+ have observed A1.
There are 318 people aged 15+ with missing A1; these are the high-missingness age-eligible
records noted in the weights and observations section."
-->

## Employment

<!--
GENERIC paragraph: one sentence naming the questionnaire route the employment definition
follows (main-job / job-count / occupation module), plus one sentence on market orientation
or temporary absence ONLY if relevant.
-->

| Employment block | Questionnaire logic | Cases |
|---|---|---:|
<!--
Column guidance:
- Employment block: GENERIC mutually-exclusive block name, ordered by questionnaire flow.
  EXAMPLE: "Worked for pay or profit in reference week".
- Questionnaire logic: GENERIC plain-language raw condition with variable names where useful.
  EXAMPLE: "A2 = yes (did any work for pay)".
- Cases: GENERIC unweighted count for the block. EXAMPLE: 18,994.
Add a final total row equal to the sum of the mutually-exclusive blocks above.
-->
| Total employed from employment blocks |  |  |

<!-- Add ONLY when own/family-use production is asked and excluded: -->
| Own-use production check | Cases |
|---|---:|
<!-- EXAMPLE row label: "Own/family-use agricultural production not counted as employment" | 902 -->

## Unemployment

<!--
GENERIC paragraph: state whether the questionnaire route is conceptually consistent with the
ILO rule (not employed + looking for work or future starter + available to work) using the
survey's own reference periods; if it differs, flag the difference.
-->

| Unemployment component | Cases |
|---|---:|
<!--
Column guidance:
- Unemployment component: GENERIC ILO-style component, with the survey's reference period.
  EXAMPLE: "Looking for work / tried to start business in last 4 weeks".
- Cases: GENERIC unweighted count. EXAMPLE: 1,204.
Keep the "Future starters" row even if it is 0.
-->
| Looking for work / tried to start business in [reference period] |  |
| Future starters |  |
| Looking for work or future starter |  |
| Available to work within [availability period] |  |
| Looking for work or future starter and available to work |  |

<!--
========================================================================================
OPTIONAL: Summary labor-status comparison + mismatch review.
Include the two tables below ONLY when the raw data retain a summary labor/activity-status
variable (e.g. CONDACT). Reconstruct employed/unemployed from the questionnaire route FIRST;
use the summary variable only as a diagnostic comparison or a justified fallback.
========================================================================================
-->

### Summary labor-status comparison

| Summary labor status | Constructed employed | Constructed unemployed | Constructed residual/not LF | Constructed missing/unclear | Total |
|---|---:|---:|---:|---:|---:|
<!--
- Summary labor status: GENERIC raw summary category/code. EXAMPLE: "Employed (CONDACT=1)".
- The four constructed columns: GENERIC cross-tab counts of that summary category against
  the reconstructed buckets. EXAMPLE: 18,800 / 60 / 110 / 24.
Diagonal cells = agreement; off-diagonal cells = audit groups for the mismatch review.
-->

### Mismatch review

| Mismatch group | Raw questionnaire pattern | Cases | Interpretation | Coding implication |
|---|---|---:|---|---|
<!--
- Mismatch group: GENERIC off-diagonal description. EXAMPLE: "Summary employed, reconstructed not employed".
- Raw questionnaire pattern: GENERIC key raw responses behind the cell. EXAMPLE: "A2=no, A3=no, CONDACT=1".
- Cases: GENERIC count. EXAMPLE: 60.
- Interpretation: GENERIC why flagged. EXAMPLE: "Summary variable captures a valid temporary-absence edge case".
- Coding implication: one of "Use buckets" / "Use summary fallback" / "hold". EXAMPLE: "Use buckets".
-->
