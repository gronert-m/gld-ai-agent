import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "mac"))
from journal_tools import journal_tools
from workspaces import MultiWorkspaceTools


def call(tools, name, **args):
    return json.loads(tools.execute(name, json.dumps(args)))


def test_mac_cross_workspace_tree_move_and_restore(tmp_path):
    root = tmp_path.resolve()
    left, right, state = root / "left", root / "right", root / "state"
    left.mkdir()
    right.mkdir()
    (left / "folder").mkdir()
    (left / "folder" / ".DS_Store").write_bytes(b"metadata")
    (left / "folder" / "report.txt").write_text("content")
    scopes = MultiWorkspaceTools([{"id": "left", "path": str(left)}, {"id": "right", "path": str(right)}],
                                 root / "app", state, mode="auto")
    tools = journal_tools(scopes, state)
    moved = call(tools, "move_path", path=str(left / "folder"), destination=str(right / "folder"))
    assert moved["ok"], moved
    assert (right / "folder" / ".DS_Store").read_bytes() == b"metadata"
    assert call(tools, "rollback_file_operation", operation_id=moved["operation_id"])["ok"]
    assert (left / "folder" / "report.txt").read_text() == "content"


def test_mac_scope_revocation_and_denial_are_enforced(tmp_path):
    root = tmp_path.resolve()
    source, state = root / "workspace", root / "state"
    source.mkdir()
    (source / "file.txt").write_text("keep")
    allowed = [True]

    class Deny:
        calls = 0

        def request(self, proposal):
            self.calls += 1
            return False

    approvals = Deny()
    scopes = MultiWorkspaceTools([{"id": "one", "path": str(source)}], root / "app", state,
                                 approvals=approvals, scope_check=lambda _: allowed[0])
    tools = journal_tools(scopes, state)
    assert call(tools, "trash_path", path="file.txt")["status"] == "denied"
    assert "denied" in call(tools, "trash_path", path="file.txt")["error"]
    assert approvals.calls == 1
    allowed[0] = False
    assert "revoked" in call(tools, "checkpoint_paths", paths=["file.txt"])["error"]
    assert (source / "file.txt").read_text() == "keep"


def test_mac_tree_does_not_silently_skip_protected_files(tmp_path):
    root = tmp_path.resolve()
    source, state = root / "workspace", root / "state"
    (source / "folder").mkdir(parents=True)
    (source / "folder" / ".env").write_text("synthetic-private")
    scopes = MultiWorkspaceTools([{"id": "one", "path": str(source)}], root / "app", state, mode="auto")
    tools = journal_tools(scopes, state)
    result = call(tools, "move_path", path="folder", destination="moved")
    assert not result["ok"]
    assert (source / "folder" / ".env").read_text() == "synthetic-private"
    assert not (source / "moved").exists()
