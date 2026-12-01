"""The survey-scribe-check mailbox command: the launch, the flags, the PDF
slot, the model folder and the conversion report.

Every PDF, folder and converter here is INVENTED. A fake module takes the
place of survey_scribe.sources.docling, so no test runs Docling, makes a
model call or opens a network connection.
"""
from __future__ import annotations

import subprocess
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import request_run
import survey_scribe_check as ssc
import watch_and_run as watcher


def fake_pdf(base: Path, name: str = "FAK_2020_questionnaire.pdf") -> Path:
    base.mkdir(parents=True, exist_ok=True)
    pdf = base / name
    pdf.write_bytes(b"%PDF-1.4 INVENTED")
    return pdf


def fake_docling(monkeypatch, converter) -> None:
    module = types.ModuleType("survey_scribe.sources.docling")
    module.DoclingConverter = lambda: converter
    monkeypatch.setitem(sys.modules, "survey_scribe.sources.docling", module)


# ---------------------------------------------------------------------------
# the watcher
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("kind", ["file", "folder"])
def test_the_watcher_launches_the_check_on_a_pdf_or_a_folder(tmp_path,
                                                            monkeypatch,
                                                            kind):
    pdf = fake_pdf(tmp_path / "FAK" / "2020")
    target = pdf if kind == "file" else tmp_path / "FAK"
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(watcher, "_copy_artifacts",
                        lambda *a, **k: pytest.fail("no artifact sweep"))
    seen = {}

    def run(command, **kwargs):
        seen.update(command=command, kwargs=kwargs)
        return subprocess.CompletedProcess(command, 0, "check", "")
    status = watcher.run_request({"id": "ss", "command": "survey-scribe-check",
                                  "survey": str(target), "args": []},
                                 runner=run)
    assert status["exit_code"] == 0
    command = seen["command"]
    assert Path(command[1]).name == "survey_scribe_check.py"
    assert command[2:] == [str(target)]
    assert seen["kwargs"]["stdin"] == subprocess.DEVNULL
    assert "survey-scribe-check" in request_run.COMMANDS
    assert "survey-scribe-check" in watcher.MAINTENANCE_COMMANDS
    assert watcher.ALLOWED_REQUEST_FLAGS["survey-scribe-check"] == frozenset()


@pytest.mark.parametrize("args", [["--out=C:/x"], ["--live"], ["install"]])
def test_the_watcher_refuses_every_flag(tmp_path, monkeypatch, args):
    pdf = fake_pdf(tmp_path)
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "bad", "command": "survey-scribe-check", "survey": str(pdf),
         "args": args},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert status["refused"] and status["exit_code"] is None


def test_other_commands_still_refuse_a_file(tmp_path, monkeypatch):
    pdf = fake_pdf(tmp_path)
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "rc", "command": "read-check", "survey": str(pdf), "args": []},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert "no folder" in status["refused"]


def test_a_missing_path_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(watcher, "RESULTS", tmp_path / "results")
    status = watcher.run_request(
        {"id": "no", "command": "survey-scribe-check",
         "survey": str(tmp_path / "none.pdf"), "args": []},
        runner=lambda *a, **k: pytest.fail("must not launch"))
    assert "no folder" in status["refused"]


# ---------------------------------------------------------------------------
# the PDF, the model folder and the time limit
# ---------------------------------------------------------------------------

def test_a_folder_gives_its_first_pdf_in_name_order(tmp_path):
    fake_pdf(tmp_path / "B", "a.pdf")
    first = fake_pdf(tmp_path / "A", "z.PDF")
    (tmp_path / "A" / "notes.txt").write_text("x", encoding="utf-8")
    assert ssc.find_pdf(tmp_path) == first
    assert ssc.find_pdf(tmp_path / "none") is None


def test_the_model_folder_rule(monkeypatch, tmp_path):
    monkeypatch.setenv("DOCLING_ARTIFACTS_PATH", str(tmp_path))
    assert ssc.models_folder() == tmp_path
    monkeypatch.delenv("DOCLING_ARTIFACTS_PATH")
    assert ssc.models_folder() == Path.home() / "survey-scribe-models"


def test_the_time_limit_fits_the_watcher(monkeypatch):
    monkeypatch.setenv("GLD_RUN_TIMEOUT_SECONDS", "7200")
    assert ssc.time_limit() == ssc.DEFAULT_SECONDS
    monkeypatch.setenv("GLD_RUN_TIMEOUT_SECONDS", "900")
    assert ssc.time_limit() == 900 - ssc.MARGIN_SECONDS
    monkeypatch.delenv("GLD_RUN_TIMEOUT_SECONDS")
    assert ssc.time_limit() == ssc.DEFAULT_SECONDS


def test_the_model_report_names_present_and_missing_files(tmp_path, capsys,
                                                         monkeypatch):
    monkeypatch.setattr(ssc, "ocr_zips", lambda: [("a.zip", 3), ("b.zip", 5)])
    (tmp_path / "a.zip").write_bytes(b"abc")
    (tmp_path / "a.pth").write_bytes(b"x")
    (tmp_path / "b.zip").write_bytes(b"ab")
    layout = tmp_path / ssc.DOCLING_FOLDERS[0] / "model_artifacts"
    layout.mkdir(parents=True)
    (layout / "model.safetensors").write_bytes(b"12345")
    (tmp_path / ssc.DOCLING_FOLDERS[1] / ".cache").mkdir(parents=True)
    (tmp_path / ssc.DOCLING_FOLDERS[1] / ".cache" / "x").write_bytes(b"1")
    assert ssc.print_models(tmp_path) is False
    out = capsys.readouterr().out
    assert "present: a.zip (3 bytes, expected 3)" in out
    assert "present: a.pth" in out
    assert "WRONG SIZE: b.zip (2 bytes, expected 5)" in out
    assert "MISSING: b.pth" in out
    assert f"present: {ssc.DOCLING_FOLDERS[0]}/ (1 files)" in out
    assert "model_artifacts/model.safetensors (5 bytes)" in out
    assert f"EMPTY: {ssc.DOCLING_FOLDERS[1]}/ (0 files)" in out


def test_a_missing_model_folder_is_reported(tmp_path, capsys):
    assert ssc.print_models(tmp_path / "none") is False
    assert "MISSING: the folder does not exist" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# the conversion and the exit code
# ---------------------------------------------------------------------------

@pytest.fixture
def quiet(tmp_path, monkeypatch):
    """No real torch import and no real model folder."""
    monkeypatch.setattr(ssc, "check_torch", lambda: True)
    monkeypatch.setenv("DOCLING_ARTIFACTS_PATH", str(tmp_path / "models"))


def test_a_failed_conversion_prints_the_traceback_and_exits_1(quiet, tmp_path,
                                                             monkeypatch,
                                                             capsys):
    pdf = fake_pdf(tmp_path)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    seen = {}

    def converter(path, folder):
        seen.update(path=path, folder=folder,
                    offline=ssc.os.environ.get("HF_HUB_OFFLINE"))
        raise OSError("INVENTED: [WinError 126] c10.dll could not be loaded")
    fake_docling(monkeypatch, converter)
    assert ssc.main([str(pdf)]) == 1
    out = capsys.readouterr().out
    assert seen == {"path": str(pdf), "folder": str(tmp_path / "models"),
                    "offline": "1"}
    assert "Traceback (most recent call last)" in out
    assert "c10.dll could not be loaded" in out
    assert "RESULT: the conversion does not work." in out
    assert f"executable: {sys.executable}" in out and "docling-core:" in out


def test_a_working_conversion_prints_counts_and_exits_0(quiet, tmp_path,
                                                       monkeypatch, capsys):
    pdf = fake_pdf(tmp_path / "FAK" / "2020")
    block = types.SimpleNamespace(table_rows=())
    table = types.SimpleNamespace(table_rows=(("a", "b"),))
    result = types.SimpleNamespace(
        page_count=4, blocks=(block, block, table),
        coverage=types.SimpleNamespace(failed_units=()))
    fake_docling(monkeypatch, lambda path, folder: result)
    assert ssc.main([str(tmp_path / "FAK")]) == 0
    out = capsys.readouterr().out
    assert f"PDF: {pdf}" in out
    assert "pages: 4" in out
    assert "blocks: 3 (1 tables)" in out
    assert "failed pages: none" in out
    assert "RESULT: the conversion works." in out


def test_a_conversion_over_the_limit_exits_1(quiet, tmp_path, monkeypatch, capsys):
    pdf = fake_pdf(tmp_path)
    gate = ssc.threading.Event()
    fake_docling(monkeypatch, lambda path, folder: gate.wait(5))
    monkeypatch.setattr(ssc, "time_limit", lambda: 0.2)
    assert ssc.main([str(pdf)]) == 1
    gate.set()
    assert "did not end in 0.2 s" in capsys.readouterr().out


def test_a_folder_with_no_pdf_exits_1(quiet, tmp_path, capsys):
    assert ssc.main([str(tmp_path)]) == 1
    assert "FAIL: no PDF at" in capsys.readouterr().out


def test_a_failed_torch_import_prints_its_traceback(monkeypatch, capsys):
    def broken(name, *a, **k):
        raise OSError("INVENTED: DLL load failed while importing _C")
    monkeypatch.setattr(ssc.importlib, "import_module", broken)
    assert ssc.check_torch() is False
    out = capsys.readouterr().out
    assert "FAIL: import torch failed:" in out
    assert "DLL load failed" in out
