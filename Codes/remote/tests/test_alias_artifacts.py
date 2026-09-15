"""Long reports remain retrievable after prep releases its drive alias."""
from contextlib import contextmanager
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import request_run
import watch_and_run as watcher


def test_artifact_copy_uses_fresh_mapping(tmp_path, monkeypatch):
    survey = tmp_path / "canonical"
    survey.mkdir()
    short = tmp_path / "short"
    report = short / "Work" / "reports" / "dataset" / "variable_completeness.json"
    report.parent.mkdir(parents=True)
    report.write_text('{"sentinel": true}')
    calls = []

    @contextmanager
    def mapping(root):
        assert root == survey
        calls.append("acquired")
        try:
            yield short
        finally:
            calls.append("released")

    monkeypatch.setattr(watcher, "short_output_path", mapping)
    out = tmp_path / "result"
    watcher._copy_artifacts(survey, out)
    assert calls == ["acquired", "released"]
    copied = out / "artifacts" / "reports" / "dataset" / report.name
    assert copied.read_text() == report.read_text()


def test_fixed_smoke_command_cannot_take_code_flags():
    command = "verify-folder-alias"
    assert command in request_run.COMMANDS
    assert command in watcher._launchers()
    assert command in watcher.NO_CHAT_EXEMPT
    assert command in watcher.NO_ARTIFACT_COPY
    assert not watcher.ALLOWED_REQUEST_FLAGS[command]
