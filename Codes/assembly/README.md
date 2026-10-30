# Codes/assembly

The steps that put a survey's datasets together. The folder holds two
steps, the three modules the second one is built from, and the tools the
harmonization-prep agent uses to read and change what they wrote.

| file | what it does |
|---|---|
| `dataset_classification.py` | says what each dataset is and marks the master |
| `key_columns.py` | the flags and the one measured block on a key column, for a primary key and for a join key, and the names of the join concepts |
| `currency_names.yaml` | the currency names a label can carry, from the ISO 4217 list |
| `key_tools.py` | the free measurements (`measure_key`, `explain_duplicates`, `compare_columns`, `measure_link`) and the metadata view the key agent's model reads |
| `link_evidence.py` | reads the survey's own do-files, read-only, for lines that map one column to another |
| `key_agent.py` | the bounded agent session: the model's identification universe and test plan, one key per dataset with the reasoned path, the best key when no key is unique, the joins after the duplicate step, and the code that proposes the links |
| `duplicate_agent.py` | the duplicate step: an agent reads the nature of the duplicates a best key leaves and submits rules; the code measures them; Stata runs them in section 1.3 |
| `assembly.py` | the plan, the run, the do-file and the screen |
| `template_locals.py` | the GLD template's sections 1.1 and 1.2 at the top of `assembly.do`, with the survey's folders in the template's locals, and the reader the guard uses to check them |
| `prep_tools.py` | the tools the harmonization-prep agent has and readiness does not |

## `dataset_classification.py`

It answers the question a person asks before any merge: what is each of
these files, and which one do I open first? The output is one table.

| dataset | classification | position | note |
|---|---|---|---|
| `educ.dta` | educ | U | [1] |
| `hh.dta` | demog household-only | U | [2] |
| `persons_feb.dta` | labor february-only | U | [3] |
| `persons_jan.dta` | labor january-only | M | [4] |

The note cell holds a number. The words sit under the table, numbered in
table order, one note per dataset. A note that lost a raw variable name
gets a note of its own after the dataset notes.

### The classification

The classification says what the dataset IS, in at most 20 characters. The
words come from `classification_vocabulary.yaml`: module words (`labor`,
`educ`, `demog`, `income`, `migration`, `health`, `housing`, `agri`),
subset words (`males-only`, `over-15`, `household-only` and the rest),
period words (`q1-only` to `q4-only`, `january-only` to `december-only`,
`round-N`), `all-in-one` for a single file that holds everything, and
structure words for a table that is not a survey module: `lookup`,
`crosswalk`, `geography-lookup`, `industry-lookup`, `occupation-lookup`,
`education-lookup` and `aggregate`. The assembly step reads a structure
word as the dataset's role: in such a table a geography, industry,
occupation or education code may be the key, and the step still measures
that the key is unique. Two
modules join with `educ & labor`. A module and a subset join with a space,
`labor over-15`.

A model picks the words. The code checks every word against the
vocabulary file. A word the vocabulary does not hold is KEPT, the
dataset's note says it is the model's own word, and the result counts it,
so a reader sees what the vocabulary is missing. Add the missing word to
`classification_vocabulary.yaml` and the next run accepts it.

### Relevance: position X

The model also answers, for each dataset, `relevant` (true or false) and
`relevance_reason`, one line drawn from what the dataset holds. It first
says what the dataset is, then whether it is relevant. A dataset is not
relevant to GLD when no GLD variable can come from it and no merge needs
it to join another relevant dataset; a geography crosswalk that maps a
local code to `subnatid` is relevant. The model's answer alone sets `X`.
No word list and no rule in the code decides relevance, and a structure
word such as `lookup` never makes a dataset `X`. An answer without the two
fields is invalid, and the adapter asks for a repair as it does for any
answer the schema refuses.

An `X` dataset:

- is never the master, and never `U`: the master rule runs over the
  relevant datasets only;
- shows `X` in the position column, and its note ends with "It is not
  relevant to GLD (X): <the model's reason>.";
- gets no key search, because the key agent's session holds the relevant
  datasets only, and is not merged;
- appears in the assembly plan, its screen and `assembly.do` as
  "<file>: not relevant to GLD (X): <reason>". Only X datasets are
  outside the plan.

The prep chat puts an `X` dataset back with `set_assembly_step restore`,
behind a typed yes: it becomes a merge step on the join the person gives,
and the classification table shows it as `U`. A person who drops a
dataset with `set_assembly_step drop` marks it `X`, with that reason. When no dataset is relevant,
there is no master and no plan, the key agent never starts, and the screen
says so.

### The master

The master is computed here, in code. It is never asked of a model,
because the rule is Angelo's and it must give the same answer every run.
The rules run in order, and each one only narrows the field:

0. A survey file before a lookup, crosswalk or aggregate table, when the
   survey holds both kinds. A table holds one row per code or per group,
   so a plan that opened it first would merge the survey onto a list of
   codes.
1. An append case first. When two or more datasets are period slices of
   the same structure, the earliest period is the master, because the
   appends come before any merge.

   The period comes from the classification word, or from a period column
   that is constant in each file. Either way it is read as a position on
   a scale before it is compared. A month held as the word `April` sorts
   before `January` by its letters, and that picks the wrong file. When
   the members of a group do not all sit on one scale, for example one
   file holds the month as text and another holds it as a number, the
   rule narrows nothing and the reason is not printed, because a reason
   the code cannot support must not reach the screen.

   A file can carry a date column and a slice marker at the same time.
   Every period-named column is examined, the constant one wins, and a
   column with more than 60 distinct values is read as a date.
2. Otherwise the file that carries the sampling variables: psu or strata,
   plus a weight or the demographic block.
3. Then the household level over the person level.
4. Then the bigger sample, by rows.
5. Then over-15 over under-15.
6. Then the first file name, so the answer is stable.

Exactly one relevant dataset is the master. Every other relevant row is
`U`, and every dataset the model found not relevant is `X`. The master's
note ends with the rule that chose it, in plain words.

Each rule is its own function, and each has its own tests. A change to the
order is a change to `MASTER_RULES`.

### Alternate representations of one dataset

The classification and the master rule do not find alternate representations
of one dataset, and they must not. A survey office can deliver one extract as
raw codes, as text labels and as value labels. Each of those files holds the
whole survey, so each is correctly `all-in-one`. The master rule then picks
one, and the others become `U`. Nothing in the content of one file says that
another file holds the same records.

That question belongs to readiness. The data check reports a group of possible
alternate representations, and harmonization-prep does not start until
readiness is clean. The reviewer keeps one file and moves the others to
`Data/Stata/Archive`. Prep then sees one all-in-one dataset, makes it the master and
plans no merge or append. See "Possible alternate representations of one
dataset" in `Codes/datacheck/README.md`.

A duplicate test inside the classification would give it a second job. It
would also change the meaning of `all-in-one` and of `X`. An alternate copy is
relevant data stored twice. It is not data that GLD cannot use.

### The model call

ONE call covers the whole survey. A per-dataset call cannot see that two
files are month slices of one another, and that pair is what the append
rule needs named.

The payload carries, per dataset: the file name, the row count, the
variable count, every variable name with its label, the number of
categories of every categorical variable, and whether the file carries
psu, strata, a weight, a household identifier, a person identifier and a
period variable, and whether a period variable is constant in that file.

A label that only repeats the variable name is sent as no label. When
harmonization-prep ran the variable and categories profile and the labels,
the payload also carries, for a variable with no label in the file, the
proposed label with `label_mark` "proposed from the questionnaire, not in
the file", and for each categorical variable the texts of its value labels
(`category_labels`, at most `MAX_CATEGORY_TEXTS`), without a text that only
repeats its code. Value labels are metadata.

No data value enters it. Without the profile no category text enters it
either. `payload_entry` is an allow list, and a test greps the built
payload for two sentinels that sit in the fixture's data cells.

The answer is kept in `classification_answers.json`, keyed on a hash of
the exact payload plus the model id and the question. An unchanged survey
costs nothing on the next run, and the screen says so.

### The notes

Each note names about five GLD concepts. A note that carries a raw
variable name loses that word, and a separate note says which words went
and why. A raw name that is also a GLD concept, `age` for one, stays: the
word is the concept, and the dataset spelling its column that way is not a
reason to lose it. The allowed concept words are the `gld_concepts` list in
`classification_vocabulary.yaml`.

The concepts are printed inside the dataset's own note, so they are
cleaned word by word, exactly as the note is. A concept that loses every
word is dropped whole. This keeps the drop note true: a name it says went
cannot still be on the screen.

### Running it

`harmonization-prep` runs this step after the labels, behind a typed yes.
`--classify-live` authorizes the call without a keyboard, and
`--no-classify` skips the step. To run it by hand:

```sh
python3 dataset_classification.py /path/to/GEO_2024_LFS --out /tmp/out
```

The model backend is doc-review's adapter stack. It runs only on the bank
gateway, and it needs `WB_TEAM_NAME`. Without it, the step stops before
it makes a call.

## `assembly.py`

It answers the question a person asks next: how do I put these files
together, and what breaks when I do? The output is one table.

| step | operation | input | key | result | note |
|---|---|---|---|---|---|
| 1 | append | `persons_feb.dta` | hhid pid month | 150 rows added, 300 rows now | |
| 2 | merge | `hh.dta` | hhid | 250 matched, 50 + 0 unmatched, 300 rows now | [1] |
| 3 | merge | `educ.dta` | hhid pid month | 300 matched, 0 + 0 unmatched, 300 rows now | |

The table is BY EXCEPTION. A step where the join held, nothing was
unmatched, no duplicate was created and no type had to be fixed carries
no note. A note on the screen means a person has to look. A step whose
join columns carry flags gets a note that names each flag with the
model's reason from `submit_join`.

A note appears for unmatched rows, duplicates left after the best key,
rows that the code leaves out of a merge, missing values in a key, a type
or leading-zero mismatch, a cardinality that did not hold, and a U dataset
with no join, as a row "left out" with the measured reason. The master's
row carries the rows check: when the final run saves more rows than the
master after its appends, the note says "assembled.dta has X rows, Y more
than the master after the appends. Step N (file) repeats rows of the
master.", and the board asks for a review. It is a flag only. The same table and the same notes go into
`assembly-plan.json` and `assembly-plan.md`. `assembly-plan.md` also has a
"Joins" table: one row per U dataset with the master's columns = its
columns, where the master side comes from, the cardinality, the rows with
a partner on each side and the model's reason, or "NO JOIN, left out"
with the measured reason.

A note about the duplicates left after the best key also says why they
are there, from parts 2 and 3 of `explain_duplicates`. An example is
"Of those, 36 row(s) repeat another row whole, and 4 row(s) have no
value in hhno." A plan written before this reason existed keeps the
count alone.

A note about a key fix reports what the RUN measured, which is the number
of rows the join matched. A run that was declined says so instead. When
no plan is built at all there is no table, and the notes then carry the
key work on their own: the duplicates that remain after the best key are
what a person has to look at.

### The report

`assembly-plan.md` ends with a section on the keys, one part per
dataset, also when no plan was built. Each part gives these things:

- the key and its status;
- each flagged key column next to the key, with its flag and the
  model's reason, or "Flagged key columns: none.";
- the reason there is no key, when there is none;
- the identification universe as a table with the roles, the model's
  reasons, the flags and the blocks, and then the test plan
  (`key_agent.universe_lines`);
- the path of every attempt, with the model's reason and the outcome in
  counts (`key_agent.path_lines`).

The owner asked for it: "every key attempt carries the LLM's reason, and
the report shows the whole path". `assembly-plan.json` carries the same
key records under `keys`, each with `universe`, `test_plan`, `path` and
`flags`. The report holds names, counts, flags and the model's words
only. It holds no data value.

The owner set the order of the work: the keys, then the uniqueness table,
then the duplicate step, then the joins, then the plan and `assembly.do`.

After the keys are measured and before anything else, PowerShell shows a
**uniqueness** section. Its table has dataset name, duplicate cases,
unique ID and the join to the master: "master", "appended to the master",
or "after the duplicate step" for a U dataset, whose join the key agent
submits later. Every cell in a zero-duplicate row is green; a positive
duplicate count is yellow and also says `FLAGGED`, so plain or
redirected output keeps the warning without colour. When no key of a
dataset is unique, the row shows the BEST key the agent measured (see
"The best key"), yellow and FLAGGED, with its duplicate count.

Then comes the **duplicates** section (see `duplicate_agent.py`): a table
with the dataset, the duplicate rows, the nature the agent found, the
rules with the rows each one drops, and the duplicates left, which is 0
for a resolved dataset, green, and the duplicate count FLAGGED in yellow
for a dataset with no accepted rule. A numbered note under it gives the
agent's reason. Then the **joins** section: one row per U dataset with its
join, measured on the data after the rules, or `NO JOIN` in yellow with
the measured reason on a line under the table. The plan is built before
this section, so each join shows the merge type `assembly.do` runs. When
that type is not the measured one, the cell gives both and why, for
example "hhid pid quarter (m:1, measured 1:1, because step 2 repeats rows
of the master)". The comment of that step in `assembly.do` gives the
same reason: "It is m:1 at this step, and it was measured 1:1, because
step 2 repeats rows of the master." The **assembly** section starts only
after these tables.

At the uniqueness boundary the prep run writes `unique-id-findings.md` and
`unique-id-findings.json`, and it writes them again at the end with the
joins. The Markdown starts with the same four-column
summary table, then gives one compact finding per dataset: the selected
candidate key, rows, distinct combinations, duplicate rows, missing-key rows
and verdict. They count the distinct candidate key
combinations explored before selection and in total. Repeated measurements
of the same combination count once. A per-variable table covers every
variable in the identification universe and says whether it is in the
selected ID, its role, whether it may key, the model's reason, and any flag
or block. A table lists the measured candidate combinations in order. The
section "Join to the master" gives the join of a U dataset: the master's
columns, its columns, where the master side comes from, the cardinality,
the rows on each side, the distinct combinations on both sides, the rows
with a partner on each side and the model's reason, then each refused
attempt with its measured reason. The JSON carries the same fields under
`join`, `join_problem` and `join_attempts`.

When no key of a dataset is unique, the finding shows the best key and its
duplicate rows, and the verdict "no unique key confirmed". When a dataset
has no key, the reason says what happened, by its status.
The model submitted no identification universe for it
(`no_universe_from_model`). The model submitted an empty universe, or a
block stops every column of it (`no_allowed_candidate`). Keys were
measured and none is unique, or nothing was measured. When the master
has no key, the plan's reason and the comment at the top of
`assembly.do` name the status.

### The flags before a typed yes

A flagged column in an accepted key is never hidden from the person.
Every panel before a typed yes that approves a key, a merge, a keep rule
or a Stata run lists each flagged key column of the steps it approves.
The list starts with the line "Flagged key columns. A flag never stops a
column. Read each flag and the reason before you type yes:". Each item
names the dataset, the column, the flag and the model's reason from the
key record. A flagged join column carries the model's reason from
`submit_join`. A key with no flag adds no line.

`assembly.flag_items(plan, keys, numbers)` builds the items. For the
whole plan (the Stata runs and `write_assembly_do`) they are the flags of
the master's key and of every step. For one merge step (a keep rule)
they are the flags of the input's key, of its join, and of an earlier
key whose flagged column is in the step's key on the master's side. For
an append step they are the flags of the master and of the slice. The
pipeline shows them before each Stata run and in each keep question.

### The key columns

A key is the set of columns that identifies a row. Nothing in the file
says which columns those are, and the answer differs from survey to
survey, so the work is split: the model chooses the candidates, an agent
proposes a key among them, and the code measures it.

A key does one of two jobs. A PRIMARY KEY identifies the rows inside one
dataset. A JOIN KEY connects two datasets and may repeat on one side: a
person file joins a geography lookup on its province code, and the code
repeats once per person.

**The model chooses the candidates.** The key agent's opening message
shows every variable of every dataset: the name, the label, the Stata
storage type, whether the values are whole numbers, the distinct count,
the missing count, and the categories its value labels define, such as
`1 = Municipal; 2 = Non-municipal` (at most 12 per variable, with a note
when more are cut). All of it is metadata. No data value reaches the
model. The model's first job is to submit, per dataset, its
IDENTIFICATION UNIVERSE with `submit_universe`: the variables that
identify or locate a record in the sample design, each with a role and a
one-line reason drawn from its name, its label and its categories. The
roles are these:

| role | examples |
|---|---|
| sampling unit | psu, fsu, cluster, enumeration area, segment |
| stratum | stratum, sub-stratum |
| area type | municipal or non-municipal, urban or rural, when the design uses it |
| geography | region, province, district, municipality, ward, village, subnatid1 |
| household | the household serial, the household identifier |
| interview | the schedule, the questionnaire, the record, the interview number |
| visit | the visit, the round |
| period | month, quarter, wave, week, year |
| person line | the roster line number inside the household |
| industry code, occupation code, education code | a code that keys a lookup of its kind, or joins one |

Key measurement works inside that universe only. A column outside it is
refused before anything is measured. No word list chooses or filters a
candidate. The append step reads the universe too: the period column of
the key after the appends is a column the master's universe gives the
role `period` (see the plan below). The view shows no role for any
variable, so the model reads
`hhid` and `v107` the same way and decides from what it reads. A word
list cannot read `cwd` with 76 categories as a province code, or `area`
with the categories Municipal and Non-municipal as a design variable. A
model can. When the model is unavailable, or it submits no universe for
a dataset, that dataset's key step stops with the status
`no_universe_from_model`, and no rule fills in.

**What the code reads from words is a flag.** A name, a label, a role or
a category text can mislead a word list: "Household ID received" names no
money, and `jobno` "Job number" numbers the rows of a job file. So
`key_columns.decide(name, label, purpose, dataset_role)` reads them as
FLAGS, and a flag never stops a column. The spread test on the values is
an inference too, so it gives a flag. Four kinds:

1. A characteristic of the person in the PRIMARY key of a survey file (a
   person, household, job or activity file): sex, age, the date of birth,
   employment, marital status, migration, and the other traits of the
   person such as the relationship to the head. The code reads the name,
   the label and the category texts: an unlabelled `v9` with the
   categories Male and Female gets the flag. The area type is a design
   variable, and it gets no flag.
2. An industry, occupation or education code in the primary key of a
   survey file, or in the primary key of a lookup of another kind. It may
   key a lookup table
   of its own kind, or a lookup, crosswalk or aggregate table that names no
   kind, and it may join a survey file to such a lookup, all with no flag.
   A column the model itself calls an industry code follows the same rule,
   whatever its name says. GLD labels name these codes by their job ("ISIC
   code of primary job 7 day recall"), and the job words of such a label
   are its context, not the employment of the person.
3. Money, an amount or a rate, read from the name or the label, for every
   purpose and in every dataset: amount, income, wage, pay, received,
   price, cost, rent, value and their like, "per hour" and "per month", or
   a currency name from `currency_names.yaml` (the ISO 4217 names, so the
   code names no country's money).
4. Values that read as a continuous quantity (at least 30 distinct values,
   over three or more digit widths, filling less than a tenth of their
   range, with at least half of them round multiples of ten), in any key.
   `key_tools.column_profile` reads the counts.

A column can carry more than one flag. The flag travels with the column:
the view marks it `flag: <reason>`, `measure_key`, `explain_duplicates`
and `compare_columns` name the flagged columns in their answers
(`flagged_columns`), and a key that keeps a flagged column needs the
model's reason for each flag (see the key agent below). The person reads
each flagged key column with the model's reason in the report and in
every panel before a typed yes (see "The flags before a typed yes").

**Only measured facts block.** The code stops a key or a join only on
facts it counts in the data:

1. A key that repeats is recorded as `candidates_measured_not_unique`,
   never as a key, whatever the model says.
2. A join that would be m:m (`unsafe_many_to_many`) is never made.
3. A join whose two sides share no value (`no_value_overlap`) is never
   made. The plan measures it on a link and on a merge on columns of the
   same name.
4. A column with fractional values is never a key column, for any purpose.
   A count of non-whole values is a measured fact, and a decimal key does
   not merge safely in Stata. This is the one block `key_columns.decide`
   holds (`Decision.block`, `FRACTIONAL_BLOCK`). The owner decided on
   2026-09-18 to keep this block.

**A person can lift block 4.** `KeySession(overrides=...)`,
`KeySession.set_overrides(...)` and `run_key_agent(..., overrides=...)`
take a set of `(dataset, column)` pairs the person allowed. Such a column
passes block 4. A flagged column needs no decision, and a decision lifts
no other block. When the model left the column out, it enters the
universe with the source `person`. Every place that uses a decision says
"person's decision": the view, the answer to `submit_universe`, the
universe table and the session's `person_decisions`.

**The universe table.** Each dataset's key record carries `universe`,
one row per variable: `variable`, `role`, `reason`, `source` (`model` or
`person`), `concept`, `may_key`, `may_join`, `block` (the reason a block
stops it, or empty), `flags` (a list of `{"flag", "reason"}`) and
`person_decision`. The plan JSON carries it under `keys`.

**The join concepts.** A link reads the concept of a column from the role
the model gave it. The GLD geography names carry their level: `subnatid1`,
`subnatid2` and so on, the previous coding `subnatid2_prev`, and the
survey's own level `subnatidsurvey`. A code of level 2 is therefore never
proposed as a link to a code of level 1. A harmonization do-file line
such as `gen subnatid2 = cwd` names the level of a geography column the
model put in the universe: `cwd` then holds the concept
`geography_level_2`. `link_evidence.py` finds such lines in the `.do`
files of the survey's own `Programs` folders, raw and harmonized, reads
nothing outside the survey folder, and keeps only the two names, the file
and the line. A documented line never adds a column to a universe.

A refusal names the column and the reason, and it carries the rule and
the universe columns a key may use, so the agent can read them at any
moment.

### The tools

`measure_key(dataset, columns)` reads the .dta with pandas and returns
the rows, the distinct combinations, the duplicate rows, the rows with a
missing value in a key column, and the type of each key column.

`explain_duplicates(dataset, key)` looks into the duplicates a key
leaves. A duplicate row is a row beyond the first in a group of rows
that share the key. The answer has five parts:

1. The group sizes: the number of duplicate groups, how many hold 2
   rows, 3 rows, and 4 or more, and the size of the largest group.
2. The exact copies: the duplicate rows that repeat another row in every
   column. No column can split them, so they are records to drop and not
   a key problem.
3. The missing-key collisions: the duplicate rows that are not copies
   and share the key only because a key column is missing or blank in
   them, with the count for each key column.
4. The columns that would split them: each usable column of the model's
   universe that is not in the key yet, with the number of groups it varies in and the
   duplicates that would remain if it were added. The best comes first,
   and at most 10 come back. The count that would remain is the count
   `measure_key` gives for the wider key.
5. Where they sit: the duplicates fall in N of M sampling units, when a
   universe column holds the sampling-unit role. It is a count, never a
   unit code. The prep chat passes the universe of the plan's key record,
   so it names the unit too. Without a universe no role is known, part 5
   names no unit, and part 4 ranks every column no block stops.

The answer names the flags of the key columns (`flagged_columns`) and of
each ranked column (`flags`). The three kinds in parts 2 and 3 and the
rest do not overlap, and they add up to the duplicates. A key column
outside the universe, or one a block stops, is refused with the same
refusal `measure_key` gives. The tool runs block 4 itself on every key
column, also when the caller hands in its own list of universe columns
(`allowed=`). A list built by hand therefore cannot carry a decimal column
into the measurement. Only an entry that carries the person's decision
passes it. The cost stays bounded: only the rows of a
duplicate group take part, part 4 is one pass per candidate column, and
the whole-row comparison drops a row as soon as it is alone. On this
laptop a frame of 2 million rows and 40 candidate columns answers in
about 1.4 seconds, and in about 4.5 seconds when 200000 of its rows are
whole copies.

`compare_columns(file_a, file_b, column, column_b)` returns the type on
each side, whether one side is text and the other a number, whether one
side carries leading zeros, and how many distinct values the two sides
share, as they sit and again read as text. `column_b` names the column in
`file_b` when it carries another name there.

`measure_link(file_a, columns_a, file_b, columns_b)` measures one
candidate join, where the key may carry other names on the two sides. It
returns the rows and the distinct combinations on each side, whether each
side is unique, the rows with a missing key value, the combinations the
two sides share, the matched and the unmatched rows on each side, the
columns whose types or leading zeros differ, and the measured
cardinality: `1:1`, `m:1`, `1:m` or `m:m`. The plan never makes an `m:m`
join.

COUNTS ONLY. No value is ever returned or logged. The tools are
deterministic and free: no model, no network, no billing.

### The key agent

One bounded session over the whole survey, on the chat loop the readiness
agent uses (`readiness_chat.build_runner`), with five tools:
`submit_universe`, `measure_key`, `explain_duplicates`, `compare_columns`
and `submit_key`. The model first submits the identification universe of
every dataset, with its TEST PLAN (`test_plan`): the key sets it plans to
test, in order, and why, the smallest set the design says identifies a
row first. A new `submit_universe` call for a dataset replaces its old
list. The universe comes from the model's own turns in the same session,
so it adds no paid call.

The session holds the relevant datasets only: a dataset the
classification marked `X` is not in it. The variable view in the opening
prompt shows each variable's name, label, type, counts and categories. A
label that only repeats the variable name shows as no label, and a
category whose text only repeats its code is left out. When the profile
and the labels ran, a variable with no label in the file shows its
proposed label with the mark "proposed from the questionnaire, not in the
file" (`KeySession.set_context(proposed=...)`).

The prompt tells the model how to work: test the first set of the plan;
when it repeats, call `explain_duplicates`, reason about why, and try
again; give a reason with every attempt (`reason` on `measure_key` and
`explain_duplicates`); test the design variables first, and keep a design
variable over a flagged column when both make the key unique; and explain
each flagged column it keeps. It submits the key with `submit_key`.
When the key keeps a flagged column with no sentence for it in
`flag_reasons`, an object from the column name to one sentence,
`submit_key` refuses the key, names each such column with its flag, and
asks for the reason. The record keeps each flag with the model's reason
(`flags`), so the person sees it.

The code measures a submitted key again before it records it, so the
counts in the report are measured and not taken on trust.

**The reasoned path.** The session keeps, per dataset, every attempt in
order: the step number, the tool, the columns, the model's reason, the
flags of the columns, and the outcome in counts only ("unique in 1140
rows", "684 duplicate rows in 456 groups, of 1140 rows", "refused: ..."
with the refusal, or the `explain_duplicates` summary in one line). A
refused attempt is part of the path. A missing reason is recorded as "no
reason given", so an old caller still works. The key record carries
`test_plan` and `path`. `key_agent.path_lines(record)` renders the path as
a numbered list, with the reason before the result, in the order of the
model's thinking, and `key_agent.universe_lines(record)` renders the
universe as a table with the flags and the model's reasons, then the test
plan. `assembly-plan.md` shows both under each dataset (see "The
report").

Each dataset the key agent works on, the master and every U dataset,
gets its own SHARE: at most 10 model requests, at most 24 key
measurements (each `measure_key` and each `explain_duplicates` call on
the dataset counts one), at most 120 seconds and at most 3 turns
(`REQUESTS_PER_DATASET`, `MEASUREMENTS_PER_DATASET`,
`SECONDS_PER_DATASET`, `TURNS_PER_DATASET` in `key_agent.py`). The
survey's caps are the shares times the number of datasets
(`key_agent.survey_caps`). The session works dataset by dataset, in the
work order: the master, the slices appended to it, then the U datasets.
Each turn has one dataset in focus, and its requests and its seconds go
to that dataset's share. When a share is spent, the tools refuse a
measurement on that dataset with "The share of <dataset> is spent", and
the session moves on. One hard dataset therefore cannot starve the
others. A U dataset with no accepted join when its share is spent gets
one more focused turn, with the measured reason of each failed attempt.
The session stops as soon as every dataset has a key and every U dataset
a join. A dataset the agent cannot solve does not stop the rest.

The consent box states the worst case: for each dataset its request
share plus one turn of 24 tool rounds, because a share is read before a
turn, and for each U dataset one extra turn of 24 tool rounds. For 9
datasets that is (10 + 24) x 9 + 24 x 8 = 498 sends.

Each dataset's record says what one row is (`grain`: household, person,
job, activity, or the table's kind), the columns that identify its rows
(`primary_key`), and the columns that may join another dataset,
primary-key columns included, by concept (`link_candidates`). Its status says what really
happened, and a status never claims a measurement nobody made:

| status | meaning |
|---|---|
| `unique_primary_key_found` | the submitted key identifies every row |
| `candidates_measured_not_unique` | keys were measured, and none identifies every row |
| `no_universe_from_model` | the model was unavailable or submitted no universe for the dataset, so its key step stopped and no rule filled in |
| `no_allowed_candidate` | the model's universe holds no column a key may use: it is empty, or a block stops every column of it |
| `candidates_not_measured` | usable universe columns exist, and the agent measured none |

**The best key.** When no key the agent measured is unique, the record
keeps the BEST key it measured inside the identification universe with
no block: the fewest duplicate rows, then the fewest columns, then the
first measured (`KeySession.best_measured_key`). This holds when the
agent submits a key that repeats, and when it submits no key at all. The
status stays `candidates_measured_not_unique`, and the record holds the
key, its duplicate rows (`duplicates`) and its groups
(`duplicate_groups`), so the uniqueness table shows the row FLAGGED and
the duplicate step can read the duplicates. The agent's own submission
stays in `submitted_key`, `chosen_by_code` is true, and the note says so.
A flagged column of such a key keeps the model's reason when the
submission kept it, and has none otherwise, so each panel says that the
model gave no reason. A dataset whose measured keys are all unique keeps
the key the agent submits. A dataset with no measured key keeps its
status and says why: `no_universe_from_model`, `no_allowed_candidate` or
`candidates_not_measured`. Before 2026-09-19 an agent that submitted no
key left an empty key with 0 duplicates, and the uniqueness row was
green.

**The two phases.** When the duplicate step sits between the keys and the
joins, the session runs in two phases on the same runner
(`run_key_agent(phase=...)`). In `PHASE_KEYS` the model submits the
universes and the keys, and `submit_join` answers "Not yet" and keeps no
attempt. After the uniqueness table and the duplicate step,
`KeySession.apply_resolutions` gives the session the data after the rules
(`duplicate_agent.ResolvedReader`) and the resolved keys, and each column
the rules added to a key enters its universe with the source "duplicate
step". In `PHASE_JOINS` the model submits the joins, one U dataset after
the other, in the order the plan places them (`merge_rank`), and
`submit_key` is refused. The first prompt of that phase says what the
duplicate step did to each key. The shares, the request ceiling and the
turn count run over both phases, so the worst case of `survey_caps`, the
number the person approved, holds for the whole session. `PHASE_BOTH` is
the one session of stage B, for a caller with no duplicate step. When the
model fails in the phase of the keys, the phase of the joins does not
call it again, and each U dataset has no join.

The record of a dataset the agent never answered is built once, at the
end of the phase of the keys, and kept (`KeySession.kept_unsolved`). The
phase of the joins reuses it and adds the resolution, the position and
the join fields. The reason is the measurement: after the duplicate step
the session reads the data after the rules, so a second measurement there
would find the best key unique and report 0 duplicate rows. The written
report would then say "unique primary key confirmed" for a dataset that
`duplicate-resolution.md` says had duplicates, and the prep chat would
refuse to change its rules.

### The joins

The keys identify rows. The JOINS connect every U dataset to the master,
and the key agent's model decides each one with `submit_join`: which
master-side columns meet which columns of the U dataset, by position, so
the names may differ, with a one-line reason. The master side may use
the master's columns, the columns of the slices appended to it, and the
columns of another U dataset that joins first (`from_dataset`). The code
measures the join first with counts only: `key_tools.measure_link` on
the master side (the master and its appended slices as one stack) and
the U dataset, and the uniqueness of each side on its join columns. It
accepts the join only when it is `1:1`, `m:1` or `1:m` and no measured
block applies: an `m:m` join (`unsafe_many_to_many`), a join whose sides
share no value (`no_value_overlap`), and a column with fractional values.
A join column must be in the universe of its dataset, and a flagged join
column needs one sentence in `flag_reasons`. The answer names the
cardinality and the counts. The key record keeps the accepted join
(`join`: the columns, where the master side comes from, the cardinality,
the counts, the model's reason and the flags) and every refused attempt
with its measured reason (`join_attempts`). The path records each
attempt, and `path_lines` shows it as `submit_join hhid pid = hhid line,
from persons.dta`.

After every accepted join the session places the joins against the
running master (`key_agent.place_joins`). The session and the plan start
from the same running master: the master after the appends, with the
append key and the uniqueness of `assembly.appended_start`
(`KeySession.running_start`). Before any 1:m step, the uniqueness of the
master side is COUNTED: `key_tools.stacked_unique` counts the master and
its appended slices on the join columns, in the names the running master
holds. Example: the master keys a person on `ea hhno mem_no`, and
`jobs.dta` joins `hhid line, from educ.dta`, which the running master
holds as `hhno mem_no`. The count shows that the master holds each `hhno
mem_no` once, so the join is 1:m. After a 1:m step, and for a column no
file of the stack holds, a rule decides: the running master is unique on
the join columns when they cover its key. A join that would be m:m there
does not fit, and the answer says so, so the model can submit another.
The reason says "the running master repeats" only when a count showed
it. When the rule decides, it says that the plan cannot show that the
running master is unique, and why.
A join from another U dataset names that dataset's own columns. The
merge of that dataset renames its join columns to the master's names,
so the placement reads the later join in the names the running master
holds (`key_agent.running_names`, with the one rename rule of
`key_agent.names_after_join`). Example: `educ.dta` joins `hhno mem_no =
hhid line`, and `hh1.dta` joins `hhid, from educ.dta`. The step joins
`hh1.dta` on `hhno = hhid`. A join on a column that the merge of its
source dataset drops does not fit, and its reason names the column.

The same-name rule and the links below only SUGGEST a join in the
model's view: the answer to `submit_key` and the prompt of a U dataset
name the suggestion. Only a measured, submitted join becomes a step. The
suggestion is never a join that was refused, or the accepted join that
does not fit (`KeySession.tried_joins`). The extra turn of a U dataset
names its accepted join that does not fit, with the reason, and each
refused attempt.

### The links

The links are the code's own proposals, computed after the agent's
session for the report and during it for the suggestions. They never
become a step on their own.
`key_agent.find_links` takes every dataset whose key is unique, drops the
key columns it does not need, and looks for a partner for each key column
among the columns of the other datasets. Both sides come from the
model's universes, which the key records carry: a column outside a
universe never joins, and a dataset without a universe joins nothing. A
partner needs support:

1. the same column name;
2. a documented mapping from a do-file of the survey;
3. one specific concept on both sides (a GLD geography level, or an
   industry, occupation or education code, by the roles in the two
   universes) when the dataset is a lookup whose classification names
   that kind of code, or no kind.

A value overlap alone is never support. A key column with no supported
partner, or with two partners of the same support, gives
`needs_mapping_evidence`, and nothing is joined. Every supported link is
measured with `measure_link`, and the data decides its status:
`join_key_names_differ` or `join_key_names_match` for a confirmed link,
`no_value_overlap` when the two sides share no value, and
`unsafe_many_to_many` when neither side is unique. A link carries
`left_dataset`, `left_key`, `right_dataset`, `right_key`,
`expected_cardinality`, its `evidence`, and `flags`: each flagged join
column, with the flag and the model's universe reason in
`universe_reason`. That text is the reason the model put the column in
its universe. It is not a flag reason, so it does not carry the key
record's field name `model_reason`. A flag never stops a link. A column
with fractional values that no person allowed never joins. A step that
joins on a link copies the link's `flags`, and the step's note names
each of them.

### The plan

Built in code from the classification and the joins.

1. The period slices of the master's own module are appended first, in
   period order, starting from the master. The order comes from the
   classification word, or from a period column that is constant in each
   file. When neither can be read the files are appended in file name
   order and the screen says so.
2. The appends can widen the key. Two month slices are each unique on the
   household and the person, and after the append they are not, so the
   period column joins the key. The model chooses that column, and no
   word list does. It is a column that the master's identification
   universe gives the role `period`, with no block in its row, that
   `key_tools.decide_column` allows on its values (so the block on
   fractional values holds), and that every slice holds as one value.
   When several columns pass, the one whose values tell every slice
   apart comes first. A period column the model left out of the universe
   is not added.
3. Then every U dataset is merged onto the master on the join the key
   agent submitted and the code measured, and on nothing else. The step
   stores `left_key`, the master's columns, `right_key`, the using file's,
   and `join`, the submitted join with its measurement and the model's
   reason. The table shows the key as `hhid pid = hhid line`, or the
   names once when both sides share them.
4. `key_agent.place_joins` orders the joins against the RUNNING master,
   which is the dataset the earlier steps leave behind: from the coarsest
   level to the finest, the lookup, crosswalk and aggregate tables last,
   and a join whose master columns come from another U dataset after
   that dataset. The cardinality of a step is the one the join has at its
   place. The plan starts from the running master after the appends
   (`appended_start`), and the key agent's session starts from the same
   one. Before any 1:m step, the master side of a join is counted on the
   master and its slices, in the running master's names
   (`key_tools.stacked_unique`), so a join from another U dataset is
   counted too. A 1:m step makes the running master repeat its key, and
   the key of the running master then becomes the using file's key, in
   the master's names. A household file,
   a person roster and a job roster give two 1:m steps: the first on
   `hhid`, the second on `hhid pid` from the person roster. A join whose
   master columns come from another U dataset is read in the names the
   running master holds, and the step's `join` keeps them as
   `running_columns`. `build_plan` also refuses a step whose master
   column the running master does not hold, so Stata never gets a merge
   that stops with r(111).
5. A U dataset with no accepted join, or with a join that would be m:m
   against the running master, is in `no_join`, with the status `no_join`
   or `join_does_not_fit`, its measured reason and its attempts. It is
   LEFT OUT, and Stata assembles the others and saves `assembled.dta`.
   When every U dataset is left out, Stata saves the master alone, after
   its appends and its rules (`saves_a_dataset`). A comment at the top of
   `assembly.do` names each dataset left out with its reason, the joins
   section and the assembly screen show it as "NO JOIN" and "left out"
   with the reason, `assembly-plan.md` names it at its top, and the board
   asks for a review with "N dataset(s) left out with no join: names".
   The prep chat puts it back with `set_assembly_step restore`, `key` and
   `using_key`, after it measures the join with `measure_link`. Before
   2026-10-29 such a plan was INCOMPLETE, and Stata did not start. The
   joins section gives one line for each such dataset: "X has no join to
   the master: <reason>. It is left out." The pilot screen shows one
   short flag for it and skips that line by its start.
   Since 2026-10-30 the plan has no field `incomplete`. The harmonization
   reads such a plan: `no_join_names` accepts each `no_join` entry with
   the status `no_join` or `join_does_not_fit` that names no step input
   and not the master. `compact_assembly` then opens the body of the
   exported do-file with one comment line that names the datasets, and
   the start of the harmonization run names them in one flag line
   (`no_join_flag`). A plan file of 2026-10-29 still says `incomplete`
   next to its `no_join` entries, and it is read the same way. An
   `incomplete` with no `no_join` entry, a `no_join` entry with another
   status, a `left_out` entry and a `reason` still stop the export. A
   `reason` says that there is no plan at all, and `left_out` is the
   field of the plans before 2026-09-19.
5a. A join measured 1:m repeats rows of the master. When the U dataset
   still repeats its join columns after its duplicate rules, and it is
   not at a finer level (`finer_level`: its key is unique, and the key
   without `dup_seq` is longer than the join columns, read after the drop
   of the exact copies and the accepted rules), the plan adds the
   code's rule `leave_out_repeated` on the join columns to its duplicate
   rules. Every row of a repeated value stays out of the merge, so each
   row of the master stays once and the join runs 1:1 or m:1. The plan
   then counts the join again on the data after the rule
   (`counted_after_leave_out`). The step keeps the counts before the rule
   in `measured_before`, and the step note and the joins table of
   `assembly-plan.md` give the counts after it. The step note,
   `assembly-plan.md` and the board name the keys and the rows left out.
   A job file keyed on hhid pid quarter jobno still merges 1:m, also when
   `add_sequence` numbered two rows of one job, and the rows check flags
   it. The rule leaves nothing out when every row shares its value with
   another row: the join columns are then no key of the dataset.
6. The plan never writes a step Stata refuses, and nothing is ever saved
   from an m:m join.
7. A non-key column both files carry is kept from the master on a row
   both files hold. On a row that only the using file holds the master
   has no value, so the using file's value is kept. The step names the
   column, and the do-file does it. One column is left alone: when the
   two files store it differently, a number in one and text in the
   other, Stata's merge stops with r(106) on it. The do-file drops the
   using file's copy before the merge, so the master keeps its values,
   the rows only the using file holds stay empty there, and the note and
   the do-file say why.
8. The plan carries a key fix into every later step that joins on the
   same column. A fix changes the running master: once step 1 has made
   `hhid` the text `01001`, step 2 has to make its own side text and pad
   it the same way, or it matches nothing.
9. A survey with one relevant dataset gets a one-dataset plan: the master
   with its key, and no step. Other datasets can exist when the
   classification marks them X. `assembly.one_dataset` names this plan. It
   reads the plan fields and adds none, so the plan fingerprint does not
   change. `assembly.do` opens the dataset, applies its duplicate rules,
   and ends with the same save as any plan. Stata runs it after a typed
   yes as a check run, and after a second typed yes as the final run that
   saves `assembled.dta`. There is no merge, so there is no keep question.
   The screen, `assembly-plan.md`, the panel before each yes and the board
   row say "One dataset: nothing to merge." A master with no key, a
   classification with no master, and a survey with no relevant dataset
   still have no plan, and Stata does not start.

### The do-file and Stata

Python plans and Stata merges. No code of this step appends, merges or
saves a dataset in Python: the owner wants the Stata code tested in
Stata, and nothing saved from Python.

`assembly.do` opens with the GLD harmonization template's section 1.1
and section 1.2 (`Support/C - Templates/GLD_Harmonization_Template.do` in
the gld repository), with the same local names in the same order, filled
in with the survey's real folders (`template_locals.py`):

```stata
*----------1.1: Initial commands------------------------------*

clear
set more off
set mem 800m
set varabbrev off

*----------1.2: Set directories------------------------------*

* Define path sections
local server  "C:/.../GLD"
local country "THA"
local year    "2004"
local survey  "LFS"
local vermast "V01"
local veralt  "V01"

* From the definitions, set path chunks
local level_1      "`country'_`year'_`survey'"
local level_2_mast "`level_1'_`vermast'_M"
local level_2_harm "`level_1'_`vermast'_M_`veralt'_A_GLD"

* From chunks, define path_in, path_output folder
local path_in_stata "`server'/`country'/`level_1'/`level_2_mast'/Data/Stata"
local path_in_other "`server'/`country'/`level_1'/`level_2_mast'/Data/Original"
local path_output   "`server'/`country'/`level_1'/`level_2_harm'/Data/Harmonized"

* Define Output file name
local out_file "`level_2_harm'_ALL.dta"

*----------1.3: Database assembly------------------------------*

local path_prep "`server'/`country'/`level_1'/`level_2_harm'/Work/harmonization-prep"
```

`server` is the folder above the country folder. `country`, `year` and
`survey` come from the survey folder name `CCC_YYYY_SURV`, `vermast` from
the `_M` folder and `veralt` from the `_A_GLD` folder. A survey whose
folders do not fit the template keeps the local names, and the values are
the ones that give the real folders, each change with a one-line comment
above it: a folder above the survey that is not named by the country
code (the paths leave the country folder out), a survey folder name that does not split into
`CCC_YYYY_SURV` (`level_1` is the folder name), and no `_A_GLD` folder yet
(`veralt` is `V01` and `path_prep` is `<survey>/Work/harmonization-prep`).
The code expands every local it writes and compares each path with the
real folder; a path that does not match is written in full. Batch Stata
19 runs all four lines of section 1.1; `set mem 800m` prints a note and
is not an error.

Section 1.3 opens with the one local the template does not have,
`path_prep`, the survey's durable `Work/harmonization-prep`, built from
the template's chunks. It sits in section 1.3 so that a harmonizer can
paste the whole section into section 1.3 of a template do-file
unchanged. Then come the steps. Every raw file is read as
`"`path_in_stata'/<file>.dta"`.

`assembly.do` holds every step of the plan, in the same order with the
same keys, one comment per step. A dataset with duplicate rules (see
`duplicate_agent.py`) runs them in section 1.3 before it is used: the
master's rules right after its `use`, and a using dataset's rules inside
a `tempfile` block, after its `use` and before the renames, the fixes and
the save. Each block writes `GLD_DUP` lines to the log. It is written whether or not Stata
runs, because the plan is the product and a person may want to run it in
Stata themselves. A key column that needs a type or a leading-zero fix
gets a `tempfile` block that fixes both sides before the join. The block
converts a number into padded text, and it pads a column that is text
already to the same width. A column both files carry is renamed in the
same `tempfile` block, and after the join the do-file puts it back on
the rows only the using file holds:

```stata
rename region _u1_region
...
merge 1:m hhid using "`using1'"
replace region = _u1_region if _merge == 2
drop _u1_region
```

Stata merges on one name on both sides. A step whose key carries another
name in the using file renames it to the master's name inside the same
`tempfile` block, before the merge:

```stata
use "`path_in_stata'/changwad_subnatid2_prev.dta", clear
rename subnatid2 cwd
save "`using1'"
restore
merge m:1 cwd using "`using1'"
```

A column of the using file that already holds one of the master's key
names is dropped first, because the master's key column wins.

Each step writes its counts to the log on a line of a fixed form, so the
pipeline reads them back without reading a data row. After each merge
the do-file counts the three kinds of row, applies the keep rule, and
drops `_merge`:

```stata
quietly count if _merge == 1
display "GLD_STEP 1 MERGE1 " string(r(N), "%20.0f")
quietly count if _merge == 2
display "GLD_STEP 1 MERGE2 " string(r(N), "%20.0f")
quietly count if _merge == 3
display "GLD_STEP 1 MERGE3 " string(r(N), "%20.0f")
display "GLD_STEP 1 ROWS " string(_N, "%20.0f")
* The keep rule of step 1, typed by the person: 1 3.
keep if inlist(_merge, 1, 3)
drop _merge
display "GLD_STEP 1 KEPT " string(_N, "%20.0f")
```

An append writes the rows it added and the rows after it. The duplicate
rules of dataset d write `GLD_DUP d BEGIN`, `GLD_DUP d ROWS n`, one
`GLD_DUP d RULE i DROPPED n` per rule, `GLD_DUP d AFTER n` and `GLD_DUP d
LEFT n`, the duplicate rows the resolved key still has, which must be 0.
`stata_run.parse_log` reads them into `outcome["duplicates"]`, and the
screen shows them after each Stata run in a table next to the tool's own
counts. A count that differs, or a resolved key that still repeats in
Stata, gets a note. The do-file
ends with `save "`path_prep'/assembly/assembled.dta", replace`, where
`path_prep` is the survey's durable prep folder:
`<harmonized folder>/Work/harmonization-prep`. It is never the short
drive alias prep may use for its own reads and writes on Windows,
because the alias exists only while prep runs.

`stata_run.py` runs the do-file through `stata_exec.run_guarded`: the raw
Data folders are read-only, the run stays in the scratch folder
`Work/harmonization-prep/stata_scratch`, the time limit is 20 minutes,
and Windows starts Stata with `/e`. Before anything runs, the guard reads
the locals back the way Stata expands them (`template_locals.folders`).
`path_in_stata` must be the survey's own `Data/Stata` folder and
`path_prep` the survey's durable `Work/harmonization-prep`, by their
spelling. A do-file that names another folder, or a drive alias of
either folder, is refused and Stata does not start.
The guard's save rule refuses a save to a folder, so the final save line
is taken out and the runner adds a save of its own to the durable path,
after it checks that the path sits inside Work. Stata creates the save
folder, and Python does not. `assembly.do` holds two `capture mkdir`
lines, `"`path_prep'"` and `"`path_prep'/assembly"`, right before the
final save, so a person can run it by hand before any final run created
the folder (`stata_run.mkdir_lines`). The Work folder above them exists,
because `assembly.do` sits in it. The guard refuses mkdir, so
`stata_run.code_to_run` takes out exactly that block with the final save.
A mkdir in any other place stays in, and the guard refuses the file. The
runner then adds its own `capture mkdir` lines for the levels that are
missing, before its own save. `stata_run.parse_log`
reads only the `GLD_` lines, the `r(NNN)` codes and the first line of
Stata's error message. A listing or a table in the log never matches.
Batch Stata wraps its log at 79 characters, so the guard sets the line
size to 255, and the r(459) message is read as one block from its first
line down to the code. A message that runs over two lines ("... in the
master" and then "data") still gives the side.

### Running it

`harmonization-prep` runs this step after the classification and before
the board, behind a typed yes. `--assemble-live` authorizes the model
calls without a keyboard, and `--no-assemble` skips the step. Then:

1. After a typed yes, Stata runs `assembly.do` as a check run. It saves
   nothing.
2. The screen shows one table: step, operation, input, key, `_merge==1`,
   `_merge==2`, `_merge==3`, rows after, keep and note. A 1:1 or m:1
   merge whose key is not unique stops Stata with r(459), and the note
   says "the key is not unique in <file>, so the merge is not
   appropriate". Where the running master is the master file itself,
   Stata's counts are compared with the counts `measure_link` expected,
   and a note says when they differ.
3. For each merge, the screen shows the three counts, the flagged key
   columns of the step, and a suggestion, and you TYPE what to keep: `3`, `1 3`, `2 3` or `1 2 3`, in any
   order, with spaces or commas. An m:1 join to a lookup suggests `1 3`.
   A suggestion is never applied without a typed answer. An empty or
   invalid answer is asked again once, and a second one stops without
   saving.
   The check run keeps every row. When a typed rule drops rows before a
   later merge, the counts of that merge in the check run no longer
   hold. Stata then counts again with the rules typed so far, after its
   own typed yes, before the later merge is asked about
   (`assembly.counts_hold`). A rule that drops only an empty `_merge`
   group changes nothing and needs no new count. Each rule records the
   counts it was typed from as `keep_counts`, and the first check run's
   counts as `first_check_counts` when Stata counted the step again. A
   person who declines the count again stops the step, and nothing is
   saved. The table then keeps the old counts of the later merges, and
   each of them gets a note that the counts no longer hold
   (`assembly.stale_sentence`).
4. The keep rules go into `assembly.do`, and after one more typed yes
   Stata runs it again and saves the assembled dataset in the durable
   Work folder. The screen gives the final rows and columns and the
   path. `assembly-plan.md` has a table of the keep rules with the
   counts each rule was typed from and the counts of the last run. When
   the final run counts a merge differently from the counts its rule was
   typed from, the step gets a note and the board asks for a review.

Without Stata on the machine, the plan and `assembly.do` are written and
nothing runs.

### The tests

```sh
python3 -m pytest Codes/assembly -q
```

Every test injects a fake adapter for the classification and a scripted
fake runner for the key agent. No test reaches a model or a network.
Stata is the fake of `tests/stata_fakes.py`, which writes the log real
Stata would write, or real Stata in the classes that prove the data;
those are skipped on a machine without Stata. `tests/test_stata_only.py`
holds the owner's rule: no Python file writes a dataset, a watched run
creates only the dataset Stata saved, and the THA case runs end to end
in real Stata. `tests/test_duplicate_step.py` holds the best key and the
duplicate step, with a scripted duplicate agent
(`agent_fakes.ReadsTheDuplicates`) on a survey with one dataset of each
nature (`tests/duplicate_fixtures.py`), and runs it end to end in real
Stata when Stata is installed. The same file holds a second survey
(`duplicate_fixtures.build_two`) whose numeric columns are `byte`, `int`
and `long` and hold missing values, as compressed GLD data does. It
proves that the storage type decides which column holds text, in memory,
in the do-file and in real Stata.
`tests/test_assembly_cases.py` holds one small test for each case of the
inspection of 2026-10-29: the exact copies the code drops, the repeated
keys it leaves out, a dataset with no join, the merge type of the joins
section, the rows check and the uniqueness row of the board.


## `duplicate_agent.py`

The owner's words: "after the uniqueness table, and before the assembly we
need to sort out the nature of the duplicates (this should use llm
reasoning) ... that process should be agentic, and the agent should be
given tools to assess this".

For each dataset whose best key leaves duplicates, an agent reads the
duplicates with counts only and submits one rule set. The code applies the
rules in memory, measures the result, and accepts them only when no
duplicate of the resolved key remains. Python saves no dataset: Stata
runs the rules in `assembly.do`.

### The natures and the rules

| nature | what the counts show | rule |
|---|---|---|
| exact copies | rows repeat another row in every column | `drop_exact` |
| a rotation panel or repeated visits | a date, visit, round or period column varies inside the groups | `add_to_key` with that column; nothing is dropped |
| the same person answered twice | the person traits agree, the visit, round and period do not vary, the answers differ | `keep_most_complete` |
| different people share a key | a person trait differs inside the groups | `add_sequence` |

The rules apply in the order the agent gives. Rules can combine:
`drop_exact` first, then a rule for the groups that remain.

- `keep_most_complete` keeps, in each group, the row with the most
  non-missing values. Missing is a system missing value, a Stata extended
  missing value, empty or blank text, a text token the agent names
  (`missing_tokens`, such as "NA", compared trimmed and in capitals), a
  code whose value label the agent names (`missing_labels`, such as
  "Don't know", matched in every numeric column's label set), and a code
  it names directly (`missing_codes`). On a tie the later value of the
  date column it names stays, a row with no date never wins over a row
  with one, and on a full tie the last row of the file stays. The rule is
  REFUSED when a visit, round or period column the agent named varies
  inside the groups: that is a measured fact of a panel. The columns are
  the rule's `panel_columns` and each column the agent measured with
  `period_columns`, the tie-break date left aside. A rule with no such
  column needs `no_panel_column_reason`. A date held as text is refused
  for the tie-break.
- Which column holds text is the file's own storage type
  (`is_text_column` and `text_columns`): a column is text only when its
  type starts with `str`. The pandas type cannot answer this, because
  pyreadstat gives every `byte`, `int` or `long` column that holds a
  missing value the object type, which is the type a text column gets,
  and real GLD data is compressed to those types. One decision serves the
  count in memory, the missing spec the rule carries (`missing["text"]`),
  the tie-break date, the label search and the count line the do-file
  writes, so Stata reads the same columns as text. A frame with no file
  behind it falls back to the pandas type.
- `add_sequence` makes `dup_seq` (the constant `DUP_SEQ`, which the owner
  may rename): 1 for every row whose key is unique, and 1, 2, 3 inside
  each group, in the file's row order. It joins the key.
- `add_to_key` refuses a column with fractional values, the one block of
  `key_columns`.

### The tools

Counts only. Each counting tool takes an optional `key` (the best key by
default), `drop_exact_first` to measure the groups that remain after
`drop_exact`, and the agent's `reason`, and counts one measurement.

| tool | what it answers |
|---|---|
| `duplicate_groups` | the groups, their sizes, the rows in them, the rows that are exact copies of another row, the groups of copies only |
| `varying_columns` | which columns vary inside the groups, and in how many groups each one varies |
| `period_columns` | for the columns the agent names as a date, a visit, a round or a period: in how many groups each one varies |
| `person_traits` | for the columns the agent names as person traits: in how many groups they agree and differ |
| `completeness` | in how many groups one row is the most complete and in how many a tie remains, the cells each token and code matches, and how many ties the later date breaks |
| `describe_dataset` | the file header: names, types, labels and value labels; free |
| `value_shapes` | the shapes of the values, a letter as A and a digit as 9; free |
| `submit_rules` | applies the rules in memory and accepts them only when no duplicate remains; the answer gives the counts before and after and the rows each rule drops |

The record of each dataset keeps the rules, the nature and the reason in
the agent's words, the resolved key, the counts of each rule, every
refused rule set with its measured reason, and the path of every call.

### The session, the consent and the budget

The agent runs on the readiness chat loop (`build_runner`). Each dataset
has its own share: at most 8 model requests, 20 measurements, 120 seconds
and 2 turns (`REQUESTS_PER_DATASET` and the others). The worst case is
(8 + 24) sends per dataset. The step asks its own question before it
spends anything (`consent_lines`); `harmonization-prep --duplicates-live`
answers yes and `--no-duplicates` answers no, and a run with no person at
the keyboard takes no. Without a yes nothing is sent, and each best key
keeps its duplicates, FLAGGED, until the code sets its own rules.

### The rules the code sets

When a best key still has duplicates after the step (a person said no,
the step did not run, or the agent's rules were refused), the code sets
rules of its own, with no model call (`code_rules`, called from
`assembly.code_rules` before the duplicates table is shown):

1. `drop_exact` drops the rows that repeat another row in every column.
   An exact copy holds no information, so nothing is lost.
2. In a U dataset, `leave_out_repeated` on the best key drops every row
   of a key value that two or more different rows still share, so the
   join can hold each row of the master once. It runs only when the
   running master after the appends holds its own key once
   (`assembly.master_holds_its_key`). When the master repeats its own key,
   a U dataset cut to one row per key would still meet several master
   rows. It also leaves nothing out when every row shares its value with
   another row (`leaves_rows`): those columns are then no key of the
   dataset, and the join measures the dataset as it is.

A dataset with no duplicate left is `resolved`, with `by_code` true, and
its earlier status in `step_status`. A dataset that still has duplicates
(the master or a slice with rows that differ, or a master that repeats
its own key) keeps that status, and its record carries the drop of the
copies and the duplicates left. `key_agent.effective_record` reads the
duplicates left, so the joins and the plan see them. The plan adds
`leave_out_repeated` on the join columns for a join measured 1:m (see
step 5a of the plan, `with_leave_out`). The agent's tools never offer
`leave_out_repeated`: it is in `CODE_RULES` and not in `RULES`.

The duplicates table, `duplicate-resolution.md` and the board say that
the code set the rules. A dataset with rows left out stays yellow, and
the board asks for a review. A dataset can hold two `leave_out_repeated`
rules: one on the best key before the joins, and one on the join columns
in the plan. `left_out_of` gives the sum of the keys and the rows of
both, and the texts name both. The board reads the plan's rules, so the
uniqueness row and the duplicates row also ask for a review when the
plan leaves keys out after the agent's rules, for example after
`add_sequence`, and the duplicates row names the dataset, the keys and
the rows.

In `assembly.do` and in the exported do-file, each rule the code set has
a comment as a harmonizer writes it (`code_rule_comment`), for example
"* p_labor.dta: drop the rows that are exact copies." and "* p_labor.dta
has 10 values of hhid pid quarter with two or more different rows, 20
rows in all. We cannot tell which row is right, so we leave them out of
this merge." When the plan leaves keys out after the agent's rules, the
comment says what the agent found: "In p_labor.dta the agent found:
different people share the key. Its rules keep the 20 rows of 10 values
of hhid pid quarter, and a merge on hhid pid quarter would repeat rows
of the master." The nature of the entry stays the words of the
duplicate step. (These counts are invented.)

### Stata

`do_lines` writes the block of one dataset. For `drop_exact`, `duplicates
drop`. For `add_to_key`, nothing: the key grows. For `keep_most_complete`,
a count of the non-missing values of each row with the agent's tokens and
codes, then `bysort <key> (_dup_nm _dup_hasdate <date> _dup_row): keep if
_n == _N`, then the helper columns go. For `add_sequence`, a stable row
number, then `bysort <key> (_dup_row): generate long dup_seq = _n`. For
`leave_out_repeated`, `duplicates tag <columns>, generate(_dup_rep)`,
`drop if _dup_rep > 0` and `drop _dup_rep`, with a comment that gives the
keys and the rows it leaves out. The block ends with `duplicates report`
on the resolved key and its `LEFT` count. `block_problems` is part of the guard (`stata_run.code_to_run`):
inside a block it accepts only these lines, and outside a block it
refuses a `duplicates` command, a helper column, a `GLD_DUP` line and a
new `dup_seq`. Outside a block it reads each line without its quoted
texts, so a path under a folder named `duplicates`, `_dup_old` or
`GLD_DUP` is accepted. A `display` statement is the exception: a
`GLD_DUP` in its quotes is refused, because `display` writes it to the
log as a marker line. Inside a block, a variable name follows Stata's
rule for Unicode names: the first character is a letter of any script or
an underscore, and every character after it is an ASCII letter, an ASCII
digit, an underscore or a character outside ASCII. So `año` and a Thai
name with a combining vowel sign are accepted, and a name with an ASCII
operator, bracket or quote is refused.

`ResolvedReader` gives each dataset after its rules, in memory, to the
joins, the plan and the prep chat, so they measure what Stata merges.

The reports are `duplicate-resolution.md` and `duplicate-resolution.json`
in the prep folder, `Work/harmonization-prep`. The plan keeps the rules of
each dataset it reads under `duplicate_rules`, in the order of the
do-file, and its fingerprint changes when a rule changes.

## `prep_tools.py`

The harmonization-prep agent's own tools. The agent is the readiness
agent's loop, the same gates and the same run log, with one extra tool
set mounted. `readiness_chat.build_tools(..., stage="prep")` mounts it;
the readiness stage mounts none of it and answers every one of these
names with a pointer to prep.

Read and measure. Free, local, silent, never a data value:

| tool | what it answers |
|---|---|
| `read_classification` | what each dataset is, and which one the code marked the master |
| `read_assembly_plan` | the ordered steps with their keys and joins, the U datasets left out with no join, and whether the do-file and the dataset still match |
| `describe_datasets` | the columns of each dataset, what each column is, whether a key may use it, its role in the key agent's identification universe, and its flags |
| `measure_key` | the rows, the distinct combinations and the duplicates of one candidate key |
| `explain_duplicates` | why a key leaves duplicates: copies, missing keys, the column that would split them, and how many units they sit in |
| `compare_columns` | what one join column looks like on each side, under one name or two |
| `measure_link` | the counts of one candidate join whose key may carry other names on each side |
| `read_duplicate_rules` | what the duplicate step found and the rules of each dataset: the best key, the duplicate rows, the nature, the agent's reason, the rules with the rows each one drops, and the resolved key |

Every counting tool reads each dataset after its duplicate rules, which is
what Stata merges (`PrepTools.reader`, a `duplicate_agent.ResolvedReader`
over the rules of the plan on disk).

`measure_key`, `explain_duplicates`, `compare_columns` and
`measure_link` are `key_tools`' own functions behind `key_columns.decide`,
so the block is the block the key step enforces: a decimal column never
enters any key, whatever the counts would say. A flagged column is
measured, as in the key step, and each of the four answers names it in
`flagged_columns`, with the key agent's reason when the dataset's key
keeps it. The first two read the flags of a primary key, in the
dataset's role from the classification. The last two read the flags of a
join key. `measure_link` also says `refused` when the two sides share no
value.

The chat reads the key agent's universe from the plan's key records.
`describe_datasets` shows each column's universe role and flags, and
`explain_duplicates` ranks the universe columns and names the sampling
unit by its role. A key column that the chat measures outside the
universe is still read. The prompt carries
`key_columns.describe_rule(prep_chat=True)`: the key agent's roles,
flags and blocks. It no longer says that a characteristic of the person
is refused. The person in the chat decides, and each change still waits
for a typed yes. `explain_duplicates` is free and silent like
`measure_key`: it asks nothing and writes nothing.

Change and write. Each one prints the exact change and waits for a typed
yes at the keyboard:

| tool | what it does |
|---|---|
| `set_assembly_step` | changes a key, moves a step, drops a dataset from the plan, or puts one back; `using_key` names the using file's key columns when they carry other names |
| `set_merge_keep` | sets what one merge keeps, `3`, `1 3`, `2 3` or `1 2 3`, and rewrites `assembly.do` |
| `write_assembly_do` | writes or refreshes `assembly.do` |
| `run_assembly_do` | runs `assembly.do` in Stata and reads the `_merge` counts of each merge back from the log |
| `set_duplicate_rules` | changes the duplicate rules of one dataset whose best key leaves duplicates, measured as the duplicate step measures them, and then measures the plan again |

`set_duplicate_rules` applies the rules in memory to the raw file on the
best key and refuses them, before it asks, when a duplicate of the
resolved key remains, and when the plan after them makes a join m:m,
matches no row or stops a step. Its panel gives each rule with the rows
it drops, the resolved key, the rules it replaces and the measured plan.
After a typed yes it rewrites `assembly-plan.json`, `assembly-plan.md`
and `duplicate-resolution.md`, clears the keep rules, and leaves
`assembly.do` stale until `write_assembly_do`.

`run_assembly_do` is the only Stata in the chat. The agent explores with
the Python tools above, which ask nothing. It refuses, and asks nothing,
when the plan or `assembly.do` is missing, when `assembly.do` no longer
matches the plan, when it reads another Data/Stata folder or saves in a
folder that is not the survey's durable Work folder, and when Stata is
not on the machine. After one typed yes it runs the exact `assembly.do`
through `stata_run.run_do_file`. When a merge has no keep rule yet, the
run is a check run and saves nothing. It is also a check run, with
every rule applied, while a rule waits for its counts: the rule was typed
from counts that the rules before it can change. The answer then names
each step whose counts changed, and the person types its rule again. A
rule set with `set_merge_keep` before any Stata run counted its step has
no `keep_counts`. Nobody saw the three counts when it was typed, so it
never reaches a save: `assembly.keep_problems` lists it as "not
counted", the next run is a check run, and the answer gives the counts of
the step and asks for the rule again. When every merge has a rule that
was typed from Stata's counts, and every rule holds, Stata saves the
assembled dataset in the durable Work folder. The answer says
whether the run succeeded, with the error code and Stata's error line
when it did not, and gives the counts of each step. It never holds a data
value. The run log records the result as an `assembly_do_ran` entry.

`set_merge_keep` takes one of the four forms a person types, shows the
counts of the last Stata run for that step and the suggestion, and after
a typed yes writes `keep if inlist(_merge, ...)` into `assembly.do`. The
rule records those counts. When a rule before this step changed after
that run, the panel says that the counts may no longer hold. When no
Stata run counted the step, the panel says that `run_assembly_do` runs a
check run first, and that the rule must be typed again from its counts.

`set_assembly_step` measures before it proposes, with counts only. It
applies the change to a copy of the plan, rebuilds every field the key
decides, and walks the changed plan with `assembly.measure_plan`. Each
merge step's cardinality comes from the uniqueness of its two sides,
counted on the raw files, so a stored expectation that is wrong is
corrected and said out loud. A change that makes any join m:m is refused
before the question is asked, and so is a change that stops a step. The
panel carries the measured plan and the `_merge` counts `measure_link`
expects. A change clears every keep rule, because the counts they were
chosen from change.

A key that identifies rows is a primary key, so `set_assembly_step`
reads it with the primary-key rule, in the role of the dataset. The key
of an append identifies the rows of the appended master, so it is read
that way before anything is measured. The key of a merge identifies the
rows of the side that is unique on it: the using file of an m:1 or a 1:1
merge, and the running master of a 1:m merge. The count walk says which
side that is, so the check runs after the walk and before the question.
After a 1:m step the count walk reads the running key in the master's
names, as the plan does, so a later 1:m step on that key is not called
m:m.
A column with fractional values is refused there. An education code that
happens to be unique inside each household carries a flag and no block,
so the chat measures it and asks the person, and nothing changes without
the typed yes. An industry code still joins an industry lookup, because
it keys the lookup.

Each panel lists the flagged key columns of the steps it approves (see
"The flags before a typed yes"). When the chat sets a key that keeps a
flagged column, the panel of `set_assembly_step` lists that column with
its flag and says that no model gave a reason for it, so the person
reads the flag before the typed yes. No new model request is made.

Each panel states only what its own tool does. The panel of
`run_assembly_do` says whether the run is a check run that saves nothing
or the final run that saves the dataset, and where. The panels of
`set_merge_keep` and `write_assembly_do` say that Stata does not run.

An append step's key is the plan's own key after the appends. `set_key`
on an append step therefore sets `append_key` and the key of every append
step together, and the panel gives the rows the appends repeat on that
key, counted on the raw files.

A plan with no step assembles to the master alone, so the panel and the
answer give the master's own row and column count instead of zero.

The plan, `assembly.do` and each Stata run carry the fingerprint of the
plan they were made from. A change gives the plan a new one, and
`read_assembly_plan` then reports the do-file and the Stata counts as
stale.

### The tests

```sh
python3 -m pytest Codes/readiness/tests/test_prep_chat.py -q
```

They run the real tools through the real chat dispatch, with a fake
keyboard and a scripted fake runner. No test reaches a model or a
network. One of them greps everything the model and the person see for
the fixture's two data sentinels.
