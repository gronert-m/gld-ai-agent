"""describe_dataset and value_shapes send no data value; preview_rows is gone.

The owner's rule (2026-09-18): the model may see the shape of the data, never
a value of it. These tests plant text and number markers in a .dta and a
.sav and prove that no marker, no digit run and no letter run of the data
reaches any answer of the two tools. They also prove that the two tools
still say what the data looks like: names, types, labels, value labels,
shapes and counts. And they prove that preview_rows is in no tool list, no
prompt, no consent text and no README, and that a call by that name gets a
plain answer.

Every value below is made up for the test.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
CODES = HERE.parents[2]
REPO = HERE.parents[3]
for folder in (READINESS, CODES / "assembly", REPO / "wba"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import code_change  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402

# The planted markers. Each one is a value that must never leave the tool.
TEXT_MARKERS = ("Zorblaxq", "QUETZVARN", "Vexlorp Drumwick",
                "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a",
                "Kr\u00e4hwinkel", "\u00c3\u00a9pluvq", "  Mbozrat  ")
ID_MARKERS = ("0087654321", "0087654322", "0087654323")
NUMBER_MARKERS = (8675309142.0, 314159.2653, -271828.0, 4471.75)
LABELS = {1: "Male", 2: "Female"}


def _runs(texts, pattern: str, shortest: int) -> set[str]:
    found = set()
    for text in texts:
        for run in re.findall(pattern, text):
            if len(run) >= shortest:
                found.add(run)
    return found


def data_runs() -> tuple[set[str], set[str]]:
    """The digit runs and the letter runs of every planted value."""
    texts = [*TEXT_MARKERS, *ID_MARKERS]
    for number in NUMBER_MARKERS:
        texts += [repr(number), str(int(number)) if number.is_integer() else ""]
    digits = _runs(texts, r"\d+", 4)
    letters = _runs(texts, r"[^\W\d_]+", 4)
    return digits, letters


def frame():
    """30 rows: the markers repeat so that common shapes show, and some
    values are rare so that the pooling rule has work to do."""
    import numpy as np
    import pandas as pd

    rows = 30
    names = ([TEXT_MARKERS[0]] * 8 + [TEXT_MARKERS[1]] * 6 + [TEXT_MARKERS[2]] * 6
             + [TEXT_MARKERS[3]] * 5 + [TEXT_MARKERS[4]] * 2
             + [TEXT_MARKERS[5]] * 2 + [TEXT_MARKERS[6]])
    ids = [ID_MARKERS[i % 3] for i in range(rows)]
    amounts = ([NUMBER_MARKERS[0]] * 10 + [NUMBER_MARKERS[1]] * 9
               + [NUMBER_MARKERS[2]] * 6 + [NUMBER_MARKERS[3]] * 2
               + [np.nan] * 3)
    sex = [1.0, 2.0] * 15
    return pd.DataFrame({"hhid": ids, "respname": names, "amount": amounts,
                         "sex": sex})


def write_dta(path: Path) -> None:
    import pyreadstat

    data = frame()
    amounts = data["amount"].astype(object)
    # Stata's extended missing codes .a and .b, planted on two rows.
    amounts.iloc[27] = "a"
    amounts.iloc[28] = "b"
    data["amount"] = amounts
    pyreadstat.write_dta(
        data, str(path), file_label="Planted household roster",
        column_labels={"hhid": "Household ID", "respname": "Respondent name",
                       "amount": "Amount received", "sex": "Sex of member"},
        variable_value_labels={"sex": LABELS},
        missing_user_values={"amount": ["a", "b"]})


def write_sav(path: Path) -> None:
    import pyreadstat

    pyreadstat.write_sav(
        frame(), str(path),
        column_labels={"hhid": "Household ID", "respname": "Respondent name",
                       "amount": "Amount received", "sex": "Sex of member"},
        variable_value_labels={"sex": LABELS})


class _Planted(unittest.TestCase):
    """A survey folder with the planted .dta and .sav."""

    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls._tmp.name) / "TST_2020_LFS_V01_M"
        stata = cls.root / "Data" / "Stata"
        stata.mkdir(parents=True)
        write_dta(stata / "planted.dta")
        write_sav(stata / "planted.sav")
        cls.tools = survey_tools.SurveyTools(cls.root)
        cls.answers = {}
        for name in ("planted.dta", "planted.sav"):
            rel = f"Data/Stata/{name}"
            cls.answers[f"describe {name}"] = cls.tools.describe_dataset(rel)
            cls.answers[f"shapes {name}"] = cls.tools.value_shapes(
                rel, columns=["hhid", "respname", "amount", "sex"])
            for column in ("hhid", "respname", "amount", "sex"):
                cls.answers[f"shapes {name} {column}"] = \
                    cls.tools.value_shapes(rel, column)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()


class TestNoDataValueLeaves(_Planted):

    def test_no_marker_reaches_any_answer(self):
        for where, answer in self.answers.items():
            for marker in (*TEXT_MARKERS, *ID_MARKERS):
                with self.subTest(where=where, marker=marker):
                    self.assertNotIn(marker.strip(), answer)
            for number in NUMBER_MARKERS:
                with self.subTest(where=where, number=number):
                    self.assertNotIn(repr(number), answer)

    def test_no_digit_run_and_no_letter_run_of_the_data(self):
        digits, letters = data_runs()
        self.assertIn("8675309142", digits)
        self.assertIn("Zorblaxq", letters)
        for where, answer in self.answers.items():
            for run in sorted(digits | letters):
                with self.subTest(where=where, run=run):
                    self.assertNotIn(run, answer)

    def test_no_letter_or_digit_outside_ascii_reaches_any_answer(self):
        planted = {ch for text in TEXT_MARKERS for ch in text
                   if not ch.isascii() and (ch.isalnum()
                                            or ch.isalpha() or ch.isdigit())}
        self.assertIn("\u00e4", planted)
        self.assertIn("\u0e2a", planted)
        for where, answer in self.answers.items():
            for ch in sorted(planted):
                with self.subTest(where=where, character=hex(ord(ch))):
                    self.assertNotIn(ch, answer)

    def test_no_shape_line_holds_a_letter_or_digit_of_the_data(self):
        for where, answer in self.answers.items():
            if not where.startswith("shapes"):
                continue
            for line in answer.splitlines():
                shape = re.match(r"\s+'(.*)'  \d", line)
                if shape:
                    with self.subTest(where=where, line=line):
                        # A shape is A, 9, a run count in braces, a cut
                        # mark, or a character that is not a letter or a
                        # digit.
                        text = re.sub(r"\{\d+\}", "", shape.group(1))
                        self.assertEqual("", re.sub(r"[A9+]|[^\w]", "", text))

    def test_a_symbol_that_stands_for_a_letter_or_a_digit_is_masked(self):
        # A circled letter, a trade mark sign, a squared "kg", a negative
        # squared letter and a regional letter are symbols to Unicode, but
        # each shows a letter of the data.
        for symbol in ("\u24d0", "\u249c", "\u2122", "\u338f",
                       "\U0001f170", "\U0001f1e6"):
            self.assertEqual("A", survey_tools.value_shape(symbol),
                             hex(ord(symbol)))
        self.assertEqual("9", survey_tools.value_shape("\u2460"))
        # No character of any script leaves as a letter or a digit, or as
        # a symbol whose compatibility form holds one.
        import unicodedata

        survivors = []
        for point in range(0x80, sys.maxunicode + 1):
            if 0xD800 <= point <= 0xDFFF:
                continue
            for ch in survey_tools.value_shape(chr(point)):
                if ch in "A9{}+":
                    continue
                folded = unicodedata.normalize("NFKC", ch)
                if ch.isalnum() or any(c.isalnum() for c in folded):
                    survivors.append(hex(point))
                    break
        self.assertEqual([], survivors)

    def test_a_plain_symbol_keeps_its_shape(self):
        # The other direction: punctuation and plain symbols still show.
        self.assertEqual("9{4}-99-99", survey_tools.value_shape("2024-01-15"))
        self.assertEqual("99\u00b0 9% \u20ac99 #9 \u2014",
                         survey_tools.value_shape(
                             "37\u00b0 5% \u20ac12 #4 \u2014"))
        self.assertEqual("AAA", survey_tools.value_shape("Kr\u00e4"))

    def test_the_tool_descriptions_say_they_send_no_value(self):
        schemas = {s["name"]: s for s in survey_tools.tool_schemas()}
        for name in ("describe_dataset", "value_shapes"):
            self.assertIn("sends no data value", schemas[name]["description"])


class TestWhatTheToolsDoSay(_Planted):

    def test_describe_gives_names_types_labels_and_value_labels(self):
        for name in ("planted.dta", "planted.sav"):
            answer = self.answers[f"describe {name}"]
            with self.subTest(file=name):
                self.assertIn("rows: 30 (from the file header)", answer)
                self.assertIn("columns: 4", answer)
                for text in ("hhid", "respname", "amount", "sex",
                             "Household ID", "Respondent name",
                             "Amount received", "Sex of member",
                             "1 = Male; 2 = Female"):
                    self.assertIn(text, answer)
        stata = self.answers["describe planted.dta"]
        self.assertIn("Planted household roster", stata)
        self.assertRegex(stata, r"hhid\s+str10\s")
        self.assertRegex(stata, r"amount\s+double\s")
        spss = self.answers["describe planted.sav"]
        self.assertRegex(spss, r"hhid\s+text\s+A10\s")
        self.assertRegex(spss, r"sex\s+number\s+F\d")

    def test_value_shapes_gives_shapes_and_counts(self):
        answer = self.answers["shapes planted.dta"]
        # hhid: ten-digit IDs with a leading zero, three shapes of one.
        self.assertIn("'9{10}'  30  (100.0%)", answer)
        self.assertIn("digit-only with a leading zero 30", answer)
        # respname: letters of three scripts, spaces, a broken character.
        self.assertIn("'A{8}'  8", answer)
        self.assertIn("'A{9}'  6", answer)
        self.assertIn("'A{7} A{8}'  6", answer)
        self.assertIn("non-ASCII 9", answer)
        self.assertIn("broken characters 2", answer)
        self.assertIn("leading or trailing spaces 1", answer)
        self.assertIn("text length of the non-blank values: shortest 7", answer)
        # amount: numbers, with Stata's extended missing codes counted.
        self.assertIn("Stata extended missing .a 1, .b 1", answer)
        self.assertIn("missing 1", answer)
        self.assertIn("negative 6", answer)
        self.assertIn("'9{10}'  10", answer)
        self.assertIn("storage double", answer)
        self.assertIn("value-label set", answer)

    def test_a_shape_seen_in_fewer_than_five_rows_is_pooled(self):
        answer = self.answers["shapes planted.dta respname"]
        # Kr\u00e4hwinkel (2 rows), the broken value (2 rows) and the
        # padded value (1 row) each have fewer than five rows.
        self.assertIn("other shapes: 5 rows in 3 shapes, each seen in fewer "
                      "than 5 rows", answer)
        self.assertNotIn("'A{10}'", answer)
        self.assertNotIn("'  A{7}  '", answer)
        amount = self.answers["shapes planted.dta amount"]
        # 4471.75 has two rows: its shape and its width are pooled.
        self.assertNotIn("'9{4}.99'", amount)
        self.assertIn("other widths 2 rows", amount)
        self.assertIn("other shapes: 2 rows in 1 shape", amount)
        # Five rows is enough to be shown. The Thai value has five rows and
        # seven letters; its three vowel signs belong to the letters.
        self.assertIn("'A{7}'  5", self.answers["shapes planted.dta respname"])

    def test_the_spss_file_reads_the_same_way(self):
        answer = self.answers["shapes planted.sav"]
        self.assertIn("'9{10}'  30  (100.0%)", answer)
        self.assertIn("storage A10", answer)
        self.assertIn("SPSS user-missing codes", answer)

    def test_the_caps_and_the_refusals(self):
        rel = "Data/Stata/planted.dta"
        many = [f"c{i}" for i in range(11)]
        self.assertIn("at most 10 columns", self.tools.value_shapes(rel, columns=many))
        self.assertIn("give a column", self.tools.value_shapes(rel))
        answer = self.tools.value_shapes(rel, "nope")
        self.assertIn("no column 'nope'", answer)
        self.assertIn("hhid", answer)
        for tool in (self.tools.describe_dataset,
                     lambda p: self.tools.value_shapes(p, "hhid")):
            with self.assertRaises(PermissionError):
                tool("../outside.dta")

    def test_describe_says_what_was_cut(self):
        import pandas as pd
        import pyreadstat

        wide = pd.DataFrame({f"v{i}": [1.0] for i in range(310)})
        # One set with 45 codes, 64 more sets with one code each.
        labels = {f"v{i}": ({code: f"c{code}" for code in range(45)}
                            if i == 0 else {1: "one"}) for i in range(65)}
        path = self.root / "Data" / "Stata" / "wide.dta"
        pyreadstat.write_dta(wide, str(path), variable_value_labels=labels)
        answer = self.tools.describe_dataset("Data/Stata/wide.dta")
        self.assertIn("columns: 310", answer)
        self.assertIn("[10 more variables not shown]", answer)
        self.assertIn("value labels (code = text), 65 set(s):", answer)
        self.assertIn("[5 more value-label sets not shown]", answer)
        self.assertIn("[5 more codes not shown]", answer)

    def test_a_text_file_header_that_holds_data_is_not_shown(self):
        path = self.root / "Data" / "Stata" / "noheader.csv"
        path.write_text("0087654399,Zorblaxq,4471\n0087654398,Vexlorp,12\n")
        answer = self.tools.describe_dataset("Data/Stata/noheader.csv")
        self.assertIn("may be a data row", answer)
        for text in ("0087654399", "Zorblaxq", "4471"):
            self.assertNotIn(text, answer)
        # A wrong column name must not list that row as column names.
        answer = self.tools.value_shapes("Data/Stata/noheader.csv", "hhid")
        self.assertIn("may be a data row", answer)
        for text in ("0087654399", "Zorblaxq", "4471"):
            self.assertNotIn(text, answer)
        good = self.root / "Data" / "Stata" / "header.csv"
        good.write_text("hhid,respname\n0087654399,Zorblaxq\n")
        answer = self.tools.describe_dataset("Data/Stata/header.csv")
        self.assertIn("1. hhid", answer)
        self.assertNotIn("Zorblaxq", answer)


class TestPreviewRowsIsGone(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "TST_2020_LFS_V01_M"
        (self.root / "Data" / "Stata").mkdir(parents=True)
        (self.root / "Data" / "Stata" / "a.csv").write_text(
            "hhid,respname\n0087654321,Zorblaxq\n")

    def names(self, tools) -> list[str]:
        return [tool["name"] for tool in tools]

    def test_no_tool_list_holds_it(self):
        import wba

        for stage in ("readiness", "prep"):
            tools, _ = rc.build_tools(None, None, survey_root=self.root,
                                      stage=stage)
            self.assertNotIn("preview_rows", self.names(tools), stage)
        self.assertNotIn("preview_rows", self.names(survey_tools.tool_schemas()))
        self.assertNotIn("preview_rows", wba.LOOK_TOOLS)
        self.assertNotIn("preview_rows", self.names(wba.tool_schemas()))

    def test_a_call_by_name_gets_the_plain_answer(self):
        import wba

        for stage in ("readiness", "prep"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.root,
                                         stage=stage)
            self.assertEqual(survey_tools.REMOVED_PREVIEW_REPLY,
                             dispatch("preview_rows", {"path": "Data/Stata/a.csv"}))
        _, dispatch = rc.build_tools(None, None)
        self.assertEqual(survey_tools.REMOVED_PREVIEW_REPLY,
                         dispatch("preview_rows", {}))
        answer = wba.build_dispatch(wba.WorkspaceTools(self.root))(
            "preview_rows", {"path": "Data/Stata/a.csv"})
        self.assertEqual(survey_tools.REMOVED_PREVIEW_REPLY, answer)
        for text in ("was removed", "describe_dataset", "value_shapes",
                     "neither sends a data value"):
            self.assertIn(text, answer)
        self.assertNotIn("Zorblaxq", answer)

    def test_no_prompt_and_no_consent_text_names_it(self):
        import prep_tools
        import run_harmonization_prep as prep
        import wba

        texts = {
            "readiness prompt": rc.system_text_for("readiness", True),
            "prep prompt": rc.system_text_for("prep", True, True),
            "prep note": prep_tools.SYSTEM_NOTE,
            "code note": code_change.PROMPT_NOTE,
            "wba prompt": wba.build_system_text(self.root, set()),
            "prep consent": "\n".join(prep.prep_agent_lines(self.root)),
            "readiness run": (READINESS / "run_readiness.py").read_text(),
        }
        for where, text in texts.items():
            self.assertNotIn("preview_rows", text, where)

    def test_no_readme_names_it(self):
        readmes = [REPO / "README.md", *sorted(CODES.rglob("README.md")),
                   *sorted((REPO / "wba").rglob("README.md"))]
        self.assertGreater(len(readmes), 5)
        for path in readmes:
            self.assertNotIn("preview_rows", path.read_text(encoding="utf-8"),
                             str(path.relative_to(REPO)))

    def test_the_consent_text_names_the_tools_that_still_send_values(self):
        import run_harmonization_prep as prep

        text = " ".join(" ".join(prep.prep_agent_lines(self.root)).split())
        # ASSERTION CHANGED (2026-09-18, second round). It required "Two
        # tools do send values: tabulate_column". That sentence was false:
        # read_document and search_document send the rows of a .csv, and
        # more tools send values. TestTheTextsNameTheToolsThatSendValues
        # now checks every such tool; this test keeps the other two lines.
        self.assertIn("tabulate_column sends a column's values", text)
        self.assertIn("profile_dataset and compare_datasets send a column's "
                      "smallest, largest, mean and median", text)
        self.assertIn("describe_dataset and value_shapes send no data value",
                      text)


# The tools that send data values, by what they send. A text that tells a
# person or a model what leaves the laptop must name each of them.
COLUMN_VALUE_TOOLS = ("tabulate_column", "analyze_gld_classification")
SUMMARY_TOOLS = ("profile_dataset", "compare_datasets")
ROW_TOOLS = ("read_document", "search_document")
VALUE_TOOLS = COLUMN_VALUE_TOOLS + SUMMARY_TOOLS + ROW_TOOLS
# wba also reads any file raw and runs commands.
WBA_VALUE_TOOLS = VALUE_TOOLS + ("read_file", "run_command")

# Sentences that were false on 2026-09-18: read_document and
# search_document send the rows of a .csv, and more than two tools send
# values. Each is checked lowercase, with the spaces folded.
FALSE_CLAIMS = ("no tool shows the rows", "no tool sends the rows",
                "no tool shows a row", "two tools do send values",
                "two tools still send values", "only two tools send",
                "the two that still send values")

# The planted rows. Every value is made up for the test.
ROW_ID = "000734912"
ROW_NAME = "Zqxvormund Plitkavska"


def sentences(text: str) -> list[str]:
    """The sentences of a text, with the spaces folded.

    A Markdown table row is one sentence of its own, and so is each
    paragraph's sentence, so a claim is checked where it is made.
    """
    out: list[str] = []
    for block in re.split(r"\n\s*\n|\n(?=\s*\|)", text):
        block = " ".join(block.split())
        out += [part for part in re.split(r"(?<=[.!?])\s+", block) if part]
    return out


def says_it_sends(text: str, tool: str, *words: str) -> bool:
    """True when one sentence names the tool, says "send", and holds
    every extra word."""
    return any(tool in sentence and "send" in sentence.lower()
               and all(word in sentence for word in words)
               for sentence in sentences(text))


def changelog_entry() -> str:
    """The entry of this change in CHANGELOG.md, up to the next entry."""
    text = (REPO / "CHANGELOG.md").read_text(encoding="utf-8")
    start = text.find("## 2026-09-18: The World Bank gateway")
    if start < 0:
        # No entry means no claim; the docs test then fails on its own.
        return ""
    end = text.index("\n## ", start + 1)
    return text[start:end]


class TestTheTextsNameTheToolsThatSendValues(unittest.TestCase):
    """The consent box, the prompts and the docs say which tools send
    values, and none of them says that no tool sends a row."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "TST_2020_LFS_V01_M"
        data = self.root / "Data"
        data.mkdir(parents=True)
        (data / "rows.csv").write_text(
            f"hhid,respname,amount\n{ROW_ID},{ROW_NAME},98765.43\n")
        # A .dta holds its text values as plain bytes.
        (data / "rows.dta").write_bytes(
            b"\x75\x00\x01" + ROW_NAME.encode() + b"\x00" + ROW_ID.encode())
        (self.root / "Doc").mkdir()
        (self.root / "Doc" / "readme.txt").write_text("A plain note.\n")

    def texts(self) -> dict[str, str]:
        import prep_tools
        import run_harmonization_prep as prep
        import wba

        mounted = {"run_gld_audit", "convert_nesstar_to_dta"}
        schemas = survey_tools.tool_schemas() + wba.tool_schemas()
        return {
            "readiness prompt": rc.system_text_for("readiness", True),
            "prep prompt": rc.system_text_for("prep", True),
            "prep prompt with code changes": rc.system_text_for("prep", True,
                                                                True),
            "prep note": prep_tools.SYSTEM_NOTE,
            "wba prompt": wba.build_system_text(self.root, mounted),
            "prep consent": "\n".join(prep.prep_agent_lines(self.root)),
            # test_a_call_by_name_gets_the_plain_answer pins the reply
            # itself; here only its words are checked.
            "removed-tool reply": getattr(survey_tools,
                                          "REMOVED_PREVIEW_REPLY", ""),
            "survey_tools docstring": survey_tools.__doc__,
            "tool descriptions": "\n".join(s["description"] for s in schemas),
            "readiness README": (READINESS / "README.md").read_text(
                encoding="utf-8"),
            "wba README": (REPO / "wba" / "README.md").read_text(
                encoding="utf-8"),
            "SECURITY.md": (REPO / "SECURITY.md").read_text(encoding="utf-8"),
            "GLOSSARY.md": (REPO / "GLOSSARY.md").read_text(encoding="utf-8"),
            "CHANGELOG entry": changelog_entry(),
        }

    def test_the_read_tools_do_send_the_rows_of_a_text_dataset(self):
        # This pins the fact that the texts below state. If read_document
        # and search_document ever refuse a dataset, this test fails, and
        # the texts must change with the code.
        import wba

        for stage in ("readiness", "prep"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.root,
                                         stage=stage)
            for name, args in (
                    ("read_document", {"path": "Data/rows.csv"}),
                    ("search_document", {"path": "Data/rows.csv",
                                         "phrase": "Zqx"})):
                answer = dispatch(name, args)
                self.assertIn(ROW_ID, answer, (stage, name))
                self.assertIn(ROW_NAME, answer, (stage, name))
        dispatch = wba.build_dispatch(wba.WorkspaceTools(self.root))
        for name, args in (
                ("read_file", {"path": "Data/rows.csv"}),
                ("read_file", {"path": "Data/rows.dta"}),
                ("read_document", {"path": "Data/rows.csv"}),
                ("search_document", {"path": "Data/rows.csv",
                                     "phrase": "Zqx"})):
            answer = dispatch(name, args)
            self.assertIn(ROW_ID, answer, ("wba", name, args["path"]))
            self.assertIn(ROW_NAME, answer, ("wba", name, args["path"]))

    def test_the_consent_box_names_every_tool_that_sends_values(self):
        text = self.texts()["prep consent"]
        for tool in VALUE_TOOLS:
            self.assertTrue(says_it_sends(text, tool), tool)
        self.assertTrue(says_it_sends(text, "read_document", "rows"))
        self.assertIn("dataset_profiles.json", text)
        self.assertIn("describe_dataset", text)
        self.assertIn("value_shapes", text)

    def test_the_prompts_name_every_tool_that_sends_values(self):
        texts = self.texts()
        for where in ("readiness prompt", "prep prompt",
                      "prep prompt with code changes"):
            for tool in VALUE_TOOLS:
                self.assertTrue(says_it_sends(texts[where], tool),
                                (where, tool))
            self.assertTrue(says_it_sends(texts[where], "read_document",
                                          "search_document", "rows"), where)
        for tool in WBA_VALUE_TOOLS:
            self.assertTrue(says_it_sends(texts["wba prompt"], tool), tool)
        self.assertTrue(says_it_sends(texts["wba prompt"], "read_document",
                                      "search_document", "rows"))
        self.assertTrue(says_it_sends(texts["wba prompt"], "read_file",
                                      "dataset"))
        # The prep note names the value tools the prep agent is told about.
        for tool in SUMMARY_TOOLS + ROW_TOOLS + ("tabulate_column",):
            self.assertTrue(says_it_sends(texts["prep note"], tool), tool)

    def test_the_read_tool_descriptions_say_what_they_send(self):
        import wba

        described = {s["name"]: s["description"]
                     for s in survey_tools.tool_schemas() + wba.tool_schemas()}
        for tool in ROW_TOOLS:
            self.assertIn("rows", described[tool], tool)
            self.assertIn("describe_dataset", described[tool], tool)
        self.assertIn("dataset", described["read_file"])
        self.assertIn("send", described["read_file"])

    def test_the_docs_name_the_tools_that_send_rows(self):
        texts = self.texts()
        for where in ("readiness README", "wba README", "SECURITY.md",
                      "CHANGELOG entry"):
            self.assertTrue(says_it_sends(texts[where], "read_document",
                                          "search_document", "rows"), where)
        for where in ("wba README", "SECURITY.md"):
            self.assertTrue(says_it_sends(texts[where], "read_file"), where)
        security = texts["SECURITY.md"]
        for tool in VALUE_TOOLS + ("read_file", "dataset_profiles.json"):
            self.assertIn(tool, security, tool)

    def test_no_text_says_that_no_tool_sends_a_row(self):
        for where, text in self.texts().items():
            folded = " ".join(text.lower().split())
            for claim in FALSE_CLAIMS:
                self.assertNotIn(claim, folded, (where, claim))

    def test_the_sentence_check_finds_a_claim_and_misses_a_gap(self):
        true_text = ("describe_dataset sends no value.\n\nread_document "
                     "sends a .csv as it is, rows included.")
        self.assertTrue(says_it_sends(true_text, "read_document", "rows"))
        # The two words sit in two different sentences, so no claim is made.
        split = "read_document reads a file. It sends rows."
        self.assertFalse(says_it_sends(split, "read_document", "rows"))
        table = ("| a | `read_document` | sends rows |\n"
                 "| b | `read_file` | a note |")
        self.assertTrue(says_it_sends(table, "read_document", "rows"))
        self.assertFalse(says_it_sends(table, "read_file"))

    def test_a_document_still_reads_and_the_value_free_tools_still_work(self):
        # The other direction: the fix is text only, so correct work runs.
        for stage in ("readiness", "prep"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.root,
                                         stage=stage)
            self.assertIn("A plain note.",
                          dispatch("read_document", {"path": "Doc/readme.txt"}))
            answer = dispatch("value_shapes", {"path": "Data/rows.csv",
                                               "columns": ["hhid",
                                                           "respname"]})
            # One row only, so its shape is pooled; the counts still come.
            self.assertIn("digit-only with a leading zero 1", answer)
            self.assertIn("other shapes: 1 row in 1 shape", answer)
            self.assertNotIn(ROW_ID, answer)
            self.assertNotIn("Zqxvormund", answer)
            answer = dispatch("describe_dataset", {"path": "Data/rows.csv"})
            self.assertIn("hhid", answer)
            self.assertNotIn(ROW_ID, answer)


class TestEveryStageOffersTheTwoTools(unittest.TestCase):

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name) / "TST_2020_LFS_V01_M"
        (self.root / "Data" / "Stata").mkdir(parents=True)
        (self.root / "Data" / "Stata" / "a.csv").write_text(
            "hhid,respname\n" + "0087654321,Zorblaxq\n" * 6)

    def check_dispatch(self, dispatch) -> None:
        answer = dispatch("describe_dataset", {"path": "Data/Stata/a.csv"})
        self.assertIn("1. hhid", answer)
        answer = dispatch("value_shapes", {"path": "Data/Stata/a.csv",
                                           "columns": ["hhid", "respname"]})
        self.assertIn("'9{10}'  6  (100.0%)", answer)
        self.assertIn("'A{8}'  6  (100.0%)", answer)
        self.assertNotIn("Zorblaxq", answer)
        self.assertNotIn("0087654321", answer)

    def test_the_readiness_stage_and_the_prep_stage(self):
        for stage in ("readiness", "prep"):
            with self.subTest(stage=stage):
                tools, dispatch = rc.build_tools(None, None,
                                                 survey_root=self.root,
                                                 stage=stage)
                names = [tool["name"] for tool in tools]
                self.assertIn("describe_dataset", names)
                self.assertIn("value_shapes", names)
                self.check_dispatch(dispatch)
                prompt = rc.system_text_for(stage, True)
                self.assertIn("describe_dataset", prompt)
                self.assertIn("value_shapes", prompt)
                self.assertIn("the format of an ID", " ".join(prompt.split()))

    def test_wba(self):
        import wba

        self.assertIn("describe_dataset", wba.LOOK_TOOLS)
        self.assertIn("value_shapes", wba.LOOK_TOOLS)
        names = [tool["name"] for tool in wba.tool_schemas()]
        self.assertIn("describe_dataset", names)
        self.assertIn("value_shapes", names)
        self.check_dispatch(wba.build_dispatch(wba.WorkspaceTools(self.root)))
        prompt = " ".join(wba.build_system_text(self.root, set()).split())
        self.assertIn("describe_dataset and value_shapes send no data value",
                      prompt)

    def test_the_schemas_travel_to_the_gateway_formats(self):
        schemas = [s for s in survey_tools.tool_schemas()
                   if s["name"] in ("describe_dataset", "value_shapes")]
        for converted in (rc.to_openai_tools(schemas),
                          rc.to_responses_tools(schemas)):
            json.dumps(converted)
        shapes = next(s for s in schemas if s["name"] == "value_shapes")
        self.assertEqual(10, shapes["input_schema"]["properties"]["columns"]
                         ["maxItems"])


if __name__ == "__main__":
    unittest.main()
