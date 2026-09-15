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
def test_prep_keeps_alias_alive_until_pipeline_returns(tmp_path, monkeypatch, failure):
    survey = tmp_path / "IND_1999_EUS"
    survey.mkdir()
    alias = tmp_path / "short"
    active = []
    canonical = survey.resolve() / "Work" / prep.OUT_DIRNAME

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


@pytest.mark.parametrize("outside", [False, True])
def test_workbook_override_normalizes_parent_segments_before_alias_mapping(tmp_path, monkeypatch, outside):
    survey = tmp_path / "survey"
    durable = survey / "Work" / "harmonization-readiness"
    short = tmp_path / "short"
    if outside:
        override = durable / ".." / "older" / "book.xlsx"
        expected = durable.parent / "older" / "book.xlsx"
    else:
        override = durable / "varprofile" / "output" / "book.xlsx"
        expected = short / "varprofile" / "output" / "book.xlsx"
    proposals = {"variables": {("data.dta", "q1"): ("Question", "sure")}, "values": {}}
    planned = []

    def plan(workbook, loaded):
        assert loaded == proposals
        planned.append(workbook)
        return {"filled": [], "missing": []}

    labels = SimpleNamespace(
        load_proposals=lambda reports: proposals,
        find_workbooks=lambda *args: pytest.fail("an explicit workbook must not trigger discovery"),
        plan=plan,
    )
    monkeypatch.setitem(sys.modules, "workbook_labels", labels)

    prep.write_labels_to_workbook(
        survey, [(survey / "data.dta", short / "metadata")], override,
        short / "metadata", output_roots=(durable, short),
    )

    assert planned == [expected]
    assert ".." not in planned[0].parts
