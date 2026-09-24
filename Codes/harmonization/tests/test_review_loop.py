"""Tests for the review loop of step 7: the resume banner, the order,
the stamps through revisions, the skip offer, the undo, the spawn
seam with its summary approve, and the page opener.

Every keyboard is scripted, like the prep chat's tests. No model call
and no network call happens anywhere in here.
"""
from __future__ import annotations

import sys
import unittest
import tempfile
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import execution_context as ec  # noqa: E402
import execution_fixtures as execution_fx  # noqa: E402
import revisions  # noqa: E402
import simulate  # noqa: E402
import variable_contract as vc  # noqa: E402

# The plain module name "review" belongs to Codes/docreview when the
# whole suite shares one process, so the loop loads by its file path.
review = simulate._import_by_path("harmonization_review",
                                  HERE.parent / "review.py")


def _labor_card(variable: str, *, flagged: bool = False,
                base=fx.age_parts) -> dict:
    parts = base()
    parts["variable"] = variable
    parts["section"] = "labor"
    checker = {"verdict": "flag", "flags": [
        {"kind": "universe", "text": f"{variable} has an open objection",
         "suggestion": "check the universe"}]} if flagged \
        else {"verdict": "ok", "flags": []}
    return card_mod.build_card(checker=checker, **parts)


def demo_cards() -> list[dict]:
    """Two sections. demography: age, marital (clean). labor: empstat
    (flagged), wage (imputation transform), lstatus (clean)."""
    age = fx.age_card()
    marital = fx.marital_card()
    empstat = _labor_card("empstat", flagged=True)
    wage = fx.wage_card()
    lstatus = _labor_card("lstatus")
    return [age, marital, empstat, wage, lstatus]


def plant(cards_dir: Path, cards: list[dict]) -> None:
    for card in cards:
        attempt = revisions.begin(cards_dir, card["variable"],
                                  {"input_revision": "review-test"})
        revisions.succeed(cards_dir, attempt, card)


class Keyboard:
    """A scripted keyboard that records every prompt."""

    def __init__(self, answers: list[str]) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)


def run_loop(cards_dir: Path, answers: list[str], *,
             spawn=None, opener=None) -> tuple[dict, list[str], Keyboard]:
    keys = Keyboard(answers)
    lines: list[str] = []
    loop = review.ReviewLoop(cards_dir.parent.parent.parent,
                             cards_dir=cards_dir, ask=keys,
                             say=lines.append, spawn=spawn,
                             opener=opener, actor="the reviewer",
                             legend={})
    # These screen-behavior fixtures predate execution receipts. Focused gate
    # tests below use the real validator and a complete survey context.
    loop._validate_binding_inputs = lambda *_args, **_kwargs: None
    return loop.run(), lines, keys


def binding_age_survey(root: Path) -> tuple[Path, Path, Path]:
    """One real execution receipt bound to a copied age knowledge page."""
    survey, _data, paths, _plan = execution_fx.write_survey(root)
    context = ec.load(survey)
    source = (HERE.parents[2] / "Environment Prepping" / "GLD Schema"
              / "DEM" / "VAR-age.md")
    page = root / "schema" / "DEM" / "VAR-age.md"
    page.parent.mkdir(parents=True)
    page.write_bytes(source.read_bytes())
    contract = vc.compile_page(page, source_name="DEM/VAR-age.md")
    validation = vc.make_receipt(contract, [{
        "check": "fixture", "status": "pass",
        "message": "the fixture contract was checked",
    }])
    receipt = deepcopy(context.receipt)
    receipt["gld_knowledge"] = {
        "path": str(page), **ec.file_fingerprint(page),
        "contract_sha256": vc.contract_hash(contract),
    }
    receipt["input_revision"] = revisions.fingerprint({
        key: value for key, value in receipt.items()
        if key != "input_revision"})

    card = fx.age_card()
    card["contract_validation"] = validation
    card["provenance"] = {
        "facts": {}, "case_derived": card["case"], "attempts": [],
        "spend": {}, "input_revision": receipt,
    }
    card_mod.check_card(card)
    plant(paths["cards_dir"], [card])
    return survey, paths["cards_dir"], page


class WithCards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir, demo_cards())

    def tearDown(self):
        self._tmp.cleanup()

    def state(self, variable: str) -> str:
        current = {c["variable"]: c
                   for c in revisions.load_current(self.cards_dir)}
        return current[variable]["review"]["state"]

    def card(self, variable: str) -> dict:
        current = {c["variable"]: c
                   for c in revisions.load_current(self.cards_dir)}
        return current[variable]


class TestOrderAndBanners(WithCards):
    def test_no_resume_banner_on_a_fresh_survey(self):
        _, lines, _ = run_loop(self.cards_dir, [])
        self.assertNotIn("approved", lines[0])
        self.assertIn("reviewing section demography (2 cards)", lines)

    def test_the_section_banner_names_the_flags_and_the_order(self):
        _, lines, _ = run_loop(self.cards_dir, ["a", "a"])
        self.assertIn("reviewing section labor (3 cards)", lines)
        self.assertIn("section checker: 1 flag (empstat)", lines)
        self.assertEqual(
            lines.count("review order: flagged first, then transforms, "
                        "then clean."), 2,
            "the order line prints once per section")

    def test_flagged_first_then_transforms_then_clean(self):
        _, _, keys = run_loop(self.cards_dir,
                              ["a", "a", "a", "a", "a"])
        self.assertEqual(keys.prompts,
                         ["age > ", "marital > ", "empstat > ",
                          "wage > ", "lstatus > "])

    def test_the_resume_banner_from_planted_states(self):
        _, _, _ = run_loop(self.cards_dir, ["a", "a", "a", "k"])
        _, lines, _ = run_loop(self.cards_dir, [])
        self.assertEqual(
            lines[0],
            "demography 2 of 2 approved; labor at card 2 of 3 "
            "(1 approved, 1 skipped)")

    def test_the_prompt_carries_the_variable_name(self):
        _, _, keys = run_loop(self.cards_dir, ["a"])
        self.assertEqual(keys.prompts[0], "age > ")


class TestApprove(WithCards):
    def test_approve_stamps_through_revisions_immediately(self):
        run_loop(self.cards_dir, ["a"])
        card = self.card("age")
        self.assertEqual(card["review"]["state"], "approved")
        self.assertEqual(card["review"]["approved_by"], "the reviewer")
        self.assertTrue(card["review"]["approved_at"])

    def test_the_approve_confirmation_carries_both_bearings(self):
        _, lines, _ = run_loop(self.cards_dir, ["a"])
        self.assertIn("approved -> template  (demography 1 of 2; "
                      "survey 1 of 5)", lines)

    def test_a_kill_between_two_cards_loses_nothing(self):
        """The first approve lands on disk; the rerun resumes at the
        second card."""
        run_loop(self.cards_dir, ["a"])  # the keyboard dies after one
        self.assertEqual(self.state("age"), "approved")
        _, lines, keys = run_loop(self.cards_dir, [])
        self.assertEqual(
            lines[0], "demography at card 2 of 2 (1 approved, 0 skipped)")
        self.assertEqual(keys.prompts[0], "marital > ")

    def test_the_section_summary_line(self):
        _, lines, _ = run_loop(self.cards_dir, ["a", "a"])
        self.assertIn("section demography complete: 2 approved, "
                      "0 skipped", lines)


class TestBindingReceiptGate(unittest.TestCase):
    """Approval and template writing recheck the durable GLD contract."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        self.survey, self.cards_dir, self.page = binding_age_survey(root)
        self.template = (self.cards_dir.parent
                         / f"{self.survey.name}_ALL.do")

    def tearDown(self):
        self._tmp.cleanup()

    def run_review(self, answers: list[str]) -> tuple[dict, list[str]]:
        lines: list[str] = []
        loop = review.ReviewLoop(
            self.survey, cards_dir=self.cards_dir,
            ask=Keyboard(answers), say=lines.append,
            actor="the reviewer", legend={},
            sweep=lambda _section: {"attached": [], "refreshed": []})
        return loop.run(), lines

    def test_current_page_and_contract_allow_approval_and_template(self):
        result, lines = self.run_review(["a"])
        self.assertEqual(result,
                         {"approved": 1, "skipped": 0,
                          "stopped": False})
        saved = revisions.load_current(self.cards_dir)[0]
        self.assertEqual(saved["review"]["state"], "approved")
        self.assertTrue(self.template.is_file())
        self.assertTrue(any(line.startswith("template:")
                            for line in lines))

    def test_page_changed_after_card_creation_refuses_approval(self):
        self.page.write_text(
            self.page.read_text(encoding="utf-8") + "\nchanged after coding\n",
            encoding="utf-8")
        result, lines = self.run_review(["a"])
        saved = revisions.load_current(self.cards_dir)[0]
        self.assertEqual(saved["review"]["state"], "pending")
        self.assertEqual(result["approved"], 0)
        self.assertTrue(result["stopped"])
        self.assertFalse(self.template.exists())
        text = "\n".join(lines)
        self.assertIn("approval refused for age", text)
        self.assertIn("GLD knowledge page changed", text)
        self.assertIn("Recompute age", text)

    def test_precontract_card_must_be_recomputed_before_approval(self):
        card = revisions.load_current(self.cards_dir)[0]
        card.pop("contract_validation")
        card.pop("provenance")
        revisions.succeed(
            self.cards_dir,
            revisions.begin(self.cards_dir, card["variable"]), card)

        result, lines = self.run_review(["a"])
        saved = revisions.load_current(self.cards_dir)[0]
        self.assertEqual(saved["review"]["state"], "pending")
        self.assertEqual(result["approved"], 0)
        self.assertTrue(result["stopped"])
        self.assertIn("no versioned input receipt", "\n".join(lines))

    def test_stale_preapproved_card_cannot_emit_a_template(self):
        card = revisions.load_current(self.cards_dir)[0]
        card["review"] = {
            **card["review"], "state": "approved",
            "approved_by": "earlier reviewer",
            "approved_at": "2026-09-24T12:00:00+00:00",
        }
        revisions.save_current(card, self.cards_dir)
        import template_builder  # noqa: PLC0415
        template_builder.write_do(
            self.survey, cards_dir=self.cards_dir)
        self.assertTrue(self.template.is_file())
        self.page.write_text(
            self.page.read_text(encoding="utf-8") + "\nchanged later\n",
            encoding="utf-8")

        result, lines = self.run_review([])
        self.assertEqual(result["approved"], 1)
        self.assertTrue(result["stopped"])
        self.assertFalse(self.template.exists())
        text = "\n".join(lines)
        self.assertIn("template not written", text)
        self.assertIn("GLD knowledge page changed", text)
        self.assertIn("Recompute", text)


class TestSkip(WithCards):
    def test_skip_returns_at_the_end_and_the_offer_reviews_it(self):
        result, lines, keys = run_loop(
            self.cards_dir, ["k", "a", "y", "a", "a", "a", "a"])
        self.assertIn("skipped -> returns at the end of this section",
                      lines)
        self.assertIn("1 skipped (age): review them now? [y]es [n]o ",
                      keys.prompts)
        self.assertEqual(self.state("age"), "approved")
        self.assertEqual(result["skipped"], 0)

    def test_the_offer_declined_keeps_the_skip(self):
        result, lines, _ = run_loop(
            self.cards_dir, ["k", "a", "n", "a", "a", "a"])
        self.assertEqual(self.state("age"), "skipped")
        self.assertEqual(result["skipped"], 1)
        self.assertIn("section demography complete: 1 approved, "
                      "1 skipped", lines)


class TestUndo(WithCards):
    def test_undo_restores_pending_once(self):
        _, lines, keys = run_loop(self.cards_dir, ["a", "u", "a", "a"])
        self.assertIn("undone: age was approved and is pending again",
                      lines)
        # The undone card is prompted again before marital.
        self.assertEqual(keys.prompts[:4],
                         ["age > ", "marital > ", "age > ",
                          "marital > "])
        self.assertEqual(self.state("age"), "approved")

    def test_undo_with_nothing_to_undo_says_so(self):
        _, lines, _ = run_loop(self.cards_dir, ["u", "a"])
        self.assertIn("nothing to undo in this session.", lines)

    def test_undo_is_one_level(self):
        """The second u in a row has nothing left: one level is the
        whole memory. The reopened card is then approved again."""
        _, lines, _ = run_loop(self.cards_dir, ["a", "a", "u", "u", "a"])
        self.assertEqual(
            lines.count("nothing to undo in this session."), 1)
        self.assertEqual(
            lines.count("undone: marital was approved and is pending "
                        "again"), 1)
        self.assertEqual(self.state("marital"), "approved")


class TestSpawn(WithCards):
    def spawn_fake(self):
        calls = []

        def seam(card: dict, note: str) -> dict:
            calls.append((card["variable"], note))
            fresh = deepcopy(card)
            block = fresh["logic"]["stata_block"]
            fresh["logic"]["stata_block"] = (
                block + "\nreplace empstat = . if age < 15")
            fresh["checker"] = {"verdict": "ok", "flags": []}
            engine = dict(fresh["numbers"]["engine"])
            engine["missing"] = engine.get("missing", 0) + 100
            fresh["numbers"] = {**fresh["numbers"], "engine": engine,
                                "stata_agrees": None}
            return fresh

        seam.calls = calls
        return seam

    def test_the_seam_receives_the_whole_card_and_the_note(self):
        seam = self.spawn_fake()
        run_loop(self.cards_dir,
                 ["a", "a", "s exclude children from the universe", "a"],
                 spawn=seam)
        self.assertEqual(seam.calls,
                         [("empstat", "exclude children from the universe")])

    def test_the_summary_approve_writes_history_without_reprinting(self):
        seam = self.spawn_fake()
        _, lines, _ = run_loop(
            self.cards_dir,
            ["a", "a", "s exclude children from the universe", "a"],
            spawn=seam)
        text = "\n".join(lines)
        self.assertEqual(
            text.count("-- labor 1 of 3: empstat"), 1,
            "the full card is not reprinted after the spawn")
        self.assertIn("re-run after your note: exclude children from "
                      "the universe", lines)
        self.assertIn("changed logic:", lines)
        self.assertIn("   replace empstat = . if age < 15", lines)
        self.assertIn("flag cleared", lines)
        refreshed = next(line for line in lines
                         if line.startswith("  NUMBERS"))
        self.assertIn("missing 314", refreshed)
        self.assertNotIn("Stata agrees", refreshed,
                         "the stale Stata stamp does not survive a re-run")
        card = self.card("empstat")
        self.assertEqual(card["review"]["state"], "approved")
        history = card["review"]["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["note"],
                         "exclude children from the universe")
        self.assertEqual(history[0]["outcome"], "flag cleared")

    def test_remaining_flags_show_in_the_summary(self):
        def seam(card: dict, note: str) -> dict:
            fresh = deepcopy(card)
            fresh["checker"] = {"verdict": "flag", "flags": [
                {"kind": "universe", "text": "still open"}]}
            fresh["numbers"] = {**fresh["numbers"], "stata_agrees": None}
            return fresh

        _, lines, _ = run_loop(
            self.cards_dir, ["a", "a", "s try again", "k", "n"],
            spawn=seam)
        self.assertIn("FLAG (universe): still open", lines)
        self.assertNotIn("flag cleared", lines)
        history = self.card("empstat")["review"]["history"]
        self.assertEqual(history[0]["outcome"], "flags remain (universe)")

    def test_a_note_less_s_asks_for_the_note(self):
        _, lines, _ = run_loop(self.cards_dir, ["s", "a"],
                               spawn=self.spawn_fake())
        self.assertIn("type the note after s, like: "
                      "s exclude unpaid family work", lines)


class TestStaleUpstream(WithCards):
    """The option-b staleness surface: the yellow FLAG (upstream) line
    on the card screen and the count in the resume banner."""

    def make_stale(self) -> None:
        lst = self.card("lstatus")
        wage = deepcopy(self.card("wage"))
        wage["upstream"] = {"lstatus": revisions.fingerprint(lst)}
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "wage"), wage)
        changed = deepcopy(lst)
        changed["logic"]["stata_block"] = "gen lstatus = 2"
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "lstatus"),
                          changed)

    def test_a_matching_upstream_receipt_shows_no_flag(self):
        lst = self.card("lstatus")
        wage = deepcopy(self.card("wage"))
        wage["upstream"] = {"lstatus": revisions.fingerprint(lst)}
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "wage"), wage)
        _, lines, _ = run_loop(self.cards_dir, [])
        text = "\n".join(lines)
        self.assertNotIn("changed upstream", text)
        self.assertNotIn("FLAG (upstream)", text)

    def test_the_stale_card_shows_the_flag_and_the_banner_counts_it(self):
        self.make_stale()
        result, lines, _ = run_loop(self.cards_dir, ["a"] * 5)
        text = "\n".join(lines)
        self.assertIn("1 card with a changed upstream input", lines[0])
        self.assertIn("FLAG (upstream): lstatus changed after this "
                      "card was coded", text)
        # The flag row appears through the checker machinery, and the
        # approve key still overrides it: the stale card is approved.
        self.assertIn("overrides the open flag", text)
        self.assertEqual(5, result["approved"])
        self.assertEqual("approved", self.state("wage"))
        # The flag is display only; the saved card keeps its checker.
        self.assertEqual([], self.card("wage")["checker"]["flags"])


class TestPageOpener(WithCards):
    def test_p_calls_the_opener_with_the_right_page_file(self):
        pages = self.cards_dir.parent / "pages"
        pages.mkdir(parents=True)
        wanted = pages / "questionnaire-page-012.pdf"
        wanted.write_bytes(b"%PDF-1.4 fake page")
        opened = []
        run_loop(self.cards_dir, ["p", "a"], opener=opened.append)
        self.assertEqual(opened, [wanted])

    def test_a_failing_opener_prints_the_path(self):
        pages = self.cards_dir.parent / "pages"
        pages.mkdir(parents=True)
        wanted = pages / "questionnaire-page-012.pdf"
        wanted.write_bytes(b"%PDF-1.4 fake page")

        def opener(path):
            raise OSError("no display")

        _, lines, _ = run_loop(self.cards_dir, ["p", "a"], opener=opener)
        self.assertIn(f"could not open the page; the file is at {wanted}",
                      lines)


class TestSectionFilter(WithCards):
    """The --section filter the autopilot uses, one section per call."""

    def run_section(self, section: str, answers: list[str]
                    ) -> tuple[dict, list[str], Keyboard]:
        keys = Keyboard(answers)
        lines: list[str] = []
        loop = review.ReviewLoop(self.cards_dir.parent.parent.parent,
                                 cards_dir=self.cards_dir, ask=keys,
                                 say=lines.append,
                                 actor="the reviewer", legend={},
                                 section=section)
        loop._validate_binding_inputs = lambda *_args, **_kwargs: None
        return loop.run(), lines, keys

    def test_only_the_named_sections_cards_show(self):
        summary, lines, _ = self.run_section("labor", ["a", "a", "a"])
        text = "\n".join(lines)
        self.assertIn("reviewing section labor (3 cards)", text)
        self.assertNotIn("reviewing section demography", text)
        self.assertEqual(summary["approved"], 3)
        for variable in ("empstat", "wage", "lstatus"):
            self.assertEqual(self.state(variable), "approved")
        for variable in ("age", "marital"):
            self.assertEqual(self.state(variable), "pending")

    def test_the_same_stamps_and_the_template_write(self):
        _, lines, _ = self.run_section("labor", ["a", "a", "a"])
        card = self.card("empstat")
        self.assertEqual(card["review"]["approved_by"], "the reviewer")
        self.assertTrue(any(line.startswith("template:")
                            for line in lines))

    def test_flagged_cards_still_come_first_inside_the_section(self):
        _, _, keys = self.run_section("labor", [])
        self.assertEqual(keys.prompts[0], "empstat > ")

    def test_an_unknown_section_says_so_and_reviews_nothing(self):
        summary, lines, _ = self.run_section("nope", [])
        self.assertEqual(summary,
                         {"approved": 0, "skipped": 0,
                          "stopped": False})
        self.assertIn(f"no cards in section nope under "
                      f"{self.cards_dir}", lines)
        self.assertFalse(any(line.startswith("template:")
                             for line in lines))


if __name__ == "__main__":
    unittest.main()
