"""Tests for calc_local, the temporary local copy of a data file.

Every file, folder name, process id and number in this file is INVENTED.
Each test makes its own folders under tmp_path. No test calls a model, a
gateway or the network.

Run from the repository root:

    python -B -m pytest -q -p no:cacheprovider \
        Codes/tools/tests/test_calc_local.py

Most tests run on every system. The tests of the Windows branch run on a
Mac too: they patch os.name and use a fake ctypes object. One test calls
the real Windows functions and runs on Windows only.
"""
from __future__ import annotations

import errno
import hashlib
import inspect
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
import types
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import NamedTuple

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import calc_local  # noqa: E402

# INVENTED bytes. They stand for a data file of about 100 KB.
DATA = bytes(range(256)) * 400

NO_FILE = object()
DEAD = {"pid": 111, "started": "2026-01-01T00:00:00Z"}

posix_only = pytest.mark.skipif(
    os.name == "nt", reason="os.kill ends a process on Windows")


# ---------------------------------------------------------------- helpers

def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def fingerprint(path):
    return sha256(path), os.stat(path).st_mtime_ns


def part_files(folder):
    return sorted(Path(folder).rglob("*.part"))


def names(folder):
    return sorted(path.name for path in Path(folder).iterdir())


def snapshot(folder, skip=()):
    """Every path under folder, with sha256 and st_mtime_ns for a file."""
    found = {}
    for path in sorted(Path(folder).rglob("*")):
        if any(path == one or one in path.parents for one in skip):
            continue
        key = path.relative_to(folder).as_posix()
        found[key] = ((sha256(path), path.stat().st_mtime_ns)
                      if path.is_file() else None)
    return found


def ended_child_pid() -> int:
    """The id of a process that ended. The child is waited for, so no
    zombie process keeps the id."""
    child = subprocess.Popen([sys.executable, "-B", "-c", "pass"])
    child.wait()
    return child.pid


def make_folder(base, survey, name, owner=NO_FILE, age_hours=0):
    """Make base/survey/name with a copy and, when asked, an owner file.

    A dictionary for owner becomes JSON. A string becomes the raw text.
    """
    folder = Path(base) / survey / name
    folder.mkdir(parents=True)
    (folder / "1-assembled.dta").write_bytes(b"INVENTED copy")
    if owner is not NO_FILE:
        text = owner if isinstance(owner, str) else json.dumps(owner)
        (folder / "owner.json").write_text(text, encoding="utf-8")
    if age_hours:
        # Set the time last. A file written after it would change it.
        old = time.time() - age_hours * 3600
        os.utime(folder, (old, old))
    return folder


def change_source(path, how, step):
    """Change the source. Each step gives a state that no step before gave.

    "size" adds bytes and puts the old time back, so only the size differs.
    "time" moves the time and keeps the bytes, so only the time differs.
    """
    seen = path.stat()
    if how == "size":
        with open(path, "ab") as handle:
            handle.write(b"INVENTED row %d\n" % step)
        os.utime(path, ns=(seen.st_atime_ns, seen.st_mtime_ns))
    else:
        os.utime(path, ns=(seen.st_atime_ns,
                           seen.st_mtime_ns + step * 10**9))


class Usage(NamedTuple):
    total: int
    used: int
    free: int


def free_space(free):
    return lambda path: Usage(10**12, 10**12 - free, free)


# --------------------------------------------------------------- fixtures

@pytest.fixture
def root(tmp_path):
    folder = tmp_path / "survey"
    (folder / "Data").mkdir(parents=True)
    return folder


@pytest.fixture
def base(tmp_path):
    # The parent exists. So only the module can make the last folder, and a
    # test can see that the module writes nothing outside it.
    (tmp_path / "temporary").mkdir()
    return tmp_path / "temporary" / "gld-calc"


@pytest.fixture
def source(root):
    path = root / "Data" / "assembled.dta"
    path.write_bytes(DATA)
    return path


@pytest.fixture
def session(root, base):
    made = calc_local.Session("TST_2026_LFS", root=root, base=base, pid=4242)
    yield made
    made.close()


# ------------------------------------------------- the names and the paths

def test_the_interface_has_the_documented_signatures():
    session_args = inspect.signature(calc_local.Session).parameters
    assert list(session_args) == ["survey", "root", "base", "pid"]
    assert [session_args[name].default
            for name in ("root", "base", "pid")] == [None, None, None]
    sweep_args = inspect.signature(calc_local.sweep).parameters
    assert list(sweep_args) == ["base", "alive"]
    assert sweep_args["base"].default is None
    assert sweep_args["alive"].default is calc_local.pid_alive


def test_the_base_folder_is_in_the_temporary_folder(tmp_path, monkeypatch):
    assert calc_local.BASE_NAME == "gld-calc"
    assert (calc_local.base_folder()
            == Path(tempfile.gettempdir()) / "gld-calc")
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    assert calc_local.base_folder() == tmp_path / "gld-calc"


@pytest.mark.parametrize("given, expected", [
    ("GHA_2025_QLFS", "GHA_2025_QLFS"),
    ("v1.2-final_x", "v1.2-final_x"),
    ("GHA 2025/QLFS", "GHA2025QLFS"),
    ("a:b*c?d\\e|f", "abcdef"),
    ("..", "survey"),
    ("../x", "x"),
    ("", "survey"),
    ("\u00e9\u00e8", "survey"),
    ("a" * 100, "a" * 80),
    ("a" * 79 + ".b", "a" * 79),
])
def test_the_survey_name_keeps_only_safe_signs(base, given, expected):
    made = calc_local.Session(given, base=base, pid=1)
    assert made.folder.parent == base / expected


def test_the_folder_name_holds_the_pid_and_the_utc_time(root, base):
    before = datetime.now(timezone.utc).replace(microsecond=0)
    made = calc_local.Session("TST", root=root, base=base, pid=4242)
    after = datetime.now(timezone.utc)
    assert made.folder.parent == base / "TST"
    pid, stamp = made.folder.name.split("-")
    assert pid == "4242"
    assert re.fullmatch(r"\d{14}", stamp)
    when = datetime.strptime(stamp, "%Y%m%d%H%M%S").replace(
        tzinfo=timezone.utc)
    assert before <= when <= after
    # The constructor makes no folder.
    assert not base.exists()


def test_the_defaults_are_this_process_and_the_temporary_folder(
        tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    made = calc_local.Session("TST")
    assert made.pid == os.getpid()
    assert made.folder.parent == tmp_path / "gld-calc" / "TST"
    assert made.folder.name.startswith(f"{os.getpid()}-")
    assert not (tmp_path / "gld-calc").exists()


# ------------------------------------------------------------- copy_of

def test_the_copy_has_the_sha256_of_the_source(session, source, base):
    before = fingerprint(source)
    copy = session.copy_of(source)
    assert isinstance(copy, Path)
    assert copy == session.folder / "1-assembled.dta"
    assert sha256(copy) == sha256(source)
    assert fingerprint(source) == before
    assert part_files(base) == []


def test_the_first_copy_makes_the_folder_and_the_owner_file(session, source):
    assert not session.folder.exists()
    session.copy_of(source)
    owner = json.loads(
        (session.folder / "owner.json").read_text(encoding="utf-8"))
    assert set(owner) == {"pid", "started"}
    assert owner["pid"] == 4242
    datetime.strptime(owner["started"], "%Y-%m-%dT%H:%M:%SZ")
    assert names(session.folder) == ["1-assembled.dta", "owner.json"]


def test_a_text_path_works_too(session, source):
    copy = session.copy_of(str(source))
    assert sha256(copy) == sha256(source)


def test_the_copy_is_written_under_a_part_name_and_then_moved(
        session, source, monkeypatch):
    real_copy, real_replace = shutil.copyfile, os.replace
    written, moved = [], []

    def copying(src, dst, *args, **kwargs):
        written.append(Path(dst).name)
        return real_copy(src, dst, *args, **kwargs)

    def replacing(src, dst):
        moved.append((Path(src).name, Path(dst).name))
        return real_replace(src, dst)

    monkeypatch.setattr(shutil, "copyfile", copying)
    monkeypatch.setattr(os, "replace", replacing)
    session.copy_of(source)
    assert written == ["1-assembled.dta.part"]
    assert moved == [("owner.json.part", "owner.json"),
                     ("1-assembled.dta.part", "1-assembled.dta")]


def test_a_second_call_copies_nothing(session, source, monkeypatch):
    first = session.copy_of(source)
    # An old time on the copy shows a new write: it would change the time.
    old = time.time() - 3600
    os.utime(first, (old, old))
    stamp = first.stat().st_mtime_ns
    calls = []
    real = shutil.copyfile

    def counting(src, dst, *args, **kwargs):
        calls.append(dst)
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copyfile", counting)
    second = session.copy_of(source)
    assert second == first
    assert second.stat().st_mtime_ns == stamp
    assert calls == []


def test_a_changed_size_gives_a_new_copy_and_removes_the_old_one(
        session, source):
    first = session.copy_of(source)
    source.write_bytes(DATA + b"INVENTED extra rows")
    second = session.copy_of(source)
    assert second != first
    assert sha256(second) == sha256(source)
    assert not first.exists()
    assert names(session.folder) == ["2-assembled.dta", "owner.json"]


def test_a_changed_size_alone_gives_a_new_copy(session, source):
    first = session.copy_of(source)
    time_before = source.stat().st_mtime_ns
    change_source(source, "size", 1)
    # Only the size differs. The test would not prove the size otherwise.
    assert source.stat().st_mtime_ns == time_before
    assert source.stat().st_size != len(DATA)
    second = session.copy_of(source)
    assert second != first
    assert not first.exists()
    assert sha256(second) == sha256(source)


def test_a_changed_time_alone_gives_a_new_copy(session, source):
    first = session.copy_of(source)
    seen = source.stat()
    os.utime(source, ns=(seen.st_atime_ns, seen.st_mtime_ns + 5 * 10**9))
    second = session.copy_of(source)
    assert second != first
    assert not first.exists()
    assert sha256(second) == sha256(source)


def test_a_copy_that_vanished_is_made_again(session, source):
    first = session.copy_of(source)
    first.unlink()
    second = session.copy_of(source)
    assert second is not None and second.exists()
    assert sha256(second) == sha256(source)


def test_a_cut_copy_is_made_again(session, source):
    first = session.copy_of(source)
    first.write_bytes(DATA[:100])
    second = session.copy_of(source)
    assert sha256(second) == sha256(source)


def test_two_sources_with_one_name_get_two_copies(session, root):
    one = root / "Data" / "assembled.dta"
    two = root / "Work" / "assembled.dta"
    two.parent.mkdir()
    one.write_bytes(DATA)
    two.write_bytes(DATA[::-1])
    first, second = session.copy_of(one), session.copy_of(two)
    assert first != second
    assert sha256(first) == sha256(one)
    assert sha256(second) == sha256(two)
    assert session.copy_of(one) == first
    assert session.copy_of(two) == second


def test_a_missing_file_and_a_folder_give_none(session, root, base):
    assert session.copy_of(root / "Data" / "missing.dta") is None
    assert session.copy_of(root / "Data") is None
    assert not base.exists()


@pytest.mark.skipif(os.name == "nt",
                    reason="Windows ignores the mode of a folder")
def test_the_session_folder_is_private(session, source):
    session.copy_of(source)
    assert stat.S_IMODE(session.folder.stat().st_mode) & 0o077 == 0


# ---------------------------------------------- the four cases of None

def test_a_base_inside_the_root_gives_none(root, source):
    inside = root / "tmp" / "gld-calc"
    made = calc_local.Session("TST", root=root, base=inside, pid=4242)
    assert made.copy_of(source) is None
    assert not (root / "tmp").exists()
    assert names(root / "Data") == ["assembled.dta"]


def test_a_base_that_is_the_root_gives_none(root, source):
    made = calc_local.Session("TST", root=root, base=root, pid=4242)
    assert made.copy_of(source) is None
    assert names(root) == ["Data"]


def test_a_base_that_leads_into_the_root_by_a_link_gives_none(
        tmp_path, root, source):
    link = tmp_path / "link"
    try:
        os.symlink(root / "Data", link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make a symbolic link")
    made = calc_local.Session(
        "TST", root=root, base=link / "gld-calc", pid=4242)
    assert made.copy_of(source) is None
    assert names(root / "Data") == ["assembled.dta"]


def test_a_base_next_to_the_root_is_outside(tmp_path, root, source):
    # The name starts like the name of the root. A check on the text would
    # call it inside.
    other = tmp_path / "survey-copy" / "gld-calc"
    made = calc_local.Session("TST", root=root, base=other, pid=4242)
    try:
        copy = made.copy_of(source)
        assert copy is not None
        assert sha256(copy) == sha256(source)
    finally:
        made.close()


def test_a_base_on_another_drive_is_outside(root, base, source,
                                            monkeypatch):
    # On Windows, commonpath raises ValueError for two drives.
    def two_drives(paths):
        raise ValueError("Paths don't have the same drive")

    monkeypatch.setattr(os.path, "commonpath", two_drives)
    made = calc_local.Session("TST", root=root, base=base, pid=4242)
    try:
        copy = made.copy_of(source)
        assert copy is not None
        assert sha256(copy) == sha256(source)
    finally:
        made.close()


def test_no_root_means_no_check(base, source):
    made = calc_local.Session("TST", base=base, pid=4242)
    try:
        assert made.copy_of(source) is not None
    finally:
        made.close()


def test_too_little_free_space_gives_none(session, source, base, monkeypatch):
    size = source.stat().st_size
    asked = []

    def usage(path):
        asked.append(Path(path))
        return Usage(10**12, 10**12, size + calc_local.FREE_SPACE_MARGIN - 1)

    monkeypatch.setattr(shutil, "disk_usage", usage)
    assert session.copy_of(source) is None
    # The base folder does not exist yet. The module asks the folder above.
    assert asked == [base.parent]
    assert part_files(base) == []
    assert not base.exists()


def test_exactly_enough_free_space_copies(session, source, monkeypatch):
    size = source.stat().st_size
    monkeypatch.setattr(
        shutil, "disk_usage",
        free_space(size + calc_local.FREE_SPACE_MARGIN))
    copy = session.copy_of(source)
    assert copy is not None
    assert sha256(copy) == sha256(source)


def test_the_free_space_can_come_as_a_plain_tuple(session, source,
                                                  monkeypatch):
    size = source.stat().st_size
    free = size + calc_local.FREE_SPACE_MARGIN
    monkeypatch.setattr(shutil, "disk_usage",
                        lambda path: (10**12, 10**12 - free, free))
    assert session.copy_of(source) is not None


def test_the_margin_is_200_megabytes():
    assert calc_local.FREE_SPACE_MARGIN == 200 * 1024 * 1024


def test_a_failing_disk_check_gives_none(session, source, monkeypatch):
    def broken(path):
        raise OSError(errno.EIO, "no answer")

    monkeypatch.setattr(shutil, "disk_usage", broken)
    assert session.copy_of(source) is None


def failing_copy(src, dst, *args, **kwargs):
    Path(dst).write_bytes(DATA[:100])
    raise OSError(errno.ENOSPC, "No space left on device")


def test_a_copy_that_raises_os_error_gives_none(session, source, base,
                                                monkeypatch):
    before = fingerprint(source)
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copyfile", failing_copy)
        assert session.copy_of(source) is None
    assert part_files(base) == []
    assert names(session.folder) == ["owner.json"]
    assert fingerprint(source) == before
    # A failure is not remembered. The next call works.
    copy = session.copy_of(source)
    assert copy is not None
    assert sha256(copy) == sha256(source)


def test_an_old_copy_never_comes_back_after_a_failed_new_copy(
        session, source, monkeypatch):
    first = session.copy_of(source)
    source.write_bytes(DATA + b"INVENTED extra rows")
    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copyfile", failing_copy)
        assert session.copy_of(source) is None
    assert not first.exists()
    third = session.copy_of(source)
    assert sha256(third) == sha256(source)


@pytest.mark.parametrize("how", ["size", "time"])
def test_a_source_that_changes_during_the_copy_is_copied_again(
        session, source, base, monkeypatch, how):
    real = shutil.copyfile
    calls = []

    def changing_once(src, dst, *args, **kwargs):
        real(src, dst, *args, **kwargs)
        calls.append(dst)
        if len(calls) == 1:
            change_source(source, how, 1)

    monkeypatch.setattr(shutil, "copyfile", changing_once)
    copy = session.copy_of(source)
    assert copy is not None
    assert len(calls) == 2
    assert sha256(copy) == sha256(source)
    assert part_files(base) == []
    # The call has recorded the state after the change.
    assert session.copy_of(source) == copy
    assert len(calls) == 2


@pytest.mark.parametrize("how", ["size", "time"])
def test_two_changes_during_the_copy_give_none(session, source, base,
                                               monkeypatch, how):
    real = shutil.copyfile
    calls = []

    def always_changing(src, dst, *args, **kwargs):
        real(src, dst, *args, **kwargs)
        calls.append(dst)
        change_source(source, how, len(calls))

    with monkeypatch.context() as patch:
        patch.setattr(shutil, "copyfile", always_changing)
        assert session.copy_of(source) is None
    assert len(calls) == 2
    assert part_files(base) == []
    assert names(session.folder) == ["owner.json"]
    # The source is quiet now. The next call copies.
    copy = session.copy_of(source)
    assert copy is not None
    assert sha256(copy) == sha256(source)


def test_two_threads_get_one_copy(session, source, monkeypatch):
    real = shutil.copyfile
    calls = []

    def counting(src, dst, *args, **kwargs):
        calls.append(dst)
        return real(src, dst, *args, **kwargs)

    monkeypatch.setattr(shutil, "copyfile", counting)
    barrier = threading.Barrier(8)
    results = []

    def work():
        barrier.wait()
        results.append(session.copy_of(source))

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(calls) == 1
    assert len(results) == 8
    assert len(set(results)) == 1
    assert results[0] is not None


def test_the_source_and_everything_outside_the_base_stay_as_they_were(
        tmp_path, root, base, source):
    before = snapshot(tmp_path, skip=[base])
    made = calc_local.Session("TST", root=root, base=base, pid=4242)
    made.copy_of(source)
    made.copy_of(source)
    made.close()
    calc_local.sweep(base, alive=lambda pid: False)
    assert snapshot(tmp_path, skip=[base]) == before


# --------------------------------------------------------------- close

def test_close_removes_the_folder_and_is_safe_two_times(session, source,
                                                        base):
    copy = session.copy_of(source)
    assert copy.exists()
    session.close()
    assert not session.folder.exists()
    assert not session.folder.parent.exists()
    session.close()
    assert not session.folder.exists()
    # The base folder stays. Other programs can use it.
    assert base.exists()


def test_close_is_safe_when_the_session_never_copied(session, base):
    session.close()
    assert not base.exists()


def test_close_keeps_the_survey_folder_of_another_session(root, base,
                                                          source):
    one = calc_local.Session("TST", root=root, base=base, pid=1111)
    two = calc_local.Session("TST", root=root, base=base, pid=2222)
    one.copy_of(source)
    kept = two.copy_of(source)
    one.close()
    assert not one.folder.exists()
    assert kept.exists()
    assert two.folder.parent.exists()
    two.close()
    assert not two.folder.parent.exists()


def test_a_session_copies_again_after_close(session, source):
    session.copy_of(source)
    session.close()
    again = session.copy_of(source)
    assert again is not None
    assert sha256(again) == sha256(source)
    assert (session.folder / "owner.json").is_file()


# --------------------------------------------------------------- sweep

def test_sweep_deletes_the_folder_of_a_dead_pid(base):
    dead = make_folder(base, "TST", "111-20261101000000", owner=DEAD)
    live = make_folder(base, "TST", "222-20261101000000",
                       owner={"pid": 222, "started": "x"})
    removed = calc_local.sweep(base, alive=lambda pid: pid == 222)
    assert removed == [dead]
    assert not dead.exists()
    assert (live / "1-assembled.dta").exists()


def test_sweep_keeps_the_folder_of_this_process(base):
    mine = make_folder(base, "TST", f"{os.getpid()}-20261101000000",
                       owner={"pid": os.getpid(), "started": "x"})
    assert calc_local.sweep(base) == []
    assert mine.exists()


def test_sweep_deletes_the_folder_of_a_process_that_ended(base):
    pid = ended_child_pid()
    dead = make_folder(base, "TST", f"{pid}-20261101000000",
                       owner={"pid": pid, "started": "x"})
    assert calc_local.sweep(base) == [dead]
    assert not dead.exists()


def test_sweep_clears_what_a_crashed_program_left(root, base, source):
    crashed = calc_local.Session("TST", root=root, base=base,
                                 pid=ended_child_pid())
    copy = crashed.copy_of(source)
    running = calc_local.Session("TST", root=root, base=base)
    kept = running.copy_of(source)
    try:
        assert calc_local.sweep(base) == [crashed.folder]
        assert not copy.exists()
        assert kept.exists()
    finally:
        running.close()
    assert not base.joinpath("TST").exists()


UNUSABLE = {
    "no file": NO_FILE,
    "empty": "",
    "text": "this is not json",
    "list": "[1, 2]",
    "null": "null",
    "no pid": '{"started": "x"}',
    "text pid": '{"pid": "123"}',
    "bool pid": '{"pid": true}',
    "zero pid": '{"pid": 0}',
    "negative pid": '{"pid": -5}',
    "float pid": '{"pid": 12.5}',
}


@pytest.mark.parametrize("owner", list(UNUSABLE.values()),
                         ids=list(UNUSABLE))
def test_sweep_keeps_a_new_folder_with_no_usable_owner_file(base, owner):
    folder = make_folder(base, "TST", "odd", owner=owner)
    # The check says "dead". The folder stays, because only its age counts.
    assert calc_local.sweep(base, alive=lambda pid: False) == []
    assert folder.exists()


@pytest.mark.parametrize("owner", list(UNUSABLE.values()),
                         ids=list(UNUSABLE))
def test_sweep_deletes_an_old_folder_with_no_usable_owner_file(base, owner):
    folder = make_folder(base, "TST", "odd", owner=owner, age_hours=25)
    # The check says "alive". The folder goes, because only its age counts.
    assert calc_local.sweep(base, alive=lambda pid: True) == [folder]
    assert not folder.exists()


def test_the_age_limit_is_24_hours():
    assert calc_local.UNREADABLE_MAX_AGE == 24 * 60 * 60


def test_sweep_keeps_a_folder_of_23_hours_with_no_owner_file(base):
    folder = make_folder(base, "TST", "odd", age_hours=23)
    assert calc_local.sweep(base) == []
    assert folder.exists()


def test_sweep_keeps_an_old_folder_of_a_live_program(base):
    folder = make_folder(base, "TST", "222-x",
                         owner={"pid": 222, "started": "x"},
                         age_hours=24 * 30)
    assert calc_local.sweep(base, alive=lambda pid: True) == []
    assert folder.exists()


def test_sweep_removes_a_survey_folder_that_is_empty_afterwards(base):
    make_folder(base, "TST", "111-x", owner=DEAD)
    make_folder(base, "TST", "112-x", owner=DEAD)
    assert len(calc_local.sweep(base, alive=lambda pid: False)) == 2
    assert not (base / "TST").exists()
    assert base.exists()


def test_sweep_keeps_a_survey_folder_with_a_live_session(base):
    make_folder(base, "TST", "111-x", owner=DEAD)
    live = make_folder(base, "TST", "222-x",
                       owner={"pid": 222, "started": "x"})
    calc_local.sweep(base, alive=lambda pid: pid == 222)
    assert live.exists()


def test_sweep_removes_a_survey_folder_that_was_empty(base):
    (base / "EMPTY").mkdir(parents=True)
    assert calc_local.sweep(base) == []
    assert not (base / "EMPTY").exists()


def test_sweep_returns_the_session_folders_in_order(base, monkeypatch):
    one = make_folder(base, "AAA", "1-x", owner=DEAD)
    two = make_folder(base, "BBB", "2-x", owner=DEAD)
    three = make_folder(base, "BBB", "3-x", owner=DEAD)
    real = Path.iterdir

    def backwards(self):
        # A file system lists folders in any order. Give the worst order.
        return iter(sorted(real(self), reverse=True))

    monkeypatch.setattr(Path, "iterdir", backwards)
    assert calc_local.sweep(base, alive=lambda pid: False) == [
        one, two, three]


def test_a_second_sweep_finds_nothing(base):
    make_folder(base, "TST", "111-x", owner=DEAD)
    assert len(calc_local.sweep(base, alive=lambda pid: False)) == 1
    assert calc_local.sweep(base, alive=lambda pid: False) == []


def test_sweep_uses_the_base_folder_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "gettempdir", lambda: str(tmp_path))
    dead = make_folder(tmp_path / "gld-calc", "TST", "111-x", owner=DEAD)
    assert calc_local.sweep(alive=lambda pid: False) == [dead]


def test_sweep_touches_nothing_outside_the_base_folder(tmp_path, base):
    other = make_folder(tmp_path / "other", "TST", "111-x", owner=DEAD,
                        age_hours=48)
    inside = make_folder(base, "TST", "111-x", owner=DEAD)
    before = snapshot(tmp_path / "other")
    assert calc_local.sweep(base, alive=lambda pid: False) == [inside]
    assert snapshot(tmp_path / "other") == before
    assert other.exists()


def test_sweep_leaves_loose_files_alone(base):
    base.mkdir(parents=True)
    (base / "note.txt").write_text("INVENTED", encoding="utf-8")
    survey = base / "TST"
    survey.mkdir()
    (survey / "loose.txt").write_text("INVENTED", encoding="utf-8")
    assert calc_local.sweep(base, alive=lambda pid: False) == []
    assert (base / "note.txt").exists()
    assert (survey / "loose.txt").exists()


def test_sweep_does_not_follow_a_link(tmp_path, base, monkeypatch):
    elsewhere = make_folder(tmp_path / "elsewhere", "TST", "111-x",
                            owner=DEAD, age_hours=48)
    base.mkdir(parents=True)
    survey_link = base / "LINKED"
    session_link = base / "TST" / "222-x"
    try:
        os.symlink(tmp_path / "elsewhere" / "TST", survey_link,
                   target_is_directory=True)
        (base / "TST").mkdir()
        os.symlink(elsewhere, session_link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot make a symbolic link")
    deleted = []
    real = shutil.rmtree

    def recording(path, *args, **kwargs):
        deleted.append(Path(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(shutil, "rmtree", recording)
    assert calc_local.sweep(base, alive=lambda pid: False) == []
    # The module does not even try to delete through a link.
    assert deleted == []
    assert (elsewhere / "1-assembled.dta").exists()


def test_sweep_never_raises_on_a_bad_base(tmp_path):
    assert calc_local.sweep(tmp_path / "missing") == []
    a_file = tmp_path / "a-file"
    a_file.write_text("INVENTED", encoding="utf-8")
    assert calc_local.sweep(a_file) == []


def test_sweep_keeps_a_folder_when_the_check_fails(base):
    folder = make_folder(base, "TST", "111-x", owner=DEAD)

    def broken(pid):
        raise RuntimeError("no answer")

    assert calc_local.sweep(base, alive=broken) == []
    assert folder.exists()


def test_sweep_does_not_report_a_folder_that_stays(base, monkeypatch):
    folder = make_folder(base, "TST", "111-x", owner=DEAD)
    # A locked file: rmtree with ignore_errors leaves the folder.
    monkeypatch.setattr(shutil, "rmtree", lambda *args, **kwargs: None)
    assert calc_local.sweep(base, alive=lambda pid: False) == []
    assert folder.exists()


def test_sweep_survives_an_rmtree_that_raises(base, monkeypatch):
    folder = make_folder(base, "TST", "111-x", owner=DEAD)

    def locked(*args, **kwargs):
        raise PermissionError("locked")

    monkeypatch.setattr(shutil, "rmtree", locked)
    assert calc_local.sweep(base, alive=lambda pid: False) == []
    assert folder.exists()


def test_sweep_goes_on_after_a_folder_that_cannot_be_listed(base,
                                                            monkeypatch):
    make_folder(base, "AAA", "111-x", owner=DEAD)
    later = make_folder(base, "BBB", "112-x", owner=DEAD)
    real = Path.iterdir

    def listing(self):
        if self.name == "AAA":
            raise PermissionError("no access")
        return real(self)

    monkeypatch.setattr(Path, "iterdir", listing)
    assert calc_local.sweep(base, alive=lambda pid: False) == [later]


# ------------------------------------------------------------ pid_alive

def test_pid_alive_is_true_for_this_process():
    assert calc_local.pid_alive(os.getpid()) is True


def test_pid_alive_is_false_for_a_child_that_ended():
    assert calc_local.pid_alive(ended_child_pid()) is False


def test_pid_alive_follows_a_child_from_running_to_ended():
    child = subprocess.Popen(
        [sys.executable, "-B", "-c", "import sys; sys.stdin.read()"],
        stdin=subprocess.PIPE)
    try:
        assert calc_local.pid_alive(child.pid) is True
    finally:
        child.stdin.close()
        child.wait()
    assert calc_local.pid_alive(child.pid) is False


@pytest.mark.parametrize("pid", [
    0, -1, -4242, None, "4242", 4242.0, True, False, 2**31, 2**40])
def test_pid_alive_is_false_for_a_value_that_is_no_process_id(
        pid, monkeypatch):
    # os.kill(0, 0) and os.kill(-1, 0) address a group of processes.
    def no_signal(*args):
        raise AssertionError("no signal for this value")

    monkeypatch.setattr(os, "kill", no_signal)
    assert calc_local.pid_alive(pid) is False


@posix_only
def test_pid_alive_sends_signal_zero_only(monkeypatch):
    calls = []
    monkeypatch.setattr(os, "kill", lambda pid, sig: calls.append((pid, sig)))
    assert calc_local.pid_alive(4242) is True
    assert calls == [(4242, 0)]


@posix_only
@pytest.mark.parametrize("error, expected", [
    (ProcessLookupError(errno.ESRCH, "no such process"), False),
    (PermissionError(errno.EPERM, "not permitted"), True),
    (OSError(errno.EIO, "no clear answer"), True),
])
def test_pid_alive_maps_the_errors_of_os_kill(monkeypatch, error, expected):
    def kill(pid, sig):
        raise error

    monkeypatch.setattr(os, "kill", kill)
    assert calc_local.pid_alive(4242) is expected


# The Windows branch on any system. The fake ctypes object stands for the
# real module. os.name is "nt" only inside the with block: the standard
# library makes no Path object while a Mac claims to be Windows.

class FakeFunction:
    """A function of the fake kernel32. It is a plain object, so it takes
    the attributes (restype, argtypes) that the module sets."""

    def __init__(self, log, name, action):
        self.log, self.name, self.action = log, name, action

    def __call__(self, *args):
        self.log.append((self.name, args))
        return self.action(*args)


class FakeCtypes:
    c_int = "c_int"
    c_void_p = "c_void_p"

    class c_ulong:
        def __init__(self, value=0):
            self.value = value

    @staticmethod
    def POINTER(kind):
        return ("POINTER", kind)

    @staticmethod
    def byref(value):
        return value

    def __init__(self, handle=0x1F4, exit_code=259, last_error=0,
                 exit_code_works=True):
        self.log = []
        self.handle = handle
        self.exit_code = exit_code
        self.last_error = last_error
        self.exit_code_works = exit_code_works
        self.kernel32 = types.SimpleNamespace(
            OpenProcess=FakeFunction(
                self.log, "OpenProcess", lambda *args: self.handle),
            GetExitCodeProcess=FakeFunction(
                self.log, "GetExitCodeProcess", self._exit_code),
            CloseHandle=FakeFunction(
                self.log, "CloseHandle", lambda handle: 1),
        )

    def _exit_code(self, handle, out):
        if not self.exit_code_works:
            return 0
        out.value = self.exit_code
        return 1

    def WinDLL(self, name, use_last_error=False):
        self.log.append(("WinDLL", (name, use_last_error)))
        return self.kernel32

    def get_last_error(self):
        return self.last_error

    def calls(self, name):
        return [args for logged, args in self.log if logged == name]


@pytest.fixture
def as_windows(monkeypatch):
    @contextmanager
    def enter(fake):
        def no_kill(pid, sig):
            raise AssertionError("os.kill ends a process on Windows")

        with monkeypatch.context() as patch:
            patch.setattr(os, "name", "nt")
            patch.setattr(os, "kill", no_kill)
            patch.setitem(sys.modules, "ctypes", fake)
            yield

    return enter


def test_windows_a_running_process_gives_true(as_windows):
    fake = FakeCtypes(exit_code=259)
    with as_windows(fake):
        result = calc_local.pid_alive(4242)
    assert result is True
    assert fake.calls("WinDLL") == [("kernel32", True)]
    assert fake.calls("OpenProcess") == [(0x1000, False, 4242)]
    assert fake.calls("CloseHandle") == [(0x1F4,)]
    assert [name for name, args in fake.log] == [
        "WinDLL", "OpenProcess", "GetExitCodeProcess", "CloseHandle"]


@pytest.mark.parametrize("exit_code", [0, 1, 258, 260, 0xC0000005])
def test_windows_a_process_that_ended_gives_false(as_windows, exit_code):
    fake = FakeCtypes(exit_code=exit_code)
    with as_windows(fake):
        result = calc_local.pid_alive(4242)
    assert result is False
    assert fake.calls("CloseHandle") == [(0x1F4,)]


def test_windows_no_handle_and_access_denied_gives_true(as_windows):
    fake = FakeCtypes(handle=None, last_error=5)
    with as_windows(fake):
        result = calc_local.pid_alive(4242)
    assert result is True
    assert fake.calls("CloseHandle") == []


@pytest.mark.parametrize("last_error", [0, 87])
def test_windows_no_handle_and_another_error_gives_false(as_windows,
                                                         last_error):
    fake = FakeCtypes(handle=0, last_error=last_error)
    with as_windows(fake):
        result = calc_local.pid_alive(4242)
    assert result is False
    assert fake.calls("CloseHandle") == []


def test_windows_an_unknown_exit_code_gives_true_and_closes(as_windows):
    fake = FakeCtypes(exit_code_works=False)
    with as_windows(fake):
        result = calc_local.pid_alive(4242)
    assert result is True
    assert fake.calls("CloseHandle") == [(0x1F4,)]


def test_windows_a_value_that_is_no_process_id_never_reaches_the_api(
        as_windows):
    fake = FakeCtypes()
    with as_windows(fake):
        results = [calc_local.pid_alive(pid) for pid in (0, -1, None, True)]
    assert results == [False, False, False, False]
    assert fake.log == []


@pytest.mark.skipif(os.name != "nt",
                    reason="the real Windows calls run on Windows only")
def test_the_real_windows_calls():
    assert calc_local.pid_alive(os.getpid()) is True
    assert calc_local.pid_alive(ended_child_pid()) is False
    # INVENTED id that no process has.
    assert calc_local.pid_alive(0x7FFFFFF0) is False


# --------------------------------------------- the folder of a process
# Added (2026-11-20, one process for each dataset): the calculation process
# keeps its job files in a folder of the session.

def test_a_work_folder_lies_in_the_session_folder(session, source):
    folder = session.work_folder("process-1")
    assert folder == session.folder / "process-1"
    assert folder.is_dir()
    owner = json.loads((session.folder / "owner.json").read_text())
    assert owner["pid"] == 4242
    # A copy goes into the same session folder.
    assert session.copy_of(source).parent == session.folder
    session.close()
    assert not session.folder.exists()


def test_a_work_folder_is_new_each_time(session):
    assert session.work_folder("process-1") is not None
    # The name is taken: the caller then uses another folder.
    assert session.work_folder("process-1") is None
    assert session.work_folder("process-2") is not None


def test_a_work_folder_with_a_base_inside_the_root_is_none(root):
    inside = root / "tmp" / "gld-calc"
    made = calc_local.Session("TST", root=root, base=inside, pid=4242)
    assert made.work_folder("process-1") is None
    assert not (root / "tmp").exists()


@posix_only
def test_sweep_deletes_the_work_folder_of_a_dead_owner(base, root):
    made = calc_local.Session("TST", root=root, base=base,
                              pid=ended_child_pid())
    folder = made.work_folder("process-1")
    (folder / "job.json").write_text("{}", encoding="utf-8")
    assert calc_local.sweep(base) == [made.folder]
    assert not made.folder.exists()
