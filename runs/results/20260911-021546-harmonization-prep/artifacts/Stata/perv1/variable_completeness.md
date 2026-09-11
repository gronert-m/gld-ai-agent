# Variable profile completeness

This check is report only. It did not change the survey's data or its programs.

- Survey: `IND_2023_PLFS`
- Dataset: `IND_2023_PLFS_V01_M\Data\Stata\perv1.dta`
- Complete: `no`

## Counts

| Count | Variables |
|---|---:|
| Variables in total | 139 |
| Complete: labelled, or every gap closed by an exact source | 78 |
| Of which labelled fully in the dataset itself | 78 |
| No variable label | 0 |
| Categorical with no value labels | 15 |
| String-coded (needs encoding) | 45 |
| Categorical with some values unlabelled | 1 |
| Closed fully from an exact source | 0 |
| Partially recovered, still open | 0 |
| The source dataset contributed labels | 0 |
| Still unresolved | 61 |

A gap closed from an exact source is not a guess: a do-file, a .dct dictionary, or the file this dataset was converted from states the label literally. A gap left unresolved is one nothing in the survey explains, and it needs a person.

## Variables still needing documentation

| Variable | What is missing | Values seen |
|---|---|---|
| `qtr_perv1` | string-coded: encode it (labels cannot attach to strings) | Q1, Q2, Q3, Q4 |
| `b1q3_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q5_perv1` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06 |
| `b1q11_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q13_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b1q14_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b1q15_perv1` | string-coded: encode it (labels cannot attach to strings) | 01, 02, 03, 04, 05, 06, 07, 08 |
| `b4q4_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b4q5_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `b4q7_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b4q8_perv1` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = not literate; 02 = literate without formal schooling : EGS/ NFEC/ AEC; 03 = literate without formal schooling: TLC; 04 = others; 05 = below primary; 06 = primary; 07 = middle; 08 = secondary | 01, 02, 03, 04, 05, 06, 07, 08, 10, 11, 12, 13 |
| `b4q12_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6 |
| `b4pt1q3_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b4pt1q5_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6 |
| `b4pt1q6_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `b4pt1q7_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 9 |
| `b5pt1q7_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b5pt1q9_perv1` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = proprietary: male; 02 = proprietary: female; 03 = partnership: with members from same household; 04 = partnership: with members from different household; 05 = partnership: Government/local body; 06 = partnership: Public Sector Enterprises; 07 = partnership: Autonomous Bodies; 08 = partnership: Public/Private limited company | 01, 02, 03, 04, 05, 06, 07, 08, 10, 11, 12, 19 |
| `b5pt1q10_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 9 |
| `b5pt1q11_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b5pt1q12_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b5pt1q13_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b5pt1q14_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b5pt2q3_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 51 |
| `b5pt2q8_perv1` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = proprietary: male; 02 = proprietary: female; 03 = partnership: with members from same household; 04 = partnership: with members from different household; 05 = partnership: Government/local body; 06 = partnership: Public Sector Enterprises; 07 = partnership: Autonomous Bodies; 08 = partnership: Public/Private limited company | 01, 02, 03, 04, 05, 06, 07, 08, 10, 11, 12, 19 |
| `b5pt2q9_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 9 |
| `b5pt2q10_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b5pt2q11_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b5pt2q12_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b5pt2q13_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `b5pt3q5_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b5pt3q6_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5 |
| `b5pt3q7_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5 |
| `b5pt3q8_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7 |
| `b5pt3q9_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5 |
| `b5pt3q10_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `b5pt3q11_perv1` | string-coded: encode it (labels cannot attach to strings). Encode with, per IND_2023_PLFS_V01_M\Doc\Technical\DDI-IND-CSO-PLFS-2023-24.xml (DDI): 01 = retrenchment/lay-off without pay; 02 = end of contract/quit; 03 = not operating the unit; 04 = lack of work in the area; 05 = retiremement; 06 = child care; 07 = household responsibilities other than child care; 08 = health related reasons | 01, 02, 03, 04, 05, 06, 07, 08, 10, 19 |
| `b5pt3q12_perv1` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6, 7, 9 |
| `b6q4_act2_3pt1_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 71, 72 |
| `b6q6_act2_3pt1_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_3pt2` | partial_value_labels | 42, 61, 62, 71, 72, 82, 98, 99 |
| `b6q4_act2_3pt2_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt2_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 |
| `b6q8_3pt2_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt3_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt3_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt3` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt4_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt4_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9 |
| `b6q8_3pt4_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 8 |
| `b6q4_act2_3pt5_act2_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 72 |
| `b6q6_act2_3pt5_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 |
| `b6q8_3pt5_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt6_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 71, 72 |
| `b6q6_act2_3pt6_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 |
| `b6q8_3pt6_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `b6q4_act2_3pt7_perv1` | string-coded: encode it (labels cannot attach to strings) | 11, 12, 21, 31, 41, 42, 51, 61, 62, 71, 72 |
| `b6q6_act2_3pt7_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 11 |
| `b6q8_3pt7_perv1` | no_value_labels | 0, 1, 2, 3, 4, 5, 6 |
| `no_qtr_perv1` | no_value_labels | 3, 4 |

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
