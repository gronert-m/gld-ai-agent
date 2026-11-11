"""Keep recovery operations inside the Mac app's currently selected folders."""
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from file_actions import FileActions


def journal_tools(workspaces, state, control=None):
    selected = list(workspaces.workspaces.values())
    mode = selected[0].mode

    def validate(path):
        for tool in sorted(selected, key=lambda t: len(t.root.parts), reverse=True):
            if path == tool.root:
                raise ValueError("Cannot change or checkpoint an entire granted workspace root.")
            if path.is_relative_to(tool.root):
                if getattr(tool, "move_scope_check", lambda: True)() is not True:
                    raise PermissionError("Folder permission was revoked.")
                if path.name == ".DS_Store":
                    tool.scoped_path(str(path.parent.relative_to(tool.root)), allow_root=True)
                else:
                    tool.scoped_path(str(path.relative_to(tool.root)))
                if any(path == p or path.is_relative_to(p) or p.is_relative_to(path)
                       for p in tool.denied_absolute):
                    raise PermissionError("A write involving this path was denied this turn.")
                return
        raise PermissionError("Path is outside the selected folders.")

    def check():
        if control:
            control.check()

    def approve(proposal):
        tool = selected[0]
        started = time.monotonic()
        try:
            approved = tool.approvals is not None and tool.approvals.request({
                "tool": proposal["tool"], "workspace": str(tool.root), "arguments": proposal,
                "files": {}, "backup_required": True, "diff": None}) is True
        finally:
            tool.approval_wait_seconds += time.monotonic() - started
        if not approved:
            for path in proposal.get("paths", []):
                tool.denied_absolute.add(Path(path))
        return approved

    return FileActions(selected[0].root, Path(state) / "file-journal", validate, approve, check, mode,
                       roots=[tool.root for tool in selected])
