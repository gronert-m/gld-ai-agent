# Variable profile completeness

This check is report only. It did not change the survey's data or its programs.

- Survey: `PHL_2022_LFS`
- Dataset: `PHL_2022_LFS_V01_M\Data\Stata\PHL_LFS_2022.dta`
- Complete: `no`

## Counts

| Count | Variables |
|---|---:|
| Variables in total | 55 |
| Complete: labelled, or every gap closed by an exact source | 27 |
| Of which labelled fully in the dataset itself | 27 |
| No variable label | 0 |
| Categorical with no value labels | 0 |
| String-coded (needs encoding) | 28 |
| Categorical with some values unlabelled | 0 |
| Closed fully from an exact source | 0 |
| Partially recovered, still open | 0 |
| The source dataset contributed labels | 0 |
| Still unresolved | 28 |

A gap closed from an exact source is not a guess: a do-file, a .dct dictionary, or the file this dataset was converted from states the label literally. A gap left unresolved is one nothing in the survey explains, and it needs a person.

## Variables still needing documentation

| Variable | What is missing | Values seen |
|---|---|---|
| `mstat` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6 |
| `conwr` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5 |
| `work` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `arrangement` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6 |
| `job` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `natem` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `pwmore` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `pladdw` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `ftwork` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `pclass` | string-coded: encode it (labels cannot attach to strings) | 0, 1, 2, 3, 4, 5, 6 |
| `ojob` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `lookw` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `ftwork1` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `wynot` | string-coded: encode it (labels cannot attach to strings) | 0, 1, 2, 3, 4, 5, 61, 62, 63, 7, 8, 9 |
| `avail` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `prevjob` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `pufnewempstat` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `cursch` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4 |
| `gradtech` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `nformal` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `pfwrk` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `pbasis` | string-coded: encode it (labels cannot attach to strings) | 0, 1, 2, 3, 4, 5, 6, 7 |
| `njobs` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5 |
| `flwrk` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `jobsm` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3, 4, 5, 6 |
| `ltlookw` | string-coded: encode it (labels cannot attach to strings) | 1, 2, 3 |
| `willing` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |
| `online` | string-coded: encode it (labels cannot attach to strings) | 1, 2 |

## Documents that might explain the rest

Ranked by how likely the name is to be a codebook or dictionary. Nothing was read from them by this check.

| Document | Score |
|---|---:|
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_april_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_august_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_december_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_february_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_january_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_july_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_june_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_march_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_may_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_november_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Doc\Technical\Codebook\lfs_october_2022_metadata(dictionary).xlsx` | 9 |
| `PHL_2022_LFS_V01_M\Data\Original\lfs_april_2022_metadata(dictionary).xlsx` | 4 |
| `PHL_2022_LFS_V01_M\Data\Original\lfs_august_2022_metadata(dictionary).xlsx` | 4 |
| `PHL_2022_LFS_V01_M\Data\Original\lfs_december_2022_metadata(dictionary).xlsx` | 4 |
| `PHL_2022_LFS_V01_M\Data\Original\lfs_february_2022_metadata(dictionary).xlsx` | 4 |
