"""Tests for the chat's log reader, revoke_waiver, and the board tool.

read_run_log is read-only: it renders the survey's run log as
runlog.sentence lines, newest first, capped and filterable, and it never
changes a file. revoke_waiver is gated: it removes EVERY active waiver
entry for one target after a typed yes, logs waiver_revoked, and keeps
the read-fresh-at-write rule waive() keeps. The survey_board chat tool
calls the sibling survey_board module through a guarded lazy import, so
a machine without that module still gets a working chat.
"""
from __future__ import annotations

import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import runlog
import survey_tools as survey_tools_mod
from survey_tools import SurveyTools


def make_survey(tmp: Path) -> Path:
    survey = tmp / "SCN_2024_LFS_V01_M"
    (survey / "Data" / "Stata").mkdir(parents=True)
    (survey / "Doc").mkdir()
    (survey / "Data" / "Stata" / "a.csv").write_text("id,wage\n1,10\n")
    (survey / "Data" / "Stata" / "b.csv").write_text("id,wage\n1,20\n")
    (survey / "Data" / "a.csv").write_text("id,wage\n1,99\n")
    (survey / "Doc" / "note.txt").write_text("The 2024 round notes.")
    # Added 2026-10-15 (data waiver): the files of TestRevokeWaiver. A
    # waiver on a data file outside Data/Original is not done now.
    (survey / "Doc" / "Technical").mkdir()
    (survey / "Doc" / "a.csv").write_text("id,wage\n1,10\n")
    (survey / "Doc" / "b.csv").write_text("id,wage\n1,20\n")
    (survey / "Doc" / "Technical" / "a.csv").write_text("id,wage\n1,99\n")
    return survey


class LogAndRevokeCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        self.tools = SurveyTools(self.survey, metadata_dir=self.meta)
        self.waivers_path = self.meta / "waivers.json"

    def data_log(self) -> runlog.RunLog:
        return runlog.RunLog(self.meta, "data", "SCN_2024_LFS")

    def waive_yes(self, target: str, reason: str) -> str:
        out = self.tools.waive(target, reason, confirm=lambda _: "yes")
        self.assertIn("waiver recorded", out)
        return out

    def store_targets(self) -> list[str]:
        blob = json.loads(self.waivers_path.read_text())
        return [entry["target"] for entry in blob["waivers"]]

    def log_entries(self, which: str) -> list[dict]:
        return list(runlog.read_entries(self.meta / f"{which}_log.jsonl"))


class TestReadRunLog(LogAndRevokeCase):
    """The log reader: capped, newest first, filtered, read-only."""

    def test_default_cap_and_newest_first(self):
        log = self.data_log()
        for i in range(25):
            log.record("converted_dataset",
                       **{"from": f"file{i}.sav", "to": f"file{i}.dta"})
        out = self.tools.read_run_log("data")
        lines = out.splitlines()
        self.assertIn("data log: 25 entries, newest first, showing 20",
                      lines[0])
        self.assertEqual(21, len(lines))
        self.assertIn("file24.dta", lines[1])
        self.assertIn("file5.dta", lines[-1])

    def test_last_n_and_the_hard_maximum(self):
        log = self.data_log()
        for i in range(105):
            log.record("converted_dataset",
                       **{"from": f"f{i}.sav", "to": f"f{i}.dta"})
        three = self.tools.read_run_log("data", last_n=3)
        self.assertEqual(4, len(three.splitlines()))
        clamped = self.tools.read_run_log("data", last_n=500)
        self.assertEqual(101, len(clamped.splitlines()))

    def test_contains_filters_without_case(self):
        log = self.data_log()
        log.record("converted_dataset", **{"from": "x.sav", "to": "x.dta"})
        log.record("waived", actor="person via chat", file="a.csv",
                   why="reviewed and fine")
        out = self.tools.read_run_log("data", contains="WAIVED")
        lines = out.splitlines()
        self.assertIn("filtered by 'WAIVED'", lines[0])
        self.assertEqual(2, len(lines))
        self.assertIn("Waived a.csv: reviewed and fine.", lines[1])

    def test_gate_state_words_ride_through_untouched(self):
        self.data_log().record("run", check="Data check", files=3,
                               state="NOTHING DELIVERED")
        out = self.tools.read_run_log("data")
        self.assertIn("Data check run. 3 file(s). State NOTHING DELIVERED.",
                      out)

    def test_an_outcome_other_than_done_is_shown(self):
        self.data_log().record("not_converted", outcome="failed",
                               file="x.sav", why="the reader crashed")
        out = self.tools.read_run_log("data")
        self.assertIn("[failed]", out)

    def test_refusals_read_plainly(self):
        self.assertIn("give one of: data, doc",
                      self.tools.read_run_log("nope"))
        self.assertIn("has no entries yet", self.tools.read_run_log("doc"))
        bare = SurveyTools(self.survey)
        self.assertIn("no metadata folder", bare.read_run_log("data"))

    def test_a_filter_that_matches_nothing_says_so(self):
        self.data_log().record("converted_dataset",
                               **{"from": "x.sav", "to": "x.dta"})
        out = self.tools.read_run_log("data", contains="zzz")
        self.assertIn("nothing in the data log matches 'zzz'", out)

    def test_the_reader_writes_nothing(self):
        self.data_log().record("converted_dataset",
                               **{"from": "x.sav", "to": "x.dta"})
        before = sorted(p.name for p in self.meta.iterdir())
        self.tools.read_run_log("data")
        self.assertEqual(before, sorted(p.name for p in self.meta.iterdir()))


class TestRevokeWaiver(LogAndRevokeCase):
    """The gated revoke: every active entry for the target goes, the
    others stay, and the store is read again at write time."""

    # CHANGED (2026-10-15, data waiver): the tests of this class waived
    # three data files: a.csv and b.csv in Data/Stata, and a.csv directly in
    # Data. A waiver on a data file now applies only to a file in
    # Data/Original, and it moves the file to Data/Original/Archive. The
    # owner, 2026-10-15: "the waived data file is only in Original". The
    # revoke rules do not depend on the folder, so the tests waive files in
    # Doc: Doc/a.csv, Doc/b.csv and Doc/Technical/a.csv, and Doc/zzz.csv is
    # the target with no waiver. Every assertion stays. The decline of
    # test_a_decline_changes_nothing is now in the doc log, because the file
    # is in Doc. test_data_waiver.py tests the revoke of a data waiver.

    def test_removes_every_active_entry_and_keeps_others(self):
        # The store can hold duplicates for one file, and the readers
        # build {name: reason} dicts. One surviving duplicate would keep
        # the finding silenced, so the revoke must remove both.
        self.waive_yes("Doc/a.csv", "first reason")
        self.waive_yes("Doc/a.csv", "second reason")
        self.waive_yes("Doc/b.csv", "keep this one")
        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=lambda _: "yes")
        self.assertIn("2 recorded entries removed", out)
        self.assertIn("returns on the next run", out)
        self.assertEqual(["Doc/b.csv"], self.store_targets())

    def test_logs_waiver_revoked_and_renders_in_the_markdown(self):
        self.waive_yes("Doc/note.txt", "reused questionnaire")
        out = self.tools.revoke_waiver("Doc/note.txt",
                                       confirm=lambda _: "yes")
        self.assertIn("is revoked", out)
        entries = [e for e in self.log_entries("doc")
                   if e["kind"] == "waiver_revoked"]
        self.assertEqual(1, len(entries))
        entry = entries[0]
        self.assertEqual("Doc/note.txt", entry["file"])
        self.assertEqual("reused questionnaire", entry["why"])
        self.assertEqual("person via chat", entry["actor"])
        self.assertIn("revoked_on", entry)
        rendered = (self.meta / "doc_log.md").read_text(encoding="utf-8")
        self.assertIn("Revoked the waiver for note.txt", rendered)
        self.assertIn("reused questionnaire", rendered)

    def test_a_decline_changes_nothing(self):
        self.waive_yes("Doc/a.csv", "reviewed and fine")
        before = self.waivers_path.read_text()
        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=lambda _: "")
        self.assertIn("did not confirm", out)
        self.assertEqual(before, self.waivers_path.read_text())
        entries = self.log_entries("doc")
        self.assertEqual([], [e for e in entries
                              if e["kind"] == "waiver_revoked"])
        declines = [e for e in entries if e["kind"] == "consent"
                    and e.get("answer") == "no"]
        self.assertEqual(1, len(declines))
        self.assertEqual("revoke the waiver for Doc/a.csv",
                         declines[0]["question"])

    def test_the_original_reason_is_shown_before_the_yes(self):
        self.waive_yes("Doc/a.csv", "reviewed and fine")
        with mock.patch.object(survey_tools_mod.ui,
                               "confirm_panel") as panel:
            self.tools.revoke_waiver("Doc/a.csv",
                                     confirm=lambda _: "yes")
        shown = "\n".join(panel.call_args[0][1])
        self.assertIn("reviewed and fine", shown)
        self.assertIn("Doc/a.csv", shown)

    def test_the_doc_check_reader_no_longer_sees_the_waiver(self):
        # doc_check.load_waivers is the reader that silences findings on
        # the next run. After the revoke it must come back empty, which
        # is the mechanism that makes the finding return.
        doc_check = survey_tools_mod._load_doc_check()
        if doc_check is None:
            self.skipTest("docreview is not on this machine")
        self.waive_yes("Doc/note.txt", "reused questionnaire")
        doc_dir = self.survey / "Doc"
        self.assertEqual(
            {"note.txt": "reused questionnaire"},
            doc_check.load_waivers(self.waivers_path, doc_dir))
        self.tools.revoke_waiver("Doc/note.txt", confirm=lambda _: "yes")
        self.assertEqual({},
                         doc_check.load_waivers(self.waivers_path, doc_dir))

    def test_a_waiver_recorded_while_the_prompt_waits_survives(self):
        self.waive_yes("Doc/a.csv", "to be revoked")
        self.waive_yes("Doc/b.csv", "stays")

        def concurrent_writer_then_yes(prompt):
            blob = json.loads(self.waivers_path.read_text())
            blob["waivers"].append({
                "target": "Doc/note.txt",
                "sha256": "0" * 64,
                "reason": "recorded by the screen meanwhile",
                "recorded_via": "doc-check screen",
                "recorded_on": "2026-09-10 00:00 UTC",
            })
            self.waivers_path.write_text(json.dumps(blob, indent=2))
            return "yes"

        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=concurrent_writer_then_yes)
        self.assertIn("is revoked", out)
        self.assertEqual(["Doc/b.csv", "Doc/note.txt"],
                         self.store_targets())

    def test_a_store_corrupted_while_the_prompt_waits_refuses(self):
        self.waive_yes("Doc/a.csv", "seeded")
        corrupt = '{"waivers": [{"target": "Doc/a.csv"'

        def corrupter_then_yes(prompt):
            self.waivers_path.write_text(corrupt)
            return "yes"

        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=corrupter_then_yes)
        self.assertIn("refusing to write", out)
        self.assertEqual(corrupt, self.waivers_path.read_text())

    # CHANGED (2026-10-27, check audit): the test was
    # test_a_void_waiver_has_nothing_to_revoke. A waiver whose file changed
    # was void, so there was nothing to revoke. It still counts now, with a
    # flag (the owner's rule of 2026-10-17: a record follows its file), so
    # the person can revoke it. A waiver whose file is gone is still void
    # (test_a_gone_file_waiver_has_nothing_to_revoke).
    def test_a_waiver_of_a_changed_file_can_be_revoked(self):
        self.waive_yes("Doc/a.csv", "reviewed and fine")
        (self.survey / "Doc" / "a.csv").write_text(
            "id,wage\n1,10\n2,11\n")
        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=lambda _: "yes")
        self.assertIn("the waiver for Doc/a.csv is revoked", out)
        self.assertEqual([], self.store_targets())

    def test_a_gone_file_waiver_has_nothing_to_revoke(self):
        self.waive_yes("Doc/a.csv", "reviewed and fine")
        (self.survey / "Doc" / "a.csv").unlink()
        out = self.tools.revoke_waiver("Doc/a.csv",
                                       confirm=lambda _: "yes")
        self.assertIn("already void", out)
        self.assertIn("nothing to revoke", out)
        self.assertEqual(["Doc/a.csv"], self.store_targets())

    def test_an_unwaived_target_reads_plainly(self):
        self.waive_yes("Doc/b.csv", "seeded")
        out = self.tools.revoke_waiver("Doc/zzz.csv",
                                       confirm=lambda _: "yes")
        self.assertIn("no waiver is recorded", out)
        self.assertIn("Doc/b.csv", out)

    def test_a_bare_name_resolves_when_it_is_unambiguous(self):
        self.waive_yes("Doc/b.csv", "reviewed and fine")
        out = self.tools.revoke_waiver("b.csv", confirm=lambda _: "yes")
        self.assertIn("the waiver for Doc/b.csv is revoked", out)
        self.assertEqual([], self.store_targets())

    def test_a_bare_name_shared_by_two_targets_is_refused(self):
        self.waive_yes("Doc/a.csv", "one")
        self.waive_yes("Doc/Technical/a.csv", "two")
        out = self.tools.revoke_waiver("a.csv", confirm=lambda _: "yes")
        self.assertIn("share that name", out)
        self.assertEqual(["Doc/a.csv", "Doc/Technical/a.csv"],
                         self.store_targets())

    def test_no_metadata_folder_refuses(self):
        bare = SurveyTools(self.survey)
        self.assertIn("no metadata folder",
                      bare.revoke_waiver("Doc/a.csv",
                                         confirm=lambda _: "yes"))


class TestSurveyBoardTool(LogAndRevokeCase):
    """The chat-side board tool: a guarded lazy import of the sibling
    survey_board module, which is shipped separately."""

    def stub_module(self, build, render):
        module = types.ModuleType("survey_board")
        module.build_board = build
        module.render_board = render
        previous = sys.modules.get("survey_board")
        sys.modules["survey_board"] = module

        def restore():
            if previous is None:
                sys.modules.pop("survey_board", None)
            else:
                sys.modules["survey_board"] = previous

        self.addCleanup(restore)

    def test_the_tool_builds_and_renders_over_the_chat_root(self):
        seen = {}

        def build(paths):
            # The real build_board takes an iterable of paths.
            seen["paths"] = [Path(p) for p in paths]
            return [{"survey": "SCN_2024_LFS"}]

        self.stub_module(build, lambda board: f"board of {len(board)} row(s)")
        out = self.tools.survey_board()
        self.assertEqual("board of 1 row(s)", out)
        self.assertEqual([self.tools.root], seen["paths"])

    def test_an_absent_module_answers_plainly(self):
        with mock.patch.object(survey_tools_mod, "_load_survey_board",
                               return_value=None):
            out = self.tools.survey_board()
        self.assertIn("cannot be built", out)

    def test_a_board_error_does_not_crash_the_chat(self):
        def build(paths):
            raise RuntimeError("boom")

        self.stub_module(build, lambda board: "unused")
        out = self.tools.survey_board()
        self.assertIn("could not be built", out)
        self.assertIn("boom", out)


class TestChatWiring(unittest.TestCase):
    """The three tools reach the model: schemas offered, dispatch routed."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        tmp = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)
        self.survey = make_survey(tmp)
        self.meta = tmp / "metadata"
        self.meta.mkdir()
        import readiness_chat as rc

        # The pack mount is not under test here. An empty folder keeps
        # the packs out, the way the module constant is documented for.
        patcher = mock.patch.object(rc, "TOOLS_DIR", tmp / "no-tools")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tools, self.dispatch = rc.build_tools(
            self.meta, None, survey_root=self.survey)

    def test_the_tools_are_offered_to_the_model(self):
        names = {t["name"] for t in self.tools}
        self.assertIn("read_run_log", names)
        self.assertIn("revoke_waiver", names)
        self.assertIn("survey_board", names)

    def test_read_run_log_dispatches(self):
        runlog.RunLog(self.meta, "data", "SCN_2024_LFS").record(
            "run", check="Data check", files=2, state="OK")
        out = self.dispatch("read_run_log", {"which": "data", "last_n": 5})
        self.assertIn("Data check run. 2 file(s). State OK.", out)

    def test_revoke_waiver_dispatches_and_refuses_before_any_prompt(self):
        out = self.dispatch("revoke_waiver",
                            {"target": "Data/Stata/zzz.csv"})
        self.assertIn("no waiver is recorded", out)

    def test_survey_board_dispatches(self):
        module = types.ModuleType("survey_board")
        module.build_board = lambda paths: []
        module.render_board = lambda board: "an empty board"
        previous = sys.modules.get("survey_board")
        sys.modules["survey_board"] = module
        try:
            self.assertEqual("an empty board",
                             self.dispatch("survey_board", {}))
        finally:
            if previous is None:
                sys.modules.pop("survey_board", None)
            else:
                sys.modules["survey_board"] = previous


if __name__ == "__main__":
    unittest.main()
