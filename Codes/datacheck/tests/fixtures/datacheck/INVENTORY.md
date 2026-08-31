# Data check test fixtures: inventory

Eight scenario folders for `app/scripts/data_check.py` (which does its reading and
comparing through `app/scripts/dataset_profile.py`). Every scenario uses the same layout,
only the top folder name changes:

```
<scenario>/
  SCN_2024_LFS_V01_M/
    Data/Original/
    Data/Stata/
    Programs/               (empty)
  SCN_2024_LFS_V01_M_V01_A_GLD/
    Work/ai_run/metadata/   (empty, except S6)
```

The empty directories are part of the fixture. An absent `Data/Stata` and an empty
`Data/Stata` are different inputs to the gate, so the empty ones have to stay on disk. If
this tree is ever put under a version-control system that drops empty directories, add
placeholder files to `Programs/` and `Work/ai_run/metadata/` only. Do not put a placeholder
in `S2/Data/Stata/`, `S7/Data/Original/` or `S8/Data/Original/`, because `data_check.py`
lists those folders and would count the placeholder as a dataset.

`Work/ai_run/metadata/` is where the tool writes. Nothing generated belongs in it. The one
file kept there is `S6/.../metadata/manual_conversions.json`, which the tool reads.

All datasets carry 5 data rows unless stated otherwise. Paths below are relative to
`<scenario>/SCN_2024_LFS_V01_M/`. This file describes what exists. It states no verdicts.
Reasoned expectations live in `EXPECTED_OUTCOMES.md`.

Run a scenario like this. The path argument is the **scenario** folder, the one holding both
`SCN_2024_LFS_V01_M` and `SCN_2024_LFS_V01_M_V01_A_GLD`, because `infer_folders()` looks for
a `*_M` and a `*_A_GLD` directory inside whatever it is given. Pointing it at the `_M` folder
fails with "No raw *_M folder found". Always pass `--metadata-dir` so the run writes
somewhere other than the fixture:

```
python3 app/scripts/data_check.py \
  app/scripts/tests/fixtures/datacheck/S1_clean_pair \
  --metadata-dir /tmp/datacheck_out/S1
```

---

## S1_clean_pair

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/hh_roster.sav` | 5 | 4 | hhid, age, wage, region | Baseline pair, both formats written from one DataFrame |
| `Data/Stata/hh_roster.dta` | 5 | 4 | hhid, age, wage, region | Same values as the .sav, no missing values on either side |

Targets: the control case. One dataset name, two formats, nothing wrong with either. A
check that flags something here is over-sensitive.

---

## S2_convert_needed

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/income.csv` | 5 | 3 | pid, earnings, sector | Same records as the .sav, plain-text format |
| `Data/Original/income.sav` | 5 | 3 | pid, earnings, sector | Same records as the .csv, carries SPSS metadata |
| `Data/Stata/` | - | - | - | Directory exists and is empty |

Targets: the precondition. Data/Stata is empty while Data/Original is populated, so
harmonization cannot begin yet and the conversion is outstanding. Also covers two source
formats of one dataset name being compared against each other.

---

## S3_renames_and_a_real_break

Dataset name `wide`:

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/wide.sav` | 5 | 6 | hhid, `@15`, urban, `Previous_work_experience_last_8_years_detail`, wage, region | Column 2 starts with an illegal character. Column 4 is 44 characters, over the 32-character Stata limit |
| `Data/Stata/wide.dta` | 5 | 6 | hhid, `_v1`, urban, `_v2`, wage, region | Same 5 rows and same values in the same positions. The two illegal or over-long names are replaced by `_v1` and `_v2` in the order they appear |

Targets: the Stata rename simulation. A name-by-name comparison sees two mismatched
columns where a rename-aware comparison sees the same six variables.

Dataset name `broken`:

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/broken.sav` | 5 | 3 | pid, hours, status | Full record set |
| `Data/Stata/broken.dta` | 4 | 3 | pid, hours, status | Same columns, last row dropped. Rows 1 to 4 are identical to the .sav |

Targets: a genuine disagreement that only shows up past the header. Names and column count
agree, row count does not, and the numeric summaries move with it.

---

## S4_already_converted

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/LFS_Demograpics.sav` | 5 | 3 | pid, age, sex | Filename carries a typo, the h in "Demographics" is missing |
| `Data/Stata/LFS_Demographics.dta` | 5 | 3 | pid, age, sex | Correct spelling, same 5 rows and values as the .sav above |
| `Data/Original/survey data.sav` | 5 | 3 | hhid, hhsize, dwelling | Literal space in the filename. Content is unrelated to the Demographics pair |
| `Data/Stata/survey_data.dta` | 5 | 3 | hhid, hhsize, dwelling | Underscore in place of the space, same 5 rows and values as `survey data.sav` |

Targets: name matching that ignores punctuation and case, plus the content-based rescue for
a stem the name rules cannot reach. A literal stem match reads this folder as four
unrelated files.

---

## S5_unreadable_and_unverifiable

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/panel.nesstar` | n/a | n/a | n/a | 200 bytes of arbitrary binary. No reader in the toolchain handles the extension |
| `Data/Stata/panel.dta` | 5 | 3 | pid, wave, income | Real and readable Stata file sharing the `panel` name |
| `Data/Original/orphan.nesstar` | n/a | n/a | n/a | 200 bytes of arbitrary binary. No .dta anywhere carries this name |
| `Data/Original/fake.csv` | n/a | n/a | n/a | `.csv` extension, contents are an HTML 503 error page starting `<!DOCTYPE html>`. Commas inside the tags make the field counts inconsistent |
| `Data/Stata/fake.dta` | 5 | 3 | hhid, rooms, water | Real and readable Stata file sharing the `fake` name |
| `Data/Original/book.xlsx` | see note | see note | see note | Three sheets. Sheet1 is a cover with one title cell (1 row, 1 column). Sheet2 has a header plus 5 data rows and 3 columns (pid, educ_years, literate). Sheet3 has a header plus 5 data rows and 4 unrelated columns (firm_id, employees, turnover, industry) |
| `Data/Stata/book.dta` | 5 | 3 | pid, educ_years, literate | Matches Sheet2 of the workbook, values identical |

Targets, four things at once:
- A .dta whose source cannot be opened, so the pair cannot be compared.
- An unreadable source with no .dta counterpart at all.
- An extension that lies about the contents.
- A workbook where only one of three sheets corresponds to the .dta, so the right sheet has
  to be picked rather than the first one.

---

## S6_provenance_unknown

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Original/legacy.nesstar` | n/a | n/a | n/a | 200 bytes of arbitrary binary, sha256 `1901da1c9f69...` |
| `Data/Stata/legacy.dta` | 5 | 3 | pid, hours, sector | Named in the manual-conversion attestation as what `legacy.nesstar` was converted into |
| `Data/Original/undocumented.nesstar` | n/a | n/a | n/a | 200 bytes of arbitrary binary. Same situation as `legacy`, with no attestation written |
| `Data/Stata/undocumented.dta` | 5 | 3 | pid, hours, sector | Different `hours` values from `legacy.dta`, so the three .dta files here are not copies of each other |
| `Data/Stata/delivered.dta` | 5 | 3 | pid, hours, sector | A .dta with no source of any kind beside it |

Extra input file, not produced by the tool:

| File | What it is |
|---|---|
| `SCN_2024_LFS_V01_M_V01_A_GLD/Work/ai_run/metadata/manual_conversions.json` | One attestation: `legacy.nesstar` (with its sha256) was converted to `Data/Stata/legacy.dta` by hand using Nesstar Publisher 4.0. This is input the tool reads, not output it writes |

Targets: a .dta whose source cannot be read, with and without a human attestation, plus a
lone .dta with nothing to compare it against. The recorded sha256 matches the file on disk,
so the attestation still holds. Change a byte of `legacy.nesstar` and it should stop
holding.

---

## S7_clean_stata_only

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Stata/employment.dta` | 5 | 4 | pid, hours, occupation, earnings | One of three unrelated readable Stata datasets |
| `Data/Stata/dwelling.dta` | 5 | 4 | hhid, rooms, water, electricity | Second dataset, different columns and different values |
| `Data/Stata/education.dta` | 5 | 3 | pid, educ_years, literate | Third dataset, different columns and different values |
| `Data/Original/` | - | - | - | Directory exists and is empty |

Targets: the "already in Stata format, nothing to do" situation. Every dataset is a .dta,
Data/Original holds nothing, no two files here are copies of each other, and nothing is
unreadable.

---

## S8_cross_name_duplicate

| File | Rows | Cols | Columns | What it targets |
|---|---|---|---|---|
| `Data/Stata/household_roster.dta` | 5 | 5 | hhid, lineno, age, sex, relation | 3,924 bytes, sha256 `a0b2611b6e7e...` |
| `Data/Stata/household_rosters.dta` | 5 | 5 | hhid, lineno, age, sex, relation | Byte-identical copy of the file above, same 3,924 bytes and same sha256. The name differs by one character, a trailing `s` |
| `Data/Original/` | - | - | - | Directory exists and is empty |

Targets: the same dataset delivered twice under names that no filename rule connects,
which is what real folders look like when they hold `LFS_Demographics.dta` and
`LFS_Demograpics.dta` at exactly the same byte size. The two names differ enough that
case-folding and punctuation-stripping keep them apart, so only content links them.
