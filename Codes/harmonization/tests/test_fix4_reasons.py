"""The fixes of the last check of the run screens (fix4, 2026-09-25).

Each test names the finding it proves. The reasons, the paths and the
numbers are invented, except where a test reads a file it wrote.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1] / "varprofile"))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import child_screen  # noqa: E402
import execution_context as ec  # noqa: E402
import execution_fixtures as ex  # noqa: E402
import fidelity  # noqa: E402
import progress  # noqa: E402
import revisions  # noqa: E402
import section_agent  # noqa: E402
import section_state  # noqa: E402
import variable_agent as va  # noqa: E402
import workbook_metadata  # noqa: E402

import test_variable_step as tvs  # noqa: E402


class StepCase(unittest.TestCase):
    """The survey of the variable step tests, with none of their tests."""

    setUp = tvs.TestVariableStep.setUp
    run_step = tvs.TestVariableStep.run_step

HAND = {"GLD_PILOT": "", "GLD_PLAIN": "1", "GLD_THEME": "", "GLD_TRY": "",
        "GLD_GLYPHS": "", "GLD_STOP_FILE": ""}
PILOT = {**HAND, "GLD_PILOT": "1", "GLD_TRY": "1"}


def env(values: dict[str, str]):
    return mock.patch.dict(os.environ, values)


# ---------------------------------------------------------------------------
# finding 1: a JSON input compares by its content
# ---------------------------------------------------------------------------


class TestTheContentOfAJsonInput(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def test_a_new_indent_keeps_the_fingerprint_and_a_new_value_does_not(self):
        path = self.root / "candidates-sur.json"
        path.write_text(json.dumps({"b": 1, "a": [1, 2]}), encoding="utf-8")
        saved = ec.file_fingerprint(path)
        self.assertIn("content_sha256", saved)
        path.write_text(json.dumps({"a": [1, 2], "b": 1}, indent=4),
                        encoding="utf-8")
        now = ec.file_fingerprint(path)
        self.assertNotEqual(saved["sha256"], now["sha256"])
        self.assertTrue(section_state.same_fingerprint(saved, now))
        self.assertTrue(ec.same_file(saved, path))
        path.write_text(json.dumps({"a": [1, 2], "b": 2}), encoding="utf-8")
        self.assertFalse(ec.same_file(saved, path))
        path.unlink()
        self.assertFalse(ec.same_file(saved, path))

    def test_a_binary_input_keeps_its_byte_hash(self):
        path = self.root / "assembled.dta"
        path.write_bytes(b"\x00\x01")
        saved = ec.file_fingerprint(path)
        self.assertNotIn("content_sha256", saved)
        self.assertTrue(ec.same_file(saved, path))
        path.write_bytes(b"\x00\x02")
        self.assertFalse(ec.same_file(saved, path))

    def test_an_old_record_with_no_content_hash_compares_its_bytes(self):
        path = self.root / "q.json"
        path.write_text('{"a": 1}', encoding="utf-8")
        old = {key: value for key, value in ec.file_fingerprint(path).items()
               if key != "content_sha256"}
        self.assertTrue(ec.same_file(old, path))
        path.write_text('{"a":1}', encoding="utf-8")
        self.assertFalse(ec.same_file(old, path))

    def test_the_card_record_accepts_a_resaved_source_list(self):
        survey, _, paths, _ = ex.write_survey(self.root)
        context = ec.load(survey)
        candidates = paths["cards_dir"].parent / "candidates-lab.json"
        candidates.parent.mkdir(parents=True, exist_ok=True)
        candidates.write_text(json.dumps({"section": "LAB", "entries": {}}),
                              encoding="utf-8")
        receipt = dict(context.receipt)
        receipt["candidates"] = {"path": str(candidates),
                                 **ec.file_fingerprint(candidates)}
        receipt.pop("input_revision")
        receipt["input_revision"] = revisions.fingerprint(receipt)
        self.assertTrue(ec.validate_receipt(receipt, survey))
        candidates.write_text(json.dumps({"entries": {}, "section": "LAB"},
                                         indent=2), encoding="utf-8")
        self.assertTrue(ec.validate_receipt(receipt, survey))
        candidates.write_text(json.dumps({"section": "LAB",
                                          "entries": {"wage": {}}}),
                              encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            ec.validate_receipt(receipt, survey)

    def test_a_section_receipt_accepts_a_resaved_input(self):
        survey = self.root / "GEO_2024_LFS"
        survey.mkdir()
        index = self.root / "index.json"
        index.write_text(json.dumps({"entries": [1, 2]}), encoding="utf-8")

        def receipt():
            return section_state.build_receipt(
                survey, "SUR", "candidates",
                {"question_index": {"main": section_state.file_fingerprint(
                    index)}})

        attempt = section_state.begin(survey, "SUR", "candidates", receipt())
        section_state.succeed(survey, "SUR", "candidates", attempt,
                              {"section": "SUR", "entries": {}})
        index.write_text(json.dumps({"entries": [1, 2]}, indent=3),
                         encoding="utf-8")
        self.assertIsNotNone(section_state.load_current(
            survey, "SUR", "candidates", input_receipt=receipt()))
        index.write_text(json.dumps({"entries": [1, 2, 3]}), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "stale for these inputs"):
            section_state.load_current(survey, "SUR", "candidates",
                                       input_receipt=receipt())


class TestAStaleCardDoesNotStopTheNextCard(StepCase):
    """Finding 1: approved cards whose source list changed are coded
    again. The coding of one stale card must not stop on another stale
    card, so the second run makes progress. The approved revision stays
    in the history."""

    def test_the_second_run_codes_the_stale_card(self):
        first = self.run_step()
        self.assertEqual("pending_review", first["status"], first)
        cards = self.paths["cards_dir"]
        wage = json.loads((cards / "wage.json").read_text())
        wage["review"] = {**wage["review"], "state": "approved",
                          "approved_by": "tester", "approved_at": "now"}
        revisions.save_current(wage, cards)
        approved = revisions.current_status(cards, "wage")["card_sha256"]
        # A second approved card that read the same source list.
        other = {"variable": "age", "section": "labor",
                 "logic": {"stata_block": "gen age = raw", "depends_on": []},
                 "review": {"state": "approved"},
                 "provenance": {"input_revision":
                                wage["provenance"]["input_revision"]}}
        revisions.succeed(cards, revisions.begin(cards, "age"), other)
        # The source list gets a new content: both cards are stale.
        held = json.loads(self.candidates.read_text())
        held["entries"]["wage"]["reason"] = "a new search"
        self.candidates.write_text(json.dumps(held))
        with self.assertRaisesRegex(ValueError, "evidence changed"):
            ec.validate_receipt(other["provenance"]["input_revision"],
                                self.survey)
        second = self.run_step()
        self.assertEqual("pending_review", second["status"], second)
        self.assertEqual(2, len(self.runners))
        # The approved revision is in the history.
        history = cards.parent / "revisions" / "wage"
        self.assertTrue(any(json.loads(path.read_text()).get("card_sha256")
                            == approved
                            for path in history.glob("*/attempt.json")))

    def test_a_resaved_source_list_keeps_the_card(self):
        first = self.run_step()
        self.assertEqual("pending_review", first["status"], first)
        receipt = first["card"]["provenance"]["input_revision"]
        held = json.loads(self.candidates.read_text())
        self.candidates.write_text(json.dumps(held, indent=4,
                                              sort_keys=True))
        self.assertTrue(ec.validate_receipt(receipt, self.survey))


# ---------------------------------------------------------------------------
# finding 4: plain reasons, and the stop file
# ---------------------------------------------------------------------------


CHANGED_OUTSIDE = ("the section-agent preflight refused: the current "
                   "candidates artifact changed outside section state")


class TestTheReasonLines(unittest.TestCase):
    def test_a_source_list_changed_outside_the_run_names_file_and_action(self):
        path = Path("S") / "Work" / "harmonization" / "candidates-sur.json"
        lines = child_screen.reason_lines(CHANGED_OUTSIDE,
                                          section_name="survey",
                                          candidates=path)
        where = os.path.join("Work", "harmonization")
        self.assertEqual([
            "The source list of survey changed outside the run.",
            ("dim", os.path.join(where, "candidates-sur.json")),
            "Nothing changed.",
            f"To search the survey sources again, move this file out of "
            f"{where}.",
            "Then run harmonization again. The new search is billable."],
            lines)

    def test_an_unknown_reason_keeps_the_check_name_off_the_screen(self):
        lines = child_screen.reason_lines(
            "the candidates preflight failed: an invented problem. Nothing "
            "was written.")
        self.assertEqual(["The step stopped with an error before it called "
                          "the model.",
                          ("dim", "The error: an invented problem.")], lines)

    def test_a_known_reason_gives_its_sentence(self):
        self.assertEqual(
            ["The PDF of a questionnaire changed after the run encoded it. "
             "Encode it again by hand with --replace-index."],
            child_screen.reason_lines(
                "the variable run could not finish: ValueError: the "
                "questionnaire index is stale or unversioned; re-encode with "
                "--replace-index"))

    def test_an_unreadable_survey_context_names_the_file_and_the_action(self):
        lines = child_screen.reason_lines(
            "the section-agent preflight refused: survey_context.json is "
            "not readable JSON")
        self.assertEqual(1, len(lines))
        # CHANGED (2026-09-25, fix4 round 2): the path uses the separator
        # of the machine now (a backslash on Windows).
        self.assertIn(os.path.join("Work", "harmonization",
                                   "survey_context.json"), lines[0])
        self.assertIn("the next run makes it again", lines[0])

    def test_the_gate_error_has_a_plain_sentence(self):
        self.assertEqual(
            ["The source list of survey or labor is not current yet."],
            child_screen.gate_lines(
                "the current candidates result is stale for these inputs"))
        self.assertEqual(["The check stopped with an error."],
                         child_screen.gate_lines("an invented error"))


class TestTheSourceSearchLines(unittest.TestCase):
    def result(self) -> dict:
        return {"status": "candidates_succeeded_gate_failed",
                "section_name": "survey", "seconds": 6, "calls": 1,
                "candidates": {"entries": {"weight": {}}},
                "gate_error": "the current candidates result is stale for "
                              "these inputs"}

    def test_inside_the_pilot_the_gate_line_is_plain(self):
        said: list[str] = []
        with env(PILOT):
            section_agent.candidate_result_lines(
                self.result(), child_screen.Screen(say=said.append),
                quiet=True)
        # CHANGED (2026-09-25, fix4 round 2): the child printed "The run
        # checks weight and lstatus after the last source search." once
        # per search. Now the pilot prints it one time in the run, so the
        # child prints only its result line.
        self.assertEqual(1, len(said), said)
        self.assertTrue(said[0].startswith("ok    survey sources:"), said)
        text = "\n".join(said)
        self.assertNotIn("candidates", text)
        self.assertNotIn("stale", text)

    def test_by_hand_the_gate_line_is_plain(self):
        said: list[str] = []
        with env(HAND):
            section_agent.candidate_result_lines(
                self.result(), child_screen.Screen(say=said.append),
                quiet=False)
        text = "\n".join(said)
        self.assertIn("The run saved the source list, but it could not "
                      "check weight and lstatus.", text)
        self.assertIn("The source list of survey or labor is not current "
                      "yet.", text)
        self.assertNotIn("candidates result", text)

    def blocked_workbook(self) -> workbook_metadata.WorkbookBlocked:
        return workbook_metadata.WorkbookBlocked(
            "workbook label metadata is blocked; resolve its reported "
            "issues",
            ["The label workbook geo_2024_lfs_raw_harmonizer_workbook.xlsx "
             "could not be read. It may be open in Excel.",
             "Close it, then run the same command again."])

    def test_a_blocked_workbook_prints_its_lines_and_records_them(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "GEO_2024_LFS"
            survey.mkdir()
            stop = Path(tmp) / "stop.json"
            out = io.StringIO()
            with env({**PILOT, "GLD_STOP_FILE": str(stop)}), \
                    mock.patch.object(section_agent, "_candidate_inputs",
                                      side_effect=self.blocked_workbook()), \
                    contextlib.redirect_stdout(out):
                result = section_agent.run_candidates_step(
                    survey, "SUR", gld_schema=Path(tmp), run_flag=True)
            self.assertEqual("failed", result["status"])
            self.assertTrue(result["stop_recorded"])
            self.assertEqual(self.blocked_workbook().lines,
                             progress.read_stop(stop))
            said: list[str] = []
            with env(HAND):
                section_agent.candidate_result_lines(
                    result, child_screen.Screen(say=said.append),
                    quiet=False)
        text = "\n".join(said)
        self.assertIn("It may be open in Excel.", text)
        self.assertIn("Close it, then run the same command again.", text)
        self.assertNotIn("preflight", text)
        self.assertNotIn("resolve its reported issues", text)


class TestTheVariableStepStop(StepCase):
    """Finding 4: the variable step maps a refusal to plain lines, and
    inside the pilot it writes them to the stop file."""

    def refuse(self, values: dict) -> tuple[dict, list[str]]:
        said: list[str] = []
        with env(values), \
                mock.patch.object(section_agent,
                                  "validate_generated_candidates",
                                  side_effect=ValueError(
                                      CHANGED_OUTSIDE.partition(": ")[2])), \
                contextlib.redirect_stdout(io.StringIO()):
            result = self.run_step()
            va.variable_result_lines(
                result, child_screen.Screen(say=said.append),
                quiet=values["GLD_PILOT"] == "1")
        return result, said

    def test_by_hand_the_step_prints_the_block_of_the_mock(self):
        result, said = self.refuse(HAND)
        self.assertEqual("blocked", result["status"])
        text = "\n".join(said)
        self.assertIn("The source list of labor changed outside the run.",
                      text)
        self.assertIn("The new search is billable.", text)
        self.assertNotIn("preflight", text)
        self.assertNotIn("section state", text)
        self.assertIsNone(revisions.current_status(self.paths["cards_dir"],
                                                   "wage"))

    def test_inside_the_pilot_the_step_writes_the_stop_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            stop = Path(tmp) / "stop.json"
            result, said = self.refuse({**PILOT, "GLD_STOP_FILE": str(stop)})
            lines = progress.read_stop(stop)
        self.assertTrue(result["stop_recorded"])
        self.assertEqual([], said)
        self.assertEqual("wage has no card. The step stopped before it "
                         "called the model.", lines[0])
        self.assertEqual("The source list of labor changed outside the run.",
                         lines[1])


# ---------------------------------------------------------------------------
# finding 6: the section name works in fidelity.py
# ---------------------------------------------------------------------------


class TestTheSectionOfTheStataCheck(unittest.TestCase):
    CARDS = [{"variable": "year", "section": "SUR"},
             {"variable": "age", "section": "DEM"}]

    def run_main(self, section: str) -> tuple[int | None, str, list]:
        seen: list[str] = []

        def fake_run(candidates, survey, *, section, confirm, say, on_stata):
            seen.append(section)
            return {"status": "succeeded", "verdicts": {"year": True},
                    "statistics": 1, "report": None}

        out = io.StringIO()
        code = 0
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "GEO_2024_LFS"
            cards = Path(tmp) / "cards"
            survey.mkdir()
            cards.mkdir()
            argv = ["fidelity.py", str(survey), "--section", section, "--yes"]
            with env(HAND), mock.patch.object(sys, "argv", argv), \
                    mock.patch.object(fidelity, "cards_folder",
                                      return_value=cards), \
                    mock.patch.object(fidelity, "load_cards",
                                      return_value=list(self.CARDS)), \
                    mock.patch.object(fidelity, "run_fidelity",
                                      side_effect=fake_run), \
                    contextlib.redirect_stdout(out):
                try:
                    fidelity.main()
                except SystemExit as exc:
                    code = exc.code
        return code, out.getvalue(), seen

    def test_the_code_and_the_name_check_the_same_cards(self):
        for given in ("SUR", "survey", "Survey"):
            with self.subTest(given=given):
                code, text, seen = self.run_main(given)
                self.assertIn(code, (0, None), text)
                self.assertEqual(["SUR"], seen)
                self.assertIn("Stata agrees on 1 of 1 survey cards", text)
                self.assertNotIn("has no card yet", text)

    def test_an_unknown_name_lists_the_sections(self):
        code, text, seen = self.run_main("surveys")
        self.assertEqual(1, code)
        self.assertEqual([], seen)
        self.assertIn("No section has the name surveys.", text)
        self.assertIn("The cards name these sections: DEM (demography), "
                      "SUR (survey).", text)

    def test_a_known_section_with_no_card_says_so(self):
        code, text, seen = self.run_main("labor")
        self.assertEqual(1, code)
        self.assertEqual([], seen)
        self.assertIn("labor has no card yet, so the Stata check has "
                      "nothing to check.", text)


# ---------------------------------------------------------------------------
# finding 7: the NUMBERS line rounds for the screen only
# ---------------------------------------------------------------------------


class TestTheNumbersLine(unittest.TestCase):
    def test_a_continuous_min_and_max_are_rounded_on_screen(self):
        parts = fx.age_parts()
        parts["variable"] = "weight"
        parts["numbers"]["engine"].update(min=10.593220710754395,
                                          max=3196.52587890625)
        card = card_mod.build_card(checker={"verdict": "ok", "flags": []},
                                   **parts)
        drawn = card_mod.render_card(card, {}, fx.AGE_PLACE)
        line = next(row for row in drawn.splitlines() if "NUMBERS" in row)
        self.assertIn("min 10.5932  max 3,196.5259", line)
        self.assertLessEqual(len(line), 100)
        # The card itself keeps the full numbers.
        self.assertEqual(3196.52587890625,
                         card["numbers"]["engine"]["max"])

    def test_whole_numbers_print_as_before(self):
        drawn = card_mod.render_card(fx.age_card(), {}, fx.AGE_PLACE)
        self.assertIn("min 0  max 98", drawn)


# ---------------------------------------------------------------------------
# fix4 round 2
# ---------------------------------------------------------------------------


class TestAFailedPreflightKeepsTheSavedList(unittest.TestCase):
    """Round 2, blocking defect: a source search that refuses in its
    preflight (a label workbook open in Excel) keeps the saved list as
    the current one and records the failed attempt in the history."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.survey = Path(self._tmp.name) / "GEO_2024_LFS"
        self.survey.mkdir()

    def blocked(self):
        return workbook_metadata.WorkbookBlocked(
            "workbook label metadata is blocked; resolve its reported "
            "issues", ["The label workbook x_harmonizer_workbook.xlsx could "
                       "not be read. It may be open in Excel.",
                       "Close it, then run the same command again."])

    def search(self):
        with env(HAND), \
                mock.patch.object(section_agent, "_candidate_inputs",
                                  side_effect=self.blocked()), \
                mock.patch.object(section_agent, "_missing_input_sentence",
                                  return_value=None), \
                contextlib.redirect_stdout(io.StringIO()):
            return section_agent.run_candidates_step(
                self.survey, "SUR", gld_schema=self.survey, run_flag=True)

    def test_a_saved_list_stays_current(self):
        receipt = section_state.build_receipt(self.survey, "SUR",
                                              "candidates", {})
        attempt = section_state.begin(self.survey, "SUR", "candidates",
                                      receipt)
        section_state.succeed(self.survey, "SUR", "candidates", attempt,
                              {"section": "SUR", "entries": {"weight": {}}})
        before = section_state.current_status(self.survey, "SUR",
                                              "candidates")
        result = self.search()
        self.assertEqual("failed", result["status"])
        self.assertEqual(before, section_state.current_status(
            self.survey, "SUR", "candidates"))
        self.assertEqual({"section": "SUR", "entries": {"weight": {}}},
                         section_state.load_current(self.survey, "SUR",
                                                    "candidates"))
        root = (self.survey / "Work" / "harmonization" / "section-revisions"
                / "sur" / "candidates")
        failed = [json.loads(path.read_text())
                  for path in root.glob("*/attempt.json")
                  if json.loads(path.read_text())["status"] == "failed"]
        self.assertEqual(1, len(failed))
        self.assertIn("workbook label metadata is blocked",
                      failed[0]["reason"])

    def test_with_no_saved_list_the_failure_is_the_current_record(self):
        self.search()
        status = section_state.current_status(self.survey, "SUR",
                                              "candidates")
        self.assertEqual("failed", status["status"])


class TestTheStopHeadOfTheVariableStep(StepCase):
    """Round 2, item 2: the stop of a variable step that keeps its
    current card names the step, not "has no card"."""

    def test_the_stop_file_names_the_kept_card(self):
        first = self.run_step()
        self.assertEqual("pending_review", first["status"], first)
        index = json.loads(self.paths["question_index"].read_text())
        Path(index["document"]).write_bytes(b"changed PDF")
        with tempfile.TemporaryDirectory() as tmp:
            stop = Path(tmp) / "stop.json"
            with env({**PILOT, "GLD_STOP_FILE": str(stop)}), \
                    contextlib.redirect_stdout(io.StringIO()):
                refused = self.run_step()
            lines = progress.read_stop(stop)
        self.assertEqual("blocked", refused["status"])
        self.assertEqual("The step of wage stopped before it called the "
                         "model. The saved card stays.", lines[0])


class TestEveryStopSentenceFits(unittest.TestCase):
    """Round 2, item 3: each stop sentence fits 99 columns after the
    indent of the child (4) and of the pilot (2). A long file name in a
    sentence breaks at a space, never inside the word."""

    def sentences(self) -> list[str]:
        long_name = "x" * 32
        held = [sentence for _, sentence in child_screen._INPUT_REASONS]
        held += [sentence for _, sentence in progress._REASONS]
        held += child_screen.source_list_lines(
            "demography", Path("Work") / "harmonization"
            / "candidates-dem.json")[::2]
        held += child_screen.gate_lines("stale for these inputs")
        held += [child_screen.stopped_head(long_name, True),
                 child_screen.stopped_head(long_name, False)]
        for issue in ("formula cells cannot supply label metadata",
                      "duplicate variable identity in workbook",
                      "explicit raw label workbook is missing",
                      "Workbook label metadata could not be read safely."):
            for locked in (False, True):
                held += workbook_metadata.blocked_lines({
                    "issues": [issue], "locked": locked,
                    "path": "/w/geo_2024_lfs_raw_with_a_long_stub_"
                            "harmonizer_workbook.xlsx"})
        return [str(sentence) for sentence in held]

    def test_each_sentence_fits_99_columns(self):
        self.assertGreater(len(self.sentences()), 40)
        for sentence in self.sentences():
            for indent in (2, 4):
                lines = child_screen.fit(sentence, indent)
                self.assertEqual(sentence.split(), " ".join(lines).split())
                for line in lines:
                    self.assertLessEqual(indent + len(line), 99,
                                         (indent, line))

    def test_a_short_sentence_stays_one_line(self):
        self.assertEqual(["Nothing changed."],
                         child_screen.fit("Nothing changed.", 4))

    def test_the_child_prints_the_fitted_lines(self):
        said: list[str] = []
        text = ("The PDF of a questionnaire changed after the run encoded "
                "it. Encode it again by hand with --replace-index.")
        child_screen.print_lines(child_screen.Screen(say=said.append),
                                 [text], 4)
        self.assertEqual(2, len(said))
        for line in said:
            self.assertLessEqual(len(line), 99)


class TestRoundThreeSentences(unittest.TestCase):
    """Round 3: a source list with no finished search gets a plain
    sentence with its action, and the facts of a free question fit 99
    columns."""

    def test_an_absent_search_names_the_section_and_the_action(self):
        lines = child_screen.reason_lines(
            "the section-agent preflight refused: the current candidates "
            "result for DEM is absent")
        self.assertEqual(["The source list of demography has no finished "
                          "search.",
                          "The next run of harmonization searches again "
                          "(billable)."], lines)
        self.assertNotIn("candidates result", " ".join(lines))

    def test_the_facts_of_the_stata_question_fit(self):
        said: list[str] = []
        with mock.patch.object(fidelity, "statistics_count",
                               return_value=114):
            facts = fidelity.panel_lines("GEO", "SUR", Path("/x"), "sha", [],
                                         [{"variable": "year"}] * 23)
        child_screen.Screen(say=said.append).question(facts[0], facts[1:])
        self.assertTrue(any("20 minutes" in line for line in said))
        for line in said:
            self.assertLessEqual(len(line) + 2, 99, line)


class TestThePathSeparator(unittest.TestCase):
    """Round 2, item 6: the paths in the stop sentences use the
    separator of the machine."""

    def test_the_prep_folder_words_use_the_separator(self):
        self.assertEqual(os.path.join("Work", "harmonization-prep",
                                      "varprofile", "output"),
                         workbook_metadata.PREP_FOLDER_WORDS)

    def test_the_survey_context_sentence_uses_the_separator(self):
        sentence = child_screen.input_sentence(
            "survey_context.json is not readable JSON")
        self.assertIn(os.path.join("Work", "harmonization",
                                   "survey_context.json"), sentence)


if __name__ == "__main__":
    unittest.main()
