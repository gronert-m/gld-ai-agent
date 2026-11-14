"""The fixes of the card screen after its first check (2026-10-27).

The owner approved the card screen on 2026-10-26. The check of the build
found two gaps, and this file tests the fixes:

* The review question opens the card of a variable that code computes
  (educat5, educat4, industrycat4, occup_skill) with all its keys, also
  when it is approved or set to missing. The new decision replaces the old
  one. Owner, 2026-10-26: "if I approve the harmonization, then I realize I
  made a mistake. Can't I go back to it?". The old records move to
  replaced/<n> in the record folder, and the card log still reads them.
* No card text is cut with "...". A long text wraps inside its column, and
  a wrapped line starts under the first letter of its column, or under the
  label after a code. The screen rule S6: "Never cut text with "...". Wrap
  at the width that the screen already uses."

Every survey, column, code, label and count in here is invented, except
the labels of the official GLD templates. One scripted runner answers
every session, so no model call and no network call happen. Each rule is
tested in both directions.
"""
from __future__ import annotations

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

import card_log  # noqa: E402
import code_cards  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import section_run  # noqa: E402
import survey_run  # noqa: E402
import theme  # noqa: E402
from test_automatic_run import AutomaticRunCase  # noqa: E402

QUESTION = section_run.REVIEW_QUESTION
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
# The card files of the build. No line of their code cuts a text with "...".
CARD_FILES = ("proposal_review.py", "code_cards.py", "section_run.py",
              "survey_run.py", "card_log.py", "resume_scan.py", "plan_page.py",
              "export_do.py", "export_run.py")
EDU = ("educat7", "educat5", "educat4")


class AutomaticReviewCase(AutomaticRunCase):
    """A whole run of the invented survey with an invented educat7 recode:
    the card pass approves educat7, educat5 and educat4, then ``extra``
    answers the end of the run."""

    def run_all(self, *extra):
        self.educat7()
        answers = ["a" if name in EDU else answer
                   for name, answer in zip(rf.card_names(), rf.card_answers())]
        ask, lines, held = self.answers(*answers, *extra)
        code = survey_run.run(self.survey, say=lines.append, ask=ask,
                              runner_factory=self.script.factory)
        self.assertEqual([], held, "\n".join(lines))
        return code, lines

    def record(self, variable: str) -> Path:
        (folder,) = self.folders(variable)
        return self.work / "variables" / variable / code_cards.FOLDER / folder

    def replaced(self, variable: str) -> list[str]:
        root = self.record(variable) / code_cards.REPLACED
        return sorted(str(path.relative_to(root)) for path in root.rglob("*.json")) \
            if root.is_dir() else []

    def titles(self, lines, variable) -> int:
        return lines.count(rf.plain_title([variable]))

    def events(self, variable: str) -> list[str]:
        events, _flags = card_log.rebuild(self.survey)
        return [next(key for key in ("approval", "missing", "skip")
                     if key in event["payload"])
                for event in events if event["variable"] == variable]


class TheAutomaticReviewTests(AutomaticReviewCase):
    """A typed name opens the card of a variable that code computes."""

    def test_m_on_an_approved_automatic_card_replaces_the_approval(self):
        code, lines = self.run_all("educat5", "m", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        # The card shows again, with its keys, and no line sends the person
        # to the parent.
        self.assertEqual(2, self.titles(lines, "educat5"))
        after = text[text.index(QUESTION + "educat5"):]
        # CHANGED (2026-11-14, [s] on every card): the automatic card of a
        # run has [s] with "(billable)", and [c] goes to the next line (the
        # approved mockup). The row had no [s].
        self.assertIn("[a] approve   [s] spawn agent (billable)   [k] skip   [m] set to missing\n"
                      "[c] show the harmonization code", after)
        self.assertNotIn("decision is final", text)
        self.assertIn("educat5 set to missing", after)
        self.assertEqual("missing", code_cards.decision(self.record("educat5")))
        self.assertEqual(["1/approval.json"], self.replaced("educat5"))
        # The other automatic card keeps its approval and its records.
        self.assertEqual("approve", code_cards.decision(self.record("educat4")))
        self.assertEqual([], self.replaced("educat4"))
        # The card log reads the old approval and the new decision.
        self.assertEqual(["approval", "missing"], self.events("educat5"))
        self.assertIn("1 set to missing", lines[-2])

    def test_a_then_k_on_the_same_card_keep_a_history_of_two(self):
        code, lines = self.run_all("educat5", "m", "educat5", "a", "educat5", "k", "")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(4, self.titles(lines, "educat5"))
        self.assertEqual("skip", code_cards.decision(self.record("educat5")))
        self.assertEqual(["1/approval.json", "2/missing.json", "3/approval.json"],
                         self.replaced("educat5"))
        self.assertEqual(["approval", "missing", "approval", "skip"],
                         self.events("educat5"))
        self.assertEqual(4, sum(line.startswith(QUESTION) for line in lines))

    def test_the_same_decision_keeps_its_record(self):
        code, lines = self.run_all("educat5", "a", "")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(2, self.titles(lines, "educat5"))
        # CHANGED (2026-11-12, the list of all cards): the list of every card
        # now shows again after the reopened card, so the line "educat5
        # approved" is no longer in the last 12 lines. The test looks for it
        # after the second title of the card, which is the same place.
        second = len(lines) - 1 - lines[::-1].index(rf.plain_title(["educat5"]))
        self.assertIn("educat5 approved", "\n".join(lines[second:]))
        self.assertEqual("approve", code_cards.decision(self.record("educat5")))
        self.assertEqual([], self.replaced("educat5"))
        self.assertEqual(["approval"], self.events("educat5"))

    def test_the_end_of_input_at_the_card_keeps_the_approval(self):
        code, lines = self.run_all("educat5")
        text = "\n".join(lines)
        self.assertEqual(0, code, text)
        self.assertEqual(2, self.titles(lines, "educat5"))
        self.assertIn("No review decision was saved.", text)
        self.assertEqual("approve", code_cards.decision(self.record("educat5")))
        self.assertEqual([], self.replaced("educat5"))

    def test_the_card_pass_shows_no_decided_automatic_card_again(self):
        # The other direction: without the review, each automatic card shows
        # once, and a second card pass with the same parent shows none.
        code, lines = self.run_all("")
        self.assertEqual(0, code, "\n".join(lines))
        self.assertEqual(1, self.titles(lines, "educat5"))
        self.assertEqual(1, self.titles(lines, "educat4"))
        self.assertEqual([], self.replaced("educat5"))


class TheReplaceTests(unittest.TestCase):
    """code_cards._replace and the decision of a record folder."""

    def test_the_old_records_move_to_numbered_folders(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            self.assertIsNone(code_cards._replace(folder))
            self.assertFalse((folder / code_cards.REPLACED).exists())
            (folder / code_cards.SKIP).write_text('{"a": 1}')
            (folder / code_cards.APPROVAL).write_text('{"b": 2}')
            (folder / code_cards.RESULT).write_text("{}")
            target = code_cards._replace(folder)
            self.assertEqual(folder / code_cards.REPLACED / "1", target)
            self.assertEqual({code_cards.SKIP, code_cards.APPROVAL},
                             {path.name for path in target.iterdir()})
            self.assertEqual('{"b": 2}', (target / code_cards.APPROVAL).read_text())
            # The result records stay, and the folder has no decision now.
            self.assertTrue((folder / code_cards.RESULT).is_file())
            self.assertIsNone(code_cards.decision(folder))
            (folder / code_cards.MISSING).write_text("{}")
            self.assertEqual(folder / code_cards.REPLACED / "2",
                             code_cards._replace(folder))


class TheWaitsReviewTests(AutomaticRunCase):
    """A "waits for" card set to missing opens again, and [k] replaces the
    missing.json with a skip."""

    def test_k_after_m_on_a_waits_for_card(self):
        self.educat7()
        # educat7 is skipped, so educat5 and educat4 wait for it.
        code, lines = self.edu("k", "k", "m", "k", "k", "k", "k")
        self.assertEqual(0, code, "\n".join(lines))
        state = section_run.RunState()
        section_run.replay_earlier(self.survey, "LS", state=state)
        payload = section_run._load_or_build_payload(self.survey, section="EDU")
        for name in section_run.payload_variables("EDU"):
            state.payloads[name] = payload
        parent = section_run.parent_state(self.survey, state, "educat7")
        folder = code_cards.waits_folder(self.survey, "educat5", parent)
        self.assertEqual("missing", code_cards.decision(folder))
        screen, said, held = say_screen("k")
        inputs = code_cards.AutomaticInputs(survey_id="TST_2024_LFS", input_revision="",
                                            row_keys=(), key_columns={}, row_count=0)
        self.assertEqual("done", code_cards.automatic_step(
            self.survey, "educat5", parent, inputs=inputs, screen=screen, again=True))
        self.assertEqual("skip", code_cards.decision(folder))
        self.assertEqual([code_cards.MISSING], [path.name for path in (
            folder / code_cards.REPLACED / "1").iterdir()])
        # Without ``again`` the decided card shows no card.
        screen, said, held = say_screen("m")
        self.assertEqual("done", code_cards.automatic_step(
            self.survey, "educat5", parent, inputs=inputs, screen=screen))
        self.assertEqual([], said)
        self.assertEqual(["m"], held)


def say_screen(*answers):
    """A plain screen with scripted answers; None after the last one."""
    lines: list[str] = []
    held = list(answers)

    def ask(prompt):
        answer = held.pop(0) if held else None
        lines.append(prompt + ("" if answer is None else answer))
        return answer

    return plan_page.Screen(say=lines.append, ask=ask), lines, held


class TheCellTests(unittest.TestCase):
    """_cell and _cell_row wrap a cell inside its column."""

    def test_a_text_that_fits_keeps_its_one_line(self):
        self.assertEqual(["1 Managers"], review._cell("1 Managers", 34))
        self.assertEqual(["  1 Managers    -> 3 (High skill)"], review._cell_row(
            [([""], 2), (["1 Managers"], 14), (["-> "], 3), (["3 (High skill)"], None)]))

    def test_a_long_text_wraps_with_no_cut_and_no_lost_letter(self):
        text = "3 Technicians and associate professionals of the invented list"
        lines = review._cell(text, 20, review._key_hang(text))
        self.assertTrue(all(len(line) <= 20 for line in lines), lines)
        self.assertFalse(any("..." in line for line in lines))
        self.assertEqual(text.split(), " ".join(lines).split())
        # The wrapped lines start under the label, after the code.
        self.assertTrue(all(line.startswith("  ") for line in lines[1:]), lines)
        # A word wider than the column breaks at the column end.
        self.assertEqual(["abcdefghij", "klmno"], review._cell("abcdefghijklmno", 10))

    def test_a_row_takes_the_lines_of_its_tallest_cell(self):
        rows = review._cell_row([(["one", "two"], 6), (["a"], 4), (["x", "y", "z"], None)])
        self.assertEqual(["one   a   x", "two       y", "          z"], rows)

    def test_the_hang_starts_under_the_label(self):
        self.assertEqual(2, review._key_hang("3 Technicians"))
        self.assertEqual(3, review._key_hang('1 "no education"'))
        self.assertEqual(0, review._key_hang("Blank"))
        self.assertEqual(0, review._number_hang("Other values (not a GLD code)"))
        self.assertEqual(3, review._number_hang("10 Armed forces occupations"))


class TheTitleTests(unittest.TestCase):
    """A long card title wraps inside its box."""

    def test_a_long_title_wraps_under_the_first_name(self):
        title = review.card_title(list(rf.FIXTURE_CONSTANTS))
        lines = review.title_lines(title)
        self.assertEqual(["Survey & ID (SUR) 1,3-6/14 · harmonization, year, survname,",
                          " " * 29 + "vermast, veralt"], lines)
        styled = ESCAPE.sub("", theme.box("\n".join(lines))).splitlines()
        self.assertEqual({theme.WIDTH}, {len(line) for line in styled})
        self.assertEqual("║" + " " * 31 + "vermast, veralt", styled[2].rstrip(" ║"))
        self.assertEqual(["Survey & ID (SUR) 1,3-6/14 - harmonization, year, survname,",
                          " " * 29 + "vermast, veralt"],
                         theme.plain_box("\n".join(lines)).split("\n"))

    def test_a_short_title_keeps_one_line_and_the_box_of_before(self):
        title = review.card_title(["lstatus"])
        self.assertEqual([title], review.title_lines(title))
        self.assertEqual(3, len(theme.box(title).splitlines()))
        self.assertEqual("Labour (LS) 2/3 - lstatus", theme.plain_box(title))


class TheNoCutTests(unittest.TestCase):
    """The card screens of the build cut no text with "..."."""

    def test_no_card_file_cuts_a_text(self):
        self.assertFalse(hasattr(review, "_cut"))
        for name in CARD_FILES:
            with self.subTest(file=name):
                source = (HERE.parent / name).read_text(encoding="utf-8")
                code = [line for line in source.splitlines()
                        if not line.lstrip().startswith("#")]
                self.assertEqual([], [line for line in code if '+ "..."' in line])
                self.assertNotIn("_cut(", "\n".join(code))

    def test_the_recode_table_of_occup_skill_wraps_its_labels(self):
        lines = code_cards._logic("occup_skill", "occup")
        self.assertFalse(any("..." in line for line in lines), lines)
        start = next(index for index, line in enumerate(lines)
                     if line.startswith("  3 Technicians"))
        self.assertEqual("  3 Technicians and associate         -> 3 (High skill)",
                         lines[start])
        self.assertEqual("    professionals", lines[start + 1])
        # The other direction: a short row keeps its one line.
        self.assertIn("  1 Managers                          -> 3 (High skill)", lines)

    def test_a_map_row_wraps_the_name_and_the_label(self):
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        rows = review._map_row(screen, "a_long_invented_column_name_x (Q12)", "7",
                               "an invented dataset label that is long", "Yes")
        self.assertFalse(any("..." in line for line in rows), rows)
        # The long name folds after an underscore, inside its column.
        self.assertEqual(["a_long_invented_column_name_", "x (Q12)"],
                         [line[:29].strip() for line in rows if line[:29].strip()])
        self.assertTrue(rows[0].endswith("Yes"), rows)
        short = review._map_row(screen, "q1 (Q1)", "1", "yes", "Yes")
        stored = '1 "yes"'
        self.assertEqual([f"{'q1 (Q1)':<29}{stored:<20}Yes"], short)

    def test_a_long_numbers_label_wraps_and_keeps_its_counts(self):
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _prompt: None)
        label = ("3 An invented category label that is longer than the widest "
                 "column of the NUMBERS block")
        lines = review._universe_numbers(
            screen, {"scope": {"applies_if": {"always": True}}}, total=10,
            diagnostics={"answered_anyway_rows": 0},
            categories=[(label, 6), ("1 Yes", 4)], other=0, missing=0,
            blank_label="Blank")
        self.assertFalse(any("..." in line for line in lines), lines)
        first = next(index for index, line in enumerate(lines)
                     if line.startswith("3 An invented"))
        self.assertTrue(lines[first].rstrip().endswith("6   60.0%"), lines)
        self.assertTrue(lines[first + 1].startswith("  "), lines)
        self.assertIn("NUMBERS block", "\n".join(lines))
        self.assertTrue(any(line.startswith("1 Yes ") and line.endswith("40.0%")
                            for line in lines), lines)

    def test_a_long_wage_number_widens_its_column(self):
        checker = {"report": {"findings": [{"check": "wage_unit_pair", "metrics": {
            "wage_by_unit": [{"code": 5, "rows": 3, "mean": 123456789.25,
                              "median": 10, "min": 1, "max": 2, "sd": 3}]}}]}}
        lines = review._wage_unit_lines(checker)
        self.assertFalse(any("..." in line for line in lines), lines)
        self.assertIn("123,456,789.25", lines[1])
        header, row = lines[0], lines[1]
        self.assertEqual(header.index("mean") + len("mean"),
                         row.index("123,456,789.25") + len("123,456,789.25"))


if __name__ == "__main__":
    unittest.main()
