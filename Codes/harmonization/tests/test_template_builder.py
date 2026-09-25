"""Tests for the GLD template do-file writer of step 7.

The writer works on the card files alone. No model call, no network
call, and no Stata run happens anywhere in here. The tests plant
invented cards from card_fixtures and read the one text the writer
builds.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parents[2] / "Codes" / "readiness"))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import revisions  # noqa: E402
import template_builder  # noqa: E402

APPROVED = {"state": "approved", "history": [],
            "approved_by": "the reviewer",
            "approved_at": "2026-09-20T10:00:00+00:00"}
APPROVED_LATER = {"state": "approved", "history": [],
                  "approved_by": "the reviewer",
                  "approved_at": "2026-09-21T09:30:00+00:00"}


def _card(parts: dict, *, review: dict | None = None,
          checker: dict | None = None,
          agent_flags: list[dict] | None = None) -> dict:
    return card_mod.build_card(
        review=review,
        checker=checker or {"verdict": "ok", "flags": []},
        agent_flags=agent_flags, **parts)


def demo_cards() -> list[dict]:
    """Four invented cards. age and wage are approved, wage with an
    agent flag. marital is pending. occup_isco is skipped with a
    checker flag."""
    age = _card(fx.age_parts(), review=APPROVED)
    wage = _card(fx.wage_parts(), review=APPROVED_LATER,
                 agent_flags=[{"about": "top bracket",
                               "reason": "the midpoint rule is an "
                                         "assumption"}])
    marital = _card(fx.marital_parts())
    occup = _card(fx.occup_parts(),
                  review={"state": "skipped", "history": [],
                          "approved_by": None, "approved_at": None},
                  checker={"verdict": "flag", "flags": [
                      {"kind": "lookup",
                       "text": "three codes have no match"}]})
    return [age, wage, marital, occup]


def plant(cards_dir: Path, cards: list[dict]) -> None:
    for card in cards:
        attempt = revisions.begin(cards_dir, card["variable"],
                                  {"input_revision": "template-test"})
        revisions.succeed(cards_dir, attempt, card)


class WithSurvey(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.survey = (Path(self._tmp.name).resolve()
                       / "TST_2026_LFS")
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir, demo_cards())

    def tearDown(self):
        self._tmp.cleanup()

    def build(self) -> str:
        return template_builder.build_do(self.survey)


class TestBuildText(WithSurvey):
    def test_approved_blocks_sit_inside_their_markers(self):
        text = self.build()
        self.assertIn("*<_age_>\n"
                      "gen age = B4_q5\n"
                      "replace age = 98 if age > 98 & age != .\n"
                      "*</_age_>", text)
        self.assertIn("*<_wage_>", text)
        self.assertIn("*</_wage_>", text)

    def test_the_blocks_follow_the_template_order(self):
        """demography before labor; alphabetical inside a section."""
        text = self.build()
        positions = [text.index(f"*<_{name}_>")
                     for name in ("age", "marital", "occup_isco",
                                  "wage")]
        self.assertEqual(positions, sorted(positions))

    def test_a_pending_card_contributes_the_withheld_comment(self):
        text = self.build()
        self.assertIn("*<_marital_>\n"
                      "* marital is not approved yet (state: pending); "
                      "the block is withheld.\n"
                      "*</_marital_>", text)
        self.assertNotIn("gen marital = .", text)

    def test_a_skipped_card_names_its_state(self):
        text = self.build()
        self.assertIn("* occup_isco is not approved yet "
                      "(state: skipped); the block is withheld.", text)

    def test_the_note_comment_carries_the_flags(self):
        text = self.build()
        self.assertIn("/* <_wage_note> top bracket: the midpoint rule "
                      "is an assumption </_wage_note> */", text)
        self.assertIn("/* <_occup_isco_note> FLAG (lookup): three "
                      "codes have no match </_occup_isco_note> */",
                      text)
        self.assertNotIn("<_age_note>", text)

    def test_the_header_names_the_survey_and_the_counts(self):
        text = self.build()
        self.assertIn("* GLD template do-file: TST_2026_LFS", text)
        self.assertIn("* cards: 2 approved, 2 withheld", text)
        self.assertIn("* generated from the newest approval stamp: "
                      "2026-09-21T09:30:00+00:00", text)

    def test_the_locals_and_the_use_line(self):
        text = self.build()
        work = self.survey / "Work"
        self.assertIn(f'local path_prep "{work / "harmonization-prep"}"',
                      text)
        self.assertIn(f'local path_work "{work / "harmonization"}"',
                      text)
        self.assertIn('use "`path_prep\'/assembly/assembled.dta", clear',
                      text)

    def test_the_keep_line_lists_only_the_approved_variables(self):
        text = self.build()
        self.assertIn("keep age wage", text)
        self.assertIn("keep line lists only the approved variables",
                      text)

    def test_the_save_line(self):
        text = self.build()
        self.assertIn('save "`path_work\'/TST_2026_LFS_ALL.dta", '
                      "replace", text)

    def test_zero_approvals_gives_no_keep_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            survey = Path(tmp) / "TST_2026_LFS"
            cards_dir = survey / "Work" / "harmonization" / "cards"
            plant(cards_dir, [_card(fx.age_parts())])
            text = template_builder.build_do(survey)
        self.assertNotIn("\nkeep ", text)
        self.assertIn("no variable is approved yet", text)
        self.assertNotIn("generated from the newest approval stamp",
                         text)

    def test_two_builds_give_byte_identical_text(self):
        self.assertEqual(self.build(), self.build())

    def test_no_path_shows_a_drive_alias(self):
        import short_paths  # noqa: PLC0415

        with tempfile.TemporaryDirectory() as tmp:
            alias = Path(tmp).resolve() / "alias"
            durable = Path(tmp).resolve() / "durable"
            alias.mkdir()
            survey = alias / "TST_2026_LFS"
            cards_dir = survey / "Work" / "harmonization" / "cards"
            plant(cards_dir, demo_cards())
            with short_paths.shown_as(alias, durable):
                text = template_builder.build_do(survey)
            self.assertNotIn(str(alias), text)
            self.assertIn(str(durable / "TST_2026_LFS"), text)
        self.assertNotIn("\\\\?\\", text)
        self.assertEqual(short_paths.durable_text(text), text)


class TestWriteAndCli(WithSurvey):
    def test_write_do_lands_in_the_durable_work_folder(self):
        path = template_builder.write_do(self.survey)
        self.assertEqual(path, self.survey / "Work" / "harmonization"
                         / "TST_2026_LFS_ALL.do")
        self.assertEqual(path.read_text(encoding="utf-8"),
                         template_builder.build_do(self.survey))

    def test_write_do_honors_an_explicit_out_path(self):
        out = self.survey / "elsewhere" / "custom.do"
        path = template_builder.write_do(self.survey, out)
        self.assertEqual(path, out)
        self.assertTrue(out.is_file())

    def _run_cli(self, *extra: str):
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run(
            [sys.executable, str(HERE.parent / "template_builder.py"),
             str(self.survey), *extra],
            capture_output=True, text=True, env=env)

    def test_the_cli_writes_the_file_and_prints_the_counts(self):
        done = self._run_cli()
        self.assertEqual(done.returncode, 0, done.stderr)
        expected = (self.survey / "Work" / "harmonization"
                    / "TST_2026_LFS_ALL.do")
        self.assertTrue(expected.is_file())
        # CHANGED (2026-09-25): the printed lines of the mock's words:
        # the path from the folder that holds Work, the approved share
        # of the run's variables, and one sentence on what the do-file
        # holds. The old lines were "saved <path>" and "2 approved, 2
        # withheld". The CLI prints to a pipe here, so the plain form
        # with the mark word shows.
        shown = Path("Work", "harmonization", "TST_2026_LFS_ALL.do")
        self.assertIn(f"ok    template: {shown} (2 of 4 variables)\n",
                      done.stdout)
        self.assertIn("The do-file holds the code of 2 approved cards. It "
                      "leaves out the code of 2 cards that are not approved "
                      "yet.", done.stdout)
        self.assertNotIn("\x1b", done.stdout)

    def test_the_cli_honors_out(self):
        out = self.survey / "custom.do"
        done = self._run_cli("--out", str(out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(out.is_file())
        self.assertIn(str(out), done.stdout)


class TestReviewWiring(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.survey = (Path(self._tmp.name).resolve()
                       / "TST_2026_LFS")
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir,
              [_card(fx.age_parts()), _card(fx.marital_parts())])
        self.template = (self.survey / "Work" / "harmonization"
                         / "TST_2026_LFS_ALL.do")

    def tearDown(self):
        self._tmp.cleanup()

    def _run(self, answers: list[str]) -> list[str]:
        import simulate  # noqa: PLC0415

        review = simulate._import_by_path(
            "harmonization_review", HERE.parent / "review.py")
        keys = iter(answers)

        def ask(prompt: str) -> str:
            try:
                return next(keys)
            except StopIteration:
                raise EOFError from None

        lines: list[str] = []
        review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                          ask=ask, say=lines.append,
                          actor="the reviewer", legend={}).run()
        return lines

    def test_approving_everything_writes_the_template(self):
        lines = self._run(["a", "a"])
        self.assertTrue(self.template.is_file())
        # CHANGED (2026-09-25): the path prints from the folder that
        # holds Work, as the mock prints every path.
        shown = Path("Work", "harmonization", "TST_2026_LFS_ALL.do")
        self.assertIn(f"template: {shown} (2 of 2 variables)", lines)
        text = self.template.read_text(encoding="utf-8")
        self.assertIn("*<_age_>", text)
        self.assertIn("keep age marital", text)

    def test_zero_approvals_writes_nothing(self):
        lines = self._run(["k", "k", "n"])
        self.assertFalse(self.template.exists())
        self.assertFalse(any(line.startswith("template:")
                             for line in lines))

    def test_a_partial_run_reports_the_partial_count(self):
        lines = self._run(["a"])
        self.assertTrue(self.template.is_file())
        # CHANGED (2026-09-25): the path prints from the folder that
        # holds Work, as the mock prints every path.
        shown = Path("Work", "harmonization", "TST_2026_LFS_ALL.do")
        self.assertIn(f"template: {shown} (1 of 2 variables)", lines)
        text = self.template.read_text(encoding="utf-8")
        self.assertIn("* marital is not approved yet (state: pending); "
                      "the block is withheld.", text)


class TestSummaryLines(unittest.TestCase):
    """The printed lines of the command, in both forms."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.survey = Path(self._tmp.name).resolve() / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        self.path = self.survey / "Work" / "harmonization" / "X_ALL.do"
        self._env = mock.patch.dict(os.environ)
        self._env.start()
        os.environ.pop("GLD_SCHEMA_DIR", None)

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_no_approval_says_that_the_file_holds_no_code(self):
        plant(self.cards_dir, [_card(fx.age_parts())])
        lines = template_builder.summary_lines(self.survey, self.path)
        shown = Path("Work", "harmonization", "X_ALL.do")
        self.assertEqual(lines, [
            f"flag  template: {shown} (0 of 1 variable)",
            "No card is approved yet, so the do-file holds no code."])

    def test_the_styled_form_has_the_glyph_and_the_same_words(self):
        import theme  # noqa: PLC0415

        plant(self.cards_dir, [_card(fx.age_parts(), review=APPROVED)])
        plain = template_builder.summary_lines(self.survey, self.path)
        styled = template_builder.summary_lines(
            self.survey, self.path, styled=True,
            marks=theme.GLYPH_SETS["unicode"])
        self.assertIn(card_mod._ANSI_GREEN + "✓", styled[0])
        bare = [re.sub(r"\x1b\[[0-9;]*m", "", line).strip()
                for line in styled]
        self.assertEqual(bare[0].replace("✓", "ok   "), plain[0])
        self.assertEqual(bare[1], plain[1])
        self.assertEqual(plain[1], "The do-file holds the code of 1 "
                                   "approved card.")


if __name__ == "__main__":
    unittest.main()
