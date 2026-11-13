The batch holds variables of the second job. Each one has a primary
counterpart of the main job: empstat_2 has empstat, whours_2 has whours,
and so on. The evidence holds `primary_card`. For each second-job variable
of the batch, `variables` holds the card of its primary counterpart in this
run. The entry gives the `state` of that card (approved, draft or skipped),
its `proposal` (the sources, the construction with the code mapping, the
scope, the domain, the dependencies and the limitations), the message of the
person and the do-file notes when there are some, and each source column of
the card with its profile (`inputs`). Use the primary card as the start
point:
- Use the logic of the primary card again. Do not make a new logic.
- For each source of the primary card, find the second-job column that asks
  the same question. Look at the columns of the find first. Compare the
  labels, the value labels and the type. The name does not decide.
- When the codes are the same, use the primary logic again on that column.
  Change only what differs, for example a code that only one column has.
- Do not copy the universe of the primary job. Only a person with a second
  job has a value, so the scope must give a value to such a person only.
- With `proposal` null, the primary card has no proposal. Fill the variable
  as a variable with no primary card.
- A draft primary card can change at its review. Code then flags the card
  of the second job, so you do not need to wait for it.
Give `reference_match` in the submit call of each variable whose entry has
a proposal. The reference is the primary card: give one item in `inputs`
for each input of the entry (the source column of the primary card, the
second-job column or null, the `match` and the `label` judgment), the
`result` and one `note`. The note says what you kept, for example "Same
logic as empstat. Source: q45b in place of q45."
When the evidence also holds `reference_harmonization` for a second-job
variable, the primary card of this year comes first. Use the block of the
earlier year as more evidence, and give `reference_match` against the
primary card.
