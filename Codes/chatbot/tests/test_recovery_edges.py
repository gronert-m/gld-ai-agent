"""Recovery regressions using disposable files and deterministic race injection."""
import errno
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import file_journal
from file_actions import FileActions
from file_journal import FileJournal, fingerprint


@pytest.fixture
def recovery(tmp_path):
    root = tmp_path.resolve() / "workspace"
    root.mkdir()

    def validate(path):
        if path == root or not path.is_relative_to(root):
            raise PermissionError("Outside synthetic workspace")

    actions = FileActions(root, root.parent / "state", validate, lambda _: True)
    return root, actions


@pytest.fixture
def ordinary_umask():
    if os.name == "nt":
        pytest.skip("POSIX permission regression")
    previous = os.umask(0o022)
    try:
        yield
    finally:
        os.umask(previous)


def simulate_external_volume(monkeypatch, root):
    original = Path.stat
    device = original(root).st_dev + 1

    def stat_on_volume(path, *args, **kwargs):
        info = original(path, *args, **kwargs)
        if path.is_relative_to(root):
            fields = {name: getattr(info, name) for name in dir(info) if name.startswith("st_")}
            fields["st_dev"] = device
            return SimpleNamespace(**fields)
        return info

    monkeypatch.setattr(Path, "stat", stat_on_volume)


def observe_directory_syncs(monkeypatch):
    flushed = []
    original = os.fsync

    def fsync(fd):
        info = os.fstat(fd)
        result = original(fd)
        if stat.S_ISDIR(info.st_mode):
            flushed.append((info.st_dev, info.st_ino))
        return result

    monkeypatch.setattr(os, "fsync", fsync)
    return flushed


def identity(path):
    info = path.stat()
    return info.st_dev, info.st_ino


@pytest.mark.parametrize("action", ["move", "copy", "write", "mkdir"])
def test_publication_edit_requires_recovery_review(recovery, monkeypatch, action):
    root, actions = recovery
    journal = actions.journal
    source = root / "source"
    if action != "mkdir":
        source.write_text("original", encoding="utf-8")
    target = root / "destination" if action in {"move", "copy"} else source
    original = file_journal.rename_new

    def edit_after_publish(old, new):
        original(old, new)
        if new == target:
            edited = new / "concurrent.txt" if action == "mkdir" else new
            edited.write_text("concurrent edit", encoding="utf-8")

    monkeypatch.setattr(file_journal, "rename_new", edit_after_publish)
    with pytest.raises(RuntimeError, match="Recovery data retained"):
        journal.apply(action, source, target, content="journal edit")
    record = journal.history()["operations"][0]
    assert record["status"] == "needs_review"
    edited = target / "concurrent.txt" if action == "mkdir" else target
    assert edited.read_text(encoding="utf-8") == "concurrent edit"


def test_rollback_publication_edit_requires_recovery_review(recovery, monkeypatch):
    root, actions = recovery
    journal = actions.journal
    source = root / "source.txt"
    source.write_text("original", encoding="utf-8")
    deleted = journal.apply("trash", source)
    original = file_journal.rename_new

    def edit_after_restore(old, new):
        original(old, new)
        if new == source:
            new.write_text("concurrent restore edit", encoding="utf-8")

    monkeypatch.setattr(file_journal, "rename_new", edit_after_restore)
    with pytest.raises(RuntimeError, match="Recovery data retained"):
        journal.rollback(deleted["operation_id"])
    records = journal.history()["operations"]
    undo = next(record for record in records if record["undoes"] == deleted["operation_id"])
    assert undo["status"] == "needs_review"
    assert journal.read(deleted["operation_id"])["status"] == "completed"
    assert source.read_text(encoding="utf-8") == "concurrent restore edit"


@pytest.mark.parametrize("action", ["trash", "write"])
def test_edit_at_retention_boundary_requires_review(recovery, monkeypatch, action):
    root, actions = recovery
    journal = actions.journal
    source = root / "source.txt"
    source.write_text("original", encoding="utf-8")
    original = file_journal.rename_new

    def edit_before_retention(old, new):
        if old == source:
            source.write_text("concurrent pre-retention edit", encoding="utf-8")
        original(old, new)

    monkeypatch.setattr(file_journal, "rename_new", edit_before_retention)
    with pytest.raises(RuntimeError, match="Recovery data retained"):
        journal.apply(action, source, content="journal edit")
    record = journal.read(journal.history()["operations"][0]["operation_id"])
    assert record["status"] == "needs_review"
    assert any(Path(item["path"]).read_text(encoding="utf-8") == "concurrent pre-retention edit"
               for item in record["retained"])


@pytest.mark.parametrize("action", ["trash", "write"])
def test_external_volume_retention_stays_outside_project_tree(recovery, monkeypatch, action):
    root, actions = recovery
    journal = actions.journal
    project = root / "project"
    project.mkdir()
    private = project / "private.txt"
    private.write_text("removed private version", encoding="utf-8")
    (project / "public.txt").write_text("public", encoding="utf-8")
    simulate_external_volume(monkeypatch, root)

    result = journal.apply(action, private, content="replacement")
    record = journal.read(result["operation_id"])
    retained = Path(record["retained"][0]["path"])
    assert retained.parent.parent == root
    assert retained.parent.name.startswith(file_journal.RESERVED)
    assert not retained.is_relative_to(project)
    assert retained.read_text(encoding="utf-8") == "removed private version"

    copied = journal.apply("copy", project, root / "published")
    assert copied["ok"]
    assert fingerprint(root / "published") == fingerprint(project)
    assert not any(path.name.startswith(file_journal.RESERVED) for path in project.rglob("*"))
    assert not any(path.name.startswith(file_journal.RESERVED) for path in (root / "published").rglob("*"))
    moved = journal.apply("move", project, root / "moved")
    journal.rollback(moved["operation_id"])
    journal.rollback(result["operation_id"])
    assert private.read_text(encoding="utf-8") == "removed private version"


@pytest.mark.parametrize("action", ["move", "copy", "checkpoint"])
def test_reserved_descendant_is_rejected_before_copying(recovery, action):
    root, actions = recovery
    project = root / "project"
    hidden = project / "nested" / (file_journal.RESERVED + "retained")
    hidden.mkdir(parents=True)
    private = hidden / "private.txt"
    private.write_text("retained content", encoding="utf-8")
    with pytest.raises(ValueError, match="Recovery storage"):
        actions.journal.apply(action, project, root / "published", paths=[project])
    assert private.read_text(encoding="utf-8") == "retained content"
    assert not (root / "published").exists()
    assert actions.journal.history()["operations"] == []


def test_copy_staging_is_private_before_metadata_is_applied(recovery, monkeypatch, ordinary_umask):
    root, actions = recovery
    source = root / "private"
    nested = source / "nested"
    nested.mkdir(parents=True)
    source.chmod(0o700)
    nested.chmod(0o700)
    private = nested / "private.txt"
    private.write_text("private contents", encoding="utf-8")
    private.chmod(0o600)
    observed = []
    original = file_journal.copy_metadata

    def inspect_staging(old, new):
        path = Path(new)
        if path.is_relative_to(root) and any(part.startswith(file_journal.RESERVED) for part in path.parts):
            mode = stat.S_IMODE(path.stat().st_mode)
            assert mode == (0o700 if path.is_dir() else 0o600)
            for parent in path.parents:
                if parent == root:
                    break
                assert stat.S_IMODE(parent.stat().st_mode) == 0o700
            observed.append(path.is_dir())
        return original(old, new)

    monkeypatch.setattr(file_journal, "copy_metadata", inspect_staging)
    actions.journal.apply("copy", source, root / "copied")
    assert sorted(observed) == [False, True, True]
    assert fingerprint(source) == fingerprint(root / "copied")


@pytest.mark.parametrize("mode", [0o600, 0o640, 0o750])
def test_text_replacement_preserves_existing_mode(recovery, ordinary_umask, mode):
    root, actions = recovery
    source = root / "private.txt"
    source.write_text("original", encoding="utf-8")
    source.chmod(mode)
    result = json.loads(actions.execute("write_text_path", json.dumps({"path": "private.txt", "content": "updated"})))
    assert result["ok"], result
    assert stat.S_IMODE(source.stat().st_mode) == mode
    actions.journal.rollback(result["operation_id"])
    assert source.read_text(encoding="utf-8") == "original"
    assert stat.S_IMODE(source.stat().st_mode) == mode


def test_new_text_and_directory_default_to_private_modes(recovery, ordinary_umask):
    root, actions = recovery
    made = json.loads(actions.execute("make_directory", '{"path":"new"}'))
    written = json.loads(actions.execute("write_text_path", '{"path":"new/file.txt","content":"private"}'))
    assert made["ok"] and written["ok"]
    assert stat.S_IMODE((root / "new").stat().st_mode) == 0o700
    assert stat.S_IMODE((root / "new" / "file.txt").stat().st_mode) == 0o600


def set_mac_attribute(path, name, value):
    subprocess.run(["/usr/bin/xattr", "-wx", name, value.hex(), str(path)], check=True, capture_output=True)


def read_mac_attribute(path, name):
    result = subprocess.run(["/usr/bin/xattr", "-px", name, str(path)], check=True, capture_output=True, text=True)
    return bytes.fromhex(result.stdout)


@pytest.mark.skipif(sys.platform != "darwin", reason="Native macOS metadata regression")
@pytest.mark.parametrize("action", ["copy", "trash", "checkpoint"])
def test_mac_tree_restores_attributes_and_resource_fork(recovery, action):
    root, actions = recovery
    source = root / "tree"
    source.mkdir()
    document = source / "document.dat"
    document.write_bytes(b"data fork")
    attribute = "com.example.gld-recovery-test"
    resource = b"\x00\x11\x22synthetic resource fork\xff"
    set_mac_attribute(source, attribute, b"directory metadata")
    set_mac_attribute(document, attribute, b"file metadata")
    set_mac_attribute(document, "com.apple.ResourceFork", resource)
    expected = fingerprint(source)

    result = actions.journal.apply(action, source, root / "copied", paths=[source])
    backup = actions.journal.state / result["operation_id"] / "0"
    assert read_mac_attribute(backup, attribute) == b"directory metadata"
    assert read_mac_attribute(backup / "document.dat", attribute) == b"file metadata"
    assert read_mac_attribute(backup / "document.dat", "com.apple.ResourceFork") == resource
    if action == "copy":
        assert fingerprint(root / "copied") == expected
        assert read_mac_attribute(root / "copied" / "document.dat", "com.apple.ResourceFork") == resource
    elif action == "checkpoint":
        document.write_bytes(b"external data edit")
        set_mac_attribute(document, attribute, b"external attribute edit")
        set_mac_attribute(document, "com.apple.ResourceFork", b"external fork edit")
    actions.journal.rollback(result["operation_id"])
    assert fingerprint(source) == expected
    assert read_mac_attribute(source, attribute) == b"directory metadata"
    assert read_mac_attribute(document, attribute) == b"file metadata"
    assert read_mac_attribute(document, "com.apple.ResourceFork") == resource


@pytest.mark.skipif(sys.platform != "darwin", reason="Native macOS metadata regression")
@pytest.mark.parametrize("attribute", ["com.example.gld-recovery-test", "com.apple.ResourceFork"])
def test_mac_metadata_only_edit_blocks_rollback(recovery, attribute):
    root, actions = recovery
    source = root / "source.dat"
    source.write_bytes(b"unchanged data fork")
    set_mac_attribute(source, attribute, b"original metadata")
    result = actions.journal.apply("move", source, root / "moved.dat")
    set_mac_attribute(root / "moved.dat", attribute, b"later metadata edit")
    with pytest.raises(ValueError, match="conflict"):
        actions.journal.rollback(result["operation_id"])
    assert read_mac_attribute(root / "moved.dat", attribute) == b"later metadata edit"


@pytest.mark.skipif(sys.platform != "darwin", reason="Native macOS ACL regression")
@pytest.mark.parametrize("with_acl", [False, True])
def test_mac_acl_or_no_acl_roundtrip(recovery, with_acl):
    root, actions = recovery
    source = root / "acl.txt"
    source.write_text("original", encoding="utf-8")
    subprocess.run(["/bin/chmod", "-N", str(source)], check=True, capture_output=True)
    if with_acl:
        subprocess.run(["/bin/chmod", "+a", "everyone allow read,readattr,readextattr,readsecurity", str(source)],
                       check=True, capture_output=True)
    before = file_journal.metadata(source)
    assert (before["acl"] is not None) == with_acl
    result = actions.journal.apply("trash", source)
    actions.journal.rollback(result["operation_id"])
    assert file_journal.metadata(source) == before


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync regression")
def test_backup_directories_are_flushed_before_prepared(recovery, monkeypatch):
    root, actions = recovery
    journal = actions.journal
    source = root / "tree"
    (source / "nested" / "empty").mkdir(parents=True)
    (source / "nested" / "file.txt").write_text("original", encoding="utf-8")
    flushed = observe_directory_syncs(monkeypatch)
    original = journal.save
    checked = []

    def save(record):
        if record["status"] == "prepared":
            operation = journal.state / record["operation_id"]
            directories = [journal.state, operation, *(path for path in operation.rglob("*") if path.is_dir())]
            missing = [str(path) for path in directories if identity(path) not in flushed]
            assert not missing, f"Prepared before directory fsync: {missing}"
            backup = operation / "0"
            assert flushed.index(identity(backup / "nested" / "empty")) < flushed.index(identity(backup / "nested"))
            assert flushed.index(identity(backup / "nested")) < flushed.index(identity(backup))
            checked.append(record["operation_id"])
        return original(record)

    monkeypatch.setattr(journal, "save", save)
    result = journal.apply("checkpoint", paths=[source])
    assert checked == [result["operation_id"]]


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync regression")
def test_new_journal_ancestors_are_flushed_before_prepared(tmp_path, monkeypatch):
    base = tmp_path.resolve()
    source = base / "source.txt"
    source.write_text("original", encoding="utf-8")
    flushed = observe_directory_syncs(monkeypatch)
    state = base / "runtime" / "nested" / "journal"
    journal = FileJournal(state, lambda _: None, lambda _: True)
    original = journal.save

    def save(record):
        if record["status"] == "prepared":
            parents = [base, base / "runtime", state.parent, state]
            missing = [str(path.relative_to(base)) for path in parents if identity(path) not in flushed]
            assert not missing, f"New journal ancestor entries were not flushed: {missing}"
        return original(record)

    monkeypatch.setattr(journal, "save", save)
    journal.apply("checkpoint", paths=[source])


@pytest.mark.skipif(os.name == "nt", reason="POSIX directory fsync regression")
def test_failed_backup_directory_flush_does_not_acknowledge_checkpoint(recovery, monkeypatch):
    root, actions = recovery
    journal = actions.journal
    source = root / "tree"
    (source / "nested").mkdir(parents=True)
    document = source / "nested" / "file.txt"
    document.write_text("original", encoding="utf-8")
    original = file_journal.sync_directory

    def fail_backup_flush(path):
        if path.is_relative_to(journal.state) and path.name == "nested":
            raise OSError(errno.EIO, "synthetic directory fsync failure")
        return original(path)

    monkeypatch.setattr(file_journal, "sync_directory", fail_backup_flush)
    with pytest.raises(OSError, match="synthetic directory fsync failure"):
        journal.apply("checkpoint", paths=[source])
    assert document.read_text(encoding="utf-8") == "original"
    assert [record["status"] for record in journal.history()["operations"]] == ["preparing"]


@pytest.mark.parametrize("source_change", ["edit", "delete", "replace_with_directory"])
def test_copy_undo_and_redo_leave_changed_source_alone(recovery, source_change):
    root, actions = recovery
    source, target = root / "source.txt", root / "copy.txt"
    source.write_text("original", encoding="utf-8")
    copied = actions.journal.apply("copy", source, target)
    if source_change == "edit":
        source.write_text("later source edit", encoding="utf-8")
    else:
        source.unlink()
        if source_change == "replace_with_directory":
            source.mkdir()
            (source / "new.txt").write_text("unrelated replacement", encoding="utf-8")
    expected = fingerprint(source)
    original_identity = identity(source) if source.exists() else None
    undo = actions.journal.rollback(copied["operation_id"])
    assert not target.exists()
    assert fingerprint(source) == expected
    assert (identity(source) if source.exists() else None) == original_identity
    actions.journal.rollback(undo["operation_id"])
    assert target.read_text(encoding="utf-8") == "original"
    assert fingerprint(source) == expected
    assert (identity(source) if source.exists() else None) == original_identity


def test_copy_source_edit_during_undo_approval_is_not_a_conflict(recovery):
    root, actions = recovery
    journal = actions.journal
    source, target = root / "source.txt", root / "copy.txt"
    source.write_text("original", encoding="utf-8")
    copied = journal.apply("copy", source, target)

    def approve(_):
        source.write_text("source edited while undo approval was open", encoding="utf-8")
        return True

    journal.approve = approve
    journal.rollback(copied["operation_id"])
    assert not target.exists()
    assert source.read_text(encoding="utf-8") == "source edited while undo approval was open"


def test_copy_destination_edit_still_blocks_rollback(recovery):
    root, actions = recovery
    source, target = root / "source.txt", root / "copy.txt"
    source.write_text("original", encoding="utf-8")
    copied = actions.journal.apply("copy", source, target)
    source.write_text("allowed source edit", encoding="utf-8")
    target.write_text("destination edit", encoding="utf-8")
    with pytest.raises(ValueError, match="conflict"):
        actions.journal.rollback(copied["operation_id"])
    assert source.read_text(encoding="utf-8") == "allowed source edit"
    assert target.read_text(encoding="utf-8") == "destination edit"
