"""The layout of the harmonize-compare page: white space, bullets, a
hanging indent and the colors of theme.py, with the same words.

Added (2026-10-26, compare layout). Owner, 2026-10-26: "I want the outputs
in the screen to have some white space. And, you know, if possible, try to
add some colors so that we can distinguish. Easier for us to distinguish and
use bullet points or whatever. ... and add white space and, you know, dashes
or whatever. You know, just to make distinctions across different points."

The tests run in both directions. The new layout shows: the bullets, the
dashes, the blank lines, the hanging indent and the colors. The old page
stays: the same words in the same order, the rows of a table of one-line
rows together, the plain form with no escape code, and no text cut with
"...". Every survey, name, label, reason and number here is invented
(compare_fixtures.py). No test makes a model call or a network call.
"""
from __future__ import annotations

import dataclasses
import io
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]

import compare_fixtures as fx  # noqa: E402
import harmonize_compare as hc  # noqa: E402
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import test_compare_groups as groups  # noqa: E402
import test_compare_readable_page as readable  # noqa: E402

WORDS_BEFORE = HERE / "golden" / "compare-groups-words.txt"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SGR = re.compile(r"\x1b\[([0-9;]*)m")
STYLED = {"GLD_PLAIN": "", "GLD_THEME": "", "GLD_GLYPHS": "unicode"}
# The codes of theme.COLORS and the reset: cyan, dim, bold, yellow, green,
# red. The page adds no other color.
THEME_CODES = {"36", "2", "1", "33", "32", "31", "0"}
# The glyphs of the styled box and rules, the title separator and the
# styled bullets, as the plain form writes them.
CHROME = str.maketrans("─═║╔╗╚╝·•∙", "------- **")
# The same, line for line: a rule title keeps its "·" in both forms.
LAYOUT = str.maketrans("─═║╔╗╚╝•∙", "-------**")


def _refuse(*args, **kwargs):
    raise OSError("the network is closed in this test")


def layout_words(text: str) -> list[str]:
    """The words of a page with no layout mark: no color code, no bullet
    and no dash at the start of a point. A dash inside a line (the cell
    "-" of group 4) stays."""
    held = []
    for line in ANSI.sub("", text).translate(CHROME).split("\n"):
        tokens = line.split()
        if tokens and tokens[0] in ("*", "-"):
            tokens = tokens[1:]
        held.extend(token for token in tokens
                    if token != "*" and set(token) - {"-"})
    return held


def two_blank(lines: list[str]) -> list[int]:
    return [index for index in range(1, len(lines))
            if not lines[index].strip() and not lines[index - 1].strip()]


def block(lines: list[str], start: str) -> list[str]:
    """The lines from the rule that starts with ``start`` to the next rule."""
    at = next(index for index, line in enumerate(lines) if line.startswith(start))
    end = next((index for index in range(at + 1, len(lines))
                if lines[index].startswith("-- ")), len(lines))
    return lines[at:end]


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


def styled_run(argv: list[str], glyphs: str = "unicode") -> str:
    stream = _Tty()
    with mock.patch.dict(os.environ, dict(STYLED, GLD_GLYPHS=glyphs)):
        code = hc.run(argv, stream=stream)
    assert code == 0, stream.getvalue()
    return stream.getvalue()


class LocalPageCase(unittest.TestCase):
    """The --local page of the invented pair that has every group."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        try:
            cls.pair = groups.make_every_group(Path(cls._tmp.name).resolve())
            cls.argv = ["--local", str(cls.pair.reference), str(cls.pair.new)]
            cls.lines: list[str] = []
            assert hc.run(cls.argv, say=cls.lines.append) == 0, cls.lines
            cls.styled = styled_run(cls.argv)
            cls.result = fx.run_compare(cls.pair)
        finally:
            patcher.stop()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()


class WhiteSpaceTests(LocalPageCase):

    def test_the_answer_lines_are_bullets(self):
        answer = block(self.lines, "-- the answer")[1:]
        answer = answer[:answer.index("")]
        self.assertEqual(2, len(answer), answer)
        for line in answer:
            self.assertTrue(line.startswith(" " * hc.INDENT + "* "), line)

    def test_a_table_of_one_line_rows_stays_together(self):
        for start in ("-- 1.", "-- 3."):
            rows = block(self.lines, start)
            header = next(index for index, line in enumerate(rows)
                          if line.split()[:2] == ["GLD", "variable"])
            body = rows[header:]
            while body and not body[-1].strip():
                body.pop()
            self.assertNotIn("", body, start)
            self.assertGreater(len(body), 2, start)

    def test_a_row_of_more_than_one_line_has_a_blank_line_after_it(self):
        changed = block(self.lines, "-- 2.")
        at = next(index for index, line in enumerate(changed)
                  if line.split()[:1] == ["firmsize_l"])
        self.assertTrue(changed[at + 1].startswith(" " * 27 + "- changed: "), changed)
        self.assertEqual("", changed[at + 2])
        self.assertEqual("firmsize_u", changed[at + 3].split()[0])
        # In group 4 the one-line rows before the first review stay together,
        # and the review row has a blank line before it.
        four = block(self.lines, "-- 4.")
        names = [line.split()[0] if line.strip() else "" for line in four]
        at = names.index("icls_v")
        self.assertEqual(["survey", "ed_mod_age", "minlaborage", ""], names[at - 4:at])

    def test_no_page_has_two_blank_lines_in_a_row(self):
        self.assertEqual([], two_blank(self.lines))
        self.assertEqual([], two_blank(ANSI.sub("", self.styled).split("\n")))

    def test_the_new_source_list_is_its_own_block(self):
        at = self.lines.index("         New source variables in XYZ 2031:")
        self.assertEqual("", self.lines[at - 1])
        self.assertEqual('         New_q             "Has a second job"', self.lines[at + 1])
        self.assertEqual("", self.lines[at + 2])
        self.assertTrue(self.lines[at + 3].strip().startswith("Pairing a new column"))

    def test_the_first_sentence_of_group_1_has_a_blank_line_after_it(self):
        same = block(self.lines, "-- 1.")
        self.assertTrue(same[1].strip().startswith("23 GLD variables read"))
        self.assertEqual("", same[3])
        self.assertIn("GLD variable", same[4])


class PointTests(LocalPageCase):

    def test_the_second_sentence_of_a_flag_is_a_point_under_it(self):
        flags = block(self.lines, "-- check before you run")[1:]
        self.assertEqual("flag  Line 8 of the 2030 do-file reads Old_q, and XYZ 2031 "
                         "has no Old_q.", flags[0])
        self.assertEqual("      - Check the assembly of XYZ 2031.", flags[1])
        self.assertEqual("", flags[2])
        self.assertEqual("flag  XYZ 2031 holds the same questionnaire file as XYZ 2030.",
                         flags[3])
        self.assertEqual("      - It may be an old copy, so the command does not use it "
                         "as evidence.", flags[4])
        # A wrapped point starts under the first letter of its text.
        at = flags.index("      - 1 other source variable is gone and 1 changed, but no "
                         "2030 block reads")
        self.assertEqual("        them.", flags[at + 1])
        self.assertEqual("flag  Reuse copies the 2030 choices, faults included.",
                         [line for line in flags if line.strip()][-1])

    def test_a_flag_keeps_the_words_of_its_one_paragraph(self):
        """The other direction: the points of a flag, joined, are the
        paragraph of before."""
        joined = [" ".join(flag) for flag in hc.check_flags(self.result)]
        self.assertIn("XYZ 2031 holds the same questionnaire file as XYZ 2030. It may "
                      "be an old copy, so the command does not use it as evidence.", joined)
        self.assertIn("The XYZ 2030 harmonized file is older than its do-file. The code "
                      "cards still matched 2,000 of 2,000 rows.", joined)
        self.assertTrue(any(text.endswith(", so their agents write them. The report "
                                          "gives the reasons.") for text in joined), joined)
        self.assertEqual("Reuse copies the 2030 choices, faults included.", joined[-1])

    def test_the_reason_and_the_kept_inputs_are_points_under_their_row(self):
        lost = block(self.lines, "-- 5.")
        at = next(index for index, line in enumerate(lost)
                  if line.split()[:1] == ["lstatus"])
        self.assertEqual(" " * 27 + "- kept: Employed", lost[at + 1])
        self.assertEqual("", lost[at + 2])
        four = block(self.lines, "-- 4.")
        self.assertIn(" " * 27 + "- check: its partner lstatus is redo.", four)

    def test_the_next_step_follows_a_blank_line(self):
        files = block(self.lines, "-- the files")
        self.assertEqual(["-- the files", "ok    Wrote plan.json, comparison.json and "
                          "report.md in",
                          "      XYZ_2031_LFS_V01_M_V01_A_GLD/Work/harmonization/reuse", "",
                          '      Next: harmonization "<XYZ 2031 folder>" builds the 3 code '
                          "cards first."], [files[0].split(" -")[0]] + files[1:])

    def test_no_text_line_starts_at_the_left_edge(self):
        for line in self.lines[2:]:
            if not line.strip() or line.startswith(("-- ", "flag  ", "ok    ")):
                continue
            self.assertTrue(line.startswith(" " * hc.MARK), line)

    def test_no_line_passes_99_characters_and_none_is_cut(self):
        for line in self.lines + ANSI.sub("", self.styled).split("\n"):
            self.assertLessEqual(len(line), 99, line)
            self.assertNotIn("...", line)


class SameWordsTests(LocalPageCase):

    def test_the_page_has_the_words_of_the_page_before_the_layout(self):
        """The golden of 2026-10-26 before this change, read as words with
        no layout mark, holds the same words in the same order."""
        before = layout_words(WORDS_BEFORE.read_text(encoding="utf-8"))
        self.assertEqual(before, layout_words("\n".join(self.lines)))
        self.assertEqual(before, layout_words(self.styled))

    def test_the_styled_page_has_the_layout_of_the_plain_page(self):
        styled = ANSI.sub("", self.styled).translate(LAYOUT).split("\n")
        # The styled title is a box of three lines; the plain title is one.
        self.assertEqual(self.lines[2:], styled[4:-1])
        self.assertEqual("", styled[-1])

    def test_the_plain_stream_has_the_plain_bullet_and_no_escape_code(self):
        stream = io.StringIO()
        with mock.patch.object(socket, "socket", _refuse):
            self.assertEqual(0, hc.run(self.argv, stream=stream, plain=True))
        text = stream.getvalue()
        self.assertNotIn("\x1b", text)
        self.assertNotIn("•", text)
        self.assertRegex(text, r"\n\d\d:\d\d:\d\d \* XYZ 2031 can reuse 29 of the 38")
        self.assertIn("\n         * Code builds 3 cards.", text)


class ColorTests(LocalPageCase):

    def test_the_page_adds_no_new_color(self):
        codes = set()
        for found in SGR.findall(self.styled):
            codes.update(found.split(";"))
        self.assertLessEqual(codes, THEME_CODES)

    def test_each_lead_word_has_the_color_of_its_kind(self):
        self.assertIn("\x1b[36m•\x1b[0m XYZ 2031 can reuse", self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[33mchanged\x1b[0m: new code 6", self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[33mcheck\x1b[0m: its partner", self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[32mkept\x1b[0m: Employed", self.styled)
        self.assertIn("\x1b[36mNext\x1b[0m: harmonization", self.styled)
        self.assertIn("\x1b[2mXYZ_2031_LFS_V01_M_V01_A_GLD/Work/harmonization/reuse\x1b[0m",
                      self.styled)
        self.assertIn("\x1b[36mNew source variables in XYZ 2031:\x1b[0m", self.styled)
        self.assertIn("\x1b[1mNew_q\x1b[0m", self.styled)
        # The approved colors of the page stay.
        self.assertIn("\x1b[36mmale\x1b[0m", self.styled)
        self.assertIn("\x1b[32mcode card\x1b[0m", self.styled)
        self.assertIn("\x1b[33mflag\x1b[0m", self.styled)
        self.assertIn("\x1b[32mok\x1b[0m", self.styled)

    def test_no_whole_paragraph_is_colored(self):
        """A note and a reason keep the color of plain text after the lead
        word."""
        for line in self.styled.split("\n"):
            bare = ANSI.sub("", line).strip()
            if bare.startswith(("Pairing a new column", "23 GLD variables")):
                self.assertNotIn("\x1b[", line)

    def test_the_older_windows_console_gets_its_bullet(self):
        with mock.patch.object(socket, "socket", _refuse):
            text = styled_run(self.argv, "cp437")
        self.assertIn("\x1b[36m∙\x1b[0m XYZ 2031 can reuse", text)
        self.assertNotIn("•", text)


def shared_two(frame, labels, values):
    """Age is ten years younger and Region moves: two shared changes."""
    frame = readable.younger(frame, labels, values)
    frame.loc[frame.index[:400], "Region"] = 1.0
    return frame


class SharedBlockTests(unittest.TestCase):
    """The block "shared input changed" with two columns."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        try:
            text = readable.HELPER_DO.replace("\tgen whours = Hours\n",
                                              "\tsort Region\n\tgen whours = Hours\n")
            pair = fx.make_pair(Path(cls._tmp.name).resolve(), shared_two, do_text=text)
            argv = ["--local", str(pair.reference), str(pair.new)]
            cls.lines: list[str] = []
            assert hc.run(argv, say=cls.lines.append) == 0, cls.lines
            cls.styled = styled_run(argv)
        finally:
            patcher.stop()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_each_column_has_its_change_as_a_bullet_and_the_helpers_under_it(self):
        shared = block(self.lines, "-- shared input changed")[1:]
        while shared and not shared[-1].strip():
            shared.pop()
        self.assertRegex(shared[0], r"^ {9}Age \(age\) +\* the mean moved from ")
        self.assertTrue(shared[1].startswith(" " * 29 + "- "), shared)
        self.assertTrue(shared[2].startswith(" " * 31), shared)
        at = shared.index("")
        # "Region (subnatid1)" is longer than its column, so the name takes
        # its own line, and the bullet starts the next line.
        self.assertEqual("         Region (subnatid1)", shared[at + 1])
        self.assertTrue(shared[at + 2].startswith(" " * 27 + "* the "), shared)
        region = shared[at + 2:]
        self.assertTrue(any(line.startswith(" " * 29 + "- whours uses it only")
                            for line in region), region)
        self.assertIn("- whours uses it only as a helper (a universe, such as an age "
                      "limit, or a key).", " ".join(line.strip() for line in region))
        for line in region[1:]:
            self.assertTrue(line.startswith(" " * 29), line)
        self.assertEqual(1, shared.count(""))

    def test_the_name_is_bold_its_main_users_dim_and_the_helpers_dim(self):
        self.assertIn("\x1b[1mAge\x1b[0m\x1b[2m (age)\x1b[0m", self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[2mwhours uses it only as a helper",
                      self.styled)
        self.assertEqual([], two_blank(self.lines))


def invented_assessment(result) -> dict:
    """An invented assessment of the pair with every group. Every name,
    label and reason here is invented."""
    routes = {"educat7": "reuse_renamed", "lstatus": "fill", "school": "find_fill",
              "contract": "unresolved", "survey": "unavailable"}
    rows = []
    for entry in result.variables:
        if entry["class"] == "built_by_code":
            continue
        route = routes.get(entry["variable"], "reuse")
        alignments = [{"reference": {"dataset": "person_2030.dta", "variable": item["name"]},
                       "target": [{"dataset": "person_2031.dta", "variable": item["name"]}]}
                      for item in (entry.get("inputs") or [])[:3]]
        rows.append({"variable": entry["variable"], "route": route,
                     "source_alignments": alignments})
    return {
        "recommendation": ("Reuse most of the 2030 construction. Check the share of 0.405 "
                           "in lstatus, e.g. the code of Seeking, before you approve it."),
        "variables": rows,
        "shared_setup": [
            {"kind": "assembly", "description": "The 2031 file has no Wage column, so the "
                                                "merge of line 8 reads nothing for it."},
            {"kind": "weights", "description": "Weight keeps its scale."}],
        "new_source_review": [
            {"source": {"dataset": "person_2031.dta", "variable": "Birth_year"},
             "disposition": "no_action", "affected_variables": [],
             "reason": "age comes from Age.", "evidence": []},
            {"source": {"dataset": "person_2031.dta", "variable": "New_q"},
             "disposition": "new_opportunity", "affected_variables": ["school"],
             "reason": "It asks about school.", "evidence": []},
            {"source": {"dataset": "person_2031.dta", "variable": "Firm_type"},
             "disposition": "unresolved", "affected_variables": [],
             "label": "Type of the firm", "reason": "The page is not in the folder.",
             "evidence": [{"kind": "questionnaire", "ref": "target-q1", "page": 9}]}],
    }


class AssessmentPageTests(unittest.TestCase):
    """show_assessment with an invented assessment, plain and styled."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        try:
            pair = groups.make_every_group(Path(cls._tmp.name).resolve())
            result = fx.run_compare(pair)
        finally:
            patcher.stop()
        assessment = invented_assessment(result)
        # A short container and folder, so the closing lines are one line
        # each on every machine.
        result.new = dataclasses.replace(result.new, container=Path("XYZ_2031_LFS"))
        folder = Path("XYZ/reuse")
        cls.lines: list[str] = []
        hc.show_assessment(plan_page.Screen(say=cls.lines.append), result, assessment, folder)
        stream = _Tty()
        with mock.patch.dict(os.environ, STYLED):
            hc.show_assessment(plan_page.Screen(stream=stream), result, assessment, folder)
        cls.styled = stream.getvalue()
        cls.container = str(result.new.container)
        cls.result, cls.assessment = result, assessment

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_each_sentence_of_the_recommendation_is_a_bullet(self):
        part = block(self.lines, "-- the recommendation")[1:]
        self.assertEqual("         * Reuse most of the 2030 construction.", part[0])
        self.assertEqual("", part[1])
        self.assertTrue(part[2].startswith("         * Check the share of 0.405 in lstatus, "
                                           "e.g. the code of Seeking,"), part)
        self.assertTrue(part[3].startswith("           "), part)
        self.assertEqual("", part[4])
        self.assertTrue(part[5].startswith("         This is a reuse recommendation."), part)

    def test_a_note_follows_a_blank_line(self):
        at = next(index for index, line in enumerate(self.lines)
                  if line.strip().startswith("Full source names, reasons"))
        self.assertEqual("", self.lines[at - 1])
        self.assertTrue(self.lines[at - 2].split()[0] == "survey", self.lines[at - 2])

    def test_each_shared_setup_finding_is_a_bullet(self):
        part = block(self.lines, "-- shared setup and assembly")[1:]
        self.assertEqual("         * assembly: The 2031 file has no Wage column, so the "
                         "merge of line 8", part[0])
        self.assertEqual("           reads nothing for it.", part[1])
        self.assertEqual("", part[2])
        self.assertEqual("         * weights: Weight keeps its scale.", part[3])
        self.assertIn("\x1b[36m•\x1b[0m \x1b[36massembly\x1b[0m: The 2031 file", self.styled)

    def test_the_new_columns_show_the_flag_the_dash_and_a_blank_line(self):
        part = block(self.lines, "-- new source columns")[1:]
        self.assertEqual("         New source variables in XYZ 2031 (reviewed by the agent)",
                         part[0])
        self.assertEqual("New_q", part[1].split()[0])
        self.assertEqual(" " * 27 + "⚑ new opportunity: may code school, which XYZ 2030 "
                         "left missing", part[2])
        self.assertEqual("", part[3])
        self.assertEqual(["Firm_type", '"Type', "of", "the", "firm\"", "(document,",
                          "page", "9)"], part[4].split())
        self.assertEqual(" " * 27 + "- unresolved: The page is not in the folder.", part[5])
        self.assertEqual("", part[6])
        self.assertEqual(" " * 27 + "- no GLD use: age comes from Age.", part[8])
        self.assertIn("\x1b[33m⚑\x1b[0m \x1b[33mnew opportunity\x1b[0m: may code school",
                      self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[36mno GLD use\x1b[0m: age comes", self.styled)
        self.assertIn("\x1b[2m-\x1b[0m \x1b[33munresolved\x1b[0m: The page", self.styled)
        self.assertIn('"Type of the firm"\x1b[2m (document, page 9)\x1b[0m', self.styled)
        self.assertIn("\x1b[1mFirm_type\x1b[0m", self.styled)

    def test_the_closing_lines_have_white_space_and_the_key_line_its_spaces(self):
        part = block(self.lines, "-- review one variable at a time")[1:]
        # CHANGED (2026-10-28, compare keys): the key line holds "[m] set to
        # missing" after [k], as the card screen does. It was "[a] approve
        # [s] ask agent   [k] skip   [c] show code".
        self.assertEqual(["         Each card shows the approach, source mapping, changes "
                          "and current-year",
                          "         results. Approve accepts the mapping and result together.",
                          "",
                          "         [a] approve   [s] ask agent   [k] skip   "
                          "[m] set to missing   [c] show code",
                          "",
                          f'         Next: harmonization "{self.container}"'], part[:6])
        # Two one-line closing lines stay together.
        self.assertEqual(["         Assessment and reuse plan saved in XYZ/reuse."], part[6:])
        self.assertIn("\x1b[36m[a]\x1b[0m approve   \x1b[36m[s]\x1b[0m ask agent", self.styled)
        self.assertIn("\x1b[36m[k]\x1b[0m skip   \x1b[36m[m]\x1b[0m set to missing   "
                      "\x1b[36m[c]\x1b[0m show code", self.styled)
        self.assertIn("\x1b[36mNext\x1b[0m: harmonization", self.styled)
        self.assertIn("\x1b[2mXYZ/reuse\x1b[0m.", self.styled)

    def test_the_keys_are_the_keys_of_the_card_in_its_order(self):
        """Added (2026-10-28, compare keys). The keys of the page come in the
        order of the card screen (proposal_review._key_row), and [m] has the
        words of the card."""
        page_keys = re.findall(r"\[(\w)\]", next(
            line for line in self.lines if line.strip().startswith("[a] approve")))
        card = review._key_row(plan_page.Screen(say=lambda _line: None,
                                                plain=True), approvable=True)
        self.assertEqual(re.findall(r"\[(\w)\]", card), page_keys)
        self.assertIn("[m] set to missing", card)
        self.assertIn("[m] set to missing", "\n".join(self.lines))

    def path_page(self, folder: str) -> list[str]:
        lines: list[str] = []
        page = hc._Page(plan_page.Screen(say=lines.append))
        page.lines(hc._path_lines(page, "Assessment and reuse plan saved in", folder))
        return lines

    def test_a_path_longer_than_the_line_stays_whole_on_its_own_line(self):
        """Added (2026-10-28, whole path). A path longer than the line is one
        piece on its own line. Before, it broke inside a word. The folder
        names are invented."""
        folder = "/" + "a_long_folder_name/" * 6 + "Work/harmonization-compare/reuse"
        self.assertGreater(len(folder) + hc.INDENT, hc.LINE_LIMIT)
        self.assertEqual(["         Assessment and reuse plan saved in",
                          "         " + folder + "."], self.path_page(folder))
        spaced = "C:/Users/someone/OneDrive - Invented Org/" + "folder/" * 8 + "reuse"
        self.assertEqual(["         Assessment and reuse plan saved in",
                          "         " + spaced + "."], self.path_page(spaced))

    def test_a_short_path_stays_on_the_line_of_its_words(self):
        # The other direction: a path that fits keeps the one line of before.
        self.assertEqual(["         Assessment and reuse plan saved in XYZ/reuse."],
                         self.path_page("XYZ/reuse"))
        mid = "/" + "folder/" * 4 + "reuse"
        self.assertEqual(["         Assessment and reuse plan saved in " + mid + "."],
                         self.path_page(mid))

    def next_lines(self, container: str, *, styled: bool = False) -> list[str]:
        """The closing lines of show_assessment from the line "Next", for an
        invented container."""
        result = dataclasses.replace(self.result)
        result.new = dataclasses.replace(self.result.new, container=Path(container))
        if styled:
            stream = _Tty()
            with mock.patch.dict(os.environ, STYLED):
                hc.show_assessment(plan_page.Screen(stream=stream), result,
                                   self.assessment, Path("XYZ/reuse"))
            lines = stream.getvalue().split("\n")
        else:
            lines = []
            hc.show_assessment(plan_page.Screen(say=lines.append), result,
                               self.assessment, Path("XYZ/reuse"))
        at = next(index for index, line in enumerate(lines)
                  if "Next" in line and "harmonization" in line)
        return lines[at:]

    def test_a_long_container_stays_whole_on_its_own_line(self):
        """Added (2026-10-28, the next line). The line 'Next: harmonization
        "<container>"' folds as the saved line does: a container that does
        not fit goes whole on its own line, in its quotes. Before, the line
        broke a long path inside a word. The folder names are invented."""
        for container in ("/" + "a_long_folder_name/" * 6 + "XYZ_2031_LFS",
                          "C:/Users/someone/OneDrive - Invented Org/"
                          + "folder/" * 8 + "XYZ_2031_LFS"):
            with self.subTest(container=container):
                self.assertGreater(len(container) + hc.INDENT, hc.LINE_LIMIT)
                self.assertEqual(["         Next: harmonization",
                                  f'         "{container}"', "",
                                  "         Assessment and reuse plan saved in "
                                  "XYZ/reuse."], self.next_lines(container))
        styled = self.next_lines("/" + "a_long_folder_name/" * 6 + "XYZ_2031_LFS",
                                 styled=True)
        self.assertEqual("         \x1b[36mNext\x1b[0m: harmonization", styled[0])
        self.assertEqual(f'         "/{"a_long_folder_name/" * 6}XYZ_2031_LFS"',
                         styled[1])

    def test_a_container_that_fits_stays_on_the_line_of_its_words(self):
        # The other direction: a container that fits keeps the one line.
        mid = "/" + "folder/" * 4 + "XYZ_2031_LFS"
        self.assertEqual([f'         Next: harmonization "{mid}"',
                          "         Assessment and reuse plan saved in XYZ/reuse."],
                         self.next_lines(mid))

    def test_a_long_folder_wraps_under_its_line_with_a_blank_line_before_it(self):
        lines: list[str] = []
        page = hc._Page(plan_page.Screen(say=lines.append))
        page.items([page.text_lines(hc._tagged('Next: harmonization "XYZ_2031_LFS"'),
                                    hc.INDENT),
                    page.text_lines([("Assessment and reuse plan saved in ", None),
                                     ("/" + "folder/" * 8 + "reuse", "dim"), (".", None)],
                                    hc.INDENT)])
        self.assertEqual(['         Next: harmonization "XYZ_2031_LFS"', "",
                          "         Assessment and reuse plan saved in",
                          "         /" + "folder/" * 8 + "reuse."], lines)

    def test_the_plain_and_the_styled_page_have_one_layout(self):
        styled = ANSI.sub("", self.styled).translate(LAYOUT).split("\n")
        self.assertEqual(self.lines[2:], styled[4:-1])
        self.assertEqual([], two_blank(self.lines))
        codes = set()
        for found in SGR.findall(self.styled):
            codes.update(found.split(";"))
        self.assertLessEqual(codes, THEME_CODES)
        for line in self.lines:
            self.assertLessEqual(len(line), 99, line)
            self.assertNotIn("...", line)

    def test_the_route_tables_keep_their_rows_together(self):
        part = block(self.lines, "-- Reuse unchanged")[1:]
        while part and not part[-1].strip():
            part.pop()
        self.assertNotIn("", part)
        self.assertIn("GLD variable", part[0])
        self.assertIn("\x1b[36mweight\x1b[0m", self.styled)
        self.assertIn("\x1b[32mFill only\x1b[0m", self.styled)


class PieceTests(unittest.TestCase):
    """The pieces of the layout, with invented texts."""

    def page(self):
        lines: list[str] = []
        return hc._Page(plan_page.Screen(say=lines.append)), lines

    def test_a_wrapped_bullet_starts_under_the_first_letter_of_its_text(self):
        page, lines = self.page()
        page.lines(page.point_lines([("word " * 40, None)], hc.INDENT))
        self.assertGreater(len(lines), 2)
        self.assertTrue(lines[0].startswith(" " * hc.INDENT + "* word"))
        for line in lines[1:]:
            self.assertTrue(line.startswith(" " * (hc.INDENT + 2) + "word"), line)
            self.assertLessEqual(len(line), hc.PROSE)

    def test_a_word_longer_than_the_line_breaks_and_is_not_cut(self):
        page, lines = self.page()
        word = "Q" * 150
        page.lines(page.sub_lines([("check: " + word, None)], 27))
        self.assertEqual(word, "".join(line.strip() for line in lines)[len("- check:"):])
        for line in lines:
            self.assertLessEqual(len(line), 99)
            self.assertNotIn("...", line)

    def test_two_blank_lines_print_as_one(self):
        page, lines = self.page()
        page.prose("one")
        page.blank()
        page.blank()
        page.prose("two")
        self.assertEqual(["         one", "", "         two"], lines)

    def test_the_wrap_of_colored_text_is_the_wrap_of_the_plain_text(self):
        text = ("the share of code 1 moved from 29.68% to 34.99% and 2 moved from "
                "70.32% to 65.01% in A2_Long_name_of_a_question ") * 3
        segments = [(text[:20], "y"), (text[20:90], None), (text[90:], "dim")]
        held = hc._wrap_segments(segments, 50, 70)
        self.assertEqual(hc._wrap(text, 50, 70),
                         ["".join(piece for piece, _ in line) for line in held])
        self.assertEqual("y", held[0][0][1])

    def test_a_long_name_takes_its_own_line_before_its_bullet(self):
        page, _ = self.page()
        point = page.point_lines([("the mean moved.", None)], 27)
        short = hc._beside(page, [("A5", "b")], 27, point)
        self.assertEqual(1, len(short))
        self.assertEqual(" " * 9 + "A5" + " " * 16 + "* the mean moved.",
                         "".join(piece for piece, _ in short[0]))
        long = hc._beside(page, [("G10_Availability_to_start_working", "b")], 27, point)
        self.assertEqual(["         G10_Availability_to_start_working",
                          " " * 27 + "* the mean moved."],
                         ["".join(piece for piece, _ in line) for line in long])

    def test_the_sentences_split_only_before_a_capital_letter(self):
        self.assertEqual(["Reuse it.", "Check A2 (SMD 0.405) now!", "Then stop?"],
                         hc._sentences("Reuse it.  Check A2 (SMD 0.405) now! Then stop?"))
        self.assertEqual(["Use e.g. the code 1.5 here, and 2. then 3."],
                         hc._sentences("Use e.g. the code 1.5 here, and 2. then 3."))
        self.assertEqual([], hc._sentences("  "))

    def test_an_unknown_lead_word_gets_no_color(self):
        self.assertEqual([("changed", "y"), (": new code 6.", None)],
                         hc._tagged("changed: new code 6."))
        self.assertEqual([("helpers Age: none", None)], hc._tagged("helpers Age: none"))
        self.assertEqual([('"Has a job"', None), (" (label review)", "dim")],
                         hc._label_segments('"Has a job" (label review)'))
        self.assertEqual([("no label", None)], hc._label_segments("no label"))


if __name__ == "__main__":
    unittest.main()
