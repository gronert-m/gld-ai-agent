# Data check fixtures: expected outcomes

What `app/scripts/data_check.py` **should** report for each fixture in this folder.

These expectations were derived by reading the specification and reasoning about the files
on disk. They were not produced by running the tool. That matters: a file of expectations
copied from a tool's own output is a record of today's bugs, and it will agree with the
tool forever, including the day the tool is wrong. Where the tool currently disagrees with
what is written here, the disagreement is listed at the bottom under "Known discrepancies"
and the expectation above is left as it stands.

`INVENTORY.md` describes what is in each folder. This file says what should come out.

---

## The specification these expectations follow

1. At least one file in Data/Stata is the precondition for harmonization. Data/Stata empty
   with Data/Original populated means the conversion is outstanding and harmonization
   cannot begin yet. Both empty means nothing was delivered.
2. Files are grouped by dataset name, matched case-insensitively and ignoring punctuation
   differences.
3. A name that exists only as `.dta`: nothing to do.
4. A name that exists as `.dta` plus other formats: compare them.
5. A non-`.dta` name with no `.dta`: it needs converting.
6. Two versions match only if all of these pass: same row count, same column count, same
   set of variable names (order irrelevant), the same character-length distribution at
   p25/p50/p75 for text columns, the same mean, median, min and max within a small
   tolerance for numeric columns, and the same count of missing values. One exception:
   between a Stata or SPSS file and a CSV or Excel file, a missing-count difference is
   reported but does not fail, because a CSV cannot carry an SPSS user-missing code.
7. A file that cannot be read gives "could not check", never "disagrees".
8. Columns renamed during import match only through a verified, complete conversion
   record bound to the source and target file hashes. A predicted `_vN` rename or
   case/whitespace similarity is unresolved evidence, never sufficient for agreement.
   Without a record, unique exact names match case-sensitively. Excel comparison uses
   the first worksheet, matching the converter; it never searches later sheets for an
   agreement or silently skips a cover.
9. Output is one row per dataset name, with columns `filename`, `extensions`,
   `equivalence`, `reasons`, `method`.

Two places where the specification is silent are flagged inline below, at S4 and S8. Both
concern datasets that only content can link, because their filenames differ by a letter
rather than by punctuation or case. The specification's grouping rule (2) is filename-only
and does not reach them.

---

## S1_clean_pair

Precondition met: one `.dta` in Data/Stata.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| hh_roster | .dta, .sav | .dta, .sav | (empty) | profile |

Reasoning: one dataset name, two formats, so rule 4 applies. All six criteria in rule 6
pass, checked against the files: 5 rows and 4 columns on both sides, the same four variable
names, identical numeric values in `hhid`, `age` and `wage`, identical strings in `region`,
and zero missing values on both sides so the rule 6 exception never comes into play.

Nothing outstanding, nothing unreadable, nothing disagreeing. This is the control case, and
the whole report should be clean.

---

## S2_convert_needed

Precondition **not** met: Data/Stata is empty while Data/Original holds files. Rule 1 says
the conversion is outstanding and harmonization cannot begin yet. This is outstanding work
rather than an error, so the run should complete and report it.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| income | .csv, .sav | .csv, .sav | no .dta, conversion needed | profile |

Reasoning: `income.csv` and `income.sav` group under one name by rule 2. Neither is a
`.dta`, so rule 5 puts the conversion outstanding. The two source formats are still
comparable to each other and all of rule 6 passes: 5 rows, 3 columns, the same three
variable names, the same numeric summaries for `pid` and `earnings`, the same text lengths
in `sector`, and zero missing values on both sides. The pair being SPSS against CSV means
the rule 6 exception would have applied to a missing-count difference, and there is none to
apply it to.

Expected findings: one conversion outstanding, no disagreements, nothing unreadable.

---

## S3_renames_and_a_real_break

Precondition met: two `.dta` files in Data/Stata.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| broken | .dta, .sav | none agree | row count 4 against 5, and the numeric summaries of `pid` and `hours` move with the dropped row | profile |
| wide | .dta, .sav | not compared | unverified column identity: possible `_v1` / `@15` and `_v2` / long-name renames without an observed conversion record | profile |

Reasoning for `broken`: rule 6's first criterion is the row count, and 4 is not 5. This is a
real disagreement, measured, so it is "disagrees" and not "could not check". The dropped
fifth row also shifts `pid` mean, median and max and `hours` mean and median, which the
reasons should say, because the row count alone does not tell a reviewer whether the
missing row mattered.

Reasoning for `wide`: the `.sav` holds `@15` (illegal leading character) and a 44-character
name, and the `.dta` holds `_v1` and `_v2` in those two positions. These are plausible
legacy renames, but this fixture has no observed conversion record. The summary values
do not prove which variables correspond, so rule 8 requires `not_checked` and reports
the candidate matches. The fixture may agree after a verified record is supplied.

Expected findings: one disagreement on `broken` and one unresolved comparison on `wide`.
Both files can be read and neither needs converting.

---

## S4_already_converted

Precondition met: two `.dta` files in Data/Stata.

`survey data.sav` and `survey_data.dta` differ by a space against an underscore, which is
punctuation, so rule 2 groups them:

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| survey_data | .dta, .sav | .dta, .sav | (empty) | profile |

All of rule 6 passes: 5 rows, 3 columns, the same three variable names, the same values,
zero missing on both sides.

`LFS_Demograpics.sav` and `LFS_Demographics.dta` differ by a missing letter, which is
neither case nor punctuation, so **rule 2 does not group them**. Read strictly, the
specification gives two rows:

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| LFS_Demographics | .dta | not compared, only one file | (empty) | not_read |
| LFS_Demograpics | .sav | not compared, only one file | no .dta, conversion needed | not_read |

**Where the specification is silent.** That strict reading is also plainly the wrong answer
about this folder. The two files hold the same 5 rows and the same 3 columns, and the `.sav`
does not need converting, because the conversion is sitting next to it under a name one
letter away. Only content can link them. The specification above states no content rule, so
a tool that merges these two into one row is doing something the specification does not
describe rather than contradicting it, and the fix belongs in the specification. Either way,
what must not happen is a report telling a reviewer to convert a file that has already been
converted.

Expected findings, on the reading that content links the pair: none at all. On the strict
filename-only reading: one spurious conversion outstanding.

---

## S5_unreadable_and_unverifiable

Precondition met: three `.dta` files in Data/Stata.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| book | .dta, .xlsx | not compared, could not read | first sheet has no data; no later sheet was selected | read_failed |
| fake | .dta, .csv | not compared, could not read | fake.csv: could not check, the contents are not tabular | not_read |
| orphan | .nesstar | not compared, only one file | no .dta, conversion needed, and the format cannot be read or converted | not_read |
| panel | .dta, .nesstar | not compared, could not read | panel.nesstar: could not check, unsupported format | not_read |

Reasoning for `book`: the converter imports the first worksheet, so comparison must use
that same selection. Sheet1 is a one-cell cover with no data rows. The check reports that
it cannot verify the selected sheet; it does not switch to Sheet2 merely because that
sheet's summaries happen to agree. An import using another sheet needs an explicit,
supported selection and its observed conversion record.

Reasoning for `fake`: the `.csv` is an HTML error page. It cannot be read, so rule 7 makes
this "could not check". Calling it a disagreement would be a claim about data nobody
measured. The `.dta` itself is fine, and the row must not read as if it were damaged.

Reasoning for `panel`: same as `fake`, arrived at differently. The `.nesstar` extension has
no reader, so rule 7 applies again.

Reasoning for `orphan`: a non-`.dta` name with no `.dta`, so rule 5 says it needs
converting. It is also unreadable and in a format no conversion step handles, so the
conversion cannot be automated and a human has to deal with it. Both facts belong in the
row.

Expected findings: three formats nobody could read, one conversion outstanding, and zero
disagreements. Not one row here should say "disagrees".

---

## S6_provenance_unknown

Precondition met: three `.dta` files in Data/Stata.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| delivered | .dta | not compared, only one file | (empty) | not_read |
| legacy | .dta, .nesstar | not compared, could not read | legacy.nesstar: could not check, unsupported format. Note: a human recorded converting this source into legacy.dta, and the recorded sha256 still matches the file on disk | not_read |
| undocumented | .dta, .nesstar | not compared, could not read | undocumented.nesstar: could not check, unsupported format | not_read |

Reasoning: `delivered` is rule 3, a name that exists only as a `.dta`, so there is nothing
to do and nothing to compare. `legacy` and `undocumented` are both rule 4 pairs whose
non-`.dta` half cannot be read, so rule 7 gives "could not check" for both.

The attestation in `manual_conversions.json` covers `legacy` only. It is a note on the row
and not a verdict: a human saying a conversion was faithful is not the same evidence as two
files being compared, and the specification's rule 6 is the only thing that establishes
agreement. The note carries a sha256, and it is worth stating that the hash was re-checked
and still matches, because an attestation that is not bound to content would keep vouching
for a file it no longer describes. `undocumented` is the same situation with nobody's name
on it, and the difference between the two rows should be visible.

Expected findings: two formats nobody could read. No disagreements, no conversions
outstanding.

---

## S7_clean_stata_only

Precondition met: three `.dta` files in Data/Stata. Data/Original is empty, so every dataset
in this survey is already in the format harmonization reads.

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| dwelling | .dta | not compared, only one file | (empty) | not_read |
| education | .dta | not compared, only one file | (empty) | not_read |
| employment | .dta | not compared, only one file | (empty) | not_read |

Reasoning: all three names are rule 3, "a name existing only as .dta: nothing to do". There
is no second format to compare against, so rule 6 never runs and nothing about these files
is in question. Rule 5 does not apply, because there is no non-`.dta` file anywhere in the
survey. Rule 7 does not apply, because nothing failed to read.

**This report should be clean.** No disagreement, no outstanding conversion, no unreadable
format, and no headline count that a reviewer would read as work to do. "Not compared" here
is a description of a folder in which there was nothing to compare, and it is the correct
end state for this survey, not a gap in the check. A status that says findings were found
sends somebody looking for a problem in a folder that has none, and after that happens twice
the reviewer stops reading the report.

---

## S8_cross_name_duplicate

Precondition met: two `.dta` files in Data/Stata. Data/Original is empty.

`household_roster.dta` and `household_rosters.dta` are byte-identical, 3,924 bytes each,
same sha256. Their names differ by a trailing `s`, which is neither case nor punctuation, so
rule 2 does not group them.

**Where the specification is silent, again.** Read strictly, rule 3 applies twice and the
answer is two independent datasets with nothing to do:

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| household_roster | .dta | not compared, only one file | (empty) | not_read |
| household_rosters | .dta | not compared, only one file | (empty) | not_read |

That is the wrong answer about this folder, and the fixture exists to say so. These are one
dataset delivered twice. Downstream, a harmonization step that picks up both processes the
same records twice, and a step that picks one has silently chosen between two files nobody
knows to be the same. The expectation is therefore:

**The report must state that these two files hold identical content.** A digest comparison
settles it outright, with no profiling needed, so this is the cheapest finding in the whole
folder to produce. Whether it surfaces as one merged row or as a note on both rows is a
presentation choice. What is not acceptable is a report that describes two separate datasets
and says nothing.

This is the mirror image of S4. In S4 content links a source to its conversion under a
near-identical name, and in S8 content links two copies of the same conversion. The
specification's rule 2 reaches neither, and rule 2 is what needs widening.

Expected findings: one duplicate reported. No disagreements, nothing unreadable, nothing to
convert.

---

# Known discrepancies

Recorded from running the tool at its current state, after writing everything above. The
expectations are not edited to match. Each entry is a place where the tool and the
specification differ, and the specification is what the fixtures are for.

An entry that has since been fixed is marked RESOLVED with the date and rewritten to
describe what the tool does now, rather than deleted. A discrepancy left on the page after
it is fixed will wave the real regression through when it comes back, and a deleted one
takes the measurement with it.

Everything not listed here came out as expected. Two expectations above are met somewhere
other than where the table implies, and neither is a discrepancy: the `legacy` attestation
in S6 and the "this conversion needs doing by hand" note on `orphan` in S5 both land in the
Markdown report's Notes section rather than in the CSV `reasons` column. The information is
present and reaches a reader, which is what the expectation asked for.

Run the tool against a scenario with the scenario folder as the argument, not the `_M`
folder inside it, and always with `--metadata-dir` pointing outside the fixture.

## D1. RESOLVED 2026-08-11. S7 is clean and the tool now says so

Was: `S7_clean_stata_only` produced `status: completed_with_findings` with `3 not checked`
in the headline counts, because `names_not_checked` was computed as
`names_total - names_compared` and so folded "tried to check and could not" together with
"there was nothing to compare", and `has_findings` counted both.

Current behaviour, measured on the fixture (plain mode, `GLD_PLAIN=1`, the
fixture copied into a `GEO_2024_LFS` container):

    Data check for GEO_2024_LFS: success
    3 file(s) in Data/Stata (3 of them .dta), 0 in Data/Original
    3 names: 3 single files, nothing to compare, 0 not checked, 0 to convert

      dataset     formats  equivalence  issue
      ----------  -------  -----------  -----
      dwelling    .dta     single file
      education   .dta     single file
      employment  .dta     single file
    No issues.

with `names_nothing_to_compare: 3` and `names_not_checked: 0`. The test
`test_a_lone_dta_is_a_single_file_with_no_issues` in
`tests/test_data_check_terminal.py` compares the first ten lines of the
plain output with this block. All three rows read
`not compared, only one file` with an empty reasons column, which is the table this file
expects above. `counts_of()` now counts the two situations separately and `has_findings` in
`run_data_check()` deliberately leaves `names_nothing_to_compare` out.

S6 is right for the same reason: `delivered`, the lone `.dta`, is now the single
`names_nothing_to_compare`, and the `2 not checked` there are the two genuinely unreadable
`.nesstar` files. S6 stays `completed_with_findings`, which is correct, because two formats
could not be read.

## D2. RESOLVED 2026-08-11. S8's duplicate is reported on both rows

Was: `S8_cross_name_duplicate` produced two rows that each said there was only one file and
nothing to compare, and never mentioned that the two files are byte-identical.

Current behaviour, measured on the fixture. Both rows carry the finding:

| filename | extensions | equivalence | reasons | method |
|---|---|---|---|---|
| household_roster | .dta | not compared, only one file of this name | household_roster.dta: identical bytes to household_rosters.dta (3924 bytes, same sha256), so this is one dataset delivered twice | not_read |
| household_rosters | .dta | not compared, only one file of this name | household_rosters.dta: identical bytes to household_roster.dta (3924 bytes, same sha256), so this is one dataset delivered twice | not_read |

`status: completed_with_findings`, with `duplicate_file_groups: 1` in the counts.

The fix did not land where this entry predicted. `rescue_links()` still only iterates
buckets C and D, and it was left alone; a separate `duplicate_groups()` pass compares every
file against every other of the same byte size and hashes only the ones whose sizes match,
so a lone `.dta` is reached without widening the rescue pass. `attach_duplicate_notes()`
puts the group on the row of each name involved, which is why the finding appears twice: a
table keyed by name has no single row that owns a finding about two names, and the CSV has
no notes section to put it in instead. The equivalence cell says "only one file of this
name" rather than "only one file", so it does not contradict the reasons cell beside it.

## D3. S4's pair is reunited, and it is the tool that is ahead of the specification

The tool merges `LFS_Demograpics.sav` into `LFS_Demographics.dta` through `rescue_links()`
and reports the correct single row, which is the right answer and is better than the strict
reading of rule 2 above. This is listed here because the specification does not describe it,
not because the behaviour is wrong. Rule 2 should be widened to say that content links
datasets whose filenames do not, and D2 is what the gap costs when it is left unwritten.
