from __future__ import annotations

from pathlib import Path
import sys

# CHANGED (2026-10-03, household list): the guard of household-heads.csv
# lives in Codes/readiness. It is appended to the path, so no module of
# Codes/readiness takes the place of a module of this folder.
_READINESS = str(Path(__file__).resolve().parents[1] / "readiness")
if _READINESS not in sys.path:
    sys.path.append(_READINESS)

import household_guard  # noqa: E402
import row_values_guard  # noqa: E402


def resolve_inside_workspace(workspace: Path, cwd: str | None = None) -> Path:
    """Resolve ``cwd`` under ``workspace`` and refuse anything that lands outside.

    The refusal names the path as the caller gave it, never the resolved
    target, so an error does not disclose the real folder layout.

    CHANGED (2026-10-03, household list): household-heads.csv is refused
    with household_guard.REFUSAL, by the name given and by the name of the
    file behind a link. Owner, 2026-10-03: "the household id should he
    stored somewhere but not in the output".

    CHANGED (2026-11-12, saved approved values): a file that holds row
    values is refused with row_values_guard.REASON, by its folder, through
    a link and by its first line. The folder itself passes.
    """
    base = workspace.resolve()
    target = (base / cwd).resolve() if cwd else base
    household_guard.check(cwd, target)
    row_values_guard.check(cwd, target)
    if target != base and base not in target.parents:
        raise ValueError(f"Path is outside workspace: {cwd}")
    return target


def is_inside_workspace(path: Path, workspace: Path) -> bool:
    """True when the real file behind ``path`` sits under ``workspace``.

    ``workspace`` must already be resolved. A symlink whose target leaves the
    workspace fails this test, the same rule wba.search_files applies.

    CHANGED (2026-10-03, household list): household-heads.csv fails this
    test too, so no walk of the pack reads it. CHANGED (2026-10-03, guard
    round 2): a file whose first line is the header of the list fails it
    too, whatever its name. The guard reads the first line only.
    """
    resolved = path.resolve()
    if household_guard.refused(path, resolved):
        return False
    # A file that holds row values fails this test too (2026-11-12), so no
    # walk of the pack reads it.
    if row_values_guard.holds_row_values(path, resolved):
        return False
    return resolved == workspace or workspace in resolved.parents
