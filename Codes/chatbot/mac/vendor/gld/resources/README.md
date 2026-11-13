# The ISIC and ISCO code lists

`isic_codes.txt` and `isco_codes.txt` are the official code lists that
`analyze_gld_classification` (in `../classifications.py`) tests codes
against. Each file is a CSV file with the columns `Code`, `Label` and
`Version`.

## Source

The files are the GLD quality-check lists. They come from the GLD
repository (worldbank/gld), folder
`Support/D - Q Checks/Single survey checks/Helper_programs_1.5`, on the
branch main at commit 43433bb. The copy here comes from the branch
feat/variable-domain-tools of this repository, folder
`Codes/harmonization/variable_checks/resources/`. The git blob hashes of
the two copies and of the GLD files are the same.

| File | Lines | Codes | Bytes | SHA-256 | Git blob |
|---|---|---|---|---|---|
| `isic_codes.txt` | 1641 | 1640 | 104238 | `53b20d0b36f4a142a44c76b1e09b8d6501c85ab937440242e84edd1d64193ebb` | `f3bb4c71c38c2d0abb5ffbdaeea25d083ad5b1d7` |
| `isco_codes.txt` | 1456 | 1455 | 84396 | `d80ab84f59b7c2f06a925ec2515fb7fefb234eff6d5bb652f22cd179ec37bc8c` | `1b0148d60c0fc3a6b2fc33293da3721b86eb2b5b` |

The first line of each file is the header. The other lines are codes.

## Versions

| File | Version | Codes |
|---|---|---|
| `isic_codes.txt` | `isic_2` | 216 |
| `isic_codes.txt` | `isic_3` | 412 |
| `isic_codes.txt` | `isic_3.1` | 421 |
| `isic_codes.txt` | `isic_4` | 591 |
| `isco_codes.txt` | `isco_1968` | 348 |
| `isco_codes.txt` | `isco_1988` | 517 |
| `isco_codes.txt` | `isco_2008` | 590 |

Most codes have four digits. The ISIC lists also hold the section letters
(A to Q, and A to U for `isic_4`). The `isco_1968` list also holds `X`,
`Y`, `X100`, `X200` and `X300`. Some labels hold Latin-1 bytes, so the
files are not valid UTF-8. The tool reads them with the bad bytes
replaced. The codes are plain ASCII, so no code changes.

## The rule

Keep both files byte-identical to the GLD lists. Do not edit, sort,
re-encode or fix a label here. If GLD changes a list, copy the new file
byte for byte and change the table above in the same commit. The test
`tests/test_classifications.py` checks the SHA-256 of each file, so a
changed byte fails the test.

## How the tool finds a list

1. If the call gives `helper_path`, the tool reads that file in the
   workspace.
2. Else, if the workspace holds exactly one `isic_codes.txt` or
   `isco_codes.txt`, the tool reads that file. Two or more files stop the
   call.
3. Else the tool reads the file in this folder.

The tool never downloads a list.

## The correspondence tables (build D2b)

Added on 2026-10-04 for the crosswalk step of build D. Owner, 2026-10-04:
"1 2 6 7 ... I think pretty much they are all important". The operation
`crosswalk` of the harmonization run maps each source code of
`industrycat_isic` or `occup_isco` through one of these tables. The reader is
`crosswalk_links` in `../classifications.py`. It checks the SHA-256 of each
file before it reads it, so a changed byte stops the table.

| Table | File | Maps | Lines | Bytes | SHA-256 | Git blob |
|---|---|---|---|---|---|---|
| `nace2_isic4` | `NACE2_ISIC4.txt` | NACE Rev. 2 to ISIC Rev. 4 | 997 | 18838 | `1220d7f920783418b82d0da6d35cf90a31d69efae47e41835417f5a3bdd5ebfe` | `888762b222fffc5efd24436cfb25a0918f5f023a` |
| `isic31_isic4` | `ISIC31_ISIC4.txt` | ISIC Rev. 3.1 to ISIC Rev. 4 | 738 | 41764 | `5edbf40aa5e75dd778782896dc2054a76bcd252c2fbad9f704d00a883a3f66a5` | `933196e58fd8ea553b8ee8aeacd963169a15b560` |
| `isco88_isco08` | `from_isco_88_to_isco_08_direct.txt` | ISCO-88 to ISCO-08 | 672 | 18874 | `1c0b0e733c451dd938a6f79ee18d77b8b20e9f8c8f9707606505766a4c58debe` | `b5271b13f4cbc88468e2c05c9affafc22442271c` |

The git blob is the hash of the bytes with no line-end change
(`git hash-object --no-filters`).

### Sources

1. `NACE2_ISIC4.txt` comes from the UN Statistics Division (UNSD), page
   "Classifications on economic statistics"
   (https://unstats.un.org/unsd/classifications/Econ), link "NACE2 -> ISIC
   Rev. 4". The GET of
   https://unstats.un.org/unsd/classifications/Econ/tables/ISIC/NACE2_ISIC4/NACE2_ISIC4.txt
   on 2026-10-04 (15:30 UTC) answered 200 with these bytes. The columns are
   `NACE2code`, `NACE2part`, `ISIC4code` and `ISIC4part`. The file of its
   change history (the same folder, `Change history.txt`, 242 bytes) has one
   entry of 2011-12-09: the ISIC link of the NACE group 46.6 changed from 466
   to 465, and no class link changed.
2. `ISIC31_ISIC4.txt` comes from the same UNSD page, link "ISIC Rev. 3.1 ->
   ISIC Rev. 4". The GET of
   https://unstats.un.org/unsd/classifications/Econ/tables/ISIC/ISIC31_ISIC4/ISIC31_ISIC4.txt
   on 2026-10-04 answered 200 with these bytes. The columns are
   `ISIC31code`, `partialISIC31`, `ISIC4code`, `partialISIC4` and `Detail`.
3. `from_isco_88_to_isco_08_direct.txt` is the ILO correspondence between
   ISCO-08 and ISCO-88, as the GLD repository holds it: worldbank/gld,
   folder `Support/Z - GLD Ecosystem Tools/ISIC ISCO conversion tool/
   Correspondence Tables`, last changed in commit ccce31a (2023-08-01). The
   copy came from the local clone of worldbank/gld (commit c645a3b). The
   ILO pages did not answer: the GETs of
   https://www.ilo.org/public/english/bureau/stat/isco/isco08/index.htm and
   https://www.ilo.org/public/english/bureau/stat/isco/docs/corrtab88-08.xls
   on 2026-10-04 answered 403 with a Cloudflare challenge page, and
   https://webapps.ilo.org/public/english/bureau/stat/isco/docs/corrtab88-08.xls
   went to ilostat.ilo.org with the same 403. The build does not pass a
   challenge page. The columns are `isco_08_4dig`, `isco_88_4dig` and the
   higher levels; the leading zeros are gone (110 is 0110), and the reader
   pads both codes to 4 digits. Two facts support the copy: the GLD table of
   ISIC Rev. 3.1 to ISIC Rev. 4 in the same folder has the same 737 links as
   the UNSD file above, and every code of the ISCO table is in the bundled
   `isco_1988` or `isco_2008` list.

### What the reader takes

| Table | Source codes | One target | Split codes (two or more targets) |
|---|---|---|---|
| `nace2_isic4` | 615 NACE classes (the rows with a code `dd.dd`; the dot goes) | 615 | 0 |
| `isic31_isic4` | 298 | 128 | 170 |
| `isco88_isco08` | 389 | 221 | 168 |

Every target code is in the bundled list of its version (`isic_4` or
`isco_2008`). The tables hold no weights, so a split code stays missing
and counts (the split rule "unresolved").

### The rule of the tables

Keep the three files byte-identical to their sources. Do not edit, sort or
re-encode them. The two UNSD files have CRLF line ends, and
`.gitattributes` keeps them (`-text`). If a source changes, copy the new
file byte for byte and change the tables above, `CROSSWALK_FILES` in
`../classifications.py` and the test `test_crosswalk.py` in the same
commit. The harmonization run never downloads a table.
