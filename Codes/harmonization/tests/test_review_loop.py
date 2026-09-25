"""Tests for the review loop of step 7: the resume banner, the order,
the stamps through revisions, the skip offer, the undo, the spawn
seam with its summary approve, and the page opener.

The screens follow the mock of the redesigned run (version 3), which
the owner approved on 2026-09-25: the section frame, the bar line
above each card, the answer lines, the unconnected spawn key, the
cards that open again after a new flag, the --no-sweep flag and the
counts of the run. An assertion that changed with the redesign carries
a "CHANGED (2026-09-25)" comment with the reason.

Every keyboard is scripted, like the prep chat's tests. No model call
and no network call happens anywhere in here. Every survey, card and
number in here is invented for the tests.
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import unittest
import tempfile
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import card as card_mod  # noqa: E402
import card_fixtures as fx  # noqa: E402
import progress  # noqa: E402
import revisions  # noqa: E402
import simulate  # noqa: E402
import theme  # noqa: E402

# The plain module name "review" belongs to Codes/docreview when the
# whole suite shares one process, so the loop loads by its file path.
review = simulate._import_by_path("harmonization_review",
                                  HERE.parent / "review.py")

CYAN = "\x1b[36m"
DIM = "\x1b[2m"
BOLD = "\x1b[1m"
RESET = "\x1b[0m"
RED = card_mod._ANSI_RED
YELLOW = card_mod._ANSI_YELLOW
GREEN = card_mod._ANSI_GREEN

_CSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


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


class _Terminal(io.StringIO):
    """A stream that says it is a terminal."""

    def isatty(self) -> bool:  # noqa: D102
        return True


_EMPTY_SCHEMA = tempfile.TemporaryDirectory(prefix="review-schema-")


def tearDownModule() -> None:
    _EMPTY_SCHEMA.cleanup()


def empty_schema() -> Path:
    """A GLD Schema folder with no VAR page, so the counts come from
    the cards alone and never from the repository's folder."""
    return Path(_EMPTY_SCHEMA.name)


def run_loop(cards_dir: Path, answers: list[str], *,
             spawn=None, opener=None, schema: Path | None = None,
             **options) -> tuple[dict, list[str], Keyboard]:
    keys = Keyboard(answers)
    lines: list[str] = []
    loop = review.ReviewLoop(cards_dir.parent.parent.parent,
                             cards_dir=cards_dir, ask=keys,
                             say=lines.append, spawn=spawn,
                             opener=opener, actor="the reviewer",
                             legend={},
                             gld_schema=schema or empty_schema(),
                             quiet=options.pop("quiet", False),
                             **options)
    return loop.run(), lines, keys


def clean_env():
    """A context with the theme and pilot variables cleared."""
    patch = mock.patch.dict(os.environ)
    patch.start()
    for key in ("GLD_PLAIN", "GLD_THEME", "GLD_GLYPHS", progress.ENV_PILOT,
                progress.ENV_SCHEMA):
        os.environ.pop(key, None)
    return patch


class WithCards(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = clean_env()
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir, demo_cards())

    def tearDown(self):
        self._env.stop()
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
        # CHANGED (2026-09-25): a review by hand prints the box line of
        # the mock first. A fresh survey says "starting" and prints no
        # section states. The section frame is the mock's rule.
        self.assertEqual(lines[0],
                         "GLD HARMONIZATION - TST_2026_LFS - starting")
        self.assertNotIn("approved", lines[1])
        self.assertIn(theme.plain_rule(
            "section 1 of 2: demography, your review"), lines)

    def test_the_section_banner_names_the_flags_and_the_order(self):
        _, lines, _ = run_loop(self.cards_dir, ["a", "a"])
        # CHANGED (2026-09-25): the flags line and the order line of the
        # mock. A section with no flag prints both on one line.
        self.assertIn(theme.plain_rule("section 2 of 2: labor, your review"),
                      lines)
        self.assertIn("flag  1 flag: empstat", lines)
        self.assertIn("0 flags, review order: flags, transforms, clean",
                      lines)
        self.assertEqual(
            sum(1 for line in lines
                if line.endswith("review order: flags, transforms, clean")),
            2, "the order line prints once per section")

    def test_flagged_first_then_transforms_then_clean(self):
        _, _, keys = run_loop(self.cards_dir,
                              ["a", "a", "a", "a", "a"])
        self.assertEqual(keys.prompts,
                         ["age > ", "marital > ", "empstat > ",
                          "wage > ", "lstatus > "])

    def test_the_resume_banner_from_planted_states(self):
        _, _, _ = run_loop(self.cards_dir, ["a", "a", "a", "k"])
        _, lines, _ = run_loop(self.cards_dir, [])
        # CHANGED (2026-09-25): the resume banner of the mock (screen
        # 17): the box line, then the state of each section.
        self.assertEqual(lines[0],
                         "GLD HARMONIZATION - TST_2026_LFS - resuming")
        self.assertEqual(lines[1],
                         "demography ok 2/2   labor 1/3 (1 skipped)")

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
        # CHANGED (2026-09-25): the mock's line (section 9.2). The two
        # counts are the approved counts of the section and of the
        # run, so an undo lowers them. The old line gave the card
        # position and the card number.
        self.assertIn("approved -> template  (demography 1 of 2; "
                      "total 1 of 5)", lines)

    def test_a_kill_between_two_cards_loses_nothing(self):
        """The first approve lands on disk; the rerun resumes at the
        second card."""
        run_loop(self.cards_dir, ["a"])  # the keyboard dies after one
        self.assertEqual(self.state("age"), "approved")
        _, lines, keys = run_loop(self.cards_dir, [])
        # CHANGED (2026-09-25): the state line of the resume banner.
        self.assertEqual(lines[1], "demography 1/2   labor 0/3")
        self.assertEqual(keys.prompts[0], "marital > ")

    def test_the_section_summary_line(self):
        _, lines, _ = run_loop(self.cards_dir, ["a", "a"])
        # CHANGED (2026-09-25): a review by hand ends each section with
        # one line in the mark-word form of the plain screens.
        self.assertIn("ok    demography: 2 of 2 approved", lines)


class TestSkip(WithCards):
    def test_skip_returns_at_the_end_and_the_offer_reviews_it(self):
        result, lines, keys = run_loop(
            self.cards_dir, ["k", "a", "y", "a", "a", "a", "a"])
        # CHANGED (2026-09-25): the mock's skip line and offer prompt.
        self.assertIn("skipped, it returns at the end of demography, "
                      "demography 0 of 2 approved", lines)
        self.assertIn("1 skipped card (age). Review it now? [y]es [n]o > ",
                      keys.prompts)
        self.assertEqual(self.state("age"), "approved")
        self.assertEqual(result["skipped"], 0)

    def test_the_offer_declined_keeps_the_skip(self):
        result, lines, _ = run_loop(
            self.cards_dir, ["k", "a", "n", "a", "a", "a"])
        self.assertEqual(self.state("age"), "skipped")
        self.assertEqual(result["skipped"], 1)
        # CHANGED (2026-09-25): the section line of a review by hand.
        self.assertIn("demography: 1 of 2 approved, 1 skipped", lines)


class TestUndo(WithCards):
    def test_undo_restores_pending_once(self):
        _, lines, keys = run_loop(self.cards_dir, ["a", "u", "a", "a"])
        # CHANGED (2026-09-25): the mock's undo line with the counts.
        self.assertIn("undone: age is pending again  (demography 0 of 2; "
                      "total 0 of 5)", lines)
        # The undone card is prompted again before marital.
        self.assertEqual(keys.prompts[:4],
                         ["age > ", "marital > ", "age > ",
                          "marital > "])
        self.assertEqual(self.state("age"), "approved")

    def test_undo_with_nothing_to_undo_says_so(self):
        _, lines, _ = run_loop(self.cards_dir, ["u", "a"])
        # CHANGED (2026-09-25): the mock's sentence.
        self.assertIn("There is nothing to undo. The review can undo only "
                      "your last answer.", lines)

    def test_undo_is_one_level(self):
        """The second u in a row has nothing left: one level is the
        whole memory. The reopened card is then approved again."""
        _, lines, _ = run_loop(self.cards_dir, ["a", "a", "u", "u", "a"])
        # CHANGED (2026-09-25): the mock's sentences.
        self.assertEqual(lines.count(review.NOTHING_TO_UNDO), 1)
        self.assertEqual(
            lines.count("undone: marital is pending again  (demography 1 "
                        "of 2; total 1 of 5)"), 1)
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
        # CHANGED (2026-09-25): the mock's sentence.
        self.assertIn("Type the note after s, for example: s exclude "
                      "unpaid family work", lines)


class TestSpawnNotConnected(WithCards):
    """Decision 7 of the mock: the s key keeps the approved key row,
    saves the note in review.history and says that spawn is not
    connected yet."""

    def test_the_note_is_saved_and_the_screen_says_so(self):
        _, lines, _ = run_loop(self.cards_dir,
                               ["s check the age universe", "a"])
        self.assertIn("Spawn is not connected yet. The review saved your "
                      "note on the card.", lines)
        self.assertIn("Skip the card with k, and change it by hand.", lines)
        card = self.card("age")
        history = card["review"]["history"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["note"], "check the age universe")
        self.assertEqual(history[0]["outcome"],
                         "spawn is not connected; the note is saved")
        # The next key still works: the card was approved after it.
        self.assertEqual(card["review"]["state"], "approved")

    def test_the_note_goes_through_the_revision_path(self):
        run_loop(self.cards_dir, ["s check the age universe"])
        card = self.card("age")
        self.assertEqual(card["review"]["state"], "pending")
        status = revisions.current_status(self.cards_dir, "age")
        self.assertEqual(status["card_sha256"], revisions.fingerprint(card))
        # Only the review member changed: the coding stays the same.
        self.assertEqual(card["logic"], fx.age_card()["logic"])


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
        self.assertNotIn("changed after the run coded", text)
        self.assertNotIn("FLAG (upstream)", text)

    def test_the_stale_card_shows_the_flag_and_the_banner_counts_it(self):
        self.make_stale()
        result, lines, _ = run_loop(self.cards_dir, ["a"] * 5)
        text = "\n".join(lines)
        # CHANGED (2026-09-25): the mock's banner line and flag words
        # (screen 17). The old words were "1 card with a changed
        # upstream input" and "lstatus changed after this card was
        # coded".
        self.assertIn("flag  1 card uses a card that changed after the run "
                      "coded it: wage.", lines)
        self.assertIn("  It comes back first in the review of its section.",
                      lines)
        self.assertIn("FLAG (upstream): lstatus changed after the run coded "
                      "this card", text)
        self.assertIn("suggestion: approve if the new lstatus card does not "
                      "change this card; otherwise skip it", text)
        # The flag row appears through the checker machinery, and the
        # approve key still overrides it: the stale card is approved.
        self.assertIn("overrides the open flag", text)
        self.assertEqual(5, result["approved"])
        self.assertEqual("approved", self.state("wage"))
        # The flag is display only; the saved card keeps its checker.
        self.assertEqual([], self.card("wage")["checker"]["flags"])

    def test_a_stale_card_counts_as_flagged_in_the_order(self):
        self.make_stale()
        _, lines, keys = run_loop(self.cards_dir, ["a", "a"])
        self.assertIn("flag  2 flags: empstat, wage", lines)


class TestPageOpener(WithCards):
    def test_p_calls_the_opener_with_the_right_page_file(self):
        pages = self.cards_dir.parent / "pages"
        pages.mkdir(parents=True)
        wanted = pages / "questionnaire-page-012.pdf"
        wanted.write_bytes(b"%PDF-1.4 fake page")
        opened = []
        _, lines, _ = run_loop(self.cards_dir, ["p", "a"],
                               opener=opened.append)
        self.assertEqual(opened, [wanted])
        self.assertIn("Page 12 of the questionnaire opens in your PDF "
                      "viewer.", lines)

    def test_a_failing_opener_prints_the_path(self):
        pages = self.cards_dir.parent / "pages"
        pages.mkdir(parents=True)
        wanted = pages / "questionnaire-page-012.pdf"
        wanted.write_bytes(b"%PDF-1.4 fake page")

        def opener(path):
            raise OSError("no display")

        _, lines, _ = run_loop(self.cards_dir, ["p", "a"], opener=opener)
        # CHANGED (2026-09-25): the mock's sentence, with the path from
        # the folder that holds Work.
        shown = str(Path("Work", "harmonization", "pages",
                         "questionnaire-page-012.pdf"))
        self.assertIn(f"The page did not open. The file is {shown}.", lines)


class TestPageLookup(WithCards):
    """The mock, section 9.2: an old card names no questionnaire, so
    the key looks the cited question id up in the encoded
    questionnaires and opens the page when exactly one holds it."""

    def loop(self, indexes: dict, opened: list) -> tuple:
        lines: list[str] = []
        held = review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                                 say=lines.append, opener=opened.append,
                                 actor="the reviewer", legend={},
                                 gld_schema=empty_schema())
        held._indexes = lambda: indexes
        return held, lines

    @staticmethod
    def index(document: str, ids: list[str]) -> dict:
        return {"document": f"/nowhere/{document}",
                "entries": [{"id": cited, "page": 12} for cited in ids]}

    @staticmethod
    def card(question) -> dict:
        return {"variable": "age", "section": "demography",
                "mapping": {"sources": [{"variable": "B4_q5",
                                         "question": question}]}}

    def page(self, slug: str) -> Path:
        pages = self.cards_dir.parent / "pages"
        pages.mkdir(parents=True, exist_ok=True)
        path = pages / f"{slug}-page-012.pdf"
        path.write_bytes(b"%PDF-1.4 fake page")
        return path

    def test_the_one_holder_opens_its_page(self):
        wanted = self.page("main")
        opened: list = []
        held, lines = self.loop({"main": self.index("Main.pdf", ["B4_q5"]),
                                 "roster": self.index("Roster.pdf", ["R1"])},
                                opened)
        held._open_page(self.card({"id": "B4_q5", "page": 12}))
        self.assertEqual(opened, [wanted])
        self.assertIn("Page 12 of Main.pdf opens in your PDF viewer.", lines)

    def test_two_holders_open_nothing_and_say_so(self):
        opened: list = []
        held, lines = self.loop({"main": self.index("Main.pdf", ["B4_q5"]),
                                 "roster": self.index("Roster.pdf",
                                                      ["B4_q5"])}, opened)
        held._open_page(self.card({"id": "B4_q5", "page": 12}))
        self.assertEqual(opened, [])
        self.assertIn("This card cites page 12, and 2 questionnaires hold "
                      "question B4_q5. The page did not open.", lines)

    def test_no_holder_opens_nothing_and_says_so(self):
        opened: list = []
        held, lines = self.loop({"main": self.index("Main.pdf", ["A1"]),
                                 "roster": self.index("Roster.pdf", ["R1"])},
                                opened)
        held._open_page(self.card({"id": "B4_q5", "page": 12}))
        self.assertEqual(opened, [])
        self.assertIn("This card cites page 12, and no encoded questionnaire "
                      "holds question B4_q5. The page did not open.", lines)

    def test_a_card_with_no_page_says_so(self):
        opened: list = []
        held, lines = self.loop({}, opened)
        held._open_page(self.card(None))
        self.assertIn("This card cites no questionnaire page.", lines)

    def test_a_missing_page_file_names_the_folder(self):
        opened: list = []
        held, lines = self.loop({}, opened)
        held._open_page(self.card({"id": "B4_q5", "page": 12}))
        self.assertEqual(opened, [])
        shown = str(Path("Work", "harmonization", "pages"))
        self.assertIn("The run cannot find page 12 of the questionnaire. "
                      f"The page files are in {shown}.", lines)


class TestSectionFilter(WithCards):
    """The --section filter the pilot uses, one section per call."""

    def run_section(self, section: str, answers: list[str]
                    ) -> tuple[dict, list[str], Keyboard]:
        return run_loop(self.cards_dir, answers, section=section)

    def test_only_the_named_sections_cards_show(self):
        summary, lines, _ = self.run_section("labor", ["a", "a", "a"])
        text = "\n".join(lines)
        # CHANGED (2026-09-25): the section frame of the mock.
        self.assertIn("-- section 2 of 2: labor, your review", text)
        self.assertNotIn("demography, your review", text)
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
        # CHANGED (2026-09-25): the mock's sentence.
        self.assertIn("nope has no card to review yet.", lines)
        self.assertFalse(any(line.startswith("template:")
                             for line in lines))


# ---------------------------------------------------------------------------
# the section codes, the card numbers and the counts of the run
# ---------------------------------------------------------------------------


def code_card(variable: str, code: str) -> dict:
    parts = fx.age_parts()
    parts["variable"] = variable
    parts["section"] = code
    return card_mod.build_card(checker={"verdict": "ok", "flags": []},
                               **parts)


def build_schema(root: Path, sections: dict[str, list[str]]) -> Path:
    schema = root / "GLD Schema"
    for code, names in sections.items():
        folder = schema / code
        folder.mkdir(parents=True)
        for name in names:
            (folder / f"VAR-{name}.md").write_text(f"# {name}\n",
                                                   encoding="utf-8")
    return schema


class TestSectionCodes(unittest.TestCase):
    """The cards of a real run carry the schema code (SUR, LAB). The
    screens say the section name, and the order is the GLD template
    order, as the mock numbers the cards (empstat is card 65)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = clean_env()
        self.survey = Path(self._tmp.name) / "TST_2026_LFS"
        self.cards_dir = self.survey / "Work" / "harmonization" / "cards"
        plant(self.cards_dir, [code_card("weight", "SUR"),
                               code_card("age", "DEM"),
                               code_card("lstatus", "LAB")])

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_the_codes_number_in_template_order(self):
        cards = revisions.load_current(self.cards_dir)
        places = review.template_places(cards)
        self.assertEqual([places[v]["card"]
                          for v in ("weight", "age", "lstatus")], [1, 2, 3])
        self.assertEqual(places["lstatus"]["section"], "labor")

    def test_the_header_and_the_frame_say_the_name(self):
        _, lines, keys = run_loop(self.cards_dir, ["a", "a", "a"])
        text = "\n".join(lines)
        self.assertIn("-- survey 1 of 1: weight ---", text)
        self.assertIn(theme.plain_rule("section 3 of 3: labor, your review"),
                      lines)
        self.assertEqual(keys.prompts, ["weight > ", "age > ", "lstatus > "])

    def test_the_pilot_names_the_section_by_its_code(self):
        _, lines, keys = run_loop(self.cards_dir, ["a"], section="LAB",
                                  quiet=True)
        self.assertEqual(keys.prompts, ["lstatus > "])
        self.assertEqual(self_state(self.cards_dir, "lstatus"), "approved")
        self.assertEqual(self_state(self.cards_dir, "age"), "pending")

    def test_the_template_do_file_follows_the_template_order(self):
        import template_builder  # noqa: PLC0415

        text = template_builder.build_do(self.survey,
                                         cards_dir=self.cards_dir)
        self.assertLess(text.index("*<_weight_>"), text.index("*<_age_>"))
        self.assertLess(text.index("*<_age_>"), text.index("*<_lstatus_>"))


def self_state(cards_dir: Path, variable: str) -> str:
    current = {c["variable"]: c for c in revisions.load_current(cards_dir)}
    return current[variable]["review"]["state"]


class TestRunCounts(unittest.TestCase):
    """The counts on the screen are the counts of the run: the source
    list of a section, else its VAR pages, plus its cards. They agree
    with progress.Tasks, which the pilot prints."""

    def setUp(self):
        from test_harmonize import build_survey  # noqa: PLC0415

        self._tmp = tempfile.TemporaryDirectory()
        self._env = clean_env()
        root = Path(self._tmp.name)
        self.survey = build_survey(root, "encoded")
        self.schema = build_schema(root, {
            "SUR": ["weight", "year"],
            "DEM": ["age", "male", "marital"],
            "LAB": ["empstat", "lstatus"]})
        self.work = self.survey / "Work" / "harmonization"
        # The source list of demography names two of the three pages.
        (self.work / "candidates-dem.json").write_text(json.dumps(
            {"section": "DEM", "entries": {"age": {}, "marital": {}}}),
            encoding="utf-8")
        self.cards_dir = self.work / "cards"
        age = code_card("age", "DEM")
        age["review"] = {"state": "approved", "history": [],
                         "approved_by": "someone",
                         "approved_at": "2026-09-20T10:00:00+00:00"}
        plant(self.cards_dir, [age, code_card("marital", "DEM")])

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_the_total_is_the_total_of_the_tasks(self):
        tasks = progress.Tasks(self.survey, self.schema)
        self.assertEqual(tasks.approved(), (1, 6))
        cards = revisions.load_current(self.cards_dir)
        variables = review.run_variables(cards, self.work, self.schema)
        self.assertEqual(variables, {"survey": ["weight", "year"],
                                     "demography": ["age", "marital"],
                                     "labor": ["empstat", "lstatus"]})
        _, lines, _ = run_loop(self.cards_dir, ["a"], schema=self.schema,
                               no_sweep=True)
        self.assertIn("approved -> template  (demography 2 of 2; "
                      "total 2 of 6)", lines)
        self.assertIn(theme.plain_rule(
            "section 2 of 3: demography, your review"), lines)

    def test_a_stale_approved_card_does_not_count_as_approved(self):
        """fix4 round 2, item 4: an approved card that the pilot marked for
        coding again (GLD_STALE) is not approved in the review total, as
        in the plan and the run line of the pilot."""
        age = next(card for card in revisions.load_current(self.cards_dir)
                   if card["variable"] == "age")
        os.environ[progress.ENV_STALE] = json.dumps(
            {"sources": {}, "cards": {"age": progress.card_mark(age)}})
        self.assertEqual((0, 6), progress.Tasks(self.survey,
                                                self.schema).approved())
        _, lines, _ = run_loop(self.cards_dir, ["a"], schema=self.schema,
                               no_sweep=True)
        self.assertIn("approved -> template  (demography 1 of 2; "
                      "total 1 of 6)", lines)
        # A mark of another coding does not hide the approval.
        os.environ[progress.ENV_STALE] = json.dumps(
            {"sources": {}, "cards": {"age": "0" * 16}})
        cards = revisions.load_current(self.cards_dir)
        loop = review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                                 say=lambda _line: None, legend={},
                                 gld_schema=self.schema, no_sweep=True)
        loop._cards = {card["variable"]: card for card in cards}
        loop._variables = review.run_variables(cards, self.work, self.schema)
        loop.total = 6
        self.assertEqual((2, 2, 2, 6, 33), loop._counts("demography"))

    def test_the_pilot_schema_comes_from_the_environment(self):
        os.environ[progress.ENV_SCHEMA] = str(self.schema)
        keys = Keyboard(["a"])
        lines: list[str] = []
        review.ReviewLoop(self.survey, cards_dir=self.cards_dir, ask=keys,
                          say=lines.append, actor="the reviewer",
                          legend={}, no_sweep=True, quiet=True).run()
        self.assertIn("approved -> template  (demography 2 of 2; "
                      "total 2 of 6)", lines)

    def test_without_a_named_schema_the_cards_and_lists_count(self):
        cards = revisions.load_current(self.cards_dir)
        variables = review.run_variables(cards, self.work, None)
        self.assertEqual(variables, {"demography": ["age", "marital"]})

    def test_a_card_outside_the_source_list_still_counts(self):
        cards = revisions.load_current(self.cards_dir)
        cards.append(code_card("male", "DEM"))
        variables = review.run_variables(cards, self.work, self.schema)
        self.assertEqual(variables["demography"], ["age", "male", "marital"])

    def test_an_unreadable_source_list_falls_back_to_the_pages(self):
        (self.work / "candidates-dem.json").write_text("not json",
                                                       encoding="utf-8")
        cards = revisions.load_current(self.cards_dir)
        variables = review.run_variables(cards, self.work, self.schema)
        self.assertEqual(variables["demography"], ["age", "male", "marital"])


# ---------------------------------------------------------------------------
# the cards that open again (decision 3 of the mock)
# ---------------------------------------------------------------------------


BENCH_FLAG = {"kind": "benchmark",
              "text": "employment rate: ours 47.1 vs WDI 56.9, band 1.5"}


class TestReopen(WithCards):
    def approve(self, variable: str, stamp: str) -> None:
        card = deepcopy(self.card(variable))
        card["review"] = {**card["review"], "state": "approved",
                          "approved_by": "someone", "approved_at": stamp}
        revisions.save_current(card, self.cards_dir)

    def add_flag(self, variable: str, flag: dict) -> None:
        card = deepcopy(self.card(variable))
        card["checker"] = {"verdict": "flag",
                           "flags": [*card["checker"]["flags"], flag]}
        revisions.save_current(card, self.cards_dir)

    def test_a_new_benchmark_flag_opens_the_card_again(self):
        self.approve("lstatus", "2026-09-20T10:00:00+00:00")
        self.add_flag("lstatus", BENCH_FLAG)
        _, lines, keys = run_loop(self.cards_dir, ["a", "a", "a"],
                                  section="labor")
        card = self.card("lstatus")
        # The card came first in its section, before the flagged one.
        self.assertEqual(keys.prompts[0], "lstatus > ")
        self.assertIn("flag  1 approved card has a new benchmark flag: "
                      "lstatus.", lines)
        self.assertIn("  It comes back first in the review of its section.",
                      lines)
        history = card["review"]["history"]
        self.assertEqual(history[0]["was"], "approved")
        self.assertEqual(history[0]["approved_by"], "someone")
        self.assertEqual(history[0]["approved_at"],
                         "2026-09-20T10:00:00+00:00")
        self.assertEqual(history[0]["reason"], "a new benchmark flag")
        # The person approved it again, and the old approval stays.
        self.assertEqual(card["review"]["state"], "approved")
        self.assertEqual(card["review"]["approved_by"], "the reviewer")

    def test_a_flag_that_the_approval_saw_keeps_the_card_approved(self):
        self.add_flag("lstatus", BENCH_FLAG)
        self.approve("lstatus", "2026-09-20T10:00:00+00:00")
        # A later save with the same flag, for example a refreshed
        # benchmark block, is not a new flag.
        card = deepcopy(self.card("lstatus"))
        card["benchmark_status"] = "attached"
        revisions.save_current(card, self.cards_dir)
        _, _, keys = run_loop(self.cards_dir, [], section="labor")
        self.assertEqual(self.state("lstatus"), "approved")
        self.assertNotIn("lstatus > ", keys.prompts)

    def test_a_card_that_it_uses_changed_after_the_approval(self):
        lst = self.card("lstatus")
        wage = deepcopy(self.card("wage"))
        wage["upstream"] = {"lstatus": revisions.fingerprint(lst)}
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "wage"), wage)
        stamp = (datetime.now(timezone.utc)
                 - timedelta(minutes=5)).isoformat()
        self.approve("wage", stamp)
        changed = deepcopy(lst)
        changed["logic"]["stata_block"] = "gen lstatus = 2"
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "lstatus"),
                          changed)
        _, lines, keys = run_loop(self.cards_dir, [], section="labor")
        self.assertEqual(self.state("wage"), "pending")
        self.assertEqual(keys.prompts[0], "wage > ")
        self.assertIn("flag  1 card uses a card that changed after the run "
                      "coded it: wage.", lines)
        history = self.card("wage")["review"]["history"]
        self.assertEqual(history[0]["reason"],
                         "lstatus changed after the approval")

    def test_a_change_before_the_approval_keeps_the_card_approved(self):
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
        stamp = (datetime.now(timezone.utc)
                 + timedelta(minutes=5)).isoformat()
        self.approve("wage", stamp)
        run_loop(self.cards_dir, [], section="labor")
        self.assertEqual(self.state("wage"), "approved")

    def test_an_approval_with_no_saved_revision_stays(self):
        """A card file with no revision record cannot be dated, so the
        loop invents no new flag."""
        legacy = self.survey / "legacy" / "Work" / "harmonization" / "cards"
        legacy.mkdir(parents=True)
        card = fx.age_card()
        card["checker"] = {"verdict": "flag", "flags": [BENCH_FLAG]}
        card["review"] = {"state": "approved", "history": [],
                          "approved_by": "someone",
                          "approved_at": "2026-09-20T10:00:00+00:00"}
        (legacy / "age.json").write_text(json.dumps(card), encoding="utf-8")
        run_loop(legacy, [])
        held = revisions.load_current(legacy)[0]
        self.assertEqual(held["review"]["state"], "approved")

    def test_the_hook_opens_the_card_before_the_review(self):
        """reopen_new_flags lets a caller that opens the review only
        when a card waits see the card: it is pending after the call."""
        for variable in ("empstat", "wage", "lstatus"):
            self.approve(variable, "2026-09-20T10:00:00+00:00")
        self.add_flag("lstatus", BENCH_FLAG)
        self.assertEqual(review.reopen_new_flags(
            self.survey, cards_dir=self.cards_dir, section="demography"), [])
        self.assertEqual(self.state("lstatus"), "approved")
        opened = review.reopen_new_flags(self.survey,
                                         cards_dir=self.cards_dir,
                                         section="LAB")
        self.assertEqual(opened, ["lstatus"])
        self.assertEqual(self.state("lstatus"), "pending")
        self.assertEqual(self.state("empstat"), "approved")
        # A second call finds nothing new: the card is pending now.
        self.assertEqual(review.reopen_new_flags(
            self.survey, cards_dir=self.cards_dir), [])

    def test_inside_the_pilot_the_frame_names_the_card(self):
        self.approve("lstatus", "2026-09-20T10:00:00+00:00")
        self.add_flag("lstatus", BENCH_FLAG)
        _, lines, _ = run_loop(self.cards_dir, [], section="labor",
                               quiet=True)
        self.assertIn("flag  1 approved card has a new benchmark flag: "
                      "lstatus.", lines)
        self.assertIn("  It comes first in this review.", lines)


class TestUpstreamStamps(WithCards):
    """A Stata stamp or an approval on a card that another card uses
    changes the hash of the whole card, but it leaves the coding as it
    was. It is no upstream change: the card that uses it shows no flag,
    and the next run opens no approved card again. The whole-run check
    found the false flags on a clean run (2026-09-25).

    A is lstatus. B is wage, and the run coded B from A."""

    def setUp(self):
        super().setUp()
        a = deepcopy(self.card("lstatus"))
        a["numbers"]["stata_agrees"] = None
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "lstatus"), a)
        b = deepcopy(self.card("wage"))
        b["upstream"] = {"lstatus": revisions.fingerprint(
            self.card("lstatus"))}
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "wage"), b)

    def stamp_stata(self, variable: str) -> None:
        card = deepcopy(self.card(variable))
        card["numbers"]["stata_agrees"] = True
        revisions.save_current(card, self.cards_dir)

    def approve(self, variable: str) -> None:
        card = deepcopy(self.card(variable))
        card["review"] = {**card["review"], "state": "approved",
                          "approved_by": "someone",
                          "approved_at": datetime.now(timezone.utc)
                          .isoformat()}
        revisions.save_current(card, self.cards_dir)

    def recode(self, variable: str) -> None:
        card = deepcopy(self.card(variable))
        card["logic"]["stata_block"] = "gen lstatus = 2"
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, variable), card)

    def loop(self):
        return review.ReviewLoop(self.survey, cards_dir=self.cards_dir,
                                 say=lambda _text: None, legend={},
                                 gld_schema=empty_schema(), quiet=True)

    def test_stamps_on_a_before_the_approvals_reopen_nothing(self):
        """The checker's scenario: stamp A with Stata, approve B, then
        approve A. B shows no upstream flag and the next run opens
        nothing again."""
        self.stamp_stata("lstatus")
        self.approve("wage")
        self.approve("lstatus")
        # The hash of the whole card differs, so the case is real: the
        # old comparison called lstatus changed here.
        self.assertEqual(revisions.stale_upstreams(self.card("wage"),
                                                   self.cards_dir),
                         ["lstatus"])
        self.assertEqual(self.loop()._stale_upstreams(self.card("wage")),
                         [])
        self.assertIsNone(self.loop()._new_flag(self.card("wage")))
        self.assertEqual(review.reopen_new_flags(
            self.survey, cards_dir=self.cards_dir), [])
        self.assertEqual(self.state("wage"), "approved")
        _, lines, keys = run_loop(self.cards_dir, [], section="labor")
        text = "\n".join(lines)
        self.assertNotIn("wage > ", keys.prompts)
        self.assertNotIn("FLAG (upstream)", text)
        self.assertNotIn("changed after", text)
        self.assertNotIn("has a new flag", text)
        self.assertEqual(self.state("wage"), "approved")

    def test_a_review_after_a_stamp_shows_no_upstream_flag(self):
        self.stamp_stata("lstatus")
        result, lines, _ = run_loop(self.cards_dir, ["a", "a", "a"],
                                    section="labor")
        text = "\n".join(lines)
        self.assertNotIn("FLAG (upstream)", text)
        self.assertIn("flag  1 flag: empstat", lines)
        self.assertEqual(result["approved"], 3)
        # The approvals of this run are stamps too. The next run opens
        # nothing again and asks for no card.
        self.assertEqual(review.reopen_new_flags(
            self.survey, cards_dir=self.cards_dir), [])
        _, _, keys = run_loop(self.cards_dir, [], section="labor")
        self.assertFalse(any(prompt.endswith(" > ")
                             for prompt in keys.prompts), keys.prompts)

    def test_a_coding_change_still_shows_the_flag(self):
        self.stamp_stata("lstatus")
        self.recode("lstatus")
        self.stamp_stata("lstatus")
        self.assertEqual(self.loop()._stale_upstreams(self.card("wage")),
                         ["lstatus"])
        _, lines, _ = run_loop(self.cards_dir, [], section="labor")
        self.assertIn("flag  2 flags: empstat, wage", lines)

    def test_a_coding_change_after_the_approval_opens_the_card(self):
        """A stamp after the new coding does not hide the change."""
        self.approve("wage")
        self.recode("lstatus")
        self.stamp_stata("lstatus")
        self.approve("lstatus")
        opened = review.reopen_new_flags(self.survey,
                                         cards_dir=self.cards_dir)
        self.assertEqual(opened, ["wage"])
        history = self.card("wage")["review"]["history"]
        self.assertEqual(history[-1]["reason"],
                         "lstatus changed after the approval")

    def test_the_coding_change_dates_the_flag_and_the_stamps_do_not(self):
        """A coded again before the approval of B. The approval saw the
        flag. The later stamps on A do not open B again."""
        self.recode("lstatus")
        self.approve("wage")
        self.stamp_stata("lstatus")
        self.approve("lstatus")
        self.assertEqual(self.loop()._stale_upstreams(self.card("wage")),
                         ["lstatus"])
        # The newest attempt of A is later than the approval of B, so
        # the old dating opened B again here.
        status = revisions.current_status(self.cards_dir, "lstatus")
        approved_at = self.card("wage")["review"]["approved_at"]
        self.assertGreater(status["finished_at"], approved_at)
        self.assertEqual(review.reopen_new_flags(
            self.survey, cards_dir=self.cards_dir), [])
        self.assertEqual(self.state("wage"), "approved")

    def test_a_receipt_that_no_revision_holds_stays_a_change(self):
        card = deepcopy(self.card("wage"))
        card["upstream"] = {"lstatus": "0" * 64}
        revisions.succeed(self.cards_dir,
                          revisions.begin(self.cards_dir, "wage"), card)
        self.assertEqual(self.loop()._stale_upstreams(self.card("wage")),
                         ["lstatus"])


# ---------------------------------------------------------------------------
# the pilot's form, the comparison and the command line
# ---------------------------------------------------------------------------


class TestInsideThePilot(WithCards):
    def test_the_quiet_form_has_no_box_and_no_template_line(self):
        _, lines, _ = run_loop(self.cards_dir, ["a", "a"],
                               section="demography", quiet=True)
        self.assertFalse(any("GLD HARMONIZATION" in line for line in lines))
        self.assertFalse(any(line.startswith("template:") for line in lines))
        self.assertIn(theme.plain_rule(
            "section 1 of 2: demography, your review"), lines)
        self.assertFalse(any(line.startswith("ok    demography:")
                             for line in lines))
        self.assertTrue((self.survey / "Work" / "harmonization"
                         / "TST_2026_LFS_ALL.do").is_file(),
                        "the review still writes the template")

    def test_gld_pilot_sets_the_quiet_form(self):
        os.environ[progress.ENV_PILOT] = "1"
        keys = Keyboard([])
        lines: list[str] = []
        review.ReviewLoop(self.survey, cards_dir=self.cards_dir, ask=keys,
                          say=lines.append, legend={},
                          gld_schema=empty_schema()).run()
        self.assertFalse(any("GLD HARMONIZATION" in line for line in lines))

    def test_the_end_of_input_says_so(self):
        _, lines, _ = run_loop(self.cards_dir, [], quiet=True)
        self.assertIn("The input ended, so the review stops here. Each "
                      "answer so far is saved.", lines)

    def test_an_unknown_key_and_an_empty_answer_get_the_hint(self):
        _, lines, _ = run_loop(self.cards_dir, ["x", "", "a"])
        self.assertEqual(lines.count("Press a, k, u or p, or type s and a "
                                     "note."), 2)


class TestNoSweep(WithCards):
    def test_no_sweep_compares_nothing(self):
        def refuse(section):
            raise AssertionError("the review compared the rates")

        result, lines, _ = run_loop(self.cards_dir, ["a"] * 5,
                                    sweep=refuse, no_sweep=True)
        self.assertEqual(result["approved"], 5)
        self.assertFalse(any("benchmarks:" in line for line in lines))

    def test_a_review_by_hand_compares_each_section(self):
        seen: list[str] = []
        run_loop(self.cards_dir, ["a"] * 5,
                 sweep=lambda section: seen.append(section) or {})
        self.assertEqual(seen, ["demography", "labor"])

    def test_a_failed_comparison_warns_and_the_review_goes_on(self):
        def broken(section):
            raise ValueError("the saved rates cannot be read")

        result, lines, _ = run_loop(self.cards_dir, ["a"] * 5, sweep=broken)
        self.assertIn("flag  benchmarks: the comparison failed. The "
                      "demography cards keep the benchmark rows that they "
                      "had.", lines)
        self.assertIn("  The error: the saved rates cannot be read", lines)
        self.assertEqual(result["approved"], 5)

    def test_the_pilot_sees_the_flag(self):
        import pilot  # noqa: PLC0415

        self.assertTrue(pilot._review_takes_no_sweep())


class Recorder:
    seen: dict = {}
    raising: BaseException | None = None
    summary: dict = {}

    def __init__(self, survey, **kw):
        Recorder.seen = {"survey": survey, **kw}

    def run(self):
        if Recorder.raising is not None:
            raise Recorder.raising
        return Recorder.summary


class TestCommandLine(unittest.TestCase):
    def setUp(self):
        Recorder.seen, Recorder.raising, Recorder.summary = {}, None, {}

    def test_the_flags_reach_the_loop(self):
        with mock.patch.object(review, "ReviewLoop", Recorder):
            review.main(["somewhere", "--no-sweep", "--section", "LAB",
                         "--plain"])
        self.assertTrue(Recorder.seen["no_sweep"])
        self.assertEqual(Recorder.seen["section"], "LAB")
        self.assertTrue(Recorder.seen["plain"])

    def test_ctrl_c_exits_130_with_no_traceback(self):
        Recorder.raising = KeyboardInterrupt()
        with mock.patch.object(review, "ReviewLoop", Recorder):
            with self.assertRaises(SystemExit) as caught:
                review.main(["somewhere"])
        self.assertEqual(caught.exception.code, 130)

    def test_unreadable_cards_exit_1(self):
        Recorder.summary = {"failed": True}
        with mock.patch.object(review, "ReviewLoop", Recorder):
            with self.assertRaises(SystemExit) as caught:
                review.main(["somewhere"])
        self.assertEqual(caught.exception.code, 1)


class TestUnreadableCards(WithCards):
    def test_a_damaged_card_stops_the_review_and_changes_nothing(self):
        path = self.cards_dir / "age.json"
        path.write_text("{ not json", encoding="utf-8")
        result, lines, keys = run_loop(self.cards_dir, ["a"])
        self.assertTrue(result["failed"])
        self.assertEqual(keys.prompts, [])
        shown = str(Path("Work", "harmonization", "cards"))
        self.assertIn(f"FAIL  The review cannot read the saved cards in "
                      f"{shown}.", lines)
        self.assertEqual(path.read_text(encoding="utf-8"), "{ not json")

    def test_an_empty_folder_says_so(self):
        empty = self.survey / "other" / "Work" / "harmonization" / "cards"
        empty.mkdir(parents=True)
        _, lines, _ = run_loop(empty, [])
        shown = str(Path("Work", "harmonization", "cards"))
        self.assertIn(f"There is no card to review. The folder {shown} is "
                      "empty.", lines)


# ---------------------------------------------------------------------------
# the styled form and the plain form
# ---------------------------------------------------------------------------


def words(text: str) -> list[list[str]]:
    """The words of each line, with the chrome of the styled form
    removed: the escape codes, the live lines, the box borders, the
    rules, the bar lines, the glyphs, the separators and the share in
    percent. The plain form gives the same words."""
    held = []
    for raw in text.split("\n"):
        line = _CSI.sub("", raw)
        if "\r" in line:
            line = line.split("\r")[-1]
        if "█" in line or "░" in line:
            continue
        line = re.sub(r"\(\d+%\)", "", line)
        tokens = [token for token in re.findall(r"[A-Za-z0-9_.,:%'\"]+",
                                                line)
                  if token not in ("ok", "flag", "FAIL")]
        tokens = [token.strip(",.;:") for token in tokens]
        tokens = [token for token in tokens if token]
        if tokens:
            held.append(tokens)
    return held


class WithStreams(WithCards):
    # age approved, marital skipped, the offer declined, then the three
    # labor cards approved.
    answers = ["a", "k", "n", "a", "a", "a"]

    def run_stream(self, stream, *, plain: bool = False,
                   answers: list[str] | None = None) -> tuple[str, Keyboard]:
        keys = Keyboard(list(answers if answers is not None
                             else self.answers))
        review.ReviewLoop(self.survey, cards_dir=self.cards_dir, ask=keys,
                          stream=stream, plain=plain, actor="the reviewer",
                          legend={"a.dta": "D1", "b.dta": "D2"},
                          gld_schema=empty_schema()).run()
        return stream.getvalue(), keys

    def replant(self) -> None:
        import shutil  # noqa: PLC0415

        shutil.rmtree(self.survey)
        plant(self.cards_dir, demo_cards())


class TestStyledForm(WithStreams):
    def test_the_frame_the_bar_and_the_header_of_the_mock(self):
        out, keys = self.run_stream(_Terminal())
        self.assertIn(theme.rule("section 1 of 2: demography · your review"),
                      out)
        self.assertIn("  " + DIM + "D1 a.dta · D2 b.dta" + RESET, out)
        self.assertIn(DIM + "0 flags · review order: flags → transforms → "
                      "clean" + RESET, out)
        self.assertIn(YELLOW + "⚑ 1 flag: empstat" + RESET, out)
        self.assertIn("  " + CYAN + "[" + "░" * 22 + "]" + RESET
                      + "  demography 0 of 2 approved " + DIM + "·" + RESET
                      + " total 0 of 5 (0%)", out)
        self.assertIn(CYAN + "--" + RESET + " " + DIM + "demography 1 of 2:"
                      + RESET + " " + BOLD + "age" + RESET + " " + CYAN, out)
        self.assertIn(BOLD + "age ▶" + RESET + " ", keys.prompts)

    def test_the_card_lines_of_the_mock(self):
        out, _ = self.run_stream(_Terminal())
        self.assertIn(GREEN + "Stata agrees" + RESET, out)
        self.assertIn(YELLOW + "  CHECKER    ⚑ FLAG (universe): empstat has "
                      "an open objection" + RESET, out)
        self.assertIn(YELLOW + "             ↳ suggestion: check the universe"
                      + RESET, out)
        self.assertIn(theme.rule() + "\n  " + BOLD + "[a]" + RESET + "pprove",
                      out)
        self.assertIn(YELLOW + "(this overrides the open flag)" + RESET, out)
        self.assertIn("  " + DIM + "[u]ndo last · [p] open page 12" + RESET,
                      out)

    def test_the_answer_lines_of_the_mock(self):
        out, _ = self.run_stream(_Terminal())
        self.assertIn("  " + GREEN + "✓" + RESET + " approved → template   "
                      + DIM + "demography 1 of 2 · total 1 of 5 (20%)" + RESET,
                      out)
        self.assertIn("  " + YELLOW + "skipped" + RESET + " " + DIM
                      + "· it returns at the end of demography · demography "
                      "1 of 2 approved" + RESET, out)

    def test_the_checker_that_did_not_run_is_dim(self):
        card = deepcopy(self.card("age"))
        card["checker"] = {"verdict": "not_run", "flags": []}
        revisions.save_current(card, self.cards_dir)
        out, _ = self.run_stream(_Terminal(), answers=[])
        self.assertIn("  " + CYAN + "CHECKER" + RESET + "    " + DIM
                      + "not run in this version" + RESET, out)

    def test_the_older_console_gets_its_glyphs(self):
        os.environ["GLD_GLYPHS"] = "cp437"
        out, keys = self.run_stream(_Terminal())
        self.assertIn(GREEN + "√" + RESET + " approved -> template", out)
        self.assertIn("! FLAG (universe)", out)
        self.assertIn(BOLD + "age ►" + RESET + " ", keys.prompts)
        self.assertNotIn("✓", out)
        self.assertNotIn("⚑", out)


class TestPlainForm(WithStreams):
    def test_a_pipe_gets_no_escape_code_and_no_glyph(self):
        out, keys = self.run_stream(io.StringIO())
        self.assertNotIn("\x1b", out)
        for glyph in ("✓", "⚑", "✗", "▶", "→", "↳", "█", "░", "╔", "─"):
            self.assertNotIn(glyph, out)
        self.assertEqual(keys.prompts[0], "age > ")
        self.assertIn("  [u]ndo last   [p] open page 12", out)

    def test_the_plain_form_prints_the_same_words(self):
        plain, plain_keys = self.run_stream(io.StringIO())
        self.replant()
        styled, styled_keys = self.run_stream(_Terminal())
        self.assertEqual(words(styled), words(plain))
        self.assertEqual(
            [_CSI.sub("", prompt).replace("▶", ">").strip()
             for prompt in styled_keys.prompts],
            [prompt.strip() for prompt in plain_keys.prompts])

    def test_gld_plain_and_the_flag_give_the_pipe_bytes(self):
        reference, _ = self.run_stream(io.StringIO())
        self.replant()
        os.environ["GLD_PLAIN"] = "1"
        out, _ = self.run_stream(_Terminal())
        self.assertEqual(out, reference)
        os.environ.pop("GLD_PLAIN")
        self.replant()
        out, _ = self.run_stream(_Terminal(), plain=True)
        self.assertEqual(out, reference)


if __name__ == "__main__":
    unittest.main()
