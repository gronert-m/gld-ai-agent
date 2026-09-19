"""Guards for the merge of integrate/2026-09-17 into harmonization-prep-2.

Three things are checked here, each in both directions:

1. The code that the strip c1f3c6b removed stays removed. No module
   under Codes or wba imports it, and none of its files is back.
2. inspect_file belongs to the chat, where a person sits at the keyboard.
   The key agent, which runs without a person, does not mount it.
3. Every text that says what leaves the laptop names what inspect_file
   and the new read_document formats send. The facts behind the texts
   are pinned too: if the tools change, the texts must change with them.

Every value planted below is made up for the test.
"""
from __future__ import annotations

import ast
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve()
READINESS = HERE.parents[1]
CODES = HERE.parents[2]
REPO = HERE.parents[3]
sys.path.insert(0, str(READINESS))
sys.path.insert(0, str(CODES / "assembly"))
sys.path.insert(0, str(REPO / "wba"))

import readiness_chat as rc  # noqa: E402
import survey_tools  # noqa: E402

# The modules the strip removed, by the name an import uses. The
# relationships package itself is gone too.
DELETED_MODULES = frozenset({
    "assembly_agent", "assembly_artifacts", "assembly_contract",
    "assembly_plan", "assembly_stata", "assembly_tools",
    "classification_agent", "dataset_relationships", "dataset_review",
    "gld_signals", "interpret_datasets", "relationship_agent",
    "assembled_applicability", "variable_applicability",
    "workbook_applicability", "relationships",
})
DELETED_FILES = (
    "Codes/relationships",
    "Codes/varprofile/assembled_applicability.py",
    "Codes/varprofile/variable_applicability.py",
    "Codes/varprofile/workbook_applicability.py",
)
_DYNAMIC_CALLS = ("import_module", "__import__")


def deleted_imports(source: str) -> list[str]:
    """The deleted modules that one Python source imports, in order.

    A plain import, a from-import and a dotted path all count, and so does
    importlib.import_module or __import__ with a literal name. A string, a
    comment or a function that only shares a name does not count.
    """
    found: list[str] = []
    names: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            called = (func.id if isinstance(func, ast.Name)
                      else func.attr if isinstance(func, ast.Attribute)
                      else "")
            first = node.args[0]
            if (called in _DYNAMIC_CALLS and isinstance(first, ast.Constant)
                    and isinstance(first.value, str)):
                names.append(first.value)
    for name in names:
        if DELETED_MODULES & set(name.split(".")):
            found.append(name)
    return found


def python_files() -> list[Path]:
    files = []
    for top in (CODES, REPO / "wba"):
        for path in top.rglob("*.py"):
            if "__pycache__" not in path.parts:
                files.append(path)
    return sorted(files)


class TestTheDeletedCodeStaysDeleted(unittest.TestCase):

    def test_no_module_imports_the_deleted_code(self) -> None:
        files = python_files()
        self.assertGreater(len(files), 100, "the scan found too few files")
        found = {}
        for path in files:
            text = path.read_text(encoding="utf-8", errors="replace")
            hits = deleted_imports(text)
            if hits:
                found[str(path.relative_to(REPO))] = hits
        self.assertEqual({}, found)

    def test_no_deleted_file_is_back(self) -> None:
        for rel in DELETED_FILES:
            self.assertFalse((REPO / rel).exists(), rel)

    def test_the_scan_catches_each_kind_of_import(self) -> None:
        planted = {
            "import interpret_datasets\n": ["interpret_datasets"],
            "def f():\n    from assembly_agent import run\n":
                ["assembly_agent"],
            "import variable_applicability as applicability\n":
                ["variable_applicability"],
            "from relationships.dataset_review import x\n":
                ["relationships.dataset_review"],
            "mod = importlib.import_module('relationship_agent')\n":
                ["relationship_agent"],
            "mod = __import__(\"gld_signals\")\n": ["gld_signals"],
        }
        for text, expected in planted.items():
            with self.subTest(text=text):
                self.assertEqual(expected, deleted_imports(text))

    def test_the_scan_passes_the_code_that_stays(self) -> None:
        # The other direction: the live assembly package, a function that
        # shares a deleted name, and a report name in a string pass.
        clean = ("import assembly\n"
                 "from assembly import key_agent\n"
                 "import prep_tools, key_tools, dataset_classification\n"
                 "def assembly_plan():\n    return 'interpret_datasets.json'\n"
                 "# import dataset_review\n")
        self.assertEqual([], deleted_imports(clean))


class TestTheKeyAgentHasNoFileInspector(unittest.TestCase):
    """inspect_file belongs to the chat. The key agent runs with no person
    at the keyboard and sends counts and names only, so it has no schema
    for the tool and its dispatch refuses the name."""

    def test_the_key_agent_does_not_mount_it(self) -> None:
        import key_agent
        import key_tools

        names = {tool["name"] for tool in key_agent.TOOL_SCHEMAS}
        self.assertNotIn("inspect_file", names)
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "note.txt").write_text("PLANTED_KEY_AGENT_TEXT")
            session = key_agent.KeySession(key_tools.DatasetReader(tmp), [])
            answer = session.dispatch("inspect_file", {"path": "note.txt"})
        self.assertEqual("unknown tool: inspect_file", answer)
        self.assertNotIn("PLANTED_KEY_AGENT_TEXT", answer)

    def test_both_chat_stages_still_mount_it(self) -> None:
        # The other direction: the chats keep the tool.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "TST_2020_LFS_V01_M"
            (root / "Doc").mkdir(parents=True)
            for stage in ("readiness", "prep"):
                tools, _ = rc.build_tools(None, None, survey_root=root,
                                          stage=stage)
                self.assertIn("inspect_file", {t["name"] for t in tools},
                              stage)


ROW_ID = "000734912"
ROW_NAME = "Zqxvormund Plitkavska"


def sentences(text: str) -> list[str]:
    """The sentences of a text, with the spaces folded. A Markdown table
    row is a sentence of its own."""
    out: list[str] = []
    for block in re.split(r"\n\s*\n|\n(?=\s*\|)", text):
        block = " ".join(block.split())
        out += [part for part in re.split(r"(?<=[.!?])\s+", block) if part]
    return out


def says_it_sends(text: str, tool: str, *words: str) -> bool:
    """True when one sentence names the tool, says "send", and holds every
    extra word."""
    return any(tool in sentence and "send" in sentence.lower()
               and all(word in sentence for word in words)
               for sentence in sentences(text))


class TestTheTextsSayWhatTheNewReadsSend(unittest.TestCase):

    def setUp(self) -> None:
        holder = tempfile.TemporaryDirectory()
        self.addCleanup(holder.cleanup)
        self.root = Path(holder.name) / "TST_2020_LFS_V01_M"
        (self.root / "Data").mkdir(parents=True)
        (self.root / "Doc").mkdir()
        row = f"{ROW_ID} {ROW_NAME} 98765\n"
        (self.root / "Data" / "rows.asc").write_text(row)
        (self.root / "Data" / "rows.csv").write_text(
            f"hhid,respname\n{ROW_ID},{ROW_NAME}\n")
        (self.root / "Doc" / "rows.csv").write_text(
            f"hhid,respname\n{ROW_ID},{ROW_NAME}\n")

    def test_the_facts_the_texts_state(self) -> None:
        for stage in ("readiness", "prep"):
            _, dispatch = rc.build_tools(None, None, survey_root=self.root,
                                         stage=stage)
            # read_document sends the rows of an .asc dataset.
            answer = dispatch("read_document", {"path": "Data/rows.asc"})
            self.assertIn(ROW_NAME, answer, stage)
            # inspect_file sends the first bytes of a .csv outside Data.
            answer = dispatch("inspect_file", {"path": "Doc/rows.csv"})
            self.assertIn(ROW_NAME, answer, stage)
            # The other direction: under Data it sends no content, in any
            # mode.
            for mode in ("auto", "text", "hex", "strings"):
                answer = dispatch("inspect_file", {"path": "Data/rows.csv",
                                                   "mode": mode})
                self.assertNotIn(ROW_NAME, answer, (stage, mode))
                self.assertNotIn(ROW_ID, answer, (stage, mode))
                self.assertNotIn(ROW_ID.encode().hex(), answer.replace(" ", ""),
                                 (stage, mode))

    def texts(self) -> dict[str, str]:
        import prep_tools
        import run_harmonization_prep as prep
        import wba

        schemas = {s["name"]: s["description"]
                   for s in survey_tools.tool_schemas()}
        return {
            "readiness prompt": rc.system_text_for("readiness", True),
            "prep prompt": rc.system_text_for("prep", True),
            "prep note": prep_tools.SYSTEM_NOTE,
            "prep consent": "\n".join(prep.prep_agent_lines(self.root)),
            "readiness consent": self.readiness_box(),
            "survey_tools docstring": survey_tools.__doc__,
            "inspect_file description": schemas["inspect_file"],
            "read_document description": schemas["read_document"],
            "readiness README": (READINESS / "README.md").read_text(
                encoding="utf-8"),
            "SECURITY.md": (REPO / "SECURITY.md").read_text(encoding="utf-8"),
            "GLOSSARY.md": (REPO / "GLOSSARY.md").read_text(encoding="utf-8"),
            "wba prompt": wba.build_system_text(self.root, set()),
            "wba README": (REPO / "wba" / "README.md").read_text(
                encoding="utf-8"),
        }

    @staticmethod
    def readiness_box() -> str:
        """The data agent's consent box in run_readiness.py, as its lines.

        The box is built inside main(), so the text is read from the
        source: every string literal between its first and its last line.
        """
        source = (READINESS / "run_readiness.py").read_text(encoding="utf-8")
        start = source.index('"OPEN the harmonization readiness agent')
        end = source.index('"This step is BILLABLE."', start)
        return "\n".join(re.findall(r'"([^"]*)"', source[start:end]))

    def test_every_text_says_what_read_document_sends_from_an_asc(self) -> None:
        for where, text in self.texts().items():
            if where == "inspect_file description":
                continue
            with self.subTest(where=where):
                if where == "read_document description":
                    # The tool's own description does not repeat its name.
                    self.assertTrue(says_it_sends(text, ".asc", "rows"))
                    continue
                self.assertTrue(says_it_sends(text, "read_document", ".asc"),
                                where)

    def test_every_chat_text_says_what_inspect_file_sends(self) -> None:
        # wba does not mount inspect_file, so its texts are not asked.
        for where, text in self.texts().items():
            if where.startswith("wba") or where == "read_document description":
                continue
            with self.subTest(where=where):
                if where == "inspect_file description":
                    self.assertIn("sends the first bytes", text)
                    self.assertIn("outside Data", text)
                    continue
                self.assertTrue(says_it_sends(text, "inspect_file",
                                              "first bytes"), where)

    def test_the_sentence_check_misses_a_gap(self) -> None:
        # The other direction: a text that names the tool and says "send"
        # in another sentence makes no claim.
        split = "inspect_file reads a file. It sends first bytes."
        self.assertFalse(says_it_sends(split, "inspect_file", "first bytes"))
        joined = "inspect_file sends the first bytes of a text file."
        self.assertTrue(says_it_sends(joined, "inspect_file", "first bytes"))


if __name__ == "__main__":
    unittest.main()
