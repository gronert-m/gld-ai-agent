"""The read-check mailbox command: the launch, the flags, the release and
dataset rules, the limits, the temporary folder, the allowed output, the
raw header check and the reads on INVENTED Stata files.

Every release, dataset, label and number here is INVENTED. The first part
uses the standard library only. The second part needs pandas and
pyreadstat, and it is skipped without them. No test makes a model call or
opens a network connection.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import struct
import subprocess
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calc_check as check
import read_check as rc
import request_run
import watch_and_run as watcher

# The INVENTED python_profiles.py of a fake release. It makes the same two
# calls as python_profiles.read_dta of release 25.
FAKE_PROFILES = '''
FALLBACK_ENCODING = "WINDOWS-1252"

def read_dta(path):
    import pyreadstat
    try:
        return pyreadstat.read_dta(str(path), disable_datetime_conversion=True)
    except UnicodeDecodeError:
        return pyreadstat.read_dta(str(path), encoding=FALLBACK_ENCODING,
                                  disable_datetime_conversion=True)
'''
# The marker word of each label and each text value of the INVENTED files.
MARK = "Kumquat"


def fake_release(root: Path, name: str, version: str | None, *,
                 env: bool = True) -> Path:
    release = root / "releases" / name
    tools = release / "code" / "Codes" / "tools"
    tools.mkdir(parents=True)
    (tools / "calc.py").write_text("", encoding="utf-8")
    (tools / "calc_child.py").write_text("", encoding="utf-8")
    varprofile = release / "code" / "Codes" / "varprofile"
    varprofile.mkdir(parents=True)
    (varprofile / "python_profiles.py").write_text(FAKE_PROFILES,
                                                   encoding="utf-8")
    if version is not None:
        (release / "code" / "release.json").write_text(
            json.dumps({"format": 1, "version": version}), encoding="utf-8")
    if env:
        python = release / "env" / "bin" / "python"
        python.parent.mkdir(parents=True)
        os.symlink(sys.executable, python)
    return release


def fake_survey(base: Path, name: str = "FAK_2025_LFS",
                data: bytes = b"INVENTED " * 100) -> Path:
    survey = base / name
    dataset = (survey / f"{name}_V01_M_V01_A_GLD" / "Work" /
               "harmonization-prep" / "assembly" / "assembled.dta")
    dataset.parent.mkdir(parents=True)
    dataset.write_bytes(data)
    return survey


def dataset_of(survey: Path) -> Path:
    return check.find_dataset(survey)["path"]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    local = tmp_path / "local"
    fake_release(local / "GLD", "0.1.0-rc25-a1b2c3d4", "0.1.0-rc25")
    survey = fake_survey(tmp_path)
    temp = tmp_path / "t" / rc.TEMP_NAME
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(rc, "temp_root", lambda: temp)
    return {"survey": survey, "temp": temp, "out": tmp_path / "out",
            "local": local}


def fake_run(events: list, *, stopped: bool = False, exit: int = 0) -> dict:
    """The result of a worker, with INVENTED times."""
    kept = [check.clean_event(e) for e in events]
    for event in kept:
        event["at"] = 0.1
    return {"events": [e for e in kept if e], "stopped": stopped,
            "seconds": 0.2, "exit": exit, "stderr_bytes": 0,
            "stderr_type": None, "limit": 5}


# ---------------------------------------------------------------------------
# the watcher
# ---------------------------------------------------------------------------

def test_the_watcher_launches_the_check_with_out_and_no_sweep(tmp_path,
                                                             monkeypatch):
    survey = fake_survey(tmp_path)
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts",
                        lambda *a, **k: pytest.fail("no artifact sweep"))
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 0, "read-check 1", "")
    status = watcher.run_request({"id": "rd", "command": "read-check",
                                  "survey": str(survey), "args": []},
                                 runner=run)
    assert status["exit_code"] == 0
    command = seen["command"]
    assert Path(command[1]).name == "read_check.py"
    assert command[2] == str(survey)
    assert command[3:] == ["--out", str(tmp_path / "results" / "rd" /
                                          "read-check")]
    assert "--no-chat" not in command
    assert seen["kwargs"]["stdin"] == subprocess.DEVNULL
    assert "read-check" in request_run.COMMANDS
    assert "read-check" in watcher.MAINTENANCE_COMMANDS
    assert watcher.ALLOWED_REQUEST_FLAGS["read-check"] == frozenset()


@pytest.mark.parametrize("args", [["--out=C:/x"], ["--worker=spec.json"],
                                  ["--live"], ["--force"], ["install"]])
def test_the_watcher_refuses_every_flag(tmp_path, monkeypatch, args):
    survey = fake_survey(tmp_path)
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "bad", "command": "read-check", "survey": str(survey),
         "args": args},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


# ---------------------------------------------------------------------------
# the release, the dataset and the exit code
# ---------------------------------------------------------------------------

def test_no_release_and_no_dataset_stop_with_exit_1(setup, tmp_path,
                                                    monkeypatch, capsys):
    bare = tmp_path / "BARE"
    bare.mkdir()
    assert rc.main([str(bare)]) == 1
    assert "no assembled.dta" in capsys.readouterr().out
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty"))
    assert rc.main([str(setup["survey"])]) == 1
    assert "no installed release" in capsys.readouterr().out
    assert not setup["temp"].exists()


def test_the_finders_come_from_calc_check():
    assert rc.check is check
    assert not hasattr(rc, "find_release") and not hasattr(rc,
                                                           "find_dataset")
    assert rc.COLUMNS == check.COLUMNS == ["s1aq4y", "s2aq3", "pop_weight"]
    for name in ("rc_call", "rc_try", "rc_lib", "rc_meta", "rc_raw",
                 "rc_parts", "rc_parts_total"):
        assert name in check.EVENT_KEYS


# ---------------------------------------------------------------------------
# the limits and the order of the reads
# ---------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="a named pipe off Windows")
def test_a_worker_that_waits_is_stopped_and_the_next_step_runs(setup,
                                                               tmp_path):
    # A raw check on a named pipe waits in open() for a writer that never
    # comes. The second step reads the INVENTED file of the survey.
    pipe = tmp_path / "pipe.dta"
    os.mkfifo(pipe)
    reads = (("raw", "raw check that waits (INVENTED)", "raw",
              {"dataset": str(pipe)}), rc.READS[0])
    code = rc.main([str(setup["survey"]), "--out", str(setup["out"])],
                   read_limit=1.5, reads=reads)
    assert code == 0
    data = json.loads((setup["out"] / rc.JSON_NAME).read_text())
    first, second = data["reads"]
    assert first["status"] == "stopped" and first["note"] == "stopped at 1.5 s"
    assert second["status"] == "ok"
    assert data["file"]["raw"]["unreadable"] == ["header"]
    assert not setup["temp"].exists()


def test_the_total_limit_skips_every_later_step(setup):
    code = rc.main([str(setup["survey"]), "--out", str(setup["out"])],
                   total_limit=0)
    assert code == 0
    data = json.loads((setup["out"] / rc.JSON_NAME).read_text())
    assert len(data["reads"]) == len(rc.READS)
    assert {r["status"] for r in data["reads"]} == {"skipped"}
    assert data["total_limit_hit"] is True


@pytest.mark.parametrize("read3, read6", [("failed", "ok"),
                                          ("ok", "skipped")])
def test_read_6_runs_only_after_a_failed_read_3(setup, monkeypatch, read3,
                                                read6):
    started = []

    def run_one(python, spec, temp, limit, number, inner=None):
        started.append(spec["read"])
        if spec["read"] == "3" and read3 == "failed":
            return fake_run([{"event": "rc_call", "read": "3",
                              "status": "failed", "seconds": 0.1,
                              "error": "UnicodeDecodeError"}], exit=0)
        return fake_run([{"event": "rc_call", "read": spec["read"],
                          "status": "ok", "seconds": 0.1, "rows": 5,
                          "columns": 3}])
    monkeypatch.setattr(rc, "run_one", run_one)
    reads = (rc.READS[4], rc.READS[11])
    assert rc.main([str(setup["survey"]), "--out", str(setup["out"])],
                   reads=reads) == 0
    data = json.loads((setup["out"] / rc.JSON_NAME).read_text())
    assert [r["status"] for r in data["reads"]] == [read3, read6]
    if read6 == "skipped":
        assert data["reads"][1]["note"] == "read 3 worked"
        assert started == ["3"]
    else:
        assert started == ["3", "6"]


def test_a_failed_read_does_not_stop_the_next_read(setup, monkeypatch):
    def run_one(python, spec, temp, limit, number, inner=None):
        if spec["read"] == "1":
            return fake_run([{"event": "error", "type": "OSError"}], exit=1)
        return fake_run([{"event": "rc_call", "read": spec["read"],
                          "status": "ok", "seconds": 0.1}])
    monkeypatch.setattr(rc, "run_one", run_one)
    reads = rc.READS[1:3]
    assert rc.main([str(setup["survey"]), "--out", str(setup["out"])],
                   reads=reads) == 0
    data = json.loads((setup["out"] / rc.JSON_NAME).read_text())
    first, second = data["reads"]
    assert first["status"] == "failed" and first["error_type"] == "OSError"
    assert first["note"] == "the worker failed before the read"
    assert "stage" not in first
    assert second["status"] == "ok"


# ---------------------------------------------------------------------------
# the temporary folder and the JSON
# ---------------------------------------------------------------------------

def test_a_leftover_folder_goes_at_the_start_and_the_folder_at_the_end(
        setup, monkeypatch):
    setup["temp"].mkdir(parents=True)
    (setup["temp"] / "spec_1.json").write_text("INVENTED leftover")
    seen = {}

    def spy(*args, **kwargs):
        seen["leftover"] = (setup["temp"] / "spec_1.json").exists()
        seen["folder"] = setup["temp"].is_dir()
    monkeypatch.setattr(rc, "run_reads", spy)
    assert rc.main([str(setup["survey"])]) == 0
    assert seen == {"leftover": False, "folder": True}
    assert not setup["temp"].exists()


def test_the_folder_goes_also_after_an_exception(setup, monkeypatch,
                                                 capsys):
    def boom(*args, **kwargs):
        (setup["temp"] / "spec_1.json").write_text("INVENTED")
        raise RuntimeError("SECRET-FAULT")
    monkeypatch.setattr(rc, "run_reads", boom)
    code = rc.main([str(setup["survey"]), "--out", str(setup["out"])])
    assert code == 1
    assert not setup["temp"].exists()
    data = json.loads((setup["out"] / rc.JSON_NAME).read_text())
    assert data["fault"] == "RuntimeError" and data["temp_deleted"] is True
    assert "SECRET" not in capsys.readouterr().out


def test_a_folder_that_cannot_be_deleted_gives_exit_1(setup, monkeypatch):
    monkeypatch.setattr(check, "delete_folder", lambda folder: False)
    assert rc.main([str(setup["survey"])]) == 1


def test_every_write_fails_and_the_json_goes_to_the_console(
        setup, monkeypatch, capsys):
    monkeypatch.setattr(rc, "run_one", lambda *a, **k: fake_run([]))
    monkeypatch.setattr(check, "WRITE_PAUSE_SECONDS", 0)

    def replace(src, dst):
        raise PermissionError("denied")
    monkeypatch.setattr(os, "replace", replace)
    code = rc.main([str(setup["survey"]), "--out", str(setup["out"])],
                   reads=rc.READS[:2])
    captured = capsys.readouterr()
    assert code == 0
    assert "The console below shows the JSON." in captured.out
    data = json.loads(captured.out.split(rc.JSON_NAME + ":\n", 1)[1])
    assert len(data["reads"]) == 2 and data["exit"] == 0
    assert data["json_write_failures"] == 1 + 2 + check.WRITE_TRIES
    assert captured.out.count("could not be written (") == 1
    assert not (setup["out"] / (rc.JSON_NAME + ".tmp")).exists()


# ---------------------------------------------------------------------------
# the allowed output
# ---------------------------------------------------------------------------

def test_the_allowed_list_drops_unknown_keys_label_text_and_bad_items():
    assert rc.clean_event({"event": "rc_secret", "value": 1}) is None
    kept = rc.clean_event({
        "event": "rc_call", "read": "3", "status": "failed",
        "error": "UnicodeDecodeError", "text": "SECRET label",
        "message": "Regi\u00f3n of the household",
        "unicode": {"kind": "decode", "codec": "utf-8", "byte": "0xF3",
                    "start": 4, "end": 5,
                    "reason": "invalid continuation byte",
                    "object": "SECRET", "label": "Regi\u00f3n"},
        "places": ["_readstat_parser.pyx, line 547 in "
                   "pyreadstat._readstat_parser.handle_variable",
                   "SECRET text with no place form"]})
    assert "text" not in kept and "message" not in kept
    assert kept["unicode"] == {"kind": "decode", "codec": "utf-8",
                               "byte": "0xF3", "start": 4, "end": 5,
                               "reason": "invalid continuation byte"}
    assert kept["places"] == ["_readstat_parser.pyx, line 547 in "
                              "pyreadstat._readstat_parser.handle_variable"]
    bad_reason = rc.clean_event({"event": "rc_call", "unicode": {
        "reason": "Regi\u00f3n two"}})
    assert "unicode" not in bad_reason
    parts = rc.clean_event({"event": "rc_parts", "source": "raw", "items": [
        ["region", "variable label", 1, "0xF3"],
        ["Region of the household", "variable label", 1, "0xF3"],
        ["region", "label text", 1, "0xF3"],
        ["region", "value labels", 0, "0xF3"],
        ["region", "value labels", 1, "f3"],
        ["region", "value labels", 1, "0xF3", "SECRET"],
        ["#6 sect\\xf3r", "name", 1, "0xF3"],
        ["#6 sect\u00f3r", "name", 1, "0xF3"],
        ["#9", "value labels", 2, "0xE9"]]})
    assert parts["items"] == [["region", "variable label", 1, "0xF3"],
                              ["#6 sect\\xf3r", "name", 1, "0xF3"],
                              ["#9", "value labels", 2, "0xE9"]]
    meta = rc.clean_event({"event": "rc_meta", "file_encoding": "UTF-8",
                           "types": {"s2aq3": "int8", "region": "int8",
                                     "s1aq4y": "SECRET text"}})
    assert meta["types"] == {"s2aq3": "int8"}


def test_the_message_is_built_again_from_its_parts():
    decode = {"kind": "decode", "codec": "utf-8", "byte": "0xF3",
              "start": 4, "end": 5, "reason": "invalid continuation byte"}
    try:
        b"Regi\xf3n".decode("utf-8")
    except UnicodeDecodeError as exc:
        real = str(exc)
    assert rc.unicode_message("UnicodeDecodeError", decode) == real
    wide = dict(decode, start=2, end=4, reason="invalid start byte")
    assert rc.unicode_message("UnicodeDecodeError", wide) == \
        "'utf-8' codec can't decode bytes in position 2-3: invalid start byte"
    try:
        "a\u00e9".encode("ascii")
    except UnicodeEncodeError as exc:
        real = str(exc)
    encode = {"kind": "encode", "codec": "ascii", "code_point": "U+00E9",
              "start": 1, "end": 2, "reason": "ordinal not in range(128)"}
    assert rc.unicode_message("UnicodeEncodeError", encode) == real


def test_describe_sends_the_parts_and_not_the_text():
    try:
        b"SECRET Regi\xf3n".decode("utf-8")
    except UnicodeDecodeError as exc:
        fields = rc.describe(exc)
    assert fields["unicode"] == {"kind": "decode", "codec": "utf-8",
                                 "start": 11, "end": 12,
                                 "reason": "invalid continuation byte",
                                 "byte": "0xF3"}
    assert "SECRET" not in json.dumps(fields)
    assert fields["places"][-1].endswith("in test_describe_sends_the_parts_"
                                         "and_not_the_text")
    fields = rc.describe(ValueError("SECRET value 1234"))
    assert fields == {"error": "ValueError", "places": []}
    assert rc.describe(UnicodeError("bad text"))["message"] == "bad text"
    assert "message" not in rc.describe(UnicodeError("Regi\u00f3n"))


def test_the_stage_and_the_part_of_a_failure():
    place = ("_readstat_parser.pyx, line {} in "
             "pyreadstat._readstat_parser.{}")
    assert rc.stage_of("3", [place.format(547, "handle_variable")], "1.3.3",
                       True) == ("header", "variable label")
    assert rc.stage_of("3", [place.format(547, "handle_variable")], "1.4.0",
                       True) == ("header", None)
    assert rc.stage_of("6", [place.format(
        334, "convert_readstat_to_python_value")], "1.3.3", True) == \
        ("data", "text value")
    assert rc.stage_of("1", ["x.py, line 3 in other"], "1.3.3", True) == \
        ("header", None)
    assert rc.stage_of("4", ["x.py, line 3 in other"], "1.3.3", True) == \
        ("unknown", None)


# ---------------------------------------------------------------------------
# the raw check with the standard library
# ---------------------------------------------------------------------------

def test_the_raw_check_of_an_older_format_and_of_other_bytes(tmp_path):
    old = tmp_path / "old.dta"
    old.write_bytes(bytes([115, 2, 1, 0]) + b"\0" * 200)
    assert rc.raw_check(str(old), rc.COLUMNS) == {
        "unreadable": [], "parts": [], "strings": 0, "release": 115,
        "older": True}
    other = tmp_path / "other.dta"
    other.write_bytes(b"INVENTED " * 10)
    assert rc.raw_check(str(other), rc.COLUMNS)["unreadable"] == ["header"]


def test_show_name():
    assert rc.show_name(3, b"s2aq3") == "s2aq3"
    assert rc.show_name(6, b"sect\xf3r") == "#6 sect\\xf3r"
    assert rc.show_name(7, b"a b") == "#7 a\\x20b"
    assert rc.show_name(8, b"") == "#8"


# ---------------------------------------------------------------------------
# the Windows forms
# ---------------------------------------------------------------------------

class FakePipe:
    def readline(self):
        return b""


class FakeProc:
    pid = 4242
    returncode = 0

    def __init__(self, argv, **kwargs):
        self.argv, self.kwargs = argv, kwargs
        self.stdout, self.stderr = FakePipe(), FakePipe()

    def wait(self, timeout=None):
        return 0

    def poll(self):
        return 0


def test_the_windows_forms(tmp_path, monkeypatch):
    # calc_check.windows() gives the Windows forms. A patch of os.name
    # breaks pathlib off Windows.
    monkeypatch.setattr(check, "windows", lambda: True)
    assert check.env_python(Path("R")) == Path("R/env/Scripts/python.exe")
    made = []

    def popen(argv, **kwargs):
        made.append(FakeProc(argv, **kwargs))
        return made[-1]
    run = rc.run_one("py.exe", {"kind": "raw"}, tmp_path, 5, 1, inner=popen)
    assert run["stopped"] is False
    proc = made[0]
    assert proc.argv == ["py.exe", "-B", str(rc.HERE), "--worker",
                         str(tmp_path / "spec_1.json")]
    assert Path(proc.argv[2]).name == "read_check.py"
    assert proc.kwargs["stdin"] == subprocess.DEVNULL
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
    assert proc.kwargs["creationflags"] == flags
    assert "start_new_session" not in proc.kwargs
    assert rc.temp_root().name == "gld-read-check"


# ---------------------------------------------------------------------------
# the reads on INVENTED Stata files (pandas and pyreadstat)
# ---------------------------------------------------------------------------

# (the text in clean.dta, the text in bad.dta). Each has the same length.
SWAPS = (
    (b"Region of the household", b"Regi\xf3n of the household"),
    (b"Education level", b"Educati\xf3n level"),
    (b"Region two", b"Regi\xf3n tw\xf3"),
    (b"North", b"N\xf3rth"),
    (b"Formacion basic", b"Formaci\xf3n basic"),
)
BAD_PARTS = [["region", "variable label", 1, "0xF3"],
             ["region", "value labels", 2, "0xF3"],
             ["s2aq3", "variable label", 1, "0xF3"],
             ["s2aq3", "value labels", 1, "0xF3"]]


def write_stata(path: Path, version: int = 118, mark: str = "o") -> bytes:
    """An INVENTED survey of 60 rows. Each label and each text value holds
    the word MARK."""
    pd = pytest.importorskip("pandas")
    np = pytest.importorskip("numpy")
    rng = np.random.default_rng(7)
    rows = 60
    frame = pd.DataFrame({
        "hhid": [f"{MARK}{n:03d}" for n in range(rows)],
        "region": rng.integers(1, 5, rows).astype("int8"),
        "s1aq4y": rng.integers(0, 91, rows).astype("int16"),
        "s2aq3": rng.integers(1, 4, rows).astype("int8"),
        "sector": rng.integers(1, 4, rows).astype("int8"),
        "pop_weight": rng.uniform(50.0, 900.0, rows),
    })
    variable = {"hhid": f"{MARK} household id",
                "region": f"{MARK} Regi{mark}n of the household",
                "s1aq4y": f"{MARK} age in years",
                "s2aq3": f"{MARK} Educati{mark}n level",
                "sector": f"{MARK} sector of the job",
                "pop_weight": f"{MARK} population weight"}
    value = {"region": {1: f"{MARK} N{mark}rth",
                        2: f"{MARK} Regi{mark}n tw{mark}",
                        3: f"{MARK} South", 4: f"{MARK} West"},
             "s2aq3": {1: f"{MARK} none", 2: f"{MARK} Formaci{mark}n basic",
                       3: f"{MARK} higher"},
             "sector": {1: f"{MARK} farm", 2: f"{MARK} industry",
                        3: f"{MARK} services"}}
    frame.to_stata(path, version=version, write_index=False,
                   variable_labels=variable, value_labels=value,
                   data_label=f"{MARK} INVENTED survey")
    return path.read_bytes()


def swap(raw: bytes, old: bytes, new: bytes, first_only: bool = False):
    assert len(old) == len(new)
    if first_only:
        return raw.replace(old, new, 1)
    assert raw.count(old) == 1, (old, raw.count(old))
    return raw.replace(old, new)


def make_bad(raw: bytes) -> bytes:
    for old, new in SWAPS:
        raw = swap(raw, old, new)
    return raw


def with_note(raw: bytes, text: bytes) -> bytes:
    """Add the characteristics _dta[note0] and _dta[note1] to a 118 file
    and move the offsets of the map. ``text`` is the text of note1."""
    def ch(owner: bytes, name: bytes, contents: bytes) -> bytes:
        body = owner.ljust(129, b"\0") + name.ljust(129, b"\0") + \
            contents + b"\0"
        return b"<ch>" + struct.pack("<I", len(body)) + body + b"</ch>"
    added = ch(b"_dta", b"note0", b"1") + ch(b"_dta", b"note1", text)
    at = raw.index(b"<characteristics>") + len(b"<characteristics>")
    out = raw[:at] + added + raw[at:]
    start = raw.index(b"<map>") + 5
    offsets = list(struct.unpack("<14Q", raw[start:start + 112]))
    offsets = [o + len(added) if i >= 9 else o for i, o in enumerate(offsets)]
    return out[:start] + struct.pack("<14Q", *offsets) + out[start + 112:]


@pytest.fixture
def files(tmp_path):
    pytest.importorskip("pyreadstat")
    clean = tmp_path / "clean.dta"
    raw = write_stata(clean)
    bad = tmp_path / "bad.dta"
    bad.write_bytes(make_bad(raw))
    return {"clean": clean, "bad": bad, "raw": raw, "tmp": tmp_path}


def test_the_raw_list_of_the_bad_file_and_of_the_clean_file(files):
    report = rc.raw_check(str(files["bad"]), rc.COLUMNS)
    assert report["parts"] == BAD_PARTS
    assert report["strings"] == 5
    assert report["release"] == 118 and report["byteorder"] == "LSF"
    assert report["K"] == 6 and report["N"] == 60
    assert report["data_label_bytes"] == len(f"{MARK} INVENTED survey")
    assert report["types"] == {"s1aq4y": "int", "s2aq3": "byte",
                               "pop_weight": "double"}
    assert report["unreadable"] == []
    assert report["value_label_sets"] == 3 and report["unused_sets"] == 0
    clean = rc.raw_check(str(files["clean"]), rc.COLUMNS)
    assert clean["parts"] == [] and clean["data_label_bad"] == 0
    assert clean["formats_bad"] == 0 and clean["characteristics"] == 0


def test_the_latin1_list_is_the_same(files):
    import pyreadstat
    _, meta = pyreadstat.read_dta(str(files["bad"]), metadataonly=True,
                                  encoding="latin1")
    assert rc.latin1_parts(meta) == BAD_PARTS


def raw_of(files, data: bytes) -> dict:
    path = files["tmp"] / "variant.dta"
    path.write_bytes(data)
    return rc.raw_check(str(path), rc.COLUMNS)


def test_one_variant_for_each_part(files):
    raw = files["raw"]
    label = raw_of(files, swap(raw, f"{MARK} INVENTED".encode(),
                               f"{MARK} INV\xc9NTED".encode("latin1")))
    assert label["data_label_bad"] == 1 and label["parts"] == []
    name = raw_of(files, swap(raw, b"sector\0", b"sect\xf3r\0",
                              first_only=True))
    assert name["parts"] == [["#5 sect\\xf3r", "name", 1, "0xF3"]]
    fmt = raw_of(files, swap(raw, b"%10.0g\0", b"%10.\xf3g\0",
                             first_only=True))
    assert fmt["formats_bad"] == 1 and fmt["parts"] == []
    note = raw_of(files, with_note(raw, b"N\xf3te"))
    assert (note["characteristics"], note["notes_bad"],
            note["other_characteristics_bad"]) == (2, 1, 0)
    assert note["parts"] == []
    good_note = raw_of(files, with_note(raw, b"Note"))
    assert (good_note["characteristics"], good_note["notes_bad"]) == (2, 0)
    broken = bytearray(raw)
    at = raw.index(b"<variable_labels>")
    broken[at:at + 3] = b"<xx"
    report = raw_of(files, bytes(broken))
    assert report["unreadable"] == ["variable_labels"]
    assert [p[1] for p in report["parts"]] == []
    assert report["types"]["s2aq3"] == "byte"


def test_formats_117_and_119(files):
    path = files["tmp"] / "v117.dta"
    write_stata(path, version=117, mark="\u00f3")
    report = rc.raw_check(str(path), rc.COLUMNS)
    assert report["release"] == 117
    assert report["parts"] == BAD_PARTS
    import pyreadstat
    pyreadstat.read_dta(str(path), metadataonly=True)
    path = files["tmp"] / "v119.dta"
    data = swap(write_stata(path, version=119), b"Region two",
                b"Regi\xf3n two")
    path.write_bytes(data)
    report = rc.raw_check(str(path), rc.COLUMNS)
    assert report["release"] == 119 and report["K"] == 6
    assert report["parts"] == [["region", "value labels", 1, "0xF3"]]


def run_in_process(monkeypatch, spec: dict) -> dict:
    events = []

    def emit(event, **fields):
        kept = check.clean_event(json.loads(json.dumps(
            {"event": event, **fields})))
        if kept:
            events.append(kept)
    monkeypatch.setattr(rc, "emit", emit)
    rc.WORKERS[spec["kind"]](spec)
    return fake_run(events)


@pytest.mark.parametrize("name", ["clean", "bad"])
def test_the_outcome_of_each_worker(files, tmp_path, monkeypatch, name):
    varprofile = tmp_path / "varprofile"
    varprofile.mkdir()
    (varprofile / "python_profiles.py").write_text(FAKE_PROFILES,
                                                   encoding="utf-8")
    sys.modules.pop("python_profiles", None)
    expected = {"raw": "ok", "1": "failed", "2-latin1": "ok",
                "2-cp1252": "ok", "3": "failed", "3-latin1": "ok",
                "3-cp1252": "ok", "4": "ok", "4-no-categoricals": "ok",
                "5a": "ok", "5b": "ok", "6": "failed"}
    if name == "clean":
        expected = {k: "ok" for k in expected}
    seen = {}
    text = ""
    try:
        for read in rc.READS:
            spec = rc._spec(read, {"tools": str(tmp_path),
                                   "varprofile": str(varprofile)},
                            files[name])
            run = run_in_process(monkeypatch, spec)
            record = rc.summarize(read, run)
            seen[read[0]] = record["status"]
            text += json.dumps(run["events"]) + rc.read_line(record)
            if name == "bad" and read[0] in ("1", "3", "6"):
                assert record["error_type"] == "UnicodeDecodeError"
                assert record["stage"] == "header"
                assert record["unicode"]["byte"] == "0xF3"
                assert record["message"].startswith(
                    "'utf-8' codec can't decode byte 0xf3 in position ")
            if read[0] in ("5a", "5b"):
                assert record["columns_present"] == 3
                assert [t["status"] for t in record["tries"]] == (
                    ["failed", "ok"] if name == "bad" else ["ok"])
            if read[0] == "2-latin1":
                parts = rc.collect_parts(run["events"], "latin1")
                assert parts["items"] == (BAD_PARTS if name == "bad"
                                          else [])
    finally:
        sys.modules.pop("python_profiles", None)
        sys.path[:] = [p for p in sys.path if p != str(varprofile)]
    assert seen == expected
    assert MARK not in text


def test_main_on_the_bad_file_with_a_fake_release(tmp_path, monkeypatch,
                                                  capsys):
    pytest.importorskip("pyreadstat")
    raw = write_stata(tmp_path / "clean.dta")
    local = tmp_path / "local"
    fake_release(local / "GLD", "0.1.0-rc25-a1b2c3d4", "0.1.0-rc25")
    survey = fake_survey(tmp_path, data=make_bad(raw))
    temp = tmp_path / "t" / rc.TEMP_NAME
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(rc, "temp_root", lambda: temp)
    out = tmp_path / "out"
    before = dataset_of(survey).read_bytes()
    code = rc.main([str(survey), "--out", str(out)])
    console = capsys.readouterr().out
    text = (out / rc.JSON_NAME).read_text()
    data = json.loads(text)
    assert code == 0
    status = {r["read"]: r["status"] for r in data["reads"]}
    assert status == {"raw": "ok", "1": "failed", "2-latin1": "ok",
                      "2-cp1252": "ok", "3": "failed", "3-latin1": "ok",
                      "3-cp1252": "ok", "4": "ok", "4-no-categoricals": "ok",
                      "5a": "ok", "5b": "ok", "6": "failed"}
    assert data["bad_text"]["raw"]["items"] == BAD_PARTS
    assert data["bad_text"]["same"] is True
    assert data["file"]["raw"]["release"] == 118
    assert data["file"]["pyreadstat"]["from"] == "2-latin1"
    assert data["file"]["pyreadstat"]["rows"] == 60
    assert "The reads that work: 2-latin1, 2-cp1252" in console
    assert "region variable label" in console
    assert MARK not in console and MARK not in text
    assert dataset_of(survey).read_bytes() == before
    assert not temp.exists()


# ---------------------------------------------------------------------------
# the fixes of the first check
# ---------------------------------------------------------------------------

PYREADSTAT_KINDS = ("meta", "columns", "all", "profiles",
                    "profiles_columns")


def test_each_pyreadstat_worker_imports_pandas_before_the_read(files,
                                                               tmp_path):
    # pyreadstat 1.3.3 imports pandas inside its first read_dta call. Each
    # worker here is a new process, so pandas is not loaded before the
    # worker loads it. The rc_lib line must hold a pandas version, and it
    # must come before the rc_call line of the timed read.
    varprofile = tmp_path / "varprofile"
    varprofile.mkdir()
    (varprofile / "python_profiles.py").write_text(FAKE_PROFILES,
                                                   encoding="utf-8")
    temp = tmp_path / "temp"
    temp.mkdir()
    reads = [r for r in rc.READS if r[2] in PYREADSTAT_KINDS]
    assert {r[2] for r in reads} == set(PYREADSTAT_KINDS)
    for number, read in enumerate(reads, start=1):
        spec = rc._spec(read, {"tools": str(tmp_path),
                               "varprofile": str(varprofile)},
                        files["clean"])
        run = rc.run_one(sys.executable, spec, temp, 120, number)
        names = [e["event"] for e in run["events"]]
        assert "rc_lib" in names and "rc_call" in names, (read[0], names)
        lib = check._first(run["events"], "rc_lib")
        assert lib.get("pandas"), (read[0], lib)
        assert names.index("rc_lib") < names.index("rc_call")
        assert rc.summarize(read, run)["versions"]["pandas"] == lib["pandas"]


def test_each_pyreadstat_worker_asks_for_pandas(files, monkeypatch):
    # The same rule in this process, where pandas is loaded already: each
    # pyreadstat worker names pandas in its import.
    asked = []
    real = rc._import

    def spy(*names):
        asked.append(names)
        return real(*names)
    monkeypatch.setattr(rc, "_import", spy)
    monkeypatch.setattr(rc, "emit", lambda event, **fields: None)
    for kind in ("meta", "columns", "all"):
        asked.clear()
        rc.WORKERS[kind]({"kind": kind, "read": "1",
                          "dataset": str(files["clean"]),
                          "columns": rc.COLUMNS})
        assert asked == [("pyreadstat", "pandas")], kind


def payload_of(report: dict) -> dict:
    """A payload as _note_facts makes it from one raw report."""
    parts = report["parts"]
    return {"reads": [],
            "file": {"raw": {k: v for k, v in report.items()
                             if k not in ("parts", "strings")},
                     "pyreadstat": None},
            "bad_text": {"raw": {"total": len(parts),
                                 "strings": sum(p[2] for p in parts),
                                 "variables": len({p[0] for p in parts}),
                                 "items": parts},
                         "latin1": None, "same": None}}


def broken_tag(raw: bytes, tag: bytes) -> bytes:
    at = raw.index(tag)
    return raw[:at] + b"<xx" + raw[at + 3:]


NO_BAD_TEXT = ("The raw check found no bad text in the names, the variable "
               "labels and the value labels.")


def test_the_lines_name_the_parts_that_the_raw_check_did_not_read(files):
    # The bad file with a broken <value_labels> tag: 3 of its bad strings
    # are value labels (INVENTED), and the raw check cannot read them.
    report = raw_of(files, broken_tag(make_bad(files["raw"]),
                                      b"<value_labels>"))
    assert report["unreadable"] == ["value_labels"]
    payload = payload_of(report)
    text = "\n".join(rc.bad_text_lines(payload) + rc.short_lines(payload))
    assert "no bad text" not in text
    assert ("2 parts in 2 variables hold 2 strings that are not valid "
            "UTF-8 (raw bytes) of the names and the variable labels.") in text
    assert ("The raw check did not read the value labels. It makes no "
            "statement about them.") in text
    assert ("The bad text is in: region variable label, s2aq3 variable "
            "label.") in text
    # The clean file with the same break.
    report = raw_of(files, broken_tag(files["raw"], b"<value_labels>"))
    short = rc.short_lines(payload_of(report))
    assert ("The raw check found no bad text in the names and the variable "
            "labels.") in short
    assert ("The raw check did not read the value labels. It makes no "
            "statement about them.") in short
    assert NO_BAD_TEXT not in short


@pytest.mark.parametrize("case", ["header", "older", "labels"])
def test_no_statement_about_parts_that_were_not_read(files, tmp_path, case):
    if case == "header":
        report = raw_of(files, b"INVENTED " * 10)
        missed = "the names, the variable labels and the value labels"
    elif case == "older":
        report = raw_of(files, bytes([115, 2, 1, 0]) + b"\0" * 200)
        missed = "the names, the variable labels and the value labels"
    else:
        report = raw_of(files, broken_tag(files["raw"],
                                          b"<variable_labels>"))
        missed = "the variable labels"
    payload = payload_of(report)
    short = rc.short_lines(payload)
    text = "\n".join(rc.bad_text_lines(payload) + short)
    assert NO_BAD_TEXT not in text
    assert f"The raw check did not read {missed}. It makes no statement " \
           f"about them." in short
    if case != "labels":
        assert "no bad text" not in text
        assert "0 parts" not in text
    else:
        assert ("The raw check found no bad text in the names and the "
                "value labels.") in short


def test_a_file_that_the_raw_check_reads_in_full_keeps_the_old_lines(files):
    payload = payload_of(rc.raw_check(str(files["clean"]), rc.COLUMNS))
    short = rc.short_lines(payload)
    assert NO_BAD_TEXT in short
    assert not any("did not read" in line for line in short)
    lines = rc.bad_text_lines(payload)
    assert lines[0] == ("0 parts in 0 variables hold 0 strings that are not "
                        "valid UTF-8 (raw bytes).")
    payload["bad_text"]["raw"] = None
    assert "The raw check gave no list of bad text." in rc.short_lines(
        payload)


def test_format_117_with_no_place_of_the_variable_labels_in_the_map(files):
    # Stata 13 writes 0 into the map for the variable labels of a format
    # 117 file. The raw check then uses the place after the value label
    # names, as pandas does.
    path = files["tmp"] / "v117.dta"
    raw = write_stata(path, version=117, mark="ó")
    start = raw.index(b"<map>") + 5
    offsets = list(struct.unpack("<14Q", raw[start:start + 112]))
    assert raw[offsets[7]:offsets[7] + 17] == b"<variable_labels>"
    assert offsets[7] == offsets[6] + 19 + 33 * 6 + 20
    offsets[7] = 0
    zero = raw[:start] + struct.pack("<14Q", *offsets) + raw[start + 112:]
    report = raw_of(files, zero)
    assert report["unreadable"] == []
    assert report["parts"] == BAD_PARTS
    # A format 118 file gets no such second place.
    raw = files["raw"]
    start = raw.index(b"<map>") + 5
    offsets = list(struct.unpack("<14Q", raw[start:start + 112]))
    offsets[7] = 0
    zero = raw[:start] + struct.pack("<14Q", *offsets) + raw[start + 112:]
    assert raw_of(files, zero)["unreadable"] == ["variable_labels"]


def run_copy(folder: Path, source: str) -> subprocess.CompletedProcess:
    """Run a copy of read_check.py and calc_check.py with no -B and no
    PYTHONDONTWRITEBYTECODE, as the watcher starts it."""
    folder.mkdir()
    remote = Path(rc.__file__).resolve().parent
    (folder / "read_check.py").write_text(source, encoding="utf-8")
    (folder / "calc_check.py").write_bytes(
        (remote / "calc_check.py").read_bytes())
    env = {k: v for k, v in os.environ.items()
           if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
    return subprocess.run([sys.executable, str(folder / "read_check.py")],
                          env=env, cwd=str(folder), capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=120)


def test_the_parent_writes_no_pyc_file(tmp_path):
    source = Path(rc.__file__).resolve().read_text(encoding="utf-8")
    done = run_copy(tmp_path / "with_flag", source)
    assert done.returncode == 1 and "give the survey folder" in done.stdout
    assert not (tmp_path / "with_flag" / "__pycache__").exists()
    # The control: the same copy without the flag writes the file, so the
    # test can see the fault.
    line = "sys.dont_write_bytecode = True\n"
    assert source.count(line) == 1
    done = run_copy(tmp_path / "no_flag", source.replace(line, ""))
    assert done.returncode == 1
    assert list((tmp_path / "no_flag" / "__pycache__").glob(
        "calc_check.*.pyc"))


def test_one_form_for_the_counts():
    payload = {"reads": [], "file": {
        "raw": {"release": 118, "byteorder": "LSF", "K": 6, "N": 1234567,
                "data_label_bytes": 4, "unreadable": []},
        "pyreadstat": {"from": "2-latin1", "file_encoding": "UTF-8",
                       "rows": 1234567, "columns": 6,
                       "file_label_length": 4}}}
    lines = rc.file_lines(payload)
    assert "1,234,567 rows, data label" in lines[0]
    assert "UTF-8, 1,234,567 rows" in lines[1]
    record = {"read": "3", "what": "read 3", "status": "ok",
              "seconds": 0.5, "rows": 1234567, "columns": 3}
    assert "1,234,567 rows x 3 columns" in rc.read_line(record)
