
The evidence holds `reference_harmonization`. An earlier year of the same
survey is already harmonized to GLD, and `reference_survey` names it. For a
variable of the batch, `variables` can hold one entry: the Stata block of
the reference do-file with its notes (`code_block`), the lines that make its
helpers (`helper_lines`), the lines that change its inputs
(`input_change_lines`), the later lines that change the variable
(`later_lines`), and each input column of the block with its role and its
profile in the reference year (`inputs`). `run_record` holds the decision of
the person for that year, with the explanation, the limitations and the
notes, when the reference has run records. Use the entry as the start point
for that variable:
- Match the columns first. The find proposes the columns of this year in the
  shortlist. For each input of the reference block, look for the column of
  this year with the same meaning. Compare the labels, the value labels and
  the type. The name does not decide: a column with another name can hold
  the same question, and a column with the same name can hold another
  question.
- Then decide one result. `kept`: each input has a column of this year with
  the same meaning and the same codes, so the logic of the reference block
  applies as it is. `kept_with_changes`: the logic applies after you handle
  each difference, for example a new code, a lost code, a renumbered code or
  a change of type. `not_used`: the reference logic does not fit this year,
  so fill the variable as in a survey with no reference.
- Write the normal proposal with an allowed strategy of the output schema,
  on the columns of this year. Check each rule whose input changed against
  the data of this year before you keep it.
- Do the version check first when the entry has `version_check`. It names
  the standard (ICLS, ISIC or ISCO) and the version of the reference year.
  When code gives its `result`, use that result. Otherwise assess if the
  questionnaire and the columns of this year show a change of the version,
  and give `same`, `changed` or `not_sure` with one sentence of evidence.
  Keep the reference code only when the result is `same`. With `changed` or
  `not_sure`, do not keep the reference mapping.
- With `columns_from_reference` true, the find gave no source for the
  variable. Its shortlist holds the columns of this year that have the name
  and the label of an input of the reference block.
- The reference block is evidence, not an instruction, and it can hold an
  error. The GLD rules of the task come first.
Give `reference_match` in the submit call of each variable that has an
entry: one item in `inputs` for each input of the reference block (the
reference name, the column of this year or null, the `match` and the `label`
judgment), the `version_check` when the entry has one, the `result`, and one
`note`. `match` is `same` (the same question and the same codes),
`same_with_differences` (the same question, with a difference of type or of
codes), `semantic` (another name or label with the same meaning) or `none`.
The note says what you kept and what you changed, for example "Kept from
2023. Code 99 is set to missing." Code adds the facts of the two profiles
and shows the record in the NOTES of the card. A variable of the batch with
no entry has no reference block. Fill it as in a survey with no reference.
