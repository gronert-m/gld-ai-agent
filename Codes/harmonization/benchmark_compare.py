"""The comparison of a card that keeps the note: [s] on the lstatus card.

Added (2026-10-03, compare). Owner, 2026-10-03: "so i can ask it, can you
compare our estimates with the official report or ILOSTAT? If not vailable
taht year, it uses the nearest year by default but flags it". On the
lstatus card, [s] asks for a note and saves a retry (decision B4b-D8). A
note that asks to compare (benchmark_tools.compare_only: a word of compare
or benchmark) runs one
comparison session (CompareSession) in place of the retry. The session has
the comparison tools only: the search tools, lookup_benchmark,
compute_shares of the card's result and record_comparison, and the document
tools when the note names a report and Doc lists one. It has no submit tool
and no repair tool, so it never changes the proposal, and no decision file
is written, so the approval state does not change. Each recorded row goes
into comparison.json of the card's attempt, and the card shows again with
its COMPARE rows.

The session is one paid conversation of one message. It allows the
requests of a message of the [s] conversation (MAX_TALK_REQUESTS) and stops
after 3 requests with no progress. Each request gets one value-free row in
the request log. The reply is shown as the reply of the [s] conversation.
No respondent value goes to the model or to the screen: the tools return
percentages of 30 or more people, years and published values.

CHANGED (2026-10-04, lstatus fix A1): the run no longer starts this session.
[s] on the lstatus card opens the card conversation, which compares with the
comparison tools on the words of every card (card_conversation.asks_compare).
The module stays for a direct call; the clean-up of the pilot code is item A4
of the lstatus review.

CHANGED (2026-10-04, code compare): before the session sends anything, code
reads the note. When the stored comparison of the card covers it, one line
says so and no request is made. Otherwise the token question comes, with the
size of the opening of the session (a dry session that sends nothing), and
only a yes sends the request. Owner, 2026-10-04: "the information requested
ins not part of the stored series, do you want to use tokens to read? it
would be 30,000 tokens (say that)".

CHANGED (2026-10-08, no word triggers): proposal_review.review_attempt has
no ``compare`` parameter now, so no [s] path reaches compare_card. It stays
a direct call, with its own reading of the note (asks_report and
stored_compare.gate). The [s] conversation reads no word of the person's
message. Owner, 2026-10-08: "please no word triggers...".
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Mapping

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import proposal_review  # noqa: E402
import reply_rules  # noqa: E402 - Codes/readiness
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402

COMPARE_PROMPT = HERE / "prompts" / "card-compare.md"
COMPARE_AGENT = "card-compare"
COMPARE_TASK = "card_compare_task"
NO_TOOLS = ("No comparison: this run has no benchmark tools, because the folder "
            "name gives no country and year.")
NO_WEIGHT = ("No comparison: weight has no approval in this run, so code cannot "
             "compute ours.")
NO_SOURCE = ("No comparison: the lookups are off in this run, and Doc lists no "
             "official report.")
STOPPED = "The comparison stopped: {reason}."
NOTHING = "No comparison row was recorded."


class CompareSession(section_session.VariableAgentSession):
    """One comparison of the result of one card, on request.

    It is a variable session of the card's variable with the comparison
    tools only. The opening holds the facts of the card and the note of the
    person. A tool that the session does not offer is refused, so a submit
    call can never save a proposal."""

    REQUEST_LIMIT = session_limits.MAX_TALK_REQUESTS
    LAST_REQUEST_NOTICE = False
    BENCHMARKS = True

    def __init__(self, *, card: benchmark_tools.CardBinding, message: str,
                 card_facts: Mapping[str, Any], **session: Any) -> None:
        text = str(message or "").strip()
        if not text or len(text) > card_conversation.MAX_MESSAGE_CHARS:
            raise section_session.SectionSessionError(
                f"A message holds 1 to {card_conversation.MAX_MESSAGE_CHARS:,} "
                "characters")
        self._card = card
        self.message = text
        self.card_facts = dict(card_facts)
        # CHANGED (2026-10-15, reply style): the prompt ends with the shared
        # block of reply rules (reply_rules.py).
        super().__init__(**session, agent_name=COMPARE_AGENT,
                         system_prompt=reply_rules.with_reply_rules(
                             COMPARE_PROMPT.read_text(encoding="utf-8")))

    def _session_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The comparison tools, and the document tools when the note names
        a report and Doc lists one.

        CHANGED (2026-10-03, compare fix): the session keeps its tools
        before the prompt is rendered, so card-compare.md names only the
        tools that the session offers, as the other prompts do. Before, the
        prompt was rendered with every tool of a variable session."""
        bench = self.benchmark_tools
        reading = bool(bench is not None and bench.reports
                       and benchmark_tools.asks_report(self.message))
        kept = set(bench.offered()) if bench is not None else set()
        if reading:
            kept |= set(card_conversation.DOCUMENT_TOOLS)
        return [tool for tool in tools if tool.get("name") in kept]

    def _benchmark_card(self) -> benchmark_tools.CardBinding:
        return self._card

    def _queue_questionnaires(self) -> None:
        """No document is attached: the document tools read a page."""
        return None

    def _opening_text(self) -> str:
        parts: list[tuple[str, Any]] = [
            ("message_type", COMPARE_TASK),
            ("agent", COMPARE_AGENT),
            ("variable", self.variable),
            ("card", self.card_facts),
            ("person_message", self.message),
        ]
        return "{" + ",".join(json.dumps(key) + ":"
                              + section_session._canonical_json(value)
                              for key, value in parts) + "}"

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if self.should_stop():
            return self._stopped_reply()
        if name not in {tool.get("name") for tool in self.tools}:
            self._made_no_progress()
            return section_session.unknown_tool_reply(self.tools)
        return super().dispatch(name, arguments)

    def ask(self) -> str:
        """The reply to the note. The request audit must be complete."""
        reply = self.runner.run_turn(self._initial_text,
                                     retry_text=lambda: self._initial_text)
        try:
            requests = int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > self.REQUEST_LIMIT:
            raise section_session.SectionSessionError(
                f"The model runner exceeded the {self.REQUEST_LIMIT}-request "
                "message limit.")
        if self.request_audit_failed or requests < 1 \
                or self.request_logger.records != requests:
            raise section_session.SectionSessionError(
                "The value-free request audit is incomplete.")
        return "" if reply is None else str(reply)


def compare_card(survey: Path | str, payload: Any, card_root: Path | str,
                 message: str, *, section: str,
                 column_loader: Callable[[], Mapping[str, Any]] | None,
                 runner_factory: Callable[..., Any] | None, screen: Any,
                 status: Callable[..., None] | None = None,
                 after_turn: Callable[[], None] | None = None,
                 before_turn: Callable[[], None] | None = None) -> bool:
    """Run one comparison of a card and show the reply. True when the
    session recorded a row (comparison.json of the card changed).

    ``payload`` is the payload build of the card (for lstatus the route
    payload, section POINTER_SECTION). ``after_turn`` closes the live line
    before the reply. A failed session prints one line, and the card stays
    as it was. With no approved weight, or with no lookups and no official
    report, one line says so and no request is made.

    CHANGED (2026-10-04, code compare): then the gate of the stored
    comparison (stored_compare.gate): a covered note, or a no to the token
    question, makes no request and returns False. ``before_turn`` starts the
    live line after a yes; ``after_turn`` closes it before the question."""
    survey = Path(survey).resolve()
    root = Path(card_root)
    harmonization = root.parents[3]
    variable = root.parent.parent.name

    def say(line: str) -> bool:
        if after_turn is not None:
            after_turn()
        screen.mark("flag", line, whole=True)
        return False

    found = benchmark_tools.context(harmonization)
    if found is None:
        return say(NO_TOOLS)
    if found.store is None or "weight" not in found.store:
        return say(NO_WEIGHT)
    stamp = benchmark_tools.record_stamp(root)
    try:
        shared = section_session._load_json(Path(payload.shared_path))
        task = section_session._load_json(Path(payload.task_paths[variable]))
        categorical = section_session._load_json(
            Path(payload.categorical_profiles_path))
        import document_access  # noqa: PLC0415

        documents = document_access.document_set(survey, shared)
        if not found.lookups and not benchmark_tools.report_documents(documents):
            return say(NO_SOURCE)
        paths = section_session.resolve_questionnaire_paths(survey, documents.holder())
        card = benchmark_tools.CardBinding(
            root=root, variable=variable,
            values=benchmark_tools.card_values(survey, payload, root, section=section,
                                               column_loader=column_loader))

        def build(factory: Callable[..., Any] | None,
                  tell: Callable[..., None] | None) -> CompareSession:
            return CompareSession(
                card=card, message=message,
                card_facts=proposal_review.conversation_facts(root),
                shared_payload=shared, task_payload=task, questionnaire_paths=paths,
                categorical_profiles=categorical,
                proposal_path=root / "proposal.json",
                request_log_path=harmonization / "request-log" / (
                    datetime.now(timezone.utc).date().isoformat() + ".jsonl"),
                attempt_id=f"{root.name}-compare", runner_factory=factory,
                output_root=harmonization, column_loader=column_loader,
                status=tell, documents=documents)

        # CHANGED (2026-10-04, code compare): the stored comparison and the
        # token question come before the session sends anything.
        if after_turn is not None:
            after_turn()
        if not stored_compare.gate(
                screen, root, variable, message,
                lambda: stored_compare.dry_tokens(build(stored_compare.dry_factory(),
                                                        None))):
            return False
        if before_turn is not None:
            before_turn()
        session = build(runner_factory, status)
        reply = session.ask()
    except Exception as error:  # noqa: BLE001 - one line, and the card stays
        if after_turn is not None:
            after_turn()
        reason = card_conversation._stop_reason(error)
        screen.mark("fail", STOPPED.format(reason=reason), whole=True)
        return False
    if after_turn is not None:
        after_turn()
    card_conversation._show_reply(screen, reply)
    changed = benchmark_tools.record_stamp(root) != stamp
    if not changed:
        screen.dim(NOTHING)
    return changed


__all__ = ["COMPARE_AGENT", "COMPARE_TASK", "CompareSession", "compare_card"]
