"""The run around Stata, without Stata: the panel, the declined run
that runs nothing and writes nothing, and the plain refusals."""
from __future__ import annotations

import hashlib
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parents[1]
for _folder in (HERE, HERE.parent, CODES / "readiness",
                CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import fidelity  # noqa: E402
import fidelity_fixtures as fx  # noqa: E402


def tree_bytes(root: Path) -> dict[str, str]:
    return {str(p.relative_to(root)):
            hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob("*")) if p.is_file()}


class TestTheRunAroundStata(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.cards = fx.three_cards()
        cls.survey = fx.build_survey(Path(cls._tmp.name), cls.cards)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_a_declined_run_runs_nothing_and_writes_nothing(self):
        before = tree_bytes(self.survey)
        shown: list[str] = []

        def decline(lines):
            shown.extend(lines)
            return False

        result = fidelity.run_fidelity(self.cards, self.survey,
                                       section=fx.SECTION,
                                       confirm=decline,
                                       stata_exe="/no/stata/here")
        self.assertEqual("declined", result["status"])
        self.assertEqual(before, tree_bytes(self.survey))
        self.assertFalse(
            fidelity.report_folder(self.survey).exists())
        self.assertTrue(shown, "the panel was never shown")

    def test_the_panel_says_what_runs_and_that_nothing_is_saved(self):
        shown: list[str] = []

        def decline(lines):
            shown.extend(lines)
            return False

        import execution_context
        import execution_fixtures
        import copy
        with tempfile.TemporaryDirectory() as temp:
            survey = fx.build_survey(Path(temp), [])
            base = execution_context.load(survey)
            approved = execution_fixtures.bind_card(fx.approved_upstream(), base)
            fidelity.save_card(approved, fidelity.cards_folder(survey))
            materialized = execution_context.load(survey)
            candidates = copy.deepcopy(self.cards)
            for candidate in candidates:
                execution_fixtures.bind_card(candidate, materialized)
                fidelity.save_card(candidate, fidelity.cards_folder(survey))
            fidelity.run_fidelity(candidates, survey,
                                  section=fx.SECTION, confirm=decline,
                                  upstream=[approved])
        text = "\n".join(shown)
        self.assertIn(fx.SURVEY_ID, text)
        self.assertIn(fx.SECTION, text)
        self.assertIn("sha256", text)
        self.assertIn("1 approved upstream block(s) run first, then "
                      "3 candidate block(s)", text)
        self.assertIn("age", text)
        self.assertIn("saves nothing", text)
        self.assertIn("No model is called", text)
        self.assertIn("read-only", text)

    def test_a_missing_assembled_dataset_refuses_plainly(self):
        result = fidelity.run_fidelity(
            self.cards, self.survey, section=fx.SECTION,
            assembled_path=self.survey / "Work" / "nowhere.dta",
            confirm=lambda lines: True)
        self.assertEqual("refused", result["status"])
        self.assertIn("the assembled dataset is missing",
                      result["refusal"])

    def test_a_section_with_no_cards_refuses_plainly(self):
        result = fidelity.run_fidelity([], self.survey,
                                       section="labor",
                                       confirm=lambda lines: True)
        self.assertEqual("refused", result["status"])
        self.assertIn("labor has no cards", result["refusal"])

    def test_an_impossible_order_refuses_before_the_panel(self):
        import copy

        cards = copy.deepcopy(self.cards)
        child = next(c for c in cards if c["variable"] == "child")
        child["logic"]["depends_on"] = ["lstatus"]
        asked = []
        result = fidelity.run_fidelity(
            cards, self.survey, section=fx.SECTION,
            confirm=lambda lines: asked.append(lines) or True,
            stata_exe="/no/stata/here")
        self.assertEqual("refused", result["status"])
        self.assertIn("not its current saved revision",
                      result["refusal"])
        self.assertEqual([], asked)


if __name__ == "__main__":
    unittest.main()
