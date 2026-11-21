"""harmonization-prep on the vertical screen (prep_screen, _run_blocks).

The screens of BRAINSTORM section 4 (scratchpad/minimal of session
9c95aadc) in the layout of mockups-vertical.html, as goldens: the whole
run, a run that stops (no connection, --force), the gate stop, the label
preview and question, the label review queue, and back. The owner's words
that the tests hold:

* "can we make this less horizontal, more veritcal.?";
* "I completely agree with having a preview of the variables needing the
  label... thats a good idea";
* "Yes label fill should say this is billable. Thats it no need to
  detail.";
* "ok no need semd cost gateway, sends, can change...  just say type yes
  to open it....";
* "we need a back feature so if we make a mistake, we can go back.".

The run is by hand (no GLD_PILOT) with GLD_SCREEN cleared, so it gets the
default screen. No test calls a model: the classification adapter, the
label proposals, the key agent and Stata are the fakes of
test_prep_pilot_screens.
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
CODES = HERE.parents[1]
for _folder in (HERE, CODES / "readiness", CODES / "assembly",
                CODES / "assembly" / "tests", CODES / "varprofile",
                CODES / "varprofile" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import blocks  # noqa: E402
import child_screen  # noqa: E402
import dataset_classification as dc  # noqa: E402
import key_agent  # noqa: E402
import prep_run  # noqa: E402
import prep_screen  # noqa: E402
import propose_from_documents  # noqa: E402
import questionnaire_label_review as review  # noqa: E402
import run_harmonization_prep as prep  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402
import stata_exec  # noqa: E402
import test_profile_question_and_gate as tpq  # noqa: E402
import test_questionnaire_label_review as tqr  # noqa: E402

HAND = {"GLD_PILOT": "", "GLD_SCREEN": "", "GLD_PLAIN": "", "GLD_THEME": "",
        "GLD_GLYPHS": "unicode", "GLD_STOP_FILE": "", "COLUMNS": "100",
        "GLD_RUN_STARTED": "2026-10-02T10:00:00+00:00"}
ANSWERS = ("y", "yes", "1 3")


def run_hand(survey: Path, answers, *, exe, styled=False, patches=(),
             flags=("--no-chat",), backend="wb_gateway") -> dict:
    """harmonization-prep by hand on the THA survey. The reader writes
    the prompt and the answer, as a terminal shows them."""
    out = sf.Tty() if styled else io.StringIO()
    script = sf.Script(answers, out)
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(os.environ, HAND))
        stack.enter_context(mock.patch.object(prep, "ensure_dependencies"))
        stack.enter_context(mock.patch.object(
            prep, "detect_model_backend", return_value=backend))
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
                                              side_effect=script))
        stack.enter_context(mock.patch.object(
            prep.gateway_sign_in, "has_keyboard", return_value=False))
        for patch in patches:
            stack.enter_context(patch)
        stack.enter_context(contextlib.redirect_stdout(out))
        # --no-stages (2026-11-21): these tests check the screen of the
        # old order, so they run that order. The asserts stay.
        code = prep.main([str(survey), "--no-install", "--no-short-paths",
                          "--no-stages", *flags])
    return {"code": code, "screen": out.getvalue(), "prompts": script.prompts,
            "left": script.answers}


class ThaCase(unittest.TestCase):
    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name)
        self.survey = prep_run.build_survey(self.root)
        self.exe = prep_run.fake_stata(self.root)
        self.prep = prep_run.prep_folder(self.survey)

    def golden(self, name: str, text: str) -> None:
        sf.golden(self, name, sf.normalize(text, self.root))

    def log_rows(self) -> list[dict]:
        return list(runlog.read_entries(self.prep / "prep_log.jsonl"))


class TestTheWholeRun(ThaCase):
    """The whole run: P1 of BRAINSTORM section 4.1."""

    def run_it(self, **options):
        return run_hand(self.survey, ANSWERS, exe=self.exe, **options)

    def test_the_screen_matches_the_golden(self):
        ran = self.run_it()
        self.assertEqual(0, ran["code"], ran["screen"])
        self.golden("P1_whole_run", ran["screen"])

    def test_a_run_by_hand_gets_the_vertical_screen(self):
        # CHANGED (2026-10-02, screens build, option A1): a run by hand
        # used to print the long screens of the readiness family.
        shown = sf.visible(self.run_it()["screen"])
        for label in ("READINESS", "SIGN-IN", "PROFILE", "LABELS", "DATASETS",
                      "KEYS", "ASSEMBLY"):
            self.assertIn("\n" + label.ljust(12), shown, label)
        order = [shown.index("\n" + label.ljust(12)) for label in (
            "READINESS", "PROFILE", "LABELS", "DATASETS", "KEYS",
            "ASSEMBLY")]
        self.assertEqual(sorted(order), order)
        for old in ("═══", "harmonization prep ·", "reports:",
                    "part 1 done", "questionnaires",
                    "=== summary"):
            self.assertNotIn(old, shown, old)
        self.assertIn("READY for harmonization", shown)
        self.assertIn('next     harmonization "THA_2004_LFS"', shown)
        self.assertIn("details  THA_2004_LFS_V01_M_V01_A_GLD/Work/"
                      "harmonization-prep/", shown)

    def test_the_prompts_have_one_form(self):
        ran = self.run_it()
        self.assertEqual([
            "Type yes to build it (Enter skips):",
            "Type yes to add labels (Enter skips):",
            "Type what to keep (3, 1 3, 2 3 or 1 2 3):"],
            [prompt.split(":")[0] + ":" for prompt in ran["prompts"]])

    def test_the_label_block_shows_the_preview_and_one_billable_line(self):
        shown = sf.visible(self.run_it()["screen"])
        block = shown[shown.index("LABELS"):shown.index("DATASETS")]
        self.assertIn("6 variables have no variable label", block)
        for name, dataset in (("subnatid2", "changwad_subnatid2_prev.dta"),
                              ("sex", "lfs461.dta"),
                              ("remark", "lfs461.dta")):
            self.assertRegex(block, rf"\n {{12}}{name}\s+{dataset}\n")
        self.assertIn("Add the labels from the documents? It is billable, "
                      "and back cannot undo it.", block)
        # Owner, 2026-10-02: "Thats it no need to detail." THA has no
        # document for the label fill, so the earlier proposer runs, and
        # its one line of the observed values stays.
        self.assertIn("It sends each name, its label and up to 40 observed "
                      "values.", block)
        for word in ("batches", "cost", "billable step: propose", "pages"):
            self.assertNotIn(word, block)

    def test_required_steps_show_progress_and_billable_notices(self):
        ran = self.run_it(styled=True)
        shown = " ".join(sf.visible(ran["screen"]).split())
        for notice in ("Now running data classification",
                       "Now finding dataset IDs and joins",
                       "Now running data assembly"):
            self.assertIn(notice, shown)
        self.assertEqual(2, shown.count("Required for assembly. Model calls "
                                       "are billable."))
        self.assertIn("No data value is sent.", shown)
        self.assertIn("It makes at most 92 model calls.", shown)
        self.assertIn("It makes 1 model call, or 6 at most with retries.", shown)
        self.assertNotIn("Type yes to run", " ".join(ran["prompts"]))
        self.assertEqual([], ran["left"])

    def test_progress_is_visible_before_each_model_step_starts(self):
        test = self

        class CheckingAdapter(prep_run.ThaAdapter):
            def classify(self, packet):
                text = sf.visible(sys.stdout.getvalue())
                test.assertIn("Now running data classification", text)
                test.assertIn("Model calls are billable.", text)
                return super().classify(packet)

        def start_keys(*args):
            text = sf.visible(sys.stdout.getvalue())
            self.assertIn("Now finding dataset IDs and joins", text)
            self.assertIn("It is the master because", text)
            return prep_run.greedy_runner(*args)

        ran = self.run_it(patches=[
            mock.patch.object(dc, "build_adapter", return_value=CheckingAdapter()),
            mock.patch.object(key_agent, "build_runner", side_effect=start_keys)])
        self.assertEqual(0, ran["code"], ran["screen"])
        self.assertTrue((self.prep / "assembly" / "assembled.dta").is_file())

    def test_the_stata_notices_keep_their_facts_and_the_merge_counts(self):
        shown = sf.visible(self.run_it()["screen"])
        block = shown[shown.index("\nASSEMBLY"):]
        self.assertIn("Running Stata to count the merges.", block)
        self.assertEqual(2, block.count("Stata stops after 20 minutes at "
                                        "most."))
        self.assertIn("It saves no dataset.", block)
        self.assertIn("Back cannot undo the save: Stata replaces the "
                      "assembled dataset.", block)
        self.assertRegex(block, r"_merge\s+rows\s+meaning")
        self.assertRegex(block, r"3\s+1,140\s+matched")
        self.assertIn("Suggested: 1 3.", block)
        self.assertIn("saved assembled.dta", block)
        self.assertRegex(block, r"rows\s+1,140")

    def test_the_classification_keeps_the_master_reason_only(self):
        shown = sf.visible(self.run_it()["screen"])
        block = shown[shown.index("\nDATASETS"):shown.index("\nKEYS")]
        # Option A4: the notes go to the report, the master reason stays.
        self.assertIn("lfs461.dta: It is the master because", block)
        self.assertNotIn("It holds these GLD concepts", block)
        self.assertNotIn("[1]", block)
        # Option A3: no line about the words outside the vocabulary.
        self.assertNotIn("vocabulary", shown)
        self.assertTrue((self.prep / "dataset-classification.md").is_file())

    def test_no_dot_joins_two_facts(self):
        shown = sf.visible(self.run_it(styled=True)["screen"])
        for line in shown.splitlines():
            if line.startswith(("╭", "│", "╰")) or "▶" in line:
                continue
            self.assertNotIn(" · ", line, line)

    def test_the_prep_log_keeps_every_answer_in_four_parts(self):
        self.run_it()
        rows = self.log_rows()
        answers = [row for row in rows if row.get("kind") == "answer"]
        self.assertEqual(3, len(answers))
        self.assertIn("Type what to keep", answers[-1]["question"])
        self.assertEqual("1 3", answers[-1]["answer"])
        # One run heading for the whole run.
        self.assertEqual(1, len({row["run"] for row in rows}))
        text = (self.prep / "prep_log.md").read_text(encoding="utf-8")
        parts = [text.index(part) for part in (
            "### 1. The result", "### 2. The answers", "### 3. The steps",
            "### 4. The files written")]
        self.assertEqual(sorted(parts), parts)
        self.assertIn("READY for harmonization", text)
        self.assertIn("assembly/assembled.dta", text)
        consent = [row for row in rows if row.get("kind") == "consent"]
        self.assertTrue(all(len(row["question"]) > 0 for row in consent))

    def test_the_prep_agent_question_is_the_name_and_one_prompt(self):
        opened = []
        real = prep.subprocess.run

        def chat_or_real(command, *args, **kwargs):
            if any("readiness_chat.py" in str(part) for part in command):
                opened.append(command)
                return mock.Mock(returncode=0)
            return real(command, *args, **kwargs)

        chat = mock.patch.object(prep.subprocess, "run",
                                 side_effect=chat_or_real)
        ran = run_hand(self.survey, [*ANSWERS, "y"], exe=self.exe,
                       patches=[chat], flags=())
        shown = sf.visible(ran["screen"])
        tail = shown[shown.index("READY for harmonization"):]
        self.assertIn("AGENT       prep agent", tail)
        self.assertIn("Type yes to open it (Enter skips): y", tail)
        for word in ("billable", "BILLABLE", "preview_rows", "gateway"):
            self.assertNotIn(word, tail)
        self.assertEqual(1, len(opened))
        text = ran["screen"]
        start = text.rindex("\n", 0, text.index("READY for harmonization")
                            - 1) + 1
        sf.golden(self, "P9_closing_agent", sf.normalize(text[start:],
                                                         self.root))

    def test_the_prep_log_puts_the_agent_answer_under_its_question(self):
        # Verifier round 1, item 2 (option F4: "each full question, the
        # answer and the time"). The agent answer went under the question
        # of the Stata save, because the agent question did not set the
        # question that the log joins to the answer.
        real = prep.subprocess.run

        def chat_or_real(command, *args, **kwargs):
            if any("readiness_chat.py" in str(part) for part in command):
                return mock.Mock(returncode=0)
            return real(command, *args, **kwargs)

        chat = mock.patch.object(prep.subprocess, "run",
                                 side_effect=chat_or_real)
        ran = run_hand(self.survey, [*ANSWERS, "no"], exe=self.exe,
                       patches=[chat], flags=())
        self.assertEqual(0, ran["code"], ran["screen"])
        answers = [row for row in self.log_rows()
                   if row.get("kind") == "answer"]
        self.assertEqual(4, len(answers))
        self.assertEqual("Open the prep agent? Type yes to open it (Enter "
                         "skips):", answers[-1]["question"])
        self.assertEqual("no", answers[-1]["answer"])
        self.assertEqual("AGENT", answers[-1]["block"])
        # Automatic saves must not fabricate a human answer in the log.
        self.assertIn("Type what to keep", answers[-2]["question"])
        self.assertEqual("1 3", answers[-2]["answer"])
        text = (self.prep / "prep_log.md").read_text(encoding="utf-8")
        self.assertIn("Open the prep agent? Type yes to open it (Enter "
                      "skips): Answer: `no`", text)
        self.assertNotIn("save the assembled dataset? Type yes to open it",
                         text)


def stopped_survey(root: Path) -> Path:
    """The THA survey with a stop that stays at the readiness gate.

    CHANGED (2026-10-27, check audit): a doc record of REVIEW stopped the
    gate. It is a flag now, and prep goes on. The owner: "checks flag,
    never block". Two copies of one dataset still stop the gate, so the
    survey gets a second copy of the crosswalk in Data/Stata. The courtesy
    check runs data-check on the disk, and data-check finds the copy. The
    doc record of REVIEW stays, as a flag.
    """
    import shutil  # noqa: PLC0415

    import link_fixtures as lf  # noqa: PLC0415

    survey = prep_run.build_survey(root, doc_state="REVIEW")
    stata = lf.tha_stata_dir(survey)
    shutil.copyfile(stata / lf.THA_CROSSWALK,
                    stata / f"{Path(lf.THA_CROSSWALK).stem} copy.dta")
    return survey


class TestTheStops(ThaCase):
    """F3: a stop prints its reason, each skipped step a NOT RUN block,
    and the run ends on NOT READY."""

    def test_no_connection_and_force_matches_the_golden(self):
        survey = stopped_survey(self.root / "forced")
        ran = run_hand(survey, ["no"], exe=self.exe, backend=None,
                       flags=("--no-chat", "--force"))
        sf.golden(self, "P3_stop_no_connection_force",
                  sf.normalize(ran["screen"], self.root))
        shown = sf.visible(ran["screen"])
        for label in ("DATASETS", "KEYS", "ASSEMBLY"):
            self.assertRegex(shown, rf"{label}\s+NOT RUN")
        closing = shown[shown.index("NOT READY for harmonization"):]
        self.assertIn("model steps  Run harmonization-readiness --configure,"
                      " then run harmonization-prep again.", closing)
        # CHANGED (2026-10-27, check audit): the item named doc-review
        # alone. The stop is the second copy in Data/Stata now
        # (stopped_survey), so data-check is not clean too.
        self.assertIn("You gave --force. data-check and doc-review were not "
                      "clean.", closing)
        rows = list(runlog.read_entries(prep_run.prep_folder(survey)
                                        / "prep_log.jsonl"))
        self.assertTrue(any(row.get("kind") == "force" for row in rows))

    def test_an_explicit_partial_run_ends_not_ready(self):
        ran = run_hand(self.survey, ["y", "no"], exe=self.exe,
                       flags=("--no-chat", "--no-classify"))
        shown = sf.visible(ran["screen"])
        self.assertIn("--no-classify", shown)
        self.assertRegex(shown, r"KEYS\s+NOT RUN\n\s+It needs the "
                                r"classification\.")
        self.assertRegex(shown, r"ASSEMBLY\s+NOT RUN")
        closing = shown[shown.index("NOT READY for harmonization"):]
        self.assertIn("--no-classify", closing)
        # KEYS did not run because the classification did not: no item.
        self.assertNotIn("It needs the classification", closing)
        self.assertIn('next     harmonization-prep "THA_2004_LFS"', closing)

    def test_failed_classification_stops_before_key_search_and_assembly(self):
        adapter = mock.Mock()
        adapter.attribution.return_value = {"provider": "fake", "model_id": "fake-1"}
        adapter.classify.side_effect = RuntimeError("classification unavailable")
        key_runner = mock.Mock(side_effect=AssertionError("no key call allowed"))
        ran = run_hand(self.survey, ["y", "no"], exe=self.exe, patches=[
            mock.patch.object(dc, "build_adapter", return_value=adapter),
            mock.patch.object(key_agent, "build_runner", key_runner)])
        self.assertEqual(1, ran["code"], ran["screen"])
        key_runner.assert_not_called()
        self.assertIn("NOT READY for harmonization", sf.visible(ran["screen"]))
        self.assertFalse((self.prep / "assembly" / "assembled.dta").exists())

    def test_the_gate_stop_matches_the_golden(self):
        survey = stopped_survey(self.root / "early")
        ran = run_hand(survey, [], exe=self.exe)
        self.assertEqual(1, ran["code"])
        sf.golden(self, "P2_gate_stop", sf.normalize(ran["screen"], self.root))
        shown = sf.visible(ran["screen"])
        self.assertIn("NOT READY for harmonization-prep", shown)
        self.assertIn("Nothing ran.", shown)
        self.assertIn('next     harmonization-readiness "THA_2004_LFS"', shown)
        self.assertIn("or pass --force", shown)

    def test_a_clean_run_has_no_not_run_block(self):
        shown = sf.visible(run_hand(self.survey, ANSWERS,
                                    exe=self.exe)["screen"])
        self.assertNotIn("NOT RUN", shown)

    # Added 2026-10-27 (check audit): the other direction of the gate stop.
    # A doc record of REVIEW alone is a flag, so the gate opens and the run
    # goes on with no --force. The owner: "checks flag, never block".
    def test_a_doc_review_alone_opens_the_gate(self):
        survey = prep_run.build_survey(self.root / "flagged",
                                       doc_state="REVIEW")
        ran = run_hand(survey, ANSWERS, exe=self.exe)
        shown = sf.visible(ran["screen"])
        self.assertNotIn("Nothing ran.", shown)
        self.assertNotIn("NOT READY for harmonization-prep", shown)
        self.assertNotIn("--force given", shown)
        self.assertRegex(shown, r"PROFILE\s+")


class TestTheLabelQuestionWithNoProfile(ThaCase):
    def test_a_no_to_the_profile_shows_the_preview_and_the_question(self):
        ran = run_hand(self.survey, ["no", "no", "1 3"], exe=self.exe)
        sf.golden(self, "P6_labels_no_profile",
                  sf.normalize(ran["screen"][:ran["screen"].index(
                      "DATASETS")], self.root))
        shown = sf.visible(ran["screen"])
        self.assertIn("6 variables have no variable label", shown)
        self.assertRegex(shown, r"weight\s+lfs461\.dta")
        self.assertIn("Add the labels from the documents? It is billable",
                      shown)
        self.assertIn("Now running data classification", shown)

    def test_a_yes_builds_the_workbook_and_the_proposer_names_the_values(self):
        # THA has no document for the label fill, so the earlier proposer
        # runs. It sends observed values, so it asks its own question with
        # the disclosure (BRAINSTORM section 2, "These items stay").
        ran = run_hand(self.survey, ["no", "yes", "no", "1 3"], exe=self.exe)
        prompts = [p.split(":")[0] for p in ran["prompts"]]
        self.assertEqual(["Type yes to build it (Enter skips)",
                          "Type yes to add labels (Enter skips)",
                          "Type yes to add labels (Enter skips)",
                          "Type what to keep (3, 1 3, 2 3 or 1 2 3)"], prompts)
        shown = sf.visible(ran["screen"])
        self.assertRegex(shown, r"PROFILE\s+2 datasets to profile")
        self.assertIn("It sends each name, its label and up to 40 observed "
                      "values.", shown)

    def test_the_label_fill_question_has_no_values_line(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out, ask=sf.Script(["no"]))
        view.open("LABELS")
        view.proposals_box(33, 0, None)
        shown = out.getvalue()
        self.assertIn("It is billable", shown)
        self.assertNotIn("observed values", shown)


class TestTheFlags(ThaCase):
    """A step that a flag answers opens its own block, and a flag that
    turns a step off says so in its block."""

    def test_the_live_flags_open_their_blocks(self):
        ran = run_hand(self.survey, ["1 3"], exe=self.exe,
                       flags=("--no-chat", "--profile", "--no-labels",
                              "--classify-live", "--assemble-live"))
        shown = sf.visible(ran["screen"])
        self.assertRegex(shown, r"DATASETS\s+Now running data classification")
        self.assertRegex(shown, r"KEYS\s+Now finding dataset IDs and joins")
        self.assertIn("label proposals: you gave --no-labels", shown)
        self.assertNotIn("NOT RUN", shown)
        self.assertIn("READY for harmonization", shown)


class TestTheDuplicateBoxGoesBack(unittest.TestCase):
    def test_back_at_the_duplicate_box_goes_to_the_step(self):
        import assembly  # noqa: PLC0415
        import duplicate_agent  # noqa: PLC0415

        out = io.StringIO()
        with mock.patch.dict(os.environ, HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out,
                                         ask=sf.Script(["back"]))
        shown = prep_screen.AssemblyView(view, assembly, Path("S/Work/p"))
        view.open("KEYS")
        with self.assertRaises(blocks.Back):
            shown.duplicates_box(["a.dta"], duplicate_agent)


class TestTheExportsQuestion(unittest.TestCase):
    def test_the_exports_question_has_the_one_prompt_form(self):
        note = mock.Mock(ref="Doc/Technical/rows.csv",
                         detail="it has 400 rows and 12 columns",
                         folder="Technical")
        sources = mock.Mock(flagged=[note], left_out=[note])
        out = io.StringIO()
        script = sf.Script(["no"], out)
        with mock.patch.dict(os.environ, HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out, ask=script)
        view.open("LABELS")
        with tempfile.TemporaryDirectory() as tmp:
            kept = prep._ask_about_exports(
                Path(tmp), Path(tmp), Path(tmp) / "book.xlsx", sources,
                lambda by_hand, pilot: view.flag(pilot), view)
        self.assertIs(sources, kept)
        self.assertEqual(["Type yes to include them (Enter skips): no"],
                         [p.strip() for p in [script.prompts[0] + " no"]])
        self.assertNotIn("(y/n)", out.getvalue())
        self.assertIn("Include them?", out.getvalue())


class TestThePreviewCap(unittest.TestCase):
    def test_at_most_15_names_then_and_n_more(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out)
        view.open("LABELS")
        names = [(f"v{index}", "hh.dta") for index in range(1, 21)]
        view.label_preview(names, 20, "label-summary.md")
        shown = out.getvalue()
        self.assertIn("v15", shown)
        self.assertNotIn("v16", shown)
        self.assertIn("and 5 more (label-summary.md)", shown)


class TestBack(ThaCase):
    def test_back_at_the_label_question_returns_to_the_profile(self):
        ran = run_hand(self.survey, ["y", "back", "y", "no", "1 3"],
                       exe=self.exe)
        shown = sf.visible(ran["screen"])
        self.assertIn("back to the profile", shown)
        self.assertEqual(2, shown.count("Add the labels from the documents?"))
        prompts = [p.split(":")[0] for p in ran["prompts"]]
        self.assertEqual(["Type yes to build it (Enter skips)",
                          "Type yes to add labels (Enter skips)",
                          "Type yes to build it (Enter skips)",
                          "Type yes to add labels (Enter skips)",
                          "Type what to keep (3, 1 3, 2 3 or 1 2 3)"], prompts)

    def test_back_at_the_keep_rule_reruns_the_stata_check(self):
        ran = run_hand(self.survey, ["y", "yes", "back", "1 3"],
                       exe=self.exe)
        self.assertEqual(0, ran["code"], ran["screen"])
        self.golden("P8_back_keep_rules", ran["screen"][
            ran["screen"].index("ASSEMBLY"):])
        shown = sf.visible(ran["screen"])
        self.assertIn("back to the check run of Stata", shown)
        self.assertTrue((self.prep / "assembly" / "assembled.dta").is_file())
        plan = json.loads((self.prep / "assembly-plan.json")
                          .read_text(encoding="utf-8"))
        self.assertEqual([1, 3], plan["steps"][0]["keep"])

    def test_back_at_the_first_question_stays_there(self):
        ran = run_hand(self.survey, ["back", "y", "yes", "1 3"], exe=self.exe)
        shown = sf.visible(ran["screen"])
        self.assertIn("Back cannot go before this question", shown)
        self.assertEqual(2, shown.count("Build the variable profile "
                                        "workbook?"))

    def test_the_agent_question_does_not_go_back(self):
        real = prep.subprocess.run

        def chat_or_real(command, *args, **kwargs):
            if any("readiness_chat.py" in str(part) for part in command):
                return mock.Mock(returncode=0)
            return real(command, *args, **kwargs)

        chat = mock.patch.object(prep.subprocess, "run",
                                 side_effect=chat_or_real)
        ran = run_hand(self.survey, [*ANSWERS, "back", "no"], exe=self.exe,
                       patches=[chat], flags=())
        self.assertIn("Back cannot go before this question: the run is done.",
                      sf.visible(ran["screen"]))


class TestTheReviewQueue(unittest.TestCase):
    """P4: the review queue, one line for each item (option A5), with the
    prompt [a]ccept as written (option F5) and back inside the queue."""

    def setUp(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.book = tqr.build_workbook(Path(holder.name) / "book.xlsx")

    def run_queue(self, answers):
        out = io.StringIO()
        script = sf.Script(answers, out)
        with mock.patch.dict(os.environ, HAND):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out, ask=script)
        view.open("LABELS")
        # CHANGED (2026-10-09, approve all): ``done`` as prep gives it
        # (_review_questionnaire_label_proposals), for the line after the
        # write.
        result = review.review_and_apply(
            self.book, artifact=tqr.artifact(), ask=view.review_ask,
            say=lambda line: view.dim(" ".join(str(line).split())),
            show_items=view.review_items, is_yes=child_screen.is_yes,
            back_errors=(blocks.Back,),
            done=lambda line: view.done(" ".join(str(line).split())))
        return result, out.getvalue(), script

    def test_the_queue_matches_the_golden(self):
        # CHANGED (2026-10-09, approve all): the golden P4_label_queue
        # changes in three places, as the owner approved the mockup ("Yes,
        # as shown (Recommended)"). A count line and the first question,
        # which offers all, exact or Enter on two lines, replace "Type exact
        # to accept the 3 exact labels (Enter reviews each):". The ready
        # line says "(1 of them marked unsure)", because job has the
        # certainty medium. The line "ok Wrote 4 label decisions." follows
        # the typed yes. The counts of the result do not change.
        result, text, _ = self.run_queue(["exact", "a", "yes"])
        sf.golden(self, "P4_label_queue", sf.normalize(text))
        self.assertEqual({"accept": 4, "edit": 0, "reject": 0, "defer": 0},
                         result["counts"])

    def test_one_line_for_each_item_and_the_prompt_as_written(self):
        _, text, script = self.run_queue(["exact", "a", "yes"])
        self.assertRegex(text, r"1\s+person\.dta\s+age\s+Age in completed "
                               r"years\s+p\.8\s+exact")
        self.assertRegex(text, r"4\s+work\.dta\s+job\s+Description of main "
                               r"job\s+p\.8\s+to review")
        self.assertIn("work.dta / other: the proposals disagree. It stays "
                      "open.", text)
        self.assertNotIn("Questionnaire evidence", text)
        self.assertIn("[a]ccept, [e]dit, [r]eject, or Enter to defer:",
                      script.prompts[1])

    def test_back_returns_to_the_question_before_and_writes_nothing(self):
        result, text, script = self.run_queue(
            ["exact", "back", "", "a", "a", "a", "back", "r", "a", "yes"])
        # exact, then back at job: the exact question again, and Enter
        # reviews each; age a, region a, sex a, then back at job: sex
        # again, r; job a; the write question yes.
        self.assertEqual("applied", result["status"])
        decisions = {tuple(d["key"])[1]: d["action"]
                     for d in result["decisions"]}
        self.assertEqual("reject", decisions["sex"])
        self.assertEqual("accept", decisions["job"])
        self.assertEqual(10, len(script.prompts))

    def test_back_at_the_first_question_goes_to_the_caller(self):
        with self.assertRaises(blocks.Back):
            self.run_queue(["back"])

    def test_all_at_the_first_question_then_the_typed_yes(self):
        # Added (2026-10-09, approve all). Owner, 2026-10-09: "there
        # should be an option to approve all."
        result, text, script = self.run_queue(["all", "yes"])
        # (W) one answer accepts the 4 labels; the typed yes still writes.
        self.assertEqual({"accept": 4, "edit": 0, "reject": 0, "defer": 0},
                         result["counts"])
        self.assertEqual(2, len(script.prompts))
        self.assertIn("Ready to record 4 accepted (1 of them marked unsure)",
                      text)
        self.assertIn("ok Wrote 4 label decisions.", text)

    def test_all_then_no_writes_nothing(self):
        before = self.book.read_bytes()
        result, text, _ = self.run_queue(["all", "no"])
        # (C) without the typed yes, nothing is written.
        self.assertEqual("not_confirmed", result["status"])
        self.assertEqual(before, self.book.read_bytes())
        self.assertNotIn("Wrote", text)


class TestTheLabelFillLine(unittest.TestCase):
    """The live line of the label fill (prep_screen.LabelFillProgress), with
    a fake clock. Added (2026-10-09, labels progress). Owner, 2026-10-09:
    "maybe it should provide update on wahts happening like whats in the
    section agents...". The numbers are invented."""

    def view(self, *, styled=False, env=None):
        out = sf.Tty() if styled else io.StringIO()
        with mock.patch.dict(os.environ, {**HAND, **(env or {})}):
            view = prep_screen.PilotView(Path("S"), Path("S/Work/p"),
                                         stream=out)
        view.open("LABELS")
        return view, out

    def display(self, view, clock):
        return prep_screen.LabelFillProgress(
            view, clock=clock, stamp=lambda: "12:01:10").start()

    @staticmethod
    def clock():
        held = {"now": 500.0}

        def now():
            return held["now"]

        def advance(seconds):
            held["now"] += seconds

        now.advance = advance
        return now

    def lines(self, out):
        return [line.rstrip() for line in sf.visible(out.getvalue()).splitlines()
                if line.strip()]

    def test_fill_start_returns_the_display(self):
        view, _ = self.view()
        shown = view.fill_start()
        # (W) the fill gets the display. (C) the old words are gone.
        self.assertIsInstance(shown, prep_screen.LabelFillProgress)
        self.assertNotIn(child_screen.WAITING, " ".join(shown.parts()))
        shown.stop()

    def test_the_line_names_the_batch_the_request_and_the_step(self):
        view, _ = self.view()
        clock = self.clock()
        shown = self.display(view, clock)
        shown.fill_planned(74, 4, 20)
        shown.batch_started(2, 4)
        shown.tell(phase="signing in")
        clock.advance(3)
        self.assertEqual(["batch 2 of 4", "signing in (0:03)"], shown.parts())
        shown.tell(phase="preparing the request")
        shown.tell(waiting=3)
        clock.advance(42)
        # (W) the request in flight with its seconds.
        self.assertEqual(["batch 2 of 4", "request 3",
                          "waiting for the gateway (0:42)"], shown.parts())
        shown.tell(tokens=120)
        shown.tell(waiting=0)
        shown.tell(action="reading pages 12-15 of q.pdf")
        clock.advance(7)
        self.assertEqual(["batch 2 of 4", "request 3",
                          "reading pages 12-15 of q.pdf (0:07)"],
                         shown.parts())
        # (C) a step told again keeps its seconds.
        shown.tell(action="reading pages 12-15 of q.pdf")
        clock.advance(1)
        self.assertEqual("reading pages 12-15 of q.pdf (0:08)",
                         shown.parts()[-1])
        # (W) the next batch starts from request 0 and no step.
        shown.batch_started(3, 4)
        self.assertEqual(["batch 3 of 4", "0:00"], shown.parts())

    def test_the_plain_form_prints_each_step_with_the_clock_time(self):
        view, out = self.view()
        clock = self.clock()
        shown = self.display(view, clock)
        shown.fill_planned(74, 4, 20)
        shown.batch_started(1, 4)
        shown.tell(phase="signing in")
        shown.tell(waiting=1)
        clock.advance(70)
        shown.tell(tokens=10)
        shown.tell(waiting=0)
        shown.tell(action="checking the labels")
        shown.batch_ended(1, 4, 18, 2)
        clock.advance(65)
        shown.batch_started(3, 4)
        clock.advance(65)
        shown.batch_failed(3, 4, "GatewayError")
        shown.batch_not_run(4, 4)
        shown.fill_ended(18, 2, 40, 1, 4, 9)
        self.assertEqual([
            "LABELS",
            "12:01:10    74 variables need labels: 4 batches of up to 20.",
            "12:01:10    batch 1 of 4, signing in",
            "12:01:10    batch 1 of 4, request 1, waiting for the gateway",
            "12:01:10    batch 1 of 4, request 1, checking the labels",
            "12:01:10    ok batch 1 of 4: 18 labels proposed, 2 not found (1:10)",
            "12:01:10    flag batch 3 of 4 stopped: GatewayError (1:05)",
            "12:01:10    flag batch 4 of 4 did not run: the batches before it "
            "stopped.",
            "12:01:10    flag Labels done: 18 proposed, 2 not found, 1 "
            "conflict, 40 in stopped batches, 4 batches, 9 requests (3:20)",
        ], self.lines(out))

    def test_a_quiet_screen_adds_the_clock_time_once(self):
        view, out = self.view(env={"GLD_PILOT": "1"})
        shown = self.display(view, self.clock())
        shown.batch_started(1, 2)
        shown.tell(phase="signing in")
        lines = self.lines(out)
        # (C) the screen stamps the line, and the display adds no stamp.
        self.assertRegex(lines[-1], r"^\d\d:\d\d:\d\d {13}batch 1 of 2, "
                                    r"signing in$")
        self.assertNotIn("12:01:10", out.getvalue())

    def test_the_sign_in_hint_prints_one_line(self):
        import questionnaire_label_session  # it puts harmonization on the path

        section_session = questionnaire_label_session.section_session
        view, out = self.view()
        shown = self.display(view, self.clock())
        shown.batch_started(1, 1)
        shown.tell(phase="signing in")
        shown.tell(notice=section_session.SIGN_IN_HINT)
        # (W) the hint is one plain line; the step stays "signing in".
        self.assertEqual("12:01:10    " + section_session.SIGN_IN_HINT,
                         self.lines(out)[-1])
        self.assertEqual(["batch 1 of 1", "signing in (0:00)"], shown.parts())

    def test_no_batch_says_so(self):
        view, out = self.view()
        shown = self.display(view, self.clock())
        shown.fill_planned(0, 0, 20)
        shown.fill_ended(0, 0, 0, 0, 0, 0)
        # (C) no batch line and no step line.
        self.assertEqual([
            "LABELS",
            "12:01:10    No variable needs a label from the documents.",
            "12:01:10    ok Labels done: 0 proposed, 0 not found, 0 batches, "
            "0 requests (0:00)"], self.lines(out))

    def test_the_styled_line_keeps_the_marks_above_it(self):
        view, out = self.view(styled=True)
        clock = self.clock()
        shown = self.display(view, clock)
        self.assertIsNotNone(view.live)
        shown.batch_started(1, 4)
        shown.tell(phase="signing in")
        shown.tell(waiting=1)
        clock.advance(45)
        shown.batch_ended(1, 4, 18, 2)
        shown.fill_ended(18, 2, 0, 0, 4, 1)
        text = sf.visible(out.getvalue())
        # (W) the live line redraws in place, and the marks stay.
        self.assertIn("▶ batch 1 of 4 · request 1 · waiting for the gateway",
                      text)
        self.assertIn("✓ batch 1 of 4: 18 labels proposed, 2 not found (0:45)",
                      text)
        self.assertIn("✓ Labels done: 18 proposed, 2 not found, 4 batches, "
                      "1 request (0:45)", text)
        # (C) no plain step line, and the live line is gone at the end.
        self.assertNotIn("batch 1 of 4, signing in", text)
        self.assertIsNone(view.live)

    def test_a_long_step_is_cut_to_the_window(self):
        view, _ = self.view()
        clock = self.clock()
        shown = self.display(view, clock)
        shown.batch_started(1, 4)
        shown.tell(action="reading pages 1-48 of " + "a" * 80 + ".pdf")
        with mock.patch.dict(os.environ, {"COLUMNS": "60"}):
            parts = shown.text_parts()
        # (W) the step gets shorter. (C) a short line is not cut.
        self.assertTrue(parts[-1].endswith("..."))
        self.assertLessEqual(len(" · ".join(parts)), 54)
        shown.tell(action="reading pages 1-2 of q.pdf")
        self.assertEqual("reading pages 1-2 of q.pdf (0:00)",
                         shown.text_parts()[-1])


if __name__ == "__main__":
    unittest.main()
