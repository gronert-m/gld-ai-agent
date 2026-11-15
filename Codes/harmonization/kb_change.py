"""Read the knowledge base, draft a change of it, and open a pull request.

Added (2026-10-09, kb-k1k2). Owner, 2026-10-09: "I want to create a way for
the agents, all of them, to refine the knowledge base, the VARs, make a pull
request, update contracts, and show it to me". The build spec is
~/Downloads/gld-designs/kb-refine-SPEC.md, sections 2 to 10. The owner
answered on 2026-10-09: the entry of each change goes into its own file
(kb-changes/<name>.md), the owner merges on GitHub with a merge commit, and
the tool never merges.

Two tools and two commands:

- read_knowledge (free): the page family of a variable, its policy
  statements, or a search, at origin/harmonization-2.
- propose_kb_change (one typed yes): kb_pages.py checks and applies the
  change. Code drafts it in a detached git worktree outside the running
  checkout, runs the free chain C0 to C8, and shows the panel. After a typed
  yes, code pushes the new branch kb/<date>-<variable> and opens a pull
  request into harmonization-2.
- kb_change.py --redraft kb/<name>: drafts a recorded change again from the
  newest harmonization-2, on a new branch. One typed yes.
- kb_change.py --dry-run: drafts one INVENTED change with no push and prints
  the times and the checks. It is the laptop proof (K4).

The rules of every function:

- The tool never writes a file of the running checkout. It writes only in
  its own worktree.
- No git command forces, resets, rebases or deletes. The Git runner of
  code_change.py refuses those words.
- Nothing leaves the laptop before the person types yes. Nothing merges.
- The GitHub sign-in comes from "git credential fill" and goes into one
  request header only.
- Every chain step gets PYTHONUTF8=1 and the folder of the chosen git first
  on PATH. The Windows Python of the laptop otherwise writes the code page.

The tools are not mounted in a conversation yet. Build K3 mounts them in [s].
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
from dataclasses import dataclass, field
from datetime import date as _date, datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_change as cc  # noqa: E402
import gld_settings  # noqa: E402
import kb_pages as kp  # noqa: E402
import runlog  # noqa: E402
import ui  # noqa: E402
from schema_catalog import generic_guidance_line, git_object  # noqa: E402

REPO = HERE.parents[1]
SCHEMA = kp.SCHEMA
BASE_BRANCH = "harmonization-2"
BASE_REF = f"refs/remotes/origin/{BASE_BRANCH}"
BRANCH_PREFIX = "kb/"
TOOL_NAMES = ("read_knowledge", "propose_kb_change")
GATED_TOOL_NAMES = ("propose_kb_change",)
WORK_DIR_SETTING = "GLD_KB_CHANGE_DIR"
LEDGER_NAME = "kb_changes.jsonl"
RECORDS = f"{SCHEMA}/kb-changes"
CATALOG = "Codes/harmonization/schema_catalog.py"
AUDIT = f"{SCHEMA}/build_contract_output_audit.py"
AUDIT_JSON = f"{SCHEMA}/contract-output-audit.json"
FIXTURE = "Codes/harmonization/tests/schema_fixtures/age-exact.json"
TESTS_DIR = "Codes/harmonization/tests"
GENERATED = ("contract schema", "output schema")
STEP_SECONDS = 600
# CHANGED (2026-10-10, kb-c7-progress): C7 runs each test file in its own
# pytest process. FILE_SECONDS is the limit of one file, and TEST_SECONDS is
# the limit of all files of C7. TEST_SECONDS was 1800, the limit of the one
# pytest run of all files. The mailbox wrapper of the dry run (kb_dry_run.py
# on harmonization-prep-2) also stops after 1800 seconds, so on the laptop
# the wrapper always stopped first, and nothing named the step or the file.
# DRY_RUN_SECONDS is the time of the dry run from the fetch to C8: each step,
# each test file and each git command gets the time that is left. After it,
# the sign-in check needs at most SIGN_IN_SECONDS (git credential fill, 30
# seconds, and one GitHub request, 30 seconds), so the report comes before
# the time limit of the wrapper.
# CHANGED (2026-10-10, kb-c7-parallel): the limits come from K4 run 5
# (2026-10-10, request 20261010-070434-kb-dry-run). The laptop ran the C7
# files 14 to 25 times slower than the Mac: test_age_domain.py 51.3 s (Mac
# 2.0 s), test_apprentice_rule_pages.py 12.1 s (0.8 s), test_arithmetic.py
# 44.1 s (3.1 s), and test_band_midpoint.py did not end in 300 s (14.3 s).
# On the Mac the 33 files take 129.3 s one at a time. The largest are
# test_schema_contract_audit.py 27.5 s and test_card_talk_followups.py
# 19.8 s, so a file can need about 700 s on the laptop (27.5 s x 25). With
# one file at a time, C7 needs about 35 to 40 minutes there. The steps
# before C7 took about 230 s (C0 75.4, C1 25.1, C2 50.0, C3 47.5, C4 24.7).
# C7 now runs C7_WORKERS files at a time. FILE_SECONDS was 300,
# TEST_SECONDS was 1200, and DRY_RUN_SECONDS was 1650. The wrapper
# (kb_dry_run.py, TIMEOUT_SECONDS) now stops after 3300 seconds, and
# DRY_RUN_SECONDS + SIGN_IN_SECONDS ends before it.
FILE_SECONDS = 900
TEST_SECONDS = 2400
DRY_RUN_SECONDS = 3000
# Added (2026-10-10, kb-c7-parallel): the C7 files that run at the same
# time: half of the processors, and at most 4. The files share the disk and
# the processors, so one file can take longer than when it runs alone.
C7_WORKERS = max(1, min(4, (os.cpu_count() or 2) // 2))
SIGN_IN_SECONDS = 60
RETRY_SECONDS = 5
MAX_MOVES = 3
MAX_ANSWER_CHARS = 200_000
SEARCH_HITS = 40
PANEL_WIDTH = 76
ONEDRIVE_SETTINGS = ("OneDrive", "OneDriveCommercial", "OneDriveConsumer")

# C7: the test files that read the knowledge base (spec section 7), and
# test_kb_pins.py of K0. CHANGED (2026-10-09, kb-k1k2): the spec lists 29
# files and test_kb_pins.py. Its own rule (a test file that names one of
# KB_TEST_WORDS) also names test_card_talk_followups.py,
# test_lstatus_snapshot.py and test_run_plan_page.py, which compare golden/
# files. They are in the list, so the rule and the list agree.
KB_TESTS = (
    "test_age_domain.py", "test_apprentice_rule_pages.py", "test_arithmetic.py",
    "test_band_midpoint.py", "test_card_talk_followups.py",
    "test_constructions.py", "test_crosswalk.py", "test_data_logic.py",
    "test_ed_mod_age_rule.py", "test_hhid_rule.py", "test_household_fill.py",
    "test_household_head.py", "test_hsize_count.py", "test_icls_rule.py",
    "test_industry_groups.py", "test_kb_pins.py", "test_labor_rules.py",
    "test_labor_var_pages.py", "test_lstatus_column_index.py",
    "test_lstatus_snapshot.py", "test_minimum_age_pages.py",
    "test_minimum_ages.py", "test_ocusec_international_page.py",
    "test_own_use_page.py", "test_pad_full.py", "test_plan_page.py",
    "test_route_strategy_list.py", "test_run_plan_page.py",
    "test_schema_catalog.py", "test_schema_contract_audit.py",
    "test_template_adapter.py", "test_thesaurus.py", "test_weight_rule.py",
    # CHANGED (2026-10-27, the card agent): the test of the best-source rule
    # reads the 51 contracts and the VAR pages.
    "test_best_source_rule.py",
    # CHANGED (2026-11-14, the do-file form): the test of the do-file form
    # compares a golden/ file.
    "test_dofile_form.py")
# The tests of this tool. They read fixed commits and temporary
# repositories, never the current knowledge base, so C7 does not run them.
# CHANGED (2026-10-09, kb-lf-writes): test_kb_lf_writes.py checks the line
# ends of the writers in a clone. It checks no rule of the knowledge base.
KB_TOOL_TESTS = ("test_kb_pages.py", "test_kb_change.py", "test_kb_lf_writes.py")
KB_TEST_WORDS = ("schema-sources", "schema-policies", "source_overrides",
                 "load_guidance", "guidance_source", "semantic_requirements",
                 "x-gld", "contract schema", "VAR-", "golden/")

MERGE_RULES = (
    'Merge with "Create a merge commit". A squash or a rebase gives the page '
    "commit a new hash or none, and the pin then names a commit outside "
    "harmonization-2.",
    'Merge only when GitHub shows "no conflicts".',
    "When GitHub shows a conflict, never use the web editor and never edit a "
    "generated file by hand. Run the redraft, then close the old pull "
    "request.",
    "After the merge, pull harmonization-2 on the laptop. The next run asks "
    "the rebuild question once for each named agent.")

# The INVENTED change of the dry run (K4). The panel and the record say
# INVENTED, and the dry run never pushes.
DRY_RUN_MESSAGES = ("INVENTED dry run message: a stipend counts as pay for "
                    "an apprentice",)


def dry_run_change(kb: kp.Knowledge) -> dict:
    """One INVENTED additive change on the empstat pages, as spec 4.1."""
    rel = "LAB/VAR-empstat.md"
    lines = kb.page_text(rel).split("\n")
    line = lines.index("## Common mistakes") + 1
    return {
        "title": "INVENTED dry run: a stipend is payment evidence",
        "gap": [{"file": rel, "line": line, "kind": "missing",
                 "quote": "Common mistakes",
                 "note": "INVENTED: the dry run needs one gap."}],
        "person_words": ["a stipend counts as pay for an apprentice"],
        "reason": "INVENTED: the laptop proof of the knowledge-base change "
                  "tool. Nothing is pushed.",
        "conflicts": [],
        "page_edits": [{
            "op": "add_bullet", "file": rel, "section": "Common mistakes",
            "text": "INVENTED dry run: treating a stipend of an apprentice "
                    "as no payment evidence.",
            "also_on": ["LAB/VAR-empstat_2.md"]}],
        "statement_edits": [{
            "op": "add_statement", "variable": "empstat",
            "id": "invented_dry_run_stipend", "source_heading": "User decision",
            "statement": "INVENTED dry run: a stipend of an apprentice is "
                         "payment evidence."}]}


class KBError(Exception):
    """A refusal or a stop. The message is safe to show to the model."""


class StepFailed(KBError):
    """A step of the chain failed. Nothing left the laptop."""

    def __init__(self, step: str, message: str, tail: str = "") -> None:
        text = f"the KB draft stopped at {step}: {message}"
        if tail:
            text += "\n<output>\n" + tail + "\n</output>"
        super().__init__(text)
        self.step = step
        self.short = message


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _plural(count: int, word: str, many: str | None = None) -> str:
    return f"{count} {word if count == 1 else (many or word + 's')}"


def write_lf(path: Path, text: str) -> None:
    """UTF-8 with LF line ends, because .gitattributes says eol=lf."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(text.replace("\r\n", "\n"))


def chain_env(git_exe: str, base=None) -> dict:
    """The environment of every chain step (spec section 6).

    code_change.test_env removes PYTHONPATH and every variable whose name
    can hold a secret, and it turns off every git prompt and credential
    helper. PYTHONUTF8=1 makes Python write UTF-8 on Windows too. The
    folder of the chosen git goes first on PATH, because schema_catalog.py
    and the tests call plain "git".
    """
    env = cc.test_env(base)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    folder = str(Path(git_exe).resolve().parent)
    env["PATH"] = folder + os.pathsep + env.get("PATH", "")
    return env


def git_bytes(git: cc.Git, args, cwd) -> subprocess.CompletedProcess:
    """One git command with byte output, under the rules of the Git runner."""
    args = [str(a) for a in args]
    words = args[:args.index("--")] if "--" in args else args
    if any(a in cc.FORBIDDEN_GIT or a.startswith("+") for a in words):
        raise cc.CodeChangeError("this tool never forces, resets or rewrites "
                                 "history.")
    git.calls.append(list(args))
    cap = getattr(git, "cap", None)
    return subprocess.run([git.exe, "-c", "gc.auto=0", *args], cwd=str(cwd),
                          env=cc.git_env(), capture_output=True,
                          stdin=subprocess.DEVNULL,
                          timeout=cap(cc.GIT_LOCAL_SECONDS) if cap else cc.GIT_LOCAL_SECONDS)


class BoundedGit(cc.Git):
    """cc.Git whose commands end by the deadline of a dry run.

    Added (2026-10-10, kb-c7-progress). ``cap`` gives the time limit of one
    command: its own limit, or the time that is left of the dry run when
    that is less. Outside a dry run, ``cap`` gives the command's own limit.
    """

    def __init__(self, exe: str, cap) -> None:
        super().__init__(exe)
        self.cap = cap

    def run(self, args, cwd, *, timeout=cc.GIT_LOCAL_SECONDS, **kwargs):
        return super().run(args, cwd, timeout=self.cap(timeout), **kwargs)


def status_names(git: cc.Git, args, cwd) -> list[str]:
    """The file names of "git status --porcelain -z", each name whole.

    Added (2026-10-10, kb-windows-paths). The C0 message damaged the first
    name: Git.out strips the output, so the first line lost its leading
    space, and line[3:] then cut the first character of the name field.
    Without -z, git also puts a name with a space in quotes. With -z, git
    gives each name whole and with no quotes. After a rename or a copy (R or
    C), the next field is the old name.
    """
    fields = git.run(["status", "--porcelain", "-z", *args], cwd).stdout.split("\0")
    names = []
    index = 0
    while index < len(fields):
        entry = fields[index]
        index += 1
        if len(entry) > 3:
            names.append(entry[3:])
            if entry[0] in "RC":
                index += 1
    return names


def unlisted_kb_tests(folder: Path) -> list[str]:
    """Test files of ``folder`` that read the knowledge base and miss KB_TESTS."""
    found = []
    for path in sorted(Path(folder).glob("test_*.py")):
        if path.name in KB_TESTS or path.name in KB_TOOL_TESTS:
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        if any(word in text for word in KB_TEST_WORDS):
            found.append(path.name)
    return found


def _wrap(label: str, text: str, indent: int = 8) -> list[str]:
    """One labelled text, wrapped at the panel width. Nothing is cut."""
    head = label.ljust(indent) if label else " " * indent
    return textwrap.wrap(str(text), width=PANEL_WIDTH, initial_indent=head,
                         subsequent_indent=" " * indent,
                         break_long_words=False, break_on_hyphens=False) or [head.rstrip()]


def _wrap_at(prefix: str, text: str, more: int = 2) -> list[str]:
    return textwrap.wrap(str(text), width=PANEL_WIDTH, initial_indent=prefix,
                         subsequent_indent=" " * (len(prefix) + more),
                         break_long_words=False, break_on_hyphens=False) or [prefix.rstrip()]


# ---------------------------------------------------------------------------
# the knowledge base at a commit
# ---------------------------------------------------------------------------


class GitKnowledge(kp.Knowledge):
    """The knowledge base of one commit, read with git show and git grep."""

    def __init__(self, git: cc.Git, cwd: Path, commit: str) -> None:
        self.git = git
        self.cwd = cwd
        self.commit = commit
        self._rels: list[str] | None = None
        self._texts: dict[str, str] = {}
        self._files: dict[str, dict] = {}

    def page_rels(self) -> list[str]:
        if self._rels is None:
            out = self.git.run(["ls-tree", "-r", "-z", "--name-only", self.commit,
                                "--", SCHEMA], self.cwd).stdout
            prefix = SCHEMA + "/"
            self._rels = sorted(
                name[len(prefix):] for name in out.split("\0")
                if name.startswith(prefix) and kp.PAGE_PATH.fullmatch(name[len(prefix):]))
        return self._rels

    def show(self, path: str) -> str:
        done = git_bytes(self.git, ["show", git_object(self.commit, path)], self.cwd)
        if done.returncode != 0:
            raise KBError(f"{path} is not in {self.commit[:7]}.")
        return done.stdout.decode("utf-8", errors="replace")

    def page_text(self, rel: str) -> str:
        if rel not in self._texts:
            self._texts[rel] = self.show(f"{SCHEMA}/{rel}")
        return self._texts[rel]

    def _json(self, name: str) -> dict:
        if name not in self._files:
            self._files[name] = json.loads(self.show(f"{SCHEMA}/{name}"))
        return self._files[name]

    def policies(self) -> dict:
        return self._json("schema-policies.json")

    def sources(self) -> dict:
        return self._json("schema-sources.json")

    def word_used(self, word: str) -> bool:
        if not word or word.startswith("-"):
            return True
        done = self.git.run(["grep", "-q", "-w", "-i", "-F", "-e", word,
                             self.commit, "--", f"{SCHEMA}/*/VAR-*.md"],
                            self.cwd, check=False)
        return done.returncode == 0


# ---------------------------------------------------------------------------
# the draft
# ---------------------------------------------------------------------------


@dataclass
class Draft:
    plan: kp.Plan
    name: str
    folder: Path
    base: str
    page_commit: str | None = None
    head: str = ""
    pins: dict = field(default_factory=dict)  # variable -> (old, new)
    files: list = field(default_factory=list)
    contracts: list = field(default_factory=list)
    outputs: dict = field(default_factory=dict)
    checks: list = field(default_factory=list)
    tests: str = ""
    times: dict = field(default_factory=dict)
    outputs_of_steps: dict = field(default_factory=dict)
    flags: list = field(default_factory=list)
    found: dict = field(default_factory=dict)
    replaces: str | None = None

    @property
    def branch(self) -> str:
        return BRANCH_PREFIX + self.name

    @property
    def commits(self) -> int:
        return 2 if self.page_commit else 1


class KBTools:
    """The knowledge-base tools for one talk, and the two commands.

    Nothing touches git, the network or the disk until a tool is called.
    ``messages`` gives the person's own messages of the talk (R4).
    ``provenance`` names where the gap was found: survey, variable,
    card_attempt and agent. ``survey_words`` gives the column names and the
    folder name of the survey (F3).
    """

    def __init__(self, repo_root: Path | None = None, *, avoid=(),
                 metadata_dir: Path | None = None, survey_id: str = "",
                 log_kind: str = "data", work_dir: Path | None = None,
                 ledger_path: Path | None = None, git_exe: str | None = None,
                 repository: str | None = None, github=None, opener=None,
                 confirm=None, messages=None, provenance=None,
                 survey_words=None, paid_requests=None, kb_tests=None,
                 test_seconds: int | None = None,
                 file_seconds: int | None = None, workers: int | None = None,
                 today=None, sleep=time.sleep, echo=None) -> None:
        running_root = cc._plain_resolve(repo_root or REPO)
        self.repo_root = cc._plain_resolve(cc.development_root(running_root))
        self.avoid = tuple(Path(p) for p in avoid if p)
        if self.repo_root != running_root:
            self.avoid += (running_root,)
        self.metadata_dir = Path(metadata_dir) if metadata_dir else None
        self.survey_id = survey_id
        self.log_kind = log_kind
        self._work_dir_arg = Path(work_dir) if work_dir else None
        self.ledger_path = Path(ledger_path) if ledger_path else None
        self._git_exe = git_exe
        self._git: cc.Git | None = None
        self._repository = repository
        self._github = github
        self._opener = opener
        self._confirm = confirm
        self._messages = messages
        self._provenance = provenance
        self._survey_words = survey_words
        self._paid_requests = paid_requests
        self.kb_tests = tuple(kb_tests) if kb_tests else KB_TESTS
        self.test_seconds = test_seconds or TEST_SECONDS
        self.file_seconds = file_seconds or FILE_SECONDS
        # Added (2026-10-10, kb-c7-parallel): the C7 files at the same time.
        self.workers = max(1, int(workers or C7_WORKERS))
        # The end of the dry run (time.monotonic), and the step that runs.
        self._deadline: float | None = None
        self._step_name = ""
        self._today = today
        self._sleep = sleep
        self._echo = echo or (lambda text: ui.styled(text, "dim"))
        self._fetched: str | None = None
        self._survey_log = None
        self.last_draft: Draft | None = None

    # -- the dispatch -----------------------------------------------------

    def dispatch(self, name: str, args) -> str:
        args = args if isinstance(args, dict) else {}
        try:
            if name == "read_knowledge":
                text = self.read_knowledge(args.get("kind"), args.get("variable"),
                                           args.get("text"))
            elif name == "propose_kb_change":
                change = args.get("change") if isinstance(args.get("change"),
                                                          (dict, str)) else args
                text = self.propose_kb_change(change)
            else:
                return f"unknown tool: {name}"
        except kp.Refused as why:
            self._echo(f"The KB draft was not made: {why.message}")
            text = f"refused: {why}"
        except StepFailed as why:
            self._echo(f"The KB draft {str(why)[len('the KB draft '):].split(chr(10))[0]}")
            text = str(why)
        except (KBError, cc.CodeChangeError) as why:
            self._echo(f"The KB change stopped: {str(why).splitlines()[0]}")
            text = f"refused: {why}"
        except Exception as exc:  # noqa: BLE001 - surfaced, never a crash
            text = f"tool {name} failed: {type(exc).__name__}: {exc}"
        return cc._clean(text)

    # -- plumbing ---------------------------------------------------------

    def git(self) -> cc.Git:
        if self._git is None:
            exe = self._git_exe or cc.find_git()
            if not exe:
                raise KBError("git was not found: not on PATH and not in GitHub "
                              "Desktop's folder. Install GitHub Desktop, or set "
                              f"{cc.GIT_SETTING} to the path of git.exe.")
            # CHANGED (2026-10-10, kb-c7-progress): each command ends by the
            # deadline of a dry run.
            cc.ensure_development(self.repo_root, exe)
            self._git = BoundedGit(exe, self._cap)
        return self._git

    def repository(self) -> str:
        if not self._repository:
            url = self.git().out(["remote", "get-url", "origin"], self.repo_root)
            self._repository = cc.repository_from_origin(url)
        return self._repository

    def github(self):
        if self._github is None:
            repository = self.repository()
            git = self.git()
            self._github = cc.GitHubClient(
                repository, lambda: cc.credential_token(git, self.repo_root, repository),
                opener=self._opener)
        return self._github

    def today(self) -> str:
        return self._today() if self._today else _date.today().isoformat()

    def messages(self) -> list[str]:
        raw = self._messages() if callable(self._messages) else self._messages
        return [str(m) for m in (raw or [])]

    def provenance(self) -> dict:
        raw = self._provenance() if callable(self._provenance) else self._provenance
        return dict(raw or {})

    def survey_words(self) -> list[str]:
        raw = self._survey_words() if callable(self._survey_words) else self._survey_words
        return [str(w) for w in (raw or [])]

    def _ask(self, prompt: str) -> str:
        return (self._confirm or ui.ask)(prompt)

    def _ledger(self) -> Path:
        return self.ledger_path or gld_settings.config_path().parent / LEDGER_NAME

    def _record(self, kind: str, *, outcome: str = "done", question: str = "",
                answered: bool = False, **details) -> None:
        """One line of kb_changes.jsonl, and a consent entry of the survey log.

        The record never stops the work. A failure to write it is silent.
        """
        entry = {"at": _utc(), "kind": kind}
        if outcome != "done":
            entry["outcome"] = outcome
        entry.update({k: v for k, v in details.items() if v is not None})
        try:
            path = self._ledger()
            path.parent.mkdir(parents=True, exist_ok=True)
            # CHANGED (2026-10-09, kb-lf-writes): LF line ends on Windows too.
            with path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except Exception:  # noqa: BLE001
            pass
        if answered and self.metadata_dir is not None:
            try:
                if self._survey_log is None:
                    self._survey_log = runlog.RunLog(self.metadata_dir, self.log_kind,
                                                     self.survey_id)
                self._survey_log.record(
                    "consent", actor="person via chat", outcome=outcome,
                    answer="yes" if outcome in ("done", "failed") else "no",
                    question=question[:120],
                    **{k: v for k, v in details.items()
                       if k in ("branch", "pull_request", "base")})
            except Exception:  # noqa: BLE001
                pass

    def _forbidden_roots(self) -> list[tuple[Path, str]]:
        roots = [(self.repo_root, "the running checkout")]
        roots += [(path, "the survey") for path in self.avoid]
        for name in ONEDRIVE_SETTINGS:
            value = os.environ.get(name, "").strip()
            if value:
                roots.append((Path(value), "a OneDrive folder"))
        return roots

    def work_dir(self) -> Path:
        """%LOCALAPPDATA%\\gld-kb-changes, or GLD_KB_CHANGE_DIR (spec 6.4)."""
        explicit = self._work_dir_arg
        if explicit is None:
            setting = gld_settings.get(WORK_DIR_SETTING, "")
            explicit = Path(setting) if setting else None
        if explicit is not None:
            for root, what in self._forbidden_roots():
                if cc._inside(explicit, root):
                    raise KBError(f"the folder {explicit} for KB drafts is inside "
                                  f"{what} ({root}). Choose a folder outside it "
                                  f"({WORK_DIR_SETTING}).")
            return explicit
        candidates = []
        if os.environ.get("LOCALAPPDATA"):
            candidates.append(Path(os.environ["LOCALAPPDATA"]) / "gld-kb-changes")
        candidates.append(Path(tempfile.gettempdir()) / "gld-kb-changes")
        for candidate in candidates:
            if not any(cc._inside(candidate, root) for root, _ in self._forbidden_roots()):
                return candidate
        raise KBError("every folder for a KB draft lies inside the running "
                      f"checkout, the survey or OneDrive. Set {WORK_DIR_SETTING}.")

    # -- git steps ----------------------------------------------------------

    def _retry(self, args, cwd, timeout=cc.GIT_NETWORK_SECONDS):
        """A network git command, tried once more after 5 seconds (a ref lock)."""
        git = self.git()
        try:
            return git.run(args, cwd, timeout=timeout)
        except cc.CodeChangeError:
            self._sleep(RETRY_SECONDS)
            return git.run(args, cwd, timeout=timeout)

    def fetch(self) -> str:
        """Fetch harmonization-2. Returns the commit of origin/harmonization-2."""
        self._retry(["fetch", "--quiet", "--no-write-fetch-head", "origin",
                     f"refs/heads/{BASE_BRANCH}"], self.repo_root)
        self._fetched = "fetched now"
        return self.base_sha()

    def base_sha(self) -> str:
        sha = self.git().run(["rev-parse", "--verify", "--quiet",
                              f"{BASE_REF}^{{commit}}"], self.repo_root,
                             check=False).stdout.strip()
        if not sha:
            raise KBError(f"origin/{BASE_BRANCH} is not known on this laptop. "
                          "Fetch it with GitHub Desktop first.")
        return sha

    def _has(self, sha: str) -> bool:
        return self.git().run(["cat-file", "-e", f"{sha}^{{commit}}"], self.repo_root,
                              check=False).returncode == 0

    def ensure_objects(self, kb: GitKnowledge) -> None:
        """Step 2: the default commit and every pin must be here."""
        sources = kb.sources()
        wanted = {sources.get("source_commit", "")}
        wanted |= {pin.get("commit", "") for pin in sources.get("source_overrides", {}).values()}
        for sha in sorted(s for s in wanted if s):
            if self._has(sha):
                continue
            try:
                self._retry(["fetch", "--quiet", "--no-write-fetch-head", "origin", sha],
                            self.repo_root)
            except cc.CodeChangeError as why:
                raise KBError(f"the pinned commit {sha[:7]} is not on this laptop, "
                              f"and GitHub did not give it: {why}") from None

    def kb_heads(self) -> dict:
        """kb/* branches on GitHub: name -> commit."""
        out = self._retry(["ls-remote", "--heads", "origin",
                           f"refs/heads/{BRANCH_PREFIX}*"], self.repo_root).stdout
        heads = {}
        for line in out.splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].startswith("refs/heads/"):
                heads[parts[1][len("refs/heads/"):]] = parts[0]
        return heads

    def _local_branch(self, branch: str) -> bool:
        return bool(self.git().run(["rev-parse", "--verify", "--quiet",
                                    f"refs/heads/{branch}"], self.repo_root,
                                   check=False).stdout.strip())

    def free_name(self, date: str, variable: str, heads: dict) -> str:
        """Step 3: kb/<date>-<variable>, then -2, -3. Never an existing name."""
        stem = f"{date}-{variable}"
        work = self.work_dir()
        for number in range(1, 100):
            name = stem if number == 1 else f"{stem}-{number}"
            branch = BRANCH_PREFIX + name
            if (branch in heads or self._local_branch(branch)
                    or (work / self._folder_name(name)).exists()):
                continue
            return name
        raise KBError(f"every name from kb/{stem} to kb/{stem}-99 is taken.")

    @staticmethod
    def _folder_name(name: str) -> str:
        return name[:10].replace("-", "") + name[10:]

    def _new_folder(self, name: str) -> Path:
        work = self.work_dir()
        folder = work / self._folder_name(name)
        number = 2
        while folder.exists():
            folder = work / f"{self._folder_name(name)}-{number}"
            number += 1
        return folder

    # -- the time and the progress lines ------------------------------------

    def _left(self) -> int | None:
        """The whole seconds left of the dry run, or None outside a dry run."""
        if self._deadline is None:
            return None
        return int(self._deadline - time.monotonic())

    def _out_of_time(self) -> str:
        return (f"the dry run used its {DRY_RUN_SECONDS} seconds, so it stops "
                "here and reports.")

    def _cap(self, seconds):
        """The limit of one command: its own limit, or the seconds left of
        the dry run when they are fewer. Raises StepFailed when none is left.
        """
        left = self._left()
        if left is None:
            return seconds
        if left < 1:
            raise StepFailed(self._step_name or "a git command", self._out_of_time())
        return min(seconds, left)

    @contextlib.contextmanager
    def _step(self, key: str, label: str, times: dict, word: str = "passed"):
        """One step: a line when it starts and a line when it ends.

        Added (2026-10-10, kb-c7-progress). The end line has the seconds,
        for example "C0 base check: passed (24.2 s)", or "stopped" when the
        step raises. The seconds also go into ``times[key]``, the Times
        table of the dry run.
        """
        left = self._left()
        if left is not None and left < 1:
            raise StepFailed(key, self._out_of_time())
        self._step_name = key
        self._echo(f"{label}: started")
        start = time.monotonic()
        ended = "stopped"
        try:
            yield
            ended = word
        finally:
            seconds = time.monotonic() - start
            times[key] = times.get(key, 0.0) + seconds
            self._step_name = ""
            self._echo(f"{label}: {ended} ({seconds:.1f} s)")

    # -- the chain ----------------------------------------------------------

    def _python(self, folder: Path, env: dict, args, step: str, outputs: dict,
                timeout: int = STEP_SECONDS) -> dict:
        # CHANGED (2026-10-10, kb-c7-progress): the time goes into the Times
        # table through _step, and a dry run gives the step the time left.
        limit = self._cap(timeout)
        done = cc.run_bounded([sys.executable, *args], folder, env, limit)
        outputs[step] = done["output"]
        if done["timed_out"]:
            why = ("" if limit >= timeout else
                   f", the time left of the {DRY_RUN_SECONDS} seconds of the dry run")
            raise StepFailed(step, f"it did not finish in {limit} seconds{why}.",
                             _tail(done["output"]))
        return done

    @staticmethod
    def _generated(folder: Path) -> dict:
        texts = {}
        for name in GENERATED:
            for path in sorted((folder / SCHEMA / name).glob("*.json")):
                texts[f"{name}/{path.name}"] = path.read_bytes().replace(b"\r\n", b"\n")
        return texts

    def _c0(self, folder: Path, env: dict, draft: Draft) -> None:
        """The base check: the base builds to itself and its audit is current."""
        git = self.git()
        done = self._python(folder, env, [CATALOG, "--build"], "C0",
                            draft.outputs_of_steps)
        # CHANGED (2026-10-10, kb-windows-paths): status_names gives each
        # name whole. The message cut a character of the first name.
        files = status_names(git, ["--", SCHEMA], folder)
        audit = None
        if done["returncode"] == 0 and not files:
            audit = self._python(folder, env, [AUDIT, "--check"], "C0",
                                 draft.outputs_of_steps)
        if done["returncode"] != 0 or files or audit["returncode"] != 0:
            what = (", ".join(files) if files else
                    "the build failed" if done["returncode"] else
                    "the audit check failed")
            raise StepFailed("C0", (
                f"harmonization-2 itself fails the check: {what}. A code change "
                "must rebuild it first. Tell the owner."),
                _tail((audit or done)["output"]))
        draft.checks.append("base check passed")

    def _draft(self, plan: kp.Plan, base: str, name: str, *, found=None,
               replaces=None, times=None) -> Draft:
        """Steps 4 to 7 of spec section 6 and the chain C0 to C8.

        CHANGED (2026-10-10, kb-c7-progress): each step prints a line when it
        starts and a line when it ends (_step), so a stopped run shows how
        far it got. The keys of the Times table stay the same.
        """
        git = self.git()
        folder = self._new_folder(name)
        draft = Draft(plan=plan, name=name, folder=folder, base=base,
                      found=dict(found or {}), replaces=replaces,
                      times=times if times is not None else {})
        times, outputs = draft.times, draft.outputs_of_steps
        with self._step("worktree", "worktree", times, "done"):
            folder.parent.mkdir(parents=True, exist_ok=True)
            git.run(["worktree", "add", "--quiet", "--detach", str(folder), base],
                    self.repo_root, timeout=cc.GIT_NETWORK_SECONDS)
        env = chain_env(git.exe)
        with self._step("C0", "C0 base check", times):
            self._c0(folder, env, draft)
        user = self._author(folder)
        if plan.pages:
            with self._step("page commit", "page commit", times, "done"):
                for rel, text in plan.pages.items():
                    write_lf(folder / SCHEMA / rel, text)
                git.run(["add", "--", *[f"{SCHEMA}/{rel}" for rel in plan.pages]], folder)
                git.run(["commit", "--quiet", "--file", "-"], folder,
                        input_text=_message(self._page_message(draft, user)))
                draft.page_commit = git.out(["rev-parse", "HEAD"], folder)
        self._write_pins_and_record(draft, user)
        with self._step("C1", "C1 build", times):
            done = self._python(folder, env, [CATALOG, "--build"], "C1", outputs)
            if done["returncode"] != 0:
                raise StepFailed("C1", "the build failed.", _tail(done["output"]))
            built = re.search(r"Built (\d+) contracts", done["output"])
            draft.checks.append(f"build {built.group(1)} of {built.group(1)}" if built
                                else "build passed")
            first = self._generated(folder)
        with self._step("C2", "C2 audit write", times):
            done = self._python(folder, env, [AUDIT], "C2", outputs)
            if done["returncode"] != 0:
                raise StepFailed("C2", "the audit write failed.", _tail(done["output"]))
        with self._step("C3", "C3 audit check", times):
            done = self._python(folder, env, [AUDIT, "--check"], "C3", outputs)
            if done["returncode"] != 0:
                raise StepFailed("C3", "the audit check failed.", _tail(done["output"]))
        with self._step("C4", "C4 second build", times):
            done = self._python(folder, env, [CATALOG, "--build"], "C4", outputs)
            second = self._generated(folder)
            changed = sorted(n for n in set(first) | set(second)
                             if first.get(n) != second.get(n))
            if done["returncode"] != 0 or changed:
                raise StepFailed("C4", "a second build gave other files: "
                                 + (", ".join(changed) or "the build failed") + ".",
                                 _tail(done["output"]))
            draft.checks.append("second build no change")
            draft.checks.append("audit --check passed")
        with self._step("C5", "C5 fixture", times):
            done = self._python(folder, env, [CATALOG, "--validate", FIXTURE], "C5",
                                outputs)
            if done["returncode"] != 0:
                raise StepFailed("C5", "the fixture age-exact.json is not valid.",
                                 _tail(done["output"]))
            draft.checks.append("fixture valid")
        with self._step("C6", "C6 page check", times):
            problems = self.page_check(draft)
            if problems:
                raise StepFailed("C6", "; ".join(problems) + ".")
            draft.checks.append("page check passed")
        with self._step("C7", "C7 tests", times):
            self._c7(draft, env)
        with self._step("pin commit", "pin commit", times, "done"):
            git.run(["add", "-A", "--", SCHEMA], folder)
            git.run(["commit", "--quiet", "--file", "-"], folder,
                    input_text=_message(self._pin_message(draft, user)))
            draft.head = git.out(["rev-parse", "HEAD"], folder)
        with self._step("C8", "C8 allowed files", times):
            problems = self.allowed_check(draft)
            if problems:
                raise StepFailed("C8", "; ".join(problems) + ".")
            draft.checks.append(f"{_plural(len(draft.files), 'file')}, all allowed, "
                                "UTF-8, LF")
        self.last_draft = draft
        return draft

    def _author(self, folder: Path) -> str:
        git = self.git()
        name = git.run(["config", "user.name"], folder, check=False).stdout.strip()
        email = git.run(["config", "user.email"], folder, check=False).stdout.strip()
        if not name or not email:
            raise KBError("git has no user name or email on this laptop, so a "
                          "commit has no author. In GitHub Desktop, open File > "
                          "Options > Git and set them.")
        return name

    def _write_pins_and_record(self, draft: Draft, user: str) -> None:
        plan, folder = draft.plan, draft.folder
        path = folder / SCHEMA / "schema-sources.json"
        sources = json.loads(path.read_text(encoding="utf-8"))
        if draft.page_commit:
            overrides = sources.setdefault("source_overrides", {})
            active = set(sources.get("files", {}))
            for rel in plan.pages:
                variable = kp.page_variable(rel)
                if variable in overrides or variable in active:
                    old = (overrides.get(variable) or {}).get(
                        "commit", sources.get("source_commit", ""))
                    overrides[variable] = {"commit": draft.page_commit,
                                           "branch": BASE_BRANCH}
                    draft.pins[variable] = (old, draft.page_commit)
            if draft.pins:
                sources["source_overrides"] = dict(sorted(overrides.items()))
                write_lf(path, json.dumps(sources, indent=2) + "\n")
        if plan.policies is not None:
            write_lf(folder / SCHEMA / "schema-policies.json",
                     json.dumps(plan.policies, indent=2) + "\n")
        record = {
            "schema": "gld-kb-change/1", "name": draft.name, "branch": draft.branch,
            "date": plan.date, "author": plan.author, "prefix": plan.prefix,
            "base": draft.base, "page_commit": draft.page_commit,
            "change": plan.change, "quotes": plan.quotes, "gaps": plan.gaps,
            "found": draft.found, "replaces": draft.replaces}
        write_lf(folder / RECORDS / f"{draft.name}.json",
                 json.dumps(record, indent=2, ensure_ascii=False) + "\n")
        write_lf(folder / RECORDS / f"{draft.name}.md", entry_text(draft))

    def _c7(self, draft: Draft, env: dict) -> None:
        """C7: each test file of KB_TESTS in its own pytest process.

        CHANGED (2026-10-10, kb-c7-progress). Before, one pytest run took all
        files with the limit of 1800 seconds. The mailbox wrapper of the dry
        run has the same limit, so on the laptop the wrapper stopped first,
        and nothing named the step or the file. Now:

        - each file has its own limit (FILE_SECONDS), and the files share
          TEST_SECONDS and the time left of a dry run;
        - a line names each file when it starts and when it ends;
        - a timeout stops C7 at once. The message names the file, its limit
          and the files that passed. Its tail shows the last lines of that
          file, and pytest -v names each test before it runs;
        - a failed file does not stop the next files, as in the one run, and
          the message has the same form as before;
        - the count line sums the count lines of the files, in pytest's order.

        CHANGED (2026-10-10, kb-c7-parallel): the files run in parallel
        processes, ``self.workers`` at a time (C7_WORKERS), as spec section
        14 item 12 says. In K4 run 5 the laptop ran the files 14 to 25 times
        slower than the Mac, and one file at a time needed about 40 minutes.
        The rules above stay, and:

        - the files start in KB_TESTS order, and each file gets its limit
          when it starts. The lines of the files can interleave, and each
          line names its file;
        - a timeout ends the process tree of every running file. The message
          also names the files that it stopped;
        - when the time runs out before a file can start, no more file
          starts. The running files end, and then the message names that
          file, as before;
        - the counts, the failed lines and outputs_of_steps["C7"] are in
          KB_TESTS order, so the result does not depend on which file ends
          first. With workers=1 the run is the same as before.

        CHANGED (2026-10-10, kb-c7-windows): the tail of a failure has, for
        each failed file in KB_TESTS order, a line "== <file> ==" and the
        last 40 lines of its output (failed_tails). Before, it was the last
        40 lines of all failed outputs joined, so K4 run 6 showed only the
        last failed file and hid a crash. An exit code above 255 shows also
        in hex (exit_code_text).
        """
        files = [f"{TESTS_DIR}/{name}" for name in self.kb_tests]
        missing = [f for f in files if not (draft.folder / f).is_file()]
        if missing:
            raise StepFailed("C7", "the test file(s) " + ", ".join(missing)
                             + " are not at the base.")
        env = dict(env, PYTHONUNBUFFERED="1")
        end = time.monotonic() + self.test_seconds
        total = len(files)
        events: queue.Queue = queue.Queue()
        waiting = list(enumerate(files, 1))
        started: list[_C7File] = []
        running: list[_C7File] = []
        blocked = None
        try:
            while True:
                now = time.monotonic()
                late = [i for i in running if i.end is None and i.deadline <= now]
                if late:
                    self._c7_timeout(min(late, key=lambda i: (i.deadline, i.number)),
                                     running, started, total)
                while waiting and blocked is None and len(running) < self.workers:
                    number, rel = waiting[0]
                    limit, why = self._file_limit(end)
                    if limit < 1:
                        blocked = (rel.rsplit("/", 1)[-1], why)
                        break
                    waiting.pop(0)
                    item = _C7File(number, total, rel, limit, why)
                    self._echo(f"{item.label}: started")
                    # CHANGED (2026-10-10, K4 run 4): a test hung on the laptop
                    # and the run showed only the test name.
                    # faulthandler_timeout makes pytest print the stack of every
                    # thread when one test runs longer than dump_after(limit),
                    # so the stop shows the line where the test waits, also for
                    # the last test of a file.
                    item.start([sys.executable, "-m", "pytest", "-v", "-p",
                                "no:cacheprovider", "-o",
                                f"faulthandler_timeout={dump_after(limit)}", rel],
                               draft.folder, env, events)
                    started.append(item)
                    running.append(item)
                if not running:
                    break
                nearest = min(item.deadline for item in running)
                try:
                    item = events.get(timeout=max(0.0, nearest - time.monotonic()))
                except queue.Empty:
                    continue
                running.remove(item)
                self._c7_end(item)
            if blocked:
                ended = [item for item in started if item.result]
                raise StepFailed("C7", f"{blocked[1]} ran out before {blocked[0]}. "
                                 + _files_so_far(*_passed_failed(ended), total))
        finally:
            for item in running:
                item.stop()
            draft.outputs_of_steps["C7"] = "\n".join(
                f"== {item.rel} ==\n{item.output()}" for item in started)
        counts, seconds = {}, 0.0
        for item in started:
            if item.found:
                for word, count in item.found[0].items():
                    counts[word] = counts.get(word, 0) + count
                seconds += item.found[1]
        failed = [item for item in started if item.result == "failed"]
        summary = (f"{count_text(counts)} in {seconds:.2f}s" if counts else
                   "no pytest count line" if failed else "no tests ran")
        if failed:
            raise StepFailed("C7", (
                ", ".join(sorted(item.name for item in failed)) + ": " + summary + ". "
                + " ".join(line for item in failed for line in item.failed_lines) + ". "
                + "If the change rewords a sentence that a test protects, add a "
                "block that says the same thing instead, or ask the owner for a "
                "code change. The tool never changes a test."),
                failed_tails((item.rel, item.output()) for item in failed))
        draft.tests = f"{summary} ({_plural(len(files), 'test file')})"
        draft.checks.append(draft.tests)

    def _c7_end(self, item: "_C7File") -> None:
        """The result and the end line of a C7 file that ended by itself."""
        output = item.output()
        found = pytest_counts(output)
        code = item.proc.returncode
        item.found = found
        # Exit code 5: pytest found no test in the file.
        if code in (0, 5):
            item.result = "passed"
            # CHANGED (2026-10-10, K4 run 4): three files said "no tests
            # ran" on the laptop. With no count line, say so and show the
            # exit code and the last line of the output.
            shown = count_text(found[0]) if found else no_count_text(code, output)
        else:
            item.result = "failed"
            lines = [line.strip() for line in output.splitlines()]
            # CHANGED (2026-10-10, kb-c7-windows): a code above 255 shows
            # also in hex, as "exit code 3221225477 (0xC0000005)".
            item.failed_lines = ([line.split(" - ")[0] for line in lines
                                  if line.startswith(("FAILED ", "ERROR "))]
                                 or [f"{item.name} ended with {exit_code_text(code)}"])
            shown = count_text(found[0]) if found else exit_code_text(code)
        self._echo(f"{item.label}: {shown} ({item.took():.1f} s)")

    def _c7_timeout(self, late: "_C7File", running: list, started: list,
                    total: int) -> None:
        """Stop C7: ``late`` did not end in its limit. Ends the process tree
        of every running file, then raises StepFailed with the names."""
        for item in running:
            item.stop()
        self._echo(f"{late.label}: stopped, it did not finish in {late.limit} "
                   f"seconds ({late.took():.1f} s)")
        others = []
        for item in running:
            if item is late:
                continue
            if item.stopped:
                others.append(item.name)
                self._echo(f"{item.label}: stopped, because {late.name} did not "
                           f"finish in time ({item.took():.1f} s)")
            else:
                # It ended by itself before the stop came.
                self._c7_end(item)
        running.clear()
        ended = [item for item in started if item.result]
        raise StepFailed("C7", (
            f"{late.name} did not finish in {late.limit} seconds"
            + (f", the time left of {late.why}" if late.why else "") + ". "
            + _files_so_far(*_passed_failed(ended), total)
            + (f" It also stopped {_plural(len(others), 'file')} that still ran: "
               + ", ".join(others) + "." if others else "")),
            _tail(late.output(), HANG_TAIL_LINES))

    def _file_limit(self, end: float) -> tuple[int, str]:
        """The limit of the next C7 file, and what set it ("" for its own)."""
        options = [(int(self.file_seconds), ""),
                   (int(end - time.monotonic()),
                    f"the C7 budget of {self.test_seconds} seconds")]
        left = self._left()
        if left is not None:
            options.append((left, f"the {DRY_RUN_SECONDS} seconds of the dry run"))
        return min(options, key=lambda option: option[0])

    # -- C6 -------------------------------------------------------------------

    def page_check(self, draft: Draft) -> list[str]:
        """C6: the pins, the contracts and the pages agree (spec section 7)."""
        git, folder, plan = self.git(), draft.folder, draft.plan
        problems = []
        sources = json.loads((folder / SCHEMA / "schema-sources.json").read_text(encoding="utf-8"))
        active = {v: p[len(SCHEMA) + 1:] for v, p in sources.get("files", {}).items()}
        for variable, (_, pin) in draft.pins.items():
            rel = active.get(variable) or next(
                r for r in plan.pages if kp.page_variable(r) == variable)
            if git.run(["merge-base", "--is-ancestor", pin, "HEAD"], folder,
                       check=False).returncode:
                problems.append(f"the pin of {variable} is not in the history of HEAD")
            shown = git_bytes(git, ["show", git_object(pin, f"{SCHEMA}/{rel}")], folder)
            tree = (folder / SCHEMA / rel).read_bytes().replace(b"\r\n", b"\n")
            if shown.returncode or shown.stdout != tree:
                problems.append(f"the page of {variable} at the pin differs from the tree")
            if variable not in active:
                continue
            contract = self._contract(folder, variable)
            source = contract.get("x-gld", {}).get("source", {})
            if source.get("commit") != pin:
                problems.append(f"contract_{variable}.json names {source.get('commit')}, "
                                "not the pin")
            if source.get("sha256") != hashlib.sha256(shown.stdout).hexdigest():
                problems.append(f"contract_{variable}.json names another hash of the page")
            final = kp.parse_page(plan.pages[rel])
            on_page = {kp.squash(final.text_of(b)) for b in final.blocks}
            guidance = contract.get("x-gld", {}).get("guidance", {})
            for done in plan.applied:
                if done.rel != rel:
                    continue
                blocks = {kp.squash(b) for b in kp.section_blocks(guidance.get(done.section, ""))}
                # CHANGED (2026-10-27, the card agent): a line of
                # schema_catalog.GENERIC_GUIDANCE_LINES stays on the page and
                # never goes into the contract guidance, so the check skips it.
                for text in done.added:
                    if generic_guidance_line(done.section, text):
                        continue
                    if kp.squash(text) in on_page and kp.squash(text) not in blocks:
                        problems.append(f"a new block of {rel} ({done.section}) is not "
                                        "in the contract guidance")
                if (done.removed
                        and not generic_guidance_line(done.section, done.removed)
                        and kp.squash(done.removed) not in on_page
                        and kp.squash(done.removed) in blocks):
                    problems.append(f"a removed block of {rel} ({done.section}) is "
                                    "still in the contract guidance")
        for item in plan.statements:
            contract = self._contract(folder, item["variable"])
            found = contract.get("x-gld", {}).get("semantic_requirements", [])
            wanted = {"id": item["id"], "statement": item["new"],
                      "source_heading": item["source_heading"]}
            if wanted not in found:
                problems.append(f"the statement {item['variable']}/{item['id']} is "
                                "not in the contract")
            if item["old"] and item["old"] != item["new"] and any(
                    r.get("statement") == item["old"] for r in found):
                problems.append(f"the old text of {item['variable']}/{item['id']} is "
                                "still in the contract")
        for rel, text in plan.pages.items():
            if not _lines_kept(plan, rel, text):
                problems.append(f"{rel} lost a line that no edit named")
        return problems

    @staticmethod
    def _contract(folder: Path, variable: str) -> dict:
        path = folder / SCHEMA / "contract schema" / f"contract_{variable}.json"
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    # -- C8 -------------------------------------------------------------------

    def allowed_check(self, draft: Draft) -> list[str]:
        """C8: only the allowed files changed, as UTF-8 with no CR byte."""
        git, folder, plan = self.git(), draft.folder, draft.plan
        names = [n for n in git.run(["diff", "--name-only", "-z", f"{draft.base}..HEAD"],
                                    folder).stdout.split("\0") if n]
        draft.files = names
        touched = set(draft.pins) | {s["variable"] for s in plan.statements}
        allowed = {f"{SCHEMA}/{rel}" for rel in plan.pages}
        allowed |= {f"{SCHEMA}/schema-sources.json", f"{SCHEMA}/schema-policies.json",
                    f"{RECORDS}/{draft.name}.json", f"{RECORDS}/{draft.name}.md"}
        for variable in touched:
            allowed |= {f"{SCHEMA}/contract schema/contract_{variable}.json",
                        f"{SCHEMA}/output schema/output_{variable}.json"}
        problems = []
        for name in names:
            if name == AUDIT_JSON:
                if not self._audit_only_pins(draft, set(draft.pins)):
                    problems.append("contract-output-audit.json changed outside the "
                                    "pins of the touched variables")
                continue
            if name not in allowed:
                problems.append(f"{name} is not a file this change may touch")
        for name in names:
            blob = git_bytes(git, ["show", git_object("HEAD", name)], folder)
            if blob.returncode:
                problems.append(f"{name} was removed")
                continue
            try:
                blob.stdout.decode("utf-8")
            except UnicodeDecodeError:
                problems.append(f"{name} is not UTF-8")
            if b"\r" in blob.stdout:
                problems.append(f"{name} holds a CR byte")
        # CHANGED (2026-10-10, kb-windows-paths): each name whole, as in C0.
        changed = status_names(git, ["--untracked-files=all"], folder)
        if changed:
            problems.append("files changed outside the commits: " + ", ".join(changed))
        draft.contracts = sorted(
            n.split("contract_", 1)[1][:-len(".json")] for n in names
            if n.startswith(f"{SCHEMA}/contract schema/contract_"))
        for variable in touched:
            draft.outputs[variable] = self._output_change(draft, variable)
        return problems

    def _audit_only_pins(self, draft: Draft, pinned: set) -> bool:
        git, folder = self.git(), draft.folder
        try:
            base = json.loads(git_bytes(git, ["show", git_object(draft.base, AUDIT_JSON)],
                                        folder).stdout.decode("utf-8"))
            head = json.loads(git_bytes(git, ["show", git_object("HEAD", AUDIT_JSON)],
                                        folder).stdout.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return False
        before = base.get("catalog_guidance_baseline", {}).get("variable_overrides", {})
        after = head.get("catalog_guidance_baseline", {}).get("variable_overrides")
        if not isinstance(after, dict):
            return False
        for variable in pinned:
            if variable in before:
                after[variable] = before[variable]
            else:
                after.pop(variable, None)
        return head == base

    def _output_change(self, draft: Draft, variable: str) -> str:
        path = f"{SCHEMA}/output schema/output_{variable}.json"
        if path not in draft.files:
            return "unchanged"
        git = self.git()
        try:
            base = json.loads(git_bytes(git, ["show", git_object(draft.base, path)],
                                        draft.folder).stdout.decode("utf-8"))
            head = json.loads(git_bytes(git, ["show", git_object("HEAD", path)],
                                        draft.folder).stdout.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return "changed"
        base.get("x-contract", {}).pop("source_sha256", None)
        head.get("x-contract", {}).pop("source_sha256", None)
        return "source_sha256 only" if base == head else "changed beyond source_sha256"

    # -- messages and texts ----------------------------------------------------

    def _page_message(self, draft: Draft, user: str) -> str:
        plan = draft.plan
        return "\n".join([
            f"Change the knowledge base: {plan.change['title']}", "",
            "Pages: " + ", ".join(plan.pages) + ".",
            *[f"Gap: {g['file']}:{g['line']} ({g['kind']}): {g['note']}" for g in plan.gaps],
            f"Words: {plan.prefix}",
            f"Reason: {plan.change['reason']}",
            f"Branch: {draft.branch}. Base: {BASE_BRANCH} at {draft.base[:7]}.", ""])

    def _pin_message(self, draft: Draft, user: str) -> str:
        plan = draft.plan
        lines = [f"Pin and build the knowledge-base change: {plan.change['title']}", ""]
        if draft.pins:
            lines.append("Pins: " + ", ".join(draft.pins) + f" to {draft.page_commit}.")
        for s in plan.statements:
            action = "added" if s["op"] == "add_statement" else "replaced"
            lines.append(f"Statement: {s['variable']}/{s['id']} {action}.")
        lines += [
            f"Record: {RECORDS}/{draft.name}.json and .md.",
            *[f"Gap: {g['file']}:{g['line']} ({g['kind']}): {g['note']}" for g in plan.gaps],
            f"Words: {plan.prefix}",
            f"Reason: {plan.change['reason']}",
            "Checks: " + "; ".join(draft.checks) + ".", ""]
        return "\n".join(lines)

    # -- read_knowledge (free) ----------------------------------------------

    def read_knowledge(self, kind, variable=None, text=None) -> str:
        """The page family, the statements or a search, at origin/harmonization-2."""
        kind = str(kind or "").strip().lower()
        if kind not in ("page", "statements", "search"):
            raise KBError('kind must be "page", "statements" or "search".')
        note = self._fetched
        if note is None:
            try:
                self._retry(["fetch", "--quiet", "--no-write-fetch-head", "origin",
                             f"refs/heads/{BASE_BRANCH}"], self.repo_root)
                note = "fetched now"
            except cc.CodeChangeError as why:
                note = f"not fetched: {why}"
            self._fetched = note
        commit = self.base_sha()
        kb = GitKnowledge(self.git(), self.repo_root, commit)
        lines = [self._header(commit, note)]
        if kind == "page":
            lines += self._read_pages(kb, kp.one_line(variable))
        elif kind == "statements":
            lines += self._read_statements(kb, kp.one_line(variable))
        else:
            lines += self._read_search(kb, kp.one_line(text))
        answer = "\n".join(lines)
        if len(answer) > MAX_ANSWER_CHARS:
            raise KBError(f"the answer has {len(answer):,} characters, more than "
                          f"{MAX_ANSWER_CHARS:,}. Ask for a smaller part.")
        return answer

    def _header(self, commit: str, note: str) -> str:
        text = f"Knowledge base at origin/{BASE_BRANCH} {commit[:7]}, {note}."
        behind = self.git().run(["rev-list", "--count", f"HEAD..{commit}"],
                                self.repo_root, check=False).stdout.strip()
        if behind.isdigit():
            count = int(behind)
            text += (" This laptop's checkout holds every commit of it." if count == 0
                     else f" This laptop's checkout is {_plural(count, 'commit')} "
                          "behind it.")
        return text

    def _read_pages(self, kb: GitKnowledge, variable: str) -> list[str]:
        rels = kb.page_rels()
        rel = next((r for r in rels if kp.page_variable(r) == variable), None)
        if rel is None:
            raise KBError(f"there is no VAR page of {variable!r} at origin/"
                          f"{BASE_BRANCH}. Use kind search to find it.")
        members = kp.family(rel, rels)
        sources = kb.sources()
        active = kb.active()
        overrides = sources.get("source_overrides", {})
        deferred = sources.get("deferred_variables", {})
        lines = []
        if variable in active:
            name = f"{SCHEMA}/contract schema/contract_{variable}.json"
            try:
                here = (self.repo_root / name).read_bytes().replace(b"\r\n", b"\n")
            except OSError:
                here = None
            there = git_bytes(self.git(), ["show", git_object(kb.commit, name)],
                              self.repo_root)
            same = here is not None and there.returncode == 0 and here == there.stdout
            lines.append(f"The contract of {variable} on this laptop equals the one "
                         f"at origin: {'yes' if same else 'no'}.")
        states = []
        for member in members:
            v = kp.page_variable(member)
            pin = "pinned" if v in overrides else "no pin"
            reads = ("contract" if v in active else
                     "deferred: no contract" if v in deferred else "no contract")
            states.append(f"{Path(member).name} ({pin}, {reads})")
        lines.append("Family: " + ", ".join(states) + ".")
        for member in members:
            v = kp.page_variable(member)
            text = kb.page_text(member)
            page_lines = text.split("\n")
            if page_lines and page_lines[-1] == "":
                page_lines = page_lines[:-1]
            pin = overrides.get(v)
            if pin:
                pin_text = f"Pinned at {pin.get('commit', '')[:7]} ({pin.get('branch', '')})."
            elif v in active:
                pin_text = ("No pin: the contract reads the default commit "
                            f"{sources.get('source_commit', '')[:7]}.")
            else:
                pin_text = "No pin."
            lines.append("")
            lines.append(f"{member}, {_plural(len(page_lines), 'line')}. {pin_text}")
            page = kp.parse_page(text, member)
            inside, outside = [], []
            for block in page.blocks:
                if block.kind == "front":
                    inside.append(f"front matter ({block.first + 1}-{block.last + 1})")
                elif block.kind == "heading" and page.lines[block.first].startswith("## "):
                    item = f"{block.section} ({block.first + 1})"
                    (inside if block.section in kp.CONTRACT_SECTIONS else outside).append(item)
            if v in active:
                lines.append("In the contract: " + ", ".join(inside) + ". Not in the "
                             "contract: " + (", ".join(outside) or "none") + ".")
            else:
                lines.append("No contract reads this page"
                             + (" (deferred)." if v in deferred else "."))
            width = len(str(len(page_lines)))
            lines += [f"{n:>{width}}| {line}" for n, line in enumerate(page_lines, 1)]
        return lines

    def _read_statements(self, kb: GitKnowledge, variable: str) -> list[str]:
        entry = kb.policies().get(variable)
        if not isinstance(entry, dict):
            return [f"{variable}: no policy entry (deferred or not in the catalog)."]
        items = entry.get("requirements", [])
        lines = [f"The {_plural(len(items), 'statement')} of {variable} in "
                 "schema-policies.json (id | source_heading | statement):"]
        lines += [f"{i.get('id')} | {i.get('source_heading')} | {i.get('statement')}"
                  for i in items]
        lines.append("Strategies: " + ", ".join(entry.get("allowed_strategies", [])) + ".")
        cautions = entry.get("cautions") or []
        shown = [c if isinstance(c, str) else json.dumps(c, ensure_ascii=False)
                 for c in cautions]
        lines.append("Cautions: " + ("; ".join(shown) if shown else "none") + ".")
        return lines

    def _read_search(self, kb: GitKnowledge, text: str) -> list[str]:
        if len(text) < 3:
            raise KBError("a search needs a text of 3 characters at least.")
        out = self.git().run(["grep", "-n", "-i", "-F", "-e", text, kb.commit, "--",
                              f"{SCHEMA}/*/VAR-*.md"], self.repo_root, check=False).stdout
        hits = []
        prefix = f"{kb.commit}:{SCHEMA}/"
        for line in out.splitlines():
            found = re.match(r"(.+?\.md):(\d+):(.*)", line[len(prefix):]) \
                if line.startswith(prefix) else None
            if found:
                hits.append(f"{found.group(1)}:{found.group(2)}: {found.group(3)}")
        wanted = kp.squash(text)
        for variable, entry in kb.policies().items():
            for item in entry.get("requirements", []):
                if wanted in kp.squash(item.get("statement")):
                    hits.append(f"schema-policies.json {variable}/{item.get('id')}: "
                                f"{item.get('statement')}")
        lines = [f'Search for "{text}": {_plural(len(hits), "hit")}'
                 + (f", the first {SEARCH_HITS} below." if len(hits) > SEARCH_HITS else ".")]
        return lines + hits[:SEARCH_HITS]

    # -- propose_kb_change (one typed yes) ----------------------------------

    def propose_kb_change(self, change) -> str:
        """Check, draft, show the panel, and on a yes push and open the pull request."""
        git = self.git()
        times: dict = {}
        start = time.monotonic()
        base = self.fetch()
        times["fetch"] = time.monotonic() - start
        kb = GitKnowledge(git, self.repo_root, base)
        author = self._author(self.repo_root)
        plan = kp.plan_change(change, kb, messages=self.messages(), author=author,
                              date=self.today(), survey_words=self.survey_words())
        self.work_dir()
        start = time.monotonic()
        self.ensure_objects(kb)
        heads = self.kb_heads()
        times["objects"] = time.monotonic() - start
        name = self.free_name(plan.date, plan.first_variable(), heads)
        self._echo(f"drafting the KB change: fetch, worktree, base check, "
                   f"{_plural(len(plan.applied), 'edit')}, build, audit, "
                   f"{_plural(len(self.kb_tests), 'test file')}")
        try:
            draft = self._draft(plan, base, name, found=self.provenance(), times=times)
        except StepFailed as why:
            self._record("kb_change_drafted", outcome="stopped",
                         branch=BRANCH_PREFIX + name, base=base, step=why.step,
                         why=why.short)
            raise
        draft.flags = plan.flags + self._open_branch_flag(heads, base, draft.branch)
        self._record("kb_change_drafted", branch=draft.branch, base=base,
                     head=draft.head, folder=str(draft.folder),
                     title=plan.change["title"])
        return self._offer(draft, action="push the branch and open the pull request")

    def _open_branch_flag(self, heads: dict, base: str, own: str) -> list:
        """F4: kb/* heads on GitHub that are not in the history of the base."""
        found = []
        for branch, sha in sorted(heads.items()):
            if branch == own:
                continue
            if self.git().run(["merge-base", "--is-ancestor", sha, base], self.repo_root,
                              check=False).returncode != 0:
                found.append(branch)
        if not found:
            return []
        return [("F4", f"{_plural(len(found), 'other open KB branch', 'other open KB branches')} "
                       f"({', '.join(found)}).")]

    def _statements_today(self, kb: GitKnowledge, plan: kp.Plan) -> dict:
        policies = kb.policies()
        return {v: list(policies[v].get("requirements", []))
                for v in plan.variables if isinstance(policies.get(v), dict)}

    def _paid(self):
        try:
            return int(self._paid_requests()) if callable(self._paid_requests) else None
        except (TypeError, ValueError):
            return None

    def _offer(self, draft: Draft, *, action: str, intro=(), old_pull=None) -> str:
        """Step 8 and 9: the panel, the typed yes, and a redraft on a moved base."""
        git = self.git()
        intro = list(intro)
        moves = 0
        while True:
            kb = GitKnowledge(git, self.repo_root, draft.base)
            lines = panel_lines(draft, base_statements=self._statements_today(kb, draft.plan),
                                paid=self._paid(), intro=intro)
            question = f"push {draft.branch} and open a pull request into {BASE_BRANCH}"
            if not ui.gate_confirm(action, lines, self._ask):
                self._record("kb_change_declined", outcome="declined", question=question,
                             answered=True, branch=draft.branch, base=draft.base)
                return ("the person at the keyboard did not type yes. Nothing left this "
                        f"laptop. The draft stays in {draft.folder}.")
            self._record("kb_change_approved", question=question, answered=True,
                         branch=draft.branch, base=draft.base)
            try:
                base = self.fetch()
            except cc.CodeChangeError as why:
                raise KBError(f"the fetch before the push failed: {why} Nothing was "
                              "pushed.") from None
            if base == draft.base:
                break
            moves += 1
            if moves > MAX_MOVES:
                raise KBError(f"harmonization-2 moved {moves} times during this change. "
                              "Nothing was pushed. Ask again later.")
            count = git.out(["rev-list", "--count", f"{draft.base}..{base}"], self.repo_root)
            kb = GitKnowledge(git, self.repo_root, base)
            self.ensure_objects(kb)
            try:
                plan = kp.plan_change(
                    draft.plan.change, kb,
                    messages=[q["sentence"] for q in draft.plan.quotes],
                    author=draft.plan.author, date=draft.plan.date,
                    survey_words=self.survey_words(), relocate=True)
            except kp.Refused as why:
                # CHANGED (2026-10-15, no plan labels): str(why) is the plain
                # message now, so the record adds the code as before.
                self._record("kb_change_drafted", outcome="stopped", branch=draft.branch,
                             base=base, why=f"{why.code}: {why}")
                raise KBError("the page changed on harmonization-2; ask the agent to "
                              f"draft again. {why} Nothing was pushed.") from None
            new = self._draft(plan, base, draft.name, found=draft.found,
                              replaces=draft.replaces)
            new.flags = plan.flags + self._open_branch_flag(self.kb_heads(), base, new.branch)
            self._record("kb_change_drafted", branch=new.branch, base=base, head=new.head,
                         folder=str(new.folder), title=plan.change["title"],
                         why="harmonization-2 moved")
            draft = new
            moved = (f"harmonization-2 moved by {_plural(int(count), 'commit')}; the "
                     f"change was applied again on {base[:7]}.")
            intro = [moved] + [i for i in intro if not i.startswith("harmonization-2 moved")]
        return self._publish(draft, old_pull=old_pull)

    def _compare_link(self, branch: str) -> str | None:
        try:
            repository = self.repository()
        except (cc.CodeChangeError, KBError):
            return None
        return f"https://github.com/{repository}/compare/{BASE_BRANCH}...{branch}?expand=1"

    def _publish(self, draft: Draft, old_pull=None) -> str:
        """Steps 10 and 11: the push of the new branch and the pull request."""
        git = self.git()
        try:
            git.run(["push", "--quiet", "origin", f"HEAD:refs/heads/{draft.branch}"],
                    draft.folder, timeout=cc.GIT_NETWORK_SECONDS)
        except cc.CodeChangeError as why:
            self._record("kb_change_pushed", outcome="failed", branch=draft.branch,
                         why=str(why))
            raise KBError(f"the push of {draft.branch} failed: {why} Nothing is on "
                          f"GitHub. The draft stays in {draft.folder}.") from None
        self._record("kb_change_pushed", branch=draft.branch, head=draft.head)
        kb = GitKnowledge(git, self.repo_root, draft.base)
        body = pr_body(draft, base_statements=self._statements_today(kb, draft.plan),
                       old_pull=old_pull)
        try:
            cc._refuse_secret("pull request text", body)
            pull = self.github().create_pull(draft.plan.change["title"], draft.branch,
                                             BASE_BRANCH, body)
        except (cc.CodeChangeError, KBError) as why:
            link = self._compare_link(draft.branch)
            self._record("kb_change_proposed", outcome="failed", branch=draft.branch,
                         why=str(why), compare=link)
            text = f"Pushed {draft.branch}. GitHub did not open the pull request: {why}"
            return text + (f" Open it here:\n  {link}" if link else
                           " Open it on GitHub from the branch.")
        number = int(pull["number"])
        url = str(pull.get("html_url", ""))
        self._record("kb_change_proposed", branch=draft.branch, pull_request=number,
                     url=url, head=draft.head, replaces=draft.replaces)
        commits = (f"commits {draft.page_commit[:7]} (pages) and {draft.head[:7]} (pin)"
                   if draft.page_commit else f"commit {draft.head[:7]} (statements)")
        card = ""
        if draft.found.get("survey"):
            card = f" The card of {draft.found['survey']} is still the card you see."
        lines = [f"Opened pull request #{number} into {BASE_BRANCH}:", f"  {url}",
                 f"  branch {draft.branch}, {commits}",
                 '  The owner merges it with "Create a merge commit". Then pull '
                 f"{BASE_BRANCH}.{card}"]
        if old_pull:
            lines.append(f"  It replaces #{old_pull}. Close #{old_pull} on GitHub.")
        elif draft.replaces:
            lines.append(f"  It replaces the pull request of {draft.replaces}. Close "
                         "that pull request on GitHub.")
        return "\n".join(lines)

    # -- the two commands ---------------------------------------------------

    def _pull_of(self, branch: str):
        found = None
        for entry in runlog.read_entries(self._ledger()):
            if (entry.get("kind") == "kb_change_proposed" and entry.get("branch") == branch
                    and entry.get("pull_request")):
                found = entry.get("pull_request")
        return found

    def redraft(self, branch) -> str:
        """--redraft kb/<name>: the recorded change again, on a new branch."""
        branch = str(branch or "").strip()
        if not branch.startswith(BRANCH_PREFIX):
            branch = BRANCH_PREFIX + branch
        name = branch[len(BRANCH_PREFIX):]
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", name):
            raise KBError("give the KB branch, for example kb/2026-10-09-empstat.")
        git = self.git()
        base = self.fetch()
        heads = self.kb_heads()
        sha = heads.get(branch)
        if not sha:
            raise KBError(f"{branch} is not on GitHub.")
        if not self._has(sha):
            self._retry(["fetch", "--quiet", "--no-write-fetch-head", "origin", sha],
                        self.repo_root)
        shown = git_bytes(git, ["show", git_object(sha, f"{RECORDS}/{name}.json")],
                          self.repo_root)
        if shown.returncode:
            raise KBError(f"{branch} holds no record {RECORDS}/{name}.json, so it "
                          "cannot be drafted again.")
        record = json.loads(shown.stdout.decode("utf-8"))
        kb = GitKnowledge(git, self.repo_root, base)
        self.ensure_objects(kb)
        try:
            plan = kp.plan_change(record["change"], kb,
                                  messages=[q["sentence"] for q in record.get("quotes", [])],
                                  author=record.get("author", ""),
                                  date=record.get("date") or self.today(), relocate=True)
        except kp.Refused as why:
            raise KBError("the page changed on harmonization-2; ask the agent to draft "
                          f"the change again. {why}") from None
        new_name = self.free_name(plan.date, plan.first_variable(), heads)
        old_base = str(record.get("base") or "")
        moved = None
        if old_base and self._has(old_base):
            moved = int(git.out(["rev-list", "--count", f"{old_base}..{base}"],
                                self.repo_root))
        old_pull = self._pull_of(branch)
        draft = self._draft(plan, base, new_name, found=record.get("found") or {},
                            replaces=branch)
        draft.flags = plan.flags + self._open_branch_flag(heads, base, draft.branch)
        self._record("kb_change_redrafted", branch=draft.branch, replaces=branch,
                     base=base, head=draft.head, folder=str(draft.folder))
        intro = []
        if moved is not None:
            intro.append(f"{branch}: harmonization-2 moved by {_plural(moved, 'commit')}.")
        intro.append(f"Redraft from the record: {_plural(len(plan.applied), 'edit')} and "
                     f"{_plural(len(plan.statements), 'statement')} applied again on "
                     f"{base[:7]}, new branch {draft.branch}.")
        survey = (record.get("found") or {}).get("survey")
        intro.append(f"The words were checked on {record.get('date')}"
                     + (f" in the talk on {survey}." if survey else "."))
        return self._offer(draft, action="push the new branch and open the pull request",
                           intro=intro, old_pull=old_pull)

    def signin_check(self) -> str:
        """Whether the saved sign-in can open a pull request. Opens none."""
        try:
            info = self.github().get_repo()
        except (cc.CodeChangeError, KBError) as why:
            return f"GitHub sign-in: no. {why}"
        can = bool((info.get("permissions") or {}).get("push"))
        return (f"GitHub sign-in: found. It can push to {self.repository()} and open a "
                f"pull request: {'yes' if can else 'no'}. No pull request was opened.")

    def dry_run(self, change=None, messages=None) -> tuple[int, str]:
        """--dry-run: the whole chain on an INVENTED change, with no push (K4).

        CHANGED (2026-10-10, kb-c7-progress): each step prints a line when it
        starts and a line when it ends. The chain has DRY_RUN_SECONDS in all.
        Each step and each command gets the time that is left, so the dry run
        stops itself and reports before the mailbox wrapper stops it.
        """
        out = ["KB change tool dry run. The change is INVENTED. Nothing is pushed, "
               "and no pull request is opened."]
        out.append(f"  python: {sys.executable} ({sys.version.split()[0]}), "
                   f"UTF-8 mode in this process: {bool(sys.flags.utf8_mode)}")
        times: dict = {}
        draft = None
        status = 1
        result = ""
        start_all = time.monotonic()
        self._deadline = start_all + DRY_RUN_SECONDS
        self._echo(f"KB dry run: started. Each step prints a line when it starts and "
                   f"when it ends. The dry run stops itself after {DRY_RUN_SECONDS} "
                   "seconds and reports.")
        try:
            git = self.git()
            on_path = shutil.which("git")
            folder = Path(git.exe).resolve().parent
            same = bool(on_path) and Path(on_path).resolve().parent == folder
            out.append(f"  git: {git.exe}. git on PATH: {on_path or 'no'}"
                       + (" (the same folder)." if same else
                          ". The chain puts the folder of the chosen git first on PATH."))
            with self._step("fetch", "fetch", times, "done"):
                base = self.fetch()
            out.append(f"  base: origin/{BASE_BRANCH} {base[:7]}")
            kb = GitKnowledge(git, self.repo_root, base)
            author = self._author(self.repo_root)
            plan = kp.plan_change(change or dry_run_change(kb), kb,
                                  messages=list(messages or DRY_RUN_MESSAGES),
                                  author=author, date=self.today())
            with self._step("objects", "objects (pinned commits and KB branches)",
                            times, "done"):
                self.ensure_objects(kb)
                heads = self.kb_heads()
            name = self.free_name(plan.date, "dry-run", heads)
            draft = self._draft(plan, base, name, found={"agent": "dry run"}, times=times)
            draft.flags = plan.flags + self._open_branch_flag(heads, base, draft.branch)
            out.append(f"  worktree: {draft.folder}")
            out.append("")
            out += ["  " + line if line else "" for line in
                    panel_lines(draft, base_statements=self._statements_today(kb, plan))]
            status, result = 0, "PASSED. Every step of the chain passed."
        except StepFailed as why:
            result = f"STOPPED. {why}"
        except (KBError, kp.Refused, cc.CodeChangeError) as why:
            result = f"STOPPED. {why}"
        except Exception as exc:  # noqa: BLE001 - the dry run reports, never crashes
            result = f"STOPPED. {type(exc).__name__}: {exc}"
        finally:
            self._deadline = None
        out.append("")
        out.append("Times (seconds)")
        for step, seconds in times.items():
            out.append(f"  {step:<12} {seconds:6.1f}")
        out.append(f"  {'total':<12} {time.monotonic() - start_all:6.1f}")
        if draft is not None and draft.files:
            crlf = [n for n in draft.files if (draft.folder / n).is_file()
                    and b"\r\n" in (draft.folder / n).read_bytes()]
            out.append("Generated and changed files")
            out.append(f"  {_plural(len(draft.files), 'file')} changed: "
                       + ", ".join(draft.files))
            out.append("  In the commits: every file is UTF-8 with LF line ends and no "
                       "CR byte (C8).")
            out.append(f"  In the worktree: {len(crlf)} of {len(draft.files)} files have "
                       "CRLF line ends. Git stores LF.")
        out.append(self.signin_check())
        out.append(f"Result: {result}")
        self._record("kb_change_dry_run", outcome="done" if status == 0 else "failed",
                     folder=str(draft.folder) if draft else None,
                     times={k: round(v, 1) for k, v in times.items()})
        return status, "\n".join(out)


def _message(text: str) -> str:
    return "\n".join(line for line in text.splitlines()
                     if not re.match(r"(?i)\s*co-authored-by\s*:", line)) + "\n"


# The lines of output that a C7 stop on a timeout keeps: enough for the
# stack of every thread that faulthandler prints (K4 run 4).
HANG_TAIL_LINES = 200


# pytest starts the faulthandler timer again for each test, so the dump of a
# test that starts late in a file must come well before the limit of the file.
# CHANGED (2026-10-10, kb-c7-windows): it was 60. In K4 run 6 a normal test
# of the laptop ran longer than 60 seconds, so the dump came during normal
# tests, and test_band_midpoint.py ended with exit code 3221225477
# (0xC0000005, an access violation) after 129.3 seconds. A dump of the
# stack of every thread while other threads run is a likely cause, but this
# is not proven. With 300, dump_after(FILE_SECONDS) is 300, and the dump
# comes only for a test that runs 5 minutes (a hang).
DUMP_SECONDS = 300


def dump_after(limit: float) -> int:
    """The seconds that one test may run before pytest prints the stack of
    every thread: DUMP_SECONDS, or a third of a shorter file limit, and at
    least 5. A dump does not fail the test."""
    return max(5, min(DUMP_SECONDS, int(limit) // 3))


def no_count_text(code: int, output: str) -> str:
    """The progress text of a C7 file with no pytest count line."""
    lines = [line.strip() for line in str(output or "").splitlines() if line.strip()]
    last = lines[-1] if lines else "(no output)"
    what = "no tests collected" if code == 5 else "no pytest count line"
    return f"{what}, exit code {code}; last line: {last}"


def _tail(output: str, count: int = 40) -> str:
    lines = str(output or "").rstrip().splitlines()
    return "\n".join(lines[-count:])


# The lines of each failed file that a C7 failure keeps.
FAILED_TAIL_LINES = 40


def failed_tails(outputs, cap: int = HANG_TAIL_LINES) -> str:
    """The tail of a C7 failure: for each failed file, a line "== <file> =="
    and the last FAILED_TAIL_LINES lines of its output. ``outputs`` are
    (path, output) pairs in KB_TESTS order. With many failed files, each file
    keeps fewer lines, so the whole tail stays within ``cap`` lines.

    Added (2026-10-10, kb-c7-windows). Before, the tail was the last 40 lines
    of all failed outputs joined. In K4 run 6 five files failed, and the tail
    showed only the last one (test_run_plan_page.py). The crash of
    test_band_midpoint.py had no line.
    """
    outputs = list(outputs)
    if not outputs:
        return ""
    each = max(0, min(FAILED_TAIL_LINES, cap // len(outputs) - 1))
    lines = []
    for rel, output in outputs:
        lines.append(f"== {rel} ==")
        if each:
            # _tail(output, 0) would keep every line.
            lines += _tail(output, each).splitlines()
    return "\n".join(lines[:cap])


def exit_code_text(code) -> str:
    """The text "exit code N", and for a code above 255 also the code in hex.

    Added (2026-10-10, kb-c7-windows). A crash on Windows ends with a status
    code that Windows documents in hex: K4 run 6 showed exit code 3221225477,
    which is 0xC0000005 (an access violation)."""
    if isinstance(code, int) and code > 255:
        return f"exit code {code} (0x{code:08X})"
    return f"exit code {code}"


# The words of pytest's count line, in pytest's order (KNOWN_TYPES).
_COUNT_WORDS = ("failed", "passed", "skipped", "deselected", "xfailed", "xpassed",
                "subtests failed", "subtests passed", "subtests skipped",
                "warning", "error")


def pytest_counts(output: str):
    """The counts and the seconds of pytest's own last line, or None.

    Added (2026-10-10, kb-c7-progress). "3 passed, 1 warning in 0.42s" gives
    ({"passed": 3, "warning": 1}, 0.42).
    """
    lines = [line.strip().strip("= ") for line in str(output or "").splitlines()]
    line = next((text for text in reversed(lines) if cc.PYTEST_COUNT_LINE.match(text)),
                None)
    if line is None:
        return None
    head, _, tail = line.rpartition(" in ")
    counts: dict = {}
    for part in head.split(", "):
        number, word = part.split(" ", 1)
        word = {"warnings": "warning", "errors": "error"}.get(word, word)
        if word.startswith("subtest "):
            word = "subtests " + word[len("subtest "):]
        counts[word] = counts.get(word, 0) + int(number)
    return counts, float(tail.split("s", 1)[0])


def count_text(counts: dict) -> str:
    """The counts in the order and the words of pytest: "1 failed, 3 passed"."""
    words = [w for w in _COUNT_WORDS if counts.get(w)]
    words += [w for w in counts if w not in _COUNT_WORDS and counts[w]]
    return ", ".join(f"{counts[w]} {w}" + ("s" if w in ("warning", "error")
                                            and counts[w] != 1 else "")
                     for w in words)


def print_now(text: str) -> None:
    """One line on the console at once.

    Added (2026-10-10, kb-c7-progress). The mailbox command runs the dry
    run with its output in a pipe or a file. There Python keeps the printed
    lines until the end, so a stopped run showed no line of its steps.
    """
    print(text, flush=True)


def _files_so_far(passed: list, failed: list, total: int) -> str:
    """The C7 files before a stop: how many passed, their names, the failed."""
    text = (f"{len(passed)} of {total} test files passed before it"
            + (": " + ", ".join(passed) if passed else "") + ".")
    if failed:
        text += f" {_plural(len(failed), 'file')} failed: " + ", ".join(failed) + "."
    return text


def _passed_failed(items) -> tuple[list, list]:
    """The names of the ended C7 files that passed, and of the files that
    failed. ``items`` are in KB_TESTS order, so the names are too."""
    return ([item.name for item in items if item.result == "passed"],
            [item.name for item in items if item.result == "failed"])


class _C7File:
    """One C7 test file in its own pytest process.

    Added (2026-10-10, kb-c7-parallel). The process starts as
    code_change.run_bounded starts a program: no stdin, its own session
    (its own process group on Windows), and the end of its output kept up to
    cc.MAX_OUTPUT_BYTES. run_bounded waits for one program. Here a thread
    puts the file on ``events`` when its process ends, so C7 can wait for
    several files at once. stop() ends the whole process tree with
    cc._kill_tree, as a timeout of run_bounded does.
    """

    def __init__(self, number: int, total: int, rel: str, limit: int, why: str):
        self.number, self.rel, self.limit, self.why = number, rel, limit, why
        self.name = rel.rsplit("/", 1)[-1]
        self.label = f"C7 tests: file {number} of {total} {self.name}"
        self.proc = None
        self.started = self.deadline = 0.0
        self.end: float | None = None
        self.stopped = False
        # Set when the file ends by itself: "passed" or "failed", the
        # counts and seconds of pytest_counts, and the FAILED lines.
        self.result = ""
        self.found = None
        self.failed_lines: list = []
        self._buf = bytearray()
        self._reader = None
        self._text = None

    def start(self, argv, cwd, env, events: queue.Queue) -> None:
        kwargs = {}
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kwargs["start_new_session"] = True
        self.started = time.monotonic()
        self.deadline = self.started + self.limit
        self.proc = subprocess.Popen(argv, cwd=str(cwd), env=env,
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                     stderr=subprocess.STDOUT, **kwargs)
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()
        threading.Thread(target=self._wait, args=(events,), daemon=True).start()

    def _read(self) -> None:
        while True:
            chunk = self.proc.stdout.read(65536)
            if not chunk:
                break
            self._buf.extend(chunk)
            if len(self._buf) > cc.MAX_OUTPUT_BYTES:
                # Keep the end: the count line is at the end.
                del self._buf[:len(self._buf) - cc.MAX_OUTPUT_BYTES]

    def _wait(self, events: queue.Queue) -> None:
        self.proc.wait()
        self.end = time.monotonic()
        events.put(self)

    def took(self) -> float:
        return (self.end or time.monotonic()) - self.started

    def stop(self) -> None:
        """End the process tree of a file that still runs."""
        if self.proc is None or self.end is not None or self.stopped:
            return
        self.stopped = True
        cc._kill_tree(self.proc)
        try:
            self.proc.wait(timeout=cc.KILL_SECONDS)
        except subprocess.TimeoutExpired:
            pass

    def output(self) -> str:
        """The output of the file. Call it after the process ended."""
        if self._text is None:
            if self._reader is not None:
                self._reader.join(timeout=5)
            self._text = bytes(self._buf).decode("utf-8", errors="replace")
        return self._text


def _lines_kept(plan: kp.Plan, rel: str, text: str) -> bool:
    """Every line of the base page stays, except the lines of named blocks."""
    from collections import Counter
    needed = Counter(line for line in plan.base_pages[rel].split("\n") if line.strip())
    for done in plan.applied:
        if done.rel == rel and done.removed:
            needed.subtract(line for line in done.removed.split("\n") if line.strip())
    have = Counter(line for line in text.split("\n") if line.strip())
    return all(have[line] >= count for line, count in needed.items() if count > 0)


# ---------------------------------------------------------------------------
# the texts the person reads
# ---------------------------------------------------------------------------


def _edit_lines(plan: kp.Plan, rel: str) -> list[str]:
    lines = []
    direct = [d for d in plan.applied if d.rel == rel and d.via is None]
    via = [d for d in plan.applied if d.rel == rel and d.via is not None]
    for done in direct:
        if done.op == "remove_block":
            where = f"line {done.line}, removed"
        elif done.op == "replace_block":
            where = f"line {done.line}, replaced"
        else:
            where = f"after line {done.line}"
        lines += _wrap_at("  ", f"{rel}, {done.section}, {where}", 4)
        if done.removed:
            lines += _wrap_at("  - ", kp.one_line(done.removed), 0)
        for text in done.added:
            lines += _wrap_at("  + ", text, 0)
    row = plan.history.get(rel)
    if row:
        if not via:
            lines += _wrap_at("  ", f"{rel}, Change log", 4)
            lines += _wrap_at("  + ", row, 0)
    if via:
        lines += _wrap_at("  ", (f"{rel}: the same {_plural(len(via), 'edit')} "
                                 f"(also_on)" + (" and 1 history row" if row else "")), 4)
    return lines


def _section_counts(plan: kp.Plan, rel: str) -> list[str]:
    counts: dict = {}
    for done in plan.applied:
        if done.rel != rel:
            continue
        verb = {"remove_block": "removed", "replace_block": "replaced"}.get(done.op, "added")
        number = max(1, len(done.added)) if verb != "removed" else 1
        key = (done.section, verb)
        counts[key] = counts.get(key, 0) + number
    return [f"  {section:<20}{_plural(count, 'block')} {verb}"
            for (section, verb), count in counts.items()]


def _agents(variables) -> dict:
    import schema_catalog  # noqa: PLC0415
    found = {}
    for variable in variables:
        agent = schema_catalog.agent_of(variable)
        if agent:
            found.setdefault(agent, []).append(variable)
    return found


def cost_text(draft: Draft) -> str:
    """What the merge costs: the rebuild question of each agent whose contract changes."""
    import schema_catalog  # noqa: PLC0415
    agents = _agents(draft.contracts)
    if not agents:
        return ("No contract changes, so no agent asks the rebuild question after "
                "the merge and a pull.")
    parts = []
    for agent in agents:
        count = len(schema_catalog.agent_variables(agent))
        parts.append(f"the next run of each survey with saved {agent} work asks "
                     f"the paid rebuild question for {agent} once. Up to {count} "
                     f"decided {agent} cards of that survey are not reused.")
    return "After the merge and a pull: " + " ".join(parts) + " Other agents: no question."


def _cost_lines(draft: Draft, paid: int | None) -> list[str]:
    lines = []
    if paid is not None:
        lines += _wrap("Cost", f"This conversation: {_plural(paid, 'paid request')} so far.")
    lines += _wrap("" if paid is not None else "Cost", cost_text(draft))
    return lines


def panel_lines(draft: Draft, *, base_statements: dict, paid=None,
                intro=()) -> list[str]:
    """The panel of spec 8.2. Every line wraps. No text is cut."""
    plan = draft.plan
    change = plan.change
    lines = [f"KNOWLEDGE BASE CHANGE  {draft.branch}  (for future surveys)"]
    for text in intro:
        lines += _wrap("", text, 0)
    lines += _wrap("What", change["title"])
    lines += _wrap("Words", plan.prefix.rstrip("."))
    for quote in plan.quotes:
        lines += _wrap("", f'in your message: "{quote["sentence"]}"')
    for gap in plan.gaps:
        lines += _wrap("Gap", f"{gap['file']}:{gap['line']}, {gap['kind']}: {gap['note']}")
    found = draft.found
    if found.get("survey") and found.get("variable"):
        where = f"on the {found['variable']} card of {found['survey']}. This card does not change."
    elif found.get("survey"):
        where = f"in the talk on {found['survey']}. No card changes."
    else:
        where = "No card changes."
    lines += _wrap("Found", where)
    agents = _agents(plan.variables)
    if agents:
        names = ", ".join(agents)
        variables = ", ".join(v for vs in agents.values() for v in vs)
        lines += _wrap("Agents", f"{names}. Applies to every future survey of {variables}.")
    else:
        lines += _wrap("Agents", "No agent reads these pages today (no contract).")
    lines.append("")
    if plan.pages:
        edits = sum(1 for d in plan.applied if d.rel in plan.pages)
        rows = sum(1 for r in plan.pages if plan.history.get(r))
        lines += _wrap("Pages", f"{_plural(len(plan.pages), 'page')}, "
                                f"{_plural(edits, 'edit')}, {_plural(rows, 'history row')}")
        for rel in plan.pages:
            lines += _edit_lines(plan, rel)
        lines.append("")
    import schema_catalog  # noqa: PLC0415
    for variable in plan.variables:
        agent = schema_catalog.agent_of(variable)
        statements = [s for s in plan.statements if s["variable"] == variable]
        rel = next((r for r in plan.pages if kp.page_variable(r) == variable), None)
        if not agent:
            if variable in draft.pins:
                old, new = draft.pins[variable]
                lines += _wrap_at("", f"Pin of {variable}  {old[:7]} -> {new[:7]} "
                                      "(no contract)", 2)
            continue
        lines += _wrap_at("", f"Contract of {variable} (what the {agent} agent reads)", 2)
        if rel:
            lines += _section_counts(plan, rel)
        for s in statements:
            verb = "added" if s["op"] == "add_statement" else "replaced"
            lines += _wrap_at("  ", f"statement {s['id']}, {verb} ({s['source_heading']}):", 2)
            if s["old"]:
                lines += _wrap_at("    old: ", s["old"], 0)
                lines += _wrap_at("    new: ", s["new"], 0)
            else:
                lines += _wrap_at("    ", s["new"], 0)
        if variable in draft.pins:
            old, new = draft.pins[variable]
            lines += _wrap_at("  ", f"pin  {old[:7]} -> {new[:7]} (the page commit)", 2)
        if variable in draft.outputs:
            lines += _wrap_at("  ", f"output_{variable}.json: {draft.outputs[variable]}", 2)
        today = base_statements.get(variable, [])
        lines.append("")
        lines += _wrap_at("", f"The {_plural(len(today), 'statement')} of {variable} "
                              "today (read them for a conflict)", 2)
        for item in today:
            lines += _wrap_at("  ", f"{item.get('id')} | {item.get('source_heading')} | "
                                    f"{item.get('statement')}", 2)
        lines.append("")
    conflicts = change.get("conflicts") or []
    if conflicts:
        text = "; ".join(_conflict_text(c) for c in conflicts) + "."
    else:
        text = "none named."
    lines += _wrap_at("  ", "The agent's conflicts: " + text, 2)
    lines.append("")
    lines += _wrap("Checks", "; ".join(draft.checks))
    flags = draft.flags or plan.flags
    if flags:
        first = True
        for code, text in flags:
            lines += _wrap("Flags" if first else "", f"{code}: {text}")
            first = False
    else:
        lines += _wrap("Flags", "none")
    lines += _cost_lines(draft, paid)
    after = (f"{_plural(draft.commits, 'commit')} from {BASE_BRANCH} at {draft.base[:7]}, "
             "a push of the new branch, a pull request into harmonization-2. Nothing "
             "merges. The running checkout does not change.")
    lines += _wrap("After", after)
    return lines


def _conflict_text(item) -> str:
    if isinstance(item, dict):
        ref = kp.one_line(item.get("ref"))
        treatment = kp.one_line(item.get("treatment"))
        return f"{ref}, {treatment}" if treatment else ref
    return kp.one_line(item)


def _summary_of_page(plan: kp.Plan, rel: str) -> str:
    counts: dict = {}
    for done in plan.applied:
        if done.rel != rel:
            continue
        verb = {"remove_block": "removed from", "replace_block": "replaced in"}.get(
            done.op, "added to")
        texts = done.added or [done.removed or ""]
        for text in texts:
            kind = "bullet" if re.match(r"([-*+] |\d+\. )", text) else "paragraph"
            key = (kind, verb, done.section)
            counts[key] = counts.get(key, 0) + 1
    parts = [f"{_plural(n, kind)} {verb} {section}" for (kind, verb, section), n in counts.items()]
    if not parts:
        return "the history row only"
    return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1]


def entry_text(draft: Draft) -> str:
    """The plain-language entry of one change (spec 13.2)."""
    plan = draft.plan
    variables = ", ".join(f"`{v}`" for v in plan.variables)
    commit = (f"Page commit {draft.page_commit[:7]}." if draft.page_commit
              else "No page commit: the change holds statements only.")
    lines = [f"# {plan.date}: {plan.change['title']}", "",
             f"Branch {draft.branch}. {commit}", "",
             f"What changed: the knowledge base of {variables}."]
    groups: dict = {}
    for rel in plan.pages:
        groups.setdefault(_summary_of_page(plan, rel), []).append(rel)
    for summary, rels in groups.items():
        names = rels[0] if len(rels) == 1 else ", ".join(rels[:-1]) + " and " + rels[-1]
        lines += textwrap.wrap(f"- {names}: {summary}.", 76, subsequent_indent="  ",
                               break_long_words=False, break_on_hyphens=False)
    for s in plan.statements:
        verb = "is new" if s["op"] == "add_statement" else "has a new text"
        lines.append(f"- schema-policies.json: the statement `{s['id']}` of "
                     f"`{s['variable']}` {verb}.")
    if draft.pins:
        names = list(draft.pins)
        joined = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        lines.append(f"- schema-sources.json pins {joined} to {draft.page_commit[:7]}.")
    lines.append("")
    lines += textwrap.wrap(f"Why: {plan.prefix} {plan.change['reason']}", 76,
                           break_long_words=False, break_on_hyphens=False)
    lines.append("")
    agents = _agents(draft.contracts) if draft.contracts else _agents(
        [s["variable"] for s in plan.statements] + list(draft.pins))
    if agents:
        names = ", ".join(agents)
        changed = ", ".join(f"`{v}`" for vs in agents.values() for v in vs)
        see = (f"What you will see: the contract of {changed} changes. After a pull, "
               f"the next run of a survey with saved {names} work asks the rebuild "
               f"question for {names} once. Other agents get no question.")
    else:
        see = ("What you will see: no contract changes, so no agent asks the "
               "rebuild question.")
    lines += textwrap.wrap(see, 76, break_long_words=False, break_on_hyphens=False)
    return "\n".join(lines) + "\n"


def pr_body(draft: Draft, *, base_statements: dict, old_pull=None) -> str:
    """The text of the pull request (spec section 9)."""
    plan = draft.plan
    change = plan.change
    agents = _agents(plan.variables)
    out = ["## What changes", "", change["title"], "",
           f"- Variables: {', '.join(plan.variables)}. Agents: "
           f"{', '.join(agents) or 'none (no contract)'}.",
           "- This changes the knowledge base for future surveys. It never changes "
           "a card.", ""]
    if draft.replaces:
        out += [f"Replaces #{old_pull}." if old_pull else
                f"Replaces the pull request of `{draft.replaces}`.", ""]
    out += ["## The person's words", "", f"- {plan.prefix}"]
    out += [f'- "{q["quote"]}" is in the message: "{q["sentence"]}"' for q in plan.quotes]
    out += ["", "## The gap", ""]
    out += [f"- `{g['file']}:{g['line']}` ({g['kind']}): {g['note']} The line says: "
            f'"{g["quote"]}"' for g in plan.gaps]
    out += ["", "## Why", "", change["reason"], "", "## The agent's conflicts", ""]
    out += [f"- {_conflict_text(c)}" for c in change.get("conflicts") or []] or ["- None named."]
    out.append("")
    if plan.pages:
        out += ["## Page changes", ""]
        for done in plan.applied:
            where = {"remove_block": f"line {done.line}, removed",
                     "replace_block": f"line {done.line}, replaced"}.get(
                         done.op, f"after line {done.line}")
            via = f" (also_on from `{done.via}`)" if done.via else ""
            out.append(f"- `{done.rel}`, {done.section}, {where}{via}")
            if done.removed:
                out.append(f"  - removed: {kp.one_line(done.removed)}")
            out += [f"  - added: {text}" for text in done.added]
        out += [f"- `{rel}`, Change log: `{row}`" for rel, row in plan.history.items() if row]
        out.append("")
    if plan.statements:
        out += ["## Statements", ""]
        for s in plan.statements:
            if s["old"]:
                out += [f"- `{s['variable']}/{s['id']}`, replaced ({s['source_heading']}).",
                        f"  - old: {s['old']}", f"  - new: {s['new']}"]
            else:
                out.append(f"- `{s['variable']}/{s['id']}`, added ({s['source_heading']}): "
                           f"{s['new']}")
        out.append("")
    if base_statements:
        out += ["## The statements of today", ""]
        for variable, items in base_statements.items():
            out += [f"- `{variable}/{i.get('id')}` ({i.get('source_heading')}): "
                    f"{i.get('statement')}" for i in items]
        out.append("")
    out += ["## Checks", "", "; ".join(draft.checks) + ".", ""]
    if draft.flags:
        out += ["## Flags", ""] + [f"- {code}: {text}" for code, text in draft.flags] + [""]
    out += ["## Cost after the merge", "", cost_text(draft), "", "## Where it comes from", ""]
    found = {k: v for k, v in draft.found.items() if v not in (None, "")}
    if found:
        out.append("- Found: " + ", ".join(f"{k} {v}" for k, v in found.items()) + ".")
    out += [f"- Base: {BASE_BRANCH} at {draft.base}.", f"- Author: {plan.author}.",
            f"- Page commit: {draft.page_commit or 'none (statements only)'}.",
            f"- Record: `{RECORDS}/{draft.name}.json` and `{draft.name}.md`.", "",
            "## How to merge", ""]
    rules = list(MERGE_RULES)
    rules[2] = rules[2].replace(
        "Run the redraft", "Run the redraft, `python Codes/harmonization/kb_change.py "
        f"--redraft {draft.branch}`")
    out += [f"{n}. {rule}" for n, rule in enumerate(rules, 1)]
    out += ["", "Opened by the knowledge-base change tool after a typed yes. The tool "
            "never merges."]
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=(
        "The knowledge-base change tool. --dry-run drafts one INVENTED change with "
        "no push. --redraft drafts a recorded KB change again on a new branch."))
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dry-run", action="store_true")
    group.add_argument("--redraft", metavar="KB_BRANCH")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(errors="replace")
    except (AttributeError, ValueError):
        pass
    # CHANGED (2026-10-10, kb-c7-progress): each line goes out at once.
    tools = KBTools(REPO, echo=print_now)
    if args.dry_run:
        status, text = tools.dry_run()
        print(cc._clean(text))
        return status
    try:
        print(cc._clean(tools.redraft(args.redraft)))
        return 0
    except (KBError, kp.Refused, cc.CodeChangeError) as why:
        print(cc._clean(f"refused: {why}"))
        return 1


if __name__ == "__main__":
    sys.exit(main())
