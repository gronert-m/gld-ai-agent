"""The card conversation: [s] on a model card talks with the variable's agent.

Added (2026-10-01, B4b item 13). Owner, 2026-10-01: "lets just do A... then
that convesatoin agent can also revise the proposal". BUILD-PLAN.md section
8, item 7: the agent gets the card's facts, the proposal, its evidence tools
and the submit and repair tools. It answers questions in text. A change goes
through the normal checks, and the new card comes back with its keys. An
empty line ends the conversation. Each message of the person allows a fixed
number of requests, and the conversation stops a message after 3 requests
with no progress. Every turn is a paid request, and the live line counts it.
The agent shows no respondent value.

The conversation is one fill session of one variable (CardConversation),
with the conversation rules after the fill rules, its own agent name and a
limit for each message (MAX_TALK_REQUESTS). The runner is built at the
first nonempty message, so an empty first line signs in nowhere. When the
runtime accepts a revised proposal, talk writes task.json of the new attempt
and moves current.json to it. The conversation writes no retry.json. The
new attempt names the card attempt in ``conversation_of`` (decision
B4b-D8). section_run decides on which cards [s] opens a conversation.

No line on the screen and no saved file holds a respondent value: the
screen shows the agent's reply, which the prompt keeps free of values, and
the request log holds counts and names only.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import textwrap
from typing import Any, Callable, Mapping
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import proposal_review  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402

TALK_PROMPT = HERE / "prompts" / "card-conversation.md"
TALK_AGENT_NAME = "card-conversation"
MAX_TALK_REQUESTS = session_limits.MAX_TALK_REQUESTS
MAX_MESSAGE_CHARS = 4000
REPLY_LINES = 40
TALK_QUESTION = ("Ask the agent a question or ask for a change (an empty line "
                 "ends the talk): ")
TOO_LONG = f"A message holds at most {MAX_MESSAGE_CHARS:,} characters."
LIMIT_LINE = "The agent used the {limit} requests of this message."
STALL_LINE = "The agent stopped after {stalls} requests with no progress."
MORE_LINES = "({count} more lines not shown)"
REVISED = "Revised {variable} proposal received"
STOPPED = "The conversation stopped: {reason}."
# The transport text of a turn that the session stopped. It is not shown.
FINISHED = "(the session has finished)"


def _message_text(message: Any) -> str:
    """One message of the person: 1 to 4,000 characters after a strip."""
    text = str(message or "").strip()
    if not text or len(text) > MAX_MESSAGE_CHARS:
        raise section_session.SectionSessionError(
            f"A message holds 1 to {MAX_MESSAGE_CHARS:,} characters")
    return text


class CardConversation(section_session.SectionFillSession):
    """The conversation with the agent of one card (B4b item 13).

    It is the fill session of one variable. The opening holds the parts of
    the fill opening, then the card facts (``card``) and the person's
    message (``person_message``). Each message allows MAX_TALK_REQUESTS
    requests and stops after 3 requests with no progress. A slot with no
    submission left does not stop the conversation: the agent can still
    answer in text, and the slot refuses a submission. The conversation
    gets no last-request notice (decision B4b-D19)."""

    REQUEST_LIMIT = MAX_TALK_REQUESTS
    LAST_REQUEST_NOTICE = False
    AGENT_NAME = TALK_AGENT_NAME

    def __init__(self, *, card_facts: Mapping[str, Any], card_attempt: str,
                 message: str, **fill_options: Any) -> None:
        # CHECKER K7: the fill __init__ builds the runner and the opening at
        # its end, so the card facts and the message come first.
        self.card_facts = dict(card_facts)
        self.card_attempt = str(card_attempt)
        self.message = _message_text(message)
        self._message_limit = MAX_TALK_REQUESTS
        self._asked = False
        super().__init__(review_feedback=None, **fill_options)
        if len(self.variables) != 1:
            raise section_session.SectionSessionError(
                "A card conversation has exactly one variable")
        # The request log names the attempt of the conversation.
        self.request_logger.attempt_id = f"{self.batch_id}-{self.variables[0]}"

    def _prompt_text(self) -> str:
        """The fill rules, a blank line, then the conversation rules."""
        return (super()._prompt_text().rstrip("\n") + "\n\n"
                + TALK_PROMPT.read_text(encoding="utf-8"))

    def _opening_parts(self) -> list[tuple[str, Any]]:
        parts = [(key, "card_conversation_task" if key == "message_type" else value)
                 for key, value in super()._opening_parts()]
        return [*parts, ("card", self.card_facts), ("person_message", self.message)]

    @property
    def accepted(self) -> bool:
        """True when the runtime accepted the revised proposal."""
        return any(slot.accepted_persisted for slot in self.slots.values())

    @property
    def limit_reached(self) -> bool:
        """True when the message used its MAX_TALK_REQUESTS requests."""
        return self.observed_requests >= self._message_limit

    @property
    def stalled(self) -> bool:
        """True after 3 requests with no progress in the message."""
        return (self.consecutive_no_progress
                >= section_session.MAX_CONSECUTIVE_NO_PROGRESS)

    def should_stop(self) -> bool:
        """Stop at the audit failure, at acceptance, after three stalled
        requests, or at the limit of the message."""
        return (
            self.request_audit_failed
            or any(slot.accepted_persisted or slot.proposal_persisted
                   for slot in self.slots.values())
            or self.stalled
            or self.limit_reached
        )

    def _rehydrate(self) -> str:
        """The fill rule (an invalid draft held in memory stops it), else
        the opening with the current message."""
        text = super()._rehydrate()
        if self.accepted:
            return text
        return self._opening_text()

    def _requests(self) -> int:
        try:
            return int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            return -1

    def ask(self, message: str) -> str:
        """Send one message of the person and return the agent's reply.

        The first call sends the opening, which holds the first message. A
        later call sends {"message_type": "person_message", "text": ...}.
        Each call allows MAX_TALK_REQUESTS more requests."""
        self.message = _message_text(message)
        self._message_limit = self.observed_requests + MAX_TALK_REQUESTS
        self.consecutive_no_progress = 0
        try:
            self.runner.configure_limits(max_requests=MAX_TALK_REQUESTS,
                                         should_stop=self.should_stop)
        except (TypeError, ValueError) as error:
            raise section_session.SectionSessionError(
                "The model runner refused the required request limit."
            ) from error
        before = self._requests()
        if self._asked:
            text = section_session._canonical_json(
                {"message_type": "person_message", "text": self.message})
        else:
            text = self._opening_text()
        self._asked = True
        reply = self.runner.run_turn(text, retry_text=self._rehydrate)
        requests = self._requests()
        if requests - before > MAX_TALK_REQUESTS:
            raise section_session.SectionSessionError(
                f"The model runner exceeded the {MAX_TALK_REQUESTS}-request "
                "message limit.")
        if (self.request_audit_failed or requests <= before
                or self.request_logger.records != requests):
            raise section_session.SectionSessionError(
                "The value-free request audit is incomplete.")
        return "" if reply is None else str(reply)


def reply_lines(reply: str) -> list[str]:
    """The reply folded at the card width, one paragraph per line of the
    reply, with control characters removed. The transport text of a stopped
    session gives no line."""
    if str(reply).strip() == FINISHED:
        return []
    width = proposal_review.LINE_LIMIT - 4
    lines: list[str] = []
    for raw in str(reply).splitlines():
        text = proposal_review._terminal_text(raw).rstrip()
        lines += textwrap.wrap(text, width=width) if text.strip() else [""]
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def _show_reply(screen: Any, reply: str) -> None:
    lines = reply_lines(reply)
    for line in lines[:REPLY_LINES]:
        screen.line(line, 4)
    if len(lines) > REPLY_LINES:
        screen.dim(MORE_LINES.format(count=len(lines) - REPLY_LINES), 4)


def _stop_reason(error: BaseException) -> str:
    fault = section_session.gateway_fault(error)
    if fault is not None:
        return f"the gateway gave {fault}"
    return section_session._safe_error_type(error)


def talk(
    survey: Path | str,
    payload: Any,
    *,
    variable: str,
    card_attempt: Path | str,
    section: str,
    find: Mapping[str, Any],
    column_loader: Callable[[], Mapping[str, Any]] | None,
    runner_factory: Callable[..., Any] | None,
    screen: Any,
    status: Callable[..., None] | None,
    labor_universe: Mapping[str, Any] | None = None,
    before_turn: Callable[[], None] | None = None,
    after_turn: Callable[[], None] | None = None,
) -> bool:
    """The conversation of one card. True when the runtime accepted a
    revised proposal: its attempt is then the current attempt. False when
    the person ended the conversation or a turn failed.

    An empty line or the end of input ends it. A message of more than 4,000
    characters gets one line and no request. A KeyboardInterrupt goes up.
    Another error ends the conversation with one line, and nothing is
    saved."""
    section = str(section).upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", section):
        raise section_session.SectionSessionError("The section code is invalid")
    card_root = Path(card_attempt)
    session: CardConversation | None = None
    held: dict[str, Any] = {}
    while True:
        answer = screen.ask(TALK_QUESTION)
        if answer is None:
            screen.end_prompt_line()
            return False
        message = answer.strip()
        if not message:
            return False
        if len(message) > MAX_MESSAGE_CHARS:
            screen.mark("flag", TOO_LONG, whole=True)
            continue
        try:
            if session is None:
                session = _start(survey, payload, variable=variable,
                                 card_root=card_root, section=section, find=find,
                                 message=message, column_loader=column_loader,
                                 runner_factory=runner_factory, status=status,
                                 labor_universe=labor_universe, held=held)
            if before_turn is not None:
                before_turn()
            reply = session.ask(message)
        except KeyboardInterrupt:
            raise
        except Exception as error:  # noqa: BLE001 - one line, and the card stays
            if after_turn is not None:
                after_turn()
            screen.mark("fail", STOPPED.format(reason=_stop_reason(error)),
                        whole=True)
            return False
        if after_turn is not None:
            after_turn()
        _show_reply(screen, reply)
        if session.accepted:
            section_session.write_fill_task(
                held["attempt_root"], held["root"], payload, variable=variable,
                section=section, batch=session.batch_id,
                started_at=held["started_at"], agent=TALK_AGENT_NAME,
                fields={"conversation_of": card_root.name,
                        "human_review_feedback": message})
            screen.mark("done", REVISED.format(variable=variable), whole=True)
            return True
        if session.stalled:
            screen.mark("flag", STALL_LINE.format(
                stalls=section_session.MAX_CONSECUTIVE_NO_PROGRESS), whole=True)
        elif session.limit_reached:
            screen.mark("flag", LIMIT_LINE.format(limit=MAX_TALK_REQUESTS),
                        whole=True)


def _start(survey: Path | str, payload: Any, *, variable: str, card_root: Path,
           section: str, find: Mapping[str, Any], message: str,
           column_loader: Callable[[], Mapping[str, Any]] | None,
           runner_factory: Callable[..., Any] | None,
           status: Callable[..., None] | None,
           labor_universe: Mapping[str, Any] | None,
           held: dict[str, Any]) -> CardConversation:
    """Build the conversation at the first message: the payload checks of
    the fill (section_session.fill_inputs, CHECKER K7), the attempt folder
    name, the card facts and the session. No folder is made here; the slot
    makes it at acceptance."""
    shortlist = find.get("shortlist") if isinstance(find, Mapping) else None
    if (not isinstance(shortlist, Mapping)
            or not isinstance(find.get("questions"), list)
            or not isinstance(shortlist.get(variable), Mapping)):
        raise section_session.SectionSessionError(
            "The find has no shortlist entry for the variable of the card")
    batch = (datetime.now(timezone.utc).strftime(
        f"%Y%m%d-%H%M%S-%f-{section}-talk-") + uuid.uuid4().hex[:8])
    # The attempt id is one safe path segment, as in run_section_fill.
    if not section_session._SAFE_SEGMENT.fullmatch(f"{batch}-{variable}"):
        raise section_session.SectionSessionError(
            "The conversation attempt id must be one safe path segment")
    inputs = section_session.fill_inputs(survey, payload, section=section,
                                         names=[variable])
    root = inputs.harmonization_root
    attempt_root = root / "variables" / variable / "attempts" / f"{batch}-{variable}"
    section_session._assert_confined_output(attempt_root, root)
    if attempt_root.exists():
        raise section_session.SectionSessionError(
            f"This {variable} attempt id already exists; "
            "no existing result was changed.")
    facts = proposal_review.conversation_facts(card_root)
    held.update(attempt_root=attempt_root, root=root,
                started_at=datetime.now(timezone.utc).isoformat())
    return CardConversation(
        card_facts=facts, card_attempt=card_root.name, message=message,
        shared_payload=inputs.shared, task_payloads=inputs.tasks,
        questionnaire_paths=inputs.questionnaire_paths,
        categorical_profiles=inputs.categorical, find=find,
        variables=[variable], attempt_roots={variable: attempt_root},
        request_log_path=inputs.log_path, batch_id=batch, output_root=root,
        runner_factory=runner_factory, column_loader=column_loader,
        status=status, labor_universe=labor_universe,
        # CHECKER K7: a weight or weight_q conversation gets the weight rule
        # facts of the fill.
        weight_rule=section_session.weight_rule_facts(
            inputs.survey, inputs.shared, find, [variable], column_loader),
    )
