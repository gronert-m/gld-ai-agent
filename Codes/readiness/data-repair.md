# Repairing a file during data check

Data check reports reading problems before conversion. The readiness agent
uses `inspect_dataset_reading` to examine the file's encoding, separators,
quoting and record widths. A sample can suggest a reader; it cannot prove
that the reader correctly interprets every record. The agent explains its
choice and can consult the survey's layout documentation when needed.

For CSV, TSV, TAB and delimited TXT, `repair_dataset` tests the proposed
reader over the entire file. It writes a temporary file with the same
extension, UTF-8 text and standard quoting, then reopens it and compares
every parsed cell and column name. Numbers remain text during this repair:
`00123`, `NA`, blank fields, commas inside quoted fields and multiline
responses must survive unchanged. No record is skipped and no column is
renamed. An ambiguous layout, inconsistent record or undecodable byte must
be explained, not silently discarded. Excel and binary formats are not
repaired by this tool.

The existing confirmation panel shows the reason, proposed reading and
writing settings, checked row and column counts, repaired path and archive
path. One yes covers both publication and archiving. Enter or EOF declines.
The original file is untouched until that confirmation. A failed validation
never reaches the save question. A successful test validates preservation
under the chosen reader; it does not establish that the interpretation is
semantically correct.

For example, a repaired `Data/Original/households.csv` stays at that exact
path. The untouched input moves to `Data/Original/Archive/households.csv`.
If that archive name exists, the confirmation shows a free numbered name.
The archive of a file under `Data/Stata` is `Data/Stata/Archive`. Publication
rechecks the source and archive destination and restores the original if
replacement fails. The repair receipt, reader options, hashes and validation
counts are kept under `Work/harmonization-readiness/metadata/data_repairs/`.

After the agent closes, readiness detects its change and reruns data check.
The conversion plan is rebuilt from the current files. A later conversion
has its own confirmation and writes the separate `.dta` file. A repair does
not approve a conversion and does not waive a data finding.
