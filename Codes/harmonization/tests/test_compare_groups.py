"""The page of harmonize-compare in five groups (harmonize_compare.py), and
the new source variables in comparison.json and report.md.

Added (2026-10-09, compare groups). Owner, 2026-10-09: "1. Variables that
are the same name ... 2. Variables that changed names ... 3. New and
relevant source variables ... 4. Lost variables and not changed name ...
Are we missing anything?", and "i like that minimalist and colored". The
owner approved the layout ("Yes, as shown"), the list of new source
variables ("List them, agents decide") and their flag ("Yes, as shown").

The tests run in both directions: a variable goes to the group of its most
serious source input, and a quiet input moves no variable. Every survey,
name, label and number here is invented (compare_fixtures.py). The module
runs under a refusing socket.
"""
from __future__ import annotations

import io
import json
import os
import re
import socket
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import compare_fixtures as fx  # noqa: E402
import compare_plan  # noqa: E402
import harmonize_compare as hc  # noqa: E402
import test_compare_translate as translate_tests  # noqa: E402

GOLDEN = HERE / "golden" / "compare-groups-plain.txt"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
RULE = re.compile(r"^-- (?P<number>\d)\. .* (?P<count>\d+) variables?$")
# The glyphs of the styled box and rules, and the separator of the styled
# title, which the plain form writes as dashes.
# CHANGED (2026-10-26, compare layout): the styled bullet "•" (and "∙" of
# the older Windows console) reads as the plain bullet "*", so the styled
# page and the plain page still have the same words. Before, the page had no
# bullet. Owner, 2026-10-26: "use bullet points or whatever".
CHROME = str.maketrans("─═║╔╗╚╝·•∙", "------- **")


def _refuse(*args, **kwargs):
    raise OSError("the network is closed in this test")


def every_group(frame, labels, values):
    """The new year of the golden page: a change for each group.

    Firm_size gets a new code 6 with no label (group 2). Education is
    renamed Edu_level (group 3). Wage and Seeking are gone, and Contract
    holds a new question under its old name (group 5). New_q is a new source
    variable. Person_ID gets missing values and Name_text new label words:
    no block reads either of them."""
    import numpy as np  # noqa: PLC0415

    frame.loc[frame.index[:100], "Firm_size"] = 6.0
    labels["Edu_level"] = labels.pop("Education")
    values["Edu_level"] = values.pop("Education")
    frame = frame.rename(columns={"Education": "Edu_level"})
    frame = frame.drop(columns=["Wage", "Seeking"])
    labels["Contract"] = "Type of the main job"
    values["Contract"] = {1: "Full time", 2: "Part time", 3: "Seasonal"}
    frame["Contract"] = np.where(np.arange(len(frame)) % 3 == 0, 3.0,
                                 frame["Contract"])
    frame["New_q"] = np.where(np.arange(len(frame)) % 4 == 0, 1.0, 2.0)
    labels["New_q"] = "Has a second job"
    values["New_q"] = {1: "Yes", 2: "No"}
    frame.loc[frame.index[:300], "Person_ID"] = np.nan
    labels["Name_text"] = "Full name of the person"
    return frame


def make_every_group(root: Path) -> fx.Pair:
    pair = fx.make_pair(root, every_group, extra_file=True, questionnaires=True)
    harmonized = translate_tests.write_harmonized(pair)
    older = pair.do_file.stat().st_mtime - 3600
    os.utime(harmonized, (older, older))
    return pair


def words(text: str) -> list[str]:
    """The words of a page: no color code, and no chrome of the box and the
    rules."""
    text = ANSI.sub("", text).translate(CHROME)
    return [word for word in text.split() if set(word) - {"-"}]


class _Tty(io.StringIO):
    def isatty(self) -> bool:
        return True


class PageCase(unittest.TestCase):
    """One run of the invented pair with every group, shared by the class."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name).resolve()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        try:
            cls.pair = make_every_group(cls.root)
            cls.lines: list[str] = []
            # CHANGED (2026-10-22, reuse review fix): the original commit of the
            # reuse assessment added "--local" here. The default command now asks
            # for a paid assessment, and these tests check the page of the free
            # comparison, which --local keeps. The assertions did not change.
            # Every test of the classes on PageCase reads this page.
            cls.code = hc.run(["--local", str(cls.pair.reference), str(cls.pair.new)],
                              say=cls.lines.append)
            cls.result = fx.run_compare(cls.pair)
        finally:
            patcher.stop()

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()


class GoldenTests(PageCase):

    def test_the_plain_page_matches_the_golden(self):
        self.assertEqual(0, self.code, self.lines)
        page = "\n".join(self.lines) + "\n"
        self.assertEqual(GOLDEN.read_text(encoding="utf-8"), page)

    def test_the_golden_holds_an_nn_an_sr_and_an_ns_input(self):
        matches = {record.match for record in self.result.comparison.records}
        self.assertTrue({"SS", "SR", "NS", "NN", "DR"} <= matches, matches)
        held = hc.groups(self.result)
        for number in hc.GROUP_ORDER:
            self.assertTrue(held[number], number)

    def test_the_plan_classes_stay_as_they_were(self):
        counts = json.loads((self.pair.reuse / "plan.json").read_text())["counts"]
        self.assertEqual({"reuse": 26, "reuse_renamed": 3, "review": 5,
                          "redo": 4, "built_by_code": 13, "card_by_code": 3,
                          "card_by_agent": 35}, counts)


class OnceTests(PageCase):

    def test_every_agent_variable_is_in_one_group_and_the_counts_add_up(self):
        held = hc.groups(self.result)
        names = [entry["variable"] for number in hc.GROUP_ORDER
                 for entry in held[number]]
        agents = [entry["variable"] for entry in self.result.variables
                  if entry["class"] != "built_by_code"]
        self.assertEqual(len(names), len(set(names)))
        self.assertEqual(sorted(agents), sorted(names))
        counts = {int(match["number"]): int(match["count"]) for match in
                  (RULE.match(line) for line in self.lines) if match}
        self.assertEqual({number: len(held[number]) for number in hc.GROUP_ORDER},
                         counts)
        self.assertEqual(38, sum(counts.values()))

    def test_every_agent_variable_starts_one_row_of_the_page(self):
        start = next(index for index, line in enumerate(self.lines)
                     if line.startswith("-- 1."))
        end = next(index for index, line in enumerate(self.lines)
                   if "Code also builds" in line)
        rows = [line.split()[0] for line in self.lines[start:end]
                if line.startswith(" " * hc.INDENT) and line.strip()
                and not line.startswith(" " * (hc.INDENT + 1))]
        for entry in self.result.variables:
            expected = 0 if entry["class"] == "built_by_code" else 1
            self.assertEqual(expected, rows.count(entry["variable"]),
                             entry["variable"])

    def test_the_variables_that_code_builds_are_one_line(self):
        page = " ".join(line.strip() for line in self.lines)
        built = [entry["variable"] for entry in self.result.variables
                 if entry["class"] == "built_by_code"]
        self.assertIn(f"Code also builds {len(built)} variables in every run: "
                      + ", ".join(built) + ".", page)


class WidthTests(PageCase):

    def test_no_line_passes_99_characters_and_none_is_cut(self):
        for line in self.lines:
            self.assertLessEqual(len(line), 99, line)
            self.assertNotIn("...", line)

    def test_the_styled_page_has_the_same_words_with_no_color_codes(self):
        stream = _Tty()
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                          "GLD_GLYPHS": "unicode"}), \
                mock.patch.object(socket, "socket", _refuse):
            # CHANGED (2026-10-22, reuse review fix): the original commit of the
            # reuse assessment added "--local" here. The default command now asks
            # for a paid assessment, and these tests check the page of the free
            # comparison, which --local keeps. The assertions did not change.
            code = hc.run(["--local", str(self.pair.reference), str(self.pair.new)],
                          stream=stream)
        self.assertEqual(0, code)
        styled = stream.getvalue()
        self.assertIn("\x1b[", styled)
        self.assertEqual(words("\n".join(self.lines)), words(styled))
        for line in ANSI.sub("", styled).split("\n"):
            self.assertLessEqual(len(line), 99, line)
        # The colors of the plan page and the cards.
        self.assertIn("\x1b[36mmale\x1b[0m", styled)
        self.assertIn("\x1b[32mcode card\x1b[0m", styled)
        self.assertIn("\x1b[33mreview\x1b[0m", styled)
        self.assertIn("\x1b[31mredo\x1b[0m", styled)
        self.assertIn("\x1b[33mflag\x1b[0m", styled)
        self.assertIn("\x1b[32mok\x1b[0m", styled)
        self.assertIn("\x1b[32m✓\x1b[0m", styled)
        self.assertIn("\x1b[31m✗\x1b[0m", styled)
        self.assertIn("\x1b[1m1. same source name\x1b[0m", styled)

    def test_the_older_windows_console_gets_its_own_marks(self):
        stream = _Tty()
        with mock.patch.dict(os.environ, {"GLD_PLAIN": "", "GLD_THEME": "",
                                          "GLD_GLYPHS": "cp437"}), \
                mock.patch.object(socket, "socket", _refuse):
            # CHANGED (2026-10-22, reuse review fix): the original commit of the
            # reuse assessment added "--local" here. The default command now asks
            # for a paid assessment, and these tests check the page of the free
            # comparison, which --local keeps. The assertions did not change.
            self.assertEqual(0, hc.run(["--local", str(self.pair.reference),
                                        str(self.pair.new)], stream=stream))
        bare = ANSI.sub("", stream.getvalue())
        self.assertIn("√ no source variable", bare)
        self.assertIn("x left missing", bare)
        self.assertNotIn("✓", bare)

    def test_the_plain_stream_has_no_color_code_and_two_clock_times(self):
        stream = io.StringIO()
        with mock.patch.object(socket, "socket", _refuse):
            # CHANGED (2026-10-22, reuse review fix): the original commit of the
            # reuse assessment added "--local" here. The default command now asks
            # for a paid assessment, and these tests check the page of the free
            # comparison, which --local keeps. The assertions did not change.
            code = hc.run(["--local", str(self.pair.reference), str(self.pair.new)],
                          stream=stream, plain=True)
        self.assertEqual(0, code)
        text = stream.getvalue()
        self.assertNotIn("\x1b", text)
        stamped = [line for line in text.split("\n")
                   if re.match(r"^\d\d:\d\d:\d\d ", line)]
        self.assertEqual(2, len(stamped), stamped)
        self.assertIn("HARMONIZE-COMPARE - XYZ 2030", stamped[0])
        self.assertIn("XYZ 2031 can reuse 29 of the 38", stamped[1])
        # Without the clock time the stream holds the lines of say.
        bare = [re.sub(r"^\d\d:\d\d:\d\d ", "", line) for line in
                text.rstrip("\n").split("\n")]
        self.assertEqual(words("\n".join(self.lines)), words("\n".join(bare)))


class NewSourceTests(PageCase):

    def test_a_new_source_variable_is_listed_with_its_label(self):
        at = self.lines.index("         New source variables in XYZ 2031:")
        self.assertEqual('         New_q             "Has a second job"',
                         self.lines[at + 1])
        self.assertNotIn("New_q", " ".join(self.lines[:at]))

    def test_the_comparison_flags_a_new_source_variable(self):
        comparison = json.loads((self.pair.reuse / "comparison.json").read_text())
        added = [record for record in comparison["records"]
                 if record["match"] == "NN"]
        self.assertEqual([("New_q", "flag")], [(record["new"]["name"],
                                                record["severity"])
                                               for record in added])

    def test_the_report_gives_each_added_variable_with_its_label(self):
        report = (self.pair.reuse / "report.md").read_text()
        self.assertIn('Added (1):\n\n- New_q: "Has a second job"\n\nEach added '
                      "variable is a flag. The agents read it in the find. Code "
                      "pairs it with no GLD variable.\n", report)

    def test_the_plan_pairs_no_new_source_variable(self):
        plan = (self.pair.reuse / "plan.json").read_text()
        self.assertNotIn("New_q", plan)


class QuietTests(unittest.TestCase):
    """A stable pair: every group but 1 and 4 is empty, and nothing is
    flagged."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name).resolve()
        patcher = mock.patch.object(socket, "socket", _refuse)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.pair = fx.make_pair(root)
        self.lines: list[str] = []
        # CHANGED (2026-10-22, reuse review fix): the original commit of the
        # reuse assessment added "--local" here. The default command now asks
        # for a paid assessment, and these tests check the page of the free
        # comparison, which --local keeps. The assertions did not change.
        # Both tests of QuietTests read this page.
        self.assertEqual(0, hc.run(["--local", str(self.pair.reference), str(self.pair.new)],
                                   say=self.lines.append))

    def test_an_empty_group_prints_its_header_and_none(self):
        for number, header in ((2, "source variable"), (3, "name in XYZ 2030"),
                               (5, "source in XYZ 2030 that XYZ 2031")):
            at = next(index for index, line in enumerate(self.lines)
                      if line.startswith(f"-- {number}."))
            self.assertTrue(self.lines[at].endswith(" 0 variables"),
                            self.lines[at])
            self.assertIn(header, self.lines[at + 1])
            self.assertEqual("         none", self.lines[at + 2])
        self.assertIn("         New source variables in XYZ 2031: none. A new "
                      "one shows here with its", self.lines)

    def test_a_stable_pair_has_no_new_source_flag(self):
        comparison = json.loads((self.pair.reuse / "comparison.json").read_text())
        self.assertEqual([], [record["id"] for record in comparison["records"]
                              if record["severity"] == "flag"])
        report = (self.pair.reuse / "report.md").read_text()
        self.assertIn("Added (0): none.", report)
        self.assertNotIn("Each added variable is a flag.", report)


class RefusalTests(unittest.TestCase):

    def test_a_refusal_on_a_stream_is_one_line(self):
        stream = io.StringIO()
        code = hc.run(["only one"], stream=stream, plain=True)
        self.assertEqual(1, code)
        lines = stream.getvalue().rstrip("\n").split("\n")
        self.assertEqual(1, len(lines), lines)
        self.assertIn("FAIL  Give two survey folders", lines[0])


def entry(variable="weight", *, inputs=(), reasons=(), renames=(),
          klass="reuse", source="agent") -> dict:
    """An invented plan entry."""
    return {"variable": variable, "class": klass, "inputs": list(inputs),
            "reasons": list(reasons), "renames": list(renames),
            "card": {"source": source}}


def given(name, match, role="value", changes=()):
    return {"name": name, "match": match, "role": role, "changes": list(changes)}


def why(code, text="An invented reason.", source=""):
    return {"code": code, "input": source, "text": text}


class GroupRuleTests(unittest.TestCase):
    """The group of the most serious source input, in both directions."""

    def test_the_same_source_is_group_1(self):
        self.assertEqual(hc.SAME, hc.group_of(entry(inputs=[given("A", "SS")])))

    def test_a_change_code_of_a_context_input_is_group_2(self):
        # CHANGED (2026-10-09, check round 1): this test asserted group 1
        # and had the name test_a_change_code_of_a_context_input_moves_nothing.
        # Rule 2 counts an input with change codes as changed content, and
        # a sort or group key is an input. The class stays reuse.
        found = entry(inputs=[given("A", "SS"),
                              given("Key", "SS", "context", ["C1", "C4"])])
        self.assertEqual(hc.CHANGED, hc.group_of(found))

    def test_inputs_with_no_change_codes_stay_in_group_1(self):
        found = entry(inputs=[given("A", "SS"), given("Key", "SS", "context")])
        self.assertEqual(hc.SAME, hc.group_of(found))

    def test_a_change_code_or_a_literal_test_is_group_2(self):
        for code in ("C1", "C2", "C3", "C4", "C5", "L1", "L2"):
            found = entry(inputs=[given("A", "SS")], reasons=[why(code)],
                          klass="review")
            self.assertEqual(hc.CHANGED, hc.group_of(found), code)

    def test_a_check_of_the_logic_stays_in_group_1(self):
        for code in ("X2", "X4", "H1", "P1"):
            found = entry(inputs=[given("A", "SS")], reasons=[why(code)],
                          klass="review")
            self.assertEqual(hc.SAME, hc.group_of(found), code)

    def test_a_rename_beats_a_changed_content(self):
        found = entry(inputs=[given("A", "SR"), given("B", "SS", changes=["C1"])],
                      reasons=[why("C1"), why("SR")], klass="review",
                      renames=[{"from": "A", "to": "A2"}])
        self.assertEqual(hc.RENAMED, hc.group_of(found))

    def test_a_lost_input_beats_a_rename_and_a_change(self):
        found = entry(inputs=[given("A", "SR"), given("B", "SS", changes=["C1"]),
                              given("C", "DR", "context")],
                      reasons=[why("DR"), why("C1"), why("SR")], klass="redo")
        self.assertEqual(hc.LOST, hc.group_of(found))

    def test_a_name_that_holds_a_new_question_is_lost(self):
        found = entry(inputs=[given("A", "SS"), given("B", "NS")],
                      reasons=[why("NS")], klass="redo")
        self.assertEqual(hc.LOST, hc.group_of(found))

    def test_no_source_input_is_group_4(self):
        self.assertEqual(hc.NO_SOURCE, hc.group_of(entry()))
        self.assertEqual((True, "no source variable"), hc.coded(entry()))
        self.assertEqual((False, "left missing"),
                         hc.coded(entry(reasons=[why("X3")], klass="review")))
        self.assertEqual((False, "no block"),
                         hc.coded(entry(reasons=[why("X1")], klass="redo")))

    def test_the_next_column_is_the_plan_outcome(self):
        self.assertEqual("code card", hc.next_step(entry(source="code")))
        self.assertEqual("agent", hc.next_step(entry()))
        self.assertEqual("agent", hc.next_step(entry(klass="reuse_renamed")))
        self.assertEqual("review", hc.next_step(entry(klass="review")))
        self.assertEqual("redo", hc.next_step(entry(klass="redo")))

    def test_the_reason_line_leaves_out_the_codes(self):
        # CHANGED (2026-10-26, compare readable page): this assertion was
        # "changed: B26: new codes 7 and 8.". The row has one input, which
        # its source cell already names, so the line leaves the name out, as
        # the approved mockup shows ("changed: the mean moved from 43.69 to
        # 35.48 (SMD 0.405)"). A row with two inputs keeps the name
        # (test_compare_readable_page, the reason line tests).
        found = entry(inputs=[given("B26_Employed", "SS")], klass="review",
                      reasons=[why("X4", "The block reads _v1, a name."),
                               why("C1", "B26: New codes 7 and 8.",
                                   "B26_Employed")])
        self.assertEqual("changed: new codes 7 and 8.",
                         hc.reason_line(found, hc.CHANGED))
        self.assertEqual("check: the block reads _v1, a name.",
                         hc.reason_line(found, hc.SAME))
        self.assertIsNone(hc.reason_line(entry(), hc.SAME))
        self.assertIsNone(hc.reason_line(
            entry(reasons=[why("X3")], klass="review"), hc.NO_SOURCE))


class NameListTests(unittest.TestCase):

    def test_a_run_of_one_stem_shows_as_a_range_of_codes(self):
        names = [f"G3_{number}_Methods_used" for number in range(1, 12)]
        self.assertEqual("G3_1 to G3_11, G3_97, Unemployed",
                         hc.name_list(names + ["G3_97_Methods_used",
                                               "Unemployed"]))

    def test_two_names_of_one_stem_and_names_with_no_stem_show_in_full(self):
        self.assertEqual("A1_5, A1_6, A2, A3, A4, A5",
                         hc.name_list(["A1_5", "A1_6", "A2", "A3", "A5", "A4"],
                                      sort=True))
        self.assertEqual("B26_Employed_at_local_unit",
                         hc.name_list(["B26_Employed_at_local_unit"]))

    def test_the_last_name_of_a_helper_list_follows_and(self):
        self.assertEqual("X_1 to X_3 and Y",
                         hc.name_list(["X_1", "X_2", "X_3", "Y"], last_and=True))


class WrapTests(unittest.TestCase):

    def test_a_long_name_moves_the_next_cell_and_is_not_cut(self):
        name = "Q12_" + "a_very_long_source_variable_name" * 2
        starts = [9, 27, 68]
        lines = hc._row([("weight", "c"), (name, None), ("agent", None)],
                        starts, [16, 39, 31])
        texts = ["".join(piece for piece, _ in line) for line in lines]
        self.assertIn(name, texts[0])
        self.assertTrue(texts[1].endswith("agent"), texts)
        for text in texts:
            self.assertLessEqual(len(text), 99)

    def test_a_word_longer_than_the_line_breaks_at_the_limit(self):
        pieces = hc._wrap("x" * 150, 40, 90)
        self.assertEqual(["x" * 90, "x" * 60], pieces)

    def test_a_stream_that_cannot_write_a_mark_keeps_the_line(self):
        raw = io.BytesIO()
        stream = io.TextIOWrapper(raw, encoding="cp1252", newline="\n")
        screen = hc.plan_page.Screen(stream=stream, plain=True)
        page = hc._Page(screen)
        page.put([("✓ no source variable", None)])
        stream.flush()
        self.assertEqual(b"? no source variable\n", raw.getvalue())


if __name__ == "__main__":
    unittest.main()
