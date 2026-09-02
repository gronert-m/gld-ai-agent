from __future__ import annotations

from pathlib import Path


def resolve_inside_workspace(workspace: Path, cwd: str | None = None) -> Path:
    base = workspace.resolve()
    target = (base / cwd).resolve() if cwd else base
    if target != base and base not in target.parents:
        raise ValueError(f"Path is outside workspace: {target}")
    return target
