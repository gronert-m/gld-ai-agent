"""The follow-ups of the run, the cards and the second look (2026-10-28).

Added (2026-10-28). Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Avoid ai sounding comments or prose." These tests cover the
parts with no run: the fold of the review question, the colors of the Stata
code on a card, the citation rule of the second look, the field recreated,
the note of a repaired implied answer and the words of a keep for an
assumption or a definition. The whole-run tests of these items are in
test_second_look.py, test_code_approval.py, test_gateway_stop.py,
test_payload_rebuild.py, test_fresh_run.py, test_keys.py, test_hsize_count.py
and test_proposal_review.py.

Every block, name, code, share and reason here is invented. No test makes a
model call or a network call. (C) marks an assertion that a check catches the
fault, (W) an assertion that correct work gets through.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests",
                HERE.parents[1] / "benchmarks", HERE.parents[1] / "benchmarks" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import ls_fixtures as lsf  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import second_look as sl  # noqa: E402
import section_run  # noqa: E402

CYAN = "\x1b[36m"
ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def styled_screen() -> plan_page.Screen:
    screen = plan_page.Screen(say=lambda _line: None)
    screen.styled = True
    screen.marks = plan_page.theme.GLYPH_SETS["unicode"]
    return screen


class TheReviewQuestionTests(unittest.TestCase):
    """The question of a review at the end of a run folds at the line limit
    of the card screen (section_run.ask_folded)."""

    def ask(self, head, prompt, answer=""):
        lines: list[str] = []
        asked: list[str] = []

        def take(text):
            asked.append(text)
            return answer

        screen = plan_page.Screen(say=lines.append, ask=take)
        return section_run.ask_folded(screen, head, prompt), lines, asked

    def test_the_question_is_two_lines_within_the_limit(self):
        answer, lines, asked = self.ask(section_run.REVIEW_HEAD,
                                        section_run.REVIEW_QUESTION, "urban")
        self.assertEqual("urban", answer)
        # (W) The head on its own line, then the prompt, which keeps its end
        # space for the answer.
        self.assertEqual([section_run.REVIEW_HEAD], lines)
        self.assertEqual([section_run.REVIEW_QUESTION], asked)
        self.assertTrue(asked[0].endswith(": "))
        # (C) No line is wider than the card screen. The old prompt was 119
        # columns.
        for line in lines + asked:
            self.assertLessEqual(len(line.rstrip()), section_run.survey_width(), line)
        self.assertGreater(len(section_run.REVIEW_HEAD + " " + section_run.REVIEW_QUESTION),
                           section_run.survey_width())

    def test_a_long_part_folds_at_words(self):
        head = " ".join(["word"] * 40)
        prompt = " ".join(["type"] * 30) + ": "
        _answer, lines, asked = self.ask(head, prompt)
        shown = lines + asked
        for line in shown:
            self.assertLessEqual(len(line.rstrip()), section_run.survey_width(), line)
        # (W) No word is cut, the words keep their order, and the answer goes
        # on the last piece of the prompt.
        self.assertEqual(head + " " + prompt.rstrip(), " ".join(line.strip() for line in shown))
        self.assertTrue(asked[0].endswith("type: "))

    def test_the_end_of_input_gives_none(self):
        answer, _lines, _asked = self.ask(section_run.REVIEW_HEAD,
                                          section_run.REVIEW_QUESTION, None)
        self.assertIsNone(answer)


class TheCodeColorTests(unittest.TestCase):
    """The Stata commands of a card's code are cyan, also after a prefix
    (proposal_review._code_line)."""

    def cyan(self, line):
        painted = review._code_line(styled_screen(), line)
        # The card shows a tab as a space (_terminal_text), so the words
        # stay the same.
        self.assertEqual(review._terminal_text(line), ESCAPE.sub("", painted))
        return re.findall(r"\x1b\[36m([A-Za-z_]+)\x1b\[0m", painted)

    def test_the_commands_after_a_prefix_are_cyan(self):
        # (C) Before, only the first word of a line could be cyan, and
        # egen, bysort, local and quietly were not on the list.
        self.assertEqual(["bysort", "gen"],
                         self.cyan("bysort hhid: gen double hsize = _N if !missing(hhid)"))
        self.assertEqual(["egen"], self.cyan("egen double _periods = total(_period_tag)"))
        self.assertEqual(["capture", "confirm"], self.cyan("capture confirm variable hours"))
        self.assertEqual(["quietly", "replace"], self.cyan("\tquietly replace x = 1 if y == 2"))
        self.assertEqual(["local"], self.cyan("local n = 5"))
        self.assertEqual(["by", "egen"], self.cyan("by hhid year: egen double t = total(w)"))
        self.assertEqual(["cap", "noisily", "assert"],
                         self.cyan("cap noisily assert inlist(x, 1, 2)"))
        self.assertEqual(["else"], self.cyan("} else {"))
        self.assertEqual(["label"], self.cyan('label var hsize "Household size"'))
        self.assertEqual(["sort"], self.cyan("sort _hh_row"))

    def test_a_name_that_is_a_command_word_keeps_its_color(self):
        # (W) A word in the middle of a line is a name, not a command, and
        # a function keeps bold.
        self.assertEqual(["gen"], self.cyan("gen double replace = sort + local"))
        painted = review._code_line(styled_screen(), "gen x = missing(y)")
        self.assertIn("\x1b[1mmissing\x1b[0m(", painted)
        # (W) A comment is dim, and a plain screen has no color codes.
        self.assertNotIn(CYAN, review._code_line(styled_screen(), "* bysort hhid: gen x"))
        plain = plan_page.Screen(say=lambda _line: None)
        self.assertEqual("bysort hhid: gen x = 1",
                         review._code_line(plain, "bysort hhid: gen x = 1"))
        # (W) A by prefix with no colon keeps its own color only.
        self.assertEqual(["by"], self.cyan("by hhid gen x = 1"))


class TheCitationTests(unittest.TestCase):
    def test_a_metadata_item_counts_as_a_citation(self):
        old = lsf.lstatus_proposal("doc")
        new = copy.deepcopy(old)
        new["evidence"].append({"id": "e-meta", "kind": "metadata",
                                "reference": "the invented survey metadata", "page": None,
                                "quote": None})
        route = copy.deepcopy(new["construction"]["routes"][1])
        route["label"] = "unemployed, a new route"
        route["evidence_refs"] = ["e-meta"]
        new["construction"]["routes"].insert(2, route)
        # (C) Before, a part that cited only a metadata item got the flag.
        self.assertIn("metadata", sl.CITED_KINDS)
        self.assertEqual([], sl.uncited_parts(old, new))
        # (W) A part that cites only a GLD rule still gets the flag.
        new["evidence"].append({"id": "e-rule", "kind": "gld_rule",
                                "reference": "GLD lstatus rule", "page": None, "quote": None})
        route["evidence_refs"] = ["e-rule"]
        new["construction"]["routes"][2] = route
        self.assertEqual(["route 3"], sl.uncited_parts(old, new))


def write_record(test: unittest.TestCase, record: dict) -> Path:
    held = tempfile.TemporaryDirectory()
    test.addCleanup(held.cleanup)
    root = Path(held.name) / "harmonization" / "variables" / "x" / "attempts" / "a1"
    root.mkdir(parents=True)
    (root / review.SECOND_LOOK_FILE).write_text(
        json.dumps({"schema_version": "1.0", **record}), encoding="utf-8")
    return root


GAP = {"kind": "ilostat_gap", "rows": [
    {"kind": "rate", "key": "unemployment_rate", "label": "unemployment rate",
     "ours": 20.0, "ilostat": 4.0, "gap": 16.0, "limit": 0.3, "year": 2024}]}
LENS = {"kind": "user_lens", "reason": "The invented share looks low."}


class TheDefinitionWordsTests(unittest.TestCase):
    """A keep for an assumption or a definition says what is true of it."""

    def cause(self, triggers, **fields):
        root = write_record(self, {"outcome": "kept", "cause_kind": sl.DEFINITION,
                                   "reason": "The invented definition differs.",
                                   "triggers": triggers, **fields})
        found = [str(note) for note in review.second_look_lines(root)
                 if str(note).startswith("cause: ")]
        self.assertEqual(1, len(found))
        return found[0], [str(note) for note in review.second_look_lines(root)]

    def test_each_case_gets_its_own_words(self):
        note = "Differs from the ILOSTAT figure for 2024 because of a difference in ..."
        # (W) An ILOSTAT gap with the note of code.
        words, _notes = self.cause([GAP], note=note)
        self.assertEqual("cause: a definition or an assumption of ILOSTAT that our coding "
                         "does not use. The do-file notes it", words)
        # (C) A flag of the lens with no ILOSTAT gap names no ILOSTAT.
        words, _notes = self.cause([LENS], note="Differs from published figures ...")
        self.assertEqual("cause: a definition or an assumption of the published figures "
                         "that our coding does not use. The do-file notes it", words)
        self.assertNotIn("ILOSTAT", words)
        # (C) A keep whose note code could not add claims no note, and the
        # flag of the fault says why.
        fault = sl.NOTE_FAULT.format(error="the check refused it")
        words, notes = self.cause([GAP], note_fault=fault)
        self.assertEqual("cause: a definition or an assumption of ILOSTAT that our coding "
                         "does not use", words)
        self.assertNotIn("do-file notes it", words)
        self.assertIn(fault, notes)
        words, _notes = self.cause([LENS])
        self.assertEqual("cause: a definition or an assumption of the published figures "
                         "that our coding does not use", words)


class TheRecreatedTests(unittest.TestCase):
    """The optional field recreated of the submit and the keep."""

    def test_the_tools_take_the_field_and_do_not_require_it(self):
        submit = sl.with_submit_fields(proposal_transport.section_tool_schema(["lstatus"]))
        keep = sl.keep_schema(["lstatus"])
        for tool in (submit, keep):
            with self.subTest(tool=tool["name"]):
                field = tool["input_schema"]["properties"][sl.RECREATED]
                # CHANGED (2026-11-04, benchmark weights): the field names a
                # share and the way, and code computes the figure. The limit
                # of a reason is the limit of the way. It was the limit of the
                # field, a string with the figure. Owner, 2026-11-04: "Just do
                # the one weighted share tool for the agents."
                self.assertEqual(sl.MAX_REASON, field["properties"]["way"]["maxLength"])
                self.assertEqual(["variable", "codes", "way"], field["required"])
                self.assertNotIn(sl.RECREATED, tool["input_schema"]["required"])

    def test_the_card_shows_one_line_for_it(self):
        figure = "4.1% unemployed: Q2 = 1 or Q4 = 1 among the labor force aged 15 and older"
        root = write_record(self, {"outcome": "kept", "cause_kind": sl.NO_FIX,
                                   "reason": "No fix.", "triggers": [GAP],
                                   "found": ["The invented gap."], sl.RECREATED: figure})
        notes = [str(note) for note in review.second_look_lines(root)]
        # (W) One line, after found and before cause.
        self.assertEqual(1, sum(note.startswith("recreated: ") for note in notes))
        self.assertEqual(notes.index("found: The invented gap.") + 1,
                         notes.index("recreated: " + figure))
        # (C) A record with no figure has no such line.
        root = write_record(self, {"outcome": "kept", "cause_kind": sl.NO_FIX,
                                   "reason": "No fix.", "triggers": [GAP]})
        self.assertFalse(any(str(note).startswith("recreated")
                             for note in review.second_look_lines(root)))

    def test_the_prompt_says_where_the_figure_goes(self):
        text = " ".join(sl.LOOK_PROMPT.read_text(encoding="utf-8").split())
        # CHANGED (2026-11-04, benchmark weights): the model names the share
        # in `recreated`, and code computes the figure with the weight. The
        # sentence was "Put the figure that you can recreate in `recreated`
        # of the submit or of the keep".
        self.assertIn("Name the share that you can recreate in `recreated` of the submit "
                      "or of the keep", text)
        self.assertIn("Code computes the figure with the weight, so do not type it.", text)


class TheRepairNoteTests(unittest.TestCase):
    """The repair of an implied answer keeps the note of the implied value
    (SecondLookSession._take_fields and _repair_with_note)."""

    def session(self, draft, cause_kind=sl.IMPLIED_ANSWER):
        """The parts of a session that the two methods read: the slot with
        its transport draft, the fields of the submit and the fill's
        proposal."""
        transport = SimpleNamespace(_draft=draft, _max_patch_operations=128)
        held = SimpleNamespace(
            slots={"lstatus": SimpleNamespace(draft=transport)},
            fields={"lstatus": {"cause_kind": cause_kind, "cause": "The skip implies it"}},
            fill_proposals={"lstatus": lsf.lstatus_proposal("doc")})
        held._repair_with_note = lambda *args: sl.SecondLookSession._repair_with_note(
            held, *args)
        return held

    def take(self, held, patch):
        return sl.SecondLookSession._take_fields(
            held, sl.REPAIR_TOOL, {"variable": "lstatus", "base_revision": 1, "patch": patch})

    def test_a_patch_that_drops_the_note_gets_it_back(self):
        draft = sl.with_implied_note(lsf.lstatus_proposal("doc"),
                                     lsf.lstatus_proposal("doc"), "The skip implies it")
        self.assertEqual(1, len(draft["limitations"]))
        drop = [{"op": "replace", "path": "/limitations", "value": []}]
        held, variable = self.take(self.session(draft), drop)
        # (C) One more step adds the note again.
        self.assertEqual("lstatus", variable)
        self.assertEqual(2, len(held["patch"]))
        self.assertEqual({"op": "add", "path": "/limitations/-"},
                         {key: held["patch"][1][key] for key in ("op", "path")})
        self.assertTrue(held["patch"][1]["value"]["issue"].startswith(
            "Coded from the skip pattern"))
        # (W) A patch that keeps the note gets no second note.
        keep = [{"op": "replace", "path": "/status", "value": "proposed"}]
        held, _variable = self.take(self.session(draft), keep)
        self.assertEqual(keep, held["patch"])
        # (W) Another cause gets no note, and its arguments do not change.
        arguments = {"variable": "lstatus", "base_revision": 1, "patch": drop}
        fake_other = self.session(draft, cause_kind=sl.OTHER_FAULT)
        self.assertIs(arguments, sl.SecondLookSession._take_fields(
            fake_other, sl.REPAIR_TOOL, arguments)[0])
        # (W) A patch that does not apply goes as it is.
        broken = [{"op": "replace", "path": "/no/such/place", "value": 1}]
        held, _variable = self.take(self.session(draft), broken)
        self.assertEqual(broken, held["patch"])


if __name__ == "__main__":
    unittest.main()
