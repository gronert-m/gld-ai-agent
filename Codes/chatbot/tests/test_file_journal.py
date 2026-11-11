"""Recovery behavior on synthetic files only; no model or user data."""
import errno
import json
import os
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_journal
from file_actions import FileActions
from file_journal import FileJournal, fingerprint


@pytest.mark.skipif(os.name != "nt", reason="Native NTFS and Windows security test")
@pytest.mark.parametrize("action", ["copy", "write", "trash"])
def test_windows_streams_and_security_roundtrip(setup, action):
    root, journal = setup
    source = root / "download.txt"
    source.write_text("before")
    with open(str(source) + ":Zone.Identifier", "w") as stream:
        stream.write("[ZoneTransfer]\nZoneId=3\n")
    expected = fingerprint(source)
    assert expected["."]["streams"]
    target = root / "copy.txt"
    result = journal.apply(action, source, target, content="after")
    if action == "copy":
        assert fingerprint(target) == expected
    elif action == "write":
        updated = fingerprint(source)["."]
        assert updated["streams"] == expected["."]["streams"]
        assert updated["security"] == expected["."]["security"]
    journal.rollback(result["operation_id"])
    assert fingerprint(source) == expected


@pytest.fixture
def setup(tmp_path):
    root = tmp_path / "workspace"
    root.mkdir()

    def validate(path):
        if path == root or not path.is_relative_to(root):
            raise PermissionError("Outside workspace")

    journal = FileJournal(tmp_path / "state", validate, lambda _: True)
    return root, journal


def tree(root):
    source = root / "original"
    (source / "nested" / "empty").mkdir(parents=True)
    (source / "nested" / "space and unicode-é.txt").write_text("original\n", encoding="utf-8")
    (source / "binary.bin").write_bytes(bytes(range(256)) * 65537)  # Above old 12 MB cap.
    return source


@pytest.mark.parametrize("action", ["move", "copy", "trash"])
def test_tree_roundtrip_and_undo_the_undo(setup, action):
    root, journal = setup
    source = tree(root)
    expected = fingerprint(source)
    target = root / "destination"
    result = journal.apply(action, source, target)
    assert result["ok"]
    assert source.exists() == (action == "copy")
    if action != "trash":
        assert fingerprint(target) == expected
    restored = journal.rollback(result["operation_id"])
    assert fingerprint(source) == expected
    assert not target.exists()
    journal.rollback(restored["operation_id"])
    assert source.exists() == (action == "copy")
    assert target.exists() == (action != "trash")


def test_cross_device_tree_move(setup, monkeypatch):
    root, journal = setup
    source = tree(root)
    expected = fingerprint(source)
    target = root / "on-other-drive"
    original = file_journal.rename_new

    def rename(a, b):
        if a == source and b == target:
            raise OSError(errno.EXDEV, "different drive")
        return original(a, b)

    monkeypatch.setattr(file_journal, "rename_new", rename)
    result = journal.apply("move", source, target)
    assert not source.exists()
    assert fingerprint(target) == expected
    journal.rollback(result["operation_id"])
    assert fingerprint(source) == expected
    assert not target.exists()


def test_text_write_mkdir_and_restart_restore(setup):
    root, journal = setup
    path = root / "data.txt"
    path.write_text("before")
    changed = journal.apply("write", path, content="after")
    restarted = FileJournal(journal.state, journal.validate, lambda _: True)
    restarted.rollback(changed["operation_id"])
    assert path.read_text() == "before"
    created = restarted.apply("mkdir", root / "created")
    restarted.rollback(created["operation_id"])
    assert not (root / "created").exists()


def test_copy_rollback_does_not_rewrite_unchanged_source(setup):
    root, journal = setup
    source = root / "source.txt"
    source.write_text("source")
    identity = source.stat().st_ino
    copied = journal.apply("copy", source, root / "target.txt")
    journal.rollback(copied["operation_id"])
    assert source.stat().st_ino == identity


def test_checkpoint_external_edits_and_absent_paths(setup):
    root, journal = setup
    path, new = root / "original.txt", root / "new.txt"
    path.write_text("before")
    checkpoint = journal.apply("checkpoint", paths=[path, new])
    path.write_text("external edit")
    new.write_text("new file")
    undo = journal.rollback(checkpoint["operation_id"])
    assert path.read_text() == "before" and not new.exists()
    journal.rollback(undo["operation_id"])
    assert path.read_text() == "external edit" and new.read_text() == "new file"


def test_move_after_internal_edits_does_not_carry_recovery_files(setup):
    root, journal = setup
    source = root / "folder"
    source.mkdir()
    (source / "file.txt").write_text("before")
    journal.apply("write", source / "file.txt", content="after")
    assert list(source.iterdir()) == [source / "file.txt"]
    result = journal.apply("move", source, root / "destination")
    journal.rollback(result["operation_id"])
    assert (source / "file.txt").read_text() == "after"


def test_later_edit_blocks_normal_rollback(setup):
    root, journal = setup
    path = root / "data.txt"
    path.write_text("before")
    result = journal.apply("write", path, content="after")
    path.write_text("user edit")
    with pytest.raises(ValueError, match="conflict"):
        journal.rollback(result["operation_id"])
    assert path.read_text() == "user edit"


def test_existing_destination_root_and_overlapping_paths_rejected(setup):
    root, journal = setup
    source = root / "folder"
    source.mkdir()
    target = root / "existing"
    target.write_text("untouched")
    with pytest.raises(FileExistsError):
        journal.apply("move", source, target)
    with pytest.raises(ValueError, match="overlap"):
        journal.apply("move", source, source / "child")
    with pytest.raises(ValueError, match="overlap"):
        journal.apply("checkpoint", paths=[source, source])
    with pytest.raises(PermissionError):
        journal.apply("trash", root)
    assert target.read_text() == "untouched" and source.exists()


def test_denial_and_approval_race_make_no_change(setup):
    root, journal = setup
    source = root / "original.txt"
    source.write_text("before")
    journal.approve = lambda _: False
    assert journal.apply("trash", source)["status"] == "denied"

    def change(_):
        source.write_text("user edit during approval")
        return True

    journal.approve = change
    with pytest.raises(ValueError, match="during approval"):
        journal.apply("trash", source)
    assert source.read_text() == "user edit during approval"


def test_symlinks_and_hardlinks_are_not_followed(setup):
    root, journal = setup
    source = root / "folder"
    source.mkdir()
    secret = root.parent / "outside.txt"
    secret.write_text("keep")
    link = source / "linked.txt"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("Windows symlink creation requires developer mode")
    with pytest.raises(ValueError, match="Links"):
        journal.apply("move", source, root / "target")
    assert source.exists() and secret.read_text() == "keep"
    link.unlink()
    link.hardlink_to(secret)
    with pytest.raises(ValueError, match="regular"):
        journal.apply("trash", source)


def test_no_overwrite_even_when_destination_races(setup, monkeypatch):
    root, journal = setup
    source, target = root / "source.txt", root / "target.txt"
    source.write_text("source")
    original = file_journal.rename_new

    def race(a, b):
        if b == target:
            target.write_text("concurrent creator")
        return original(a, b)

    monkeypatch.setattr(file_journal, "rename_new", race)
    with pytest.raises(RuntimeError, match="Recovery data retained"):
        journal.apply("move", source, target)
    assert source.read_text() == "source" and target.read_text() == "concurrent creator"


def test_copy_failure_keeps_original(setup, monkeypatch):
    root, journal = setup
    source = root / "source.txt"
    source.write_text("source")

    def fail(*_):
        raise OSError(errno.ENOSPC, "disk full")

    monkeypatch.setattr(journal, "copy", fail)
    with pytest.raises(OSError):
        journal.apply("trash", source)
    assert source.read_text() == "source"
    assert journal.history()["operations"][0]["status"] == "preparing"


def test_tampered_backup_refuses_restore(setup):
    root, journal = setup
    source = root / "source.txt"
    source.write_text("original")
    result = journal.apply("trash", source)
    (journal.state / result["operation_id"] / "0").write_text("damaged")
    with pytest.raises(ValueError, match="damaged"):
        journal.rollback(result["operation_id"])
    assert not source.exists()


def test_interrupted_operation_can_be_explicitly_restored(setup, monkeypatch):
    root, journal = setup
    source, target = root / "source", root / "target"
    source.write_text("original")
    original = journal.save

    def fail_at_commit(record):
        if record["status"] == "completed":
            raise OSError("interrupted after rename")
        return original(record)

    monkeypatch.setattr(journal, "save", fail_at_commit)
    with pytest.raises(RuntimeError):
        journal.apply("move", source, target)
    record = journal.history()["operations"][0]
    assert record["status"] == "needs_review"
    monkeypatch.setattr(journal, "save", original)
    journal.rollback(record["operation_id"])
    assert source.read_text() == "original" and not target.exists()


def test_scope_revocation_history_and_read_only_dispatch(setup):
    root, journal = setup
    path = root / "original"
    path.write_text("before")
    result = journal.apply("trash", path)

    def revoked(path):
        raise PermissionError("revoked")

    journal.validate = revoked
    assert journal.history()["operations"] == []
    with pytest.raises(PermissionError):
        journal.rollback(result["operation_id"])
    tools = FileActions(root, journal.state, revoked, lambda _: True, mode="read_only")
    assert [s["name"] for s in tools.schemas] == ["list_file_operations"]
    assert json.loads(tools.execute("trash_path", json.dumps({"path": str(path)})))["ok"] is False


def test_tool_dispatch_and_schema_validation(setup):
    root, journal = setup
    tools = FileActions(root, journal.state, journal.validate, lambda _: True)
    (root / "a").write_text("a")
    result = json.loads(tools.execute("move_path", json.dumps({"path": "a", "destination": "b"})))
    assert result["ok"] and (root / "b").read_text() == "a"
    assert json.loads(tools.execute("rollback_file_operation", json.dumps({"operation_id": result["operation_id"]})))["ok"]
    assert (root / "a").exists()
    assert not json.loads(tools.execute("trash_path", '{"path":"a","ignore_permissions":true}'))["ok"]


def test_journaled_text_and_directory_tools(setup):
    root, journal = setup
    tools = FileActions(root, journal.state, journal.validate, lambda _: True)
    created = json.loads(tools.execute("make_directory", '{"path":"new"}'))
    written = json.loads(tools.execute("write_text_path", '{"path":"new/file.txt","content":"text"}'))
    assert written["ok"] and created["ok"]
    assert not json.loads(tools.execute("rollback_file_operation", json.dumps({"operation_id": created["operation_id"]})))["ok"]
    assert json.loads(tools.execute("rollback_file_operation", json.dumps({"operation_id": written["operation_id"]})))["ok"]
    assert json.loads(tools.execute("rollback_file_operation", json.dumps({"operation_id": created["operation_id"]})))["ok"]
    assert not (root / "new").exists()
    assert not json.loads(tools.execute("write_text_path", '{"path":"bad.pdf","content":"not a pdf"}'))["ok"]
