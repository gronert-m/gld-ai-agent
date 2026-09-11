# Variable profile completeness

This check is report only. It did not change the survey's data or its programs.

- Survey: `IND_2023_PLFS`
- Dataset: `IND_2023_PLFS_V01_M\Data\Stata\hhv1.dta`
- Complete: `no`

## Counts

| Count | Variables |
|---|---:|
| Variables in total | 37 |
| Complete: labelled, or every gap closed by an exact source | 22 |
| Of which labelled fully in the dataset itself | 22 |
| No variable label | 0 |
| Categorical with no value labels | 1 |
| String-coded (needs encoding) | 14 |
| Categorical with some values unlabelled | 0 |
| Closed fully from an exact source | 0 |
| Partially recovered, still open | 0 |
| The source dataset contributed labels | 0 |
| Still unresolved | 15 |

A gap closed from an exact source is not a guess: a do-file, a .dct dictionary, or the file this dataset was converted from states the label literally. A gap left unresolved is one nothing in the survey explains, and it needs a person.

## Variables still needing documentation

| Variable | What is missing | Values seen |
|---|---|---|
| `qtr_hhv1` | string-coded: encode it (labels cannot attach to strings) | Q1, Q2, Q3, Q4 |
| `b1q3_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q5_hhv1` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06 |
| `b1q11_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q13_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q14_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b1q15_hhv1` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06, 07, 08 |
| `b1q9_hhv1` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = Jan; 02 = Feb; 03 = Mar; 04 = Apr; 05 = May; 06 = Jun; 07 = Jul; 08 = Aug | 01, 02, 03, 04, 05, 06, 07, 08, 09, 10, 11, 12 |
| `b1q17_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 9 |
| `b1q18_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q19_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 9 |
| `b3q2_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 9 |
| `b3q3_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 9 |
| `b3q4_hhv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 9 |
| `no_qtr_hhv1` | no_value_labels | 3, 4 |

## Documents that might explain the rest

Ranked by how likely the name is to be a codebook or dictionary. Nothing was read from them by this check.

| Document | Score |
|---|---:|
| `IND_2023_PLFS_V01_M\Doc\Questionnaires\Data_LayoutPLFS_2023-24.xlsx` | 6 |
| `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Questionnaires\Data_LayoutPLFS_2023-24.xlsx` | 6 |
| `IND_2023_PLFS_V01_M\Doc\Technical\2_1 Instruction manual PLFS Vol I.pdf` | 2 |
| `IND_2023_PLFS_V01_M\Doc\Technical\2_2 Instruction Manual PLFS Vol-II.pdf` | 2 |
| `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Technical\2_1 Instruction manual PLFS Vol I.pdf` | 2 |
| `IND_2023_PLFS_V01_M_V01_A_GLD\Doc\Technical\2_2 Instruction Manual PLFS Vol-II.pdf` | 2 |
