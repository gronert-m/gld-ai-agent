# GLD template adapter

`template_adapter.py` converts a locally validated proposal to Stata construction
commands inside the matching official template block. It makes no model call,
does not execute Stata, and does not turn a proposal into a human approval.

The vendored official template and its source commit/hash are in `templates/`.
The adapter checks the pinned bytes before using the default template. Standard
variable labels, value-label definitions, note tags, cleanup statements and
housekeeping come only from that template. `canonical_label` is never used to
replace a standard label.

```python
from template_adapter import render_proposal, render_template

# Display one variable's exact tagged block.
trusted = {
    "available_columns": assembled_columns,
    "expected_survey_id": survey_id,
    "expected_input_revision": verified_input_revision,
    "expected_shared_payload_sha256": verified_shared_payload_sha256,
    "proposal_schema": exact_task_output_schema,
    "approved_dependencies": {
        # Only an already human-approved result can satisfy a dependency.
        "age": {"survey_id": survey_id,
                "input_revision": verified_input_revision,
                "shared_payload_sha256": generating_age_payload_sha256,
                "result_revision": approved_age_result_sha256,
                "approval_scope": "complete"},
    },
    "column_types": assembled_column_types,
}
block = render_proposal(proposal, **trusted)

# Fill several blocks in the original template.
batch_trusted = dict(trusted)
batch_trusted["proposal_schemas"] = {p["variable"]: schema_by_variable[p["variable"]]
                                      for p in proposals}
batch_trusted.pop("proposal_schema")
draft = render_template(proposals, **batch_trusted)
```

The trusted identity, payload revision, inventory and dependency arguments are
required. Every proposal in a batch must match the expected survey, verified
input revision, current shared-payload SHA-256, and its exact task output schema. The adapter
uses `available_columns`, rather than proposal-authored source declarations, to
decide whether a target already exists. An existing target requires verified
retention or an explicit collision-free preservation alias; an unresolved card
cannot overwrite it.

An executable `gld_variable` or `derived_source` dependency must precede its
consumer in the official template. `dependencies` contains only GLD outputs the
proposal actually reads, and `dependency_revisions` contains exactly the same
names. For each name, `approved_dependencies` must carry the same lowercase
SHA-256 result revision, as well as the same trusted survey and input revision.
It must also carry `approval_scope`, with either `complete` or `routing_only` as
the recorded value. The adapter accepts only `complete`; `routing_only` records
a real but preliminary human approval and cannot authorize downstream code.
The approval's `shared_payload_sha256` records the exact
upstream payload that generated it and must be a valid SHA-256, but it does not
need to equal the downstream section payload. This permits reviewed results to
cross section boundaries while retaining their generating-payload provenance.

A proposal elsewhere in the same batch does not satisfy this gate. The upstream
result must first be reviewed and approved; the downstream proposal is then
generated against that approved result revision. This prevents a changed or
unreviewed upstream proposal from silently changing downstream code. Use an
empty mapping when the proposal has no dependencies.

In the current `harmonization` front door, restricted local Python interprets
the validated `lstatus` proposal against read-only assembly columns. This
adapter still renders the matching Stata block, but the block is saved for the
terminal review and later template assembly rather than executed. Because
reviewed `age` and `minlaborage` are not yet materialized, the displayed
`lstatus` distribution is preliminary routing output and its nested approval
scope is `routing_only`.

The returned full template is a **draft**, not a runnable completed survey file.
The owning workflow must still fill dataset assembly, paths and metadata. Always
render from the original template, not an earlier generated draft. Only the
single generator statement for each supplied target is replaced. Omitted and
deferred blocks stay byte-for-byte unchanged. An explicit unresolved proposal
receives a missing placeholder while retaining its labels and cleanup.

Supported constructions:

- Verified retention, direct copying and explicit numeric/string conversion.
- Recodes with missing defaults, plus the contract's preserve-original-code case.
- Fixed documented values, arithmetic, min/max, floor, round and string concatenation.
- Single-choice question-to-column bindings, Boolean conditions and ordered routes.
- Closed/open-top interval imputation and explicit approved crosswalk rows.

Numeric missing values and declared source missing codes are blank in ordinary
condition tests, as in the executor. A test for a listed value or a range is 0 on
a blank, and a `ne` or `not_in` test is 1. A null item in an `in` list matches
only a blank. AND/OR use three-valued logic. An earlier unknown route, from an
unresolved condition or a question without a matched binding, prevents a later
route from supplying a default classification.
A compiled condition has four states: 1 true, 0 false, `.` unknown and -1 not
applicable. The adapter computes each question's `applies_if` state once, into
a temporary variable named `gld_asked<n>`. It uses the rule only when every
question that the rule names has a matched binding, as the executor does. Inside `applies_if`, a skipped
earlier question has no answer. There, an `eq` or `in` test is 0, and an `ne`,
`not_in` or literal-null `eq` test is 1. An `in` list with a null is 1 there,
and a `not_in` list with a null is 0. In a route, a skipped question stays -1.
The adapter tests an unknown state with `>= .`, because Stata refuses
`missing()` inside `missing()`. These rules match `checker_layer.absent_answer`. Concatenation needs `column_types` to identify string columns; arithmetic requires numeric
inputs, and result types must match their targets. Source literals, recode codes,
crosswalk codes and questionnaire stored-code maps are checked against the same
trusted types. It does not guess ID widths. A nonmissing questionnaire value
outside the complete reviewed stored-code map reads as blank, as in the executor,
and overlapping single-choice mappings are rejected. A null in an `in` or
`not_in` list on a question matches a blank answer, as in the executor and the
checker: `in [1, null]` is true for 1 and for a blank, and `not_in [2, null]` is
false for a blank.

### The readable form of the labor-status routes

Added (2026-09-29, card). The owner asked for "the exact do file code" in a
form that a person can read. The adapter compiles the four-state form first,
so every validation and every `UnsupportedConstruction` stays the same. Then it
writes the readable form when every labor-status route can be decided. The
readable form has these lines:

- `* Universe:` with the exact scope test, or "all rows". When the test holds
  `/*`, `*/` or `//`, the comment says "the scope test in each route", because
  an open `/*` in a `*` line hides the lines after it. A test longer than 68
  columns is cut to 65 columns and gets "...".
- `confirm new variable lstatus` and `gen byte lstatus = .`.
- For each route, `* Route N: <label>` and one
  `replace lstatus = V if lstatus == . & <scope> & <condition>`. N is the route
  number. V is the value that the route assigns (1, 2 or 3). The label shows
  only when it holds letters, digits, spaces and `,.;:()<>=+%'-`. Else the
  comment shows the GLD words of the value.
- One `clonevar` for each preserved name. The labor-age rule, the labels and
  the tags follow as before.

The executor walks the routes in order and takes the first true route. A
decidable proposal has no unknown state, and every route assigns 1, 2 or 3. So
`lstatus == .` means "no earlier route is true". The Stata tests follow the
executor reading of build 1:

- `eq` and `in` are plain Stata tests. They are false on a blank.
- `ne` and `not_in` are plain Stata tests. They are true on a blank.
- A range (`lt`, `le`, `gt`, `ge`) gets a guard: the column holds a value and
  no declared missing code. Stata reads a missing value as larger than every
  number, so `x >= 15` without the guard is true on a blank.
- A blank test is `missing(x)` or its opposite, with each declared missing
  code. `missing()` is true for `.` and `.a` to `.z`, and for `""` in a string.
- The executor reads `""` and a text of spaces only as a blank. So a test value
  `""` tests a blank, as null does. A blank stored code and a blank declared
  missing code add no test.
- A question tests the stored codes of its code map. A stored code outside the
  map, and a declared missing code, read as a blank answer. The answer is
  compared with `checker_layer.equal`, so a test value `true` equals only a
  question code `true`.
- A test on a question needs the test that the question was asked. So a test on
  a skipped question is neither true nor false, also under `not`. Inside a skip
  rule, a skipped question takes `checker_layer.absent_answer`.
- A pair of columns is equal when both hold the same value or both are blank.
- A list of more than one value becomes `inlist()`. One `inlist()` holds at
  most 200 numbers or 9 strings. A longer list becomes several `inlist()`
  joined with `|`.

A line of the construction has at most 80 columns, so it fits 88 columns after
the template tab. A long command continues with `///`. The break goes at the
lowest parenthesis depth, then before `&` or `|`. A line never ends with `&` or
`|`, and a continuation line starts with 4 spaces.

These cases keep the four-state form with `gld_asked<n>` and `gld_route<n>`: an
unresolved proposal, a strategy other than the routes, an `lstatus` column in
the assembly, an unresolved part, a question without a matched binding, a
range between two text columns, a question with an empty code map that is
tested for a listed answer, and a blank question code in a code map. The
limits of Stata also keep the four-state form. The `if` condition of one
`replace`, with the scope, holds at most 250 distinct numbers, 500 distinct
strings and 1,000 tokens. A joined text holds at most 100,000 characters,
because a skip chain can double the text at each step. A word too long for one
line also keeps the four-state form. The limits were measured on Stata 19.0 MP
(2026-09-29 and 2026-09-30): 249 numbers work in one `inlist()` and 250 fail,
10 strings fail, 301 distinct numbers fail with "too many numeric literals",
513 distinct strings fail with "too many string literals", and about 1,200
tokens fail with "expression too long".

### The do-file form

Added (2026-11-14, plain do-file). The export writes each approved block
again for the do-file. Only the export asks for this form, with the keyword
`do_file` of `render_proposal`. The card, its key "code" and the saved block
(`rendered-block.do`) keep their bytes. The session code and the do-file are
two separate processes. The value check is their one link: the export runs
the do-file in Stata and compares each value with the Python replay.

- The rename step follows `* GLD_EXPORT_ASSEMBLY_END`. Under the comment
  `* Rename the raw columns that have a GLD name`, one `rename` line gives
  each such raw column the name `__<name>_raw_<k>`. k is the first free
  number from 0. A Stata name holds at most 32 characters, so a long GLD part
  loses its end, and the count goes on past 9. A block reads the raw column
  by its new name. A name in the inputs of the record keeps its name.
- A block writes no `confirm new variable` line, because `gen` stops with an
  error when the column exists. A placeholder block writes no `capture drop`
  line, because no column has a GLD name after the rename.
- The plain writer writes each form with no temporary column. An undecided
  labor-status route gives no value, and no later route can give one. So the
  block writes the routes before it and one comment for the rest.
- A condition with more than 250 numbers gets one `inrange()` term for each
  run of whole numbers, with a test for a whole number. Else a helper column
  `_universe` takes the list, in commands of 200 numbers. A list of 250
  numbers or fewer keeps its `inlist()` terms.
- A block that the plain writer refuses gets the compiled lines with plain
  helper names, such as `_scope1` and `_route3`, after the comment
  `* Plain helper form: <reason>`. A condition on a question gets this form
  too. So does the second try after a failed Stata check.
- Each block drops its helper columns at its end.
- If the new render fails, the do-file keeps the saved block. Its tempvars
  get plain helper names, and lines around the block give the raw columns
  their old names for that block only. The export shows a flag for the block.

A raw value label with a GLD label name stops Stata with error r(110). A
repair cannot edit a label. The release keeps this limit.

### The household fill block

Added (2026-09-30, household fill). The owner ruled that `subnatid1` and
`urban` are coded at the household level. A copy or a recode with a
`household_fill` gets the fill after its own lines. The readable form (scope
"always") writes:

```stata
* fill from the household (hhid)
* a member with no value takes the household's one value
gen long _hh_row = _n
bysort hhid subnatid1: gen byte _hh_first = _n == 1 & !missing(subnatid1) ///
    & !missing(hhid)
bysort hhid: egen _hh_values = total(_hh_first)
bysort hhid (subnatid1): replace subnatid1 = subnatid1[_N] if ///
    missing(subnatid1) & _hh_values == 1 & !missing(hhid)
sort _hh_row
drop _hh_row _hh_first _hh_values
```

`_hh_values` counts the distinct values of each household. A household with
one value fills its members that have no value. A text target takes `[_N]`,
because `""` sorts first; a number takes `[1]`, because `.` sorts last. A row
with a blank key part is not filled and gives no value. `sort _hh_row` brings
back the row order. The compiled form writes the same commands with tempvars
and adds the scope guard, so a row outside the scope is neither filled nor
counted. An assembled column named `_hh_row`, `_hh_first` or `_hh_values`
keeps the compiled form. The rule is the one of `checker_layer.household_fill`,
and `tests/test_geo_stata_parity.py` runs both forms in Stata against the
Python rows.

### The head rule block of relationharm

Added (2026-10-02, build D head rule). The owner, 2026-10-02: "So there
should be one household head. Then we have some selection mechanism and i
created a skill for that... Its the spouse thats next as household head."
Every relationharm block with a construction ends its slot with the head
rule, after the construction and any household fill. The lines read the GLD
columns `hhid`, `pid`, `male` and `age`, whose blocks come earlier in the
template. They start with four comment lines, which are the note that the
skill `gld_hh_head_recode` asks for:

```stata
* GLD house style: each household (hhid) gets exactly one head.
* No head: the spouse (2) becomes the head, else the rank-1 member.
* Two or more heads: the rank-1 head stays, the others get 5.
* Rank: a known sex and age first, then male, then older, then the lowest pid.
```

Then tempvars count, for each household, the members with a value, the
heads and the spouses. The candidates are the heads (two or more heads), else
the spouses (no head), else every member (no head and no spouse). A
household with one head, or with no relationharm value, has no candidate.
`sort hhid <candidate> <incomplete> <sex rank> <negative age> <no pid> pid <row>`
puts the rank-1 candidate first. The incomplete flag is 0 for a member with
a known sex (male or female) and a known age, and 1 for the others. The sex
rank is 0 for male, 1 for female and 2 for a missing sex. A missing age
gives a missing negative age, which sorts last. The first candidate gets 1,
and in a household with two or more heads the other candidates get 5.
`sort <row>` brings back the row order. The rule is the one of
`checker_layer.household_head`, and
`tests/test_household_head_stata_parity.py` runs the block in Stata against
the Python rows.

Changed (2026-10-03, rank fix). The incomplete flag is the first sort key,
so a woman with an age ranks before a man with no age. The owner,
2026-10-03, to the question "Does a man with no age rank before a woman with
an age?": "Yes, women with age is prioritized".

The block uses no `gsort`. Measured on Stata 19.0 MP (2026-10-02), the
skill's `gsort hhid -head_priority -male -age` also puts a missing value
last, but the option `mfirst` puts it first. The skill's `gsort` sorts on
the sex first, so it ranks a man with no age before a woman with an age
(measured on Stata 19.0 MP, 2026-10-03). The block follows the owner's
answer there, and it does not follow the skill.

### The fixed lines and the labor-age line

Added (2026-09-30, B1 run loop). Many GLD blocks hold fixed lines after the
slot, for example `replace empstat = . if lstatus != 1`. Spec R5: "Apply the
fixed lines of the GLD template blocks ... in Python too, so that Python and
Stata give the same rows." `fixed_rules(variable)` reads the lines after the
slot of one block and gives them as data:

| Line in the block | Rule |
|---|---|
| `replace <v> = . if <x> != <n>` (or `= ""` for a text variable) | `("ne", x, n)` |
| `replace <v> = . if mi(<x>)` | `("missing", x)` |
| `replace lstatus = . if age < minlaborage` | `("labor_age",)` |
| `replace <v> = . if age < minlaborage & !missing(age)` | `("labor_age_known",)` |

Comments, `label`, `la`, `preserve`, `count` and `restore` change no value,
so the function skips them. Any other line after the slot raises
`TemplateError`, so Python never differs from Stata in silence. In the pinned
template, 14 job, wage and classification variables, lstatus, and the three
variables that wait for build D (nlfreason, potential_lf, underemployment)
have fixed lines.

`checker_layer.apply_fixed_rules` applies the rules in Python. A rule runs
only when each of its inputs is a trusted GLD column: a declared, approved
dependency, or an approved column that the run gives
(`approved_columns`). A raw assembled column with the same name is never an
input. Else the rule is pending and the values do not change. The executor
applies the rules after the construction and the household fill. The checker
replay applies the same rules with the same trusted names (the checker
context key `approved_columns`), so the replay equals the executor.

Decision D1 of the B1 spec: "lstatus is missing when age is below
minlaborage or blank." The fixed line `replace lstatus = . if age <
minlaborage` keeps a blank age, because Stata sorts a missing age above every
number. So `render_proposal(..., labor_age_rule=True)` ends the lstatus slot
with `replace lstatus = . if missing(age)`, and the fixed line follows it. The
run sets the flag when it gives the approved age and minlaborage. The default
(false) keeps every block of before. In Python the `labor_age` rule clears a
row with a blank age, a blank minlaborage, or an age below minlaborage.
`tests/test_run_stata_parity.py` runs lstatus, empstat, industrycat_isic,
unempldur_l and unitwage in Stata against the Python rows.

### The education-age rule

Added (2026-10-08, the education-age rule). The education module of the
template ends with the section "Correction min age". It clears each
variable of its list (school, literacy, educy, educat7, educat5, educat4,
educat_orig, educat_isced) when `age < ed_mod_age & !missing(age)`, with `.`
for a number and `""` for a text. The section is no line of a block, so
`fixed_rules` does not read it. `education_age_variables()` reads the list
and checks every command line of the section; another line raises
`TemplateError`. `education_age_rules(variable)` gives `(("education_age",),)`
for a listed variable, and `final_rules(variable)` gives the fixed lines of
the block and then that rule. The executor and the checker replay apply
`final_rules`. The rule reads the approved age and ed_mod_age
(`schema_catalog.EDUCATION_AGE_INPUTS`); they are no parents, so a missing
approval leaves the rule pending. The do-file keeps the section as it is,
and `tests/test_education_age_rule.py` runs the rendered blocks with the
section in Stata against the Python rows. The labor cleanup at the end of
the labor module has a section with the same tag for the labor variables;
`education_age_variables()` reads the first section, the education one.

### The lstatus group rule

Added (2026-10-09, the lstatus group). The universe of a labor variable is
its lstatus group (`checker_layer.lstatus_group`). Most template blocks of
these variables clear a value outside the group with a fixed line, for
example `replace empstat = . if lstatus != 1`. The blocks of industry_orig,
occup_orig and unitwage have no such line. `group_rules(variable)` gives
`(("ne", "lstatus", k),)` for a group variable whose block has no line
"lstatus != k", else `()`. `final_rules(variable)` gives the group rule
first, then the fixed lines of the block, then the education-age rule,
because the rendered slot of such a variable ends with the line
(`group_line`), once: `replace industry_orig = "" if lstatus != 1` for a
text and `replace unitwage = . if lstatus != 1` for a number. The fixed
lines of the block follow the slot. `lstatus_rule(variable)` gives the
"lstatus != k" rule of the final rules; the executor and the card read it.
The do-file always has lstatus before these blocks, so a Stata test of one
block puts lstatus in its data. `tests/test_lstatus_group.py` runs the
rendered industry_orig block in Stata against the Python rows, in both
directions. Owner, 2026-10-09: "It should just be everyone in lstatus =
1", and "Do-file blanks them".

### The closed operations

Added (2026-10-01, B2 new constructions). Decision E1 of the B2 spec: "The
new constructions are a closed set of operations that code runs." A
construction with an `operation` gets its Stata form from
`constructions.stata_lines`, and the strategy chain does not run. The
preservation, the rename and the fixed lines after the slot still run. The
temporary names and the local of the date format take serial names, so two
blocks in one do-file do not share them. The forms, for the scope test `G`
and the declared missing codes `KNOWN`:

```stata
* date_year (date_month: month() in place of year())
confirm numeric variable SRC
local gld_fmt1 : format SRC
if regexm("`gld_fmt1'", "^%-?td") {
    replace T = year(SRC) if (G) & KNOWN & SRC == floor(SRC) ///
        & inrange(SRC, -679350, 2936549)
}
else if regexm("`gld_fmt1'", "^%-?tc") {
    replace T = year(dofc(SRC)) if (G) & KNOWN ///
        & inrange(dofc(SRC), -679350, 2936549)
}
else {
    display as error "SRC is not a Stata date column"
    exit 459
}

* pad_two_digit, width W
capture confirm string variable SRC
if _rc == 0 {
    generate strL C = strtrim(SRC) if KNOWN
}
else {
    generate strL C = strtrim(strofreal(SRC, "%24.17g")) if KNOWN
}
replace C = "" if !regexm(C, "^[0-9]+$") | strlen(C) > W
replace C = substr("0000", 1, W - strlen(C)) + C if C != ""
replace T = substr(C, 1, 2) + "00" if (G) & C != ""

* pad_full, width 4 (build B3): the same lines as pad_two_digit, and the
* last line keeps every digit of the padded code
replace T = C if (G) & C != ""

* concatenate_padded, for each part k with the width Wk
capture confirm string variable Sk
if _rc == 0 {
    generate strL Pk = Sk
}
else {
    assert Sk == floor(Sk) & abs(Sk) < 2^53 if !missing(Sk)
    generate strL Pk = strtrim(strofreal(Sk, "%24.17g")) if !missing(Sk)
}
assert ustrlen(Pk) <= Wk
replace Pk = substr("<32 zeros>", 1, Wk - ustrlen(Pk)) + Pk if Pk != ""
replace T = P1 + "-" + P2 if (G) & P1 != "" & P2 != ""

* isic_broad_group: one line for each group, with at most 9 texts per inlist
replace T = 1 if (G) & regexm(industrycat_isic, "^[0-9][0-9][0-9][0-9]$") ///
    & inlist(substr(industrycat_isic, 1, 2), "01", "02", "03")
replace T = 1 if (G) & inlist(industrycat_isic, "A")

* isco_major_group
replace T = real(substr(occup_isco, 1, 1)) if (G) ///
    & regexm(occup_isco, "^[1-9][0-9][0-9][0-9]$")
replace T = 10 if (G) & regexm(occup_isco, "^0[0-9][0-9][0-9]$")

* divide_by_periods (build B4b): k counts the distinct nonblank values of
* the period column PER over all rows; a text of spaces is blank
tempvar NB TAG
capture confirm string variable PER
if _rc == 0 {
    generate byte NB = strtrim(PER) != ""
}
else {
    generate byte NB = !missing(PER)
}
egen byte TAG = tag(PER) if NB
quietly count if TAG == 1
if r(N) == 0 {
    display as error "The period column PER has no value"
    exit 459
}
local gld_k1 = r(N)
replace T = SRC / `gld_k1' if (G) & KNOWN

* band_midpoint (build B4b): one line for each band, then 0 for a non-paid
* worker; the value is the midpoint, or the lower bound of the open band
replace T = 1500.0 if (G) & KNOWN & (TEST_OF_THE_BAND_CODES) == 1
replace T = 0 if (G) & empstat == 2

* arithmetic (2026-10-08): one replace with the formula; a zero column is
* cond(!missing(C), C, 0), a blank column is C and joins the guard, each
* declared code k of a column joins the guard as (C != k), and at least one
* column is not missing; min() and max() test each term with ">= ."
replace T = ((12.0 * cond(!missing(Y), Y, 0)) + cond(!missing(M), M, 0)) if (G) & (Y != 99.0) & (M != 98.0) & (!missing(Y) | !missing(M))
replace T = cond(((A / B) >= .) | ((0.0) >= .), ., max((A / B), 0.0)) if (G) & !missing(A) & !missing(B) & (!missing(A) | !missing(B))
replace T = round(floor(H), 0.5) if (G) & !missing(H) & (!missing(H))

* crosswalk (build D2b): the code rule, then one line for each target code
* of the bundled table with its source codes, at most 9 texts per inlist;
* a split code and a code that is not in the table are in no line
tempvar C
capture confirm string variable SRC
if _rc == 0 {
    generate strL C = strtrim(SRC) if KNOWN
    replace C = subinstr(C, ".", "", 1)
}
else {
    generate strL C = strtrim(strofreal(SRC, "%24.17g")) if KNOWN
}
replace C = "" if !regexm(C, "^[0-9]+$") | strlen(C) > 4
replace C = substr("0000", 1, 4 - strlen(C)) + C if C != ""
replace T = "0111" if (G) & inlist(C, "0111")
replace T = "1010" if (G) & inlist(C, "1011", "1012", "1013")
```

Build D2b (2026-10-04; owner: "1 2 6 7 ... I think pretty much they are all
important"): the Stata lines of `crosswalk` are a recode list of the bundled
table (`Codes/tools/resources`), so the do-file needs no table file. A text
code loses its first dot (the NACE class 01.11 is 0111); a number keeps its
digits, so 1.5 fails the digit test as in Python. The list holds only the
source codes with one target, so a split code and a code that is not in
the table stay missing, as in Python. The lists have 419 lines for
`nace2_isic4`, 122 for `isic31_isic4` and 203 for `isco88_isco08`, after
the 11 lines of the code rule.

The arithmetic operation (2026-10-08; owner: "We should expouse artihmetic
operations for the variables involving numbers", and the choice "Ten
parts"): the Stata line of `arithmetic` is one replace with the formula.
Code writes each number as the repr of its float, so a whole number up to
1e15 is exact, and the unit text of a column never reaches the do-file. A
declared missing code always gives a blank, because `(. != 99)` is 1 in
Stata, so the blank rule decides a blank and the code test decides a code.
Stata's `min()` and `max()` skip a missing argument, so each term gets the
test `>= .` (Stata refuses `missing()` inside `missing()`), and a blank term
gives a blank, as in Python. `round(x, to)` is `floor(x / to + 0.5) * to`,
and Python uses that form, because Python's `round()` rounds a half to even.
A division by 0 and a value above `c(maxdouble)` are missing values in
Stata, and the Python half gives a blank for both.

Build B4b (2026-10-01): the Stata lines of `divide_by_periods` and
`band_midpoint`. The first counts k as Python does (CHECKER K3: the
`strtrim` test keeps a text of spaces blank) and stops with exit 459 when
the period column has no value. The second writes each band value as a
literal and keeps a declared missing code missing through the known test.
It reads the GLD column `empstat`, because the template block of `empstat`
comes before the block of `wage_no_compen`.

The derived forms read the GLD column of the detailed variable by name. In
the template the block of `industrycat_isic` comes before the block of
`industrycat10`, and `occup_isco` before `occup`, so the column exists.
`tests/test_construction_stata_parity.py` runs each form in Stata against
the Python rows of `constructions.py`, and one case runs the
`industrycat_isic` block and then the `industrycat10` block in one do-file.
`tests/test_automatic_stata_parity.py` runs the four pinned blocks of the
automatic variables against the parsed formula.

Crosswalks are supplied explicitly as a dictionary keyed by the proposal's
`crosswalk_reference`, containing `source_codes`/`target` rows. The adapter rejects
overlapping mappings under Stata equality (including `1` versus `1.0` and `0`
versus `-0.0`), rejects Boolean source codes, and validates target codes against
the contract.

Donor-mean imputation, group calculations, weight normalization, date arithmetic,
multi-response storage and other underspecified operations raise
`UnsupportedConstruction`. They require explicit execution definitions rather
than an interpretation of free-text evidence. The caller must show that error;
it must not convert it to a successful all-missing result. The labor-status
caller shows the reason as one card note and keeps the numbers of its Python
executor, which does not read the block. Every other caller still stops.
Complex string values requiring Stata macro/delimiter escaping also fail
explicitly.

An existing target is never silently dropped. Verified retention can update it
in place; a reconstruction needs an explicit preservation name before replacement.
Generated comparison requests still need the independent checker to compute and
report comparisons.

`automatic_derivatives()` exposes only the six formula-backed variables named by
the schema source registry. Each record carries the pinned template provenance,
an exact formula hash, parsed parent variables and `has_formula`. The separate
`derivative_diagnostics()` helper also describes the four historical placeholder
blocks (`njobs`, `subnatidsurvey`, `t_hours_others`, and `t_hours_total`) without
promoting them to automatic constructions. The owner deferred `subnatidsurvey` on
2026-09-30, so it has no active schema now; its template block stays a placeholder.

Run unit tests with Python containing `jsonschema`:

```sh
python -m unittest discover -s Codes/harmonization/tests -p 'test_template_adapter*.py'
```

Set `GLD_STATA_EXE` to a Stata console executable to also run the optional
synthetic execution test. It checks measured values and a completion sentinel;
Stata's process exit status alone is not treated as proof that all assertions ran.
