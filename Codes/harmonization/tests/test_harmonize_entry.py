"""Tests for the entry command of milestone 1 (harmonize.py).

The answers of the owner's prompt (2026-09-26): yes saves the assembled
dataset of the page in plan.json and exits 0 with nothing more (with
no assembled dataset it prints NO_DATASET and exits 1); an empty line
asks again; any other text opens the planning agent as a child process,
and then the page shows again from the disk; the end of input prints
"Nothing ran." and exits 0. On Unix, Ctrl-C at the prompt prints "Nothing
ran." and exits 130 with no traceback. The Windows CLI reserves Ctrl-C for
copying and uses Ctrl-Break as its deliberate interrupt.

The in-process tests call harmonize.run under a refusing socket. A
fake stands in for harmonize.run_agent there, so no process starts.
The subprocess tests start the real command with a sitecustomize that
refuses every socket and every import of a model module, on a pipe and
on a pseudo-terminal. With GLD_TEST_AGENT=1 the sitecustomize lets the
command start the planning agent (readiness_chat.py) and nothing else,
and a fake runner stands in for readiness_chat.build_runner in that
child. A snapshot of the survey folder before and after proves that a
yes writes plan.json and no other file. The other answers write
nothing. Every survey, file name and number in here is invented.

CHANGED (2026-09-26, planning agent): the plan agent (plan_agent.py)
is gone. The tests of a typed answer now check the planning agent.
They check the two lines of prep, the child command and the next page.
A yes now writes plan.json, so the yes tests allow that one file.

Two guards keep a wrong yes from a silent pass or a hang. A run that
starts a process fails: plan_fixtures.no_process in this process, and
an audit hook in the sitecustomize of the real command. Each scripted
prompt has a limit, so a yes that does not end the command fails at
once. The pseudo-terminal runs fail at a prompt after the last key.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import select
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import harmonize  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402

REPO = HERE.parents[2]
COMMAND = REPO / "Codes" / "harmonization" / "harmonize.py"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\d\d:\d\d:\d\d ")
PROMPT = plan_page.PROMPT.format(name=fx.SURVEY)
# CHANGED (2026-09-30, B1 run loop): --plan-only shows the page of the whole
# run, so its prompt names the harmonization run. Spec R8: "Change every
# text that names one payload or labor status as the run."
PLAN_ONLY_PROMPT = (
    "Type yes to confirm the assembled dataset and stop before the "
    f"harmonization run starts for {fx.SURVEY}; any other response spawns an "
    "agent. "
)
BOX = "GLD HARMONIZATION - GEO_2024_LFS - plan"
# The two lines before the planning agent opens.
AGENT_LINES = ("The planning agent is billable, and some of its answers "
               "send data values.",
               "It can explain or change the keys and the joins.")
# The survey-relative paths of plan.json and of the assembled dataset.
PLAN_JSON = f"{fx.HARMONIZED}/Work/harmonization/plan.json"
DATASET = f"{fx.HARMONIZED}/Work/harmonization-prep/assembly/assembled.dta"
UTC = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
# The real start of the planning agent. The tests put a fake in its
# place (_Survey.setUp); one test runs the real one.
REAL_RUN_AGENT = harmonize.run_agent

_HELD_SOCKET = None

# The sitecustomize of the subprocess tests: no socket, no model module
# and no process start. GLD_TEST_AGENT=1 lets the page start the
# planning agent (the readiness_chat.py child) and no other process, and
# it lets the modules of that chat load. In the child a fake runner
# stands in for readiness_chat.build_runner. It writes each question
# that it gets to GLD_TEST_ASKED, and its reply names the last line.
# CHANGED (2026-09-26, planning agent): the agent mode is new. Without
# GLD_TEST_AGENT the guard is the same as before.
_GUARD = textwrap.dedent('''
    import json
    import os
    import socket
    import sys

    class _NoNetwork(socket.socket):
        def __init__(self, *args, **kwargs):
            raise OSError("the test refused a network socket")

    socket.socket = _NoNetwork

    _AGENT = os.environ.get("GLD_TEST_AGENT") == "1"
    _CHAT = os.path.basename(sys.argv[0]) == "readiness_chat.py"

    class _NoModel:
        BLOCKED = ({"openai", "model_adapter"} if _AGENT
                   else {"openai", "model_adapter", "wb_auth"})

        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in self.BLOCKED:
                raise ImportError("the test refused the import of " + name)
            return None

    sys.meta_path.insert(0, _NoModel())

    _STARTS = {"subprocess.Popen", "os.system", "os.exec",
               "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
               "os.startfile"}

    def _planning_agent(event, args):
        return (_AGENT and not _CHAT and event == "subprocess.Popen"
                and any(str(part).endswith("readiness_chat.py")
                        for part in (args[1] or ())))

    def _no_process(event, args):
        if event in _STARTS and not _planning_agent(event, args):
            raise RuntimeError("the test refused a process start: " + event)

    sys.addaudithook(_no_process)

    if _AGENT and _CHAT:
        sys.path.insert(0, os.path.dirname(os.path.abspath(sys.argv[0])))
        import wb_auth

        class _FakeRunner:
            model = "fake-model"

            def __init__(self, system_text, tools):
                self.system_text = system_text
                self.tools = [tool["name"] for tool in tools]

            def run_turn(self, text):
                with open(os.environ["GLD_TEST_ASKED"], "a",
                          encoding="utf-8") as handle:
                    handle.write(json.dumps({
                        "argv": sys.argv[1:], "text": text,
                        "system_text": self.system_text,
                        "tools": self.tools}) + "\\n")
                return "FAKE REPLY to: " + text.strip().splitlines()[-1]

        def _team_name():
            # main() asks for the team name after the script defined
            # build_runner, so the fake takes its place here.
            sys.modules["__main__"].build_runner = (
                lambda provider, system_text, tools, dispatch, **kwargs:
                _FakeRunner(system_text, tools))
            return "fixture-team"

        wb_auth.team_name = _team_name
''')


class _NoNetwork:
    def __init__(self, *_args, **_kwargs) -> None:
        raise AssertionError("an entry test opened a network socket")


def setUpModule() -> None:
    global _HELD_SOCKET
    _HELD_SOCKET = socket.socket
    socket.socket = _NoNetwork


def tearDownModule() -> None:
    socket.socket = _HELD_SOCKET


def folder_hash(folder: Path) -> str:
    """One digest of every path, size, time and byte under the folder."""
    digest = hashlib.sha256()
    for path in sorted(Path(folder).rglob("*")):
        stat = path.stat()
        digest.update(str(path.relative_to(folder)).encode())
        digest.update(f"{path.is_dir()}:{stat.st_size}:"
                      f"{stat.st_mtime_ns}".encode())
        if path.is_file():
            digest.update(path.read_bytes())
    return digest.hexdigest()


def snapshot(folder: Path) -> tuple[dict[str, tuple], set[str]]:
    """Every file under the folder with its size, time and sha256, and
    every folder under it."""
    files: dict[str, tuple] = {}
    folders: set[str] = set()
    for path in sorted(Path(folder).rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_dir():
            folders.add(name)
            continue
        stat = path.stat()
        files[name] = (stat.st_size, stat.st_mtime_ns,
                       hashlib.sha256(path.read_bytes()).hexdigest())
    return files, folders


def check_only_plan_json(case: unittest.TestCase, before: tuple,
                         folder: Path) -> None:
    """The yes guard: the run wrote plan.json and no other file. It may
    also create the folder of plan.json. It removed nothing."""
    after = snapshot(folder)
    changed = {name for name in set(before[0]) | set(after[0])
               if before[0].get(name) != after[0].get(name)}
    case.assertEqual({PLAN_JSON}, changed)
    case.assertTrue(before[1] <= after[1])
    case.assertTrue(after[1] - before[1] <= {PLAN_JSON.rsplit("/", 1)[0]})


def page_dataset(lines: list[str]) -> str:
    """The dataset path that the page shows: the line after the lead of
    the assembled dataset section (plain lines, no clock time)."""
    return lines[lines.index(plan_page.ASSEMBLED_LEAD) + 1]


class _Survey(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        # The chat reads the team name. No team name and no settings
        # file here, so no process of a test builds a gateway client,
        # on any machine.
        environment = mock.patch.dict(os.environ, {
            "GLD_READINESS_CONFIG": str(self.root / "no-settings.json"),
            "GLD_USAGE_LEDGER": str(self.root / "ledger.json")})
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("WB_TEAM_NAME", None)
        self.guard = self.root / "guard"
        self.guard.mkdir()
        (self.guard / "sitecustomize.py").write_text(_GUARD,
                                                     encoding="utf-8")
        # In this process a fake stands in for the start of the planning
        # agent: it keeps each command, runs ``agent_effect`` (a change
        # on the disk, for example) and returns ``agent_code``.
        self.agent_commands: list[list[str]] = []
        self.agent_effect = None
        self.agent_code = 0

        def fake_run_agent(command: list[str]) -> int:
            self.agent_commands.append(list(command))
            if self.agent_effect is not None:
                self.agent_effect()
            return self.agent_code

        runner = mock.patch.object(harmonize, "run_agent", fake_run_agent)
        runner.start()
        self.addCleanup(runner.stop)
        self.asked = self.root / "asked.jsonl"

    def agent_env(self, **extra: str) -> dict[str, str]:
        """The environment of a real command that may open the planning
        agent with the fake runner (see _GUARD)."""
        return {"GLD_TEST_AGENT": "1", "GLD_TEST_ASKED": str(self.asked),
                **extra}

    def asked_turns(self) -> list[dict]:
        """What the fake runner of the child got, one entry per turn."""
        if not self.asked.exists():
            return []
        return [json.loads(line) for line in
                self.asked.read_text(encoding="utf-8").splitlines()]

    def env(self, **extra: str) -> dict[str, str]:
        held = {key: value for key, value in os.environ.items()
                if key not in ("GLD_PLAIN", "GLD_THEME", "PYTHONPATH")}
        held.update({"PYTHONDONTWRITEBYTECODE": "1",
                     "PYTHONPATH": str(self.guard),
                     "GLD_GLYPHS": "unicode"})
        held.update(extra)
        return held

    def lines(self, survey: Path, *answers: str | None,
              ask=None) -> tuple[int, list[str]]:
        """One in-process run with ``say``. Each prompt line holds its
        typed answer. The answers come in order; None, or no answer
        left, is the end of input."""
        held: list[str] = []
        queue = list(answers)

        def default_ask(shown: str) -> str:
            answer = queue.pop(0) if queue else None
            if answer is None:
                held.append(shown)
                raise EOFError
            held.append(shown + answer)
            return answer

        with fx.no_process():
            code = harmonize.run(survey, gld_schema=self.schema,
                                 ask=fx.limited(ask or default_ask,
                                                len(answers) + 1),
                                 say=held.append)
        return code, held

    def subprocess(self, survey: Path | str, stdin: str,
                   *extra: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(COMMAND), str(survey),
             "--gld-schema", str(self.schema), "--plan-only", *extra],
            input=stdin, capture_output=True, text=True, encoding="utf-8",
            env=self.env(**env), timeout=120)


# ---------------------------------------------------------------------------
# the answers
# ---------------------------------------------------------------------------


class AnswerTests(_Survey):

    def test_yes_exits_0_and_prints_nothing_more(self):
        survey = fx.build_survey(self.root, "prepped")
        before = snapshot(survey)
        code, held = self.lines(survey, "yes")
        self.assertEqual(0, code)
        self.assertEqual(PROMPT + "yes", held[-1])
        # CHANGED (2026-09-26, planning agent): the folder hash was the
        # same after the yes. A yes now saves the confirmed dataset, so
        # the check allows plan.json and no other file.
        check_only_plan_json(self, before, survey)

    def test_yes_in_any_case_and_with_spaces_counts(self):
        survey = fx.build_survey(self.root, "prepped")
        code, held = self.lines(survey, " YES ")
        self.assertEqual(0, code)
        self.assertEqual(PROMPT + " YES ", held[-1])

    def test_every_yes_word_starts_and_opens_no_agent(self):
        # Added (2026-10-15, reply style, item 5): the plan question takes
        # the one yes rule of ui.is_yes. It read only "yes". Owner,
        # 2026-10-15: "make sure that yes, y, yeah, yup, etc. is
        # recognized".
        for number, word in enumerate(("y", "Yeah", "sure", "ok",
                                       "yes please")):
            with self.subTest(word=word):
                survey = fx.build_survey(self.root / f"yes{number}",
                                         "prepped")
                code, held = self.lines(survey, word)
                self.assertEqual(0, code)
                self.assertEqual(PROMPT + word, held[-1])
                self.assertEqual([], self.agent_commands)

    def test_a_no_word_opens_the_agent_and_starts_nothing(self):
        # Added (2026-10-15, reply style, item 5): the other direction.
        for number, word in enumerate(("no", "nope", "yes no")):
            with self.subTest(word=word):
                self.agent_commands.clear()
                survey = fx.build_survey(self.root / f"no{number}",
                                         "prepped")
                code, held = self.lines(survey, word, None)
                self.assertEqual(0, code)
                self.assertEqual(1, len(self.agent_commands), word)
                self.assertIn(PROMPT + word, held)

    def test_an_empty_line_asks_again_and_does_nothing_else(self):
        survey = fx.build_survey(self.root, "prepped")
        code, held = self.lines(survey, "", "   ", "yes")
        self.assertEqual(0, code)
        self.assertEqual([PROMPT, PROMPT + "   ", PROMPT + "yes"],
                         held[-3:])
        self.assertEqual(1, held.count(BOX))

    def test_the_end_of_input_prints_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        code, held = self.lines(survey, None)
        self.assertEqual(0, code)
        self.assertEqual([PROMPT, "Nothing ran."], held[-2:])
        self.assertEqual(before, folder_hash(survey))

    def test_other_text_opens_the_agent_and_the_page_shows_again(self):
        # CHANGED (2026-09-26, planning agent): this test replaces
        # test_other_text_goes_to_the_agent_and_the_page_shows_again.
        # The plan agent printed its block in this process. Now the two
        # lines of prep come, then the planning agent runs as a child,
        # and then the page shows again. The run ends at the end of
        # input and not with a yes, because a yes now writes plan.json,
        # and the folder hash proves that a typed answer writes nothing.
        # CHANGED (2026-10-15, reply style): "y" left this list, because it
        # is a yes now, by the one yes rule of ui.is_yes
        # (test_every_yes_word_starts_and_opens_no_agent). "nope" took its
        # place. Owner, 2026-10-15: "make sure that yes, y, yeah, yup, etc.
        # is recognized".
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        for text in ("no", "nope", "what does it cost?"):
            with self.subTest(text=text):
                self.agent_commands.clear()
                code, held = self.lines(survey, f" {text} ", None)
                self.assertEqual(0, code)
                first = held.index(PROMPT + f" {text} ")
                self.assertEqual(["", *AGENT_LINES],
                                 held[first + 1:first + 4])
                self.assertEqual(1, len(self.agent_commands))
                # The page shows again, with the prompt at its end.
                self.assertEqual(2, held.count(BOX))
                self.assertEqual(BOX, held[first + 5])
                self.assertEqual([PROMPT, harmonize.PLANNING_ONLY], held[-2:])
        self.assertEqual(before, folder_hash(survey))

    def test_the_agent_command_is_the_prep_agent_with_the_plan_stage(self):
        """The child is readiness_chat.py with --stage plan, the survey,
        the durable prep folder and --ask. The first question holds the
        page in the plain form, then the typed text."""
        # CHANGED (2026-09-26, planning agent): this test replaces
        # test_the_agent_gets_the_folder_the_text_and_the_screen, which
        # checked the arguments of plan_agent.respond.
        survey = fx.build_survey(self.root, "prepped")
        code, held = self.lines(survey, "  change the plan  ", None)
        self.assertEqual(0, code)
        self.assertEqual(1, len(self.agent_commands))
        command = self.agent_commands[0]
        self.assertEqual(sys.executable, command[0])
        self.assertEqual(REPO / "Codes" / "readiness" / "readiness_chat.py",
                         Path(command[1]))

        def value(flag: str) -> str:
            return command[command.index(flag) + 1]

        self.assertEqual(str(survey.resolve()), value("--survey"))
        self.assertEqual("plan", value("--stage"))
        self.assertEqual("company", value("--provider"))
        self.assertEqual(fx.work_folder(survey.resolve())
                         / "harmonization-prep", Path(value("--prep")))
        # The readiness folders of this survey do not exist.
        self.assertNotIn("--data", command)
        self.assertNotIn("--docs", command)
        self.assertEqual("--ask", command[-2])
        first = command[-1]
        self.assertTrue(first.startswith("The person sees this plan page:\n"))
        self.assertTrue(first.endswith("\n\nThe person typed:\n"
                                       "change the plan"))
        page = held[:held.index(PROMPT + "  change the plan  ")]
        # The page lines of the first question are the lines of the page
        # on the screen, from the box to the last line of the section.
        body = [line for line in page if line]
        for line in body:
            self.assertIn(line + "\n", first + "\n")
        for words in ("1  prepare the data", "3  code 7 sections",
                      "survey 23, geography 12", "The run has 192 tasks.",
                      plan_page.ASSEMBLED_LEAD, page_dataset(held),
                      "70,816 rows, 141 columns, one row per person"):
            self.assertIn(words, first)
        self.assertNotIn("\x1b", first)
        self.assertNotIn(fx.CLOCK, first)

    def test_the_page_reads_the_disk_again_after_the_agent(self):
        """The agent can change the assembly with the prep tools. Here
        a stand-in adds an append step to the assembly plan. The second
        page shows the new step."""
        # CHANGED (2026-09-26, planning agent): the stand-in skipped a
        # section in plan.json. The section choice is gone with the plan
        # agent, so the stand-in changes the records of prep.
        survey = fx.build_survey(self.root, "prepped")

        def add_step():
            plan = fx.assembly_plan(steps=[
                {"n": 1, "operation": "append", "input": "LFS_Q2_2024.dta",
                 "key": list(fx.KEY), "expected": "rows add"}])
            (fx.work_folder(survey) / "harmonization-prep"
             / "assembly-plan.json").write_text(json.dumps(plan),
                                                encoding="utf-8")

        self.agent_effect = add_step
        code, lines = self.lines(survey, "append Q2", "yes")
        self.assertEqual(0, code)
        appended = [line for line in lines
                    if line.startswith("appended  LFS_Q2_2024.dta")]
        self.assertEqual(1, len(appended))
        self.assertGreater(lines.index(appended[0]),
                           lines.index(PROMPT + "append Q2"))

    def test_no_line_names_the_status_command(self):
        survey = fx.build_survey(self.root, "prepped")
        _, held = self.lines(survey, "no", None)
        self.assertFalse(any("--status" in line for line in held))

    def test_every_state_asks_the_owners_prompt(self):
        for state in ("none", "none_prepped", "encoded"):
            with self.subTest(state=state):
                self.setUp()
                survey = fx.build_survey(self.root, state)
                code, held = self.lines(survey, "yes")
                # CHANGED (2026-09-26, planning agent): each state exited
                # 0 with the prompt as the last line. "none" has no
                # assembled dataset, so its yes exits 1 after NO_DATASET.
                if state == "none":
                    self.assertEqual((1, PROMPT + "yes", harmonize.NO_DATASET),
                                     (code, held[-2], held[-1]))
                else:
                    self.assertEqual((0, PROMPT + "yes"), (code, held[-1]))


# ---------------------------------------------------------------------------
# the confirmed dataset
# ---------------------------------------------------------------------------


class ConfirmTests(_Survey):
    """A yes saves the dataset of the page in plan.json, and
    plan_choices.confirmed_dataset gives it back while it is the same
    file."""

    def prepped(self, data: bytes = b"invented dataset bytes") -> Path:
        survey = fx.build_survey(self.root, "prepped")
        (survey / DATASET).write_bytes(data)
        return survey

    def test_yes_saves_the_dataset_of_the_page(self):
        survey = self.prepped()
        before = snapshot(survey)
        code, held = self.lines(survey, "yes")
        self.assertEqual(0, code)
        self.assertEqual(PROMPT + "yes", held[-1])
        check_only_plan_json(self, before, survey)
        saved = json.loads((survey / PLAN_JSON).read_text(encoding="utf-8"))
        self.assertEqual(["dataset"], list(saved))
        entry = saved["dataset"]
        self.assertEqual({"path", "bytes", "sha256", "confirmed_at_utc"},
                         set(entry))
        self.assertEqual(page_dataset(held), entry["path"])
        self.assertEqual(str((survey / DATASET).resolve()), entry["path"])
        data = (survey / DATASET).read_bytes()
        self.assertEqual(len(data), entry["bytes"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])
        self.assertRegex(entry["confirmed_at_utc"], UTC)
        self.assertEqual(Path(entry["path"]),
                         plan_choices.confirmed_dataset(survey))

    def test_confirmation_token_retains_the_hashed_file_identity(self):
        survey = self.prepped()
        dataset = survey / DATASET
        confirmation = plan_choices.save_dataset(
            survey, dataset, retain_confirmation=True
        )

        self.assertIsInstance(confirmation, plan_choices.DatasetConfirmation)
        self.assertEqual(dataset.resolve(), confirmation.path)
        self.assertEqual(
            plan_choices.dataset_stat_signature(dataset),
            confirmation.stat_signature,
        )
        saved = json.loads((survey / PLAN_JSON).read_text(encoding="utf-8"))
        self.assertEqual(saved["dataset"], confirmation.record())

    def test_windows_path_and_handle_ctime_difference_is_not_a_change(self):
        """Python 3.14 reports different NTFS ctime meanings by API."""
        survey = self.prepped(b"abcdef")
        dataset = survey / DATASET
        path_stat = (7, 11, 6, 100, 200)
        handle_stat = (7, 11, 6, 100, 300)

        with mock.patch.object(
            plan_choices,
            "_stat_signature",
            side_effect=(path_stat, handle_stat, handle_stat, path_stat),
        ):
            size, digest, signature = plan_choices._fingerprint_with_signature(
                dataset
            )

        self.assertEqual((6, hashlib.sha256(b"abcdef").hexdigest(), path_stat),
                         (size, digest, signature))

    def test_confirmation_retries_one_transient_metadata_change(self):
        survey = self.prepped(b"abcdef")
        dataset = survey / DATASET
        original = plan_choices._fingerprint_with_signature
        calls = 0

        def hydrate_once(path):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise plan_choices.DatasetChangedDuringRead("hydrated")
            return original(path)

        with mock.patch.object(
            plan_choices, "_fingerprint_with_signature", side_effect=hydrate_once
        ):
            confirmation = plan_choices.save_dataset(
                survey, dataset, retain_confirmation=True
            )

        self.assertEqual(2, calls)
        self.assertEqual(hashlib.sha256(b"abcdef").hexdigest(),
                         confirmation.sha256)
        self.assertTrue((survey / PLAN_JSON).is_file())

    def test_continued_dataset_change_stops_before_the_next_stage(self):
        survey = self.prepped(b"abcdef")
        continuation = mock.Mock(return_value=0)
        lines: list[str] = []

        with mock.patch.object(
            plan_choices,
            "_fingerprint_with_signature",
            side_effect=plan_choices.DatasetChangedDuringRead("changing"),
        ):
            code = harmonize.run(
                survey,
                gld_schema=self.schema,
                ask=lambda _prompt: "yes",
                say=lines.append,
                after_confirmation=continuation,
            )

        self.assertEqual(1, code)
        continuation.assert_not_called()
        self.assertFalse((survey / PLAN_JSON).exists())
        self.assertTrue(any("after a second read" in line for line in lines))
        self.assertTrue(any("nothing was billed" in line for line in lines))

    def test_unreadable_dataset_is_not_reported_as_changed(self):
        survey = self.prepped(b"abcdef")
        dataset = survey / DATASET

        with mock.patch.object(
            plan_choices,
            "_fingerprint_with_signature",
            side_effect=PermissionError("denied"),
        ):
            with self.assertRaises(plan_choices.DatasetError) as held:
                plan_choices.save_dataset(survey, dataset)

        message = str(held.exception)
        self.assertIn("could not be read (PermissionError)", message)
        self.assertIn("nothing was billed", message)
        self.assertNotIn("changed while", message)
        self.assertFalse((survey / PLAN_JSON).exists())

    def test_metadata_only_drift_is_verified_by_content(self):
        survey = self.prepped(b"abcdef")
        dataset = survey / DATASET
        confirmation = plan_choices.save_dataset(
            survey, dataset, retain_confirmation=True
        )
        stat = dataset.stat()
        os.utime(
            dataset,
            ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000),
        )

        refreshed = plan_choices.verified_dataset_signature(
            dataset,
            expected_bytes=confirmation.bytes,
            expected_sha256=confirmation.sha256,
            expected_signature=confirmation.stat_signature,
        )

        self.assertEqual(plan_choices.dataset_stat_signature(dataset), refreshed)

    def test_same_size_content_change_is_not_metadata_drift(self):
        survey = self.prepped(b"abcdef")
        dataset = survey / DATASET
        confirmation = plan_choices.save_dataset(
            survey, dataset, retain_confirmation=True
        )
        dataset.write_bytes(b"abcdeX")

        with self.assertRaises(plan_choices.DatasetContentChanged):
            plan_choices.verified_dataset_signature(
                dataset,
                expected_bytes=confirmation.bytes,
                expected_sha256=confirmation.sha256,
                expected_signature=confirmation.stat_signature,
            )

    def test_yes_refuses_a_symlinked_harmonization_output(self):
        survey = self.prepped()
        harmonization = fx.work_folder(survey) / "harmonization"
        outside = self.root / "outside-harmonization"
        outside.mkdir()
        harmonization.symlink_to(outside, target_is_directory=True)

        code, held = self.lines(survey, "yes")

        self.assertEqual(1, code)
        self.assertIn("symlink or junction", held[-1])
        self.assertEqual([], list(outside.iterdir()))

    def test_yes_with_no_assembled_dataset_saves_nothing(self):
        def fresh():
            return fx.build_survey(self.root, "fresh")

        def not_assembled():
            # CHANGED (2026-10-30, assembled.dta only): this case also
            # removes assembled.dta. Before, the file stayed, and the yes
            # printed NO_DATASET. The file decides now, so a plan that is
            # not assembled beside the file saves the file
            # (test_yes_saves_the_file_of_a_plan_that_is_not_assembled).
            # Owner, 2026-10-30: "The harmonization should only check assembled.dta".
            survey = fx.build_survey(self.root, "prepped")
            (fx.work_folder(survey) / "harmonization-prep"
             / "assembly-plan.json").write_text(json.dumps(
                 fx.assembly_plan(status="incomplete")), encoding="utf-8")
            (survey / DATASET).unlink()
            return survey

        def missing():
            survey = fx.build_survey(self.root, "prepped")
            (survey / DATASET).unlink()
            return survey

        for build in (fresh, not_assembled, missing):
            with self.subTest(case=build.__name__):
                self.setUp()
                survey = build()
                before = folder_hash(survey)
                code, held = self.lines(survey, "yes")
                self.assertEqual(1, code)
                # CHANGED (2026-10-18, dataset record): the "missing" case
                # printed NO_DATASET. The yes now prints MISSING_DATASET,
                # which names the file and says to run harmonization-prep.
                # The two other cases still print NO_DATASET.
                last = harmonize.NO_DATASET
                if build is missing:
                    last = plan_choices.MISSING_DATASET.format(
                        path=plan_page.durable(str(
                            plan_choices.canonical_dataset(survey.resolve()))))
                self.assertEqual([PROMPT + "yes", last], held[-2:])
                self.assertEqual(before, folder_hash(survey))
                self.assertFalse((survey / PLAN_JSON).exists())

    def test_yes_saves_the_file_of_a_plan_that_is_not_assembled(self):
        """NEW (2026-10-30, assembled.dta only). With assembled.dta in its
        place, a plan that is not assembled and a missing plan do not stop
        the yes: it saves the file. Owner, 2026-10-30: "The harmonization should only check assembled.dta"."""
        for change in ("not_assembled", "no_plan"):
            with self.subTest(change=change):
                self.setUp()
                survey = fx.build_survey(self.root, "prepped")
                plan = (fx.work_folder(survey) / "harmonization-prep"
                        / "assembly-plan.json")
                if change == "no_plan":
                    plan.unlink()
                else:
                    plan.write_text(json.dumps(fx.assembly_plan(
                        status="incomplete")), encoding="utf-8")
                code, held = self.lines(survey, "yes")
                self.assertEqual(0, code, held)
                self.assertNotIn(harmonize.NO_DATASET, held)
                self.assertTrue((survey / PLAN_JSON).is_file())

    def test_the_reader_uses_the_file_without_a_plan_file(self):
        """CHANGED (2026-10-18, dataset record): this test was
        test_the_reader_refuses_a_missing_plan_file, and it asserted the
        stop "The plan file ... does not exist, so no dataset is
        confirmed.". The file decides now. Owner, 2026-10-17: "The record
        should just be automatically created from there." The reader
        verifies the canonical assembled.dta and writes nothing; the yes
        writes the record. The other direction (a missing assembled.dta
        stops) is the next test."""
        survey = self.prepped()
        self.assertEqual((survey / DATASET).resolve(),
                         plan_choices.confirmed_dataset(survey))
        self.assertFalse((survey / PLAN_JSON).exists())

    def test_the_reader_refuses_a_missing_dataset(self):
        """CHANGED (2026-10-18, dataset record): the words of the stop.
        They were "The confirmed dataset <path> is missing."; now they also
        say to run harmonization-prep (plan_choices.MISSING_DATASET). The
        stop stays."""
        survey = self.prepped()
        self.assertEqual(0, self.lines(survey, "yes")[0])
        (survey / DATASET).unlink()
        with self.assertRaises(plan_choices.DatasetError) as held:
            plan_choices.confirmed_dataset(survey)
        self.assertEqual(plan_choices.MISSING_DATASET.format(
            path=(survey / DATASET).resolve()), str(held.exception))
        self.assertIn("Run harmonization-prep", str(held.exception))

    def test_the_reader_follows_a_changed_dataset(self):
        """A change of the bytes with the same size, and a change of the
        size.

        CHANGED (2026-10-18, dataset record): this test was
        test_the_reader_refuses_a_changed_dataset, and it asserted the stop
        "The confirmed dataset <path> changed after the yes on the plan
        page.". The record follows the file now (owner, 2026-10-17). The
        reader gives the fingerprint of the file now and leaves plan.json as
        it is. The next yes writes the record again with one flag line. The
        stop for a file that changes during one read stays
        (test_dataset_record.py)."""
        survey = self.prepped(b"abcdef")
        self.assertEqual(0, self.lines(survey, "yes")[0])
        path = (survey / DATASET).resolve()
        record = (survey / PLAN_JSON).read_bytes()
        for data in (b"abcdeX", b"abcdefg"):
            with self.subTest(data=data):
                path.write_bytes(data)
                token = plan_choices.confirmed_dataset_confirmation(survey)
                self.assertEqual(path, token.path)
                self.assertEqual(plan_choices.fingerprint(path),
                                 (token.bytes, token.sha256))
                self.assertEqual(record, (survey / PLAN_JSON).read_bytes())
        code, lines = self.lines(survey, "yes")
        self.assertEqual(0, code)
        flags = [line for line in lines if line.startswith(
            "flag  The assembled dataset changed since your last run (now ")]
        self.assertEqual(1, len(flags), lines)
        saved = json.loads((survey / PLAN_JSON).read_text(encoding="utf-8"))
        self.assertEqual(plan_choices.fingerprint(path),
                         (saved["dataset"]["bytes"], saved["dataset"]["sha256"]))

    def test_an_old_plan_file_still_loads_and_its_choices_do_nothing(self):
        """A plan.json of the plan agent (a skipped section, the fetch
        off, a chosen dataset) changes nothing on the page. The reader
        finds no confirmed dataset in it, and a yes replaces it."""
        survey = self.prepped()
        old = survey / PLAN_JSON
        old.parent.mkdir(parents=True)
        old.write_text(json.dumps({
            "version": 1,
            "choices": {"skipped_sections": ["MIG"],
                        "benchmark_fetch": False,
                        "dataset": "GEO_2024_LFS_V01_M/Data/Other.dta",
                        "skipped_questionnaires": []},
            "history": [{"at_utc": "2026-09-26T10:02:11Z",
                         "what": "section", "item": "MIG",
                         "old": "included", "new": "skipped"}]}),
            encoding="utf-8")
        # CHANGED (2026-10-18, dataset record): the reader refused this
        # file with "The plan file ... holds no confirmed dataset.". The
        # file decides now (owner, 2026-10-17: "The record should just be
        # automatically created from there."): the reader gives the canonical
        # assembled.dta, and the yes makes the record again with one flag
        # line.
        self.assertEqual((survey / DATASET).resolve(),
                         plan_choices.confirmed_dataset(survey))
        code, lines = self.lines(survey, "yes")
        self.assertEqual(0, code)
        self.assertEqual(1, sum(line.startswith(
            "flag  The record of the assembled dataset was missing.")
            for line in lines), lines)
        self.assertTrue(any(line.startswith("3  code 7 sections")
                            for line in lines))
        self.assertIn("The run has 192 tasks. The percentage counts the "
                      "finished tasks.", lines)
        self.assertFalse(any("skip" in line or "You chose" in line
                             for line in lines))
        self.assertEqual(page_dataset(lines),
                         str(plan_choices.confirmed_dataset(survey)))
        self.assertEqual(["dataset"], list(json.loads(
            old.read_text(encoding="utf-8"))))

    def test_the_reader_says_that_every_later_step_uses_it(self):
        self.assertIn("Every later harmonization step must get its dataset "
                      "from this", " ".join(
                          plan_choices.confirmed_dataset.__doc__.split()))


# ---------------------------------------------------------------------------
# Ctrl-C, a missing folder, the schema
# ---------------------------------------------------------------------------


class WindowsCopyShortcutTests(unittest.TestCase):

    def test_non_windows_does_not_change_signal_handlers(self):
        console_calls: list[tuple] = []
        signal_calls: list[tuple] = []
        installed = harmonize.reserve_windows_ctrl_c_for_copying(
            os_name="posix",
            set_console_ctrl_handler=lambda *parts: console_calls.append(parts),
            set_signal_handler=lambda *parts: signal_calls.append(parts),
            sigbreak=21,
        )
        self.assertFalse(installed)
        self.assertEqual([], console_calls)
        self.assertEqual([], signal_calls)

    def test_windows_ignores_ctrl_c_and_keeps_ctrl_break_as_interrupt(self):
        console_calls: list[tuple] = []
        signal_calls: list[tuple] = []

        def set_console(*parts):
            console_calls.append(parts)
            return True

        installed = harmonize.reserve_windows_ctrl_c_for_copying(
            os_name="nt",
            set_console_ctrl_handler=set_console,
            set_signal_handler=lambda *parts: signal_calls.append(parts),
            sigbreak=21,
        )
        self.assertTrue(installed)
        self.assertEqual([(None, True)], console_calls)
        self.assertEqual([(21, signal.default_int_handler)], signal_calls)

    def test_windows_refuses_to_start_when_copy_safety_cannot_be_set(self):
        # CHANGED (2026-10-27, check audit): the error no longer says "did
        # not start", because main() now starts the command with a flag
        # line (test_main_starts_with_a_flag_when_windows_refuses). The
        # function still raises, so it never claims to be copy-safe. Owner,
        # 2026-10-26: "Stop being so anal".
        signal_calls: list[tuple] = []
        with self.assertRaisesRegex(OSError, "could not reserve Ctrl-C"):
            harmonize.reserve_windows_ctrl_c_for_copying(
                os_name="nt",
                set_console_ctrl_handler=lambda *_parts: False,
                set_signal_handler=lambda *parts: signal_calls.append(parts),
                sigbreak=21,
            )
        self.assertEqual([], signal_calls)

    def test_main_starts_with_a_flag_when_windows_refuses(self):
        # Added (2026-10-27, check audit): a refusal of Windows gives one
        # flag line, and the run starts.
        order: list[str] = []
        shown: list[str] = []

        def run(*_args, **_kwargs):
            order.append("run")
            return 0

        def mark(_screen, kind, text, *_rest, **_options):
            shown.append(f"{kind}: {text}")

        with mock.patch.object(
            harmonize, "reserve_windows_ctrl_c_for_copying",
            side_effect=OSError("Windows could not reserve Ctrl-C for copying.")
        ), mock.patch.object(harmonize, "run", side_effect=run), \
                mock.patch.object(harmonize.plan_page.Screen, "mark", mark):
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey", "--plan-only"])
        self.assertEqual(0, stopped.exception.code)
        self.assertEqual(["run"], order)
        self.assertEqual(["flag: " + harmonize.CTRL_C_FLAG], shown)

    def test_main_shows_no_flag_when_windows_reserves_ctrl_c(self):
        # Added (2026-10-27, check audit): the other direction.
        shown: list[str] = []
        with mock.patch.object(
            harmonize, "reserve_windows_ctrl_c_for_copying", return_value=True
        ), mock.patch.object(harmonize, "run", return_value=0), \
                mock.patch.object(harmonize.plan_page.Screen, "mark",
                                  lambda _screen, *parts, **_options: shown.append(parts)):
            with self.assertRaises(SystemExit):
                harmonize.main(["/survey", "--plan-only"])
        self.assertEqual([], shown)

    def test_main_installs_the_policy_before_the_run(self):
        order: list[str] = []

        def reserve():
            order.append("reserve")
            return True

        def run(*_args, **_kwargs):
            order.append("run")
            return 0

        with mock.patch.object(
            harmonize, "reserve_windows_ctrl_c_for_copying", side_effect=reserve
        ), mock.patch.object(harmonize, "run", side_effect=run):
            with self.assertRaises(SystemExit) as stopped:
                harmonize.main(["/survey"])
        self.assertEqual(0, stopped.exception.code)
        self.assertEqual(["reserve", "run"], order)


class StopTests(_Survey):

    def test_ctrl_c_at_the_prompt_exits_130_with_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")

        def ask(shown: str) -> str:
            raise KeyboardInterrupt

        code, held = self.lines(survey, ask=ask)
        self.assertEqual(130, code)
        self.assertEqual("Nothing ran.", held[-1])
        self.assertFalse(any("stopped" in line for line in held))

    def test_ctrl_c_after_yes_does_not_claim_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")
        with mock.patch.object(
            harmonize, "on_yes", side_effect=KeyboardInterrupt
        ):
            code, held = self.lines(survey, "yes")
        self.assertEqual(130, code)
        self.assertTrue(any(
            harmonize.INTERRUPTED_AFTER_CONFIRMATION in line for line in held
        ))
        self.assertNotEqual("Nothing ran.", held[-1])

    def test_an_agent_that_ends_with_ctrl_c_gives_the_page_again(self):
        """The owner's ruling: when the planning agent ends, also by a
        Ctrl-C inside it, the page and the prompt show again."""
        # CHANGED (2026-09-26, planning agent): this test replaces
        # test_ctrl_c_in_the_agent_exits_130_with_nothing_ran. The plan
        # agent ran in this process, so its Ctrl-C ended the command.
        # The planning agent is a child now, and a Ctrl-C inside it
        # ends the child only (exit code 130 here).
        survey = fx.build_survey(self.root, "prepped")
        self.agent_code = 130
        code, lines = self.lines(survey, "hello", None)
        self.assertEqual(0, code)
        self.assertEqual(2, lines.count(BOX))
        self.assertEqual([PROMPT, harmonize.PLANNING_ONLY], lines[-2:])

    def test_ctrl_c_at_prompt_after_planning_does_not_claim_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")
        answers = iter(["change the plan"])

        def ask(_shown: str) -> str:
            try:
                return next(answers)
            except StopIteration:
                raise KeyboardInterrupt from None

        code, held = self.lines(survey, None, ask=ask)
        self.assertEqual(130, code)
        self.assertTrue(any(
            harmonize.INTERRUPTED_AFTER_PLANNING in line for line in held
        ))
        self.assertNotEqual("Nothing ran.", held[-1])

    @unittest.skipUnless(os.name == "posix", "the test sends SIGINT")
    def test_a_ctrl_c_while_the_agent_runs_belongs_to_the_agent(self):
        """The real run_agent: a SIGINT to the page while the child runs
        raises nothing here. The child gets the default Ctrl-C of
        Python, so a Ctrl-C can stop it. After the child, the handler
        of the page is back."""
        held = signal.getsignal(signal.SIGINT)
        child = ("import os, signal, time\n"
                 "os.kill(os.getppid(), signal.SIGINT)\n"
                 "time.sleep(0.5)\n"
                 "ok = signal.getsignal(signal.SIGINT) is "
                 "signal.default_int_handler\n"
                 "raise SystemExit(7 if ok else 8)\n")
        code = REAL_RUN_AGENT([sys.executable, "-c", child])
        self.assertEqual(7, code)
        self.assertIs(held, signal.getsignal(signal.SIGINT))

    def test_a_missing_folder_prints_the_two_lines(self):
        missing = self.root / "NOPE_2024_LFS"
        held: list[str] = []
        code = harmonize.run(missing, gld_schema=self.schema,
                             say=held.append)
        self.assertEqual(1, code)
        self.assertEqual([f"FAIL  The survey folder {missing} does not "
                          "exist.",
                          "  Check the path and the quotes. Nothing ran."],
                         held)

    def test_a_file_in_place_of_the_folder_prints_the_same_lines(self):
        wrong = self.root / "notes.txt"
        wrong.write_text("x", encoding="utf-8")
        held: list[str] = []
        self.assertEqual(1, harmonize.run(wrong, gld_schema=self.schema,
                                          say=held.append))
        self.assertIn("does not exist.", held[0])

    def test_a_schema_with_no_var_page_refuses(self):
        survey = fx.build_survey(self.root, "prepped")
        empty = self.root / "empty schema"
        empty.mkdir()
        held: list[str] = []
        code = harmonize.run(survey, gld_schema=empty, say=held.append)
        self.assertEqual(1, code)
        self.assertEqual("FAIL  The GLD Schema folder has no VAR page.",
                         held[0])
        self.assertTrue(held[-1].endswith("again. Nothing ran."))


# ---------------------------------------------------------------------------
# the real command
# ---------------------------------------------------------------------------


class CommandTests(_Survey):

    def test_yes_on_a_pipe_exits_0_writes_only_plan_json_and_no_socket(self):
        # CHANGED (2026-09-26, planning agent): the test was
        # test_yes_on_a_pipe_exits_0_writes_nothing_and_opens_no_socket,
        # and it checked that the folder hash did not change. A yes now
        # saves the confirmed dataset, so plan.json is the one file that
        # the yes may write.
        survey = fx.build_survey(self.root, "prepped")
        before = snapshot(survey)
        done = self.subprocess(survey, "yes\n")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("", done.stderr)
        # CHANGED (2026-09-26, no encode): the output ended with the
        # prompt. On a pipe the prompt line now ends after the answer
        # (later-list item 4), so the shell prompt starts on a new line.
        self.assertTrue(done.stdout.endswith(PLAN_ONLY_PROMPT + "\n"),
                        done.stdout[-200:])
        check_only_plan_json(self, before, survey)

    def test_the_pipe_gets_the_plain_form(self):
        survey = fx.build_survey(self.root, "prepped")
        done = self.subprocess(survey, "")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotIn("\x1b", done.stdout)
        body = [line for line in done.stdout.split("\n")[:-1]
                if line and not line.startswith(("--", "Type yes"))]
        self.assertTrue(all(STAMP.match(line) for line in body), body)
        self.assertIn(f" {BOX}\n", done.stdout)

    def test_a_closed_pipe_prints_nothing_ran_and_exits_0(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        done = self.subprocess(survey, "")
        self.assertEqual(0, done.returncode, done.stderr)
        # The prompt line ends, then "Nothing ran." has its own line.
        self.assertRegex(done.stdout, re.escape(PLAN_ONLY_PROMPT)
                         + r"\n\d\d:\d\d:\d\d Nothing ran\.\n$")
        self.assertEqual(before, folder_hash(survey))

    def after_a_first_run(self) -> Path:
        """The prepped survey with Work/harmonization, as after a first run,
        and an invented PDF and an invented DDI .xml in Doc/Technical."""
        survey = fx.build_survey(self.root, "prepped")
        (survey / fx.HARMONIZED / "Work" / "harmonization").mkdir(parents=True)
        technical = survey / fx.MASTER / "Doc" / "Technical"
        technical.mkdir(parents=True)
        fx.write_pdf(technical / "Invented manual.pdf", 2)
        (technical / "Invented codebook.xml").write_text(
            "<codeBook><dataDscr/></codeBook>\n", encoding="utf-8")
        return survey

    def test_a_closed_pipe_writes_no_file_after_a_first_run(self):
        # Added (2026-10-08, doc hash once, round 1). The plan page counts
        # the Doc/Technical files with the walk of the saved document
        # hashes. The walk must not save them here: the plan page writes no
        # file before the yes. The test above has no Doc/Technical file.
        survey = self.after_a_first_run()
        before = folder_hash(survey)
        done = self.subprocess(survey, "")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn(plan_page.TECHNICAL_ROW, done.stdout)
        self.assertRegex(done.stdout, re.escape(PLAN_ONLY_PROMPT)
                         + r"\n\d\d:\d\d:\d\d Nothing ran\.\n$")
        self.assertEqual(before, folder_hash(survey))

    def test_yes_writes_only_plan_json_after_a_first_run(self):
        # Added (2026-10-08, doc hash once, round 1): the other answer on
        # the same survey. The yes writes plan.json and no other file.
        survey = self.after_a_first_run()
        before = snapshot(survey)
        done = self.subprocess(survey, "yes\n")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertIn(plan_page.TECHNICAL_ROW, done.stdout)
        check_only_plan_json(self, before, survey)

    def test_text_then_the_end_of_input_on_a_pipe(self):
        # CHANGED (2026-09-26, planning agent): the plan agent printed
        # one line here, because the guard refused wb_auth. Now the
        # planning agent opens as a child with the fake runner (the
        # agent mode of the guard). It answers the --ask question, meets
        # the end of input at its own prompt and ends. Then the page
        # shows again and meets the end of input.
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        done = self.subprocess(survey, "no\n", **self.agent_env())
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assertEqual(2, done.stdout.count(BOX))
        self.assertTrue(done.stdout.rstrip().endswith(harmonize.PLANNING_ONLY))
        # The prompt line ends after the answer, and a blank line comes
        # before the two lines of prep, as on a terminal.
        self.assertRegex(done.stdout, re.escape(PLAN_ONLY_PROMPT) + r"\n\n"
                         + r"\d\d:\d\d:\d\d " + re.escape(AGENT_LINES[0])
                         + r"\n\d\d:\d\d:\d\d " + re.escape(AGENT_LINES[1])
                         + r"\n")
        self.assertIn("Harmonization planning agent", done.stdout)
        self.assertIn("FAKE REPLY to: no", done.stdout)
        turns = self.asked_turns()
        self.assertEqual(1, len(turns))
        argv = turns[0]["argv"]
        self.assertEqual("plan", argv[argv.index("--stage") + 1])
        self.assertTrue(turns[0]["text"].endswith("The person typed:\nno"))
        self.assertIn("harmonization planning stage",
                      turns[0]["system_text"])
        # CHANGED (2026-09-28, tool tiers): set_assembly_step left the
        # tool list and is on the tool menu of the system text, by the
        # owner's ruling of 2026-09-28. call_tool runs it. Before, the
        # test found set_assembly_step in the tool list.
        # CHANGED (2026-10-02, the ready-items build): set_assembly_step is
        # back in the tool list (tier 1), with the other three assembly
        # tools and the three file verbs. The owner: "Can the harmonization
        # agent (the one in the beginning) be given authority to change the
        # questionnaire or the assembled data when i ask it to do it?" A
        # tool that stays on the menu, explain_duplicates, keeps the menu
        # check.
        self.assertIn("set_assembly_step", turns[0]["tools"])
        self.assertNotIn("\n- set_assembly_step: ", turns[0]["system_text"])
        self.assertNotIn("explain_duplicates", turns[0]["tools"])
        self.assertIn("\n- explain_duplicates: ", turns[0]["system_text"])
        self.assertIn("call_tool", turns[0]["tools"])
        self.assertIn("describe_tool", turns[0]["tools"])
        self.assertIn("read_assembly_plan", turns[0]["tools"])
        self.assertEqual(before, folder_hash(survey))

    def test_a_missing_folder_exits_1(self):
        done = self.subprocess(self.root / "NOPE_2024_LFS", "")
        self.assertEqual(1, done.returncode)
        self.assertIn("does not exist.", done.stdout)
        self.assertIn("Check the path and the quotes. Nothing ran.",
                      done.stdout)

    def test_the_guard_refuses_a_process_start(self):
        """The guard of the real command has teeth: a process start
        fails. In the agent mode it fails too, unless the process is the
        planning agent."""
        for env in ({}, self.agent_env()):
            with self.subTest(agent=bool(env)):
                done = subprocess.run(
                    [sys.executable, "-c", "import os; os.system('exit 0')"],
                    capture_output=True, text=True, env=self.env(**env),
                    timeout=60)
                self.assertNotEqual(0, done.returncode)
                self.assertIn("the test refused a process start: os.system",
                              done.stderr)

    def test_the_status_flag_does_not_exist(self):
        survey = fx.build_survey(self.root, "prepped")
        done = self.subprocess(survey, "", "--status")
        self.assertEqual(2, done.returncode)
        self.assertIn("unrecognized arguments: --status", done.stderr)


@unittest.skipUnless(os.name == "posix", "a pseudo-terminal needs POSIX")
class TerminalTests(_Survey):
    """The real command on a pseudo-terminal."""

    def terminal(self, survey: Path, keys: list[bytes], *extra: str,
                 interrupt: bool = False, chat_interrupt: bool = False,
                 **env: str) -> tuple[int, str]:
        """Run the command; at the n-th prompt, type ``keys[n]``. With
        ``interrupt``, the first prompt gets a SIGINT instead. At each
        prompt of the planning agent ("you> "), type exit, or send a
        SIGINT with ``chat_interrupt``.

        CHANGED (2026-09-26, planning agent): the prompt of the planning
        agent is new, so the helper answers it too."""
        import pty  # noqa: PLC0415

        leader, follower = pty.openpty()
        child = subprocess.Popen(
            [sys.executable, str(COMMAND), str(survey),
             "--gld-schema", str(self.schema), "--plan-only", *extra],
            stdin=follower, stdout=follower, stderr=follower,
            env=self.env(TERM="xterm-256color", **env),
            start_new_session=True)
        os.close(follower)
        out = b""
        sent = 0
        chat = 0
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            ready, _, _ = select.select([leader], [], [], 0.2)
            if ready:
                try:
                    piece = os.read(leader, 65536)
                except OSError:
                    break
                if not piece:
                    break
                out += piece
            if out.count(b"Type yes to ") > sent:
                if interrupt:
                    os.killpg(child.pid, signal.SIGINT)
                elif sent < len(keys):
                    os.write(leader, keys[sent])
                else:
                    # A prompt after the last key: the last answer did
                    # not end the command. Fail now, with no wait.
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=30)
                    os.close(leader)
                    raise AssertionError("the command asked again after "
                                         "the last scripted key")
                sent += 1
            if out.count(b"you> ") > chat:
                if chat_interrupt:
                    os.killpg(child.pid, signal.SIGINT)
                else:
                    os.write(leader, b"exit\r")
                chat += 1
            if child.poll() is not None and not ready:
                break
        code = child.wait(timeout=30)
        os.close(leader)
        return code, out.decode("utf-8", "replace")

    def test_the_terminal_gets_the_styled_page_and_yes_ends_it(self):
        survey = fx.build_survey(self.root, "prepped")
        before = snapshot(survey)
        code, text = self.terminal(survey, [b"yes\r"])
        self.assertEqual(0, code, text)
        self.assertIn("\x1b[33mbillable\x1b[0m", text)
        self.assertIn("\x1b[36m╔", text)
        plain = ANSI.sub("", text).rstrip()
        self.assertTrue(plain.endswith(PLAN_ONLY_PROMPT + "yes"), plain[-200:])
        # CHANGED (2026-09-26, planning agent): the folder hash did not
        # change. A yes now writes plan.json and no other file.
        check_only_plan_json(self, before, survey)

    def test_an_empty_line_then_text_then_yes_on_the_terminal(self):
        survey = fx.build_survey(self.root, "prepped")
        code, text = self.terminal(survey, [b"\r", b"no\r", b"yes\r"],
                                   **self.agent_env())
        self.assertEqual(0, code, text)
        plain = ANSI.sub("", text)
        self.assertEqual(3, plain.count("Type yes to "))
        self.assertEqual(2, plain.count("GLD HARMONIZATION · GEO_2024_LFS"))
        # CHANGED (2026-09-26, planning agent): the plan agent printed
        # one line here, because the guard refused wb_auth. Now the two
        # lines of prep come (the first in yellow), then the planning
        # agent with the fake runner. It answers the question, the
        # helper types exit, and the page shows again.
        self.assertIn("\x1b[33m" + AGENT_LINES[0] + "\x1b[0m", text)
        self.assertIn(AGENT_LINES[1], plain)
        self.assertIn("Harmonization planning agent", plain)
        self.assertIn("FAKE REPLY to: no", plain)
        self.assertLess(plain.index("FAKE REPLY to: no"),
                        plain.rindex("GLD HARMONIZATION · GEO_2024_LFS"))
        self.assertEqual(1, len(self.asked_turns()))

    def test_ctrl_c_in_the_agent_gives_the_page_again(self):
        """The owner's ruling: a Ctrl-C inside the planning agent ends
        the agent, and the page and the prompt show again."""
        survey = fx.build_survey(self.root, "prepped")
        code, text = self.terminal(survey, [b"no\r", b"yes\r"],
                                   chat_interrupt=True, **self.agent_env())
        self.assertEqual(0, code, text)
        plain = ANSI.sub("", text)
        self.assertIn("FAKE REPLY to: no", plain)
        self.assertEqual(2, plain.count("Type yes to "))
        self.assertNotIn("Nothing ran.", plain)
        self.assertNotIn("Traceback", plain)

    def test_ctrl_c_on_the_terminal_exits_130_with_no_traceback(self):
        survey = fx.build_survey(self.root, "prepped")
        code, text = self.terminal(survey, [], interrupt=True)
        self.assertEqual(130, code, text)
        self.assertNotIn("Traceback", text)
        self.assertTrue(ANSI.sub("", text).rstrip().endswith("Nothing ran."))

    def test_a_prompt_after_the_last_key_fails_at_once(self):
        """The limit of the scripted keys has teeth: text that is not yes
        makes the command ask again, and the run fails at once."""
        # CHANGED (2026-09-26, planning agent): the run has the agent
        # mode of the guard, so the typed no opens the planning agent
        # with the fake runner. The helper types exit in it.
        survey = fx.build_survey(self.root, "prepped")
        started = time.monotonic()
        with self.assertRaises(AssertionError) as held:
            self.terminal(survey, [b"no\r"], **self.agent_env())
        self.assertIn("asked again", str(held.exception))
        self.assertLess(time.monotonic() - started, 60)

    def test_plain_on_the_terminal_with_the_flag_and_with_gld_plain(self):
        survey = fx.build_survey(self.root, "prepped")
        for extra, env in (((), {"GLD_PLAIN": "1"}), (("--plain",), {})):
            with self.subTest(extra=extra, env=env):
                code, text = self.terminal(survey, [b"yes\r"], *extra,
                                           **env)
                self.assertEqual(0, code, text)
                self.assertNotIn("\x1b[", text)
                self.assertIn(BOX, text)


# ---------------------------------------------------------------------------
# the input is not a terminal
# ---------------------------------------------------------------------------


class PipeTests(_Survey):
    """Later-list item 4: on a pipe nothing echoes the answer and its
    line end. The prompt line then ends after the answer."""

    def run_piped(self, typed: str) -> tuple[int, str]:
        survey = fx.build_survey(self.root, "prepped")
        stdout = fx.Capture(tty=False)
        with mock.patch.object(sys, "stdin", io.StringIO(typed)), \
                mock.patch.object(sys, "stdout", stdout), fx.no_process():
            code = harmonize.run(survey, gld_schema=self.schema,
                                 plain=True, clock=lambda: fx.CLOCK)
        return code, stdout.getvalue()

    def test_the_prompt_line_ends_after_an_answer(self):
        code, text = self.run_piped("what is this?\nyes\n")
        self.assertEqual(0, code)
        # CHANGED (2026-09-26, planning agent): the agent rule of the
        # plan agent came after the blank line. Now the first of the two
        # lines of prep comes there.
        self.assertIn(PROMPT + "\n\n" + f"{fx.CLOCK} {AGENT_LINES[0]}\n",
                      text)
        self.assertTrue(text.endswith(PROMPT + "\n"), text[-200:])
        self.assertEqual(2, text.count(PROMPT + "\n"))

    def test_the_two_agent_lines_stay_within_99_columns(self):
        # CHANGED (2026-09-26, planning agent): this test replaces
        # test_the_no_team_line_stays_within_99_columns. The NO_TEAM line
        # was a line of the plan agent. The page prints the two lines of
        # prep now, and the chat prints its own lines.
        code, text = self.run_piped("what is this?\nyes\n")
        self.assertEqual(0, code)
        for words in AGENT_LINES:
            line = f"{fx.CLOCK} {words}"
            self.assertIn(line, text.split("\n"))
            self.assertLessEqual(len(line), 99)

    def test_the_end_of_input_still_ends_the_line_once(self):
        code, text = self.run_piped("")
        self.assertEqual(0, code)
        self.assertTrue(text.endswith(f"{PROMPT}\n{fx.CLOCK} Nothing ran.\n"),
                        text[-200:])


# ---------------------------------------------------------------------------
# the guards of the scripted answers
# ---------------------------------------------------------------------------


class GuardTests(_Survey):
    """The guards of later-list item 2 fail a wrong yes, and they let a
    right yes pass (every yes test above)."""

    def test_a_yes_that_starts_a_process_fails(self):
        survey = fx.build_survey(self.root, "prepped")

        def starts(screen, page):
            try:
                os.system("exit 0")
            except Exception:  # noqa: BLE001 - the guard still sees it
                pass
            return 0

        with mock.patch.object(harmonize, "on_yes", starts):
            with self.assertRaises(AssertionError) as held:
                self.lines(survey, "yes")
        self.assertIn("os.system", str(held.exception))

    def test_a_yes_that_does_not_end_the_command_fails(self):
        survey = fx.build_survey(self.root, "prepped")
        answers: list[str] = []

        def always_yes(shown: str) -> str:
            answers.append(shown)
            return "yes"

        def asks_again(screen, page):
            return harmonize.ask_until_answer(screen, page.prompt())

        with mock.patch.object(harmonize, "on_yes", asks_again):
            with self.assertRaises(AssertionError) as held:
                harmonize.run(survey, gld_schema=self.schema,
                              ask=fx.limited(always_yes, 1),
                              say=lambda line: None)
        self.assertIn("asked 2 times", str(held.exception))
        self.assertEqual(1, len(answers))


# ---------------------------------------------------------------------------
# the launchers
# ---------------------------------------------------------------------------


def errorlevel_in_block(text: str) -> list[str]:
    """The lines of a batch file that read %ERRORLEVEL% inside a
    parenthesized block. cmd.exe expands them when it reads the block,
    before the commands of the block run."""
    held: list[str] = []
    depth = 0
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith(")"):
            depth -= 1
        if depth > 0 and "%ERRORLEVEL%" in stripped.upper():
            held.append(stripped)
        if stripped.endswith("("):
            depth += 1
    return held


class LauncherTests(unittest.TestCase):

    def test_the_sh_launcher_calls_this_command(self):
        path = REPO / "bin" / "harmonization"
        text = path.read_text(encoding="utf-8")
        self.assertIn("/Codes/harmonization/harmonize.py", text)
        self.assertIn('"$@"', text)
        if os.name == "posix":
            self.assertTrue(os.access(path, os.X_OK))

    def test_the_bat_launcher_keeps_crlf_and_the_fallback(self):
        data = (REPO / "bin" / "harmonization.bat").read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""),
                         "every line ends in CRLF")
        text = data.decode("ascii")
        self.assertIn(r"..\Codes\harmonization\harmonize.py", text)
        for call in ('start "" /wait /b py -3 "%DOOR%" %*',
                     'start "" /wait /b python3 "%DOOR%" %*',
                     'start "" /wait /b python "%DOOR%" %*'):
            self.assertIn(call, text)
        self.assertLess(text.index("py -3"), text.index("python3 \""))

    def test_the_bat_launcher_returns_the_exit_code_of_the_run(self):
        """Later-list item 1: each exit line reads %ERRORLEVEL% after
        its Python run, outside any parenthesized block."""
        text = (REPO / "bin" / "harmonization.bat").read_text(
            encoding="ascii")
        self.assertEqual([], errorlevel_in_block(text))
        lines = [line.strip() for line in text.splitlines()]
        for call in ('start "" /wait /b py -3 "%DOOR%" %*',
                     'start "" /wait /b python3 "%DOOR%" %*',
                     'start "" /wait /b python "%DOOR%" %*'):
            self.assertEqual("exit /b %ERRORLEVEL%",
                             lines[lines.index(call) + 1], call)
        # The check finds the fault of the launcher of c70cc32.
        old = ('if %ERRORLEVEL%==0 (\r\n    py -3 "%DOOR%" %*\r\n'
               '    exit /b %ERRORLEVEL%\r\n)\r\n')
        self.assertEqual(["exit /b %ERRORLEVEL%"], errorlevel_in_block(old))


if __name__ == "__main__":
    unittest.main()
