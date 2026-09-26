"""The plan agent: the reply to any answer other than yes at the plan prompt.

The owner decided the prompt on 2026-09-26: "Type yes to start
<survey>, any other responses spawns an agent. " Any typed text other
than yes (and other than an empty line) comes here. He ruled that the
agent answers questions about the page AND changes the plan when he
asks. Only Ctrl-C leaves the page, and after yes nothing runs.

The interface (harmonize.py calls it):

    start_page(survey_dir, gld_schema)       once, when the page opens
    respond(survey_dir, text, screen) -> None   for each typed answer

``start_page`` drops the session of an earlier page. ``respond`` runs
one turn of the one session of this page, so a follow-up question
keeps the context. A new `harmonization` command starts a new session.

The session (PlanSession):

* One model session on the World Bank gateway, through
  readiness_chat.build_runner("company", SYSTEM, TOOLS, dispatch,
  observer=...). The runner sends each reply's id as
  previous_response_id, so a later turn sends only its new items.
* The first turn sends the page facts as compact JSON (``page_facts``),
  then the typed text. A later turn sends the typed text alone. When
  the facts changed since the model last saw them (a change, or a new
  prep output on disk), the turn sends the new facts again. The facts
  hold names, counts, states and paths relative to the survey folder.
  They hold no data row, no data value and no value label.
* Six tools (TOOLS), each with a plain object schema. Five change the
  plan choices through plan_choices.save, and one lists the variables
  of a section from the GLD Schema pages. The code checks every
  argument and refuses an unknown slug, code or path with a plain
  reason. No tool runs a billable step. No tool writes a file other
  than plan.json.

The rules of the lessons of 2026-09-25:

* The stuck stop: 3 refused tool calls in a row, with no accepted call
  between them, end the turn with one plain line. An accepted call
  sets the count back to 0, so a turn that makes progress never stops.
  Three kinds of call count as refused: a call that the code refuses,
  a repeated call, and a call with malformed arguments. The runner
  answers a malformed call by itself and never gives it to dispatch,
  so the request record of the reply counts it. The count follows the
  order of the calls in the reply.
* The repeat guard: the same call a second time in one turn never
  runs again. "The same call" is the same tool on the same target (a
  code in small letters and the code in capitals are one target). The
  guard keeps every call of the turn, also after a saved change, so a
  model that turns one choice on and off stops at the stuck stop. The
  answer quotes the earlier answer only when the plan did not change
  after it.
* A reply that the output limit cut off, or an empty reply, prints one
  plain line. The turn ends there. The model is called again only when
  the owner types again.
* No connection (no WB_TEAM_NAME, a module that does not load, a
  refused sign-in, a gateway error) prints one plain line with the
  action. The prompt shows again, and nothing crashes. The team check
  comes first and costs nothing.
* A lost chain: the gateway can forget the chain of the session. The
  runner then starts a new chain and runs the turn once more. The
  retried message holds the page facts again and the typed text, so
  the model answers with the page in front of it.
* A damaged plan.json: the turn prints nothing and makes no model
  call. The page then stops with the one sentence that names the file.
* The token line shows the numbers of the runner's own request
  records (the gateway's usage). Without usage numbers it shows none.
  The runner also adds the token counts of each request to the usage
  ledger in the home folder (usage_ledger.py), as every model call of
  the readiness tooling does. The ledger holds numbers only.
* A green line shows only a change that plan.json holds when the turn
  ends: the session reads the file back. No model text and no data
  value goes into a file.

The screen: while the model works, one live line "The agent is
working..." (plain form: one line that stays). Then the agent block: a
cyan rule, the reply, a dim token line, and one green line for each
saved change. Then harmonize.py shows the page again from the disk.

A Ctrl-C (KeyboardInterrupt) passes through: the session clears the
live line and prints the green lines of the changes that it saved,
then harmonize.py prints "Nothing ran." and exits 130.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import sys
import textwrap
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import plan_choices  # noqa: E402
import plan_page  # noqa: E402

# ---------------------------------------------------------------------------
# what the model sees
# ---------------------------------------------------------------------------

SYSTEM = """\
You are the plan agent of the GLD harmonization command. The person at \
the keyboard sees the plan page of one survey. The page asks them to type \
yes to start the run. Nothing runs until they type yes. You cannot start \
the run or any step of it.

The first message holds the page facts as JSON. Paths in the facts are \
relative to the survey folder. You never see data rows, data values or \
value labels. Do not ask for them.

You do two things:
1. Answer questions about the page and the plan. Use the facts and the \
tool list_section_variables.
2. Change the plan, but only when the person asks for a change. The tools \
can include or skip a questionnaire for encoding, include or skip a GLD \
section in parts 3 and 4, turn the WDI and ILOSTAT benchmark fetch on or \
off, choose another assembled dataset (a .dta file inside the survey \
folder), or go back to the assembled dataset of prep. You cannot change \
anything else. If the person asks for another change, say so.

A tool answer that starts with "done" saved the change. An answer that \
starts with "refused", "no change" or "repeat" changed nothing. Report \
only the changes that a tool saved. Do not make a refused call again.

Answer in Simplified Technical English: short sentences, the active \
voice, and a few sentences only. Do not use em-dashes."""


def _object(properties: dict[str, dict], required: list[str]) -> dict:
    """A plain object schema that the Responses API accepts for a
    function: "type": "object" at the root, the properties, the
    required names and no other property."""
    return {"type": "object", "properties": properties,
            "required": required, "additionalProperties": False}


_SLUG = {"type": "string",
         "description": "the questionnaire slug from the page facts, for "
                        "example lfs-main-questionnaire"}
_CODE = {"type": "string",
         "description": "the GLD section code from the page facts, for "
                        "example LAB"}

TOOLS: list[dict[str, Any]] = [
    {"name": "set_questionnaire",
     "description": "Include or skip one questionnaire for encoding. Use "
                    "it only when the person asks for this change.",
     "input_schema": _object({
         "slug": _SLUG,
         "include": {"type": "boolean",
                     "description": "true: the run encodes it; false: "
                                    "the run skips it"}},
         ["slug", "include"])},
    {"name": "set_section",
     "description": "Include or skip one GLD section in parts 3 and 4 "
                    "(find the sources, code the section). Use it only "
                    "when the person asks for this change.",
     "input_schema": _object({
         "code": _CODE,
         "include": {"type": "boolean",
                     "description": "true: the run codes the section; "
                                    "false: the run skips it"}},
         ["code", "include"])},
    {"name": "set_benchmarks",
     "description": "Turn the WDI and ILOSTAT benchmark fetch on or off. "
                    "Use it only when the person asks for this change.",
     "input_schema": _object({
         "fetch": {"type": "boolean",
                   "description": "true: the run fetches the benchmark "
                                  "rates; false: it does not"}},
         ["fetch"])},
    {"name": "set_dataset",
     "description": "Use another assembled dataset: an existing .dta file "
                    "inside the survey folder. The code reads only its "
                    "header. Use it only when the person asks for this "
                    "change.",
     "input_schema": _object({
         "path": {"type": "string",
                  "description": "a path relative to the survey folder, "
                                 "or a .dta file name that only one file "
                                 "in the survey folder has"}},
         ["path"])},
    {"name": "reset_dataset",
     "description": "Go back to the assembled dataset of prep. Use it "
                    "only when the person asks for this change.",
     "input_schema": _object({}, [])},
    {"name": "list_section_variables",
     "description": "List the GLD variables of one section, with a "
                    "one-line definition of each, from the GLD Schema "
                    "pages.",
     "input_schema": _object({"code": _CODE}, ["code"])},
]

TOOL_NAMES = tuple(tool["name"] for tool in TOOLS)

# ---------------------------------------------------------------------------
# the words of the screen
# ---------------------------------------------------------------------------

AGENT_RULE = "agent"
WORKING = "The agent is working..."
NO_TEAM = ("Set WB_TEAM_NAME (Codes/readiness/SETUP.md), then type again. "
           "No model call went out.")
CANNOT_LOAD = ("The agent cannot load its modules ({name}). Update the "
               "repository, then type again.")
SIGN_IN = ("The bank sign-in failed. Check the network, then type again. "
           "No model call went out.")
ADDRESS = ("The code refused MAIFACTORY_BASE_URL. Fix it and type again. "
           "No model call went out.")
NO_PACKAGE = ("The {package} package is missing. Install it, then type "
              "again. No model call went out.")
GATEWAY_ERROR = ("The gateway failed ({name}). Check the connection, then "
                 "type again.")
CUT_OFF = "The output limit cut off the reply. Type a shorter question."
EMPTY = "The gateway gave an empty reply. Type your answer again."
STUCK = ("The agent stopped after 3 refused tool calls in a row. Type "
         "again in other words.")
PAUSED = ("The agent paused after {rounds} tool rounds. Type continue to "
          "let it go on.")
TOKENS = "this reply: "
REPEAT = ("repeat: you made this same call before in this turn, and the "
          "plan did not change since. It did not run again. The earlier "
          "answer was: ")
REPEAT_AFTER_CHANGE = ("repeat: this call already ran in this turn and did "
                       "not run again. The plan changed after it. Do not "
                       "make it again.")

# The stuck stop: this many refused calls in a row end the turn.
STUCK_AFTER = 3

# At most this many .dta paths go into one refusal of set_dataset.
_DTA_LIST = 20

# The words of the runner that this module replaces with its own line.
_EMPTY_RUNNER_TEXT = "(the gateway returned an empty reply)"
_PAUSED_RUNNER_TEXT = re.compile(r"\(paused after (\d+) tool rounds")

# The control characters of a model text: a reply prints no escape
# sequence of its own.
_ESCAPE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-_]")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

# The width of a reply line, in columns. With the 2-column indent of
# the styled form, or the 9-column clock time of the plain form, a
# line stays within 99 columns.
_REPLY_WIDTH = 88


def change_line(entry: dict) -> str:
    """The green line of one saved change (one history entry)."""
    what, item, new = entry["what"], entry["item"], entry["new"]
    if what == "questionnaire":
        verb = "skips" if new == plan_choices.SKIPPED else "includes"
        return f"the run {verb} the questionnaire {item} (you asked)"
    if what == "section":
        verb = "skips" if new == plan_choices.SKIPPED else "includes"
        name = plan_page.section_name(item)
        named = f"{item} ({name})" if name != item else item
        return f"the run {verb} the section {named} (you asked)"
    if what == "benchmark_fetch":
        return f"the benchmark fetch is {new} (you asked)"
    if new == plan_choices.PREP:
        return "the run uses the assembled dataset of prep again (you asked)"
    return f"the run uses the dataset {new} (you asked)"


def clean_text(text: Any) -> str:
    """A model text without escape sequences and control characters."""
    held = _ESCAPE.sub("", str(text or ""))
    held = held.replace("\r\n", "\n").replace("\t", "    ")
    return _CONTROL.sub("", held)


# ---------------------------------------------------------------------------
# the page facts: the opening of the session
# ---------------------------------------------------------------------------


def _relative(path: Path | str | None, survey: Path) -> str | None:
    if path is None:
        return None
    try:
        return Path(path).resolve().relative_to(survey).as_posix()
    except ValueError:
        return str(path)


def page_facts(survey: Path, gld_schema: Path) -> dict[str, Any]:
    """The facts of the plan page as a small dict, from the same readers
    as the page. It holds names, counts, states and paths only. A
    damaged plan.json raises plan_choices.PlanFileError."""
    survey = Path(survey).resolve()
    tasks = plan_page.PlanTasks(survey, gld_schema)
    questionnaires = []
    for q in tasks.all_questionnaires():
        if q.encoded:
            encode = "done"
        elif q.partial:
            encode = f"part done, {len(q.unread_pages)} pages left"
        else:
            encode = "not started"
        questionnaires.append({
            "slug": tasks.questionnaire_key(q), "file": q.name,
            "pages": q.pages, "encode": encode,
            "run": "skipped" if q.skipped else "included"})
    pending = [q for q in tasks.questionnaires() if not q.encoded]
    encode_work = None
    pages = [len(q.unread_pages) if q.partial else q.pages for q in pending]
    if pending and all(pages):
        calls = sum(q.calls - q.calls_done for q in pending)
        encode_work = {
            "questionnaires": len(pending), "pages": sum(pages),
            "model_calls": calls,
            "tokens_estimate": (calls * plan_page._CALL_TOKENS
                                + sum(pages) * plan_page._PAGE_TOKENS)}
    skipped = {section.code for section in tasks.skipped_sections()}
    sections = [{"code": section.code, "name": section.name,
                 "variables": len(section.targets),
                 "run": "skipped" if section.code in skipped
                 else "included"} for section in tasks.all_sections]
    country, year = plan_page.country_year(tasks.work, survey.name)
    held = plan_page.dataset_facts(survey, tasks.choices)
    master = next((name for word, name, _ in held["steps"]
                   if word == "master"), None)
    dataset = {
        "state": held["state"], "path": _relative(held["path"], survey),
        "rows": held["rows"], "columns": held["columns"],
        "level": held["level"] or None, "master": master,
        "steps": [{"operation": word, "dataset": name, "detail": detail}
                  for word, name, detail in held["steps"]
                  if word != "master"],
        "left_out": [{"dataset": name, "status": status}
                     for name, status in held["left_out"]],
        "assembled_on": held["day"], "chosen_by": held["chosen_by"],
        "assembled_by_prep": held["state"] == "assembled"}
    return {
        "survey": survey.name,
        "prep": "done" if tasks.prep_done else "not done",
        "questionnaire_list": ("doc-review" if tasks.filed_by_doc_review
                               else "Doc/Questionnaires"),
        "questionnaires": questionnaires,
        "encode_work": encode_work,
        "sections": sections,
        "benchmarks": {"fetch": "on" if tasks.benchmark_fetch else "off",
                       "rates_saved": tasks.benchmarks_fetched,
                       "country": country, "year": year},
        "dataset": dataset,
        "tasks": {"total": tasks.total(), "done": tasks.done()},
        "choices": {**tasks.choices.as_json(),
                    "saved_changes": len(tasks.choices.history)},
    }


def facts_text(facts: dict[str, Any]) -> str:
    """The compact JSON of the facts, as the model gets it."""
    return json.dumps(facts, separators=(",", ":"), ensure_ascii=False)


def opening(facts: dict[str, Any], text: str, *, again: bool = False) -> str:
    """The user message that carries the facts and the typed text."""
    head = ("The page facts changed. The new page facts" if again
            else "The page facts")
    return (f"{head} (JSON, paths relative to the survey folder):\n"
            f"{facts_text(facts)}\n\nThe person typed:\n{text}")


# ---------------------------------------------------------------------------
# the schema pages
# ---------------------------------------------------------------------------

_FIELD = re.compile(r"^(variable_name|canonical_label):\s*(.*?)\s*$")


def variable_definitions(gld_schema: Path, code: str) -> list[tuple[str,
                                                                    str]]:
    """(variable name, one-line definition) for each VAR page of one
    section. The definition is the canonical label of the page."""
    held: list[tuple[str, str]] = []
    for path in sorted((Path(gld_schema) / code).glob("VAR-*.md")):
        name = path.stem[len("VAR-"):]
        label = ""
        try:
            with open(path, encoding="utf-8") as handle:
                for number, line in enumerate(handle):
                    if number > 80:
                        break
                    match = _FIELD.match(line)
                    if not match:
                        continue
                    value = match.group(2).strip().strip("\"'").strip()
                    if match.group(1) == "variable_name" and value:
                        name = value
                    elif match.group(1) == "canonical_label":
                        label = " ".join(value.split())[:120]
        except (OSError, UnicodeDecodeError):
            pass
        held.append((name, label))
    return held


# ---------------------------------------------------------------------------
# the screen pieces
# ---------------------------------------------------------------------------


class LiveLine:
    """The live line "The agent is working..." while the model works.

    Styled: one dim line without a line end, cleared in place when the
    reply comes. Plain: one line that stays, with no redraw.
    """

    def __init__(self, screen: Any) -> None:
        self.screen = screen
        self.live = bool(getattr(screen, "styled", False))
        self.shown = False
        self.started = False

    def _write(self, text: str) -> None:
        stream = self.screen.stream
        try:
            stream.write(text)
            stream.flush()
        except (OSError, ValueError):
            pass

    def start(self) -> None:
        if self.started:
            return
        self.started = True
        if self.live:
            self._write("  " + self.screen.c("dim", WORKING))
            self.shown = True
        else:
            self.screen.dim(WORKING)

    def stop(self) -> None:
        if self.live and self.shown:
            self._write("\r\x1b[K")
            self.shown = False


def _auth_line(exc: Exception) -> str:
    """The one line for a failed connection set-up (wb_auth)."""
    said = str(exc)
    if type(exc).__name__ == "GatewayAddressError":
        return ADDRESS
    if "itsai package" in said:
        return NO_PACKAGE.format(package="itsai")
    if "openai package" in said:
        return NO_PACKAGE.format(package="openai")
    if "WB_TEAM_NAME" in said:
        return NO_TEAM
    return SIGN_IN


def _default_build(system: str, tools: list, dispatch: Callable,
                   observer: Callable) -> Any:
    """The real runner: the World Bank gateway through readiness_chat."""
    import readiness_chat  # noqa: PLC0415

    return readiness_chat.build_runner("company", system, tools, dispatch,
                                       observer=observer)


# ---------------------------------------------------------------------------
# the session
# ---------------------------------------------------------------------------


class PlanSession:
    """One model session of one plan page (see the module docstring).

    ``build(system, tools, dispatch, observer)`` returns the runner; the
    default is readiness_chat.build_runner on the gateway. The session
    builds it at the first turn that passes the team check, and keeps
    it for the later turns.
    """

    def __init__(self, survey: Path | str, gld_schema: Path | str, *,
                 build: Callable | None = None) -> None:
        self.survey = Path(survey).resolve()
        self.schema = Path(gld_schema)
        self._build = build or _default_build
        self.runner: Any = None
        # The facts text that the model saw last. None: send the facts.
        self.sent_facts: str | None = None
        self.records: list[dict] = []
        self.refused_in_row = 0
        self.stop_reason: str | None = None
        # The repeat guard: the answer of each call of this turn and the
        # number of saved changes after it ran.
        self._answers: dict[str, tuple[str, int]] = {}
        self._changes = 0
        # The stuck count: the count when the reply started, and the
        # result (accepted or not) of each call that this reply gave
        # to dispatch, in order.
        self._row_at_reply = 0
        self._results: list[bool] = []
        self._saved: list[dict] = []

    # -- the connection ------------------------------------------------

    def connect(self, on_build: Callable[[], None] | None = None
                ) -> str | None:
        """Build the runner once. None when it is ready, or the one line
        that says why no model call can go out. ``on_build`` runs after
        the team check and before the sign-in, which can take a moment
        (the live line starts there)."""
        if self.runner is not None:
            return None
        try:
            import wb_auth  # noqa: PLC0415
        except Exception as exc:  # noqa: BLE001 - one line, no crash
            return CANNOT_LOAD.format(name=type(exc).__name__)
        try:
            if not wb_auth.team_name():
                return NO_TEAM
        except Exception as exc:  # noqa: BLE001 - one line, no crash
            return CANNOT_LOAD.format(name=type(exc).__name__)
        if on_build is not None:
            on_build()
        try:
            runner = self._build(SYSTEM, TOOLS, self.dispatch, self.observe)
        except ImportError as exc:
            return CANNOT_LOAD.format(name=type(exc).__name__)
        except wb_auth.CompanyAuthError as exc:
            return _auth_line(exc)
        except Exception as exc:  # noqa: BLE001 - one line, no crash
            return GATEWAY_ERROR.format(name=type(exc).__name__)
        # The stuck stop and the cut-off stop end the turn through the
        # runner's own stop hook: no further request goes out.
        configure = getattr(runner, "configure_limits", None)
        if configure is not None:
            try:
                configure(should_stop=lambda: self.stop_reason is not None)
            except (TypeError, ValueError):
                pass
        self.runner = runner
        return None

    # -- the request observer ------------------------------------------

    def observe(self, record: dict) -> None:
        """One value-free record per model request (readiness_chat).

        The record lists one outcome per call of the reply, in order.
        The stuck count is counted again here in that order: a call
        that dispatch ran gives its own result, and a malformed call
        counts as refused. The runner answers a malformed call by
        itself, so dispatch never sees it. A cut-off or skipped call
        did not run and does not count. The runner asks should_stop
        before the next request, so the turn ends at the third
        refused call in a row."""
        self.records.append(dict(record))
        if record.get("status") == "incomplete" and self.stop_reason is None:
            self.stop_reason = "cut"
        results, self._results = self._results, []
        row = self._row_at_reply
        for outcome in record.get("outcomes") or []:
            if outcome == "dispatched":
                # dispatch adds one result for each call, also when it
                # raises. A missing result counts as refused.
                accepted = results.pop(0) if results else False
            elif outcome == "malformed":
                accepted = False
            else:
                continue
            row = 0 if accepted else row + 1
            if row >= STUCK_AFTER and self.stop_reason is None:
                self.stop_reason = "stuck"
        self.refused_in_row = self._row_at_reply = row

    # -- the tools -----------------------------------------------------

    def dispatch(self, name: str, args: Any) -> str:
        """Run one tool call and count it for the stuck stop. A call
        that this turn made before does not run again (the repeat
        guard) and counts as refused."""
        accepted = False
        try:
            key = self._call_key(str(name), args)
            held = self._answers.get(key)
            if held is not None:
                text, changes = held
                if changes == self._changes:
                    return REPEAT + text
                return REPEAT_AFTER_CHANGE
            accepted, text, changed = self._run(str(name), args)
            if changed:
                self._changes += 1
            self._answers[key] = (text, self._changes)
            return text
        finally:
            self._results.append(accepted)
            self._count(accepted)

    def _count(self, accepted: bool) -> None:
        """The count of this reply so far. It stops the calls that come
        later in the same reply. observe counts the reply again in the
        order of its calls, with the malformed calls."""
        if accepted:
            self.refused_in_row = 0
            return
        self.refused_in_row += 1
        if self.refused_in_row >= STUCK_AFTER and self.stop_reason is None:
            self.stop_reason = "stuck"

    def _call_key(self, name: str, args: Any) -> str:
        """The key of the repeat guard: the tool and the target that the
        arguments name. Two spellings of one target (a code in small
        letters, a file name for a questionnaire slug) give one key.
        Arguments that name no known target keep their own text."""
        raw = json.dumps([name, args], sort_keys=True, default=str)
        tool = next((t for t in TOOLS if t["name"] == name), None)
        if tool is None or _argument_problem(tool["input_schema"], args):
            return raw
        try:
            if name in ("set_section", "list_section_variables"):
                target = self._section_code(args["code"])
            elif name == "set_questionnaire":
                target = self._questionnaire_target(args["slug"])[0]
            elif name == "set_dataset":
                found = self._dataset_target(args["path"])[0]
                target = (None if found is None else
                          found.relative_to(self.survey).as_posix())
            else:
                target = ""
        except Exception:  # noqa: BLE001 - the raw text is the key
            return raw
        if target is None:
            return raw
        rest = {key: value for key, value in args.items()
                if key not in ("code", "slug", "path")}
        return json.dumps([name, target, rest], sort_keys=True)

    def _run(self, name: str, args: Any) -> tuple[bool, str, bool]:
        """(accepted, answer, changed) of one call."""
        tool = next((t for t in TOOLS if t["name"] == name), None)
        if tool is None:
            return _refused(f"there is no tool {name[:64]!r}; the tools "
                            f"are {', '.join(TOOL_NAMES)}")
        problem = _argument_problem(tool["input_schema"], args)
        if problem:
            return _refused(problem)
        try:
            handler = getattr(self, "_tool_" + name)
            return handler(**args)
        except plan_choices.PlanFileError as exc:
            return _refused(exc.sentence().rstrip("."))
        except Exception as exc:  # noqa: BLE001 - counts as refused
            # A failed write (a locked folder, a full disk) replaces no
            # file: plan_choices.save writes a temporary file first.
            return _refused(f"the tool failed ({type(exc).__name__})")

    def _read(self) -> plan_choices.Choices:
        return plan_choices.read(self.survey)

    def _save(self, choices: plan_choices.Choices, **entry: str
              ) -> plan_choices.Choices:
        saved = plan_choices.save(self.survey, choices, **entry)
        if saved.history:
            self._saved.append(dict(saved.history[-1]))
        return saved

    def _questionnaires(self) -> list[tuple[str, str]]:
        """(key, file name) of every questionnaire found. The keys come
        from plan_choices.questionnaire_keys, as on the page."""
        import progress  # noqa: PLC0415

        documents, _ = progress.questionnaire_documents(self.survey)
        keys = plan_choices.questionnaire_keys(self.survey, documents)
        return [(key, path.name) for key, path in zip(keys, documents)]

    def _questionnaire_target(self, text: str) -> tuple[str | None, str]:
        """(the key, "") of the questionnaire that the text names, or
        (None, the reason of the refusal). The text can be the key, the
        file name, or a slug that only one file has."""
        known = self._questionnaires()
        wanted = str(text).strip()
        for key, name in known:
            if wanted == key or wanted.casefold() == name.casefold():
                return key, ""
        base = plan_choices.slug(wanted)
        keys = [key for key, _ in known]
        if base and base in keys:
            return base, ""
        same = [(key, name) for key, name in known
                if base and plan_choices.slug(name) == base]
        if len(same) > 1:
            listed = ", ".join(f"{key} ({name})" for key, name in same)
            return None, (f"the slug {base!r} names {len(same)} "
                          f"questionnaires: {listed}; give one of these "
                          "slugs")
        listed = ", ".join(sorted(set(keys))) if keys else "none"
        return None, (f"no questionnaire has the slug {str(text)[:80]!r}; "
                      f"the slugs are: {listed}")

    def _section_code(self, text: str) -> str | None:
        """The schema code for a code or a section name, or None."""
        wanted = str(text).strip()
        codes = plan_page.section_codes(self.schema)
        for code in codes:
            if code.casefold() == wanted.casefold():
                return code
        for code in codes:
            if plan_page.section_name(code).casefold() == wanted.casefold():
                return code
        return None

    def _tool_set_questionnaire(self, slug: str, include: bool
                                ) -> tuple[bool, str, bool]:
        wanted, reason = self._questionnaire_target(slug)
        if wanted is None:
            return _refused(reason)
        choices = self._read()
        skipped = set(choices.skipped_questionnaires)
        verb = "includes" if include else "skips"
        if (wanted not in skipped) == include:
            return (True, f"no change: the run already {verb} the "
                          f"questionnaire {wanted}.", False)
        after = (skipped - {wanted}) if include else (skipped | {wanted})
        old, new = ((plan_choices.SKIPPED, plan_choices.INCLUDED) if include
                    else (plan_choices.INCLUDED, plan_choices.SKIPPED))
        saved = self._save(replace(choices, skipped_questionnaires=tuple(
            sorted(after))), what="questionnaire", item=wanted, old=old,
            new=new)
        if (wanted not in saved.skipped_questionnaires) != include:
            return _refused("plan.json did not keep the change")
        return (True, f"done: the run now {verb} the questionnaire "
                      f"{wanted}. plan.json saved it.", True)

    def _tool_set_section(self, code: str, include: bool
                          ) -> tuple[bool, str, bool]:
        held = self._section_code(code)
        if held is None:
            codes = ", ".join(plan_page.section_codes(self.schema))
            return _refused(f"no GLD section has the code {code[:40]!r}; "
                            f"the codes are: {codes}")
        choices = self._read()
        skipped = set(choices.skipped_sections)
        verb = "includes" if include else "skips"
        if (held not in skipped) == include:
            return (True, f"no change: the run already {verb} the section "
                          f"{held}.", False)
        after = (skipped - {held}) if include else (skipped | {held})
        old, new = ((plan_choices.SKIPPED, plan_choices.INCLUDED) if include
                    else (plan_choices.INCLUDED, plan_choices.SKIPPED))
        saved = self._save(replace(choices, skipped_sections=tuple(
            sorted(after))), what="section", item=held, old=old, new=new)
        if (held not in saved.skipped_sections) != include:
            return _refused("plan.json did not keep the change")
        return (True, f"done: the run now {verb} the section {held} "
                      f"({plan_page.section_name(held)}). plan.json saved "
                      "it.", True)

    def _tool_set_benchmarks(self, fetch: bool) -> tuple[bool, str, bool]:
        choices = self._read()
        word = plan_choices.ON if fetch else plan_choices.OFF
        if choices.benchmark_fetch == fetch:
            return (True, f"no change: the benchmark fetch is already "
                          f"{word}.", False)
        saved = self._save(replace(choices, benchmark_fetch=fetch),
                           what="benchmark_fetch", item="",
                           old=plan_choices.OFF if fetch else plan_choices.ON,
                           new=word)
        if saved.benchmark_fetch != fetch:
            return _refused("plan.json did not keep the change")
        return (True, f"done: the benchmark fetch is now {word}. plan.json "
                      "saved it.", True)

    def _dta_files(self) -> list[Path]:
        """Every .dta file inside the survey folder, hidden folders
        left out, sorted."""
        held: list[Path] = []
        for root, folders, files in os.walk(self.survey):
            folders[:] = sorted(f for f in folders if not f.startswith("."))
            for name in sorted(files):
                if name.lower().endswith(".dta") and not name.startswith("."):
                    held.append(Path(root) / name)
        return held

    def _dta_list(self, files: list[Path]) -> str:
        shown = [_relative(path, self.survey) or "" for path in
                 files[:_DTA_LIST]]
        more = len(files) - len(shown)
        text = ", ".join(shown) if shown else "none"
        return text + (f" and {more} more" if more > 0 else "")

    def _dataset_target(self, path: str) -> tuple[Path | None, str]:
        """(the resolved file, "") of the .dta file inside the survey
        folder that the path names, or (None, the reason of the
        refusal)."""
        text = path.strip()
        if not text:
            return None, "the path is empty"
        if os.name != "nt":
            text = text.replace("\\", "/")
        candidate = Path(text)
        if candidate.suffix.lower() != ".dta":
            return None, f"{text[:200]!r} is not a .dta file"
        if not candidate.is_absolute():
            candidate = self.survey / candidate
        if not candidate.is_file() and "/" not in text:
            named = [held for held in self._dta_files()
                     if held.name.casefold() == Path(text).name.casefold()]
            if len(named) > 1:
                return None, (f"{len(named)} .dta files have the name "
                              f"{text[:120]!r}: {self._dta_list(named)}; "
                              "give the path")
            if named:
                candidate = named[0]
        if not candidate.is_file():
            return None, (f"no .dta file is at {text[:200]!r}; the .dta "
                          "files in the survey folder are: "
                          + self._dta_list(self._dta_files()))
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.survey)
        except ValueError:
            return None, "the file is outside the survey folder"
        return resolved, ""

    def _tool_set_dataset(self, path: str) -> tuple[bool, str, bool]:
        resolved, reason = self._dataset_target(path)
        if resolved is None:
            return _refused(reason)
        relative = resolved.relative_to(self.survey).as_posix()
        rows, columns = plan_page._dta_shape(resolved)
        if rows is None and columns is None:
            return _refused(f"the code cannot read the row and column "
                            f"counts of {relative}")
        choices = self._read()
        if choices.dataset == relative:
            return (True, f"no change: the run already uses {relative}.",
                    False)
        saved = self._save(replace(choices, dataset=relative),
                           what="dataset", item="",
                           old=choices.dataset or plan_choices.PREP,
                           new=relative)
        if saved.dataset != relative:
            return _refused("plan.json did not keep the change")
        facts = plan_page.dataset_facts(self.survey, saved)
        shape = ", ".join(part for part in (
            f"{rows:,} rows" if rows is not None else "",
            f"{columns:,} columns" if columns is not None else "") if part)
        who = ("It is the assembled dataset of prep."
               if facts["state"] == "assembled"
               else "Prep did not assemble it.")
        return (True, f"done: the run now uses {relative} ({shape}). {who} "
                      "plan.json saved it.", True)

    def _tool_reset_dataset(self) -> tuple[bool, str, bool]:
        choices = self._read()
        if choices.dataset is None:
            return (True, "no change: the run already uses the assembled "
                          "dataset of prep.", False)
        saved = self._save(replace(choices, dataset=None), what="dataset",
                           item="", old=choices.dataset,
                           new=plan_choices.PREP)
        if saved.dataset is not None:
            return _refused("plan.json did not keep the change")
        return (True, "done: the run now uses the assembled dataset of "
                      "prep. plan.json saved it.", True)

    def _tool_list_section_variables(self, code: str
                                     ) -> tuple[bool, str, bool]:
        held = self._section_code(code)
        if held is None:
            codes = ", ".join(plan_page.section_codes(self.schema))
            return _refused(f"no GLD section has the code {code[:40]!r}; "
                            f"the codes are: {codes}")
        rows = variable_definitions(self.schema, held)
        lines = [f"{held} ({plan_page.section_name(held)}): "
                 f"{len(rows)} variables."]
        lines += [f"{name}: {label}" if label else name
                  for name, label in rows]
        return True, "\n".join(lines), False

    # -- one turn ------------------------------------------------------

    def begin_turn(self) -> None:
        """Clear the state of one turn: the request records, the stuck
        count, the stop, the earlier answers and the saved changes."""
        self.records = []
        self.refused_in_row = 0
        self.stop_reason = None
        self._answers = {}
        self._changes = 0
        self._row_at_reply = 0
        self._results = []
        self._saved = []

    def message(self, text: str) -> tuple[str, str]:
        """The user message of this turn and the facts text in it: the
        facts when the model has not seen them as they are now, then
        the typed text. The caller records the facts text as sent only
        when the turn goes to the runner."""
        facts = page_facts(self.survey, self.schema)
        shown = facts_text(facts)
        if shown == self.sent_facts:
            return text, shown
        return (opening(facts, text, again=self.sent_facts is not None),
                shown)

    def show_saved(self, screen: Any) -> None:
        """One green line for each change of this turn that plan.json
        holds now."""
        if not self._saved:
            return
        try:
            history = plan_choices.read(self.survey).history
        except plan_choices.PlanFileError:
            return
        for entry in self._saved:
            if entry in history:
                screen.mark("done", change_line(entry), whole=True)

    def show_tokens(self, screen: Any) -> None:
        """The dim token line from the request records. No record with a
        number: no line."""
        parts: list[str] = []
        for field, noun in (("input_tokens", "input tokens"),
                            ("output_tokens", "output tokens")):
            numbers = [record[field] for record in self.records
                       if isinstance(record.get(field), int)]
            if numbers:
                parts.append(f"{sum(numbers):,} {noun}")
        if parts:
            glue = " · " if getattr(screen, "styled", False) else ", "
            screen.dim(TOKENS + glue.join(parts))

    def show_reply(self, screen: Any, reply: str) -> None:
        for paragraph in clean_text(reply).strip().split("\n"):
            if not paragraph.strip():
                screen.line("")
                continue
            lead = len(paragraph) - len(paragraph.lstrip())
            for part in textwrap.wrap(paragraph.strip(),
                                      max(_REPLY_WIDTH - lead, 20)):
                screen.line(" " * lead + part)

    def retry_message(self, text: str) -> str:
        """The user message of a retry after the gateway lost the chain.
        The lost chain took the facts with it, so the retry sends the
        facts again with the typed text. A damaged plan.json raises
        plan_choices.PlanFileError."""
        facts = page_facts(self.survey, self.schema)
        self.sent_facts = facts_text(facts)
        return opening(facts, text)

    def _run_turn(self, message: str, text: str) -> str:
        """The runner's turn. A runner that takes ``retry_text`` (the
        runner of readiness_chat) gets retry_message for a retry after
        a lost chain."""
        run = self.runner.run_turn
        try:
            takes = "retry_text" in inspect.signature(run).parameters
        except (TypeError, ValueError):
            takes = False
        if takes:
            return run(message, retry_text=lambda: self.retry_message(text))
        recovered = getattr(self.runner, "recovered", 0)
        try:
            return run(message)
        finally:
            if getattr(self.runner, "recovered", 0) != recovered:
                # The gateway lost the chain, and the retry went out
                # without the facts: the next turn sends them again.
                self.sent_facts = None

    def turn(self, text: str, screen: Any) -> None:
        """One typed answer: one user turn, then the agent block.

        A damaged plan.json prints nothing here and makes no model
        call. harmonize.run then reads the file for the page, and the
        page stops with the one sentence that names the file."""
        live = LiveLine(screen)
        try:
            # The facts first: a damaged plan.json stops the turn before
            # any sign-in or model call.
            message, shown = self.message(text)
            problem = self.connect(on_build=live.start)
        except plan_choices.PlanFileError:
            live.stop()
            return
        except KeyboardInterrupt:
            live.stop()
            raise
        if problem:
            live.stop()
            screen.rule(AGENT_RULE)
            screen.mark("flag", problem)
            return
        self.begin_turn()
        self.sent_facts = shown
        live.start()
        reply: str | None = None
        failure: Exception | None = None
        try:
            reply = self._run_turn(message, text)
        except KeyboardInterrupt:
            live.stop()
            self.show_saved(screen)
            raise
        except plan_choices.PlanFileError:
            # The retry after a lost chain found plan.json damaged. The
            # page stops with the one sentence. The tokens that went
            # out before show here.
            live.stop()
            if any(isinstance(record.get(field), int)
                   for record in self.records
                   for field in ("input_tokens", "output_tokens")):
                screen.rule(AGENT_RULE)
                self.show_tokens(screen)
            return
        except Exception as exc:  # noqa: BLE001 - one line, no crash
            failure = exc
        finally:
            live.stop()
        screen.rule(AGENT_RULE)
        paused = _PAUSED_RUNNER_TEXT.match(reply or "")
        empty = (reply is not None and (
            not clean_text(reply).strip() or reply == _EMPTY_RUNNER_TEXT
            or (self.records and self.records[-1].get("empty_reply"))))
        if failure is not None:
            name = type(failure).__name__
            screen.mark("flag", _auth_line(failure)
                        if name in ("CompanyAuthError", "GatewayAddressError")
                        else GATEWAY_ERROR.format(name=name))
        elif self.stop_reason == "stuck":
            screen.mark("flag", STUCK)
        elif self.stop_reason == "cut":
            screen.mark("flag", CUT_OFF)
        elif empty:
            screen.mark("flag", EMPTY)
        elif paused:
            screen.mark("flag", PAUSED.format(rounds=paused.group(1)))
        else:
            self.show_reply(screen, reply or "")
        self.show_tokens(screen)
        self.show_saved(screen)


def _refused(reason: str) -> tuple[bool, str, bool]:
    return False, f"refused: {reason}. Nothing changed.", False


def _argument_problem(schema: dict, args: Any) -> str | None:
    """Why the arguments do not fit the tool schema, or None."""
    if not isinstance(args, dict):
        return "the arguments are not a JSON object"
    properties = schema["properties"]
    extra = sorted(str(key)[:40] for key in args if key not in properties)
    if extra:
        return f"the tool has no argument {extra[0]!r}"
    for key in schema["required"]:
        if key not in args:
            return f"the argument {key} is missing"
    for key, spec in properties.items():
        value = args.get(key)
        if spec["type"] == "boolean" and not isinstance(value, bool):
            return f"the argument {key} is not true or false"
        if spec["type"] == "string" and not isinstance(value, str):
            return f"the argument {key} is not text"
    return None


# ---------------------------------------------------------------------------
# the hooks of harmonize.py
# ---------------------------------------------------------------------------

_PAGE: dict[str, Any] = {"survey": None, "schema": None, "session": None}


def start_page(survey_dir: Path | str,
               gld_schema: Path | str | None = None) -> None:
    """A new page opens: drop the session of an earlier page and keep
    the GLD Schema folder of this one."""
    _PAGE["survey"] = Path(survey_dir).resolve()
    _PAGE["schema"] = (Path(gld_schema) if gld_schema
                       else plan_page.DEFAULT_SCHEMA)
    _PAGE["session"] = None


def session_for(survey_dir: Path | str) -> PlanSession:
    """The session of the open page, made at its first turn."""
    survey = Path(survey_dir).resolve()
    held = _PAGE["session"]
    if held is None or held.survey != survey:
        schema = (_PAGE["schema"] if _PAGE["survey"] == survey
                  and _PAGE["schema"] else plan_page.DEFAULT_SCHEMA)
        held = PlanSession(survey, schema)
        _PAGE["session"] = held
    return held


def respond(survey_dir: Path, text: str, screen: Any) -> None:
    """The reply of the agent to one typed answer (see the module
    docstring). A KeyboardInterrupt passes through. A damaged plan.json
    prints nothing here: the page prints the one sentence."""
    session_for(survey_dir).turn(text, screen)
