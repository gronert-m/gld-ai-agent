"""Long reports remain retrievable after prep releases its drive alias."""
from contextlib import contextmanager
from pathlib import Path
import sys
from urllib.parse import quote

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
    summary = report.parent / "label-summary.md"
    summary.write_text("D01: full dataset and label details\n")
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
    assert (copied.parent / summary.name).read_text() == summary.read_text()


def test_fixed_smoke_command_cannot_take_code_flags():
    command = "verify-folder-alias"
    assert command in request_run.COMMANDS
    assert command in watcher._launchers()
    assert command in watcher.NO_CHAT_EXEMPT
    assert command in watcher.NO_ARTIFACT_COPY
    assert not watcher.ALLOWED_REQUEST_FLAGS[command]


def test_only_python_engine_logs_under_varprofile_logs_are_carried(tmp_path):
    survey = tmp_path / "survey"
    logs = survey / "Work" / "harmonization-readiness" / "varprofile" / "logs"
    logs.mkdir(parents=True)
    engine = logs / "IND_1999_EUS_python_engine.log"
    engine.write_text("FAILED: duplicate category identity\n")
    unrelated = survey / "Data" / "Original"
    unrelated.mkdir(parents=True)
    (unrelated / engine.name).write_text("unrelated log")
    (logs / "raw.dta").write_bytes(b"raw data must remain local")
    (logs / "review.xlsx").write_bytes(b"workbook must remain local")
    (logs / "arbitrary.log").write_text("not an allowed log")
    out = tmp_path / "result"
    watcher._copy_artifacts_from(survey, out)
    copied = list((out / "artifacts").rglob("*"))
    files = [path for path in copied if path.is_file()]
    assert files == [out / "artifacts" / "varprofile" / "logs" / engine.name]
    assert files[0].read_text() == engine.read_text()


def test_label_summary_links_follow_copied_reports_without_changing_survey(tmp_path):
    survey = tmp_path / "survey"
    metadata = survey / "MASTER_A_GLD" / "Work" / "harmonization-readiness" / "metadata"
    dataset = metadata / "variable_completeness" / "Stata" / "Block 5 (daily) % records"
    dataset.mkdir(parents=True)
    check = dataset / "variable_completeness.md"
    proposal = dataset / "document_label_proposals.md"
    check.write_text("check detail")
    proposal.write_text("proposal detail")
    summary = metadata / "label-summary.md"
    check_url = quote(check.relative_to(metadata).as_posix(), safe="/")
    proposal_url = quote(proposal.relative_to(metadata).as_posix(), safe="/")
    missing = "[missing](variable_completeness/Stata/missing/document_label_proposals.md)"
    external = "[external](https://example.org/variable_completeness.md)"
    content = f"[check]({check_url})\n[proposal]({proposal_url}#details)\n{missing}\n{external}\n"
    summary.write_text(content)
    out = tmp_path / "result"

    watcher._copy_artifacts_from(survey, out)

    copied_summary = out / "artifacts" / "harmonization-readiness" / "metadata" / summary.name
    copied_dataset = out / "artifacts" / "Stata" / dataset.name
    copied_content = copied_summary.read_text()
    stem = "../../Stata/" + quote(dataset.name, safe="/")
    assert f"[check]({stem}/variable_completeness.md)" in copied_content
    assert f"[proposal]({stem}/document_label_proposals.md#details)" in copied_content
    assert (copied_dataset / check.name).read_text() == "check detail"
    assert (copied_dataset / proposal.name).read_text() == "proposal detail"
    assert missing in copied_content
    assert external in copied_content
    assert summary.read_text() == content


def test_summary_links_to_uncopied_and_absolute_files_remain_untouched(tmp_path, monkeypatch):
    survey = tmp_path / "survey"
    metadata = survey / "Work" / "harmonization-readiness" / "metadata"
    dataset = metadata / "variable_completeness" / "person"
    dataset.mkdir(parents=True)
    report = dataset / "variable_completeness.md"
    report.write_text("unavailable during copy")
    summary = metadata / "label-summary.md"
    content = ("[uncopied](variable_completeness/person/variable_completeness.md)\n"
               f"[absolute]({report.as_posix()})\n"
               "[protocol relative](//example.org/report.md)\n"
               "[fragment](#details)\n")
    summary.write_text(content)
    copy = watcher.shutil.copy2

    def fail_one(source, destination):
        if source == report:
            raise PermissionError("test locked report")
        return copy(source, destination)

    monkeypatch.setattr(watcher.shutil, "copy2", fail_one)
    out = tmp_path / "result"
    watcher._copy_artifacts_from(survey, out)
    copied_summary = out / "artifacts" / "harmonization-readiness" / "metadata" / summary.name
    assert copied_summary.read_text() == content
    assert summary.read_text() == content


def test_relationship_reports_ride_back_but_assembled_data_stays_local(tmp_path):
    survey = tmp_path / "survey"
    work = survey / "MASTER_A_GLD" / "Work" / "harmonization-readiness"
    metadata = work / "metadata"
    assembly = work / "assembly"
    expected = [
        *(metadata / name for name in (
            "relationship-plan.json", "relationship-plan.md",
            "relationship-agent.json", "relationship-agent-journal.json",
            "assembled-applicability.json")),
        *(assembly / name for name in (
            "assembly-plan.json", "assembly-plan.md", "assembly-manifest.json")),
        *(metadata / "assembled-applicability" / output / name
          for output in ("men", "women")
          for name in ("variable_applicability.json", "variable_applicability.md",
                       "variable_completeness.json", "assembly_lineage.md")),
    ]
    for path in expected:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(path.relative_to(work).as_posix())
    raw = assembly / "datasets" / "001_people.dta"
    raw.parent.mkdir()
    raw.write_bytes(b"respondent data stays local")
    workbook = work / "assembled-variable-profile.xlsx"
    workbook.write_bytes(b"review workbook stays local")
    cache = metadata / "assembled-applicability" / "men" / "cache.json"
    cache.write_text("model cache stays local")
    out = tmp_path / "result"

    watcher._copy_artifacts_from(survey, out)

    actual = [p for p in (out / "artifacts").rglob("*") if p.is_file()]
    assert len(actual) == len(expected)
    for source in expected:
        target = out / "artifacts" / Path(*source.relative_to(survey).parts[-3:])
        assert target.read_text() == source.read_text()
    assert not any(p.suffix in {".dta", ".xlsx"} or p.name == "cache.json" for p in actual)
