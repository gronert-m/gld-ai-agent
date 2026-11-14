"""The card screen of a harmonization run (2026-10-26).

The owner approved the build on 2026-10-26:

* The key [m], "set to missing", on every card that shows [k]: "Please add
  the set to missing option for every card… a s k c and m for missing… is
  what i mean".
* The end of the run: "So it should separate those that were skipped. It
  should only show skipped.", "all skipped will be reviewed again in the
  end", "Then it should ask would you like to review other variables
  approved or set to missing? Understand?" and "if I approve the
  harmonization, then I realize I made a mistake. Can't I go back to it?".
* The screen layout: "I want the outputs in the screen to have some white
  space ... use bullet points or whatever", with the approved mockups of
  NOTES and LOGIC.

Every survey, column, code, label, count and benchmark figure in here is
invented, except the printed answer labels of the owner's educat7 mockup,
which are questionnaire labels and no value of a person. One scripted
runner answers every session, so no model call and no network call
happen. Each rule is tested in both directions where it has two.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import card_log  # noqa: E402
import code_cards  # noqa: E402
import export_do  # noqa: E402 - it puts Codes/assembly on the path
import assembly  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime  # noqa: E402
import resume_scan  # noqa: E402
import route_fixtures as rfx  # noqa: E402
import run_common  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import test_category_routes as routes  # noqa: E402
import test_variable_card as variable_cards  # noqa: E402
from test_automatic_run import AutomaticRunCase  # noqa: E402
from test_schema_catalog import unresolved  # noqa: E402

ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
QUESTION = section_run.REVIEW_QUESTION
# The printed answers of the owner's educat7 mockup (questionnaire labels).
ATTAIN = ((1, "Literate but not completed any educational institution"),
          (2, "Primary school (4 or 5 years)"),
          (3, "Upper secondary school (High school)"),
          (6, "Vocational and technical high school"),
          (4, "2 or 3 year higher education or faculty"),
          (5, "4 years higher education or faculty"),
          (7, "Master degree (5 or 6 years faculty included)"),
          (8, "Doctorate"))
CURRENT = ((1, "Primary school"),
           (3, "Upper secondary school (High school)"),
           (6, "Vocational and technical high school"),
           (4, "2 or 3 year higher education or faculty"),
           (5, "4 years higher education or faculty"),
           (7, "Master degree (including 5 or 6 years faculty)"),
           (8, "Doctorate"))
OWNER_COLUMNS = ("okul_biten", "egitim_devam", "okul_devam", "okur_yazar")


def say_screen(*answers):
    """A plain screen with scripted answers; None after the last one."""
    lines: list[str] = []
    held = list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines, held


def styled(card) -> list[str]:
    """The lines of one card on a styled screen with the Unicode glyphs."""
    env = {key: value for key, value in os.environ.items()
           if key not in ("GLD_PLAIN", "GLD_THEME")}
    env["GLD_GLYPHS"] = "unicode"
    with mock.patch.dict(os.environ, env, clear=True):
        stream = fx.Capture(tty=True)
        shown = plan_page.Screen(stream=stream, ask=lambda _prompt: None)
        assert shown.styled
        card(shown)
    return stream.getvalue().split("\n")


def owner_educat7() -> dict:
    """The routes of the owner's educat7 card over invented columns."""
    q = rfx.question
    asked = {"input": {"question_id": "EGITIM_DEVAM_K"}, "operator": "eq", "value": 1}
    questions = [
        q("OKUL_BITEN_K", "What is the last school that you completed?", ATTAIN),
        q("EGITIM_DEVAM_K", "Do you attend a school now?", rfx.YES_NO),
        q("OKUL_DEVAM_K", "Which school do you attend?", CURRENT, applies_if=asked,
          routing="Asked if EGITIM_DEVAM_K = Yes"),
        q("OKUR_YAZAR", "Can you read and write?", rfx.YES_NO),
    ]
    bindings = [rfx.binding("OKUL_BITEN_K", "okul_biten", [code for code, _ in ATTAIN]),
                rfx.binding("EGITIM_DEVAM_K", "egitim_devam", (1, 2)),
                rfx.binding("OKUL_DEVAM_K", "okul_devam", [code for code, _ in CURRENT]),
                rfx.binding("OKUR_YAZAR", "okur_yazar", (1, 2))]
    t = rfx.test

    def route(value, label, condition):
        return {"when": copy.deepcopy(condition),
                "questionnaire_when": copy.deepcopy(condition),
                "label": label, "assign": {"variable": None, "value": value},
                "evidence_refs": ["e1"], "explanation": "The printed chain."}

    found = [
        route(7, "university", {"any": [
            t("OKUL_BITEN_K", [4, 5, 7, 8]),
            {"all": [t("EGITIM_DEVAM_K", 1), t("OKUL_DEVAM_K", [4, 5, 7, 8])]}]}),
        route(5, "secondary complete", {"any": [
            t("OKUL_BITEN_K", [3, 6]),
            {"all": [t("EGITIM_DEVAM_K", 1), t("OKUL_DEVAM_K", [3, 6])]}]}),
        route(3, "primary complete", t("OKUL_BITEN_K", 2)),
        route(2, "primary incomplete", {"any": [
            {"all": [t("EGITIM_DEVAM_K", 1), t("OKUL_DEVAM_K", 1)]},
            {"all": [t("OKUL_BITEN_K", 1), t("OKUR_YAZAR", 1)]}]}),
    ]
    proposal = rfx.routes_proposal("educat7", questions, bindings, found,
                                   sources=OWNER_COLUMNS)
    proposal["limitations"] = [{
        "affected_refs": [],
        "issue": ("The source cannot support all seven GLD distinctions. The "
                  "no-completed-institution route does not identify prior primary "
                  "entry for nonattendees."),
        "needed_evidence": ("A documented finer education classification or official "
                            "crosswalk that separates non-university higher education "
                            "from university."),
    }]
    return proposal


def owner_rows() -> dict:
    """Invented rows of the four invented columns."""
    nan = rfx.NAN
    rows = {name: [] for name in OWNER_COLUMNS}
    for values, times in (((5.0, 2.0, nan, 1.0), 3), ((3.0, 2.0, nan, 1.0), 2),
                          ((2.0, 2.0, nan, 1.0), 2), ((nan, 1.0, 1.0, 1.0), 1),
                          ((1.0, 2.0, nan, 1.0), 1), ((nan, 2.0, nan, 2.0), 1)):
        for _ in range(times):
            for name, value in zip(OWNER_COLUMNS, values):
                rows[name].append(value)
    return rows


class CardCase(unittest.TestCase):
    """Checked attempts in an invented Work/harmonization (test_variable_card)."""

    def setUp(self):
        self.cards = variable_cards.VariableCardTests(methodName="test_a_copy_shows_one_line")
        self.cards.setUp()
        self.addCleanup(self.cards.doCleanups)

    def keys(self, lines) -> list[str]:
        """The key rows of a card: the lines that start with a key."""
        return [line for line in lines if line.startswith("[") and "] " in line]

    def failed(self, *, rows: int | None = 5) -> Path:
        """A subnatid1 attempt with a local failure. Its shared payload has
        the row count ``rows`` (None: no scope)."""
        harmonization = self.cards.harmonization
        shared = harmonization / "payloads" / ("f" * 64) / "shared-section.json"
        record = {"survey": {"id": "SYNTHETIC_SCHEMA_EXAMPLE"}}
        if rows is not None:
            record["scope"] = {"row_count": rows}
        variable_cards.write_json(shared, record)
        root = harmonization / "variables" / "subnatid1" / "attempts" / "f-1"
        variable_cards.write_json(root / "task.json", {
            "schema_version": "1.0", "variable": "subnatid1", "attempt_id": "f-1",
            "shared_payload": variable_cards.pointer(
                shared, shared.relative_to(harmonization).as_posix())})
        variable_cards.write_json(root / "proposal.json", geo.subnatid1_recode())
        variable_cards.write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": "subnatid1",
            "proposal": variable_cards.pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-26T12:00:00+00:00"})
        review.persist_failed_attempt(root, stage="execution",
                                      error=ValueError("an invented failure"))
        return root


class TheMissingKeyTests(CardCase):
    """[m] shows on every card that shows [k], in the order a s k m c."""

    def test_a_model_card_has_the_five_keys_in_order(self):
        # The invented urban recode passes its checks, so [a] shows.
        root = self.cards.attempt(geo.urban_recode())
        screen, lines, _held = say_screen("k")
        review.review_attempt(root, screen=screen)
        (first, second) = self.keys(lines)
        self.assertEqual("[a] approve   [s] spawn agent (billable)   [k] skip   "
                         "[m] set to missing", first)
        self.assertEqual("[c] show the harmonization code", second)
        self.assertTrue(all(review.visible(line) <= review.LINE_LIMIT for line in lines))

    def test_a_short_key_row_stays_on_one_line(self):
        root = self.cards.attempt(geo.urban_recode())
        screen, lines, _held = say_screen("k")
        review.review_attempt(root, screen=screen, billable=False)
        self.assertEqual(["[a] approve   [s] spawn agent   [k] skip   [m] set to missing   "
                          "[c] show the harmonization code"], self.keys(lines))

    def test_an_unresolved_card_has_m_and_no_a_and_no_c(self):
        root = self.cards.attempt(unresolved("urban"), name="u-1")
        screen, lines, _held = say_screen("k")
        review.review_attempt(root, screen=screen)
        self.assertEqual(["[s] spawn agent (billable)   [k] skip   [m] set to missing"],
                         self.keys(lines))

    def test_the_failure_card_has_m(self):
        root = self.failed()
        screen, lines, _held = say_screen("k")
        review.review_failed_attempt(root, screen=screen)
        self.assertEqual(["[s] spawn agent (billable)   [k] skip   [m] set to missing"],
                         self.keys(lines))

    def test_the_group_card_has_m(self):
        screen, _lines, _held = say_screen()
        self.assertEqual("[a] approve all   [k] skip   [m] set to missing   "
                         "[c] show the harmonization code",
                         code_cards._group_key_row(screen, approvable=True))
        self.assertEqual("[k] skip   [m] set to missing   [c] show the harmonization code",
                         code_cards._group_key_row(screen, approvable=False))


class TheMissingDecisionTests(CardCase):
    """[m] saves a final decision with no model call and no other question."""

    def test_m_saves_missing_json_and_asks_nothing_more(self):
        root = self.cards.attempt(geo.subnatid1_recode())

        def converse(_root):
            raise AssertionError("no conversation may start")

        screen, lines, held = say_screen("m", "never asked")
        decision = review.review_attempt(root, screen=screen, converse=converse)
        self.assertEqual("missing", decision.decision)
        self.assertEqual(["never asked"], held)
        self.assertIn("ok    subnatid1 set to missing", lines)
        record = json.loads((root / review.MISSING_RECORD).read_text())
        self.assertEqual(("missing", review.MISSING_REASON, 5),
                         (record["decision"], record["reason"], record["rows"]))
        self.assertEqual(review.blank_revision("subnatid1", 5),
                         record["identity"]["result_revision"])
        self.assertEqual(proposal_runtime.COMPLETE_APPROVAL_SCOPE,
                         record["identity"]["approval_scope"])
        self.assertEqual("missing", review.outcome(root))
        state = review.inspect_attempt(root)
        self.assertEqual(("complete", "missing"), (state.next_action, state.decision))
        self.assertEqual(([None] * 5, record["identity"]), review.missing_values(root))
        self.assertFalse((root / review.APPROVAL_RECORD).exists())

    def test_the_other_keys_keep_their_decisions(self):
        root = self.cards.attempt(geo.urban_recode())
        screen, _lines, _held = say_screen("a")
        self.assertEqual("approve", review.review_attempt(root, screen=screen).decision)
        self.assertEqual("approved", review.outcome(root))
        self.assertIsNone(review.missing_values(root))
        # An approval is final: a missing.json goes in a copy (the review at
        # the end of the run), never beside it.
        with self.assertRaisesRegex(review.ProposalReviewError, "another human decision"):
            review.save_missing(root)

    def test_m_on_an_unresolved_card(self):
        root = self.cards.attempt(unresolved("urban"), name="u-1")
        screen, _lines, _held = say_screen("m")
        self.assertEqual("missing", review.review_attempt(root, screen=screen).decision)
        self.assertEqual("missing", review.outcome(root))
        # The other direction: [k] on the same card is unresolved, as before.
        other = self.cards.attempt(unresolved("urban"), name="u-2")
        screen, _lines, _held = say_screen("k")
        review.review_attempt(other, screen=screen)
        self.assertEqual("unresolved", review.outcome(other))

    def test_m_after_a_skip_and_a_skip_stays_a_skip(self):
        root = self.cards.attempt(geo.subnatid1_recode())
        screen, _lines, _held = say_screen("k")
        review.review_attempt(root, screen=screen)
        self.assertEqual("skipped", review.outcome(root))
        screen, _lines, _held = say_screen("m")
        self.assertEqual("missing", review.review_attempt(root, screen=screen).decision)
        self.assertTrue((root / review.SKIP_RECORD).is_file())
        self.assertEqual("missing", review.outcome(root))

    def test_a_changed_missing_record_is_refused(self):
        root = self.cards.attempt(geo.subnatid1_recode())
        review.save_missing(root)
        path = root / review.MISSING_RECORD
        record = json.loads(path.read_text())
        record["rows"] = 6
        path.write_text(json.dumps(record))
        with self.assertRaisesRegex(review.ProposalReviewError, "missing result"):
            review.inspect_attempt(root)

    def test_m_on_the_failure_card(self):
        root = self.failed()
        screen, _lines, _held = say_screen("m")
        decision = review.review_failed_attempt(root, screen=screen)
        self.assertEqual(("missing", True), (decision.decision, decision.failed_attempt))
        record = json.loads((root / review.MISSING_RECORD).read_text())
        self.assertEqual({"schema_version", "decision", "decided_at_utc", "variable",
                          "proposal", "failure", "failure_stage", "reason", "rows",
                          "identity"}, set(record))
        self.assertEqual("missing", review.outcome(root))

    def test_an_unknown_row_count_gives_one_line_and_the_keys_again(self):
        root = self.failed(rows=None)
        screen, lines, _held = say_screen("m", "k")
        decision = review.review_failed_attempt(root, screen=screen)
        self.assertEqual("skip", decision.decision)
        self.assertIn("FAIL  " + review.MISSING_NO_ROWS.format(variable="subnatid1"), lines)
        self.assertFalse((root / review.MISSING_RECORD).exists())

    def test_the_counts_name_the_cards_set_to_missing(self):
        counts = {"approved": 3, "missing": 2, "skipped": 1, "unresolved": 0, "open": 0}
        self.assertEqual("3 approved, 2 set to missing, 1 skipped, 0 unresolved, 0 open",
                         section_run.counts_text(counts))
        counts["missing"] = 0
        self.assertEqual("3 approved, 1 skipped, 0 unresolved, 0 open",
                         section_run.counts_text(counts))

    def test_the_store_takes_the_blank_column(self):
        root = self.cards.attempt(geo.subnatid1_recode())
        store = approved_columns.ApprovedColumns()
        self.assertFalse(section_run.adopt_missing(store, root))
        review.save_missing(root)
        self.assertTrue(section_run.adopt_missing(store, root))
        self.assertEqual([None] * 5, store.column("subnatid1"))
        self.assertEqual(review.blank_revision("subnatid1", 5),
                         store.identity("subnatid1")["result_revision"])


class TheAutomaticCardTests(AutomaticRunCase):
    """[m] on an automatic card: the record folder holds missing.json."""

    def test_m_on_an_automatic_card_and_k_on_the_next(self):
        self.educat7()
        code, lines = self.edu("k", "a", "m", "k", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # CHANGED (2026-11-14, [s] on every card): the automatic card of a
        # run has [s] with "(billable)", and [c] goes to the next line (the
        # approved mockup). The row had no [s].
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   [m] set to missing\n"
                      "[c] show the harmonization code", text)
        self.assertIn("educat5 set to missing", text)
        (folder,) = self.folders("educat5")
        record = self.work / "variables" / "educat5" / code_cards.FOLDER / folder
        self.assertEqual("missing", code_cards.decision(record))
        self.assertEqual(review.MISSING_REASON,
                         json.loads((record / code_cards.MISSING).read_text())["reason"])
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "LS", state=state)
        payload = section_run._load_or_build_payload(self.survey, section="EDU")
        for name in section_run.payload_variables("EDU"):
            state.payloads[name] = payload
        counts = section_run.count_outcomes(self.survey, state, ["educat5", "educat4"])
        self.assertEqual({"approved": 0, "missing": 1, "skipped": 1, "unresolved": 0,
                          "open": 0}, counts)

    def test_m_on_a_waits_for_card(self):
        self.educat7()
        # educat7 is skipped, so educat5 and educat4 wait for it: [m] on the
        # card of educat5 and [k] on the card of educat4.
        code, lines = self.edu("k", "k", "m", "k", "k", "k", "k")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("[k] skip   [m] set to missing", text)
        self.assertIn("educat5 set to missing", text)
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "LS", state=state)
        payload = section_run._load_or_build_payload(self.survey, section="EDU")
        for name in section_run.payload_variables("EDU"):
            state.payloads[name] = payload
        counts = section_run.count_outcomes(self.survey, state, ["educat5", "educat4"])
        self.assertEqual({"approved": 0, "missing": 1, "skipped": 0, "unresolved": 1,
                          "open": 0}, counts)

    def test_the_folder_decision_reads_missing_json(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertIsNone(code_cards.decision(folder))
            (folder / code_cards.SKIP).write_text("{}")
            self.assertEqual("skip", code_cards.decision(folder))
            (folder / code_cards.MISSING).write_text("{}")
            self.assertEqual("missing", code_cards.decision(folder))
            (folder / code_cards.APPROVAL).write_text("{}")
            self.assertEqual("approve", code_cards.decision(folder))


class RunCase(rf.RunCase):
    """The whole run of run_fixtures with scripted answers."""

    def run_all(self, *extra, change=None):
        """A first run that decides every card with card_answers, changed by
        ``change`` ({variable: answer}), then the answers ``extra``."""
        answers = []
        for name, answer in zip(rf.card_names(), rf.card_answers()):
            answers.append((change or {}).get(name, answer))
        ask, lines, held = self.answers(*answers, *extra)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=rf.RunScript().factory)
        return code, lines, held

    def attempt(self, variable: str) -> Path:
        pointer = json.loads((self.work / "variables" / variable / "current.json")
                             .read_text())
        return self.work / pointer["attempt_ref"]

    def titles(self, lines, variable) -> int:
        return lines.count(rf.plain_title([variable]))


class TheSkippedCardsTests(RunCase):
    """The first part of the end of the run: the skipped cards."""

    def test_the_skipped_cards_show_again_and_a_second_skip_stays(self):
        code, lines, held = self.run_all("k", "a", change={"subnatid1": "k", "urban": "k"})
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        start = lines.index("2 cards were skipped. They show again now, in run order, "
                            "with all their keys:")
        self.assertEqual(["* subnatid1  ready for your decision",
                          "* urban      ready for your decision"], lines[start + 1:start + 3])
        # Each skipped card shows again, in run order, after the header.
        self.assertEqual(2, self.titles(lines, "subnatid1"))
        self.assertEqual(2, self.titles(lines, "urban"))
        self.assertLess(lines.index(rf.plain_title(["subnatid1"]), start),
                        lines.index(rf.plain_title(["urban"]), start))
        self.assertEqual("skipped", review.outcome(self.attempt("subnatid1")))
        self.assertEqual("approved", review.outcome(self.attempt("urban")))
        # The unresolved cards are not on the list: they have no result.
        self.assertNotIn("* countrycode", text)
        self.assertEqual(1, sum(line.startswith(QUESTION) for line in lines))

    def test_a_skipped_group_card_shows_again_once(self):
        code, lines, held = self.run_all("a", "", change={rf.CONSTANTS_CARD: "k"})
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        count = len(rf.FIXTURE_CONSTANTS)
        start = lines.index(f"{count} cards were skipped. They show again now, in run "
                            "order, with all their keys:")
        bullets = lines[start + 1:start + 1 + count]
        self.assertEqual([f"* {name}" for name in rf.FIXTURE_CONSTANTS],
                         [line.split("  ")[0] for line in bullets])
        # One group card for the five members, then the question.
        self.assertEqual(2, rf.shown_cards(lines).count(rf.CONSTANTS_CARD))
        self.assertEqual([rf.CONSTANTS_CARD], rf.shown_cards(lines[start:]))
        for name in rf.FIXTURE_CONSTANTS:
            self.assertEqual("approved", review.outcome(self.attempt(name)))

    def test_with_no_skipped_card_nothing_prints(self):
        code, lines, held = self.run_all()
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertNotIn("were skipped", text)
        self.assertNotIn("was skipped", text)
        # The run with no keyboard answers the question with Enter.
        self.assertEqual([QUESTION], [line for line in lines if line.startswith(QUESTION)])
        self.assertTrue(lines[-2].startswith("ok    TST_2024_LFS:"), lines[-3:])

    def test_the_end_of_input_at_a_skipped_card_keeps_the_skip(self):
        code, lines, held = self.run_all(change={"subnatid1": "k"})
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertIn("1 card was skipped. It shows again now, with all its keys:", lines)
        self.assertEqual("skipped", review.outcome(self.attempt("subnatid1")))
        # No question follows: the input ended at the card.
        self.assertFalse(any(line.startswith(QUESTION) for line in lines))


class TheReviewQuestionTests(RunCase):
    """The third part of the end of the run: the question of a review."""

    def test_an_unknown_name_then_m_on_an_approved_card(self):
        code, lines, held = self.run_all("notavariable", "urban", "m", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        names = next(line for line in lines if line.startswith(section_run.REVIEW_NAMES))
        self.assertIn("urban", text[text.index(names):])
        self.assertEqual(2, self.titles(lines, "urban"))
        self.assertEqual("missing", review.outcome(self.attempt("urban")))
        self.assertIn(section_run.REOPENED_FROM,
                      json.loads((self.attempt("urban") / "task.json").read_text()))
        self.assertEqual(3, sum(line.startswith(QUESTION) for line in lines))
        self.assertIn("1 set to missing", lines[-2])

    def test_the_end_of_input_at_a_reopened_card_keeps_the_approval(self):
        # The name opens the card again (a copy), and the input ends at it:
        # current.json names the approved attempt of before again.
        code, lines, held = self.run_all("urban")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, self.titles(lines, "urban"))
        task = json.loads((self.attempt("urban") / "task.json").read_text())
        self.assertNotIn(section_run.REOPENED_FROM, task)
        self.assertEqual("approved", review.outcome(self.attempt("urban")))
        copies = [path for path in self.attempt("urban").parent.iterdir()
                  if section_run.REOPENED_FROM in json.loads(
                      (path / "task.json").read_text())]
        self.assertEqual(1, len(copies))
        self.assertEqual("open", review.outcome(copies[0]))

    def test_a_later_card_runs_again_after_m_on_its_parent(self):
        code, lines, held = self.run_all("age", "m", "a", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual([], held)
        self.assertEqual("missing", review.outcome(self.attempt("age")))
        # lstatus reads age: its card shows again with the blank age, and the
        # labor-age rule leaves every person blank.
        self.assertEqual(2, self.titles(lines, "lstatus"))
        result = json.loads((self.attempt("lstatus") / review.RESULT_RECORD).read_text())
        employed = [row["rows"] for row in result["summary"]["distribution"]
                    if row["code"] is not None]
        self.assertEqual(0, sum(employed))
        self.assertEqual("approved", review.outcome(self.attempt("lstatus")))

    def test_the_same_result_again_reruns_no_later_card(self):
        code, lines, held = self.run_all("age", "a", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, self.titles(lines, "age"))
        self.assertEqual(1, self.titles(lines, "lstatus"))
        self.assertEqual("approved", review.outcome(self.attempt("age")))


class TheRecordsTests(RunCase):
    """The card log, the resume and the do-file treat [m] as decided."""

    def plain_plan(self):
        plan_path = self.case.prep / "assembly-plan.json"
        plan = json.loads(plan_path.read_text())
        plan["steps"] = []
        plan["stata"]["final_run"]["plan_fingerprint"] = assembly.plan_fingerprint(plan)
        plan_path.write_text(json.dumps(plan, indent=2) + "\n")

    def test_the_log_the_resume_and_the_do_file(self):
        self.plain_plan()
        code, lines, _held = self.run_all("", change={"icls_v": "m", "subnatid1": "k"})
        self.assertEqual(0, code, "\n".join(lines))
        events, _flags = card_log.rebuild(self.survey)
        marked = [event for event in events if event["variable"] == "icls_v"
                  and event["event"] == "approved"]
        self.assertEqual(1, len(marked))
        self.assertEqual((True, card_log.MISSING_REASON),
                         (marked[0]["payload"]["set_to_missing"],
                          marked[0]["payload"]["reason"]))
        self.assertEqual([], card_log.validate(marked[0]))
        history, _ = card_log.history_lines(self.survey, "icls_v")
        self.assertIn("You set it to missing.", "\n".join(history))
        pointer = json.loads((self.work / "variables" / "icls_v" / "current.json").read_text())
        self.assertEqual("missing", resume_scan.decided(self.survey, "icls_v",
                                                        pointer["payload_revision"]))
        result = export_do.export_survey(self.survey)
        self.assertEqual(review.MISSING_REASON, result.pending["icls_v"])
        self.assertEqual("skipped", result.pending["subnatid1"])
        text = result.path.read_text()
        block = re.search(r"\*<_icls_v_>.*?\*</_icls_v_>", text, flags=re.S).group(0)
        # CHANGED (2026-10-27, do-file notes): the placeholder names no
        # person. It read "set to missing by the reviewer.". The saved reason
        # keeps its words (the pending reason above). Owner, 2026-10-27: "Not
        # say or log that it was done by me."
        # CHANGED (2026-10-28, readable export): the placeholder comment reads
        # "* Set to missing" or "* Not harmonized: <reason>", with no final
        # period. It read "* Export placeholder: <words>." Owner, 2026-10-28:
        # "Avoid ai sounding comments or prose."
        self.assertIn("* Set to missing\n", block)
        self.assertNotIn("reviewer", block)
        self.assertIn('gen strL icls_v = ""', block)
        skipped = re.search(r"\*<_subnatid1_>.*?\*</_subnatid1_>", text, flags=re.S).group(0)
        self.assertIn("* Not harmonized: skipped\n", skipped)
        self.assertEqual("ready_for_verification", result.status, result.pending)
        manifest = json.loads(result.manifest_path.read_text())
        self.assertEqual(1, manifest["pending_counts"]["missing"])
        self.assertEqual(0, manifest["pending_counts"]["unresolved"])

    def test_an_approval_that_reads_a_blank_parent_is_exported(self):
        self.plain_plan()
        code, lines, _held = self.run_all("", change={"age": "m"})
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual("approved", review.outcome(self.attempt("lstatus")))
        result = export_do.export_survey(self.survey)
        self.assertEqual(review.MISSING_REASON, result.pending["age"])
        self.assertIn("lstatus", result.included)
        values = export_do.replay_export(result)
        self.assertEqual([None] * len(values["lstatus"]), values["lstatus"])


class TheBenchmarkTableTests(unittest.TestCase):
    """The second part of the end of the run: the BENCHMARKS table."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def review_of(self, variable, rows, *, outcome="approved"):
        folder = self.root / variable
        folder.mkdir()
        (folder / "comparison.json").write_text(json.dumps({"stored": {
            "variable": variable, "held": True,
            "groups": [{"source": "ILOSTAT", "year": 2024, "ids": ["INVENTED_A"],
                        "words": [], "rows": rows, "year_flag": None}]}}))
        return section_run.CardReview(
            variable, lambda: outcome, lambda: "", lambda: True, lambda: "done",
            lambda _names: False, lambda: "kept", lambda: None,
            attempt=lambda: folder)

    def state(self, *reviews, inputs=False):
        state = section_run.RunState()
        for item in reviews:
            state.reviews[item.variable] = item
        if inputs:
            for name in ("weight", "age"):
                state.approved.add(name, [1.0, 2.0], {
                    "survey_id": "INVENTED", "input_revision": {}, "approval_scope":
                    proposal_runtime.COMPLETE_APPROVAL_SCOPE,
                    "shared_payload_sha256": "a" * 64, "result_revision": "b" * 64})
        return state

    def test_the_table_has_the_stored_figures_and_the_missing_inputs(self):
        rows = [{"key": "emp", "label": "employed", "ours": 61.2, "published": 60.1,
                 "gap": 1.1},
                {"key": "une", "label": "unemployed", "ours": 5.0, "published": None,
                 "gap": None}]
        screen, lines, _held = say_screen()
        section_run.benchmark_table(screen, self.state(self.review_of("lstatus", rows)))
        text = "\n".join(lines)
        self.assertIn("BENCHMARKS", text)
        row = next(line for line in lines if "employed" in line)
        self.assertEqual(["lstatus", "employed", "61.2", "60.1", "ILOSTAT", "2024", "1.1"],
                         row.split())
        self.assertNotIn("unemployed", text)
        self.assertIn("flag The approved weight and age are missing, so the column ours "
                      "has no value.", " ".join(text.split()))

    def test_no_line_of_the_inputs_when_they_are_approved(self):
        rows = [{"key": "emp", "label": "employed", "ours": 61.2, "published": 60.1,
                 "gap": 1.1}]
        screen, lines, _held = say_screen()
        section_run.benchmark_table(screen, self.state(self.review_of("lstatus", rows),
                                                       inputs=True))
        self.assertNotIn("missing", "\n".join(lines))

    def test_nothing_prints_with_no_stored_figure(self):
        rows = [{"key": "emp", "label": "employed", "ours": 61.2, "published": None,
                 "gap": None}]
        screen, lines, _held = say_screen()
        section_run.benchmark_table(screen, self.state(
            self.review_of("lstatus", rows),
            self.review_of("age", [{"key": "x", "label": "x", "ours": 1.0,
                                    "published": 2.0, "gap": -1.0}], outcome="missing")))
        self.assertEqual([], lines)

    def test_a_large_gap_is_yellow(self):
        rows = [{"key": "emp", "label": "employed", "ours": 72.4, "published": 60.1,
                 "gap": 12.3}]
        found = self.state(self.review_of("lstatus", rows), inputs=True)
        text = "\n".join(styled(lambda shown: section_run.benchmark_table(shown, found)))
        self.assertIn("\x1b[33m12.3", text)
        self.assertIn("\x1b[1mlstatus", text)


class TheNotesLayoutTests(unittest.TestCase):
    """The NOTES block of the approved mockup."""

    def test_each_note_is_a_bullet_with_its_tag_and_a_hanging_indent(self):
        screen, _lines, _held = say_screen()
        long = ("A documented finer education classification or official crosswalk "
                "that separates non-university higher education from university, and "
                "identifies primary entry or completion for people.")
        lines = review.notes_lines(screen, ["needed: " + long, "limit: A short limit."])
        # CHANGED (2026-11-04, card spacing): the text of a bullet wraps at 72
        # columns after the bullet, so "crosswalk that" goes to the next
        # line. The words are the same. The first line ended with "official
        # crosswalk that" (86 columns). Owner, 2026-11-04: "Need more white
        # space in that card. Its all packed text."
        self.assertEqual("* needed  A documented finer education classification or official",
                         lines[0])
        self.assertEqual(" " * 10 + "crosswalk that", lines[1][:24])
        self.assertTrue(lines[1].startswith(" " * 10) and not lines[1][10].isspace())
        blank = lines.index("")
        self.assertEqual("* limit   A short limit.", lines[blank + 1])
        self.assertTrue(all(len(line) <= review.NOTE_WIDTH for line in lines))

    def test_a_flag_a_long_tag_and_a_note_with_no_tag(self):
        screen, _lines, _held = say_screen()
        lines = review.notes_lines(screen, [
            review.FlagNote(review.CARRIED_OLD_RULES),
            "Own-use production: Own-use work alone does not count.",
            review.LAST_REQUEST_NOTE])
        self.assertEqual(["* flag made under the old rules", "",
                          "* Own-use production  Own-use work alone does not count.", "",
                          "* " + review.LAST_REQUEST_NOTE], lines)

    def test_the_styled_tag_is_blue_and_the_text_is_not(self):
        lines = []

        def card(shown):
            lines.extend(review.notes_lines(shown, ["limit: An invented limit."]))

        styled(card)
        # CHANGED (2026-10-27, screen layout): the bullet is blue now, as on
        # the compare page. It had no color.
        self.assertEqual(["\x1b[36m•\x1b[0m \x1b[36mlimit\x1b[0m   An invented limit."],
                         lines)

    def test_the_unresolved_card_has_the_bullets(self):
        cards = variable_cards.VariableCardTests(methodName="test_a_copy_shows_one_line")
        cards.setUp()
        self.addCleanup(cards.doCleanups)
        lines = cards.card(cards.attempt(unresolved("urban"), name="u-1"))
        start = next(index for index, line in enumerate(lines) if line.startswith("NOTES"))
        self.assertEqual("NOTES      * needed  Retained answers or a supported provided "
                         "classification.", lines[start])
        self.assertEqual("", lines[start + 1].strip())
        self.assertEqual("           * limit   No defensible source identified in this "
                         "synthetic example.", lines[start + 2])


class TheLogicLayoutTests(routes.RouteCase):
    """The LOGIC block of the approved mockup, on the owner's educat7 card."""

    def setUp(self):
        super().setUp()
        types = mock.patch.dict(rfx.TYPES, {name: "numeric" for name in OWNER_COLUMNS})
        types.start()
        self.addCleanup(types.stop)
        self.root = self.attempt(owner_educat7(), owner_rows(), name="o-1")

    def logic(self, lines) -> list[str]:
        start = next(index for index, line in enumerate(lines) if line.startswith("LOGIC"))
        end = next(index for index, line in enumerate(lines)
                   if index > start and line.startswith("-" * 10))
        return [line[review.CARD_LABEL:].rstrip() for line in lines[start:end]]

    def test_the_questionnaire_part_is_the_mockup(self):
        logic = self.logic(self.card(self.root))
        data = logic.index("data")
        self.assertEqual([
            "questionnaire",
            "",
            "1   university (7)",
            "      * OKUL_BITEN_K is one of:",
            "          - 2 or 3 year higher education or faculty",
            "          - 4 years higher education or faculty",
            "          - Master degree (5 or 6 years faculty included)",
            "          - Doctorate",
            "      * or EGITIM_DEVAM_K = Yes, then OKUL_DEVAM_K is one of:",
            "          - 2 or 3 year higher education or faculty",
            "          - 4 years higher education or faculty",
            "          - Master degree (including 5 or 6 years faculty)",
            "          - Doctorate",
            "",
            "2   secondary complete (5)",
            "      * OKUL_BITEN_K is one of:",
            "          - Upper secondary school (High school)",
            "          - Vocational and technical high school",
            "      * or EGITIM_DEVAM_K = Yes, then OKUL_DEVAM_K is one of:",
            "          - Upper secondary school (High school)",
            "          - Vocational and technical high school",
            "",
            "3   primary complete (3)",
            "      * OKUL_BITEN_K = Primary school (4 or 5 years)",
            "",
            "4   primary incomplete (2)",
            "      * EGITIM_DEVAM_K = Yes, then OKUL_DEVAM_K = Primary school",
            # CHANGED (2026-11-04, card spacing): the questionnaire part is
            # prose, so it wraps at 72 columns (review.LOGIC_WIDTH, was 84).
            # "institution," moves to the next line. The words are the same.
            # Owner, 2026-11-04: "Need more white space in that card. Its
            # all packed text."
            "      * or OKUL_BITEN_K = Literate but not completed any educational",
            "        institution, then OKUR_YAZAR = Yes",
            "",
            "otherwise   no education level",
            "",
        ], logic[:data])

    def test_the_data_part_has_the_same_layout(self):
        logic = self.logic(self.card(self.root))
        data = logic.index("data")
        self.assertEqual(["data", "", "1   educat7 = 7",
                          "      * okul_biten == 4 | okul_biten == 5 | okul_biten == 7 | "
                          "okul_biten == 8"], logic[data:data + 4])
        self.assertTrue(logic[data + 4].startswith("      * or egitim_devam == 1 & ("))
        self.assertIn("otherwise   educat7 = .", logic)
        # The old columns are gone.
        self.assertNotIn("GLD map", "\n".join(logic))
        self.assertNotIn("conclusion", "\n".join(logic))

    def test_the_whole_card_keeps_the_screen_rules(self):
        lines = self.card(self.root)
        plain = [line.rstrip() for line in lines]
        self.assertFalse(any(first == second == "" for first, second
                             in zip(plain, plain[1:])))
        self.assertFalse(any(line.endswith("...") for line in plain))
        self.assertTrue(all(len(line) <= review.LINE_LIMIT for line in plain))
        # The WHAT line of educat7 wraps under its first letter.
        what = next(index for index, line in enumerate(lines) if line.startswith("WHAT"))
        self.assertTrue(lines[what + 1].startswith(" " * review.CARD_LABEL)
                        and lines[what + 1][review.CARD_LABEL] != " ")

    def test_the_styled_result_is_bold_and_the_bullet_is_the_glyph(self):
        lines = styled(lambda shown: review.render_review(shown, self.root))
        text = "\n".join(lines)
        self.assertIn("1   \x1b[1muniversity (7)\x1b[0m", text)
        # CHANGED (2026-10-27, screen layout): the bullet is blue now, as on
        # the compare page. It had no color.
        self.assertIn("      \x1b[36m•\x1b[0m OKUL_BITEN_K is one of:", text)
        self.assertNotIn("      * OKUL_BITEN_K", text)
        # A sub point under the bullet has the dim dash.
        self.assertIn("          \x1b[2m-\x1b[0m 2 or 3 year higher education", text)

    def test_the_mockup_routes_of_the_tests_keep_their_order(self):
        # The other direction: a card of eight routes with no "or" keeps one
        # bullet for each route.
        root = self.attempt(routes.mockup_proposal(), routes.mockup_rows(), name="m-1")
        logic = self.logic(self.card(root))
        heads = [line for line in logic if re.match(r"\d+   ", line)]
        self.assertEqual(16, len(heads))
        self.assertIn("1   no education (1)", logic)
        self.assertIn("      * E1 = No", logic)
        self.assertIn("      * E1 = Yes, then E2 = No, then E3 = Primary", logic)


class TheLstatusWordingTests(unittest.TestCase):
    """The lstatus card keeps the whole wording of a question."""

    def test_no_wording_is_cut(self):
        import test_proposal_review as lstatus_cards  # noqa: PLC0415

        case = lstatus_cards.ProposalReviewTests(
            methodName="test_pass_screen_prints_result_and_saves_approval")
        case.setUp()
        self.addCleanup(case.tearDown)
        review.persist_checked_attempt(case.root, case.checked("review"))
        screen, lines, _held = say_screen()
        review.render_review(screen, case.root)
        text = "\n".join(lines)
        # CHANGED (2026-11-04, card spacing): the route wraps at 72 columns
        # now, so "then" is on the next line. The test reads the words with
        # one space between two words and asserts the whole route, Q2
        # included. It asserted the text up to "then" on one line. Owner,
        # 2026-11-04: "Need more white space in that card. Its all packed
        # text."
        self.assertIn('Q1 "Did you work on your farm for at least one hour?" = Yes, then '
                      'Q2 "Was production mainly for sale?" = Yes', " ".join(text.split()))
        self.assertNotIn("...", text)


if __name__ == "__main__":
    unittest.main()
