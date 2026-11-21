# Glossary

The objects this pipeline works with, in plain words, from the largest
to the smallest. Every tool and every entry in
[CHANGELOG.md](CHANGELOG.md) uses these words in exactly this meaning.

**Question block.** A pointer to lines that belong together in a document,
such as one question and its answers. The model chooses the first and last
line. Code adds three lines on each side. A block can span pages. It is a
reading aid, not a new citation or a rule about what the agent may read.

**Variable block.** A **question block** of a codebook: the lines of one
variable entry, with the variable name, its label and its value codes. The
block id is the variable name. Only a survey with no file in
Doc/Questionnaires gets variable blocks. A PDF codebook gets them from the
paid map, after one typed yes. A Word codebook gets them from code for
free. The find and the fill read them with `read_blocks`, and the whole
pages stay available. CHANGED (release 26; owner rule of 2026-11-16): an
Excel, CSV or text codebook gets no variable blocks, because the doc map
runs only for PDF and Word files. The agents read such a file with the file
tools.

**Tab block.** A **question block** that holds the rows of one tab of an
Excel codebook. Code makes tab blocks for free when the workbook has two or
more tabs and no column that code can read as the variable names. The block
id is the tab name, and the find and the fill read one tab with
`read_blocks`. A tab longer than one part of the file tool (20,000
characters) gets one block for each part, for example `Codes part 2`. The
map record of such a codebook holds the **document map flag**
`no_variable_column`. Added on 2026-10-20 (owner: "maybe try, at least by
tabs, if there are multiple tabs").

CHANGED (release 26): code makes no new tab blocks, because the doc map
runs only for PDF and Word files. A tab map that code saved before still
shows in the map views.

**Dense page.** A page whose text is at least the configured token estimate.
The starting threshold is 1,500 tokens, estimated at four characters per
token. `GLD_HEAVY_PAGE_TOKENS` changes it in the user settings or environment.

**Reading mode.** How an agent first reads a document: the whole attached
file, listed pages, or question blocks. Page tools stay available.

**Document map flag.** One yellow sentence about a reading problem. The
stored codes are `fallback_pages` (use pages after a failed question map),
`scan_page` (read the page image), and `read_past` (add a page that a find
used outside its map to its next slice). Since 2026-10-20 the code
`no_variable_column` marks an Excel, CSV or text codebook with no column
that code can read as the variable names. The agents read such a file by
**tab block**, or read the whole file when it has one tab. A flag does not
stop a run.

## The survey and what is inside it

**Survey.** One folder from a statistics office, for one survey in one
year. Example: `THA_2003_LFS-Q1`. It contains data files, document
files, and program files.

**NSO.** The national statistics office that made a survey and delivered
its files. The text of the tools and of the agents says "NSO" for it. Added
on 2026-10-15 (the reply rules).

**Folder of many surveys.** A chat root that is not a master or
harmonized folder, not a folder inside one, and holds no master or
harmonized folder directly. Examples are a country folder and a folder of
countries. The tools find its surveys by the **GLD layout**:
`<country>/<survey>/<master>`, at most three levels below the root, as the
survey board finds them. A **survey folder** is a folder that holds a
master folder (a name that ends in `_M`) or a harmonized folder (a name
that ends in `_A_GLD`). A root can have the name of a folder inside a
master, such as `Data`, `Work` or `Archive`. It is a folder of many surveys
when it holds surveys by the GLD layout and no master or harmonized folder
sits above it. A chat rooted at a folder of many surveys never
guesses the survey (the owner, 2026-10-07: "If many surveys then we need to
specify where... If not all surbeys, it should ask back, what country do
you want me to add it").
- `create_folder` with a path that names no survey, such as
  `Doc/Technical/Archive`, answers with a **question back**: "which
  survey?", with the list of surveys. Nothing changes. The person then
  names the survey, the master folder, the country folder or the country
  code, or says "all surveys". A name copied from the list, such as
  `GEO/GEO_2024_LFS`, also names its survey. The folder is made inside the
  master folder of each named survey, behind one typed yes, and the answer
  has one line for each. "All surveys" leaves out an old copy kept below a
  folder named Archive.
- An archive move or a conversion is judged inside the survey that holds
  the place, as in a chat rooted at that survey folder. A place in no
  survey of the layout never gets a new archive folder: the tool answers
  with the question back.

In a chat rooted at a survey folder, the survey is known, so
`create_folder` puts `Doc/Technical/Archive` into its master folder.

**Folder alias.** A shorter name for the same folder. On Windows, prep
temporarily assigns an unused drive letter, such as `X:`, to its prep
folder, so Python can reach deeply nested reports while the run lasts.
Files stay in the original folder. The alias serves Python's own reads and
writes and nothing else: no screen, panel, chat answer or file names it.
Every path a person reads names the durable folder, and Stata never uses
the alias. When the alias is on, prep says once: "Windows long-path
protection is on. Files stay in <the prep folder>."

**Prep folder.** `Work/harmonization-prep` in the survey's durable Work
folder: the Work folder of the newest `_A_GLD` folder, or `<survey>/Work`
when there is none. Every file harmonization-prep and its agent write goes
there: the classification table and its kept answers, the assembly plan
with the key records, `assembly.do`, the label reports and
`label-summary.md`, the **prep log**, the Stata logs and scratch in
`stata_scratch`, the assembled dataset in `assembly/assembled.dta`, and
the **label do-file** in `labels`. The readiness outputs stay in
`Work/harmonization-readiness`. Prep reads them there, for **the gate**,
and only its **courtesy check** writes run records there. Until
2026-09-19 prep wrote into
`Work/harmonization-readiness/metadata`. Those old files stay where they
are. When a survey has prep outputs only there, the prep agent, wba and
the survey board say so and ask for a new prep run.

**Dataset.** One data file inside the survey, in Stata format
(`.dta`). A survey often has several: a person file, a household file,
one file per quarter.

**Variable.** One column inside a dataset. Example: `age`.
A variable can carry two kinds of description:

- **Variable label.** One sentence saying what the column is.
  Example: "Age in completed years".
- **Value labels.** The meaning of each code. Example: 1 = Male,
  2 = Female. A variable whose codes are text ("M"/"F") cannot carry
  value labels in Stata; it must first be **encoded** (turned into
  numbers with labels).
- **Label note.** A note attached to a variable that holds its full
  original label. Stata cuts a variable label at 80 characters, so
  when a source label is longer, the conversion stores the whole
  sentence as note 1 of the variable and keeps the first 80
  characters as the label.

**Document.** A file in the survey's `Doc` folder: a questionnaire, a
report, a codebook. The document check names and files these.

**Language version.** One copy of a document in one language. The same
questionnaire in Mongolian and in English is two language versions of one
document. When two or more language versions exist, each one gets a
**language suffix** in its file name.

**Language suffix.** The part of a file name before the extension that names
the language of a **language version**: a hyphen and the ISO 639-2 code in
upper case, for example `-ENG` in `MNG_2024_LFS_Q-Main-ENG.pdf` (an invented
name). A document with one language version has no language suffix. The
provenance ReadMe never has one. Before release 26 the suffix was the
two-letter code, for example `-EN`.

**Language list.** The file `Environment Prepping/languages.yaml`, with 401
ISO 639-2 codes for 404 languages. The script
`Codes/docreview/make_languages.py` makes it from the sheet
`Language_Codes_Simple` of `language_schema.xlsx`, which is the source. A
code that two languages share, such as `bin` for Bini and Edo, is one entry.
The model names the language as a code, and code checks the code against
this list.

**License agreement.** The agreement with the data provider that sets the
rules for the use of the data and names the people who may access it. The
document type is `license_agreement`, with the prefix `License-Agreement-`,
in `Doc/Technical`. Added in release 26.

**Archive folder.** A folder that keeps files taken out of use. It sits
directly inside the folder of the files it holds. A survey can have four
(the owner, 2026-10-04: "It should be permitted to do that for
Doc/Technical, Doc/Questionnaire, Data/Original, Data/Stata. It should not
create the Archive in Data or Doc top folders"). No check reads the files in
any of them, and the pipeline deletes nothing in them.

- **`Data/Original/Archive` and `Data/Stata/Archive`.** Any file retired
  from that folder, of any type, such as an earlier delivery, last year's
  `.dta` or an alternate representation of a dataset. Each one sits
  directly inside its folder of the master folder, never in the harmonized
  folder. The chat creates it with `create_folder`, and `move_file` and
  `copy_file` put files into it. The data check counts its files on a line
  of its own and does not list it as a skipped folder.
- **`Doc/Questionnaires/Archive` and `Doc/Technical/Archive`.** A document
  retired from that folder: the original of an upgraded document (see
  Upgrade) or a spare copy of a document. A document whose folder is not
  known yet, such as the original of a document converted at the top of
  `Doc`, goes to `Doc/Technical/Archive` (the owner chose
  "Doc/Technical/Archive"). The pipeline moves files there after a typed
  yes. The doc check counts the files of each one on a line of its own, and
  the promotion into `_A_GLD` leaves them behind. In the adaptation folder,
  the promotion puts its old files into a dated folder inside it (see
  Promotion).

A folder with the same name in other capitals, such as `archive`, is the
same folder. The check adds a note that asks for a rename, and the note
never puts the survey in REVIEW. No tool creates a new `Data/Archive` or
`Doc/Archive` on its own (see Legacy archive folder): a chat tool flags it
and asks "Are you sure you want to proceed?", and it makes the folder only
after a typed yes (since 2026-10-27). That rule is about the `Data`
and `Doc` folders directly inside the master or harmonized folder. The
tools find these two by the folders around them, whatever the master
folder is called. A folder named data or doc below `Data`, `Doc`,
`Programs` or `Work` inside the master or harmonized folder, such as
`Work/doc`, is not one of them, and a converted file there keeps its
original in an archive folder beside it. A folder with such a name above
the master or harmonized folder does not count, and a folder named
archive above it does not count either. A folder named archive that holds
an older master inside a newer master or harmonized folder, such as
`<master>/Archive/<older master>`, does not count. It is not one of the
four archives or a legacy archive folder, and only those keep the place
below them as it is.

**Legacy archive folder.** An archive at the top of `Data` or `Doc`,
`Data/Archive` or `Doc/Archive`, that a survey already has. Before
2026-10-06 the tools made these two. It stays: the checks still skip it and
count its files, no step moves a file out of it, and the label steps do not
read it. The pipeline puts no new archived file in it. A chat tool makes
a new one only after a flag and a typed yes (since 2026-10-27). `move_file`
can still put a file into one that exists, after a typed yes. The GFFS contract lists the two in
`legacy_archive_folders`.

**Numbered archive name.** The name that a file takes when it moves into an
archive folder that already holds a file of the same name. The number goes
before the extension: `oldcopy.pdf` becomes `oldcopy1.pdf`, then
`oldcopy2.pdf`, and so on (the owner, 2026-10-07: "for an old copy just
rename it to oldcopy.pdf to oldcopy1.pdf"). When the name before the
extension ends in a digit, the number goes after an underscore:
`LFS_2023.pdf` becomes `LFS_2023_1.pdf`, then `LFS_2023_2.pdf` (the owner,
2026-10-07: "Yes _1.pdf works"). Every archive move uses it:
`move_file`, `convert_document` and `apply_proposed_action` in the chat,
the archive question of harmonization-readiness, and the archive steps of
the doc check. Nothing is overwritten, and the older file does not change.
The answer and the log name the new name. `back` moves the file back under
its own name. A taken name outside an archive folder is still refused.

**Promotion.** The step after the doc check ends PROCEED. After one typed
yes, it copies the settled `Doc` of the master folder (`_M`) into the
`Doc` of the adaptation folder, the harmonized `_A_GLD` folder beside it.
The doc-check close offers it, and the chat has the same step,
`promote_doc`. Since 2026-10-20 the promotion is a **mirror** for
`Doc/Questionnaires` and `Doc/Technical`: after the yes, these two folders
of the adaptation hold exactly the files of the master, with the same names
and the same bytes (the owner, 2026-10-20: "Yes exact mirror").

- A file of the master that the adaptation does not have is copied.
- A file with the same name and other bytes moves to the archive, and then
  the master file is copied.
- A file of the two folders that only the adaptation has moves to the
  archive.
- An identical file stays and is not copied again.

The archive is `<subfolder>/Archive/<YYYYMMDD-HHMMSS>/` of the adaptation,
for example `Doc/Technical/Archive/20261020-101500/` (the date is
invented). It sits inside the folder of the files, by the rule of the
archive folders. Nothing is deleted, nothing in the master changes, and no
check or agent reads the archive. The question names each file that moves
before the yes. A file that another program holds is reported, the other
files go on, and the summary says that the mirror is not complete. The
offer then returns on the next settled run. Each copy is verified by
sha256. The archives of the master, a nested folder and a symlink stay
behind, and a dot file or an Office owner file (`~$...`) of the adaptation
stays. The top of `Doc` is no mirror: the waived files there are copied, a
different file there is held, and a file there that only the adaptation has
stays.

**In the adaptation only.** A file at the top of the adaptation `Doc` that
the promotion does not copy from the master. It stays, and the promotion
names it with the words "in the adaptation only, left untouched". In
`Doc/Questionnaires` and `Doc/Technical`, such a file moves to the archive
(see Promotion), and the question names it with the words "in the
adaptation only, moves to the Archive". The master folder is the one place
to add a document.

**Misplaced archive.** A folder named `archive`, in any capitals,
deeper inside `Data/Original` or `Data/Stata`, such as
`Data/Stata/2022/archive`. `Data/Original/Archive` and `Data/Stata/Archive`
themselves are archive folders (2026-10-02). A misplaced archive is not an
archive folder, so do not create one. The data check does not look in
it, and its line tells the person to move the files to the Archive of that
folder, such as `Data/Stata/Archive`.
The chat flags a file or a folder that goes into it with
`rename_file`, `move_file`, `copy_file`, `create_folder`,
`convert_document`, `split_pdf`, `merge_pdfs` or `write_readme`, and asks
"Are you sure you want to proceed?". It acts on a typed yes. Until
2026-10-27 these tools refused it. `convert_nesstar_to_dta` still refuses
it. The chat has
no free-form Stata, and `run_assembly_do` saves only under `Work`, so no
Stata run puts a file there. Until the files move, it is an ordinary
folder for the label steps, and they can read its files. One exception
applies. The label steps skip a `Data/Archive` inside a survey copy
below those folders, because their skip rule matches any `Archive`
folder directly inside a folder named `Data`, `Doc`, `Data/Original`,
`Data/Stata`, `Doc/Questionnaires` or `Doc/Technical`.

**Possible alternate representation.** A dataset that may hold the same
records as another file of the survey, stored in another way. Examples
are raw category codes in one file and text labels or value labels in
the other. The data check uses the name for two `.dta` files in
`Data/Stata` when three things hold. The row and column counts are
equal, the variable names correspond, and most numeric summaries agree.
It is a weaker finding than the strict comparison, which says whether
two copies agree. It is not a claim that the files are identical. The
data check lists the files of one group together, in
`possible_variant_groups`. It stays in REVIEW until a person keeps one file
and moves the others to `Data/Stata/Archive`. Since release 26, FORMATS of
harmonization-prep asks a typed yes for each file of the group ("Move
hh_v2.dta to Data/Stata/Archive?", an invented name). After the last Enter,
each file stays, and one flag shows. The short name is **possible
alternates**.
The conversion step holds back a source that may be one, and names the
candidate files.

**Identical file.** A file that holds the same bytes (the same sha256) as
another file of the same Data folder. harmonization-prep moves it to the
Archive of its folder with no question. One file stays: the file with a
partner in the other Data folder, then the shorter name, then the first name
in the alphabet. Code computes both sha256 values again just before the
move, and it moves only on equal values. One rename moves the file, and code
adds an entry to `readme.txt` in the Archive and to the data log. With no
person at the keyboard, or with `--force`, nothing moves and one flag shows.
Added in release 26.

**Equivalence.** The column of the data check's table that says which
formats of one dataset hold the same data. `.dta, .csv` means that the
two files agree. `single file` means that the dataset has one file, so
there is nothing to compare. `not read` means that the check could not
read a file. `none agree` means that the files differ. The DATA block of
harmonization-readiness shows the column, and `data_check.md` gives the
reasons.

**Pair of formats that disagree.** Two files of one dataset name, for
example `pid.dta` and `pid.csv` (invented names), that data-check compared
and found not the same. File A is the file that data-check compared the
other file against: the .dta of Data/Stata when the dataset has one.
FORMATS of harmonization-prep examines each such pair. Added in release 26.

**Small difference.** A difference between the two files of a **pair of
formats that disagree** that changes no harmonized value. Code knows three
kinds: a type only (a number in one file and text with the same number in
the other file), leading zeros ("018" against 18) and spaces at the end
("abc  " against "abc"). Two numbers are the same only when they are equal.
One exception holds: a decimal that a `.dta` stores as a Stata float, against
the same decimal as text. It never covers an integer above 16,777,216.

**Negligible pair.** A **pair of formats that disagree** whose differences
are each a **small difference**, or whose cells are the same. The model can
also call a pair negligible after it reads the counts of the pair, in the
billable step "examine the formats that disagree". FORMATS recommends to
move the file that is not the .dta of Data/Stata to the Archive, and it asks
a typed yes first. Any other pair stays for a review.

**Decimal comma.** A comma that separates the whole part of a number from
its fraction, as in `1,5` for one and a half. Files with semicolons
between the columns often use it. The data check reads a semicolon file
with a decimal comma when its first 1,000 data rows hold numbers such as
`1,5` and none such as `1.5`.

## Keys and how datasets connect

**Key.** A column used to connect rows across datasets.

- **Person id.** A key that is unique: one row per value. Example:
  `pid`.
- **Grouping key.** A key that repeats: one household id appears once
  per family member. Example: `hhid` in a person file.
- **Composite key.** Two columns that identify a row only TOGETHER.
  Example: household id plus line number.

**Primary key.** The columns that identify the rows inside one dataset.
The **unique ID key** below is a primary key.

**Join key.** The columns that connect two datasets. A join key may
repeat on one side: a person file joins a province lookup on its province
code, and the code repeats once per person. It may also carry another
name on each side, such as `cwd` in the survey and `subnatid2` in the
lookup.

**Lookup table.** A dataset with one row per code: a province list, an
industry list, a **crosswalk** that maps one code list onto another, or an
**aggregate** table with one row per group. The classification names it.
Its key is a code such as a geography, industry, occupation or education
code, which never identifies a person.

**Mapping evidence.** A line of the survey's own harmonization do-file
that says two columns hold the same codes, such as `gen subnatid2 = cwd`.
The assembly step reads the do-files, never changes them, and links two
differently named columns only with such evidence, the same column name,
or one specific code on both sides of a classified lookup. A value
overlap alone is not evidence.

**Link.** A measured connection between two datasets: a join key whose
VALUES actually overlap. A link is proposed only with evidence and
confirmed only by a measurement. Every link carries its direction:

- **1:1** — one row here matches one row there.
- **m:1** — many rows here (people) match one row there (their
  household).
- **1:m** — one row here matches many rows there.

**Unique ID key.** The set of columns whose combination appears at most
once in a dataset. It is what identifies a row. Nothing in a file says
which columns those are, so the assembly step measures the candidates of
the **identification universe** and keeps the counts.

**Time part.** A key column with the prep role period or visit. It can be
a part of the confirmed key or a column that prep listed outside the key.
Examples are a month, a quarter, a wave, a round, a year and a visit.

**Rotation panel.** A file where the same household or person comes back in
a later period. Code decides it with one rule and no model call. The file
is a rotation panel when a pid occurs in two or more periods. It is also a
rotation panel when the key holds a **time part** and a household occurs
in two or more of its values. One repeat is enough. Then `hhid` and `pid`
leave out the time part, and pid with the time part identifies one row.

The rule also leaves the time part out of `hhid` and `pid` when the file
is not a panel. The keys card shows the verdict, the counts and the share
in its PANEL block. The key [t] of the keys card keeps the time part in
`hhid` and `pid` for one survey, and your choice is final.

> Added on 2026-11-04 (rotation panel). The owner ruled on 2026-11-03: "if
> the unique key includes month or wave or some time component in its
> concatenation process, then its a rotation panel ... if rotation panel,
> we need to code hhid and pid without the time component."

**Record key.** The columns that identify one row of the harmonized file.
It is `pid`, and in a **rotation panel** also the time parts, for example
`pid, QuarterNo`. The pid block of the do-file checks it with `capture noisily
isid pid QuarterNo, missok`. The check prints its result and never stops
the do-file.

**Rotation panel record.** The file `Work/harmonization/rotation-panel.json`.
Code writes it once in the run, before the key cards. On a survey in
progress, code also writes it after a yes to the **resume question** keeps
the approved keys. It holds the verdict, the parts of `hhid` and `pid` and
the record key. It also holds the time parts with their widths, the counts
of the rule and your choice of [t]. It holds names and counts only.

**Best key.** The key a dataset keeps when no key the key agent measured
is unique: the one with the fewest duplicate rows, then the fewest
columns. The uniqueness table shows it yellow and FLAGGED, with its
duplicate rows.

**Duplicate step.** The step between the uniqueness table and the joins.
For each dataset whose **best key** leaves duplicates, an agent reads
the nature of the duplicates with counts only and submits **duplicate
rules**. It asks its own question before it spends anything.

**Duplicate rules.** What the duplicate step sets for one dataset, in
order: `drop_exact` drops the rows that repeat another row in every
column; `add_to_key` adds a date, visit, round or period column to the
key (a rotation panel); `keep_most_complete` keeps the row with the most
non-missing values in each group (the same person answered twice);
`add_sequence` numbers the rows in **dup_seq** (different people share a
key). The code accepts them only when no duplicate of the **resolved
key** remains. Stata runs them in `assembly.do`, section 1.3, before the
dataset is used. When the step leaves duplicates, the code sets
**code rules** of its own.

**Code rules.** The duplicate rules the code sets with no model call,
since 2026-10-29. When a best key still has duplicates after the
duplicate step (a person declined the step, it did not run, or its rules
were refused), the code first drops the **exact copies** with
`drop_exact`. Then, in a U dataset, it **leaves the repeated keys out**.
The duplicates table and the reports say that the code set them. In
`assembly.do` each such rule has a plain comment, for example
"* p_labor.dta: drop the rows that are exact copies."

**Exact copy.** A row that repeats another row in every column. It holds
no information, so the code drops it with no model call, as a GLD
do-file does with `duplicates drop`.

**Repeated keys left out.** The code rule `leave_out_repeated`. A U
dataset that still holds two or more different rows for one value of its
join key, and that is not at a **finer level**, keeps none of those rows
in its merge. Each row of the master stays once, and its columns from
that dataset stay empty for those keys. Stata runs it in section 1.3 with
`duplicates tag` and `drop if`. The board asks for a review, with the
number of keys and rows, and the duplicate step or `set_duplicate_rules`
can resolve them. The rule leaves nothing out when every row of the
dataset shares its value with another row. Before the joins it acts on
the best key, and only when the running master holds its own key once.
In the plan it acts on the join key of a join measured 1:m, such as a
dataset that `add_sequence` numbered. The plan then counts the join again
on the data after the rule, and the reports give those counts.

**Finer level.** A U dataset has a finer level than its join when its
key is unique, and when that key without **dup_seq** is longer than the
join key. The code reads that key after it drops the **exact copies** and
after the accepted duplicate rules. A job file keyed on hhid pid quarter
jobno that joins on hhid pid quarter is one, also when it held one exact
copy, and also when `add_sequence` numbered two rows of one job. Its merge
repeats rows of the master on purpose, and the **rows check** flags it.
dup_seq only numbers rows that share a key, so it does not count. A
person module keyed on hhid pid quarter dup_seq that joins on hhid pid
quarter is at the level of its join.

**Rows check.** After the final Stata run, the board asks for a review
when `assembled.dta` has more rows than the master after its appends. The
screen and `assembly-plan.md` name each step that repeats rows of the
master. It is a flag only.

**Resolved key.** The key of a dataset after its duplicate rules: the
best key, with the columns `add_to_key` adds and with `dup_seq`. The
joins and the plan read it. Since 2026-10-07, the harmonization run reads
the resolved key of the master too: code builds hhid and pid from it, with
the role of the rule for each added column. `dup_seq` has no role, so hhid
and pid then get the unresolved card.

**dup_seq.** The variable `add_sequence` makes: 1 for a row whose key is
unique, and 1, 2, 3 inside a group of rows that share a key, in the order
of the file. It joins the key.

**Storage type.** How Stata holds one column in the file: `byte`, `int`,
`long`, `float` or `double` for a number, and `str1` to `str2045` or
`strL` for text. The duplicate step reads it to decide which column holds
text, because a compressed number column and a text column reach Python
with the same type.

**Identification universe.** The variables of one dataset that identify
or locate a record in the sample design: the sampling unit, the stratum,
the area type (municipal or non-municipal, urban or rural) when the
design uses it, the geography, the household serial, the schedule or
interview number, the visit or round, the period slice, and the roster
line number inside the household. It also holds a code that joins the
dataset to a lookup table of its kind, such as an industry code. The
MODEL chooses the universe. It reads the name, the label, the storage
type, the counts and the value labels of every variable, which are all
metadata, and gives each chosen variable a role and a one-line reason.
No word list chooses it, and no rule fills in a dataset the model skips:
such a dataset gets the status `no_universe_from_model`. A key uses only
columns of the universe. The append step reads the universe too: it adds
a column to the **key after the appends** only when the master's universe
gives it the role `period` and no **measured block** stops it.

**Allowed key column.** A column of the identification universe that no
**measured block** stops, or that a **person's decision** allows. A
column with a **flag** is allowed.

**Flag.** What the code reads from a column's name, label, role or
category texts, or from the spread of its values. A flag is advice: it
never stops a column, because a word can mislead the code. There are four
kinds.

1. A characteristic of the person (sex, age, the date of birth,
   employment, marital status, migration, the relationship to the head)
   in the primary key of a survey file. The code reads the name, the label
   and the category texts: a column with the categories Male and Female
   gets this flag whatever its name says.
2. An industry, occupation or education code in the primary key of a
   survey file, or in the primary key of a lookup of another kind. Such
   a code may key a lookup table of its own kind, and it may join a
   survey file to that lookup, with no flag.
3. Money, an amount or a rate, read from the name or the label, in any
   key.
4. Values that read as a continuous quantity, in any key.

The view, the tool answers, the key record, the link record, the report
and every panel before a typed yes show every flag of a key. A key that
keeps a flagged column needs a **flag reason**. The panel lists each
flagged key column of the steps it approves, with the flag and the flag
reason, so a flagged column in an accepted key is never hidden from the
person.

**Flag reason.** The model's one sentence on why a flagged column belongs
in the key it submits. The key agent refuses a key until each flag has
one, and the key record keeps the flag with the reason (`model_reason`),
so a person reads both. A link's flagged column carries another text,
the model's reason for putting the column in its universe
(`universe_reason`), because the code and not the model proposed the
link.

**Measured block.** One of four facts the code counts in the data. Only a
measured block stops a key or a join.

1. A key that repeats is recorded as not unique, never as a key.
2. A join that would be **m:m** is never made.
3. A join whose two sides share no value is never made. This holds for a
   **link** and for a merge on columns of the same name: the plan leaves
   such a dataset out with the status `no_value_overlap`.
4. A column with fractional values is never a key column, because a
   decimal key does not merge safely in Stata. A **person's decision**
   lifts this block and no other. Angelo decided on 2026-09-18 to keep
   this block.

**Person's decision.** A person's decision to lift the block on
fractional values for one column of one dataset. A flagged column needs
no decision. Every place that uses a decision says "person's decision".

**Hard veto.** The old name for a check in code that stopped a column
whatever the model said. It was used until the 2026-09-18 change, and
older entries in the change log use it. The **flags** and the **measured
blocks** replaced it.

**Test plan.** The key sets the model plans to test for one dataset, in
order, each with one line on why. It gives the plan with the
identification universe, the smallest set that the design says identifies
a row first.

**Key path.** Every key attempt on one dataset, in order: the tool, the
columns, the model's reason, the flags, and the outcome in counts. A
refused attempt is part of the path. The key record carries it, and
`assembly-plan.md` shows it under each dataset with the identification
universe and the test plan, so a person sees how the model reached the
key.

**Merge set.** A group of datasets connected by links. They join
side-by-side into one wider dataset.

**Append group.** Datasets contributing additional observations, such as separate
samples or interview periods. Their columns can differ. A person stacks them
into one longer dataset and keeps the source of each observation.

**Assembly plan.** The ordered list of appends and merges that turns a
survey's delivered files into one dataset. It starts from the master,
appends the period slices of the master's own module in period order, and
then merges every U dataset on its **join**, from the coarsest level to
the finest. A U dataset with no join is **left out with no join**, and
Stata assembles the others.

**One-dataset plan.** The assembly plan of a survey with one relevant
dataset. The master has a key, and the plan has no step: there is nothing
to merge. Stata saves the master, after its duplicate rules, as the
assembled dataset.

**Join (of a U dataset).** Which columns of the master meet which columns
of a U dataset, paired by position, such as `hhid pid = hhid line`. The
key agent's model decides it by meaning, with a one-line reason, and the
code measures it with counts before it accepts it. It is accepted only
when it is 1:1, m:1 or 1:m, the two sides share a value, and no column
holds fractional values. The master side may be the master, a period
slice appended to it, or another U dataset that joins first. A join from
another U dataset names that dataset's own columns. The merge of that
dataset renames them to the master's names, so the step joins on the
names the running master holds. Only an accepted join becomes a merge
step. The same names and a link only suggest a join.

**Left out with no join.** A U dataset with no join that holds against
the running master. Since 2026-10-29 it no longer stops Stata: Stata runs
the plan without it and saves `assembled.dta`. When every U dataset is
left out, Stata saves the master alone, after its appends and its rules.
The screens, `assembly-plan.md` and a comment at the top of `assembly.do`
name each such dataset with the measured reason, and the board asks for a
review with "N dataset(s) left out with no join: names". The prep agent
can put it back with `set_assembly_step restore`. Since 2026-10-30 the
harmonization run uses such an `assembled.dta`: its start names the
datasets left out in one flag line, and a comment in the exported
do-file names them too. Their variables are not in the data. Before
2026-10-29 the code called such a plan incomplete, and Stata did not run
it.

**Share (of the key agent).** The budget of one dataset in the key
agent's session: at most 10 model requests, 24 key measurements, 120
seconds and 3 turns. Each dataset has its own share, so one hard dataset
cannot use up the budget of the others. The survey's caps are the shares
times the number of datasets.

**Key after the appends.** The one key every append step of a plan runs
on. It is the master's key, plus the period column when the master's
identification universe gives a column the role `period`, no measured
block stops it, and every slice holds it as one value. No word list
chooses that column. The plan stores the key once, and the run counts
the rows that repeat it with that stored key. A person who changes the key of an append step in
the prep agent therefore changes the key of every append step and this
stored key together, so the report cannot state a count that was
measured on another key.

**Running master.** The dataset as the earlier steps leave it: the master
after the appends and after every merge already done. It is not the
master file on disk. Each step is decided against the running master,
because a 1:m step makes the running master repeat its key, and a second
step decided against the file would multiply rows. The key of the running
master grows with every 1:m step, so a later join takes the deepest key
the running master carries: the key agent joins a job roster to the
person roster on hhid pid, and the plan places it after the person
roster. A household file, a person roster and a job roster assemble to
one row per job, on hhid and then on hhid pid. Before any 1:m step, the
code counts the master and its appended slices to learn whether the
running master is unique on a join's columns. After a 1:m step, a rule
decides, and a reason then says that the plan cannot show uniqueness.
It says "repeats" only when a count shows it. The key agent's session
and the plan start from the same running master.

**m:m.** A join where neither side identifies the shared columns. It
pairs every row of one side with every row of the other and invents rows
that neither file holds. The plan never writes one: the key agent's
`submit_join` refuses it, and a join that would become m:m against the
running master does not fit, so the dataset has no join and it is left
out. The prep agent measures a changed plan with counts
before it asks, and refuses a change that makes a join m:m. If the data
turns out worse than the keys the agent measured, Stata stops the merge
with r(459), and the screen names the step and the file.

**Prep agent.** The chat that opens at the end of harmonization-prep. It
is the readiness agent's loop with the prep stage's tools: it reads the
classification table and the assembly plan, it measures a key or compares
a column for free, and it can change the plan, set a keep rule, refresh
`assembly.do` and run it in Stata. Each of those four prints the exact
change or run and waits for a typed yes. The readiness agent has none of
them and says so. Open it again later with
`harmonization-prep <survey> --chat-only`.

**Plan fingerprint.** One checksum over everything that decides what the
assembly plan does: the master, the keys, the ordered steps, the
datasets with no join, and the keep rules. `assembly.do` and each Stata run
carry the fingerprint of the plan they were built from. Equal
fingerprints mean they agree. A change to the plan gives the plan a new
one, and the do-file and the Stata counts then read as stale until they
are rewritten and run again.

**Column in both files.** A non-key column the master and the using file
both carry. On a row both files hold, the master's value wins. On a row
only the using file holds, the master has no value to win, so the using
file's value is kept. `assembly.do` does this in Stata, and the note on
the screen names the column when Stata counted rows that only the using
file holds.

**Key fix.** The change a step makes to a key column so that the two
sides of a join can match. A code held as text on one side and as a
number on the other matches nothing, so both sides are made text. A code
that carries leading zeros on one side only is padded on both sides to
the same width. The plan predicts every fix before anything runs, the
step applies it, and `assembly.do` carries it, so Stata gives the same
result the run gave. A fix changes the running master, so a later step
that joins on the same column **carries** the same fix.

**Classification.** What one dataset IS, in at most 20 characters, from a
fixed list of words: a module word (`labor`, `educ`), a subset word
(`over-15`, `household-only`), a period word (`january-only`, `q1-only`),
or `all-in-one` for a survey delivered as one file. Two modules join as
`educ & labor`. A module and a subset join as `labor over-15`.

**Master.** The one dataset a person opens first when putting a survey
together. Every other relevant dataset is a **using** dataset. The
classification table marks the master `M` and every using dataset `U`. The
code chooses the master among the relevant datasets, not a model, so the
same survey gives the same answer on every run.

**Not relevant (X).** A dataset the classification's model found not
relevant to GLD: no GLD variable can come from it and no merge needs it to
join another relevant dataset. The model's answer alone decides, with a
one-line reason; no word list decides. The table marks it `X`. It gets no
key search and is not merged, and the plan and `assembly.do` show it as
"not relevant to GLD (X): <reason>". The prep chat can put it back with
`set_assembly_step restore` after a typed yes, and it is then `U`. Only X
datasets are outside the plan: a person who drops a dataset in the prep
chat marks it X, with that reason.

**Twin.** Two datasets with the same columns and the same people.
A twin can represent either of these situations; answers help detect duplication,
while survey documentation is needed to establish repeated interviews:

- **Duplicate.** A repeated delivery, flagged for review before deciding which to use.
- **Panel / second wave.** The same people interviewed again. Both are
  kept.

**Quasi-match.** A report-only warning that two datasets with no
shared id values may still hold the same people under new ids (a
renumbered panel). The evidence is who lives together: the ages and
the yes-no codes of a household's members, taken as one picture.
The warning never changes a verdict or a proposal. It adds one
sentence, and a person decides.

**The GFFS.** The GLD Folder and File System, the naming convention
every filed document follows: SURVEY_Prefix-Descriptor.extension
(example: THA_2003_LFS-Q1_Q-Household.pdf). A file whose name already
follows the GFFS for its classified type keeps its own name; the
screen says "no need; the name follows the GFFS". The versioned
prefixes ISIC-R#- and ISCO-####- are reserved for the international
standards themselves; a national classification takes Ind-Class- or
Occ-Class-.

**Session recap.** The two blocks at the end of a doc-check sitting:
"Done this session" (every change, with names) and "Still pending"
(every open matter, with its reason). Built from the session's own
records, never from comparing screens.

## Proposals and consent

**Vertical screen.** The screen of harmonization-readiness and
harmonization-prep since 2026-10-02: a blue title box, then one **block**
for each step, then one verdict. A block has a blue label in a left
column (DATA, DOCUMENTS, PROFILE, LABELS, DATASETS, KEYS, ASSEMBLY and the
others), the mark and the word of its state (OK, REVIEW, BLOCKED or NOT
RUN), and one fact a line. A thin rule separates two blocks. The verdict
is READY or NOT READY for the next command, with the numbered open items,
`next` and `details`. `GLD_SCREEN=long` prints the long screens of before.

**Back.** The answer `back` at a question of harmonization-readiness or
harmonization-prep. It returns to the question before and undoes its
answer when it can: a move to an archive goes back, an approval to file a
document is dropped, a label review answer is removed. A paid step and a
Stata save cannot be undone; their question says so in one dim line
before it runs. A question where back cannot go further says why and asks
again.

**Proposal.** Everything the pipeline suggests. A proposal never
changes anything by itself; a person reads it and agrees or not.

- **Proposed action.** One numbered suggestion on the document check
  screen ("Convert X", "Rename Y", "Move the ReadMe"). The list is
  saved as `proposed_actions.json`, so "do proposed action 2" always
  means the same thing to the person and to the agent. Since 2026-10-29
  an action keeps the number of the last screen that printed the list,
  also when an action before it is done. An action that comes later
  takes the next free number, after the numbers of the **next steps**
  that the doc agent showed. `doc_check_screen.json` gives each action
  the same number.
- **The do-file proposal.** A Stata script the pipeline writes
  (`apply_labels_PROPOSED.do`, `apply_labels_FROM_DOCS_PROPOSED.do`).
  The saving line is switched off; a person runs it only after reading.

**Label choice.** The proposed variable labels are offered as one
numbered list, grouped per dataset: the model's proposals and the exact
recoveries of the label check. In prep, for each group a person types
`all`, some numbers (like `1-3,7`), or Enter to skip, and the one typed
yes at the end writes exactly the chosen labels into blank cells of the
harmonizer workbook and into the **label do-file**. In the agent,
`apply_label_proposals` offers the same list and writes the chosen labels
into the label do-file. A label not chosen stays a proposal, and a later
run offers it again. A skip and a typed no are recorded in the prep log
as declines.

**Label do-file.** `Work/harmonization-prep/labels/variable_labels.do`
in the survey's **prep folder**. Prep writes it after the typed yes that
writes the workbook, with every label the workbook accepted, and
`apply_label_proposals` writes it after its own typed yes: a comment that
names each dataset, then one `label variable` line per accepted label,
with a comment that says where the label came from. Nothing opens a
dataset, and the file saves none. A person opens the dataset in Stata and
runs its lines. A write replaces the file.

**Profile question.** The one question prep asks before the variable and
categories profile: "Run the variable and categories profile and the
labels?". One yes covers the profile, the label check and the label
proposals. `--profile` answers yes, `--no-profile` answers no, and a run
with no person at the keyboard takes no. The question and the label
question say what the label proposals send: for each variable that needs
a label, the name, the current label and up to 40 distinct **observed
values**.

**Observed values.** The distinct values that one variable holds in the
data, the smallest first: the values of a numeric column whose values are
all whole numbers, or the texts of a text column with at most 12 distinct
short texts. They are data values. The label proposals send up to 40
distinct observed values of each variable that needs a label. The owner
keeps this (2026-09-19), and `SECURITY.md` lists it.

**Label question.** The question prep asks before the classification when
the profile did not run and variables have no real variable label: an
empty label, a label of spaces, or a label that only repeats the variable
name. Prep lists their names, at most 15 and then "and N more", says what
the label proposals send, and asks "Do you want to add labels? (y/n)". A
yes runs the profile and the label proposals. A no, `--no-profile`,
`--no-labels` or no person at the keyboard goes on, and the classification
reads the names and the labels that the files have. Labels are optional
(the owner, 2026-10-02: "don't make labels mandatory in the data label
proposal stage"). It replaced the **label gate**.

**Label gate.** The old name of the step before the label question. Until
2026-10-02 a dataset with more than 50 percent of its variables without a
real label stopped prep before the classification, until a person
confirmed the profile. It is gone.

**Stored as text.** A variable whose values are stored as text in the
dataset. The label check counts it in its Text column. It is a note about
the storage, not a missing label. Text that looks like numbers ("1", "02")
needs `destring`. Text codes such as M/F need `encode`. The label summary
and `variable_completeness.md` name the kind of each such variable.

**Proposed label.** A variable label the file does not carry, supplied by
the label proposals. The classification and the key agent see it marked
"proposed from the questionnaire, not in the file". A proposed label that
only repeats the variable name is no label, and they see no label.

**Label review.** The questions of prep that decide each variable label of
the label fill. The first question names the counts, for example "66
labels are proposed: 12 exact, 54 from the documents (9 marked unsure).",
and takes `all` (accept every label), `exact` (accept the exact labels;
offered only when a label is exact) or Enter (review each label). Each label
then asks "[a]ccept, [e]dit, [r]eject, all for the N left, or Enter to
defer". There, `all` accepts that label and every later label with no answer
yet. The last label has no `all`. One typed yes at the end writes the
decisions, and nothing is written before it. Back undoes an `all` as one
answer. `--apply-proposed-labels` asks nothing and accepts the exact labels
only. Added on 2026-10-09 (owner: "it asked me to approve each one by
one... there should be an option to approve all.").

**Marked unsure.** A proposed label whose certainty is medium or low, or
whose mark is "proposed (unsure)". The **label review** counts these labels
in its first question and among the accepted labels before the typed yes. An
exact label is never marked unsure. Added on 2026-10-09.

**Variable profile.** What `variable_profile` returns for one Stata .dta:
per variable the storage type, the variable label, the display format,
the value-label set, the counts, the mean, the smallest and the largest
value, the rule-based type with its reason, and the review flag, and for
a categorical variable the codes that occur with their counts and value
labels. These are the numbers the harmonizer workbook holds, from the
same code. The tool sends values.

**Harmonizer workbook.** The variable and categories profile of the raw
datasets, built by prep after the profile question's yes:
`Work/harmonization-prep/varprofile/output/<stub>_harmonizer_workbook.xlsx`,
with a `raw_variable_profile` sheet and a `categorical_values` sheet.
Accepted labels fill only its blank cells, and each row's `label_source`
says where its label came from.

**Question color.** The one color of a line where the person types an
answer: cyan, `theme.QUESTION_COLOR` in `Codes/readiness/theme.py`. The chat
prompts, the typed yes of a tool, the plan page, the run start, the card
keys, the stop question of one variable, the readiness and prep screens, the doc check and
[s] use it. Billable boxes, flags and warnings keep yellow. Added on
2026-10-15 (owner: "they should be all consistent").

**Reply rules.** The one shared block of rules for the form of a reply to
the person, in `Codes/readiness/reply-rules.md`. It is the last rule of the
readiness, prep, plan and doc-check chats, of wba, of [s] (both modes and
the lstatus card) and of the comparison reply. The answer comes first, each
reason or fact goes on its own line, a list keeps every item, and the
sentences follow Simplified Technical English. It has no word limit. The
agents that answer in JSON do not get it. Added on 2026-10-15 (owner: "I
dont want any prose limit.. They should share the same block I agree").

**Chat status line.** The live line of a chat message: what the agent
does now. It has the look and the words of the live line of the card agents:
"waiting for the gateway, request N, m:ss" while a request is in flight,
and one short step while a tool runs, for example "reading data_check.md",
"running the data check", "running Stata" or "calculating". The request
number counts the requests of the message. The line goes away before a
reply, a confirmation box and a question. A plain screen prints one line
for each step. The line never goes to the model and holds names only. The
readiness, prep, plan and doc-check chats and wba show it
(`Codes/readiness/chat_status.py`). Added on 2026-10-15 (owner: "it should
update me whats happening").

**Chat box.** The frame across the window where a person types a chat
message on a terminal, as in Claude Code. It starts one line high and grows
as the person types or pastes, and a long line wraps inside it. The first
line starts with "> ". The empty box shows a grey placeholder, for example
"Ask the agent about this card, or press Enter to end the talk" in [s]. One
grey hint line under the box names the main keys. After Enter, the box goes
away, and the message shows as "you  <text>".

The box has the keys of Claude Code. Enter sends the message. Shift+Enter
(Windows Terminal), Ctrl+J, Esc+Enter, or a backslash then Enter starts a
new line. Esc Esc and Ctrl+C clear the draft and keep it in the history, so
Up gives it back. Ctrl+D in an empty box ends the input. The editing keys
are Ctrl+A, Home, Ctrl+E, End, Ctrl+K, Ctrl+U, Ctrl+W, Ctrl+Backspace,
Ctrl+Y, Alt+B, Alt+F, Alt+D, Ctrl+Left, Ctrl+Right, Ctrl+_ and Ctrl+Z
(undo, Windows only), Up, Down, Ctrl+R (search), Ctrl+L (draw again), and
Shift with an arrow, Home or End (select).

While the agent works, the box is hidden, and the **live line** shows. The
readiness, prep, plan and doc-check chats, wba and the [s] talk use the box
(`ui.ask_message` in `Codes/readiness/ui.py`, with the `prompt_toolkit`
package). The table of keys is in `docs/setup-guide.md`. Added on
2026-10-22 (owner: "like use the same shortcuts as claduecode").

**Multi-line message.** A chat message that holds more than one line, for
example a block of code. The person types it in the **chat box**.
Shift+Enter (Windows Terminal), Ctrl+J, Esc+Enter, or a backslash then Enter
starts a new line, and a paste keeps its line breaks. The readiness, prep,
plan and doc-check chats, wba and the [s] talk read their messages this way
on a terminal (`ui.ask_message` in `Codes/readiness/ui.py`, with the
`prompt_toolkit` package). Until 2026-10-22, Alt+Enter or Ctrl+J started the
new line, and Ctrl+C at the question stopped the chat. A pipe, the mailbox,
the tests and a terminal with no `prompt_toolkit` read one line per message,
as before. A yes question, a card key and a number choice always read one
line. An empty message (only spaces and line breaks) means what an empty
line meant: in [s], it ends the talk. Added on 2026-10-16 (owner: "yes, i
want that alt + enter for a new line that makes sense").

**Typed yes.** The explicit consent gate before a tool starts the work it
describes. Most prep and workspace-assistant actions use one yes per action.
The current `harmonization` front door instead uses one **harmonization run
consent**: its yes may create the payload, create or resume the current attempt,
and start its model session. Later `a` (approve), `k` (skip) and `s` (spawn agent) keys are
review decisions, not a new yes for each file. Silence or an empty line at the
initial question does not consent. Since 2026-10-15 every question takes the
same **yes words** (ui.YES_WORDS): yes, y, yeah, yup, yep, sure, ok, okay,
yes please and the other ways to type yes. Case, the end spaces and an end
"." or "!" do not matter. Any other answer, for example "yes no", is a no.
The questions say "Type yes to ...", and no new line lists the words.

**Repair call.** A second model call, sent when the first reply does not
fit the schema the step asked for. It carries the errors and asks for a
corrected answer. It is billable, and a step sends at most one of them,
so a step that says it makes ONE call can cost two. The consent box says
so before a person approves it. In the current labor-status attempt, this is
one additional request inside the attempt's one model session, not a second
session.

**Waiver.** A person's recorded decision that a finding is acceptable,
with the reason. The file then shows `WA` on the screen. A waiver records
the sha256 of the file. When the file changes later, the waiver still
counts, and a flag says that the file changed after the waiver (since
2026-10-27; before, the waiver died). A person can also revoke a waiver in
the chat, behind a
typed yes: the entry is removed from the store, the removal is
recorded in the run log with the original reason, and the finding
returns on the next run. A waiver counts for the **readiness rule** only
where a check applies it: the doc check applies a waiver to each file that
its intake takes in and that needs a person. These are the files at the
top of `Doc`, and the files in `Doc/Questionnaires` or `Doc/Technical`
whose names do not follow the naming convention (since 2026-10-27; before,
only a file directly in `Doc` counted). A waiver on a data file applies to
a file in `Data/Original` or `Data/Stata`, and it moves the file to the
Archive of its own folder: see **Waived data file**. The chat refuses a
waiver on any other data file in one line that says where the waive tool
works, and it offers `move_file`. Until 2026-10-15 a waiver on a data file
was recorded and settled nothing.

**Waived data file.** A data file in `Data/Original` or `Data/Stata`
(directly in it, or in a subfolder that is not an archive) that a person
waived in the readiness chat with a reason and one typed yes. The waiver
moves the file to the Archive of its own folder, `Data/Original/Archive` or
`Data/Stata/Archive`, with one rename, under a numbered name when the
name is taken. The file is never deleted. A file in `Data/Stata` can be a
waived data file since 2026-10-27. No check reads an archive, so
data-check, the converter of harmonization-readiness and
harmonization-prep do not see the file. The
record in `waivers.json` holds the file name, its sha256, the reason, the
date and the old and the new path. The move is also in
`chat_changes.json` and the data log. The readiness verdict and the
data-check report name the file: "LFS_2019.sav: waived by you on
2026-10-15 and moved to Data/Original/Archive: unreadable copy of the
Stata file." When another program holds the file, nothing is waived and
nothing moves. A revoked waiver leaves the file in the archive. Added
2026-10-15.

**`dta_is_right_over`.** The field of a person's decision that the `.dta`
is right where a source disagrees with it. The decision is one entry in
`manual_conversions.json`: `produced` names the `.dta`,
`dta_is_right_over` names the source that disagrees, and `source_sha256`
is the sha256 of that source. When each source that disagrees has a
decision, data-check counts the disagreement as settled, and the row
names who decided. A decision ends when its source changes. A conversion
record in the same file is a note only and settles nothing, and an entry
that a tool wrote is never a decision. A decision cannot settle a second
`.dta` in `Data/Stata`, because harmonization-prep reads every `.dta`
there. Added 2026-10-27.

**Finding context.** The findings that the doc check showed before it
opened the doc-check agent. Each one is a file, its finding in words, and
the reason that the screen showed. The doc check gives them to the chat
with `--context`: the one file at the year question, the files that the
screen holds for a person (at most 10, then a count of the rest) at the
agent question, and the file and the failure line after a failed action or
filing. The chat prints one line for each, "The agent knows the finding:
<file>, <finding>.", and the reason on the next line. The findings go to
the gateway with the first message of the person, and the conversation
keeps them. They hold only these lines, never a page of a document or a
data value. Since 2026-10-29 the doc-check agent prints its **next steps**
in place of these lines, and the findings go with the first message that
the chat sends by itself.

**Next steps.** The numbered list that the doc-check agent prints when it
opens, before any model request: "Next steps for <survey> (<n> open):".
Code makes it for free from the **proposed actions** and the findings of
the doc check. At the agent question, the list holds each open proposed
action with the sentence of its question, and then each finding that the
screen holds for a person with no proposed action. At the year question,
or after a failed action or filing, the list holds only that finding. A
step that the disk already shows as settled is not on the list. A
proposed action keeps the number of the screen. A finding takes the next
free number, and it keeps that number for the run. An action that comes
later takes a number after it. The archive question after the year
question has the number of the step of its file. So a step number always
means one thing, and the list goes in the order of the numbers. The agent
then starts by itself: one first message asks it to go through the steps
one at a time from the first one, and the person can type a step number
or a question at any time. This costs one model request. With no open
step, the chat prints "Nothing is left to do for <survey>. You can ask
about the documents." and sends nothing. Added 2026-10-29.

**Readiness rule.** The one rule that says whether a survey is ready for
harmonization-prep: `readiness_rule.decide_readiness`. The chat's
`assess_readiness`, the stages of harmonization-prep, the gate of the order
of release 25 and the closing lines of `run_readiness.py` all call it, so
they give the same reasons. They give the same verdict when they give the
same keyword `copies_stop`. Two things stop harmonization-prep: no .dta in
`Data/Stata` (not_ready), and a **group of copies** that data-check found
(needs_human). A caller can give the keyword `copies_stop=False`. Then a
**group of copies** is a **readiness flag** with the same words, and only a
missing .dta stops. The readiness chat and the stages of harmonization-prep
give False. A caller that gives no keyword has the default True. Every other
open item is a **readiness flag**, and the verdict is ready. The verdict gives the reasons, the
flags and the next steps. A missing questionnaire is a flag on the doc
screen and never stops the rule. A scanned questionnaire and a waived
questionnaire are flags too: the doc check gives no reason for them, and
the agents read a scanned page as an image. The rule writes the
**readiness record**. Until 2026-10-27 a data record that was not `OK`, a
doc record that was not `PROCEED`, an unfiled document and a change of the
waivers stopped prep too.

**Readiness flag.** An open item of the **readiness rule** that does not
stop harmonization-prep: one sentence in the `flags` of the verdict.
Examples are a data-check run that is not `OK` for a reason other than a
**group of copies**, a **group of copies** when the caller gives
`copies_stop=False`, a doc check that is not `PROCEED` or never ran ("the
documents are not classified"), an unfiled document, a change of the
waivers after the last doc check, a file that changed after its waiver, a
corrupt `waivers.json` and a run log that the run cannot read. The flags
that data-check and the doc check write on their run entries are readiness
flags too, with "data-check:" or "doc check:" in front. Added 2026-10-27.

**Group of copies.** Files of one dataset in the data folders. The
**readiness rule** reads three kinds: a duplicate file group (files with the
same bytes), a group of possible alternate representations of one dataset in
`Data/Stata`, and the counts that the **courtesy check** finds itself when
data-check leaves no record that the rule can read. The keyword
`copies_stop` of the rule says if a group of copies is a stop (True, the
default) or a **readiness flag** (False). Added 2026-11-20.

**Readiness record.** `readiness_assessment.json` in the readiness
metadata folder. The **readiness rule** writes it on each decision of the
chat and at the end of harmonization-readiness. harmonization-prep writes
nothing into that folder. The record holds the verdict, the stops
(`unresolved`), the **readiness flags**, the next steps, the two states,
the waivers and the caveats, never a data value. The **plan page** of a run
and of one agent reads the flags and the stops from it and shows each one
as a point in the block "readiness flags" before the one yes. Added
2026-10-27; before, only the chat wrote it.

**Fresh checks.** The checks that run again after an agent of
harmonization-readiness changed something (`fresh_checks.py`). The data
agent, the doc-check agent and the final readiness chat each count as one
session. A session changed something when its change records hold a move,
rename, copy, waiver, filing, conversion, archive or note write of the
agent. Then data-check runs again, and, after the data agent and the
final chat, the doc check runs again free from the answer cache (after
the doc-check agent, doc-review has already read the survey again). A doc check that needs fresh paid calls asks first, with
the cost text of `run_doc_check`, and a no leaves the old record. With no
change, nothing runs again. After the final chat, the closing prints the
verdict of the **readiness rule** on the fresh records.

**Courtesy check.** What harmonization-prep does at **the gate** when the
last recorded state of a check is not clean (`REVIEW`, `BLOCKED`, `NOT RUN`
or another word): data-check runs again, the doc check runs again (free
from the answer cache, or after a typed yes for paid calls), and the
**readiness rule** then decides on the fresh records. One line says what
changed. When the data-check record cannot answer the rule (no record, a
data log that the run cannot read, or a record that is not OK and has no
`stops` field), data-check runs alone, and the rule decides on its new
record (since 2026-10-27). So two copies of one dataset still stop prep.
For a survey with no `Work/harmonization-readiness` folder, data-check
runs into a temporary folder, and prep makes that folder only for a
record of two copies of one dataset. When data-check fails again, the
rule names the gap as a **readiness flag**. Since 2026-10-28, two copies
of one dataset still stop prep then: the courtesy check counts them
itself, with no record, and one line says what it found. The
copy count gets the time that data-check left of its 15 minutes. When that
time ends, one line says that the copy count did not finish, and the gap
stays a flag. After a data-check timeout, no time is left, so the copy
count does not start. A doc record that was never written or that the run cannot read
runs nothing. The rule names it as a **readiness flag**, and prep goes on
(since 2026-10-27; before, prep said to run harmonization-readiness
first). A doc check that cannot run is said in one line, and the rule
decides on the old record. `--force` passes the two stops of the rule.
When no live doc-review run wrote `live_config.yaml`, the doc check writes
that file from the classifier defaults and runs (since 2026-10-27).

**The new order.** The order of `harmonization-prep` from release 26:
**doc prep**, then **data prep**, then one verdict. `--no-stages` gives the
order of release 25 for one release.

**Doc prep.** The first stage of `harmonization-prep`. It holds the DOCUMENTS
block (the doc check) and the DOC MAP block. The screen shows it as the stage
line "DOC PREP". With `--no-docs` the stage line says "DOC PREP NOT RUN".

**Data prep.** The second stage of `harmonization-prep`. It holds the blocks
FILES, FORMATS, PROFILE, LABELS, DATASETS, KEYS and ASSEMBLY. The screen
shows it as the stage line "DATA PREP".

**FILES block.** The block of data-check in `harmonization-prep`: its state,
the table of the datasets, the numbered notes and the time. The screen of
`run_readiness.py` calls the same block DATA.

**FORMATS block.** The block after FILES in `harmonization-prep`. It moves
each **identical file** to the Archive, examines each **pair of formats that
disagree**, asks about each conversion, asks about each group of **possible
alternates**, and then asks the **data prep agent** question when data-check
still has a finding.

**Billable step data prep.** The one box before DATASETS in
`harmonization-prep`. One typed yes there starts the dataset classification,
the key search and the joins. `--classify-live` and `--assemble-live` give
the yes with no box. An Enter, a no or no answer keeps each **saved prep
result**.

**Saved prep result.** A file that an earlier run of **data prep** left in
`Work/harmonization-prep`: the classification reports, the assembly plan,
the key findings, `assembly.do` and `assembly/assembled.dta`. An Enter, a no
or no answer at the **billable step data prep** keeps each one.

**Data prep agent.** The chat that opens on the data check, after a typed
yes. It reads the data-check reports and can waive a finding, rename a file
or move a file after a typed yes. In `harmonization-prep` its question comes
in FORMATS. `readiness_chat.py` opens it with `--stage readiness`. Its old
name was "data agent" or "readiness chat". The log keys keep the old words.

**Doc prep agent.** The chat that the doc check (doc-review) opens on a yes.
It shows the next steps of the doc check and starts with the first one.
`readiness_chat.py` opens it with no `--stage`. Its old name was "doc
agent".

**End word.** A typed `exit` or `quit`, in any case, with no other text. It
ends a chat as an empty line does, and it sends no request. The four chats
of the survey, the wba, the card talk `[s]` and the chat of the general
agent end on it. No screen text names the words. The list is
`readiness_chat.END_WORDS`, and `card_conversation.is_end_word` reads it.
Added in release 26.

**`copy_file`.** The chat's gated copy. It copies one file, data files
included, into a folder of the survey, after a typed yes. The source does
not change, nothing is overwritten, the provenance ReadMe is never copied,
and the copy is recorded in
the doc log or the data log. The panel flags a copy into `Doc` and a copy
into `Data`, where a second copy can make a check stop, a misplaced
archive, and a folder that does not exist (the copy makes it), and asks
"Are you sure you want to proceed?". A name that exists at the destination is
flagged, and the copy takes the free name `<stem>-copy<suffix>`. Compare
`move_file`, which moves one file and keeps no copy.

**`write_readme`.** The gated note tool of every agent: the readiness chat,
the doc-check agent, the prep agent, the harmonization planning agent and
the `[s]` card conversation. It writes a **note file**, by default
`Work/readme.txt` in the survey's `_A_GLD` folder, where no check reads it.
`create` writes a new file and never replaces one, `add` puts a dated entry
at the end, and `edit` replaces the text and keeps the old version at the
end of the **note history** next to it. The panel shows the exact text (the
changed lines for an edit), a folder in `Data` or `Doc` is flagged, and the
write waits for a typed yes and is recorded like `move_file`. A name that
does not end in `.txt` and an existing file larger than 1 MB are flagged
too, with "Are you sure you want to proceed?"; they were refused until
2026-10-02. The panel of a large file shows no changed lines. It never
writes the provenance ReadMe. Notes hold decisions, files and steps, never
values from the data.

**Note file.** A `.txt` file that an agent writes with `write_readme` to
document decisions, files and steps. It is not the provenance ReadMe.

**Note history.** The file next to a note file that keeps each old version
after an edit, for example `readme.history.txt` beside `readme.txt`. Each
old version starts with the date of the edit.

**Provenance ReadMe.** The file `Where is this data from - ReadMe.txt` in
`Doc/Technical` of a survey. It records the classification, the
classification code, the date of the classification, the data access and
additional information. Its name never changes. When it is missing, the doc
check blocks the batch (`readme_missing`), and nothing is filed.

**ReadMe writer.** The offer of the doc check to write a missing provenance
ReadMe (added 2026-10-09). It comes only when a person is at the keyboard,
in harmonization-readiness and at the gate of harmonization-prep. Code asks
three questions: the classification, the data access and an optional text.
The classification code follows from the classification, and the date is
today. The whole file shows before "Write this file?", and only a yes
writes it. An existing file is never overwritten. No model is called.

**Year mismatch.** A document that states its own year, and that year
is not the survey folder's year. It never blocks the batch; it asks a
person. The doc check now asks the question directly, file by file:
waive it, open the agent, or leave it.

**Action codes on the document screen.**

- **AF** — file it automatically (after a yes).
- **HR** — a person must decide.
- **WA** — a person decided already: waived, with a reason.
- **BL** — blocks the whole batch until settled.

## The question index

**Question index.** One questionnaire document, encoded as one JSON
file, `Work/harmonization/question_index/<document-slug>.json`. A
survey often has several questionnaires, and each encoded document
gets its own index file. The model reads every
page of the questionnaire and returns one entry per printed question:
the id, the block, the number, the page, the wording in English, the
options, the printed skips, and a sure flag. When the printed language
is not English, the `_orig` fields keep the wording as printed. Code
never parses a questionnaire; it splits the pages, batches the calls,
and stitches a question that runs across a page break. The index is
built once per source version, then reused while its fingerprint matches.
The fingerprint covers PDF bytes, prompt, schema and encoder version.
Changed sources need explicit --replace-index; the old index is
archived. --replace-index acts on one document: it needs --document
when more than one index exists.
The questionnaire itself remains the human version.
The encoder is `Codes/questionnaire_index/question_index.py` since
harmonization-2 (2026-09-25). It still writes into
`Work/harmonization/question_index`, so an earlier index stays valid.

**Document slug.** The short name of one questionnaire document,
made from its file name: lowercase, letters, digits and hyphens only.
Example: `GEO_2024_Q-Main.pdf` becomes `geo-2024-q-main`. The slug
names the document's index file, and it makes a question id unique
across the survey as `<slug>:<id>`. Two different documents whose
names give the same slug get `-2`, `-3`.

**Index manifest.** The file
`Work/harmonization/question_index/manifest.json`. It lists every
encoded document: the slug, the source path as given, the page count,
the encode time, and the entry count. The pipeline rebuilds it from
the index files after every encode, so it never disagrees with them.

**Encoding receipt.** One line in `Work/harmonization/encode/
receipts.jsonl` for every model call the question index paid for: the
pages sent, the mode, the request size, the raw answer, and the number
of retries. A dropped duplicate entry gets its own line. The receipts
are the money trail of the encoding, and they survive a stopped run.

## The document map

**Document map.** One JSON file for one document,
`Work/harmonization-readiness/docmap/<sha256>.json`. The key is the hash
of the file bytes, so a renamed or copied file keeps its map. The map
holds the **free outline**, a two-line summary of the document, and one
entry for each agent whose questions the document prints: the page ranges,
one anchor (the module heading or the first question id), the filter
pages, and four facts with a page and a quote (skip rules, minimum age,
reference period and universe). It also lists the topics that the
document does not print, as **hints**. Code checks every page number and
every quote before it saves the map. A claim that fails its check is
marked "refuted", and no reader uses it. The anchor is the only proof of
the page ranges, so a section whose anchor is refuted keeps no range. A
map with model facts is valid only for the prompt that made it. `harmonization-readiness` makes the maps
after the doc check (the DOC MAP block), with one typed yes. The harmonization
run also makes a missing map before its first find; the plan page names a
paid map, and the yes of the page covers it. The code is in
`Codes/docmap` and `Codes/harmonization/doc_map_step.py`.

**Page text index.** One JSON file for one PDF,
`Work/harmonization-readiness/page-text/<sha256>.json` (2026-11-12). It
holds the text of each page, as code extracted it, and nothing else. The
key is the hash of the file bytes, so a changed file gets a new index. The
first search of a document writes it, and every later find, fill and card
conversation loads it and extracts no page. The file also names the
extraction that made it (the pypdf version and a rule number); an index of
another extraction is built again. A damaged index, or a write that fails,
gives one line, and the search then reads the pages as before. The index
covers only the PDFs that a session may read. The code is in
`Codes/harmonization/page_text_index.py`.

**Free outline.** The part of a **document map** that code builds from
the PDF text for free: the pages with text and the pages that need their
image, the first line of each page, the bookmarks, the printed question
ids of each page, and the count of routing lines and coded option lines on
each page, and the count of **id mentions** on each page. A routing line
is a line with an arrow symbol or "go to", or an answer option that
holds a glyph of a symbol font or ends with a question id, "continue"
or "end". The id can stand in brackets, can be glued to the glyph, and
can have a suffix, as in "C7 (a)" or "B7D". Code saves the outline
before any model call, with the status "outline_only".

**Id mention.** A line of a questionnaire page that names a question id
after the start of the line, for example "If No, proceed to B5". Such a
line can print routing in words that code does not know, so one id
mention in a document withholds `no_routing` (see **structural
absence**). A line that holds only a question id is also a mention, such
as the target "B3" of a skip column on the line after "2. No". The id
that starts a question line is not a mention.

**Call group.** The pages that one mapping call sends: the small documents
of one survey together, or one chunk of a long document. One call group
holds 40 pages, 60,000 characters and 10 image pages at most. Each file
still gets its own map.

**Map slice.** The `document_map` part of the first message of a section
find or of the LS read. It holds the map entries of that agent for each
mapped document. A survey with no stored map gets no slice, so its first
message and its prompt stay as they were. The rule of the slice is "read
first": the agent reads the mapped pages first, and it searches the whole
document as before when the map says nothing or the page does not answer.
A map entry is never a page read.

**Hint.** An absence that the map gives, such as "this document does
not print own-use production". Code proves no absence, so every absence
of the map is a hint, also a **structural absence**. A reader searches
one time before it accepts a hint, and a hint never lets it skip a page
or a document. A report or a manual can still print the topic.

**Structural absence.** An absence that code finds in the **free
outline** of a whole document: no routing line and no **id mention** on
any page (the document has a question id shape and every page has text).
The slice shows it as `no_routing`, and it is a **hint**: code does not
find routing in words with no id, such as "End the interview", or in a
column of codes. The slice leaves `no_routing` out when a section of the
map holds a skip rule quote that code did not refute. Code also records
when no page has a coded option line, but the slice does not show it,
because the outline knows only the option forms "1." and "1)".

**Recall check.** The free check after an accepted find or LS read. Code
compares the pages and the facts that the find cited with the map, and
writes one line to `docmap/recall.jsonl`: the cited pages, the pages
outside the map, the recall, and each hint or structural absence that the
find contradicts. The next slice of that agent leaves a contradicted claim
out. `python3 Codes/docmap/docmap.py <survey> --recall` prints the recall.

**Numbered list of the doc map.** The table of the documents that the paid
doc map can map. It shows one numbered row for each PDF that has no valid map
and no map to copy from another survey. Each row gives the pages, the most
model calls and the tokens of the map of that document alone. The person
types the numbers of the documents to map, `all`, or Enter to skip. The
typed numbers are the consent for the paid map of those documents only. The
DOC MAP block of `harmonization-prep` and the doc map step of `harmonization`
show the same list. Added in release 26.

## The variable card and the brief

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.
> **Benchmark row** and **Band** still apply to the benchmark fetch
> (`Codes/benchmarks/benchmarks.py`) and its cache
> `Work/harmonization/benchmarks.json`. **Breach** and **Benchmark sweep**
> do not.

**Variable card.** One record per harmonized variable: what it is,
where its value comes from, the code, the numbers, the checker's
verdict and the review state. Code builds it, the screen renders it,
the file keeps it, and the approval is stamped into it. Its shape is
frozen in `variable-card.schema.json`.

**Source case.** One letter on the card that says where the value
comes from: A direct, B1 provided and rebuilt, B2 provided only, C
built from components, D asked but not captured, E provided with no
question, F absent, H a constant from the survey's identity, I
conflicting twins. The letters G and J are retired.

**Transform.** What was done to the value, listed on the card apart
from the source case. Three types: **arithmetic** changes units and
loses nothing, a **lookup** translates codes through a crosswalk file
and invents nothing, an **imputation** invents a value inside a known
range. An empty list means no transform.

**Display case.** The header text of a card's screen, for example
`B2 + imputation`. A fixed function writes it from the case and the
transforms; an agent never writes it.

**Classification facts.** The object a variable agent must return
before any code: six true-or-false facts about the source, each with
its grounding. Code derives the case letter from the facts through
one decision tree, so a wrong letter is impossible, only a wrong
fact. Frozen in `classification.schema.json`.

**Coding answer.** The object a variable agent returns to fill the
card: the mapping with its evidence, the case evidence, the logic
block, the transform entries, and the agent's own doubt notes. Frozen
in `coding-answer.schema.json`.

**Duty table.** The rule tables the card checker reads: one row per
source case and one row per transform type, each naming the evidence
that case or type owes. A card missing a duty is refused with the
duty named.

**Brief.** One variable agent's whole input, six blocks assembled
from files on disk and saved as
`Work/harmonization/briefs/<variable>.json`: the fixed system text,
the GLD knowledge page, the survey context, the candidates entry, the
evidence pack, and the task with the schemas. (The remote-run brief,
`brief.md`, is a different thing; see Remote runs.)

**Candidates file.** The section agent's reading of one section: per
GLD variable, the provided candidate, the component candidates, or
"nothing here", each with exact source quotes, rejected alternatives,
a reason and any doubt. It is an opinion the variable agent may
overrule. The section agent writes it only after seeing the complete
inventory, and code checks every named source and question before
publishing it. Its shape is frozen in
`section_candidates.schema.json`.

**Response card.** The part of a brief that describes a candidate
variable from the data: labels, counts, categories and value labels,
from the profile machinery. Metadata and counts only; no raw data
value enters a brief.

**Survey context.** `Work/harmonization/survey_context.json`: the
survey's identity as the template locals parse it, the dataset
legend (D1, D2, ...), and the currency, null with a note until a
person fills it. Written by a free pass over prep-2's outputs.

**Crosswalk inventory.** `Work/harmonization/crosswalks.json`: the
datasets the classification marked as lookups, crosswalks or
aggregate tables, each with its key columns and its measured key
status. Written by a free pass over prep-2's outputs.

**Benchmark row.** One line of the card's BENCHMARK block: a labeled
rate, with our weighted value beside the WDI value, the ILOSTAT value
and the survey report's value. The fixed table of rows lives in
`Codes/benchmarks/benchmarks.py` (ROW_DEFINITIONS). A source with no value shows a dash, which is an
honest hole and never a zero. The fetched values live in
`Work/harmonization/benchmarks.json`, and a person may hand-edit that
file.

**Band.** The tolerance around a benchmark comparison, in percentage
points. Two values within the band agree. The default is 1.5 and it
is provisional: the owner has not ruled on it yet. It is stored in
`benchmarks.json`, so a person can change it there.

**Breach.** A measured benchmark disagreement: our value and a
source's value differ by more than the band. Only a pair of real
numbers can breach. A breach marks its row with a warning sign,
prints it yellow on a terminal, and adds one checker flag that states
the numbers. It never blocks approval; the approve key overrides the
open flag.

**Benchmark sweep.** The code pass that runs when the review loop
opens a section. It walks the section's current cards, gives a
BENCHMARK block to a card that declares one but has none, and
recomputes a block whose cache file or dependency cards changed. It
makes no model call and no network call: it only reads the cache
file and the cards. When it changes anything, the loop prints one
line, for example "benchmarks: 2 attached, 1 refreshed". A sweep
error prints one warning line and never blocks the review.

**Card procedure.** The ordered steps that the card agent follows on each
message. The steps are read, decide and plan, run, adapt, ask one
question, stop, change, handle a refusal and answer first.

**Reminder.** A short note that code adds to each message of the person, so
that the card agent keeps to the message and plans first.

**Fact compare.** The stored COMPARE rows of a card that the card talk gets
at the start. It holds shares, counts, years, ids and words only.

**tool_calls.** The number of tool calls of the card agent for each
message, in the transcript report.

**plan_written.** True when the card agent wrote text before its first tool
call of a message, in the transcript report.

**Stop question.** The question that a stop key shows after the first card,
at a card prompt or in the chat box of the talk. The stop key is Ctrl+C at
a prompt, or Ctrl+Break on Windows. A typed yes stops the run. Any other
answer goes on.

**Code map.** The change of a talk on an automatic card. It maps parent
codes to codes of the template labels, or to missing. The run saves it in
automatic/talk-map.json. It holds while the parent keeps the same approved
result.

**Host route.** The way a talk opens on a card that has no payload task of
its own. An automatic card and a group card are such cards. The session uses the
payload task of the parent or of the members.

**Token figure.** The line in the first box of a talk that shows the tokens
of one request. Code computes it from the size of the opening.

**Directed change.** A change that the person asks for in the card talk.
The agent marks the whole construction with that message. The card
applies it with the flag "override:".

**join_text.** An operation that joins the text of two or more source
columns in order, with a separator. It has no width and no padding. A
blank part gives a blank result. Only a directed change uses it, because
no policy lists it.

**Earlier cards in the talk.** The read tools of the general agent that the
talk on a card also gets: list_variables, read_card, read_gld_definition
and read_dofile_block. They read the other cards of the run and change
nothing.

**Go back to a card.** The tool go_to_card of the talk on a card in the
card pass. It queues an earlier card of the run and changes no decision.
After the talk, the earlier card opens with its keys. Then the current
card shows again.

## The entry command

> The entry command came back on harmonization-2 on 2026-09-26
> (milestone 1). **Entry command**, **Harmonization run consent**,
> **Labor-status review**, **Plan page**, **Planning agent**, **Tool menu** and
> **Confirmed dataset** describe it now. The other terms of this section
> name code that was removed on 2026-09-25 with the harmonization
> pipeline. They stay as history.
>
> Since 2026-10-05 (option B), the labor-status flow that **Entry command**,
> **Harmonization run consent** and **Labor-status review** describe is
> history too. The lstatus session, its own page and its own payload (the
> **LAB payload**) are gone. Yes on the plan page starts the **whole run**,
> and lstatus is a variable of the normal LS fill. The approval scopes and
> the labor-age rule of the labor-status review stay as they are.

**Entry command.** The one front door of the harmonization block
(`harmonize.py`). You type `harmonization "<survey folder>"`. The
command shows the **plan page** and asks the owner's question: "Type
yes to start <survey>, any other responses spawns an agent. " Yes
saves the **confirmed dataset**, then builds or resumes one current
labor-status attempt. One attempt has one model session, with at most eight
billable model requests, at most one schema repair, and an earlier stop after
three consecutive no-progress responses. Restricted local Python executes the
validated proposal; the Stata block is saved for review and is not run. The
console shows the proposal, preliminary routing result and findings. The person
presses `a` (approve), `s` (spawn agent), `k` (skip) or `c` (show the
harmonization code). `s` asks what the agent should change. Each `s` starts a
new billable session and the command continues; approve or skip ends it.
End-of-input at review pauses the attempt and exits 2. The command does not run
another GLD variable or build the final do-file. `--plan-only` previews the
planned labor-status run, confirms the dataset, and stops without building an
`lstatus` payload or starting its specialist model session.

An empty line at the initial question asks again and calls no model. Any other
text opens the **planning agent**, and after it the page shows again. Only
end-of-input or Ctrl-C before an agent starts prints "Nothing ran.". After a
planning-agent conversation, the ending says labor status did not start and any
completed planning work was kept. After yes, an interruption says that any
completed harmonization work was kept. The
launcher `bin/harmonization` starts the
entry command from anywhere. The `--status` flag of the removed
version does not exist.

**Harmonization run consent.** The one plan-page yes that authorizes the
current labor-status run. It covers its create-once payload and attempt writes
and its first billable model session. The result screen then asks for review
decisions. `s` (spawn agent) with a note is an explicit decision to buy
another attempt and continue under the same run consent; it does not ask a
second yes.

**Labor-status review.** The first connected result review of the entry
command. It shows the model's selected sources, questionnaire items,
construction routes, the preliminary counts and percentages produced for
`lstatus`, and the deterministic findings. The result is preliminary because
reviewed `age` and `minlaborage` columns are not yet materialized. `approve`
therefore saves the detailed top-level scope
`lstatus_routing_pending_labor_age_rule`; its nested dependency identity says
`routing_only`, so a downstream variable cannot use it as a complete result. A
later fully age-gated approval would use the top-level scope
`complete_lstatus_result` and nested scope `complete`. Since build B4b, [a]
approves a result marked `review` at once, and its findings stay in
`checker.json`.

`s` (spawn agent) records the typed note verbatim and starts a new
billable model attempt. The text may contain arbitrary content, so do not type
respondent-level values there. `skip` records that the result remains unapproved
for now. Attempt directories and their named artifacts are create-once, but a
later approval or retry may supersede a saved skip. A blocked or failed result
cannot be approved. If the command ends before a decision, a later run resumes
the current same-payload attempt where possible instead of buying the accepted
proposal again.

**Skipped question.** A question that the questionnaire did not ask a person,
because a printed skip sent the person past it. The proposal states the skip in
the question's `applies_if` condition. A route that tests only a skipped
question does not stop a later route. An asked question without an answer is
not a skipped question. It has a blank answer, and a later route can classify
the row.

**Questionnaire logic.** The printed chain of questions and answers that leads
to one labor-status conclusion, for example "A2 = 1, then module B, then B8".
It always comes from the questionnaire, also for questions that the assembled
data does not hold. A route writes it in `questionnaire_when`, with question
ids only. The code checks it but never runs it. The card shows it in the
"questionnaire" table of LOGIC. From build B4b the card shows the whole
chain, folded over as many lines as it needs, with no cut.

**Data logic.** The condition that runs on the data for one labor-status route,
in the route's `when`. For each step of the questionnaire logic it uses the
question's own column. It uses a proxy (another column) only when that column is
missing, and a provided variable (an NSO classification) only when neither
exists. The route names each such step in `substitutes`. In the data logic a
blank is its own value (the blank reading): a test for a listed answer is false
on a blank, and a test that the answer differs is true. Only an unresolved
condition or an unknown column leaves a route undecided. Each provided variable
is also compared by code with the result, through the proposal's code
alignment. From build B4b the interpretation column of the data table on the
card shows the whole explanation of the route, with no cut.

**Route label.** A short name of the result of one labor-status route, for
example "unemployed, searched". The model writes it in the route's `label`,
with at most 40 characters on one line. The route table and the Stata comment
of the route show it. Without it, they show the GLD label of the route's value.

**Route table.** The table of the labor-status routes in the NUMBERS block of
the review card. It has one row for each route: the route number, the route
label and the count of people. Then it has a row for the people outside the
universe, a row for the people that no route fits, and a row for the people
for whom a route could not be decided, only when there are some. From
2026-10-04 every route card has it, and each route counts its people after
the **fixed template lines**. Each line that cleared people after a route
gets a row with the reason, for example "template line: lstatus is not 3",
after the row of the people outside the universe. The route rows of each
code then add up to the NUMBERS row of that code. On the `relationharm`
route card, each route also counts its people after the **head rule**, and
the **head rule rows** follow the row of the people outside the universe.
From 2026-10-05 the route table of a **number route** also has one row for
each **route column** whose value is blank, for example "route 1: no value
in f2", before the row of the people that no route fits.
From 2026-10-08 the route table has a GLD column, "GLD <variable>",
between the result and the count. It shows the value that each row gives:
the GLD code with its contract label ("2 primary incomplete"), the number
or "value of f2" of a number route, or ". missing" when the people of the
row get no value. A long text wraps at words inside its column. No text is
cut.

**Category variable.** A GLD variable with a closed list of codes and
labels in its contract that a fill can recode. There are 17: urban, male,
relationharm, marital, school, literacy, educat7, lstatus, potential_lf,
underemployment, nlfreason, empstat, ocusec, contract, industrycat10, occup
and unitwage. `schema_catalog.CATEGORY_VARIABLES` lists them.

**Category thesaurus.** The list of raw category labels as surveys write
them, each with its GLD code, for one category variable. The file is
`Environment Prepping/GLD Schema/thesaurus/<variable>.json`, and
`thesaurus.schema.json` in the same folder is its JSON Schema. The owner
approves every entry. Code gives the fill the code of a matched label, and
the agent keeps the final say (2026-10-08). Owner, 2026-10-08: "Yes so we
have some kind of thesaurus".

**Thesaurus entry.** One GLD code with the raw labels that mean it, its
source (an owner rule, a VAR page, the GLD manual, past GLD do-files or a
card) and the owner's approval.

**Folded label.** A label after code repaired UTF-8 that was read as
Windows-1252, removed a leading copy of its own code, removed the accents
of Latin, Greek and Cyrillic letters, and folded case, punctuation and
spaces. Two labels match when their folded labels are equal. Code does no
fuzzy match.

**Thesaurus match.** A stored code of a shortlisted column whose folded
label equals a folded label of an entry. The fill gets the matches and
their rules in `evidence.thesaurus`. A match never comes from an entry that
only the GLD do-file of the same survey gives, because that do-file is the
answer key. A fill with no match gets no `evidence.thesaurus` and no
`thesaurus_changes` argument, so its request does not change. The record of
an attempt, `thesaurus-used.json`, holds the matches, their entries and
the changes of the agent.

**Thesaurus review sheet.** The list of mined label and code pairs that the
owner reads before any of them joins the thesaurus. A row has one code, a
note, or two codes (a conflict).

**Route for any variable.** From 2026-10-04 every category variable can be
built from two or more questions with routes, as lstatus is: ordered routes,
each with its questionnaire logic, its data logic, its route label and one
GLD code. The first route that is true gives the value. A person whom no
route fits stays blank, and the card counts and flags these people. A value
that one question gives stays a recode. lstatus keeps its own rules: the
labor-age rule, the provided comparison and the labor universe. Since
2026-10-05 (option B) it has no own session: the LS fill fills it, and its
routes can take the data chain (**chain variables**). The route card shows the questionnaire table, the data table, the
codes used, the route table and "routes: N from K questions". A route whose
questionnaire chain cannot be reached (a printed filter excludes it, or the
chain needs two answers to one question) gets a flag. Owner, 2026-10-04: "ok
so that should be possible with any GLD variable.., to build with several
questions".

**Strategy list.** The list `runtime.executable_strategies` in the opening
of a fill or an [s] conversation. It names the strategies that the runtime
runs for the variables of the request: the copy of a GLD column, the direct
copy, the recode and the fixed value. From 2026-10-05 it also names the
routes (`multi_question_construction`) when the request holds a **category
variable** other than lstatus, and `runtime.route_variables` names those
variables. With option B (2026-10-05), lstatus is one of the **chain
variables** of the LS fill, so an LS request also names the routes, and
`runtime.route_variables` names lstatus. The lstatus conversation has its
own list with the routes: the strategies of the lstatus executor, which
runs no fixed value. From 2026-10-05 a request with a variable of the
**number routes** (firmsize_l, firmsize_u or wage_no_compen) names the
routes too.

**Number routes.** Routes that give a number and not a code. The contracts
of firmsize_l, firmsize_u and wage_no_compen allow them
(`schema_catalog.NUMBER_ROUTE_VARIABLES`). From 2026-10-05 the runtime runs
them. A route gives a fixed number in its `value` (for example a bound of a
firm-size band, or the midpoint of an earnings band) or the value of a
**route column**. The three share the route walk, the classification of the
find, the **chain source** "data" and the **strategy list** of the
**category variables**. The route card shows the numbers of the variable
(the values, or the bands of CARD-RULES.md section 4 with the statistics),
then the **route table**. A value outside the domain, for example a wage
below 0, is a flag with its count, never a fail. Before 2026-10-05 their
routes got the **unresolved card** of a construction that a later build
runs. Owner, 2026-10-05: "we should dadd that fo rall variables taht allow
multi_question_construction", and the choice "Two steps". Since 2026-10-07,
a route of firmsize_u may also give a **blank** (`value` null), for the open
top band of a firm-size question with no documented cap
(`schema_catalog.BLANK_ROUTE_VARIABLES`). Its people then get no upper bound,
and the card counts them in that route.

**Route column.** The number column whose value a **number route** gives,
in the route's `assign.source_id`, for example the exact count of workers
or the wage amount of the question that applies. It is a source of kind
raw_answer, and it must hold numbers. A blank value or a declared missing
code gives a blank, and no later route runs for that person: the first
true route wins, as for every route. The route table counts these people
in their own row.

**Classification (one question or several questions).** The find gives each
shortlisted variable one of two kinds, with a one-line reason that names the
questions. "one question": one question gives the value, so the fill uses a
copy, a recode or a fixed value. "several questions": the value needs two or
more questions, so the fill may use routes. With no classification the
variable is "one question". Routes for a "one question" variable get a flag
in NOTES (they were refused until 2026-10-27). A recode of a "several
questions" variable is allowed,
and its card shows a flag such as "the find named 3 questions (E1, E2, E3);
the proposal uses 1". The card of a "several questions" variable has the
WHAT line "built from 3 questions (E1, E2, E3)". In the [s] conversation the
person can change the classification. Owner, 2026-10-04: "it should first
classify if this is a multi-varianle of multi-qeuestion resopnse".

**Chain source.** Where the chain of a route comes from: "questionnaire" (a
printed filter, the default) or "data" (inferred from who answered, when no
document prints the filter). A route with the source "data" lists its
**data steps**: the question, the filter question before it, the stored
codes of the filter after which the question is asked (or "no skip"), and a
one-line reason. Code counts each step with **skip_pattern**: for each answer
of the filter column, and for blank, the people and the people who answered
the question. The agent cannot type a count. People outside the condition
of the step who answered count as answered anyway (the word of the universe
block, here for one step) when they are at most 2% of the people outside the
condition; above 2% the card flags the step unless the agent marks it "no
skip" with a reason (code refused the step until 2026-10-27). Owner,
2026-10-04: "if no questionnaire, then it should imply the route based on
the missing, or near missing responses".

**Decision order of the chain.** Before the fill, code reads the file names
of Doc/Questionnaires. A name with no codebook word is a questionnaire, and
the agent works as before. With no questionnaire, code checks the codebook
once: the universe lines of a DDI .xml codebook, the rule column of an Excel
or CSV codebook (a column whose name holds universe, filter, skip, condition
or "asked if"), or one search of the PDF codebooks for "skip", "go to", "if"
and "universe". When the check finds no skip rule, every step comes from the
data. No model request is made for the check. A survey whose documents are
all codebooks by their names gets no questionnaire read of LS (2026-10-07):
this check, then the data.

**Saved chain check.** The file `Work/harmonization/chain-check.json`. It
keeps the answer of the **decision order of the chain** for a survey with no
questionnaire. The key is the list of the files of Doc/Questionnaires and
Doc/Technical (the path, the size and the modification time of each) and
the sorted list of the shortlisted columns. A later fill batch or [s] start
with the same key reads no document. The pages of the one PDF search do not
depend on the columns, so an [s] card of another variable reads its DDI or
Excel codebook again but searches no PDF again. A changed, added or removed
file makes the check run and save again. A saved file that does not read
is ignored, and the check runs as before. The file keeps file names, page
numbers and rule lines, and no data value. The PDF search also stops at 20
hit pages, the pages that the fill gets. Owner, 2026-10-08: "it should do
this once per survey".

**Saved document hashes.** The file `Work/harmonization/doc-hashes.json`.
The walk that lists the files of Doc/Questionnaires and Doc/Technical for
the agents' document list, the chain check, the plan page and prep's label
fill counts a copy once: a file with the name and the bytes of a file of an
earlier root (the survey folder, then the master and harmonized folders) is
not listed again. To compare the bytes, the walk takes the SHA-256 hash of
each file. The file keeps that hash for each file, with the path of the
file below the survey, its size and its modification time. A later walk takes the saved hash of a
file whose size and modification time did not change, and it does not read
the file. A new or changed file is read, and its hash is saved. A file that
left its folder leaves the saved file. The walk writes the file only when
Work/harmonization exists. The walks of the plan page and of the resume
scan read the file but never write it, because the plan page writes no
file before the yes. The count of the Doc/Technical files on the plan page
also takes its hashes. A saved file that does not read, or a write that
fails, is ignored, and the walk reads each file as before. The
questionnaire list of the plan page, the payload and the resume scan does
not use the file. The file keeps file names, sizes, dates and hashes, and
no data value. Owner, 2026-10-08: "it should do this once per survey".

**Data minimum age.** The youngest approved age with an answer in the column
that a minlaborage or ed_mod_age proposal names first (the school attendance
question for ed_mod_age, the first question of the labour module for
minlaborage), with the people at the three youngest ages. An answer is a
value that is not blank and not a declared missing code. Code computes it.
The agent looks once for the age: the find's shortlist and at most one
search. When no document states the minimum age, the agent sends an
unresolved proposal with the reason "the questionnaire states no minimum
age" (or "no document states a minimum age") and names the column. Code then
writes a code attempt with the operation `data_minimum`: every row gets the
data minimum age, and the card says "from the data" (the **value from the
data**). The person approves it with [a], or gives a documented age with [s].
A documented age wins: the data minimum is then a cross-check on the card,
with a flag when the two differ. With no column named, no approved age, a
column that is not in the data, or nobody with an answer, the card stays
unresolved and says why. Until 2026-10-05 the data minimum was never the
value. Owner, 2026-10-05: "we just look at the minimum value where the
education or labor questona are non missing". Since 2026-10-07, code reads
the state of the proposal (unresolved, with no value), not the words of its
reason. Other words give the reason "the proposal gives no minimum age". On
the card of ed_mod_age, a flag shows when the column is one that a proposal
of educat7 or educat_orig lists and the proposal of school does not (the
educational attainment question). The value does not change. Since
2026-10-08, a proposal that names no column gets the column of a
**data-minimum candidate**.

**Data-minimum candidate.** A column that code tries for the **data
minimum age** when the proposal of minlaborage or ed_mod_age names no
column. Code picks at most five, in this order. For ed_mod_age: the
raw_answer sources of the current proposal of school (the school attendance
question), the columns of the find shortlist of school, then the columns of
the find shortlist of ed_mod_age. A column that a proposal of educat7 or
educat_orig lists and the proposal of school does not is left out (never
the educational attainment question). For minlaborage: the columns of the
find shortlist of minlaborage, then the first raw_answer source of the
current proposal of lstatus. The column age and a column with the name of
the variable are never candidates. The first candidate with an answer gives the
value. The card names its place (for example "from the school proposal"),
lists the youngest age of each other candidate, and flags a different
youngest age. A column of a find shortlist has no declared missing codes,
so every value that is not blank counts as an answer. Owner, 2026-10-08:
"it needs to identfiy out of all the candidates it addressed during the
fill, it will check the minimum age, it should just present that".

**Value from the data.** The value of minlaborage or ed_mod_age that code
takes from the data when no document states the minimum age: the **data
minimum age**, on every row. The operation `data_minimum` computes it in
Python and in Stata from the approved `age`, so a skipped `age` gives the
card "waits for age", and a new `age` approval makes the approval stale.

**Household count.** The operation `household_count` of the closed set. Code
builds `hsize` with it, with no model call: the number of person records
with the same approved `hhid`. Every person record counts, also a member with
`relationharm` 6, because VAR-hsize.md counts person records and
VAR-relationharm.md calls code 6 "unrelated household members". A record with
a blank `hhid` gets no `hsize`. The approved `hhid` holds the period part of
the key of prep, so a file that pools periods counts each household in each
period. The card shows the people with each size, then **households by
size**: the households and their people in the bands 1, 2, 3, 4, 5, 6, 7-9
and 10+. While `hhid` has no approval, the card says "waits for hhid". Added
on 2026-10-04 (build D2a; owner: "1 2 6 7").

**Labor rule line.** One LOGIC line on the cards of `potential_lf`,
`underemployment` and `nlfreason` that gives the owner's rule, so that a
person can check the routes against it. potential_lf: 1 = searched but not
available, or available but did not search; 0 = both answers known and
neither case; blank when an answer is blank. underemployment: 1 = an employed
person who wants more work; 0 = asked and does not; availability is not
needed. nlfreason: the reason for no availability first; the reason for no
job search only for a person who gave no reason for no availability, could
start work and did not look for work (owner, 2026-09-30: "if those people who
are available to work are not looking for work, then we go and see what their
reason was"). The template lines of the universe follow it.
Added on 2026-10-04 (build D2a; owner: "Potential_lf shoud just be seeking
but not available or those not seeking but available. Underemployment should
basically be a question among the employed, who still want to work more
work. Nlfreason i think we talked about that.").

**Blank part.** The check `blank_part` of `potential_lf` and
`underemployment`. It fails when a route gives a code that needs a blank
answer, for example "P2 is not Yes" on a person with no answer to P2. Code
reads each blank answer of the route as unknown: a route that stays true
does not need the blank answer, and a route that becomes unknown needs it. A
person with a blank part gets no code (owner's rule). `nlfreason` has no
such check, because its search-reason routes test that the availability
reason is blank on purpose. Added on 2026-10-04 (build D2a).

**Question roles.** The field `question_roles` of the routes of
`potential_lf` and `nlfreason`. It names which bound question is the job
search question and which is the availability question, each with the codes
of yes and of no as the conditions test the question. For nlfreason it also
names the question of the reason for no availability and the question of
the reason for no job search. A role of nlfreason is null when the survey
asks no such question. The fill writes the roles, and code reads them for
the **rule check**. They change no value. Added on 2026-10-04 (the rule
check). Since 2026-10-07, the routes of `underemployment` name one role too:
the question of the wish for more work (`wish`), with the codes of yes and
of no. The role `wish` can be a list when the survey asks two or more wish
questions, for example more hours and another job.

**Rule check.** The check `labor_rule` of the routes of `potential_lf` and
`nlfreason`. It is a flag with counts on the route card, never a fail. For
potential_lf, code computes the owner's rule again from the answers of the
**question roles** for each person with lstatus 3, and counts the people
whose code differs. For nlfreason, code counts the people with lstatus 3
whose code comes from the reason for no job search although the rule gives
that reason only to people who could start work and did not look. When the
roles are missing, the card says that code cannot check the rule. Added on
2026-10-04 (the check of build D2a found that no code check enforced the two
rules; owner, 2026-10-02: "It should just show me the numbers rather than
deny the coding proposal"). A copy or a recode gets no rule check. For this
reason, the note of the strategy `recode_or_standardize` in the nlfreason
contract allows a recode of the reason for no job search only when the
survey asks no question that the rule tests. In every other case, the fill
gives that reason through routes (round 2 of the check of the D2a move,
2026-10-04). Since 2026-10-07, the rule check covers `underemployment` too: code
computes the owner's rule again for each person with lstatus 1 (1 when
one wish answer is yes, 0 when every wish answer is no, blank in every
other case; availability is no part of it), and counts the people whose
code differs.

**Payment evidence.** What the survey says about the pay of one job: the
payment or wage question of the questionnaire, a pay category, or an answer
option that says paid or unpaid. For `empstat` and its variants, the payment
evidence gives the code of an apprentice, a trainee or an intern: code 1
(Paid employee) when the person is paid, code 2 (Non-paid employee) when the
person is not paid. A title with no payment evidence gives a blank, not code
2 or code 5. Owner, 2026-10-08: "unpaid is code 2 obviously. If just saying
apprentice, then we should leave that missing". The rule replaces the rule
of the GLD Labor manual that maps every apprentice to code 2.

**Readable Stata form.** The form of the saved Stata block when every
labor-status route can be decided. It has one `replace` command for each route
and gives the same result as the executor. A proposal with an undecided route
keeps the earlier form with temporary variables. From 2026-10-04 the routes
of another category variable get a readable form too: one `replace` line for
each route, then one line that clears the people outside the universe. From
2026-10-28 the routes of relationharm get this form too, and the **head rule**
follows at the end of the block. Before, they kept the earlier form, because
the block ends with the head rule.

**Compiled form.** The form of a saved Stata block that the compiler writes. It
holds temporary names (`tempvar gld_scope1`, `` `gld_result2' ``), a test of
four states for each condition and a `rename` of the result at the end. The
owner calls it the code with "temp var". From 2026-10-28 a block keeps it only
when it has no **readable Stata form** and no **plain form (Stata block)**. Its
first code line is then one flag, for example "* Kept with tempvars: more than
250 numbers in one condition". From 2026-11-14 the exported do-file holds no
compiled form. A block that the plain writer refuses gets the **plain helper
form**. A failed render keeps the saved block with plain helper names and a
flag.

**Plain form (Stata block).** The form of a saved Stata block with no temporary
name, from 2026-10-28. It writes `gen` and `replace ... if` lines on the GLD
name, as a person writes Stata. A new run of a variable gives it to a block of
a fixed value, a copy, a retained column, a recode, a crosswalk, a band
imputation or the expression form. Since 2026-10-28, it also gives it to the 13
operations, to a **household fill** outside the GEO blocks and to the **head
rule** of `relationharm`. A universe gives the block the line `replace
<variable> = . if !(<test>)`. A household fill and the head rule come after
that line. A declared missing code gets no test, and one comment line names
it, for example "* 99 is a missing code". A **helper column (Stata block)**
holds one step of an operation, of a fill or of the head rule, and the last
line of the block drops it. A block that does not fit keeps the **compiled
form**, and its first code line is one flag, for example "* Kept with
tempvars: more than 250 numbers in one condition". The comments read like the
comments that a harmonizer types: a simple kind has no comment, and a step
that the code does not explain has one short line. The export renders each
approved block again in the plain form and writes it into the do-file. The
saved block of the approval keeps its bytes, and export.json gives the form
of each block. The **Plain form** of a review screen (below) is another term.
Owner, 2026-10-26: "why we cannot automatically create readable version of
the code". Owner, 2026-10-28: "we would convert those codes into like a
readable format".

**Helper column (Stata block).** A column that a **plain form (Stata block)**
makes for one step and drops in its last line, for example `_code` (the text
of a code), `_part1` (one part of a key), `_periods` (the count of the
periods) or `_hh_row` (the order of the rows). Its name starts with "_", as
the approved `_hh_row` of the GEO fill does. A name that the assembly holds
already gets a number, for example `_hh_row2`. It takes the place of a
temporary name of the **compiled form**. From 2026-11-14 the export has no
helper of its own. A **raw name (do-file)** takes the place of the raw
copies and the holds. The term **Helper (of an earlier year)** names another thing: a name of
the do-file of an earlier year.

**Partial construction.** A labor-status proposal with the status `partial`. It
builds every route that the evidence supports and lists the rest as
limitations. Only the rows that no supported route classifies stay missing. The
review screen shows how many rows stay missing. A person must review the result.

**Plan page.** The plan page is the screen of the entry command
(`plan_page.py`). It has the words and the layout of commit c104cea,
without the row that encoded the questionnaires. The current front door labels
the scope "current labor-status run"; `--plan-only` labels the same preview
"planned labor-status run" and says that yes stops after dataset confirmation.
The page also shows "the assembled dataset". It reads the survey folder and the
GLD Schema pages each time it shows. It makes no model call and writes no file.

**Planning agent.** The planning agent answers any typed text other
than yes on the **plan page**. It is the prep agent's program
(`readiness_chat.py`) with the stage "plan". It has the same tools as
the prep agent, the code-change tools too. It loads 14 of them in full,
and the others are on the **tool menu**. Its prompt is the prep
prompt, then a short note on its role, then the tool menu. It helps you confirm the plan
and the assembled dataset, and it changes the assembly when you ask. It also
changes a questionnaire file or the assembled data when you ask (the owner,
2026-10-02), with move_file, copy_file, rename_file and the four assembly
tools. A change to the assembled data needs a new Stata run, and the agents
that used the old data run again, so it says so before the typed yes. It runs
on the **bank gateway** and is billable, and some of its answers send
data values, as in prep.

The page starts it as a child process and waits. Its first question
is the page in the plain form, then your typed text (the option
`--ask`). Type exit or press Ctrl-C to go back to the page. The
separate plan agent of milestone 1 (`plan_agent.py`) and its plan
choices are gone.

**Tool menu.** The tool menu is the list of tools at the end of the
**planning agent**'s prompt (2026-09-28). The agent loads 14 tools in
full: read_assembly_plan, read_classification, describe_datasets,
describe_dataset, measure_key, list_problems, read_report, and since
2026-10-02 move_file, copy_file, rename_file, set_assembly_step,
set_merge_keep, write_assembly_do and run_assembly_do. The menu
names each other tool, in groups, with one short line per tool. The
agent reads a menu tool with describe_tool and runs it with call_tool.
call_tool checks the arguments first. Then it runs the tool the same
way as a direct call, so a gated tool still asks for a typed yes. The
prep agent has no menu and loads every tool in full.

**Confirmed dataset.** The confirmed dataset is the assembled dataset of
harmonization-prep, `Work/harmonization-prep/assembly/assembled.dta`, that
the **plan page** showed when you typed yes. The file decides: every step
uses this file, whatever text a record holds. The yes saves its path, its
size in bytes, its sha256 and the UTC time in `Work/harmonization/plan.json`.
This entry is the **dataset record**. When the earlier record is missing, or
names another file or another place, the yes writes it again, shows one flag
line and adds one `dataset_record` entry to the start log (the old and new
sha256 and bytes). With no assembled dataset, the yes saves nothing and exits
1. Every later harmonization step must get its dataset through
`plan_choices.confirmed_dataset_confirmation` (or the path-only compatibility
reader `confirmed_dataset`). The current front door keeps the
`DatasetConfirmation` returned by the yes in process and passes it into the
payload stage. A direct resume obtains the same object from
`confirmed_dataset_confirmation`, which verifies the file and writes nothing.
The object carries the verified identity and file-stat observations, so the
assembled file is fully hashed once per run. Only two things stop a step: a
missing file (the message names it and says to run harmonization-prep) and a
symlink or junction in its path. A file that changes while the run reads it
also stops the run. The checks that a file lies inside the survey compare the
files themselves, so the same folder passes in another form (another case,
the `\\?\` prefix of Windows, or another root). A `plan.json` of the
planning agent holds no confirmed dataset; the yes makes the record again.

**Autopilot.** The driver behind the entry command (`pilot.py`). It runs
the chain steps as child commands, in order, behind one run consent. The
survey-wide steps come first: prep-2, then the questionnaire encoding.
Then the section work runs in the review loop's section order, in three
parts. First, the candidates of every section run. Second, the autopilot
runs the **critical variables gate** step when the gate file is not
clear or resolved. Third, the sections run one at a time: every variable
the candidates file names, the Stata fidelity run, the benchmark sweep,
that section's review, and the **section stop**.
Each child inherits the keyboard and the screen, so the prep keep rules,
the critical gate and the review keys stay with the person; the
autopilot never answers them. A step that fails stops the autopilot. The
stop prints the step's command for a by-hand retry, and the next run
resumes there. A variable step gets one rerun. After a second failure
the run moves on, and the section summary says "N of M variables carded,
K failed". Two such variables in a row start the **outage stop**.

**Section stop.** The one question the autopilot asks after a finished
section review: "<Section> is done: <n> approved, <k> skipped. Continue
to <next section>? yes or no:". A yes starts the next section. A no, or
no answer, stops the run cleanly, and the same command resumes at the
next section. The last section prints the end summary instead. A
headless run has no review, so it never asks. When a card of the section
still waits for review, the autopilot asks nothing. It stops with "the
review of <section> is not finished; run the same command to continue."

**Outage stop.** The autopilot's stop when two variables in a row both
fail their rerun, which is four nonzero exits in a row. The autopilot
cannot read the error text of a child, so it decides from the exit
codes. The stop says to check the internet and run the same command to
resume. The row runs across the sections. Any section step that exits 0
ends the row: a variable, the Stata fidelity run or the review. If only
one variable fails twice, the run moves on.

**Run consent.** The one typed yes the autopilot asks for before it
runs anything: "run <survey> end to end? The billable steps call
the gateway. Type yes to run:". That yes covers the run's billable
steps, so the autopilot passes each billable child its own consent
flag (`--encode`, `--run`, or `--yes`). A declined run consent runs
nothing: the autopilot prints the chain status and exits. The
decision prompts are not covered: the prep keep rules, the critical
gate and the review keys still wait for the person.

**Headless run.** A run of the autopilot with no keyboard, started
by a mailbox request. The plan prints and no question is asked: the
request file carries the consents, and the watcher passes them on as
flags. The per-section review is skipped, so the cards wait on the
laptop, and the closing lines print the review command. Without the
recorded billable consent only the free steps run, and the run stops
before the first billable step with a clean exit.

**Remote harmonization.** The harmonization chain run through the git
mailbox: request_run.py writes the request with --command
harmonization, the laptop's watcher runs the front door as a headless
run, and the result folder carries the console output plus status.txt,
the chain-status screen. The review keys never run remotely; the
person reviews the cards on the laptop.

**Chain status.** The screen the entry command shows. First the
discovery banner: what the survey folder holds, one handle (D1, D2,
...) per finding. Then one line per chain step, in order. Each line
says done, pending, or blocked on which step. The first pending step
prints the exact command that runs it. The benchmark step is
optional, so "not fetched" never blocks the chain.

## The section run

> Added on 2026-09-30 (the GEO section run). The owner approved it with
> the words "Ok i would rather build that now than use a variable
> session". Only GEO could run in that build. Build B1 runs all 9 agents.

**Section run.** The run of one **agent** of the **whole run**, for tests
and reruns. You type `harmonization "<survey folder>" --section <code>`,
where the code is one of the 9 codes of the **agent table** (for example
`GEO` or `LS`). The run builds or loads the payload of the agent, which has
its own current pointer (for example `payloads/current-GEO.json`), so the
labor-status payload stays. Then the **find session** runs, the evidence is
trimmed to the **shortlist**, and the **fill session** runs. After that the
run shows one card per variable in card order. `a` or `k` moves to the next
variable. `s` opens a **card conversation** with the agent
of the variable on every card. Before release 25, `s` on the other cards
asked for a note and started one small fill session for that variable alone. A rerun
makes no request for a saved step and starts at the
first variable with no decision. Before the agent runs, the section run
reuses current **approved columns**, including approvals from a tier run.
It reviews missing **prerequisites** first, using only the needed variables
of their agents. The last line gives the decisions, requests and tokens of
this selection. The code is `section_run.py`.

**Prerequisite.** A GLD variable needed to calculate another variable. For
example, labor status needs approved age and minimum labor age. A section
command schedules missing prerequisites before the requested section. A
skipped prerequisite leaves its dependent card waiting; it is never treated
as an approval.

**Tier 1.** The shortened run selected by `harmonization "<survey>" --tier 1`.
It covers 16 priority variables: weight, age, hhid, pid, ed_mod_age,
educat7, minlaborage, lstatus, empstat, ocusec, whours, industrycat_isic,
industrycat10, occup_isco, occup and wage_no_compen. It also covers their
seven supporting variables: weight_q, industry_orig, occup_orig, icls_v,
isic_version, isco_version and unitwage. One shared find session serves the
whole selection. Two fill sessions follow, one after the other in the same
run, with no stop and no approval between them. The first fill ends with
lstatus and icls_v. The second fill is a new session with no conversation of
the first, for the variables that need lstatus. It gets the accepted drafts
of the first fill, lstatus included. The existing cards still appear one by
one, with required parents first, and the automatic education, industry
and occupation outputs follow their parents. A saved proposal may refer to
another tier variable that is not approved yet. Code waits for that actual
approval before calculating the dependent result. Each session can contain
several model requests. Tier 1 does not change the normal full-run agent list
and does not automatically finalize the complete do-file.

> Added on 2026-09-30 (build B1, the run loop). The owner approved the
> spec: "R1, R2, R3, R4, R6 and R7 "yes"; R8 "sure"; R9 "yes remove it from
> B1" (the runtime label); R5 "Approve R5"; D1 to D6 "approve d1-d6"."
>
> Changed on 2026-10-21: ocusec, whours, wage_no_compen and unitwage joined
> Tier 1. Owner, 2026-10-20: "for tier 1 can we add whours empstat ocusec and
> wage_no_compen?", then "Yes also unit wage". empstat was already in it.
>
> Changed on 2026-10-21: the one fill became two fills in the same run.
> Owner, 2026-10-20: "i dont want to approv elstatus, i want it in one run..
> all of them, create different agents, just separate it idk but split the
> processes but not necessarily it stops then i approve then run again".

**Start steps.** The steps of a session before its request 1. The live line
names each one with its running seconds, for example "signing in (3 s)".
In order, the steps are:
- "preparing the card": only in a **card conversation**, from the Enter of
  the message to the build of its session;
- "preparing the session": the build of the session;
- "signing in": the sign-in to the **bank gateway**, or the **held
  client**;
- "preparing the request": the opening message and the look-ups before the
  send.

An action of the session before request 1, for example "reading an earlier
GLD year", is a start step too. The start steps end when request 1 goes to
the gateway. The live line then says "waiting for the gateway, request 1,
m:ss". A sign-in that takes more than 20 seconds prints one line: "The WB
sign-in is slow or waiting. Look for a Microsoft sign-in window (Alt+Tab)."
The find, the questionnaire read, the fill, each card conversation and each
batch of the label fill have start steps (the label fill since 2026-10-09). Added on 2026-10-08 (owner report: "5 minutes later, it just
showed EDU educat 7 talk wwaiting for the gateway, request 1").

**Whole run.** The run of the whole survey after one yes on the **plan
page**. You type `harmonization "<survey folder>"` with no flag. The run
checks the **agent table**, then runs the 9 **agents** in order and shows
one card per variable in one pass. `a` and `k` move to the next card. A
rerun skips every saved step and starts at the first card with no
decision. A skipped card is not shown again. The run ends with the
**summary line**. The code is `survey_run.py`. Build B4a adds the start
questions and the resume: with a **saved run**, the page lists it and asks
"Continue where you left off at <variable>?". After the yes, the
**questionnaire check** and the rebuild question come before any paid step.
The rebuild question names each agent whose saved payload no longer loads,
with its cause and the decided cards that a rebuild does not reuse, and
only "yes" rebuilds them. A payload that stops loading later in the run,
for an agent that the question did not name, stops the run with its cause.
A **gateway error** stops the run with one line that names the agent, the
step and the status. Since 2026-10-16 the rebuild question is the **resume
question**. Since 2026-10-26 the run makes two passes over the agents. The
first pass runs the find and the fills of each agent, one after the other,
with no card and no stop. The second pass shows all the cards, in agent
order, with each **automatic variable** after its parent. A later agent
uses the open variables of the earlier agents as **deferred
dependencies**. A stop in the first pass resumes at the agent where it stopped, and the
saved finds and fills are not paid again. A rerun whose fills are all done
starts at the first card with no decision. Owner, 2026-10-26: "all the
proposals, all the variable cards would just happen in the end".

**Deferred dependency.** A variable of an earlier **agent** that has no
decision when the payload of a later agent is built in the **whole run**.
The shared payload lists it in `deferred_dependencies`.
A proposal of the later agent may name it, and the transport writes the
pin `DRAFT` in place of a result revision. When the card shows, code binds
the name to the **approved column** of that moment, and result.json records
that approval. An approval from an earlier run is no deferred dependency:
the payload lists it as an approval. A "no source" card, a failed find or
fill, an unclear key and a stop are deferred dependencies too, so [s] on
that card can still give the later cards an approved parent. A card that
waits for its own parent is no deferred dependency, and its later
dependents wait. A later card with no proposal waits for a deferred
dependency that gets no approval, as before the cards came at the end.
Tier 1 uses the same rule for its own variables. The code is
`run_common._batch_dependency_context`.

**Resume question.** The question at the start of a run when the saved
work of an agent no longer matches the survey. A flag block in yellow
names each change exactly: a file of Doc/Questionnaires that was added,
removed or changed, a new prep run with its date and the rows before and
now, the variables whose reviewed labels changed, or the variables whose
GLD rules a code update changed. It also counts the decided cards. Then it
asks "Continue from <variable> with your saved work?", and the Type line
offers `yes` and `fresh`. The question and the Type line have the one
question color (cyan). `yes` builds the inputs again for free and makes
each saved card a **kept card**, with no model request. `fresh` runs the
finds and fills of the changed agents again (billable), and no other
agent. Any other answer, an empty line and the end of input stop the run
before any paid step. Each answer goes in the **start log** and in the
**card log**. The code is `run_start.py` and `resume_change.py`. Owner,
2026-10-15: "it should flag and say, something has changed... mention what
file changed exactly". Since 2026-10-27 the same question also comes during
the run, for an agent whose saved payload stops loading after the start,
with the same three answers. Before, the run stopped there.

**Kept card.** A saved card that the **resume question**'s yes copies for
the new inputs. The copy names the saved card in `task.json`
(`carried_from`). An approved card runs again for free on the new inputs.
When its numbers are the same, it keeps its approval. When they change,
the card shows again, and its NOTES say that the numbers changed. A skipped
card keeps its skip. A card with no decision waits where the person
stopped. A decided card under GLD rules that a code update changed keeps
its decision with the note "made under the old rules" (`old_rules` in
`task.json`). The skip of a "waits for" card gets a copy that names the
kept card of its parent (`carried_from` in `skip.json`). A card of the
Tier 1 run is kept in a run of its agent, and the other way round.

**Earlier-decision list.** The list at the end of a section run, a Tier 1
run and the **whole run** of the cards that showed no card because an
earlier run decided them: approved, skipped, or stopped with Esc, also a
**kept card** (2026-10-20; owner: "i want the option to revisit
it rather than it being no card", design B). Each line gives the number,
the variable, the decision, the run mode and the date, for example "3
icls_v   skipped, tier 1 run, 2026-10-19". A skipped **waiting card** whose
parent is approved now ends with "; lstatus is approved now". The question
"Type a number to reopen a card, or press Enter to go on." follows. A
number reopens the card: a free copy of the decided attempt (task.json
`reopened_from`), or of the agent's proposal behind a skipped waiting card
whose parent is approved now, shows with its normal keys. The new decision
goes in the copy (`approval.json` or `skip.json`), `current.json` names the
copy, and the old attempt keeps its record. The list shows no data value
and makes no model call. Since 2026-10-27 a reopen is never refused: a card
that changed since the list showed opens as it is now, and a saved card
that does not pass the check of the run opens as an **unresolved card**
with the reason and `s`.

**Start log.** The run log of the harmonization start, in
`Work/harmonization/start_log.jsonl`, with `start_log.md` made from it.
It keeps each answer to the **resume question** (yes, fresh or stop), the
typed text, the changes, the agents and the decided cards. It holds names,
paths, dates and counts only, never a data value.

**Saved run.** The saved work that a rerun of the **whole run** reuses for
free. The **plan page** shows it in the block "the saved run" when a
variable of the 9 **agents** has a saved attempt: one row per agent with a
saved payload, with its decided cards and ", a saved find", or "nothing:"
and the cause when the saved payload no longer loads (for example "the
files in Doc/Questionnaires changed (new: Extra.pdf)"), and one dim line
for the agents with no saved work. The block ends with the line "at most
N requests in this run", where N is the most requests that the run can
still make, or with "no model request in this run" (B4b simulation fix
F3, 2026-10-01). The prompt is then "Continue where you
left off at <variable>?", where the variable is the first agent variable,
in run order and card order, with no decision that the run can reuse. With
every variable decided, the prompt asks to replay the run for free. During
the rerun, the live line says "replaying, free". The code is
`resume_scan.py`; it imports no model module. Added in build B4a (owner,
2026-10-01: "continue where you left off at [variable]. If no previous run,
no need to mention anything").

**Fresh run.** A **whole run** that starts from scratch: the **saved run**
is set aside, and every find and fill is paid again. You type
`harmonization "<survey folder>" --fresh`, or you answer `start fresh` at
the resume prompt or the replay prompt of the **plan page**. Before
anything paid, the screen lists what it sets aside, per **agent** (the
approved cards, the saved finds, the saved fills and the lstatus attempts),
and the most requests of a first run. Only a typed yes moves it. The move
puts the folders `payloads`, `sections` and `variables` of
`Work/harmonization` in `Work/harmonization/archive/<YYYYMMDD-HHMMSS>/`.
Nothing is deleted. The request log, `benchmarks.json` and `plan.json`
stay. To undo it, move the folders back. With `--section <code>`, only the
saved work of that agent moves, and the list names the approved cards of
other agents that use its results: after its new approvals with other
results, they are **stale approvals** or unresolved. `--plan-only --fresh`
shows the list and moves nothing. The code is `fresh_run.py`. A fresh run
is not the **fresh checks** of harmonization-readiness. Added on 2026-10-02
(owner: "yes --fresh would be good.. put that in the pipeline").

**Held folder.** A variable folder below `Work/harmonization/variables` that
a **fresh run** cannot move, because a program has a file in it open (on
Windows, a held file blocks the move of its folder). The run asks Windows
which programs hold it (the Restart Manager), names them, and asks for a
typed yes to try again. After any other answer, or a second failure, the
folder stays in place. Only its **reuse files** move to the archive folder,
so the variable starts from scratch, and one flag line says so. The old
attempts stay in the folder, and the run does not use them. Nothing is
deleted. A held payload, a held section folder or a held
`benchmarks.json` still stops the move, and everything goes back. Added on
2026-10-20 (owner: "Yes do this").

**Reuse files.** The files that make a run reuse the saved work of one
variable: `current.json`, the `approval.json` and `skip.json` records below
`automatic/` of an automatic variable, and the saved extracts below
`questionnaire-extracts/` of lstatus. A **held folder** moves only these. If
one of them is held too, the fresh run stops and nothing moves. Added on
2026-10-20.

**Saved dataset profile.** The column profile of the assembled dataset that
the payload build keeps, in
`Work/harmonization/profile-cache/<sha256 of the dataset>.json`. It holds
the column names, the row count, the checks of the row key, and the column
facts and categories of the payload, never more values than the payload
holds. A later payload build of the same file uses it and does not read the
dataset again: the next agent of the same run, a rerun, and a **fresh run**,
because `--fresh` does not move the folder. A new sha256, another row key or
other profile code makes a new profile. A profile that does not load or
does not match its own hash is not used. Added on 2026-10-20 (owner: "Yes!
no need to redo it...").

**Agent.** One part of the **whole run** with its own payload, its own
find and one fill. There are 10: SUR (survey), DEM (demography), GEO
(geography), EDU (education), LS (labor status), JOB (main job), IND
(industry), OCC (occupation), WAGE (wage) and SEC (secondary activity, from
2026-11-12). The labor-status agent (LS)
runs on the normal path since 2026-10-05 (option B): one find and one fill
of minlaborage, lstatus and icls_v. With a document that is not a
codebook, its find is the questionnaire read, and code builds the find from
the extract (the **extract find**). With only codebooks or no document, its
find is the model find from the **column index**, as for every other agent
(codebooks only since 2026-10-07). Before option B, lstatus ran on
its own route path between the cards of `minlaborage` and `icls_v`.

**Second-job variable.** A variable of the agent Secondary activity (SEC):
`empstat_2`, `ocusec_2`, `whours_2`, `industry_orig_2`,
`industrycat_isic_2`, `industrycat10_2`, `occup_orig_2`, `occup_isco_2`,
`occup_2`, `wage_no_compen_2` and `unitwage_2`. It describes the second job
of an employed person in the last 7 days. Only a person with a second job
has a value. The table `schema_catalog.SECOND_JOB` holds the 11 names. Added
on 2026-11-12 (owner: "we'll do a find and fill for all the secondary
activity questions").

**Primary counterpart.** The variable of the primary job that a
**second-job variable** copies its rules from: the name with no `_2`, for
example `empstat` for `empstat_2`. The second-job variable has the same
strategies, operations, codes, checks and card. Its output schema is the
schema of the primary counterpart with the names changed. The second job
uses the `isic_version` and the `isco_version` of the primary job. Added on
2026-11-12 (owner: "Yes, the pairs are correct").

**Primary card.** The card of the **primary counterpart** of a
**second-job variable** in the same run, which code gives the fill of that
variable as its first payload (`primary_card` in the evidence). It holds
the state of the card (approved, draft or skipped), the sources, the
construction with the code mapping, the scope, the domain, the limitations,
the notes and the profile of each source column. A card with no proposal
gives `proposal` null, and the variable gets a normal fill. The **match
record** of the second-job variable has the primary variable as its
reference. The file `primary-card.json` beside the proposal names the
primary card and the hash of its logic. When the logic of the primary card
changes later, the second-job card gives a flag and does not keep its
approval in silence. Added on 2026-11-12 (owner: "we need to give it the
variable cards from the primary as a first step").

**Agent table.** The constant `schema_catalog.AGENTS`: the 10 **agents** in
run order, each with its variables in card order. Four marks go with it:
`CODE_BUILT` (the 8 SUR variables that code builds), `CODE_DERIVED`
(`isic_version` and `isco_version`), `CODE_COUNTED` (`hsize`, which code
counts from the approved `hhid`, from 2026-10-04) and `AUTOMATIC_AFTER` (each
parent with the **automatic variables** whose cards follow it). A check
(`check_agent_table`) makes sure that the agents, the **waiting list** and
the automatic variables equal the 62 coded variables and the 6 automatic
variables of the catalog, with no variable in two places. A drift stops the
run before any request.

**Card title.** The title box of each card of the **whole run** and the
**section run**: `<template name> (<agent>) <k>/<n> · <variable>`, for
example `Survey & ID (SUR) 9/14 · wave` or `Labour (LS) 2/3 · lstatus`. The
template name is the section title of the do-file template that holds the
**agent** (`schema_catalog.TEMPLATE_SECTIONS`). k is the place of the
variable in its agent, counted from 1, and n is the number of variables of
the agent. A card of several variables shows their places and names, for
example `Survey & ID (SUR) 7-8/14 · hhid, pid`. An **automatic variable**
has the agent of its parent and no k/n. The survey is not in the card
title; it is in the **survey box**. Added on 2026-10-02 (owner: "Ys the so
file trmplate names").

**Survey box.** The box `GLD HARMONIZATION · <survey>` that shows once,
before the first card of one harmonization command. A resumed run shows it
again before its first card. Added on 2026-10-02 (owner: "we just want that
at the very first").

**Waiting list.** The variables that wait for a later build. They get no
model call and no card, and the **summary line** names them. The list is
empty from 2026-10-04: build D2a put `hsize` in DEM and `nlfreason`,
`potential_lf` and `underemployment` in JOB (owner, 2026-10-04: "1 2 6 7...
I think pretty much they are all important"). The list of build B2 is gone
too: B2 builds its eight SUR variables and its four automatic variables.

**Summary line.** The last line of the **whole run**, also after a pause, a
Ctrl-C or a safe failure. It gives the approved, skipped, unresolved and
open counts, the **stale approvals** when there are some, the deferred
count, and the requests and tokens of the whole run. One counter serves
all agents, and a reused saved step counts 0 requests. The counts cover the
62 agent variables and the 6 **automatic variables**. A dim line below it
names the **waiting list** when it holds a variable (none from 2026-10-04).
After a **gateway error**, the stop
line of the error comes first and the summary line follows it (build B4a).

**Unresolved card.** The short card of a variable with no runnable result:
WHAT, SOURCE when a column is named, one LOGIC line with the reason, NOTES
with the missing evidence, a flag mark, and the keys `s` and `k` only. The
reasons: no source, the find failed, the fill failed, a **parent** with no
approval ("waits for lstatus"), the codes cannot be read, a construction
that the run cannot do yet (for example "needs a calculation outside the
closed operations (a later version of the app)"), an **operation** that
code builds only, a
date **operation** on a column that is no Stata date, a confirmed key of
prep that is not clear for `hhid` and `pid` (`keys_unclear`, which names the
problem), and an approved result that changed. Since 2026-10-27 an approved
result that changed gets a **changed-result copy** in place of this card,
and the card "the approved result changed" stays for a copy that the check
refuses and for a reopened card that does not pass the check of the run.
Since 2026-10-27 an agent that stops with an error gives each of its
variables with no card an unresolved card `fill_failed` with the type of
the error, and the run goes on. The counts keep unresolved
apart from skipped. Build B4a adds one reason: a fill that stopped before
it finished the variable ("not looked at" or "not finished", see **Not
looked at**). Since 2026-10-06 one more reason exists: the person stopped
the variable during the fill ("stopped by you during the fill", see
**Variable stop**).

**Changed-result copy.** The free copy of an approved proposal whose new
run gave another result, for example after a parent changed. `task.json`
has the origin `result_changed_copy` (a proposal that code built keeps
`code_built`) and a flag that NOTES shows, which starts "A new run of the
approved <variable> proposal gave another result". The card is a normal card,
and `a` approves the new result with no model call. Added 2026-10-27.

**Not looked at.** The reason on the **unresolved card** of a variable that
a **fill session** did not finish, because the fill stopped at its request
limit or after 3 requests with no progress. "not looked at" means that the
agent sent no proposal for the variable. "not finished" means that it sent
one that did not pass and had repairs left. The LOGIC line names the stop,
for example "not looked at: the fill reached its 10-request limit" (20
for the JOB fill since 2026-10-08), and
NOTES says "needed: A fill that reaches this variable ([s] on the card)."
The card origin is `fill_stopped`. The receipt status stays "failed", so a
rerun does not repeat the fill by itself; `s` on the card opens a **card
conversation**, in which the agent can send a proposal (build B4b).
Code still derives `industrycat10` and `occup` after this card when their
detailed variable and its version are approved. Added in build B4a (owner,
2026-10-01: "we need to know if the variable is missing because its not
looked at.").

**Check line.** The one line under the verdict of a card for each failed or
blocked check, with its reason, for example "type domain: Nonmissing results
checked against the variable contract." A group card names the member first. A review
finding gives no check line; it stays in checker.json. The check lines take
the place of the CHECKER block, which no card has from build B4b (owner,
2026-10-01: "Can we also remove the checker in the output? we dont need
that").

**Block rule.** The thin line between two blocks of a card, for example
between WHAT and SOURCE. It takes the place of the blank line before each
block but WHAT. The rows inside a block keep their blank lines. Build B4b,
item 23 (owner, 2026-10-01: "just line between WHAT SOURCE, etc...").
Since 2026-10-26 a blank line comes before the rule. Since 2026-11-04 a
blank line also comes after it, so the label has white space above it
(owner, 2026-11-04: "Need more white space in that card. Its all packed
text.").

**Code label source.** The question, codebook entry or sheet row that gives
the label of a stored code with no value label in the dataset. The proposal
puts it in `questions` and pairs the stored code with one of its options
through a matched binding `code_map`. It cites a page. Since 2026-10-20 it
needs no quote. A quote that it gives must be on the cited page or sheet, or
in the find or extract text of that page, or the card gets a **label flag**.
The card row shows the
label with its source, for example
`1 "no education" (DataLayout-Records1, sheet Records1-5)`. Build B4b, item
14. It is not the **Label gate** of prep.

**Recode label rule.** The check of a recode that maps an observed stored
code with no value label and no checked **code label source**. A column
whose profile is withheld is not checked. Build B4b, item 14 (owner,
2026-10-01: "How did it know that 1 is no education?"). Until 2026-10-17
the fill refused such a proposal with a repair message. Since 2026-10-17
the rule never refuses a proposal. Each fault becomes a **label flag**
(owner, 2026-10-17: "Please stop having so strict checks. Remove the
checks.").

**Label flag.** The NOTES line of a card that the **recode label rule**
writes, one line for each column. It lists every code and is never cut.
It says which codes have no value label and no cited source, and the GLD
code that the agent mapped each one to. It also says which codes take
their labels from a page where code did not find the quote. For example
(invented): `limit: Code 9 of q31 has no value label and no cited source.
The agent mapped it to 1 Paid employee.` The proposal keeps the flag as a
limitation, so the acceptance receipt, a restart and a copy for rebuilt
inputs keep it too. The card shows the file name of the document. The
flag never stops [a]. In a card revision that the person asked for, the
line starts with "Applied at your request." Since 2026-10-20 a code label
source with no quote gives no flag. The same path carries the flag of an
industry_orig proposal that makes code 0 a documented missing code with no
quoted document, for example (invented): `limit: Code 0 of ind_code is a
documented missing code, but no cited document quotes it.` Before
2026-10-20 the fill refused that proposal.

**Code - name rule.** The rule of subnatid1 since 2026-10-05. When the
source column has codes with names (value labels, or the code labels of a
document), the value is "<code> - <name>", for example "1 - Western". The
agent chooses the source column and the construction, and code writes the
text (`code_name.py`). In a recode of such a column, code writes the target
of each row from the stored code and its label, after every other check of
the fill. A code with more leading zeros from the agent or the label sets
the width of every code, and code never removes a zero. A recode that
groups two or more codes in one row, a row that maps a code to another code
and a code with no name do not change. A copy of a column with a value
label for every observed code drops the names, so the fill refuses it with a
repair that names the rule. Owner, 2026-10-05, on the rule "code - name":
"ok add it in the next things to do".

**Last-request notice.** The one line that the runtime adds for the model to
the last allowed request of a fill (or, before 2026-10-05, of the lstatus
session), when a
variable still has no proposal: "This is the last request of this fill.
Submit a proposal now for every variable that has none, unresolved with its
reason if you must." The person does not see it. The **request log** line
of that request records `"last_request_notice": true`, and the card of a
proposal from that request shows "submitted on the last allowed request of
the fill" as its first NOTES line. Build B4b, item 28.

**Card conversation.** The talk with the agent of a variable that `s` opens
on a model card: the variable card, or the unresolved card of a model
proposal or of the reasons no_source, find_failed, fill_failed,
fill_stopped, cannot_run and result_changed. The agent gets the card's
facts, the proposal, the evidence of the fill and its tools. It answers a
question in text. When the person asks for a change, it sends a revised
proposal through the normal checks, and the new card comes back with its
keys. An empty line ends the talk, and the key row of the card comes back.
Each message allows 10 requests and stops after 3 requests with no
progress; every request is paid and counted. The agent gets no
**last-request notice**. The new attempt names the card attempt in
`conversation_of`, and no retry.json is written. The local-failure card,
the "waits for" cards, a card whose **parent** has no approval and the cards
that code rules decide keep the note of `s`. Since 2026-10-04 (the lstatus
fix) the lstatus card opens the talk too, with the saved questionnaire
extract and the labor-status rules (since 2026-10-05, option B: the LS
payload, the LS find and the **column index**; before, the LAB payload), and a revised lstatus
proposal gets no automatic revision. On the lstatus card that waits for a
parent, `s` opens the talk with the wait. The
code is `card_conversation.py`. Build B4b, item 13 (owner, 2026-10-01: "lets
just do A... then that convesatoin agent can also revise the proposal").
Since 2026-10-02 the question is cyan, and the reply comes under the dim
label "agent": a markdown panel on the styled screen, as in the readiness
and prep chats, and the bar "│ " before each line on the plain screen.
Since 2026-10-08 every message offers the search and read tools, the
comparison tools and, when another GLD year is in reach, the tool of an
**earlier year**, and the agent decides by the meaning of the message
whether to use them; code reads no word of the message (owner: "please no
word triggers..."). Before, only a **look-up request** offered the search
and read tools. An Escape while the agent works is a **cut message**. The
card of a revised proposal shows "set by you in the conversation: " and the
message in NOTES. Since 2026-10-07 a conversation has a **question mode**,
a small first message with no fill evidence, and a **change mode**, the
full context. Since 2026-10-08 every talk starts in question mode, and the
agent makes a **change request** when the message asks for a change.
Since 2026-10-27 the talk is one session with no modes: the first message
holds the full context, and the agent reads, answers and changes the card
in the same turn, with a **status line** for each step. A message has no
length limit, and the agent can submit and repair as often as it needs
inside the 10 requests of the message. On an unresolved card the talk
starts with a **resolve turn** (owner, 2026-10-26: "Yes please").
CHANGED (2026-11-12): the chat box opens first on an unresolved card too,
and the **resolve turn** starts only when the person sends that first box
empty.

**Status line.** One dim line under the label "agent" for each step of the
agent in a **card conversation**, for example "Reading Labor Form.pdf, page
1" or "Running a cross-tab of Region by Urban_Rural" (2026-10-27). It names
columns, documents and pages only, never a value. When the agent writes its
own short line before its tool calls, that line shows in place of the lines
of code. A status line goes to no file.

**Resolve turn.** The first turn of a **card conversation** on an
unresolved card (2026-10-27), with no typed message. CHANGED (2026-11-12):
`s` opens the chat box first, and the turn starts when the person presses
Enter in the empty first box. Before, it started at `s` with no chat box,
so the person could not ask a question first (owner, 2026-11-12: "it just
auto-prompts for me"). A typed message in the first box is a normal first
message, and no resolve turn runs. In a resolve turn, the first message to
the agent holds `resolve`, the issues that the card shows, in place of the
message of the person. The agent settles each issue and submits a
proposal that runs, or says in one line why no source measures the
concept. The turn has no person, so no part of its proposal can be a
**person-directed part**.

**Person-directed part.** A part of a proposal that a message of the
person directed: a mapping row, a route, a binding, a question record or
the whole construction (2026-10-27). The agent marks it with an evidence
item of kind `person_instruction`, with the reference "message n", and code
writes the reference as "card talk of <date>, message n", or "note of
<date>" for the note of a fill. Code checks the structure only: a session
with no person (a fill with no note, a **resolve turn**) cannot mark a
part, and n must be a message of the talk. Code reads no word of the
message. A binding is directed when the question record that it binds is
directed. CHANGED (2026-10-27, the card agent marks): the checks skip such
a part, and only a value of the wrong type for the do-file stops it. The
card shows "set by you" in LOGIC for it, with no flag and no count.
CHANGED (2026-10-27, do-file notes): the do-file gets no line for such a
part. The term "Reviewer note" is gone with the line "Coded by the
reviewer". Owner, 2026-10-27: "Not say or log that it was done by me."

**Override.** The yes of the person to the **override question** for one
change in a **card conversation** (2026-11-04). Since release 25, a
**directed change** gets an override with no question, and its record has
the answer "directed". Code adds one limitation to
the proposal for each rule that the person overrode. Every later check
reads it and allows the strategy of the change. These checks are the checks
after the run, the template, the later fills and the export. The card shows
the limitation in NOTES as "override: <note>". The do-file writes the note
as a "* Note:" line with no name of a person. Only code writes such a
limitation. An override covers only the rule that the person answered. The
answer goes to `override.json` of the new attempt, and `acceptance.json`
lists each override. A later message on the same card keeps the override
only for the same strategy and the same value of the **person-directed
part**. Before release 25, a new rule on the same value got a new
question. Since release 25, a **directed change** gets no question. A fill
and a second look never keep an override with no question. Owner, 2026-11-03:
"if you say yes, then it will continue giving the proposal based on what
you said to the agent."

**Override question.** The question that the card asked when a contract
rule stopped a change that the person directed in a **card conversation**
(2026-11-04). Since release 25, the card asks no such question. It applies
the **directed change** with the flag "override:", a "* Note:" line in the
do-file and an override record. The text was "Do you want to override this
rule? We do not recommend it. [y/N]". Code asked it, never the agent. The
card first named each rule in plain words. One question covered all the
rules of one change. Only two kinds of rule take an **override**. The first
is the list of the strategies in the contract of the variable. The second
is a contract rule that asks for one strategy in a case. An example is the
crosswalk rule of industrycat_isic and occup_isco when the crosswalk is
available. A stop that the program cannot pass got no question. Such a
stop is a value that Stata cannot write, a copy of a column of another
kind, or a form that the card cannot run. y or yes was yes; n, no or Enter
was no; other text got one more ask. A no kept the rule for the rest of
the message.

**Patch of the card proposal.** A small change that the agent of a **card
conversation** sends in place of a whole proposal (2026-11-12). It lists
only the parts that change, as JSON Patch operations, and it names revision
0, the proposal of the card. Code applies it to a copy and runs every check
of a whole proposal. If a check refuses it, the card keeps its proposal. A
patch that names another revision, except the draft that waits for a
repair, is refused, and nothing changes.

**Do-file note.** A caveat that the person asks for in the **card
conversation**, in any words, for the block of one variable in the do-file
(2026-10-27). The agent writes it with the person's meaning and close to
the person's words, with the tool `set_do_file_notes`. The talk saves the
notes of the variable in `do-file-notes.json` of the variable folder, and
it confirms each change in one line. The card shows each note in NOTES as
"do-file note: <note>". The export writes each one as the comment line
"* Note: <note>": after the open tag of an approved block, and after the
placeholder line of a variable that is set to missing, skipped or has no
approval. The line folds at 80 columns, the text is made safe for Stata,
and no text is cut. A note names no person. The file is outside the
attempts, so a new attempt and a reopened card keep the notes. A saved
block never changes: the export pins the notes file, so a note that
changes after an export fails the replay. A limitation of a proposal (a
**judgment call**) gets the same "Note:" line in the block, before the
code, with no words "Applied at your request.". Owner, 2026-10-27: "Let's
say we have a missing variable. I want to add it a caveat in the do file
as a note." CHANGED (2026-10-27, do-file notes, check round 1): a decision
(an approval, a skip, a decision to set to missing) keeps the notes that
the card showed, in the key `do_file_notes` of its record, and the export
writes the notes of the decision. The notes file gives the notes only to a
variable with no decision. So a note that changes after a decision reaches
the block only with a new decision. The end of input on a reopened card
gives back the notes of the decision of before. report.md lists a variable
whose notes file differs from its decision.

**Best-source rule.** The rule of the fill and of the **card
conversation** for a variable whose only source differs from the GLD
definition (2026-10-27): code the variable from that source, and write the
difference as a limitation, which the card shows as a flag. A variable
stays missing only when no source in the data or the documents measures
the concept. Each contract holds the rule as the requirement `best_source`
with the heading User decision, and a User decision of the contract comes
first. Owner, 2026-10-26: "Let's just have a flag saying that includes
bonuses in the proposal rather than having no proposal at all."

**Judgment call.** A choice of an agent that departs from a GLD rule or a
line of the knowledge page (2026-10-27). The agent writes it as one
limitation: its choice, the rule that it departs from and the reason. The
card shows it as a flag.

**Look-up request.** Until 2026-10-08, a message of a **card
conversation** that held a look-up word (look up, search, questionnaire,
codebook, page or document). Only such a message offered
`search_questionnaire`, `read_questionnaire_pages` and
`read_questionnaire_file`. Since 2026-10-08 code reads no such word: every
message offers the tools, and the agent reads a document only when the
answer needs it (owner: "Agree let th emodel judge by meaning not word
rules. please no word triggers..."). A direct instruction ("set wave to
quarter") still gives the revised proposal in one request of the change
session, and the person's message counts as the questionnaire evidence of
that proposal (`person_basis`). Owner, 2026-10-02: "it should just do what
i told it to do".

**Cut message.** A message of a **card conversation** that the Escape
key stopped while the agent worked. The help line of the conversation
says "Esc stops this message." The conversation goes back to its state
before that message: the runner rewinds its chain, and the submission
state of the card comes back. The screen says "Stopped. That message was
not answered. The gateway may still bill the request that was cut." and
asks again. Each cut request gets a request-log row with the status
`interrupted`. A reply that comes after the cut is discarded and changes
nothing. When the next message comes before the cut request ends, the
screen says "The stopped request still runs. This message waits until it
ends." Ctrl-C stops the run while the agent works, and the completed
work is kept (on Windows, Ctrl-C copies text, and Ctrl-Break stops the
run). Since 2026-10-02 (owner: "can we not use control C to stop one
message can we use escape?"); before, a Ctrl-C cut the message, and a
second Ctrl-C within 2 seconds stopped the run. At the question, the
message is typed in the **chat box**, where Ctrl+C clears the draft (since
2026-10-22). During a **fill session**, Escape is a **variable stop**
instead.

**Variable stop.** The stop of one variable with the Escape key while the
paid fill of an agent runs. The fill has one slot for each variable of its
batch. With two or more open
variables, one line numbers them ("Stop which variable? 1 age  2 male
(Enter goes back): "), and the person types the number. With one open
variable, only a typed yes stops it. Enter alone goes back, and nothing
stops. The slot of the stopped variable closes: it refuses a later
submission or repair, the next tool reply tells the model, and the other
variables go on. A request in flight ends, and its request-log row stays.
A stop starts no request. The line "<variable> stopped. The other variables
go on." follows, and the fill line counts "1 stopped by you". The variable
gets an **unresolved card** with the origin `person_stopped`: its LOGIC
line is "stopped by you during the fill", [s] opens the **card
conversation** (billable), and [k] skips. Before release 25, [s] asked for
a note and ran one small fill. Its receipt has the status "failed"
and "stopped_by": "person", also after a Ctrl-C, so a rerun never fills it
again by itself. A rerun treats that card with no decision as a skipped
card: no card shows, and the counts give it as unresolved. Ctrl-C
(Ctrl-Break on Windows) still stops the whole run. Escape in a **card
conversation** is still a **cut message**. The find has no slot for each
variable, so Escape does nothing there. Since 2026-10-06 (owner: "Yes,
create a key to stop one variable").

**Question mode.** The small form of a **card conversation**
(2026-10-07; owner, 2026-10-06: "yes, we need to fix that [s] code"). The
first message holds the card facts, the column names of the assembled
dataset (one list), the document list and the person's message. The prompt
is the short `prompts/card-question.md`. The tools are the data tools, the
search and read tools, the comparison tools, `write_readme` and
`request_change`, and `earlier_harmonization` when an **earlier year** is
in reach. Question mode holds no output schema, no contract and no fill
evidence, so it cannot change the proposal. Since 2026-10-08 every talk
starts in question mode, and code reads no word of the message to pick the
mode (owner: "please no word triggers..."). Before, code picked the mode
from the words of the message (a change verb such as set or use opened
change mode). Since 2026-10-27 question mode is gone, with
`prompts/card-question.md`: the **card conversation** is one session.

**Change mode.** The full form of a **card conversation**, for a message
that asks to change the proposal, for example "set code 9 to missing" or
"use s1q4" (2026-10-07). Since 2026-10-08 it starts only after a **change
request** of the agent in **question mode**. The first message holds the full context of the
fill, as before: the payload, the output schemas, the contracts, the
evidence, the card facts and the message, and the earlier messages of a
**question mode** session when one came first. A change session stays in
change mode until the talk ends. Since 2026-10-27 every talk has this full
context from its first message, because the **card conversation** is one
session with no modes.

**Change request.** The call `request_change` of the agent in **question
mode**: the message asks to change the proposal, and the session cannot
(2026-10-07). The screen shows one dim line, "The message asks for a change:
the agent now works with the full card.", and the same message goes into a
**change mode** session at once (CHANGED 2026-10-08: no typed yes and no
token estimate; owner: "just send it!!!"). Since 2026-10-27 the change
request is gone: the one session of the talk changes the card itself.

**Waiting card.** The **unresolved card** of a variable whose **parent**
has no approved result, for example "waits for lstatus". Since 2026-10-20,
`s` on a waiting card of a variable that an agent fills opens the **card
conversation** in **question mode** with the wait: the first message holds
`waits_for`, the parents and the route to the card of each parent (stop
with Ctrl+Break, run the section of the parent, approve it, run again). The
agent answers questions and explains the wait. A **change request** gets
one plain line, "<variable> waits for <names>. The card does not change
until it has an approved result.", and the card does not change. When every
parent is approved now, the talk is the normal talk. On a waiting card of a
variable that code makes (a version, `hsize`, or `industrycat10` and
`occup` after their approved detailed variable), `s` showed one line and
made no request. Since release 25, `s` there opens the talk with the wait
too. Owner, 2026-10-20: "Yes do this". Since
2026-10-27 the talk on a waiting card can change the card: the first
message keeps the wait, the submit runs, and the check of the parent
decides. The plain line of a change request is gone.

**Billable key.** The mark "(billable)" after `[s] spawn agent` on a card.
From 2026-10-20 it showed only when `s` could make a model call: a **card
conversation**, or a note that led to a fill. A note that only ran code
again, or that gave the **waiting card** again, made no call, so its key
had no mark. Since release 25, `s` opens the talk on every card. Every talk
is billable, so its key has the mark.

**Column names.** The one list of every column name of the assembled
dataset in the first message of a fill and of **question mode**
(2026-10-07). Before, every tool with a column argument listed the names as
its allowed values, up to 9 times in one request. Now a column argument is a
string with a short description, and the tool refuses a name that is not a
column (owner, 2026-10-06: "no thats fine... we need descriptions"). The LS
fill gets no second list, because its evidence holds the **column index**.

**Short text table.** The NUMBERS rows of a text result with at most 12
distinct values, each of at most 30 characters (for example `wave`): one
row for each value with its count and share, as a categorical variable
has. A text result with more values, or with a longer value, keeps the
counts only ("distinct values", "with a value"), because it can hold free
text. Owner, 2026-10-02: "For wave it should tabulate it not do this".

**Domain flag.** The NUMBERS line of a card for the values of a result that
are outside the GLD domain of the contract, with their count and never a
value, for example "outside the GLD range (0 to 200): 1 person". The check
`type_domain` gives these values 'review', so the card keeps `[a]`. One line
for each kind: outside the range, outside the codes, not a whole number,
outside the text format. Only a **type fault** fails. Owner, 2026-10-02:
"It should just show me the numbers rather than deny the coding proposal."

**Type fault.** A result value of another storage kind than the contract
value: text in a number, a number in a text, True or False, or a number
that is not finite. The output column cannot store it, so `type_domain`
fails it and the card has no `[a]`.

**Age cap.** The maximum of the age contract, 200 since 2026-10-02 (owner:
"Dont restrict the age!! Use 200 as the age cap"). The official GLD manual
rejects ages above 120. The checks and the card bands read the cap from
the contract. An age above the cap or below 0 is a **domain flag**.

**Plausibility check.** A group check of one variable for values that a
column can store but a person should look at: a household size below 1, a
bound or a wage or a weight below 0, weekly hours below 0 or at 168 or more,
and the job-count bounds of the deferred `njobs`. Since 2026-10-02 each one
is a review with its count, never a fail, so the card keeps `[a]` and shows
the count with a flag mark (owner: "It should just show me the numbers
rather than deny the coding proposal."). The list is
`specialized_checks.PLAUSIBILITY_CHECKS`. A value that is not a number is a
**type fault** and still fails.

**Universe flag.** The NUMBERS line of a card for the people outside the
universe of the proposal who have a value in the result, for example "12
people outside the universe have a value". The check `universe` gives them
'review' since 2026-10-02. Before, it failed the card.

**Submission receipt.** The fingerprints that the runtime gives the checker
after it validated a proposal at the submit step: the SHA-256 of the
proposal and of the sorted column names (`submission_receipt` in the
checker context). While both still match, the checker writes one line, "The
proposal is well formed", in place of a second validation and of the lines
`sources` and `row_stability`. A proposal that changed after the receipt,
for example a hand-edited file, gets the full validation again. Added on
2026-10-02 (the lighter checks).

**Outside executor.** An executor of a proposal that is not the trusted
in-process executor of the run. Nothing else proves its result, so the
checker computes the result a second time and compares it row by row (the
mapping replay, with the `route_states` counts of a labor-status result). A
wrong value from it fails the mapping check. `proposal_runtime.run_submission`
sets the checker context key `outside_executor` from its argument
`defensive_copy_before`, which is True by default. The run (`section_run.py`,
and `lstatus_pilot.py` before 2026-10-05) passes False, so its cards get no mapping replay. The
runtime always sets the key itself, so a caller cannot turn the replay off
through the context. Added on 2026-10-02 (the lighter checks).

**Recode table.** The LOGIC rows of a recode: every observed stored code of
the source column, with its rows from the categorical profile, its label and
its target (a GLD value, "keep the source code" or missing). A code that
goes to missing has its own row. The line "otherwise" shows only when the
profile does not list the codes of the column (a withheld column), because
only then can the data hold a code that the table does not list. Owner,
2026-10-02: "all the source variable categories should be shown and mapped
to missing rather than hiding them in 'otherwise'". The short classification
card of industry and occupation keeps its own form.

**Parent (of a variable).** A variable whose approved result another
variable needs: an input of a **fixed template line**, a GLD column that a
check reads, or the partner of a version constant. The table is
`schema_catalog.NEEDS`; for example `lstatus` needs `age` and
`minlaborage`, and every job variable needs `lstatus`. A parent always
comes earlier in run order. When a parent is skipped or unresolved, the
variable gets an **unresolved card** from code, with no model call. `s` on
that card gives the same card again while the parent has no approval. It
asks for the note and opens no **card conversation** (build B4b).

**Approved column.** The result column of an approved variable, kept in
memory for the rest of the run. Until 2026-11-12 no row value went to disk.
Since then, the approval also writes the column to its **values file**, for
the export only. A later payload
lists the approval identity, so a proposal can use the result, for example
the scope "lstatus = 1" of a job variable; the runtime fills the pin of the
result. The executor and the checker of a later card get the approved
columns of its **parents**. On a rerun, each approved proposal runs again
for free, and its result revision must equal the one of approval.json. A
different revision gives an **unresolved card** ("the approved result
changed"), and the variables that need it wait. The code is
`approved_columns.py`. Since 2026-10-26 the **whole run** builds a later
payload before the cards of the earlier agents, so the payload lists an
open earlier variable as a **deferred dependency**. The card
still reads the approved column of the moment it shows.

**Values file.** The file `Work/harmonization/approved-values/<variable>.jsonl`
with the values of one **approved column** (added 2026-11-12). Before, the
export computed every approved result again, two times, and that was most
of its time on a large survey. The owner chose on 2026-11-12 that the
approval saves the values in the Work folder, and that the export loads
them. The file stays on the computer, next to `assembled.dta`, which holds
all the raw data already. It never goes to a model, to a log upload or to
the mailbox results. The approval of a variable writes the file, and a new
approval of the variable replaces it. `hsize` and `relationharm` get their
file at the first export, because their result also depends on the time
parts of a **rotation panel**. The export uses a values file only when
five things hold. The file loads. It belongs to the current approved
attempt, with the same `assembled.dta` and the same payload. Each approved
input has the result that the approval used. The code that computes results
did not change. The values give the result revision of the approval. In
every other case the export computes the variable again, as before, and
then writes the file. The do-file, `report.md`, `export.json` and the Stata
check do not change. The code is `approved_values.py`. No model tool
returns the content of a values file (see **Row values guard**). A skip or
"set to missing" of the variable removes its file, and a fresh run moves
the files of the variables that it sets aside to its archive folder.

**Row values guard.** The one rule that tells the model tools that a file
holds row values (added 2026-11-12): `holds_row_values` in
`Codes/readiness/row_values_guard.py`. Today it knows the **values file**:
a file below a folder `approved-values`, and a file whose first line is the
record of a values file, whatever its name. A tool that asks the rule
returns no content of such a file. It says that the file holds approved
values. `inspect_file` also gives the size and the checksum, and
`list_files` still shows the name. A later file that holds row values gets
its rule in this module, and every tool that asks the module then guards it
too.

**Set to missing.** The decision of the key [m] on a card: the person
decides that the variable is missing in this survey. The attempt keeps the
record `missing.json` with the reason "set to missing by the reviewer", the
row count and the identity of a result where every row is blank. The
decision is final, as an approval is: the counts, the resume and the card
log treat it as decided. The review question at the end of the run can
replace it with a new decision, as it can replace an approval. The run keeps the blank column as an **approved
column**, so a later card that reads the variable runs with it. The
do-file writes the variable as missing, in the placeholder form of a
variable with no approval. Added on 2026-10-26 (owner: "a s k c and m for
missing"). CHANGED (2026-10-27, do-file notes): the placeholder line says
"* Export placeholder: set to missing." and names no person. The saved
reason keeps its words, so the decision files of before still export. The
**do-file notes** of the variable follow the placeholder line.

**Stale approval.** An approval whose result used an earlier result of a
**parent**. result.json records the revision of each **approved column**
that the result used (`approved_inputs`). When a later run has another
approval of that parent, the approval is stale. The **summary line**
counts it as "(N stale)" after the approved count, and the run does not
reopen it. Since 2026-10-27 the export keeps a stale approval when its
replay gives the approved result, and report.md lists it under "Stale
approvals" with the inputs that changed.

**Fixed template line.** A line of the GLD template block after the slot of
a variable, for example `replace empstat = . if lstatus != 1`. The Python
executor applies the same line with the **approved columns**, so Python and
Stata give the same rows. A line whose input has no approval stays
pending, and the values do not change.

**lstatus group.** The GLD universe of a labor variable: the employed
(lstatus = 1), the unemployed (lstatus = 2) or the people outside the
labor force (lstatus = 3). One table (`checker_layer.LSTATUS_GROUP_TABLE`)
takes the members from the three universe checks. The employed group
(`employed_universe`) holds empstat, ocusec, contract, underemployment,
firmsize_l, firmsize_u, whours, wage_no_compen, unitwage, industry_orig,
industrycat_isic, industrycat10, occup_orig, occup_isco and occup. The
unemployed group (`unemployment_duration_universe`) holds unempldur_l and
unempldur_u. The group outside the labor force (`labor_status_universe`)
holds potential_lf and nlfreason. lstatus, minlaborage and the deferred
variables have no group. The **group rule** blanks a value outside the
group: `replace X = . if lstatus != k` (`""` for a text). Most template
blocks have this line. From 2026-10-09 the slot of industry_orig,
occup_orig and unitwage, whose blocks have no such line, ends with it, and
Python applies the same rule. The card names the group as its universe
(the **template universe** below), and it flags the people outside the
group whose value the proposal gave before the rule blanked it. Owner,
2026-10-09: "It should just be everyone in lstatus = 1".

**Template universe.** The group of people that the fixed template line
"lstatus != k" of a variable keeps, for example `replace potential_lf = .
if lstatus != 3`. For potential_lf and nlfreason it is the people outside
the labor force (lstatus = 3). For unempldur_l and unempldur_u it is the
unemployed (lstatus = 2). For the job variables with `if lstatus != 1`
(empstat, ocusec, contract, underemployment, firmsize_l, firmsize_u,
whours, wage_no_compen, industrycat_isic, industrycat10, occup_isco and
occup) it is the employed (lstatus = 1). From 2026-10-09 it is the
**lstatus group** of every labor variable, also of industry_orig,
occup_orig and unitwage, whose blocks have no such line. From 2026-10-08
the route card of such a variable takes its universe from this group when
the run has the approved `lstatus`: the universe line says "outside the
labor force (lstatus = 3)" or "employed (lstatus = 1)", the people asked are the
people of the group, and the other people count with "not asked". A
narrower scope of the proposal follows the group words. Before the
approval of `lstatus`, the card says "universe pending: lstatus not
approved yet". result.json keeps the line and the count of the people
outside the group as `template_universe`. Owner, 2026-10-08: "the
universe for potential_lf and nlfreason should be the out of labor
force". From the check round 1 of 2026-10-08, a card with no routes (a
recode, a copy or an operation) takes the same universe. Its pending line
goes into NUMBERS, under the universe line. From 2026-10-09 the record
also holds `answered`: the people outside the group whose value the
proposal gave before the group rule blanked it.

**Labor-age rule.** The GLD rule that `lstatus` is missing when `age` is
below `minlaborage` or blank. After `age` and `minlaborage` are approved,
the run applies it to `lstatus` in Python and in the Stata block, and the
`lstatus` approval is then complete. A saved `lstatus` result with the rule
pending gets a free copy that runs with the rule. Before both approvals,
`lstatus` waits for them, and no paid session runs.

**Education-age rule.** The GLD rule that the education variables
(`school`, `literacy`, `educy`, `educat7`, `educat5`, `educat4`,
`educat_orig` and `educat_isced`) are missing when `age` is below
`ed_mod_age` and `age` is not blank. The template applies it in its
section "Correction min age". After `age` and `ed_mod_age` are approved,
the run applies it in Python too: a person with an approved age below the
approved `ed_mod_age` is outside the universe of the card, and a text
variable gets a blank. A person with a blank age keeps the value. Before
both approvals the rule is pending: the card has a flag, the counts take
everyone, and the card does not wait. A saved education result without
the rule gets a free copy that runs with the rule. Unlike the
**labor-age rule**, the rule keeps a person with a blank age.

**ICLS rule.** The rule of build B4b for `icls_v` (owner, 2026-10-01: "lets
use ICLS-13 by default"). icls_v is "ICLS-13" by default. It is "ICLS-19"
when the questionnaire has questions that exclude the people who produce
only for their own consumption from employment. When the questionnaire
only identifies own-use producers but still counts them as employed,
icls_v stays "ICLS-13". The agent cites the questions that decide it. No
check holds the value to the rule.

**Own-use rule.** The rule of the `lstatus` page for the production of
goods (owner, 2026-10-08: "if farm production or subsistence farming or
whatever is mostly for own use but some for sale, that should not be
included in the employed"). Under ICLS-19, an employment route from
agricultural, fishing, livestock or other goods production requires that
the production is mainly for sale or exchange. Production mainly for own
final use is own-use production work, also when some or part of it is
sold, and it is not employment. Each answer of the questionnaire maps by
its main intention. The contract of `lstatus` holds the rule, and no code
check holds a route to it.

**Operation.** One construction of the closed set of build B2 that code
runs in Python and in Stata: `date_year`, `date_month`, `pad_two_digit`,
`concatenate_padded`, `isic_broad_group` and `isco_major_group`. Build B3
adds `pad_full` (the **full-detail rule**). Build B4b adds
`divide_by_periods` (weight = source / k, the **weight rule**) and
`band_midpoint` (wage_no_compen from earnings bands: the midpoint of each
closed band, the lower bound of the open top band, and 0 for a non-paid
worker). The model only picks an operation and fills its fields; it never
writes code. Each operation has a strategy that the policy of the variable
already allows, and the policy lists the operations of the variable
(`operations`). The model may pick `date_year`, `date_month`,
`pad_two_digit`, `pad_full`, `divide_by_periods` and `band_midpoint`. The
other three are built by code only, so the fill does not show them, and a
model proposal that uses one gets an **unresolved card**. A model operation
may read an approved GLD column (`schema_catalog.OPERATION_INPUTS`):
`band_midpoint` reads the approved `empstat`, so a skipped `empstat` gives
the card "waits for empstat". The proposal may list `empstat` in
`dependencies` or leave it out. Code removes it when no condition names it,
so both forms give the same saved proposal (B4b simulation fix F1,
2026-10-01). The arithmetic build (2026-10-08) adds `arithmetic` for
whours, unempldur_l, unempldur_u and wage_no_compen, and the model may pick
it (the **arithmetic** operation). A calculation with an expression is no
operation, and build D runs it. Build D2b adds `crosswalk` for
`industrycat_isic` and `occup_isco` (the **crosswalk step**), and the model
may pick it too. The minimum ages build (2026-10-05) adds `data_minimum`
for `minlaborage` and `ed_mod_age` (the **value from the data**). It is
built by code only, and it reads the approved `age`.

**Arithmetic.** The operation of the closed set that computes a number
from number columns with a **formula** (2026-10-08, owner: "We should
expouse artihmetic operations for the variables involving numbers"). It is
for whours, unempldur_l, unempldur_u and wage_no_compen. age gets nothing,
because the owner said "age should just be integer". The model writes the
formula, and code runs it in Python and in Stata. A declared missing code
of a formula column gives a blank result. A row with every formula column
blank stays blank. A division by 0 gives a blank. A result above the
largest Stata number (`c(maxdouble)`) stays blank, and the card flags it. A
large negative result stays a value, as in Stata. The output schemas of the
four lost the old calculation form with an expression; age keeps it.

**Formula.** The tree of the operation **arithmetic**. It has ten node
forms, as the owner chose them ("Ten parts"):
- column: the value of one number column (`source_id`, `unit`, `if_blank`).
  The unit holds no bracket.
- number: a fixed number, at most 1e15 in size.
- add: the sum of 2 or more terms, from left to right.
- subtract: the first term minus the second term.
- multiply: the product of 2 or more terms, from left to right.
- divide: the first term divided by the second term. A division by 0 gives
  a blank.
- minimum: the smallest of 2 or more terms. A blank term gives a blank.
- maximum: the largest of 2 or more terms. A blank term gives a blank.
- round: the term rounded to the nearest multiple of `to` (above 0, at
  most 1e15); a half rounds up, as Stata's `round(x, to)` does.
- floor: the term rounded down to a whole number.

A formula has no cap on its terms or levels. Code refuses a formula whose
Stata line passes the limits that Stata itself sets: a cost of 2,400 for one
expression, 300 distinct numbers in one expression and 250 arguments of one
function (tests on Stata 19.0 MP, 2026-10-27). The transport limits a
proposal to 100 JSON levels. Code also refuses a formula with
no column or no operator, a column that is not a `raw_answer` source, one
column with two units or two blank rules, the number 0 as a term of
multiply, and the number 0 as a divisor. Code computes left to right, one
step at a time, as Stata does. The card shows the formula in words, for
example `12 x s5q2 (years) + s5q3 (months)`. Every argument of minimum,
maximum, round and floor has brackets, for example "the smaller of (a (u))
and (b (u) + c (u))", so two formulas with different values never show the
same words.

**Blank rule.** The rule of one column of a **formula**: `zero` (a blank
answer counts as 0, because it means none of that part) or `blank` (a
blank answer gives a blank result). The model picks it by meaning. It
covers a blank answer only: a declared missing code always gives a blank
result (owner, 2026-10-08: "Per column, codes blank"). An extended missing
value (.a to .z) reads as a blank, so `zero` counts it as 0. The card
counts the people whose blank answer counted as 0, for each `zero` column.

**Weight rule.** The rule of build B4b for `weight` and `weight_q` (owner,
2026-10-01: "compare the sums with the population of the weight's
universe; within 10% is close"). Code compares the sums of a source weight
column with the WDI total population and the WDI population aged 15 and
over. A sum is close when it differs by at most 10% of the population. The
verdict is "annual" when the whole-file sum is close (weight is a copy of
the source, and weight_q stays missing), "period" when the file has two or
more periods and each period sum is close (weight_q is a copy, and weight
is the source divided by k, the number of periods, with the operation
`divide_by_periods`), "other" when both kinds or no kind hold (the agent
reasons, and the card shows the ratios), and "no_population" with no
population. The check `weight_rule` holds the proposal to the verdict.
Since 2026-10-03, a population that WDI does not give comes from ILOSTAT
(UN estimates) when ILOSTAT has it (see **ILOSTAT population**).

**Benchmark fetch question.** The free question that the harmonization run
asks before the first paid step when `Work/harmonization/benchmarks.json` is
missing or holds no WDI total population (2026-10-02). A yes runs the
benchmark fetch. A no, no answer and a failed fetch each print one line, and
the run goes on; the weight card then says that the population is missing.
The plan page row "benchmark fetch" is done only when the file holds the
population. Since 2026-10-03 the question also comes when the last fetch had
a request that gave no answer (a "no value" answer and an API refusal do not
count), and `--fresh` of the whole run moves benchmarks.json into the
archive, so the fresh run asks it. Since 2026-10-03 a total population from
ILOSTAT (UN estimates) also counts as the population. Since 2026-10-04 the
question also comes when benchmarks.json holds no **stored series** (a file
from before 2026-10-04), and a yes also fetches them.

**ILOSTAT population.** The population that the benchmark fetch takes from
ILOSTAT when WDI gives none (2026-10-03, owner: "Yes. take it from
ILOSTAT"). The population aged 15 and over is the ILOSTAT series
POP_2WAP_SEX_AGE_NB_A (both sexes, age 15+). The total population is that
value plus the children aged 0 to 14 of CLD_2POP_SEX_AGE_NB_A, of one common
year. Both series are UN estimates in thousands, so the fetch multiplies them
by 1,000. The year fallback applies. A WDI value is never replaced.
benchmarks.json names the source and the year of each population, and the
weight card shows them, for example "population of 2003, ILOSTAT (UN
estimates)".

**Year fallback.** The rule that picks the year of a benchmark value
(2026-10-02). The value of the survey year comes first. Without it, the
value of the nearest year with a value comes next, before or after the
survey year, at most 5 years away; on a tie, the earlier year. One request
asks for the whole range of years. A value more than 5 years away is not
used. The card names the source, the year and the gap, for example "WDI
2021, 3 years before the survey".

**Benchmark lookup.** One call of the agent tool `lookup_benchmark`: one
published value of a WDI indicator or an ILOSTAT series for the country of
the survey, with the year fallback, then another series of a short fixed list
that measures the same thing (for example the ILOSTAT unemployment rate for
the WDI one). The tool is offered in every run; since 2026-10-03 the run
asks no lookup question. Each variable has 3 lookups in a session. Every answer, a missing
one included, is kept in `benchmarks.json`, so a repeat makes no web call.
"no benchmark available for <what>" ends the search for that value. Since
2026-10-03 it also takes any annual ILOSTAT series id, with the filters sex,
classif1 and classif2 as codes; a breakdown with no filter gives one row for
each code.

**Official report.** A document of Doc/Technical whose doc-review type is
annual_report, quarterly_report or monthly_report, or whose name holds
`_AR-`, `_QR-` or `_MR-`. Its definitions can decide a coding like any
document, and its tables can check one. The reads of the report for a
comparison have a budget of 3 search or page-read calls for each variable.

**Comparison with published figures.** The check of a coding of educat7 with
the official report, or with a WDI education value when the report gives no
figure (2026-10-02). The agent computes the weighted shares of its coding
with `compute_shares` (the approved weight and the approved age), records a
report figure with `compare_with_report` (code checks the quote on the page),
and looks up the WDI value. Only a threshold that matches the GLD codes is
compared, for example educat7 >= 5 for at least upper secondary complete;
another threshold shows as "not comparable". A gap of more than 10 points is
a flag with its numbers, never a fail. The card shows the comparison in its
COMPARE block, with the sources and the years.

**Comparison request.** A message of the `[s]` conversation that asks to
compare the result of a card with a published figure (2026-10-03). The
agent compares with the search tools, `lookup_benchmark`, `compute_shares`
of the card's result and `record_comparison`. A comparison never changes
the proposal or the approval state. The source that the person names comes
first. Since 2026-10-08 code reads no word of the message (owner: "please
no word triggers..."): every message gets the comparison tools, the agent
judges whether the message asks to compare, and the **token question**
comes at its first comparison tool. Before, a word of compare or benchmark,
or a named source (official report, WDI, ILOSTAT), gave the tools, took
away the submit tool, and went through the **stored comparison** check and
the token question before the message was sent. The note of a card with no
conversation is now always the retry note.

**Comparison row.** One row of the COMPARE block that `record_comparison`
keeps in `comparison.json` of the card's attempt (2026-10-03): the source
(report, WDI or ILOSTAT), the id and the filters or the report page with its
checked quote, the year used, the published value, ours, the gap and the
pairing in words. Code computes ours from the card's result with the
approved weight, for a group of at least 30 people, and takes the published
value and its year from the lookup. The card shows the row on one line, then
the pairing and the filters.

**Stored series.** The published series that the benchmark fetch keeps for
each variable in the part `shortlist` of benchmarks.json (2026-10-04, owner:
"so it shoudl shortlist the relevant indicators already in our series"). A
fixed list in `Codes/benchmarks/shortlist.py` names them and their pairing
with the GLD codes: the unemployment rate, the employment to population
ratio and the participation rate for `lstatus` (aged 15+); educat7 3 or more
and 5 or more for `educat7` (aged 25+, ISCED-11 levels 1 to 8 and 3 to 8);
the agriculture, industry and services shares for `industrycat10`; the
ISCO-08 major groups for `occup` (ISCO 0 is occup 10); the share of each
`empstat` code 1 to 5 (since 2026-10-08; it was the wage worker share only);
the urban share for `urban`; and the female share for `male`. The year
fallback applies. For `empstat`, ILOSTAT counts the employed by ICSE-93 (the
ILO classification of status in employment of 1993). Employees are code 1,
contributing family workers code 2, employers code 3, own-account workers
code 4, and members of producers' cooperatives and workers not classifiable
by status code 5, as the GLD validation code pairs them. A status that
ILOSTAT does not publish for the country gives no row. WDI gives codes 1, 2
and 3 (SL.EMP.WORK.ZS, SL.FAM.WORK.ZS, SL.EMP.MPYR.ZS).

**Stored comparison.** The part "stored" of comparison.json of a card of a
variable of the stored series (2026-10-04, owner: "its just code you can
run"). Code computes it before the card shows: ours of each measure, with the
approved weight and, for an age group, the approved age, next to each stored
series, with the gap. No model request is made. The COMPARE block shows it
first, under "stored series, computed by code (no tokens)", with one table
for each source and year, the source line, a flag for a year that is not
the survey year, and one line for each series with no value.

CHANGED (release 26): a new decision on the weight or the age makes code
compute the stored comparison of each later approved card again. The
approval of the card stays.

**Count table.** The first table of the **stored comparison** of `lstatus`,
`educat7` and `empstat` (2026-10-25, owner: "So can we pull the counts
instead of the percent"). It shows people, not percents. The total comes
first, then one row for each category. Each row has ours, the ILOSTAT value,
the gap in people and the gap in percent of the ILOSTAT value. Ours is the
weighted count of the card's result with the approved weight and the
approved age. The ILOSTAT value is the published count in thousands, times
1,000, rounded to whole people. `lstatus` uses the employed, the unemployed,
the labor force and the working-age population (aged 15+). `educat7` uses
the ISCED-11 levels (aged 25+). `empstat` uses the ICSE-93 statuses of the
employed (aged 15+). The shares below the table come from the same counts. A
row of fewer than 30 people shows "-" for ours and its gaps. People with a
blank result get their own row ("no lstatus"), and that row is not in the
total of ours. The WDI tables stay percents. When the whole numbers of a
large country do not fit 99 columns, the table shows the counts in thousands
of people, or in millions, and one line says so.

**Same total.** The test that ours and ILOSTAT count the same people
(2026-10-25). Ours total and the ILOSTAT total differ by at most 0.1% of the
ILOSTAT total. Then the survey and the weights are the same, and a gap in a
row of the **count table** is a difference of definition or coding. With a
different total, the weights or the survey round differ, and the card says to
compare the shares, not the counts. A count gap above 1% then gives no flag.

**Token question.** The question about the tokens of a comparison
(2026-10-04, owner: "we need to ask that first, say, the information
requested ins not part of the stored series, do you want to use tokens to
read? it would be 30,000 tokens (say that)"). It names the tokens of one
request (the input tokens of the conversation's last request in the request
log, or the size of its opening) and the 3 to 6 requests of a look-up. Only
a typed yes lets the comparison run. Since 2026-10-08 `[s]` asks it at the
first comparison tool (`search_ilostat`, `search_wdi`, `compute_shares`,
`compare_with_report` or `record_comparison`) that the agent calls in a
message: "The agent wants to compare with published figures.", the token
line, and "Type yes to use tokens to look it up (Enter skips): ". After
Enter or another answer, "No comparison tool runs for this message.", and
each comparison tool of that message gets a refusal, so the agent answers
without it. The estimate is the size of the session that calls the tool,
so a change session names its own size. Before 2026-10-08, the words of the
message brought the question before the message was sent: a message that
the **stored comparison** covered (each of its words on a fixed list) got
one line ("No tokens are needed.") and sent nothing. Since 2026-10-27 that
word check (`stored_compare.covers` and `gate`) is gone, with the direct
call `benchmark_compare.compare_card` and its prompt `card-compare.md`. No
`[s]` path reached them.

**Earlier year.** Another year of the same survey of the same country, with
its own GLD folder, for example GEO 2022 when today's survey is GEO 2024
(2026-10-06, owner: "we need to have an agent that can look at previous GLD
years for that country"). Code looks for it in the country folder (the
parent folder of the survey folder), or in the folder of the environment
value `GLD_EARLIER_ROOT`. A year is **in reach** when code found its survey
folder there. The current year is never in reach, also when another folder
holds a copy of it, because its GLD do-file is the answer key. Since
2026-10-08 every message of the `[s]` conversation gets the read-only tool
`earlier_harmonization` when a year is in reach, and the agent calls it
when another year helps to answer (owner: "Agree let th emodel judge by
meaning not word rules. please no word triggers...", after the word
do-file started a look-up). Code runs no look-up by itself. Before, a
message that named a year in reach, or held one of the words do-file, do
file, dofile, earlier year, previous year, earlier GLD or previous GLD, got
the tool, and code ran one look-up before the first request. A look-up
gives the newest GLD version of the year (or of the nearest earlier
year with a do-file), the `*<_variable_>` block of its do-file with the line
numbers, the raw columns and the **helpers** of the block, a profile of the
raw columns in the data of that year under the privacy gate of the fill,
and the same names in today's data. A block whose close marker has no
slash ends at the next `*<_variable_>` line. Every reply and every refusal
holds at most 8,000 characters, and a refusal lists at most 20 survey
names. Another survey name of the country (for example HIES next to
LFS) is listed, and the agent uses it only when the person names it. The
look-up needs no typed yes, because it only reads. The fill never gets the tool. Question
mode and change mode of the conversation both get it (2026-10-07). The code
is `earlier_years.py`.

**Helper (of an earlier year).** A name that the do-file of an earlier year
builds before the block of the variable, for example `age` (`gen age=Age`)
or `nace2_code` (`tostring Brunch, gen(nace2_code)`). The last definition
before the block counts: a use, merge or append that brings the name is a
definition too, and a merge does not bring its match columns. A merge of a
tempfile brings the files that the do-file saved in it, at the line of the
merge. The reply shows the last definition of each helper, then its
replace lines and its in-place recode, mvdecode and mvencode lines before
the block, in line order. It shows at most 3 lines and counts the rest. It
profiles the raw columns of that definition line (here `Age` and
`Brunch`), also the varlist of a recode such as `recode k4 (2=0),
gen(male)`.

**Benchmark catalogue.** The ILOSTAT catalogue of series or the WDI list of
indicators, which `search_ilostat` and `search_wdi` search (2026-10-03). The
run downloads each one once, with no question, and keeps it in
`Work/harmonization/benchmark_catalogues.json`. A search makes no web
call after that, and it does not count against the 3 lookups.

**Year flag.** The flag of a comparison row whose published value is not of
the survey year, for example "2023, 1 year before the survey" (2026-10-03).
The year comes from the year fallback.

**Draft result.** The result of a variable right after its fill, before any
card (2026-10-28, owner: "Yes, good Lets try to do everything"). Code runs
the accepted proposal again with the drafts of its parents, or with their
approved columns when they have an approval. It makes no request and writes
no file, and the run keeps the drafts in memory only. A draft gives the
count and the share of each code, the share with no value in the universe
of the variable, the mean of a number and the stored ILOSTAT rows. A code
with fewer than 30 people gets no count and no share. The shares use the
draft weight, or no weight with a mark. Since 2026-11-04 a draft with no
weight gives **shares of rows** with the words "shares of rows, with no
weight", and its ILOSTAT rows hold no figure of ours. A weight that is
blank in some rows gives the count of those rows next to the ILOSTAT rows.
The second look reads the drafts. The card computes its own numbers again
with your approvals, so a card can differ from its draft. The code is
`draft_results.py`.

**User lens.** One short request after each fill that checks the answers of
the fill as an economist who uses the data and knows the country
(2026-10-28, owner: "an agent who uses common sense and practical
information about the country, and does a check of the fill agents
responses"). It reads the **draft results** of every variable of the agent,
the GLD labels, the ILOSTAT rows with their year and the observed codes that
the fill sent to missing. It reads no document. It flags each result of the
fill that no user of the data would believe, with one line of reason. It has
at most 2 requests: one answer and one repair of a bad answer. It is not a
list of rules for some variables. The code is `second_look.Lens`.

**Second look.** One session after a fill that works again as a fill agent
on all the variables of that fill that the **user lens** or code flagged
(2026-10-28, owner: "Yes, good Lets try to do everything"). Code flags a
variable with no proposal, a variable with no value for anyone in its
universe, and an lstatus or empstat result whose ILOSTAT gap is above the
**year limit**. For each variable the second look submits a new proposal,
or it keeps the proposal of the fill with a reason. For an ILOSTAT gap it
reads the **total check** first, then it tries to recreate the ILOSTAT
figure from the data, then it sorts the cause: a valid inclusion changes the
proposal, and an assumption or a definition of ILOSTAT keeps the coding with
a flag and a do-file note. The figure that the data can recreate, as a share
with its way in one line, goes in the optional field `recreated` of the
submit or the keep, and the card shows it on the line "recreated"
(2026-10-28). Since 2026-11-04 the field names the share (a variable, its
codes and the universe) and the way, and code computes the figure with the
**weighted share tool** rules. A variable that is not a variable of codes,
such as a free text, `hhid` or `pid`, gets no figure. A typed figure is
refused. The verdict "now matches ILOSTAT" comes only after a weighted
comparison of the draft after the change. The second look refuses a
submit after a keep of the same
variable. It has the fill limit of its agent and the stop
after 3 requests with no progress. It uses no WDI figure, approves nothing
and sets no mark of the person. The card shows its lines first in NOTES, and
the card log has one event for each flagged variable. The code is
`second_look.py`.

**Year limit.** The limit of a gap between ours and an ILOSTAT rate
(2026-10-28, owner: "Ok so all defaults"). It is 0.3 points at the survey
year, plus 1.0 point for each year between the ILOSTAT row and the survey
year, up to 5 years. A row 1 year away has the limit 1.3. A count gap above
1% counts only at the survey year, with the **same total**. The limit flag
of the lstatus and empstat cards and the trigger of the second look use the
same rule.

**Total check.** The first step for a large ILOSTAT gap (2026-10-28, owner:
"given teh conditions that the counts are the same for all over 15 with the
15+ population reported by ILO"). Code compares our weighted count of the
people aged 15 and older with the ILOSTAT population aged 15 and older of
the same year (`POP_XWAP_SEX_AGE_NB_A`). The count uses age and weight only,
also when the universe of the variable starts at a lower age. The totals are
equal within 0.1%, as for the **same total**. Different totals point to the
weights or the age universe, not to the coding. When another count of the
drafts differs from our count by 1 to 29 people, the check shows only
"equal" or "different", because the gap of the two counts gives the weight
of those people.

**Limit flag.** A line on a card that names each count row more than 1% from
ILOSTAT, or each share above its limit. A count row shows only when the
total is the same and only for the survey year. A share of another year
uses the **year limit**. The lstatus, empstat, educat7 and industrycat10
cards show it.

**ILOSTAT trigger.** The rule that starts the second look on a variable
when a count or a share is outside its ILOSTAT limit. It covers lstatus,
empstat and educat7.

**ILO approach.** The way ILOSTAT codes a variable. The second look tries
it. The card shows it in the block ILO when the second look sets it aside.

**Tested coding.** One way to code lstatus that the second look runs in
memory with `test_coding`. Code computes its counts and gaps with the
weight.

**Distance (to ILOSTAT).** The sum of the gaps of the three lstatus counts
and of the three rates. A count gap is in percent of the ILOSTAT count, and
a rate gap is in points.

**Close codings.** Two defensible codings whose distances differ by less
than 1.0. The card flags them, and the person decides.

**Share of rows.** A share that counts each row of the data once, with no
weight (2026-11-04). It describes the file, not the population. A share of
rows never stands next to a published figure. When a screen shows one, a
line says that the shares count rows.

**Weighted share.** A share of the people that uses the GLD variable
`weight` (2026-11-04, owner: "some population estimates dont use weighted
when reporting against benchmarks"). A person counts with a weight above 0.
The base is the people with a value, as in the COMPARE block. The NUMBERS
block of a category card shows the weighted share in the column "weighted",
next to the **share of rows** in the column "rows". A card with no approved
weight shows the shares of rows and the line "These shares count rows. No
approved weight exists yet." A weight that is blank in every row gives one
message on every screen: "The column weight is blank, or 0 or less, in
every row, so code gives no weighted figure." A weight that is blank in
some rows gives a flag with the count of those rows, and the weighted
figures leave them out. The blank rows of a variable have no weighted
share. One line under the rows says that the column "rows" counts them in
its total and the column "weighted" leaves them out.

**Weighted share tool.** The tool `weighted_shares` of the agents
(2026-11-04, owner: "Just do the one weighted share tool for the agents").
The fill, the second look and the `[s]` card talk get it with
`lookup_benchmark`. It gives the **weighted share** of each value of one GLD
variable of the run, for a universe (among, an age group and a sex). The
variable is its approved result, or its **draft result**. The weight is the
approved weight, or the weight draft. The answer names the weight column
and counts the rows with a blank weight. With no weight, it says so and
gives no figure. The agents compare a published figure only with a share of
this tool. `count_where` stays a tool of row counts.

**Code-built result.** A result whose proposal code writes, with no model
call, in a normal attempt folder with the origin `code_built` and a one-line
basis. It runs the normal validation, execution, Stata block, checks and
card. WHAT ends with "computed by code", NOTES gives the basis, and the
card has the keys `a`, `k` and `c` and no `s`, because no model made it.
When the assembled data holds a column with the GLD name of the variable,
the proposal keeps that column as `<name>_src`.

**Automatic variable.** One of `educat5`, `educat4`, `industrycat4`,
`occup_skill`, `industrycat4_2` and `occup_skill_2` (the last two from
2026-11-12). Code computes it from the approved result of its **parent**
(`educat7`, `industrycat10`, `occup`, `industrycat10_2` or `occup_2`) with
the block of the official GLD template, with no model call. Its card comes after the card of its parent
and says "computed by code from the approved <parent>". A skipped or
unresolved parent gives it the card "waits for <parent>", with the key `k`
only. It has no proposal attempt; its records are in
`variables/<v>/automatic/<id>/`, and a new result of the parent gives a new
record, so the card opens again.

**Two-digit rule.** The rule for an industry or occupation code that needs
a crosswalk that no **crosswalk table** holds, when the documentation shows
that its first two digits are the ISIC or ISCO division: pad the code on the
left with zeros to its full width, keep the first two digits and add "00". For example 111 with the
width 4 gives 0100. The operation `pad_two_digit` runs it. The proposal
records the width and the evidence that decides it (the column label or
the codebook first, then the storage type, the pattern of the short codes,
the code list and a cross-tab with a broad column). With no deciding
evidence, the result keeps the codes whose division depends on the pad
direction.

**Full-detail rule.** The rule for an industry or occupation code that lost
only its leading zeros (build B3): pad the code on the left with zeros to
the width 4 and keep every digit. For example 111 gives 0111. The operation
`pad_full` runs it. The agent uses it when every padded code is in the
**code list** of the version, and the proposal then declares 4 digits. A
code in a classification that a **crosswalk table** maps (NACE Rev. 2, ISIC
Rev. 3.1, ISCO-88) uses the **crosswalk step** since build D2b. The
**two-digit rule** stays for a code that needs another crosswalk. The answer of `analyze_gld_classification` in
the fill names the operation that fits each version (`operation_fit`).
Owner, 2026-10-01: "Yes, they should keep to 4 digits, if only the 0 is
missing in the beginning, and everything matches then lets keep it to four
digits."

**Code input.** The approved detailed variable that a derived variable
reads: `industrycat_isic` for `industrycat10` and `occup_isco` for `occup`
(`schema_catalog.CODE_INPUTS`). The derived proposal names it in
`detail_variable`, not as a dependency, because the payload of an agent
holds only the approvals of the earlier agents. The executor and the
checker read it as an **approved column**.

**Group card.** One card with one decision for several **code-built
results**. There are two in SUR: the constants card (`harmonization`,
`countrycode`, `year`, `survname`, `vermast` and `veralt`, a table of
variable, value and basis) and the keys card (`hhid` and `pid`, with the
parts of the key, their roles and widths). Each member first runs its own
execution and checks. `a` approves all members and is available only when
each member passes or needs review; `k` skips all; `c` shows the code of
each member. A member whose code cannot build a value is not on the card
and gets its own card.

**Survey constant.** One of `harmonization`, `countrycode`, `year`,
`survname`, `vermast` and `veralt`. Code reads it from the folder names, as
the assembly do-file reads its locals, with no model call:
`harmonization` is "GLD", the survey folder CCC_YYYY_SURV gives the country
code, the year in which the survey started and the survey name, the master
folder `_Vnn_M` gives `vermast` and the `_A_GLD` folder gives `veralt`. A
folder name that does not fit, or a value that the contract does not allow,
sends the variable to the SUR fill.

**Key plan.** The parts of `hhid` and `pid`, from the confirmed key of the
master dataset in `unique-id-findings.json`: the household parts (the prep
roles household, sampling unit, stratum, area type, geography and
interview) in key order, then the period part, then the person line. Each
part is padded on the left with zeros to its widest value, and the parts
are joined with "-". `hhid` holds every part except the person line; `pid`
holds all parts. The checks of `hhid`, `pid`, `weight` and `weight_q` read
its period part.

**Numbers card.** The NUMBERS block of a number with no value labels (build
B2). A number with 12 values or fewer shows one count for each value. A
longer number shows its counts in the bands of the card rules, the flagged
rows (impossible, implausible, or outside the GLD domain: the age rows below
0 and above the **age cap**, whose line is the **domain flag**), and then
the mean, the median, min, max
and the sample SD. Min and max are one person's value each; the owner
approved them as an exception to the data rule. The card of an upper bound
of a pair (`firmsize_u`, `unempldur_u`) also shows the survey's own lower
and upper pairs with their counts, at most 12 pairs.

**Full match.** The rule that sets `isic_version` and `isco_version`: a
version fully matches when every distinct detailed code of the approved
`industrycat_isic` or `occup_isco` is in the bundled list of that version.
The earliest version with a full match wins. With no full match, the
version that the proposal declares stands. Only 4-digit numeric codes can
match: a section letter means another section in each version, and a
two-digit code matches several versions with other meanings. For the
**two-digit rule**, the detailed code is the source code padded to its
width. Since build B3, the full match decides only when no checked document
names the version (the **documented version**). The earlier version breaks
a tie only then. Since build D2b, a result of the **crosswalk step** takes
the target version of its **crosswalk table**, and the full match does not
run: the ISIC Rev. 4 codes of a NACE table are often in the earlier lists
too.

**Documented version.** The version of `isic_version` or `isco_version`
that a checked document names (build B3). The proposal of
`industrycat_isic` or `occup_isco` cites its evidence for the version in
`revision_evidence_refs`. A questionnaire quote counts when the run finds
it on its page. A profile quote counts when the run finds it in the label
of a source column. The first item that counts makes the declared version
the version. When a **full match** gives another version, the card flags it
and keeps the documented version. The run checks that the quote is in the
text, and the model links the quote to the version. Owner, 2026-10-01:
"Yes, the documented version wins!"

**Period key.** A column of the row key whose prep role is period, for
example QuarterNo (build B3). The payload shows its codes, its value labels
and its numbers, and the cross-tab tool accepts it, so the agent can code
`wave`. The other columns of the row key (the household and the person
line) stay hidden. The scope of the payload lists the period keys in
`period_keys`. A payload that assigns `wave` becomes stale when the period
keys of prep change. Owner, 2026-10-01: "Yes". Since 2026-10-07, the key
checks of wave read the period keys by the same rule.

**Broad fallback.** The contract rule `broad_fallback`: the model codes
`industrycat10` or `occup` from a broad column (for example an NSO section)
only when no detailed code is approved. When `industrycat_isic` and
`isic_version` are approved, code derives `industrycat10` from the detailed
code, and the model's map of the broad column only serves the comparison.
The same holds for `occup`.

**Derivation fallback.** The card of `industrycat10` or `occup` when code
cannot derive it from the approved detailed variable, for example when the
approved `isco_version` is not ISCO-88 or ISCO-08, or when the check refuses
the code proposal (2026-10-20; owner: "Yes"). The card shows the
fill agent's own proposal of the same run, as a free copy with the origin
`derive_refused`, and a NOTES flag that names the reason: "Code could not
derive occup from occup_isco: <reason>. This card shows the agent's
proposal." `[a]`, `[s]`, `[k]` and `[c]` work as on a model card. With no
agent proposal, the card is an **unresolved card** of the same origin. Its
LOGIC line gives the reason, NOTES say "needed: A valid proposal from the
agent ([s] on the card).", and `s` opens the **card conversation**.

**Short classification card.** The card of `industrycat_isic` and
`occup_isco`: LOGIC gives the rule in one line, then the declared version
with its match share, then only the codes that are not in the list of that
version, at most 12. It does not list every stored code. Since build D2b it
is the **version pair** card, and a result of the **crosswalk step** shows
its **crosswalk counts** under the rule.

**Version pair.** The card of `industrycat_isic` with `isic_version`, or of
`occup_isco` with `isco_version` (build D2b). Owner, 2026-10-04: "1 2 6 7 ...
I think pretty much they are all important". After the free checks of the
detailed result, code sets the version from its codes (the **documented
version**, the **full match**, the declared version, or the target of a
**crosswalk table**). It writes the version attempt at once (task.json
`paired_with` names the detailed attempt) and runs its checks. The title
names both variables, for example "Labour (IND) 2-3/4 · industrycat_isic,
isic_version". WHAT has the line `version: "isic_4" (ISIC Revision 4), set
by code from the codes`, and NOTES gives the basis of the version. `a`
approves both, `k` skips both, and `c` shows the code of both. The version
keeps its own approval.json and its own block of the do-file. A version
that code cannot set (WHAT says "version: none, code cannot set it", and
NOTES says why) keeps its own unresolved card after the pair card. So does
a version result that cannot be approved.

**Crosswalk step.** The operation `crosswalk` of build D2b for
`industrycat_isic` and `occup_isco`. The agent names a **crosswalk table**,
and code maps each source code through it. A text code loses its first dot
(the NACE class 01.11 is 0111), and a code of 1 to 4 digits is padded on the
left to 4. A code with one target gets that target. A **split code** and a
code that is not in the table stay missing and count. The Stata block is a
recode list of the table, so the do-file needs no table file. A
classification with no bundled table, for example a national
classification, gives an unresolved card with the reason "no bundled table
maps the codes of <column>". `industry_orig` and `occup_orig` keep the
original codes by their contract, so they have no crosswalk.

**Crosswalk table.** One of the three bundled correspondence tables in
`Codes/tools/resources`: `nace2_isic4` (NACE Rev. 2 to ISIC Rev. 4, UNSD),
`isic31_isic4` (ISIC Rev. 3.1 to ISIC Rev. 4, UNSD) and `isco88_isco08`
(ISCO-88 to ISCO-08, the ILO correspondence as the GLD repository holds
it). Each file is byte-identical to its source, and the README gives the
URL, the date and the SHA-256. Code checks the SHA-256 before it reads a
table.

**Split code.** A source code that a **crosswalk table** maps to two or more
target codes. The tables hold no weights, so the split rule is
"unresolved": a split code stays missing and counts. The NACE table has no
split class; the ISIC Rev. 3.1 table has 170 split codes of 298, and the
ISCO-88 table 168 of 389.

**Crosswalk counts.** The lines of a **crosswalk step** result under the
rule of its card: "one target" (codes and people), "split codes" (with the
split rule), "not in table", and "not a code" for a value that the tables
cannot hold. Under the split codes and the codes not in the table, at most
12 codes with their people. A value that is not a code is counted and never
named.

**Extract find.** The find of the labor-status agent when the survey has
a document that is not a codebook (since 2026-10-07). Code builds it from the saved lstatus questionnaire extract,
with no second read of the PDFs. `minlaborage`, `lstatus` and `icls_v` get
every question of the extract and no column, and the printed labor
universe of the extract goes into the evidence of the fill. lstatus gets
the classification "several questions"; the two others get "one question"
(since 2026-10-05, option B). With only codebooks or no document, or an
extract with no question, the LS find is the model find from the **column
index**. Build
B4a: the extract find also copies the **layout variables** of the extract,
when it has some.

**Chain variables.** The variables whose routes can take the data chain
(**chain source** "data" and its **data steps**) in their output schema, and
whose fill gets the route rules: the 17 **category variables**,
`schema_catalog.CHAIN_VARIABLES`. lstatus is one of them since 2026-10-05
(option B). `schema_catalog.ROUTE_VARIABLES` (16, with no lstatus) keeps the
route card and the route executor of the other category variables, because
lstatus keeps its own executor and card. From 2026-10-05 the three
variables of the **number routes** are chain variables too (20 in all), and
ROUTE_VARIABLES holds them after the 16 category variables (19 in all).

**LAB payload.** The payload of lstatus alone before 2026-10-05 (option B),
with the pointer `payloads/current.json`. The run no longer builds or loads
it. Its old files stay, and `--fresh` still moves them. An lstatus decision
under it is a decided card that the LS rebuild does not reuse, so the
rebuild question counts it. With no LS payload, any lstatus attempt under
it (a decision, a proposal that waits for a decision, or a failed attempt)
makes the LS payload count as stale, so the question comes too. Only a
decision counts as a decided card.

**Copied extract.** The saved lstatus questionnaire extract of the **LAB
payload**, copied for free to the revision of the LS payload. Code copies it
only when the LAB payload had the same survey, the same input revision and
the same questionnaires, and when the extract passes the check of now. The
copy names the old revision in `copied_from`. So a survey with saved LS work
of before option B pays one LS fill after the rebuild, and no second read.
Added on 2026-10-05 (option B).

**Section passage.** A part of the fill prompt or the find prompt between
the lines `<!-- section: LS -->` and `<!-- end section -->`. Only a session
of that section gets it (`section_session.prompt_for_section`), so the
other agents do not pay its tokens. The marker lines never reach the model.
The LS passages hold the rules of lstatus and of minlaborage with no
document. Added on 2026-10-05 (option B).

**Column question.** A question of an lstatus proposal of a survey with no
document. The agent writes it from its column in the **column index**: the
column label as its text, the value labels as its options, the document id
"column_index" and the page 1. Its route chain then comes from the data.
Added on 2026-10-05 (option B).

**Find session.** The first model session of a **section run**. It gets
the section brief (the label, the data type, the value labels and the
allowed strategies of each **find variable**), the **column index** and the
**document list**. The **attach rule** decides whether the questionnaire
PDFs are attached once in full; otherwise the session reads the pages that
it needs. It submits the questions of the section
and a **shortlist** for each find variable. It does not classify and does
not code. Code checks each column name, question id, document and page. The
session has at most 20 requests (since 2026-10-20; it was 10 from build B4b,
and 3 before). The questionnaire read of the labor-status agent has the same
limit, and the find of **Tier 1** has at most 200 (owner, 2026-10-20: "20*
and tier 1 200"). The session stops after 3 requests with no progress. Its result is saved once per section and payload revision in
`sections/<SECTION>/find/<revision>.json`, and a rerun reuses it. A
**gateway error** in a find stops the run (build B4a), in place of the
unresolved cards of a failed find, so the rerun runs the find again. The
questionnaire read of the labor-status agent follows the same rule. Build
B4a: when a listed file or an attached PDF is a data layout or a codebook,
the find also records the **layout variables** that the section needs, and
code checks their documents, pages and sheets.

**Find variables.** The variables of an agent that go to the model, and so
the only variables of its **find session** (from 2026-10-04). They are the
payload variables of the agent less the variables that code builds with no
model call: `isic_version` and `isco_version` (`CODE_DERIVED`), `hsize`
(`CODE_COUNTED`), each of the six survey constants whose folder name fits,
and `hhid` and `pid` when the confirmed key of harmonization-prep is clear.
No code reads the find entry of these variables. A constant whose folder
name does not fit, and `hhid` and `pid` with an unclear key, stay find
variables, because the model fills them. The saved find lists its find
variables in `variables`. A saved find of before has no such list: it
covers every assigned variable, and it still loads with no request. When a
variable goes to the model that the held or saved find does not cover (prep
or the folder names changed after the find was saved, with the same
payload), no new find runs: the fill or the conversation gets an entry for
it with no question, and one dim line says so. The entry holds the source
columns of the model proposal behind its card. A card with no model
proposal behind it gives the source columns of its own proposal, so a
**code-built result** that fails or that the gate refuses gives the
columns of its code proposal. When the card still gives no column and code
builds the variable, the entry holds the source columns of the code
proposal that code makes now from the folder names or prep's key. This
happens, for example, after a changed result, a failed or stopped fill, or
an interrupted fill of hhid. An agent with no find
variable makes no find request. When the answer of a find also gives an
entry for another variable of the agent, the check drops that entry with
one dim line and accepts the rest (from 2026-10-05). Owner, 2026-10-04: "Ok make sure that the
find also does not happen for the 8 of the 14 SUR variables... that indeed
doesnt make sense!"

**Attach rule.** The rule that decides whether the questionnaire PDFs go
to a find in full. When the PDFs of Doc/Questionnaires total 25 pages or
fewer, each find and the labor-status read get all of them attached. When
they total more, none is attached, and the agents read the pages that they
need. A file of Doc/Technical, a file that is not a PDF, and a PDF made from
a DDI codebook are never attached. `GLD_ATTACH_MAX_PAGES` changes the
number 25.

**Document list.** The documents that the harmonization agents can read:
the files of Doc/Questionnaires (as the payload lists them), the files of
Doc/Technical, and each DDI `.xml` codebook. It lives outside the payload,
so a new file of Doc/Technical makes no saved work stale. Each document
comes with free facts that code read: its folder, its pages, its bookmarks,
the first line of each page, the pages whose text is missing or incomplete,
and the sheets and rows of a table. A Doc/Technical table that looks like a
data export is left out unless the person answers yes.

**Questionnaire log.** What earlier sessions found in the documents, under
the sha256 of each document: the questions and codebook rows that each find
and the labor-status read submitted, prep's label findings, and the
variables of a DDI codebook that code read. It lives in
`Work/harmonization/questionnaire-reads.jsonl` and in prep's
`labels/questionnaire-reads.jsonl`. A find gets an index of it (the ids on
each page) and can read the logged universe and routing. A logged entry is
not a page read: an agent reads each page that it cites. A changed document
gets a new sha256, so its old entries drop out.

**Office owner file.** A file "~$<name>" that Word or Excel writes beside a
document while the document is open. It is not a document. The
questionnaire list of a survey skips it, as prep and doc-review do, so it
never changes the questionnaire manifest of a payload. Added in build B4a:
before, it made every saved payload stale, and the run built every payload
again with no message.

**Questionnaire check.** The list of the questionnaire files that each
**find session** attaches or lists (the **attach rule**), and the question
that confirms them. The **plan
page** of a run and of one agent lists the files with their pages. A copy
is attached once, and the page names it: a file with the same bytes under
another name, or a PDF with the same page count and the same text. The
kept file is the first file in the order of the manifest (the
survey-relative path, without case) whose name does not hold the name of
another copy. A default copy name holds the name of the original
("X - Copy.pdf", "X copy.pdf", "X (1).pdf", "Copy of X.pdf"), so the
original stays the kept file, and a new copy leaves the saved work
current. With two or more files, a separate question comes after the yes
of the page and before any paid step: "Type yes to use all <n> files, or
leave out <file name> to set one aside; any other answer stops the run."
The answer `leave out <file name>` moves that file, and each copy of it,
into the Archive of its own Doc/Questionnaires folder, and the question
shows again for the files that stay. Another answer stops the run with
"The run stopped before any paid step." and names the Doc/Questionnaires
folders. A yes is saved in `Work/harmonization/questionnaires_confirmed.json`
with the path and the sha256 of each file, so the question comes again only
when a file is new, gone or changed (2026-10-27). Added in build B4a (owner,
2026-10-01: "please confirm they will be used? PLease ensure no duplicate
questionnaire to avoid token waste", and "separate prompt").

**Column index.** One line per column of the assembled dataset: the
name, the variable label, the storage type, the count of distinct values
and whether the column has value labels. It holds no data value, and no
mean, minimum or maximum. The **find session** reads it in place of the
full column profiles. From 2026-10-01 the first message of the labor-status
session (and of the general variable session) holds it too, in place of the
full column list. That agent reads a full profile with its profile tool.

**Shortlist.** The answer of the **find session** for one variable: up to
25 candidate columns, best first, and the related question ids, or
`no_source` with a short reason. The limit is a maximum: the find lists
only the columns that can give the variable. The list of question ids has
no limit. The limit was 5 before 2026-10-20. Before the **fill session**, code keeps
the full profiles of the shortlisted columns and the listed questions
only. The first message then says "columns shown: k of N". The fill tools
still accept every column name, so the agent can read a column that the
shortlist missed. The classification tool is the exception (build B3): it
accepts only a column that the find shortlisted for an industry or
occupation variable. A `no_source` variable gets no model call. It gets an
unresolved card with the reason. Build B4a: the trim also keeps each
**layout variable** of the find whose name, without case, is a shortlisted
column.

**Fill session.** The second model session of a **section run**. One
conversation fills the variables of the section batch. The parts of the
output schemas that are the same for every variable go once, with the
rule to rebuild each schema. One submit call is one variable, and each
variable has its own attempt folder (`variables/<variable>/attempts/<id>`).
One progress rule takes the place of the repair budget of each variable
(since 2026-10-27): a try with no fewer errors counts as no progress. The
session has at most 10
requests (build B4b; it was 4) and stops after 3 requests with no progress.
Since 2026-10-08 the fill of JOB, with its 11 model variables, has at most
20 requests (owner: "20 for JOB only"). A variable with no
accepted proposal gets an unresolved card with its last check message.
Build B4a: when the session stops at its limit or after the 3 requests
with no progress, each variable that it did not finish gets the card **Not
looked at**, and the end line of the fill says which limit stopped it, for
example "GEO proposals received: 0 of 2. The fill reached its 10-request
limit." Build B4a: the file tool of the session searches a listed file or
reads one **file part** at a time, within the **read budget**.

**Layout variable.** A variable that a data layout or a codebook lists,
with its label, its codes and their labels, the document and the page or
sheet. The **find session** and the questionnaire read of the labor-status
agent record the layout variables that the agents need, in
`layout_variables` next to the questions. The fill gets the layout
variables whose names are shortlisted columns. A quote of a layout label
counts as a quote of the find. Added in build B4a (owner, 2026-10-01:
"shouldnt find agent, once seeing that, just do an extract of that as
well, i mean the excel file?" and "Yes!").

**File part.** At most 20,000 characters of whole rows of a listed
questionnaire file that is not a PDF, or of one sheet of it. A row is a
sheet row, a .csv row or a line. `read_questionnaire_file` reads one part
per call, and each part once per session: a second read returns "already
read in request N" and no text. A search of the file returns only the rows
that hold every word, with 3 rows before and after each match. Added in
build B4a.

**Read budget.** About 60,000 characters of whole-file text per model
session (`FILE_READ_BUDGET_CHARS`, an estimate to tune from the request
logs). A whole read starts only while the session has read less, so the
read that crosses the budget returns in full and a session reads at most
about 80,000 characters. Then a whole read gets "Search the file for the
variable name or the question id." A search never counts toward the
budget. Added in build B4a: on THA one request grew from about 25,000 to
195,000 input tokens after 35 whole reads of one file.

**Summary tool.** The tool `summarize_by` of the **fill session**, the
`lstatus` session and the [s] conversation (added 2026-10-04). It
summarizes one column that holds numbers, such as an age, for each group
of one categorical column, and for all rows. The missing values of the
categorical column form the group "missing". Each group gets its rows and
its missing count. A group with at least one number also gets the mean,
the median, the minimum, the maximum, the 10th, 25th, 75th and 90th
percentiles and its **summary band** counts, and with 2 numbers or more
the SD. A group of 1 person gives its one number as the mean, the minimum
and the maximum. The owner removed the rule of the first build, which gave
a group of fewer than 10 people its counts only: "yes remove that binding"
(2026-10-04). The percentiles follow Stata's `summarize, detail` with no
weight. The tool refuses a row key, an identifier and free text. A number
stored as text counts as a number. Owner, 2026-10-04: "just summarize? its
so simple".

**Summary band.** One range of the numbers of a column in an answer of the
**summary tool**. The agent gives the cut points, for example 15, 25 and
65, and the bands are "below 15", "15 to below 25", "25 to below 65", "65
and over" and "missing". It is not the **Band** of a benchmark comparison.

**Temporary variable.** A variable that the tool `make_variable` makes in
one session of an agent (added 2026-10-04): one fill, one `lstatus`
session or one [s] conversation. Its name starts with `tmp_`, for example
`tmp_agegroup`. It holds the bands of a column of numbers (the cut points
15 and 20 give "0 to 14", "15 to 19", "20 and over" and "missing") or the
groups of the codes of a column (marital 1 and 2 as "in union", and the
codes that no group names as "other"). The agent names the cut points or
the codes; the tool never picks them. The cross-tab takes it as a column,
and the **summary tool** takes it as the group column. It lives in memory
only and is never saved; a new session starts with none. A **grouping** is
the same bands or groups given to the cross-tab for one call. Owner,
2026-10-04: "also, it should be able to create a temporary variable, say
i asked the agent to crate an age variable by 0 - 14, 15 - 19 and 20 and
above, but it cannot do that".

**Grouping.** The bands or the groups of codes of one column that
`cross_tabulate_columns` takes in the same call ("groupings"), so the
table shows the groups that the person named, also for a column with more
than 40 values. It keeps nothing after the call. See **Temporary
variable**.

**Count tool.** The tool `count_where` of the **fill session**, the
`lstatus` session and the [s] conversation (added 2026-10-04). It counts
the rows that meet a condition. The agent writes the condition in the
language of a scope, so the count is the count of the rows that a scope
with that condition selects. An input is a column of the assembled
dataset, a **temporary variable**, or an approved GLD result of the run.
The answer gives the count, its percent of all rows and the **unknown
rows**. With "among", it also gives the count and its percent among the
rows of a second condition. With "by", it gives the same numbers for each
group of one categorical column. The tool refuses a row key and an
identifier. A text column whose values the profile withholds can only be
tested for a blank. Owner, 2026-10-04: "ok do 1 and 2".

**Unknown rows.** The rows of a **count tool** answer where the condition
stays open. A blank in a tested column, or a test that cannot run, such as
a range on a text, leaves it open. A test for a blank ("eq null") decides
a blank row, so it gives no unknown row. In a scope, a blank is its own
value (the blank reading), so a scope decides these rows anyway, and the
count follows the scope. An unknown row that the count holds, for example
"ne 3" on a blank, is in "unknown_in_count".

**Household check.** The tool `household_check` of the **fill session**,
the `lstatus` session and the [s] conversation (added 2026-10-04). It
groups the rows into households by the **household key**. It gives counts
only, never a household id. The kind "constant" finds the households where
a column differs among the members, and "size" gives the household sizes.
The kind "composition" counts the households with no head or with two or
more heads. It also counts the households with a spouse younger than 12, a
child older than the head, a parent younger than the head, or a head
younger than 15. The household check is not the **household fill**: the
fill changes values, and the check changes nothing.

**Household key.** The columns that group the rows of a **household
check** into households. The key is the approved `hhid` of the run. When
`hhid` is not approved yet, the key is the household parts of the prep key
in `unique-id-findings.json`: the parts of `hhid`. In a **rotation panel**,
the key adds the time part to `hhid`, so each household counts in each
period. hsize, the head rule of relationharm and the household checks also
group by this key (changed on 2026-11-04). A row with a blank key part
joins no household. With neither key, the check refuses in one line.

> Added on 2026-09-30 (household fill and universe rule). The owner
> ruled: "As for subnatid and urban, you are right that it should be
> coded at the household level, so if the same member dont have it then
> we should impute it." On the universe: "Yes thats good, that should
> apply for all".

**Household fill.** An optional step after the copy or the recode of a
household-level variable (for now `subnatid1` and `urban`). The proposal
names the household key: the exact assembled columns that identify the
household, usually the row key without the person line number, for
example `DiaryID QuarterNo`. A member with no value takes the one value
that the other members of the household share. A member's own value never
changes. A household whose members hold two or more different values
fills no member, and the card counts those households and their blank
members. A member with a blank key part, and a member outside the
**universe**, is neither filled nor counted as a household value. The
executor, the checker replay and the Stata block (`bysort` on the key)
use the same rule, and a test runs Python against Stata. The card shows
the fill in LOGIC and "filled from the household: N" in NUMBERS.

> Added on 2026-10-02 (build D head rule). The owner: "So there should be
> one household head. Then we have some selection mechanism and i created a
> skill for that... Its the spouse thats next as household head."

**Head rule.** The step that code runs after the `relationharm` mapping,
so that each household (`hhid`) has exactly one head (code 1). The agent
proposes the mapping only. A household with one head does not change. In a
household with no head, the spouse (code 2) becomes the head, or the
rank-1 member when the household has no spouse. In a household with two or
more heads, the rank-1 head stays and the other heads get 5 (other
relatives). The rank is male first, then older, and a person with a
missing sex or age ranks after every person with a known value. A
remaining tie (the same sex and age at rank 1) takes the lowest `pid`,
and the card counts these **tied households**. A household whose members
are all missing on `relationharm` gets no head, and the card counts it. No
other member's code changes. The rule reads the approved `hhid`, `pid`,
`male` and `age`, so `relationharm` waits for them. It comes from the
skill `gld_hh_head_recode`. The executor, the checker and the Stata block
use the same rule, and a test runs Python against Stata.

**Head rule rows.** The rows of the **route table** of a `relationharm`
route card that count the people whose code the **head rule** changed:
"head rule: no head -> head (1)" and "head rule: extra head -> other
relatives (5)". Each route row then counts its people after the rule. A new
head who had no value before the rule leaves the row "no route fits" or
"could not be decided". The route rows and the head rule rows of each code
add up to the NUMBERS row of that code. A rule that changes nobody gives no
row. The key `head_rule_rows` of result.json holds the counts. Added on
2026-10-04 (the check of the D2a move found that the route table counted
the codes before the rule).

**Household list.** The file `household-heads.csv` in the attempt folder of
`relationharm`. It has one row for each person that the **head rule**
changed or flagged, with the `hhid`, the `pid`, the code before the rule,
the code after it and the reason ("no head", "two or more heads", "no
relationharm value", and "; tie, lowest pid" on the head that the lowest
`pid` chose). With no change and no flag, it holds the header only. The
card shows its name and its row count, never an id. It is the one file of
the run that keeps an identifier from the data, at the owner's request. The
harmonization run puts no value of it in a payload, a prompt or a request,
and no tool that the model can call reads it (`household_guard.py`).

**International organization (ocusec).** An employer such as a UN agency,
the World Bank, or another multilateral or intergovernmental body. The
`ocusec` pages map it to code 2 ('Private, NGO'), the same as an NGO
(owner, 2026-10-08: "Also for ocusec, international organization should be
private"). A foreign embassy, a cooperative and a household employer keep
the review rule: the agent documents the reason for code 2, or leaves the
category missing and flags it. A category that combines an international
organization with one of the three also gets a documented reason for its
code. The contract of `ocusec` holds the rule, and no code check holds a
mapping to it.

**Universe (of a variable).** The rule of who is asked: the scope of the
proposal, which comes from the printed "asked if" rule or the printed
filter of the questionnaire. In NUMBERS each row inside the universe gets
its share of the people asked, and the shares add up to 100%. "Blank" is
a person inside the universe with no value. **Not asked** counts the
people outside the universe. **Answered anyway** counts the people outside
the universe who still have a value in a counted source column. A counted
column is a source of kind `raw_answer` that gives the variable's value,
because the construction reads it (its source, a column of a route
condition, a substitute), and that the scope does not read (not the scope
columns, not the columns bound to a question of the scope or of its skip
rules). A household key, a donor group, the period column of a weight and
a column that only a printed filter reads are not counted. A fixed value
reads no column, so its count is 0. Before the B4b simulation fixes
(2026-10-01), every `raw_answer` source counted, and the GEO wage cards
counted the filter column Employed. A value counts when it is
not blank under the blank reading of the data logic, so a declared
missing code and a stored code outside a code map do not count. A count
above zero is flagged, because it points to a wrong universe rule or to
data-entry errors. The rule is section 1 of
`Codes/harmonization/CARD-RULES.md`. Build B4b (the scope rule, item 19):
a data condition never goes into the scope, and the review check
`scope_printed` flags a scope that tests an answer column that no printed
filter of the cited questions tests. Since 2026-10-02 NUMBERS opens with two
**fact lines**, "universe" and "people asked", and a card whose universe is
everyone does not show the **not asked** and **answered anyway** lines when
both counts are zero (owner: "Yes to the four options in screen report").

**Fact line.** A card line that holds one fact: the name of the fact in a
column of 15, then its value, for example `universe       everyone` and
`people asked   121,665`. No line inside a card block joins two facts with
" · ". The universe, the recall period, the comparison with the provided
variables and the statistics of a number use fact lines. Added on
2026-10-02 (owner: "Card universe line two lines yes").

**Reference.** In a harmonization run, the earlier year of the same country
and the same survey that the run uses as its start point. Code picks it at
the start of the run: the newest earlier year that has a GLD do-file in
`Programs` and its harmonized `.dta`, at most 3 years before the survey that
you harmonize. A year with raw data only does not count. The run says one
line, for example "The reference is GMB_2023_LFS, 2 years before the
target." A run with no reference is the run of before. Added on 2026-11-12
(owner: "it will only create the reference packet only if the survehy is
the same, i.e., LFS, and the year is not more than 3 years ago").

**Reference payload.** What code gives the **fill session** about the
**reference**, with no model call. It has one entry for each GLD variable
that the reference do-file has a block for: the code block with its notes,
the helper lines, the lines that change an input, each input column with its
role and its variable profile in the reference year, and the run record of
the reference year when there is one. It also holds the value of `icls_v`,
`isic_version` and `isco_version` in the reference harmonized `.dta`. An old
do-file with no run record still gives its blocks. Code saves it once for
each run as `Work/harmonization/reference-payload.json`. When the find fails
or finds no source for a variable, code gives the fill the columns of the
reference block that this year holds with the same name and label. Added on
2026-11-12.

**Match record.** The file `match-record.json` in the attempt folder of a
variable with a **reference payload**, beside its proposal. It says how far
the proposal matches the harmonization of the reference year. The fill agent
gives the pairs of columns, the judgment of each label (same, semantic or
different), the match of each input (same, same with differences, semantic
or none), the result (kept, kept with changes or not used), the version
check and one note. Code adds the facts of the two profiles: the type
(string or numeric), if the column is categorical, the distinct counts, and
the codes that are lost, added, renumbered or relabeled. Code also sets the
extent: full when every input is the same, partial when at least one input
matches, else none. The NOTES of the card show the record. A missing or
invalid record never stops a proposal: the card then says that the agent
gave no match record. When code finds a difference of type or codes in
an input that the agent called "same", it changes a result "kept" to "kept
with changes" and gives a flag (from 2026-11-12, section 10). For a
**second-job variable**, the reference is its **primary card**. The schema is
`Codes/harmonization/schemas/match-record.schema.json`. Added on 2026-11-12
(owner: "we need a schema that describes the extent of the match").

**Fill parents.** The agents whose fills must end before the fill of an
agent starts. This applies when agents fill at the same time
(`GLD_PARALLEL_SECTIONS` of 2 or more). Code keeps them in `schema_catalog.FILL_PARENTS`. They come
from the inputs that a variable reads from an earlier agent, for example
`age` of Demography for Labor status. The run of one agent after the other
does not use them.

**Fill procedure.** The ordered steps of a batch at the top of the Fill
prompt. They are in prompts/section-fill-procedure.md. Only the Fill agent
gets them.

**Start point.** The logic that a Fill variable starts from. It is the
primary-job card for a second-job variable, last year's harmonization, or
none.

**Residual (lstatus).** The rule that gives lstatus 3 to each person with
no 1 or 2 after the routes. It applies only to a person with a known age of
minlaborage or more. Code
applies it in Python, in the checker replay and in the do-file. It is
pending when the age or minlaborage is not approved.

**Own-use-only person.** A person who answers yes to the own-use production
question. The person also answers no to paid work, to market-oriented
production and to absence from a job.

**Follow-up column.** A raw column of a job question in the reference
period of the work question. The questionnaire asks it only of a person that
it treats as working. Examples are employment status, industry,
occupation and hours of work.

**Follow-up answer.** A real value in a **follow-up column**. A blank or a
"not applicable" code is not a follow-up answer.

**Review key** (`[r] review the cards`). The key on each card that the run
shows in its card order. It leaves the card with no decision and shows the
**list of the cards**. A card that the key leaves keeps no new record. Its
decision of before stays. A card that the end of the run opens, and a card
that runs again after a change, have no review key. Added in release 26.

**List of the cards** (the list of `[r]`). The list that the **review key**
shows during the card pass of a run. It holds each card that the run already
showed, with its decision, and then the card on the screen ("this card"). A
number or a name opens an earlier card. Enter goes back to the card on the
screen. The list at the end of the run has the same lines.

**Weighted count** (card). The sum of the approved weight of the people of
one row of NUMBERS or of the route table, on a route card with an approved
weight. A person counts with a weight above 0. The column "weighted" next to
it gives the weighted share. A draft weight gives no weighted count. Added
in release 26.

**Route place** (code). The row of the route table that holds one person of
a route result: a route, a template line, the residual, a head rule row, "no
route fits", "could not be decided", or outside the universe. The executor
keeps the places in memory, so the card can sum the approved weight of each
row. The places never go to a file.

**Early result.** The result and the checks of the next card, which code
computes while the person reads the card before it. The next card uses the
early result only when each input of its computation is the same as the
input when the card opens. A new decision on an earlier card changes an
input, so the card then computes again. Code makes no model request for an
early result and writes no file.

**Harmonized survey.** A survey whose `Programs` folder holds its do-file
with the standard GLD name (`<_A_GLD folder name>_ALL.do`). This is the only
test. `harmonization "<folder>"` on a harmonized survey opens the **card list
of a finished survey** at once. The cards need no decision.

**Card list of a finished survey.** The list of all cards of a **harmonized
survey**, with the decision of each card. It opens in place of the plan page.
A card with no decision shows as "undecided". After a changed decision, the
export makes the do-file again and replaces the one in `Programs`.

**Fresh** (answer). The answer at the **card list of a finished survey** that
does what "start fresh" does on the plan page. It sets the saved run aside
after a typed yes, and then the plan page opens.

**Codebook search refusal.** The one refusal that the fill gets for a
variable when it sends an unresolved proposal that starts with "The codes
cannot be read", the survey has a codebook, and no search or read of that
codebook names the column. The refusal names the codebook and the column.
The next submission of the variable goes on as before.

## The review loop and the simulator

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.
> **Theme** and **Plain form** still apply to the step screens:
> `theme.py` moved to `Codes/readiness` and keeps the colors, the
> glyph sets, the rules and the billable box, but not the card
> transformer.

**Review loop.** The keyboard session over one survey's current
cards (`review.py`). It shows each card, reads one key, and stamps
the decision into the card file at once, through the card revision
history. It works offline, makes no model call, and adds no billable
step. Keys: `a` approve, `s` plus a note spawn, `k` skip, `u` undo
one level, `p` open the cited questionnaire page. With `--section`
the loop reviews one section's cards only, with the same keys and
the same stamps; the autopilot calls it this way, once per section.

**Review order.** The order inside one section: flagged cards first,
then cards with transforms, then clean cards. The loop announces it
once per section.

**Template order.** The stable order of the GLD variables in the
template do-file: the GLD sections in their fixed order, an unknown
section after them alphabetically, and the variables alphabetically
inside a section. The card numbers on the review screens come from
this same order.

**Template do-file.** The deliverable the review loop writes at the
end of a run with at least one approval:
`Work/harmonization/<SURVEY>_ALL.do` (`template_builder.py`). It
holds each approved card's Stata block inside the GLD markers
`*<_variable_>` and `*</_variable_>`, in template order. A card that
is not approved keeps its markers with a withheld comment, so the
file is honest about holes. The person runs the file in Stata; the
pipeline itself never runs it.

**Resume banner.** The one line a restarted review prints first, for
example `demography 9 of 9 approved; labor at card 19 of 31 (18
approved, 1 skipped)`. It comes only from the card files, so a killed
session loses nothing.

**Spawn seam.** The injected callable the review loop hands a card
and a note to when the person presses `s`. The real variable agent
can be wired in later; the simulator and the tests inject scripted
fakes. The answer comes back as a summary the person approves from,
and the note with its outcome lands in `review.history`.

**Missing share.** The percentage next to the missing count in a
card's NUMBERS block, one decimal: the missing rows over the rows
with a value plus the missing rows.

**Theme.** The styled look of the review screens (`theme.py`), from
the mock the owner approved on 2026-09-23. It is chrome at print
time only: cyan structure, a progress bar, the flag glyph, and a dim
second key line, added on top of the colorizer's judgment colors. It
never changes a word of the content, and it appears only on a
terminal that renders modern codes.

**Plain form.** The unthemed, uncolored text of a review screen,
exactly as the renderer writes it. The goldens, the log files, the
saved cards, a piped output, GLD_PLAIN, the --plain flag, and a
console that refuses modern codes all carry the plain form, byte for
byte.

**Colorizer.** The one function (`card.colorize`) that adds color at
print time only: red for a contradiction or a stoppage, yellow for a
judgment call, green for the section-complete summary line alone.
The rendered text and the goldens stay plain, and color appears only
on a real terminal.

**Simulator.** One command (`simulate.py`) that walks the block end
to end for free: an invented demo survey in a scratch folder,
scripted answers for every model step, the real engine, the real
consents and gate, real Stata when present (else an in-process fake
that says so), and the real review loop. Nothing is billed, nothing
leaves the machine, and nothing writes outside the scratch folder.


## The variable agent

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.

**Variable agent.** One fresh model session per GLD variable
(`Codes/harmonization/variable_agent.py`). Its input is one brief. It
runs in two stages: it classifies first, then it codes. The model
reasons; code verifies every grounding, derives the case, runs every
block, and builds the card. An accepted card waits for the person with
the review state `pending_review`. The session has no request, turn,
time or tool-call budget, but two idle turns, three **cut-off turns**
or the **repeat guard** end a stuck session.

**Fault bounce.** What happens when the session refuses an agent's
answer: the answer comes back once with the fault named, and the agent
may correct it. A second fault in the same stage ends the session and
flags the variable for the person.

**Repeat guard.** The stuck-agent rule of the section agent and the
variable agent (`Codes/harmonization/repeat_guard.py`). It replaced the
count caps on 2026-09-25, because a count cap that normal work reaches
is a budget. The session remembers each tool call as the tool name and
the canonical JSON of its arguments. The same call a second time runs
nothing new. It gets the earlier answer after the sentence "You asked
this before; the answer is the same." The same call a third time ends
the session with the reason "the agent repeated the same call three
times: <tool name>".

A submit tool always runs again, because a resubmission after a fault
is legitimate work. But a byte-identical resubmission of an answer
that code refused counts toward the guard. Different calls never count
against each other. When a tool answer depends on session state, the
state is part of the call. For example, a `crosstab` in the variable
agent after a changed block is a new call.

**Cut-off turn.** A turn of a section or variable session in which no
tool call ran, because the reply stopped before it finished. The
gateway stops a reply at its output limit, and the model's reasoning
counts against that limit. A reply with malformed call arguments counts
the same way. The runner does not run a cut-off call. The answer to the
call tells the model to submit fewer entries per call. The session then
stops the turn, and the next turn opens with a note about the cut.

A cut-off turn is not an idle turn. An idle turn has a text reply or an
empty reply and no tool call. Three cut-off turns with no tool call run
between them end the session. The reason names the cause, for example
"the model's replies were cut off at the output limit three times in a
row". Two idle turns end the session too, and the reason names their
kind. A tool call that runs resets both counts.

**Path of attempts.** The record of everything the agent tried, in
order: every block run with its outcome in counts, refused tries
included, and every cross table measured. It is stored on the card
under `provenance`, beside the verified facts object, so the review
can show the whole argument.

**Give-up rule.** An agent that cannot ground a mapping says so
through the not-asked or absent facts of its classification. It never
invents a mapping. The result is a case D or F card whose code is
`gen <variable> = .` with the searched evidence, and that is a correct
answer.

**Enumeration boundary.** The rule that a persisted field lists a
column's distinct values only when the column is a coded categorical:
at most `MAX_ENUMERATED_VALUES` (40) distinct nonmissing values, each
an integer code, a digit-like text, or a key of the column's
value-label map. Any other column persists the withheld form: the
distinct count and the reason. One allow-list module,
`Codes/harmonization/enumeration.py`, applies the rule in every
writer: the card numbers, the card file, the audit artifact and the
screen renderer. The deployment is sandboxed, so a model prompt or a
tool answer may enumerate freely; the variable agent's own tools stay
stricter than required: `try_block` withholds the enumeration and
keeps the counts, `crosstab` refuses with the reason named, and
`submit_coding` refuses a mapping source that would fill the card's
category counts with raw values.

**Failed card.** The card a session saves when it ends without an
accepted card. It holds the review state `agent_failed`, the measured
reason, the path of attempts, and `last_requests`. `last_requests`
holds the last 5 request records of the session, value-free, in the
form of the **request log**. The measured reason is the second fault,
the **repeat guard**, two idle turns, three **cut-off turns**, or the
model failure. It lands in `Work/harmonization/failed/`, beside the
cards folder and
never inside it. The current revision records the failure, so fidelity
cannot load an older successful card as the result of that run.
Previous cards, including approved work, remain in revision history.

## The section agent

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.

**Section agent.** The supervisor that works one GLD section at a
time. Its candidate phase proposes sources from the full inventory.
Its later audit phase challenges the finished cards. The two phases
have separate typed consents because variable coding changes the
evidence between them. Neither phase has a request, turn, time or
tool-call budget, but two idle turns, three **cut-off turns** or the
**repeat guard** end a stuck session. The failure record of a failed
attempt (`failure.json`) holds `last_requests`: the last 5 request
records of the attempt, value-free, in the form of the **request log**.
The agent never writes a variable's code and never approves a card.

**Full-inventory pass.** The candidate pass in which every source
column from every survey dataset reaches the section agent with its
metadata, approved execution mapping and safe aggregates. The complete
GLD target list of the section goes in one packet, and code does not
shortlist source columns by names, labels or keywords. The model makes
the semantic choice.

**Partial submission.** A candidate submission that holds a part of
the section's GLD targets, for example 5 entries. The model may submit
the targets in parts, so each reply stays short enough to finish before
the output limit. Code checks every entry of every part. It refuses a
key that is not a section target, a target that an earlier part
accepted, and a part with no entries. The answer names the accepted
targets and the targets that remain.

The session ends when every target is accepted. The published
candidates file is the same as the file of a one-call submission. Code
checks that file as a whole, as it did before.

**Question leftovers.** The question ids that no accepted candidate
entry cited. Code derives the list from the complete candidate file.
An entry on this list is not automatically a missing GLD source; many
survey questions intentionally have no GLD target.

**Critical variables gate.** The exception check for `weight` and
`lstatus`, run before section coding. A found source is silent. A
missing source must be confirmed by a person, then resolved with a
saved email draft or a typed waiver. Rejecting the missing judgment
sends the candidates back for another pass. The durable state is
`Work/harmonization/critical-gate.json`.
The autopilot runs the gate step once, after the candidates of every
section and before the first variable, when the gate file is not clear
or resolved.

**Email draft.** An editable request to the data provider, saved under
`Work/harmonization/emails` after a person explicitly chooses it. A
spawned model session drafts the text from the survey's facts, as one
schema-forced answer behind its own BILLABLE consent. A declined
consent drafts nothing, and the gate still resolves by waiver. The
pipeline has no tool that sends the draft.

**Section audit.** The adversarial check of every current finished
card in a section. The agent cites card, questionnaire and GLD evidence
and may ask local counts-only tools to test a concern. Code adds
mandatory measured flags and derives the final checker verdict. The
shape is frozen in `section_audit.schema.json`; the durable record is
`Work/harmonization/audits/<section>.json`.

**Measurement receipt.** The id and aggregate result of one local
section-audit tool call. A measured checker flag must cite its receipt.
This keeps an agent-authored number from becoming evidence merely
because it appears in prose.

**Current section result.** The explicit status of the newest
candidate or audit attempt for one section. Starting a retry retires
the former result for current consumers. A failed or partial retry
keeps the older history but cannot make it reviewable.

## Current inputs and revisions

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.

**Approved execution input.** The completed prep assembly and the
specific upstream cards and crosswalks used by a variable run. Its
record includes the assembly file hash, approved plan, unique row key
and source-column mapping. A raw source file supplies attribution;
it does not replace the approved assembled input for computation.

**Fingerprint.** A recorded hash of a file or structured record. It
identifies the exact bytes or content a result used, so changing the
input prevents silent reuse of an old result.

**Current revision.** The explicit status and result of the latest
attempt for one variable, stored under
`Work/harmonization/revisions/<variable>/current.json`. A new running
or failed attempt retires the former result for current consumers.
The former card and its approvals remain in history.

**Upstream receipt.** The `upstream` member on a variable card: one
entry per upstream GLD variable the coding session used, with the
revision hash of that variable's card at coding time. Code measures
the used set from `logic.depends_on` and from the names the card's
Stata block references among the replayed cards. When an upstream
card changes later, the hashes disagree, and the review screen shows
a yellow FLAG (upstream) line. The flag does not block the approval.

**Source response counts.** `numbers.source_counts` on a card: counts
of the raw source codes used to populate its MAP table. These are
separate from `numbers.engine`, which measures the harmonized output.

**Agent notes.** The variable agent's retained doubts, stored in
`agent_flags` and shown as AGENT NOTES. They are separate from a
supervisor's checker flags. `checker.verdict = not_run` means the
supervisor has not reviewed the card; a valid schema is not approval.

## The execution engine

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.

**Execution engine.** The code that runs a candidate coding against
the data and computes every number a variable card shows
(`Codes/harmonization/engine.py`). The model never computes; the
engine does. It executes the card's own Stata block through a strict
interpreter of a small Stata subset over pandas, so the block on the
card is the thing that runs.

**Stata subset.** The commands and expressions the engine accepts:
`gen`, `replace`, `merge m:1` with explicit `keep(master match)`, the label commands, `drop` and
`keep` of helper columns, `tostring NAME, replace`, and plain
expressions with the common operators, ten numeric functions and the
string functions. A line outside the subset is refused
with a plain sentence that names the line; nothing is guessed and no
line is skipped silently. A command that drops rows is always
refused, because variable coding must never change the row set.

**Missing sorts high.** Stata's rule that a numeric missing compares
greater than every number, and `.a` to `.z` greater than `.`. So
`age > 98` is true for a missing age, and a missing condition is true
to `if`. The engine copies this rule exactly; it is the reason real
do-files write `if age > 98 & age != .`.

**Stata agreement test.** The test that runs the same block twice, in
the engine and in batch Stata behind the existing guard, and asserts
every measured count and mean is equal. Since 2026-09-24 the shared
block also exercises the string functions and `tostring`, so the
text-id corners are proved against real Stata too. It is the
pre-proof of the step 4 fidelity run and is skipped on a machine
without Stata.

**String function.** One of the Stata text tools the engine copies:
`string(x)` and `string(x, "%fmt")` turn a number into text,
`substr(s, start, length)` cuts a piece of a text value with Stata's
1-based and negative-start rules, `strlen(s)` measures its length,
and `+` joins two text values. A missing number turns into its own
token, `"."` or `".a"`, and the missing text value is the empty
string `""`. Every corner was measured in real Stata and is locked by
the Stata agreement test.

**Three-point sensitivity.** The engine's measure for an imputation:
the mean of the imputed values under the lower bound, the midpoint
and the upper bound of each bracket, with the top bracket set by the
"factor x lower bound" rule. The imputation duty on the card shows
these three numbers before the approval. For an intermediate helper,
the statistic explicitly names the helper and says "before later
transforms"; it does not claim to be the final target's statistic.

## The whole-survey do-file export

**Do-file export.** `harmonization "<folder>" --export-do` combines the
saved prep assembly and current approved variable blocks in the standard
GLD template. The whole-survey run starts this automatically after the
last card. Local checks are free; a failed executable draft can start a
bounded billable repair session.

**Export candidate.** The complete Stata program saved under
`Work/harmonization/full-test-run/<run>/iteration-001`, with its report
and manifest. Later repair drafts get separate numbered iterations. It is
a draft while active variables still need a decision or a valid
construction. Explicit skips and variables outside the run's scope receive
missing values. The template may remove columns that are entirely missing.
CHANGED (2026-10-27, check audit): the candidate has the standard GLD file
name, the name of the _A_GLD folder with `_ALL.do`. When the folder names
do not give it, the candidate has a **fallback name** and a flag.

**Fallback name.** The file name of an **export candidate** whose folder
names give no standard GLD file name. It is the level_2_harm local, or else
the survey folder name, with only letters, digits, "_" and "-", and then
`_ALL.do`. Stata checks the candidate for free, but it stays in Work, and
no paid repair starts for it. Added (2026-10-27, check audit).

**Export verification.** Local Stata runs of the compact assembly and
candidate, with output redirected into Work. Code compares their datasets
with the confirmed assembly and approved Python results, aligned by the
unique assembly key. Only a complete candidate that passes can be copied
to Programs. Labels and deliberately missing variables are checked too.
A program of the same name in Programs is replaced, also when the letter
case of its name differs, and a flag line names it (CHANGED in release 26;
before, the exact destination was never overwritten). CHANGED (2026-10-27, check
audit): a label that differs is a **label flag**, and the candidate still
passes. Only a candidate with the standard GLD file name goes to Programs.

**Harmonized data run.** The Stata run of the do-file in `Programs` after
the export publishes it. The do-file saves the harmonized data in the folder
of its `path_output` local, `Data/Harmonized`, with the name of the do-file
and `.dta`. A file of that name is replaced, and a flag line names it. Code
starts Stata only when the sha256 of the do-file in `Programs` equals the
verification record. The run keeps `run.do`, `run.log` and `run.json` in the
folder `harmonized-data` beside the draft in Work. A failed run keeps the
do-file in `Programs`. Added in release 26.

**Label difference.** One line of the export report for a label of the final
dataset that differs from its expected label. The expected label is the
label of the GLD template, or the label of the source column of a
preserved alias. Two examples: "age: the variable label differs from the GLD template." and
"lstatus: the value labels differ from the GLD template in 3 codes." It
holds no label text. Added (2026-10-27, check audit).

**Export repair.** An agent uses the existing World Bank connection to
inspect a failing generated code block and propose mechanical corrections.
Each accepted correction is saved before Stata runs again. The session
has at most 10 requests and 3 repair drafts, and stops after 3 requests
without progress. It cannot revise approvals. Full logs stay local; the
agent receives code, approved construction details and value-free errors.
CHANGED (2026-10-27, check audit): a gap in the **request log** of the
repair is a flag, in `log_flags` of `repair-summary.json`. A candidate that
passes Stata still goes to Programs. A log that cannot be saved still stops
the repair.

**Preamble.** The first lines of the do-file, before the code: the program
name, the application, the authors, the country and the survey, the months
of the data collection, the source of the dataset, the sample sizes, the
sampling method, the geographic coverage, the currency and the versions of
the classifications. The **preamble step** fills it before the **do-file
export**. Code fills what the saved run gives: the sample sizes from the
approved `hhid` and `pid`, the months from the approved `int_month` and
`int_year`, and the ICLS, ISCED, ISCO and ISIC versions from their approved
cards. One agent reads the documents of the survey for the other fields,
with at most 10 requests, and gives the document and the page of each
answer. A field that neither gives gets its default ("Stata 19", "Two-stage
sampling design", "National Statistics Office of" and the country code) or
stays "Not filled in". The screen shows each field with its value and its
source, and the person accepts the preamble or changes a field. The record
is `Work/harmonization/preamble.json`. A later export uses the record, and
it shows the screen again only when the data gives a new value. No data
value and no count goes to the agent. Added (2026-11-12, preamble).

**Repair question.** The one question after a failed Stata check of the
export. Only a typed yes starts the billable repair.

**Labor clean-up.** The block 'Correction min age' of section 8.13 of the
GLD template. It blanks minlaborage and the other labor variables for a
person whose known age is below minlaborage. The final compare of the
export applies it to minlaborage only.

**Table of differences.** The list of each variable that differs in the
final compare, with the row count. The file report.md and the **repair
question** also show up to 10 value pairs.

**General agent.** The agent that the run offers after the question of a
review and before the export of the do-file. It reads the cards, the GLD
pages, the do-file blocks, the documents and the data. It answers
questions, and it can open a card for a change. It writes no block and
decides no card.

**Agent question.** The yes-or-no question before the export: "Before we
export the do-file, would you like to spawn an agent?" Only a typed yes
opens the chat box, and the yes sends no request.

**Chat box of the general agent.** The box after a yes to the **agent
question**. A card name opens the card at no cost. Other text goes to the
agent. Enter in the empty box ends the chat.

**Raw name (do-file).** The name that the export gives a raw column that has
a GLD name, from 2026-11-14: `__<name>_raw_<k>`, for example `__age_raw_0`.
The number k is the first free number from 0. If the name is too long, the export cuts
the end of the GLD part, so the name has at most 32 characters. One rename
step after the assembly writes these names, and a block reads the raw column
by this name. An approved input of the block keeps its GLD name.

**Plain helper form.** The last form of a do-file block, from 2026-11-14. It
holds the lines of the **compiled form** with plain helper names, such as
`_scope1` and `_route3`, after the comment `* Plain helper form: <reason>`.
A local with a value becomes a helper column. The last line drops the
helpers. A block that the plain writer refuses gets this form. A condition
on a question and the second try after a failed Stata check get it too.

**text_to_number.** The value of the optional conversion key of a source
record. It tells the runtime to read a text weight or weight_q column as a
number.

**Number step.** The do-file column <raw name>_str_<k> that holds the
number value of a text weight column. The block drops it at its end.

## The fidelity run

> Removed on harmonization-2 (2026-09-25). The code that the terms of
> this section name was removed with the harmonization pipeline, and
> the design restarts. The terms stay as history.

**Fidelity run.** Step 4 of the harmonization block
(`Codes/harmonization/fidelity.py`). Once per section, the cards' own
Stata blocks run in real batch Stata against the assembled dataset.
Stata computes the same statistics the engine computed, and code
compares them number for number. The run happens behind one typed
yes, saves nothing, and calls no model. The blocks of the already
approved upstream cards run first, in dependency order, because a
section's variables may read variables that earlier sections created.

**Fidelity marker.** One log line of a fixed form:
`GLD_FIDELITY <variable> <statistic> <n>`. A `BEGIN` line marks where
a block starts, so an error in the log names the variable whose block
was running. Only marker lines and error lines are read from the log,
so no data value leaves it. A marker missing from a clean log refuses
the run; a number is never guessed.

**None-of-those count.** Two of the fidelity markers count what the
engine never listed: the rows in none of the observed categories, and
the missing codes outside the card's own missing split. The engine
expects zero on both. A code that Stata produces and the engine never
saw makes one of them nonzero, and that reads as a disagreement.

**Stata diff.** What a disagreeing card carries in
`numbers.stata_diffs`: the disagreeing statistics, biggest difference
first, each with the engine's number and Stata's number. The verdict
itself is `numbers.stata_agrees`, a measured true or false. The
screen reports by exception: an agreeing variable prints nothing
beyond the section summary line.

**Fidelity report.** `Work/harmonization/fidelity/<section>.json`:
per variable the verdict and the diffs, plus the do-file sha256 and
the log path. The cards themselves live in
`Work/harmonization/cards`, one JSON file per variable, and the run
writes the verdicts back into them through the card checks.

## The record of what happened

**Review archive.** The `review_archive` sheet in a refreshed harmonizer
workbook. It retains previous rows that disappeared or whose source
metadata changed, including their review decisions and notes. A changed
variable is marked `needs_review` in the current profile; the earlier
decision remains readable in the archive.

**Run log.** The survey's memory: one line per decision and per
change, kept in three files that are never rewritten, only added to.
The agent reads each of them with `read_run_log` (`data`, `doc` or
`prep`).

- **Data log** (`data_log.jsonl`) — everything about the datasets:
  checks, conversions, refusals.
- **Document log** (`doc_log.jsonl`) — everything about the
  documents: filings, conversions, declines, waivers, agent actions.
- **Prep log** (`prep_log.jsonl`, in the **prep folder**): the prep
  agent's changes to the assembly plan, its keep rules, its writes of
  `assembly.do`, its Stata runs, the label do-file, and the consents and
  declines of those.

A decline is recorded like an action, because a survey where somebody
said "no" must not look like a survey nobody opened.

**Error file.** The file where the installed `gld` launcher writes the full
error of a command that stopped with an error:
`<GLD root>/logs/error-YYYYMMDD-HHMMSS.txt`, for example
`error-20261017-101500.txt`. The GLD root is the installation folder
(`%LOCALAPPDATA%\GLD`). The name has no colon, because Windows refuses a
colon in a file name. The file holds the release version, the command and
the traceback: the code lines, the file names and the error message. The
screen shows the error message in one line and the path of the file. It
is a different file from the **run log**, which records the work on one
survey.

**Unreadable run log.** A **run log** file that the system does not let
the run read. The run tries the read 3 times, half a second apart. When
harmonization-readiness notes the place of the data log or the document
log before an agent, a chat or a doc review, an unreadable log does not
stop the run. Its place is unknown, one dim line names the file and the
error, and the run goes on. The changes of that log are then unknown: the
run says so and runs data-check again, as after a change. Every other
reader of a run log stops with an error that names the file. Added on
2026-10-17.

**Online-only file.** A file in a OneDrive folder whose content is only in
the cloud. Windows downloads it when a program reads it. When the download
fails, the read fails, for example with error 22 (Invalid argument).
Windows marks such a file with the attribute "recall on data access" or
"offline". The fix is in File Explorer: right-click the folder and choose
"Always keep on this device". A message about an **unreadable run log**
says so when the file has one of the two attributes. Added on 2026-10-17.

**Request log.** The value-free record of every model request that the current
labor-status specialist sends. It is a different record from the **run log**.
The log is in the survey's durable Work folder, in
`Work/harmonization/request-log/<day>.jsonl`, with one file per day
(UTC).

One line per request holds the request number, the status, the
incomplete reason and the input, output and reasoning tokens. It also
holds the tool names, one outcome per call, whether the reply was
empty, and the seconds that the request took. The line also names the
agent, section, variable and attempt id. From build B4b a line of a session
that submits proposals also has `variables`: the variables that the request
submitted or repaired, by name, in call order ([] for none). The field
`variable` keeps the batch code, for example "IND". The line of the request
that carried the **last-request notice** has `"last_request_notice": true`.
The find and the questionnaire read keep their lines. From 2026-10-08 the
line of request 1 of each session also has `prep_seconds` (the seconds from
the start of the session, or from the Enter of an [s] message, to the send
of request 1) and `sign_in_seconds` (the seconds of the sign-in, near 0 with
the **held client**). They are ages of **start steps**, never a value.
The attempt's immutable receipts,
rather than a special session-end log row, record whether a proposal was
accepted or the attempt failed.

A line never holds the model's text or a tool call's arguments. A
failed write stops further model requests so the audit cannot silently become
incomplete. A proposal already accepted before that failure remains saved.
`ValueFreeRequestLog` in `Codes/harmonization/section_session.py` writes the
log.

**Card event.** One line that records one step in the life of a variable
card: a proposal, a refusal, a message of the person, a revision, an
approval, a skip, a retry or an export. Every card event has the same
envelope: `event_id`, `schema_version`, `at` (UTC), `survey_id`, `run_id`,
`agent`, `variable`, `attempt_id`, `parent_attempt_id`, `event`, `actor`
(`model`, `code` or `person`) and `payload`. The payload holds names,
codes, counts, check results, paths and hashes. It never holds a
respondent value. The only free text is `payload.text` of a
`person_message`, which is the text that the person typed. The schema is
`Codes/harmonization/schemas/card_event.schema.json`. Since 2026-10-16 the
event `resume_answer` records the answer to the **resume question** (yes,
fresh or stop) with its changes. It names the variable where the run left
off and has no attempt. Since 2026-10-16 (card log step 2) the [s] talk
writes `person_message` for each message that the person types,
`agent_reply` for each reply of the agent (the full text, the tools of its
requests and their cost), and `revision_submitted`, `revision_refused` and
`revision_accepted` for a change. The free text is then also in
`payload.text` of an `agent_reply` and in the **reason for change** of a
`revision_accepted`.

**Card log.** The file `Work/harmonization/card-log.jsonl`, with one
**card event** per line. A line is only added, never changed.
`card_log.append_event` writes it. A write that fails never stops a run.
From step 2 of the card log build, the run writes the events as they
happen. Later, one loader can copy the card logs of all surveys into one
PostgreSQL table.

**Card history.** The **card events** that code rebuilds from the
records that already exist in `Work/harmonization`: the attempt folders,
the automatic records, the **request log** and the `export.json` of each
export. `python Codes/harmonization/card_log.py "<survey folder>"` writes
it to `Work/harmonization/card-log-history.jsonl`. It is free and sends no
model request. A rebuilt event gets the same `event_id` at each export, so
a load can skip the events that it already has.

**Card history view.** The history of one variable card in plain words,
from the **card history** and the **card log** together: the time, the
proposal, each message of the person and each reply of the agent, each
revision with its **reason for change**, its exact change and the counts
that moved, the decision, and the total cost. `python
Codes/harmonization/card_log.py "<survey folder>" --show <variable>` prints
it. It is free, sends no model request and writes no file. No card and no
screen of a run shows it.

**Talk transcript.** The file of one [s] talk on a card, with one line
for each step of the talk, in order. It is
`Work/harmonization/talk-transcripts/<variable>/<UTC time>-<card attempt id>.jsonl`.
A step is the message of the person, the start of a session (the system
prompt and each tool, in full, with a hash), the text that the tool sent to
the model, a reply of the model with its tool calls and their arguments,
the answer of a tool, a line or a file that the tool added to a request,
the record of a request (its token counts and its seconds), a cut, a stop
or the end of the talk. A reasoning item of a reply is in it by its type,
with its summary or text when the model gives one. The **card log** keeps
the message, the reply and the proposals. The talk transcript keeps the
requests between them. It uses no token, because it writes what the tool
already holds and sends nothing. A file that went to the model is in it by
its name and size only. It holds no key and no token of the sign-in. The
file stays in the Work folder on the computer. `python
Codes/harmonization/talk_transcript.py "<survey folder>" --show <variable>`
prints it, and `--full` prints each text in full. Added on 2026-11-12.

**Session transcript.** The file of one agent session of a harmonization
run, in the form of the **talk transcript**. It is
`Work/harmonization/session-transcripts/<agent>/<UTC time>-<session id>.jsonl`.
The find and the fill of a section, the questionnaire read of the labor
status, the session of one variable, the second look and the repair of the
export each write one. A session that makes no request writes no file. It
uses no token. `python Codes/harmonization/talk_transcript.py "<file>"`
prints one file. Added on 2026-11-12.

**Token report.** The count of where the tokens of a survey go, made from
the **talk transcripts** and the **session transcripts**. `python
Codes/harmonization/talk_transcript.py "<survey folder>" --report` prints
it, and `--csv <file>` writes one row for each request. For each session
it gives the requests, their tokens and seconds, the fixed load and the
calls that gave nothing. It is free and sends no model request. It holds
counts, names of tools and the first words of a refusal, and no text of a
tool answer. Added on 2026-11-12.

**Fixed load.** The text that every request of one session repeats: the
system prompt, the tool list and the opening. The **token report** gives
its size in characters and its share of the input of the session. The
share is a count by characters, from the transcript, because the model
reports tokens for a whole request only. Added on 2026-11-12.

**Reason for change.** One sentence that says why the agent of the [s]
talk changed a proposal, for example "Paid apprentices are treated as paid
employees, because the questionnaire says that they get a wage" (an
invented example). The agent writes it in the request that submits the
revision (the field `reason_for_change` of the submit tool), so it costs
no extra request. When the agent gives none, the last message of the
person is the reason, and `reason_source` says `person_message`. It is
only in the **card log**, in the event `revision_accepted`, with the exact
change (`changed`: the part, for example "LOGIC row 4", the source code
and the GLD values from and to) and the counts that moved between the
categories (`moved`). The card does not show it, and nobody approves it.

**Metadata folder.** `Work/harmonization-readiness/metadata`, the place
the readiness records live: the data log and the doc log, the waivers,
the readiness reports. harmonization-readiness and the chat agent read
and write it. harmonization-prep reads it, for **the gate**, and keeps its
own outputs in the **prep folder**. Only its **courtesy check** writes
there: the run records of data-check and of the doc check.

**Survey board.** One table with one row per survey: the recorded
check states, the pending document actions, the unresolved labels,
the waivers, and the newest activity. The board only reads the logs
and reports that already exist. It writes nothing into any survey,
and it shows every state word exactly as the check recorded it. A
survey with no log entry reads "never run". Built by
`survey_board.py`, by the chat's survey_board tool, or through a
run request rooted at a contributor folder.

**The gate.** The **readiness rule** at the start of
`harmonization-prep`. It stops prep only when `Data/Stata` holds no .dta
or data-check found two copies of one dataset. Every other open item is a
**readiness flag**, and prep goes on (since 2026-10-27; before, prep
refused to run until the logs said that both checks ended clean). When a
recorded state is not clean, the **courtesy check** runs both checks
again first. When the data-check record is missing or cannot answer the
rule, it runs data-check alone first. `--force` overrides the two stops,
on the person's responsibility.

## What a label is

**Variable label.** The one-line description of a column.

**Category label.** The text that says what one coded value means. A label
that only repeats its own value is not a label: the value `01` with the label
`01` counts as MISSING, and so does the value `01` with the label `1`. The
comparison strips the white space at both ends, ignores capitals, and reads
both sides as numbers when both sides are numbers. Prep counts the categories
with and without a label. It never asks a model to write one.

## The label sources, in order of trust

When a variable lacks a label, the check fills it from the survey's
own files, in this order. An earlier source always wins; a later
source only fills what is still empty.

1. **The dataset itself.** A label the statistics office delivered is
   never overwritten by anything.
2. **Stata program files** (`.do`, `.dct`). Commands that state labels
   as facts.
3. **The source data file** (`.sav`). The file the dataset was
   converted from; conversion sometimes drops labels the source still
   holds.
4. **SPSS syntax** (`.sps`). Label commands in SPSS's own language.
5. **The DDI codebook** (`.xml`). The machine-readable codebook that
   shipped with a Nesstar delivery.

**Completeness status.** What the label check says about one variable:

- `complete` — labelled, and every observed code has a meaning.
- `no_variable_label` — the one-sentence description is missing.
- `partial_value_labels` — some observed codes have no meaning.
- `no_value_labels` — it looks like a category and no code has a
  meaning.
- `string_coded`: the values are **stored as text**. A note, not a
  missing label. When they look like numbers the fix is to destring; for
  text codes such as "M"/"F" the fix is to encode.

## Remote runs

**Run request.** A file under `runs/requests/` asking another machine
to run one allowlisted command on one survey. Written by
`request_run.py`, delivered by git.

**Consent data-prep.** The consent that a **run request** records in its
field `billable_ok` for the model steps of the data prep. It admits two flags
of harmonization-prep: `--classify-live` and `--assemble-live`. The flags
start the dataset classification, the key search and the joins. A person
records the consent with `request_run.py --allow-billable data-prep`. It is a
different consent from `labels`, which admits the label flags.

**Watcher.** The small program on the running machine that pulls,
runs pending requests with no keyboard attached, and pushes the
results back. Started by the operating system's scheduler, not by a
person.

**Run result.** The folder under `runs/results/<id>/` a finished
request produces: the full console output, a small status file (exit
code, machine, times), copies of the run's own reports, and the
watcher log for that request (`watcher.log`).

**Progress snapshot.** A saved observation of a run that has not
finished: its last reported stage, when the watcher checked it, when
console output last changed, and the output saved so far. The Mac
sees it after a pull. An old snapshot does not establish whether the
other laptop is still working or has stopped.

**Brief.** The one-page summary (`brief.md`) the watcher writes into
each run result before it is pushed: the verdict, the state words
from the console, the headline numbers, and each carried-back file
labelled "this run", "from an earlier run", or "dates rewritten".
The headline numbers come only from files the run itself wrote.

**Mailbox status.** A report built from local files only
(`mailbox_status.py`): the pending requests with their age, the
arrived results with each brief's verdict line, the last lines of
each machine log, and the watcher's heartbeat. Everything is true as
of the last pull; the other machine may hold newer entries.

**Heartbeat.** One small file on the running machine
(`runs/.last_tick.txt`) that the watcher rewrites at every tick it
owns: started, finished, crashed, or stopped by a failed pull. It
stays local and is never pushed. It answers "is the robot alive?" at
a glance. A tick that leaves because another tick is still running
does not touch it; the running tick owns it.

**Watcher log.** The watcher's own record of its work. It is a
different record from the pipeline output. The running machine keeps
every watcher line, and every line that git prints for the watcher,
in `runs/watcher.log`, with a time stamp. That file stays local. Each
run result also holds a `watcher.log`: the start of the tick, the
pull, and the watcher lines for that request. It never holds the
pipeline output, because `console.log` holds that. Under
`--status-only` the result file is `watcher.local.log` and stays
local. The watcher removes passwords and GitHub tokens from every
line before it writes the line.

**Machine log.** The file `runs/watcher/<machine>.log` that the
watcher commits and pushes, so that its watcher log reaches the other
machine. `<machine>` is the computer name with only letters, digits,
dots, underscores, and hyphens. The file holds the lines of every
tick that did something, for example a run, a failed pull, or a
failed push. A quiet tick (a clean pull and nothing to run) is not
copied. The file keeps the newest 2000 lines, and it arrives only
with a push.

## Calculations

**Calculation.** A short Python program that an agent writes and
`run_calculation` runs on one dataset in the **calculation process**. In each
chat with a person a calculation has no time limit: the four chats of the
survey, wba, the **card conversation** and the general agent (since
release 26; before, the limit was 360 seconds, and 120 seconds in wba). Every
40 seconds that it still runs, the person sees a line, and code checks for a
**stall**. The default limit of 360 seconds holds only for a caller that
gives no check interval. The agent gets what the program prints, at most
6,000 bytes. The readiness chat (its readiness, prep and plan stages), wba,
the **card conversation** and the general agent have the tool. The **find session** and the **fill
session** of a **section run** do not (CHANGED 2026-10-08; owner: "ok yes
please remove that tool out of find and fill"). In the chats and wba the
agent names a data file of the survey or the workspace. In the harmonization
sessions the program always reads the confirmed assembled dataset, and the
row keys and identifiers hold the numbers 1 to N in place of their values.
At most 5 calculations run in one turn: one message of the person, or one
find or one fill. A sixth call in the turn runs nothing. Added on 2026-10-07
(owner: "We need that for sure and maybe we should prioritize that before
the others").

**Calculation guard.** The checks around a **calculation**. Before the run,
a static check reads the code. The child process gets a small environment,
only the variables that Python, pandas, pyreadstat and numpy need, so the
code cannot read a token or an AZURE_* value that the parent holds. During
the run, an audit hook blocks a write outside the **calculation scratch
folder**, a delete, a rename, another program, the network, native code and
the household list, also after a typed yes. The hook refuses a directory
file descriptor and any delete, rename or write that passes a `dir_fd`,
because a `dir_fd` makes a path land outside the scratch folder. The readers
and writers that open a file in C, where the hook sees nothing
(`to_parquet`, `to_feather`, `to_orc`, `to_hdf`, `HDFStore`, `read_html`,
`read_xml` and the readers and writers of pyreadstat), check their path by
the same rule, under each name that pandas gives them (`pd.read_html` and
`pd.io.api.read_html` are one function). The child does not load pyarrow,
lxml, h5py, polars or duckdb at all, because they open files in C through
many entry points (`OSFile`, `memory_map`, `pyarrow.fs` and each writer
class). So a calculation cannot write or read a parquet, feather or ORC
file. In a masked mount (the find, the fill and the [s] card conversation)
the code reads only the Python installation, and after a typed yes the
survey. Since release 26 the card conversation and the general agent run
flagged code with no question, so there the code can read the survey. The
hook refuses a reread of the dataset file and of its **local copy** there
in each case, because the file holds the real identifiers and the loaded
frame holds the numbers 1 to N. The scratch folder is not readable there, because the
readiness chat writes in it too. The guard stops model mistakes and plain
injections from survey documents. It is not a sandbox: deliberate,
obfuscated code can get past an audit hook, and the **calculation log**
keeps every code. Once the guard is armed, the calculation imports only the
standard library (minus modules such as readline and sqlite3), the packages
that are already loaded, and a short list that pandas uses. Any other module
stops with ModuleNotFoundError. pandas and numpy already load ctypes,
socket, subprocess and mmap, so the audit events guard what they do. Every
SQLite connection is refused. In a masked mount, the frame is copied after
the mask, so no column holds the real identifiers in memory. Code that
attacks the guard itself can get past it, so the **calculation change
check** reports a change in the survey folder, with the limits that its
entry names.

**Calculation change check.** The check of the main program around each
**calculation**. Before and after the run, it reads the files of the survey
folder (or of the wba workspace), except the **calculation scratch folder**
and the folders named Work, where the program writes its own logs and cards.
The dataset file of the calculation counts, also in Work. For each file it
reads the size, the modification time, the mode and the inode, and on macOS
and Linux also the change time, which a process cannot set. The code of the
calculation runs in another process and cannot reach it. When a file is new,
gone or changed, the reply and the screen show a WARNING with the files. The
calculation log records them, and the tool is off for the rest of the
session. In a harmonization run, the WARNING is a flag line, and the tool is
off for the rest of the run (the find, the fill and each [s] card
conversation). A Ctrl-C during the run and a false status line from the code
do not stop the report, but a Ctrl-C in the moment when the main program
reads the files after the run can lose it. After a Ctrl-C the model gets no
reply, but the screen line and the log entry stay. When the program ends
while a calculation runs (a normal end, or a Ctrl-C), it kills the
calculation and reads the files once more. It also waits for a report that a
worker thread already writes. A signal can end the program with no clean-up
(a closed terminal window, a kill). Then the calculation ends by itself,
because its **parent watch** sees that the program is gone (since
release 26; before, its pipe from the program closed). A calculation that has a time
limit also ends by itself 10 seconds after the limit, for example when the
program is stopped. A calculation of the card talk has no time limit. One
long step in C code delays both ends, up to the time limit plus 10 seconds.
The check has these limits. It does not undo a change. It does
not see a change outside that folder. Above 100,000 entries in the folder,
it reads only the folder of the dataset, and a large wba workspace can pass
this limit. It reads the files when the run ends, so it does not see a later
change by a process that the code left behind. On Windows the change time is
the creation time, so it does not see a rewrite with the same size that puts
the old modification time back. Another program that writes in the folder
outside Work during a calculation also gives the WARNING. When a signal ends
the program with no clean-up, nothing reads the files once more, so a change
during that run gets no report.

**Calculation flag.** A line that the **calculation guard** marks before
the run: a write, a read of another file, another program, the network,
native code, or an import of a module by its name
(`import_optional_dependency`, `import_module`). CHANGED (release 26;
owner, 2026-11-15 and 2026-11-16): in each chat with a person, code with a calculation flag runs
with no question (the option **flagged** "run"), and the calculation log
keeps the answer "not asked". The code can also read the other files of the
survey. With the option "ask", a person at the keyboard sees the code and
the flags in the red box and can type yes to run it. With no person (a find,
a fill, the second look, or a chat with no keyboard), the code does not run,
and the answer names the line. Code with no calculation flag runs with no
question, and one dim screen line names it.

**Calculation scratch folder.** `<Work>/calc_scratch` of a survey, where
`<Work>` is the survey's Work folder (the Work folder of the newest
`_A_GLD` folder, or `<survey>/Work`), and `.wba/calc_scratch` in wba. The
only folder that a **calculation** can write in. It is not in
`Work/harmonization-prep`, because a folder there makes the next readiness
chat read the prep folder. The first run makes it.

**Calculation log.** `calc_log.jsonl` and `calc_log.md`, beside the other
logs: the readiness metadata folder in the readiness stage, the prep folder
in the prep and plan stages and in the harmonization sessions, and `.wba`
in wba. One line per call, refusals included: the code, the dataset, the
**calculation flags**, the answer, the status and a checksum of the reply.
It never holds the output, and it holds no code that has the shape of a
password, a token or a key.

**Last step.** The last step that a calculation finished, for example "data
loaded". The update line of a calculation and the stalled answer name it.

**Stall.** A calculation of a chat that used no processor time in two checks
in a row, at least 80 seconds. A calculation process that gave no report at
all in that time is stalled too. A calculation that still loads the data is
not a stall: its update line ends with "The data is loading." The agent then
gets the answer "stalled" with the last step and the last stack dump. The
agent ends the calculation with **stop_calculation** or sends new code
(`calc.Calculator._watch`). A result that ends after the stalled answer comes
back at the next call.

**Calculation process.** The Python process that runs the code of
`run_calculation`. It stays open while the program runs. It loads the data
one time, from the **local copy**, and runs one calculation after another.
Each calculation gets its own copy of the data and of the labels. Each
dataset and mask gets its own process. At most two stay open, and the one
that was used least recently ends first. Escape, the time limit and
**stop_calculation** end it. Added in release 26.

**Local copy.** A copy of one data file in the **session folder**, in the
temporary folder of the account, outside the survey folder and OneDrive. The
**calculation process** loads the local copy, not the file in the survey.
The program makes it at the first calculation, makes a new one when the file
changes, and deletes it when the program ends. A crash can leave it, and the
**sweep** of the next start deletes it. No copy is made when the temporary
folder lies inside the survey folder, or when the disk has less free space
than the size of the file plus 200 MB (an invented margin). The module
`Codes/tools/calc_local.py` makes it. Added in release 26.

**Session folder.** The folder `gld-calc/<survey>/<pid>-<time>` in the
temporary folder of the account. It holds the **local copies** and the job
files of one program run. Its name holds the process id of the program (the
number that the system gives to a running program) and the start time in
UTC, as YYYYMMDDHHMMSS. Its file `owner.json` holds the process id and the
start time too. On macOS and Linux it has the mode 0700.

**Sweep.** The check that the calculation tool runs when it starts a
**session folder**. It deletes each session folder whose program no longer
runs. A session folder with no readable `owner.json` stays for 24 hours, and
then the sweep deletes it. The 24 hours is an invented limit.

**Parent watch** (calculation). The thread of the **calculation process**
that ends the process when the program that started it is gone. It uses the
process id `parent_pid` of the job file. On Windows it waits on a process
handle. On macOS and Linux it reads the parent process id every 2 seconds. It
reads no pipe. Added in release 26.

**Fallback encoding** (calculation). The encoding that the calculation uses
for a `.dta` whose text is not UTF-8. The order is the default, then cp1252,
then latin1 (`calc_child.DTA_ENCODINGS`). The log keeps it in the field
`encoding`, and `read_data` keeps it in `read_encodings`. One dim line names
it one time for each dataset. A `.sav` file gets no second try.

**Flagged** (calculation option). The rule for a calculation with a
**calculation flag**. "ask" (the default) asks the person for a typed yes.
"run" runs the code with no question, and the log keeps the answer "not
asked". The chats with a person use "run". The **calculation guard** holds
in both forms.

**`read_data`.** A helper in the code of a calculation. `read_data(path,
columns=None)` loads another data file of the survey folder or the wba
workspace by its path inside that folder. It gives a frame of the codes. It
checks the path before the read, and the **calculation guard** checks each
read. A find and a fill refuse it.

**`stop_calculation`.** The tool that ends a calculation that stalled. It
takes no input, and it runs with no typed yes. It returns a result that
ended after the stalled answer. The four chats of the survey, wba, the card
conversation and the general agent have it.

**Small cell.** A group or a value that fewer than 5 rows have. It can
point to one person. The helper `fold_small` puts each such group into
one other line.

## Conversion

**Upgrade.** Turning a file the pipeline cannot read into one it can:
old Word files into `.docx`, a broken `.xls` into `.xlsx`, slides into
a PDF, a Nesstar container into Stata datasets. The original is always
kept (moved into `Doc/Technical/Archive` or `Doc/Questionnaires/Archive`,
see Archive folder), nothing is ever overwritten, and
document macros are switched off during the conversion.

## Stata in the loop

**Guarded Stata run.** A Stata batch run behind one typed yes. Five parts
protect the delivered data: the raw data files are made read-only by the
operating system for the run; the code is screened as text and shell
escapes, saves into real folders, and do-file chains are refused; the run
is confined to a scratch folder in the **prep folder**; the whole survey tree is
inventoried before and after; and the log records everything. A guarded
run starts in one place only: the Stata run of assembly.do.

**Stata run of assembly.do.** Stata runs `assembly.do` as a guarded run,
behind a typed yes, in the assembly step of harmonization-prep and in the
prep chat's `run_assembly_do`. Python plans and Stata merges: Python
never appends, merges or saves a dataset. The pipeline reads the log
back: whether the run succeeded, and for each merge the rows with
`_merge == 1`, `_merge == 2` and `_merge == 3` and the rows after it. A
check run saves nothing. The final run saves the assembled dataset in the
survey's **prep folder**, `Work/harmonization-prep/assembly`, and never on
the short drive alias. Stata creates that folder when it is missing, in a
guarded run and in a run by hand, and Python does not. It never shows a
data value. The Stata logs and scratch are in
`Work/harmonization-prep/stata_scratch`.

**Template locals.** The locals of section 1.2 of the GLD harmonization
template, `GLD_Harmonization_Template.do`: `server`, `country`, `year`,
`survey`, `vermast`, `veralt`, `level_1`, `level_2_mast`, `level_2_harm`,
`path_in_stata`, `path_in_other`, `path_output` and `out_file`.
`assembly.do` opens with the template's section 1.1 and section 1.2, with
these names in this order and the survey's real folders as values. Its
section 1.3 adds one local, `path_prep`, the survey's prep folder, built
from the same chunks. The steps read every raw file as
`"`path_in_stata'/<file>.dta"` and save in `"`path_prep'/assembly"`. A
survey whose folders do not fit the template keeps the names, and a
one-line comment above a changed value says why. The guard reads the
locals back and refuses a do-file whose `path_in_stata` is not the
survey's `Data/Stata` or whose `path_prep` is not the durable prep folder.
A harmonizer can paste section 1.3 into a template do-file unchanged.

**Keep rule.** What one merge keeps, typed by a person after the check
run: `3` keeps the matched rows, `1 3` also the master's rows with no
match, `2 3` also the using file's rows with no match, and `1 2 3` every
row. `assembly.do` carries it as `keep if inlist(_merge, ...)` right
after the merge, then `drop _merge`. A suggestion is shown, for example
`1 3` for an m:1 join to a lookup, but it is never applied without a
typed answer. A rule records the `_merge` counts it was typed from. A
rule that drops rows changes the counts of the later merges, so Stata
counts those merges again before a person types their rules. A rule
typed before any Stata run counted its merge never reaches a save.

**Merge investigation.** The hunt for a connection the static check
could not see. The agent measures it with the Python tools, which ask
nothing, and gives the evidence for a join before it proposes one: a
variable label, questionnaire text, or a lookup file's shape, with the
counts it measured. The chat once had its own Stata verbs for this
(`run_stata`, `record_hypothesis`, `record_outcome`). They are retired.
An old `merge_investigations.json` stays readable.

**Playbook.** The written procedure the chat follows for a merge
investigation (`Environment Prepping/merge_investigation_playbook.md`):
when to start, what to measure first with which Python tool, what counts
as evidence, and when to offer the Stata test of assembly.do.

## The pipeline's own files

**Pipeline repository.** The folder that holds this pipeline: `Codes`,
`Environment Prepping`, `wba`, and the `.md` files at its top, such as
this glossary. The chat agent can read these files to explain what a step
does. It cannot change them in place. It can propose a code change.

**Code change.** A change to the pipeline's own code that the prep agent
or wba makes when a person asks. It goes to GitHub as a pull request, and
it reaches the laptop only when the person pulls it.

**Working copy.** The separate copy of the repository where the agent
makes a code change: a git worktree outside the running checkout and
outside the survey. The editing tools never change the running checkout.
`run_code_tests` is different: it runs the agent's code with the user's
rights. That code can change any file the user can change, the running
checkout too, and it can read the saved GitHub sign-in.

**Agent branch.** The branch of one code change, named `agent/<name>`.
Only the code-change tools push to it.

**Pull request.** GitHub's page that holds a code change until a person
merges it. The agent opens one after a typed yes.

**Merge target.** The branch a pull request merges into. The person names
it and types it out. `main` is refused unless a setting allows it.

**Secret.** A password, an API key, or a sign-in token: text that lets a
program sign in as a person or a service. A file that holds a secret is
never shown to the chat agent, not even in part.

## Comparing two years (harmonize-compare)

**harmonize-compare.** The command
`harmonize-compare "<survey 1>" "<survey 2>"`. It compares the raw
variables of two years of one survey and says how much of the GLD
harmonization of survey 1 the new year can reuse. It writes the **reuse
plan** and its report. Since 2026-10-21 it asks once, then one paid agent
makes the **reuse assessment**. With `--local` it makes no model call, as
before.

**Reuse assessment.** The recommendation of one paid agent for each GLD
variable of the **new year**: an **assessment route**, the reason, the
**source mapping** and the changes. The agent reads the previous do-file,
the column profiles of both years and the survey documents. It approves
nothing: each result still gets its card and the person's approval. The
command saves it as `assessment.json` in `Work/harmonization/reuse`. Its
inputs are the reference do-file, the raw files of both years and the
documents that it read or cites. When one of them changes, the saved
assessment still loads with an **assessment flag**, and a new paid
assessment is a question.

**Assessment route.** The route of one GLD variable in the **reuse
assessment**: `reuse` (equivalent inputs, the same construction),
`reuse_renamed` (equivalent inputs under new names), `reuse_recoded` (the
same approach with a map of changed response codes), `fill` (the sources
are known, the construction needs Fill), `find_fill` (Find, then Fill),
`unresolved` (the evidence cannot decide) and `unavailable` (no usable
source). The cards show each route in plain words, for example "Known
sources; revise the construction" for `fill`.

**Source mapping.** One line of the **reuse assessment**: a raw input of
the previous construction and the current columns that hold the same
information, for example "Sex -> Gender".

**Assessed sources.** The current columns that the **reuse assessment**
names for a variable with the route `fill` or a reuse route. The
harmonization run does not run Find for that variable: a **reused card** or
Fill uses these columns. A source with no unique assembled column goes back
to Find, with one flag line.

**Assessment flag.** A flag in one decision of the **reuse assessment**. A
check of evidence writes it and saves the decision. These checks are a cited
page that the agent did not read, a cited page or program line past the end,
and an input of the previous construction with no **source mapping**. An
input that changed after the assessment writes one too. So do a reuse
decision that adds a source or needs adjusted sources (the variable then
goes to Fill), and a better source that a new-source finding names for a
reused variable. The flag shows in `report.md` and in the **REUSE block**,
and it never blocks an approval.

**REUSE block.** The block of a card that shows the **reuse assessment** of
its variable: the recommendation, the reason, each **source mapping**, each
change, the new-source and shared-setup findings that name the variable, one
line that says what the run did (for example "Fill got the assessed sources,
and Find did not run.") and each **assessment flag**. A flag line also shows
when the proposal reads other columns than the **assessed sources**. The run
writes the block only when the run used the assessment. A card whose
assessed source the run refused has none, because Find chose its source.

**Reference year.** Survey 1 of harmonize-compare: the year whose GLD
do-file gives the **reference logic**. The newest GLD folder gives it: the
highest master version, then the highest A version.

**New year.** Survey 2 of harmonize-compare: the year that needs a
harmonization. The command never reads its GLD do-file or its harmonized
file, because they are the answer key.

**Reference logic.** The `*<_var_>` block of each GLD variable in the GLD
do-file of the reference year, with the later lines that change the
variable (a `replace` after the block, or a loop over a local list).

**Raw input.** A column of a survey file that the do-file loads with
`use`, `merge` or `append`, and that a block reads. Its **role** is
`value` (its codes become the output), `condition` (an `if` test),
`context` (a sort, group or merge key) or `helper` (it reaches the block
through a helper that an earlier line makes).

**Main source.** A **raw input** that reaches the value of the GLD
variable: it is in the value, or in a test that decides the value (2026-10-26).
When the reader cannot tell, an input is a main source.

**Helper input.** A **raw input** that is not a **main source**: the block
reads it only in a universe (a test that leaves the variable missing, such
as an age limit), in the test of a line that copies a column, or as a sort
or group key. The test of the scope of a block that this system compiled
(`gld_scope1`) is a universe too. A test that leaves the variable missing,
or the test of a copy, is a universe only when no later line writes a value
that is not missing into the variable. A later line such as `replace
lstatus = 3 if lstatus == .` fills the missing rows, so the test decides
the value, and its columns are main sources. A change of a helper input
gives no review (2026-10-26).

**Shared input change.** A changed **raw input** that some GLD variables
read only as a **helper input**. The harmonize-compare page names it once,
in the block "shared input changed", with the variable whose **main
source** it is and the variables that use it as a helper (2026-10-26).

**Converter name.** The name `_v1`, `_v2` and so on that Stata's
`import spss` gives to a name longer than 32 characters. The bridge maps it
back to the source name by position.

**Match code.** The kind of one raw variable across the two years: SS
(same question, same name), SR (same question, new name: a rename), NS
(new question, same name: the name was reused), NN (added) and DR
(dropped). The owner's four cells are SS, SR, NS and the pair NN and DR.
SR is a flag: its record has the severity `flag`, the plan gives the
reason SR, the page shows each renamed variable in **source group** 3,
and NOTES of a reused card names each rename. NN is a flag too
(2026-10-09): the page lists each **new source variable** in source group
4.

**Change code.** A change inside a kept question: C1 (the code list or the
value labels), C2 (the missing share), C3 (the storage or the unit), C4 (a
sharp move in the statistics, with the **test for each code**) and C5 (the
label words). C1 to C4 are flags. C5 is a note, and the plan makes it a
flag on a raw input that a block uses.

**Test for each code.** A code with 2% or more of the answers in either
year whose share moves by 5 percentage points or by a factor of 2 gives
C4.

**Expected change (E).** A change that the year itself explains, on an
input of the ID, time or weight blocks. E excuses only the expected
pattern: the year moves by the gap of the two years, the quarter code
moves by one constant, the month keeps its codes, and a weight keeps its
storage and its total checked.

**Reuse class.** The class of one GLD variable: `reuse` (the inputs are
stable), `reuse_renamed` (stable under new names), `review` (a flag or a
check), `redo` (an input is gone or holds a new question) and
`built_by_code` (code builds it in every run).

**Reason code.** Why a variable is not `reuse`: the raw codes above, L1 (the
logic tests a code that the new year does not have), L2 (a new code that
the logic does not map), X1 (no block), X2 (a name or a macro that the
reader cannot place), X3 (the reference leaves the variable missing), X4
(the block reads a **converter name**), H1 (a helper from a redo block) and
P1 (a **partner** is redo or review).

**Partner.** A GLD variable that must keep the same logic as another one:
firmsize_l and firmsize_u, unempldur_l and unempldur_u, wage_no_compen and
unitwage, lstatus and icls_v.

**Comparison record.** One raw variable of one year, or one pair of the
two years, in `comparison.json`: its match code, its change codes and
notes, the tests that ran, the aggregate facts of each side and the GLD
variables that use it.

**Reuse plan.** `plan.json` in `Work/harmonization/reuse` of the new year:
one entry for each of the 51 GLD variables of the first 9 agents (the plan
holds no **second-job variable**; the agent SEC always runs its own find and
fill), with its class,
its reasons, its raw inputs, its block and a card source. Its companion
`comparison.json` holds one **comparison record** for each raw variable,
and `report.md` is the readable report.

**Card source.** Who makes the card of a variable in the run, as the
**reuse plan** says: `code` (a **reused card**), `agent` (the find and the
fill of its agent, as before) or `built_by_code` (the code path of before).
An `agent` entry says why in one sentence.

**Closed form.** A block of the **reference logic** that the **translator**
reads: a constant, a copy of one **raw input**, or a recode or a chain of
one raw input. After its value lines the block may clear the variable with
a test that reads only GLD variables. Any other line makes the block not
translatable.

**Translator.** The code that turns a block in a **closed form** into a
**draft** (`compare_translate.py`). It keeps Stata's rule for missing
values: a missing number is larger than any number.

**Draft.** The closed-language parts of a **reused card** in the **reuse
plan**: the strategy, the raw input, the mapping rows, the missing codes,
the scope and the GLD variables of the scope. It holds codes and fixed
values of the block, and no data row.

**Fidelity gate.** The check that harmonize-compare runs on each **draft**
before it gives the variable the **card source** `code`. It runs the draft
on the raw rows of the **reference year** and compares the result with the
harmonized file of that year, row by row. Below 99.9% equal rows, the
variable goes to its agent.

**Reused card.** A card that code builds in the harmonization run from the
**draft** of the **reuse plan**. Its attempt has the origin `reused`. Its
card says "reused from GEO 2023 V03, lines ..." and has the keys [a], [s],
[k] and [c].

**Code approval.** The approval that code saves for a **reused card** in
the card pass of the whole run, with no card on the screen. A card gets it
when its fidelity gate passed, its REUSE block has no flag, no new-source
finding names its variable, its checker status is pass, and its stored
benchmark rows have no year flag and no gap over 10 points. The attempt
holds the normal `approval.json` and the record `code-approval.json`, which
names the reference survey and the gate. The do-file, the resume and the
counts treat it as an approval. One green line at the end of the run counts
the code approvals, and the review question opens such a card again. A
decision of the person replaces it. Added on 2026-10-27 (owner, 2026-10-26:
"approved in the end"). CHANGED (2026-10-27, the card agent marks): the
card log records it as the event `code_approval` of the actor code, with
the reference survey, the gate counts and the hash of the plan entry. It
was an `approved` event of the person.

**Run page.** The page that harmonize-compare shows after the paid
comparison: the plan page of the whole run of the new survey with the
reuse block, and the question "Do you want to begin harmonization of
<survey>?". A yes starts the whole run in the same process. Added on
2026-10-27.

**New-source route.** The route of a variable that a new opportunity or a
better source of the **reuse assessment** names: the variable goes to Fill
with the new column among its assessed sources, and its plan entry holds
`new_source: true`. It never gets a **reused card**. When prep did not
assemble the column, Find looks for the source. Added on 2026-10-27.

**Out-of-date plan.** A **reuse plan** with no **reuse assessment** (the
free plan of `--local`) whose raw files of the new year or whose reference
do-file changed after harmonize-compare wrote it. The run then builds no
**reused card** and says "The reuse plan is out of date. Run
harmonize-compare again." A plan with a reuse assessment does not go out of
date. A changed input gives an **assessment flag** on each variable that
cites it, and that variable gets no reused card.

**Source group.** One of the five groups of the harmonize-compare page. Each
agent variable is in one group, the group of its most serious **raw
input**: 5 lost source (an input is dropped, DR, or its name now holds a
new question, NS), 3 changed source name (SR), 2 same source name with
changed content (a change code or the reason L1 or L2), 1 same source name
(SS), and 4 no source in the reference year (the variable has no raw
input). The groups come from the **reuse plan**, never from the words of a
name.

**New source variable.** A raw variable of the new year with no partner in
the reference year (match code NN). The page lists it with its label in
**source group** 4, and the agents read it in the find. Code never pairs it
with a GLD variable. Since 2026-10-26 the label is a **free label** when one
exists. After the **reuse assessment**, the page also gives the outcome of
the agent, the GLD variables that the column may code and a flag for a new
opportunity. A variable that a new opportunity names goes to Find and Fill.

**Free label.** A label of a new source column that needs no model call:
the variable label of the data, a label of the label review of prep
(`Work/harmonization-prep/labels/reviewed-labels.json`), or the label of a
codebook of the raw master (a DDI file, a workbook or a CSV file). The
first of these that has a label gives it.

## The evaluation

**Evaluation.** The command `harmonization evaluate --list <file> --requests
N`. It runs prep, the agents and a **judge** on copies of surveys that the
team already harmonized, and it compares each proposed do-file with the
**team do-file**. Added on 2026-10-29 (owner: "propose the do file then
compare the do file then evaluate").

**Evaluation list.** The text file that the **evaluation** reads, with one
survey folder on each line. A blank line and a line that starts with # do
not count.

**Batch folder.** The folder `<list name>-eval` next to the **evaluation
list**. It holds batch.json, the copies, the results of each survey, the
**summary page** and the **lessons page**.

**Copy (of a survey).** The raw master of a survey in `copies/<survey>` of
the **batch folder**, beside a GLD folder that holds only Work. It holds no
file of the team, so no agent can read the team's code.

**Team do-file.** The do-file of the team in Programs of the newest GLD
folder of a survey. The **evaluation** uses it as the answer key, and only
the **judge** reads it.

**Answer screen.** The screen of the run of the **evaluation**. Code answers
each card and each question, so no person is at the keyboard. A card gets
[a], and it gets [k] when it refuses [a].

**Proposed do-file.** `proposed.do` in the results of a survey: the do-file
that the export of the **evaluation** wrote from the approved blocks. The
export starts no paid repair.

**Draft (of a variable).** The block of the last proposal of an agent
variable with no approval, in `drafts/<variable>.do`. The compare uses it in
place of an approved block and marks the proposal "draft".

**Compare mark.** The free result of the compare for one GLD variable: same,
different, proposal only, team only or no proposal. Comments, extra spaces
and the spaces around an operator or a comma do not count.

**Judge.** One paid session for each agent variable whose **compare mark** is
different or proposal only. It reads the two codings as coding A and coding
B, with no comment, and it does not know which coding is the team's. It
gives a **verdict**, a reason, a cause and a **lesson**, with at most 2
requests.

**Verdict.** The answer of the **judge**, with the two sides named: proposal
right, team right, both acceptable, both wrong or cannot tell.

**Lesson.** One general sentence of the **judge**. A lesson for the agents
comes from the verdict "team right" or "both wrong". A note for the team
comes from the verdict "proposal right".

**Fix line.** A line of a coding that picks single records. Code finds
three forms. The first compares an ID variable with a value of 4 or more
characters, such as a household number. The second sets every part of the
household or person key equal to a value. The third names rows by their
number with `in`. The **judge** gets "[a line that fixes single records,
left out]" in its place. The **review page** shows the line as it is.

**Review page.** `review.md` in the results of a survey. It shows each
variable with the **compare mark**, the **verdict**, the reason, the
**lesson** and the two blocks.

**Summary page.** `summary.md` in the **batch folder**. It has one row for
each survey, with the counts of the verdicts, the requests and the tokens of
the survey from its **token logs**, and the status or the stop of the
survey. The table "Tokens by step" gives the requests and the tokens of
prep, the run and the **judge** of the whole batch. Since 2026-10-29 the
Requests column counts the requests of all the steps. Before, it counted the
requests of the judge only.

**Token log.** The file that GLD_TOKEN_LOG names. It has one JSON line for
each model request: recorded_at_utc, input_tokens, output_tokens,
cached_input_tokens and usage. The usage is "reported", or "missing" for a
request that got no usage from the gateway (an error, a Ctrl-C or an answer
with no usage block), with 0 tokens. The input tokens include the cached
input tokens. The **evaluation** gives each start of prep, the run and the
**judge** its own token log in `results/<survey>/tokens/` of the **batch
folder**: `prep-<UTC time>.jsonl`, `run-<UTC time>.jsonl` or `judge-<UTC
time>.jsonl`. It adds up the lines into batch.json, and the lines of prep
are the requests that prep used (see **reservation**). When the lines of a
token log of the run or the judge differ from the requests that the step
counted, one flag line says so, and the batch goes on. A start that ends
with Ctrl-C gets no such compare. The token log is
separate from the daily meter of the home folder and from the **request
log**. Added on 2026-10-29 (owner: "Can we also calculate the tokens for
each request religiously so we have the total tokens").

**Reservation (of a step).** The most requests that one step of the
**evaluation** can use for a survey. Prep reserves 90n - 18 for n datasets,
the run 780 (120 for the doc map and 660 for the 10 agents; it was 718 and
598 for 9 agents before 2026-11-12), and the **judge** 2
for each agent variable, or 160 before the run lists the variables. A
survey starts a step only when the reservations of that step and of its
later steps fit in the requests that are left. After a step, the batch
counts the requests that the step used: the lines of the **token log** for
prep, eval.json for the run and judge.json for the judge. A step with no
such count counts its whole reservation. For prep, one line then says that
the batch cannot read the token log. Added on 2026-10-29.

**Lessons page.** `lessons.md` in the **batch folder**. It lists the lessons
for the agents and the notes for the team, by variable, with the surveys of
each one.

**Stopped step (of the evaluation).** A prep, a run or a **judge** that
stopped with an error or a refusal. The next start skips the survey with one
line, and `--retry` starts the step again. A stop at the request limit and
Ctrl-C are not stopped steps.

## Industry and occupation codes

**Code list.** The official list of the codes of one classification
version, such as `isic_4` or `isco_2008`. The pipeline uses the GLD
quality-check lists `isic_codes.txt` and `isco_codes.txt`. A copy is in
`Codes/tools/resources`, byte-identical to the GLD files.

**Code width.** The number of digits of a full code, from the survey's
documentation: 4 for a four-digit NACE Rev.2 or ISCO-08 code. A number
loses its leading zeros when it is stored, so the code 0111 is stored as
111. `analyze_gld_classification` pads every code on the left with zeros
to the code width before it tests a format. The call gives the width as
`width`. Without it, the tool uses the length of the longest code and
calls the width "inferred".

**Division.** The first two digits of an ISIC code, such as 01 (crop and
animal production) in 0111. For ISCO the same two digits are the
sub-major group.

**Two-digit rule.** The owner's rule for now, until the crosswalk step
exists: pad the code to its code width, take the first two digits, and
add "00". The format `two_digit` of `analyze_gld_classification` tests it.
With width 4, 111 gives 0100, and 1234 gives 1200. When only the leading
zeros are missing, the **full-detail rule** keeps every digit (build B3).

**Pad-direction warning.** The warning of `analyze_gld_classification`
when the codes have mixed lengths and the call gives no width. It counts
the codes whose division changes when the tool pads them to the width:
"the pad direction decides the division for N codes (M cases): use the
documented width". It shows at most 20 of those codes.

**industrycat10 count table.** The table on the industrycat10 card that
compares the count of each industrycat10 code (1 to 10) with ILOSTAT.
ILOSTAT gives the count of the ISIC sections of that code.

**ISIC version (isic_version).** The ISIC revision that the person approved
for the survey. It picks the ILOSTAT sections: ECO_ISIC4 for Rev. 4, and
ECO_ISIC3 for Rev. 3.1 and Rev. 3.

**Broad sectors.** The ILOSTAT shares of agriculture, industry and
services. The industrycat10 card shows them when ILOSTAT has no sections of
the approved ISIC version.

## What a model may see

**Bank gateway.** The World Bank's model service (maifactory). It is the
only place a model question goes. It needs `WB_TEAM_NAME`; without it no
model call is made. Its address must be `https` on `worldbank.org` or on a
host that ends in `.worldbank.org`. No personal API key is read anywhere.
A run signs in to it in one of two ways: the **Desktop sign-in** or the
**App sign-in**. Both go to the same gateway through the same checks.

**Desktop sign-in.** The bank's own user sign-in, `DesktopToken` of the
internal `itsai` package. It was the only sign-in before 2026-10-01, and it
is the default.

**App sign-in.** A sign-in with an application credential (client
credentials) through the `azure-identity` package. The credential is three
values, `AZURE_TENANT_ID`, `AZURE_CLIENT_ID` and `AZURE_CLIENT_SECRET`, in
the person's own **credentials file** or environment. The
token is for the scope `WB_AUTH_SCOPE`. App works only on the World Bank
network. It does not work outside the World Bank network, even on the VPN.
The secret is never shown, logged or saved by the tools, and never goes in
`config.json`.

**Credentials file.** The person's own `.env` file with the three `AZURE_`
values of the **App sign-in**. Its default place is
`~/.gld-readiness/credentials.env` (on Windows
`C:\Users\<you>\.gld-readiness\credentials.env`), next to `config.json`.
`WB_CREDENTIALS_FILE` names another file. It stays outside the repository:
`.gitignore` ignores `*.env`, and an App run warns when the file is inside
a git folder or a OneDrive folder.

**Sign-in question.** The question that each launch of
harmonization-readiness, harmonization-prep and harmonization asks once,
before any model step: "This run will use model tokens. Choose the sign-in
to the gateway: [a] App or [d] Desktop." The warning about the World Bank
network comes before it. `--sign-in` answers it with no prompt. A run with
no person at the keyboard takes `WB_AUTH_METHOD` and says so in one line.
The answer holds for every program the run starts. A launch that cannot
make a model call does not ask.

**Held client.** The one signed-in client of the **bank gateway** that a
process keeps in its memory. A new session of the same process gets it with
no sign-in while it is younger than 60 minutes. After 60 minutes, or after
the gateway refuses the token (HTTP 401), the next session signs in again.
The checks of the team name, the gateway address and the sign-in method run
for each session first. No file, no log and no variable of the environment
holds the client or its token. `wb_auth.shared_client` keeps it. Added on
2026-10-08.

**Gateway error.** An error of the **bank gateway**, not of the model: HTTP
429, 500, 502, 503 or 504, a connection error or a timeout. Code reads the
status code and the class names of the error and its causes. A server
error (500, 502, 503 or 504) in a harmonization session is sent once more
at once, inside the request limit of the session; a 429, a connection error
and a timeout are not. The prep chat and the readiness tools do not retry.
An error that stays is saved as an **interruption**, and the run stops with
one line, for example "The DEM fill stopped: the gateway gave HTTP 500. Run
the command again to retry it." Added in build B4a (owner: "Run the command
again to retry it.").

**Interruption.** The status "interrupted" of the receipt (failure.json) of
a model attempt that a Ctrl-C or a **gateway error** stopped. A gateway
error also writes `interruption` ("gateway") and `gateway_status` (for
example "HTTP 500"). An interrupted attempt gets no unresolved card: the
rerun repeats its fill or session by itself. A receipt with the status
"failed" whose error type is a gateway error of the openai library
(written before build B4a) counts as an interruption too. Added in build
B4a.

**Value shape.** What `value_shapes` shows instead of a value: every letter
becomes A, every digit becomes 9, a symbol that stands for a letter or a
digit (a circled letter, a trade mark sign) is masked the same way, and
every other character stays. A run of
four or more is written with its length, so `0012345` is `9{7}` and
`2024-01-15` is `9{4}-99-99`. A shape seen in fewer than 5 rows is not shown
on its own; it is counted in one "other shapes" line.

**Row preview.** What `preview_rows` sends: the first rows of a dataset
with their actual values, at most 15 rows and 25 columns. It is the sneak
peek at real rows. It sends values, so a chat uses it when the person wants
to see real rows, and uses `describe_dataset` and `value_shapes` for the
shape of a dataset.

**Tools that send values.** The chat tools whose answers hold data values.
`preview_rows` sends the first rows of a dataset. `tabulate_column` sends
a column's values with their counts, and `analyze_gld_classification`
sends the ISIC or ISCO codes that match no code list, and at most 20
example codes of its **pad-direction warning**. `profile_dataset` and
`compare_datasets` send the smallest, largest, mean and median of a column.
`variable_profile` sends each variable's mean, smallest and largest value,
and the codes of each categorical variable with their counts.
`read_document` and `search_document` send the rows of a .csv, .tsv or .txt
dataset, and `read_document` sends the rows of an .asc dataset too.
`inspect_file` sends the first bytes of a text file or a document outside
a `Data` folder, so a .csv or .txt dataset kept outside `Data` sends its
first rows (see Data rule). wba's `read_file` sends any file as raw text,
and its `run_command` sends what a command prints. `run_calculation` sends
what a **calculation** prints, at most 6,000 bytes per call, so it can send
any value or row of one dataset. The reports the chats read hold
values too. `describe_dataset` and `value_shapes` send no data value.

**Data rule.** The rule on `inspect_file` that decides whether an answer
may hold a file's content. A file under a `Data` folder, a file with a
survey data extension such as `.dta` or `.sav`, a link that points at
either, and every binary file that is not a document format the pipeline
reads give only their type, their size and their checksum. The rule is in
the tool, so a model cannot ask its way past it.

## Knowledge-base changes

**VAR page.** The page of one GLD variable:
`Environment Prepping/GLD Schema/<module>/VAR-<variable>.md`. Its five rule
sections (Definition, Construction notes, Consistency checks, Escalation
triggers and Common mistakes) go into the contract of the variable. Every
agent of the variable reads that contract, for every survey.

**Pin.** The commit whose VAR page the contract of a variable reads.
`schema-sources.json` names it in `source_overrides`, one entry for each
variable. Since 2026-10-09, every active variable has a pin. A change to a
VAR page reaches the agents only when the pin moves to a commit that holds
the change. A pin on the branch harmonization-2 must stay in the history of
that branch. A squash or a rebase of a pull request gives the page commit a
new hash, and `test_kb_pins.py` then fails.

**Knowledge base.** The VAR pages and the policy statements of
`Environment Prepping/GLD Schema`. Every agent of a variable reads them as
its contract, for every survey.

**KB change.** A change to the knowledge base that an agent proposes and a
person approves with a typed yes. It goes to GitHub as a pull request into
harmonization-2. It is for future surveys. It never changes the card of
the current survey. `Codes/harmonization/kb_change.py` makes it.

**KB branch.** The branch `kb/<date>-<variable>` that holds one KB change.
Code makes it on GitHub with the push. The tool never reuses or replaces a
branch: a second change of the same day and variable gets `-2`, then `-3`.

**KB draft.** The KB change before the push: two commits in a separate
working copy under `%LOCALAPPDATA%\gld-kb-changes` (or the setting
`GLD_KB_CHANGE_DIR`), never in the running checkout. Old drafts stay.

**Page commit.** The commit of a KB change that changes only VAR pages.
The pin names this commit.

**Pin commit.** The commit after the page commit. It holds the pins, the
statements, the generated contracts and the KB record. A KB change of
statements only has this one commit and no pin.

**KB record.** The two files of a KB change in
`Environment Prepping/GLD Schema/kb-changes/`: `<name>.json`, the
structured change with the person's words, and `<name>.md`, its
plain-language entry. The rules of CHANGELOG.md (rule 5) send the entry of
a KB change there.

**Free chain.** The checks C0 to C8 that every KB draft runs before the
question: the base builds to itself (C0), the build, the audit, a second
build, the fixture, the page check, the tests that read the knowledge base
(`KB_TESTS`) and the check of the allowed files and bytes. No step calls a
model. A failed step stops the draft, and nothing leaves the laptop. C7
runs each test file in its own pytest process, with 900 seconds for one
file and 2400 seconds for all files. Up to four files run at the same time
(half of the processors, at most four). The files start in the order of
`KB_TESTS`, and the counts and the outputs keep that order.

**Progress line.** One line of the free chain on the screen: the name of a
step and "started", or the name and the end with the seconds, for example
"C0 base check: passed (24.2 s)". The end is "passed" for a check, "done"
for a git step (the fetch, the worktree, a commit) and "stopped" when the
step stops the draft. C7 also prints a progress line for each test file,
for example "C7 tests: file 5 of 33 test_x.py: 12 passed (3.1 s)". A
stopped run shows how far it got.

**Redraft.** A new draft of a recorded KB change from the newest
harmonization-2, on a new branch. Use it when a KB pull request conflicts:
`python Codes/harmonization/kb_change.py --redraft kb/<name>`. It is free
until the typed yes.

**KB dry run.** `python Codes/harmonization/kb_change.py --dry-run`. It
drafts one INVENTED KB change with the whole free chain and pushes nothing.
It prints the time of each step, the line ends and the UTF-8 check of the
changed files, the git on PATH, and whether the GitHub sign-in can open a
pull request. It opens none. While it runs, it prints a **progress line**
for each step at once. It has 3000 seconds from the fetch to C8, so it
stops itself and reports before the mailbox command `kb-dry-run` stops it
at 3300 seconds.

**LF line ends, CRLF line ends.** The bytes that end each line of a text
file. LF is one byte ("\n"), the line end of the Mac and Linux. CRLF is two
bytes ("\r\n"), the line end of Windows. The repository keeps every text
file with LF line ends (`.gitattributes` says `* text eol=lf`). Python on
Windows writes CRLF line ends unless the code asks for LF
(`newline="\n"`), so each writer of the knowledge-base chain asks for LF.

**Git object name.** The name of one file in one commit, in the form
`<commit>:<path>`, for example
`b01a198:Environment Prepping/GLD Schema/SUR/VAR-isced_version.md`.
`git show` reads the file with it. The path must have "/" between the
folder names on every system. Windows writes a path with "\", and git then
does not find the file (exit code 128). In the knowledge-base chain, each
git object name comes from `git_object()` of `schema_catalog.py`, which
puts "/" in the path.
