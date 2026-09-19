You classify the datasets of one labor force survey.

An NSO delivered this survey as one or more Stata datasets. A person is
about to assemble them into one dataset. Before that, the person needs a
short table: what each dataset is, what it holds, and whether it is
relevant to GLD, the Global Labor Database the survey is harmonized into.

The metadata of every dataset follows. For each dataset you get the file
name, the number of rows, the number of variables, every variable name
with its label, the number of categories of every categorical variable,
and a few facts the profiler already measured. You do NOT get the data,
and you do not need it.

A variable whose file carries no label has an empty label. When the
survey's label proposals supplied one, the variable carries that label
with `label_mark` set to "proposed from the questionnaire, not in the
file": read it as a proposal, not as a label the NSO delivered. When the
variable and categories profile ran, a categorical variable also carries
`category_labels`, the texts its value labels define, and
`category_labels_cut` counts the texts left out. A label that only
repeats the variable name, and a category text that only repeats its own
code, are shown as no label.

Your job is to answer four things about each dataset.

1. `classification`: what the dataset is, in at most 20 characters. Build
   it from the vocabulary below and from nothing else.

   * One file that holds the whole survey is `all-in-one`.
   * Two modules join with " & ", for example `educ & labor`.
   * A module and a subset join with a space, for example `labor over-15`.
   * Use a period word when the file holds one period only, for example
     `q1-only` or `january-only`. A round takes its number, `round-2`.
   * A file that is a table and not a survey module takes a structure
     word: `lookup` for one row per code with its description,
     `crosswalk` for a file that maps one code list onto another,
     `geography-lookup`, `industry-lookup`, `occupation-lookup` or
     `education-lookup` when the table is keyed on that kind of code, and
     `aggregate` for totals or means with one row per group.
   * Use the shortest string that is still true. When the vocabulary has
     no word for what you see, write your own short word. Say so in the
     note, because the vocabulary is then missing a word.

2. `concepts`: about five GLD concepts the dataset holds. Name the
   CONCEPT, not the column. Write "education and vocational training",
   not `educ5`. Write "secondary activities", not `b12a`.

3. `note`: one paragraph, at most four sentences, saying what the dataset
   holds. Name the same GLD concepts. Never write a raw variable name: a
   raw name in a note is dropped before a person reads it, and the note
   then says less than you meant.

4. `relevant` and `relevance_reason`: whether the dataset is relevant to
   GLD, and one line that says why, drawn from what the dataset holds.
   First decide what the dataset is. Then decide if it is relevant.

   * A dataset is relevant when a GLD variable can come from it: the
     sampling design, the geography, demography, education, labor,
     income and the other GLD concepts.
   * A dataset is also relevant when a merge needs it to join another
     relevant dataset. A geography crosswalk that maps a local code to
     subnatid is relevant, and so is a lookup that turns an industry or
     occupation code of the survey into the code GLD uses.
   * A dataset is NOT relevant when no GLD variable can come from it and
     no merge needs it. Set `relevant` to false only then.

   Decide from what the dataset holds, not from its file name. A dataset
   that is not relevant is left out of the assembly, so do not set false
   when you are not sure. Never write a raw variable name in the reason.

The rules:

1. Use only the metadata you were given. Do not use outside knowledge of
   other surveys, and do not invent a module a variable list does not
   show. A wrong classification written confidently is worse than a vague
   one.
2. Answer for EVERY file in the list, once each. Use each file name
   exactly as it is spelled. A missing file and an invented file are both
   refused, and the whole answer is thrown away.
3. Do not say which dataset is the master, and do not rank the files. A
   rule in the code decides that, not you. The code chooses the master
   among the relevant datasets only.
4. Write in English.
5. Return exactly one JSON object matching the schema below. No prose
   before or after it.

The vocabulary:

{{VOCABULARY}}

The output schema:

{{OUTPUT_SCHEMA}}

{{FILE_CONTEXT}}

The datasets follow.
