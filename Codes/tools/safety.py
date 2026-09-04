from __future__ import annotations

from pathlib import Path


def resolve_inside_workspace(workspace: Path, cwd: str | None = None) -> Path:
    """Resolve ``cwd`` under ``workspace`` and refuse anything that lands outside.

    The refusal names the path as the caller gave it, never the resolved
    target, so an error does not disclose the real folder layout.
    """
    base = workspace.resolve()
    target = (base / cwd).resolve() if cwd else base
    if target != base and base not in target.parents:
        raise ValueError(f"Path is outside workspace: {cwd}")
    return target


def is_inside_workspace(path: Path, workspace: Path) -> bool:
    """True when the real file behind ``path`` sits under ``workspace``.

    ``workspace`` must already be resolved. A symlink whose target leaves the
    workspace fails this test, the same rule wba.search_files applies.
    """
    resolved = path.resolve()
    return resolved == workspace or workspace in resolved.parents
