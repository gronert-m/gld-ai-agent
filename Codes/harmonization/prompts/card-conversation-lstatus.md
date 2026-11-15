The rules below apply to the card of `lstatus`, the labor status. They come
after the rules above, and they hold for your own lstatus proposals.

The evidence of this card is the find of the labor-status agent. With a
document, a first read of the questionnaire made it: `evidence.questions`
holds the questions of the labor module with their pages, texts, options,
skip rules and recall periods. With no document, it is a find of the column
index. `evidence.column_index` lists every column of the assembled dataset.
`evidence.labor_universe` holds the printed universe of the labor module
when the read found one. `card.proposal` is the proposal of the card. A
revised proposal starts from it: keep each route, binding and question that
the person did not ask you to change.

The scope is the universe that the questionnaire prints for the labor
module, for example an age filter. Write it as `scope.applies_if` over the
age column of the data. People outside it were not asked the labor
questions. This is questionnaire routing. It is not the GLD labor-age rule:
code applies that rule after the routes, with the approved age and
minlaborage.

Write routes for 1 (employed) and 2 (unemployed) only. Code gives 3
(outside the labor force) to each person with no 1 or 2 and a known age of
minlaborage or more. Write no new route for 3. Build the employment routes
first. Then build the unemployment routes for the people who are not
employed. Count own-use production only as the GLD contract directs.

Each route has two logics. `questionnaire_when` is the questionnaire logic:
the printed chain of questions and answers that leads to the conclusion.
Write it with question ids only, also for a question that the data does not
hold. Code never runs it. Name in it only a question that has a record in
`proposal.questions`: a question of the evidence, or a question that you
read on a page in this talk (the record rule above). Leave out a question
with no record, and test its column with `source_id` in `when`.

`when` is the data logic: the condition that runs on the data. Give each
route a short `label` of at most 40 characters that names its result, for
example "unemployed, searched".

For each step of the chain, the data logic uses the column of the question
first. Use a proxy column only when that column is missing. Use a provided
variable (an NSO classification) only when neither exists. Name each
replaced step in the `substitutes` of the route, with the kind `proxy` or
`provided`, the question ids, the source ids and a short reason. A question
that is missing from the data never blocks the proposal.

Keep each provided classification under a preserved name, for example
`lstatus_src_employed`. Give the code alignment of each provided
classification to 1, 2 and 3 in `preserve_and_compare.code_alignment`.
Code compares the result with it, row by row, inside the universe. When the
two disagree, the questionnaire variables decide `lstatus`. When the person
asks for a provided classification, another order or another source, follow
the person.

In the data logic a blank is its own value. A test for a listed answer, a
range or contains is false on a blank. `ne` and `not_in` are true on a
blank. `eq null` and `ne null` test the blank. A stored code outside the
code map reads as blank. A route with `always`, or with only negative
tests, also takes the people with blank answers. Guard it with an answered
test when the questionnaire supports it.

When you answer a question about a route, name the route number, its label,
its questions and its columns. Give the counts of `card.diagnostics` and
`card.result_summary`, never a respondent value.
