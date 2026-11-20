# GLD Raw Metadata And Category Profiler

This folder creates a harmonizer-facing workbook from raw Stata files. It is
meant for the first pass over a survey package: before writing harmonization
code, the harmonizer can see what variables exist, how they are labelled, which
values are observed, and which raw variables may be relevant for GLD concepts.

The workflow is descriptive. It does not harmonize the data, merge survey
modules, or decide the final GLD mapping. The candidate matches are review
hints, not coding decisions.

## The Short Version

For normal use, only touch two files:

1. Edit `do/00_config.do`.
2. Change to this folder and run `do/RUN_ME.do`.

Everything else is backend code.

```stata
cd "/path/to/gld_var_profile"
do "do/RUN_ME.do"
```

You can also run the workflow with another config file:

```stata
cd "/path/to/gld_var_profile"
do "do/RUN_ME.do" "/path/to/another_config.do"
```

## Why There Is Stata And Python

The workflow is user-facing through Stata. A harmonizer does not need to decide
which Python script to run.

Stata does the data work because the inputs are Stata-ready raw files. It reads
the `.dta` files, inspects variable metadata, counts missing values, classifies
variables, and extracts observed categories.

Python is used quietly in the background for workbook construction. It is more
reliable for writing Excel files when raw labels are long or contain special
characters. Stata calls the Python helpers; the user does not run them directly.

## Process Flow

```text
do/00_config.do
        |
        v
do/RUN_ME.do
        |
        v
do/run_all.do
        |
        +--> do/programs/01_run_variable_profile.do
        |       Reads raw .dta files and creates a variable-level profile.
        |
        +--> do/programs/02_run_categorical_breakdown.do
        |       Extracts observed categories for likely categorical variables.
        |
        +--> do/programs/03_build_harmonizer_workbook.do
                Calls Python helpers and builds the final workbook.
```

## Folder Structure

```text
gld_var_profile_georgia2023/
├── README.md
├── do/
│   ├── 00_config.do
│   ├── RUN_ME.do
│   ├── run_all.do
│   ├── examples/
│   │   ├── config_geo_2023.do
│   │   ├── config_mus_2012.do
│   │   └── config_afg_2013.do
│   └── programs/
│       ├── 01_run_variable_profile.do
│       ├── 02_run_categorical_breakdown.do
│       ├── 03_build_harmonizer_workbook.do
│       ├── profile_variables_program.do
│       └── categorical_value_breakdown_program.do
├── scripts/
│   ├── build_candidate_mapping.py
│   ├── build_harmonizer_workbook.py
│   └── csv_to_xlsx.py
├── logs/
└── output/
```

## What To Put In `00_config.do`

The config file defines four things:

- `GLDVP_project_root`: this profiling project folder
- `GLDVP_raw_stata_dir`: the survey `_V##_M/Data/Stata` folder
- `GLDVP_output_stub`: the short name used in output filenames
- `GLDVP_raw_files`: the raw Stata files to profile

The raw files should be survey files, not helper files. For example, a crosswalk
stored in the same folder should usually be excluded because it is not part of
the respondent-level or household-level raw package.

## Outputs

The main output is:

- `output/<survey>_harmonizer_workbook.xlsx`

The workbook has four sheets:

- `instructions`
- `column_dictionary`
- `raw_variable_profile`
- `categorical_values`

The workflow also writes intermediate files in `.dta`, `.csv`, and `.xlsx`
format so a reviewer can inspect or reuse any step.

## How To Read The Workbook

The `raw_variable_profile` sheet answers: what variables exist, what labels they
carry, how much information they contain, and which variables look like IDs,
categories, text, or continuous measures.

The `categorical_values` sheet answers: for likely categorical variables, what
raw codes are observed, what labels they decode to, and how many observations
fall in each category.

Candidate columns such as `likely_gld_section` and `likely_gld_target` are only
triage aids. The target names use GLD variable names, such as `lstatus`,
`educat7`, `wage_no_compen`, `industrycat_isic`, `occup_isco`, and `weight`,
rather than generic analyst labels. A strong candidate means the variable name
or label looks relevant to a GLD concept. It does not mean the mapping is
correct. The harmonizer still needs to review the questionnaire, value labels,
skip patterns, and observed distributions.

The workbook includes `harmonizer_review_status`, `selected_gld_target`, and
`harmonizer_note` columns so the human review decision is recorded separately
from the machine-generated candidate.

The `column_dictionary` sheet defines each workbook column so the file can be
reviewed without reading the backend code.

## Example Configs

Example configs are stored in `do/examples/`:

- `config_geo_2023.do`: multi-file LFS package
- `config_mus_2012.do`: single assembled CMPHS file
- `config_afg_2013.do`: multi-module LCS package

These examples are useful because they show the workflow on three common raw
package shapes.

## Classification Rules

The profiling program assigns a rule-based type:

- `all_missing`: no nonmissing observations
- `constant`: exactly one distinct nonmissing value
- `string_id`: string, no missing values, unique, and ID-like name
- `numeric_id`: numeric integer, no missing values, unique or nearly unique,
  and ID-like
- `binary`: numeric variable with two distinct nonmissing values
- `binary_string`: string variable with two distinct nonmissing values
- `categorical`: integer variable with a value label, code-like name, or a
  small number of distinct values
- `categorical_string`: string variable with a limited number of distinct values
- `continuous`: numeric variable that does not meet the ID, binary, or
  categorical rules
- `text_string`: string variable with many distinct values

These rules are intentionally simple. They help a reviewer find the likely
variables faster, but the final harmonization decision belongs in the do-file.

## Notes For Harmonizers

- Convert non-Stata raw files in the raw `_V##_M/Programs` folder before using
  this profiler.
- Do not run the Python scripts directly unless you are maintaining the tool.
- If the workflow stops during workbook creation, check that `python3`,
  `pandas`, and `openpyxl` are installed and available from Stata's shell.
- If the workbook suggests a candidate variable, treat it as a lead to inspect,
  not as an approval to code.
- If the raw file is split across modules, list all survey modules in
  `GLDVP_raw_files`.
