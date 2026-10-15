"""The DOC MAP block of harmonization-readiness (readiness_blocks.ask_map).

Added (2026-10-06, document map). The block runs after the doc check and
before the verdict. No test calls a model: the map adapter is the real repair
loop with a scripted client (Codes/docmap/tests/docmap_fakes.py). Both
directions are tested:

* the box states the estimate, and Enter makes no call and keeps the free
  outline;
* a typed yes maps the documents, and the block says how many;
* a map step that fails never blocks readiness;
* a run whose doc-review did not run asks nothing about the map.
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


def answer() -> dict:
    return {"documents": [{"file": FORM, "summary": "A household form.",
                           "sections": {}}]}


class TestTheDocumentMap(unittest.TestCase):
    def setUp(self):
        # Keep the existing page-map consent and retry tests in pages mode.
        patcher = mock.patch.dict("os.environ", {"GLD_ATTACH_MAX_PAGES": "0"})
        patcher.start()
        self.addCleanup(patcher.stop)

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

    def run_clean(self, answers, *, adapter=None, flags=("--no-chat",),
                  responses=None):
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        root = Path(holder.name)
        survey = sf.clean_survey(root)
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

    def stored(self, survey):
        import docmap_mapper  # noqa: PLC0415
        import docmap_store  # noqa: PLC0415

        plan = docmap_mapper.prepare(survey, copy_from_siblings=False)
        return [docmap_store.load(plan.folder, item.sha256)
                for item in plan.documents]

    def test_enter_makes_no_call_and_keeps_the_outline(self):
        screen, script, survey, built = self.run_clean(["y", ""])
        self.assertIn("DOC MAP", screen)
        self.assertIn(f"map {FORM}", screen)
        self.assertIn("input tokens and", screen)
        self.assertIn("output tokens", screen)
        self.assertIn("You skipped it. No model call was made. The free "
                      "outline is kept.", screen)
        self.assertEqual("Type yes to run it (Enter skips):", script.prompts[-1])
        self.assertEqual([], built)
        self.assertEqual(["outline_only"],
                         [held["status"] for held in self.stored(survey)])
        self.assertIn("READY for harmonization-prep", screen)

    def test_a_yes_maps_the_documents(self):
        adapter = fakes.scripted_adapter([answer()])
        screen, _, survey, built = self.run_clean(["y", "yes"], adapter=adapter)
        self.assertEqual(1, len(built))
        self.assertEqual(1, len(adapter.scripted.requests))
        self.assertIn("1 of 1 documents mapped", screen)
        self.assertEqual(["mapped"], [held["status"]
                                      for held in self.stored(survey)])
        self.assertIn("READY for harmonization-prep", screen)

    def test_a_failed_map_step_never_blocks_readiness(self):
        screen, _, survey, _ = self.run_clean(
            ["y", "yes"], adapter=RuntimeError("no gateway"))
        self.assertIn("The map step failed (RuntimeError). The free outline "
                      "is kept.", screen)
        self.assertIn("READY for harmonization-prep", screen)
        self.assertEqual(["outline_only"],
                         [held["status"] for held in self.stored(survey)])

    def test_a_mapped_survey_asks_nothing_the_next_time(self):
        adapter = fakes.scripted_adapter([answer()])
        _, _, survey, _ = self.run_clean(["y", "yes"], adapter=adapter)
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


if __name__ == "__main__":
    unittest.main()
