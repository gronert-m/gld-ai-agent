#!/usr/bin/env python3
"""Tests for the keyword copies_stop of readiness_rule.decide_readiness.

A group of copies is one of three things. It is a group of identical files,
a group of possible alternate representations of one dataset, or the held
counts of the courtesy check. With copies_stop=True, the default, the group
stops prep (needs_human). With copies_stop=False, the same group is a flag
with the same words, and the verdict can be ready. A missing .dta stops prep
with both values. The readiness chat gives False. The closing of
harmonization-readiness keeps the default.

Each test shows both directions. The keyword changes only the stop.
Everything else that the rule says stays the same.

The tests call no model, no network, no Stata and no data-check run. The
run records are written by hand, in the shape that the checks write. The
rule reads the names of the .dta files and no content, so a placeholder file
stands for a .dta. The survey ZZZ_2025_LFS, its file names and its counts
are INVENTED.
"""
from __future__ import annotations

import ast
import contextlib
import inspect
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
READINESS = HERE.parent
if str(READINESS) not in sys.path:
    sys.path.insert(0, str(READINESS))

import readiness_rule  # noqa: E402
import runlog  # noqa: E402
from survey_tools import SurveyTools  # noqa: E402

SID = "ZZZ_2025_LFS"
# The words of each count, as the rule says them. The tests keep them
# literal, so a change of the words shows as a failed test.
DUPLICATE = "1 duplicate file group(s) in the data folders"
VARIANT = ("1 group(s) of possible alternate representations of one "
           "dataset in Data/Stata")
# This flag is the kind that data-check writes on its run entry. The text
# is INVENTED.
OWN_FLAG = "notes.csv: no reader opens it as a table, so it is not converted."


def review(detail: str) -> str:
    """Return the sentence of a data record of REVIEW with this detail."""
    return f"data-check's last recorded run was REVIEW, not clean ({detail})"


class Survey:
    """This class makes one invented survey with a master folder and a
    metadata folder."""

    def __init__(self, base: Path, *, dta: bool = True) -> None:
        self.survey = base / SID
        master = self.survey / f"{SID}_V01_M"
        self.stata = master / "Data" / "Stata"
        self.stata.mkdir(parents=True)
        (master / "Data" / "Original").mkdir()
        self.doc = master / "Doc"
        (self.doc / "Questionnaires").mkdir(parents=True)
        (self.doc / "Technical").mkdir()
        if dta:
            (self.stata / "hh.dta").write_bytes(b"invented placeholder")
        self.meta = (self.survey / f"{SID}_V01_A_GLD" / "Work"
                     / "harmonization-readiness" / "metadata")
        self.meta.mkdir(parents=True)
        self.docs = self.meta.parent / "docreview"
        self.docs.mkdir()
        # A clean doc record, so the doc check adds no flag of its own.
        runlog.RunLog(self.meta, "doc", SID).record(
            "run", check="Doc check", state="PROCEED", why=[], unfiled=0,
            waived_files=[])

    def data_record(self, state: str, stops: dict | None = None, *,
                    can_begin: bool = True,
                    flags: list[str] | None = None) -> None:
        """Write one data-check run entry by hand."""
        details: dict = {"state": state, "stops": stops or {},
                         "can_begin": can_begin}
        if flags:
            details["flags"] = flags
        runlog.RunLog(self.meta, "data", SID).record(
            "run", check="Data check", **details)

    def decide(self, **options) -> readiness_rule.Readiness:
        return readiness_rule.decide_readiness(self.meta, self.survey,
                                               **options)

    def tools(self) -> SurveyTools:
        return SurveyTools(self.survey, metadata_dir=self.meta,
                           docs_dir=self.docs, doc_dir=self.doc)

    def assess(self) -> dict:
        """Return the answer of the chat tool."""
        with contextlib.redirect_stdout(io.StringIO()):
            return json.loads(self.tools().assess_readiness())


class Case(unittest.TestCase):
    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.tmp = Path(holder.name).resolve()

    def make(self, **options) -> Survey:
        base = Path(tempfile.mkdtemp(dir=self.tmp))
        return Survey(base, **options)

    def assert_same_answer(self, s: Survey) -> None:
        """Make sure that both values and the default give one answer."""
        stop = s.decide(copies_stop=True)
        self.assertEqual(stop, s.decide(copies_stop=False))
        self.assertEqual(stop, s.decide())


class TestTheKeyword(unittest.TestCase):

    def test_it_is_a_keyword_and_its_default_is_true(self):
        parameter = inspect.signature(
            readiness_rule.decide_readiness).parameters["copies_stop"]
        self.assertIs(True, parameter.default)
        self.assertEqual(inspect.Parameter.KEYWORD_ONLY, parameter.kind)


class TestAGroupInTheDataRecord(Case):
    """These tests use a group that data-check wrote in its run record."""

    KINDS = (("duplicate_file_groups", DUPLICATE),
             ("possible_variant_groups", VARIANT))

    def test_true_stops_with_the_verdict_of_today(self):
        for key, words in self.KINDS:
            with self.subTest(key=key):
                s = self.make()
                s.data_record("REVIEW", {key: 1})
                for options in ({}, {"copies_stop": True}):
                    result = s.decide(**options)
                    self.assertEqual("needs_human", result.verdict)
                    self.assertEqual([review(words)], result.stops)
                    self.assertEqual([], result.flags)
                    self.assertIn(review(words), result.reasons)
                    self.assertIn(readiness_rule.STEP_BY_STOP[key],
                                  result.next_steps)
                    self.assertFalse(result.ready)

    def test_false_gives_a_flag_with_the_same_words_and_no_stop(self):
        for key, words in self.KINDS:
            with self.subTest(key=key):
                s = self.make()
                s.data_record("REVIEW", {key: 1})
                stop = s.decide(copies_stop=True)
                flag = s.decide(copies_stop=False)
                self.assertEqual("ready", flag.verdict)
                self.assertTrue(flag.ready)
                self.assertEqual([], flag.stops)
                self.assertEqual([review(words)], flag.flags)
                # The flag has the sentence of the stop, word for word.
                self.assertEqual(stop.stops, flag.flags)
                # Everything else stays the same, and the steps stay too.
                self.assertEqual(stop.reasons, flag.reasons)
                self.assertEqual(stop.next_steps, flag.next_steps)
                self.assertEqual(stop.unclean, flag.unclean)
                self.assertEqual(stop.details, flag.details)
                self.assertEqual(stop.data_state, flag.data_state)
                self.assertEqual(stop.state_reasons, flag.state_reasons)
                self.assertIn(readiness_rule.STEP_BY_STOP[key],
                              flag.next_steps)
                self.assertIn(readiness_rule.STEP_RERUN_DATA,
                              flag.next_steps)

    def test_both_kinds_in_one_record(self):
        s = self.make()
        s.data_record("REVIEW", {"duplicate_file_groups": 2,
                                 "possible_variant_groups": 1})
        sentence = review("2 duplicate file group(s) in the data folders; "
                          + VARIANT)
        stop = s.decide(copies_stop=True)
        self.assertEqual("needs_human", stop.verdict)
        self.assertEqual([sentence], stop.stops)
        flag = s.decide(copies_stop=False)
        self.assertEqual("ready", flag.verdict)
        self.assertEqual([], flag.stops)
        self.assertEqual([sentence], flag.flags)
        self.assertEqual(stop.next_steps, flag.next_steps)

    def test_a_group_beside_another_open_item_keeps_one_sentence(self):
        s = self.make()
        s.data_record("REVIEW", {"duplicate_file_groups": 1,
                                 "conversions_needed": 2})
        sentence = review("2 file(s) still need converting; " + DUPLICATE)
        stop = s.decide(copies_stop=True)
        self.assertEqual([sentence], stop.stops)
        flag = s.decide(copies_stop=False)
        self.assertEqual("ready", flag.verdict)
        self.assertEqual([], flag.stops)
        self.assertEqual([sentence], flag.flags)

    def test_the_flags_of_data_check_stay_in_both_cases(self):
        s = self.make()
        s.data_record("REVIEW", {"duplicate_file_groups": 1},
                      flags=[OWN_FLAG])
        stop = s.decide(copies_stop=True)
        self.assertEqual([review(DUPLICATE)], stop.stops)
        self.assertEqual([f"data-check: {OWN_FLAG}"], stop.flags)
        flag = s.decide(copies_stop=False)
        self.assertEqual([], flag.stops)
        self.assertEqual([review(DUPLICATE), f"data-check: {OWN_FLAG}"],
                         flag.flags)

    def test_the_record_file_names_the_group_as_a_flag(self):
        s = self.make()
        s.data_record("REVIEW", {"duplicate_file_groups": 1})
        s.decide(copies_stop=False, record=True)
        saved = json.loads(
            (s.meta / readiness_rule.RECORD_FILENAME).read_text())
        self.assertEqual("ready", saved["verdict"])
        self.assertEqual([], saved["unresolved"])
        self.assertEqual([review(DUPLICATE)], saved["flags"])
        s.decide(copies_stop=True, record=True)
        saved = json.loads(
            (s.meta / readiness_rule.RECORD_FILENAME).read_text())
        self.assertEqual("needs_human", saved["verdict"])
        self.assertEqual([review(DUPLICATE)], saved["unresolved"])
        self.assertEqual([], saved["flags"])


class TestNoGroupGivesOneResult(Case):
    """Both values, and the default, give the same result when the record
    names no group of copies."""

    def test_a_clean_record(self):
        s = self.make()
        s.data_record("OK")
        self.assert_same_answer(s)
        result = s.decide(copies_stop=False)
        self.assertEqual("ready", result.verdict)
        self.assertEqual([], result.stops)
        self.assertEqual([], result.flags)

    def test_a_record_with_other_open_items(self):
        s = self.make()
        s.data_record("REVIEW", {"conversions_needed": 2,
                                 "formats_not_read": 1})
        self.assert_same_answer(s)
        result = s.decide(copies_stop=True)
        self.assertEqual("ready", result.verdict)
        self.assertEqual([], result.stops)
        self.assertEqual(1, len(result.flags))
        self.assertIn("2 file(s) still need converting", result.flags[0])

    def test_a_record_with_a_name_disagreement(self):
        s = self.make()
        s.data_record("BLOCKED", {"names_disagreed": 1})
        self.assert_same_answer(s)
        self.assertEqual("ready", s.decide(copies_stop=True).verdict)

    def test_no_data_record_and_a_dta_in_data_stata(self):
        s = self.make()
        self.assert_same_answer(s)
        result = s.decide(copies_stop=False)
        self.assertEqual("ready", result.verdict)
        self.assertEqual([], result.stops)
        self.assertEqual(1, len(result.flags))

    def test_a_data_flag_that_names_no_group(self):
        s = self.make()
        s.data_record("OK", flags=[OWN_FLAG])
        self.assert_same_answer(s)
        self.assertEqual([f"data-check: {OWN_FLAG}"],
                         s.decide(copies_stop=False).flags)


class TestNoDtaStopsWithBothValues(Case):
    """The stop for a missing .dta does not depend on the keyword."""

    def test_a_record_that_says_nothing_was_delivered(self):
        s = self.make(dta=False)
        s.data_record("NOTHING DELIVERED", can_begin=False)
        self.assert_same_answer(s)
        for value in (True, False):
            with self.subTest(copies_stop=value):
                result = s.decide(copies_stop=value)
                self.assertEqual("not_ready", result.verdict)
                self.assertEqual(1, len(result.stops))
                self.assertIn("no .dta in Data/Stata", result.stops[0])
                self.assertEqual([], result.flags)

    def test_a_group_beside_no_dta(self):
        s = self.make(dta=False)
        s.data_record("NOTHING DELIVERED", {"duplicate_file_groups": 1},
                      can_begin=False)
        self.assert_same_answer(s)
        for value in (True, False):
            with self.subTest(copies_stop=value):
                result = s.decide(copies_stop=value)
                self.assertEqual("not_ready", result.verdict)
                self.assertEqual(1, len(result.stops))
                self.assertIn("no .dta in Data/Stata", result.stops[0])
                self.assertIn(DUPLICATE, result.stops[0])
                self.assertEqual([], result.flags)

    def test_no_data_record_and_no_dta(self):
        s = self.make(dta=False)
        self.assert_same_answer(s)
        for value in (True, False):
            with self.subTest(copies_stop=value):
                result = s.decide(copies_stop=value)
                self.assertEqual("not_ready", result.verdict)
                self.assertIn("Data/Stata holds no .dta.", result.stops[0])

    def test_a_record_that_is_ok_with_no_dta(self):
        s = self.make(dta=False)
        s.data_record("OK", can_begin=False)
        self.assert_same_answer(s)
        for value in (True, False):
            with self.subTest(copies_stop=value):
                result = s.decide(copies_stop=value)
                self.assertEqual("not_ready", result.verdict)
                self.assertIn("found no .dta in Data/Stata",
                              result.stops[0])


class TestTheHeldCounts(Case):
    """These tests use the counts that the courtesy check of prep found in
    its own process. The rule uses them only when the data record cannot
    tell two copies."""

    def hold(self, s: Survey, counts: dict) -> None:
        readiness_rule.hold_found_copies(s.meta, counts)
        self.addCleanup(readiness_rule.drop_found_copies, s.meta)

    def test_true_stops_on_the_held_counts(self):
        s = self.make()
        self.hold(s, {"duplicate_file_groups": 1})
        sentence = readiness_rule.FOUND_COPIES_REASON.format(detail=DUPLICATE)
        for options in ({}, {"copies_stop": True}):
            result = s.decide(**options)
            self.assertEqual("needs_human", result.verdict)
            self.assertEqual([sentence], result.stops)
            self.assertIn(sentence, result.reasons)
            self.assertNotIn(sentence, result.flags)

    def test_false_gives_a_flag_with_the_same_words_and_no_stop(self):
        s = self.make()
        self.hold(s, {"duplicate_file_groups": 1})
        stop = s.decide(copies_stop=True)
        flag = s.decide(copies_stop=False)
        self.assertEqual("ready", flag.verdict)
        self.assertEqual([], flag.stops)
        self.assertIn(stop.stops[0], flag.flags)
        self.assertEqual(stop.reasons, flag.reasons)
        self.assertEqual(stop.next_steps, flag.next_steps)
        self.assertIn(readiness_rule.STEP_BY_STOP["duplicate_file_groups"],
                      flag.next_steps)

    def test_both_kinds_of_held_counts(self):
        s = self.make()
        self.hold(s, {"duplicate_file_groups": 2,
                      "possible_variant_groups": 1})
        detail = "2 duplicate file group(s) in the data folders; " + VARIANT
        sentence = readiness_rule.FOUND_COPIES_REASON.format(detail=detail)
        self.assertEqual([sentence], s.decide(copies_stop=True).stops)
        flag = s.decide(copies_stop=False)
        self.assertEqual([], flag.stops)
        self.assertIn(sentence, flag.flags)

    def test_a_record_that_can_tell_wins_over_the_held_counts(self):
        s = self.make()
        s.data_record("OK")
        self.hold(s, {"duplicate_file_groups": 1})
        self.assert_same_answer(s)
        result = s.decide(copies_stop=False)
        self.assertEqual("ready", result.verdict)
        self.assertEqual([], result.stops)
        self.assertEqual([], result.flags)

    def test_no_held_counts_give_one_result(self):
        s = self.make()
        self.hold(s, {})
        self.assert_same_answer(s)

    def test_a_missing_dta_still_stops_beside_the_held_counts(self):
        s = self.make(dta=False)
        self.hold(s, {"duplicate_file_groups": 1})
        sentence = readiness_rule.FOUND_COPIES_REASON.format(detail=DUPLICATE)
        true_result = s.decide(copies_stop=True)
        false_result = s.decide(copies_stop=False)
        for result in (true_result, false_result):
            self.assertEqual("not_ready", result.verdict)
            self.assertIn("Data/Stata holds no .dta.", result.stops[0])
        # The held counts are the stop with True, and a flag with False.
        self.assertIn(sentence, true_result.stops)
        self.assertNotIn(sentence, false_result.stops)
        self.assertIn(sentence, false_result.flags)


class TestTheChatTool(Case):
    """The chat tool gives False, so the chat names a group as a flag."""

    def test_the_tool_calls_the_rule_with_false(self):
        s = self.make()
        s.data_record("REVIEW", {"duplicate_file_groups": 1})
        with mock.patch.object(readiness_rule, "decide_readiness",
                               wraps=readiness_rule.decide_readiness) as spy:
            s.assess()
        spy.assert_called_once()
        self.assertIs(False, spy.call_args.kwargs["copies_stop"])
        self.assertIs(True, spy.call_args.kwargs["record"])

    def test_the_answer_names_a_group_as_a_flag(self):
        for key, words in TestAGroupInTheDataRecord.KINDS:
            with self.subTest(key=key):
                s = self.make()
                s.data_record("REVIEW", {key: 1})
                out = s.assess()
                self.assertEqual("ready", out["verdict"])
                self.assertEqual([], out["unresolved"])
                self.assertEqual([review(words)], out["flags"])
                self.assertIn(readiness_rule.STEP_BY_STOP[key],
                              out["next_steps"])
                # The answer is the verdict that the rule gives with False.
                self.assertEqual(
                    out["flags"], s.decide(copies_stop=False).flags)
                # The record that the chat writes says the same.
                saved = json.loads(
                    (s.meta / readiness_rule.RECORD_FILENAME).read_text())
                self.assertEqual("ready", saved["verdict"])
                self.assertEqual([], saved["unresolved"])
                self.assertEqual([review(words)], saved["flags"])

    def test_the_answer_for_the_held_counts(self):
        s = self.make()
        readiness_rule.hold_found_copies(s.meta, {"duplicate_file_groups": 1})
        self.addCleanup(readiness_rule.drop_found_copies, s.meta)
        sentence = readiness_rule.FOUND_COPIES_REASON.format(detail=DUPLICATE)
        out = s.assess()
        self.assertEqual("ready", out["verdict"])
        self.assertEqual([], out["unresolved"])
        self.assertIn(sentence, out["flags"])

    def test_the_answer_still_stops_on_no_dta(self):
        s = self.make(dta=False)
        s.data_record("NOTHING DELIVERED", {"duplicate_file_groups": 1},
                      can_begin=False)
        out = s.assess()
        self.assertEqual("not_ready", out["verdict"])
        self.assertEqual(1, len(out["unresolved"]))
        self.assertIn("no .dta in Data/Stata", out["unresolved"][0])

    def test_a_clean_survey_is_ready_with_no_flag(self):
        s = self.make()
        s.data_record("OK")
        out = s.assess()
        self.assertEqual("ready", out["verdict"])
        self.assertEqual([], out["unresolved"])
        self.assertEqual([], out["flags"])


def decide_calls(path: Path) -> list[ast.Call]:
    """Return each call of decide_readiness in the source file at
    ``path``."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = (node.func.id if isinstance(node.func, ast.Name)
                else getattr(node.func, "attr", ""))
        if name == "decide_readiness":
            calls.append(node)
    return calls


class TestWhoGivesFalse(unittest.TestCase):
    """The chat tool gives the literal False. The closing of
    harmonization-readiness gives no keyword."""

    def test_the_chat_tool_has_one_call_and_it_gives_the_literal_false(self):
        calls = decide_calls(READINESS / "survey_tools.py")
        self.assertEqual(1, len(calls))
        given = {keyword.arg: keyword.value for keyword in calls[0].keywords}
        self.assertIn("copies_stop", given)
        self.assertIsInstance(given["copies_stop"], ast.Constant)
        self.assertIs(False, given["copies_stop"].value)

    def test_the_closing_of_harmonization_readiness_keeps_the_default(self):
        calls = decide_calls(READINESS / "run_readiness.py")
        self.assertTrue(calls)
        for call in calls:
            self.assertNotIn("copies_stop",
                             [keyword.arg for keyword in call.keywords],
                             f"line {call.lineno} of run_readiness.py")


if __name__ == "__main__":
    unittest.main()
