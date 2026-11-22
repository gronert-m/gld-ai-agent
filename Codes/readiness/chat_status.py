"""The live status line of a chat turn: what the agent does now.

Added (2026-10-15, reply style, item 6). Owner, 2026-10-15: "in the chat,
can we also make sure that when i ask it to do something, it should update
me whats happening, like sending to gateway, waiting for response,
calculating, or extracting... somethign like that, just so i am aware
what's happening. I think that's already happening for the variable card
agents so we're good there".

The readiness, prep, plan and doc-check chats (readiness_chat._chat) and
wba show one live line while a message of the person runs. It has the look
and the words of the live line of the card agents (run_common._LiveLine):
"waiting for the gateway, request N, m:ss" while a request is in flight,
and one short step while a tool runs, for example "reading data_check.md"
or "running Stata". TOOL_STEPS holds the step of each tool of the chat
menus; an unknown tool shows "running <tool name>". The request number
counts the requests of the message, from 1.

A VT terminal redraws the line in place (progress.LiveBlock), and its clock
ticks each second. Every output of ui.py first takes the line away
(ui.hold_live), so a reply box, a confirmation box and a question never sit
under it. After a typed answer the line of the step comes back. The plain
form (a pipe, GLD_PLAIN, no rich) prints one line for each step and never
redraws. The line never goes to the model, and it holds names only, never
a data value.

No model call, no network call and no file write happens here.
"""
from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable, Mapping

import progress
import theme
import ui

# The words of a request in flight: run_common.WAITING_GATEWAY of the card
# agents. A test keeps the two equal.
WAITING_GATEWAY = "waiting for the gateway"
# The step of a tool that TOOL_STEPS does not know.
UNKNOWN_STEP = "running {tool}"
# The step names a file with "{file}": the last part of the first path
# argument of the call, in this order. With no such argument, "a file".
FILE_ARGUMENTS = ("path", "dataset", "name", "file_a", "paths")
NO_FILE = "a file"

# One short step for each tool of the chat menus: readiness_chat
# (build_tools and plan_tiers), survey_tools, code_change, prep_tools, the
# tool packs and wba.
TOOL_STEPS = {
    # readiness_chat
    "list_problems": "reading the findings",
    "read_report": "reading {file}",
    "read_contract": "reading the GLD contract",
    "describe_tool": "reading the tool menu",
    "run_stata": "running Stata",
    # survey_tools
    "list_files": "listing the files",
    "describe_dataset": "reading the header of {file}",
    "value_shapes": "reading the value shapes of {file}",
    "profile_dataset": "profiling {file}",
    "compare_datasets": "comparing two datasets",
    "read_document": "reading {file}",
    "log_proposal": "writing the proposal to the log",
    "waive": "recording a waiver",
    "revoke_waiver": "removing a waiver",
    "rename_file": "renaming {file}",
    "move_file": "moving {file}",
    "copy_file": "copying {file}",
    "write_readme": "writing the ReadMe",
    "file_hash": "computing the hash of {file}",
    "inspect_file": "inspecting {file}",
    "convert_document": "converting {file}",
    "create_folder": "creating a folder",
    "split_pdf": "splitting {file}",
    "apply_proposed_action": "applying a proposed action",
    "promote_doc": "copying the Doc folder to the harmonized folder",
    "merge_pdfs": "merging the PDFs",
    "read_proposals": "reading the proposals",
    "read_run_log": "reading the run log",
    "variable_profile": "reading the variable profile",
    "apply_label_proposals": "writing the labels",
    "survey_board": "reading the survey board",
    "rerun_check": "running the data check",
    "run_doc_check": "running the doc check",
    "diff_reports": "comparing the reports",
    "assess_readiness": "checking the readiness",
    "tabulate_column": "counting the values of a column",
    "preview_rows": "reading the first rows of {file}",
    "search_document": "searching {file}",
    "read_pipeline_file": "reading {file}",
    "search_pipeline": "searching the pipeline code",
    # code_change
    "start_code_change": "starting a code change",
    "read_code_file": "reading {file}",
    "write_code_file": "writing {file}",
    "replace_code_text": "changing {file}",
    "list_code_changes": "listing the code changes",
    "run_code_tests": "running the tests",
    "propose_code_change": "proposing the code change",
    "merge_code_change": "merging the code change",
    # prep_tools
    "read_classification": "reading the classification",
    "read_assembly_plan": "reading the assembly plan",
    "describe_datasets": "describing {file}",
    "measure_key": "measuring a key",
    "explain_duplicates": "explaining the duplicates",
    "compare_columns": "comparing two columns",
    "measure_link": "measuring a link",
    "set_assembly_step": "changing the assembly plan",
    "set_merge_keep": "changing the merge rule",
    "write_assembly_do": "writing assembly.do",
    "run_assembly_do": "running Stata",
    "read_duplicate_rules": "reading the duplicate rules",
    "set_duplicate_rules": "changing the duplicate rules",
    # the tool packs
    "run_gld_audit": "running the GLD audit",
    "audit_gld_variable_coding": "auditing the variable coding",
    "analyze_gld_classification": "checking the codes",
    "convert_nesstar_to_dta": "converting the Nesstar file",
    "run_calculation": "calculating",
    # Added (2026-11-20): the tool that ends a stalled calculation.
    "stop_calculation": "stopping the calculation",
    # wba
    "list_dir": "listing the folder",
    "read_file": "reading {file}",
    "search_files": "searching the files",
    "open_folder": "opening the folder",
    "open_file": "opening {file}",
    "write_file": "writing {file}",
    "make_dir": "creating a folder",
    "gld_folder_rules": "reading the GLD folder rules",
    "gld_skill": "reading a GLD skill",
    "gld_contract": "reading the GLD contract",
    "run_command": "running a command",
}
# The plan menu tool that runs another tool: its step is the step of that
# tool.
CALL_TOOL = "call_tool"


def _clean(text: Any) -> str:
    """One line with no control character and no end space."""
    return " ".join(ui._printable(str(text)).split())


def _file_of(arguments: Mapping[str, Any]) -> str:
    """The file that a call names: the last part of its first path
    argument, or NO_FILE."""
    for key in FILE_ARGUMENTS:
        value = arguments.get(key)
        if isinstance(value, (list, tuple)):
            value = value[0] if value else None
        if isinstance(value, str) and value.strip():
            name = _clean(Path(value.strip().replace("\\", "/")).name)
            if name:
                return name
    return NO_FILE


def step_words(tool: str, arguments: Any = None) -> str:
    """The step of one tool call, in plain words. Names only: no data
    value of the call goes into it."""
    arguments = arguments if isinstance(arguments, Mapping) else {}
    tool = _clean(tool)
    if tool == CALL_TOOL:
        inner = _clean(arguments.get("name") or "")
        inner_arguments = arguments.get("arguments")
        if inner:
            return step_words(inner, inner_arguments
                              if isinstance(inner_arguments, Mapping) else {})
    words = TOOL_STEPS.get(tool)
    if words is None:
        return UNKNOWN_STEP.format(tool=tool or "a tool")
    if "{file}" in words:
        words = words.replace("{file}", _file_of(arguments))
    return words


class ChatStatus:
    """The live line of one chat. begin() and end() frame each message of
    the person; waiting() is the wait hook of the runner; watch() wraps the
    dispatch of the tools."""

    def __init__(self, stream: Any = None, *, styled: bool | None = None,
                 say: Callable[[str], None] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.stream = stream if stream is not None else sys.stdout
        self._styled = styled
        self._say = say
        self._clock = clock
        self._lock = threading.RLock()
        self.block: Any = None
        self.active = False
        self.words = ""
        self.since = 0.0
        self.started = 0.0
        self.waiting_for: int | None = None
        self.first: int | None = None
        self.printed: str | None = None

    # -- the form ------------------------------------------------------

    @property
    def styled(self) -> bool:
        """True on a VT terminal where ui styles its output."""
        if self._styled is None:
            try:
                self._styled = bool(ui._rich()) and theme.active(self.stream)
            except Exception:  # noqa: BLE001 - a status is only a display
                self._styled = False
        return self._styled

    # -- the frame of a message ----------------------------------------

    def begin(self) -> None:
        """A new message of the person: the clock and the request count
        start again, and ui takes the line away before its output."""
        with self._lock:
            self.active = True
            self.words = ""
            self.started = self.since = self._clock()
            self.waiting_for = None
            self.first = None
            self.printed = None
        ui.set_live(self)

    def end(self) -> None:
        """The end of a message: the line goes, and stays away."""
        self.hold()
        with self._lock:
            self.active = False
            self.words = ""
        ui.set_live(None)

    # -- the events ----------------------------------------------------

    def waiting(self, number: int) -> None:
        """The wait hook: request ``number`` goes to the gateway, or 0
        when its answer or its error came back."""
        number = int(number or 0)
        with self._lock:
            if number <= 0:
                self.waiting_for = None
                return
            if self.first is None:
                self.first = number
            self.waiting_for = number - self.first + 1
            self._step(f"{WAITING_GATEWAY}, request {self.waiting_for}")

    def tool(self, name: str, arguments: Any = None) -> None:
        """A tool call starts."""
        with self._lock:
            self.waiting_for = None
            self._step(step_words(name, arguments))

    def watch(self, dispatch: Callable[[str, dict], Any]) -> Callable:
        """``dispatch`` with the step of each call on the live line. The
        result of the call is the result of ``dispatch``, unchanged, and
        an attribute such as ``new_turn`` stays reachable."""
        status = self

        def watched(name: str, args: dict) -> Any:
            status.tool(name, args)
            return dispatch(name, args)

        for key, value in getattr(dispatch, "__dict__", {}).items():
            setattr(watched, key, value)
        return watched

    def attach(self, runner: Any) -> bool:
        """Give the runner the wait hook. False for a runner with no
        request control; the steps of the tools still show."""
        setter = getattr(runner, "set_wait_hook", None)
        if not callable(setter):
            return False
        try:
            return bool(setter(self.waiting))
        except Exception:  # noqa: BLE001 - a status is only a display
            return False

    # -- the line ------------------------------------------------------

    def _step(self, words: str) -> None:
        if not self.active:
            return
        self.words = words
        self.since = self._clock()
        self._show()

    def hold(self) -> None:
        """Take the line away (ui.hold_live calls it before any output).
        The step stays; resume() or the next step shows it again."""
        with self._lock:
            block, self.block = self.block, None
        if block is not None:
            try:
                block.finish(None)
            except Exception:  # noqa: BLE001 - a status is only a display
                pass

    def resume(self) -> None:
        """Show the line of the current step again, after a typed answer."""
        with self._lock:
            if self.active and self.words and self.styled:
                self._show()

    def action_text(self, clock: bool = True) -> str:
        """The step, with the time of a request in flight."""
        if self.waiting_for is not None and clock:
            return (f"{self.words}, "
                    f"{progress.task_clock(self._clock() - self.since)}")
        return self.words

    def text(self) -> str:
        """The styled line: the glyph, the step and the time of the
        message, as the live line of the card agents shows them."""
        glyph_set = theme.glyph_set(self.stream)
        marks = theme.GLYPH_SETS.get(glyph_set, theme.GLYPH_SETS["plain"])
        glyph = "▸" if glyph_set == "unicode" else marks["live"]
        sep = " " + theme.paint("dim", "·") + " "
        total = progress.task_clock(self._clock() - self.started)
        return ("  " + theme.paint("c", glyph) + " "
                + sep.join([self.action_text(), total]))

    def _show(self) -> None:
        if not self.words:
            return
        if not self.styled:
            line = "  " + self.action_text(clock=False)
            if line != self.printed:
                self.printed = line
                if self._say is not None:
                    self._say(line)
                else:
                    ui.styled(line, "dim")
            return
        if self.block is None:
            block = progress.LiveBlock(1).start(
                self.stream, tick=lambda: [self.text()])
            if not block.vt:
                self._styled = False
                self._show()
                return
            self.block = block
        self.block.update(0, self.text())
