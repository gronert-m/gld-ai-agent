# Codes/assembly

The steps that put a survey's datasets together. The folder holds two
steps, the three modules the second one is built from, and the tools the
harmonization-prep agent uses to read and change what they wrote.

| file | what it does |
|---|---|
| `dataset_classification.py` | says what each dataset is and marks the master |
| `key_columns.py` | the rule about what a key column may be, for a primary key and for a join key |
| `currency_names.yaml` | the currency names a label can carry, from the ISO 4217 list |
| `key_tools.py` | the free measurements: `measure_key`, `explain_duplicates`, `compare_columns`, `measure_link` |
| `link_evidence.py` | reads the survey's own do-files, read-only, for lines that map one column to another |
| `key_agent.py` | the bounded agent session that finds one key per dataset, and the code that proposes the links |
| `assembly.py` | the plan, the run, the do-file and the screen |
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

Exactly one dataset is the master. Every other row is `U`. The master's
note ends with the rule that chose it, in plain words.

Each rule is its own function, and each has its own tests. A change to the
order is a change to `MASTER_RULES`.

### The model call

ONE call covers the whole survey. A per-dataset call cannot see that two
files are month slices of one another, and that pair is what the append
rule needs named.

The payload carries, per dataset: the file name, the row count, the
variable count, every variable name with its label, the number of
categories of every categorical variable, and whether the file carries
psu, strata, a weight, a household identifier, a person identifier and a
period variable, and whether a period variable is constant in that file.

No data value and no category value enters it. `payload_entry` is an allow
list, and a test greps the built payload for two sentinels that sit in the
fixture's data cells.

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

The model backend is doc-review's adapter stack, so it runs on the bank
gateway (`WB_TEAM_NAME`) or on the Anthropic API (`ANTHROPIC_API_KEY`).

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
no note. A note on the screen means a person has to look.

A note appears for unmatched rows, duplicates left after the best key,
missing values in a key, a type or leading-zero mismatch, a cardinality
that did not hold, and a dataset left out of the plan. The same table and
the same notes go into `assembly-plan.json` and `assembly-plan.md`.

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

### The key columns

A key is the set of columns that identifies a row. Nothing in the file
says which columns those are, and the answer differs from survey to
survey, so the work is split: an agent proposes a key and the code
measures it.

A key does one of two jobs, and the rule is different for each job. A
PRIMARY KEY identifies the rows inside one dataset. A JOIN KEY connects
two datasets and may repeat on one side: a person file joins a geography
lookup on its province code, and the code repeats once per person.

`key_columns.py` decides what a key column may be, and the decision is
enforced in code, not in the prompt. `decide(name, label, purpose,
dataset_role)` takes the purpose (`primary_key` or `join_key`) and the
role the classification gives the dataset (a survey file, or a `lookup`,
`crosswalk`, `geography_lookup`, `industry_lookup`, `occupation_lookup`,
`education_lookup` or `aggregate` table). A primary key of a survey file
must be a sampling or an identification variable:

| role | examples |
|---|---|
| sampling unit | psu, fsu, cluster, enumeration area, segment |
| stratum | stratum, sub-stratum |
| geography | region, province, district, municipality, ward, village |
| household | the household serial, the household identifier |
| interview | the schedule, the questionnaire, the record, the interview number |
| visit | the visit, the round |
| period | month, quarter, wave, week, year |
| person line | the roster line number inside the household |

Everything else is refused, above all a characteristic of the person:
sex, age, education, employment, wages, industry, occupation, marital
status and migration.

The geography role reads the GLD names too: `subnatid1`, `subnatid2` and
so on carry their level as a concept, the previous coding `subnatid2_prev`
is a concept of its own, and `subnatidsurvey` is the survey's own level.
A code of level 2 is therefore never proposed as a link to a code of
level 1.

Industry, occupation and education codes depend on the context. They never
identify a person, so a survey file's primary key refuses them. They may
key a lookup table of their own kind, or a lookup, crosswalk or aggregate
table that names no kind, and they may join a survey file to such a
lookup as a repeating code.

GLD labels name an industry or an occupation code by its job: "ISIC code
of primary job 7 day recall", "Occupation in main job", "Branch of
economic activity". When the name or the label says the column is an
industry or an occupation code, the words job, jobs, work, activity and
activities in the label say which job the code describes, and they do
not refuse it. Every other refusal still applies. "Hours worked in the
industry", "Employment status in main job" and "Type of employment in
main occupation" stay refused, because they describe the employment
itself. An education code does not get this reading: education describes
the person, and "Work below your level of qualification" is a question
about the job.

The label's meaning overrides an identifier-like name. A label that
describes an amount of money (amount, income, wage, paid, received,
price, cost, rent, value and their like), a rate ("per hour", "per
month"), a currency, or a characteristic of the dwelling (rooms, roof,
tenure, water, toilet) refuses the column, whatever the name says. The
currency names are the ISO 4217 names in `currency_names.yaml`, so the
code names no country's money. A column named `house` with the label
"living quart (baht)" is refused, and one with the label "House number"
is a household serial.

The values decide as well, in any language. A number column with a
fractional value is refused, and so is a column whose values read as a
continuous quantity: at least 30 distinct values, spread over three or
more digit widths, filling less than a tenth of their range, with at
least half of them round multiples of ten. A real identifier meets some
of those conditions and not all four. `key_tools.column_profile` reads the
counts, and the values are read only for a column the name and the label
already allow.

A column that nothing explains may still join when a harmonization
do-file of the survey maps it to a known identifier: `gen subnatid2 =
cwd` documents that `cwd` holds level-2 geography codes. That is
DOCUMENTED evidence. `link_evidence.py` finds such lines in the `.do`
files of the survey's own `Programs` folders, raw and harmonized, reads
nothing outside the survey folder, and keeps only the two names, the file
and the line. A documented line never turns a characteristic into a key:
the partner must be an allowed identifier, and a refusal still wins.

Each column is read from its NAME and its LABEL together. `hhno` is read
from the name. `v01` with the label "Household serial number" is read
from the label. A column that neither explains is refused, because a key
built out of a column nobody can name is a key nobody can check. A
refusal beats an allowance: `b4_q7` with the label "Education level" is
refused, because the mistake in the other direction costs a wrong merge.

The refusal names the column and the reason, and it carries the whole
allowed list, so the agent can read the rule at any moment.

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
4. The columns that would split them: each allowed column that is not in
   the key yet, with the number of groups it varies in and the
   duplicates that would remain if it were added. The best comes first,
   and at most 10 come back. The count that would remain is the count
   `measure_key` gives for the wider key.
5. Where they sit: the duplicates fall in N of M sampling units, when a
   column holds the sampling-unit role. It is a count, never a unit code.

The three kinds in parts 2 and 3 and the rest do not overlap, and they
add up to the duplicates. A refused key column is refused with the same
refusal `measure_key` gives. The cost stays bounded: only the rows of a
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
agent uses (`readiness_chat.build_runner`), with the three tools above
plus `submit_key`. The prompt tells it to call `explain_duplicates` when a
key leaves duplicates, before it guesses the next column. For each dataset it proposes a key, measures it, and keeps
going until the key is unique or the candidates run out. It submits the
key columns, whether the key is unique, the duplicates left, the rows
with a missing key value, the level the key implies, and every key it
tried and rejected with the counts.

The code measures a submitted key again before it records it, so the
counts in the report are measured and not taken on trust.

Four caps: at most 40 model requests, at most 120 key measurements
(each `measure_key` and each `explain_duplicates` call counts one), a
wall-clock deadline of 600 seconds, and a stop as soon as every dataset
has a key. A dataset the agent cannot solve does not stop the rest.

Each dataset's record says what one row is (`grain`: household, person,
job, activity, or the table's kind), the columns that identify its rows
(`primary_key`), and the columns that may join another dataset,
primary-key columns included, by concept (`link_candidates`). Its status says what really
happened, and a status never claims a measurement nobody made:

| status | meaning |
|---|---|
| `unique_primary_key_found` | the submitted key identifies every row |
| `candidates_measured_not_unique` | keys were measured, and none identifies every row |
| `no_allowed_candidate` | every column was refused before anything was measured |
| `candidates_not_measured` | allowed columns exist, and the agent measured none |

### The links

The keys identify rows. The links connect datasets, and they are a
separate question, decided in code after the agent's session.
`key_agent.find_links` takes every dataset whose key is unique, drops the
key columns it does not need, and looks for a partner for each key column
among the columns of the other datasets. A partner needs support:

1. the same column name;
2. a documented mapping from a do-file of the survey;
3. one specific concept on both sides (a GLD geography level, or an
   industry, occupation or education code) when the dataset is a lookup
   whose classification names that kind of code, or no kind.

A value overlap alone is never support. A key column with no supported
partner, or with two partners of the same support, gives
`needs_mapping_evidence`, and nothing is joined. Every supported link is
measured with `measure_link`, and the data decides its status:
`join_key_names_differ` or `join_key_names_match` for a confirmed link,
`no_value_overlap` when the two sides share no value, and
`unsafe_many_to_many` when neither side is unique. A link carries
`left_dataset`, `left_key`, `right_dataset`, `right_key`,
`expected_cardinality` and its `evidence`.

### The plan

Built in code from the classification and the keys.

1. The period slices of the master's own module are appended first, in
   period order, starting from the master. The order comes from the
   classification word, or from a period column that is constant in each
   file. When neither can be read the files are appended in file name
   order and the screen says so.
2. The appends can widen the key. Two month slices are each unique on the
   household and the person, and after the append they are not, so the
   constant period column joins the key.
3. Then every remaining dataset is merged onto the master, one step at a
   time, from the coarsest level to the finest. Each step joins on the
   columns the using file's key shares with the key of the RUNNING
   master, which is the dataset the earlier steps leave behind. The
   cardinality comes from the keys: `1:1` when the shared columns are
   both keys whole, `m:1` when they are the using file's key alone, `1:m`
   when they are the running master's key alone. A side whose measured
   key leaves duplicates does not count as unique, because Stata refuses
   a `merge 1:1` whose master repeats a key.
4. A 1:m step makes the running master repeat its key, and the key of the
   running master then becomes the using file's key. A household file, a
   person roster and a job roster give two 1:m steps: the first on
   `hhid`, the second on `hhid pid`. Decided against the master FILE both
   steps would join on `hhid`, the second one would be m:m, and the job
   of one person would be paired with the age of another.
5. A dataset whose key shares no column with the key of the running
   master joins on its confirmed link instead, when the running master
   holds the link's columns. Such a step stores `left_key`, the master's
   columns, and `right_key`, the using file's, and it is `m:1`. The table
   shows it as `cwd = subnatid2`, and its note gives the evidence and the
   overlap measured before the plan. The lookup, crosswalk and aggregate
   tables go last.
6. A dataset that cannot be joined is left out of the plan with its
   status and its reason: no key could be measured for it, its key shares
   no column with the key of the running master and nothing documents a
   link, the link's two sides share no value, or the shared columns
   identify neither side and the join would be m:m. The plan never writes
   a step Stata refuses, and nothing is ever saved from an m:m join.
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

### The do-file and Stata

Python plans and Stata merges. No code of this step appends, merges or
saves a dataset in Python: the owner wants the Stata code tested in
Stata, and nothing saved from Python.

`assembly.do` holds every step of the plan, in the same order with the
same keys, one comment per step. It is written whether or not Stata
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
use "`raw'/changwad_subnatid2_prev.dta", clear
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

An append writes the rows it added and the rows after it. The do-file
ends with `save "`out'/assembled.dta", replace`, where `out` is the
survey's durable Work folder:
`<harmonized folder>/Work/harmonization-readiness/assembly`. It is never
the short drive alias prep may use for its reports on Windows, because
the alias exists only while prep runs.

`stata_run.py` runs the do-file through `stata_exec.run_guarded`: the raw
Data folders are read-only, the run stays in the scratch folder under
Work, the time limit is 20 minutes, and Windows starts Stata with `/e`.
The guard's save rule refuses a save to a folder, so the final save line
is taken out and the runner adds a save of its own to the durable path,
after it checks that the path sits inside Work. Stata creates the save
folder, and Python does not. `assembly.do` holds one `capture mkdir`
line for each level of the durable folder (Work,
Work/harmonization-readiness and the `out` folder), right before the
final save, so a person can run it by hand before any final run created
the folder (`stata_run.mkdir_lines`). The guard refuses mkdir, so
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
3. For each merge, the screen shows the three counts and a suggestion,
   and you TYPE what to keep: `3`, `1 3`, `2 3` or `1 2 3`, in any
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
in real Stata.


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
| `read_assembly_plan` | the ordered steps, their keys, what was left out, and whether the do-file and the dataset still match |
| `describe_datasets` | the columns of each dataset, what each column is, and whether a key may use it |
| `measure_key` | the rows, the distinct combinations and the duplicates of one candidate key |
| `explain_duplicates` | why a key leaves duplicates: copies, missing keys, the column that would split them, and how many units they sit in |
| `compare_columns` | what one join column looks like on each side, under one name or two |
| `measure_link` | the counts of one candidate join whose key may carry other names on each side |

`measure_key`, `explain_duplicates`, `compare_columns` and
`measure_link` are `key_tools`' own functions behind `key_columns.decide`,
so the rule is the same rule the key step enforces: a characteristic of
the person can never enter a key, whatever the counts would say. The
first two check a primary key, in the dataset's role from the
classification. The last two check a join key. `explain_duplicates` is free
and silent like `measure_key`: it asks nothing and writes nothing.

Change and write. Each one prints the exact change and waits for a typed
yes at the keyboard:

| tool | what it does |
|---|---|
| `set_assembly_step` | changes a key, moves a step, drops a dataset from the plan, or puts one back; `using_key` names the using file's key columns when they carry other names |
| `set_merge_keep` | sets what one merge keeps, `3`, `1 3`, `2 3` or `1 2 3`, and rewrites `assembly.do` |
| `write_assembly_do` | writes or refreshes `assembly.do` |
| `run_assembly_do` | runs `assembly.do` in Stata and reads the `_merge` counts of each merge back from the log |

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
side that is, so the check runs after the walk and before the question. An education code that happens to be unique inside each
household is therefore refused as a person key, and an industry code
still joins an industry lookup, because it keys the lookup.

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
