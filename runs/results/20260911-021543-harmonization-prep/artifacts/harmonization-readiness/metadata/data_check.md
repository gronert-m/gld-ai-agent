# Data Check

This check is report only. It converted nothing and changed nothing in the raw _M folder.

- Survey: `THA_2003_LFS-Q1`
- Status: `success`
- Where the data sits: `stata_only`
- Harmonization can begin: `yes` (a .dta in Data/Stata is what it opens)

All data is in Data/Stata. It is already in Stata format and nothing needs converting.

## Counts

| Count | Dataset names |
|---|---:|
| Names in total | 2 |
| Compared against another format | 0 |
| Agreed | 0 |
| Disagreed | 0 |
| Tried to check and could not | 0 |
| Nothing to compare against, only one file of that name | 2 |
| Conversions outstanding | 0 |
| Names with at least one format nobody could read | 0 |
| Formats that could not be read | 0 |
| Files duplicated under another name | 0 |

A disagreement is recorded and the run continues. Which of two disagreeing files is the correct one is a separate decision and this check does not make it.

"Nothing to compare against" is not a shortfall. A dataset delivered as a single .dta is already in the format harmonization reads, and there is no second copy to hold it against. It is counted apart from "tried to check and could not" because only the second is something to act on.

The last three rows overlap the others on purpose. A name can be counted under Agreed and still have a format nobody could open, and the rows above them on their own would hide that.

## Review

| Filename | Extensions | Equivalence | Reasons | Method |
|---|---|---|---|---|
| `changwad_subnatid2_prev` | .dta | not compared, only one file |  | not_read |
| `lfs461` | .dta | not compared, only one file |  | not_read |

Equivalence lists the formats that agree with each other. Method says how: `digest` means the files are identical byte for byte, `profile` means the six comparison criteria were measured and matched, `not_read` means no file was opened.

## Recording a conversion you did by hand

Write `manual_conversions.json` in this folder naming the source, its sha256 and the .dta it produced. It appears as a note above, with the hash re-checked on every run so a note cannot outlive the file it describes.

