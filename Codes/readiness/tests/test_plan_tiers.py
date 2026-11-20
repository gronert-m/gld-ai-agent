"""Tests for the two tiers of the plan stage's tools.

The owner approved the tiers on 2026-09-28: "Yes, that looks good! Lets
do it". The plan chat sends the model 7 tier-1 tools with their full
definitions, and describe_tool and call_tool. The other 56 tools of the
stage are on a menu in the system text. call_tool runs a menu tool
through the same dispatch as a direct call. These tests prove that the
plan stage sends 9 tools, that the menu lists each menu tool once, that
each menu tool can be described and called with the answer of a direct
call, that a gated tool still asks for its typed yes, and that bad
arguments stop before the dispatch.

No model, no network, no git and no real Stata. The survey is the THA
fixture after one prep run with the fake Stata (prep_run.py). A fake
git and a fake data-check answer where a tool would start them. Every
name, text and question in here is invented.
"""
from __future__ import annotations

import collections
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import prep_run  # noqa: E402 - puts readiness and assembly on the path

import code_change  # noqa: E402
import prep_tools  # noqa: E402
import readiness_chat as rc  # noqa: E402
import survey_board  # noqa: E402
import survey_tools  # noqa: E402

# The owner's list of 2026-09-28, written out here a second time, so a
# change to the constants in readiness_chat.py fails this test.
# CHANGED (2026-10-02, the ready-items build): tier 1 gains the three file
# verbs and the four assembly tools, so it holds 14 tools, the plan stage
# sends 16, and the menu holds 49. The owner: "Can the harmonization agent
# (the one in the beginning) be given authority to change the
# questionnaire or the assembled data when i ask it to do it?" The
# "Change the assembly" group is gone from the menu, and "Documents and
# files" loses rename_file, move_file and copy_file. The plan stage still
# mounts the same 63 tools; none is removed.
MOVED_TO_TIER_ONE = {"move_file", "copy_file", "rename_file",
                     "set_assembly_step", "set_merge_keep",
                     "write_assembly_do", "run_assembly_do"}
OWNER_TIER_ONE = {"read_assembly_plan", "read_classification",
                  "describe_datasets", "describe_dataset", "measure_key",
                  "list_problems", "read_report"} | MOVED_TO_TIER_ONE
# CHANGED (2026-10-01, copy_file): the "Documents and files" group gains
# copy_file after move_file, so the menu holds 55 tools and the plan stage
# mounts 62. The owner approved the tool: "yes" to "Shall I build the prep
# fix and copy_file together", and "No let me copy data files, stop being
# so strict". Each count assertion rises by one tool; none is removed.
# CHANGED (2026-10-02, write_readme): the "Documents and files" group gains
# write_readme after copy_file, so the menu holds 56 tools and the plan
# stage mounts 63. The owner: "Can you also let it create or edit a
# readme.txt just to document things? i meant that for all agents". Each
# count assertion rises by one tool; none is removed.
# CHANGED (2026-10-07, calculation tool): the "Look at the data" group
# gains run_calculation after variable_profile, so the menu holds 50 tools
# and the plan stage mounts 64. The owner: "We need that for sure and maybe
# we should prioritize that before the others". Each count assertion rises
# by one tool; none is removed. ARGUMENTS gains run_calculation with code
# that has a calculation flag, so the keyboard's no gives the same answer
# to the direct call and to call_tool.
# CHANGED (2026-11-20, flagged code runs): the "Look at the data" group
# gains stop_calculation after run_calculation, so the menu holds 51 tools
# and the plan stage mounts 65. Each count assertion rises by one tool;
# none is removed. The flagged code of ARGUMENTS now runs with no question,
# so the keyboard's no no longer stops it, and the direct call and
# call_tool both run it. The two answers then differ only in the run time
# of their first line, so the comparison takes that time out
# (without_run_time). The owner, 2026-11-16: "rc25 should change all
# involving calculation, so thats for all chats!!"
OWNER_MENU = {
    "Keys and duplicates": ["explain_duplicates", "compare_columns",
                            "measure_link", "read_duplicate_rules",
                            "set_duplicate_rules"],
    "Look at the data": ["value_shapes", "profile_dataset",
                         "compare_datasets", "tabulate_column",
                         "preview_rows", "variable_profile",
                         "run_calculation", "stop_calculation"],
    "Documents and files": ["list_files", "read_document",
                            "search_document", "inspect_file", "file_hash",
                            "write_readme", "create_folder",
                            "split_pdf", "merge_pdfs", "convert_document",
                            "promote_doc", "apply_proposed_action",
                            "convert_nesstar_to_dta"],
    "Readiness and reports": ["read_run_log", "read_proposals",
                              "log_proposal", "waive", "revoke_waiver",
                              "rerun_check", "run_doc_check", "diff_reports",
                              "assess_readiness", "survey_board",
                              "apply_label_proposals"],
    "GLD rules and audits": ["read_contract", "analyze_gld_classification",
                             "audit_gld_variable_coding", "run_gld_audit"],
    "The pipeline's own code": ["start_code_change", "read_code_file",
                                "write_code_file", "replace_code_text",
                                "list_code_changes", "run_code_tests",
                                "propose_code_change", "merge_code_change",
                                "read_pipeline_file", "search_pipeline"],
}
OWNER_MENU_NAMES = [name for names in OWNER_MENU.values() for name in names]

DTA = "THA_2004_LFS_V01_M/Data/Stata/lfs461.dta"
XWALK = "THA_2004_LFS_V01_M/Data/Stata/changwad_subnatid2_prev.dta"
DOC = "THA_2004_LFS_V01_M/Doc/Questionnaires/THA_2004_LFS_invented.txt"
TECHNICAL = "THA_2004_LFS_V01_M/Doc/Technical"
NEW_FOLDER = "THA_2004_LFS_V01_M/Data/Original"

def without_run_time(name: str, text):
    """The answer of a tool with the run time of a calculation taken out.
    The first line of a run_calculation answer ends with the seconds of the
    run, for example "python, a.dta, 5 rows, 3 columns, 0.4 s", and two
    runs of the same code take different times."""
    if name != "run_calculation" or not isinstance(text, str):
        return text
    first, _, rest = text.partition("\n")
    return re.sub(r", \d+\.\d s$", ", <seconds> s", first) + "\n" + rest


# Arguments that match the schema of each menu tool.
ARGUMENTS = {
    "set_assembly_step": {"action": "set_key",
                          "dataset": "changwad_subnatid2_prev.dta",
                          "key": ["cwd"], "using_key": ["subnatid2"]},
    "set_merge_keep": {"step": 1, "keep": "3"},
    "write_assembly_do": {},
    "run_assembly_do": {},
    "explain_duplicates": {"dataset": "lfs461.dta", "key": ["ea", "hhno"]},
    "compare_columns": {"file_a": "lfs461.dta",
                        "file_b": "changwad_subnatid2_prev.dta",
                        "column": "cwd", "column_b": "subnatid2"},
    "measure_link": {"file_a": "lfs461.dta", "columns_a": ["cwd"],
                     "file_b": "changwad_subnatid2_prev.dta",
                     "columns_b": ["subnatid2"]},
    "read_duplicate_rules": {},
    "set_duplicate_rules": {"dataset": "lfs461.dta",
                            "rules": [{"rule": "drop_exact"}],
                            "nature": "invented", "reason": "invented"},
    "value_shapes": {"path": DTA, "column": "remark"},
    "profile_dataset": {"path": DTA},
    "compare_datasets": {"path_a": DTA, "path_b": XWALK},
    "tabulate_column": {"path": DTA, "column": "sex"},
    "preview_rows": {"path": DTA},
    "variable_profile": {"path": DTA, "variables": ["sex", "age"]},
    "run_calculation": {"path": DTA, "code": "df.head().to_csv('out.csv')"},
    "stop_calculation": {},
    "list_files": {"subfolder": "THA_2004_LFS_V01_M/Data/Stata"},
    "read_document": {"path": DOC},
    "search_document": {"path": DOC, "phrase": "household"},
    "inspect_file": {"path": DOC},
    "file_hash": {"path": DOC},
    "rename_file": {"path": DOC, "new_name": "THA_2004_LFS_renamed.txt"},
    "move_file": {"path": DOC, "destination": TECHNICAL},
    "copy_file": {"path": DOC, "destination": TECHNICAL},
    "write_readme": {"text": "An invented note.", "mode": "create"},
    "create_folder": {"path": NEW_FOLDER},
    "split_pdf": {"path": DOC, "pages": "1", "new_name": "part.pdf"},
    "merge_pdfs": {"paths": [DOC, DOC], "new_name": "joined.pdf"},
    "convert_document": {"path": DOC},
    "promote_doc": {},
    "apply_proposed_action": {"number": 1},
    "convert_nesstar_to_dta": {
        "input_path": "THA_2004_LFS_V01_M/Data/Original/invented.Nesstar"},
    "read_run_log": {"which": "data", "last_n": 5},
    "read_proposals": {},
    "log_proposal": {"title": "An invented proposal",
                     "proposal": "An invented body."},
    "waive": {"target": DTA, "reason": "an invented reason"},
    "revoke_waiver": {"target": DTA},
    "rerun_check": {},
    "run_doc_check": {},
    "diff_reports": {},
    "assess_readiness": {},
    "survey_board": {},
    "apply_label_proposals": {"numbers": ""},
    "read_contract": {"which": "naming"},
    "analyze_gld_classification": {"classification": "isic",
                                   "codes": ["0111", "111"]},
    "audit_gld_variable_coding": {"variable": "weight"},
    "run_gld_audit": {"checks": ["naming"]},
    "start_code_change": {"branch": "fix-invented-typo",
                          "reason": "an invented request"},
    "read_code_file": {"path": "README.md"},
    "write_code_file": {"path": "invented.txt", "content": "invented"},
    "replace_code_text": {"path": "README.md", "old_text": "a",
                          "new_text": "b"},
    "list_code_changes": {},
    "run_code_tests": {},
    "propose_code_change": {"title": "An invented title",
                            "description": "invented"},
    "merge_code_change": {"pull_request": 1,
                          "target_branch": "harmonization-2"},
    "read_pipeline_file": {"path": "Codes/readiness/readiness_chat.py",
                           "max_lines": 5},
    "search_pipeline": {"text": "PLAN_TIER_ONE",
                        "glob": "Codes/readiness/readiness_chat.py"},
}


class FrozenClock(datetime):
    """The clock of the survey board: one fixed time, so the board of a
    direct call and the board through call_tool carry the same time."""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 9, 28, 12, 0, tzinfo=timezone.utc)


class Keyboard:
    """The person at the keyboard: one answer for every question, and a
    record of each question."""

    def __init__(self, answer: str) -> None:
        self.answer = answer
        self.questions: list[str] = []

    def __call__(self, prompt: str = "") -> str:
        self.questions.append(str(prompt))
        return self.answer


class _Plan(unittest.TestCase):
    """The THA survey after one prep run, and the plan stage's tools."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls._tmp.cleanup)
        root = Path(cls._tmp.name).resolve()
        environment = mock.patch.dict(os.environ, {
            "GLD_READINESS_CONFIG": str(root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(root / "ledger.json")})
        environment.start()
        cls.addClassCleanup(environment.stop)
        cls.survey = prep_run.build_survey(root / "surveys")
        cls.exe = prep_run.fake_stata(root / "fake")
        outcome = prep_run.run_prep(cls.survey, exe=cls.exe)
        assert outcome["code"] == 0, outcome["errors"]
        cls.metadata = prep_run.readiness_folder(cls.survey) / "metadata"
        cls.prep_dir = prep_run.prep_folder(cls.survey)
        doc = cls.survey / DOC
        doc.parent.mkdir(parents=True)
        doc.write_text("An invented questionnaire.\nAsk each household "
                       "member the age.\n", encoding="utf-8")
        (cls.survey / TECHNICAL).mkdir(parents=True)

    def mount(self):
        """The plan stage's tools and dispatch, then its two tiers."""
        tools, dispatch = rc.build_tools(
            self.metadata, None, survey_root=self.survey, stage="plan",
            code_changes=True, prep_dir=self.prep_dir)
        sent, tiered, menu = rc.plan_tiers(tools, dispatch)
        return tools, dispatch, sent, tiered, menu

    def fakes(self, stack: ExitStack, answer: str = "no") -> Keyboard:
        """The fakes for git, Stata, data-check and the board's clock, one
        keyboard answer for ui.ask and for input(), and a closed screen."""
        keyboard = Keyboard(answer)
        git_calls: list = []

        def fake_git(git, args, cwd, **kwargs):
            git_calls.append(list(args))
            return subprocess.CompletedProcess(args, 0, "", "")

        def fake_check(command, **kwargs):
            return subprocess.CompletedProcess(command, 0,
                                               "fake data-check summary", "")

        def no_child(*args, **kwargs):
            raise AssertionError("the doc check started a child process")

        fake_subprocess = SimpleNamespace(
            run=fake_check, Popen=no_child, PIPE=subprocess.PIPE,
            TimeoutExpired=subprocess.TimeoutExpired)
        stack.enter_context(mock.patch.object(code_change, "find_git",
                                              return_value="fake-git"))
        stack.enter_context(mock.patch.object(code_change.Git, "run",
                                              fake_git))
        stack.enter_context(mock.patch.object(
            prep_tools.PrepTools, "_stata_exe", return_value=self.exe))
        stack.enter_context(mock.patch.object(survey_tools, "subprocess",
                                              fake_subprocess))
        stack.enter_context(mock.patch.object(survey_board, "datetime",
                                              FrozenClock))
        stack.enter_context(mock.patch.object(rc.ui, "ask", keyboard))
        stack.enter_context(mock.patch.object(
            sys, "stdin", io.StringIO(f"{answer}\n" * 500)))
        stack.enter_context(redirect_stdout(io.StringIO()))
        self.git_calls = git_calls
        return keyboard


# ---------------------------------------------------------------------------
# the tiers and the menu
# ---------------------------------------------------------------------------


class TierTests(_Plan):

    def test_the_constants_hold_the_owners_list(self):
        self.assertEqual(OWNER_TIER_ONE, set(rc.PLAN_TIER_ONE))
        self.assertEqual(14, len(rc.PLAN_TIER_ONE))
        self.assertEqual({name: group for group, names in OWNER_MENU.items()
                          for name in names}, rc.PLAN_MENU_GROUPS)
        self.assertEqual(list(OWNER_MENU), list(dict.fromkeys(
            rc.PLAN_MENU_GROUPS.values())))
        self.assertEqual(51, len(rc.PLAN_MENU_GROUPS))
        self.assertFalse(OWNER_TIER_ONE & set(rc.PLAN_MENU_GROUPS))

    def test_the_plan_stage_sends_exactly_nine_tools(self):
        tools, _, sent, _, _ = self.mount()
        self.assertEqual(65, len(tools))
        self.assertEqual(OWNER_TIER_ONE | set(OWNER_MENU_NAMES),
                         {tool["name"] for tool in tools})
        self.assertEqual(16, len(sent))
        self.assertEqual([tool for tool in tools
                          if tool["name"] in OWNER_TIER_ONE], sent[:14])
        self.assertEqual([rc.DESCRIBE_TOOL, rc.CALL_TOOL], sent[14:])

    def test_every_sent_schema_has_an_object_root(self):
        _, _, sent, _, _ = self.mount()
        for tool in sent:
            with self.subTest(tool=tool["name"]):
                schema = tool["input_schema"]
                self.assertEqual("object", schema["type"])
                self.assertIsInstance(schema["properties"], dict)
                self.assertIsInstance(schema["required"], list)
                self.assertLessEqual(set(schema["required"]),
                                     set(schema["properties"]))
        for tool in (rc.DESCRIBE_TOOL, rc.CALL_TOOL):
            with self.subTest(tool=tool["name"]):
                self.assertIs(False,
                              tool["input_schema"]["additionalProperties"])
        self.assertEqual(["name", "arguments"],
                         rc.CALL_TOOL["input_schema"]["required"])
        self.assertEqual(["name"],
                         rc.DESCRIBE_TOOL["input_schema"]["required"])

    def test_the_menu_lists_every_menu_tool_once(self):
        tools, _, _, _, menu = self.mount()
        lines = menu.strip("\n").splitlines()
        self.assertEqual(rc.MENU_HEADING, lines[0])
        listed = [line[2:].split(":", 1)[0] for line in lines
                  if line.startswith("- ")]
        self.assertEqual(51, len(listed))
        self.assertEqual(collections.Counter(OWNER_MENU_NAMES),
                         collections.Counter(listed))
        groups = [line[:-1] for line in lines[1:] if not line.startswith("- ")]
        self.assertEqual(list(OWNER_MENU), groups)
        descriptions = {tool["name"]: tool["description"] for tool in tools}
        for line in lines:
            if line.startswith("- "):
                name, text = line[2:].split(": ", 1)
                with self.subTest(tool=name):
                    self.assertEqual(rc._menu_sentence(descriptions[name]),
                                     text)
                    self.assertLessEqual(
                        len(text.removesuffix(" ...").split()), 15)
        self.assertEqual(menu, rc.plan_menu(
            [tool for tool in tools if tool["name"] not in OWNER_TIER_ONE]))

    def test_the_menu_line_is_the_first_sentence_cut_to_fifteen_words(self):
        self.assertEqual("Read one file.",
                         rc._menu_sentence("Read one file. Then more."))
        self.assertEqual("Read one file.pdf now.",
                         rc._menu_sentence("Read one file.pdf now. More."))
        long = " ".join(f"w{number}" for number in range(20)) + "."
        self.assertEqual(" ".join(f"w{number}" for number in range(15))
                         + " ...", rc._menu_sentence(long))

    def test_a_tool_in_no_group_goes_to_other_tools(self):
        """A new prep tool shows on the menu with no extra work, and the
        two menu tools serve it."""
        new = {"name": "invented_new_tool",
               "description": "Count the invented things. More words.",
               "input_schema": {"type": "object",
                                "properties": {"n": {"type": "integer"}},
                                "required": ["n"]}}
        tier = {"name": "measure_key", "description": "Tier one.",
                "input_schema": {"type": "object", "properties": {},
                                 "required": []}}
        calls = []

        def dispatch(name, args):
            calls.append((name, args))
            return f"answer of {name}"

        sent, tiered, menu = rc.plan_tiers([tier, new], dispatch)
        self.assertEqual(["measure_key", "describe_tool", "call_tool"],
                         [tool["name"] for tool in sent])
        self.assertTrue(menu.endswith(
            "\nOther tools:\n- invented_new_tool: Count the invented "
            "things."), menu)
        self.assertEqual({"name": "invented_new_tool",
                          "description": new["description"],
                          "parameters": new["input_schema"]},
                         json.loads(tiered("describe_tool",
                                           {"name": "invented_new_tool"})))
        self.assertEqual("answer of invented_new_tool", tiered(
            "call_tool", {"name": "invented_new_tool",
                          "arguments": {"n": 2}}))
        self.assertEqual([("invented_new_tool", {"n": 2})], calls)

    def test_no_menu_tool_gives_no_menu(self):
        self.assertEqual("", rc.plan_menu([]))

    def test_the_plan_note_sends_a_menu_tool_to_describe_tool(self):
        note = " ".join(rc.PLAN_STAGE_NOTE.split())
        self.assertIn("Read a menu tool with describe_tool before you run "
                      "it with call_tool.", note)

    def test_the_plan_note_says_how_to_change_the_files_and_the_data(self):
        """The owner, 2026-10-02, asked that the planning agent change the
        questionnaire or the assembled data when the person asks."""
        note = " ".join(rc.PLAN_STAGE_NOTE.split())
        self.assertIn("To change a questionnaire file or the assembled "
                      "data, use move_file, copy_file, rename_file, "
                      "set_assembly_step, set_merge_keep, write_assembly_do "
                      "or run_assembly_do. The assembly plan and a new Stata "
                      "run make the new data, and the agents that used the "
                      "old data run again. Say so before the typed yes.", note)
        for name in MOVED_TO_TIER_ONE:
            with self.subTest(tool=name):
                self.assertIn(name, rc.PLAN_TIER_ONE)
                self.assertNotIn(name, rc.PLAN_MENU_GROUPS)


# ---------------------------------------------------------------------------
# describe_tool
# ---------------------------------------------------------------------------


class DescribeTests(_Plan):

    def test_each_menu_tool_is_described_in_full(self):
        tools, _, _, tiered, _ = self.mount()
        by_name = {tool["name"]: tool for tool in tools}
        for name in OWNER_MENU_NAMES:
            with self.subTest(tool=name):
                answer = json.loads(tiered("describe_tool", {"name": name}))
                self.assertEqual({"name": name,
                                  "description": by_name[name]["description"],
                                  "parameters": by_name[name]["input_schema"]},
                                 answer)

    def test_describe_refuses_an_unknown_and_a_tier_one_name(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        _, tiered, _ = rc.plan_tiers(
            tools, lambda name, args: calls.append(name) or "ran")
        answers = {}
        for name in (*OWNER_TIER_ONE, "describe_tool", "call_tool"):
            answers[name] = (tiered("describe_tool", {"name": name}),
                             f"{name} is in your tool list, so call it "
                             "directly.")
        for name in ("invented_tool", ""):
            answers[name] = (tiered("describe_tool", {"name": name}),
                             f"There is no tool named {name!r} on the tool "
                             "menu.")
        for name, (answer, expected) in answers.items():
            with self.subTest(name=name):
                self.assertEqual(expected, answer)
                # One plain sentence.
                self.assertNotIn(". ", answer)
                self.assertTrue(answer.endswith("."))
        self.assertEqual([], calls)


# ---------------------------------------------------------------------------
# call_tool
# ---------------------------------------------------------------------------


class CallTests(_Plan):

    def test_the_arguments_match_each_schema(self):
        """The check has teeth only if the good arguments pass it."""
        tools, _, _, _, _ = self.mount()
        by_name = {tool["name"]: tool for tool in tools}
        # CHANGED (2026-10-02, the ready-items build): ARGUMENTS keeps the
        # seven tools that moved to tier 1, for the direct-call test below.
        self.assertEqual(set(OWNER_MENU_NAMES) | MOVED_TO_TIER_ONE,
                         set(ARGUMENTS))
        for name, arguments in ARGUMENTS.items():
            with self.subTest(tool=name):
                self.assertEqual([], rc._argument_problems(
                    by_name[name]["input_schema"], arguments))

    def test_each_menu_tool_gives_the_answer_of_a_direct_call(self):
        """Each of the 56 menu tools, called directly and then through
        call_tool, on the same fixture. Every question gets a no, so no
        gated tool changes a file between the two calls."""
        _, dispatch, _, tiered, _ = self.mount()
        with ExitStack() as stack:
            self.fakes(stack)
            for name in OWNER_MENU_NAMES:
                arguments = ARGUMENTS[name]
                with self.subTest(tool=name):
                    direct = dispatch(name, json.loads(json.dumps(arguments)))
                    through = tiered("call_tool", {
                        "name": name,
                        "arguments": json.loads(json.dumps(arguments))})
                    self.assertEqual(without_run_time(name, direct),
                                     without_run_time(name, through))
                    if name == "run_calculation":
                        # The flagged code ran both times, with no question.
                        self.assertTrue(str(through).startswith(
                            f"python, {DTA}, "), through)
                    self.assertFalse(str(through).startswith(
                        "call_tool did not run"), through)
                    self.assertNotIn(f"unknown tool: {name}", str(through))
        # The fake git answered each code-change call twice, the same way.
        self.assertTrue(self.git_calls)
        self.assertEqual(self.git_calls[0::2], self.git_calls[1::2])

    def test_each_moved_tool_is_called_directly_with_the_same_answer(self):
        """The seven tools that moved to tier 1 reach the dispatch by their
        own name, with the answer of the stage's dispatch. Every question
        gets a no, so no gated tool changes a file between the two calls."""
        _, dispatch, sent, tiered, _ = self.mount()
        self.assertLessEqual(MOVED_TO_TIER_ONE,
                             {tool["name"] for tool in sent})
        with ExitStack() as stack:
            keyboard = self.fakes(stack)
            for name in sorted(MOVED_TO_TIER_ONE):
                arguments = ARGUMENTS[name]
                with self.subTest(tool=name):
                    direct = dispatch(name, json.loads(json.dumps(arguments)))
                    through = tiered(name, json.loads(json.dumps(arguments)))
                    self.assertEqual(direct, through)
                    self.assertNotIn(f"unknown tool: {name}", str(through))
        # Each gated one asked its typed yes twice and got a no.
        self.assertTrue(keyboard.questions)

    def test_call_tool_hands_the_name_and_arguments_on_unchanged(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        result = object()

        def spy(name, args):
            calls.append((name, args))
            return result

        _, tiered, _ = rc.plan_tiers(tools, spy)
        arguments = {"path": DTA, "column": "sex"}
        self.assertIs(result, tiered("call_tool", {
            "name": "tabulate_column", "arguments": arguments}))
        self.assertEqual([("tabulate_column", arguments)], calls)
        # A direct name still reaches the dispatch as before.
        self.assertIs(result, tiered("measure_key", {"dataset": "x"}))
        self.assertEqual(("measure_key", {"dataset": "x"}), calls[-1])

    def test_call_tool_refuses_a_tier_one_name_the_menu_tools_and_an_unknown_name(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        _, tiered, _ = rc.plan_tiers(
            tools, lambda name, args: calls.append(name) or "ran")
        for name in (*OWNER_TIER_ONE, "describe_tool", "call_tool"):
            with self.subTest(name=name):
                self.assertEqual(
                    f"{name} is in your tool list, so call it directly.",
                    tiered("call_tool", {"name": name, "arguments": {}}))
        for name in ("invented_tool", "run_stata", ""):
            with self.subTest(name=name):
                self.assertEqual(
                    f"There is no tool named {name!r} on the tool menu.",
                    tiered("call_tool", {"name": name, "arguments": {}}))
        self.assertEqual([], calls)

    def test_bad_arguments_are_refused_before_dispatch(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        _, tiered, _ = rc.plan_tiers(
            tools, lambda name, args: calls.append(name) or "ran")
        cases = (
            ("tabulate_column", {"path": DTA},
             "'column' is a required property"),
            # CHANGED (2026-10-02, the ready-items build): the case was
            # set_merge_keep with step "one". set_merge_keep is in tier 1
            # now (the owner: "Can the harmonization agent ... be given
            # authority to change the questionnaire or the assembled
            # data"), so call_tool refuses it by name. A menu tool with a
            # wrong type takes its place.
            ("variable_profile", {"path": DTA, "variables": "sex"},
             "variables: 'sex' is not of type 'array'"),
            ("file_hash", {"path": DOC, "algorithm": "crc32"},
             "algorithm: 'crc32' is not one of"),
            ("audit_gld_variable_coding", {"variable": "age", "extra": 1},
             "Additional properties are not allowed ('extra' was "
             "unexpected)"),
            ("set_duplicate_rules", {"dataset": "lfs461.dta",
                                     "rules": [{"rule": "invented"}]},
             "rules/0/rule: 'invented' is not one of"),
            ("merge_pdfs", {"paths": DOC, "new_name": "x.pdf"},
             "is not of type 'array'"),
        )
        for name, arguments, reason in cases:
            with self.subTest(tool=name):
                answer = tiered("call_tool", {"name": name,
                                              "arguments": arguments})
                self.assertTrue(answer.startswith(
                    f"call_tool did not run {name}. The arguments do not "
                    "match its parameters: "), answer)
                self.assertIn(reason, answer)
                self.assertTrue(answer.endswith(
                    "Read it with describe_tool, then call it again."))
        for arguments in (["path"], "path=x", 3):
            with self.subTest(arguments=arguments):
                self.assertEqual(
                    "call_tool did not run preview_rows. The arguments must "
                    "be a JSON object.",
                    tiered("call_tool", {"name": "preview_rows",
                                         "arguments": arguments}))
        self.assertEqual([], calls, "no bad call reached the dispatch")

    def test_arguments_sent_as_json_text_are_read_as_an_object(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        _, tiered, _ = rc.plan_tiers(
            tools, lambda name, args: calls.append((name, args)) or "ran")
        self.assertEqual("ran", tiered("call_tool", {
            "name": "tabulate_column",
            "arguments": json.dumps({"path": DTA, "column": "sex"})}))
        self.assertEqual([("tabulate_column", {"path": DTA, "column": "sex"})],
                         calls)
        self.assertIn("'column' is a required property", tiered("call_tool", {
            "name": "tabulate_column", "arguments": json.dumps({"path": DTA})}))
        self.assertEqual(1, len(calls), "text that fails the check never runs")

    def test_a_missing_arguments_field_counts_as_no_argument(self):
        tools, _, _, _, _ = self.mount()
        calls = []
        _, tiered, _ = rc.plan_tiers(
            tools, lambda name, args: calls.append((name, args)) or "ran")
        self.assertEqual("ran", tiered("call_tool", {"name": "survey_board"}))
        self.assertIn("'path' is a required property",
                      tiered("call_tool", {"name": "preview_rows"}))
        self.assertEqual([("survey_board", {})], calls)


# ---------------------------------------------------------------------------
# the typed yes through call_tool
# ---------------------------------------------------------------------------


class GateTests(_Plan):

    def test_a_pack_tool_asks_for_its_typed_yes_and_a_no_runs_nothing(self):
        _, _, _, tiered, _ = self.mount()
        with ExitStack() as stack:
            keyboard = self.fakes(stack, "no")
            answer = tiered("call_tool", {
                "name": "convert_nesstar_to_dta",
                "arguments": ARGUMENTS["convert_nesstar_to_dta"]})
        self.assertEqual(["  Type yes to run convert_nesstar_to_dta: "],
                         keyboard.questions)
        self.assertIn("did not confirm; nothing ran", answer)

    def test_a_prep_verb_asks_for_its_typed_yes_and_a_no_changes_nothing(self):
        _, _, _, tiered, _ = self.mount()
        plan = self.prep_dir / "assembly-plan.json"
        before = plan.read_bytes()
        # CHANGED (2026-10-02, the ready-items build): set_merge_keep went
        # through call_tool. It is in tier 1 now (the owner: "Can the
        # harmonization agent ... be given authority to change the
        # questionnaire or the assembled data"), so the model calls it by
        # name. The typed yes and the no are the same.
        with ExitStack() as stack:
            keyboard = self.fakes(stack, "no")
            answer = tiered("set_merge_keep", {"step": 1, "keep": "3"})
        self.assertEqual(["  Type yes to set the keep rule of step 1: "],
                         keyboard.questions)
        self.assertIn("did not confirm", answer)
        self.assertEqual(before, plan.read_bytes())

    def test_a_survey_verb_asks_and_a_typed_yes_runs_it(self):
        """Both directions: a no creates nothing, and a yes creates the
        folder. So call_tool does not block a confirmed write."""
        _, _, _, tiered, _ = self.mount()
        folder = self.survey / NEW_FOLDER
        self.addCleanup(lambda: folder.is_dir() and folder.rmdir())
        call = {"name": "create_folder", "arguments": {"path": NEW_FOLDER}}
        # CHANGED (2026-10-15, reply style): the question of the survey verb
        # goes through ui.ask now (the question color), so the fake keyboard
        # of ui.ask records it, as it records the questions of the prep
        # verbs above. Before, the verb asked through the builtin input, so
        # the question was on the screen. The test still checks that the
        # question came and that only a yes creates the folder.
        for answer, created in (("no", False), ("yes", True)):
            with self.subTest(answer=answer), ExitStack() as stack:
                keyboard = self.fakes(stack, answer)
                screen = sys.stdout
                reply = tiered("call_tool", call)
                shown = screen.getvalue()
                self.assertIn("The chat proposes to CREATE a folder", shown)
                self.assertEqual(["  Type yes to create this folder: "],
                                 keyboard.questions)
                self.assertEqual(created, folder.is_dir(), reply)


# ---------------------------------------------------------------------------
# the other stages
# ---------------------------------------------------------------------------


class OtherStageTests(_Plan):

    def test_the_prep_and_readiness_prompts_ignore_a_menu(self):
        for stage in ("prep", "readiness"):
            for has_survey in (True, False):
                with self.subTest(stage=stage, survey=has_survey):
                    self.assertEqual(
                        rc.system_text_for(stage, has_survey, True),
                        rc.system_text_for(stage, has_survey, True,
                                           "\n\nTHE TOOL MENU. invented"))

    def test_the_prep_stage_mounts_every_tool_in_full(self):
        prep, _ = rc.build_tools(self.metadata, None, survey_root=self.survey,
                                 stage="prep", code_changes=True,
                                 prep_dir=self.prep_dir)
        plan, _, _, _, _ = self.mount()
        self.assertEqual(65, len(prep))
        self.assertEqual(plan, prep)


if __name__ == "__main__":
    unittest.main()
