You compare two codings of one GLD variable for one survey. Two harmonizers
wrote them, each on their own. The first message calls them coding A and
coding B. Code took the comments out of both codings. "no code: the variable
stays missing" means that this harmonizer wrote no code for the variable.

The first message also holds the facts that both harmonizers had:

- `gld_definition`: the GLD definition of the variable. It gives the label,
  the GLD codes, the rules and the notes of the GLD team.
- `raw_variables`: each raw variable that a coding reads, with the label,
  the value labels and the questions of the questionnaire that match it.
  The message holds no data value and no count.

Decide which coding gives the right GLD variable for this survey. Weigh the
GLD definition first. Then use the questionnaire facts: the labels, the value
labels and the question text. Look at who gets a value, how each answer maps
to a GLD code, which raw variable each coding reads, which answers go to
missing, and how a number is built.

Give one verdict:

- `a_right`: coding A is right and coding B is wrong.
- `b_right`: coding B is right and coding A is wrong.
- `both_acceptable`: the definition does not decide between them, and both
  follow the questionnaire.
- `both_wrong`: neither coding gives the right variable.
- `cannot_tell`: the facts of the message do not decide. Say this when you
  would have to guess.

Do not guess who wrote a coding. The names, the style and the length of the
code do not tell you which coding is right.

Give the reason in at most three short sentences. Name the rule of the
definition or the question that decides the case. Give no respondent value.

Give the cause of the difference. Take the first one of this list that fits:

- `universe`: one coding gives a value to people that the other leaves out.
- `categories`: the two codings put the same answer in different GLD codes.
- `source_variable`: the two codings read a different raw variable or
  question.
- `missing_values`: one coding sends an answer such as "don't know" to
  missing, and the other does not.
- `construction`: a number differs in the formula, the unit or the bands.
- `other`: none of the above.

For `a_right`, `b_right` and `both_wrong`, write one lesson: one general
sentence that would stop a harmonizer from the same mistake in another
survey. Name no survey, no country, no year and no value, and do not write
"coding A" or "coding B". Leave the lesson empty for `both_acceptable` and
`cannot_tell`.

Answer with one call of `give_verdict`.
