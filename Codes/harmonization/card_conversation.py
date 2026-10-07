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

CHANGED (2026-10-02, write_readme). Owner, 2026-10-02: "Can you also let it
create or edit a readme.txt just to document things? i meant that for all
agents". The conversation offers write_readme, the gated note tool of
survey_tools, when the survey has its readiness metadata folder (the
change records). The panel prints on the screen, the person types yes, and
the write is recorded as move_file records a move. A fill has no person at
the keyboard and never offers it.

CHANGED (2026-10-02, the [s] conversation screen). Owner, 2026-10-02: "in
the spawn agent, can you change the color of the 'Ask the agent a question
...' into someting else because i mix that up with the response". The
question is cyan. The reply comes under one dim label line "agent". The
styled screen renders the reply as ui.chat_reply does (markdown in a dim
panel). Owner: "I thought i have already fixed this with the previous
chats where the responses are more formatted see readiness and prep
chats". The plain screen puts the bar "│ " before each reply line and
removes the markers ** and backticks.

CHANGED (2026-10-02, stop one message). Owner, 2026-10-02: "how do i
escape when a run is onoing? lets say i have a question then i sent it to
the agent, and i dont like it to check it". A cut while the agent works on
a message cancels that message only. The conversation goes back to its
state before the message (the runner rewinds its chain), and the question
comes again.

CHANGED (2026-10-02, Escape stops one message). Owner, 2026-10-02: "can we
not use control C to stop one message can we use escape?". Escape makes
the cut, and Ctrl-C stops the run, at the question and while the agent
works (on Windows, Ctrl-C copies text and Ctrl-Break stops the run). The
rule of a second Ctrl-C within 2 seconds goes. The turn runs in a worker
thread, and the main thread watches the keys (escape_keys.py), so Escape
acts at once. A tool that runs at the Escape ends first, because a tool
can save a proposal. A tool that runs at a Ctrl-C also ends first, so that
each request gets its log row before the run stops. A second Ctrl-C stops
the run at once. After the cut, the worker cannot change the session,
the slots, the saved proposal or the request audit (the fence). A reply
that comes after the cut is discarded. The next message waits until the
request of the cut message ends, with one dim line (WAIT_LINE), and the
runner then rewinds its chain. With no terminal, the turn runs in the main
thread, and Ctrl-C stops the run.

CHANGED (2026-10-02, direct instruction). Owner, 2026-10-02: "it should
just do what i told it to do". A message offers the document tools only
when it asks for a look-up (asks_lookup). The person's message is the
basis of a revised proposal, so it counts as the evidence of the
questionnaire rule (ProposalDraftSession.person_basis).

CHANGED (2026-10-03, hotfix). Owner, 2026-10-03: "when i spawned an agent,
it just started readin g the questionnaire files and started doing the find
again? Thats wrong". talk accepts a missing find: with no saved find, the
conversation opens with the card facts and the columns of the card only
(card_find), and section_run runs no find and no read for [s]. The look-up
words lose "check" and "find", so "check the codes" offers no document tool.

CHANGED (2026-10-03, compare). Owner, 2026-10-03: "so i can ask it, can you
compare our estimates with the official report or ILOSTAT?". A message that
asks to compare or names a source (benchmark_tools.asks_compare: compare,
benchmark, official report, WDI, ILOSTAT) offers the comparison tools
(COMPARE_TOOLS), and the document tools too when it names a report and Doc
lists one. Another message does not offer them. A comparison request (a
word of compare or benchmark, benchmark_tools.compare_only) offers no submit
and no repair tool, because a comparison never changes the proposal. The
session is bound to the card (benchmark_tools.CardBinding), so ours is a
share of the card's result, and each recorded row goes into comparison.json
of the card's attempt.

CHANGED (2026-10-04, temporary variables and data questions). Owner,
2026-10-04: "also, it should be able to create a temporary variable, say i
asked the agent to crate an age variable by 0 - 14, 15 - 19 and 20 and
above, but it cannot do that". Every message offers make_variable with the
other data tools. A temporary variable lives in the memory of the session:
a cut message gives back the variables of the state before the message,
and a new conversation starts with none. On the minlaborage card the owner
asked "what is the minimum value of age who responded to s4aq1", and the
agent answered that the card does not report it. The owner: "NO i am just
asking, i want you to summarize the data". card-conversation.md now says
that a question about the data is answered with the data tools, and the
refusal of a document tool (NOT_ASKED) names the data tools too.

CHANGED (2026-10-04, lstatus fix A1). Owner, 2026-10-04: "the spawn agent
still ask what should the agent change, you need to do a deep review of
lstatus somethings wrong there". [s] on the lstatus card opens this
conversation too. Its payload is the LAB payload (section LAB), and its
find is extract_find: every question of the saved questionnaire extract and
the source columns of the card. The printed labor universe of the extract
goes into the evidence. The prompt adds the labor-status rules
(LSTATUS_TALK_PROMPT). A revised lstatus proposal becomes the current
attempt as for any card, and no automatic revision follows it
(lstatus_pilot._revision_context).

CHANGED (2026-10-05, option B): the payload of the lstatus card is the LS
payload (section LS), as for minlaborage and icls_v, and its find is the
find of the agent (section_run.run_agent, saved_find_of), with the source
columns of the card for an entry with no column. The conversation of an LS
card gets the column index of the assembled dataset in its evidence
(``column_index``), as the LS fill does. No automatic revision exists now:
lstatus_pilot.py is gone. extract_find stays for a direct call.

CHANGED (2026-10-04, code compare). Owner, 2026-10-04: "but sometimes we
will ask for variables outside the series, we need to ask that first, say,
the information requested ins not part of the stored series, do you want to
use tokens to read? it would be 30,000 tokens (say that)". Before any
request, code reads each message that gets the comparison tools
(asks_compare: a word of compare or benchmark, or a named source). When the
stored comparison of the card covers it (stored_compare.covers), one line
says so and nothing is sent. Otherwise the token question comes, with the input
tokens of this conversation's last request in the request log, or the size
of its opening when it has none (a dry session that sends nothing). Only a
yes sends the message.

CHANGED (2026-10-06, earlier years). Owner, 2026-10-06: "we need to have an
agent that can look at previous GLD years for that country, and so if we
ask, how did it harmonize in that year, then we can determine... so we can
look at the do file, and it can run a variable profile to determine waht
the variable is...". A message that asks about another year (a word of
EARLIER_WORDS, or a four-digit year in reach) offers the read-only tool
earlier_harmonization (earlier_years.py). Code runs one look-up before the
first request of such a message and adds the reply to the message as the
field ``earlier_year``, so a typical question costs one request. The key of
the look-up is recorded, so a repeat call of the agent is no progress. Under
the reply, one dim line names the source of each look-up (the year, the
do-file and the lines). An earlier-year message that names no source (WDI,
ILOSTAT, a report) is no comparison: it gets no comparison tool and no token
question, and a word of compare still takes away the submit tool. The fill
never gets the tool. The tool needs no typed yes, because it only reads.

CHANGED (2026-10-07, small [s] context): a conversation has two modes.
Owner, 2026-10-06, on the idea "question first, full context only for a
change": "yes, we need to fix that [s] code". Code picks the mode of each
message from its words (message_mode). A message that asks about the data,
the documents or a comparison opens **question mode**: the opening holds
the card facts, the column names, the document list and the message, the
prompt is the short card-question.md, and the tools are the data and
look-up tools with request_change. It holds no output schema, no contract
and no fill evidence. A message that asks to change the proposal opens
**change mode**: the full context of the fill, as before. When in doubt,
the mode is question mode. When the agent in question mode calls
request_change, the run asks the person to type yes, with the token
estimate of a change session, and only a yes sends the message again in
change mode. A change session stays in change mode. The stored comparison,
the token question, write_readme, Escape and the lstatus conversation work
in both modes.

CHANGED (2026-10-07, earlier years in both modes). The earlier years came
before the two modes. earlier_harmonization is a look-up, so question mode
offers it as change mode does: a message that asks about another year gets
the tool and the first look-up (the field ``earlier_year`` after the
message) in either mode. In question mode a word of compare takes away
request_change, as it takes away the submit tool in change mode. The
provider of the earlier years is the parameter ``earlier_provider``,
because ``earlier`` holds the messages of a question session.
"""
from __future__ import annotations

import contextlib
import copy
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sys
import textwrap
import threading
from typing import Any, Callable, Iterable, Iterator, Mapping
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import earlier_years  # noqa: E402
import escape_keys  # noqa: E402
import proposal_review  # noqa: E402
import readiness_chat  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402

TALK_PROMPT = HERE / "prompts" / "card-conversation.md"
# CHANGED (2026-10-04, lstatus fix A1): the rules of a labor-status route
# proposal, which the conversation of the lstatus card adds after the
# conversation rules. section-fill.md and card-conversation.md hold none of
# them.
LSTATUS_TALK_PROMPT = HERE / "prompts" / "card-conversation-lstatus.md"
LSTATUS = "lstatus"
# The strategies of the lstatus executor (proposal_executor.
# _SUPPORTED_STRATEGIES; a test keeps the two equal), in the order of the
# fill list, then the routes.
LSTATUS_STRATEGIES = ("verified_gld_variable_retained", "direct_copy",
                      "recode_or_standardize", "multi_question_construction")
TALK_AGENT_NAME = proposal_review.CONVERSATION_AGENT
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
README_TOOL = "write_readme"
# CHANGED (2026-10-02, the [s] conversation screen): the question is cyan,
# and the reply comes under the dim label AGENT_LABEL. The plain reply
# lines start with REPLY_BAR. MARKERS are the markdown markers that the
# plain screen removes.
QUESTION_COLOR = "c"
AGENT_LABEL = "agent"
REPLY_BAR = "│ "
MARKERS = re.compile(r"\*\*|`")
_BULLET = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
# CHANGED (2026-10-02, direct instruction): the words of a look-up request,
# in any case, at the start of a word. A message with one of them offers
# the document tools (DOCUMENT_TOOLS); another message does not.
# CHANGED (2026-10-03, compare): "check" and "find" are gone, because a
# common word opened the document tools, and "look" is "look up" ("look it
# up" too). Owner, 2026-10-03: "when i spawned an agent, it just started
# readin g the questionnaire files and started doing the find again? Thats
# wrong". They were ("look", "search", "find", "check", "questionnaire",
# "codebook", "page", "document"). LOOKUP_WORDS also holds the comparison
# words of benchmark_tools, which open the comparison tools.
# CHANGED (2026-10-03, landing of hotfix and compare): the hotfix dropped
# "check" and "find" too and kept "look" for any word that starts with it.
# The stack keeps the narrower "look up" of the compare build, so "this
# looks wrong" or "look at the card" offers no document tool.
DOCUMENT_WORDS = ("look up", "search", "questionnaire", "codebook", "page",
                  "document")
_LOOKUP = re.compile(r"\b(?:look(?:\s+(?:it|them|this|that))?\s*up|search|questionnaire"
                     r"|codebook|page|document)", re.IGNORECASE)
DOCUMENT_TOOLS = section_session.QuestionnaireToolProvider.TOOL_NAMES
# CHANGED (2026-10-03, compare): the words of a comparison request, the tools
# that only such a message gets, and the tools that it does not get.
COMPARE_WORDS = section_session.benchmark_tools.COMPARE_WORDS
LOOKUP_WORDS = (*DOCUMENT_WORDS, *COMPARE_WORDS)
COMPARE_TOOLS = section_session.benchmark_tools.COMPARE_TOOLS
CHANGE_TOOLS = frozenset({section_session.proposal_transport.TOOL_NAME,
                          section_session.proposal_transport.REPAIR_TOOL_NAME})
# CHANGED (2026-10-06, earlier years): the tool of another GLD year and the
# words of a message that asks for it. A four-digit year in reach also asks.
EARLIER_TOOL = earlier_years.TOOL
EARLIER_WORDS = earlier_years.EARLIER_WORDS
# CHANGED (2026-10-03, compare): the help line names the comparison words
# too. It was "The agent reads the documents only when your message asks it
# to (look, search, find, check, questionnaire, codebook, page, document).
# Esc stops this message."
# CHANGED (2026-10-06, earlier years): the help line names the earlier-year
# words too. It was "... and it compares with published figures only when
# your message asks it to (compare, ...). Esc stops this message."
TALK_HELP = ("The agent reads the documents only when your message asks it "
             "to (" + ", ".join(DOCUMENT_WORDS) + "), it compares with "
             "published figures only when your message asks it to ("
             + ", ".join(COMPARE_WORDS) + "), and it reads another GLD year "
             "only when your message names that year or asks for it ("
             + ", ".join(EARLIER_WORDS) + "). Esc stops this message.")
# CHANGED (2026-10-04, data questions): the refusal names the data tools.
# It was "... Answer from the card facts and the evidence of the first
# message, or say in one line that the answer needs a document."
# CHANGED (2026-10-04, checks): it names the two checks too. Owner,
# 2026-10-04: "ok do 1 and 2". It was "... the evidence of the first
# message and the data tools (...), or say ...".
NOT_ASKED = ("The person did not ask you to look in the documents in this "
             "message. Answer from the card facts, the evidence of the "
             "first message, the data tools (summarize_by, "
             "cross_tabulate_columns, make_variable, read_column_profiles) "
             "and the checks (count_where, household_check), or say in one "
             "line that the answer needs a document.")
NOT_ASKED_COMPARE = ("The person did not ask for a comparison in this message. "
                     "Answer from the card facts, or say in one line that the "
                     "answer needs a comparison.")
# CHANGED (2026-10-06, earlier years): the refusal of the earlier-year tool
# in a message that did not ask about another year. NOT_ASKED stays as it is.
NOT_ASKED_EARLIER = ("The person did not ask about another year in this "
                     "message. Answer from the card facts and the earlier_year "
                     "reply of an earlier message, or say in one line that the "
                     "answer needs another GLD year.")
COMPARE_ONLY = ("This message asks for a comparison, and a comparison never "
                "changes the proposal. Ask the person to send the change in a "
                "message of its own.")
# CHANGED (2026-10-02, stop one message).
CUT_LINE = ("Stopped. That message was not answered. The gateway may still "
            "bill the request that was cut.")
# CHANGED (2026-10-02, Escape stops one message): the dim line while the
# next message waits for the request of a cut message, and the key source
# of each message (None when stdin is not a terminal).
WAIT_LINE = "The stopped request still runs. This message waits until it ends."
KEYS: Callable[[], Any] = escape_keys.terminal_keys
# The state of a slot that a cut message gives back, and the draft fields.
_SLOT_FIELDS = ("submission_attempted", "repair_attempts", "_error_counts",
                "last_check_message", "no_valid_path_remaining",
                "consecutive_no_progress", "_evidence_reads")
_DRAFT_FIELDS = ("_draft", "_validation", "_revision")

# CHANGED (2026-10-07, small [s] context): the two modes of a conversation,
# the prompt and the tool of question mode, and the words of a change
# request. Owner, 2026-10-06: "yes, we need to fix that [s] code".
QUESTION_MODE = "question"
CHANGE_MODE = "change"
MODES = (QUESTION_MODE, CHANGE_MODE)
QUESTION_PROMPT = HERE / "prompts" / "card-question.md"
CHANGE_TOOL = "request_change"
MAX_REASON_CHARS = 200
# A change request names a change verb at the start of a clause: at the
# start of the message, after a sentence mark, or after a polite or joining
# word ("please", "can you", "and"). A change phrase ("should be",
# "instead") counts anywhere, but not in a message that starts with a
# question word. Every other message is a question.
CHANGE_VERBS = ("change", "set", "use", "recode", "replace", "revise", "fix",
                "correct", "map", "drop", "remove", "add", "switch", "swap",
                "assign", "treat", "exclude", "include", "update", "reverse",
                "build", "rebuild", "submit", "propose", "classify",
                "reclassify", "split", "merge")
CHANGE_PHRASES = ("should be", "must be", "needs to be", "need to be",
                  "has to be", "instead")
_CLAUSE_START = (r"(?:^|[.;:!?]\s+|\b(?:please|can you|could you|would you|"
                 r"will you|you should|i want you to|i'd like you to|"
                 r"i would like you to|let's|lets|then|and|also|just|now|so)"
                 r"\s+)")
_CHANGE_VERB = re.compile(_CLAUSE_START + r"(?:please\s+)?(?:"
                          + "|".join(CHANGE_VERBS) + r")\b",
                          re.IGNORECASE)
_CHANGE_PHRASE = re.compile(r"\b(?:" + "|".join(
    re.escape(phrase) for phrase in CHANGE_PHRASES) + r")\b", re.IGNORECASE)
_QUESTION_START = re.compile(
    r"\s*(?:what|why|how|which|who|whom|whose|where|when|is|are|was|were|"
    r"does|do|did|has|have|should|could|would|can|will|may|might|shall)\b",
    re.IGNORECASE)
# The typed yes after request_change (the token estimate of a change).
CHANGE_LINE = "The agent says that this message asks to change the proposal."
CHANGE_TOKENS = ("A change sends the full context of the card: about "
                 "{each:,} tokens a request, and this message allows up to "
                 "{limit} requests.")
CHANGE_TOKENS_UNKNOWN = ("A change sends the full context of the card. The "
                         "size of a request is not known, and this message "
                         "allows up to {limit} requests.")
CHANGE_YES = "Type yes to send the message as a change (Enter skips): "
CHANGE_NOTED = ("Noted. Code asks the person to type yes before a session "
                "that can change the proposal starts. End your turn now.")
QUESTION_ONLY = ("This session answers questions and cannot change the "
                 "proposal. When the message asks for a change, call "
                 "request_change.")


def asks_documents(message: Any) -> bool:
    """True when the message asks the agent to look in the documents: it
    holds a word of DOCUMENT_WORDS, in any case. Added (2026-10-03,
    compare); it was asks_lookup."""
    return bool(_LOOKUP.search(str(message or "")))


def asks_lookup(message: Any) -> bool:
    """True when the message asks for a look-up of either kind: a word of
    LOOKUP_WORDS (the documents or a comparison), in any case.

    CHANGED (2026-10-03, compare): the comparison words count too. The
    document tools follow asks_documents."""
    return asks_documents(message) or asks_compare(message)


def asks_compare(message: Any) -> bool:
    """True when the message asks to compare or names a source (Added
    2026-10-03, compare)."""
    return section_session.benchmark_tools.asks_compare(message)


def compare_only(message: Any) -> bool:
    """True when the message is a comparison request (Added 2026-10-03,
    compare)."""
    return section_session.benchmark_tools.compare_only(message)


def names_source(message: Any) -> bool:
    """True when the message names a source of a comparison: WDI, ILOSTAT,
    an official report or a report (Added 2026-10-06, earlier years)."""
    bench = section_session.benchmark_tools
    text = str(message or "")
    return bool(bench._SOURCE.search(text)) or bench.asks_report(text)


def asks_earlier(message: Any, earlier: Any) -> bool:
    """True when the message asks about another GLD year: a word of
    EARLIER_WORDS, or a four-digit year in reach (Added 2026-10-06, earlier
    years). With no provider, False."""
    return earlier is not None and earlier.asks(message)


def earlier_only(message: Any, earlier: Any) -> bool:
    """True when the message asks about another year and names no source.
    Such a message is no comparison request: it gets no comparison tool and
    no token question (Added 2026-10-06, earlier years)."""
    return asks_earlier(message, earlier) and not names_source(message)


def asks_change(message: Any) -> bool:
    """True when the message asks to change the proposal: a change verb at
    the start of a clause (CHANGE_VERBS), or a change phrase
    (CHANGE_PHRASES) in a message that does not start with a question word.
    Added (2026-10-07, small [s] context)."""
    text = str(message or "")
    if _CHANGE_VERB.search(text):
        return True
    return bool(_CHANGE_PHRASE.search(text)) and not _QUESTION_START.match(text)


def message_mode(message: Any) -> str:
    """The mode of one message (Added 2026-10-07, small [s] context).

    A change request (asks_change) opens change mode, with the look-up and
    compare tools that its words ask for (asks_lookup), as before. A
    comparison request (compare_only: a word of compare or benchmark) is a
    question, also with a change word, because a comparison never changes
    the proposal. Every other message is a question: when in doubt,
    question mode, and the agent can still ask for a change with
    request_change."""
    if compare_only(message) or not asks_change(message):
        return QUESTION_MODE
    return CHANGE_MODE


class MessageCut(Exception):
    """An Escape cut the agent's work on one message. The conversation is
    back at its state before the message (CardConversation.ask)."""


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
                 message: str,
                 readme: Callable[[Mapping[str, Any]], str] | None = None,
                 benchmark_card: Any = None,
                 mode: str = CHANGE_MODE,
                 earlier: Iterable[Mapping[str, Any]] | None = None,
                 earlier_provider: Any = None,
                 calc_ask: Callable[[list[str]], bool | None] | None = None,
                 **fill_options: Any) -> None:
        # CHECKER K7: the fill __init__ builds the runner and the opening at
        # its end, so the card facts and the message come first.
        # ``readme`` runs the gated write_readme (readme_tool); None offers
        # no note tool.
        # CHANGED (2026-10-07, small [s] context): ``mode`` is question or
        # change (talk picks it with message_mode). A direct build keeps the
        # change mode, the full context of before. ``earlier`` holds the
        # messages and replies of a question session that came before a
        # change session. ``change_requested`` holds the reason of a
        # request_change call of the current message.
        if mode not in MODES:
            raise section_session.SectionSessionError(
                "The conversation mode is invalid")
        self.mode = mode
        self.earlier = [{"person_message": str(item.get("person_message", "")),
                         "reply": str(item.get("reply", ""))}
                        for item in earlier or [] if isinstance(item, Mapping)]
        self.change_requested: str | None = None
        self._readme = readme
        # CHANGED (2026-10-06, earlier years): ``earlier_provider`` is the
        # provider of the earlier years (earlier_years.EarlierYears), or
        # None. It exists before the fill __init__, because _person_tools()
        # reads it there. ``_earlier_reply`` is the first look-up of the
        # current message, and ``_earlier_lines`` the source lines of its
        # look-ups. CHANGED (2026-10-07, earlier years in both modes): the
        # parameter was ``earlier``, which now holds the messages of a
        # question session.
        self._earlier_provider = earlier_provider
        self._earlier_reply: dict[str, Any] | None = None
        self._earlier_lines: list[str] = []
        # CHANGED (2026-10-02, Escape stops one message): the lock and the
        # fence of the worker thread. They exist before the fill __init__,
        # because the slots get _tell there. ``_pending`` holds the worker
        # and the chain mark of a cut message until settle(). ``_calls``
        # runs write_readme in the main thread during a watched turn.
        self._lock = threading.RLock()
        self._fenced = False
        # CHANGED (2026-10-07, calculation tool): ``calc_ask`` asks the
        # person a typed yes for a calculation with a calculation flag
        # (calc_asker), or None: then such code does not run. It exists
        # before the fill __init__, because _calc_person() reads it there.
        # ``_calc_lines`` holds the screen line of each calculation of the
        # current message.
        self._calc_ask = calc_ask
        self._calc_lines: list[str] = []
        self._pending: tuple[threading.Thread, Any] | None = None
        self._calls: escape_keys.MainCalls | None = None
        self.card_facts = dict(card_facts)
        self.card_attempt = str(card_attempt)
        self.message = _message_text(message)
        self._message_limit = MAX_TALK_REQUESTS
        self._asked = False
        self._lookup = asks_documents(self.message)
        # CHANGED (2026-10-03, compare): the card of the comparison tools, a
        # comparison request and the reads that the message allows.
        self._card_binding = benchmark_card
        # CHANGED (2026-10-06, earlier years): an earlier-year message with no
        # source gets no comparison tool.
        self._earlier_asked = asks_earlier(self.message, earlier_provider)
        self._compare = (asks_compare(self.message)
                         and not earlier_only(self.message, earlier_provider))
        self._compare_only = compare_only(self.message)
        self._reading = self._lookup
        super().__init__(review_feedback=None, **fill_options)
        if len(self.variables) != 1:
            raise section_session.SectionSessionError(
                "A card conversation has exactly one variable")
        # The request log names the attempt of the conversation.
        self.request_logger.attempt_id = f"{self.batch_id}-{self.variables[0]}"
        # CHANGED (2026-10-02, direct instruction): every tool of the
        # session; ask() offers the document tools only for a look-up. The
        # runner holds self.tools, so ask() changes that list in place.
        self._all_tools = list(self.tools)
        # The person's message is the basis of a revised proposal.
        for slot in self.slots.values():
            slot.draft.person_basis = True
        # CHANGED (2026-10-02, stop one message): True after a cut that the
        # runner cannot rewind; talk() then starts a new conversation.
        self.chain_lost = False
        if self.calc is not None:
            self.calc.show = self._calc_lines.append

    def _benchmark_card(self) -> Any:
        """The card that the comparison tools read (Added 2026-10-03,
        compare)."""
        return self._card_binding

    def _offers(self, name: Any) -> bool:
        """True when the current message offers the tool (CHANGED
        2026-10-03, compare: the comparison tools and the change tools)."""
        if name in DOCUMENT_TOOLS:
            return self._reading
        if name in COMPARE_TOOLS:
            return self._compare
        # CHANGED (2026-10-07, small [s] context): the submit and repair
        # tools only in change mode, and request_change only in question
        # mode; a comparison never changes the proposal.
        if name in CHANGE_TOOLS:
            return self.mode == CHANGE_MODE and not self._compare_only
        if name == CHANGE_TOOL:
            return self.mode == QUESTION_MODE and not self._compare_only
        # CHANGED (2026-10-06, earlier years): in both modes (2026-10-07).
        if name == EARLIER_TOOL:
            return self._earlier_asked
        return True

    def _set_message(self, message: str) -> None:
        """The message and what it offers: the document tools for a look-up,
        or for a comparison that names a listed report."""
        self.message = _message_text(message)
        self._lookup = asks_documents(self.message)
        # CHANGED (2026-10-06, earlier years): an earlier-year message with no
        # source is no comparison (earlier_only).
        self._earlier_asked = asks_earlier(self.message, self._earlier_provider)
        self._compare = (asks_compare(self.message)
                         and not earlier_only(self.message, self._earlier_provider))
        self._compare_only = compare_only(self.message)
        bench = getattr(self, "benchmark_tools", None)
        listed = bool(bench is not None and bench.reports)
        self._reading = self._lookup or (
            self._compare and listed
            and section_session.benchmark_tools.asks_report(self.message))

    def _prompt_text(self) -> str:
        """The fill rules, a blank line, then the conversation rules.

        CHANGED (2026-10-04, lstatus fix A1): the conversation of the
        lstatus card also gets the labor-status rules
        (LSTATUS_TALK_PROMPT) after a blank line: the two logics, the route
        order, the substitutes, the code alignment, the blank reading and the
        labor universe as the scope.

        CHANGED (2026-10-07, small [s] context): question mode gets the short
        prompt QUESTION_PROMPT only, with no fill rule."""
        if self.mode == QUESTION_MODE:
            return QUESTION_PROMPT.read_text(encoding="utf-8")
        text = (super()._prompt_text().rstrip("\n") + "\n\n"
                + TALK_PROMPT.read_text(encoding="utf-8"))
        if list(self.variables) == [LSTATUS]:
            text = (text.rstrip("\n") + "\n\n"
                    + LSTATUS_TALK_PROMPT.read_text(encoding="utf-8"))
        return text

    def _person_tools(self) -> list[dict[str, Any]]:
        """write_readme, when the conversation has a note tool.

        CHANGED (2026-10-06, earlier years): and earlier_harmonization, when
        the provider has a year in reach. ask() offers it only to a message
        that asks about another year, so another message pays no token for
        it. It only reads, so it stays out of GATED_TOOLS.

        CHANGED (2026-10-07, earlier years in both modes): the person tools
        come after _session_tools, so question mode gets it too."""
        tools = [] if self._readme is None else [readme_schema()]
        provider = self._earlier_provider
        if provider is not None and provider.offered():
            tools.append(provider.schema())
        return tools

    def _calc_person(self) -> bool:
        """Whether the person can type yes to a calculation flag (Added
        2026-10-07, calculation tool)."""
        return self._calc_ask is not None

    def _person_calc_ask(self, lines: list[str]) -> bool | None:
        """The typed yes of a flagged calculation, asked in the main thread
        (_main_call). After a cut the worker never asks, and None says no
        person, so nothing runs."""
        if self._calc_ask is None:
            return None
        try:
            return self._main_call(lambda: self._calc_ask(lines))
        except escape_keys.CallCancelled:
            return None

    @property
    def calc_lines(self) -> tuple[str, ...]:
        """The screen line of each calculation of the last message (Added
        2026-10-07, calculation tool)."""
        return tuple(self._calc_lines)

    def _session_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """The tools of the mode (Added 2026-10-07, small [s] context).
        Change mode keeps every tool of the fill. Question mode drops the
        submit and repair tools and adds request_change."""
        if self.mode != QUESTION_MODE:
            return tools
        return [*(tool for tool in tools if tool.get("name") not in CHANGE_TOOLS),
                change_schema()]

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """write_readme goes to the gated note tool; the rest to the fill.

        CHANGED (2026-10-02, direct instruction): a document tool that the
        message did not offer is refused, with no read.

        CHANGED (2026-10-02, Escape stops one message): a tool runs under
        the lock of the session, and after a cut (the fence) it does
        nothing. write_readme runs in the main thread (MainCalls), because
        it asks the person for a typed yes; it does not hold the lock."""
        if name == README_TOOL and self._readme is not None:
            with self._lock:
                if self.should_stop():
                    return self._stopped_reply()
            note = arguments if isinstance(arguments, Mapping) else {}
            try:
                result = str(self._main_call(lambda: self._readme(note)))
            except escape_keys.CallCancelled:
                return self._stopped_reply()
            except Exception as error:  # noqa: BLE001 - said, the card stays
                result = (f"write_readme failed: {type(error).__name__}: "
                          f"{error}")
            # Every tool of the session answers in JSON.
            return section_session._canonical_json(
                {"tool": README_TOOL, "result": result})
        # CHANGED (2026-10-07, calculation tool): run_calculation runs
        # outside the lock, because a flagged calculation asks in the main
        # thread, as write_readme does. A cut (the fence) kills the child.
        if name == section_session.CALC_TOOL and self.calc is not None:
            with self._lock:
                if self._fenced or self.should_stop():
                    return self._stopped_reply()
            self._tell(action="running a calculation")
            answer = self.calc.call(arguments, ask=self._person_calc_ask,
                                    cancelled=lambda: self._fenced)
            with self._lock:
                if self._fenced:
                    return self._stopped_reply()
                self._calc_progress(answer)
            return section_session._canonical_json({
                "tool": section_session.CALC_TOOL, "status": answer.status,
                "result": answer.text})
        with self._lock:
            if self._fenced:
                return self._stopped_reply()
            if not self._offers(name):
                if self.should_stop():
                    return self._stopped_reply()
                # CHANGED (2026-10-03, compare): the refusal names why.
                if name in DOCUMENT_TOOLS:
                    return self._refused(NOT_ASKED)
                # CHANGED (2026-10-06, earlier years).
                if name == EARLIER_TOOL:
                    return self._refused(NOT_ASKED_EARLIER)
                if name in COMPARE_TOOLS:
                    return self._refused(NOT_ASKED_COMPARE)
                if self._compare_only:
                    return self._refused(COMPARE_ONLY)
                # CHANGED (2026-10-07, small [s] context): question mode
                # refuses a submission or a repair, and change mode has no
                # request_change.
                if name in CHANGE_TOOLS:
                    return self._refused(QUESTION_ONLY)
                self._made_no_progress()
                return section_session.unknown_tool_reply(self.tools)
            # CHANGED (2026-10-07, small [s] context): request_change of
            # question mode.
            if name == CHANGE_TOOL and self.mode == QUESTION_MODE:
                return self._change_call(arguments)
            # CHANGED (2026-10-06, earlier years): in both modes (2026-10-07).
            if name == EARLIER_TOOL and self._earlier_provider is not None:
                return self._earlier_call(arguments)
            return super().dispatch(name, arguments)

    def _change_call(self, arguments: Any) -> str:
        """One request_change call: keep the reason line and stop the turn.
        talk() then asks the person for a typed yes. The reason holds the
        words of the agent only; the screen does not show it. Added
        (2026-10-07, small [s] context)."""
        if self.should_stop():
            return self._stopped_reply()
        self._tell(action="noting a change request")
        reason = arguments.get("reason") if isinstance(arguments, Mapping) else None
        reason = " ".join(str(reason or "").split())[:MAX_REASON_CHARS]
        self.change_requested = reason or "the message asks for a change"
        self._made_progress()
        return section_session._canonical_json(
            {"status": "noted", "rule": CHANGE_NOTED})

    def _earlier_call(self, arguments: Any) -> str:
        """One call of earlier_harmonization by the agent, under the lock. A
        new look-up is progress once; a refusal and a repeat are no
        progress (Added 2026-10-06, earlier years)."""
        if self.should_stop():
            return self._stopped_reply()
        self._tell(action="reading an earlier GLD year")
        try:
            answer = self._earlier_provider.dispatch(
                arguments, today=self.profiles, seen=self._evidence_reads)
        except Exception as error:  # noqa: BLE001 - one line, the talk goes on
            self._made_no_progress()
            return earlier_years.to_json({"status": "failed", "reason": (
                earlier_years.FAILED.format(error=type(error).__name__))})
        if answer.key is None:
            self._made_no_progress()
        else:
            self._record_evidence_key(answer.key)
        if answer.line:
            self._earlier_lines.append(answer.line)
        return answer.text

    def _earlier_first(self) -> "earlier_years.Answer | None":
        """The look-up that code runs before the first request of a message
        that asks about another year, or None (Added 2026-10-06, earlier
        years). A failure gives one line, and the message goes on."""
        if not self._earlier_asked or self._earlier_provider is None:
            return None
        self._tell(action="reading an earlier GLD year")
        try:
            return self._earlier_provider.first_call(
                self.message, self.variables[0], today=self.profiles,
                seen=self._evidence_reads)
        except Exception as error:  # noqa: BLE001 - one line, the talk goes on
            reply = {"status": "failed", "reason": earlier_years.FAILED.format(
                error=type(error).__name__)}
            return earlier_years.Answer(reply, earlier_years.to_json(reply), None, None)

    @property
    def earlier_lines(self) -> tuple[str, ...]:
        """The source line of each look-up of the last message (Added
        2026-10-06, earlier years)."""
        return tuple(self._earlier_lines)

    def _main_call(self, function: Callable[[], Any]) -> Any:
        """Run ``function`` in the main thread during a watched turn, else
        at once. A worker thread after the end of its turn gets
        CallCancelled, so it never asks the person."""
        calls = self._calls
        if calls is None:
            if threading.current_thread() is not threading.main_thread():
                raise escape_keys.CallCancelled()
            return function()
        return calls.run(function, cancelled=lambda: self._fenced)

    def _observe_request(self, record: Mapping[str, Any]) -> None:
        """The audit row of one request. After a cut, the row of the cut
        request exists (_log_cut_requests), so a late record is dropped.
        Added (2026-10-02, Escape stops one message)."""
        with self._lock:
            if self._fenced:
                return
            super()._observe_request(record)

    def _tell(self, **fields: Any) -> None:
        """The live line and the request count of the run. After a cut,
        the worker does not change them. The rows of the cut requests
        (_log_cut_requests in the main thread) still count, as before.
        Added (2026-10-02, Escape stops one message)."""
        with self._lock:
            if self._fenced \
                    and threading.current_thread() is not threading.main_thread():
                return
            super()._tell(**fields)

    def _opening_parts(self) -> list[tuple[str, Any]]:
        """The fill opening with its own message type, then the card facts
        and the message.

        CHANGED (2026-10-04, lstatus fix A1): the runtime part of the
        lstatus conversation lists the strategies that the lstatus executor
        runs (LSTATUS_STRATEGIES), the routes included. The fill list has no
        route strategy, so the prompt rule "use only the strategies in
        runtime.executable_strategies" would refuse every route.

        CHANGED (2026-10-05, hotfix of the strategy list): the fill list
        (section_session.executable_strategies) now holds the routes when
        the variable is a route variable. lstatus is not a route variable,
        so its conversation still gets LSTATUS_STRATEGIES here.

        CHANGED (2026-10-05, option B on the hotfix): lstatus is a route
        variable of the fill now (section_session.route_variables reads
        schema_catalog.CHAIN_VARIABLES). The LS fill list holds the routes,
        and runtime.route_variables of the lstatus conversation names
        lstatus. The conversation still gets LSTATUS_STRATEGIES here,
        because the lstatus executor runs no fixed value
        (proposal_executor._SUPPORTED_STRATEGIES).

        CHANGED (2026-10-07, small [s] context): question mode has its own
        short opening (_question_parts). Change mode adds
        ``earlier_messages`` before the message when a question session came
        before it."""
        if self.mode == QUESTION_MODE:
            return [*self._question_parts(), *self._earlier_part()]
        parts = []
        for key, value in super()._opening_parts():
            if key == "message_type":
                value = "card_conversation_task"
            elif key == "runtime" and list(self.variables) == [LSTATUS] \
                    and isinstance(value, Mapping):
                value = {**value,
                         "executable_strategies": list(LSTATUS_STRATEGIES)}
            parts.append((key, value))
        earlier = [("earlier_messages", self.earlier)] if self.earlier else []
        return [*parts, ("card", self.card_facts), *earlier,
                ("person_message", self.message), *self._earlier_part()]

    def _earlier_part(self) -> list[tuple[str, Any]]:
        """The first look-up of the message, when it asks about another
        year, as the last part of the opening (Added 2026-10-06, earlier
        years). CHANGED (2026-10-07, earlier years in both modes): a helper,
        so the opening of each mode ends with it."""
        if self._earlier_reply is None:
            return []
        return [(earlier_years.PART, self._earlier_reply)]

    def _question_parts(self) -> list[tuple[str, Any]]:
        """The opening of question mode: the card facts, the column names
        (one list), the document list, the request limit and the message.
        It holds no output schema, no contract and no fill evidence. Added
        (2026-10-07, small [s] context)."""
        documents = [{"document_id": key, "file": name}
                     for key, name in self._document_names.items()]
        return [
            ("message_type", "card_conversation_task"),
            ("agent", self.AGENT_NAME),
            ("section", self.section),
            ("mode", QUESTION_MODE),
            ("column_names", list(self.profiles.names)),
            *([("documents", documents)] if documents else []),
            ("runtime", {"request_limit": self.REQUEST_LIMIT}),
            ("card", self.card_facts),
            ("person_message", self.message),
        ]

    def _opening_text(self) -> str:
        """The opening message, as the fill builds it. The look-up of
        another year keeps the order of its parts, so its ``source`` comes
        first (Added 2026-10-06, earlier years)."""
        return "{" + ",".join(
            json.dumps(key) + ":" + (earlier_years.to_json(value)
                                     if key == earlier_years.PART
                                     else section_session._canonical_json(value))
            for key, value in self._opening_parts()) + "}"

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
        requests, at the limit of the message, or after a cut (the fence,
        added 2026-10-02, Escape stops one message)."""
        return (
            self._fenced
            or self.request_audit_failed
            or any(slot.accepted_persisted or slot.proposal_persisted
                   for slot in self.slots.values())
            or self.stalled
            or self.limit_reached
            # CHANGED (2026-10-07, small [s] context): request_change ends
            # the turn of question mode.
            or self.change_requested is not None
        )

    def _rehydrate(self) -> str:
        """The fill rule (an invalid draft held in memory stops it), else
        the opening with the current message.

        CHANGED (2026-10-02, Escape stops one message): after a cut, the
        worker gets the opening and the session forgets no read, because
        the fence sends no request."""
        with self._lock:
            if self._fenced:
                return self._opening_text()
            text = super()._rehydrate()
            if self.accepted:
                return text
            return self._opening_text()

    def _requests(self) -> int:
        try:
            return int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            return -1

    def ask(self, message: str, *, keys: Any = None,
            waiting: Callable[[], None] | None = None) -> str:
        """Send one message of the person and return the agent's reply.

        The first call sends the opening, which holds the first message. A
        later call sends {"message_type": "person_message", "text": ...}.
        Each call allows MAX_TALK_REQUESTS more requests.

        CHANGED (2026-10-02, direct instruction): the message offers the
        document tools only when it asks for a look-up (asks_lookup).

        CHANGED (2026-10-02, stop one message): a cut during the turn
        raises MessageCut. Each cut request gets one value-free log row,
        and the session and its slots go back to their state before the
        message, unless the runtime already accepted the proposal.

        CHANGED (2026-10-02, Escape stops one message): ``keys`` is the key
        source (escape_keys). With a key source, the turn runs in a worker
        thread, and Escape makes the cut at once. With None, the turn runs
        in this thread. A Ctrl-C goes up as a KeyboardInterrupt in both
        cases, and the session then does nothing more. A tool that runs
        at the Ctrl-C ends first, and each request gets its log row before
        the KeyboardInterrupt goes up (_stop_run). An error of the turn
        goes up in the same way (verifier round 2). The request of a cut
        message ends before the next message (settle, which calls
        ``waiting`` once when it must wait)."""
        self.settle(waiting)
        # CHANGED (2026-10-07, calculation tool): each message is a new turn
        # of run_calculation: its cap starts again.
        self._calc_lines.clear()
        if self.calc is not None:
            self.calc.new_turn()
        # CHANGED (2026-10-03, compare): the comparison tools and the change
        # tools follow the message too (_offers).
        self._set_message(message)
        self.tools[:] = [tool for tool in self._all_tools
                         if self._offers(tool.get("name"))]
        self._message_limit = self.observed_requests + MAX_TALK_REQUESTS
        self.consecutive_no_progress = 0
        # CHANGED (2026-10-07, small [s] context): a request_change of an
        # earlier message does not stop this one.
        self.change_requested = None
        try:
            self.runner.configure_limits(max_requests=MAX_TALK_REQUESTS,
                                         should_stop=self.should_stop)
        except (TypeError, ValueError) as error:
            raise section_session.SectionSessionError(
                "The model runner refused the required request limit."
            ) from error
        before = self._requests()
        # CHANGED (2026-10-06, earlier years): a message that asks about
        # another year gets the first look-up as the field earlier_year. Its
        # key counts after the saved state, so a cut message forgets it.
        self._earlier_lines = []
        first = self._earlier_first()
        self._earlier_reply = first.reply if first is not None else None
        if first is not None and first.line:
            self._earlier_lines.append(first.line)
        if self._asked:
            text = section_session._canonical_json(
                {"message_type": "person_message", "text": self.message})
            if self._earlier_reply is not None:
                text = ("{" + json.dumps(earlier_years.PART) + ":"
                        + earlier_years.to_json(self._earlier_reply) + "," + text[1:])
        else:
            text = self._opening_text()
        asked = self._asked
        mark = _chain_mark(self.runner)
        saved = self._saved_state()
        if first is not None and first.key is not None:
            self._evidence_reads.add(first.key)
        self._asked = True
        try:
            try:
                reply = self._turn(text, keys)
            except escape_keys.Escaped as escaped:
                self._cut(escaped.worker, asked, saved, mark)
                raise MessageCut() from None
        except MessageCut:
            raise
        except BaseException:
            # A Ctrl-C during the turn, or during the wait of a cut for a
            # tool. CHANGED (2026-10-02, verifier round 2): also an error
            # of the turn, for example a key read that fails. The worker can
            # still run then, so the fence stops it too, and the error goes
            # up as before.
            self._stop_run()
            raise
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

    def _turn(self, text: str, keys: Any) -> Any:
        """The reply of one turn: in this thread with no key source, else
        in a worker thread that escape_keys.watch watches."""
        if keys is None:
            return self.runner.run_turn(text, retry_text=self._rehydrate)
        self._calls = escape_keys.MainCalls()
        try:
            return escape_keys.watch(lambda: self._work(text), keys,
                                     calls=self._calls)
        finally:
            self._calls = None

    def _work(self, text: str) -> Any:
        """The turn in the worker thread. After a cut or a stop, each
        request that the log did not get gets its row when the turn ends."""
        try:
            return self.runner.run_turn(text, retry_text=self._rehydrate)
        finally:
            if self._fenced:
                with self._lock:
                    self._log_cut_requests()

    @contextlib.contextmanager
    def _held(self) -> Iterator[None]:
        """The lock of the session. The wait for it stops at a Ctrl-C."""
        while not self._lock.acquire(timeout=escape_keys.POLL_SECONDS):
            pass
        try:
            yield
        finally:
            self._lock.release()

    def _cut(self, worker: threading.Thread, asked: bool,
             saved: Mapping[str, Any], mark: Any) -> None:
        """An Escape cut the turn. The fence stops the worker at once: it
        starts no tool and no request. A tool that runs ends first (the
        lock). Then each cut request gets its row, and the state before the
        message comes back, unless the runtime accepted the proposal.
        settle() rewinds the chain after the worker ends, so a late reply
        cannot change the chain after the rewind. A Ctrl-C during the wait
        for the tool stops the run (ask calls _stop_run), and the fence
        stays."""
        self._fenced = True
        with self._held():
            self._log_cut_requests()
            accepted = self.accepted
            if not accepted:
                self._asked = asked
                self._restore(saved)
        rewind = not accepted and _can_rewind(self.runner, mark)
        self._pending = (worker, mark if rewind else None)
        self.chain_lost = not accepted and not rewind

    def _stop_run(self) -> None:
        """A Ctrl-C stopped the run. The fence acts at once: the worker
        starts no tool and no request. A tool that runs ends first (the
        lock), because the program ends after the stop, and the worker
        thread ends with it. Then each request that the log did not get
        gets its row. A second Ctrl-C during the wait for the tool goes up
        at once, and the request of that tool then gets no row.

        CHANGED (2026-10-02, verifier round 1): the stop waits for the
        lock. Before, it logged the rows only when the lock was free, so
        the request of a tool that ran at the Ctrl-C got no row.

        CHANGED (2026-10-02, verifier round 2): an error of the turn also
        stops the worker here. Before, a failed key read left the worker
        free, and its late reply saved a second attempt."""
        self._fenced = True
        with self._held():
            self._log_cut_requests()

    def settle(self, waiting: Callable[[], None] | None = None) -> None:
        """The end of a cut message: wait until its request ends (with one
        call of ``waiting`` when it must wait), give each cut request its
        row, rewind the chain to the mark, and lift the fence. A Ctrl-C
        during the wait goes up. Added (2026-10-02, Escape stops one
        message)."""
        if self._pending is None:
            return
        worker, mark = self._pending
        if worker.is_alive():
            if waiting is not None:
                waiting()
            while worker.is_alive():
                worker.join(escape_keys.POLL_SECONDS)
        with self._held():
            self._log_cut_requests()
            if mark is not None:
                _chain_rewind(self.runner, mark)
            self._pending = None
            self._fenced = False

    def _saved_state(self) -> dict[str, Any]:
        """The state that a cut message gives back: the evidence reads of
        the session, and the submission state and draft of each slot.

        CHANGED (2026-10-04, temporary variables): and the temporary
        variables of the session. A variable is never changed in place,
        so a copy of the dict is enough."""
        slots = {}
        for name, slot in self.slots.items():
            fields = {field: copy.deepcopy(getattr(slot, field))
                      for field in _SLOT_FIELDS if hasattr(slot, field)}
            draft = {field: copy.deepcopy(getattr(slot.draft, field))
                     for field in _DRAFT_FIELDS if hasattr(slot.draft, field)}
            slots[name] = (fields, draft)
        temporary = (dict(self.crosstab.temporary)
                     if self.crosstab is not None else {})
        return {"evidence_reads": set(self._evidence_reads), "slots": slots,
                "temporary": temporary}

    def _restore(self, saved: Mapping[str, Any]) -> None:
        """Put back the state of _saved_state. A slot that saved a
        proposal keeps its state, because its file exists."""
        self._evidence_reads = set(saved["evidence_reads"])
        # CHANGED (2026-10-07, small [s] context): a cut message asks for no
        # change.
        self.change_requested = None
        if self.crosstab is not None:
            self.crosstab.temporary = dict(saved.get("temporary") or {})
        self._request_made_progress = False
        self._request_stalled = False
        for name, (fields, draft) in saved["slots"].items():
            slot = self.slots[name]
            if slot.proposal_persisted or slot.accepted_persisted:
                continue
            for field, value in fields.items():
                setattr(slot, field, value)
            for field, value in draft.items():
                setattr(slot.draft, field, value)

    def _log_cut_requests(self) -> None:
        """One value-free log row, status "interrupted", for each request
        that the runner counted and the log did not get (a request that a
        cut stopped before its reply). The next message then passes the
        request audit. The row goes past the fence."""
        requests = self._requests()
        names = frozenset(tool.get("name") for tool in self._all_tools)
        while requests > self.request_logger.records \
                and not self.request_audit_failed:
            super()._observe_request(readiness_chat.request_record(
                request_no=self.request_logger.records + 1,
                status="interrupted", tool_names=names))


def _chain_mark(runner: Any) -> Any:
    """The chain mark of the runner, or None when it cannot rewind."""
    mark = getattr(runner, "chain_mark", None)
    return mark() if callable(mark) else None


def _chain_rewind(runner: Any, mark: Any) -> bool:
    """Rewind the runner to ``mark``. False when it cannot."""
    rewind = getattr(runner, "rewind", None)
    return bool(rewind(mark)) if callable(rewind) and mark is not None else False


def _can_rewind(runner: Any, mark: Any) -> bool:
    """True when the runner can rewind to ``mark``."""
    return mark is not None and callable(getattr(runner, "rewind", None))


def change_schema() -> dict[str, Any]:
    """The schema of request_change, the one tool of question mode that is
    not a data or look-up tool (Added 2026-10-07, small [s] context)."""
    return {
        "name": CHANGE_TOOL,
        "description": (
            "Say that the person's message asks to change the proposal. This "
            "session cannot change it. Code then asks the person to type yes "
            "before a session with the full context of the card starts. Give "
            "one line that names the change. Call it once, then end your "
            "turn. Never call it for a question."),
        "input_schema": {
            "type": "object",
            "properties": {"reason": {"type": "string", "minLength": 1,
                                      "maxLength": MAX_REASON_CHARS}},
            "required": ["reason"],
            "additionalProperties": False,
        },
    }


def readme_schema() -> dict[str, Any]:
    """The schema of write_readme, from survey_tools (one source)."""
    import survey_tools  # noqa: PLC0415 - Codes/readiness

    return next(tool for tool in survey_tools.tool_schemas()
                if tool["name"] == README_TOOL)


def readme_tool(survey: Path | str, screen: Any, *,
                pause: Callable[[], None] | None = None,
                resume: Callable[[], None] | None = None
                ) -> Callable[[Mapping[str, Any]], str] | None:
    """The gated write_readme of the conversation, or None.

    None when the survey has no readiness metadata folder: the change
    records live there, and a write with no record is refused. ``pause``
    stops the live line before the panel and the question, and
    ``resume`` starts it again after the answer.
    """
    import prep_paths  # noqa: PLC0415 - Codes/readiness
    import survey_tools  # noqa: PLC0415

    survey = Path(survey)
    metadata = (prep_paths.prep_folder(survey).parent
                / "harmonization-readiness" / "metadata")
    if not survey.is_dir() or not metadata.is_dir():
        return None
    tools = survey_tools.SurveyTools(survey, metadata_dir=metadata)

    def panel(title: str, lines: list[str]) -> None:  # noqa: ARG001
        screen.blank()
        for line in lines:
            screen.line(line, 4)

    def confirm(prompt: str) -> str:
        answer = screen.ask(prompt)
        if answer is None:
            screen.end_prompt_line()
            return ""
        return answer

    def write(arguments: Mapping[str, Any]) -> str:
        if pause is not None:
            pause()
        try:
            return tools.write_readme(
                str(arguments.get("text") or ""),
                str(arguments.get("mode") or "add"),
                str(arguments.get("folder") or ""),
                str(arguments.get("name") or ""),
                confirm=confirm, panel=panel)
        finally:
            if resume is not None:
                resume()

    return write


def calc_asker(screen: Any, *,
               pause: Callable[[], None] | None = None,
               resume: Callable[[], None] | None = None
               ) -> Callable[[list[str]], bool | None]:
    """The typed yes of a calculation with a calculation flag.

    Added (2026-10-07, calculation tool). The panel shows the code and its
    flags with the real characters (control characters as escapes, as
    ui.gate_confirm shows them). ``pause`` stops the live line before the
    panel and ``resume`` starts it again. The answer is True for a yes,
    False for another answer, and None at the end of input (no person)."""
    import ui  # noqa: PLC0415 - Codes/readiness

    def shown(line: str) -> str:
        return "".join(ch if ch == "\t" or ch.isprintable()
                       else repr(ch)[1:-1] for ch in str(line))

    def ask(lines: list[str]) -> bool | None:
        if pause is not None:
            pause()
        try:
            screen.blank()
            for line in lines:
                screen.line(shown(line), 4)
            answer = screen.ask("Type yes to run this calculation: ")
            if answer is None:
                screen.end_prompt_line()
                return None
            return ui.is_yes(answer)
        finally:
            if resume is not None:
                resume()

    return ask


def reply_lines(reply: str) -> list[str]:
    """The reply folded at the card width, one paragraph per line of the
    reply, with control characters removed. The transport text of a stopped
    session gives no line.

    CHANGED (2026-10-02, conversation reply): the markdown markers ** and
    backticks are removed, and a bullet line keeps its bullet. Its folded
    lines start two spaces in."""
    if str(reply).strip() == FINISHED:
        return []
    width = proposal_review.LINE_LIMIT - 6
    lines: list[str] = []
    for raw in str(reply).splitlines():
        text = MARKERS.sub("", proposal_review._terminal_text(raw)).rstrip()
        indent = "  " if _BULLET.match(text) else ""
        lines += (textwrap.wrap(text, width=width, subsequent_indent=indent)
                  if text.strip() else [""])
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    return lines


def panel_lines(reply: str, width: int) -> list[str] | None:
    """The reply as ui.chat_reply shows it: the markdown in a dim panel,
    as ANSI lines of ``width`` characters. None when rich is missing.
    Control characters are removed first. Added (2026-10-02, conversation
    reply)."""
    try:
        from rich.console import Console  # noqa: PLC0415
        import ui  # noqa: PLC0415 - Codes/readiness
    except ImportError:
        return None
    text = "\n".join(proposal_review._terminal_text(line).rstrip()
                     for line in str(reply).splitlines()).strip("\n")
    buffer = io.StringIO()
    console = Console(file=buffer, width=width, force_terminal=True,
                      color_system="standard", highlight=False, emoji=False,
                      legacy_windows=False)
    console.print(ui.reply_panel(text))
    return buffer.getvalue().rstrip("\n").split("\n")


def _show_reply(screen: Any, reply: str) -> None:
    """The reply under the dim label "agent". CHANGED (2026-10-02, the [s]
    conversation screen): the styled screen with the unicode glyphs shows
    the markdown panel of ui.chat_reply. Another screen shows the bar
    REPLY_BAR (dim when styled) before each folded line. Both keep
    REPLY_LINES lines and say how many more there are."""
    lines = reply_lines(reply)
    if not lines:
        return
    screen.dim(AGENT_LABEL, 4)
    panel = (panel_lines(reply, proposal_review.LINE_LIMIT - 4)
             if screen.styled and getattr(screen, "glyph_set", "") == "unicode"
             else None)
    if panel is not None and len(panel) > 2:
        body = panel[1:-1]
        for line in [panel[0], *body[:REPLY_LINES], panel[-1]]:
            screen.line(line, 4)
        hidden = len(body) - REPLY_LINES
    else:
        bar = screen.c("dim", REPLY_BAR.rstrip())
        for line in lines[:REPLY_LINES]:
            screen.line(f"{bar} {line}" if line else bar, 4)
        hidden = len(lines) - REPLY_LINES
    if hidden > 0:
        screen.dim(MORE_LINES.format(count=hidden), 4)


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
    find: Mapping[str, Any] | None,
    column_loader: Callable[[], Mapping[str, Any]] | None,
    runner_factory: Callable[..., Any] | None,
    screen: Any,
    status: Callable[..., None] | None,
    labor_universe: Mapping[str, Any] | None = None,
    before_turn: Callable[[], None] | None = None,
    after_turn: Callable[[], None] | None = None,
    readme: Callable[[Mapping[str, Any]], str] | None = None,
    column_index: bool = False,
    calc_ask: Callable[[list[str]], bool | None] | None = None,
) -> bool:
    """The conversation of one card. True when the runtime accepted a
    revised proposal: its attempt is then the current attempt. False when
    the person ended the conversation or a turn failed.

    An empty line or the end of input ends it. A message of more than 4,000
    characters gets one line and no request. A Ctrl-C at the question goes
    up. CHANGED (2026-10-02, stop one message): a cut while the agent works
    on a message cancels that message only (CUT_LINE), and the question
    comes again. CHANGED (2026-10-02, Escape stops one message): Escape
    makes the cut (KEYS gives the key source of each message). A Ctrl-C
    while the agent works goes up as a KeyboardInterrupt, and the rule of
    a second Ctrl-C goes. The next message waits until the request of the
    cut message ends, with the dim line WAIT_LINE. Another error ends the
    conversation with one line, and nothing is saved. ``readme`` is the
    gated note tool (readme_tool), or None.

    CHANGED (2026-10-03, hotfix): ``find`` None means that no find is held
    or saved. The conversation then opens with the card facts and the
    columns of the card only (card_find).

    CHANGED (2026-10-05, option B): ``column_index`` puts the column index
    of the assembled dataset into the evidence (a card of LS).

    CHANGED (2026-10-06, earlier years): talk makes the provider of the
    earlier years once (earlier_years.EarlierYears.for_survey). A message
    that asks about another year and names no source gets no token
    question. Under each reply, one dim line names the source of each
    look-up of another year."""
    section = str(section).upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", section):
        raise section_session.SectionSessionError("The section code is invalid")
    card_root = Path(card_attempt)
    session: CardConversation | None = None
    held: dict[str, Any] = {}
    # The session of a cut message whose request can still run.
    pending: CardConversation | None = None
    # CHANGED (2026-10-07, small [s] context): the messages and replies of a
    # question session, which a change session gets in its opening, and the
    # message that a typed yes sends again in change mode.
    earlier: list[dict[str, str]] = []
    again: str | None = None

    # CHANGED (2026-10-06, earlier years): the provider of the earlier years
    # of this survey (None when the folder name gives no country and year).
    # CHANGED (2026-10-07, earlier years in both modes): it was ``earlier``,
    # which now holds the messages of a question session. Every session of
    # either mode gets it.
    earlier_provider = earlier_years.EarlierYears.for_survey(survey)

    def start(text: str, mode: str, factory: Callable[..., Any] | None,
              **extra: Any) -> CardConversation:
        return _start(survey, payload, variable=variable, card_root=card_root,
                      section=section, find=find, message=text,
                      column_loader=column_loader, runner_factory=factory,
                      labor_universe=labor_universe, column_index=column_index,
                      mode=mode, earlier=earlier,
                      earlier_provider=earlier_provider, **extra)

    def dry_tokens(text: str, mode: str) -> int:
        """The opening size of a session of ``mode`` that sends nothing."""
        return stored_compare.dry_tokens(start(
            text, mode, stored_compare.dry_factory(), status=None, held={}))

    screen.dim(TALK_HELP)
    while True:
        if again is not None:
            # The typed yes after request_change: the same message, in a
            # change session, with no second question.
            message, again = again, None
            mode = CHANGE_MODE
        else:
            answer = screen.ask(TALK_QUESTION, color=QUESTION_COLOR)
            if answer is None:
                screen.end_prompt_line()
                return False
            message = answer.strip()
            # CHANGED (2026-10-04, lstatus fix A1, F5): a message with no
            # printable character (an Escape and Enter) ends the talk as an
            # empty line does. Before, it went to the agent as a paid message.
            if not proposal_review._terminal_text(message).strip():
                return False
            if len(message) > MAX_MESSAGE_CHARS:
                screen.mark("flag", TOO_LONG, whole=True)
                continue
            # CHANGED (2026-10-07, small [s] context): the mode of the
            # message. A change session stays in change mode.
            mode = message_mode(message)
            if session is not None and session.mode == CHANGE_MODE:
                mode = CHANGE_MODE
            # CHANGED (2026-10-04, code compare): a message that gets the
            # comparison tools (asks_compare: a word of compare or benchmark,
            # or a named source) goes through the stored comparison and the
            # token question first, so no look-up runs without a yes.
            # CHANGED (2026-10-06, earlier years): an earlier-year message that
            # names no source asks no token question (earlier_only).
            if asks_compare(message) and not earlier_only(message,
                                                          earlier_provider):
                # CHANGED (2026-10-07, cost): a message of the other mode
                # starts a new session (a change after questions), so its
                # estimate is the size of a dry session of its mode. It was
                # the size of the question session, which is too low.
                def estimate(text: str = message, kind: str = mode) -> int | None:
                    if session is not None and session.mode == kind:
                        return conversation_tokens(session)
                    return dry_tokens(text, kind)

                try:
                    allowed = stored_compare.gate(screen, card_root, variable,
                                                  message, estimate)
                except Exception as error:  # noqa: BLE001 - one line, and the card stays
                    screen.mark("fail", STOPPED.format(reason=_stop_reason(error)),
                                whole=True)
                    return False
                if not allowed:
                    continue
        try:
            if pending is not None:
                pending.settle(lambda: screen.dim(WAIT_LINE))
                pending = None
            carried: dict[str, Any] = {}
            if session is not None and session.mode != mode:
                # CHANGED (2026-10-07, small [s] context): a change after
                # questions starts a change session. It gets the earlier
                # messages and the temporary variables of the question
                # session.
                if session.crosstab is not None:
                    carried = dict(session.crosstab.temporary)
                session = None
            if session is None:
                session = start(message, mode, runner_factory, status=status,
                                held=held, readme=readme, temporary=carried,
                                calc_ask=calc_ask)
            if before_turn is not None:
                before_turn()
            reply = session.ask(message, keys=KEYS())
        except MessageCut:
            if session is None or not session.accepted:
                if after_turn is not None:
                    after_turn()
                pending = session
                if session is not None and session.chain_lost:
                    session = None
                screen.mark("flag", CUT_LINE, whole=True)
                continue
            # The runtime accepted the proposal before the cut. Its folder
            # exists, so the attempt gets its task.json and the new card
            # comes, as after a whole turn.
            reply = ""
        except Exception as error:  # noqa: BLE001 - one line, and the card stays
            if after_turn is not None:
                after_turn()
            screen.mark("fail", STOPPED.format(reason=_stop_reason(error)),
                        whole=True)
            return False
        if after_turn is not None:
            after_turn()
        _show_reply(screen, reply)
        # CHANGED (2026-10-06, earlier years): one dim source line for each
        # look-up of another year, so the person sees the source even when
        # the agent does not cite it.
        for line in getattr(session, "earlier_lines", ()) or ():
            screen.dim(line, 4)
        # CHANGED (2026-10-07, calculation tool): one dim line for each
        # calculation of the message.
        for line in getattr(session, "calc_lines", ()) or ():
            screen.dim(line, 4)
        if session.accepted:
            section_session.write_fill_task(
                held["attempt_root"], held["root"], payload, variable=variable,
                section=section, batch=session.batch_id,
                started_at=held["started_at"], agent=TALK_AGENT_NAME,
                fields={"conversation_of": card_root.name,
                        "human_review_feedback": message})
            screen.mark("done", REVISED.format(variable=variable), whole=True)
            return True
        if session.mode == QUESTION_MODE:
            if session.change_requested is not None:
                # CHANGED (2026-10-07, small [s] context): the typed yes,
                # with the token estimate of a change session. After a yes
                # the message goes into the opening of the change session,
                # so the earlier messages do not repeat it.
                try:
                    tokens = dry_tokens(message, CHANGE_MODE)
                except Exception as error:  # noqa: BLE001 - one line, and the card stays
                    screen.mark("fail", STOPPED.format(reason=_stop_reason(error)),
                                whole=True)
                    return False
                if change_question(screen, tokens):
                    again = message
                    continue
            shown = "" if str(reply).strip() == FINISHED else str(reply)
            earlier.append({"person_message": message, "reply": shown})
            if session.change_requested is not None:
                continue
        if session.stalled:
            screen.mark("flag", STALL_LINE.format(
                stalls=section_session.MAX_CONSECUTIVE_NO_PROGRESS), whole=True)
        elif session.limit_reached:
            screen.mark("flag", LIMIT_LINE.format(limit=MAX_TALK_REQUESTS),
                        whole=True)


def change_question(screen: Any, tokens: int | None) -> bool:
    """The typed yes after request_change (Added 2026-10-07, small [s]
    context). It names the tokens of one request of a change session. True
    only after a typed yes; Enter, any other answer and the end of input
    send nothing and say so (stored_compare.SKIPPED)."""
    screen.line(CHANGE_LINE)
    if tokens is not None and tokens > 0:
        each = max(1000, int(round(tokens / 1000.0)) * 1000)
        text = CHANGE_TOKENS.format(each=each, limit=MAX_TALK_REQUESTS)
    else:
        text = CHANGE_TOKENS_UNKNOWN.format(limit=MAX_TALK_REQUESTS)
    for piece in textwrap.wrap(text, width=78):
        screen.line(piece)
    answer = screen.ask(CHANGE_YES)
    if answer is None:
        screen.end_prompt_line()
        screen.dim(stored_compare.SKIPPED)
        return False
    if answer.strip().casefold() in {"y", "yes"}:
        return True
    screen.dim(stored_compare.SKIPPED)
    return False


def conversation_tokens(session: CardConversation) -> int:
    """The tokens of one request of a conversation: the input tokens of its
    last request in the request log, or the size of its opening when the log
    holds none (Added 2026-10-04, code compare)."""
    logger = session.request_logger
    logged = stored_compare.last_input_tokens(logger.path, agent=logger.agent,
                                              attempt_id=logger.attempt_id)
    if logged is not None:
        return logged
    system = section_session.prompt_for_tools(session._prompt_text(), session._all_tools)
    return stored_compare.opening_tokens(system, session._all_tools,
                                         session._opening_text())


def card_find(variable: str, proposal: Any,
              shared: Mapping[str, Any]) -> dict[str, Any]:
    """The find of a conversation with no saved find (Added 2026-10-03,
    hotfix): no question, and the source columns of the card proposal that
    the assembled dataset holds, in their order. The evidence then shows
    the profiles of these columns only."""
    names = {str(item.get("variable")) for item in shared.get("columns") or []
             if isinstance(item, Mapping)}
    sources = proposal.get("sources") if isinstance(proposal, Mapping) else None
    columns = list(dict.fromkeys(
        str(item.get("id")) for item in sources or []
        if isinstance(item, Mapping) and str(item.get("id")) in names))
    return {"questions": [],
            "shortlist": {variable: {"columns": columns, "question_ids": []}}}


def extract_find(variable: str, proposal: Any, shared: Mapping[str, Any],
                 extract: Mapping[str, Any]) -> dict[str, Any]:
    """The find of the conversation of a card whose agent has no find
    shortlist: the lstatus card (Added 2026-10-04, lstatus fix A1).

    It is card_find with every question of the saved questionnaire extract,
    in its order, and the layout variables of the extract. The evidence then
    holds the questions that the lstatus session had, the profiles of the
    source columns of the card, and the layout rows of those columns. The
    printed labor universe goes to the conversation as ``labor_universe``.
    Code builds it from saved files only; it never reads a document."""
    found = card_find(variable, proposal, shared)
    questions = [copy.deepcopy(dict(item))
                 for item in extract.get("questions") or []
                 if isinstance(item, Mapping)]
    found["questions"] = questions
    found["shortlist"][variable]["question_ids"] = list(dict.fromkeys(
        str(item.get("id")) for item in questions if item.get("id")))
    layout = extract.get("layout_variables")
    if isinstance(layout, list) and layout:
        found["layout_variables"] = copy.deepcopy(layout)
    return found


def _start(survey: Path | str, payload: Any, *, variable: str, card_root: Path,
           section: str, find: Mapping[str, Any] | None, message: str,
           column_loader: Callable[[], Mapping[str, Any]] | None,
           runner_factory: Callable[..., Any] | None,
           status: Callable[..., None] | None,
           labor_universe: Mapping[str, Any] | None,
           held: dict[str, Any],
           readme: Callable[[Mapping[str, Any]], str] | None = None,
           column_index: bool = False,
           mode: str = CHANGE_MODE,
           earlier: Iterable[Mapping[str, Any]] | None = None,
           temporary: Mapping[str, Any] | None = None,
           earlier_provider: Any = None,
           calc_ask: Callable[[list[str]], bool | None] | None = None,
           ) -> CardConversation:
    """Build the conversation at the first message: the payload checks of
    the fill (section_session.fill_inputs, CHECKER K7), the attempt folder
    name, the card facts and the session. No folder is made here; the slot
    makes it at acceptance.

    CHANGED (2026-10-03, hotfix): with ``find`` None, the find is
    card_find of the card proposal.

    CHANGED (2026-10-06, earlier years): ``earlier_provider`` is the
    provider of the earlier years that talk() made
    (earlier_years.EarlierYears), or None. It was ``earlier`` until
    2026-10-07 (earlier years in both modes).

    CHANGED (2026-10-07, small [s] context): ``mode`` and ``earlier`` go to
    the session (CardConversation). ``temporary`` holds the temporary
    variables of a question session that a change session takes over."""
    if find is not None:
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
    if find is None:
        find = card_find(variable, facts.get("proposal"), inputs.shared)
    held.update(attempt_root=attempt_root, root=root,
                started_at=datetime.now(timezone.utc).isoformat())
    # CHANGED (2026-10-03, compare): the card of the comparison tools. Its
    # result column is computed only when a share needs it.
    bench = section_session.benchmark_tools
    card = bench.CardBinding(
        root=card_root, variable=variable,
        values=bench.card_values(survey, payload, card_root, section=section,
                                 column_loader=column_loader))
    session = CardConversation(
        card_facts=facts, card_attempt=card_root.name, message=message,
        readme=readme, benchmark_card=card, mode=mode, earlier=earlier,
        earlier_provider=earlier_provider, calc_ask=calc_ask,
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
        # CHANGED (2026-10-02, document access): the document list of the
        # fill, so the conversation reaches the files of Doc/Technical.
        documents=inputs.documents,
        # CHANGED (2026-10-04, routes build, addition D): the decision order
        # of the chain, as in the fill.
        chain_check=section_session.chain_check_of(inputs.survey, find,
                                                   [variable]),
        # CHANGED (2026-10-05, option B): the column index of an LS card.
        column_index=column_index,
    )
    if temporary and session.crosstab is not None:
        session.crosstab.temporary = dict(temporary)
    return session
