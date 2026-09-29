# Automated tests

Automated tests are small checks that confirm the parser and synchronization workflow still behave as expected after a code change. They use synthetic, short `.do` fixtures and in-memory catalogs; they do not download GLD files, modify GitHub, or write to `data/`.

Run all tests from the project root:

```powershell
py -3 -m unittest discover -s tests -t . -v
```

What each part means:

- `py -3`: run Python 3 on Windows.
- `-m unittest`: use Python's built-in test runner.
- `discover`: find test files automatically.
- `-s tests`: start in the `tests/` folder.
- `-t .`: treat the project root as the import base.
- `-v`: show each test name and whether it passed (`ok`) or failed.

A successful run ends with `OK`. If a test fails, do not run a full synchronization until the failure is understood or fixed.

## What is in `tests/`

```text
tests/
+- test_parser.py          # Tag parsing, notes, and automatic recovery rules.
+- test_sync.py            # Incremental sample and full synchronization behavior.
+- test_quality_gates.py   # Rules that decide whether a run passes quality checks.
+- test_validation.py      # Technical validation of JSONL corpus records.
+- __init__.py             # Lets Python discover this folder as a test package.
+- fixtures/               # Small synthetic .do examples used by parser tests.
```

## What the tests cover

| Test area | Examples of what is checked |
|---|---|
| Parser | Malformed or repeated tags, variable notes, recovery rules, and unresolved structures. |
| Synchronization | A new file is added, a modified file is replaced, a deleted file is removed, and a later sample adds only files not already sampled. |
| Quality gate | A run fails when its permitted issue threshold is exceeded. |
| Corpus validation | Required fields, unique identifiers, valid line ranges, and Git blob consistency. |

The synchronization tests use fake GitHub catalogs and source bytes entirely in memory. They verify the workflow safely without changing the sample corpus, full corpus, states, runs, or logs that you created.

Quality gates are documented in [quality_gates.md](quality_gates.md).