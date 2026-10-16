"""Tests for kb_change: the draft, the free chain, the panel, the push and the
pull request of a knowledge-base change.

Added (2026-10-09, kb-k1k2). The spec is kb-refine-SPEC.md, sections 3, 6 to
10 and 12 (the K1 and K2 rows). No model and no network. Each test builds a
small world in a temporary folder:

  * origin.git, a bare repository, plays GitHub for git;
  * a clone of it plays the running checkout on the laptop. Its credential
    helper answers with the FAKE token of code_change_fakes.py;
  * FakeGitHub of Codes/readiness/tests/code_change_fakes.py answers the REST
    calls from origin.git;
  * the knowledge base of the world is INVENTED: four pages of empstat and
    one page of urban, with stub build and audit scripts that write the
    contracts the way schema_catalog.py and the audit do. The environment
    value KB_STUB_FAULT makes a stub write one fault, for the C8 tests.

The tests run in both directions: correct work passes, and each fault is
refused or stopped. One slow test drafts an INVENTED change on a clone of
this repository with the real chain and the real KB_TESTS. It runs only with
GLD_KB_SLOW=1 and takes about two minutes.

CHANGED (2026-10-10, kb-windows-paths): new tests for K4 run 2 (request
20261010-021158-kb-dry-run). On Windows the audit check stopped, because
git show got <rev>:<path> with "\\" in the path. TheWindowsObjectNameTests
give the chain Windows paths and check each git object name. The same tests
with the old conversion (str) show the exit code 128 of the laptop.
TheObjectNameRuleTests read the four chain modules and refuse a <rev>:<path>
that does not come from git_object. TheStatusNameTests and a C0 test check
that the C0 message names each file whole. No earlier assertion changed.

CHANGED (2026-10-10, kb-c7-progress): new tests for K4 run 3 (request
20261010-034315-kb-dry-run). The dry run ran until the mailbox wrapper
stopped it at 1800 seconds, and nothing named the step. TheProgressTests
check the line at the start and the end of each step. TheC7FileTests run
each test file in its own pytest process: a file that starts a program and
hangs stops C7 with its name, and the program ends; the C7 budget and the
dry-run deadline cut a step, and the report still comes; the count line of
two files equals the count line of one pytest run. TheLimitTests add the
limits. The stub catalog has one more INVENTED fault, "slow" (C1 sleeps).
Two more INVENTED stub test files exist only in the tests that push them.
No earlier assertion changed.

CHANGED (2026-10-10, kb-c7-parallel): C7 runs its files in parallel
processes. TheParallelC7Tests run KBTools._c7 on INVENTED stub files: all
files pass when they run at the same time, and one worker runs one file
after the other; a failed file does not stop the others; a timeout ends the
process tree of every running file (pid checks); an interrupt ends them
too; the counts, the failed lines and the outputs keep the list order when
the files end in another order, and one worker gives the same message; no
time left lets the running files end. The existing C7 tests pass unchanged
with the default workers. One assertion changed: the wrapper limit of
TheLimitTests is 3300 seconds, not 1800 (see its CHANGED note).
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path, PurePosixPath, PureWindowsPath
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
HARMONIZATION = HERE.parent
READINESS = HARMONIZATION.parent / "readiness"
for _folder in (HARMONIZATION, READINESS, READINESS / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_change as cc  # noqa: E402
import code_change_fakes as fakes  # noqa: E402
import kb_change as kc  # noqa: E402
import kb_pages as kp  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import ui  # noqa: E402

REAL_GIT = fakes.REAL_GIT
S = kp.SCHEMA
DATE = "2026-10-09"
BRANCH = "kb/2026-10-09-empstat"
EMPSTAT = "LAB/VAR-empstat.md"
PROTECTED = "A protected invented rule sentence of empstat."
RULE = "Map the invented source categories of empstat to the five codes."
NEW = "An invented stipend of an apprentice is payment evidence."
# INVENTED messages of the person.
MESSAGES = ["it coded the paid apprentices as missing. find the gap",
            "yes, add it to the KB: a stipend counts as pay for an apprentice"]
FOUND = {"survey": "XYZ_2020_LFS", "variable": "empstat", "card_attempt": 1,
         "agent": "JOB"}
needs_git = unittest.skipUnless(REAL_GIT, "git is not installed")


def page(variable: str, extra: str = "") -> str:
    """An INVENTED VAR page with the seven sections of the real pages."""
    return f"""---
variable_id: VAR-{variable}
variable_name: {variable}
---

## Definition

`{variable}` is an invented variable of the test.

## Conceptual intent

An invented intent of {variable} that no contract reads.

## Construction notes

A protected invented rule sentence of {variable}.

Map the invented source categories of {variable} to the five codes.{extra}

## Consistency checks

- Every populated value of `{variable}` must be an integer from 1 through 5.

## Escalation triggers

- The invented source of {variable} has no categories.

## Common mistakes

- Treating an invented code of {variable} as missing.

## Change log

| Date       | Version | Change        | Authority |
|------------|---------|---------------|-----------|
| 2026-08-03 | 0.1     | Initial draft | GLD Team  |
"""


STUB_CATALOG = r'''"""A stub of schema_catalog.py for the KB tests. INVENTED."""
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROOT = REPO / "Environment Prepping" / "GLD Schema"
SECTIONS = ("Definition", "Construction notes", "Consistency checks",
            "Escalation triggers", "Common mistakes")
FAULT = os.environ.get("KB_STUB_FAULT", "") if (ROOT / "kb-changes").exists() else ""


def build():
    if FAULT == "slow":
        time.sleep(60)
    sources = json.loads((ROOT / "schema-sources.json").read_text())
    policies = json.loads((ROOT / "schema-policies.json").read_text())
    for variable, path in sources["files"].items():
        pin = sources["source_overrides"].get(variable, {}).get(
            "commit", sources["source_commit"])
        raw = subprocess.check_output(["git", "show", pin + ":" + path], cwd=REPO)
        body = raw.decode("utf-8").split("\n---\n", 1)[1]
        guidance = {h: c.strip() for h, c in re.findall(
            r"^## ([^\n]+)\n(.*?)(?=^## |\Z)", body, re.M | re.S) if h in SECTIONS}
        sha = hashlib.sha256(raw).hexdigest()
        contract = {"x-gld": {"source": {"commit": pin, "sha256": sha},
                              "guidance": guidance,
                              "semantic_requirements": policies[variable]["requirements"]}}
        if FAULT == "untouched" and variable == "urban":
            contract["x-extra"] = "an invented fault"
        output = {"x-contract": {"source_sha256": sha}}
        (ROOT / "contract schema" / f"contract_{variable}.json").write_text(
            json.dumps(contract, ensure_ascii=False, indent=2) + "\n")
        out = ROOT / "output schema" / f"output_{variable}.json"
        text = json.dumps(output, indent=2) + "\n"
        if FAULT == "latin1" and variable == "empstat":
            out.write_bytes(text.replace("{", '{"note": "café",', 1).encode("latin-1"))
        elif FAULT == "cr" and variable == "empstat":
            out.write_bytes(text.replace("\n", "\r").encode("utf-8"))
        else:
            out.write_text(text)
    print("PYTHONUTF8=" + os.environ.get("PYTHONUTF8", ""))
    print("GIT_FIRST=" + os.environ.get("PATH", "").split(os.pathsep)[0])
    print(f"Built {len(sources['files'])} contracts and {len(sources['files'])} output schemas.")


if "--build" in sys.argv:
    build()
elif "--validate" in sys.argv:
    print("{}")
else:
    raise SystemExit("Choose --build or --validate FILE")
'''

STUB_AUDIT = r'''"""A stub of build_contract_output_audit.py for the KB tests. INVENTED."""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FAULT = os.environ.get("KB_STUB_FAULT", "") if (ROOT / "kb-changes").exists() else ""
sources = json.loads((ROOT / "schema-sources.json").read_text())
document = {"catalog_guidance_baseline": {"default": sources["source_commit"],
                                          "variable_overrides": sources["source_overrides"]},
            "rows": sorted(sources["files"])}
if FAULT == "audit":
    document["summary"] = {"an invented fault": 1}
text = json.dumps(document, indent=2) + "\n"
path = ROOT / "contract-output-audit.json"
if "--check" in sys.argv:
    if not path.exists() or path.read_text() != text:
        raise SystemExit("Stale audit artifacts: contract-output-audit.json")
else:
    path.write_text(text)
print("{}")
'''

STUB_TEST = '''"""A stub rule test of the KB tests: it protects one sentence. INVENTED."""
import unittest
from pathlib import Path

PAGE = (Path(__file__).resolve().parents[3] / "Environment Prepping" / "GLD Schema"
        / "LAB" / "VAR-empstat.md")


class TheProtectedRuleTests(unittest.TestCase):

    def test_the_protected_sentence_stays(self):
        self.assertIn("A protected invented rule sentence of empstat.",
                      PAGE.read_text(encoding="utf-8"))
'''

# Added (2026-10-10, kb-c7-progress): a C7 file that starts a program and
# hangs, and a C7 file with two passes, a skip and a warning. INVENTED.
SLOW_TEST = '''"""A stub test file that starts a program and hangs. INVENTED."""
import os
import subprocess
import sys
import time
import unittest

PROGRAM = ("import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); "
           "time.sleep(120)")


class TheSlowTests(unittest.TestCase):

    def test_a_program_that_never_ends(self):
        subprocess.Popen([sys.executable, "-c", PROGRAM, os.environ["KB_STUB_PID"]])
        time.sleep(120)
'''

TWO_TEST = '''"""A stub test file: two passes, a skip and a warning. INVENTED."""
import unittest
import warnings


class TheTwoTests(unittest.TestCase):

    def test_one(self):
        self.assertTrue(True)

    def test_two(self):
        warnings.warn("an invented warning")
        self.assertTrue(True)

    @unittest.skip("an invented skip")
    def test_three(self):
        self.fail("never runs")
'''
SLOW = "Codes/harmonization/tests/test_stub_slow.py"
SLOW_LATE = "Codes/harmonization/tests/test_stub_late.py"
# Added (2026-10-10): a slow test, then a hang that starts 8 seconds into the
# file. INVENTED.
SLOW_LATE_TEST = SLOW_TEST.replace("""    def test_a_program_that_never_ends(self):""", """    def test_a_slow_test(self):
        time.sleep(8)

    def test_b_hang(self):""")
TWO = "Codes/harmonization/tests/test_stub_two.py"

POLICIES = {
    "empstat": {"allowed_strategies": ["direct_copy", "recode_or_standardize"],
                "requirements": [
                    {"id": "empstat_rule", "statement": "An invented rule of empstat.",
                     "source_heading": "Construction notes"},
                    {"id": "owner_rule", "statement": 'Owner, 2026-10-01: "an invented '
                     'owner rule of the test". An invented decision.',
                     "source_heading": "User decision"}],
                "cautions": []},
    "urban": {"allowed_strategies": ["direct_copy"],
              "requirements": [{"id": "urban_rule", "statement": "An invented rule of urban.",
                                "source_heading": "Construction notes"}],
              "cautions": []},
}


class KBWorld(fakes.World):
    """The world of code_change_fakes.py with an INVENTED knowledge base."""

    def __init__(self, tmp: Path):
        super().__init__(tmp)
        self.survey = self.tmp / "surveys" / "XYZ_2020_LFS"
        self.metadata = self.survey / "Work" / "harmonization-readiness" / "metadata"
        self.work = self.tmp / "localappdata" / "gld-kb-changes"
        self.ledger = self.tmp / "settings" / kc.LEDGER_NAME

    def build(self) -> "KBWorld":
        env = dict(os.environ, **self.env)
        fakes.git(self.tmp, "init", "--quiet", "--bare", str(self.origin), env=env)
        self.seed.mkdir()
        fakes.git(self.seed, "init", "--quiet", "-b", "harmonization-2", env=env)
        files = {
            ".gitattributes": "* text eol=lf\n",
            ".gitignore": "__pycache__/\n*.pyc\n",
            "README.md": "# An invented pipeline\n",
            f"{S}/LAB/VAR-empstat.md": page("empstat"),
            f"{S}/LAB/VAR-empstat_2.md": page("empstat_2"),
            f"{S}/LAB/VAR-empstat_year.md": page("empstat_year"),
            f"{S}/GEO/VAR-urban.md": page("urban"),
            f"{S}/build_contract_output_audit.py": STUB_AUDIT,
            "Codes/harmonization/schema_catalog.py": STUB_CATALOG,
            "Codes/harmonization/tests/test_stub_kb.py": STUB_TEST,
            "Codes/harmonization/tests/schema_fixtures/age-exact.json": "{}\n",
        }
        fakes.write_files(self.seed, files)
        (self.seed / S / "contract schema").mkdir(parents=True)
        (self.seed / S / "output schema").mkdir(parents=True)
        fakes.git(self.seed, "add", "-A", env=env)
        fakes.git(self.seed, "commit", "--quiet", "-m", "Pages", env=env)
        pages = fakes.git(self.seed, "rev-parse", "HEAD", env=env)
        pin = {"commit": pages, "branch": "harmonization-2"}
        sources = {"source_commit": pages, "source_branch": "feat/invented",
                   "source_overrides": {"empstat": pin, "empstat_2": pin, "urban": pin},
                   "files": {"empstat": f"{S}/LAB/VAR-empstat.md",
                             "urban": f"{S}/GEO/VAR-urban.md"},
                   "deferred_variables": {"empstat_2": "Deferred (invented)."}}
        fakes.write_files(self.seed, {
            f"{S}/schema-sources.json": json.dumps(sources, indent=2) + "\n",
            f"{S}/schema-policies.json": json.dumps(POLICIES, indent=2) + "\n"})
        for script in ("Codes/harmonization/schema_catalog.py",
                       f"{S}/build_contract_output_audit.py"):
            args = [sys.executable, script] + (["--build"] if "catalog" in script else [])
            subprocess.run(args, cwd=str(self.seed), env=env, check=True,
                           capture_output=True)
        fakes.git(self.seed, "add", "-A", env=env)
        fakes.git(self.seed, "commit", "--quiet", "-m", "Pins and contracts", env=env)
        fakes.git(self.seed, "remote", "add", "origin", str(self.origin), env=env)
        fakes.git(self.seed, "push", "--quiet", "origin", "harmonization-2", env=env)
        self.checkout.parent.mkdir(parents=True)
        fakes.git(self.tmp, "clone", "--quiet", "--branch", "harmonization-2",
                  str(self.origin), str(self.checkout), env=env)
        helper = ("!f() { test \"$1\" = get && echo username=x-access-token "
                  f"&& echo password={fakes.FAKE_TOKEN}; }}; f")
        fakes.git(self.checkout, "config", "credential.helper", helper, env=env)
        self.metadata.mkdir(parents=True)
        self.github = fakes.FakeGitHub(self.origin, self.tmp)
        return self


def stipend(**changes) -> dict:
    """An INVENTED additive change of the world's empstat page."""
    change = {
        "title": "An invented stipend is payment evidence",
        "gap": [{"file": EMPSTAT, "line": 18, "kind": "missing", "quote": RULE,
                 "note": "The page names no stipend."}],
        "person_words": ["a stipend counts as pay for an apprentice"],
        "reason": "The page names no stipend, so the fill read no payment evidence.",
        "conflicts": [{"ref": "statement empstat/owner_rule", "treatment": "kept"}],
        "page_edits": [{"op": "insert_block_after", "file": EMPSTAT, "anchor": RULE,
                        "text": NEW}],
        "statement_edits": [],
    }
    change.update(changes)
    return change


def _no_real_network(*args, **kwargs):
    raise AssertionError("a test tried to build the real GitHub opener")


def old_status_names(git, args, cwd) -> list:
    """The status parse of d42c304: Git.out strips the output, then line[3:]."""
    return [line[3:] for line in git.out(["status", "--porcelain", *args], cwd).splitlines()]


@needs_git
class KBCase(unittest.TestCase):
    """One world per test, git isolated, the panels and the dim lines recorded."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.world = KBWorld(Path(tmp.name)).build()
        for patcher in (mock.patch.dict(os.environ, self.world.env),
                        mock.patch.object(cc, "_default_opener", _no_real_network)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.panels: list = []
        recorder = mock.patch.object(
            ui, "confirm_panel",
            lambda action, lines: self.panels.append((action, list(lines))))
        recorder.start()
        self.addCleanup(recorder.stop)
        self.echoed: list = []
        self.before = fakes.tree_hash(self.world.checkout)

    def tools(self, *answers, **kwargs) -> kc.KBTools:
        options = dict(
            avoid=(self.world.survey,), metadata_dir=self.world.metadata,
            survey_id="XYZ_2020_LFS", work_dir=self.world.work,
            ledger_path=self.world.ledger, git_exe=REAL_GIT,
            repository=fakes.REPOSITORY, opener=self.world.github,
            confirm=fakes.Keyboard(*(answers or ("yes",))), messages=MESSAGES,
            provenance=FOUND, survey_words=["q24", "XYZ_2020_LFS"],
            kb_tests=("test_stub_kb.py",), today=lambda: DATE,
            sleep=lambda seconds: None, echo=self.echoed.append)
        options.update(kwargs)
        return kc.KBTools(self.world.checkout, **options)

    def propose(self, change=None, *answers, **kwargs) -> tuple[kc.KBTools, str]:
        tools = self.tools(*answers, **kwargs)
        return tools, tools.dispatch("propose_kb_change", change or stipend())

    def ledger(self) -> list:
        path = self.world.ledger
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    def kinds(self) -> list:
        return [(e["kind"], e.get("outcome", "done")) for e in self.ledger()]

    def kb_branches(self) -> list:
        out = fakes.git(self.world.origin, "for-each-ref", "--format=%(refname:short)",
                        "refs/heads/kb/")
        return [line for line in out.splitlines() if line]

    def panel_text(self, n=-1) -> str:
        return "\n".join(self.panels[n][1])

    def assert_checkout_unchanged(self):
        self.assertEqual(self.before, fakes.tree_hash(self.world.checkout))

    def everything_written(self, tools) -> str:
        """Every text the tool wrote or showed, for the token test."""
        texts = [json.dumps(self.panels), json.dumps(self.echoed)]
        texts += [p.read_text(encoding="utf-8", errors="replace")
                  for p in self.world.tmp.rglob("*.jsonl")]
        texts += [p.read_text(encoding="utf-8", errors="replace")
                  for p in self.world.tmp.rglob("*_log.md")]
        texts += [pull["body"] for pull in self.world.github.pulls.values()]
        for request in self.world.github.requests:
            texts.append(json.dumps(request.get("body")))
        return "\n".join(texts)


class TheReadTests(KBCase):

    def test_a_page_read_shows_the_origin_text_the_family_and_the_lag(self):
        self.world.push_commit("harmonization-2", {
            f"{S}/{EMPSTAT}": page("empstat", " An origin-only invented sentence.")},
            "Change the page on GitHub")
        text = self.tools().read_knowledge("page", "empstat")
        lines = text.split("\n")
        self.assertRegex(lines[0], r"^Knowledge base at origin/harmonization-2 [0-9a-f]{7}, "
                                   r"fetched now\. This laptop's checkout is 1 commit "
                                   r"behind it\.$")
        self.assertIn("The contract of empstat on this laptop equals the one at origin: yes.",
                      lines)
        self.assertIn("Family: VAR-empstat.md (pinned, contract), VAR-empstat_2.md (pinned, "
                      "deferred: no contract), VAR-empstat_year.md (no pin, no contract).",
                      lines)
        self.assertIn("In the contract: front matter (1-4), Definition (6), Construction "
                      "notes (14), Consistency checks (20), Escalation triggers (24), "
                      "Common mistakes (28). Not in the contract: Conceptual intent (10), "
                      "Change log (32).", lines)
        self.assertIn("18| Map the invented source categories of empstat to the five codes. "
                      "An origin-only invented sentence.", lines)
        self.assertIn("No contract reads this page (deferred).", lines)
        self.assertNotIn("An origin-only", (self.world.checkout / S / EMPSTAT).read_text())
        self.assert_checkout_unchanged()

    def test_statements_and_search(self):
        tools = self.tools()
        text = tools.read_knowledge("statements", "empstat")
        self.assertIn("empstat_rule | Construction notes | An invented rule of empstat.", text)
        self.assertIn("Strategies: direct_copy, recode_or_standardize.", text)
        self.assertIn("no policy entry", tools.read_knowledge("statements", "empstat_2"))
        found = tools.read_knowledge("search", text="INVENTED RULE")
        self.assertIn("LAB/VAR-empstat.md:16: A protected invented rule sentence of empstat.",
                      found)
        self.assertIn("schema-policies.json urban/urban_rule: An invented rule of urban.", found)
        self.assertIn('Search for "INVENTED RULE": 6 hits.', found)
        self.assertIn("refused", tools.dispatch("read_knowledge", {"kind": "search",
                                                                    "text": "ab"}))
        self.assertIn("refused", tools.dispatch("read_knowledge", {"kind": "page",
                                                                    "variable": "nothing"}))

    def test_a_failed_fetch_is_no_refusal(self):
        fakes.git(self.world.checkout, "remote", "set-url", "origin",
                  str(self.world.tmp / "gone.git"))
        self.before = fakes.tree_hash(self.world.checkout)
        text = self.tools().read_knowledge("page", "urban")
        self.assertIn(", not fetched: git fetch failed:", text.split("\n")[0])
        self.assertIn("GEO/VAR-urban.md, 36 lines.", text)


class TheDraftTests(KBCase):

    def test_a_draft_passes_the_chain_and_a_no_pushes_nothing(self):
        tools, text = self.propose(None, "no")
        self.assertIn("did not type yes. Nothing left this laptop.", text)
        self.assertEqual(1, len(self.panels))
        action, lines = self.panels[0]
        self.assertEqual("push the branch and open the pull request", action)
        self.assertEqual("KNOWLEDGE BASE CHANGE  kb/2026-10-09-empstat  (for future surveys)",
                         lines[0])
        shown = "\n".join(lines)
        for expected in (
                "What    An invented stipend is payment evidence",
                'Words   Laptop Person, 2026-10-09: "a stipend counts as pay for an\n'
                "        apprentice\"",
                'in your message: "yes, add it to the KB: a stipend counts as pay',
                "Gap     LAB/VAR-empstat.md:18, missing: The page names no stipend.",
                "Found   on the empstat card of XYZ_2020_LFS. This card does not change.",
                "Agents  JOB. Applies to every future survey of empstat.",
                "Pages   1 page, 1 edit, 1 history row",
                "  LAB/VAR-empstat.md, Construction notes, after line 18",
                "  + " + NEW,
                "  + | 2026-10-09 | 0.1     | An invented stipend is payment evidence |",
                "Contract of empstat (what the JOB agent reads)",
                "  Construction notes  1 block added",
                "  output_empstat.json: source_sha256 only",
                "The 2 statements of empstat today (read them for a conflict)",
                "  owner_rule | User decision | Owner, 2026-10-01: \"an invented owner",
                "The agent's conflicts: statement empstat/owner_rule, kept.",
                "Checks  base check passed; build 2 of 2; second build no change; audit",
                "Flags   F1: 2 of 3 empstat pages unchanged (VAR-empstat_2.md,",
                "Cost    After the merge and a pull: the next run of each survey with",
                "After   2 commits from harmonization-2 at "):
            self.assertIn(expected, shown)
        self.assertRegex(shown, r"pin  [0-9a-f]{7} -> [0-9a-f]{7} \(the page commit\)")
        self.assertRegex("; ".join(tools.last_draft.checks),
                         r"^base check passed; build 2 of 2; second build no change; "
                         r"audit --check passed; fixture valid; page check passed; "
                         r"1 passed in [\d.]+s \(1 test file\); 7 files, all allowed, "
                         r"UTF-8, LF$")
        self.assertNotIn("...", shown)
        self.assertTrue(all(len(line) <= kc.PANEL_WIDTH for line in lines), shown)
        self.assertEqual([], self.kb_branches())
        self.assertEqual([("kb_change_drafted", "done"), ("kb_change_declined", "declined")],
                         self.kinds())
        log = (self.world.metadata / "data_log.jsonl").read_text(encoding="utf-8")
        self.assertIn('"answer": "no"', log)
        self.assert_checkout_unchanged()

    def test_the_two_commits_the_record_and_the_entry(self):
        tools, _ = self.propose(None, "no")
        draft = tools.last_draft
        git = lambda *a: fakes.git(draft.folder, *a)  # noqa: E731
        self.assertEqual("2", git("rev-list", "--count", f"{draft.base}..HEAD"))
        self.assertEqual(f"{S}/{EMPSTAT}", git("diff", "--name-only", draft.base,
                                               draft.page_commit))
        self.assertEqual(sorted([
            f"{S}/contract schema/contract_empstat.json",
            f"{S}/contract-output-audit.json",
            f"{S}/kb-changes/2026-10-09-empstat.json",
            f"{S}/kb-changes/2026-10-09-empstat.md",
            f"{S}/output schema/output_empstat.json",
            f"{S}/schema-sources.json"]),
            sorted(git("diff", "--name-only", draft.page_commit, "HEAD").splitlines()))
        sources = json.loads(git("show", f"HEAD:{S}/schema-sources.json"))
        for variable in ("empstat",):
            self.assertEqual({"commit": draft.page_commit, "branch": "harmonization-2"},
                             sources["source_overrides"][variable])
        self.assertEqual(sources["source_overrides"]["urban"]["commit"],
                         sources["source_commit"])
        record = json.loads(git("show", f"HEAD:{S}/kb-changes/2026-10-09-empstat.json"))
        self.assertEqual((draft.base, draft.page_commit, FOUND, "Laptop Person"),
                         (record["base"], record["page_commit"], record["found"],
                          record["author"]))
        self.assertEqual("yes, add it to the KB: a stipend counts as pay for an apprentice",
                         record["quotes"][0]["sentence"])
        entry = git("show", f"HEAD:{S}/kb-changes/2026-10-09-empstat.md")
        self.assertTrue(entry.startswith("# 2026-10-09: An invented stipend is payment "
                                         "evidence\n\nBranch kb/2026-10-09-empstat. Page "
                                         f"commit {draft.page_commit[:7]}."), entry)
        self.assertIn("- LAB/VAR-empstat.md: 1 paragraph added to Construction notes.", entry)
        self.assertIn(f"- schema-sources.json pins empstat to {draft.page_commit[:7]}.", entry)
        self.assertIn("What you will see: the contract of `empstat` changes. After a pull, "
                      "the next run of a survey with saved JOB work asks the rebuild "
                      "question for JOB once. Other agents get no question.",
                      " ".join(entry.split()))
        self.assertTrue(all(len(line) <= 76 for line in entry.split("\n")), entry)
        log = git("log", "--format=%an <%ae>%n%B", f"{draft.base}..HEAD")
        self.assertIn("Laptop Person <laptop.person@example.org>", log)
        self.assertNotIn("co-authored-by", log.lower())
        self.assertIn("Gap: LAB/VAR-empstat.md:18 (missing): The page names no stipend.", log)
        self.assertIn('Words: Laptop Person, 2026-10-09: "a stipend counts as pay for an '
                      'apprentice".', log)
        self.assertEqual("", git("status", "--porcelain"))
        self.assertTrue(str(draft.folder).startswith(str(self.world.work)))
        self.assertEqual("20261009-empstat", draft.folder.name)

    def test_the_chain_gets_utf8_mode_and_the_git_folder_first(self):
        tools, _ = self.propose(None, "no")
        output = tools.last_draft.outputs_of_steps["C1"]
        self.assertIn("PYTHONUTF8=1", output)
        self.assertIn("GIT_FIRST=" + str(Path(REAL_GIT).resolve().parent), output)
        with mock.patch.dict(os.environ, {"GITHUB_TOKEN": "x", "PYTHONPATH": "/x"}):
            env = kc.chain_env(REAL_GIT)
        self.assertEqual("1", env["PYTHONUTF8"])
        self.assertEqual(str(Path(REAL_GIT).resolve().parent),
                         env["PATH"].split(os.pathsep)[0])
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("PYTHONPATH", env)

    def test_a_statement_only_change_makes_one_commit(self):
        tools, text = self.propose(stipend(page_edits=[], statement_edits=[
            {"op": "add_statement", "variable": "empstat", "id": "stipend_rule",
             "after_id": "empstat_rule", "source_heading": "User decision",
             "statement": "An invented stipend is payment evidence."}]), "no")
        draft = tools.last_draft
        self.assertIsNone(draft.page_commit)
        self.assertEqual({}, draft.pins)
        self.assertEqual("1", fakes.git(draft.folder, "rev-list", "--count",
                                        f"{draft.base}..HEAD"))
        self.assertEqual(sorted([f"{S}/contract schema/contract_empstat.json",
                                 f"{S}/kb-changes/2026-10-09-empstat.json",
                                 f"{S}/kb-changes/2026-10-09-empstat.md",
                                 f"{S}/schema-policies.json"]), sorted(draft.files))
        shown = self.panel_text()
        self.assertIn("statement stipend_rule, added (User decision):", shown)
        self.assertIn('Laptop Person, 2026-10-09: "a stipend counts as pay for an', shown)
        self.assertIn("After   1 commit from harmonization-2", shown)

    def test_the_draft_never_sends_a_forbidden_git_word(self):
        tools, _ = self.propose()
        self.assertEqual(1, len(self.world.github.pulls))
        for call in tools.git().calls:
            words = call[:call.index("--")] if "--" in call else call
            self.assertFalse([w for w in words if w in cc.FORBIDDEN_GIT
                              or w.startswith("+")], call)
            self.assertNotIn(call[0], ("merge", "reset", "rebase", "branch"))

    def test_c0_stops_on_a_base_with_a_stale_audit(self):
        audit = f"{S}/contract-output-audit.json"
        stale = fakes.git(self.world.seed, "show", f"HEAD:{audit}").replace(
            '"rows"', '"stale": true,\n  "rows"')
        self.world.push_commit("harmonization-2", {audit: stale}, "A stale audit")
        tools, text = self.propose()
        self.assertIn("the KB draft stopped at C0: harmonization-2 itself fails the check: "
                      "the audit check failed. A code change must rebuild it first. Tell "
                      "the owner.", text)
        self.assertEqual([], self.panels)
        self.assertEqual([], self.kb_branches())
        self.assertEqual([("kb_change_drafted", "stopped")], self.kinds())

    def test_c0_names_each_changed_file_whole(self):
        """Added (2026-10-10, kb-windows-paths). Two INVENTED stale contracts."""
        names = [f"{S}/contract schema/contract_{v}.json" for v in ("empstat", "urban")]
        self.world.push_commit("harmonization-2", {name: "{}\n" for name in names},
                               "Two invented stale contracts")
        whole = ("the KB draft stopped at C0: harmonization-2 itself fails the check: "
                 + ", ".join(names) + ". A code change must rebuild it first.")
        _, text = self.propose()
        self.assertIn(whole, text)
        self.assertEqual([("kb_change_drafted", "stopped")], self.kinds())
        # The parse of d42c304 damages the first name, as on the laptop.
        with mock.patch.object(kc, "status_names", old_status_names):
            _, text = self.propose()
        self.assertNotIn(whole, text)
        self.assertIn(f'{names[0]}", "{names[1]}"', text)

    def test_c7_stops_before_the_question_and_names_the_test(self):
        tools, text = self.propose(stipend(page_edits=[
            {"op": "replace_block", "file": EMPSTAT, "anchor": PROTECTED,
             "text": "A reworded invented rule sentence of empstat."}]))
        self.assertIn("the KB draft stopped at C7: test_stub_kb.py: 1 failed", text)
        self.assertIn("test_the_protected_sentence_stays", text)
        self.assertIn("If the change rewords a sentence that a test protects, add a block",
                      text)
        self.assertEqual([], self.panels)
        self.assertEqual([], self.kb_branches())
        self.assertTrue(self.echoed[-1].startswith("The KB draft stopped at C7:"),
                        self.echoed)
        self.assert_checkout_unchanged()

    def test_c8_refuses_each_fault(self):
        for fault, expected in (
                ("untouched", f"{S}/contract schema/contract_urban.json is not a file this "
                              "change may touch"),
                ("audit", "contract-output-audit.json changed outside the pins"),
                ("latin1", f"{S}/output schema/output_empstat.json is not UTF-8"),
                ("cr", f"{S}/output schema/output_empstat.json holds a CR byte")):
            with self.subTest(fault=fault), mock.patch.dict(os.environ,
                                                            {"KB_STUB_FAULT": fault}):
                tools, text = self.propose(None, "no")
                self.assertIn("the KB draft stopped at C8:", text)
                self.assertIn(expected, text)
        self.assertEqual([], self.panels)
        self.assertEqual([], self.kb_branches())

    def test_a_refusal_is_one_dim_line_and_makes_no_worktree(self):
        tools, text = self.propose(stipend(page_edits=[
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": "five codes",
             "text": NEW}]))
        # CHANGED (2026-10-15, no plan labels): the text has no code. It
        # started "refused: R2: the anchor". Owner, 2026-10-15: "Please make
        # sure that nothing says (build D) or somethign int he runs".
        self.assertTrue(text.startswith("refused: the anchor \"five codes\" has 10 "
                                        "characters"), text)
        self.assertNotIn("R2", text)
        self.assertEqual(["The KB draft was not made: the anchor \"five codes\" has 10 "
                          "characters, fewer than 20. Send the whole sentence. Nearest "
                          "block: LAB/VAR-empstat.md:18."], self.echoed)
        self.assertFalse(self.world.work.exists())

    def test_a_quote_that_is_not_the_persons_is_refused(self):
        tools, text = self.propose(None, messages=["it coded the apprentices as missing"])
        # CHANGED (2026-10-15, no plan labels): the text has no code. The test
        # asserted "refused: R4:". It now asserts the words of the R4 refusal
        # and that the code is not in the text.
        self.assertIn("refused: the quote ", text)
        self.assertIn("is not in a message of the person in this talk", text)
        self.assertNotIn("R4", text)
        self.assertFalse(self.world.work.exists())

    def test_the_work_folder_may_not_be_in_the_checkout_the_survey_or_onedrive(self):
        onedrive = self.world.tmp / "OneDrive - Bank"
        for folder, env in ((self.world.checkout / "drafts", {}),
                            (self.world.survey / "drafts", {}),
                            (onedrive / "drafts", {"OneDriveCommercial": str(onedrive)})):
            with self.subTest(folder=folder.name), mock.patch.dict(os.environ, env):
                tools, text = self.propose(None, work_dir=folder)
                self.assertIn("refused: the folder", text)
                self.assertFalse(folder.exists())
        self.assertEqual([], self.panels)

    def test_f3_reads_the_base_pages_through_git(self):
        text = "When q24 lists the five codes, a stipend is payment evidence."
        self.propose(stipend(page_edits=[
            {"op": "insert_block_after", "file": EMPSTAT, "anchor": RULE, "text": text}]),
            "no", survey_words=["q24", "codes", "XYZ_2020_LFS"])
        shown = " ".join(self.panel_text().split())
        self.assertIn("F3: words of the survey in the new text, which no page uses today: "
                      "q24.", shown)

    def test_a_pin_that_is_not_on_this_laptop_is_fetched_by_its_hash(self):
        other = self.world.push_commit("feat/invented-pins", {"Codes/x.md": "# x\n"},
                                       "A commit on another branch",
                                       new_branch_from="harmonization-2")
        sources = json.loads(self.world.origin_file("harmonization-2",
                                                    f"{S}/schema-sources.json"))
        sources["source_commit"] = other
        audit = {"catalog_guidance_baseline": {"default": other,
                                               "variable_overrides": sources["source_overrides"]},
                 "rows": sorted(sources["files"])}
        self.world.push_commit("harmonization-2", {
            f"{S}/schema-sources.json": json.dumps(sources, indent=2) + "\n",
            f"{S}/contract-output-audit.json": json.dumps(audit, indent=2) + "\n"},
            "Name a default commit of another branch")
        missing = subprocess.run([REAL_GIT, "cat-file", "-e", f"{other}^{{commit}}"],
                                 cwd=str(self.world.checkout))
        self.assertNotEqual(0, missing.returncode)
        tools, text = self.propose(None, "no")
        self.assertIn("did not type yes", text)
        self.assertIn(["fetch", "--quiet", "--no-write-fetch-head", "origin", other],
                      tools.git().calls)
        self.assertEqual(0, subprocess.run([REAL_GIT, "cat-file", "-e", f"{other}^{{commit}}"],
                                           cwd=str(self.world.checkout)).returncode)

    def test_a_second_draft_takes_the_next_name(self):
        tools, _ = self.propose()
        self.panels.clear()
        tools, text = self.propose()
        self.assertIn("branch kb/2026-10-09-empstat-2", text)
        self.assertEqual("20261009-empstat-2", tools.last_draft.folder.name)
        self.assertEqual([BRANCH, BRANCH + "-2"], self.kb_branches())


class ThePullRequestTests(KBCase):

    def test_yes_pushes_the_branch_and_opens_one_pull_request(self):
        tools, text = self.propose()
        draft = tools.last_draft
        self.assertEqual([BRANCH], self.kb_branches())
        self.assertEqual(draft.head, self.world.origin_sha(BRANCH))
        self.assertEqual(1, len(self.world.github.pulls))
        pull = self.world.github.pulls[1]
        self.assertEqual(("harmonization-2", BRANCH, "An invented stipend is payment evidence"),
                         (pull["base"]["ref"], pull["head"]["ref"], pull["title"]))
        for expected in ('1. Merge with "Create a merge commit".',
                         "`python Codes/harmonization/kb_change.py --redraft "
                         "kb/2026-10-09-empstat`",
                         "## The person's words", "## The gap", "## Page changes",
                         "## Checks", "## Cost after the merge",
                         "- Found: survey XYZ_2020_LFS, variable empstat, card_attempt 1, "
                         "agent JOB."):
            self.assertIn(expected, pull["body"])
        self.assertNotIn("Replaces", pull["body"])
        self.assertEqual([
            "Opened pull request #1 into harmonization-2:",
            f"  https://github.com/{fakes.REPOSITORY}/pull/1",
            f"  branch {BRANCH}, commits {draft.page_commit[:7]} (pages) and "
            f"{draft.head[:7]} (pin)",
            '  The owner merges it with "Create a merge commit". Then pull '
            "harmonization-2. The card of XYZ_2020_LFS is still the card you see."],
            text.split("\n"))
        self.assertEqual([("kb_change_drafted", "done"), ("kb_change_approved", "done"),
                          ("kb_change_pushed", "done"), ("kb_change_proposed", "done")],
                         self.kinds())
        self.assertEqual(1, self.ledger()[-1]["pull_request"])
        self.assertEqual(fakes.git(self.world.seed, "rev-parse", "HEAD"),
                         self.world.origin_sha("harmonization-2"))
        self.assertNotIn(fakes.FAKE_TOKEN, text + self.everything_written(tools))
        self.assert_checkout_unchanged()

    def test_no_sign_in_gives_the_compare_link(self):
        fakes.git(self.world.checkout, "config", "--unset", "credential.helper")
        self.before = fakes.tree_hash(self.world.checkout)
        tools, text = self.propose()
        self.assertTrue(text.startswith(f"Pushed {BRANCH}. GitHub did not open the pull "
                                        "request: the laptop has no saved GitHub sign-in"),
                        text)
        self.assertTrue(text.endswith(
            "Open it here:\n  https://github.com/gronert-m/gld-ai-agent/compare/"
            f"harmonization-2...{BRANCH}?expand=1"), text)
        self.assertEqual([BRANCH], self.kb_branches())
        self.assertEqual({}, self.world.github.pulls)
        self.assertEqual(("kb_change_proposed", "failed"), self.kinds()[-1])

    def test_a_refused_rest_call_gives_the_compare_link_and_keeps_the_branch(self):
        self.world.github.pull_answers = [500]
        tools, text = self.propose()
        self.assertIn("GitHub did not open the pull request: GitHub refused POST /pulls "
                      "(HTTP 500)", text)
        self.assertIn(f"compare/harmonization-2...{BRANCH}?expand=1", text)
        self.assertEqual([BRANCH], self.kb_branches())
        self.assertEqual({}, self.world.github.pulls)

    def test_a_refused_push_records_no_push(self):
        world = self.world

        def answer(prompt):
            world.push_commit(BRANCH, {"README.md": "# Another writer\n"},
                              "Another writer", new_branch_from="harmonization-2")
            return "yes"

        tools, text = self.propose(None, confirm=answer)
        self.assertIn(f"refused: the push of {BRANCH} failed:", text)
        self.assertIn("Nothing is on GitHub.", text)
        self.assertEqual({}, self.world.github.pulls)
        self.assertNotEqual(tools.last_draft.head, self.world.origin_sha(BRANCH))
        self.assertIn(("kb_change_pushed", "failed"), self.kinds())
        self.assertNotIn(("kb_change_pushed", "done"), self.kinds())

    def test_a_moved_base_drafts_again_and_asks_again(self):
        world = self.world
        moved = []

        def answer(prompt):
            if not moved:
                moved.append(world.push_commit("harmonization-2",
                                               {"Codes/notes.md": "# Invented notes\n"},
                                               "Move harmonization-2"))
            return "yes"

        tools, text = self.propose(None, confirm=answer)
        self.assertEqual(2, len(self.panels))
        self.assertIn(f"harmonization-2 moved by 1 commit; the change was applied again on "
                      f"{moved[0][:7]}.", self.panel_text(1))
        self.assertIn("Opened pull request #1", text)
        head = self.world.origin_sha(BRANCH)
        self.assertEqual(0, subprocess.run(
            [REAL_GIT, "merge-base", "--is-ancestor", moved[0], head],
            cwd=str(self.world.origin)).returncode)
        self.assertEqual("20261009-empstat-2", tools.last_draft.folder.name)

    def test_a_moved_anchor_stops_and_pushes_nothing(self):
        world = self.world

        def answer(prompt):
            world.push_commit("harmonization-2", {
                f"{S}/{EMPSTAT}": page("empstat").replace(RULE, "A rewritten invented rule.")},
                "Rewrite the rule on GitHub")
            return "yes"

        tools, text = self.propose(None, confirm=answer)
        self.assertIn("refused: the page changed on harmonization-2; ask the agent to draft "
                      "again.", text)
        self.assertIn("Nothing was pushed.", text)
        self.assertEqual([], self.kb_branches())
        self.assertEqual({}, self.world.github.pulls)
        # Added (2026-10-15, no plan labels): the reply holds no code of the
        # refusal, and the record keeps the code in front of the message.
        self.assertNotRegex(text, r"\bR\d:")
        stopped = [entry for entry in self.ledger() if entry.get("outcome") == "stopped"]
        self.assertEqual(1, len(stopped), stopped)
        self.assertRegex(stopped[0]["why"], r"^R\d: ")
        self.assertIn(stopped[0]["why"][len("R0: "):], text)

    def test_f4_names_the_open_kb_branches_only(self):
        first = fakes.git(self.world.seed, "rev-list", "--max-parents=0", "HEAD")
        self.world.push_commit("kb/2026-10-08-urban", {"README.md": "# Open\n"},
                               "An open KB branch", new_branch_from="harmonization-2")
        fakes.git(self.world.seed, "push", "--quiet", "origin",
                  f"{first}:refs/heads/kb/2026-10-07-merged")
        self.propose(None, "no")
        shown = self.panel_text()
        self.assertIn("F4: 1 other open KB branch (kb/2026-10-08-urban).", shown)
        self.assertNotIn("kb/2026-10-07-merged", shown)

    def test_the_redraft_makes_a_new_branch_that_replaces_the_old_pull_request(self):
        self.propose()
        moved = self.world.push_commit("harmonization-2", {"Codes/notes.md": "# Notes\n"},
                                       "Move harmonization-2")
        self.panels.clear()
        tools = self.tools("yes")
        text = tools.redraft(BRANCH)
        self.assertEqual([BRANCH, BRANCH + "-2"], self.kb_branches())
        self.assertEqual(2, len(self.world.github.pulls))
        self.assertIn("Replaces #1.", self.world.github.pulls[2]["body"])
        self.assertIn("It replaces #1. Close #1 on GitHub.", text)
        shown = " ".join(self.panel_text().split())
        self.assertIn(f"{BRANCH}: harmonization-2 moved by 1 commit.", shown)
        self.assertIn(f"F4: 1 other open KB branch ({BRANCH}).", shown)
        self.assertIn(f"Redraft from the record: 1 edit and 0 statements applied again on "
                      f"{moved[:7]}, new branch {BRANCH}-2.", shown)
        self.assertEqual("push the new branch and open the pull request", self.panels[0][0])
        record = json.loads(self.world.origin_file(
            BRANCH + "-2", f"{S}/kb-changes/2026-10-09-empstat-2.json"))
        self.assertEqual((BRANCH, FOUND), (record["replaces"], record["found"]))
        self.assertIn(("kb_change_redrafted", "done"), self.kinds())

    def test_a_declined_redraft_pushes_nothing(self):
        self.propose()
        self.panels.clear()
        text = self.tools("no").redraft(BRANCH)
        self.assertIn("did not type yes", text)
        self.assertEqual([BRANCH], self.kb_branches())
        self.assertEqual(1, len(self.world.github.pulls))


class TheDryRunTests(KBCase):

    def test_the_dry_run_drafts_everything_and_never_pushes(self):
        status, text = self.tools().dry_run(change=stipend(), messages=MESSAGES)
        self.assertEqual(0, status, text)
        for expected in ("KB change tool dry run. The change is INVENTED.",
                         "Result: PASSED. Every step of the chain passed.",
                         "Times (seconds)", "  C7 ", "  total ",
                         "In the commits: every file is UTF-8 with LF line ends and no CR "
                         "byte (C8).",
                         "In the worktree: 0 of 7 files have CRLF line ends.",
                         f"GitHub sign-in: found. It can push to {fakes.REPOSITORY} and open "
                         "a pull request: yes. No pull request was opened.",
                         "KNOWLEDGE BASE CHANGE  kb/2026-10-09-dry-run"):
            self.assertIn(expected, text)
        self.assertEqual([], self.kb_branches())
        self.assertEqual({}, self.world.github.pulls)
        self.assertFalse([r for r in self.world.github.requests if r["method"] != "GET"])
        self.assertEqual([], self.panels)
        self.assertEqual(("kb_change_dry_run", "done"), self.kinds()[-1])
        self.assert_checkout_unchanged()

    def test_the_dry_run_reports_a_stop(self):
        status, text = self.tools().dry_run(change=stipend(page_edits=[
            {"op": "replace_block", "file": EMPSTAT, "anchor": PROTECTED,
             "text": "A reworded invented rule sentence of empstat."}]), messages=MESSAGES)
        self.assertEqual(1, status)
        self.assertIn("Result: STOPPED. the KB draft stopped at C7:", text)
        self.assertIn("  C0 ", text)


    def test_the_dry_run_reports_a_page_with_no_common_mistakes(self):
        self.world.push_commit("harmonization-2", {
            f"{S}/{EMPSTAT}": page("empstat").replace("## Common mistakes", "## Other")},
            "An invented page with no Common mistakes")
        status, text = self.tools().dry_run()
        self.assertEqual(1, status)
        self.assertIn("Result: STOPPED. ValueError:", text)
        self.assertIn("GitHub sign-in: found.", text)


# Added (2026-10-10, kb-c7-progress): the progress lines, C7 per file and the
# time limits.
SECONDS = r"\(\d+\.\d s\)"
STEPS = (("worktree", "done"), ("C0 base check", "passed"), ("page commit", "done"),
         ("C1 build", "passed"), ("C2 audit write", "passed"),
         ("C3 audit check", "passed"), ("C4 second build", "passed"),
         ("C5 fixture", "passed"), ("C6 page check", "passed"))


def _alive(pid: int) -> bool:
    """Whether the process ``pid`` still runs. os.kill(pid, 0) would end it
    on Windows, so Windows asks tasklist."""
    if sys.platform == "win32":
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
                             capture_output=True, text=True).stdout
        return f'"{pid}"' in out
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _gone(pid: int, seconds: float = 10.0) -> bool:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not _alive(pid):
            return True
        time.sleep(0.1)
    return not _alive(pid)


class TheProgressTests(KBCase):
    """Each step prints a line when it starts and a line when it ends."""

    def assert_lines(self, lines, expected):
        """``expected`` holds regular expressions, one for each line, in order."""
        self.assertEqual(len(expected), len(lines), "\n".join(lines))
        for line, pattern in zip(lines, expected):
            self.assertRegex(line, "^" + pattern + "$")

    def chain(self, c7):
        expected = []
        for label, word in STEPS:
            expected += [re.escape(label) + ": started",
                         re.escape(label) + f": {word} " + SECONDS]
        expected += ["C7 tests: started", *c7]
        return expected

    def test_a_draft_prints_each_step_in_order_with_seconds(self):
        self.propose(None, "no")
        self.assertTrue(self.echoed[0].startswith("drafting the KB change: "))
        self.assert_lines(self.echoed[1:], self.chain([
            "C7 tests: file 1 of 1 test_stub_kb.py: started",
            "C7 tests: file 1 of 1 test_stub_kb.py: 1 passed " + SECONDS,
            "C7 tests: passed " + SECONDS,
            "pin commit: started", "pin commit: done " + SECONDS,
            "C8 allowed files: started", "C8 allowed files: passed " + SECONDS]))

    def test_the_dry_run_prints_the_fetch_and_the_objects_first(self):
        status, text = self.tools().dry_run(change=stipend(), messages=MESSAGES)
        self.assertEqual(0, status, text)
        self.assertEqual("KB dry run: started. Each step prints a line when it starts "
                         f"and when it ends. The dry run stops itself after "
                         f"{kc.DRY_RUN_SECONDS} seconds and reports.", self.echoed[0])
        self.assert_lines(self.echoed[1:5], [
            "fetch: started", "fetch: done " + SECONDS,
            re.escape("objects (pinned commits and KB branches)") + ": started",
            re.escape("objects (pinned commits and KB branches)") + ": done " + SECONDS])
        self.assertEqual("worktree: started", self.echoed[5])
        self.assertRegex(self.echoed[-1], "^C8 allowed files: passed " + SECONDS + "$")
        # The Times table keeps its keys and its order.
        table = text.split("Times (seconds)\n", 1)[1].split("\n  total")[0]
        keys = [line[2:14].strip() for line in table.split("\n")]
        self.assertEqual(["fetch", "objects", "worktree", "C0", "page commit", "C1",
                          "C2", "C3", "C4", "C5", "C6", "C7", "pin commit", "C8"],
                         keys)

    def test_a_failed_step_prints_stopped(self):
        self.propose(stipend(page_edits=[
            {"op": "replace_block", "file": EMPSTAT, "anchor": PROTECTED,
             "text": "A reworded invented rule sentence of empstat."}]))
        self.assert_lines(self.echoed[1:-1], self.chain([
            "C7 tests: file 1 of 1 test_stub_kb.py: started",
            "C7 tests: file 1 of 1 test_stub_kb.py: 1 failed " + SECONDS,
            "C7 tests: stopped " + SECONDS]))
        self.assertTrue(self.echoed[-1].startswith("The KB draft stopped at C7:"))

    def test_the_command_line_prints_each_line_at_once(self):
        with mock.patch.object(kc, "KBTools") as tools:
            tools.return_value.dry_run.return_value = (0, "report")
            with mock.patch("sys.stdout"):
                self.assertEqual(0, kc.main(["--dry-run"]))
        self.assertIs(kc.print_now, tools.call_args.kwargs["echo"])


class TheFlushTests(unittest.TestCase):
    """A line of print_now reaches a pipe before the program ends."""

    PROGRAM = ("import sys, time; sys.path[:0] = {folders!r}; import kb_change as kc; "
               "{call}('C0 base check: started'); time.sleep(30)")

    def first_line(self, call: str):
        import queue  # noqa: PLC0415
        import threading  # noqa: PLC0415
        folders = [str(HARMONIZATION), str(READINESS)]
        proc = subprocess.Popen(
            [sys.executable, "-c", self.PROGRAM.format(folders=folders, call=call)],
            stdout=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
        self.addCleanup(proc.wait)
        self.addCleanup(proc.kill)
        lines: queue.Queue = queue.Queue()
        threading.Thread(target=lambda: lines.put(proc.stdout.readline()),
                         daemon=True).start()
        try:
            return lines.get(timeout=15)
        except queue.Empty:
            return None

    def test_print_now_reaches_the_pipe_at_once(self):
        self.assertEqual("C0 base check: started\n", self.first_line("kc.print_now"))

    def test_a_plain_print_waits_in_the_buffer(self):
        # The other direction: this is why the console of K4 run 3 held no
        # line of the dry run.
        self.assertIsNone(self.first_line("print"))


class TheC7FileTests(KBCase):
    """C7 runs each test file in its own pytest process."""

    def push(self, *files):
        stubs = {SLOW: SLOW_TEST, TWO: TWO_TEST, SLOW_LATE: SLOW_LATE_TEST}
        self.world.push_commit("harmonization-2", {f: stubs[f] for f in files},
                               "INVENTED stub test files")
        self.before = fakes.tree_hash(self.world.checkout)

    def pid_file(self) -> Path:
        path = self.world.tmp / "program.pid"
        patcher = mock.patch.dict(os.environ, {"KB_STUB_PID": str(path)})
        patcher.start()
        self.addCleanup(patcher.stop)
        return path

    def read_pid(self, path: Path) -> int:
        end = time.monotonic() + 20
        while time.monotonic() < end:
            text = path.read_text() if path.exists() else ""
            if text.strip():
                return int(text)
            time.sleep(0.05)
        self.fail("the program of the stub test did not start")

    def test_a_file_past_its_limit_stops_c7_with_its_name_and_its_program_ends(self):
        self.push(SLOW)
        path = self.pid_file()
        start = time.monotonic()
        tools, text = self.propose(None, kb_tests=("test_stub_kb.py", "test_stub_slow.py"),
                                   file_seconds=5)
        self.assertLess(time.monotonic() - start, 60)
        self.assertIn("the KB draft stopped at C7: test_stub_slow.py did not finish in 5 "
                      "seconds. 1 of 2 test files passed before it: test_stub_kb.py.", text)
        # pytest -v names the test that ran when the time ended.
        self.assertIn("test_stub_slow.py::TheSlowTests::test_a_program_that_never_ends",
                      text)
        self.assertTrue(_gone(self.read_pid(path)), "the program still runs")
        self.assertIn("C7 tests: file 2 of 2 test_stub_slow.py: started", self.echoed)
        self.assertRegex("\n".join(self.echoed),
                         r"C7 tests: file 2 of 2 test_stub_slow\.py: stopped, it did not "
                         r"finish in 5 seconds \(\d+\.\d s\)")
        self.assertEqual([], self.panels)
        self.assertEqual([], self.kb_branches())
        self.assertEqual([("kb_change_drafted", "stopped")], self.kinds())
        self.assert_checkout_unchanged()

    def test_a_hang_prints_the_stack_of_the_test_before_the_limit(self):
        # Added (2026-10-10, K4 run 4): faulthandler_timeout prints where the
        # test waits, and the stop message keeps that stack.
        self.push(SLOW)
        path = self.pid_file()
        _, text = self.propose(None, kb_tests=("test_stub_kb.py", "test_stub_slow.py"),
                               file_seconds=16)
        self.assertIn("did not finish in 16 seconds", text)
        self.assertIn("Timeout (0:00:05)!", text)
        self.assertRegex(text, r"test_stub_slow\.py\", line \d+ in "
                               r"test_a_program_that_never_ends")
        self.assertTrue(_gone(self.read_pid(path)), "the program still runs")

    def test_a_hang_after_a_slow_test_still_prints_its_stack(self):
        # The checker of 470ec515: pytest starts the dump timer again for each
        # test, so a hang that starts late in a file must still dump before
        # the limit. The slow test runs 8 seconds, the limit is 30, and the
        # dump comes 10 seconds into the hanging test.
        self.push(SLOW_LATE)
        path = self.pid_file()
        _, text = self.propose(None, kb_tests=("test_stub_kb.py", "test_stub_late.py"),
                               file_seconds=30)
        self.assertIn("did not finish in 30 seconds", text)
        self.assertIn("Timeout (0:00:10)!", text)
        self.assertRegex(text, r"test_stub_late\.py\", line \d+ in test_b_hang")
        self.assertTrue(_gone(self.read_pid(path)), "the program still runs")

    def test_the_c7_budget_cuts_a_file_and_says_so(self):
        self.push(SLOW)
        self.pid_file()
        _, text = self.propose(None, kb_tests=("test_stub_kb.py", "test_stub_slow.py"),
                               file_seconds=60, test_seconds=6)
        self.assertRegex(text, r"the KB draft stopped at C7: test_stub_slow\.py did not "
                               r"finish in \d seconds, the time left of the C7 budget of "
                               r"6 seconds\. 1 of 2 test files passed before it: "
                               r"test_stub_kb\.py\.")

    def test_a_budget_with_no_time_left_names_the_next_file(self):
        self.push(TWO)
        real = kc.KBTools._file_limit
        answers = []

        def limit(tools, end):
            answers.append(real(tools, end))
            return answers[-1] if len(answers) == 1 else (0, "the C7 budget of 9 seconds")

        with mock.patch.object(kc.KBTools, "_file_limit", limit):
            _, text = self.propose(None, kb_tests=("test_stub_kb.py", "test_stub_two.py"))
        self.assertIn("the KB draft stopped at C7: the C7 budget of 9 seconds ran out "
                      "before test_stub_two.py. 1 of 2 test files passed before it: "
                      "test_stub_kb.py.", text)
        self.assertNotIn("C7 tests: file 2 of 2 test_stub_two.py: started", self.echoed)

    def test_two_files_give_the_count_line_of_one_pytest_run(self):
        self.push(TWO)
        tools, _ = self.propose(None, "no", kb_tests=("test_stub_kb.py", "test_stub_two.py"))
        self.assertRegex(tools.last_draft.tests,
                         r"^3 passed, 1 skipped, 1 warning in [\d.]+s \(2 test files\)$")
        self.assertEqual(1, len(self.panels))
        self.assertIn(tools.last_draft.tests, self.panel_text().replace("\n        ", " "))
        # The other direction: one pytest run of both files gives the same counts.
        one = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
             "Codes/harmonization/tests/test_stub_kb.py", TWO],
            cwd=str(tools.last_draft.folder), capture_output=True, text=True,
            env=kc.chain_env(REAL_GIT))
        counts, _ = kc.pytest_counts(one.stdout)
        self.assertEqual(kc.count_text(counts),
                         tools.last_draft.tests.split(" in ")[0])
        self.assertEqual("3 passed, 1 skipped, 1 warning", kc.count_text(counts))

    def test_a_failed_file_does_not_stop_the_next_file(self):
        self.push(TWO)
        _, text = self.propose(stipend(page_edits=[
            {"op": "replace_block", "file": EMPSTAT, "anchor": PROTECTED,
             "text": "A reworded invented rule sentence of empstat."}]),
            kb_tests=("test_stub_kb.py", "test_stub_two.py"))
        self.assertRegex(text, r"the KB draft stopped at C7: test_stub_kb\.py: 1 failed, "
                               r"2 passed, 1 skipped, 1 warning in [\d.]+s\. FAILED Codes/"
                               r"harmonization/tests/test_stub_kb\.py::TheProtectedRuleTests"
                               r"::test_the_protected_sentence_stays\. If the change rewords")
        self.assertRegex("\n".join(self.echoed),
                         r"C7 tests: file 2 of 2 test_stub_two\.py: 2 passed, 1 skipped, "
                         r"1 warning \(\d+\.\d s\)")


# Added (2026-10-10, kb-c7-parallel): stub test files for the parallel C7.
# Each one is INVENTED. KB_STUB_PIDS names a folder for the files that the
# stubs write.
SLEEP_TEST = """\"\"\"A stub test file that passes after 3 seconds. INVENTED.\"\"\"
import time
import unittest


class TheSleepTests(unittest.TestCase):

    def test_after_a_sleep(self):
        time.sleep(3)
        self.assertTrue(True)
"""
SLEEP_FAIL_TEST = (SLEEP_TEST
                   .replace("passes after 3 seconds", "fails after 3 seconds")
                   .replace("self.assertTrue(True)",
                            "self.fail('an invented failure after a sleep')"))
FAST_FAIL_TEST = """\"\"\"A stub test file that fails at once. INVENTED.\"\"\"
import unittest


class TheFastFailTests(unittest.TestCase):

    def test_fails_at_once(self):
        self.fail("an invented failure")
"""
# Two of these pass only when they run at the same time: each one writes a
# mark and waits up to 10 seconds for the mark of another file.
MEET_TEST = """\"\"\"A stub test file that passes only while another file runs. INVENTED.\"\"\"
import os
import time
import unittest
from pathlib import Path

NAME = Path(__file__).stem
FOLDER = Path(os.environ["KB_STUB_PIDS"])


class TheMeetTests(unittest.TestCase):

    def test_another_file_runs_at_the_same_time(self):
        (FOLDER / (NAME + ".here")).write_text("here")
        end = time.monotonic() + 10
        while time.monotonic() < end:
            if [p for p in FOLDER.glob("*.here") if p.stem != NAME]:
                return
            time.sleep(0.05)
        self.fail("no other file ran at the same time")
"""
# A file that writes the pid of its pytest process, starts a program that
# writes its own pid, and hangs.
HANG_TEST = """\"\"\"A stub test file that starts a program and hangs. INVENTED.\"\"\"
import os
import subprocess
import sys
import time
import unittest
from pathlib import Path

NAME = Path(__file__).stem
FOLDER = Path(os.environ["KB_STUB_PIDS"])
PROGRAM = ("import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); "
           "time.sleep(120)")


class TheHangTests(unittest.TestCase):

    def test_a_hang(self):
        (FOLDER / (NAME + ".pytest")).write_text(str(os.getpid()))
        subprocess.Popen([sys.executable, "-c", PROGRAM, str(FOLDER / (NAME + ".program"))])
        time.sleep(120)
"""
# Added (2026-10-10, kb-c7-windows): a file whose pytest process ends with
# no count line, as test_band_midpoint.py did in K4 run 6 (exit code
# 3221225477). The process ends itself with SIGTERM: a negative exit code on
# macOS and Linux, exit code 15 on Windows. A crash signal such as SIGABRT
# would make macOS write a crash report.
CRASH_TEST = """\"\"\"A stub test file whose pytest process ends at once. INVENTED.\"\"\"
import os
import signal
import unittest


class TheCrashTests(unittest.TestCase):

    def test_a_crash(self):
        os.kill(os.getpid(), signal.SIGTERM)
"""
SECONDS_TEXT = re.compile(r"[\d.]+ ?s\b")


class TheParallelC7Tests(unittest.TestCase):
    """C7 runs its test files in parallel processes (spec section 14 item 12).

    Added (2026-10-10, kb-c7-parallel). Each test runs KBTools._c7 on a
    folder with INVENTED stub test files, as kb_tests= names them. Nothing
    else of the chain runs.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.echoed: list = []

    def c7(self, files: dict, workers: int, echo=None, **kwargs):
        """Run C7 on ``files`` (name: text) in a new folder. Returns the
        draft, the stop text ("" when C7 passed) and the seconds."""
        folder = Path(tempfile.mkdtemp(dir=self.root))
        self.marks = folder / "marks"
        self.marks.mkdir()
        for name, text in files.items():
            path = folder / kc.TESTS_DIR / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        tools = kc.KBTools(folder, kb_tests=tuple(files), workers=workers,
                           git_exe=REAL_GIT or "git", echo=echo or self.echoed.append,
                           **kwargs)
        draft = SimpleNamespace(folder=folder, outputs_of_steps={}, checks=[], tests="")
        env = dict(kc.chain_env(REAL_GIT or "git"), KB_STUB_PIDS=str(self.marks))
        start = time.monotonic()
        try:
            tools._c7(draft, env)
            text = ""
        except kc.StepFailed as why:
            text = str(why)
        return draft, text, time.monotonic() - start

    def pid(self, name: str) -> int:
        path = self.marks / name
        end = time.monotonic() + 20
        while time.monotonic() < end:
            text = path.read_text() if path.exists() else ""
            if text.strip():
                return int(text)
            time.sleep(0.05)
        self.fail(f"{name} was not written")

    def headers(self, draft) -> list:
        return re.findall(r"^== (\S+) ==$", draft.outputs_of_steps["C7"], re.M)

    def test_the_worker_count(self):
        self.assertEqual(max(1, min(4, (os.cpu_count() or 2) // 2)), kc.C7_WORKERS)
        self.assertTrue(1 <= kc.C7_WORKERS <= 4)
        self.assertEqual(kc.C7_WORKERS, kc.KBTools(self.root).workers)
        self.assertEqual(1, kc.KBTools(self.root, workers=1).workers)

    def test_files_run_at_the_same_time_and_all_pass(self):
        files = {"test_stub_meet_a.py": MEET_TEST, "test_stub_meet_b.py": MEET_TEST,
                 "test_stub_two.py": TWO_TEST}
        draft, text, _ = self.c7(files, workers=3)
        self.assertEqual("", text)
        self.assertRegex(draft.tests,
                         r"^4 passed, 1 skipped, 1 warning in [\d.]+s \(3 test files\)$")
        # The three files start before the first one ends.
        self.assertEqual([f"C7 tests: file {n} of 3 {name}: started"
                          for n, name in enumerate(files, 1)], self.echoed[:3])
        self.assertEqual(6, len(self.echoed))
        self.assertEqual([f"{kc.TESTS_DIR}/{name}" for name in files], self.headers(draft))

    def test_one_worker_runs_one_file_at_a_time(self):
        # The other direction: with one worker the first file waits for
        # another file in vain and fails, and the lines come one file after
        # the other, as before the parallel run.
        files = {"test_stub_meet_a.py": MEET_TEST, "test_stub_meet_b.py": MEET_TEST}
        _, text, _ = self.c7(files, workers=1)
        self.assertIn("the KB draft stopped at C7: test_stub_meet_a.py: 1 failed, 1 passed",
                      text)
        self.assertIn("no other file ran at the same time", text)
        self.assertEqual(["C7 tests: file 1 of 2 test_stub_meet_a.py: started",
                          "C7 tests: file 1 of 2 test_stub_meet_a.py: 1 failed",
                          "C7 tests: file 2 of 2 test_stub_meet_b.py: started",
                          "C7 tests: file 2 of 2 test_stub_meet_b.py: 1 passed"],
                         [line.split(" (")[0] for line in self.echoed])

    def test_a_failed_file_does_not_stop_the_other_files(self):
        files = {"test_stub_fast_fail.py": FAST_FAIL_TEST, "test_stub_sleep.py": SLEEP_TEST,
                 "test_stub_two.py": TWO_TEST}
        draft, text, _ = self.c7(files, workers=3)
        self.assertRegex(text, r"^the KB draft stopped at C7: test_stub_fast_fail\.py: "
                               r"1 failed, 3 passed, 1 skipped, 1 warning in [\d.]+s\. "
                               r"FAILED Codes/harmonization/tests/test_stub_fast_fail\.py::"
                               r"TheFastFailTests::test_fails_at_once\. If the change")
        lines = "\n".join(self.echoed)
        self.assertRegex(lines, r"file 1 of 3 test_stub_fast_fail\.py: 1 failed \(")
        self.assertRegex(lines, r"file 2 of 3 test_stub_sleep\.py: 1 passed \(")
        self.assertRegex(lines, r"file 3 of 3 test_stub_two\.py: 2 passed, 1 skipped, "
                                r"1 warning \(")
        self.assertEqual([f"{kc.TESTS_DIR}/{name}" for name in files], self.headers(draft))

    def test_a_timeout_stops_every_file_and_no_process_stays(self):
        files = {"test_stub_two.py": TWO_TEST, "test_stub_hang_a.py": HANG_TEST,
                 "test_stub_hang_b.py": HANG_TEST}
        pids = []

        def echo(line):
            # Read the pids before the stop: the files exist by then.
            if "stopped, it did not finish" in line:
                pids.extend(self.pid(f"test_stub_hang_{x}.{kind}")
                            for x in "ab" for kind in ("pytest", "program"))
            self.echoed.append(line)

        draft, text, took = self.c7(files, workers=3, file_seconds=6, echo=echo)
        self.assertLess(took, 6 + 40)
        self.assertIn("the KB draft stopped at C7: test_stub_hang_a.py did not finish in 6 "
                      "seconds. 1 of 3 test files passed before it: test_stub_two.py. It "
                      "also stopped 1 file that still ran: test_stub_hang_b.py.\n<output>",
                      text)
        # The tail is the output of the file that did not end.
        self.assertIn("test_stub_hang_a.py::TheHangTests::test_a_hang", text)
        self.assertNotIn("test_stub_hang_b.py::", text)
        self.assertEqual(4, len(pids))
        for pid in pids:
            self.assertTrue(_gone(pid), f"the process {pid} still runs")
        lines = "\n".join(self.echoed)
        self.assertRegex(lines, r"file 2 of 3 test_stub_hang_a\.py: stopped, it did not "
                                r"finish in 6 seconds \(\d+\.\d s\)")
        self.assertRegex(lines, r"file 3 of 3 test_stub_hang_b\.py: stopped, because "
                                r"test_stub_hang_a\.py did not finish in time \(\d+\.\d s\)")
        self.assertEqual([f"{kc.TESTS_DIR}/{name}" for name in files], self.headers(draft))

    def test_an_interrupt_ends_every_running_file(self):
        files = {"test_stub_sleep.py": SLEEP_TEST, "test_stub_hang_a.py": HANG_TEST}
        pids = []

        def echo(line):
            self.echoed.append(line)
            if "test_stub_sleep.py: 1 passed" in line:
                pids.extend(self.pid(f"test_stub_hang_a.{kind}")
                            for kind in ("pytest", "program"))
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            self.c7(files, workers=2, echo=echo)
        self.assertEqual(2, len(pids))
        for pid in pids:
            self.assertTrue(_gone(pid), f"the process {pid} still runs")

    def test_the_result_keeps_the_order_of_the_list_when_files_end_in_another_order(self):
        files = {"test_stub_sleep.py": SLEEP_TEST, "test_stub_two.py": TWO_TEST}
        results = {}
        for workers in (2, 1):
            self.echoed.clear()
            draft, text, _ = self.c7(files, workers=workers)
            self.assertEqual("", text)
            ends = [line.split(": ")[1].split(" of ")[0] for line in self.echoed
                    if not line.endswith(": started")]
            results[workers] = (SECONDS_TEXT.sub("S", draft.tests), self.headers(draft), ends)
        # With two workers the second file ends first.
        self.assertEqual(["file 2", "file 1"], results[2][2])
        self.assertEqual(["file 1", "file 2"], results[1][2])
        self.assertEqual("3 passed, 1 skipped, 1 warning in S (2 test files)", results[2][0])
        self.assertEqual(results[1][:2], results[2][:2])

    def test_a_failure_message_keeps_the_order_of_the_list(self):
        files = {"test_stub_sleep_fail.py": SLEEP_FAIL_TEST,
                 "test_stub_fast_fail.py": FAST_FAIL_TEST}
        texts = {}
        for workers in (2, 1):
            self.echoed.clear()
            _, text, _ = self.c7(files, workers=workers)
            texts[workers] = SECONDS_TEXT.sub("S", text.split("\n<output>")[0])
        self.assertEqual(
            "the KB draft stopped at C7: test_stub_fast_fail.py, test_stub_sleep_fail.py: "
            "2 failed in S. FAILED Codes/harmonization/tests/test_stub_sleep_fail.py::"
            "TheSleepTests::test_after_a_sleep FAILED Codes/harmonization/tests/"
            "test_stub_fast_fail.py::TheFastFailTests::test_fails_at_once. If the change "
            "rewords a sentence that a test protects, add a block that says the same thing "
            "instead, or ask the owner for a code change. The tool never changes a test.",
            texts[2])
        self.assertEqual(texts[1], texts[2])

    def test_no_time_left_lets_the_running_files_end_and_names_the_next_file(self):
        files = {"test_stub_sleep.py": SLEEP_TEST, "test_stub_two.py": TWO_TEST,
                 "test_stub_fast_fail.py": FAST_FAIL_TEST}
        real = kc.KBTools._file_limit
        calls = []

        def limit(tools, end):
            calls.append(1)
            return real(tools, end) if len(calls) < 3 else (0, "the C7 budget of 9 seconds")

        with mock.patch.object(kc.KBTools, "_file_limit", limit):
            draft, text, _ = self.c7(files, workers=2)
        self.assertEqual("the KB draft stopped at C7: the C7 budget of 9 seconds ran out "
                         "before test_stub_fast_fail.py. 2 of 3 test files passed before "
                         "it: test_stub_sleep.py, test_stub_two.py.", text)
        self.assertNotIn("C7 tests: file 3 of 3 test_stub_fast_fail.py: started", self.echoed)
        self.assertEqual([f"{kc.TESTS_DIR}/{name}" for name in list(files)[:2]],
                         self.headers(draft))

    def test_a_crash_and_a_failure_both_show_in_the_tail(self):
        # Added (2026-10-10, kb-c7-windows): in K4 run 6 the tail held the
        # last 40 lines of all failed outputs joined, so it showed only
        # test_run_plan_page.py, and the crash of test_band_midpoint.py had no
        # line. Now each failed file has a header and its own last lines.
        files = {"test_stub_crash.py": CRASH_TEST, "test_stub_fast_fail.py": FAST_FAIL_TEST,
                 "test_stub_two.py": TWO_TEST}
        _, text, _ = self.c7(files, workers=3)
        message, _, tail = text.partition("\n<output>\n")
        self.assertRegex(message, r"^the KB draft stopped at C7: test_stub_crash\.py, "
                                  r"test_stub_fast_fail\.py: 1 failed, 2 passed, 1 skipped, "
                                  r"1 warning in [\d.]+s\. test_stub_crash\.py ended with exit "
                                  r"code -?\d+ FAILED Codes/harmonization/tests/"
                                  r"test_stub_fast_fail\.py::TheFastFailTests::"
                                  r"test_fails_at_once\. If the change")
        self.assertRegex("\n".join(self.echoed),
                         r"file 1 of 3 test_stub_crash\.py: exit code -?\d+ \(\d+\.\d s\)")
        self.assertTrue(tail.endswith("\n</output>"), tail)
        tail = tail[:-len("\n</output>")]
        self.assertEqual([f"{kc.TESTS_DIR}/test_stub_crash.py",
                          f"{kc.TESTS_DIR}/test_stub_fast_fail.py"],
                         re.findall(r"^== (\S+) ==$", tail, re.M))
        crash, _, failed = tail.partition(f"== {kc.TESTS_DIR}/test_stub_fast_fail.py ==")
        # pytest -v names the test before it runs, so the crashed test shows.
        self.assertIn("test_stub_crash.py::TheCrashTests::test_a_crash", crash)
        self.assertIn("an invented failure", failed)
        self.assertRegex(failed, r"1 failed in [\d.]+s")
        self.assertNotIn("test_stub_two.py", tail)
        self.assertLessEqual(len(tail.splitlines()), kc.HANG_TAIL_LINES)
        # The other direction: without the two failed files, C7 passes as
        # before, with no message and the same count text.
        self.echoed.clear()
        draft, text, _ = self.c7({"test_stub_two.py": TWO_TEST}, workers=3)
        self.assertEqual("", text)
        self.assertRegex(draft.tests,
                         r"^2 passed, 1 skipped, 1 warning in [\d.]+s \(1 test file\)$")


class TheDeadlineTests(KBCase):
    """The dry run stops itself before the wrapper and still reports."""

    def test_a_slow_step_ends_at_the_deadline_and_the_report_comes(self):
        start = time.monotonic()
        with mock.patch.object(kc, "DRY_RUN_SECONDS", 15), \
                mock.patch.dict(os.environ, {"KB_STUB_FAULT": "slow"}):
            status, text = self.tools().dry_run(change=stipend(), messages=MESSAGES)
        self.assertLess(time.monotonic() - start, 15 + 20)
        self.assertEqual(1, status)
        self.assertRegex(text, r"Result: STOPPED\. the KB draft stopped at C1: it did not "
                               r"finish in \d+ seconds, the time left of the 15 seconds of "
                               r"the dry run\.")
        self.assertIn("\n  C1 ", text)
        self.assertIn("GitHub sign-in: found.", text)
        self.assertRegex("\n".join(self.echoed), r"C1 build: stopped \(\d+\.\d s\)")
        self.assertEqual(("kb_change_dry_run", "failed"), self.kinds()[-1])

    def test_no_time_left_stops_before_the_next_step(self):
        with mock.patch.object(kc, "DRY_RUN_SECONDS", 0):
            status, text = self.tools().dry_run(change=stipend(), messages=MESSAGES)
        self.assertEqual(1, status)
        self.assertIn("Result: STOPPED. the KB draft stopped at fetch: the dry run used "
                      "its 0 seconds, so it stops here and reports.", text)
        self.assertIn("GitHub sign-in: found.", text)
        self.assertFalse(self.world.work.exists())

    def test_the_deadline_ends_with_the_dry_run(self):
        tools = self.tools()
        tools.dry_run(change=stipend(), messages=MESSAGES)
        self.assertIsNone(tools._deadline)
        self.assertEqual(cc.GIT_LOCAL_SECONDS, tools._cap(cc.GIT_LOCAL_SECONDS))


class TheLimitTests(unittest.TestCase):

    def test_the_dry_run_and_the_sign_in_check_end_before_the_wrapper(self):
        # The mailbox wrapper kb_dry_run.py (harmonization-prep-2) stops the
        # dry run after TIMEOUT_SECONDS.
        # CHANGED (2026-10-10, kb-c7-parallel): the wrapper limit is 3300, not
        # 1800. The main session raised TIMEOUT_SECONDS of kb_dry_run.py on
        # harmonization-prep-2 to 3300, because K4 run 5 showed that C7 needs
        # far more time on the laptop. The rule of the test stays: the dry
        # run and the sign-in check end before the wrapper.
        self.assertLess(kc.DRY_RUN_SECONDS + kc.SIGN_IN_SECONDS, 3300)
        self.assertLessEqual(kc.FILE_SECONDS, kc.TEST_SECONDS)
        self.assertLess(kc.TEST_SECONDS, kc.DRY_RUN_SECONDS)
        self.assertLess(kc.STEP_SECONDS, kc.DRY_RUN_SECONDS)
        # The sign-in check: git credential fill and one GitHub request.
        import inspect  # noqa: PLC0415
        self.assertIn("timeout=30", inspect.getsource(cc.credential_token))
        self.assertIn("timeout=30", inspect.getsource(cc.GitHubClient._request))
        self.assertGreaterEqual(kc.SIGN_IN_SECONDS, 30 + 30)

    def test_each_command_gets_the_time_left_of_the_dry_run(self):
        tools = kc.KBTools(HARMONIZATION.parents[1], git_exe=REAL_GIT or "git")
        self.assertEqual(600, tools._cap(600))
        tools._deadline = time.monotonic() + 50.5
        self.assertEqual(50, tools._cap(600))
        self.assertEqual(20, tools._cap(20))
        tools._deadline = time.monotonic() - 1
        with self.assertRaises(kc.StepFailed):
            tools._cap(20)
        self.assertEqual(tools._cap, tools.git().cap)

    def test_the_count_line_is_parsed_and_written_as_pytest_does(self):
        self.assertEqual(({"failed": 1, "passed": 3, "warning": 2}, 0.42),
                         kc.pytest_counts("x\n1 failed, 3 passed, 2 warnings in 0.42s\n"))
        self.assertEqual(({"passed": 668, "skipped": 4}, 109.52), kc.pytest_counts(
            "==== 668 passed, 4 skipped in 109.52s (0:01:49) ====\n"))
        self.assertIsNone(kc.pytest_counts("no tests ran in 0.01s\n"))
        self.assertEqual("1 passed, 1 warning, 2 errors",
                         kc.count_text({"error": 2, "passed": 1, "warning": 1}))
        self.assertEqual("2 failed, 1 passed, 2 warnings, 1 error",
                         kc.count_text({"passed": 1, "error": 1, "warning": 2, "failed": 2}))


class TheListTests(unittest.TestCase):

    def test_the_kb_test_list_is_complete(self):
        self.assertEqual([], kc.unlisted_kb_tests(HERE))
        self.assertEqual([], [n for n in kc.KB_TESTS if not (HERE / n).is_file()])

    def test_a_new_schema_test_that_is_not_in_the_list_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "test_new_rule.py").write_text('PATH = "schema-policies.json"\n')
            (folder / "test_golden_screen.py").write_text('GOLDEN = "golden/x.txt"\n')
            (folder / "test_other.py").write_text("X = 1\n")
            (folder / "test_kb_change.py").write_text('X = "VAR-"\n')
            (folder / "test_kb_pins.py").write_text('X = "VAR-"\n')
            self.assertEqual(["test_golden_screen.py", "test_new_rule.py"],
                             kc.unlisted_kb_tests(folder))

    def test_the_kb_files_keep_their_bytes_after_a_rewrite(self):
        """The pin commit rewrites the two JSON files; only the edited lines change."""
        root = HARMONIZATION.parents[1] / S
        for name in ("schema-sources.json", "schema-policies.json"):
            raw = (root / name).read_bytes()
            self.assertEqual(raw, (json.dumps(json.loads(raw), indent=2) + "\n").encode())

    def test_the_tools_are_named_and_one_is_gated(self):
        self.assertEqual(("read_knowledge", "propose_kb_change"), kc.TOOL_NAMES)
        self.assertEqual(("propose_kb_change",), kc.GATED_TOOL_NAMES)


# Added (2026-10-10, kb-windows-paths): the git object names of the chain.
REPO = HARMONIZATION.parents[1]
WINDOWS_PAGE = PureWindowsPath("Environment Prepping\\GLD Schema\\SUR\\VAR-x.md")
POSIX_PAGE = "Environment Prepping/GLD Schema/SUR/VAR-x.md"
ISCED_PAGE = f"{S}/SUR/VAR-isced_version.md"
EMPSTAT_PAGE = f"{S}/{EMPSTAT}"
CHAIN_MODULES = (kc.AUDIT, kc.CATALOG, "Codes/harmonization/kb_change.py",
                 "Codes/harmonization/kb_pages.py")


def load_audit():
    """build_contract_output_audit.py as a module, as test_schema_contract_audit does."""
    spec = importlib.util.spec_from_file_location("kb_windows_audit", REPO / kc.AUDIT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WindowsFolder:
    """A folder whose paths come back as Windows gives them.

    relative_to() joins the parts with "\\", as str(Path) does on Windows.
    "/" gives the real path, so the files are read as before.
    """

    def __init__(self, path):
        self.path = Path(path)

    def __truediv__(self, name):
        return self.path / name

    def rglob(self, pattern):
        return [WindowsFolder(p) for p in self.path.rglob(pattern)]

    def relative_to(self, other):
        return PureWindowsPath(*self.path.relative_to(other).parts)


REAL_CHECK_OUTPUT = subprocess.check_output


class GitSpy:
    """subprocess.check_output that records each git object name."""

    def __init__(self):
        self.names = []

    def __call__(self, args, **kwargs):
        if args[:2] == ["git", "show"]:
            self.names.append(args[2])
        return REAL_CHECK_OUTPUT(args, **kwargs)


GIT_COMMANDS = ("show", "cat-file", "ls-tree", "rev-parse", "log", "diff", "grep",
                "merge-base", "rev-list", "status", "add", "commit", "worktree",
                "config", "remote", "blame", "archive", "checkout", "push", "fetch",
                "ls-remote")
# A <src>:<dst> of these commands is a refspec, not a git object name.
REFSPEC_COMMANDS = ("push", "fetch", "ls-remote")


def _builds_a_colon(node) -> bool:
    """An f-string or a "+" of texts that puts a ":" between two parts."""
    if isinstance(node, ast.JoinedStr):
        return any(isinstance(part, ast.Constant) and ":" in str(part.value)
                   for part in node.values)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
        return any(isinstance(part, ast.Constant) and isinstance(part.value, str)
                   and ":" in part.value for part in ast.walk(node))
    return False


def object_names(source: str) -> tuple[int, list[str]]:
    """The git object names of the git argument lists of ``source``.

    Gives the number made by git_object(...) and the text of each one that
    is made in another way (an f-string or a "+").
    """
    made, other = 0, []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.List) or not node.elts:
            continue
        words = node.elts
        if isinstance(words[0], ast.Constant) and words[0].value == "git":
            words = words[1:]
        if (not words or not isinstance(words[0], ast.Constant)
                or words[0].value not in GIT_COMMANDS
                or words[0].value in REFSPEC_COMMANDS):
            continue
        for word in words[1:]:
            name = (getattr(word.func, "id", None) or getattr(word.func, "attr", None)
                    if isinstance(word, ast.Call) else None)
            if name == "git_object":
                made += 1
            elif _builds_a_colon(word):
                other.append(ast.unparse(word))
    return made, other


class TheObjectPathHelperTests(unittest.TestCase):

    def test_a_windows_path_gets_forward_slashes(self):
        self.assertEqual(POSIX_PAGE, catalog.git_path(WINDOWS_PAGE))
        self.assertEqual(POSIX_PAGE, catalog.git_path(str(WINDOWS_PAGE)))
        self.assertEqual("b01a198:" + POSIX_PAGE, catalog.git_object("b01a198", WINDOWS_PAGE))

    def test_a_posix_path_stays_as_it_is(self):
        self.assertEqual(POSIX_PAGE, catalog.git_path(POSIX_PAGE))
        self.assertEqual(POSIX_PAGE, catalog.git_path(PurePosixPath(POSIX_PAGE)))
        self.assertEqual("HEAD:" + POSIX_PAGE, catalog.git_object("HEAD", POSIX_PAGE))

    def test_the_old_conversion_gives_backslashes(self):
        """str() of a Windows path, the conversion of the K4 run 2 audit."""
        self.assertEqual("Environment Prepping\\GLD Schema\\SUR\\VAR-x.md", str(WINDOWS_PAGE))


@needs_git
class TheWindowsObjectNameTests(unittest.TestCase):
    """Each chain function that names a file in a commit, given Windows paths."""

    @classmethod
    def setUpClass(cls):
        cls.audit = load_audit()
        cls.sources = json.loads((catalog.ROOT / "schema-sources.json").read_text(
            encoding="utf-8"))

    def old_conversion(self):
        """git_path as str(): the object name of the old code."""
        return mock.patch.object(catalog, "git_path", str)

    def guidance(self):
        spy = GitSpy()
        with mock.patch.object(self.audit, "ROOT", WindowsFolder(self.audit.ROOT)), \
                mock.patch.object(self.audit.subprocess, "check_output", spy):
            try:
                return self.audit._guidance_metadata("isced_version", self.sources), spy
            except subprocess.CalledProcessError as error:
                return error, spy

    def test_the_audit_reads_a_page_found_with_a_windows_path(self):
        self.assertNotIn("isced_version", self.sources["files"])
        (metadata, path), spy = self.guidance()
        self.assertEqual("isced_version", metadata["variable_name"])
        self.assertEqual(ISCED_PAGE, path)
        commit, _ = catalog.guidance_source("isced_version", self.sources)
        self.assertEqual([f"{commit}:{ISCED_PAGE}"], spy.names)

    def test_the_old_audit_conversion_stops_with_exit_code_128(self):
        """The K4 run 2 result: git show exits 128 on a backslash path."""
        with self.old_conversion():
            error, spy = self.guidance()
        self.assertIsInstance(error, subprocess.CalledProcessError)
        self.assertEqual(128, error.returncode)
        self.assertEqual(1, len(spy.names))
        self.assertTrue(spy.names[0].endswith(
            ":Environment Prepping\\GLD Schema\\SUR\\VAR-isced_version.md"), spy.names)

    def test_the_audit_with_windows_paths_gives_the_committed_bytes(self):
        audit = self.audit
        with mock.patch.object(audit, "ROOT", WindowsFolder(audit.ROOT)):
            document = audit.build_document()
        rendered = {
            audit.JSON_OUT: json.dumps(document, ensure_ascii=False, indent=2) + "\n",
            audit.CSV_OUT: audit.render_csv(document),
            audit.MD_OUT: audit.render_markdown(document)}
        for path, text in rendered.items():
            self.assertEqual(path.read_bytes(), text.encode("utf-8"), path.name)

    def windows_sources(self, variable, path):
        files = dict(self.sources["files"], **{variable: path})
        return dict(self.sources, files=files)

    def test_the_catalog_reads_a_page_named_with_a_windows_path(self):
        expected = catalog.load_guidance("empstat", self.sources)
        windows = PureWindowsPath(EMPSTAT_PAGE)
        for path in (windows, str(windows)):
            with self.subTest(path=repr(path)):
                found = catalog.load_guidance("empstat", self.windows_sources("empstat", path))
                self.assertEqual(expected, found)
                self.assertEqual(EMPSTAT_PAGE, found[2]["path"])

    def test_the_old_catalog_conversion_stops_with_exit_code_128(self):
        sources = self.windows_sources("empstat", str(PureWindowsPath(EMPSTAT_PAGE)))
        with self.old_conversion(), mock.patch.object(catalog.subprocess, "check_output",
                                                      GitSpy()) as spy:
            with self.assertRaises(subprocess.CalledProcessError) as caught:
                catalog.load_guidance("empstat", sources)
        self.assertEqual(128, caught.exception.returncode)
        self.assertIn("\\GLD Schema\\LAB\\VAR-empstat.md", spy.names[0])

    def test_the_kb_tool_shows_a_file_named_with_a_windows_path(self):
        head = fakes.git(REPO, "rev-parse", "HEAD")
        kb = kc.GitKnowledge(cc.Git(REAL_GIT), REPO, head)
        expected = kb.show(EMPSTAT_PAGE)
        self.assertIn("variable_name: empstat", expected)
        self.assertEqual(expected, kb.show(PureWindowsPath(EMPSTAT_PAGE)))
        with self.old_conversion():
            with self.assertRaises(kc.KBError) as caught:
                kb.show(PureWindowsPath(EMPSTAT_PAGE))
        self.assertIn(f"is not in {head[:7]}", str(caught.exception))
        self.assertEqual(f"{head}:{str(PureWindowsPath(EMPSTAT_PAGE))}",
                         kb.git.calls[-1][-1])


class TheObjectNameRuleTests(unittest.TestCase):
    """No chain module builds a <rev>:<path> object name without git_object."""

    # The git object names of each module (the call sites of git_object).
    EXPECTED = {kc.AUDIT: 5, kc.CATALOG: 1, "Codes/harmonization/kb_change.py": 9,
                "Codes/harmonization/kb_pages.py": 0}

    def test_every_object_name_of_the_chain_comes_from_git_object(self):
        self.assertEqual(set(CHAIN_MODULES), set(self.EXPECTED))
        for rel in CHAIN_MODULES:
            with self.subTest(module=rel):
                made, other = object_names((REPO / rel).read_text(encoding="utf-8"))
                self.assertEqual([], other)
                self.assertEqual(self.EXPECTED[rel], made)

    def test_the_rule_finds_an_object_name_made_in_the_old_way(self):
        """INVENTED lines in the forms of d42c304, and the allowed forms."""
        source = "\n".join([
            "subprocess.check_output(['git', 'show', f'{commit}:{path}'], cwd=REPO)",
            "subprocess.check_output(['git', 'show', commit + ':' + path], cwd=REPO)",
            "git_bytes(git, ['show', f'HEAD:{name}'], folder)",
            "git.run(['cat-file', '-e', f'{sha}:{path}'], folder)",
            "git_bytes(git, ['show', git_object('HEAD', name)], folder)",
            "catalog.git_object(commit, path)",
            "git.run(['push', 'origin', f'HEAD:refs/heads/{branch}'], folder)",
            "git.run(['rev-parse', f'{BASE_REF}^{{commit}}'], folder)"])
        made, other = object_names(source)
        self.assertEqual(1, made)
        self.assertEqual(["f'{commit}:{path}'", "commit + ':' + path", "f'HEAD:{name}'",
                          "f'{sha}:{path}'"], other)

    @needs_git
    def test_the_rule_finds_the_fifteen_old_object_names_of_d42c304(self):
        old = "d42c3045"
        if subprocess.run([REAL_GIT, "cat-file", "-e", old + "^{commit}"], cwd=str(REPO),
                          capture_output=True).returncode:
            self.skipTest("d42c304 is not in this clone")
        found = {}
        for rel in CHAIN_MODULES:
            source = fakes.git(REPO, "show", catalog.git_object(old, rel))
            found[rel] = object_names(source)
        self.assertEqual({rel: 0 for rel in CHAIN_MODULES},
                         {rel: made for rel, (made, _) in found.items()})
        self.assertEqual([5, 1, 9, 0], [len(other) for _, other in found.values()])


@needs_git
class TheStatusNameTests(unittest.TestCase):
    """status_names gives each name of git status whole (C0 and C8)."""

    def test_each_name_is_whole_and_has_no_quotes(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            env = fakes.git_environment(tmp)
            repo = tmp / "repo"
            repo.mkdir()
            fakes.git(repo, "init", "--quiet", "-b", "main", env=env)
            folder = "Env Prep/GLD Schema"
            fakes.write_files(repo, {f"{folder}/x y.json": "{}\n", f"{folder}/z.json": "{}\n",
                                     f"{folder}/old.json": "{}\n"})
            fakes.git(repo, "add", "-A", env=env)
            fakes.git(repo, "commit", "--quiet", "-m", "Invented files", env=env)
            fakes.write_files(repo, {f"{folder}/x y.json": "[]\n", f"{folder}/z.json": "[]\n",
                                     f"{folder}/new file.json": "{}\n"})
            fakes.git(repo, "mv", f"{folder}/old.json", f"{folder}/re named.json", env=env)
            git = cc.Git(REAL_GIT)
            with mock.patch.dict(os.environ, env):
                names = kc.status_names(git, ["--untracked-files=all", "--", folder], repo)
                old = old_status_names(git, ["--untracked-files=all", "--", folder], repo)
        expected = [f"{folder}/re named.json", f"{folder}/x y.json", f"{folder}/z.json",
                    f"{folder}/new file.json"]
        self.assertEqual(sorted(expected), sorted(names))
        self.assertEqual(len(expected), len(names))
        self.assertNotEqual(sorted(expected), sorted(old))
        self.assertTrue([n for n in old if n.startswith('"') or n.endswith('"')], old)


@needs_git
@unittest.skipUnless(os.environ.get("GLD_KB_SLOW") == "1",
                     "the slow test runs with GLD_KB_SLOW=1 (about two minutes)")
class TheRepositoryDryRunTests(unittest.TestCase):
    """The dry run on a clone of this repository: the real chain and KB_TESTS."""

    def test_an_invented_change_passes_c0_to_c8_on_the_repository(self):
        repo = HARMONIZATION.parents[1]
        common = subprocess.run(["git", "rev-parse", "--path-format=absolute",
                                 "--git-common-dir"], cwd=str(repo), capture_output=True,
                                text=True, check=True).stdout.strip()
        head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo),
                              capture_output=True, text=True, check=True).stdout.strip()
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp).resolve()
            env = fakes.git_environment(tmp)
            with mock.patch.dict(os.environ, env), \
                    mock.patch.object(cc, "_default_opener", _no_real_network):
                origin = tmp / "origin.git"
                fakes.git(tmp, "clone", "--quiet", "--bare", common, str(origin))
                fakes.git(origin, "update-ref", "refs/heads/harmonization-2", head)
                checkout = tmp / "laptop" / "gld-ai-agent"
                fakes.git(tmp, "clone", "--quiet", "--branch", "harmonization-2",
                          str(origin), str(checkout))
                helper = ("!f() { test \"$1\" = get && echo username=x-access-token "
                          f"&& echo password={fakes.FAKE_TOKEN}; }}; f")
                fakes.git(checkout, "config", "credential.helper", helper)
                github = fakes.FakeGitHub(origin, tmp)
                echoed = []
                tools = kc.KBTools(checkout, work_dir=tmp / "work",
                                   ledger_path=tmp / "kb_changes.jsonl", git_exe=REAL_GIT,
                                   repository=fakes.REPOSITORY, opener=github,
                                   today=lambda: DATE, sleep=lambda s: None,
                                   echo=echoed.append)
                status, text = tools.dry_run()
                print(text)
                self.assertEqual(0, status, text)
                self.assertIn(f"({len(kc.KB_TESTS)} test files)", text)
                files = tools.last_draft.files
                for name in (f"{S}/LAB/VAR-empstat.md", f"{S}/LAB/VAR-empstat_2.md",
                             f"{S}/schema-sources.json", f"{S}/schema-policies.json",
                             f"{S}/contract schema/contract_empstat.json",
                             f"{S}/output schema/output_empstat.json",
                             f"{S}/contract-output-audit.json"):
                    self.assertIn(name, files)
                self.assertEqual(9, len(files), files)
                self.assertEqual({}, github.pulls)


class TheC7DiagnoseTests(unittest.TestCase):
    """Added (2026-10-10, K4 run 4): the stack dump time and the text of a
    file with no pytest count line. INVENTED outputs."""

    def test_the_dump_comes_after_300_seconds_or_a_third_of_a_short_limit(self):
        # CHANGED (2026-10-10, kb-c7-windows): DUMP_SECONDS is 300, not 60.
        # In K4 run 6 the 60-second dump came during normal tests of the
        # laptop, and test_band_midpoint.py crashed (likely cause, not
        # proven). The name said "60_seconds", and dump_after(300) was 60. It
        # is now a third of 300. The formula did not change.
        self.assertEqual(300, kc.DUMP_SECONDS)
        self.assertEqual(300, kc.dump_after(kc.FILE_SECONDS))
        self.assertEqual(300, kc.dump_after(900))
        self.assertEqual(300, kc.dump_after(2400))
        self.assertEqual(100, kc.dump_after(300))
        self.assertEqual(10, kc.dump_after(30))
        self.assertEqual(5, kc.dump_after(16))
        self.assertEqual(5, kc.dump_after(3))

    def test_a_count_line_with_subtests_is_read(self):
        found = kc.pytest_counts("x\n=== 18 passed, 7 subtests passed in 61.10s (0:01:01) ===\n")
        self.assertEqual(({"passed": 18, "subtests passed": 7}, 61.10), found)
        self.assertEqual("18 passed, 7 subtests passed", kc.count_text(found[0]))
        self.assertIsNotNone(kc.pytest_counts("1 failed, 2 passed, 1 subtest failed in 0.5s"))
        self.assertIsNone(kc.pytest_counts("no tests ran in 0.01s"))

    def test_a_file_with_no_count_line_shows_its_exit_code_and_last_line(self):
        self.assertEqual(
            "no tests collected, exit code 5; last line: no tests ran in 0.01s",
            kc.no_count_text(5, "collected 0 items\n\n===== no tests ran in 0.01s =====\n"
                                .replace("===== ", "").replace(" =====", "")))
        self.assertEqual("no pytest count line, exit code 0; last line: (no output)",
                         kc.no_count_text(0, ""))
        long_line = "x" * 300
        self.assertTrue(kc.no_count_text(0, long_line).endswith(long_line))

    def test_an_exit_code_above_255_shows_also_in_hex(self):
        # Added (2026-10-10, kb-c7-windows): K4 run 6 showed exit code
        # 3221225477. Windows documents its crash codes in hex: 0xC0000005 is
        # an access violation.
        self.assertEqual("exit code 3221225477 (0xC0000005)", kc.exit_code_text(3221225477))
        self.assertEqual("exit code 256 (0x00000100)", kc.exit_code_text(256))
        # The other direction: a code up to 255 and a signal stay as before.
        self.assertEqual("exit code 255", kc.exit_code_text(255))
        self.assertEqual("exit code 1", kc.exit_code_text(1))
        self.assertEqual("exit code -6", kc.exit_code_text(-6))

    def crashed(self, code: int, output: str):
        """_c7_end on an INVENTED file that ended with ``code``."""
        item = kc._C7File(4, 33, f"{kc.TESTS_DIR}/test_x.py", 900, "")
        item.proc = SimpleNamespace(returncode=code)
        item._text = output
        item.started, item.end = 0.0, 129.3
        echoed = []
        with tempfile.TemporaryDirectory() as tmp:
            kc.KBTools(Path(tmp), echo=echoed.append)._c7_end(item)
        return item, echoed

    def test_a_crashed_file_shows_its_exit_code_also_in_hex(self):
        item, echoed = self.crashed(3221225477, "an invented line\n")
        self.assertEqual("failed", item.result)
        self.assertEqual(["test_x.py ended with exit code 3221225477 (0xC0000005)"],
                         item.failed_lines)
        self.assertEqual(["C7 tests: file 4 of 33 test_x.py: exit code 3221225477 "
                          "(0xC0000005) (129.3 s)"], echoed)
        # The other direction: exit code 1 with no FAILED line shows as before.
        item, echoed = self.crashed(1, "an invented line\n")
        self.assertEqual(["test_x.py ended with exit code 1"], item.failed_lines)
        self.assertEqual(["C7 tests: file 4 of 33 test_x.py: exit code 1 (129.3 s)"], echoed)

    def test_the_tail_of_failed_files_has_a_header_and_40_lines_each(self):
        # Added (2026-10-10, kb-c7-windows). INVENTED outputs.
        def output(name, count):
            return "\n".join(f"{name} invented line {n}" for n in range(1, count + 1)) + "\n"

        lines = kc.failed_tails([("t/test_a.py", output("a", 100))]).split("\n")
        self.assertEqual(41, len(lines))
        self.assertEqual("== t/test_a.py ==", lines[0])
        self.assertEqual(["a invented line 61", "a invented line 100"], [lines[1], lines[-1]])
        # A short output keeps every line, and an empty one keeps its header.
        self.assertEqual("== t/test_a.py ==\nonly line\n== t/test_b.py ==",
                         kc.failed_tails([("t/test_a.py", "only line\n"),
                                          ("t/test_b.py", "")]))
        self.assertEqual("", kc.failed_tails([]))
        # Four files keep 40 lines each. Five files (as in K4 run 6) keep 39
        # each, so the tail stays within HANG_TAIL_LINES.
        for count, each in ((4, 40), (5, 39), (33, 5)):
            outputs = [(f"t/test_{n:02d}.py", output(f"f{n}", 100)) for n in range(count)]
            lines = kc.failed_tails(outputs).split("\n")
            self.assertLessEqual(len(lines), kc.HANG_TAIL_LINES)
            self.assertEqual([name for name, _ in outputs],
                             re.findall(r"^== (\S+) ==$", "\n".join(lines), re.M))
            self.assertEqual(count * (each + 1), len(lines))
            self.assertEqual(f"f{count - 1} invented line 100", lines[-1])
        # More files than the cap: the tail still stops at the cap.
        many = [(f"t/test_{n}.py", "x\n") for n in range(kc.HANG_TAIL_LINES + 50)]
        self.assertEqual(kc.HANG_TAIL_LINES, len(kc.failed_tails(many).split("\n")))


if __name__ == "__main__":
    unittest.main()
