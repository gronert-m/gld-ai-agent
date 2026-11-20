"""Tests of identical_files.py: identical files go to the Archive.

Each survey, file name, dataset, number and answer in this file is
INVENTED. The tests make small datasets with pandas and pyreadstat in a
temporary folder, and most of them run data-check of today on those files,
so the report has the form of a real run. No model is called.

Each rule has a test in both directions: the case that moves a file, and
the case that must keep each file where it is.
"""
from __future__ import annotations

import errno
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (CODES / "readiness", CODES / "datacheck"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import identical_files as idf  # noqa: E402

pd = pytest.importorskip("pandas")

SURVEY = "XXX_2024_LFS"  # INVENTED
RAW = "XXX_2024_LFS_V01_M"  # INVENTED


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def frame(rows: int = 40, shift: float = 0.0):
    """An INVENTED dataset: a household id, an age and a wage."""
    return pd.DataFrame({
        "hhid": list(range(1, rows + 1)),
        "age": [20 + index % 30 for index in range(rows)],
        "wage": [100.5 + index + shift for index in range(rows)],
    })


class Survey:
    """An INVENTED survey folder with Data/Original and Data/Stata."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.survey = root / SURVEY
        self.raw = self.survey / RAW
        self.original = self.raw / "Data" / "Original"
        self.stata = self.raw / "Data" / "Stata"
        self.original.mkdir(parents=True)
        self.stata.mkdir(parents=True)
        self.meta = root / "meta"

    def dta(self, name: str, *, folder: Path | None = None, **kwargs) -> Path:
        path = (folder or self.stata) / name
        frame(**kwargs).to_stata(path, write_index=False)
        return path

    def sav(self, name: str) -> Path:
        pyreadstat = pytest.importorskip("pyreadstat")
        path = self.original / name
        pyreadstat.write_sav(frame(), str(path))
        return path

    def copy(self, source: Path, name: str, folder: Path | None = None) -> Path:
        target = (folder or source.parent) / name
        shutil.copyfile(source, target)
        return target

    def check(self) -> dict:
        """data-check of today on the INVENTED survey."""
        import data_check  # noqa: PLC0415

        return data_check.run_data_check(self.survey, self.meta)

    def files(self) -> dict[str, str]:
        """Each file below Data with its sha256, by its path below Data."""
        data = self.raw / "Data"
        return {path.relative_to(data).as_posix(): sha(path)
                for path in sorted(data.rglob("*")) if path.is_file()}

    def log(self) -> list[dict]:
        path = self.meta / "data_log.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in
                path.read_text(encoding="utf-8").splitlines() if line.strip()]


class Script:
    """Typed answers for the questions. The end of the list is the end of
    input."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt.strip())
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def screen(answers: list[str] | None = None):
    lines: list[str] = []
    script = Script(answers or [])
    view = blocks.Blocks(child_screen.Screen(say=lines.append, width=100),
                         ask=script)
    return view, lines, script


def text_of(lines: list[str]) -> str:
    return " ".join(" ".join(lines).split())


@pytest.fixture()
def survey(tmp_path: Path) -> Survey:
    return Survey(tmp_path)


def run(survey: Survey, report: dict, **kwargs):
    view, lines, _ = screen()
    kwargs.setdefault("keyboard", True)
    outcome = idf.archive_identical(view, report, survey=survey.survey,
                                    metadata_dir=survey.meta, **kwargs)
    return outcome, lines


# ---------------------------------------------------------------------------
# the move of an identical file
# ---------------------------------------------------------------------------


def test_one_of_two_identical_files_moves_with_its_bytes(survey):
    keep = survey.dta("hh.dta")
    copy = survey.copy(keep, "hh_copy.dta")
    survey.sav("hh.sav")
    before = survey.files()
    digest = sha(copy)
    outcome, lines = run(survey, survey.check())

    target = survey.stata / "Archive" / "hh_copy.dta"
    assert target.is_file()
    assert not copy.exists()
    assert keep.is_file()
    assert sha(target) == digest
    # No file is gone: each file of before is there with the same bytes,
    # and only the new readme.txt is added.
    after = survey.files()
    moved = {("Stata/Archive/hh_copy.dta" if name == "Stata/hh_copy.dta"
              else name): value for name, value in before.items()}
    assert {name: after[name] for name in moved} == moved
    assert set(after) - set(moved) == {"Stata/Archive/readme.txt"}
    assert outcome.changed is True
    assert [m.target for m in outcome.moved] == [target]
    shown = text_of(lines)
    assert ("flag hh_copy.dta holds the same bytes as hh.dta. It is now in "
            "Data/Stata/Archive.") in shown
    assert ("hh.dta stays, because Data/Original holds a file with the same "
            "name.") in shown
    assert "The readme.txt in Data/Stata/Archive gives the reason." in shown
    assert outcome.items == [("data", "hh_copy.dta is in Data/Stata/Archive, "
                              "because hh.dta holds the same bytes. The "
                              "readme.txt there gives the reason.")]
    moves = [entry for entry in survey.log() if entry.get("kind") == "moved"]
    assert [(entry["from"], entry["to"]) for entry in moves] == [
        ("Data/Stata/hh_copy.dta", "Data/Stata/Archive/hh_copy.dta")]
    assert moves[0]["sha256"] == digest
    assert "actor" not in moves[0]


def test_data_check_after_the_move_has_no_group_of_identical_files(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    run(survey, survey.check())
    assert survey.check().get("duplicate_files") == []


def test_two_files_of_equal_size_with_other_bytes_stay(survey):
    first = survey.dta("hh.dta")
    second = survey.copy(first, "hh_copy.dta")
    raw = bytearray(second.read_bytes())
    raw[-1] ^= 0xFF
    second.write_bytes(bytes(raw))
    assert first.stat().st_size == second.stat().st_size
    before = survey.files()
    report = survey.check()
    assert report.get("duplicate_files") == []
    outcome, lines = run(survey, report)
    assert survey.files() == before
    assert outcome.moved == [] and outcome.flags == [] and not outcome.changed


def test_a_report_with_a_wrong_sha256_moves_nothing(survey):
    # The second sha256 stops a move when the report is wrong: the report
    # here says that two files of other bytes are identical.
    first = survey.dta("hh.dta")
    second = survey.dta("hh_copy.dta", shift=1.0)
    report = {
        "raw_folder": str(survey.raw), "original_dir": str(survey.original),
        "stata_dir": str(survey.stata), "names": [],
        "duplicate_files": [{
            "size_bytes": first.stat().st_size, "sha256": sha(first),
            "files": [{"name": p.name, "folder": "Stata", "path": str(p)}
                      for p in (first, second)]}]}
    before = survey.files()
    outcome, _ = run(survey, report)
    assert survey.files() == before
    assert outcome.moved == [] and not outcome.changed
    assert len(outcome.flags) == 1


def test_a_file_that_changes_after_data_check_stays(survey):
    keep = survey.dta("hh.dta")
    copy = survey.copy(keep, "hh_copy.dta")
    report = survey.check()
    raw = bytearray(copy.read_bytes())
    raw[-1] ^= 0xFF
    copy.write_bytes(bytes(raw))
    before = survey.files()
    outcome, lines = run(survey, report)
    assert survey.files() == before
    assert not (survey.stata / "Archive").exists()
    assert outcome.moved == [] and not outcome.changed
    assert outcome.flags == ["hh_copy.dta and hh.dta held the same bytes at "
                             "data-check. hh_copy.dta changed after it, so no "
                             "file moved."]
    failed = [entry for entry in survey.log()
              if entry.get("kind") == "not_moved"]
    assert len(failed) == 1 and "changed after data-check" in failed[0]["why"]


def test_a_kept_file_that_changes_after_data_check_also_stops_the_move(survey):
    keep = survey.dta("hh.dta")
    copy = survey.copy(keep, "hh_copy.dta")
    report = survey.check()
    raw = bytearray(keep.read_bytes())
    raw[-1] ^= 0xFF
    keep.write_bytes(bytes(raw))
    before = survey.files()
    outcome, _ = run(survey, report)
    assert survey.files() == before
    assert copy.is_file() and outcome.moved == []


# ---------------------------------------------------------------------------
# the cases and the rules of the keep rule
# ---------------------------------------------------------------------------


def test_case_two_files_in_data_stata(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    survey.sav("hh.sav")
    outcome, lines = run(survey, survey.check())
    assert [m.source.name for m in outcome.moved] == ["hh_copy.dta"]
    assert (survey.stata / "hh.dta").is_file()
    assert outcome.moved[0].rule == idf.RULE_PARTNER


def test_case_two_files_in_data_original(survey):
    keep = survey.sav("hh.sav")
    survey.copy(keep, "hh (1).sav")
    outcome, lines = run(survey, survey.check())
    assert [m.source.name for m in outcome.moved] == ["hh (1).sav"]
    assert (survey.original / "Archive" / "hh (1).sav").is_file()
    assert (survey.original / "hh.sav").is_file()
    assert "hh.sav stays, because its name is shorter." in text_of(lines)
    readme = (survey.original / "Archive" / "readme.txt").read_text("utf-8")
    assert "moved each file below from Data/Original into this folder" in readme


def test_case_one_name_in_both_folders_moves_nothing(survey):
    first = survey.dta("hh.dta", folder=survey.original)
    survey.copy(first, "hh.dta", folder=survey.stata)
    before = survey.files()
    outcome, lines = run(survey, survey.check())
    assert survey.files() == before
    assert outcome.moved == [] and outcome.flags == [] and outcome.items == []


def test_case_two_names_one_in_each_folder_moves_nothing_with_one_flag(survey):
    first = survey.dta("hh.dta", folder=survey.original)
    survey.copy(first, "household.dta", folder=survey.stata)
    before = survey.files()
    outcome, lines = run(survey, survey.check())
    assert survey.files() == before
    assert outcome.moved == []
    assert outcome.flags == ["hh.dta in Data/Original and household.dta in "
                             "Data/Stata hold the same bytes under two names. "
                             "Both files stay."]
    assert len(outcome.items) == 1


def test_rule_one_a_partner_wins_over_a_shorter_name():
    kept, rule, order = idf.keep_rule(["h.dta", "hh_main.dta"], ["hh_main.dta"])
    assert (kept, rule) == ("hh_main.dta", idf.RULE_PARTNER)
    assert order[-1] == "h.dta"


def test_rule_two_with_no_partner_the_shorter_name_stays():
    kept, rule, _ = idf.keep_rule(["hh_copy.dta", "hh.dta"])
    assert (kept, rule) == ("hh.dta", idf.RULE_SHORTER)


def test_rule_two_with_two_partners_the_shorter_partner_stays():
    kept, rule, _ = idf.keep_rule(["a.dta", "hh.dta", "hhold.dta"],
                                  ["hh.dta", "hhold.dta"])
    assert (kept, rule) == ("hh.dta", idf.RULE_SHORTER)


def test_rule_three_a_tie_goes_to_the_first_name_in_the_alphabet():
    kept, rule, _ = idf.keep_rule(["hb.dta", "ha.dta"])
    assert (kept, rule) == ("ha.dta", idf.RULE_ALPHABET)
    kept, rule, _ = idf.keep_rule(["hb.dta", "ha.dta"], ["ha.dta", "hb.dta"])
    assert (kept, rule) == ("ha.dta", idf.RULE_ALPHABET)


def test_rule_three_on_disk_names_the_rule_in_the_readme(survey):
    keep = survey.dta("hha.dta")
    survey.copy(keep, "hhb.dta")
    outcome, lines = run(survey, survey.check())
    assert [m.source.name for m in outcome.moved] == ["hhb.dta"]
    readme = (survey.stata / "Archive" / "readme.txt").read_text("utf-8")
    assert "hha.dta stays, because its name comes first in the alphabet." \
        in readme


def test_three_identical_files_in_one_folder_two_move(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    survey.copy(keep, "hh (1).dta")
    outcome, _ = run(survey, survey.check())
    assert sorted(m.source.name for m in outcome.moved) == [
        "hh (1).dta", "hh_copy.dta"]
    assert sorted(path.name for path in survey.stata.glob("*.dta")) == [
        "hh.dta"]
    readme = (survey.stata / "Archive" / "readme.txt").read_text("utf-8")
    assert readme.count("Why these files are in this folder") == 1
    assert readme.count("The person typed no yes for this move.") == 2


# ---------------------------------------------------------------------------
# a name clash and a failed rename
# ---------------------------------------------------------------------------


def test_a_name_clash_gives_a_numbered_name(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    archive = survey.stata / "Archive"
    archive.mkdir()
    old = survey.dta("hh_copy.dta", folder=archive, shift=5.0)
    old_bytes = old.read_bytes()
    outcome, lines = run(survey, survey.check())
    assert (archive / "hh_copy1.dta").is_file()
    assert old.read_bytes() == old_bytes
    assert [m.target.name for m in outcome.moved] == ["hh_copy1.dta"]
    assert "It is now in Data/Stata/Archive with the name hh_copy1.dta." \
        in text_of(lines)
    readme = (archive / "readme.txt").read_text("utf-8")
    assert ("The file hh_copy.dta is in this folder with the name "
            "hh_copy1.dta.") in readme
    assert "This folder already held a file with the name hh_copy.dta." \
        in readme


def test_a_rename_that_windows_refuses_changes_nothing(survey, monkeypatch):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    report = survey.check()
    before = survey.files()
    retry = idf._file_retry()
    monkeypatch.setattr(retry, "sleep", lambda _seconds: None)

    def refuse(source, target):
        raise PermissionError(errno.EACCES, "held", str(source))

    monkeypatch.setattr(retry.os, "rename", refuse)
    outcome, lines = run(survey, report)
    monkeypatch.undo()
    assert survey.files() == before
    assert not (survey.stata / "Archive").exists()
    assert outcome.moved == [] and not outcome.changed
    assert len(outcome.flags) == 1
    assert outcome.flags[0].startswith(
        "hh_copy.dta holds the same bytes as hh.dta. It was not moved: ")
    assert "another program is using hh_copy.dta" in outcome.flags[0]
    assert "Both files stay in Data/Stata." in text_of(lines)
    assert outcome.items == [("data", "hh.dta and hh_copy.dta in Data/Stata "
                              "hold the same bytes. hh_copy.dta was not moved: "
                              "another program is using it.")]
    failed = [entry for entry in survey.log()
              if entry.get("kind") == "not_moved"]
    assert len(failed) == 1


def test_a_rename_that_fails_for_another_reason_changes_nothing(
        survey, monkeypatch):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    archive = survey.stata / "Archive"
    archive.mkdir()
    report = survey.check()
    before = survey.files()
    retry = idf._file_retry()

    def too_long(source, target):
        raise OSError(errno.ENAMETOOLONG, "File name too long", str(target))

    monkeypatch.setattr(retry.os, "rename", too_long)
    outcome, _ = run(survey, report)
    monkeypatch.undo()
    assert survey.files() == before
    assert archive.is_dir() and list(archive.iterdir()) == []
    assert "the system refused the move (File name too long)" \
        in outcome.flags[0]


# ---------------------------------------------------------------------------
# the README
# ---------------------------------------------------------------------------


def test_a_readme_that_exists_keeps_each_old_byte(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    archive = survey.stata / "Archive"
    archive.mkdir()
    old = "Old note from 2025.\r\nSecond line é, with no line end".encode()
    (archive / "readme.txt").write_bytes(old)
    run(survey, survey.check())
    new = (archive / "readme.txt").read_bytes()
    assert new.startswith(old)
    added = new[len(old):].decode("utf-8")
    assert added.startswith("\n\n[")
    assert "Why these files are in this folder" not in added
    assert "The file hh_copy.dta is in this folder." in added
    assert new.endswith(b"the file.\n")


def test_a_readme_that_fails_gives_a_flag_and_the_move_stays(survey):
    keep = survey.dta("hh.dta")
    copy = survey.copy(keep, "hh_copy.dta")
    archive = survey.stata / "Archive"
    (archive / "readme.txt").mkdir(parents=True)
    outcome, lines = run(survey, survey.check())
    assert (archive / "hh_copy.dta").is_file() and not copy.exists()
    assert outcome.changed is True
    assert outcome.moved[0].readme_problem
    assert any(flag.startswith("The readme.txt in Data/Stata/Archive was not "
                               "written:") for flag in outcome.flags)
    assert outcome.items[0][1].endswith("The readme.txt there was not written.")
    kinds = [entry.get("kind") for entry in survey.log()]
    assert "moved" in kinds and "readme_not_written" in kinds


def test_the_readme_names_no_path_of_the_laptop(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    run(survey, survey.check())
    readme = (survey.stata / "Archive" / "readme.txt").read_text("utf-8")
    assert str(survey.root) not in readme
    assert f'The command was: harmonization-prep "{SURVEY}"' in readme
    assert f"The size of each file is {keep.stat().st_size:,} bytes." in readme
    assert f"The sha256 of each file is {sha(keep)}." in readme


# ---------------------------------------------------------------------------
# no keyboard, --force
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("kwargs, why", [
    ({"keyboard": False}, "No person is at the keyboard"),
    ({"keyboard": True, "force": True}, "You gave --force"),
])
def test_no_keyboard_or_force_moves_nothing_with_one_flag(survey, kwargs, why):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    report = survey.check()
    before = survey.files()
    outcome, lines = run(survey, report, **kwargs)
    assert survey.files() == before
    assert outcome.moved == [] and not outcome.changed
    assert outcome.flags == [f"hh_copy.dta holds the same bytes as hh.dta. "
                             f"{why}, so no file moved."]
    assert sum(1 for line in lines if line.strip().startswith("flag")) == 1
    assert len(outcome.items) == 1
    assert [e for e in survey.log() if e.get("kind") == "moved"] == []


def test_plan_counts_the_files_and_moves_nothing(survey):
    keep = survey.dta("hh.dta")
    survey.copy(keep, "hh_copy.dta")
    report = survey.check()
    before = survey.files()
    plan = idf.plan_identical(report)
    assert plan.count == 1
    assert survey.files() == before


# ---------------------------------------------------------------------------
# the question for a group of possible alternates
# ---------------------------------------------------------------------------


def alternates(survey: Survey) -> tuple[dict, Path, Path]:
    """Two INVENTED files of other bytes, and a report with their group in
    the form of data-check."""
    first = survey.dta("hh.dta")
    second = survey.dta("hh_v2.dta", shift=0.25)
    report = {
        "raw_folder": str(survey.raw), "original_dir": str(survey.original),
        "stata_dir": str(survey.stata), "names": [],
        "duplicate_files": [],
        "possible_variant_groups": [{
            "files": [{"name": p.name, "folder": "Stata", "path": str(p)}
                      for p in (first, second)],
            "pairs": [["hh.dta", "hh_v2.dta"]],
            "evidence": ["hh.dta and hh_v2.dta: the same 40 rows and 3 "
                         "columns."],
            "differences": [], "next_action": ""}]}
    return report, first, second


def ask(survey: Survey, report: dict, answers: list[str], given: list,
        **kwargs):
    view, lines, script = screen(answers)
    kwargs.setdefault("keyboard", True)
    outcome = idf.ask_alternates(view, report, given, survey=survey.survey,
                                 metadata_dir=survey.meta, **kwargs)
    return outcome, lines, script, view


def test_alternates_a_yes_moves_one_file(survey):
    report, first, second = alternates(survey)
    digest = sha(second)
    given: list = []
    outcome, lines, script, _ = ask(survey, report, ["yes"], given)
    target = survey.stata / "Archive" / "hh_v2.dta"
    assert target.is_file() and sha(target) == digest
    assert first.is_file() and not second.exists()
    assert script.prompts == [idf.MOVE_PROMPT]
    assert "Move hh_v2.dta to Data/Stata/Archive?" in text_of(lines)
    assert "ok moved to Data/Stata/Archive/hh_v2.dta" in text_of(lines)
    assert outcome.changed and outcome.flags == [] and outcome.items == []
    assert [(a.name, a.effect) for a in given] == [("hh_v2.dta", "yes")]
    moves = [e for e in survey.log() if e.get("kind") == "moved"]
    assert len(moves) == 1 and moves[0]["actor"] == "person"


def test_alternates_two_enters_keep_both_with_one_flag(survey):
    report, first, second = alternates(survey)
    before = survey.files()
    given: list = []
    outcome, lines, script, _ = ask(survey, report, ["", ""], given)
    assert survey.files() == before
    assert len(script.prompts) == 2
    shown = text_of(lines)
    assert shown.index("Move hh_v2.dta") < shown.index("Move hh.dta")
    assert outcome.flags == ["hh.dta and hh_v2.dta stay in Data/Stata. The "
                             "assembly can read one dataset two times."]
    assert sum(1 for line in lines if line.strip().startswith("flag")) == 1
    assert outcome.items == [("data", "hh.dta and hh_v2.dta in Data/Stata may "
                              "hold one dataset in two forms. Both files "
                              "stay.")]
    assert not outcome.changed


def test_alternates_back_at_the_next_question_undoes_the_move(survey):
    report, first, second = alternates(survey)
    digest = sha(second)
    given: list = []
    ask(survey, report, ["yes"], given)
    assert not second.exists()
    # The next question of the run gets "back". The runner gives the back
    # to undo_last, then asks the alternates question again.
    view, lines, _ = screen()
    assert idf.undo_last(view, given) is True
    assert second.is_file() and sha(second) == digest
    assert not (survey.stata / "Archive" / "hh_v2.dta").exists()
    assert "<- undone: hh_v2.dta is back in Data/Stata" in text_of(lines)
    assert given == []
    outcome, lines, script, _ = ask(survey, report, [""], given)
    assert "Move hh_v2.dta to Data/Stata/Archive?" in text_of(lines)
    back = [e for e in survey.log() if e.get("why") == "undone with back"]
    assert len(back) == 1


def test_alternates_back_inside_the_group_returns_to_the_question_before(
        survey):
    report, first, second = alternates(survey)
    given: list = []
    outcome, lines, script, _ = ask(survey, report, ["", "back", "yes"], given)
    assert len(script.prompts) == 3
    assert not second.exists() and first.is_file()
    assert [(a.name, a.effect) for a in given] == [("hh_v2.dta", "yes")]
    assert outcome.flags == []


def test_alternates_back_at_the_first_question_goes_to_the_caller(survey):
    report, first, second = alternates(survey)
    other = idf.Answer("convert", "income.csv", "no")
    given: list = [other]
    with pytest.raises(blocks.Back):
        ask(survey, report, ["back"], given)
    assert given == [other]
    assert first.is_file() and second.is_file()


@pytest.mark.parametrize("kwargs", [{"keyboard": False},
                                    {"keyboard": True, "force": True}])
def test_alternates_no_keyboard_or_force_ask_nothing(survey, kwargs):
    report, first, second = alternates(survey)
    before = survey.files()
    given: list = []
    outcome, lines, script, _ = ask(survey, report, ["yes"], given, **kwargs)
    assert script.prompts == []
    assert survey.files() == before
    assert len(outcome.flags) == 1 and len(outcome.items) == 1
    assert given == []


def test_alternates_a_yes_that_fails_moves_nothing(survey, monkeypatch):
    report, first, second = alternates(survey)
    before = survey.files()
    retry = idf._file_retry()
    monkeypatch.setattr(retry, "sleep", lambda _seconds: None)

    def refuse(source, target):
        raise PermissionError(errno.EACCES, "held", str(source))

    monkeypatch.setattr(retry.os, "rename", refuse)
    given: list = []
    outcome, lines, script, _ = ask(survey, report, ["yes", ""], given)
    monkeypatch.undo()
    assert survey.files() == before
    assert "FAIL hh_v2.dta was not moved:" in text_of(lines)
    assert [(a.name, a.effect) for a in given] == [
        ("hh_v2.dta", "failed"), ("hh.dta", "no")]
    assert not outcome.changed
