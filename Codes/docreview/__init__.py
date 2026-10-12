"""GLD document-review READ PATH (Workstream 2).

A standalone, read-only module that inspects one survey's Doc folder and decides
what should happen to each file. It MOVES NOTHING: the only writes are the
review table and dry-run audit under this module's own ``out/`` directory, plus
the synthetic ``fixtures/`` used by the tests.
"""
