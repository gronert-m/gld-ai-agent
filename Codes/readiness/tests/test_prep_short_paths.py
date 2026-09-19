"""Prep keeps canonical survey identity while outputs use an owned alias."""
from contextlib import contextmanager
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import run_harmonization_prep as prep
import stata_exec
from survey_tools import SurveyTools


@pytest.mark.parametrize("failure", [False, True])
def test_prep_keeps_alias_alive_until_pipeline_returns(tmp_path, monkeypatch, capsys, failure):
    survey = tmp_path / "IND_1999_EUS"
    survey.mkdir()
    alias = tmp_path / "short"
    active = []
    # CHANGED (2026-09-19, one folder for prep). The alias maps the prep
    # folder, Work/harmonization-prep, where it mapped
    # Work/harmonization-readiness.
    canonical = survey.resolve() / "Work" / prep.PREP_DIRNAME

    @contextmanager
    def mapping(root, *, enabled):
        assert root == canonical
        assert enabled
        active.append(True)
        try:
            yield alias
        finally:
            active.clear()

    def pipeline(args, real_survey, output, durable):
        assert active
        assert real_survey == survey.resolve()
        assert output == alias
        assert durable == canonical
        if failure:
            raise ValueError("step failed")
        return 7

    monkeypatch.setattr(prep, "ensure_dependencies", lambda **kw: None)
    monkeypatch.setattr(prep, "short_output_path", mapping)
    monkeypatch.setattr(prep, "_run_prep", pipeline)
    if failure:
        with pytest.raises(ValueError, match="step failed"):
            prep.main([str(survey), "--no-chat"])
    else:
        assert prep.main([str(survey), "--no-chat"]) == 7
    assert not active
    output = capsys.readouterr().out
    # CHANGED (2026-09-19). The sentence said "Files stay in the Work
    # folder shown below". It names the durable prep folder itself now,
    # as the owner asked: "Files stay in <durable Work/harmonization-prep
    # path>."
    assert ("Windows long-path protection is on. Files stay in "
            f"{canonical}.") in output
    assert str(alias) not in output


def test_alias_setup_failure_has_nonzero_exit(tmp_path, monkeypatch, capsys):
    @contextmanager
    def unavailable(*args, **kwargs):
        raise prep.ShortPathError("No unused drive letter")
        yield

    monkeypatch.setattr(prep, "ensure_dependencies", lambda **kw: None)
    monkeypatch.setattr(prep, "short_output_path", unavailable)
    monkeypatch.setattr(prep, "_run_prep", lambda *a: pytest.fail("must not start"))
    assert prep.main([str(tmp_path)]) == 1
    assert "No unused drive letter" in capsys.readouterr().err


def test_metadata_remains_in_harmonized_work_after_alias_closes(tmp_path, monkeypatch, capsys):
    survey = tmp_path / "IND_1999_EUS"
    harmonized = survey / "IND_1999_EUS_V01_M_V06_A_GLD"
    harmonized.mkdir(parents=True)
    # CHANGED (2026-09-19): the durable root is the prep folder.
    durable = harmonized / "Work" / prep.PREP_DIRNAME
    alias = tmp_path / "short"

    @contextmanager
    def mapping(root, *, enabled):
        assert root == durable
        root.mkdir(parents=True)
        try:
            alias.symlink_to(root, target_is_directory=True)
        except OSError:
            pytest.skip("directory symlinks unavailable")
        try:
            yield alias
        finally:
            alias.unlink()

    # CHANGED (2026-09-18, no workbook). The step that wrote through the
    # alias was build_the_profiles, run with --profiles-only. Both are
    # gone, so the dataset classification step writes the file now, and
    # the run skips the model steps. The assertions are the same.
    # CHANGED (2026-09-19): the classification step writes into the prep
    # folder itself, alias, where it wrote into alias / "metadata".
    def classify(survey_root, stata_dir, metadata_dir, backend, args):
        assert metadata_dir == alias
        (metadata_dir / "example.json").write_text('{"status": "built"}')
        prep.board_row("ok", "dataset classification", "built")

    monkeypatch.setattr(prep, "ensure_dependencies", lambda **kw: None)
    monkeypatch.setattr(prep, "short_output_path", mapping)
    monkeypatch.setattr(prep, "detect_model_backend", lambda: None)
    monkeypatch.setattr(prep, "classify_the_datasets", classify)
    monkeypatch.setattr(prep, "assemble_the_datasets", lambda *a: None)
    assert prep.main([str(harmonized), "--force", "--no-labels",
                      "--no-chat"]) == 0
    assert not alias.exists()
    assert (durable / "example.json").is_file()
    assert not (survey / "Work").exists()
    output = capsys.readouterr().out
    assert str(durable) in output
    assert str(alias) not in output


def test_guard_reads_alias_but_refuses_alias_outside_survey(tmp_path):
    survey = tmp_path / "survey"
    report = survey / "Work" / "reports"
    report.mkdir(parents=True)
    (report / "verify.do").write_text("describe\n")
    alias = tmp_path / "short"
    try:
        alias.symlink_to(report, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    code, reason = stata_exec._read_code(survey.resolve(), alias / "verify.do")
    assert code == "describe\n" and reason is None
    outside = tmp_path / "outside"
    outside.mkdir()
    code, reason = stata_exec._read_code(outside.resolve(), alias / "verify.do")
    assert code is None and "must sit under" in reason


def test_chat_preserves_report_alias_and_canonical_survey_guard(tmp_path):
    survey = tmp_path / "survey"
    reports = survey / "Work" / "reports"
    reports.mkdir(parents=True)
    alias = tmp_path / "short"
    try:
        alias.symlink_to(reports, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    tools = SurveyTools(survey, metadata_dir=alias)
    assert tools.metadata_dir == alias.absolute()
    assert tools.root == survey.resolve()
    with pytest.raises(PermissionError):
        tools._inside(str(tmp_path / "foreign"))


# Three tests stood here: test_workbook_override_normalizes_parent_segments_
# before_alias_mapping, test_workbook_choices_show_permanent_paths and
# test_profile_setup_error_shows_permanent_location. They tested the
# workbook label write and the profile build, both removed on 2026-09-18.


def test_completeness_error_in_saved_summary_uses_permanent_location(tmp_path, monkeypatch):
    survey = tmp_path / "survey"
    # CHANGED (2026-09-19, one folder for prep): the durable root is the
    # prep folder, and the summary sits in it, where it sat in metadata.
    durable = survey / "Work" / prep.PREP_DIRNAME
    durable.mkdir(parents=True)
    alias = tmp_path / "short"
    try:
        alias.symlink_to(durable, target_is_directory=True)
    except OSError:
        pytest.skip("directory symlinks unavailable")
    raw = survey / "Data" / "Stata"
    raw.mkdir(parents=True)
    (raw / "data.dta").touch()

    def denied(summary, target):
        raise PermissionError(13, "Access denied", str(target / "variable_completeness.json"))

    completeness = SimpleNamespace(
        check=lambda *args: {},
        output_dir_for=lambda dataset, survey, out_root, **kwargs: out_root,
        write_reports=denied,
    )
    monkeypatch.setitem(sys.modules, "completeness", completeness)
    monkeypatch.setitem(sys.modules, "propose_from_documents", SimpleNamespace())
    monkeypatch.setattr(prep, "detect_model_backend", lambda: None)
    monkeypatch.setattr(prep, "_find_stata_dir", lambda *args: raw)
    args = SimpleNamespace(force=True, labels_live=False, no_chat=True)
    assert prep._run_prep(args, survey, alias, durable) == 1
    alias.unlink()
    saved = (durable / "label-summary.md").read_text().replace("\\_", "_")
    assert "PermissionError" in saved
    assert str(durable) in saved
    assert str(alias) not in saved
