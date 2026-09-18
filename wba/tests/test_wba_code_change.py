"""wba carries the code-change tools, and its working copy stays outside.

The tools themselves are tested in Codes/readiness/tests/test_code_change.py.
These tests check the wiring: wba offers the eight tools, its dispatch
reaches them, the working copy must lie outside the workspace and the
checkout, and the prompt says when to use them. No git and no network.
"""
from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[1]))

import wba  # noqa: E402 - puts Codes/readiness on the path first
import code_change  # noqa: E402


class TestWbaCarriesTheCodeChangeTools(unittest.TestCase):

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Path(tmp.name)
        self.tools = wba.WorkspaceTools(self.workspace)
        self.dispatch = wba.build_dispatch(self.tools)

    def test_wba_offers_each_tool_once(self):
        names = [schema["name"] for schema in wba.tool_schemas()]
        for name in code_change.TOOL_NAMES:
            self.assertEqual(1, names.count(name), name)

    def test_the_dispatch_reaches_the_tools(self):
        for name in code_change.TOOL_NAMES:
            answer = self.dispatch(name, {"path": "README.md"})
            self.assertNotIn("unknown tool", answer, name)
        self.assertIn("refused: no code change is open",
                      self.dispatch("list_code_changes", {}))

    def test_the_working_copy_must_lie_outside_the_workspace(self):
        code = self.tools.code()
        self.assertIs(code, self.tools.code())
        self.assertEqual(wba.HERE.parent.resolve(), code.repo_root)
        self.assertIn(self.workspace.resolve(),
                      [Path(p).resolve() for p in code.avoid])

    def test_a_workspace_folder_for_the_copies_is_refused(self):
        code = code_change.CodeChangeTools(
            wba.HERE.parent, avoid=(self.workspace,),
            work_dir=self.workspace / "copies")
        with self.assertRaises(code_change.CodeChangeError):
            code.work_dir()

    def test_the_prompt_carries_the_code_change_note(self):
        text = wba.build_system_text(self.workspace, set())
        self.assertIn(code_change.PROMPT_NOTE, text)
        self.assertIn(f"The workspace folder is: {self.workspace}", text)


if __name__ == "__main__":
    unittest.main()
