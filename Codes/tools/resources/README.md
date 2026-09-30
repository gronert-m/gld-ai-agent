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
