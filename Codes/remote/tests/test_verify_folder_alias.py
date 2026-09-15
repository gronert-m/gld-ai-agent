"""Exercise the fixed smoke command with local files and an injected Stata process."""
from contextlib import contextmanager
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import verify_folder_alias as smoke


@pytest.fixture
def fixture(tmp_path):
    survey = tmp_path / "IND_1999_EUS_long_parent"
    work = survey / "Work"
    work.mkdir(parents=True)
    unrelated = work / "existing-review.txt"
    unrelated.write_text("keep me")
    executable = tmp_path / "StataMP-64.exe"
    executable.touch()
    events = []
    alias_parent = tempfile.TemporaryDirectory(prefix="gld-a-")
    alias_path = Path(alias_parent.name) / "s"

    @contextmanager
    def alias_context(root, *, enabled):
        assert enabled is True and root.parent == work
        alias = alias_path
        alias.symlink_to(root, target_is_directory=True)
        events.append(("mapped", root, alias))
        try:
            yield alias
        finally:
            events.append(("unmapped", root, alias, list(alias.iterdir())))
            alias.unlink()

    def run(command, **kwargs):
        events.append(("run", command, kwargs))
        assert command == [str(executable), "/e", "do", str(alias_path / "check.do")]
        assert kwargs["cwd"] == str(alias_path)
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stderr"] == subprocess.STDOUT
        assert kwargs["timeout"] == 60
        assert kwargs["shell"] is False and kwargs["check"] is False
        program = Path(command[-1]).read_text()
        assert 'file write probe "' + smoke.TOKEN + '" _n' in program
        assert not re.search(r"^(use|import|shell|winexec)\b", program, re.M)
        output = Path(re.search(r'file open probe using "([^"]+)"', program)[1])
        assert smoke._chars(output) < 200
        assert smoke._chars(output.resolve()) > 260
        assert output.with_name("python-token.txt").read_text() == smoke.TOKEN + "\n"
        output.write_text(smoke.TOKEN + "\n")
        kwargs["stdout"].write(b"Stata started\n")
        return SimpleNamespace(returncode=0)

    def copy_artifacts(root, result):
        assert not alias_path.exists()
        events.append(("copy", root, result))
        with alias_context(root, enabled=True) as alias:
            for source in alias.rglob("variable_completeness.json"):
                rel = source.relative_to(alias)
                output = result / "artifacts" / Path(*rel.parts[-3:])
                output.parent.mkdir(parents=True)
                shutil.copy2(source, output)

    options = dict(os_name="nt", alias_context=alias_context,
                   stata_finder=lambda: (str(executable), ""), runner=run,
                   artifact_copier=copy_artifacts)
    try:
        yield survey, work, unrelated, events, options
    finally:
        alias_parent.cleanup()


def test_python_and_stata_tokens_verified_and_cleanup_precedes_unmap(fixture, capsys):
    survey, work, unrelated, events, options = fixture
    assert smoke.main([str(survey)], **options) == 0
    assert [event[0] for event in events] == ["mapped", "run", "unmapped", "copy", "mapped", "unmapped", "mapped", "unmapped"]
    assert events[-1][3] == []
    assert unrelated.read_text() == "keep me"
    assert list(work.iterdir()) == [unrelated]
    output = capsys.readouterr().out
    assert "Python write/read: verified" in output
    assert "Stata /e do write/read: verified" in output
    assert "Watcher artifact retrieval after alias removal: verified" in output
    assert "temporary alias were cleaned up" in output
    assert int(re.search(r"Canonical length: (\d+)", output)[1]) > 260
    assert int(re.search(r"Alias length: (\d+)", output)[1]) < 200
    assert events[1][2]["stdout"].closed


def test_real_watcher_copier_reopens_alias_after_initial_release(fixture, monkeypatch, capsys):
    import watch_and_run
    survey, work, unrelated, events, options = fixture
    aliases = options["alias_context"]
    original_copy = watch_and_run.shutil.copy2
    copied = []

    @contextmanager
    def fresh(root):
        assert events[-1][0] == "unmapped"
        with aliases(root, enabled=True) as alias:
            yield alias

    def copy(source, target, **kwargs):
        assert source.is_relative_to(events[-1][2])
        copied.append(source.name)
        return original_copy(source, target, **kwargs)

    monkeypatch.setattr(watch_and_run, "short_output_path", fresh)
    monkeypatch.setattr(watch_and_run.shutil, "copy2", copy)
    options.pop("artifact_copier")
    assert smoke.main([str(survey)], **options) == 0
    assert copied == ["variable_completeness.json"]
    assert sum(event[0] == "mapped" for event in events) == 3
    assert events[-1][3] == [] and list(work.iterdir()) == [unrelated]
    assert "artifact retrieval after alias removal: verified" in capsys.readouterr().out


@pytest.mark.parametrize("failure", ["missing", "wrong", "exception"])
def test_artifact_retrieval_failure_never_claims_overall_success(fixture, capsys, failure):
    survey, work, unrelated, events, options = fixture
    copier = options["artifact_copier"]
    def failed(root, result):
        if failure == "exception":
            raise OSError("copy failed")
        if failure == "wrong":
            copier(root, result)
            next(result.rglob("variable_completeness.json")).write_text("wrong")
    options["artifact_copier"] = failed
    assert smoke.main([str(survey)], **options) == 1
    assert list(work.iterdir()) == [unrelated]
    output = capsys.readouterr().out
    assert "Verified Python and Stata access" not in output
    assert "artifact retrieval after alias removal: verified" not in output


@pytest.mark.parametrize("behavior", ["nonzero", "missing", "wrong", "extra", "timeout", "launch_error"])
def test_failed_stata_never_claims_success_and_always_cleans(fixture, capsys, behavior):
    survey, work, unrelated, events, options = fixture
    def run(command, **kwargs):
        if behavior == "timeout":
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        if behavior == "launch_error":
            raise OSError("cannot launch Stata")
        if behavior in {"wrong", "extra", "nonzero"}:
            code = Path(command[-1]).read_text()
            path = Path(re.search(r'file open probe using "([^"]+)"', code)[1])
            path.write_text("wrong" if behavior == "wrong" else smoke.TOKEN +
                            ("\nextra\n" if behavior == "extra" else "\n"))
        return SimpleNamespace(returncode=3 if behavior == "nonzero" else 0)
    options["runner"] = run
    assert smoke.main([str(survey)], **options) == 1
    assert list(work.iterdir()) == [unrelated]
    assert [event[0] for event in events] == ["mapped", "unmapped", "mapped", "unmapped"]
    assert events[-1][3] == []
    output = capsys.readouterr().out
    assert "Stata /e do write/read: verified" not in output
    assert "Verified Python and Stata access" not in output
    if behavior == "timeout":
        assert "exceeded 60s" in output


def test_nonwindows_refuses_before_any_inspection_or_mapping(tmp_path, capsys):
    finder = mock.Mock()
    alias = mock.Mock()
    assert smoke.main([str(tmp_path / "missing")], os_name="posix",
                      stata_finder=finder, alias_context=alias) == 2
    finder.assert_not_called()
    alias.assert_not_called()
    assert "requires Windows" in capsys.readouterr().out


def test_existing_work_required_without_creating_it(tmp_path, capsys):
    survey = tmp_path / "survey"
    survey.mkdir()
    finder = mock.Mock()
    assert smoke.main([str(survey)], os_name="nt", stata_finder=finder) == 1
    assert list(survey.iterdir()) == []
    finder.assert_not_called()
    assert "no existing Work folder" in capsys.readouterr().out


def test_harmonized_work_selected_only_when_existing_and_inside_survey(tmp_path):
    survey = tmp_path / "survey"
    preferred = survey / "IND_1999_EUS_V01_M_V06_A_GLD" / "Work"
    preferred.mkdir(parents=True)
    (survey / "Work").mkdir()
    assert smoke._existing_work(survey) == preferred
    preferred.rmdir()
    assert smoke._existing_work(survey) == survey / "Work"
    external = tmp_path / "outside"
    external.mkdir()
    preferred.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="outside the survey"):
        smoke._existing_work(survey)
    assert list(external.iterdir()) == []


def test_missing_stata_does_not_create_scratch(fixture, capsys):
    survey, work, unrelated, events, options = fixture
    options["stata_finder"] = lambda: (None, "Stata is unavailable")
    assert smoke.main([str(survey)], **options) == 1
    assert list(work.iterdir()) == [unrelated] and events == []
    assert "Stata is unavailable" in capsys.readouterr().out


def test_alias_creation_failure_removes_only_empty_owned_scratch(fixture):
    survey, work, unrelated, events, options = fixture
    @contextmanager
    def unavailable(root, **kwargs):
        raise OSError("no free drive")
        yield root
    options["alias_context"] = unavailable
    assert smoke.main([str(survey)], **options) == 1
    assert list(work.iterdir()) == [unrelated]


def test_wrong_alias_cannot_delete_other_directory(fixture, tmp_path):
    survey, work, unrelated, events, options = fixture
    other = tmp_path / "other"
    other.mkdir()
    keep = other / "keep.txt"
    keep.write_text("untouched")
    @contextmanager
    def wrong(root, **kwargs):
        yield other
    options["alias_context"] = wrong
    assert smoke.main([str(survey)], **options) == 1
    assert keep.read_text() == "untouched" and list(work.iterdir()) == [unrelated]


def test_identity_mapping_cannot_falsely_prove_short_alias(fixture, capsys):
    survey, work, unrelated, events, options = fixture
    @contextmanager
    def identity(root, **kwargs):
        yield root
    options["alias_context"] = identity
    options["runner"] = mock.Mock()
    assert smoke.main([str(survey)], **options) == 1
    options["runner"].assert_not_called()
    assert list(work.iterdir()) == [unrelated]
    assert "did not shorten" in capsys.readouterr().out


def test_cleanup_failure_is_reported_as_failure(fixture, monkeypatch, capsys):
    survey, work, unrelated, events, options = fixture
    clean = smoke._clear_contents
    def fail_after_clean(alias):
        clean(alias)
        raise OSError("cleanup verification failed")
    monkeypatch.setattr(smoke, "_clear_contents", fail_after_clean)
    assert smoke.main([str(survey)], **options) == 1
    assert "cleanup verification failed" in capsys.readouterr().out
    remaining = [path for path in work.iterdir() if path != unrelated]
    assert len(remaining) == 1 and list(remaining[0].iterdir()) == []


@pytest.mark.parametrize("character", ['"', '`', '$', '\n', '\r'])
def test_stata_path_cannot_inject_code_or_macros(character):
    with pytest.raises(ValueError, match="unsafe"):
        smoke._stata_program(Path("Z:/") / ("bad" + character) / "token.txt")


def test_initial_scratch_stays_bounded_and_unique(tmp_path):
    first = smoke._new_scratch(tmp_path)
    second = smoke._new_scratch(tmp_path)
    try:
        assert first != second and first.parent == second.parent == tmp_path
        assert 120 <= smoke._chars(first) <= 240
    finally:
        first.rmdir()
        second.rmdir()
