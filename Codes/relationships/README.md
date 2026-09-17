# Dataset relationships and optional assembly

Default prep classifies the datasets and their relationships after label work.
`--classify-live` authorizes classification; `--no-classify` skips it. Reports are
`metadata/relationship-classification.json`, `.md` and a separate journal. They
describe questionnaire modules, supporting lookups, panel evidence, separate
person samples (including sex, age or month splits), mixtures and unknowns.
Rotation panels need documentation evidence; repeated IDs are not sufficient.
Each component of a mixed classification needs an explicit basis. A person
decides the solution; classification does not choose keys or execute assembly.

The report begins with a dataset inventory and measured header counts, followed by
the overall judgment, release/version flags, an advisory master and shared-variable
issues. Master criteria are stated explicitly and never imply that another sample
can be dropped. Revised releases, duplicates and precombined files are separate
flags; documenting a combined release is not a coverage check of its components.

The classifier may call `compare_shared_variables` only with identifiers cited
from retrieved documentation. `dataset_review.py` performs the bounded local read
and returns aggregate equality, missingness, alignment and metadata-conflict counts.
It does not search for keys, convert values or assemble data. Shared columns remain
unverified without a valid comparison. A recommendation to retain the master value
requires measured agreement and no unresolved definition conflicts. The model
cannot author successful comparison receipts or invent row/variable counts.
The version 2 classification schema validates the model's submission. The saved
report additionally contains locally generated inventory facts, comparison
receipts and shared-variable findings; those fields are rejected in model input.

This comparator requires complete, unique identifiers in both files. Repeated-key
relationships such as household-to-person comparisons remain unverified, with the
duplicate/missing-key counts shown. Reads are limited to 512 MiB per file, two
million rows per file and twelve million selected cells across the pair. Exceeding
a limit produces an explicit unverified result; it does not trigger sampling or a
search for another key. Exact agreement on matched rows is separate from the
recommendation: conflicting definitions or unmatched using records still require
review, and entirely missing values cannot establish informative agreement.

The assembly backend below is retained for explicit `--assemble-live` runs.
It builds the full survey population before matching GLD variables. The agent
proposes relationships; local tools prove the proposed operations against the
actual files. Raw datasets are read-only inputs.

## Schemas, tools, and prompts

| Layer | Files | Responsibility |
|---|---|---|
| Classification | `classification_agent.py`, `prompts/relationship-classifier.md`, `schemas/relationship-classification.schema.json` | Default prep: describe dataset roles and relationships using documented evidence, record uncertainty, and leave the solution to a person. |
| Dataset review | `dataset_review.py` | Read header counts and compare shared columns using documented identifiers; return aggregate findings without changing files. |
| Schemas | `schemas/assembly-plan.schema.json`, `coverage-check.schema.json`, `*-input.schema.json`, `assembly-result.schema.json` | Versioned decisions, tool arguments and aggregate results. Unknown fields are rejected. |
| Tools | `assembly_tools.py` | Test person/period keys, lossless activity reshaping and combined-file coverage. Return counts and metadata, not respondent values. |
| Executor | `assembly_plan.py` | Validate file decisions, execute ordered merge/append/reshape groups, reconcile population, publish checked datasets and provenance. |
| Prompt | `prompts/assembly-planner.md` | Explain the decisions, evidence standards and stopping rules. It cannot override a tool's blocking result. |
| Agent | `relationship_agent.py` | Mount the tools and their schemas, keep a journal, require an unchanged successful preview before submission. |
| Workbook reader | `../varprofile/workbook_metadata.py` | Read exact raw variable/category identities, label sources and uncertainty. Check that the workbook has not changed. |
| Stata reproduction | `assembly_stata.py`, `assembly_artifacts.py` | Generate a do-file and optionally compare actual Stata outputs with Python results. Preserve edited files and retire prior success markers. |
| GLD matching | `../varprofile/assembled_applicability.py`, `../varprofile/prompts/gld-variable-matching.md`, `../varprofile/schemas/gld-variable-matching.schema.json` | Independently match each published output; carry workbook labels and source-column history into review suggestions. |

`assembly_contract.py` loads the same JSON schemas for model tool definitions and
local structural validation. The executor adds semantic and measured checks;
passing a JSON schema alone is never sufficient to publish data.

## Plan version 2

Every source has a role (`population`, `module`, or `reference`), a disposition,
and evidence. Groups form an ordered dependency graph: raw files or earlier
groups can feed an append, merge, or reshape. This supports both append-then-merge
and merge-then-append. No operation is chosen from column count alone.

Each final output has an `output_specs` entry:

- `unit`: `person` or `person_period`.
- `person_key` and `time_key`: complete, nonmissing, unique final identity.
- `population`: raw identity columns mapped to final key columns, plus explicit
  sample/period constants where needed. The union must equal the final population.
- `weight_columns` and `design_columns`: preserved fields requiring interpretation.
- `evidence`: why this output and observation unit are appropriate.

Every population source must be represented, including a source replaced by a
proved duplicate or combined file. A combined-file shortcut requires a passing
check for each replaced component. All component columns must either be mapped
and checked or have an explicit reason that they are not required. Nonmissing
mapped values, identities, types and label definitions must agree. A larger
combined row count or matching variable names alone proves nothing.

A reshape names real `id_keys`, `activity_key` and varying `values`. Activity
identifiers are retained as wide columns too. Remaining fields must be constant
within the person/period. Duplicate activity keys block the step; no record is
arbitrarily selected, aggregated or dropped. Stable slot suffixes and column
lineage explain where each wide field came from.

A merge uses declared keys and cardinality, with `unmatched_policy` of `all` or
`master`. Both preserve every master record. `master` can exclude using-only
module/reference rows only with a recorded reason and count. Final population
reconciliation still forbids respondent loss. Appends retain all rows and test
the complete final key; a sample or time namespace may be necessary.

`gld_src###` flags identify physical source files contributing to each row.
Verified combined-file and duplicate aliases are listed separately in
`metadata_sources`, so completed labels remain available from a replaced file.
Every alias must be backed by the measured proof and current source fingerprints.
Conflicting workbook definitions block combining the affected column; proposed
labels retain their uncertainty.

`gld_src###` source flags are preserved through each operation. Weights and
sampling design variables are copied unchanged; pooling creates a review warning.
The agent does not calculate combined weights or infer a rotation design from
repeating identifiers. A dedicated documentation/design analysis remains deferred.

## Publication and verification

A ready preview contains source hashes. Execution rechecks them, writes staging
files, reads back all values and metadata, and publishes the manifest last. Label
workbook hashes are checked around planning, assembly and final matching. Proposed
labels are used as metadata; they never overwrite raw or assembled DTA labels.
Uncertain or conflicting labels cannot produce a confirmed GLD match.

The public `assembly/DatasetAssembly.do` uses editable folder macros and temporary
intermediates. It writes only to `assembly/stata-reproduced`. It repeats identity,
coverage and population assertions. `--verify-assembly` runs a fresh isolated Stata
reproduction and compares every output value, column, label and format. The receipt
reports `generated`, `verified`, `failed`, or `not_run`; only `verified` means an
actual successful Stata comparison. The mailbox returns the do-file and aggregate
reports, not assembled datasets, workbooks or raw Stata logs.

Version 1 remains supported by the local engine for existing callers. The new
planner requires version 2. Legacy fallback reports do not establish a published
assembly or feed final GLD matching.
