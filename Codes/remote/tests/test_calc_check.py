"""The calc-check mailbox command: the launch, the flags, the release and
dataset rules, the limits, the temporary folder and the allowed output.

Every release, dataset and number here is INVENTED. The fake release has
a small calc.py that uses the standard library only, so no test imports
pandas, makes a model call or opens a network connection.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import calc_check as check
import request_run
import watch_and_run as watcher

# A fake calc.py of a release. run_python writes the pid of its worker and
# of its child into PID_FILE, sends the step "started", and then does what
# FAKE_MODE says: "hang" waits, "leak" prints lines that the parent must
# drop, and "ok" returns a result with values that must not show.
FAKE_CALC = '''
import json, os, subprocess, sys, threading, time
TIME_LIMIT_SECONDS = 360
_LIVE_LOCK = threading.Lock()
_LIVE_PROCS = set()

def _child_env():
    return dict(os.environ)

def stack_place(dump):
    return ""

def run_python(dataset, code, scratch, *, live, **kwargs):
    live["out"] = bytearray()
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"],
                            start_new_session=True)
    with _LIVE_LOCK:
        _LIVE_PROCS.add(proc)
    with open(os.environ["FAKE_PID_FILE"], "a") as handle:
        handle.write(f"{os.getpid()} {proc.pid}\\n")
    live["phase"] = {"phase": "started", "seconds": 0.01, "output": "SECRET-PHASE"}
    mode = os.environ.get("FAKE_MODE", "ok")
    if mode == "hang":
        time.sleep(60)
    sys.__stdout__.write('EVENT {"event": "result", "status": "ok", '
                         '"output": "SECRET-EVENT", "error": "SECRET-ERR"}\\n')
    sys.__stdout__.write('EVENT {"event": "secret", "value": "SECRET-NAME"}\\n')
    sys.__stdout__.write('EVENT {"event": "phase", "phase": "SECRET-STEP", '
                         '"seconds": 1, "rows": "SECRET-ROWS"}\\n')
    sys.__stdout__.flush()
    proc.kill()
    proc.wait()
    with _LIVE_LOCK:
        _LIVE_PROCS.discard(proc)
    return {"status": "ok", "output": "SECRET-OUTPUT 1234.5678",
            "error": "SECRET-ERROR", "stack": "SECRET-STACK", "rows": 5,
            "columns": 3, "seconds": 0.05, "exit": 0, "blocked": [],
            "phase": "SECRET-WORDS"}
'''


def fake_release(root: Path, name: str, version: str | None, *,
                 env: bool = True, calc: bool = True) -> Path:
    release = root / "releases" / name
    tools = release / "code" / "Codes" / "tools"
    tools.mkdir(parents=True)
    if calc:
        (tools / "calc.py").write_text(FAKE_CALC, encoding="utf-8")
        (tools / "calc_child.py").write_text("", encoding="utf-8")
    if version is not None:
        (release / "code" / "release.json").write_text(
            json.dumps({"format": 1, "version": version}), encoding="utf-8")
    if env:
        python = release / "env" / "bin" / "python"
        python.parent.mkdir(parents=True)
        os.symlink(sys.executable, python)
    return release


def fake_survey(base: Path, name: str = "FAK_2025_LFS") -> Path:
    survey = base / name
    dataset = (survey / f"{name}_V01_M_V01_A_GLD" / "Work" /
               "harmonization-prep" / "assembly" / "assembled.dta")
    dataset.parent.mkdir(parents=True)
    dataset.write_bytes(b"INVENTED " * 100)
    return survey


@pytest.fixture
def setup(tmp_path, monkeypatch):
    local = tmp_path / "local"
    fake_release(local / "GLD", "0.1.0-rc25-a1b2c3d4", "0.1.0-rc25")
    survey = fake_survey(tmp_path)
    temp = tmp_path / "t" / check.TEMP_NAME
    pids = tmp_path / "pids.txt"
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("FAKE_PID_FILE", str(pids))
    monkeypatch.setattr(check, "temp_root", lambda: temp)
    return {"survey": survey, "temp": temp, "pids": pids,
            "out": tmp_path / "out", "local": local}


def gone(pid: int, wait: float = 5.0) -> bool:
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        time.sleep(0.05)
    return False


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
        return subprocess.CompletedProcess(command, 0, "calc-check 1", "")
    status = watcher.run_request({"id": "calc", "command": "calc-check",
                                  "survey": str(survey), "args": []},
                                 runner=run)
    assert status["exit_code"] == 0
    command = seen["command"]
    assert Path(command[1]).name == "calc_check.py"
    assert command[2] == str(survey)
    assert command[3:] == ["--out", str(tmp_path / "results" / "calc" /
                                          "calc-check")]
    assert "--no-chat" not in command
    assert seen["kwargs"]["stdin"] == subprocess.DEVNULL
    assert "calc-check" in request_run.COMMANDS
    assert "calc-check" in watcher.MAINTENANCE_COMMANDS


@pytest.mark.parametrize("args", [["--out=C:/x"], ["--worker=spec.json"],
                                  ["--live"], ["--force"], ["install"]])
def test_the_watcher_refuses_every_flag(tmp_path, monkeypatch, args):
    survey = fake_survey(tmp_path)
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "bad", "command": "calc-check", "survey": str(survey),
         "args": args},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


# ---------------------------------------------------------------------------
# the release and the dataset
# ---------------------------------------------------------------------------

def test_the_newest_complete_release_is_chosen(tmp_path):
    root = tmp_path / "GLD"
    fake_release(root, "0.1.0-rc24-11111111", "0.1.0-rc24")
    fake_release(root, "0.1.0-rc25-22222222", "0.1.0-rc25")
    fake_release(root, "0.1.0-rc26-33333333", "0.1.0-rc26", env=False)
    (root / "current.json").write_text(json.dumps(
        {"format": 1, "active": "0.1.0-rc24-11111111"}), encoding="utf-8")
    found = check.find_release(root)
    chosen = found["chosen"]
    assert chosen["name"] == "0.1.0-rc25-22222222"
    assert chosen["python"].endswith(os.path.join("env", "bin", "python"))
    assert chosen["is_active"] is False
    assert found["active"] == "0.1.0-rc24-11111111"
    missing = {c["name"]: c["missing"] for c in found["candidates"]}
    assert missing["0.1.0-rc26-33333333"] == ["env python"]


def test_no_release_gives_none(tmp_path):
    assert check.find_release(tmp_path / "GLD")["chosen"] is None
    fake_release(tmp_path / "GLD", "half", "0.1.0-rc25", calc=False)
    found = check.find_release(tmp_path / "GLD")
    assert found["chosen"] is None
    assert found["candidates"][0]["missing"] == ["calc.py", "calc_child.py"]


def test_versions_compare_as_numbers_and_a_tie_goes_to_the_newer_folder(
        tmp_path):
    assert check.version_key("0.1.0-rc25") > check.version_key("0.1.0-rc9")
    root = tmp_path / "GLD"
    fake_release(root, "0.1.0-rc9-aaaaaaaa", "0.1.0-rc9")
    fake_release(root, "0.1.0-rc25-bbbbbbbb", "0.1.0-rc25")
    assert check.find_release(root)["chosen"]["name"] == "0.1.0-rc25-bbbbbbbb"
    old = fake_release(root, "0.1.0-rc30-old", "0.1.0-rc30")
    new = fake_release(root, "0.1.0-rc30-new", "0.1.0-rc30")
    os.utime(old, (1_000_000, 1_000_000))
    os.utime(new, (2_000_000, 2_000_000))
    assert check.find_release(root)["chosen"]["name"] == "0.1.0-rc30-new"


def test_the_dataset_is_in_the_work_folder_of_the_last_a_gld_folder(
        tmp_path):
    survey = tmp_path / "S"
    for name in ("S_V01_M_V01_A_GLD", "S_V01_M_V02_A_GLD"):
        target = (survey / name / "Work" / "harmonization-prep" /
                  "assembly" / "assembled.dta")
        target.parent.mkdir(parents=True)
        target.write_bytes(b"INVENTED")
    found = check.find_dataset(survey)
    assert found["usual_place"] is True and found["searched"] is False
    assert "V02_A_GLD" in str(found["path"])


def test_the_dataset_falls_back_to_survey_work_and_then_a_search(tmp_path):
    survey = tmp_path / "S"
    usual = survey / "Work" / "harmonization-prep" / "assembly" / \
        "assembled.dta"
    usual.parent.mkdir(parents=True)
    usual.write_bytes(b"INVENTED")
    assert check.find_dataset(survey)["path"] == usual
    usual.unlink()
    old = survey / "a" / "assembled.dta"
    new = survey / "b" / "c" / "Assembled.dta"
    for path, stamp in ((old, 1_000_000), (new, 2_000_000)):
        path.parent.mkdir(parents=True)
        path.write_bytes(b"INVENTED")
        os.utime(path, (stamp, stamp))
    found = check.find_dataset(survey)
    assert found["usual_place"] is False and found["searched"] is True
    assert found["path"] == new and found["matches"] == 2
    old.unlink()
    new.unlink()
    found = check.find_dataset(survey)
    assert found["path"] is None and found["search_complete"] is True


def test_no_release_and_no_dataset_stop_with_exit_1(setup, tmp_path,
                                                    monkeypatch, capsys):
    bare = tmp_path / "BARE"
    bare.mkdir()
    assert check.main([str(bare)]) == 1
    assert "no assembled.dta" in capsys.readouterr().out
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "empty"))
    assert check.main([str(setup["survey"])]) == 1
    assert "no installed release" in capsys.readouterr().out
    assert not setup["temp"].exists()


# ---------------------------------------------------------------------------
# the limits and the temporary folder
# ---------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="the stop off Windows")
def test_a_stopped_call_keeps_its_steps_and_the_next_step_runs(
        setup, monkeypatch):
    monkeypatch.setenv("FAKE_MODE", "hang")
    steps = (("A sum, survey", "A", "survey", "sum"),
             ("copy", "copy", None, None))
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])],
                      call_limit=1.5, steps=steps)
    assert code == 0
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    call, copy = data["steps"]
    assert call["status"] == "stopped" and call["last_step"] == "started"
    assert call["note"] == "stopped at 1.5 s"
    assert [p["phase"] for p in call["phases"]] == ["started"]
    assert copy["status"] == "ok" and copy["bytes"] == 900
    worker, child = map(int, setup["pids"].read_text().split())
    assert gone(worker), "the worker still runs"
    assert gone(child), "the calculation child still runs"
    assert not setup["temp"].exists()


def test_the_total_limit_skips_every_later_step(setup):
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])],
                      total_limit=0)
    assert code == 0
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    assert len(data["steps"]) == len(check.STEPS)
    assert {s["status"] for s in data["steps"]} == {"skipped"}
    assert data["total_limit_hit"] is True


def test_a_failed_copy_skips_the_steps_on_the_copy(setup, monkeypatch):
    steps = (("copy", "copy", None, None),
             ("B sum, copy", "B", "copy", "sum"),
             ("C sum, copy", "C", "copy", "sum"),
             ("D read, copy", "read", "copy", None))
    monkeypatch.setattr(check, "run_worker", lambda *a, **k: {
        "events": [], "stopped": False, "seconds": 0.1, "exit": 1,
        "stderr_bytes": 10, "stderr_type": "PermissionError", "limit": 5})
    check.main([str(setup["survey"]), "--out", str(setup["out"])],
               steps=steps)
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    assert data["steps"][0]["status"] == "failed"
    assert data["steps"][0]["error_type"] == "PermissionError"
    assert [s["note"] for s in data["steps"][1:]] == ["no copy"] * 3


def test_a_leftover_folder_goes_at_the_start_and_the_folder_at_the_end(
        setup):
    setup["temp"].mkdir(parents=True)
    (setup["temp"] / "assembled.dta").write_bytes(b"INVENTED leftover")
    seen = {}

    def spy(*args, **kwargs):
        seen["leftover"] = (setup["temp"] / "assembled.dta").exists()
        seen["folder"] = setup["temp"].is_dir()
    original = check.run_steps
    check.run_steps = spy
    try:
        assert check.main([str(setup["survey"])]) == 0
    finally:
        check.run_steps = original
    assert seen == {"leftover": False, "folder": True}
    assert not setup["temp"].exists()


def test_the_folder_goes_also_after_an_exception(setup, monkeypatch,
                                                 capsys):
    def boom(*args, **kwargs):
        (setup["temp"] / "assembled.dta").write_bytes(b"INVENTED")
        raise RuntimeError("SECRET-FAULT")
    monkeypatch.setattr(check, "run_steps", boom)
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])])
    assert code == 1
    assert not setup["temp"].exists()
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    assert data["fault"] == "RuntimeError" and data["temp_deleted"] is True
    assert "SECRET" not in capsys.readouterr().out


def test_a_folder_that_cannot_be_deleted_gives_exit_1(setup, monkeypatch):
    monkeypatch.setattr(check, "delete_folder", lambda folder: False)
    assert check.main([str(setup["survey"])]) == 1


# ---------------------------------------------------------------------------
# a failed write of calc_check.json
# ---------------------------------------------------------------------------

def quick_worker(*args, **kwargs):
    """A worker that ends at once with no step line (INVENTED times)."""
    return {"events": [], "stopped": False, "seconds": 0.1, "exit": 0,
            "stderr_bytes": 0, "stderr_type": None, "limit": 5}


def test_one_failed_write_in_the_middle_does_not_stop_the_steps(
        setup, monkeypatch, capsys):
    monkeypatch.setattr(check, "run_worker", quick_worker)
    real = os.replace
    calls = []

    def replace(src, dst):
        calls.append(dst)
        if len(calls) == 4:
            raise PermissionError("denied")
        return real(src, dst)
    monkeypatch.setattr(os, "replace", replace)
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])])
    captured = capsys.readouterr()
    assert code == 0
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    assert [s["step"] for s in data["steps"]] == [s[0] for s in check.STEPS]
    assert data["json_write_failures"] == 1
    assert data["json_write_error"] == "PermissionError"
    assert data["exit"] == 0 and "fault" not in data
    assert captured.out.count("could not be written") == 1
    assert "The JSON is in" in captured.out
    assert "Traceback" not in captured.out + captured.err
    assert not (setup["out"] / "calc_check.json.tmp").exists()
    assert not setup["temp"].exists()


@pytest.mark.parametrize("fault", ["replace", "out_is_a_file"])
def test_every_write_fails_and_the_json_goes_to_the_console(
        setup, monkeypatch, capsys, fault):
    monkeypatch.setattr(check, "run_worker", quick_worker)
    monkeypatch.setattr(check, "WRITE_PAUSE_SECONDS", 0)
    out = setup["out"]
    if fault == "replace":
        def replace(src, dst):
            raise PermissionError("denied")
        monkeypatch.setattr(os, "replace", replace)
    else:
        out.write_text("INVENTED file in the place of the folder")
        out = out / "calc-check"
    code = check.main([str(setup["survey"]), "--out", str(out)])
    captured = capsys.readouterr()
    assert code == 0
    assert "Traceback" not in captured.out + captured.err
    assert "The JSON is in" not in captured.out
    assert "The console below shows the JSON." in captured.out
    printed = captured.out.split("calc_check.json:\n", 1)[1]
    data = json.loads(printed)
    assert len(data["steps"]) == len(check.STEPS) and data["exit"] == 0
    # One failed write after the start lines, one after each step, and
    # WRITE_TRIES at the end.
    assert data["json_write_failures"] == 1 + len(check.STEPS) + \
        check.WRITE_TRIES
    assert captured.out.count("could not be written (") == 1
    assert not setup["temp"].exists()


def test_the_empty_python_is_timed_also_when_calc_does_not_import(setup):
    tools = (setup["local"] / "GLD" / "releases" / "0.1.0-rc25-a1b2c3d4" /
             "code" / "Codes" / "tools")
    (tools / "calc.py").write_text("raise RuntimeError('SECRET-IMPORT')\n",
                                   encoding="utf-8")
    steps = (("starts", "starts", None, None),)
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])],
                      steps=steps)
    assert code == 0
    data = json.loads((setup["out"] / "calc_check.json").read_text())
    starts = data["steps"][0]
    assert starts["status"] == "failed"
    assert starts["error_type"] == "RuntimeError"
    kids = starts["empty_children"]
    assert set(kids) == {"executable", "base_executable"}
    for info in kids.values():
        assert info["env"] == "worker"
        assert len(info["seconds"]) == check.EMPTY_RUNS
        assert all(isinstance(x, float) for x in info["seconds"])
    assert "SECRET" not in json.dumps(data)


# ---------------------------------------------------------------------------
# the allowed output
# ---------------------------------------------------------------------------

def test_clean_event_keeps_only_the_allowed_keys():
    assert check.clean_event({"event": "result", "status": "ok",
                              "output": "x", "error": "y", "rows": 5}) == \
        {"event": "result", "status": "ok", "rows": 5}
    assert check.clean_event({"event": "result",
                              "status": "SECRET"}) == {"event": "result"}
    assert check.clean_event({"event": "phase", "phase": "SECRET",
                              "seconds": 1}) == {"event": "phase",
                                                 "seconds": 1}
    assert check.clean_event({"event": "secret", "value": 1}) is None
    assert check.clean_event({"event": "error",
                              "type": "Bad error text"}) == {"event": "error"}
    assert check.clean_event({"event": "result", "stack_place":
                              "pyreadstat/x.py, line 3 in read_dta"}) == \
        {"event": "result", "stack_place": "pyreadstat/x.py, line 3 in "
                                           "read_dta"}
    assert check.clean_event(["event"]) is None


def test_no_printed_value_reaches_the_console_or_the_json(setup, capsys):
    steps = (("A sum, survey", "A", "survey", "sum"),)
    code = check.main([str(setup["survey"]), "--out", str(setup["out"])],
                      steps=steps)
    assert code == 0
    console = capsys.readouterr().out
    text = (setup["out"] / "calc_check.json").read_text()
    data = json.loads(text)
    assert data["steps"][0]["status"] == "ok"
    assert data["steps"][0]["rows"] == 5
    assert "SECRET" not in console and "SECRET" not in text
    assert "1234.5678" not in console and "1234.5678" not in text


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
    monkeypatch.setattr(check, "windows", lambda: True)
    assert check.env_python(Path("R")) == Path("R/env/Scripts/python.exe")
    calls = []
    check.stop_tree(77, run=lambda argv, **k: calls.append(argv))
    assert calls == [["taskkill", "/T", "/F", "/PID", "77"]]
    flags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200)
    assert check.popen_options() == {"creationflags": flags}
    made = []

    def popen(argv, **kwargs):
        made.append(FakeProc(argv, **kwargs))
        return made[-1]
    run = check.run_worker("py.exe", {"kind": "copy"}, tmp_path, 5, 1,
                           popen=popen)
    assert run["stopped"] is False
    proc = made[0]
    assert proc.argv[:4] == ["py.exe", "-B", str(check.HERE), "--worker"]
    assert proc.kwargs["stdin"] == subprocess.DEVNULL
    assert proc.kwargs["creationflags"] == flags
    assert "start_new_session" not in proc.kwargs


def test_way_c_has_no_stdin_pipe_and_no_parent_watch(monkeypatch):
    monkeypatch.setattr(check, "windows", lambda: True)

    class Calc:
        READINESS = "R"
        CHILD_OUTPUT_CAP = 64_000
        CHILD_GRACE_SECONDS = 10
        CHILD = Path("tools/calc_child.py")
        STACK_DUMP_SECONDS = 60.0

        @staticmethod
        def _child_env():
            return {"PATH": "x"}
    spec = {"dataset": "d.dta", "columns": check.COLUMNS, "code": "c",
            "root": "S"}
    job = check.c_job(Calc, spec, Path("scratch"), 360.0)
    assert job["watch_parent"] is False
    assert job["child_limit"] == 370.0
    assert set(job) == {"dataset", "columns", "code", "scratch",
                        "read_roots", "mask", "masked", "root", "readiness",
                        "output_cap", "child_limit", "watch_parent"}
    argv = check.c_command(Calc, Path("job.json"))
    assert argv[1:] == ["-B", str(Calc.CHILD), "job.json", "0.0", "60.0"]
    kwargs = check.c_popen_kwargs(Calc, Path("scratch"))
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["stdout"] == kwargs["stderr"] == subprocess.PIPE
    assert kwargs["env"] == {"PATH": "x"} and kwargs["cwd"] == "scratch"
    assert "creationflags" in kwargs
