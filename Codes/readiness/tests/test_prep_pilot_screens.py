"""The data preparation inside the pilot: the short form of part 1.

The pilot starts harmonization-prep with GLD_PILOT=1. The child then
prints the short form of the mock (version 3, screens 4.1 to 4.3), which
the owner approved on 2026-09-25:

  * Required classification, key search and Stata runs show notices and
    start automatically. Optional duplicate resolution still asks first.
  * The profile is two questions: the free workbook first, then the
    billable label proposals in their own box.
  * The label check prints its table. Merge keep rules need a human answer.
    The run ends on READY or NOT READY.
  * No internal word reaches the screen, and the counts use the one
    plural helper.
  * The plain form prints the same words with no color, no box glyph
    and no in-place update.

Both directions are tested: the screens of the pilot, and the by-hand
screens that stay as they were. No test makes a model call or a network
call: the classification adapter, the label proposals, the key agent,
the duplicate agent and Stata are fakes.

CHANGED (2026-10-02, screens build): the short form of the pilot is the
vertical screen of blocks.py now, by hand and in the pilot. The owner,
2026-10-02: "can we please make it minialist sure, but it has to eb
organized and colored... i like how we organized the harmonization
console, maybe we can align", and "can we make this less horizontal,
more veritcal.?". Each assertion that changed has its own CHANGED note.
The by-hand tests at the end run with GLD_SCREEN=long (conftest.py), the
long screens that stay behind that switch.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests", CODES / "varprofile"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import agent_fakes as fakes  # noqa: E402
import assembly  # noqa: E402
import dataset_classification as dc  # noqa: E402
import duplicate_agent  # noqa: E402
import duplicate_fixtures as df  # noqa: E402
import key_agent  # noqa: E402
import key_tools  # noqa: E402
import link_fixtures as lf  # noqa: E402
import prep_run  # noqa: E402
import prep_screen  # noqa: E402
import propose_from_documents  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import stata_exec  # noqa: E402
import test_duplicate_step as tds  # noqa: E402
import test_every_u_joins as every  # noqa: E402
import test_profile_question_and_gate as tpq  # noqa: E402

# The environment of a child that the pilot starts, with the theme
# decision cleared, so a fake terminal gets the styled form.
PILOT = {"GLD_PILOT": "1", "GLD_RUN_STARTED": "2026-09-24T10:00:00+00:00",
         "GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode",
         "GLD_STOP_FILE": "", "COLUMNS": "100"}
PLAIN = {**PILOT, "GLD_PLAIN": "1"}
HAND = {**PILOT, "GLD_PILOT": ""}

YELLOW = "\x1b[33m"
RED = "\x1b[31m"
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# The internal words that the mock keeps off the screen (the word table
# of the mock, and the task's list).
INTERNAL = ("wb_gateway", "BILLABLE", "schema", "packet", "render",
            "candidates", "session frame", "engine subset", "template pass",
            "repair call", "confirmation required", "═══",
            "harmonization prep ·", "reports:", "(s)", "drop_exact",
            "add_to_key", "add_sequence", "keep_most_complete",
            "FLAGGED", "NO JOIN")


class Tty(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:
        return True


def visible(text: str) -> str:
    return ANSI.sub("", text)


def run_pilot(survey: Path, answers, *, exe: str | None, env=PILOT,
              stream=None, patches=(), flags=()) -> dict:
    """harmonization-prep on the THA survey as the pilot starts it: no
    flag but --no-chat. ``answers`` are what the person types, in order;
    when they run out, the input ends (EOFError)."""
    replies = iter(answers)
    prompts: list[str] = []
    out = stream if stream is not None else Tty()

    def reader(shown):
        prompts.append(visible(shown).strip())
        try:
            answer = next(replies)
        except StopIteration:
            raise EOFError from None
        out.write(answer + "\n")
        return answer

    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, env))
        stack.enter_context(mock.patch.object(prep, "ensure_dependencies"))
        stack.enter_context(mock.patch.object(
            prep, "detect_model_backend", return_value="wb_gateway"))
        stack.enter_context(mock.patch.object(
            dc, "build_adapter", side_effect=lambda which: prep_run.ThaAdapter()))
        stack.enter_context(mock.patch.object(
            key_agent, "build_runner", side_effect=prep_run.greedy_runner))
        stack.enter_context(mock.patch.object(
            stata_exec, "find_stata_exe", return_value=exe))
        stack.enter_context(mock.patch.object(
            propose_from_documents, "build_adapter", return_value=object()))
        stack.enter_context(mock.patch.object(
            propose_from_documents, "run", side_effect=tpq.fake_proposals))
        stack.enter_context(mock.patch.object(
            prep, "ask_to", side_effect=AssertionError("no red panel")))
        stack.enter_context(mock.patch.object(
            prep.ui, "ask", side_effect=AssertionError("no readiness ask")))
        stack.enter_context(mock.patch.object(prep_screen, "read_line",
                                              side_effect=reader))
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(contextlib.redirect_stdout(out))
        # --no-stages (2026-11-21): these tests check the screens of the
        # old order, so they run that order. The asserts stay.
        code = prep.main([str(survey), "--no-chat", "--no-install",
                          "--no-short-paths", "--no-stages", *flags])
    return {"code": code, "screen": out.getvalue(), "prompts": prompts}


class ThaCase(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.survey = prep_run.build_survey(self.root)
        self.exe = prep_run.fake_stata(self.root)
        self.prep = prep_run.prep_folder(self.survey)

    def assert_no_internal_word(self, text: str) -> None:
        for word in INTERNAL:
            self.assertNotIn(word, visible(text), word)
        # A path starts at the survey folder, never at the disk.
        self.assertNotIn(str(self.root), text)


# ---------------------------------------------------------------------------
# the run of part 1
# ---------------------------------------------------------------------------


class TestTheRunOfPartOne(ThaCase):
    ANSWERS = ("y", "yes", "1 3")

    def run_it(self, **options):
        return run_pilot(self.survey, self.ANSWERS, exe=self.exe, **options)

    def test_it_prepares_the_data_with_the_questions_of_the_mock(self):
        ran = self.run_it()
        self.assertEqual(0, ran["code"], ran["screen"])
        self.assertTrue((self.prep / "assembly" / "assembled.dta").is_file())
        # CHANGED (2026-10-02, screens build): one prompt form (option C2),
        # so the profile question asks "Type yes to build it", and the
        # label question "Type yes to add labels" (owner, 2026-10-02: "Yes
        # label fill should say this is billable. Thats it no need to
        # detail."). The keep prompt names the merge in the block above it.
        self.assertEqual([
            "Type yes to build it (Enter skips):",     # the profile workbook
            "Type yes to add labels (Enter skips):",   # the label proposals
            "Type what to keep (3, 1 3, 2 3 or 1 2 3):",
        ], ran["prompts"])

    def test_required_steps_show_the_billable_notice_without_a_question(self):
        text = self.run_it()["screen"]
        shown = visible(text)
        for notice in ("Now running data classification",
                       "Now finding dataset IDs and joins"):
            self.assertIn(notice, shown)
        self.assertEqual(2, shown.count("Required for assembly. Model calls "
                                       "are billable."))
        self.assertNotIn("Type yes to run it", shown)
        self.assertIn("Add the labels from the documents? It is billable", shown)
        self.assertNotIn(RED, text)
        self.assertNotIn("╔", text)

    def test_the_profile_is_two_questions(self):
        shown = visible(self.run_it()["screen"])
        workbook = shown.index("Build the variable profile workbook?")
        # CHANGED (2026-10-02, screens build): the label check is the
        # LABELS block, one fact a line (owner: "more veritcal"), and the
        # label proposals ask one billable line in place of the box.
        check = shown.index("variables       13")
        proposals = shown.index("Add the labels from the documents? It is "
                                "billable")
        self.assertLess(workbook, check)
        self.assertLess(check, proposals)
        self.assertIn("It is free. It reads the 2 datasets on this machine.",
                      shown)
        self.assertIn("It sends each name, its label and up to 40 observed "
                      "values.", shown)

    def test_the_label_check_prints_its_table(self):
        shown = visible(self.run_it()["screen"])
        # CHANGED (2026-10-02, the ready-items build): the last column was
        # "text codes". The owner read it as a label problem: "Maybe it
        # just means there is no label?". It is "stored as text" now, and
        # the note under the table says it is not a missing label.
        # CHANGED (2026-10-02, screens build, option A2): the screen shows
        # the counts, one a line, and the preview of the variables with no
        # variable label (owner: "I completely agree with having a preview
        # of the variables needing the label... thats a good idea"). The
        # table of each dataset and its note are in label-summary.md, and
        # the counts of each dataset in the prep log.
        self.assertRegex(shown, r"variables\s+13\n\s+complete\s+5\n"
                                r"\s+not complete\s+8")
        self.assertRegex(shown, r"remark\s+lfs461\.dta")
        self.assertNotIn("no value labels", shown)
        summary = (self.prep / "label-summary.md").read_text(encoding="utf-8")
        self.assertIn("Text", summary)
        rows = [json.loads(line) for line in (self.prep / "prep_log.jsonl")
                .read_text(encoding="utf-8").splitlines() if line.strip()]
        detail = [line for row in rows if row.get("kind") == "step"
                  for line in row.get("detail") or []]
        self.assertIn("lfs461: 4 no label, 3 no value labels, 0 stored as "
                      "text", detail)

    def test_the_stata_runs_have_progress_notices_with_no_question(self):
        shown = visible(self.run_it()["screen"])
        lines = shown.split("\n")
        index = next(i for i, line in enumerate(lines)
                     if "Running Stata to count the merges." in line)
        self.assertEqual("", lines[index - 1].strip(),
                         "a blank line and no box before the Stata notice")
        self.assertIn("It is free and local.", lines[index + 1])
        self.assertIn("Stata stops after 20 minutes at most.", shown)
        self.assertIn("Stata counted 1 merge", shown)
        # CHANGED (2026-10-02, screens build): the _merge counts are a
        # table of the ASSEMBLY block, and the saved dataset gives its
        # rows and columns one a line (owner: "more veritcal").
        self.assertRegex(shown, r"_merge\s+rows\s+meaning")
        self.assertRegex(shown, r"3\s+1,140\s+matched")
        self.assertIn("Saving the assembled dataset with Stata.", shown)
        self.assertIn("saved assembled.dta", shown)
        self.assertRegex(shown, r"rows\s+1,140\n\s+columns\s+12")

    def test_part_one_ends_with_its_done_block(self):
        shown = visible(self.run_it()["screen"])
        # CHANGED (2026-10-02, screens build): the run ends on one verdict
        # with the numbered open items, next and details, in place of the
        # "part 1 done" block (section 10, item 3 of the brainstorm: the
        # pilot words go). The steps that worked are no item.
        self.assertNotIn("part 1 done", shown)
        done = shown[shown.index("✓ READY for harmonization"):]
        for line in ("1  labels      8 variables are not complete in the "
                     "profile workbook. label-summary.md lists them.",
                     'next     harmonization "THA_2004_LFS"',
                     "details  THA_2004_LFS_V01_M_V01_A_GLD/Work/"
                     "harmonization-prep/"):
            self.assertIn(line, done)
        # The run started with --no-chat, so the agent question is not
        # asked.
        self.assertNotIn("prep agent", done)

    def test_no_internal_word_reaches_the_screen(self):
        self.assert_no_internal_word(self.run_it()["screen"])

    def test_a_terminal_gets_two_live_lines_that_update_in_place(self):
        text = self.run_it()["screen"]
        self.assertIn("\x1b[1A", text, "the run line and the task line")
        self.assertIn("\x1b[J", text)
        self.assertIn("run 0%", text)
        self.assertIn("▶", text)

    def test_the_plain_form_has_the_same_words_and_no_update(self):
        ran = run_pilot(self.survey, self.ANSWERS, exe=self.exe, env=PLAIN,
                        stream=io.StringIO())
        text = ran["screen"]
        self.assertEqual(0, ran["code"])
        for glyph in ("\x1b", "\r", "╭", "│", "✓", "⚑", "▶", "█"):
            self.assertNotIn(glyph, text, repr(glyph))
        # CHANGED (2026-10-02, screens build): the plain form of the
        # vertical screen. A block label starts the line after the clock,
        # and the verdict replaces the "part 1 done" block.
        self.assertIn("Required for assembly. Model calls are billable.", text)
        self.assertRegex(text, r"\d\d:\d\d:\d\d DATASETS    Now running "
                               r"data classification")
        self.assertRegex(text, r"\d\d:\d\d:\d\d {13}classified      2")
        self.assertRegex(text, r"\d\d:\d\d:\d\d READY for harmonization")
        self.assert_no_internal_word(text)

    def test_the_prep_log_keeps_each_answer_and_no_data_value(self):
        self.run_it()
        rows = [json.loads(line) for line in (self.prep / "prep_log.jsonl")
                .read_text(encoding="utf-8").splitlines() if line.strip()]
        asked = [row["question"] for row in rows if row.get("kind") == "consent"]
        self.assertIn(prep_screen.PROFILE_QUESTION, asked)
        self.assertIn(prep_screen.PROPOSALS_QUESTION, asked)


# ---------------------------------------------------------------------------
# the stops of part 1
# ---------------------------------------------------------------------------


class TestTheStopsOfPartOne(ThaCase):
    def stop_file(self) -> Path:
        return self.root / "stop.json"

    def run_it(self, answers, **options):
        env = {**PILOT, "GLD_STOP_FILE": str(self.stop_file())}
        return run_pilot(self.survey, answers, exe=self.exe, env=env,
                         **options)

    def test_explicit_no_classify_is_a_partial_run(self):
        ran = self.run_it(["y", "no"], flags=("--no-chat", "--no-classify"))
        shown = visible(ran["screen"])
        self.assertIn("--no-classify", shown)
        self.assertRegex(shown, r"KEYS\s+○ NOT RUN")
        self.assertRegex(shown, r"ASSEMBLY\s+○ NOT RUN")
        self.assertIn("✗ NOT READY for harmonization", shown)
        self.assertFalse((self.prep / "dataset-classification.json").exists())
        self.assertFalse((self.prep / "assembly" / "assembled.dta").exists())

    # CHANGED (2026-10-02, the ready-items build): the next two tests were
    # test_a_no_at_the_label_gate_is_in_the_log_for_the_pilot and
    # test_no_answer_at_the_label_gate_writes_the_stop_reason. They
    # asserted the gate: the flag "label gate: 1 of 2 datasets has no
    # variable labels", the question "The dataset classification needs the
    # profile", the log words "profile is necessary", and a stop reason
    # when no person answered. The owner: "don't make labels mandatory in
    # the data label proposal stage, it should list down, these are the
    # variables without a label, truncated only until 15... do you want to
    # add labels? It should ask that". So the tests assert the list, the
    # question, the no in the log, and that the run goes on to the
    # classification box with no stop reason of its own.
    def test_a_no_at_the_label_question_is_in_the_log_and_the_run_goes_on(self):
        ran = self.run_it(["n", "n"])
        shown = visible(ran["screen"])
        self.assertIn("⚑ 6 variables have no variable label", shown)
        # CHANGED (2026-10-02, screens build): the preview lists one
        # variable a line with its dataset (owner: "I completely agree
        # with having a preview of the variables needing the label...
        # thats a good idea"), and the question is the one billable line
        # (owner: "Yes label fill should say this is billable. Thats it no
        # need to detail.").
        self.assertRegex(shown, r"subnatid2_prev\s+changwad_subnatid2_prev"
                                r"\.dta")
        for name in ("sex", "age", "weight", "remark"):
            self.assertRegex(shown, rf"\n\s+{name}\s+lfs461\.dta\n")
        self.assertIn("Add the labels from the documents? It is billable",
                      shown)
        self.assertIn(prep.LABELS_NO, " ".join(shown.split()))
        self.assertIn("Now running data classification", shown)
        rows = [json.loads(line) for line in (self.prep / "prep_log.jsonl")
                .read_text(encoding="utf-8").splitlines() if line.strip()]
        declined = [row for row in rows if row.get("kind") == "consent"
                    and row.get("outcome") == "declined"]
        self.assertEqual([prep_screen.PROFILE_QUESTION, prep.LABELS_QUESTION],
                         [row["question"] for row in declined])
        self.assertFalse(any("profile is necessary" in row["question"]
                             for row in rows if row.get("question")))

    def test_no_answer_at_the_label_question_writes_no_stop_reason(self):
        ran = self.run_it(["n"])
        shown = visible(ran["screen"])
        # CHANGED (2026-10-02, screens build): the one billable line of
        # the label question (owner: "Yes label fill should say this is
        # billable. Thats it no need to detail.").
        self.assertIn("Add the labels from the documents? It is billable",
                      shown)
        self.assertIn("Now running data classification", shown)
        self.assertFalse(self.stop_file().exists())

    def test_a_yes_at_the_label_question_builds_the_workbook(self):
        ran = self.run_it(["n", "y"])
        shown = visible(ran["screen"])
        # CHANGED (2026-10-02, screens build): the one billable line of
        # the label question, and the PROFILE block of the vertical screen
        # with one fact a line (owner: "more veritcal").
        self.assertIn("Add the labels from the documents? It is billable",
                      shown)
        self.assertRegex(shown, r"PROFILE\s+2 datasets to profile")
        self.assertRegex(shown, r"✓ OK\n\s+datasets\s+2")

    def test_an_empty_keep_rule_prevents_the_final_save(self):
        ran = self.run_it(["y", "no", "", ""])
        shown = visible(ran["screen"])
        self.assertIn("Stata counted 1 merge", shown)
        self.assertFalse((self.prep / "assembly" / "assembled.dta").exists())
        plan = json.loads((self.prep / "assembly-plan.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual("keep_not_chosen", plan["status"])
        self.assertNotIn("part 1 done", shown)

    def test_a_key_search_that_cannot_start_names_its_cause(self):
        broken = mock.patch.object(key_agent, "build_runner",
                                   side_effect=RuntimeError(
                                       "the gateway is wb_gateway"))
        ran = self.run_it(["y", "no", "yes", "yes"], patches=[broken])
        held = json.loads(self.stop_file().read_text(encoding="utf-8"))
        self.assertEqual(["The search for ID keys could not start: "
                          "RuntimeError: the gateway is the World Bank "
                          "gateway", "The run made no model call."],
                         held["lines"])
        self.assertEqual(1, ran["code"])
        self.assert_no_internal_word(ran["screen"])

    def test_no_connection_is_named_for_the_stop_block(self):
        no_team = mock.patch.object(prep, "detect_model_backend",
                                    return_value=None)
        ran = self.run_it(["y"], patches=[no_team])
        held = json.loads(self.stop_file().read_text(encoding="utf-8"))
        self.assertEqual(["The model connection is not set up on this "
                          "machine. Run harmonization-readiness "
                          "--configure."], held["lines"])
        self.assertIn("⚑ The model connection is not set up",
                      visible(ran["screen"]))

    def test_no_dataset_is_named_for_the_stop_block(self):
        for dta in prep_run.work_folder(self.survey).parent.parent.rglob(
                "*.dta"):
            dta.unlink()
        ran = self.run_it([])
        held = json.loads(self.stop_file().read_text(encoding="utf-8"))
        self.assertIn("has no .dta file", held["lines"][0])
        self.assertEqual([], ran["prompts"])

    # CHANGED (2026-10-02, the courtesy check): the REVIEW is now real, a
    # second copy of the master dataset in Data/Stata. Before, the REVIEW
    # was a log entry only. The owner: "whne harmonization-prep runs, it
    # should do a courtesy data and doc check, only if BLOCKED/Review".
    # prep runs data-check again on a REVIEW record, so a REVIEW with no
    # cause on the disk now clears. The screen words are asserted as
    # before.
    def test_no_readiness_stops_with_the_words_of_screen_1(self):
        survey = prep_run.build_survey(self.root / "early",
                                       data_state="REVIEW")
        stata = Path(survey) / lf.THA_MASTER / "Data" / "Stata"
        (stata / "second copy.dta").write_bytes(
            (stata / lf.THA_MASTER_FILE).read_bytes())
        env = {**PILOT, "GLD_STOP_FILE": str(self.stop_file())}
        ran = run_pilot(survey, [], exe=self.exe, env=env)
        shown = visible(ran["screen"])
        self.assertEqual(1, ran["code"])
        # CHANGED (2026-10-02, screens build): the gate and the closing of
        # readiness use the same words (the mock "Prep: the readiness
        # check stops"): the READINESS block with each check one a line,
        # then NOT READY for harmonization-prep, "Nothing ran.", the next
        # steps as numbered items, next and "or pass --force".
        self.assertRegex(shown, r"READINESS\s+⚑ REVIEW")
        self.assertRegex(shown, r"data\s+⚑ REVIEW")
        self.assertIn("✗ NOT READY for harmonization-prep", shown)
        self.assertIn("Nothing ran.", shown)
        self.assertIn("or pass --force", shown)
        self.assertNotIn("not run:", shown)


# ---------------------------------------------------------------------------
# the label proposals and the chosen labels
# ---------------------------------------------------------------------------


class TestTheLabelChoiceInThePilot(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.survey = tpq.build_survey(Path(holder.name), with_name_only=True)
        self.prep = tpq.prep_folder(self.survey)

    def run_it(self, answers):
        proposals = tpq.AskedProposals(tpq.NAME_ONLY_PROPOSALS)
        replies = iter(answers)
        out = Tty()

        def reader(shown):
            try:
                answer = next(replies)
            except StopIteration:
                raise EOFError from None
            out.write(answer + "\n")
            return answer

        with mock.patch.dict(os.environ, PILOT), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="wb_gateway"), \
                mock.patch.object(dc, "build_adapter",
                                  side_effect=lambda which:
                                  tpq.ClassificationFake()), \
                mock.patch.object(propose_from_documents, "build_adapter",
                                  return_value=object()), \
                mock.patch.object(propose_from_documents, "run",
                                  side_effect=proposals), \
                mock.patch.object(key_agent, "build_runner",
                                  side_effect=tpq.Recorder().build), \
                mock.patch.object(stata_exec, "find_stata_exe",
                                  return_value=None), \
                mock.patch.object(prep_screen, "read_line", side_effect=reader), \
                contextlib.redirect_stdout(out):
            # --no-stages (2026-11-21): the old order. The asserts stay.
            code = prep.main([str(self.survey), "--force", "--no-chat",
                              "--no-install", "--no-short-paths",
                              "--no-assemble", "--no-stages"])
        return code, out.getvalue(), proposals

    def test_the_proposals_ask_their_own_yes_and_the_labels_are_chosen(self):
        code, text, proposals = self.run_it(["y", "yes", "all", "all", "yes",
                                             "no"])
        shown = visible(text)
        # CHANGED (2026-10-02, screens build): the label question is the
        # one billable line with the line of the observed values that this
        # proposer sends (owner: "Yes label fill should say this is
        # billable. Thats it no need to detail."; the disclosure of the
        # observed values stays). The label result is one fact a line, and
        # each proposed label is a row of a table.
        self.assertIn("Add the labels from the documents? It is billable",
                      shown)
        self.assertIn("It sends each name, its label and up to 40 observed "
                      "values.", shown)
        self.assertNotIn("Now running", shown[:shown.index("DATASETS")])
        self.assertRegex(shown, r"proposed\s+5\n")
        self.assertIn("hh.dta: 4 proposed labels", shown)
        self.assertRegex(shown, r"\n\s+2\s+hsize\s+Number of household "
                                r"members")
        self.assertIn("Write the 5 chosen labels into the profile workbook?",
                      shown)
        self.assertIn("✓ 5 labels written into the profile workbook", shown)
        self.assertNotIn("(s)", shown)
        self.assertEqual({"hh.dta", "persons.dta"}, set(proposals.asked))

    def test_a_no_to_the_proposals_makes_no_call(self):
        code, text, proposals = self.run_it(["y", "no", "no"])
        self.assertIn("You said no. The labels stay as they are.",
                      visible(text))
        self.assertEqual({}, proposals.asked)


# ---------------------------------------------------------------------------
# the duplicates (the mock, 4.2)
# ---------------------------------------------------------------------------


class TestTheDuplicatesInThePilot(unittest.TestCase):
    def run_four(self, answer: str) -> tuple[str, dict]:
        replies = iter([answer])
        out = Tty()

        def reader(shown):
            try:
                reply = next(replies)
            except StopIteration:
                raise EOFError from None
            out.write(reply + "\n")
            return reply

        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.dict(os.environ, PILOT), \
                contextlib.redirect_stdout(out):
            survey = df.build_four(Path(tmp))
            stata_dir = df.stata_dir(survey)
            prep_dir = survey / "Work" / "harmonization-prep"
            prep_dir.mkdir(parents=True)
            records = dc.collect_facts(stata_dir)
            classification = dc.classify(survey.name, records, prep_dir,
                                         every.FakeAdapter(df.ANSWER))
            reader_ = key_tools.DatasetReader(stata_dir)
            names = dc.relevant_datasets(classification, reader_.names())
            session = key_agent.KeySession(reader_, names)
            runner = fakes.GreedySearch(session, universe=tds.universe())
            view = prep_screen.PilotView(survey, prep_dir, ask=reader)
            shown = prep_screen.AssemblyView(view, assembly, prep_dir,
                                             session=session, runner=runner,
                                             datasets=len(names))
            callback = prep.duplicate_callback(
                assembly, argparse.Namespace(duplicates_live=None),
                "wb_gateway", shown)
            with mock.patch.object(
                    duplicate_agent, "build_runner",
                    side_effect=lambda provider, tools, dispatch:
                    fakes.ReadsTheDuplicates(dispatch.__self__,
                                             df.MEANINGS)):
                result = assembly.run(
                    survey.name, stata_dir, prep_dir, classification, runner,
                    records=records, confirm=shown.confirm, ask=shown.ask,
                    say=shown.say, reader=reader_, session=session,
                    ui=shown, survey_root=survey, duplicates=callback)
                shown.finish(result)
        return out.getvalue(), result

    def test_the_duplicate_step_has_the_yellow_box(self):
        text, _ = self.run_four("yes")
        shown = visible(text)
        self.assertIn(YELLOW + "╭─ billable step: resolve the duplicates of "
                               "4 datasets", text)
        # CHANGED (2026-10-02, screens build): the key result is one fact
        # a line under its word, and the result of the duplicate step too
        # (owner: "can we make this less horizontal, more veritcal.?").
        self.assertRegex(shown, r"⚑ REVIEW\n(.*\n)*\s+duplicates\s+45\n")
        self.assertIn("It makes at most 128 model calls.", shown)
        self.assertIn("It aims to stop at 32 model calls or 480 s.", shown)
        self.assertRegex(shown, r"✓ OK\n\s+duplicates left\s+0\n")
        self.assertIn("exact.dta: drop the exact copies, which drops 6 rows",
                      shown)
        self.assertIn("persons.dta: add round to the key", shown)
        self.assertNotIn(RED, text)
        for word in INTERNAL:
            self.assertNotIn(word, shown, word)

    def test_a_no_keeps_the_duplicates_and_says_so(self):
        text, result = self.run_four("no")
        shown = visible(text)
        # CHANGED (2026-10-02, screens build): the no is one dim line, and
        # each dataset that keeps duplicates its own flag line, one fact a
        # line (owner: "more veritcal").
        self.assertIn("You said no. The step made no model call. The ID "
                      "table marks the duplicates.", " ".join(shown.split()))
        self.assertIn("⚑ persons.dta keeps 30 rows that share its key.",
                      shown)
        # CHANGED (2026-10-29, the code drops exact copies, and a dataset
        # with no join is left out). exact.dta had no join, and the status
        # was "incomplete". The code now drops the exact copies of
        # exact.dta with no model call, so it joins m:1. people.dta still
        # has no join, and it is left out; this run has no Stata.
        self.assertIn("exact.dta   hhid pid (m:1)", shown)
        self.assertIn("⚑ people.dta has no join to the master", shown)
        self.assertNotIn("⚑ exact.dta has no join to the master", shown)
        self.assertIn("The measured reasons are in "
                      + str(Path("Work/harmonization-prep/"
                                 "unique-id-findings.md")), shown)
        for word in INTERNAL:
            self.assertNotIn(word, shown, word)
        self.assertEqual("planned", result["status"])

    def test_one_flag_line_for_each_dataset_left_out(self):
        """NEW (2026-10-30). The pilot shows one short flag for each
        dataset with no join, and the measured reason stays in
        unique-id-findings.md, as at rc17. people.dta has no join here."""
        text, result = self.run_four("no")
        flags = [line for line in visible(text).splitlines()
                 if "⚑" in line and "has no join" in line]
        self.assertEqual(["people.dta"], [entry["dataset"] for entry
                                          in result["no_join"]])
        self.assertEqual(1, len(flags), flags)
        self.assertTrue(flags[0].rstrip().endswith(
            "⚑ people.dta has no join to the master"), flags)


# ---------------------------------------------------------------------------
# a survey delivered as one dataset (build P1, 2026-10-01)
# ---------------------------------------------------------------------------


class TestOneDatasetInThePilot(unittest.TestCase):
    """NEW (2026-10-01, build P1). The owner's go-ahead: "Yes! please
    prioritize that one... thats super important". A one-file survey gets
    the automatic Stata runs of any plan, in the words of one dataset:
    nothing to merge, so nothing to count but its rows. The THA cases
    above keep the words of the merges."""

    @classmethod
    def setUpClass(cls):
        import classification_fixtures as cf  # noqa: PLC0415
        import stata_fakes  # noqa: PLC0415
        import test_assembly as ta  # noqa: PLC0415

        out = Tty()

        def reader(shown):
            raise AssertionError("one-file assembly must not ask a launch question")

        cls._tmp = tempfile.TemporaryDirectory()
        root = Path(cls._tmp.name)
        with mock.patch.dict(os.environ, PILOT), \
                contextlib.redirect_stdout(out):
            survey = cf.build_one_file(root)
            stata_dir = survey / "ONE_2026_LFS_V01_M" / "Data" / "Stata"
            prep_dir = survey / "Work" / "harmonization-prep"
            prep_dir.mkdir(parents=True)
            records = dc.collect_facts(stata_dir)
            classification = dc.classify(survey.name, records, prep_dir,
                                         every.FakeAdapter(ta.ONE_ANSWER))
            reader_ = key_tools.DatasetReader(stata_dir)
            names = dc.relevant_datasets(classification, reader_.names())
            session = key_agent.KeySession(reader_, names)
            runner = fakes.GreedySearch(session)
            view = prep_screen.PilotView(survey, prep_dir, ask=reader)
            shown = prep_screen.AssemblyView(view, assembly, prep_dir,
                                             session=session, runner=runner,
                                             datasets=len(names))
            stata = stata_fakes.InProcessStata(
                root / "fake", {"master_rows": 150, "final": [150, 16]})
            cls.result = assembly.run(
                survey.name, stata_dir, prep_dir, classification, runner,
                records=records, confirm=shown.confirm, ask=shown.ask,
                say=shown.say, stata=stata, reader=reader_,
                session=session, ui=shown, survey_root=survey)
            shown.finish(cls.result)
        cls.text = out.getvalue()
        cls.shown = visible(cls.text)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_the_run_saves_the_one_dataset(self):
        self.assertEqual("assembled", self.result["status"])
        self.assertEqual([], self.result["steps"])

    def test_the_check_notice_names_the_one_dataset(self):
        self.assertIn("Running Stata to check the one dataset.",
                      self.shown)
        # CHANGED (2026-10-02, screens build): one fact a line under the
        # question (owner: "more veritcal").
        self.assertRegex(self.shown, r"It is free and local\. It saves no "
                                     r"dataset\.\n\s+One dataset: nothing "
                                     r"to merge\. The assembled dataset is "
                                     r"everything\.dta\.")
        self.assertNotIn("count the merges", self.shown)
        self.assertNotIn("0 steps", self.shown)

    def test_the_counted_line_gives_the_rows(self):
        self.assertIn("Stata counted 150 rows in everything.dta", self.shown)
        self.assertNotIn("0 merges", self.shown)

    def test_the_final_notice_is_the_save(self):
        self.assertIn("Saving the assembled dataset with Stata.", self.shown)

    def test_no_internal_word_reaches_the_screen(self):
        self.assertNotIn(RED, self.text)
        for word in INTERNAL:
            self.assertNotIn(word, self.shown, word)


# ---------------------------------------------------------------------------
# the prep agent and a run by hand
# ---------------------------------------------------------------------------


class TestTheAgentAndTheRunByHand(ThaCase):
    def test_chat_only_in_the_pilot_prints_no_text_of_its_own(self):
        out = Tty()
        with mock.patch.dict(os.environ, PILOT), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="wb_gateway"), \
                mock.patch.object(prep.subprocess, "run",
                                  return_value=mock.Mock(returncode=0)) as chat, \
                contextlib.redirect_stdout(out):
            code = prep.main([str(self.survey), "--chat-only", "--no-install",
                              "--no-short-paths"])
        self.assertEqual(0, code)
        self.assertEqual(1, chat.call_count)
        self.assertEqual("", out.getvalue(),
                         "the pilot printed the warnings before the chat")

    def test_long_form_also_runs_classification_without_asking(self):
        adapter = prep_run.ThaAdapter()
        out = io.StringIO()
        with mock.patch.dict(os.environ, HAND), \
                mock.patch.object(prep, "ensure_dependencies"), \
                mock.patch.object(prep, "detect_model_backend",
                                  return_value="wb_gateway"), \
                mock.patch.object(dc, "build_adapter", return_value=adapter), \
                mock.patch.object(prep.ui, "ask",
                                  side_effect=AssertionError("no launch question")), \
                mock.patch.object(prep_screen, "read_line",
                                  side_effect=AssertionError("no pilot ask")), \
                contextlib.redirect_stdout(out):
            # --no-stages (2026-11-21): the old order. The asserts stay.
            code = prep.main([str(self.survey), "--no-chat", "--no-install",
                              "--no-short-paths", "--profile", "--no-labels",
                              "--no-assemble", "--no-stages"])
        text = out.getvalue()
        self.assertEqual(0, code, text)
        self.assertIn("Now running data classification", text)
        self.assertIn("BILLABLE", text)
        self.assertIn("summary", text)
        self.assertTrue((self.prep / "dataset-classification.json").exists())


# ---------------------------------------------------------------------------
# the pieces
# ---------------------------------------------------------------------------


class TestThePieces(unittest.TestCase):
    def test_the_no_keyboard_words_are_the_same(self):
        self.assertEqual(prep.NO_KEYBOARD, prep_screen.NO_KEYBOARD)

    def test_the_rules_read_as_words(self):
        self.assertEqual("drop the exact copies, which drops 6 rows",
                         prep_screen.rule_words("1. drop_exact (-6)"))
        self.assertEqual("add round to the key; number the rows in dup_seq",
                         prep_screen.rule_words("1. add_to_key round; "
                                                "2. add_sequence dup_seq"))
        self.assertEqual("keep the most complete row, and on a tie the later "
                         "intdate, which drops 1 row",
                         prep_screen.rule_words("1. keep_most_complete, tie: "
                                                "later intdate (-1)"))

    def test_an_error_text_loses_its_internal_words(self):
        self.assertEqual("sent to the World Bank gateway, billable",
                         prep_screen.screen_words("sent to wb_gateway, "
                                                  "BILLABLE"))

    def test_a_long_cap_line_puts_the_aim_under_the_box(self):
        with mock.patch.dict(os.environ, PILOT):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=io.StringIO())
        self.assertEqual((["It makes at most 92 model calls. It aims to stop "
                           "at 20 or 240 s."], []),
                         prep_screen._cap_sentences(92, 20, 240, view))
        self.assertEqual((["It makes at most 128 model calls."],
                          ["It aims to stop at 32 model calls or 480 s."]),
                         prep_screen._cap_sentences(128, 32, 480, view))

    def test_the_pilot_mode_follows_gld_pilot(self):
        with mock.patch.dict(os.environ, PILOT):
            self.assertTrue(prep_screen.pilot_mode())
        with mock.patch.dict(os.environ, HAND):
            self.assertFalse(prep_screen.pilot_mode())


if __name__ == "__main__":
    unittest.main()
