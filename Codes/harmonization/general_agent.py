"""The general agent: the chat at the end of the whole run.

Added (2026-11-02, the general agent). Owner, 2026-11-02: "lets add the
general harmonizaton agent, with lots of capabilities, to edit do fies and
go back to previous cards, etc... and address GLD variables not covered in
the cards. Get it?". He also said: "Please don't ask me a lot of
permissions. Use your best judgment based on what I have already told you."
The design is gld-designs/general-agent/DESIGN.md with its amendments.

The chat comes in section_run.end_review, after the list of all cards and
the question of a review, and before the do-file step. First the run asks
whether to spawn the agent (section_run.agent_question). Only a typed yes
opens the chat:

- A variable name opens its card again for free, as the question of a
  review does, and the later cards that read it run again.
- Enter, an empty box and the end of input end the chat. The do-file step
  follows. CHANGED (2026-11-21, the end of a chat): a typed exit or quit
  ends it too, with no request. No screen text names the two words.
- Any other text goes to the agent (GeneralSession). It reads the cards,
  the GLD pages, the do-file blocks, the documents and the data, and it
  answers in the same turn. Each message allows GENERAL_REQUESTS requests
  and stops after 3 requests with no progress.
- After the reply, each card that the agent queued (change_card,
  open_card) opens with its keys (run_queue). A change sets the exact words
  of the person for the card agent of the card, which starts on them. The
  person decides on the card, and the later cards that read the variable
  run again. Each change goes into the next message as an event.

CHANGED (2026-11-14, the general agent): the agent reads, answers and
changes cards. It writes no block and runs no Stata check. The question of
a review comes before the agent question.

The agent decides nothing. No data row goes to the model: the tools give
counts, shares, summaries, codes, labels and names. Each request gets one
value-free row in the request log with the agent name general-agent, and
the summary line of the run counts the requests and the tokens. The chat
writes Work/harmonization/general-agent/talk.jsonl. Each session of the
agent also writes every request and reply to its session transcript
(talk_transcript.record_session).

Escape cuts one message, as in the card agent: the chat box comes back,
and the next message waits until the request of the cut message ends. An
error of a turn prints AGENT_STOPPED, and the next message starts a new
session with the answered turns of the chat. A Ctrl-C stops the run as
before. A gateway error never stops the run here, so the do-file step
still runs.

general_agent.chat_for gives the chat only when the run may call the agent
(offered). A scripted runner of a test answers only the sessions that it
knows, so the run asks no agent question, unless the runner carries the
attribute ``general_agent`` True.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import json
from pathlib import Path
import sys
import uuid
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import child_screen  # noqa: E402 - Codes/readiness
import earlier_years  # noqa: E402
import gateway_sign_in  # noqa: E402 - Codes/readiness
import general_tools  # noqa: E402
import plan_page  # noqa: E402
import proposal_review  # noqa: E402
import readiness_chat  # noqa: E402 - Codes/readiness
import reply_rules  # noqa: E402 - Codes/readiness
import run_common  # noqa: E402
import section_run  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import template_adapter  # noqa: E402

AGENT_NAME = "general-agent"
GENERAL_PROMPT = HERE / "prompts" / "general-agent.md"
GENERAL_REQUESTS = session_limits.GENERAL_REQUESTS
AGENT_LABEL = card_conversation.AGENT_LABEL
# The screen lines of the chat. The question of a review stays
# section_run.REVIEW_HEAD, as the owner wrote it.
AGENT_QUESTION = "Type a name, ask the agent (billable), or press Enter to make the do-file: "
AGENT_PLACEHOLDER = ("Type a name, ask the agent (billable), or press Enter to make "
                     "the do-file")
AGENT_STOPPED = "The agent stopped: {reason}."
NO_CARD_AGENT = section_run.NO_CARD_AGENT
# An error can come before or after the decision at the card (for example
# in the cards after it), so the line does not say that the card did not
# open.
QUEUE_FAILED = "An error stopped the work on {variable}: {reason}."
RECORD_FAILED = "The chat could not save its record. The chat goes on."
NO_ANCHOR = "the run has no payload of an agent, so the agent cannot read the data"
# The folder of the chat under Work/harmonization and its record.
AGENT_FOLDER = "general-agent"
TRANSCRIPT = "talk.jsonl"
UNKNOWN_TOOL = "This chat has no tool {name}."
# The builder of the gateway runner, as this module finds it at its import.
_GATEWAY_BUILD = readiness_chat.build_runner


class AgentUnavailable(RuntimeError):
    """The agent cannot start. The message is the reason for the person."""


def reason_of(error: BaseException) -> str:
    """The short reason of AGENT_STOPPED and QUEUE_FAILED: the words of
    AgentUnavailable, else the reason of the card agent (a gateway fault
    or the name of the error)."""
    if isinstance(error, AgentUnavailable):
        return str(error)
    return card_conversation._stop_reason(error)


def offered(runner_factory: Any) -> bool:
    """True when the end of the run gives the chat of the general agent.

    The gateway runner of a real run answers every session: the run then
    has no ``runner_factory``, readiness_chat.build_runner is the builder of
    the gateway, and a team name is set (gateway_sign_in.model_route), so a
    model call can go out. A scripted runner of a test answers only the
    sessions that it knows, so the chat comes only when the factory, or the
    builder that a test puts in place of the gateway, says that it knows
    them (the attribute ``general_agent`` True). So the tests of the
    question of a review keep their lines, as second_look.offered does.

    A runner with the attribute does not need the team name. It is a
    scripted runner of a test, which makes no model call, and a test must
    not depend on the team name of the machine that runs it. Only the
    gateway itself needs model_route."""
    if runner_factory is None:
        build = readiness_chat.build_runner
        if getattr(build, "general_agent", False) is True:
            return True
        return build is _GATEWAY_BUILD and gateway_sign_in.model_route()
    return getattr(runner_factory, "general_agent", False) is True


def chat_for(survey: Path | str, runner_factory: Any = None
             ) -> Callable[[plan_page.Screen, Any], str] | None:
    """The chat of the end of the run (chat) bound to the survey and the
    runner, or None when the run may not call the agent (offered). With
    None, end_review asks the question of a review as before."""
    if not offered(runner_factory):
        return None
    return functools.partial(chat, survey=Path(survey), runner_factory=runner_factory)


def chat(screen: plan_page.Screen, state: Any, *, survey: Path | str,
         runner_factory: Any = None) -> str:
    """The chat of the general agent at the end of the whole run: "end"
    when the end of input at a card ended it, else "done". The do-file
    step follows in both cases."""
    return Chat(screen, state, survey=survey, runner_factory=runner_factory).run()


@dataclass
class Turn:
    """One answered message of the chat: its number, its UTC time, the
    exact text of the person and the reply of the agent."""

    number: int
    at: str
    text: str
    reply: str = ""

    @property
    def date(self) -> str:
        """The UTC date of the message, for example 2026-11-02."""
        return self.at[:10]


class Transcript:
    """Work/harmonization/general-agent/talk.jsonl: one JSON line for each
    message, reply, opened card, cut, stop and end of the chat. It holds the
    texts of the person and of the agent and no argument of a data tool. A
    write never raises; a failed write sets ``failed``."""

    def __init__(self, survey: Path) -> None:
        self.survey = survey
        self.failed = False
        self._warned = False

    def path(self) -> Path:
        return run_common._harmonization_root(self.survey) / AGENT_FOLDER / TRANSCRIPT

    def write(self, kind: str, **fields: Any) -> bool:
        row = {"kind": kind, "at": datetime.now(timezone.utc).isoformat(), **fields}
        try:
            path = self.path()
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(row, ensure_ascii=False, sort_keys=True,
                                        default=str) + "\n")
            return True
        except Exception:  # noqa: BLE001 - a failed write never stops the chat
            self.failed = True
            return False

    def warn(self, screen: Any) -> None:
        """One dim RECORD_FAILED after the first failed write."""
        if self.failed and not self._warned:
            self._warned = True
            screen.dim(RECORD_FAILED)


def _safe(function: Callable[[], Any] | None, default: Any = None) -> Any:
    """The value of ``function``, or ``default`` for an error or None. A
    Ctrl-C goes up."""
    if function is None:
        return default
    try:
        return function()
    except Exception:  # noqa: BLE001 - a part of a card that cannot be read
        return default


class Chat:
    """The state of one chat at the end of a run: the answered turns, the
    events for the next message, the variables that changed, the session
    and the session of a cut message whose request can still run."""

    def __init__(self, screen: plan_page.Screen, state: Any, *, survey: Path | str,
                 runner_factory: Any = None) -> None:
        self.screen = screen
        self.state = state
        self.survey = Path(survey)
        self.runner_factory = runner_factory
        self.turns: list[Turn] = []
        self.events: list[dict[str, Any]] = []
        self.changed: set[str] = set()
        self.session: GeneralSession | None = None
        self.pending: GeneralSession | None = None
        self.live = run_common._LiveLine(screen, label=AGENT_LABEL)
        self.transcript = Transcript(self.survey)
        self._template: template_adapter.Template | None = None
        self._tools: general_tools.GeneralTools | None = None

    # -- the parts that load at the first message ---------------------------

    @property
    def template(self) -> template_adapter.Template:
        if self._template is None:
            self._template = template_adapter.Template.from_path()
        return self._template

    def tools(self) -> general_tools.GeneralTools:
        if self._tools is None:
            self._tools = general_tools.GeneralTools(self)
        return self._tools

    def message_numbers(self, current: int | None) -> list[int]:
        """The numbers of the messages of this chat: the answered turns and
        the current message."""
        numbers = [turn.number for turn in self.turns]
        if current is not None and current not in numbers:
            numbers.append(current)
        return numbers

    # -- the live line ----------------------------------------------------------

    def tell(self, **fields: Any) -> None:
        """The status of the session: each reply adds one request and its
        tokens to the counter of the run, as the cards do."""
        tokens = fields.get("tokens")
        if tokens is not None:
            self.state.usage["requests"] += 1
            self.state.usage["tokens"] += max(int(tokens), 0)
        self.live.tell(**fields)

    def before_turn(self) -> None:
        self.live.label = AGENT_LABEL
        self.live.step("talk", child_screen.WAITING)

    def after_turn(self) -> None:
        self.live.close()

    # -- the loop ----------------------------------------------------------------

    def run(self) -> str:
        terminal = card_conversation.terminal_screen(self.screen)
        while True:
            self.screen.blank()
            answer = self.ask(terminal)
            if answer is None:
                self.screen.end_prompt_line()
                return self.end("done")
            typed = proposal_review._terminal_text(answer).strip()
            # CHANGED (2026-11-21, the end of a chat): a typed end word ends
            # the chat as an empty box does, with no request.
            if not typed or card_conversation.is_end_word(typed):
                return self.end("done")
            try:
                name = self.name_of(typed)
                if name is not None:
                    result = self.open_name(name)
                else:
                    result = self.message(answer.strip())
            except (KeyboardInterrupt, section_run.RebuildNotConfirmed):
                raise
            except Exception as error:  # noqa: BLE001 - the box comes back
                self.live.close()
                self.screen.mark("fail", AGENT_STOPPED.format(reason=reason_of(error)),
                                 whole=True)
                continue
            if result == "end":
                return self.end("end")

    def ask(self, terminal: bool) -> str | None:
        """The message in the chat box under the folded head on a terminal,
        else the head and AGENT_QUESTION on one line (ask_folded)."""
        if terminal:
            section_run.print_folded(self.screen, section_run.REVIEW_HEAD)
            return card_conversation._talk_message(
                self.screen, True, question=AGENT_QUESTION, placeholder=AGENT_PLACEHOLDER)
        return section_run.ask_folded(self.screen, section_run.REVIEW_HEAD, AGENT_QUESTION)

    def end(self, result: str) -> str:
        """The end of the chat and its record."""
        self.transcript.write("end", result=result)
        self.transcript.warn(self.screen)
        return result

    def name_of(self, typed: str) -> str | None:
        """The variable of a review whose name is ``typed``, in any case, or
        None. A card that cannot be read is no name."""
        for name, item in self.state.reviews.items():
            if name.casefold() == typed.casefold() and _safe(item.has_card, False):
                return name
        return None

    def open_name(self, variable: str) -> str:
        """A name in the box: the card again with its keys, with no request,
        and the later cards that read it. Its changes go into the next
        message."""
        self.transcript.write("name", variable=variable)
        return run_queue(self, [general_tools.QueuedCard("open", variable)], asked="name")

    def message(self, text: str) -> str:
        """One message to the agent, its reply, then the cards of its queue."""
        screen = self.screen
        at = datetime.now(timezone.utc).isoformat()
        number = len(self.turns) + 1
        self.transcript.write("person_message", number=number, text=text)
        session = self.session
        try:
            if self.pending is not None:
                self.pending.settle(lambda: screen.dim(card_conversation.WAIT_LINE))
                self.pending = None
            self.before_turn()
            if session is None:
                session = build_session(self, text)
                self.session = session
            session.events = list(self.events)
            reply = session.ask(text, keys=card_conversation.KEYS())
        except card_conversation.MessageCut:
            self.after_turn()
            self.pending = session
            if session is not None and session.chain_lost:
                self.session = None
            screen.mark("flag", card_conversation.CUT_LINE, whole=True)
            self.transcript.write("cut", number=number)
            self.transcript.warn(screen)
            return "done"
        except (KeyboardInterrupt, section_run.RebuildNotConfirmed):
            raise
        except Exception as error:  # noqa: BLE001 - one line, and the box comes back
            self.after_turn()
            reason = reason_of(error)
            screen.mark("fail", AGENT_STOPPED.format(reason=reason), whole=True)
            # The session is fenced, so the next message starts a new one with
            # the answered turns of the chat.
            self.session = None
            self.transcript.write("stopped", number=number, reason=reason)
            self.transcript.warn(screen)
            return "done"
        self.after_turn()
        shown = "" if str(reply).strip() == card_conversation.FINISHED else str(reply)
        card_conversation._show_reply(screen, shown, label=not session.status_shown)
        for line in session.earlier_lines:
            screen.dim(line, 4)
        for line in session.calc_lines:
            screen.dim(line, 4)
        if session.stalled:
            screen.mark("flag", card_conversation.STALL_LINE.format(
                stalls=section_session.MAX_CONSECUTIVE_NO_PROGRESS), whole=True)
        elif session.limit_reached:
            screen.mark("flag", card_conversation.LIMIT_LINE.format(
                limit=GENERAL_REQUESTS), whole=True)
        number = session.message_number or number
        self.turns.append(Turn(number, at, text, shown))
        self.events = []
        spent = session.message_cost()
        self.transcript.write("reply", number=number, text=shown,
                              tools=list(session.message_tools),
                              requests=spent.get("requests"),
                              input_tokens=spent.get("input_tokens"),
                              output_tokens=spent.get("output_tokens"))
        self.transcript.warn(screen)
        queued, session.queue = list(session.queue), []
        if run_queue(self, queued) == "end":
            return "end"
        return "done"


def _snapshot(state: Any) -> dict[str, tuple[Any, ...]]:
    """The identity, the outcome and the attempt of every review. A part
    that cannot be read is None."""
    found = {}
    for name, item in state.reviews.items():
        identity = _safe(item.identity)
        try:
            identity = section_session._canonical_json(identity)
        except (TypeError, ValueError):
            identity = repr(identity)
        attempt = _safe(item.attempt)
        found[name] = (identity, _safe(item.outcome),
                       attempt.name if isinstance(attempt, Path) else None)
    return found


def run_queue(chat: Chat, items: Sequence[general_tools.QueuedCard], *,
              asked: str | None = None) -> str:
    """Open each queued card in the order of the calls, in the main thread:
    "end" when the end of input at a card ended the chat, else "done".

    For each card: a snapshot of every review; for a change, the exact words
    in state.card_requests when the card has a card agent, else one dim line
    NO_CARD_AGENT; the card again with its keys (CardReview.again); the
    request goes; the later cards that read it run again (recalculate).
    Each change of a review becomes an event of the next message. An error
    of one card, also a gateway fault, gives the decision of before back
    (CardReview.keep), prints QUEUE_FAILED and becomes an event, and the next
    card opens. A Ctrl-C goes up. keep gives the decision of before back
    only when the card holds no new decision, so an error after [a] on the
    new card, for example in the later cards, keeps the new decision."""
    state = chat.state
    screen = chat.screen
    for item in items:
        variable = item.variable
        review = state.reviews.get(variable)
        if review is None:
            continue
        before = _snapshot(state)
        identity = _safe(review.identity)
        old = _safe(review.attempt)
        failed: str | None = None
        ended = False
        try:
            if item.kind == "change":
                if _safe(review.talks, False):
                    state.card_requests[variable] = general_tools.message_request(
                        chat.turns, item.messages)
                else:
                    chat.live.close()
                    screen.dim(NO_CARD_AGENT.format(variable=variable))
            try:
                result = review.again()
            finally:
                state.card_requests.pop(variable, None)
            if result == "end":
                ended = True
            elif section_run.recalculate(state, variable, identity) == "end":
                ended = True
        except (KeyboardInterrupt, section_run.RebuildNotConfirmed):
            raise
        except Exception as error:  # noqa: BLE001 - one card, then the next
            failed = reason_of(error)
            if review.keep is not None and isinstance(old, Path):
                try:
                    review.keep(old)
                except (KeyboardInterrupt, section_run.RebuildNotConfirmed):
                    raise
                except Exception:  # noqa: BLE001 - the line below still shows
                    pass
            chat.live.close()
            screen.mark("fail", QUEUE_FAILED.format(variable=variable, reason=failed),
                        whole=True)
        after = _snapshot(state)
        changes = [name for name in after if after[name] != before.get(name)]
        chat.changed.update(changes)
        event: dict[str, Any] = {
            "kind": "card", "variable": variable, "asked": asked or item.kind,
            "outcome_before": before.get(variable, (None, None, None))[1],
            "outcome_after": after.get(variable, (None, None, None))[1],
            "other_changes": [{"variable": name,
                               "outcome_before": before.get(name, (None, None, None))[1],
                               "outcome_after": after[name][1]}
                              for name in changes if name != variable]}
        if item.messages:
            event["messages"] = list(item.messages)
        if failed is not None:
            event["failed"] = failed
        chat.events.append(event)
        chat.transcript.write("card", **{key: value for key, value in event.items()
                                         if key != "kind"})
        chat.transcript.warn(screen)
        if ended:
            return "end"
    return "done"


class GeneralSession(card_conversation.CardConversation):
    """The session of the general agent: the card agent's message loop with
    its own prompt, tools and opening.

    It is a card conversation of one anchor variable, so it keeps the
    request limit of each message, the value-free request audit, the stop
    after 3 requests with no progress, Escape with the chain rewind, the
    status lines and the signed-in runner. It has no submit and no repair
    tool, so it never writes an attempt, and the attempt folder of the
    anchor is never made. Its own tools are general_tools. The state that
    its hooks read is set before the card conversation __init__, which
    builds the tools, the prompt and the opening."""

    AGENT_NAME = AGENT_NAME
    REQUEST_LIMIT = GENERAL_REQUESTS
    # CHANGED (2026-11-14, the general agent): the agent has no card
    # procedure, so its messages get no reminder of it. Its session writes
    # its own transcript (talk_transcript.record_session).
    CARD_PROCEDURE = False
    SESSION_RECORD = True
    # The tools of the fill that the agent does not get: the proposal tools,
    # the tools of one variable and the benchmark look-ups.
    DROPPED = frozenset({card_conversation.SUBMIT_TOOL,
                         section_session.proposal_transport.REPAIR_TOOL_NAME,
                         section_session.CLASSIFICATION_TOOL,
                         section_session.route_chain.SKIP_TOOL,
                         *benchmark_tools.TOOL_NAMES})

    def __init__(self, *, chat: Chat, message: str, **options: Any) -> None:
        self.chat = chat
        self.general = chat.tools()
        self.queue: list[general_tools.QueuedCard] = []
        self.events: list[dict[str, Any]] = list(chat.events)
        earlier = [{"number": turn.number, "at": turn.date, "person_message": turn.text,
                    "reply": turn.reply} for turn in chat.turns]
        super().__init__(card_facts={}, card_attempt="general", message=message,
                         earlier=earlier, do_file_notes=None, talk_log=None,
                         readme=None, benchmark_card=None, compare_ask=None, **options)
        self.request_logger.attempt_id = f"{self.batch_id}-general"

    def _request_limit(self) -> int:
        return GENERAL_REQUESTS

    def _prompt_text(self) -> str:
        return reply_rules.with_reply_rules(GENERAL_PROMPT.read_text(encoding="utf-8"))

    def _session_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The tools of the card talk, less DROPPED.

        CHANGED (2026-11-21, the calculation of the general agent): the
        card talk version of the tools comes first. So run_calculation has
        no time limit and a check every 40 seconds, and stop_calculation
        ends a stalled run. Before, the agent got the tools of the fill, and
        a run stopped at 360 seconds with no line."""
        tools = super()._session_tools(tools)
        return [tool for tool in tools if tool.get("name") not in self.DROPPED]

    def _person_tools(self) -> list[dict[str, Any]]:
        return [*super()._person_tools(), *self.general.schemas()]

    def _opening_parts(self) -> list[tuple[str, Any]]:
        """The light opening: the survey, the template sections, one short row
        for each template variable, the newest do-file draft, the column
        names, the documents, the answered turns of the chat, the events and
        the message with its number."""
        survey: dict[str, Any] = {"id": self.chat.survey.name}
        context = benchmark_tools.context_of(self.chat.survey)
        if context is not None:
            survey.update(country=context.country, year=context.year)
        documents = [{"id": key, "name": name}
                     for key, name in sorted(self._document_names.items())]
        turns = [{"number": turn.number, "at": turn.at, "person_message": turn.text,
                  "reply": turn.reply} for turn in self.chat.turns]
        parts: list[tuple[str, Any]] = [
            ("message_type", "general_agent_task"),
            ("agent", AGENT_NAME),
            ("survey", survey),
            ("request_limit", GENERAL_REQUESTS),
            ("sections", self.general.section_titles()),
            ("variables", self.general.rows(notes=False)),
            ("export", general_tools.export_status(self.chat.survey)),
            ("column_names", list(self.profiles.names)),
            ("documents", documents),
            ("earlier_turns", turns),
        ]
        if self.events:
            parts.append(("events", list(self.events)))
        parts += [("person_message", self.message),
                  ("person_message_number", self.message_number)]
        return parts

    def _later_message(self) -> dict[str, Any]:
        return {**super()._later_message(), "events": list(self.events)}

    def _new_message(self) -> None:
        """The start of a message: the card agent's start, an empty queue,
        and a new document budget, because each message is typed."""
        super()._new_message()
        self.queue = []
        tools = getattr(self, "questionnaire_tools", None)
        if tools is not None and hasattr(tools, "whole_read_chars"):
            tools.whole_read_chars = 0

    def _saved_state(self) -> dict[str, Any]:
        return {**super()._saved_state(), "queue": list(self.queue)}

    def _restore(self, saved: Mapping[str, Any]) -> None:
        super()._restore(saved)
        self.queue = list(saved.get("queue") or [])

    def status_words(self, name: str, arguments: Any) -> str:
        words = self.general.status_words(name, arguments)
        return words if words is not None else super().status_words(name, arguments)

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """A general tool under the lock of the session, with the fence;
        a tool that the session does not offer gets a refusal; the rest goes
        to the card conversation."""
        if name in general_tools.TOOL_NAMES:
            with self._lock:
                if self._fenced or self.should_stop():
                    return self._stopped_reply()
                self._status(name, arguments)
                try:
                    return self.general.call(self, name, arguments)
                except Exception as error:  # noqa: BLE001 - the agent reads the cause
                    return self._refused(
                        f"{name} failed ({section_session._safe_error_type(error)}).")
        if not any(tool.get("name") == name for tool in self.tools):
            with self._lock:
                if self._fenced or self.should_stop():
                    return self._stopped_reply()
                return self._refused(UNKNOWN_TOOL.format(name=name))
        return super().dispatch(name, arguments)


def anchor_of(state: Any) -> str | None:
    """The first variable in run order with a payload in the run, or None."""
    return next((name for name in general_tools.agent_names()
                 if name in state.payloads), None)


def build_session(chat: Chat, message: str) -> GeneralSession:
    """The session of the agent at the first message that is not a name.

    The anchor is the first variable in run order with a payload, and its
    section. The inputs come from the payload checks of the fill
    (section_session.fill_inputs), as card_conversation._start builds them.
    The attempt root of the anchor is under general-agent/anchor and is
    never made. With no payload in the run, the agent cannot start."""
    state = chat.state
    anchor = anchor_of(state)
    if anchor is None:
        raise AgentUnavailable(NO_ANCHOR)
    payload = state.payloads[anchor]
    section = str(state.payload_sections.get(anchor) or "").upper()
    batch = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-general-")
             + uuid.uuid4().hex[:8])
    if not section_session._SAFE_SEGMENT.fullmatch(f"{batch}-{anchor}"):
        raise section_session.SectionSessionError(
            "The attempt id of the agent must be one safe path segment")
    inputs = section_session.fill_inputs(chat.survey, payload, section=section,
                                          names=[anchor])
    root = inputs.harmonization_root
    attempt_root = root / AGENT_FOLDER / "anchor" / f"{batch}-{anchor}"
    return GeneralSession(
        chat=chat, message=message,
        earlier_provider=earlier_years.EarlierYears.for_survey(chat.survey),
        calc_ask=card_conversation.calc_asker(chat.screen, pause=chat.live.close,
                                              resume=chat.before_turn),
        shared_payload=inputs.shared, task_payloads=inputs.tasks,
        questionnaire_paths=inputs.questionnaire_paths,
        categorical_profiles=inputs.categorical,
        find=card_conversation.card_find(anchor, None, inputs.shared),
        variables=[anchor], attempt_roots={anchor: attempt_root},
        request_log_path=inputs.log_path, batch_id=batch, output_root=root,
        runner_factory=chat.runner_factory,
        column_loader=run_common._column_loader(payload),
        status=chat.tell, documents=inputs.documents)
