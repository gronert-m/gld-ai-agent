# Variable profile completeness

This check is report only. It did not change the survey's data or its programs.

- Survey: `IND_2023_PLFS`
- Dataset: `IND_2023_PLFS_V01_M\Data\Stata\perrv.dta`
- Complete: `no`

## Counts

| Count | Variables |
|---|---:|
| Variables in total | 104 |
| Complete: labelled, or every gap closed by an exact source | 70 |
| Of which labelled fully in the dataset itself | 70 |
| No variable label | 0 |
| Categorical with no value labels | 15 |
| String-coded (needs encoding) | 19 |
| Categorical with some values unlabelled | 0 |
| Closed fully from an exact source | 0 |
| Partially recovered, still open | 0 |
| The source dataset contributed labels | 0 |
| Still unresolved | 34 |

A gap closed from an exact source is not a guess: a do-file, a .dct dictionary, or the file this dataset was converted from states the label literally. A gap left unresolved is one nothing in the survey explains, and it needs a person.

## Variables still needing documentation

| Variable | What is missing | Values seen |
|---|---|---|
| `qtr_perrv` | string-coded: encode it (labels cannot attach to strings) | Q1, Q2, Q3, Q4 |
| `visit_perrv` | string-coded: encode it (labels cannot attach to strings) | V2, V3, V4 |
| `b1q5_perrv` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06 |
| `b1q6_perrv` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06 |
| `b1q11_perrv` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q13_perrv` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q14_perrv` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b1q15_perrv` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06, 07, 08 |
| `b4q4_perrv` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b4q5_perrv` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `b4q7` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b4q8_perrv` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = not literate; 02 = literate without formal schooling : EGS/ NFEC/ AEC; 03 = literate without formal schooling: TLC; 04 = others; 05 = below primary; 06 = primary; 07 = middle; 08 = secondary | 01, 02, 03, 04, 05, 06, 07, 08, 10, 11, 12, 13 |
| `b6q4_act2_3pt1_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt1_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt1_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5 |
| `b6q4_act2_3pt2_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt2_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt2_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt3_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt3_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt3_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt4_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt4_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt4_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 7 |
| `b6q4_act2_3pt5_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt5_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b6q8_3pt5_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt6_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt6_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt6_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 7 |
| `b6q4_act2_3pt7_perrv` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt7_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b6q8_3pt7_perrv` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `no_qtr_perrv` | no_value_labels | 1, 2, 3, 4 |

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
