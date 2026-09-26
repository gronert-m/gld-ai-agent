"""Tests for the plan agent (plan_agent.py) and the plan choices
(plan_choices.py) of milestone 1.

A scripted gateway (agent_fakes.Gateway) stands where the World Bank
gateway stands. It drives the real plan session, the real dispatch
and the real runner of readiness_chat. The whole module runs under a
refusing socket, and no test makes a model call. Every survey, file
name and number in here is invented.
"""
from __future__ import annotations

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

import agent_fakes  # noqa: E402
import harmonize  # noqa: E402
import plan_agent  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402

REPO = HERE.parents[2]
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PROMPT = plan_page.PROMPT.format(name=fx.SURVEY)
BOX = "GLD HARMONIZATION - GEO_2024_LFS - plan"
RULE = "-- agent " + "-" * 59

# The sentinels of the value-free test.
DATA_VALUE = "SENTINEL_DATA_VALUE_8231"
VALUE_LABEL = "SENTINEL_VALUE_LABEL_5519"
MODEL_WORDS = "SENTINEL_MODEL_WORDS_7310"
TYPED_WORDS = "SENTINEL_TYPED_WORDS_6604"

_HELD_SOCKET = None


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("a plan agent test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def write_dta(path: Path, *, sentinel: bool = False) -> Path:
    """A small real .dta file. With ``sentinel``, one data value and
    one value label hold the sentinels."""
    import pandas  # noqa: PLC0415

    path.parent.mkdir(parents=True, exist_ok=True)
    note = [DATA_VALUE if sentinel else "a", "b", "c"]
    sex = [VALUE_LABEL if sentinel else "one", "two", "two"]
    pandas.DataFrame({"hhid": [1, 2, 3], "note": note,
                      "sex": pandas.Categorical(sex)}).to_stata(
        path, write_index=False)
    return path


def write_cut_label_dta(path: Path) -> Path:
    """A real .dta file (format 118, UTF-8) whose one value label ends
    in a cut UTF-8 byte, as Stata leaves a long label that it cut at a
    byte limit. It has 3 rows and 2 columns."""
    import pandas  # noqa: PLC0415

    path.parent.mkdir(parents=True, exist_ok=True)
    label = "one\u2019"
    pandas.DataFrame({"hhid": [1, 2, 3], "sex": pandas.Categorical(
        [label, "two", "two"])}).to_stata(path, write_index=False,
                                          version=118)
    data = path.read_bytes()
    held = label.encode("utf-8")
    start = data.index(held)
    # The last byte of the 3-byte character becomes the end of the
    # label, so the label ends in the first 2 bytes of the character.
    path.write_bytes(data[:start + len(held) - 1] + b"\x00"
                     + data[start + len(held):])
    return path


def short_hash(text: str) -> str:
    import hashlib  # noqa: PLC0415

    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


class _Agent(unittest.TestCase):
    """A temp folder with the fixture schema, and an environment with
    no team name, no settings file and a ledger in the temp folder."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name).resolve()
        self.schema = fx.build_schema(self.root)
        held = {key: value for key, value in os.environ.items()
                if key not in ("GLD_PLAIN", "GLD_THEME", "WB_TEAM_NAME",
                               "GLD_SKIPPED_QUESTIONNAIRES",
                               "MAIFACTORY_API", "MAIFACTORY_STATE")}
        held.update({"GLD_USAGE_LEDGER": str(self.root / "ledger.json"),
                     "GLD_READINESS_CONFIG": str(self.root / "none.json"),
                     "GLD_GLYPHS": "unicode"})
        patch = mock.patch.dict(os.environ, held, clear=True)
        patch.start()
        self.addCleanup(patch.stop)

    def survey(self, state: str = "prepped") -> Path:
        return fx.build_survey(self.root, state).resolve()

    def session(self, survey: Path) -> plan_agent.PlanSession:
        return plan_agent.PlanSession(survey, self.schema)

    def turns(self, survey: Path, steps, *texts: str, usage: bool = True,
              session: plan_agent.PlanSession | None = None):
        """Run the typed texts as turns of one session. Returns the
        plain lines, the gateway and the session."""
        gateway = agent_fakes.Gateway(steps, usage=usage)
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        held = session or self.session(survey)
        with agent_fakes.connected(gateway):
            for text in texts:
                held.turn(text, screen)
        return lines, gateway, held

    def plan(self, survey: Path) -> dict | None:
        path = plan_choices.plan_file(survey)
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def page(self, survey: Path) -> list[str]:
        """The plain page lines of one run that answers yes."""
        held: list[str] = []

        def ask(shown: str) -> str:
            held.append(shown + "yes")
            return "yes"

        code = harmonize.run(survey, gld_schema=self.schema, ask=ask,
                             say=held.append)
        self.assertEqual(0, code)
        return held

    def block(self, lines: list[str]) -> list[str]:
        """The lines of the last agent block: from the rule to the end."""
        start = len(lines) - 1 - lines[::-1].index(RULE)
        return lines[start + 1:]


# ---------------------------------------------------------------------------
# the tool schemas
# ---------------------------------------------------------------------------


class SchemaTests(unittest.TestCase):

    def test_every_tool_schema_is_a_plain_object_schema(self):
        """The gateway rejects a function schema without "type": "object"
        at the root (to_responses_tools passes it unchanged)."""
        for tool in plan_agent.TOOLS:
            with self.subTest(tool=tool["name"]):
                schema = tool["input_schema"]
                self.assertEqual("object", schema.get("type"))
                self.assertIsInstance(schema.get("properties"), dict)
                self.assertIsInstance(schema.get("required"), list)
                self.assertIs(False, schema.get("additionalProperties"))
                for word in ("oneOf", "anyOf", "allOf", "not", "enum",
                             "$ref"):
                    self.assertNotIn(word, schema)
                self.assertLessEqual(set(schema["required"]),
                                     set(schema["properties"]))
                for name, spec in schema["properties"].items():
                    self.assertIn(spec.get("type"), ("string", "boolean"),
                                  name)
                self.assertTrue(tool["description"])

    def test_the_responses_tools_carry_the_schemas_unchanged(self):
        import readiness_chat  # noqa: PLC0415

        sent = readiness_chat.to_responses_tools(plan_agent.TOOLS)
        self.assertEqual([tool["input_schema"] for tool in plan_agent.TOOLS],
                         [tool["parameters"] for tool in sent])

    def test_the_six_tools_of_the_spec(self):
        self.assertEqual(("set_questionnaire", "set_section",
                          "set_benchmarks", "set_dataset", "reset_dataset",
                          "list_section_variables"), plan_agent.TOOL_NAMES)

    def test_the_screen_words_have_no_em_dash(self):
        for name in dir(plan_agent):
            value = getattr(plan_agent, name)
            if isinstance(value, str):
                self.assertNotIn("\u2014", value, name)


# ---------------------------------------------------------------------------
# the plan file
# ---------------------------------------------------------------------------


class ChoicesFileTests(_Agent):

    def test_no_file_gives_the_plan_of_c104cea(self):
        survey = self.survey()
        held = plan_choices.read(survey)
        self.assertEqual(plan_choices.Choices(), held)
        self.assertFalse(held.exists)
        self.assertEqual(fx.work_folder(survey) / "harmonization"
                         / "plan.json", plan_choices.plan_file(survey))

    def test_save_writes_the_choices_and_one_history_entry(self):
        survey = self.survey()
        saved = plan_choices.save(
            survey, plan_choices.Choices(skipped_sections=("MIG",)),
            what="section", item="MIG", old="included", new="skipped")
        self.assertEqual(("MIG",), saved.skipped_sections)
        held = self.plan(survey)
        self.assertEqual(1, held["version"])
        self.assertEqual({"skipped_questionnaires": [],
                          "skipped_sections": ["MIG"],
                          "benchmark_fetch": True, "dataset": None},
                         held["choices"])
        [entry] = held["history"]
        self.assertEqual({"what": "section", "item": "MIG",
                          "old": "included", "new": "skipped"},
                         {k: v for k, v in entry.items() if k != "at_utc"})
        self.assertRegex(entry["at_utc"],
                         r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        folder = plan_choices.plan_file(survey).parent
        self.assertEqual([], [p.name for p in folder.iterdir()
                              if p.name.endswith(".tmp")])

    def test_a_damaged_file_raises_and_names_the_file(self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        good = {"version": 1, "choices": {
            "skipped_questionnaires": [], "skipped_sections": [],
            "benchmark_fetch": True, "dataset": None}, "history": []}
        bad = ["{", "[]", json.dumps({**good, "version": 2}),
               json.dumps({**good, "extra": 1}),
               json.dumps({**good, "choices": {
                   **good["choices"], "benchmark_fetch": "no"}}),
               json.dumps({**good, "choices": {
                   **good["choices"], "skipped_questionnaires": ["A B"]}}),
               json.dumps({**good, "choices": {
                   **good["choices"], "dataset": "../outside.dta"}}),
               json.dumps({**good, "history": [{"what": "section"}]})]
        for text in bad:
            with self.subTest(text=text[:40]):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(plan_choices.PlanFileError) as held:
                    plan_choices.read(survey)
                self.assertIn(str(path), held.exception.sentence())
        path.write_text(json.dumps(good), encoding="utf-8")
        self.assertTrue(plan_choices.read(survey).exists)

    def test_save_never_writes_over_a_damaged_file(self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{ damaged", encoding="utf-8")
        with self.assertRaises(plan_choices.PlanFileError):
            plan_choices.save(survey, plan_choices.Choices(
                benchmark_fetch=False), what="benchmark_fetch", item="",
                old="on", new="off")
        self.assertEqual("{ damaged", path.read_text(encoding="utf-8"))

    def test_the_page_stops_with_one_sentence_on_a_damaged_file(self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("not json", encoding="utf-8")
        held: list[str] = []
        code = harmonize.run(survey, gld_schema=self.schema,
                             ask=lambda shown: "yes", say=held.append)
        self.assertEqual(1, code)
        self.assertEqual([f"FAIL  The plan file {path} is damaged; fix it "
                          "or remove it, then run the command again."],
                         held)


# ---------------------------------------------------------------------------
# each tool: accepted and refused arguments, and plan.json after each
# ---------------------------------------------------------------------------


class ToolTests(_Agent):

    def call(self, session, name, **args):
        """One call as the first call of a new turn."""
        session.begin_turn()
        return session.dispatch(name, args)

    def test_set_questionnaire(self):
        survey = self.survey()
        session = self.session(survey)
        answer = self.call(session, "set_questionnaire",
                           slug="lfs-refusal-sheet", include=False)
        self.assertTrue(answer.startswith("done: the run now skips the "
                                          "questionnaire lfs-refusal-sheet"),
                        answer)
        self.assertEqual(["lfs-refusal-sheet"], self.plan(
            survey)["choices"]["skipped_questionnaires"])
        # The file name gives the same slug.
        answer = self.call(session, "set_questionnaire",
                           slug="LFS-Refusal-Sheet.pdf", include=True)
        self.assertTrue(answer.startswith("done: the run now includes"),
                        answer)
        self.assertEqual([], self.plan(
            survey)["choices"]["skipped_questionnaires"])
        answer = self.call(session, "set_questionnaire",
                           slug="lfs-refusal-sheet", include=True)
        self.assertTrue(answer.startswith("no change:"), answer)
        self.assertEqual(2, len(self.plan(survey)["history"]))
        for args, words in (
                ({"slug": "lfs-travel", "include": False},
                 "no questionnaire has the slug 'lfs-travel'; the slugs "
                 "are: lfs-household-roster, lfs-main-questionnaire, "
                 "lfs-refusal-sheet"),
                ({"slug": "lfs-refusal-sheet", "include": "false"},
                 "the argument include is not true or false"),
                ({"slug": "lfs-refusal-sheet"},
                 "the argument include is missing"),
                ({"slug": "lfs-refusal-sheet", "include": False,
                  "why": "x"}, "the tool has no argument 'why'")):
            with self.subTest(args=args):
                session.begin_turn()
                answer = session.dispatch("set_questionnaire", args)
                self.assertEqual(f"refused: {words}. Nothing changed.",
                                 answer)
        self.assertEqual(2, len(self.plan(survey)["history"]))

    def test_set_section(self):
        survey = self.survey()
        session = self.session(survey)
        answer = self.call(session, "set_section", code="mig",
                           include=False)
        self.assertEqual("done: the run now skips the section MIG "
                         "(migration). plan.json saved it.", answer)
        answer = self.call(session, "set_section", code="training",
                           include=False)
        self.assertTrue(answer.startswith("done: the run now skips the "
                                          "section TRN"), answer)
        self.assertEqual(["MIG", "TRN"], self.plan(
            survey)["choices"]["skipped_sections"])
        answer = self.call(session, "set_section", code="XYZ",
                           include=False)
        self.assertEqual("refused: no GLD section has the code 'XYZ'; the "
                         "codes are: SUR, GEO, DEM, EDU, TRN, LAB, MIG. "
                         "Nothing changed.", answer)
        answer = self.call(session, "set_section", code="MIG",
                           include=True)
        self.assertTrue(answer.startswith("done: the run now includes"))
        self.assertEqual(["TRN"], self.plan(
            survey)["choices"]["skipped_sections"])
        self.assertEqual(3, len(self.plan(survey)["history"]))

    def test_set_benchmarks(self):
        survey = self.survey()
        session = self.session(survey)
        self.assertEqual("done: the benchmark fetch is now off. plan.json "
                         "saved it.", self.call(session, "set_benchmarks",
                                                fetch=False))
        self.assertFalse(self.plan(survey)["choices"]["benchmark_fetch"])
        self.assertTrue(self.call(session, "set_benchmarks", fetch=False)
                        .startswith("no change:"))
        session.begin_turn()
        self.assertTrue(session.dispatch("set_benchmarks", {"fetch": "off"})
                        .startswith("refused:"))
        self.assertEqual(1, len(self.plan(survey)["history"]))

    def test_set_dataset_and_reset_dataset(self):
        survey = self.survey()
        relative = f"{fx.MASTER}/Data/Stata/LFS_Work_2024.dta"
        write_dta(survey / relative)
        session = self.session(survey)
        answer = self.call(session, "set_dataset", path=relative)
        self.assertEqual(f"done: the run now uses {relative} (3 rows, 3 "
                         "columns). Prep did not assemble it. plan.json "
                         "saved it.", answer)
        self.assertEqual(relative, self.plan(survey)["choices"]["dataset"])
        self.assertTrue(self.call(session, "set_dataset", path=relative)
                        .startswith("no change:"))
        self.assertEqual("done: the run now uses the assembled dataset of "
                         "prep. plan.json saved it.",
                         self.call(session, "reset_dataset"))
        self.assertIsNone(self.plan(survey)["choices"]["dataset"])
        self.assertTrue(self.call(session, "reset_dataset")
                        .startswith("no change:"))
        # A file name that only one .dta file has is enough.
        answer = self.call(session, "set_dataset",
                           path="LFS_Work_2024.dta")
        self.assertTrue(answer.startswith(f"done: the run now uses "
                                          f"{relative}"), answer)
        history = self.plan(survey)["history"]
        self.assertEqual([("prep", relative), (relative, "prep"),
                          ("prep", relative)],
                         [(e["old"], e["new"]) for e in history])

    def test_set_dataset_refuses_a_wrong_path(self):
        survey = self.survey()
        outside = write_dta(self.root / "outside" / "Other_2024.dta")
        write_dta(survey / fx.MASTER / "Data" / "Stata" / "Twin.dta")
        write_dta(survey / fx.MASTER / "Data" / "Original" / "Twin.dta")
        link = survey / fx.MASTER / "Data" / "Stata" / "Link.dta"
        link.symlink_to(outside)
        session = self.session(survey)
        cases = {
            "": "the path is empty",
            "notes.txt": "'notes.txt' is not a .dta file",
            str(outside): "the file is outside the survey folder",
            f"{fx.MASTER}/Data/Stata/Link.dta":
                "the file is outside the survey folder",
            f"{fx.MASTER}/Data/Stata/Missing.dta":
                f"no .dta file is at '{fx.MASTER}/Data/Stata/Missing.dta'",
            "Twin.dta": "2 .dta files have the name 'Twin.dta'",
            # The fixture's assembled dataset is an empty stand-in file.
            # CHANGED (2026-09-26, milestone 1): the words were "the code
            # cannot read the Stata header". The checker found that the
            # header of two GEO files is readable, so the refusal names
            # what the code needs: the row and column counts.
            f"{fx.HARMONIZED}/Work/harmonization-prep/assembly/"
            "assembled.dta": f"the code cannot read the row and column "
                             f"counts of {fx.HARMONIZED}/Work/"
                             "harmonization-prep/assembly/assembled.dta",
        }
        for path, words in cases.items():
            with self.subTest(path=path):
                answer = self.call(session, "set_dataset", path=path)
                self.assertTrue(answer.startswith("refused: " + words),
                                answer)
                self.assertTrue(answer.endswith(". Nothing changed."))
        self.assertIsNone(self.plan(survey))

    def test_the_refusal_lists_the_dta_files(self):
        survey = self.survey()
        write_dta(survey / fx.MASTER / "Data" / "Stata" / "A_2024.dta")
        answer = self.call(self.session(survey), "set_dataset",
                           path="Nope.dta")
        self.assertIn(f"{fx.MASTER}/Data/Stata/A_2024.dta", answer)
        self.assertIn(f"{fx.HARMONIZED}/Work/harmonization-prep/assembly/"
                      "assembled.dta", answer)

    def test_set_dataset_reads_the_counts_past_a_cut_utf8_label(self):
        survey = self.survey()
        relative = f"{fx.MASTER}/Data/Stata/Cut_Label_2024.dta"
        path = write_cut_label_dta(survey / relative)
        # The fault case: the UTF-8 read of the metadata fails.
        import pyreadstat  # noqa: PLC0415

        with self.assertRaises(UnicodeDecodeError):
            pyreadstat.read_dta(str(path), metadataonly=True)
        self.assertEqual((3, 2), plan_page._dta_shape(path))
        answer = self.call(self.session(survey), "set_dataset",
                           path=relative)
        self.assertEqual(f"done: the run now uses {relative} (3 rows, 2 "
                         "columns). Prep did not assemble it. plan.json "
                         "saved it.", answer)
        self.assertEqual(relative, self.plan(survey)["choices"]["dataset"])
        # A file that is not a .dta file still gives no counts.
        (survey / "Garbage.dta").write_bytes(b"not a stata file")
        self.assertEqual((None, None),
                         plan_page._dta_shape(survey / "Garbage.dta"))

    def test_questionnaire_keys_are_unique(self):
        survey = self.survey()
        folder = survey / fx.MASTER / "Doc" / "Questionnaires"
        fx.write_pdf(folder / "LFS_Main_Questionnaire.pdf", 2)
        cyrillic = "\u0410\u043d\u043a\u0435\u0442\u0430.pdf"
        fx.write_pdf(folder / cyrillic, 3)
        dash = "lfs-main-questionnaire-" + short_hash(
            "LFS-Main-Questionnaire.pdf")
        under = "lfs-main-questionnaire-" + short_hash(
            "LFS_Main_Questionnaire.pdf")
        empty = "q-" + short_hash(cyrillic)
        facts = plan_agent.page_facts(survey, self.schema)
        self.assertEqual(
            {"LFS-Main-Questionnaire.pdf": dash,
             "LFS_Main_Questionnaire.pdf": under, cyrillic: empty,
             "LFS-Household-Roster.pdf": "lfs-household-roster",
             "LFS-Refusal-Sheet.pdf": "lfs-refusal-sheet"},
            {q["file"]: q["slug"] for q in facts["questionnaires"]})
        session = self.session(survey)
        # The slug of two files names no one file.
        answer = self.call(session, "set_questionnaire",
                           slug="lfs-main-questionnaire", include=False)
        self.assertEqual(
            f"refused: the slug 'lfs-main-questionnaire' names 2 "
            f"questionnaires: {dash} (LFS-Main-Questionnaire.pdf), "
            f"{under} (LFS_Main_Questionnaire.pdf); give one of these "
            "slugs. Nothing changed.", answer)
        self.assertIsNone(self.plan(survey))
        # One key skips one file.
        answer = self.call(session, "set_questionnaire", slug=under,
                           include=False)
        self.assertTrue(answer.startswith("done: the run now skips the "
                                          f"questionnaire {under}"), answer)
        # The file name of the Cyrillic file gives its key.
        answer = self.call(session, "set_questionnaire", slug=cyrillic,
                           include=False)
        self.assertTrue(answer.startswith("done: the run now skips the "
                                          f"questionnaire {empty}"), answer)
        self.assertEqual(tuple(sorted([under, empty])),
                         plan_choices.read(survey).skipped_questionnaires)
        lines = self.page(survey)
        self.assertIn(f"       The run skips LFS_Main_Questionnaire.pdf and "
                      f"{cyrillic}. You chose it.", lines)
        self.assertEqual([], [line for line in lines
                              if "skips LFS-Main-Questionnaire.pdf" in line])

    def test_questionnaire_keys_of_one_name_in_two_folders(self):
        survey = self.survey()
        one = survey / fx.MASTER / "Doc" / "A" / "Form.pdf"
        two = survey / fx.MASTER / "Doc" / "B" / "Form.pdf"
        plain = survey / fx.MASTER / "Doc" / "A" / "Roster.pdf"
        keys = plan_choices.questionnaire_keys(survey, [one, two, plain])
        name = "form-" + short_hash("Form.pdf")
        self.assertEqual(
            [f"{name}-{short_hash(f'{fx.MASTER}/Doc/A/Form.pdf')}",
             f"{name}-{short_hash(f'{fx.MASTER}/Doc/B/Form.pdf')}",
             "roster"], keys)
        # Without a collision the key is the slug, as before.
        self.assertEqual(["form", "roster"],
                         plan_choices.questionnaire_keys(survey,
                                                         [one, plain]))

    def test_list_section_variables(self):
        survey = self.survey()
        session = self.session(survey)
        answer = self.call(session, "list_section_variables", code="MIG")
        lines = answer.split("\n")
        self.assertEqual("MIG (migration): 9 variables.", lines[0])
        self.assertEqual(["mig001", "mig002"], lines[1:3])
        self.assertTrue(self.call(session, "list_section_variables",
                                  code="NOPE").startswith("refused:"))
        self.assertIsNone(self.plan(survey))

    def test_the_repository_schema_gives_one_line_definitions(self):
        survey = self.survey()
        session = plan_agent.PlanSession(survey, plan_page.DEFAULT_SCHEMA)
        answer = session.dispatch("list_section_variables", {"code": "LAB"})
        lines = answer.split("\n")
        self.assertRegex(lines[0], r"^LAB \(labor\): \d+ variables\.$")
        self.assertIn("contract: Contract (7-day ref period)", lines)

    def test_an_unknown_tool_is_refused(self):
        session = self.session(self.survey())
        self.assertTrue(session.dispatch("run_everything", {})
                        .startswith("refused: there is no tool"))

    def test_a_damaged_file_refuses_every_change(self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("[1, 2]", encoding="utf-8")
        answer = self.call(self.session(survey), "set_benchmarks",
                           fetch=False)
        self.assertEqual(f"refused: The plan file {path} is damaged; fix it "
                         "or remove it, then run the command again. Nothing "
                         "changed.", answer)
        self.assertEqual("[1, 2]", path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# the page after each change
# ---------------------------------------------------------------------------


class PageTests(_Agent):

    def change(self, survey, name, **args):
        answer = self.session(survey).dispatch(name, args)
        self.assertTrue(answer.startswith("done:"), answer)

    def test_a_skipped_questionnaire(self):
        survey = self.survey()
        self.change(survey, "set_questionnaire", slug="lfs-refusal-sheet",
                    include=False)
        lines = self.page(survey)
        self.assertIn("2  encode 2 questionnaires     billable, 17 pages, 5 "
                      "model calls, about 66,000 tokens", lines)
        self.assertIn("       The run skips LFS-Refusal-Sheet.pdf. You "
                      "chose it.", lines)
        self.assertIn("The run has 197 tasks. The percentage counts the "
                      "finished tasks.", lines)

    def test_every_questionnaire_skipped(self):
        survey = self.survey()
        for name in fx.PDF_PAGES:
            self.change(survey, "set_questionnaire", slug=name,
                        include=False)
        lines = self.page(survey)
        self.assertIn("2  encode the questionnaires   you skipped each "
                      "questionnaire", lines)
        self.assertNotIn(plan_page.TOKEN_SENTENCE, lines)
        self.assertIn(plan_page.ANSWER_LEAVES, lines)

    def test_a_skipped_section(self):
        survey = self.survey()
        self.change(survey, "set_section", code="MIG", include=False)
        lines = self.page(survey)
        self.assertIn("3  find the sources            billable, 6 sections, "
                      "one model session each", lines)
        self.assertIn("4  code 6 sections             billable, 167 "
                      "variables, one model session each", lines)
        self.assertIn("       training 6, labor 105", lines)
        self.assertIn("       The run skips the section migration. You "
                      "chose it.", lines)
        self.assertIn("The run has 188 tasks. The percentage counts the "
                      "finished tasks.", lines)

    def test_every_section_skipped(self):
        survey = self.survey("encoded")
        for code in fx.SECTION_SIZES:
            self.change(survey, "set_section", code=code, include=False)
        lines = self.page(survey)
        self.assertIn("3  find the sources            you skipped each "
                      "section", lines)
        self.assertIn("4  code the sections           you skipped each "
                      "section", lines)
        # No billable work is left, but the agent line stays.
        leaves = lines.index("-- what leaves this machine " + "-" * 40)
        self.assertEqual(plan_page.ANSWER_LEAVES, lines[leaves + 1])

    def test_the_benchmark_fetch_off(self):
        survey = self.survey()
        self.change(survey, "set_benchmarks", fetch=False)
        lines = self.page(survey)
        self.assertIn(plan_page.FETCH_OFF, lines)
        self.assertFalse(any("benchmark fetch sends" in line
                             for line in lines))
        self.assertIn("1 data preparation, 7 questionnaire calls, 7 source "
                      "searches, 176 variables", lines)
        self.assertIn("The run has 198 tasks. The percentage counts the "
                      "finished tasks.", lines)

    def section(self, lines):
        start = next(index for index, text in enumerate(lines)
                     if plan_page.ASSEMBLED_RULE in text)
        end = start + 1
        while lines[end] != "":
            end += 1
        return lines[start + 1:end]

    def test_a_dataset_that_the_owner_chose(self):
        survey = self.survey()
        relative = f"{fx.MASTER}/Data/Stata/LFS_Work_2024.dta"
        write_dta(survey / relative)
        self.change(survey, "set_dataset", path=relative)
        self.assertEqual([plan_page.CHOSEN_LEAD, str(survey / relative),
                          "3 rows, 3 columns", plan_page.NOT_BY_PREP],
                         self.section(self.page(survey)))
        (survey / relative).unlink()
        self.assertEqual([plan_page.CHOSEN_MISSING, str(survey / relative),
                          plan_page.CHOSEN_MISSING_ACTION],
                         self.section(self.page(survey)))

    def test_the_owner_chose_the_dataset_of_prep(self):
        survey = self.survey()
        prep = (fx.work_folder(survey) / "harmonization-prep" / "assembly"
                / "assembled.dta")
        write_dta(prep)
        self.change(survey, "set_dataset", path=str(prep))
        lines = self.section(self.page(survey))
        self.assertEqual([plan_page.CHOSEN_PREP_LEAD, str(prep),
                          "70,816 rows, 141 columns, one row per person",
                          "master    LFS_Persons_2024.dta",
                          "merged    LFS_Work_2024.dta, 1:1 on HouseholdID "
                          "LineNo Quarter",
                          "Prep assembled it on 2026-09-24."], lines)

    def test_a_plan_file_with_the_default_choices_keeps_the_golden_page(
            self):
        """A change and its undo leave plan.json with the default
        choices: the page is the golden page of c104cea again."""
        import test_plan_page  # noqa: PLC0415

        for state in ("prepped", "partial"):
            with self.subTest(state=state):
                self.setUp()
                survey = self.survey(state)
                session = self.session(survey)
                for include in (False, True):
                    session.dispatch("set_section", {"code": "LAB",
                                                     "include": include})
                    session.dispatch("set_benchmarks", {"fetch": include})
                self.assertEqual(4, len(self.plan(survey)["history"]))
                for form in ("plain", "styled"):
                    golden = (test_plan_page.GOLDEN / f"{state}_{form}.txt") \
                        .read_text(encoding="utf-8").split("\n")[:-1]
                    _, text = test_plan_page.run_page(survey, self.schema,
                                                      form)
                    lines = [line for line in test_plan_page
                             .without_assembled(text.split("\n"))
                             if test_plan_page.visible(line)
                             not in test_plan_page.ADDED]
                    page, _ = test_plan_page.split_at_prompt(lines)
                    old_page, _ = test_plan_page.split_at_prompt(golden)
                    self.assertEqual(old_page, page, f"{state} {form}")


# ---------------------------------------------------------------------------
# the session: scripted turns through the real runner
# ---------------------------------------------------------------------------


class SessionTests(_Agent):

    def test_a_question_gets_the_agent_block_and_the_token_line(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("list_section_variables", {"code": "MIG"})]),
            ("text", "MIG holds 9 migration variables.")],
            "what is in MIG?")
        self.assertEqual([plan_agent.WORKING, "", RULE,
                          "MIG holds 9 migration variables.",
                          "this reply: 2,000 input tokens, 100 output "
                          "tokens"], lines)
        self.assertEqual(2, len(gateway.requests))
        self.assertTrue(gateway.outputs()[0].startswith(
            "MIG (migration): 9 variables."))
        self.assertIsNone(self.plan(survey))

    def test_a_change_prints_one_green_line_per_saved_change(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_questionnaire", {"slug": "lfs-refusal-sheet",
                                              "include": False}),
                       ("set_benchmarks", {"fetch": False})]),
            ("text", "I made two changes.")],
            "skip the refusal sheet and the fetch")
        self.assertEqual([
            "I made two changes.",
            "this reply: 2,000 input tokens, 100 output tokens",
            "ok    the run skips the questionnaire lfs-refusal-sheet "
            "(you asked)",
            "ok    the benchmark fetch is off (you asked)"],
            self.block(lines))
        held = self.plan(survey)
        self.assertEqual(["lfs-refusal-sheet"],
                         held["choices"]["skipped_questionnaires"])
        self.assertFalse(held["choices"]["benchmark_fetch"])
        self.assertEqual(2, len(held["history"]))

    def test_a_green_line_needs_the_change_in_plan_json(self):
        """The screen claims only what the file holds: a change that is
        gone from plan.json when the turn ends gets no green line."""
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        lines, _, _ = self.turns(survey, [
            ("calls", [("set_benchmarks", {"fetch": False})]),
            ("run", path.unlink, ("text", "The fetch is off."))],
            "fetch off")
        self.assertEqual(["The fetch is off.",
                          "this reply: 2,000 input tokens, 100 output "
                          "tokens"], self.block(lines))

    def test_the_styled_screen_has_a_live_line_and_a_green_line(self):
        survey = self.survey()
        stream = fx.Capture(tty=True)
        screen = plan_page.Screen(stream=stream)
        gateway = agent_fakes.Gateway([
            ("calls", [("set_benchmarks", {"fetch": False})]),
            ("text", "The fetch is off.")])
        with agent_fakes.connected(gateway):
            self.session(survey).turn("fetch off", screen)
        text = stream.getvalue()
        self.assertTrue(text.startswith(
            "  \x1b[2mThe agent is working...\x1b[0m\r\x1b[K\n"
            "\x1b[36m── agent ──"), text[:120])
        self.assertIn("  The fetch is off.\n", text)
        self.assertIn("  \x1b[2mthis reply: 2,000 input tokens · 100 output "
                      "tokens\x1b[0m\n", text)
        self.assertIn("  \x1b[32m✓ the benchmark fetch is off (you asked)"
                      "\x1b[0m\n", text)

    def test_the_session_keeps_the_context_and_sends_the_facts_once(self):
        survey = self.survey()
        lines, gateway, session = self.turns(survey, [
            ("text", "The run has 199 tasks."),
            ("text", "It has 7 sections."),
            ("calls", [("set_section", {"code": "MIG", "include": False})]),
            ("text", "The run skips MIG."),
            ("text", "It has 188 tasks now.")],
            "how many tasks?", "how many sections?", "skip MIG",
            "how many tasks now?")
        texts = gateway.user_texts()
        self.assertEqual(4, len(texts))
        self.assertTrue(texts[0].startswith(
            "The page facts (JSON, paths relative to the survey folder):"))
        self.assertTrue(texts[0].endswith("The person typed:\nhow many "
                                          "tasks?"))
        self.assertEqual(["how many sections?", "skip MIG"], texts[1:3])
        # The change made the facts new, so the next turn sends them.
        self.assertTrue(texts[3].startswith("The page facts changed."))
        facts = json.loads(texts[3].split("\n")[1])
        self.assertEqual(188, facts["tasks"]["total"])
        self.assertEqual(["MIG"], facts["choices"]["skipped_sections"])
        # One chain: every request after the first names the reply
        # before it.
        ids = [request["previous_response_id"]
               for request in gateway.requests]
        self.assertIsNone(ids[0])
        self.assertTrue(all(ids[1:]))
        self.assertEqual(5, len(gateway.requests))

    def test_the_facts_hold_names_counts_and_relative_paths(self):
        survey = self.survey("partial")
        _, gateway, _ = self.turns(survey, [("text", "ok")], "hello")
        facts = json.loads(gateway.user_texts()[0].split("\n")[1])
        self.assertEqual("GEO_2024_LFS", facts["survey"])
        self.assertEqual(
            [("lfs-main-questionnaire", "not started", "included"),
             ("lfs-household-roster", "part done, 5 pages left",
              "included")],
            [(q["slug"], q["encode"], q["run"])
             for q in facts["questionnaires"]])
        self.assertEqual({"fetch": "on", "rates_saved": False,
                          "country": "XKX", "year": "2023"},
                         facts["benchmarks"])
        self.assertEqual(f"{fx.HARMONIZED}/Work/harmonization-prep/assembly/"
                         "assembled.dta", facts["dataset"]["path"])
        self.assertNotIn(str(self.root), gateway.sent())

    def test_the_stuck_stop_after_3_refusals_in_one_reply(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_section", {"code": "XA", "include": False}),
                       ("set_section", {"code": "XB", "include": False}),
                       ("set_questionnaire", {"slug": "nope",
                                              "include": False}),
                       ("set_benchmarks", {"fetch": False})]),
            ("text", "never sent")], "skip things")
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual(["flag  " + plan_agent.STUCK,
                          "this reply: 1,000 input tokens, 50 output "
                          "tokens"], self.block(lines))
        # The fourth call came after the stop, so it did not run.
        self.assertIsNone(self.plan(survey))

    def test_the_stuck_stop_across_replies(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_section", {"code": "XA", "include": False})]),
            ("calls", [("set_section", {"code": "XB", "include": False})]),
            ("calls", [("set_section", {"code": "XC", "include": False})]),
            ("text", "never sent")], "skip things")
        self.assertEqual(3, len(gateway.requests))
        self.assertEqual("flag  " + plan_agent.STUCK, self.block(lines)[0])

    def test_no_stop_while_calls_are_accepted(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_section", {"code": "XA", "include": False}),
                       ("set_section", {"code": "XB", "include": False}),
                       ("list_section_variables", {"code": "MIG"})]),
            ("calls", [("set_section", {"code": "XC", "include": False}),
                       ("set_section", {"code": "XD", "include": False}),
                       ("set_benchmarks", {"fetch": False})]),
            ("calls", [("set_section", {"code": "XE", "include": False}),
                       ("set_section", {"code": "XF", "include": False})]),
            ("text", "The fetch is off. The codes were wrong.")],
            "turn off the fetch and skip some sections")
        self.assertEqual(4, len(gateway.requests))
        block = self.block(lines)
        self.assertEqual("The fetch is off. The codes were wrong.",
                         block[0])
        self.assertNotIn("flag  " + plan_agent.STUCK, block)
        self.assertIn("ok    the benchmark fetch is off (you asked)", block)

    def test_the_same_call_again_gets_the_earlier_answer(self):
        survey = self.survey()
        real = plan_agent.variable_definitions
        with mock.patch.object(plan_agent, "variable_definitions",
                               side_effect=real) as spy:
            lines, gateway, _ = self.turns(survey, [
                ("calls", [("list_section_variables", {"code": "MIG"}),
                           ("list_section_variables", {"code": "MIG"})]),
                ("text", "MIG has 9 variables.")], "what is in MIG?")
        self.assertEqual(1, spy.call_count)
        first, second = gateway.outputs()
        self.assertTrue(second.startswith("repeat: "), second)
        self.assertTrue(second.endswith(first))

    def test_a_repeat_after_a_change_does_not_run_again(self):
        # CHANGED (2026-09-26, milestone 1): this test was
        # test_a_change_clears_the_earlier_answers. It asserted that
        # A, B, A in one turn runs A twice (3 history entries). The
        # spec says that the same call a second time does not run
        # again. The checker showed that the old rule let a toggling
        # model make 24 requests and 24 writes in one turn.
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_benchmarks", {"fetch": False}),
                       ("set_benchmarks", {"fetch": True}),
                       ("set_benchmarks", {"fetch": False})]),
            ("text", "Done.")], "toggle the fetch")
        self.assertTrue(self.plan(survey)["choices"]["benchmark_fetch"])
        self.assertEqual(2, len(self.plan(survey)["history"]))
        self.assertEqual(plan_agent.REPEAT_AFTER_CHANGE,
                         gateway.outputs()[2])
        self.assertEqual(2, sum(line.startswith("ok    the benchmark fetch")
                                for line in lines))

    def test_a_toggling_model_stops_at_the_third_repeat(self):
        survey = self.survey()
        off = ("calls", [("set_benchmarks", {"fetch": False})])
        on = ("calls", [("set_benchmarks", {"fetch": True})])
        lines, gateway, _ = self.turns(
            survey, [off, on] * 12 + [("text", "never sent")], "toggle")
        # A and B run. A, B and A again are repeats: the third repeat
        # stops the turn. The repeat of B quotes the earlier answer,
        # because the plan did not change after B. The repeats of A
        # do not quote it, because B changed the plan after A.
        self.assertEqual(5, len(gateway.requests))
        outputs = gateway.outputs()
        self.assertTrue(outputs[0].startswith("done:"), outputs[0])
        self.assertTrue(outputs[1].startswith("done:"), outputs[1])
        # The answer of the fifth call waits for the next turn, because
        # no request went out after the stop.
        self.assertEqual([plan_agent.REPEAT_AFTER_CHANGE,
                          plan_agent.REPEAT + outputs[1]], outputs[2:])
        self.assertTrue(self.plan(survey)["choices"]["benchmark_fetch"])
        self.assertEqual(2, len(self.plan(survey)["history"]))
        block = self.block(lines)
        self.assertEqual("flag  " + plan_agent.STUCK, block[0])
        self.assertEqual(2, sum(line.startswith("ok    the benchmark fetch")
                                for line in block))

    def test_two_spellings_of_one_call_are_one_call(self):
        survey = self.survey()
        _, gateway, _ = self.turns(survey, [
            ("calls", [("set_section", {"code": "MIG", "include": False}),
                       ("set_section", {"code": "mig", "include": False}),
                       ("set_section", {"code": "migration",
                                        "include": False})]),
            ("text", "The run skips MIG.")], "skip MIG")
        outputs = gateway.outputs()
        self.assertTrue(outputs[0].startswith("done:"), outputs[0])
        self.assertEqual([plan_agent.REPEAT + outputs[0]] * 2, outputs[1:])
        self.assertEqual(1, len(self.plan(survey)["history"]))

    def test_malformed_arguments_count_for_the_stuck_stop(self):
        survey = self.survey()
        bad = ("calls", [("set_benchmarks", "{not json")])
        lines, gateway, _ = self.turns(
            survey, [bad, bad, bad, bad, ("text", "never sent")], "off")
        self.assertEqual(3, len(gateway.requests))
        self.assertEqual(["flag  " + plan_agent.STUCK,
                          "this reply: 3,000 input tokens, 150 output "
                          "tokens"], self.block(lines))
        self.assertTrue(all("malformed" in output
                            for output in gateway.outputs()))
        self.assertIsNone(self.plan(survey))

    def test_malformed_calls_count_in_the_order_of_the_reply(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_benchmarks", "{not json"),
                       ("set_benchmarks", "{not json"),
                       ("set_section", {"code": "XA", "include": False})]),
            ("text", "never sent")], "off")
        # Two malformed calls, then a refused call: 3 in a row.
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual("flag  " + plan_agent.STUCK, self.block(lines)[0])

    def test_an_accepted_call_between_malformed_calls_resets_the_count(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("calls", [("set_benchmarks", "{not json"),
                       ("set_benchmarks", "{not json"),
                       ("list_section_variables", {"code": "MIG"})]),
            ("calls", [("set_benchmarks", "{not json"),
                       ("set_benchmarks", "{not json")]),
            ("calls", [("set_benchmarks", {"fetch": False})]),
            ("text", "The fetch is off.")], "off")
        self.assertEqual(4, len(gateway.requests))
        block = self.block(lines)
        self.assertEqual("The fetch is off.", block[0])
        self.assertNotIn("flag  " + plan_agent.STUCK, block)
        self.assertIn("ok    the benchmark fetch is off (you asked)", block)

    def test_a_lost_chain_retries_with_the_page_facts(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([("text", "One."), ("text", "Two."),
                                       ("text", "Three.")])
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        session = self.session(survey)
        with agent_fakes.connected(gateway):
            session.turn("q1", screen)
            # The gateway forgets the chain between two answers.
            gateway.store.clear()
            session.turn("q2", screen)
            session.turn("q3", screen)
        self.assertEqual(1, len(gateway.rejections))
        self.assertEqual(4, len(gateway.requests))
        retry = gateway.requests[2]
        self.assertIsNone(retry["previous_response_id"])
        self.assertEqual(1, len(retry["input"]))
        sent = retry["input"][0]["content"]
        self.assertTrue(sent.startswith("The page facts (JSON"), sent[:60])
        self.assertTrue(sent.endswith("The person typed:\nq2"))
        rules = [number for number, line in enumerate(lines)
                 if line == RULE]
        # The rejected request has no usage, so the token line counts
        # the retry alone.
        self.assertEqual(["Two.", "this reply: 1,000 input tokens, 50 "
                          "output tokens", plan_agent.WORKING, ""],
                         lines[rules[1] + 1:rules[2]])
        # The model saw the facts in the retry, so the next turn sends
        # the typed text alone on the new chain.
        self.assertEqual([{"role": "user", "content": "q3"}],
                         gateway.requests[3]["input"])
        self.assertIsNotNone(gateway.requests[3]["previous_response_id"])

    def test_a_damaged_plan_file_at_the_retry_sends_no_retry(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([("text", "One."), ("text", "never")])
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        session = self.session(survey)
        real = plan_agent.page_facts
        count = {"n": 0}
        path = plan_choices.plan_file(survey)

        def facts(*args, **kwargs):
            count["n"] += 1
            if count["n"] == 3:
                # The retry reads the facts a third time: the file is
                # damaged now.
                raise plan_choices.PlanFileError(path, "it is not JSON")
            return real(*args, **kwargs)

        with agent_fakes.connected(gateway), \
                mock.patch.object(plan_agent, "page_facts",
                                  side_effect=facts):
            session.turn("q1", screen)
            gateway.store.clear()
            before = len(lines)
            session.turn("q2", screen)
        # One request for q1, one refused request for q2, and no retry.
        self.assertEqual(2, len(gateway.requests))
        self.assertEqual(3, count["n"])
        # The refused request has no usage, so the turn prints only the
        # live line. The page prints the one sentence after it.
        self.assertEqual([plan_agent.WORKING], lines[before:])

    def test_a_cut_off_reply_prints_one_line_and_runs_nothing(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("cut", [("set_benchmarks", {"fetch": False})]),
            ("text", "Ask again.")], "fetch off", "again")
        first = lines[:lines.index(RULE) + 3]
        self.assertEqual(["flag  " + plan_agent.CUT_OFF,
                          "this reply: 1,000 input tokens, 50 output "
                          "tokens"], first[-2:])
        self.assertIsNone(self.plan(survey))
        # The turn ended at the cut: the second request is the next
        # typed answer, and it carries the answer of the cut-off call.
        self.assertEqual(2, len(gateway.requests))
        self.assertEqual([], gateway.rejections)
        self.assertEqual(["fetch off", "again"],
                         [text.split("\n")[-1]
                          for text in gateway.user_texts()])
        self.assertIn("was not executed", gateway.outputs()[0])
        self.assertEqual("Ask again.", self.block(lines)[0])

    def test_a_cut_off_text_prints_one_line(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [
            ("cut_text", "The plan has")], "explain the plan")
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual("flag  " + plan_agent.CUT_OFF, self.block(lines)[0])
        self.assertNotIn("The plan has", lines)

    def test_an_empty_reply_prints_one_line(self):
        survey = self.survey()
        lines, gateway, _ = self.turns(survey, [("empty",)], "hello")
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual("flag  " + plan_agent.EMPTY, self.block(lines)[0])

    def test_no_usage_gives_no_token_line(self):
        survey = self.survey()
        lines, _, _ = self.turns(survey, [("text", "Hello.")], "hello",
                                 usage=False)
        self.assertEqual(["Hello."], self.block(lines))

    def test_the_reply_prints_no_escape_sequence(self):
        survey = self.survey()
        lines, _, _ = self.turns(survey, [
            ("text", "Line \x1b[31mred\x1b[0m one.\n\nLine two.")], "hi")
        self.assertEqual(["Line red one.", "", "Line two.",
                          "this reply: 1,000 input tokens, 50 output "
                          "tokens"], self.block(lines))


class ConnectionTests(_Agent):

    def one_turn(self, survey, **patches):
        import wb_auth  # noqa: PLC0415

        gateway = agent_fakes.Gateway([("text", "never")])
        lines: list[str] = []
        with agent_fakes.connected(gateway) as client:
            for name, value in patches.items():
                patcher = mock.patch.object(wb_auth, name, **value)
                patcher.start()
                self.addCleanup(patcher.stop)
            self.session(survey).turn("hello", plan_page.Screen(
                say=lines.append))
        return lines, gateway, client

    def test_no_team_name_makes_no_call(self):
        survey = self.survey()
        lines, gateway, client = self.one_turn(
            survey, team_name={"return_value": ""})
        self.assertEqual(["", RULE, "flag  " + plan_agent.NO_TEAM], lines)
        self.assertEqual(0, client.call_count)
        self.assertEqual([], gateway.requests)

    def test_a_refused_sign_in(self):
        import wb_auth  # noqa: PLC0415

        survey = self.survey()
        cases = (
            (wb_auth.CompanyAuthError("the bank sign-in failed (Boom: x)."),
             plan_agent.SIGN_IN),
            (wb_auth.GatewayAddressError("MAIFACTORY_BASE_URL was "
                                         "refused"), plan_agent.ADDRESS),
            (wb_auth.CompanyAuthError("the itsai package is not "
                                      "installed."),
             plan_agent.NO_PACKAGE.format(package="itsai")))
        for error, line in cases:
            with self.subTest(line=line):
                lines, gateway, _ = self.one_turn(
                    survey, company_client={"side_effect": error})
                # The live line starts before the sign-in.
                self.assertEqual([plan_agent.WORKING, "", RULE,
                                  "flag  " + line], lines)
                self.assertEqual([], gateway.requests)

    def test_a_module_that_does_not_load(self):
        survey = self.survey()
        lines: list[str] = []
        with mock.patch.dict(sys.modules, {"wb_auth": None}):
            self.session(survey).turn("hello", plan_page.Screen(
                say=lines.append))
        self.assertEqual(["", RULE, "flag  " + plan_agent.CANNOT_LOAD.format(
            name="ModuleNotFoundError")], lines)

    def test_a_damaged_plan_file_stops_the_turn_before_a_call(self):
        # CHANGED (2026-09-26, milestone 1): the turn printed the agent
        # rule and the FAIL sentence. The page then printed the same
        # sentence again (the checker's finding). Now the turn prints
        # nothing, and the page prints the one sentence
        # (CommandTests.test_a_plan_file_damaged_before_an_answer_*).
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{", encoding="utf-8")
        lines, gateway, session = self.turns(survey, [("text", "never")],
                                             "hi")
        self.assertEqual([], lines)
        self.assertEqual([], gateway.requests)
        # No sign-in happened: the session built no runner.
        self.assertIsNone(session.runner)
        self.assertEqual("{", path.read_text(encoding="utf-8"))

    def test_a_gateway_error_prints_one_line_and_keeps_the_session(self):
        import protocol_fakes  # noqa: PLC0415

        survey = self.survey()
        gateway = agent_fakes.Gateway([
            ("error", protocol_fakes.InternalServerError("down")),
            ("text", "Back.")])
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        session = self.session(survey)
        with agent_fakes.connected(gateway) as client:
            session.turn("hello", screen)
            self.assertEqual(["flag  " + plan_agent.GATEWAY_ERROR.format(
                name="InternalServerError")], self.block(lines))
            session.turn("hello again", screen)
        self.assertEqual(["Back.", "this reply: 1,000 input tokens, 50 "
                          "output tokens"], self.block(lines))
        self.assertEqual(1, client.call_count)
        self.assertEqual(2, len(gateway.requests))

    def test_the_next_answer_tries_the_connection_again(self):
        import wb_auth  # noqa: PLC0415

        survey = self.survey()
        session = self.session(survey)
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        gateway = agent_fakes.Gateway([("text", "Hello.")])
        with agent_fakes.connected(gateway):
            with mock.patch.object(wb_auth, "team_name", return_value=""):
                session.turn("hello", screen)
            session.turn("hello", screen)
        self.assertEqual("flag  " + plan_agent.NO_TEAM, lines[2])
        self.assertEqual("Hello.", self.block(lines)[0])
        # The first turn sent nothing, so the facts go with the second.
        self.assertTrue(gateway.user_texts()[0].startswith(
            "The page facts (JSON"))

    def test_the_facts_go_out_after_a_failed_sign_in(self):
        import wb_auth  # noqa: PLC0415

        survey = self.survey()
        session = self.session(survey)
        lines: list[str] = []
        screen = plan_page.Screen(say=lines.append)
        gateway = agent_fakes.Gateway([("text", "Hello.")])
        with agent_fakes.connected(gateway):
            with mock.patch.object(
                    wb_auth, "company_client",
                    side_effect=wb_auth.CompanyAuthError("sign-in failed")):
                session.turn("hello", screen)
            session.turn("hello again", screen)
        self.assertIn("flag  " + plan_agent.SIGN_IN, lines)
        self.assertEqual(1, len(gateway.user_texts()))
        self.assertTrue(gateway.user_texts()[0].startswith(
            "The page facts (JSON"))
        self.assertTrue(gateway.user_texts()[0].endswith("hello again"))


# ---------------------------------------------------------------------------
# the command: the agent between two pages, Ctrl-C, a new session
# ---------------------------------------------------------------------------


class CommandTests(_Agent):

    def run_command(self, survey, gateway, *answers):
        held: list[str] = []
        queue = list(answers)

        def ask(shown: str) -> str:
            answer = queue.pop(0) if queue else None
            if answer is None:
                held.append(shown)
                raise EOFError
            held.append(shown + answer)
            return answer

        with agent_fakes.connected(gateway) as client:
            code = harmonize.run(survey, gld_schema=self.schema, ask=ask,
                                 say=held.append)
        return code, held, client

    def test_the_page_shows_again_with_the_change(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([
            ("calls", [("set_section", {"code": "MIG", "include": False})]),
            ("text", "The run skips MIG.")])
        code, held, _ = self.run_command(survey, gateway, "skip MIG", "yes")
        self.assertEqual(0, code)
        first = held.index(PROMPT + "skip MIG")
        self.assertEqual([plan_agent.WORKING, "", RULE, "The run skips MIG.",
                          "this reply: 2,000 input tokens, 100 output "
                          "tokens",
                          "ok    the run skips the section MIG (migration) "
                          "(you asked)", "", BOX],
                         held[first + 1:first + 9])
        self.assertIn("       The run skips the section migration. You "
                      "chose it.", held[first:])
        self.assertEqual(PROMPT + "yes", held[-1])

    def test_one_session_per_page_and_a_new_one_per_command(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([("text", "One."), ("text", "Two."),
                                       ("text", "Three.")])
        _, _, client = self.run_command(survey, gateway, "a", "b", "yes")
        self.assertEqual(1, client.call_count)
        self.assertEqual(2, len(gateway.requests))
        self.assertIsNotNone(gateway.requests[1]["previous_response_id"])
        _, _, client = self.run_command(survey, gateway, "c", "yes")
        self.assertIsNone(gateway.requests[2]["previous_response_id"])
        self.assertTrue(gateway.user_texts()[2].startswith("The page facts "
                                                           "(JSON"))

    def test_ctrl_c_in_a_turn_shows_the_saved_change_then_nothing_ran(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([
            ("calls", [("set_benchmarks", {"fetch": False})]),
            ("interrupt",)])
        code, held, _ = self.run_command(survey, gateway, "fetch off")
        self.assertEqual(130, code)
        self.assertEqual([PROMPT + "fetch off", plan_agent.WORKING,
                          "ok    the benchmark fetch is off (you asked)",
                          "Nothing ran."], held[-4:])
        self.assertFalse(self.plan(survey)["choices"]["benchmark_fetch"])

    def test_an_empty_line_makes_no_model_call(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([("text", "never")])
        code, held, client = self.run_command(survey, gateway, "", "   ",
                                              "yes")
        self.assertEqual(0, code)
        self.assertEqual(0, client.call_count)
        self.assertEqual([], gateway.requests)
        self.assertNotIn(plan_agent.WORKING, held)

    def test_a_damaged_plan_file_in_a_turn_makes_no_model_call(self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        gateway = agent_fakes.Gateway([
            ("calls", [("set_benchmarks", {"fetch": False})]),
            ("run", lambda: path.write_text("{", encoding="utf-8"),
             ("text", "The fetch is off.")),
            ("text", "never")])
        code, held, _ = self.run_command(survey, gateway, "fetch off",
                                         "and now?")
        # The first turn saved the change. The file broke before the
        # turn ended, so the screen claims nothing, and the page stops
        # with the one sentence.
        self.assertEqual(1, code)
        self.assertEqual(["The fetch is off.",
                          "this reply: 2,000 input tokens, 100 output "
                          "tokens",
                          f"FAIL  The plan file {path} is damaged; fix it "
                          "or remove it, then run the command again."],
                         self.block(held))
        self.assertEqual(2, len(gateway.requests))

    def test_a_plan_file_damaged_before_an_answer_prints_one_sentence(
            self):
        survey = self.survey()
        path = plan_choices.plan_file(survey)
        gateway = agent_fakes.Gateway([("text", "Hello."),
                                       ("text", "never")])
        held: list[str] = []
        answers = ["hi", "and now?"]

        def ask(shown: str) -> str:
            answer = answers.pop(0)
            if answer == "and now?":
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("{", encoding="utf-8")
            held.append(shown + answer)
            return answer

        with agent_fakes.connected(gateway):
            code = harmonize.run(survey, gld_schema=self.schema, ask=ask,
                                 say=held.append)
        sentence = (f"FAIL  The plan file {path} is damaged; fix it or "
                    "remove it, then run the command again.")
        self.assertEqual(1, code)
        self.assertEqual(1, held.count(sentence))
        self.assertEqual([PROMPT + "and now?", sentence], held[-2:])
        self.assertEqual(1, len(gateway.requests))
        self.assertEqual("{", path.read_text(encoding="utf-8"))

    def test_the_end_of_input_after_a_turn(self):
        survey = self.survey()
        gateway = agent_fakes.Gateway([("text", "Hello.")])
        code, held, _ = self.run_command(survey, gateway, "hi")
        self.assertEqual(0, code)
        self.assertEqual([PROMPT, "Nothing ran."], held[-2:])


# ---------------------------------------------------------------------------
# no data value leaves the machine or reaches a saved file
# ---------------------------------------------------------------------------


def _snapshot(root: Path) -> dict[str, tuple[int, int]]:
    held = {}
    for path in sorted(root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            stat = path.stat()
            held[str(path)] = (stat.st_size, stat.st_mtime_ns)
    return held


class ValueFreeTests(_Agent):

    def test_no_sentinel_reaches_a_file_the_gateway_or_the_screen(self):
        survey = self.survey()
        relative = f"{fx.MASTER}/Data/Stata/LFS_Work_2024.dta"
        write_dta(survey / relative, sentinel=True)
        prep = (fx.work_folder(survey) / "harmonization-prep" / "assembly"
                / "assembled.dta")
        write_dta(prep, sentinel=True)
        before = _snapshot(self.root)
        gateway = agent_fakes.Gateway([
            ("calls", [("set_dataset", {"path": relative}),
                       ("list_section_variables", {"code": "LAB"}),
                       ("set_questionnaire", {"slug": "lfs-refusal-sheet",
                                              "include": False})]),
            ("text", f"Done. {MODEL_WORDS}"),
            ("calls", [("set_dataset", {"path": "LFS_Work_2024.dta"}),
                       ("reset_dataset", {}),
                       ("set_benchmarks", {"fetch": False}),
                       ("set_section", {"code": "EDU", "include": False})]),
            ("text", f"Changed. {MODEL_WORDS}"),
            ("text", f"The dataset has 3 rows. {MODEL_WORDS}")])
        stream = fx.Capture(tty=True)
        answers = [f"use the work file {TYPED_WORDS}",
                   f"go back and skip EDU {TYPED_WORDS}",
                   f"what is in the dataset? {TYPED_WORDS}", "yes"]

        def ask(shown: str) -> str:
            answer = answers.pop(0)
            stream.write(shown + answer + "\n")
            return answer

        with agent_fakes.connected(gateway):
            code = harmonize.run(survey, gld_schema=self.schema, ask=ask,
                                 stream=stream)
        self.assertEqual(0, code)
        self.assertEqual([], gateway.rejections)
        after = _snapshot(self.root)
        written = [path for path, stamp in after.items()
                   if before.get(path) != stamp]
        self.assertIn(str(plan_choices.plan_file(survey)), written)
        self.assertIn(str(self.root / "ledger.json"), written)
        for path in written:
            data = Path(path).read_bytes()
            for word in (DATA_VALUE, VALUE_LABEL, MODEL_WORDS, TYPED_WORDS):
                with self.subTest(path=path, word=word):
                    self.assertNotIn(word.encode(), data)
        sent = gateway.sent()
        screen = stream.getvalue()
        for word in (DATA_VALUE, VALUE_LABEL):
            self.assertNotIn(word, sent)
            self.assertNotIn(word, screen)
        # The check has teeth: the typed words did go to the gateway,
        # and the model words did reach the screen.
        self.assertIn(TYPED_WORDS, sent)
        self.assertIn(MODEL_WORDS, screen)


# ---------------------------------------------------------------------------
# the size of what the model gets
# ---------------------------------------------------------------------------


def _encoding():
    """tiktoken o200k_base from its local cache, or None. The module's
    refusing socket keeps it from a download."""
    try:
        import tiktoken  # noqa: PLC0415

        return tiktoken.get_encoding("o200k_base")
    except Exception:  # noqa: BLE001 - no tokenizer on this machine
        return None


class SizeTests(_Agent):

    def test_the_geo_shaped_opening_is_under_2000_tokens(self):
        encoding = _encoding()
        if encoding is None:
            self.skipTest("tiktoken o200k_base is not available offline")
        survey = self.survey("prepped")
        facts = plan_agent.page_facts(survey, self.schema)
        opening = plan_agent.opening(facts, "what is in LAB?")
        self.assertLess(len(encoding.encode(opening)), 2000)

    def test_the_system_text_is_about_300_tokens(self):
        encoding = _encoding()
        if encoding is None:
            self.skipTest("tiktoken o200k_base is not available offline")
        self.assertLess(len(encoding.encode(plan_agent.SYSTEM)), 400)


if __name__ == "__main__":
    unittest.main()
