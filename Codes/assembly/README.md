# Codes/assembly

The steps that prepare a survey's datasets to be put together. Today the
folder holds one step, the dataset classification. The next build adds the
assembly step here.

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
`round-N`), and `all-in-one` for a single file that holds everything. Two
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

### The tests

```sh
python3 -m pytest Codes/assembly -q
```

Every test injects a fake adapter. No test reaches a model or a network.
