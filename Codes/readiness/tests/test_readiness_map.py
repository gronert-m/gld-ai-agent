"""The DOC MAP block of harmonization-readiness (readiness_blocks.ask_map).

Added (2026-10-06, document map). The block runs after the doc check and
before the verdict. No test calls a model: the map adapter is the real repair
loop with a scripted client (Codes/docmap/tests/docmap_fakes.py). Both
directions are tested:

* the box states the estimate, and Enter makes no call and keeps the free
  outline;
* a typed number maps the documents, and the block says how many;
* a map step that fails never blocks readiness;
* a run whose doc-review did not run asks nothing about the map;
* the numbered list (CHANGED 2026-11-16, owner change: "i want to select
  from the list of proposed codebooks and questionnaire what to create a doc
  map out of, so like i say 1 2... etc"): one numbered row for each PDF of
  the paid map replaces the one typed yes. "1 2" maps only those two, "all"
  maps each, Enter maps nothing and keeps the outlines, the next run offers
  the others, and a wrong number asks again and maps nothing.

Every survey, file name and page text here is invented, or is a fixture of
the tests.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))
DOCMAP_TESTS = HERE.parents[1] / "docmap" / "tests"
sys.path.insert(0, str(DOCMAP_TESTS))

import docmap_fakes as fakes  # noqa: E402
import readiness_blocks as rb  # noqa: E402
import run_readiness  # noqa: E402
import screen_fixtures as sf  # noqa: E402

FORM = "CLN_2024_LFS_Q-Household.pdf"
# Added (2026-11-16, the numbered list): two more invented questionnaires.
# Their names follow the naming convention, so doc-review sends nothing.
LABOUR = "CLN_2024_LFS_Q-Labour.pdf"
ROSTER = "CLN_2024_LFS_Q-Roster.pdf"
# The prompt of the numbered list (prep_screen.CHOICE_PROMPT).
CHOICE = "Type all, numbers like 1-3,7, or press Enter to skip:"


def answer(*files: str) -> dict:
    return {"documents": [{"file": name, "summary": "An invented form.",
                           "sections": {}} for name in (files or (FORM,))]}


class MapCase(unittest.TestCase):
    """The run of the clean survey with the DOC MAP block."""

    def setUp(self):
        # Keep the existing page-map consent and retry tests in pages mode.
        patcher = mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "0"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_clean(self, answers, *, adapter=None, flags=("--no-chat",),
                  responses=None, more=False, root=None):
        if root is None:
            holder = tempfile.TemporaryDirectory()
            self.addCleanup(holder.cleanup)
            root = Path(holder.name)
        survey = root / "CLN_2024_LFS"
        if not survey.exists():
            survey = sf.clean_survey(root)
            if more:
                # Added (2026-11-16, the numbered list): two more invented
                # questionnaires, so the list has three rows.
                folder = survey / "CLN_2024_LFS_V01_M" / "Doc" / "Questionnaires"
                fakes.write_pdf(folder / LABOUR, [
                    fakes.page("L1 Did you work for pay last week?", "1 Yes", "2 No"),
                    fakes.page("L2 How many hours did you work?")])
                fakes.write_pdf(folder / ROSTER, [
                    fakes.page("R1 Name of each member", "R2 Age in years")])
        built = []

        def make(limit):
            built.append(limit)
            if isinstance(adapter, Exception):
                raise adapter
            return adapter

        with sf.readiness_run(answers, responses={} if responses is None
                              else responses, root=root,
                              map_step=True) as (out, script), \
                mock.patch.object(rb, "map_adapter", side_effect=make):
            sys.argv = ["run_readiness.py", str(survey), *flags,
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit as exc:
                self.assertIn(exc.code, (0, None), out.getvalue())
        return sf.visible(out.getvalue()), script, survey, built

    @staticmethod
    def rows(screen):
        """The rows of the numbered list: [number, file] for each row."""
        found = []
        for line in screen.splitlines():
            words = line.split()
            if len(words) >= 2 and words[0].isdigit() and words[1].endswith(".pdf"):
                found.append(words[:2])
        return found

    def statuses(self, survey):
        import docmap_mapper  # noqa: PLC0415
        import docmap_store  # noqa: PLC0415

        folder = docmap_store.folder_for(survey)
        return {item.file: (docmap_store.load(folder, item.sha256) or {}).get("status")
                for item in docmap_mapper.documents_to_map(survey)}

    def stored(self, survey):
        import docmap_mapper  # noqa: PLC0415
        import docmap_store  # noqa: PLC0415

        plan = docmap_mapper.prepare(survey, copy_from_siblings=False)
        return [docmap_store.load(plan.folder, item.sha256)
                for item in plan.documents]

class TestTheDocumentMap(MapCase):
    def test_light_document_does_not_offer_a_paid_map(self):
        original = sf.clean_survey

        def light_survey(root):
            survey = original(root)
            fakes.write_pdf(survey / "CLN_2024_LFS_V01_M" / "Doc" / "Questionnaires" / FORM,
                            [fakes.page("Roster: age and sex")])
            return survey

        with mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "25"}), \
                mock.patch.object(sf, "clean_survey", side_effect=light_survey):
            screen, script, survey, built = self.run_clean(["y"])
        self.assertIn("light   read whole", screen)
        self.assertNotIn("billable step: map", screen)
        self.assertEqual([], built)

    def test_enter_makes_no_call_and_keeps_the_outline(self):
        screen, script, survey, built = self.run_clean(["y", ""])
        self.assertIn("DOC MAP", screen)
        self.assertIn(f"map {FORM}", screen)
        self.assertIn("input tokens and", screen)
        self.assertIn("output tokens", screen)
        self.assertIn("You skipped it. No model call was made. The free "
                      "outline is kept.", screen)
        # CHANGED (2026-11-16, the numbered list): the prompt was "Type yes
        # to run it (Enter skips):". Now it is the prompt of the numbered
        # list, under one row for the file. Reason: the owner change of
        # 2026-11-16.
        self.assertEqual(CHOICE, script.prompts[-1])
        self.assertEqual(1, len(self.rows(screen)))
        self.assertEqual([], built)
        self.assertEqual(["outline_only"],
                         [held["status"] for held in self.stored(survey)])
        self.assertIn("READY for harmonization-prep", screen)

    def test_a_number_maps_the_documents(self):
        # CHANGED (2026-11-16, the numbered list): this test typed "yes" and
        # was named test_a_yes_maps_the_documents. Now the person types the
        # number of the row. Reason: the owner change of 2026-11-16. The
        # asserts do not change.
        adapter = fakes.scripted_adapter([answer()])
        screen, _, survey, built = self.run_clean(["y", "1"], adapter=adapter)
        self.assertEqual(1, len(built))
        self.assertEqual(1, len(adapter.scripted.requests))
        self.assertIn("1 of 1 documents mapped", screen)
        self.assertEqual(["mapped"], [held["status"]
                                      for held in self.stored(survey)])
        self.assertIn("READY for harmonization-prep", screen)

    def test_a_failed_map_step_never_blocks_readiness(self):
        # CHANGED (2026-11-16, the numbered list): the answer "yes" is "all".
        screen, _, survey, _ = self.run_clean(
            ["y", "all"], adapter=RuntimeError("no gateway"))
        self.assertIn("The map step failed (RuntimeError). The free outline "
                      "is kept.", screen)
        self.assertIn("READY for harmonization-prep", screen)
        self.assertEqual(["outline_only"],
                         [held["status"] for held in self.stored(survey)])

    def test_a_mapped_survey_asks_nothing_the_next_time(self):
        # CHANGED (2026-11-16, the numbered list): the answer "yes" is "1".
        adapter = fakes.scripted_adapter([answer()])
        _, _, survey, _ = self.run_clean(["y", "1"], adapter=adapter)
        # A second run on the same files finds the map by its hash.
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        with sf.readiness_run(["y"], responses={}, root=survey.parent,
                              map_step=True) as (out, script):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit:
                pass
        screen = sf.visible(out.getvalue())
        self.assertIn("1 of 1 documents mapped.", screen)
        self.assertNotIn("map the documents", screen)

    def test_the_harness_leaves_the_block_out_and_counts_it(self):
        # The default harness of the golden tests stubs the block. It is
        # still reached once, after the doc check and before the verdict.
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
        with sf.readiness_run(["y"], responses={}, root=root) as (out, script):
            sys.argv = ["run_readiness.py", str(survey), "--no-chat",
                        "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit:
                pass
        self.assertEqual(1, script.maps)
        self.assertNotIn("DOC MAP", sf.visible(out.getvalue()))

    def test_no_doc_review_asks_nothing_about_the_map(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.messy_survey(root, readme=True)
        with sf.readiness_run(["no", "no", "no"], responses=sf.MSY_RESPONSES,
                              root=root, map_step=True) as (out, _):
            sys.argv = ["run_readiness.py", str(survey), "--no-convert",
                        "--no-chat", "--sign-in", "desktop"]
            try:
                run_readiness.main()
            except SystemExit:
                pass
        screen = sf.visible(out.getvalue())
        self.assertIn("You said no. No model call was made, and no document "
                      "moved.", screen)
        self.assertNotIn("DOC MAP", screen)


class TestTheNumberedList(MapCase):
    """Added (2026-11-16, the numbered list of the doc map). The clean
    survey with three questionnaires that have no map."""

    def test_the_list_has_one_row_for_each_document(self):
        screen, script, _, built = self.run_clean(["y", ""], more=True)
        self.assertEqual([["1", FORM], ["2", LABOUR], ["3", ROSTER]],
                         self.rows(screen))
        header = next(line for line in screen.splitlines()
                      if line.split()[:2] == ["#", "document"])
        self.assertIn("calls at most", header)
        self.assertIn("tokens, about", header)
        # The box keeps its estimate of all the documents.
        self.assertIn("3 documents", " ".join(screen.split()))
        self.assertEqual(CHOICE, script.prompts[-1])
        self.assertEqual([], built)

    def test_1_2_maps_only_those_two(self):
        adapter = fakes.scripted_adapter([answer(FORM, LABOUR)])
        screen, _, survey, built = self.run_clean(["y", "1 2"], adapter=adapter,
                                                  more=True)
        self.assertEqual(1, len(built))
        self.assertEqual(1, len(adapter.scripted.requests))
        sent = str(adapter.scripted.requests[0])
        self.assertIn("L1 Did you work for pay", sent)
        self.assertNotIn("R1 Name of each member", sent)
        said = " ".join(screen.split())
        self.assertIn("You chose 2 documents: 3 calls at most, about", said)
        self.assertIn("(an estimate, not a measurement).", said)
        self.assertIn("2 of 3 documents mapped", said)
        self.assertEqual({FORM: "mapped", LABOUR: "mapped",
                          ROSTER: "outline_only"}, self.statuses(survey))
        self.assertIn("READY for harmonization-prep", screen)

    def test_all_maps_each(self):
        adapter = fakes.scripted_adapter([answer(FORM, LABOUR, ROSTER)])
        screen, _, survey, built = self.run_clean(["y", "all"], adapter=adapter,
                                                  more=True)
        self.assertEqual(1, len(built))
        self.assertIn("You chose 3 documents", screen)
        self.assertIn("3 of 3 documents mapped", screen)
        self.assertEqual({FORM: "mapped", LABOUR: "mapped", ROSTER: "mapped"},
                         self.statuses(survey))

    def test_enter_maps_nothing_and_keeps_the_outlines(self):
        screen, _, survey, built = self.run_clean(["y", ""], more=True)
        self.assertEqual([], built)
        self.assertIn("You skipped it. No model call was made. The free "
                      "outline is kept.", screen)
        self.assertNotIn("You chose", screen)
        self.assertEqual({FORM: "outline_only", LABOUR: "outline_only",
                          ROSTER: "outline_only"}, self.statuses(survey))

    def test_the_end_of_input_maps_nothing(self):
        screen, _, survey, built = self.run_clean(["y"], more=True)
        self.assertEqual([], built)
        self.assertIn("The run got no answer. No model call was made. The free "
                      "outline is kept.", screen)
        self.assertEqual({FORM: "outline_only", LABOUR: "outline_only",
                          ROSTER: "outline_only"}, self.statuses(survey))

    def test_the_next_run_offers_the_others(self):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        adapter = fakes.scripted_adapter([answer(FORM, LABOUR)])
        self.run_clean(["y", "1 2"], adapter=adapter, more=True, root=root)
        adapter = fakes.scripted_adapter([answer(ROSTER)])
        screen, _, survey, built = self.run_clean(["y", "1"], adapter=adapter,
                                                  root=root)
        self.assertEqual([["1", ROSTER]], self.rows(screen))
        self.assertEqual(1, len(built))
        self.assertIn("3 of 3 documents mapped", screen)
        self.assertEqual({FORM: "mapped", LABOUR: "mapped", ROSTER: "mapped"},
                         self.statuses(survey))

    def test_a_wrong_number_asks_again_and_maps_nothing(self):
        screen, script, survey, built = self.run_clean(["y", "4", "yes", ""],
                                                       more=True)
        wrong = ("The answer is all, numbers from 1 to 3 like 1-3,7, or Enter. "
                 "Type it again.")
        self.assertEqual(2, " ".join(screen.split()).count(wrong))
        self.assertEqual([CHOICE] * 3, script.prompts[-3:])
        self.assertEqual([], built)
        self.assertEqual({FORM: "outline_only", LABOUR: "outline_only",
                          ROSTER: "outline_only"}, self.statuses(survey))

    def test_a_superscript_two_asks_again_and_maps_nothing(self):
        # Added (2026-11-21, check of release 26): "\u00b2" (a key of the
        # French AZERTY keyboard) ended the run with a ValueError traceback.
        # It now gives the flag line and asks again.
        screen, script, survey, built = self.run_clean(["y", "\u00b2", ""],
                                                       more=True)
        wrong = ("The answer is all, numbers from 1 to 3 like 1-3,7, or Enter. "
                 "Type it again.")
        self.assertEqual(1, " ".join(screen.split()).count(wrong))
        self.assertNotIn("Traceback", screen)
        self.assertEqual([CHOICE] * 2, script.prompts[-2:])
        self.assertEqual([], built)
        self.assertEqual({FORM: "outline_only", LABOUR: "outline_only",
                          ROSTER: "outline_only"}, self.statuses(survey))

    def test_the_consent_entry_names_the_chosen_files(self):
        import runlog  # noqa: PLC0415

        adapter = fakes.scripted_adapter([answer(LABOUR)])
        _, _, survey, _ = self.run_clean(["y", "2"], adapter=adapter, more=True)
        entries = [entry for path in survey.rglob("*.jsonl")
                   for entry in runlog.read_entries(path)
                   if entry.get("kind") == "consent"
                   and entry.get("question") == "billable model calls: document map"]
        self.assertEqual([("2", [LABOUR])],
                         [(entry["answer"], entry["files"]) for entry in entries])


if __name__ == "__main__":
    unittest.main()
