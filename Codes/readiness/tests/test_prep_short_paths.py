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

# The modules that the tests of this file replace with a SimpleNamespace.
STUBBED = ("workbook_labels", "build_profiles", "completeness",
           "propose_from_documents")
# The Codes folder of the repository. Only its modules are removed again.
CODES = Path(__file__).resolve().parents[2]


def _from_the_repository(module) -> bool:
    """True for a module whose file is in the Codes folder."""
    path = getattr(module, "__file__", None)
    if not path:
        return False
    try:
        return Path(path).resolve().is_relative_to(CODES)
    except (OSError, TypeError, ValueError):
        return False


@pytest.fixture(autouse=True)
def _restore_the_module_table():
    """Put the modules of the repository back as they were before each test.

    The tests below put SimpleNamespace stubs into sys.modules.
    monkeypatch restores the stubbed names, but a module of the repository
    that a test imports for the first time can bind a stub:
    workbook_metadata and reviewed_labels did, with ``import
    workbook_labels``. That module then stayed in sys.modules with the
    stub, and 19 later prep tests of the same process failed.

    After each test, this fixture removes each module of the Codes folder
    that the test imported first, and each stub that is left. It puts back
    each module that the test replaced. A package from outside the
    repository stays loaded: some of them (rpds, under jsonschema) cannot
    load two times in one process. The fixture never clears the table.
    """
    before = dict(sys.modules)
    yield
    for name, module in list(sys.modules.items()):
        if name not in before and (isinstance(module, SimpleNamespace)
                                   or _from_the_repository(module)):
            sys.modules.pop(name, None)
    for name, module in before.items():
        if sys.modules.get(name) is not module:
            sys.modules[name] = module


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

    # RESTORED (2026-09-19, the profile is back). The step that writes
    # through the alias is build_the_profiles again, run with
    # --profiles-only, as before commit ac23170. It writes into the prep
    # folder itself, alias, where it wrote into alias / "metadata".
    def build(survey_root, output, permanent, **kwargs):
        assert output == alias and permanent == durable
        (output / "example.json").write_text('{"status": "built"}')
        prep.board_row("ok", "variable and categories profile", "built")

    monkeypatch.setattr(prep, "ensure_dependencies", lambda **kw: None)
    monkeypatch.setattr(prep, "short_output_path", mapping)
    monkeypatch.setattr(prep, "build_the_profiles", build)
    assert prep.main([str(harmonized), "--profiles-only", "--no-chat"]) == 0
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


# RESTORED (2026-09-19, the profile is back): the three tests of the
# workbook label write and the profile build, from before commit ac23170.
# The durable root is the prep folder, Work/harmonization-prep, where it
# was Work/harmonization-readiness. Prep finds its workbook in its own
# folder now (prep.workbooks_in), so the second test patches that, with
# the workbooks in the alias spelling the search returns.
@pytest.mark.parametrize("outside", [False, True])
def test_workbook_override_normalizes_parent_segments_before_alias_mapping(tmp_path, monkeypatch, outside):
    survey = tmp_path / "survey"
    durable = survey / "Work" / prep.PREP_DIRNAME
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
    monkeypatch.setattr(prep, "workbooks_in",
                        lambda *args: pytest.fail("an explicit workbook must not trigger discovery"))

    prep.write_labels_to_workbook(
        survey, [(survey / "data.dta", short / "metadata")], override,
        short / "metadata", output_roots=(durable, short),
    )

    assert planned == [expected]
    assert ".." not in planned[0].parts


def test_workbook_choices_show_permanent_paths(tmp_path, monkeypatch, capsys):
    survey = tmp_path / "survey"
    durable = survey / "Work" / prep.PREP_DIRNAME
    short = tmp_path / "short"
    books = [short / "first_harmonizer_workbook.xlsx",
             short / "second_harmonizer_workbook.xlsx"]
    labels = SimpleNamespace(
        WORKBOOK_GLOB="*_harmonizer_workbook.xlsx",
        load_proposals=lambda reports: {
            "variables": {("data.dta", "q1"): ("Question", "sure")}, "values": {}},
        plan=lambda *args: pytest.fail("ambiguous workbooks must not be changed"),
    )
    monkeypatch.setitem(sys.modules, "workbook_labels", labels)
    monkeypatch.setattr(prep, "workbooks_in", lambda *args: books)
    prep.write_labels_to_workbook(
        survey, [(survey / "data.dta", short / "metadata")], None,
        short, output_roots=(durable, short),
    )
    output = capsys.readouterr().out
    assert "2 harmonizer workbooks found" in output
    assert all(str(durable / book.name) in output for book in books)
    assert str(short) not in output


def test_profile_setup_error_shows_permanent_location(tmp_path, monkeypatch, capsys):
    durable = tmp_path / "survey" / "Work" / prep.PREP_DIRNAME
    short = tmp_path / "short"

    def failed_build(*args, **kwargs):
        raise PermissionError(13, "Access denied", str(short / "varprofile" / "config.do"))

    monkeypatch.setitem(sys.modules, "build_profiles", SimpleNamespace(build=failed_build))
    prep._PREP_BOARD.clear()
    prep.build_the_profiles(tmp_path / "survey", short, durable)
    output = capsys.readouterr().out
    assert str(durable / "varprofile" / "config.do") in output
    assert str(short) not in output
    assert prep._PREP_BOARD[-1][0] == "FAIL"
    assert str(short) not in prep._PREP_BOARD[-1][2]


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
    monkeypatch.setattr(prep, "build_the_profiles", lambda *args, **kwargs: None)
    monkeypatch.setattr(prep, "_find_stata_dir", lambda *args: raw)
    # CHANGED (2026-09-19, the question): profile_live=True answers the
    # question before the profile. The label check runs only after a yes.
    # build_the_profiles is replaced again, as it was before ac23170.
    args = SimpleNamespace(force=True, labels_live=False, no_chat=True,
                           profile_live=True)
    assert prep._run_prep(args, survey, alias, durable) == 1
    alias.unlink()
    saved = (durable / "label-summary.md").read_text().replace("\\_", "_")
    assert "PermissionError" in saved
    assert str(durable) in saved
    assert str(alias) not in saved


def test_no_stub_outlives_the_tests_of_this_file():
    """The last test of the file: no loaded module holds a stub.

    The tests above put stubs into sys.modules. Without the fixture
    _restore_the_module_table, workbook_metadata and reviewed_labels kept
    the stub of workbook_labels here, and 19 later prep tests failed.
    """
    from types import ModuleType  # noqa: PLC0415

    held = []
    for name, module in list(sys.modules.items()):
        if isinstance(module, SimpleNamespace):
            held.append(name)
            continue
        if not isinstance(module, ModuleType):
            continue
        for attribute in STUBBED:
            if isinstance(vars(module).get(attribute), SimpleNamespace):
                held.append(f"{name}.{attribute}")
    assert held == []
