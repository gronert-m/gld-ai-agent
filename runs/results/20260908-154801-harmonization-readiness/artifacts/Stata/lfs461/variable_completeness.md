# Variable profile completeness

This check is report only. It did not change the survey's data or its programs.

- Survey: `THA_2003_LFS-Q1`
- Dataset: `THA_2003_LFS-Q1_V01_M\Data\Stata\lfs461.dta`
- Complete: `no`

## Counts

| Count | Variables |
|---|---:|
| Variables in total | 61 |
| Complete: labelled, or every gap closed by an exact source | 55 |
| Of which labelled fully in the dataset itself | 55 |
| No variable label | 2 |
| Categorical with no value labels | 4 |
| Categorical with some values unlabelled | 0 |
| Closed fully from an exact source | 0 |
| Partially recovered, still open | 0 |
| The source dataset contributed labels | 0 |
| Still unresolved | 6 |

A gap closed from an exact source is not a guess: a do-file, a .dct dictionary, or the file this dataset was converted from states the label literally. A gap left unresolved is one nothing in the survey explains, and it needs a person.

## Variables still needing documentation

| Variable | What is missing | Values seen |
|---|---|---|
| `rota_gr` | no_value_labels | 1, 2, 3, 4 |
| `month` | no_value_labels | 1, 2, 3 |
| `year` | no_value_labels | 46 |
| `enum` | no_value_labels | 11, 15, 16 |
| `yround` | no_variable_label | 461 |
| `wt_new` | no_variable_label |  |

## Documents that might explain the rest

Ranked by how likely the name is to be a codebook or dictionary. Nothing was read from them by this check.

| Document | Score |
|---|---:|
| `THA_2003_LFS-Q1_V01_M\Doc\Layout-Q1-46.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\Layout-Q3-46.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\THA_2003_LFS-Q1_DataLayout-Quarterly-Provincial-Q2.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\THA_2003_LFS-Q1_DataLayout-Quarterly-Provincial-Q4.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\THA_2003_LFS-Q1_DataLayout-Records1-5-Q2.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\THA_2003_LFS-Q1_DataLayout-Records1-5-Q3.xls` | 3 |
| `THA_2003_LFS-Q1_V01_M\Doc\THA_2003_LFS-Q1_DataLayout-Records1-5-Q4.xls` | 3 |
