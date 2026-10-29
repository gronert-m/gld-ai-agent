"""No label of the build plans in a text that a person or a model reads.

Added (2026-10-15, no plan labels). Owner, 2026-10-15: "Please make sure
that nothing says (build D) or somethign int he runs". The labels of the
build plans (build D, a later build, decision D4, B4b, spec R5, CHECKER K2,
R1 to R8 and the like) must not reach a screen, a card, a report, an export
or a text that goes to a model, because the model can repeat a label to the
person. Comments, docstrings, CHANGELOG.md and the tests may keep them.

The scan reads the string constants of every module under Codes and wba,
with the parts of f-strings. It does not read docstrings, other bare string
statements, comments or the tests. A constant that is only a code, such as
"R2", is an identifier and passes, because code keeps it for records and
tests. ALLOWED holds the hits in the files of other running work until that
work lands. Remove an entry when its file is fixed.

The tests check both directions: a planted text with a label fails, and a
planted text with a look-alike (ISIC-R4, --build, B4_q5) passes. Every
planted text is invented. No model call and no network call happen.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import sys
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import kb_pages  # noqa: E402
import proposal_review as review  # noqa: E402
import schema_catalog  # noqa: E402

# The folders whose modules the scan reads, below the root of the tree.
SCANNED = ("Codes", "wba")

# The label forms. The first finds "build D", "build D2a" and "build B2";
# the second "a later build"; the third a label after a word of the plan
# ("decision D4", "decision B2-D31", "spec R5", "CHECKER K2", "option B");
# the last a bare code inside a text ("B4b item 3", "R7 case"). A code
# after a letter, a digit, a point or a hyphen is no label: "ISIC-R4",
# "Q7xR2", "Rev. 4". A code before an underscore is a question id: "B4_q5".
LABEL = re.compile("|".join((
    r"\bbuild [A-Z]\d*[a-z]?(?![\w-])",
    r"\ba later build\b",
    r"\b(?i:decision|spec|option|checker) "
    r"(?:[A-Z]{1,2}\d+[a-z]?(?:-[A-Z]?\d+)?|[A-Z])(?![\w-])",
    r"(?<![\w.-])[BDKR]\d{1,2}[a-z]?(?![\w-])",
)))
# A constant that is only a code is an identifier, not a text.
BARE_CODE = re.compile(r"[A-Z]{1,2}\d{1,2}[a-z]?")

# The files of other running work. This test may allow a hit only in one of
# them: the brief of this build says to leave their labels and name the
# change in the report. CHANGED (2026-10-28, stale texts): the list named
# Codes/harmonization/benchmark_compare.py, which the check audit of
# 2026-10-27 removed. test_each_file_of_other_work_is_there keeps the list
# true.
OTHER_WORK = frozenset({
    "Codes/harmonization/proposal_review.py",
    "Codes/harmonization/section_run.py",
    "Codes/harmonization/card_conversation.py",
    "Codes/harmonization/harmonize.py",
    "Codes/harmonization/run_start.py",
    "Codes/harmonization/plan_page.py",
    "Codes/harmonization/document_access.py",
    "Codes/harmonization/section_session.py",
    "Codes/harmonization/questionnaire_extract.py",
    "Codes/readiness/ui.py",
    "Codes/readiness/readiness_chat.py",
    "Codes/readiness/theme.py",
    "Codes/readiness/shortcut.py",
    "Codes/readiness/child_screen.py",
    "Codes/readiness/blocks.py",
    "Codes/readiness/readiness_blocks.py",
    "Codes/readiness/run_harmonization_prep.py",
    "Codes/readiness/prep_screen.py",
    "Codes/readiness/survey_tools.py",
    "Codes/readiness/readiness_rule.py",
    "Codes/readiness/runlog.py",
    "Codes/readiness/survey_paths.py",
    "Codes/docreview/run_full.py",
    "Codes/tools/calc.py",
    "Codes/tools/registry.py",
    "wba/wba.py",
})
# The folders of other running work.
OTHER_WORK_FOLDERS = ("Codes/assembly/", "Codes/datacheck/", "Codes/docmap/",
                      "Codes/varprofile/")

# (file, label): why the hit stays for now.
# CHANGED (2026-10-16, the leftover plan labels): the list is empty. It held
# the fallback "a later build" of proposal_review.unresolved_logic and of the
# cannot_run reason of section_run, which the reply-style build owned. Both
# fallbacks are schema_catalog.LATER_VERSION now, so the scan passes with no
# entry for them.
ALLOWED: dict[tuple[str, str], str] = {}


def _statement_strings(tree: ast.AST) -> set[int]:
    """The ids of the string constants that are whole statements: the
    docstrings and the other bare strings. Python shows none of them."""
    found = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            found.add(id(node.value))
    return found


def labels_in_source(text: str, name: str = "<text>") -> list[tuple[int, str, str]]:
    """(line, label, constant) for each label in the string constants of
    one module text."""
    tree = ast.parse(text, filename=name)
    skipped = _statement_strings(tree)
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant) or not isinstance(node.value, str):
            continue
        if id(node) in skipped or BARE_CODE.fullmatch(node.value):
            continue
        for match in LABEL.finditer(node.value):
            hits.append((node.lineno, match.group(0), node.value))
    return sorted(hits)


def scanned_modules(root: Path = REPO):
    """The modules of SCANNED, with no test module and no test folder."""
    for folder in SCANNED:
        for path in sorted((root / folder).rglob("*.py")):
            rel = path.relative_to(root)
            if "tests" in rel.parts or rel.name.startswith("test_") \
                    or rel.name == "conftest.py":
                continue
            yield rel.as_posix(), path


def labels_in_tree(root: Path = REPO) -> list[tuple[str, int, str, str]]:
    """(file, line, label, constant) for each label of the scanned modules."""
    hits = []
    for rel, path in scanned_modules(root):
        text = path.read_text(encoding="utf-8")
        for line, label, constant in labels_in_source(text, rel):
            hits.append((rel, line, label, constant))
    return hits


class TheTreeTests(unittest.TestCase):
    """The modules of the tree hold no label outside ALLOWED."""

    def test_no_text_of_the_code_holds_a_plan_label(self):
        hits = labels_in_tree()
        new = [f"{rel}:{line}: [{label}] {constant[:120]!r}"
               for rel, line, label, constant in hits
               if (rel, label) not in ALLOWED]
        self.assertEqual([], new, "A text names a label of the build plans. "
                         "Say in plain words what the run does.\n" + "\n".join(new))

    def test_the_scan_reads_the_modules_of_codes_and_wba(self):
        names = {rel for rel, _path in scanned_modules()}
        self.assertIn("Codes/harmonization/schema_catalog.py", names)
        self.assertIn("Codes/harmonization/kb_pages.py", names)
        self.assertIn("wba/wba.py", names)
        # The other direction: no test module is read.
        self.assertFalse([rel for rel in names if "/tests/" in rel
                          or rel.rsplit("/", 1)[-1].startswith("test_")])

    def test_a_hit_is_allowed_only_in_a_file_of_other_running_work(self):
        outside = [rel for rel, _label in ALLOWED if rel not in OTHER_WORK
                   and not rel.startswith(OTHER_WORK_FOLDERS)]
        self.assertEqual([], outside)

    def test_each_file_of_other_work_is_there(self):
        # Added (2026-10-28, stale texts): a removed module leaves the list.
        self.assertEqual([], sorted(rel for rel in OTHER_WORK
                                    if not (REPO / rel).is_file()))
        self.assertEqual([], [rel for rel in OTHER_WORK_FOLDERS
                              if not (REPO / rel).is_dir()])

    def test_the_cards_of_a_construction_that_cannot_run_name_no_label(self):
        for strategy, (words, later) in schema_catalog.STRATEGY_BUILDS.items():
            with self.subTest(strategy=strategy):
                logic, codes_case = review.unresolved_logic(
                    {}, {"origin": "cannot_run", "strategy": strategy})
                self.assertFalse(codes_case)
                self.assertEqual(f"needs {words} ({later})", logic)
                self.assertIsNone(LABEL.search(logic), logic)
                self.assertIsNone(LABEL.search(later), later)

    def test_an_unknown_strategy_names_no_label(self):
        # Added (2026-10-16, the leftover plan labels). The fallback of a
        # strategy that STRATEGY_BUILDS does not hold, on the card and in
        # the run, and the needed text of a construction that cannot run.
        import section_run  # noqa: PLC0415

        logic, codes_case = review.unresolved_logic(
            {}, {"origin": "cannot_run", "strategy": "an_invented_strategy"})
        self.assertFalse(codes_case)
        self.assertIn(schema_catalog.LATER_VERSION, logic)
        self.assertIsNone(LABEL.search(logic), logic)
        needed = section_run._NEEDED["cannot_run"]
        self.assertNotIn("build", needed.lower())
        self.assertIsNone(LABEL.search(needed), needed)
        for module in (section_run, review):
            source = Path(module.__file__).read_text(encoding="utf-8")
            self.assertEqual([], labels_in_source(source), module.__name__)
        # The other direction: the old fallback is a label for the scan.
        self.assertEqual(["a later build"], [hit[1] for hit in labels_in_source(
            'X = ("a construction", "a later build")')])

    def test_a_refusal_of_a_kb_change_shows_the_message_only(self):
        refused = kb_pages.Refused("R2", "the anchor is too short.")
        self.assertEqual("the anchor is too short.", str(refused))
        # The other direction: the code stays for the records and the tests.
        self.assertEqual("R2", refused.code)
        self.assertEqual("the anchor is too short.", refused.message)


class TheScanTests(unittest.TestCase):
    """The scan finds a planted label and passes a look-alike."""

    def test_a_planted_label_is_found(self):
        for source, label in (
                ('X = "needs several questions (build D)"', "build D"),
                ('X = f"waiting for build D2a: {n}"', "build D2a"),
                ('X = "It was the line of build B2."', "build B2"),
                ('X = "a crosswalk that a later build runs"', "a later build"),
                ('X = "the next run checks them (decision D4)"', "decision D4"),
                ('X = "as in decision B2-D31"', "decision B2-D31"),
                ('X = "Spec R5 says it."', "Spec R5"),
                ('X = "CHECKER K2 found it."', "CHECKER K2"),
                ('X = "the rule of option B"', "option B"),
                ('X = "B4b item 3"', "B4b"),
                ('X = "R2: the anchor is short."', "R2"),
                ('X = ("needs several questions "\n     "(build D)")', "build D"),
                ('print(f"{code}: the R7 case")', "R7"),
                ('def f():\n    """Doc."""\n    return "wait for build D"', "build D")):
            with self.subTest(source=source):
                self.assertEqual([label], [hit[1] for hit in labels_in_source(source)])

    def test_a_look_alike_passes(self):
        for source in (
                'X = "the ISIC-R4 table"',
                'X = "isic_r4.csv"',
                'X = "ISIC Rev. 4"',
                'X = "--build"',
                'X = "the build failed."',
                'X = "Built 51 contracts"',
                'X = "R2"',
                'X = ("R1", "R7")',
                'X = "the question B4_q5"',
                'X = "the invented code Q7xR2"',
                'X = "Option To start, type yes."',
                'X = "approve d1-d6"',
                'X = "B-2 and D 4"',
                '"""The module of build D."""',
                'def f():\n    """It waits for build D (decision D4)."""\n    return 1',
                'class C:\n    """Spec R5."""',
                'def f():\n    x = 1\n    "a bare string of build D"\n    return x',
                'X = 1  # build D, decision D4'):
            with self.subTest(source=source):
                self.assertEqual([], labels_in_source(source))


if __name__ == "__main__":
    unittest.main()
