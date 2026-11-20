"""harmonization-readiness on the vertical screen (readiness_blocks).

The screens of BRAINSTORM section 3 (scratchpad/minimal of session
9c95aadc), in the layout of mockups-vertical.html, as goldens: the messy
survey (M4), the clean survey (C1), no model connection (G1), the
doc-review box (M3), the blocked doc-review (M2), and the conversion flow
with back. The owner's words that each test holds:

* "can we make this less horizontal, more veritcal.?" - one fact a line;
* "ok no need semd cost gateway, sends, can change...  just say type yes
  to open it...." - the agent questions;
* "it should ask, would you like to convert income.csv to Stata? If no,
  then it should say, would you like to put this file to
  Data/Original/Archive? Then yes would do that. No, then would ask to
  spawn the agent." - the conversion flow;
* "we need a back feature so if we make a mistake, we can go back.".

Both directions are tested: the screen says what it must, and a line
that must stay (a consent fact, a stop) is still there. No test calls a
model: the fixture classifier replays invented answers, and the agents
and the chat are refused. data-check and the converter run as the real
commands; the conversion tests need Stata (GLD_STATA_EXE).
"""
from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

import readiness_blocks as rb  # noqa: E402
import run_readiness  # noqa: E402
import runlog  # noqa: E402
import screen_fixtures as sf  # noqa: E402

TOOLS = ("preview_rows", "tabulate_column", "describe_dataset",
         "value_shapes", "read_document", "inspect_file")


def run(case, survey_kind: str, answers, *flags, backend="wb_gateway",
        responses=None, styled=False, extra=None):
    """One run of harmonization-readiness. Returns (screen, script, root,
    survey)."""
    holder = tempfile.TemporaryDirectory()
    case.addCleanup(holder.cleanup)
    root = Path(holder.name)
    if survey_kind == "clean":
        survey = sf.clean_survey(root)
    elif survey_kind == "renamed":
        survey = sf.renamed_survey(root)
    else:
        survey = sf.messy_survey(root, readme=survey_kind == "messy+readme")
    if extra is not None:
        extra(survey)
    stream = sf.Tty() if styled else None
    with sf.readiness_run(answers, responses=(sf.MSY_RESPONSES
                                              if responses is None
                                              else responses),
                          root=root, backend=backend,
                          stream=stream) as (out, script):
        argv = ["run_readiness.py", str(survey), *flags]
        if backend is not None and "--sign-in" not in flags:
            argv += ["--sign-in", "desktop"]
        sys.argv = argv
        try:
            run_readiness.main()
            code = 0
        except SystemExit as exc:
            code = exc.code
    case.assertIn(code, (0, None), out.getvalue())
    return out.getvalue(), script, root, survey


def master(survey: Path) -> Path:
    return next(survey.glob("*_V01_M"))


class TestTheMessySurvey(unittest.TestCase):
    """M4: --docs-live, --no-convert, a ReadMe, two filings, one memo."""

    ANSWERS = ["no", "no", "y", "y"]

    def test_the_screen_matches_the_golden(self):
        # CHANGED (2026-10-03, verifier round 1, item 3): the golden gets
        # the line "sent            3 (billable)" in the DOCUMENTS block.
        # The owner kept the cost word of a paid step: "Yes label fill
        # should say this is billable. Thats it no need to detail.", and
        # the brief keeps "every consent fact that the owner did not
        # remove". The M4 mock says "3 sent (billable, --docs-live)".
        screen, _, root, _ = run(self, "messy+readme", self.ANSWERS,
                                 "--docs-live", "--no-convert")
        sf.golden(self, "R1_messy_M4", sf.normalize(screen, root))

    def test_docs_live_keeps_the_billable_fact(self):
        screen, _, _, _ = run(self, "messy+readme", self.ANSWERS,
                              "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        block = shown[shown.index("DOCUMENTS"):shown.index("NOT READY")]
        self.assertIn("sent            3 (billable)", block)
        self.assertIn("You gave --docs-live, so doc-review runs with no "
                      "question.", block)

    def test_the_blocks_come_in_the_order_of_the_mockup(self):
        screen, _, _, _ = run(self, "messy+readme", self.ANSWERS,
                              "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        order = [shown.index(text) for text in (
            "GLD READINESS - MSY_2024_LFS", "SIGN-IN", "DATA        REVIEW",
            "DOCUMENTS", "NOT READY for harmonization-prep", "details  ")]
        self.assertEqual(sorted(order), order)

    def test_the_data_agent_shows_with_a_finding_and_says_no_tool(self):
        screen, script, _, _ = run(self, "messy+readme", self.ANSWERS,
                                   "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        # CHANGED (2026-11-20): the owner named the chat of the data block
        # the data prep agent on 2026-11-19. The assert held "data agent".
        self.assertIn("data prep agent", shown)
        # Option B3: the tool list stays in SECURITY.md only.
        for tool in TOOLS:
            self.assertNotIn(tool, shown)
        for word in ("BILLABLE", "World Bank gateway", "confirmation "
                     "required", "Yes, y or yeah"):
            self.assertNotIn(word, shown)
        self.assertEqual("Type yes to open it (Enter skips):",
                         script.prompts[0])

    def test_the_actions_come_before_the_doc_agent_question(self):
        screen, script, _, _ = run(self, "messy+readme", self.ANSWERS,
                                   "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        # Option B5.
        self.assertLess(shown.index("1  Doc/annual report.pdf"),
                        shown.index("doc agent"))
        self.assertLess(shown.index("doc agent"), shown.index("File 1?"))
        self.assertEqual(["Type yes to open it (Enter skips):",
                          "Type yes to open it (Enter skips):",
                          "File 1? (y/n):", "File 2? (y/n):"],
                         script.prompts)

    def test_each_filing_says_its_outcome_once_and_no_recap_follows(self):
        screen, _, _, survey = run(self, "messy+readme", self.ANSWERS,
                                   "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        self.assertEqual(1, shown.count("filed annual report.pdf as "
                                        "MSY_2024_LFS_AR-Main.pdf"))
        for old in ("Done this session:", "Still pending:",
                    "=== GLD document-review", "Review table (md)",
                    "Doc check for MSY_2024_LFS"):
            self.assertNotIn(old, shown)
        self.assertTrue((master(survey) / "Doc" / "Technical"
                         / "MSY_2024_LFS_AR-Main.pdf").is_file())

    def test_the_closing_lists_every_open_item_and_nothing_settled(self):
        screen, _, _, _ = run(self, "messy+readme", self.ANSWERS,
                              "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        closing = shown[shown.index("NOT READY for harmonization-prep"):]
        self.assertIn("Keep one of hh_roster.dta and hh_roster (1).dta.",
                      closing)
        self.assertIn("Convert income.csv. Run again without --no-convert.",
                      closing)
        self.assertIn("Decide what memo.pdf is.", closing)
        # The filed documents are settled, so they are no item.
        self.assertNotIn("annual report.pdf", closing)
        self.assertIn("details  MSY_2024_LFS_V01_M_V01_A_GLD/Work/"
                      "harmonization-readiness/", closing)

    def test_the_screen_ends_with_the_verdict_and_opens_no_chat(self):
        # Added 2026-11-20. The owner asked on 2026-11-19 to remove the
        # CHAT block after the verdict. The person said no to the data
        # prep agent, so the run opens no chat at all.
        screen, script, _, _ = run(self, "messy+readme", self.ANSWERS,
                                   "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        self.assertNotIn("CHAT", shown)
        self.assertNotIn("readiness chat", shown)
        self.assertNotIn("Type exit", shown)
        self.assertEqual([], script.refused)
        self.assertTrue(shown.rstrip().endswith(
            "details  MSY_2024_LFS_V01_M_V01_A_GLD/Work/"
            "harmonization-readiness/"), shown[-300:])

    def test_a_yes_opens_only_the_data_prep_agent(self):
        # Added 2026-11-20. A yes opens the data prep agent one time, with
        # --stage readiness. No second chat opens after the verdict.
        screen, script, _, _ = run(self, "messy+readme",
                                   ["yes", "no", "y", "y"],
                                   "--docs-live", "--no-convert")
        self.assertEqual(1, len(script.refused), script.refused)
        command = script.refused[0]
        self.assertTrue(command[1].endswith("readiness_chat.py"), command)
        self.assertEqual("readiness",
                         command[command.index("--stage") + 1])
        self.assertNotIn("CHAT", sf.visible(screen))

    def test_one_fact_a_line_and_no_dot_join_in_the_blocks(self):
        screen, _, _, _ = run(self, "messy+readme", self.ANSWERS,
                              "--docs-live", "--no-convert", styled=True)
        for line in sf.visible(screen).splitlines():
            if line.startswith(("GLD READINESS", "│")):
                continue
            self.assertNotIn(" · ", line, line)

    def test_the_styled_screen_has_the_blue_labels_and_box(self):
        screen, _, _, _ = run(self, "messy+readme", self.ANSWERS,
                              "--docs-live", "--no-convert", styled=True)
        # CHANGED (2026-10-02, landing of the screens build): the blue is
        # "\x1b[36m", the theme color "c" of the harmonization card, in
        # place of "\x1b[94m". The test still asserts the labels and the box
        # in that blue, and that the old code is gone. Owner, 2026-10-02:
        # "no i like the blue" and "i like how we organized the harmonization
        # console, maybe we can align".
        self.assertIn("\x1b[36mDATA        \x1b[0m", screen)
        self.assertIn("\x1b[36mDOCUMENTS   \x1b[0m", screen)
        self.assertIn("\x1b[36m╭", screen)
        self.assertNotIn("\x1b[94m", screen)
        # Red marks a stop: the verdict NOT READY here.
        self.assertIn("\x1b[31m✗ NOT READY", screen)


class TestBackInDocReview(unittest.TestCase):
    """Back between the questions of doc-review (run_full)."""

    def test_back_at_file_2_asks_file_1_again(self):
        screen, script, _, survey = run(
            self, "messy+readme", ["no", "no", "y", "back", "y", "y"],
            "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        self.assertIn("back to action 1", shown)
        self.assertEqual(["File 1? (y/n):", "File 2? (y/n):", "File 1? (y/n):",
                          "File 2? (y/n):"], script.prompts[2:])
        self.assertTrue((master(survey) / "Doc" / "Questionnaires"
                         / "MSY_2024_LFS_Q-Household.pdf").is_file())

    def test_a_no_then_back_files_the_document_after_all(self):
        screen, _, _, survey = run(
            self, "messy+readme", ["no", "no", "n", "back", "y", "y"],
            "--docs-live", "--no-convert")
        self.assertTrue((master(survey) / "Doc" / "Technical"
                         / "MSY_2024_LFS_AR-Main.pdf").is_file())
        self.assertNotIn("annual report.pdf", sf.visible(screen)[
            sf.visible(screen).index("NOT READY"):])

    def test_back_at_file_1_asks_the_doc_agent_again(self):
        screen, script, _, _ = run(
            self, "messy+readme", ["no", "no", "back", "no", "y", "y"],
            "--docs-live", "--no-convert")
        self.assertIn("back to the doc agent question", sf.visible(screen))
        self.assertEqual(["Type yes to open it (Enter skips):",
                          "Type yes to open it (Enter skips):",
                          "File 1? (y/n):",
                          "Type yes to open it (Enter skips):",
                          "File 1? (y/n):", "File 2? (y/n):"], script.prompts)

    def test_back_at_the_doc_agent_returns_to_the_data_agent(self):
        screen, script, _, _ = run(
            self, "messy+readme", ["no", "back", "no", "no", "y", "y"],
            "--docs-live", "--no-convert")
        shown = sf.visible(screen)
        # CHANGED (2026-11-20): the agent has the name "data prep agent"
        # (owner, 2026-11-19). The two asserts held "data agent".
        self.assertIn("back to the data prep agent question", shown)
        self.assertEqual(2, shown.count("data prep agent\n"))
        self.assertEqual("File 2? (y/n):", script.prompts[-1])

    def test_back_at_the_doc_agent_after_the_box_asks_the_box_again(self):
        screen, script, _, _ = run(
            self, "messy+readme", ["no", "yes", "back", "no"],
            "--no-convert")
        shown = sf.visible(screen)
        self.assertIn("back to the doc-review question", shown)
        self.assertEqual(2, shown.count("billable step: classify the "
                                        "documents"))


class TestTheCleanSurvey(unittest.TestCase):
    def test_the_screen_matches_the_golden_and_is_ready(self):
        screen, script, root, survey = run(self, "clean", ["y"],
                                           "--no-chat", responses={})
        sf.golden(self, "R2_clean_C1", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertIn("READY for harmonization-prep", shown)
        self.assertNotIn("NOT READY", shown)
        self.assertIn('next     harmonization-prep "CLN_2024_LFS"', shown)
        # Option B2: no finding, so no data agent question. CHANGED
        # (2026-11-20): the question has the name "data prep agent" now,
        # so the test also asserts that the new name is absent.
        self.assertNotIn("data agent", shown)
        self.assertNotIn("data prep agent", shown)
        self.assertEqual(["Type yes to copy (Enter skips):"], script.prompts)
        self.assertTrue((survey / "CLN_2024_LFS_V01_M_V01_A_GLD" / "Doc"
                         / "Questionnaires"
                         / "CLN_2024_LFS_Q-Household.pdf").is_file())

    def test_an_unread_subfolder_shows_in_the_block_and_the_closing(self):
        # Verifier round 1, item 1: the DOCUMENTS block said REVIEW with
        # no reason, and the closing listed the data item only.
        def extra(survey: Path) -> None:
            other = master(survey) / "Doc" / "Other"
            other.mkdir()
            shutil.copy2(sf.DOCS / "mystery_document.pdf",
                         other / "notes.pdf")
            stata = master(survey) / "Data" / "Stata"
            shutil.copy2(stata / "hh_roster.dta", stata / "hh_roster (1).dta")

        screen, _, _, _ = run(self, "clean", [], "--no-chat", responses={},
                              extra=extra)
        shown = sf.visible(screen)
        said = ("1 Doc subfolder(s) were not read: Doc/Other. Move their "
                "files to the top of Doc, so that doc-review reads them.")
        block = shown[shown.index("DOCUMENTS"):shown.index("NOT READY")]
        # CHANGED (2026-10-27, check audit): the block said REVIEW. An
        # unread subfolder is a flag now: the doc check files the other
        # documents, the state is OK, and the block shows the flag line.
        # The owner: "checks flag, never block".
        self.assertNotIn("REVIEW", block)
        self.assertIn("flag " + said, " ".join(block.split()))
        closing = shown[shown.index("NOT READY"):]
        self.assertIn("Keep one of hh_roster.dta and hh_roster (1).dta.",
                      closing)
        self.assertIn(said, " ".join(closing.split()))

    def test_a_filed_folder_runs_doc_review_free_and_asks_nothing(self):
        screen, _, _, _ = run(self, "clean", [""], "--no-chat",
                              responses={})
        shown = sf.visible(screen)
        self.assertIn("doc-review sends nothing to the model, so it asks "
                      "nothing.", shown)
        self.assertNotIn("billable step: classify the documents", shown)


class TestNoModelConnection(unittest.TestCase):
    """G1: the free run of this machine."""

    def test_the_screen_matches_the_golden(self):
        screen, script, root, _ = run(self, "messy", [], "--no-convert",
                                      backend=None)
        sf.golden(self, "R3_no_connection_G1", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertEqual(1, shown.count("The model connection is not set up"))
        self.assertIn("DOCUMENTS   NOT RUN", shown)
        self.assertIn("Classify the documents. Run harmonization-readiness "
                      "--configure first.", shown)
        self.assertEqual([], script.prompts)


class TestTheDocReviewBox(unittest.TestCase):
    """M3: the billable box of doc-review, and F2: the subfolder files it
    sends are counted."""

    @staticmethod
    def misnamed(survey: Path) -> None:
        shutil.copy2(sf.DOCS / "GEO_2024_LFS_occupation_codes.pdf",
                     master(survey) / "Doc" / "Technical"
                     / "occupation codes.pdf")

    def test_the_box_counts_every_file_it_sends(self):
        screen, script, root, _ = run(self, "messy+readme", ["no", "no"],
                                      "--no-convert", "--no-chat",
                                      extra=self.misnamed)
        sf.golden(self, "R6_consent_box_M3", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertIn("4 documents to classify", shown)
        self.assertIn("It sends the 3 documents at the top of Doc, and 1",
                      shown)
        self.assertIn("file in its subfolders whose names do not follow the",
                      shown)
        self.assertIn("for each document, 24 at most.", shown)
        self.assertIn("Filing asks its own yes. Nothing is filed before", shown)
        self.assertIn("Back cannot undo this step: the model calls are spent.",
                      shown)
        self.assertEqual("Type yes to run it (Enter skips):",
                         script.prompts[-1])
        # A no: nothing was classified, and the closing says why.
        self.assertIn("Classify the documents. You said no to doc-review "
                      "this run.", shown)

    def test_with_no_misnamed_file_the_box_names_the_top_only(self):
        screen, _, _, _ = run(self, "messy+readme", ["no", "no"],
                              "--no-convert", "--no-chat")
        shown = sf.visible(screen)
        self.assertIn("It sends the 3 documents at the top of Doc.", shown)
        self.assertNotIn("subfolders", shown)

    def test_the_box_has_no_second_billable_fact(self):
        # The box says billable in its title. The fact line of
        # --docs-live does not repeat it.
        screen, _, _, _ = run(self, "messy+readme", ["no", "no"],
                              "--no-convert", "--no-chat")
        shown = sf.visible(screen)
        self.assertIn("billable step: classify the documents", shown)
        self.assertNotIn("(billable)", shown)

    def test_documents_sent_follows_the_rule_of_intake(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        survey = sf.messy_survey(Path(holder.name), readme=True)
        self.misnamed(survey)
        doc = master(survey) / "Doc"
        # A file filed under its convention name is not sent.
        shutil.copy2(sf.DOCS / "GEO_2024_LFS_annual_report_2024.pdf",
                     doc / "Technical" / "MSY_2024_LFS_AR-Old.pdf")
        self.assertEqual((3, 1), rb.documents_sent(doc))


class TestTheBlockedDocReview(unittest.TestCase):
    """M2: no ReadMe. The fix stays on the screen and in the closing."""

    def test_the_screen_matches_the_golden(self):
        # CHANGED (2026-10-03, verifier round 1, item 3): the golden gets
        # the line "sent            3 (billable)", as R1_messy_M4 does.
        # CHANGED (2026-10-09, ReadMe writer): the golden gets the ReadMe
        # offer after the screen. The second "no" of the script answers it,
        # so nothing is written and the batch stays blocked.
        # CHANGED (2026-10-27, check audit): the missing ReadMe blocked the
        # batch, and nothing was filed. It is a flag now: the state is
        # REVIEW (memo.pdf waits for a person), the flag names the ReadMe,
        # and the run goes on to the doc agent and the two renames. The
        # script ends there, so the renames are skipped. The golden name
        # stays, so the history of the screen stays readable. The owner:
        # "checks flag, never block".
        screen, _, root, _ = run(self, "messy", ["no", "no"], "--docs-live",
                                 "--no-convert", "--no-chat")
        sf.golden(self, "R4_blocked_M2", sf.normalize(screen, root))
        shown = sf.visible(screen)
        joined = " ".join(shown.split())
        self.assertIn("not written. The missing ReadMe stays a flag.", shown)
        self.assertIn("DOCUMENTS", shown)
        self.assertNotIn("BLOCKED", shown)
        self.assertNotIn("Nothing is filed until", joined)
        self.assertIn("flag The provenance ReadMe is missing. Write Where is "
                      "this data from - ReadMe.txt in Doc/Technical. The doc "
                      "check can file the other documents without it.",
                      joined)
        self.assertIn("File 1? (y/n):", shown)


class TestTheRenamesAndTheCopy(unittest.TestCase):
    """G2 of BRAINSTORM section 3.3: four renames in the Doc subfolders,
    then the copy into the adaptation folder. Verifier round 1, item 4.

    CHANGED (2026-10-20, exact mirror): the copy kept the old names in the
    adaptation folder, and the closing told the person to remove them by
    hand. Now the yes moves the old names to the Archive of their folder,
    so the adaptation holds only the names of the master and the closing
    has no item. The question names the four old names before the yes.
    The owner, 2026-10-20: "Yes exact mirror"."""

    ANSWERS = ["no", "y", "y", "y", "y", "y"]
    OLD = ("The adaptation folder keeps the 4 documents under their old "
           "names too. Remove the old names by hand.")

    def renamed(self, answers, extra=None):
        return run(self, "renamed", answers, "--docs-live", "--no-chat",
                   responses=sf.GEO_RESPONSES, extra=extra)

    def test_the_screen_matches_the_golden(self):
        # CHANGED (2026-10-20, exact mirror): the golden R8_renames_copy_G2
        # and the assertions below. The question names the 4 old names
        # that move to the Archive, the block says "moved 4 old file(s) to
        # the Archive", and the old-names flag and the closing item are
        # gone (assertNotIn instead of a count of 1). The old names are in
        # the Archive of their folder, not beside the new names. The words
        # "in the adaptation only" now name each old name that moves, so
        # the check that no file stays is on "left untouched".
        screen, script, root, survey = self.renamed(self.ANSWERS)
        sf.golden(self, "R8_renames_copy_G2", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertEqual(["Type yes to open it (Enter skips):",
                          "File 1? (y/n):", "File 2? (y/n):",
                          "File 3? (y/n):", "File 4? (y/n):",
                          "Type yes to copy (Enter skips):"], script.prompts)
        block = shown[shown.index("Copy Doc into"):shown.index("READY for")]
        self.assertIn("copied 4", block)
        self.assertIn("moved 4 old file(s) to the Archive", block)
        flat = " ".join(block.split())
        for old, (folder, _, _, _) in sf.GEO_RENAMES.items():
            self.assertIn("in the adaptation only, moves to the Archive: "
                          f"{folder}/{old}", flat)
        self.assertNotIn(self.OLD, flat)
        closing = shown[shown.index("READY for harmonization-prep"):]
        self.assertNotIn(self.OLD, " ".join(closing.split()))
        self.assertNotIn("left untouched", shown)
        # Nothing is deleted: each old name is in the Archive of its
        # folder, and the new name is in the folder.
        kept = survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc"
        for old, (folder, _, _, _) in sf.GEO_RENAMES.items():
            self.assertFalse((kept / folder / old).exists(), old)
            self.assertEqual(1, len(list((kept / folder / "Archive")
                                         .glob(f"*/{old}"))), old)
        self.assertTrue((kept / "Questionnaires"
                         / "GEO_2024_LFS_Q-Main.pdf").is_file())

    def test_a_no_to_the_copy_has_no_old_names_item(self):
        screen, _, _, _ = self.renamed(["no", "y", "y", "y", "y", "no"])
        shown = " ".join(sf.visible(screen).split())
        self.assertNotIn("under their old names", shown)
        self.assertIn("Copy the settled Doc into the _A_GLD folder.", shown)

    def test_a_file_there_only_that_is_no_old_name_moves_too(self):
        # CHANGED (2026-10-20, exact mirror): the test was
        # test_a_file_there_only_that_is_no_old_name_keeps_its_line. It said
        # that Technical/extra.pdf stays with one "left untouched" line,
        # and that the old-names flag shows. Now extra.pdf is named with
        # the old names before the yes and moves to the Archive with them,
        # and no old-names flag shows.
        def extra(survey: Path) -> None:
            shutil.copy2(sf.DOCS / "mystery_document.pdf",
                         survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc"
                         / "Technical" / "extra.pdf")

        screen, _, _, survey = self.renamed(self.ANSWERS, extra=extra)
        shown = " ".join(sf.visible(screen).split())
        self.assertIn("in the adaptation only, moves to the Archive: "
                      "Technical/extra.pdf", shown)
        self.assertEqual(5, shown.count("in the adaptation only"))
        self.assertIn("moved 5 old file(s) to the Archive", shown)
        self.assertNotIn("left untouched", shown)
        self.assertNotIn(self.OLD, shown)
        technical = survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc" \
            / "Technical"
        self.assertFalse((technical / "extra.pdf").exists())
        self.assertEqual(1, len(list(technical.glob("Archive/*/extra.pdf"))))

    def test_a_run_after_the_copy_has_no_old_names_item(self):
        _, _, root, survey = self.renamed(self.ANSWERS)
        with sf.readiness_run([], responses=sf.GEO_RESPONSES,
                              root=root) as (out, script):
            sys.argv = ["run_readiness.py", str(survey), "--docs-live",
                        "--no-chat", "--sign-in", "desktop"]
            with self.assertRaises(SystemExit) as ended:
                run_readiness.main()
        self.assertIn(ended.exception.code, (0, None))
        shown = sf.visible(out.getvalue())
        # Every document is filed and copied, so the run asks nothing.
        self.assertEqual([], script.prompts)
        self.assertNotIn("Copy Doc into", shown)
        # CHANGED (2026-10-20, exact mirror): the closing kept the
        # old-names item (assertIn). The copy moved the old names to the
        # Archive, so the adaptation keeps no old name and the closing has
        # no item (assertNotIn). The test was
        # test_a_run_after_the_copy_keeps_the_item.
        closing = shown[shown.index("READY for harmonization-prep"):]
        self.assertNotIn(self.OLD, " ".join(closing.split()))


@unittest.skipUnless(sf.stata_exe(), "the conversion needs Stata")
class TestTheConversionFlowAndBack(unittest.TestCase):
    """The conversion flow of the owner, and back with its undo."""

    def test_no_yes_back_no_and_the_undo(self):
        # convert: no; archive: yes; data agent: back (undoes the move);
        # archive: no; data agent: no; doc-review: no.
        screen, script, root, survey = run(
            self, "messy+readme", ["no", "yes", "back", "no", "no", "no"])
        sf.golden(self, "R5_conversion_back", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertIn("Convert income.csv to Stata?", shown)
        self.assertIn("Back cannot undo the conversion: Stata writes a new "
                      ".dta.", shown)
        self.assertIn("moved to Data/Original/Archive/income.csv", shown)
        self.assertIn("undone: income.csv is back in Data/Original", shown)
        # CHANGED (2026-11-20): the new name of the agent (owner,
        # 2026-11-19). The assert held "data agent about income.csv".
        self.assertIn("data prep agent about income.csv", shown)
        original = master(survey) / "Data" / "Original"
        self.assertTrue((original / "income.csv").is_file())
        self.assertFalse((original / "Archive" / "income.csv").exists())
        entries = list(runlog.read_entries(
            survey / "MSY_2024_LFS_V01_M_V01_A_GLD" / "Work"
            / "harmonization-readiness" / "metadata" / "data_log.jsonl"))
        moves = [entry for entry in entries if entry.get("kind") == "moved"]
        self.assertEqual(2, len(moves))
        self.assertEqual("undone with back", moves[1]["why"])
        self.assertTrue(moves[0]["to"].endswith("Archive/income.csv"))
        self.assertIn("Convert income.csv, or move it to Data/Original/"
                      "Archive.", shown)
        self.assertEqual(["Type yes to convert (Enter skips):",
                          "Type yes to move it (Enter skips):",
                          "Type yes to open it (Enter skips):",
                          "Type yes to move it (Enter skips):",
                          "Type yes to open it (Enter skips):",
                          "Type yes to run it (Enter skips):"],
                         script.prompts)

    def test_a_conversion_and_a_blocked_doc_review_match_the_golden(self):
        # M2 of BRAINSTORM section 3.3: the conversion, then doc-review
        # BLOCKED for the ReadMe.
        # CHANGED (2026-10-03, verifier round 1, item 3): the golden gets
        # the line "sent            3 (billable)", as R1_messy_M4 does.
        # CHANGED (2026-10-09, ReadMe writer): the golden gets the ReadMe
        # offer after the screen. The "no" of the script answers it, so
        # nothing is written and the batch stays blocked.
        # CHANGED (2026-10-27, check audit): the missing ReadMe is a flag
        # now, so the golden shows the flag and the two renames after it.
        # The assertion "No ReadMe." was the first words of the old block
        # line. The flag says the same thing now.
        screen, _, root, _ = run(self, "messy", ["yes", "no"], "--docs-live",
                                 "--no-chat")
        sf.golden(self, "R7_convert_blocked_M2", sf.normalize(screen, root))
        shown = sf.visible(screen)
        self.assertIn("converted to Data/Stata/income.dta", shown)
        self.assertIn("flag The provenance ReadMe is missing.", shown)

    def test_a_yes_converts_and_back_cannot_undo_it(self):
        screen, _, _, survey = run(self, "messy+readme",
                                   ["yes", "back", "no", "no"])
        shown = sf.visible(screen)
        self.assertIn("converted to Data/Stata/income.dta", shown)
        self.assertIn("data-check agrees", shown)
        self.assertIn("Back cannot go before this question: income.csv was "
                      "converted", shown)
        self.assertTrue((master(survey) / "Data" / "Stata"
                         / "income.dta").is_file())
        closing = shown[shown.index("NOT READY"):]
        self.assertNotIn("Convert income.csv", closing)

    def test_an_archived_file_leaves_the_closing(self):
        screen, _, _, survey = run(self, "messy+readme",
                                   ["no", "yes", "no", "no"])
        shown = sf.visible(screen)
        closing = shown[shown.index("NOT READY"):]
        self.assertNotIn("income.csv", closing)
        self.assertTrue((master(survey) / "Data" / "Original" / "Archive"
                         / "income.csv").is_file())

    def test_back_at_the_first_question_stays_there(self):
        screen, script, _, _ = run(self, "messy+readme",
                                   ["back", "no", "no", "no", "no"])
        self.assertIn("Back cannot go before this question.",
                      sf.visible(screen))
        self.assertEqual("Type yes to convert (Enter skips):",
                         script.prompts[1])


class TestTheClosingHoldsEveryFinding(unittest.TestCase):
    """BRAINSTORM section 7: each REVIEW, BLOCKED and NOT RUN finding of
    the run shows in the closing."""

    def run_for(self, report: dict, screen: dict | None, *,
                ran_docs: bool = True, docs_skip: str = "",
                doc_dir: Path | None = None) -> list[str]:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        docs = root / "docreview"
        docs.mkdir()
        if screen is not None:
            (docs / "doc_check_screen.json").write_text(json.dumps(screen))
        args = run_readiness.argparse.Namespace(convert=None, docs_live=None,
                                                no_chat=True)
        state = rb.Run(args, root, root, root, docs, view=None)
        state.report = report
        state.ran_docs = ran_docs
        state.docs_skip = docs_skip
        state.docs_started = 0.0
        return [text for _, text in rb.data_items(state)
                + rb.doc_items(state, doc_dir)]

    def test_every_data_finding_has_an_item(self):
        report = {
            "status": "completed_with_findings",
            "harmonization_can_begin": True,
            "counts": {"conversions_needed": 1, "duplicate_file_groups": 1,
                       "names_disagreed": 1, "names_not_checked": 1},
            "conversions_needed": ["/x/Data/Original/income.csv"],
            "duplicate_files": [{"files": [{"name": "a.dta"},
                                           {"name": "a (1).dta"}]}],
            "names": [{"filename": "b", "comparisons": [
                {"file": "b.sav", "verdict": "disagrees",
                 "reason": "hard: rows: 10 against 12"}]},
                {"filename": "c", "comparisons": [
                    {"file": "c.csv", "verdict": "not_checked",
                     "reason": "unverified_column_identity"}]}],
            "possible_variant_groups": [{"files": [{"name": "d.dta"},
                                                   {"name": "d_v2.dta"}]}],
        }
        items = self.run_for(report, {"state": "PROCEED", "rows": []})
        joined = "\n".join(items)
        for text in ("Keep one of a.dta and a (1).dta.",
                     "Convert income.csv, or move it to Data/Original/Archive.",
                     # CHANGED (2026-10-06, archive rule): the item said
                     # "move the other to Data/Archive." The owner,
                     # 2026-10-04: "It should not create the Archive in Data
                     # or Doc top folders".
                     "b.sav disagrees on rows: 10 against 12. Keep the right "
                     "copy, and move the other to the Archive of its own "
                     "folder, Data/Original/Archive or Data/Stata/Archive.",
                     "c.csv could not be checked: variable names differ, and "
                     "their conversion mapping is unverified. Check it against "
                     "c.",
                     "d.dta"):
            self.assertIn(text, joined)

    def test_every_document_finding_has_an_item(self):
        screen = {"state": "BLOCKED", "reasons": ["two files would get one "
                                                 "name"],
                  "answers": [{"label": "ReadMe", "text": "in Doc/Technical"}],
                  "rows": [{"file": "memo.pdf", "action": "HR", "note": 1},
                           {"file": "x.pdf", "action": "WA", "note": 2}],
                  "notes": {"1": "memo.pdf: classified unknown.",
                            "2": "x.pdf: waived: it is the old cover"},
                  "promotion": None}
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        items = self.run_for(clean, screen)
        joined = "\n".join(items)
        self.assertIn("Two files would get one name.", joined)
        self.assertIn("Decide what memo.pdf is.", joined)
        self.assertIn("x.pdf: it is the old cover", joined)

    # Verifier round 2, item 1: a missing ReadMe dropped the other batch
    # codes of a BLOCKED doc check, and its item said that a second run
    # files the documents.
    README = {"label": "ReadMe", "text": "MISSING", "note": 1}
    README_NOTE = "Where is this data from - ReadMe.txt does not exist."
    WRITE = "Write Where is this data from - ReadMe.txt in Doc/Technical."

    def blocked(self, reasons: list[str], readme: dict, rows: list[dict],
                notes: dict) -> list[str]:
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        return self.run_for(clean, {"state": "BLOCKED", "reasons": reasons,
                                    "answers": [readme], "rows": rows,
                                    "notes": notes})

    def test_a_missing_readme_keeps_the_other_batch_codes(self):
        rows = [{"file": "annual report.pdf", "action": "BL", "note": 2},
                {"file": "q.pdf", "action": "AF"}]
        notes = {"1": self.README_NOTE,
                 "2": "annual report.pdf: target filename exists. Titled "
                      "Annual Report 2024."}
        self.assertEqual(
            [self.WRITE, "Target filename exists: annual report.pdf."],
            self.blocked(["readme missing, target filename exists"],
                         self.README, rows, notes))

    def test_each_batch_code_is_one_item(self):
        rows = [{"file": "a.pdf", "action": "BL", "note": 2},
                {"file": "b.pdf", "action": "BL", "note": 3},
                {"file": "c.pdf", "action": "BL", "note": 4}]
        notes = {"1": self.README_NOTE,
                 "2": "a.pdf: duplicate proposed filename.",
                 "3": "b.pdf: duplicate proposed filename, target filename "
                      "exists.",
                 "4": "c.pdf: readme would be renamed."}
        self.assertEqual(
            [self.WRITE, "Duplicate proposed filename: a.pdf, b.pdf.",
             "Readme would be renamed: c.pdf.",
             "Target filename exists: b.pdf."],
            self.blocked(["duplicate proposed filename, readme missing, "
                          "readme would be renamed, target filename exists"],
                         self.README, rows, notes))

    def test_a_present_readme_names_the_blocked_file(self):
        rows = [{"file": "annual report.pdf", "action": "BL", "note": 2}]
        notes = {"2": "annual report.pdf: target filename exists."}
        self.assertEqual(
            ["Target filename exists: annual report.pdf."],
            self.blocked(["target filename exists"],
                         {"label": "ReadMe", "text": "in Doc/Technical"},
                         rows, notes))

    def test_a_blocked_file_that_no_code_names_is_an_item(self):
        rows = [{"file": "odd.pdf", "action": "BL", "note": 2}]
        notes = {"2": "odd.pdf: schema validation failed. The answer was "
                      "cut."}
        self.assertEqual(
            ["A batch condition fired.",
             "odd.pdf: schema validation failed. It stops the filing."],
            self.blocked(["a batch condition fired"],
                         {"label": "ReadMe", "text": "in Doc/Technical"},
                         rows, notes))

    def test_a_missing_readme_alone_still_says_run_again(self):
        # The other direction: with no second code, the next run files
        # the documents, so the item keeps that sentence.
        rows = [{"file": "q.pdf", "action": "AF"},
                {"file": "r.pdf", "action": "AF"}]
        self.assertEqual(
            [self.WRITE + " Then run again to file the 2 document(s)."],
            self.blocked(["readme missing"], self.README, rows,
                         {"1": self.README_NOTE}))

    def test_every_review_reason_has_an_item(self):
        # Verifier round 1, item 1: the REVIEW reasons that no row covers
        # had no item. "need a person" stays covered by the HR row, so it
        # adds no second item.
        screen = {"state": "REVIEW",
                  "reasons": ["the folders do not follow the GLD structure",
                              "1 file(s) need a person",
                              "1 Doc subfolder(s) were not read",
                              "1 subfolder file(s) share a name with a "
                              "top-of-Doc file and were not classified"],
                  "answers": [{"label": "folders",
                               "text": "NOT the GLD structure", "note": 2}],
                  "rows": [{"file": "memo.pdf", "action": "HR", "note": 1}],
                  "notes": {"1": "memo.pdf: classified unknown.",
                            "2": "Doc/Technical does not exist. The two Doc "
                                 "subfolders are the only places a document "
                                 "may be filed."},
                  "not_looked_in": ["Doc/Other"]}
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        self.assertEqual([
            "The folders do not follow the GLD structure: Doc/Technical "
            "does not exist.",
            "1 Doc subfolder(s) were not read: Doc/Other. Move their files "
            "to the top of Doc, so that doc-review reads them.",
            "1 subfolder file(s) share a name with a top-of-Doc file and "
            "were not classified. Settle the top-of-Doc file first.",
            "Decide what memo.pdf is."], self.run_for(clean, screen))

    def test_a_reason_with_no_row_is_never_dropped(self):
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        self.assertEqual(["2 file(s) need a person."], self.run_for(
            clean, {"state": "REVIEW", "reasons": ["2 file(s) need a person"],
                    "rows": []}))
        self.assertEqual(["The classifier did not run, so no file was "
                          "typed and no table was built."], self.run_for(
            clean, {"state": "NOT RUN", "rows": [],
                    "reasons": ["the classifier did not run, so no file "
                                "was typed and no table was built"]}))

    def test_the_old_names_of_the_adaptation_are_an_item(self):
        # Verifier round 1, item 4: an old name is a file of the
        # adaptation that the master does not have, with the bytes of a
        # master file that the adaptation has under its new name.
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        survey = sf.renamed_survey(Path(holder.name))
        doc = master(survey) / "Doc"
        kept = survey / "GEO_2024_LFS_V01_M_V01_A_GLD" / "Doc" / "Technical"
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        screen = {"state": "PROCEED", "rows": [], "answers": []}
        # The adaptation holds the names of the master: no item.
        self.assertEqual([], self.run_for(clean, screen, doc_dir=doc))
        new = doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf"
        (doc / "Technical" / "GEO_2024_report.pdf").rename(new)
        # A rename with no copy yet: the old name is the only copy there.
        self.assertEqual([], self.run_for(clean, screen, doc_dir=doc))
        shutil.copy2(new, kept / new.name)
        said = ["The adaptation folder keeps the 1 document under its old "
                "name too. Remove the old name by hand."]
        self.assertEqual(said, self.run_for(clean, screen, doc_dir=doc))
        # A file there only with other bytes is no old name, also when
        # its size is the size of a master file.
        shutil.copy2(sf.DOCS / "mystery_document.pdf", kept / "extra.pdf")
        (kept / "same size.pdf").write_bytes(b"x" * new.stat().st_size)
        self.assertEqual(said, self.run_for(clean, screen, doc_dir=doc))

    def test_a_doc_review_that_did_not_run_is_an_item(self):
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        for skip, said in (
                ("no model backend", "Run harmonization-readiness "
                                     "--configure first."),
                ("--no-docs was given", "Run again without --no-docs."),
                ("not confirmed", "You said no to doc-review this run.")):
            items = self.run_for(clean, None, ran_docs=False, docs_skip=skip)
            self.assertTrue(any(said in item for item in items), skip)

    def test_a_clean_run_has_no_item(self):
        clean = {"status": "success", "harmonization_can_begin": True,
                 "counts": {}}
        self.assertEqual([], self.run_for(
            clean, {"state": "PROCEED", "rows": [], "answers": []}))

    def test_a_failed_data_check_is_an_item(self):
        self.assertIn("data-check wrote no fresh report this run. Run "
                      "harmonization-readiness again.",
                      self.run_for(None, {"state": "PROCEED", "rows": []}))


class TestTheDataTable(unittest.TestCase):
    """The DATA block shows the table of the long screen (2026-10-26): one
    row for each dataset with its formats, equivalence and issue, and the
    numbered notes. The owner approved the mockup:

        DATA     REVIEW
                 dataset    formats      equivalence   issue
                 income     .csv, .dta   .csv, .dta
                 members    .csv         not read      [1]
                 [1] members.csv is not a table ...
                 time       4 s

    The survey is invented: a .csv and its .dta, a lone file that is not a
    table, a duplicate .dta, and a .csv that disagrees with its .dta."""

    def survey(self) -> tuple[Path, Path]:
        import pandas as pd  # noqa: PLC0415

        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = root / "INV_2024_LFS"
        master = survey / "INV_2024_LFS_V01_M"
        original = master / "Data" / "Original"
        stata = master / "Data" / "Stata"
        for folder in (original, stata, survey / "INV_2024_LFS_V01_M_V01_A_GLD"):
            folder.mkdir(parents=True)
        income = pd.DataFrame({"hhid": [1, 2, 3], "wage": [1200.5, 830.25, 0.0]})
        income.to_csv(original / "income.csv", index=False)
        income.to_stata(stata / "income.dta", write_index=False)
        (original / "notes.csv").write_text(
            "<!DOCTYPE html>\n<html><body>busy</body></html>\n", encoding="utf-8")
        roster = pd.DataFrame({"pid": [1, 2], "age": [30, 40]})
        roster.to_stata(stata / "roster.dta", write_index=False)
        shutil.copy2(stata / "roster.dta", stata / "roster (1).dta")
        wages = pd.DataFrame({"pid": [1, 2, 3], "pay": [10.0, 20.0, 30.0]})
        wages.to_csv(original / "wages.csv", index=False)
        wages.head(2).to_stata(stata / "wages.dta", write_index=False)
        meta = root / "meta"
        return survey, meta

    def block(self, styled: bool = False) -> str:
        import io  # noqa: PLC0415
        import os  # noqa: PLC0415
        from unittest import mock  # noqa: PLC0415

        import blocks  # noqa: PLC0415
        import child_screen  # noqa: PLC0415

        data_check = rb._datacheck_module()
        survey, meta = self.survey()
        report = data_check.run_data_check(survey, meta)
        stream = sf.Tty() if styled else io.StringIO()
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                          "GLD_GLYPHS": "unicode",
                                          "COLUMNS": "100", "GLD_PILOT": ""}):
            view = blocks.Blocks(child_screen.Screen(stream))
            args = run_readiness.argparse.Namespace(convert=None, docs_live=None,
                                                    no_chat=True)
            state = rb.Run(args, survey, meta, meta, meta, view)
            state.report = report
            rb.data_block(state)
        return stream.getvalue()

    def test_the_block_shows_the_table_and_the_notes(self):
        lines = [line.rstrip() for line in self.block().splitlines()]
        start = lines.index("DATA        REVIEW")
        block = lines[start:]
        self.assertEqual(["dataset", "formats", "equivalence", "issue"],
                         block[1].split())
        rows = block[2:7]
        self.assertEqual([" " * 12 + "income      .dta, .csv  .dta, .csv",
                          " " * 12 + "notes       .csv        not read     [1]",
                          " " * 12 + "roster      .dta        single file  [2]",
                          " " * 12 + "roster (1)  .dta        single file  [3]",
                          " " * 12 + "wages       .dta, .csv  none agree   [4]"],
                         rows)
        # CHANGED (2026-10-27, check audit): note [1] said "Conversion
        # needed for notes.csv". A source that no reader opens is a flag
        # now, with no conversion. The block ends with the flag lines of
        # data-check, after the notes and before the time.
        flag_lines = [line for line in block if line.lstrip().startswith(
            "flag ")]
        self.assertEqual([" " * 12 + "flag notes.csv:", " " * 12 + "flag wages:"],
                         [line[:line.index(":") + 1] for line in flag_lines])
        first_flag = block.index(flag_lines[0])
        flags = " ".join(" ".join(block[first_flag:-1]).split())
        self.assertIn("flag notes.csv: no reader opens it as a table, so it "
                      "is not converted.", flags)
        # The flag names the decision entry, because a conversion record
        # settles no disagreement (2026-10-27, check audit).
        self.assertIn("flag wages: the formats disagree, and data_check.md "
                      "gives the reasons. Keep the right copy. Or record your "
                      "decision in manual_conversions.json: an entry for the "
                      ".dta with \"dta_is_right_over\", the source that "
                      "disagrees, and \"source_sha256\", the sha256 of that "
                      "source.", flags)
        notes = " ".join(" ".join(block[7:first_flag]).split())
        for said in (
                "[1] No .dta in Data/Stata. notes.csv is not converted. "
                "notes.csv is not a table. Its first line does not split into "
                "columns at a comma, a semicolon or a tab.",
                "[2] roster.dta holds the same bytes as roster (1).dta. One "
                "dataset delivered twice.",
                "[3] roster (1).dta holds the same bytes as roster.dta. One "
                "dataset delivered twice.",
                "[4] wages.csv disagrees on"):
            self.assertIn(said, notes)
        note_lines = [line for line in block[7:first_flag] if line.strip()]
        self.assertEqual(4, sum(1 for line in note_lines
                                if line.lstrip().startswith("[")))
        # A wrapped note hangs under its text, not under its number.
        for line in note_lines:
            self.assertTrue(line.startswith(" " * 12 + "[")
                            or line.startswith(" " * 16), line)
        self.assertTrue(block[-1].startswith(" " * 12 + "time"), block[-1])

    def test_the_count_facts_and_the_file_table_are_gone(self):
        shown = self.block()
        for old in ("datasets        ", "duplicates      ", "to convert      ",
                    "disagree        ", "not checked     ", "alternates      ",
                    "finding"):
            self.assertNotIn(old, shown)

    def test_the_styled_block_colors_the_equivalence_and_keeps_the_columns(self):
        styled = self.block(styled=True)
        self.assertIn("\x1b[32m.dta, .csv\x1b[0m", styled)
        self.assertIn("\x1b[31mnone agree\x1b[0m", styled)
        plain = [line.rstrip() for line in self.block().splitlines()]
        # CHANGED (2026-10-27, check audit): the block has flag lines now.
        # The styled screen marks a flag with the glyph and the plain
        # screen with the word "flag", as the header marks its state. The
        # comparison reads the glyph as the word.
        shown = [line.rstrip().replace("⚑ ", "flag ")
                 for line in sf.visible(styled).splitlines()]
        self.assertIn("⚑ notes.csv", sf.visible(styled))
        self.assertEqual(plain[plain.index("DATA        REVIEW") + 1:],
                         shown[shown.index("DATA        flag REVIEW") + 1:])


if __name__ == "__main__":
    unittest.main()
