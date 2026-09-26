"""Tests for the entry command of milestone 1 (harmonize.py).

The answers of the owner's prompt (2026-09-26): yes exits 0 with
nothing more; an empty line asks again; any other text goes to
plan_agent.respond, and then the page shows again from the disk; the
end of input prints "Nothing ran." and exits 0; Ctrl-C prints "Nothing
ran." and exits 130 with no traceback.

The in-process tests call harmonize.run under a refusing socket. The
subprocess tests start the real command with a sitecustomize that
refuses every socket and every import of a model module, on a pipe and
on a pseudo-terminal. A hash of the survey folder before and after
proves that the command writes nothing there. Every survey, file name
and number in here is invented.

Two guards keep a wrong yes from a silent pass or a hang. A run that
starts a process fails: plan_fixtures.no_process in this process, and
an audit hook in the sitecustomize of the real command. Each scripted
prompt has a limit, so a yes that does not end the command fails at
once. The pseudo-terminal runs fail at a prompt after the last key.
"""
from __future__ import annotations

import hashlib
import io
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
import plan_agent  # noqa: E402
import plan_choices  # noqa: E402
import plan_fixtures as fx  # noqa: E402
import plan_page  # noqa: E402

REPO = HERE.parents[2]
COMMAND = REPO / "Codes" / "harmonization" / "harmonize.py"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\d\d:\d\d:\d\d ")
PROMPT = plan_page.PROMPT.format(name=fx.SURVEY)
BOX = "GLD HARMONIZATION - GEO_2024_LFS - plan"
AGENT_RULE = "-- agent " + "-" * 59
# The line of the plan agent when the guard refuses its modules.
REFUSED_MODULES = plan_agent.CANNOT_LOAD.format(name="ImportError")

_HELD_SOCKET = None

# The sitecustomize of the subprocess tests: no socket, no model module
# and no process start.
_GUARD = textwrap.dedent('''
    import socket
    import sys

    class _NoNetwork(socket.socket):
        def __init__(self, *args, **kwargs):
            raise OSError("the test refused a network socket")

    socket.socket = _NoNetwork

    class _NoModel:
        BLOCKED = {"openai", "model_adapter", "wb_auth"}

        def find_spec(self, name, path=None, target=None):
            if name.split(".")[0] in self.BLOCKED:
                raise ImportError("the test refused the import of " + name)
            return None

    sys.meta_path.insert(0, _NoModel())

    _STARTS = {"subprocess.Popen", "os.system", "os.exec",
               "os.posix_spawn", "os.spawn", "os.fork", "os.forkpty",
               "os.startfile"}

    def _no_process(event, args):
        if event in _STARTS:
            raise RuntimeError("the test refused a process start: " + event)

    sys.addaudithook(_no_process)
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


class _Survey(unittest.TestCase):

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.schema = fx.build_schema(self.root)
        # The plan agent reads the team name. No team name and no
        # settings file here, so a typed answer never builds a gateway
        # client, on any machine.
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
             "--gld-schema", str(self.schema), *extra],
            input=stdin, capture_output=True, text=True, encoding="utf-8",
            env=self.env(**env), timeout=120)


# ---------------------------------------------------------------------------
# the answers
# ---------------------------------------------------------------------------


class AnswerTests(_Survey):

    def test_yes_exits_0_and_prints_nothing_more(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        code, held = self.lines(survey, "yes")
        self.assertEqual(0, code)
        self.assertEqual(PROMPT + "yes", held[-1])
        self.assertEqual(before, folder_hash(survey))

    def test_yes_in_any_case_and_with_spaces_counts(self):
        survey = fx.build_survey(self.root, "prepped")
        code, held = self.lines(survey, " YES ")
        self.assertEqual(0, code)
        self.assertEqual(PROMPT + " YES ", held[-1])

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

    def test_other_text_goes_to_the_agent_and_the_page_shows_again(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        for text in ("no", "y", "what does it cost?"):
            with self.subTest(text=text):
                code, held = self.lines(survey, f" {text} ", "yes")
                self.assertEqual(0, code)
                first = held.index(PROMPT + f" {text} ")
                # CHANGED (2026-09-26, milestone 1): the plan agent is
                # built. Before, the stand-in printed NOT_BUILT. Here no
                # team name is set, so the agent block holds the one
                # NO_TEAM line and no model call goes out.
                self.assertEqual(["", AGENT_RULE,
                                  "flag  " + plan_agent.NO_TEAM],
                                 held[first + 1:first + 4])
                # The page shows again, with the prompt at its end.
                self.assertEqual(2, held.count(BOX))
                self.assertEqual(BOX, held[first + 5])
                self.assertEqual(PROMPT + "yes", held[-1])
        self.assertEqual(before, folder_hash(survey))

    def test_the_agent_gets_the_folder_the_text_and_the_screen(self):
        survey = fx.build_survey(self.root, "prepped")
        seen: list = []
        held = plan_agent.respond
        plan_agent.respond = lambda folder, text, screen: seen.append(
            (folder, text, type(screen).__name__))
        try:
            code, _ = self.lines(survey, "  change the plan  ", None)
        finally:
            plan_agent.respond = held
        self.assertEqual(0, code)
        self.assertEqual([(survey.resolve(), "change the plan", "Screen")],
                         seen)

    def test_the_page_reads_the_disk_again_after_the_agent(self):
        """The agent can change the plan. Here it stands for a change on
        disk, a skipped section in plan.json. The second page shows row
        3 with one section less."""
        # CHANGED (2026-09-26, no encode): the stand-in encoded the
        # questionnaires, and the test checked the encode row. The owner
        # removed that row, so the stand-in skips a section.
        survey = fx.build_survey(self.root, "prepped")
        held = plan_agent.respond

        def skip_mig(folder, text, screen):
            plan_choices.save(folder, plan_choices.Choices(
                skipped_sections=("MIG",)), what="section", item="MIG",
                old="included", new="skipped")
            screen.dim("The agent skipped MIG.")

        plan_agent.respond = skip_mig
        try:
            code, lines = self.lines(survey, "skip MIG", "yes")
        finally:
            plan_agent.respond = held
        self.assertEqual(0, code)
        rows = [line for line in lines if line.startswith("3  ")]
        self.assertEqual(2, len(rows))
        self.assertTrue(rows[0].startswith("3  code 7 sections"))
        self.assertTrue(rows[1].startswith("3  code 6 sections"))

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
                self.assertEqual((0, PROMPT + "yes"), (code, held[-1]))


# ---------------------------------------------------------------------------
# Ctrl-C, a missing folder, the schema
# ---------------------------------------------------------------------------


class StopTests(_Survey):

    def test_ctrl_c_at_the_prompt_exits_130_with_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")

        def ask(shown: str) -> str:
            raise KeyboardInterrupt

        code, held = self.lines(survey, ask=ask)
        self.assertEqual(130, code)
        self.assertEqual("Nothing ran.", held[-1])
        self.assertFalse(any("stopped" in line for line in held))

    def test_ctrl_c_in_the_agent_exits_130_with_nothing_ran(self):
        survey = fx.build_survey(self.root, "prepped")
        held = plan_agent.respond

        def stopped(folder, text, screen):
            raise KeyboardInterrupt

        plan_agent.respond = stopped
        try:
            code, lines = self.lines(survey, "hello")
        finally:
            plan_agent.respond = held
        self.assertEqual(130, code)
        self.assertEqual([PROMPT + "hello", "Nothing ran."], lines[-2:])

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

    def test_yes_on_a_pipe_exits_0_writes_nothing_and_opens_no_socket(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        done = self.subprocess(survey, "yes\n")
        self.assertEqual(0, done.returncode, done.stderr)
        self.assertEqual("", done.stderr)
        # CHANGED (2026-09-26, no encode): the output ended with the
        # prompt. On a pipe the prompt line now ends after the answer
        # (later-list item 4), so the shell prompt starts on a new line.
        self.assertTrue(done.stdout.endswith(PROMPT + "\n"),
                        done.stdout[-200:])
        self.assertEqual(before, folder_hash(survey))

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
        self.assertRegex(done.stdout, re.escape(PROMPT)
                         + r"\n\d\d:\d\d:\d\d Nothing ran\.\n$")
        self.assertEqual(before, folder_hash(survey))

    def test_text_then_the_end_of_input_on_a_pipe(self):
        survey = fx.build_survey(self.root, "prepped")
        done = self.subprocess(survey, "no\n")
        self.assertEqual(0, done.returncode, done.stderr)
        # CHANGED (2026-09-26, milestone 1): the plan agent is built.
        # Before, the stand-in printed NOT_BUILT. The guard of this test
        # refuses the import of wb_auth, so the agent prints its one
        # line and the command goes on without a crash.
        self.assertIn(REFUSED_MODULES, done.stdout)
        self.assertNotIn("Traceback", done.stdout + done.stderr)
        self.assertEqual(2, done.stdout.count(BOX))
        self.assertTrue(done.stdout.rstrip().endswith("Nothing ran."))
        # The prompt line ends after the answer, and a blank line comes
        # before the agent rule, as on a terminal.
        self.assertIn(PROMPT + "\n\n" + AGENT_RULE + "\n", done.stdout)

    def test_a_missing_folder_exits_1(self):
        done = self.subprocess(self.root / "NOPE_2024_LFS", "")
        self.assertEqual(1, done.returncode)
        self.assertIn("does not exist.", done.stdout)
        self.assertIn("Check the path and the quotes. Nothing ran.",
                      done.stdout)

    def test_the_guard_refuses_a_process_start(self):
        """The guard of the real command has teeth: a process start
        fails."""
        done = subprocess.run(
            [sys.executable, "-c", "import os; os.system('exit 0')"],
            capture_output=True, text=True, env=self.env(), timeout=60)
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
                 interrupt: bool = False, **env: str) -> tuple[int, str]:
        """Run the command; at the n-th prompt, type ``keys[n]``. With
        ``interrupt``, the first prompt gets a SIGINT instead."""
        import pty  # noqa: PLC0415

        leader, follower = pty.openpty()
        child = subprocess.Popen(
            [sys.executable, str(COMMAND), str(survey),
             "--gld-schema", str(self.schema), *extra],
            stdin=follower, stdout=follower, stderr=follower,
            env=self.env(TERM="xterm-256color", **env),
            start_new_session=True)
        os.close(follower)
        out = b""
        sent = 0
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
            if child.poll() is not None and not ready:
                break
        code = child.wait(timeout=30)
        os.close(leader)
        return code, out.decode("utf-8", "replace")

    def test_the_terminal_gets_the_styled_page_and_yes_ends_it(self):
        survey = fx.build_survey(self.root, "prepped")
        before = folder_hash(survey)
        code, text = self.terminal(survey, [b"yes\r"])
        self.assertEqual(0, code, text)
        self.assertIn("\x1b[33mbillable\x1b[0m", text)
        self.assertIn("\x1b[36m╔", text)
        plain = ANSI.sub("", text).rstrip()
        self.assertTrue(plain.endswith(PROMPT + "yes"), plain[-200:])
        self.assertEqual(before, folder_hash(survey))

    def test_an_empty_line_then_text_then_yes_on_the_terminal(self):
        survey = fx.build_survey(self.root, "prepped")
        code, text = self.terminal(survey, [b"\r", b"no\r", b"yes\r"])
        self.assertEqual(0, code, text)
        plain = ANSI.sub("", text)
        self.assertEqual(3, plain.count("Type yes to "))
        self.assertEqual(2, plain.count("GLD HARMONIZATION · GEO_2024_LFS"))
        # CHANGED (2026-09-26, milestone 1): the plan agent is built.
        # Before, the stand-in printed NOT_BUILT. The guard refuses the
        # import of wb_auth, so the agent prints its one line.
        self.assertIn(REFUSED_MODULES, plain)

    def test_ctrl_c_on_the_terminal_exits_130_with_no_traceback(self):
        survey = fx.build_survey(self.root, "prepped")
        code, text = self.terminal(survey, [], interrupt=True)
        self.assertEqual(130, code, text)
        self.assertNotIn("Traceback", text)
        self.assertTrue(ANSI.sub("", text).rstrip().endswith("Nothing ran."))

    def test_a_prompt_after_the_last_key_fails_at_once(self):
        """The limit of the scripted keys has teeth: text that is not yes
        makes the command ask again, and the run fails at once."""
        survey = fx.build_survey(self.root, "prepped")
        started = time.monotonic()
        with self.assertRaises(AssertionError) as held:
            self.terminal(survey, [b"no\r"])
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
        self.assertIn(PROMPT + "\n\n" + AGENT_RULE + "\n", text)
        self.assertTrue(text.endswith(PROMPT + "\n"), text[-200:])
        self.assertEqual(2, text.count(PROMPT + "\n"))

    def test_the_no_team_line_stays_within_99_columns(self):
        code, text = self.run_piped("what is this?\nyes\n")
        self.assertEqual(0, code)
        line = f"{fx.CLOCK} flag  {plan_agent.NO_TEAM}"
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
        for call in ('py -3 "%DOOR%" %*', 'python3 "%DOOR%" %*',
                     'python "%DOOR%" %*'):
            self.assertIn(call, text)
        self.assertLess(text.index("py -3"), text.index("python3 \""))

    def test_the_bat_launcher_returns_the_exit_code_of_the_run(self):
        """Later-list item 1: each exit line reads %ERRORLEVEL% after
        its Python run, outside any parenthesized block."""
        text = (REPO / "bin" / "harmonization.bat").read_text(
            encoding="ascii")
        self.assertEqual([], errorlevel_in_block(text))
        lines = [line.strip() for line in text.splitlines()]
        for call in ('py -3 "%DOOR%" %*', 'python3 "%DOOR%" %*',
                     'python "%DOOR%" %*'):
            self.assertEqual("exit /b %ERRORLEVEL%",
                             lines[lines.index(call) + 1], call)
        # The check finds the fault of the launcher of c70cc32.
        old = ('if %ERRORLEVEL%==0 (\r\n    py -3 "%DOOR%" %*\r\n'
               '    exit /b %ERRORLEVEL%\r\n)\r\n')
        self.assertEqual(["exit /b %ERRORLEVEL%"], errorlevel_in_block(old))


if __name__ == "__main__":
    unittest.main()
