# Data Check

This check is report only. It converted nothing and changed nothing in the raw _M folder.

- Survey: `IND_1999_EUS`
- Status: `completed_with_findings`
- Where the data sits: `both`
- Harmonization can begin: `yes` (a .dta in Data/Stata is what it opens)

Data sits in both Data/Original and Data/Stata, so the two folders are compared name by name.

## Counts

| Count | Dataset names |
|---|---:|
| Names in total | 16 |
| Compared against another format | 0 |
| Agreed | 0 |
| Disagreed | 0 |
| Tried to check and could not | 14 |
| Nothing to compare against, only one file of that name | 2 |
| Conversions outstanding | 1 |
| Names with at least one format nobody could read | 14 |
| Formats that could not be read | 14 |
| Files duplicated under another name | 0 |

A disagreement is recorded and the run continues. Which of two disagreeing files is the correct one is a separate decision and this check does not make it.

"Nothing to compare against" is not a shortfall. A dataset delivered as a single .dta is already in the format harmonization reads, and there is no second copy to hold it against. It is counted apart from "tried to check and could not" because only the second is something to act on.

The last three rows overlap the others on purpose. A name can be counted under Agreed and still have a format nobody could open, and the rows above them on their own would hide that.

## Review

| Filename | Extensions | Equivalence | Reasons | Method |
|---|---|---|---|---|
| `Block31-sch10-Indebtedness-rural-labour-households-Records` | .dta, .missrecode | not compared, could not read | Block31-sch10-Indebtedness-rural-labour-households-Records.missRecode: could not check (unsupported_format:.missrecode (Block31-sch10-Indebtedness-rural-labour-households-Records.missRecode)) | not_read |
| `Block3-sch10--Household-Characteristics-records` | .dta, .missrecode | not compared, could not read | Block3-sch10--Household-Characteristics-records.missRecode: could not check (unsupported_format:.missrecode (Block3-sch10--Household-Characteristics-records.missRecode)) | not_read |
| `Block4-sch10-and-10dot1-Records-combined` | .dta, .missrecode | not compared, could not read | Block4-sch10-and-10dot1-Records-combined.missRecode: could not check (unsupported_format:.missrecode (Block4-sch10-and-10dot1-Records-combined.missRecode)) | not_read |
| `Block4-sch10-persons-demographic-migration-records` | .dta, .missrecode | not compared, could not read | Block4-sch10-persons-demographic-migration-records.missRecode: could not check (unsupported_format:.missrecode (Block4-sch10-persons-demographic-migration-records.missRecode)) | not_read |
| `Block51-sch10-and-10dot1-Records-combined` | .dta, .missrecode | not compared, could not read | Block51-sch10-and-10dot1-Records-combined.missRecode: could not check (unsupported_format:.missrecode (Block51-sch10-and-10dot1-Records-combined.missRecode)) | not_read |
| `Block51-sch10-Persons-usual-principal-activity-Records` | .dta, .missrecode | not compared, could not read | Block51-sch10-Persons-usual-principal-activity-Records.missRecode: could not check (unsupported_format:.missrecode (Block51-sch10-Persons-usual-principal-activity-Records.missRecode)) | not_read |
| `Block52-sch10-and-10dot1-Records-combined` | .dta, .missrecode | not compared, could not read | Block52-sch10-and-10dot1-Records-combined.missRecode: could not check (unsupported_format:.missrecode (Block52-sch10-and-10dot1-Records-combined.missRecode)) | not_read |
| `Block52-sch10-Persons-subsidiary-activity-Records` | .dta, .missrecode | not compared, could not read | Block52-sch10-Persons-subsidiary-activity-Records.missRecode: could not check (unsupported_format:.missrecode (Block52-sch10-Persons-subsidiary-activity-Records.missRecode)) | not_read |
| `Block53-sch10-and-10dot1-Records-combined` | .dta, .missrecode | not compared, could not read | Block53-sch10-and-10dot1-Records-combined.missRecode: could not check (unsupported_format:.missrecode (Block53-sch10-and-10dot1-Records-combined.missRecode)) | not_read |
| `Block53-sch10-Persons-daily-activity-time-disposition-Records` | .dta, .missrecode | not compared, could not read | Block53-sch10-Persons-daily-activity-time-disposition-Records.missRecode: could not check (unsupported_format:.missrecode (Block53-sch10-Persons-daily-activity-time-disposition-Records.missRecode)) | not_read |
| `Block6-sch10-persons-unemployed-7daysweek-Records` | .dta, .missrecode | not compared, could not read | Block6-sch10-persons-unemployed-7daysweek-Records.missRecode: could not check (unsupported_format:.missrecode (Block6-sch10-persons-unemployed-7daysweek-Records.missRecode)) | not_read |
| `Block71-sch10-Persons-availability-for-work-Records` | .dta, .missrecode | not compared, could not read | Block71-sch10-Persons-availability-for-work-Records.missRecode: could not check (unsupported_format:.missrecode (Block71-sch10-Persons-availability-for-work-Records.missRecode)) | not_read |
| `Block72-sch10-Persons-change-of-work-Records` | .dta, .missrecode | not compared, could not read | Block72-sch10-Persons-change-of-work-Records.missRecode: could not check (unsupported_format:.missrecode (Block72-sch10-Persons-change-of-work-Records.missRecode)) | not_read |
| `Block8-sch10-Females-domestic-duties-Records` | .dta, .missrecode | not compared, could not read | Block8-sch10-Females-domestic-duties-Records.missRecode: could not check (unsupported_format:.missrecode (Block8-sch10-Females-domestic-duties-Records.missRecode)) | not_read |
| `IND_1999_NSS55-SCH10_NCO_68_to_2004_conversion` | .csv | not compared, only one file | no .dta in Data/Stata, conversion needed | read_not_compared |
| `India_occup_correspondences` | .dta | not compared, only one file |  | not_read |

Equivalence lists the formats that agree with each other. Method says how: `digest` means the files are identical byte for byte, `profile` means the six comparison criteria were measured and matched, `not_read` means no file was opened.

## Conversions outstanding

These datasets have no .dta. This version reports them and does not convert them. See `conversion_log.md` for the file-by-file state.

- `C:\Users\wb510859\WBG\GLD - Current Contributors\510859_AS\IND\IND_1999_EUS\IND_1999_EUS_V01_M\Data\Original\IND_1999_NSS55-SCH10_NCO_68_to_2004_conversion.csv`

## Recording a conversion you did by hand

Write `manual_conversions.json` in this folder naming the source, its sha256 and the .dta it produced. It appears as a note above, with the hash re-checked on every run so a note cannot outlive the file it describes.

