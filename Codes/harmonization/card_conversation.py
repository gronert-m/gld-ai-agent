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
request_change, the run sends the message again in change mode at once
(CHANGED 2026-10-08: no typed yes; owner: "just send it!!!"). A change session stays in change mode. The stored comparison,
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

CHANGED (2026-10-08, no word triggers). Owner, 2026-10-08: "Agree let th
emodel judge by meaning not word rules. please no word triggers...", after
the word do-file started a look-up of an earlier year. Code reads no word
of the person's message to choose the tools, the mode or a look-up. Every
message gets the document tools, the comparison tools and, when a year is
in reach, earlier_harmonization. The agent decides what to read. Code runs
no look-up of an earlier year by itself. A conversation starts in question
mode, and the agent calls request_change for a change. The token question
of a comparison comes at the first comparison tool that the agent calls in
a message (``compare_ask``), not before the message. This change removes
DOCUMENT_WORDS, COMPARE_WORDS, LOOKUP_WORDS, EARLIER_WORDS, CHANGE_VERBS,
CHANGE_PHRASES, asks_documents, asks_lookup, asks_compare, compare_only,
names_source, asks_earlier, earlier_only, asks_change, message_mode, the
first look-up (the field ``earlier_year``) and the refusals NOT_ASKED,
NOT_ASKED_COMPARE, NOT_ASKED_EARLIER and COMPARE_ONLY.

CHANGED (2026-10-16, card log step 2). Owner, 2026-10-16: "Just log all
the chats, and maybe like a summary of the change from the proposal... Then
that should be also put in log", and after the mockup: "Ok maybe no need to
have an output for reason for change. Only the log". The screen and the
card do not change. talk writes the card events of the talk to the card
log (card_log.TalkLog): person_message for each typed message,
agent_reply for each reply (the full text, the tools of its requests and
their cost), and in change mode revision_submitted and revision_refused
for each submit or repair call and revision_accepted for the accepted
revision. The submit tool of change mode has the optional argument
reason_for_change, one sentence of the agent in the same request. The
session takes it out before the envelope check. A failed write prints one
dim line in the talk and never stops it.

CHANGED (2026-10-22, chat box). Owner, 2026-10-22: "like use the same
shortcuts as claduecode". On the terminal screen of a run, the message of
the talk is typed in the chat box of ui.ask_message, with the keys of
Claude Code (_talk_message). In the box, Ctrl+C clears the draft, so it no
longer stops the run at the question. Ctrl-C while the agent works still
stops the run, and Ctrl-Break stops it on Windows.

CHANGED (2026-10-27, the card agent). Owner, 2026-10-26: "When I have a
variable card agent, should be something like you, not like a, you know,
it's such a stiff agent." To the list of the design he said "Yes please":
one session with no modes, short status lines while the agent works, [s]
resolves an unresolved card, judgment calls are flags, and the agent never
ends with "ask me to add it". His rule: "Override that! I'm already telling
you what to do. Don't add a check on what I'm saying. I'm responsible for
harmonization, not you." So:

- One CardConversation serves the whole talk. Question mode, change mode,
  request_change, card-question.md, QUESTION_ONLY, CHANGE_SENT and
  CHANGE_NOTED are gone. The opening is the opening of the change session
  of before, with three changes in the talk only: the task instructions
  start with PERSON_LINE, the runtime rule of the fill about submissions
  and repairs (FILL_RULE) is TALK_RULE, and ``person_message_number``
  follows ``person_message``. A later message is {"message_type":
  "person_message", "number": n, "text": ...}.
- Each message allows MAX_TALK_REQUESTS requests, and the stop after 3
  requests with no progress holds. The slots have no budget of one
  submission and two repairs, and their progress rule is
  section_session.VariableAgentSession._failure_progress. Each message
  starts the slots, the lookup and report budgets of the comparison tools
  and the token question again. CHANGED (2026-10-27, check audit): the fill
  has no such budget either, so the flag talk_budget is gone.
- A message has no length cap. CHANGED (2026-10-27, check audit): the
  number MAX_MESSAGE_CHARS is gone with benchmark_compare.
- Each tool call prints one dim status line under the label "agent"
  (status_words), through the live line. When a reply of the agent holds
  its own line before its calls (the interim hook of the runner), that line
  shows in place of the lines of code.
- The submit tool takes ``reply`` as well as ``reason_for_change``. After
  the runtime accepts a proposal, the talk shows the reply, else the reason
  and the new limitations as bullets, then REVISED.
- Each typed message gets a number and its UTC date (``person_messages``).
  The slots then have a person, and a mark person_instruction "message n"
  is checked by proposal_transport._person_evidence.
- On an unresolved card, [s] starts the resolve turn at once, with no typed
  message: the opening holds ``resolve`` in place of the message, and the
  session has no person, so no part can carry the mark. CHANGED
  (2026-11-12, chat box first): [s] opens the chat box first, and an empty
  Enter in that first box starts the resolve turn (see below).
- A later [s] on the same variable in the same run gets the earlier turns
  in ``earlier_messages`` (_RECENT, in memory only).
- A card that waits for a parent can change: the submit runs, and the
  dependency check decides. The opening keeps ``waits_for``.
- The classification tool accepts every column of the assembled dataset.

CHANGED (2026-11-12, chat box first). Owner, 2026-11-12: "When I have a
card and there is no proposa, i spawn an agent and it doesnt let me ask a
question... it just auto-prompts for me". On an unresolved card, [s] now
opens the chat box first, as on every other card. A typed message is the
first message of the talk: it gets its number, the card log has its
person_message, and the opening holds the card facts with the reason and
the findings of the card. An empty Enter in this first box starts the
resolve turn of before (RESOLVE_LINE), and the end of input ends the talk
with nothing sent. The box says so (RESOLVE_QUESTION, RESOLVE_PLACEHOLDER).
In every later box an empty line ends the talk.

CHANGED (2026-10-27, do-file notes). Owner, 2026-10-27: "in the spawn agent,
I should be able to say, hey, add this comment on the do file. Not say or
log that it was done by me." The talk offers set_do_file_notes (NOTES_TOOL)
on every card with a variable folder. The agent writes each caveat of the
person, and the talk saves the notes of the variable after the message and
confirms each one in one line. The card shows them in NOTES, and the export
writes them as "* Note:" lines in the block of the variable, also in the
placeholder of a variable that is set to missing.

CHANGED (2026-11-12, talk transcript). Owner, 2026-11-12: "i want eveeything
in the loop recorded when i ask a question and it does several round of
calls, i want all the information sent back by the AI as instructions or
tools recorded somewhere. That should not consume extra tokens right". The
talk writes every step to one transcript file for each talk
(talk_transcript.TalkTranscript): the text that it sends, each reply of the
model with its tool calls, each tool answer, each request record, a cut,
the stops and the end. It makes no model request and changes no request.
The card log keeps its events; its agent_reply names the transcript file.
A failed write prints one dim line in the talk and never stops it.
"""
from __future__ import annotations

import contextlib
import copy
from datetime import datetime, timezone
import functools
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

import card_log  # noqa: E402
import earlier_years  # noqa: E402
import escape_keys  # noqa: E402
import override_rules  # noqa: E402 - Added (2026-11-04, the override question)
import proposal_review  # noqa: E402
import readiness_chat  # noqa: E402
import reply_rules  # noqa: E402 - Codes/readiness
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402
import talk_transcript  # noqa: E402 - Added (2026-11-12, talk transcript)
import theme  # noqa: E402 - Codes/readiness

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
# CHANGED (2026-11-14, a run that waits): one call of run_calculation waits
# at most CALC_WAIT_SECONDS. A calculation stops after
# CALC_HARD_LIMIT_SECONDS in all.
CALC_WAIT_SECONDS = 40
CALC_HARD_LIMIT_SECONDS = 120
# CHANGED (2026-10-27, the card agent): the talk has no length cap.
# CHANGED (2026-10-27, check audit): MAX_MESSAGE_CHARS (4,000) is gone. It
# stayed only for benchmark_compare.CompareSession, which is gone with
# compare_card.
TALK_QUESTION = ("Ask the agent a question or ask for a change (an empty line "
                 "ends the talk): ")
# The grey text of the empty chat box of the talk (ui.ask_message). Added
# (2026-10-22, chat box). On a terminal the box shows this text in place of
# TALK_QUESTION, so it keeps the rule that an empty message ends the talk.
TALK_PLACEHOLDER = ("Ask the agent about this card, or press Enter to end "
                    "the talk")
# CHANGED (2026-10-27, the card agent): TOO_LONG is gone with the cap.
LIMIT_LINE = "The agent used the {limit} requests of this message."
STALL_LINE = "The agent stopped after {stalls} requests with no progress."
# CHANGED (2026-10-27, the card agent): the words of the approved mockup. It
# was "Revised {variable} proposal received. Recalculating and updating the
# card...".
REVISED = "Applying the change..."
# Added (2026-11-14, card procedure): the short note that goes with each
# message of the person under the key "reminder", and the note that the
# runner adds after every PROCEDURE_NOTE_EVERY requests of one message.
REMINDER_NOTE = (
    "Reminder. Do only what this message asks. Plan first, in 2 to 4 lines. "
    "Use the card before any tool. For a small change, send a patch. Give "
    "the answer first.")
PROCEDURE_NOTE = (
    "Reminder. The person asked: \"{message}\".\n"
    "{plan}\n"
    "You used {used} of {limit} requests. If the plan is done, answer now.\n"
    "If it is not, say in one line what is left.")
PROCEDURE_PLAN = "Your plan was: \"{plan}\"."
PROCEDURE_NO_PLAN = "You wrote no plan before your first tool call."
PROCEDURE_NOTE_EVERY = 3
STOPPED = "The conversation stopped: {reason}."
# CHANGED (2026-10-27, the card agent): the dim line of the resolve turn of
# an unresolved card, the flag line when that turn ends with no accepted
# proposal, the first line of the task instructions of the talk, the
# runtime rule of the talk and the rule of the fill that it replaces, and
# the reference that code writes for a mark of a message of the person.
RESOLVE_LINE = "The agent starts on this card now. Esc stops it."
# The question and the grey text of the first chat box of an unresolved
# card. Added (2026-11-12, chat box first). Only in this box does an empty
# Enter start the resolve turn, so the two texts say that. Every other box
# keeps TALK_QUESTION and TALK_PLACEHOLDER.
RESOLVE_QUESTION = ("Ask the agent about this card, or press Enter and the "
                    "agent tries to resolve it: ")
RESOLVE_PLACEHOLDER = ("Ask the agent about this card, or press Enter and "
                       "the agent tries to resolve it")
RESOLVE_KEPT = ("The card stays unresolved. Type an instruction, or press "
                "Enter to end the talk.")
# Added (2026-11-14, go back to a card): the line after a message in which
# the agent queued an earlier card (go_to_card). The talk ends.
GO_LINE = ("The talk ends. The card of {variable} opens now. This card has no "
           "decision, and it shows again after that card.")
PERSON_LINE = ("A meaning, a mapping, a rule or a value that the person "
               "states is a source. Apply it.")
TALK_RULE = ("Each message of the person allows the requests in "
             "request_limit. Submit or repair as often as you need inside "
             "that limit. Three requests in a row with no progress stop the "
             "message.")
# CHANGED (2026-10-27, check audit): the rule of the fill that TALK_RULE
# replaces. It was "Each variable gets one submission and up to two
# repairs."
FILL_RULE = section_session.FILL_BUDGET_RULE
TALK_REFERENCE = "card talk of {date}, message {number}"
# The origins of an unresolved card (section_run._TALK_FROM and
# _NO_PROPOSAL). A model proposal with the status unresolved is one too. A
# card that waits for a parent is none.
UNRESOLVED_ORIGINS = frozenset({"no_source", "find_failed", "fill_failed",
                                "fill_stopped", "cannot_run"})
# The finding statuses of the card that the resolve turn gets as issues.
RESOLVE_STATUSES = frozenset({"fail", "blocked"})
# The mode of every message in the card log. The log keeps the field, so
# its readers do not change.
LOG_MODE = "change"
# The transport text of a turn that the session stopped. It is not shown.
FINISHED = "(the session has finished)"
README_TOOL = "write_readme"
# Added (2026-10-27, check audit): the folder under Work that keeps the
# change records of write_readme when the survey has no readiness metadata
# folder (readme_tool).
HARMONIZATION_RECORDS = "harmonization"
# CHANGED (2026-10-02, the [s] conversation screen): the question is cyan,
# and the reply comes under the dim label AGENT_LABEL. The plain reply
# lines start with REPLY_BAR.
# CHANGED (2026-10-15, reply style): the one question color of theme.py.
# MARKERS and _BULLET are gone: ui.plain_reply_lines removes the marks.
QUESTION_COLOR = theme.QUESTION_COLOR
AGENT_LABEL = "agent"
REPLY_BAR = "│ "
# Added (2026-10-28, card bullets): the rich styles of the list marks in the
# reply box of the card talk (panel_lines). They are the cyan "c" of the
# bullets of the card screen, which the console shows as blue. The other
# markdown styles stay ui.REPLY_STYLES, as in the chats.
LIST_MARK_STYLES = {"markdown.item.bullet": "cyan",
                    "markdown.item.number": "cyan"}
# CHANGED (2026-10-08, no word triggers): every message offers the document
# tools, the comparison tools and, when a year is in reach, the tool of
# another GLD year. The agent decides whether to read. The word lists
# DOCUMENT_WORDS, COMPARE_WORDS, LOOKUP_WORDS and EARLIER_WORDS are gone.
# Owner, 2026-10-08: "Agree let th emodel judge by meaning not word rules.
# please no word triggers...".
DOCUMENT_TOOLS = section_session.QuestionnaireToolProvider.TOOL_NAMES
COMPARE_TOOLS = section_session.benchmark_tools.COMPARE_TOOLS
CHANGE_TOOLS = frozenset({section_session.proposal_transport.TOOL_NAME,
                          section_session.proposal_transport.REPAIR_TOOL_NAME})
EARLIER_TOOL = earlier_years.TOOL
# CHANGED (2026-10-08, no word triggers): one neutral help line. It was
# "The agent reads the documents only when your message asks it to (look
# up, search, ...), it compares with published figures only when your
# message asks it to (compare, ...), and it reads another GLD year only
# when your message names that year or asks for it (do-file, ...). Esc
# stops this message."
TALK_HELP = ("The agent reads the documents, other GLD years and published "
             "figures when it judges them useful. Esc stops this message.")
# Added (2026-11-14, [s] on every card): the first box of each talk shows
# the tokens of one request (conversation_tokens).
TOKENS_LINE = "This talk uses the agent: about {tokens:,} tokens a request."
# Added (2026-11-14, [s] on every card): the talk on an automatic card and
# on a group card (talk_host). The words for the model go into the card
# facts, because the prompt files do not change.
MAP_TOOL = "set_code_map"
AUTOMATIC_WORDS = (
    "Code computes this variable from its parent with a template. The parent "
    "has its own card. To change this card, call set_code_map with a code of "
    "the template, or null for missing, for each parent code that you change. "
    "A parent code that you do not name keeps the code of the template.")
GROUP_WORDS = (
    "This card shows several variables. Find the variable that the message is "
    "about. If the message names none, say so in your reply and ask one short "
    "question.")



class _NoRequests:
    """The runner of the token figure: every call does nothing, so no
    request goes out (Added 2026-11-14)."""

    def __getattr__(self, _name: str) -> Callable[..., int]:
        return lambda *_args, **_kwargs: 0


def map_schema() -> dict[str, Any]:
    """The schema of the map tool of an automatic card (Added 2026-11-14)."""
    row = {"type": "object", "additionalProperties": False,
           "required": ["parent_code", "code"],
           "properties": {"parent_code": {"type": "string"},
                          "code": {"type": ["string", "null"]}}}
    return {"name": MAP_TOOL,
            "description": ("Set the code of this card for parent codes. Code "
                            "checks each code against the template labels."),
            "input_schema": {
                "type": "object", "additionalProperties": False,
                "required": ["map", "reason"],
                "properties": {"map": {"type": "array", "items": row},
                               "reason": {"type": "string"},
                               "reply": {"type": "string"}}}}
# CHANGED (2026-10-08, no word triggers): the refusals NOT_ASKED,
# NOT_ASKED_COMPARE, NOT_ASKED_EARLIER and COMPARE_ONLY are gone, because
# no word of the message takes a tool away. A no to the token question of a
# comparison refuses the comparison tools of that message.
COMPARE_DECLINED = ("The person said no to the comparison tools for this "
                    "message. Answer from the card facts, or say in one line "
                    "that the answer needs a comparison.")
# CHANGED (2026-10-02, stop one message).
CUT_LINE = ("Stopped. That message was not answered. The gateway may still "
            "bill the request that was cut.")
# CHANGED (2026-10-02, Escape stops one message): the dim line while the
# next message waits for the request of a cut message, and the key source
# of each message (None when stdin is not a terminal).
WAIT_LINE = "The stopped request still runs. This message waits until it ends."
KEYS: Callable[[], Any] = escape_keys.terminal_keys
# CHANGED (2026-10-08, s-start-speed): the start step from the Enter of a
# message to the build of its session (the payload checks, the card facts
# and the card values). The session then tells its own start steps
# (section_session.PREPARING_SESSION and the next ones). Owner report,
# 2026-10-08: "5 minutes later, it just showed EDU educat 7 talk wwaiting
# for the gateway, request 1".
PREPARING_CARD = "preparing the card"
# The state of a slot that a cut message gives back, and the draft fields.
# CHANGED (2026-10-27, the card agent): and the progress state of the talk.
_SLOT_FIELDS = ("submission_attempted", "repair_attempts", "_error_counts",
                "last_check_message", "no_valid_path_remaining",
                "consecutive_no_progress", "_evidence_reads", "_talk_lowest",
                "_talk_faults")
_DRAFT_FIELDS = ("_draft", "_validation", "_revision", "person_basis",
                 "person_messages")

# CHANGED (2026-10-27, the card agent): the two modes of a conversation are
# gone, with QUESTION_MODE, CHANGE_MODE, MODES, START_MODE, QUESTION_PROMPT
# (card-question.md), CHANGE_TOOL (request_change), CHANGE_SENT,
# CHANGE_NOTED and QUESTION_ONLY. The owner chose one session ("Yes
# please"). They came on 2026-10-07 (small [s] context).
# CHANGED (2026-10-27, the card agent): WAITS_CHANGE_RULE and
# WAITS_NO_CHANGE are gone. A card that waits can change: the submit runs,
# and the dependency check of the transport decides. WAITS_ROUTE is the way
# to the card of one parent, which the opening gives to the agent.
WAITS_ROUTE = ("To work on {name} first: stop this run with Ctrl+Break, run "
               "{command}, approve {name} on its card, then run this command "
               "again.")
# CHANGED (2026-10-16, card log step 2): the optional argument of the submit
# tool of change mode. The agent writes the reason in the request that
# submits the revision, so it costs no extra call.
SUBMIT_TOOL = section_session.proposal_transport.TOOL_NAME
# Added (2026-11-12, patch of the card proposal): the repair tool of the
# talk also takes a patch of the proposal of the card (base_revision 0).
# Owner, 2026-11-12: "Ok so lets add the patch thing".
REPAIR_TOOL = section_session.proposal_transport.REPAIR_TOOL_NAME
CARD_REVISION = section_session.proposal_transport.CARD_REVISION
PATCH_DESCRIPTION = (
    "Change a proposal with a small JSON Patch. Only add, replace and remove "
    "operations are accepted. base_revision 0 changes the proposal of the "
    "card. The base_revision of a repair_required answer repairs that draft. "
    "The runtime checks the result as it checks a whole proposal.")
REASON_FIELD = card_log.REASON_FIELD
REASON_SCHEMA = {
    "type": "string", "minLength": 1, "maxLength": 600,
    "description": (
        "Optional. One sentence that says why the proposal changes, from "
        "what the person said and the documents. No respondent value."),
}
# CHANGED (2026-10-27, the card agent): the optional words of the agent for
# the person, in the request that submits the revision.
REPLY_FIELD = "reply"
REPLY_SCHEMA = {
    "type": "string", "minLength": 1, "maxLength": 6000,
    "description": (
        "Optional. Your words for the person: the answer to the message, "
        "then one bullet for each change. The app shows them when the "
        "runtime accepts the proposal. No respondent value."),
}
# Added (2026-10-27, do-file notes). Owner, 2026-10-27: "in the spawn agent,
# I should be able to say, hey, add this comment on the do file. Not say or
# log that it was done by me... Let's say we have a missing variable. I want
# to add it a caveat in the do file as a note." The tool of the talk that
# sets the do-file notes of the variable, on every card with a variable
# folder. The notes take effect when the message ends, and a cut message
# gives back the notes of before. The talk saves them
# (proposal_review.save_do_file_notes) and confirms each change in one line.
NOTES_TOOL = "set_do_file_notes"
NOTES_SCHEMA = {
    "name": NOTES_TOOL,
    "description": (
        "Set the do-file notes of this variable. Each note becomes the "
        "comment line \"* Note: <note>\" in the block of the variable in the "
        "do-file, also in the placeholder of a variable that is set to "
        "missing, skipped or has no proposal. The card shows each note. Use "
        "this tool when the person asks to add, change or remove a comment, a "
        "caveat or a note in the do-file. Give the whole list after the "
        "change: keep each note of card.do_file_notes that the person did not "
        "ask to change or remove. Write each note with the meaning of the "
        "person, close to the words of the person. Name no person, and do not "
        "write \"by the reviewer\". A note holds no respondent value."),
    "input_schema": {
        "type": "object",
        "properties": {"notes": {
            "type": "array", "items": {"type": "string", "minLength": 1},
            "description": ("The do-file notes of the variable after the "
                            "change, in order. An empty list removes every "
                            "note.")}},
        "required": ["notes"],
        "additionalProperties": False,
    },
}
NOTE_ADDED = "The do-file gets this note: {note}"
NOTE_REMOVED = "The do-file no longer gets this note: {note}"
NOTES_FAILED = "The do-file notes were not saved: {reason}."
NOTES_NO_PERSON = ("Only a message of the person can ask for a do-file note. "
                   "Write your own judgment calls as limitations.")
NOTES_NOT_A_LIST = "notes must be a list of texts."
# Added (2026-11-14, change result): the request after an accepted change.
# The card loop runs the new attempt, then the agent reads the new result
# once and says what changed. The request offers no tool that changes the
# proposal, the map or the do-file notes.
CHANGE_RESULT = "change_result"
CHECK_RULE = ("The runtime accepted your change and ran the new attempt. "
              "\"result\" holds the new numbers that code computed: the "
              "counts and the COMPARE rows with the gap to the published "
              "figures. Check if the change did what the person asked. Then "
              "say in 2 to 4 lines what changed and how the numbers moved. "
              "Answer in text only and call no tool. You cannot change the "
              "proposal in this message.")
CHECK_BLOCKED = CHANGE_TOOLS | {MAP_TOOL, NOTES_TOOL, README_TOOL}
CHECK_REFUSED = "This message only reads the new result. It changes nothing."
CHECK_NO_REQUEST = ("The message has no request left, so the agent does not "
                    "read the new result.")
CHECK_FAILED = "The agent did not read the new result: {reason}."
# The keys of the card facts that the request holds: numbers that code
# computed, with no row of the data.
CHECK_KEYS = ("result_summary", "diagnostics", "checker_status")
# CHANGED (2026-10-27, the card agent): the turns of the last talk of each
# variable, {(survey, variable): [turn, ...]}. The next [s] on the same
# variable in the same run gets them in ``earlier_messages``. The dict lives
# in memory only, so a restart starts with no turns.
_RECENT: dict[tuple[str, str], list[dict[str, Any]]] = {}


def _names_text(names: Iterable[str]) -> str:
    """"a", "a and b" or "a, b and c", as approved_columns.names_text."""
    names = [str(name) for name in names]
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def waits_facts(names: Iterable[str], routes: Mapping[str, str]) -> dict[str, Any]:
    """The ``waits_for`` fact of the talk of a card that waits: the parents
    with no approval and one route line for each (WAITS_ROUTE). ``routes``
    maps a parent to the command that shows its card. Added (2026-10-20,
    the waiting cards)."""
    parents = [str(name) for name in names]
    return {"parents": parents,
            "route": " ".join(WAITS_ROUTE.format(name=name, command=routes[name])
                              for name in parents if name in routes)}


class MessageCut(Exception):
    """An Escape cut the agent's work on one message. The conversation is
    back at its state before the message (CardConversation.ask)."""


def _message_text(message: Any) -> str:
    """One message of the person: one character or more after a strip.

    CHANGED (2026-10-27, the card agent): no length cap. It held 1 to 4,000
    characters. Owner, 2026-10-26: "Don't add a check on what I'm
    saying."."""
    text = str(message or "").strip()
    if not text:
        raise section_session.SectionSessionError(
            "A message holds one character or more")
    return text


def _utc_date() -> str:
    """The UTC date of now, for example 2026-10-27 (Added 2026-10-27, the
    card agent). A test can replace it."""
    return datetime.now(timezone.utc).date().isoformat()


def resolve_facts(facts: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The ``resolve`` part of the opening of an unresolved card, or None.

    Added (2026-10-27, the card agent). Owner, 2026-10-26, to the list of
    the design: "Yes please" (on an unresolved card [s] resolves it). A card
    is unresolved when its origin is one of UNRESOLVED_ORIGINS, or when it
    holds a model proposal with the status unresolved. The issues are the
    card reason, the issue of each limitation of an unresolved proposal and
    the message of each finding with fail or blocked, once each, in that
    order. The card shows these texts, and they hold no respondent value."""
    if not isinstance(facts, Mapping):
        return None
    origin = facts.get("origin")
    proposal = facts.get("proposal")
    status = proposal.get("status") if isinstance(proposal, Mapping) else None
    # CHANGED (2026-10-27, the card agent marks): a card whose proposal
    # failed its local run (the local-failure card) is unresolved too. Its
    # safe failure text is the first issue (design section 5.3).
    failure = facts.get("local_failure")
    if origin not in UNRESOLVED_ORIGINS and not (origin is None
                                                  and status == "unresolved") \
            and not failure:
        return None
    issues: list[str] = []

    def add(text: Any) -> None:
        said = " ".join(proposal_review._terminal_text(text).split())
        if said and said not in issues:
            issues.append(said)

    add(failure)
    add(facts.get("reason"))
    if status == "unresolved":
        for item in proposal.get("limitations") or []:
            if isinstance(item, Mapping):
                add(item.get("issue"))
    for finding in facts.get("checker_findings") or []:
        if isinstance(finding, Mapping) and finding.get("status") in RESOLVE_STATUSES:
            add(finding.get("message"))
    if not issues:
        issues.append("The card has no proposal that runs.")
    return {"issues": issues}


def _card_tool(cards: Any, name: str) -> bool:
    """True when ``name`` is a read tool of the other cards of the run.
    CHANGED (2026-11-14, earlier cards): the names must be a set. A test
    that gives a mock as the session then gets no card tool."""
    names = getattr(cards, "names", None)
    return isinstance(names, (set, frozenset)) and name in names


class CardConversation(section_session.SectionFillSession):
    """The conversation with the agent of one card (B4b item 13).

    It is the fill session of one variable. The opening holds the parts of
    the fill opening, then the card facts (``card``) and the person's
    message (``person_message``). Each message allows MAX_TALK_REQUESTS
    requests and stops after 3 requests with no progress. The conversation
    gets no last-request notice (decision B4b-D19).

    CHANGED (2026-10-27, the card agent): one session serves the whole talk,
    with no modes. The slots have no budget of one submission and two
    repairs. Each typed message gets a number and its UTC
    date. ``resolve`` (resolve_facts) starts the resolve turn of an
    unresolved card with no typed message (``message`` None). ``earlier``
    holds the turns of the last talk of the card (_RECENT)."""

    # CHANGED (2026-10-08): [s] keeps run_calculation; the find and the fill
    # do not (section_session.SectionFillSession.CALC_MOUNTED).
    CALC_MOUNTED = True
    # CHANGED (2026-10-27, the card agent marks): the output schema of the
    # talk keeps the code-only operation shapes, with the line "use it only
    # when the person asks for it" (section_session.talk_schema).
    CODE_ONLY_SHAPES = True

    REQUEST_LIMIT = MAX_TALK_REQUESTS
    LAST_REQUEST_NOTICE = False
    # Added (2026-11-14, Fill procedure): the talk has its own steps, so its
    # prompt does not hold the steps of a Fill batch.
    FILL_PROCEDURE = False
    AGENT_NAME = TALK_AGENT_NAME
    # Added (2026-11-14, card procedure): the prompt holds the card
    # procedure, so each message gets REMINDER_NOTE and the runner gets
    # PROCEDURE_NOTE. A session with no card procedure sets it to False.
    CARD_PROCEDURE = True
    # Added (2026-11-12, session record): the talk writes its own
    # transcript (talk-transcripts), so it gets no session file.
    SESSION_RECORD = False
    # Added (2026-11-14, earlier cards): the read tools of the other cards
    # of the run (general_tools.TalkCards), or None. __init__ sets it. The
    # class value serves a session that a test makes with no __init__.
    _cards: Any = None
    # Added (2026-11-14, change result): True during the request after an
    # accepted change (check_change).
    _checking = False

    def _request_limit(self) -> int:
        """Each message keeps MAX_TALK_REQUESTS, also on a JOB card. Added
        (2026-10-08, JOB fill of 20): the JOB fill gets 20, but [s] does
        not (owner: "20 for JOB only")."""
        return MAX_TALK_REQUESTS

    def __init__(self, *, card_facts: Mapping[str, Any], card_attempt: str,
                 message: str | None,
                 readme: Callable[[Mapping[str, Any]], str] | None = None,
                 benchmark_card: Any = None,
                 earlier: Iterable[Mapping[str, Any]] | None = None,
                 earlier_provider: Any = None,
                 calc_ask: Callable[[list[str]], bool | None] | None = None,
                 compare_ask: Callable[[int | None], bool | None] | None = None,
                 talk_log: Any = None,
                 waits_for: Mapping[str, Any] | None = None,
                 resolve: Mapping[str, Any] | None = None,
                 do_file_notes: Iterable[str] | None = None,
                 override_ask: Callable[[Mapping[str, Any]], tuple[str, list[str]]]
                 | None = None,
                 override_receipt: Iterable[Mapping[str, Any]] | None = None,
                 transcript: Any = None,
                 cards: Any = None,
                 host: Mapping[str, Any] | None = None,
                 **fill_options: Any) -> None:
        # Added (2026-11-14, [s] on every card): the card that the talk
        # hosts in place of one card of an agent variable (talk_host), or
        # None. An automatic card gets the map tool and no submit tool.
        self.host = dict(host) if host is not None else None
        self.code_map: dict[str, Any] | None = None
        # Added (2026-11-12, talk transcript): the transcript of the talk
        # (talk_transcript.TalkTranscript) or None. It exists before the
        # fill __init__, because the request observer reads it.
        self._transcript = transcript
        # Added (2026-11-14, earlier cards): ``cards`` gives the read tools of
        # the other cards of the run (general_tools.TalkCards), or None: then
        # the talk offers none. It exists before the fill __init__, because
        # _person_tools() reads it there.
        self._cards = cards
        # CHANGED (2026-10-27, do-file notes): ``do_file_notes`` is the list
        # of the do-file notes of the variable when the card has a variable
        # folder, else None: then the session offers no NOTES_TOOL. It
        # exists before the fill __init__, because _person_tools() reads it
        # there. The talk saves ``do_file_notes`` after each message.
        self.do_file_notes: list[str] | None = (
            [str(note) for note in do_file_notes] if do_file_notes is not None
            else None)
        # Added (2026-11-04, the override question): ``override_ask`` shows
        # the override question on the card and reads the answer
        # (override_question), or None: then a rule that a yes can set aside
        # gets the answer "none". ``override_receipt`` holds the override
        # entries of the receipt of the card attempt
        # (override_rules.receipt_overrides). ``override_stopped`` is True
        # after the end of input at the question: the message then stops.
        # They exist before the fill __init__, because the slots get them in
        # _update_slots and should_stop reads the flag.
        self._override_ask = override_ask
        self._override_receipt = tuple(dict(entry) for entry in override_receipt or ()
                                       if isinstance(entry, Mapping))
        self.override_stopped = False
        # CHECKER K7: the fill __init__ builds the runner and the opening at
        # its end, so the card facts and the message come first.
        # ``readme`` runs the gated write_readme (readme_tool); None offers
        # no note tool.
        # CHANGED (2026-10-27, the card agent): the parameter ``mode`` is
        # gone with the two modes. ``earlier`` holds the turns of the last
        # talk of this card: {"number", "at", "person_message", "reply"},
        # or {"resolve": True, "reply"} for a resolve turn. ``resolve`` is
        # the resolve part of an unresolved card (resolve_facts), and then
        # ``message`` is None for the first turn.
        # CHANGED (2026-10-20, the waiting cards): ``waits_for`` holds the
        # parents with no approval and the route to each (talk), or None.
        # CHANGED (2026-10-27, the card agent): the opening holds it, and a
        # change runs; the dependency check of the transport decides.
        self.waits_for = dict(waits_for) if isinstance(waits_for, Mapping) else None
        self.earlier = [_earlier_turn(item) for item in earlier or []
                        if isinstance(item, Mapping)]
        # The numbered messages of the person, {"number", "at"}: the
        # numbered turns of ``earlier``, then each typed message of this
        # session. ``_typed`` is True after the first typed message of this
        # session, and only then do the slots have a person.
        self.person_messages: list[dict[str, Any]] = [
            {"number": int(item["number"]), "at": str(item.get("at") or _utc_date())}
            for item in earlier or [] if isinstance(item, Mapping)
            and isinstance(item.get("number"), int)
            and not isinstance(item.get("number"), bool)]
        self._typed = False
        self.resolve = (dict(resolve) if isinstance(resolve, Mapping) and message is None
                        else None)
        self._readme = readme
        # CHANGED (2026-10-06, earlier years): ``earlier_provider`` is the
        # provider of the earlier years (earlier_years.EarlierYears), or
        # None. It exists before the fill __init__, because _person_tools()
        # reads it there. ``_earlier_lines`` holds the source lines of the
        # look-ups of the current message.
        self._earlier_provider = earlier_provider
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
        # CHANGED (2026-10-08, no word triggers): ``compare_ask`` asks the
        # token question of a comparison (talk builds it with
        # stored_compare.call_question), or None: then the comparison tools
        # run with no question, as in a direct build before. The question
        # comes at the first comparison tool of a message.
        # ``_compare_allowed`` is the answer of the current message: None
        # before the question, then True or False.
        self._compare_ask = compare_ask
        self._compare_allowed: bool | None = None
        self._pending: tuple[threading.Thread, Any] | None = None
        self._calls: escape_keys.MainCalls | None = None
        # CHANGED (2026-10-16, card log step 2): the card log of the talk
        # (card_log.TalkLog) or None, the reason_for_change of the last
        # submit call, and the cost and the tool names of the requests of
        # the current message and of the whole session. They exist before
        # the fill __init__, because the request observer reads them.
        self._talk_log = talk_log
        self.reason_for_change: str | None = None
        # CHANGED (2026-10-27, the card agent): the reply field of the last
        # submit call, the request whose own line of the agent came through
        # the interim hook, and True after the first status line of the
        # message (the label "agent" is then on the screen).
        self.change_reply: str | None = None
        self._interim_request: int | None = None
        # Added (2026-11-14, card procedure): the first own text of the
        # agent in this message, for PROCEDURE_NOTE.
        self._plan_text: str | None = None
        self.status_shown = False
        self._message_cost = _new_cost()
        self._session_cost = _new_cost()
        self._message_tools: list[str] = []
        self.card_facts = dict(card_facts)
        self.card_attempt = str(card_attempt)
        if message is None and self.resolve is None:
            raise section_session.SectionSessionError(
                "A card conversation needs a message or a resolve part")
        self.message: str | None = (_message_text(message)
                                    if message is not None else None)
        self.message_number: int | None = None
        # CHANGED (2026-11-02, the general agent): the limit of the session
        # (_request_limit). The card agent keeps MAX_TALK_REQUESTS.
        self._message_limit = self._request_limit()
        self._asked = False
        # CHANGED (2026-10-03, compare): the card of the comparison tools.
        self._card_binding = benchmark_card
        super().__init__(review_feedback=None, **fill_options)
        # CHANGED (2026-11-14, [s] on every card): a group card has one
        # slot for each member. The attempt id names the automatic variable
        # on an automatic card. Before, a talk had exactly one variable.
        if not self.variables or (len(self.variables) != 1
                                  and self._kind() != "group"):
            raise section_session.SectionSessionError(
                "A card conversation has exactly one variable")
        named = (self.host["variable"] if self._kind() == "automatic"
                 else self.variables[0])
        self.request_logger.attempt_id = f"{self.batch_id}-{named}"
        # CHANGED (2026-10-02, direct instruction): every tool of the
        # session. The runner holds self.tools.
        self._all_tools = list(self.tools)
        # CHANGED (2026-10-27, the card agent): the slots of the talk have
        # no budget of one submission and two repairs, and they have a
        # person only after a typed message (_update_slots).
        # CHANGED (2026-10-27, check audit): no slot has that budget now,
        # also in the fill, so the flag talk_budget is gone.
        self._update_slots()
        # Added (2026-11-12, patch of the card proposal): the proposal of
        # the card is the base of a patch (repair_variable_proposal with
        # base_revision 0). A card with no proposal gives no base.
        members = self.card_facts.get("members")
        for name, slot in self.slots.items():
            slot.draft.set_base(members[name].get("proposal")
                                if isinstance(members, Mapping) and name in members
                                else self.card_facts.get("proposal"))
        # CHANGED (2026-10-02, stop one message): True after a cut that the
        # runner cannot rewind; talk() then starts a new conversation.
        self.chain_lost = False
        if self.calc is not None:
            # CHANGED (2026-11-14, the line at once): the screen line of a
            # calculation shows when the calculation ends, before the reply.
            self.calc.show = self._calc_show
        # CHANGED (2026-10-27, the card agent): the own line of the agent
        # before its tool calls, when the runner has the hook.
        set_interim = getattr(self.runner, "set_interim", None)
        if callable(set_interim):
            try:
                set_interim(self._interim)
            except Exception:  # noqa: BLE001 - the lines of code then show
                pass
        # CHANGED (2026-11-12, talk transcript): the runner gives each reply
        # of the model and each tool answer to the transcript, when it has
        # the hook. Then the session writes its own first step.
        if self._transcript is not None:
            self._open_transcript()

    def _benchmark_card(self) -> Any:
        """The card that the comparison tools read (Added 2026-10-03,
        compare)."""
        return self._card_binding

    # -- the transcript ----------------------------------------------------

    def _transcribe(self, step: str, **fields: Any) -> None:
        """One step for the transcript of the talk, when the talk has one.
        The write never raises. Added (2026-11-12, talk transcript)."""
        transcript = getattr(self, "_transcript", None)
        if transcript is not None:
            transcript.write(step, **fields)

    def _open_transcript(self) -> None:
        """Set the transcript hook of the runner and write the step
        ``session``: the model, the system prompt and the tools, each in
        full with its hash and its length. ``model_steps`` is
        False for a runner with no hook: its replies and tool answers are
        then not in the file. Added (2026-11-12, talk transcript)."""
        try:
            hooked = False
            set_hook = getattr(self.runner, "set_transcript", None)
            if callable(set_hook):
                hooked = set_hook(self._transcript.runner_step) is True
            system = section_session.prompt_for_tools(self._prompt_text(),
                                                      self.tools)
            # CHANGED (2026-11-12, session record): the step also holds
            # the system prompt and each tool in full (session_fields).
            self._transcribe("session", **self._transcript.session_fields(
                session_attempt=self.request_logger.attempt_id,
                model=getattr(self.runner, "model", None), system=system,
                tools=self.tools, prompt_name=TALK_PROMPT.name,
                request_limit=MAX_TALK_REQUESTS, model_steps=hooked))
        except Exception:  # noqa: BLE001 - the talk runs with no transcript
            pass

    # -- the person ------------------------------------------------------

    def _references(self) -> tuple[str, ...]:
        """The reference text of each numbered message of the person, in
        order (TALK_REFERENCE). Added (2026-10-27, the card agent)."""
        return tuple(TALK_REFERENCE.format(date=item["at"], number=item["number"])
                     for item in self.person_messages)

    def _update_slots(self) -> None:
        """Give each slot the person of the talk: person_basis and the
        references of the numbered messages, after the first typed message
        of this session. In the resolve turn the slots have no person, so
        the fill rules apply and no part can carry the mark. Added
        (2026-10-27, the card agent). The message is the basis of a revised
        proposal (CHANGED 2026-10-02, direct instruction)."""
        person = self._typed
        references = self._references() if person else ()
        for slot in self.slots.values():
            slot.draft.person_basis = person
            slot.draft.person_messages = references
            # Added (2026-11-04, the override question): after a typed
            # message the draft runs the dry run of the talk and can ask the
            # override question. The resolve turn has no person, so it keeps
            # the handling of the fill.
            slot.draft.override_ask = (functools.partial(self._override_question, slot)
                                       if person else None)
            slot.draft.override_directed = (functools.partial(self._override_directed, slot)
                                            if person else None)
            slot.draft.override_held = self._override_receipt if person else ()
            slot.draft.runtime_strategies = (
                tuple(LSTATUS_STRATEGIES) if list(self.variables) == [LSTATUS]
                else tuple(section_session.executable_strategies(self.variables)))
            shared = getattr(self, "shared_payload", None)
            slot.draft.column_types = override_rules.column_kinds(shared)
            slot.draft.column_formats = override_rules.column_formats(shared)

    def _set_message(self, message: str) -> None:
        """The message of the current turn, with its number and its UTC
        date. CHANGED (2026-10-08, no word triggers): its words no longer
        choose the tools. CHANGED (2026-10-27, the card agent): the number
        and the date."""
        self.message = _message_text(message)
        number = max((item["number"] for item in self.person_messages),
                     default=0) + 1
        self.person_messages.append({"number": number, "at": _utc_date()})
        self.message_number = number
        self._typed = True
        self._update_slots()

    def _classification_allowed(self, column: str) -> bool:
        """Every column of the assembled dataset, as read_column_profiles
        accepts it, with no typed yes. Added (2026-10-27, the card agent).
        The fill accepts only the shortlisted columns."""
        return column in self.profiles.names

    # -- the prompt, the tools and the opening ----------------------------

    def _prompt_text(self) -> str:
        """The fill rules, a blank line, then the conversation rules.

        CHANGED (2026-10-04, lstatus fix A1): the conversation of the
        lstatus card also gets the labor-status rules
        (LSTATUS_TALK_PROMPT) after a blank line: the two logics, the route
        order, the substitutes, the code alignment, the blank reading and the
        labor universe as the scope.

        CHANGED (2026-10-15, reply style): the text ends with the shared
        block of reply rules (reply_rules.py). It replaces "Answer in plain
        text" of card-conversation.md. Owner, 2026-10-15: "They should share
        the same block I agree".

        CHANGED (2026-10-27, the card agent): one prompt for every message.
        The short prompt card-question.md of question mode is gone."""
        text = (super()._prompt_text().rstrip("\n") + "\n\n"
                + TALK_PROMPT.read_text(encoding="utf-8"))
        if list(self.variables) == [LSTATUS]:
            text = (text.rstrip("\n") + "\n\n"
                    + LSTATUS_TALK_PROMPT.read_text(encoding="utf-8"))
        return reply_rules.with_reply_rules(text)

    def _person_tools(self) -> list[dict[str, Any]]:
        """write_readme, when the conversation has a note tool.

        CHANGED (2026-10-06, earlier years): and earlier_harmonization, when
        the provider has a year in reach. It only reads, so it stays out of
        GATED_TOOLS. CHANGED (2026-10-08, no word triggers): every message
        offers it then."""
        tools = [] if self._readme is None else [readme_schema()]
        provider = self._earlier_provider
        if provider is not None and provider.offered():
            tools.append(provider.schema())
        # CHANGED (2026-10-27, do-file notes): set_do_file_notes, when the
        # card has a variable folder. It asks no typed yes: the talk confirms
        # each change in one line.
        if self.do_file_notes is not None:
            tools.append(copy.deepcopy(NOTES_SCHEMA))
        # Added (2026-11-14, earlier cards): the read tools of the other
        # cards of the run.
        if self._cards is not None:
            tools.extend(self._cards.schemas())
        return tools

    def _calc_person(self) -> bool:
        """Whether the person can type yes to a calculation flag (Added
        2026-10-07, calculation tool)."""
        return self._calc_ask is not None

    def _override_card(self, slot: Any) -> dict[str, Any]:
        """The card of an override record: the survey id, the variable, the
        card attempt and the place."""
        survey = str(getattr(slot.draft, "_expected_survey_id", None)
                     or getattr(self, "survey_id", None) or "unknown")
        # CHANGED (2026-11-14, final fixes): on a group card the card of the
        # record is the member of the slot, with the card attempt of that
        # member. Before, the record named the first member.
        variable, attempt = str(self.variables[0]), self.card_attempt
        members = (self.host.get("members") or {}) if self._kind() == "group" else {}
        name = next((key for key, item in self.slots.items() if item is slot), None)
        if name in members:
            variable, attempt = str(name), Path(members[name]).name
        return {"survey_id": survey[:200], "variable": variable,
                "attempt_id": attempt, "place": override_rules.PLACE}

    def _override_question(self, slot: Any, request: Mapping[str, Any]) -> str:
        """The override question of one draft, asked in the main thread
        (_main_call). The answer is "yes", "no" or "none".

        Added (2026-11-04, the override question). Owner, 2026-11-03: "do
        you want to override this rule? This is not recommended, but would
        you like to override this rule?" The transport calls it when a
        strategy rule of the contract is the only stop of a draft whose whole
        construction the person directed. The card names each rule in plain
        words and asks one question for all of them (override_question).
        The card log gets override_asked and override_answered. On yes the
        slot gets the answer record, which it saves as override.json in the
        new attempt. A worker after the end of its turn never asks: the
        answer is then "none". At the end of input the message stops
        (override_stopped)."""
        texts = [str(text) for text in request.get("texts") or []]
        notes = [str(note) for note in request.get("notes") or []]
        faults = [dict(fault) for fault in request.get("faults") or []]
        variable = str(self.variables[0])
        request_id = str(request.get("request_id"))
        card = self._override_card(slot)
        number = self.message_number or 1
        lines = override_rules.question_lines(texts)
        prompt = override_rules.ask_prompt(len(texts))
        self._log_override("override_asked", "code", override_rules.request_record(
            request_id=request_id, card=card, message_number=number, faults=faults,
            texts=texts, notes=notes, question=[*lines, prompt],
            held_sha256=str(request.get("held_draft_sha256"))))
        question = {"lines": lines, "prompt": prompt,
                    "after": override_rules.answer_lines(len(texts), variable)}
        answer, typed = "none", []
        if self._override_ask is not None:
            try:
                answer, typed = self._main_call(lambda: self._override_ask(question))
            except escape_keys.CallCancelled:
                answer, typed = "none", []
        record = override_rules.answer_record(
            request_id=request_id, card=card, message_number=number, answer=answer,
            typed=list(typed), faults=faults, notes=notes,
            person_words=self.message or "", reason=self.reason_for_change,
            new_attempt_id=slot.proposal_path.parent.name)
        self._log_override("override_answered", "person", record)
        slot.draft.override_record = record if answer == "yes" else None
        if answer == "none":
            self.override_stopped = True
        return answer

    def _override_directed(self, slot: Any, request: Mapping[str, Any]) -> None:
        """The override record of a change that the person directed in whole.

        Added (2026-11-14, early fixes). The transport applies such a change
        with no question. The record has the answer "directed" and no typed
        answer. The card log gets override_answered, and the slot saves the
        record as override.json in the new attempt, as after a yes."""
        record = override_rules.answer_record(
            request_id=str(request.get("request_id")), card=self._override_card(slot),
            message_number=self.message_number or 1, answer="directed", typed=[],
            faults=[dict(fault) for fault in request.get("faults") or []],
            notes=[str(note) for note in request.get("notes") or []],
            person_words=self.message or "", reason=self.reason_for_change,
            new_attempt_id=slot.proposal_path.parent.name)
        self._log_override("override_answered", "person", record)
        slot.draft.override_record = record

    def _log_override(self, event: str, actor: str, record: Mapping[str, Any]) -> None:
        """One override event of the card log. The event id of the answer
        comes from its request id, so the rebuilt event of override.json has
        the same id (card_log.override_event_id)."""
        log = self._talk_log
        if log is None:
            return
        parent = self.card_attempt
        # CHANGED (2026-11-14, final fixes): on a group card the event goes
        # to the card log of the member that the record names, as the
        # revision event of a group talk does.
        card = record.get("card") if isinstance(record.get("card"), Mapping) else {}
        members = (self.host.get("members") or {}) if self._kind() == "group" else {}
        name = card.get("variable")
        if name in members and name != log.variable:
            root = Path(members[name])
            log = card_log.TalkLog(log.survey, variable=name, section=log.agent,
                                   card_attempt=root)
            parent = root.name
        envelope: dict[str, Any] = {"attempt_id": self.request_logger.attempt_id,
                                    "parent": parent}
        if event == "override_answered":
            envelope["event_id"] = card_log.override_event_id(record.get("request_id"))
        log.write(event, actor, dict(record), **envelope)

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
        """Every tool of the fill. The submit tool gets the optional strings
        reason_for_change (Added 2026-10-16, card log step 2) and reply
        (Added 2026-10-27, the card agent). The other tools keep their
        bytes.

        CHANGED (2026-10-27, the card agent): question mode is gone, so no
        tool goes and request_change does not come."""
        # CHANGED (2026-11-12, patch of the card proposal): the repair tool
        # takes a patch of the proposal of the card too (with_card_patch).
        # CHANGED (2026-11-14, a run that waits): a calculation of the talk
        # waits at most 40 seconds for each answer and stops after 120
        # seconds in all. Its schema then takes the property action.
        calc_schema = None
        if self.calc is not None:
            self.calc.wait_seconds = CALC_WAIT_SECONDS
            self.calc.time_limit = CALC_HARD_LIMIT_SECONDS
            calc_schema = self.calc.schema()
        # CHANGED (2026-11-14, [s] on every card): an automatic card has no
        # submit tool and no repair tool. It has the map tool.
        if self._kind() == "automatic":
            tools = [tool for tool in tools
                     if tool.get("name") not in (SUBMIT_TOOL, REPAIR_TOOL)]
            tools.append(map_schema())
        return [with_talk_fields(tool) if tool.get("name") == SUBMIT_TOOL
                else with_card_patch(tool) if tool.get("name") == REPAIR_TOOL
                else calc_schema if calc_schema is not None
                and tool.get("name") == section_session.CALC_TOOL
                else tool for tool in tools]

    def _stop_calc(self) -> None:
        """End a calculation that still runs (Escape, Ctrl-C, the end of
        the message). Added (2026-11-14, a run that waits)."""
        stop = getattr(self.calc, "stop", None)
        if stop is not None:
            try:
                stop()
            except Exception:  # noqa: BLE001 - new_turn and the exit end it
                pass

    def _calc_show(self, line: str) -> None:
        """Print the screen line of a calculation at once through the live
        line. A session with no live line, or a cut message, keeps the line
        for the end of the message. Added (2026-11-14, the line at once)."""
        with self._lock:
            if self._fenced or self.status is None or not self._notice(line):
                self._calc_lines.append(line)

    def _opening_parts(self) -> list[tuple[str, Any]]:
        """The fill opening with its own message type, then the card facts
        and the message.

        CHANGED (2026-10-04, lstatus fix A1): the runtime part of the
        lstatus conversation lists the strategies that the lstatus executor
        runs (LSTATUS_STRATEGIES), the routes included. The lstatus executor
        runs no fixed value (proposal_executor._SUPPORTED_STRATEGIES).

        CHANGED (2026-10-27, the card agent): one opening for every talk,
        the opening of the change session of before, with three changes in
        the talk only. The task instructions start with PERSON_LINE. The
        runtime rule FILL_RULE is TALK_RULE. ``person_message_number``
        follows ``person_message``. The payload file keeps its bytes, so
        shared_payload_sha256 does not change. The resolve turn has
        ``resolve`` in place of the two message parts. A card that waits
        has ``waits_for`` after ``card``, and ``earlier_messages`` holds the
        turns of the last talk of the card."""
        parts = []
        for key, value in super()._opening_parts():
            if key == "message_type":
                value = "card_conversation_task"
            elif key == "tasks" and isinstance(value, Mapping):
                value = _talk_tasks(value)
            elif key == "runtime" and isinstance(value, Mapping):
                value = _talk_runtime(value, lstatus=list(self.variables) == [LSTATUS])
            parts.append((key, value))
        waits = [("waits_for", self.waits_for)] if self.waits_for is not None else []
        earlier = [("earlier_messages", self.earlier)] if self.earlier else []
        if self.message is None:
            asked = [("resolve", self.resolve)]
        else:
            asked = [("person_message", self.message),
                     ("person_message_number", self.message_number)]
            # CHANGED (2026-11-14, card procedure): the message gets the
            # short reminder of the procedure.
            if self.CARD_PROCEDURE:
                asked.append(("reminder", REMINDER_NOTE))
        return [*parts, ("card", self.card_facts), *waits, *earlier, *asked]

    # -- the tools of the talk ---------------------------------------------

    def status_words(self, name: str, arguments: Any) -> str:
        """The status line of one tool call: names of columns, documents
        and page numbers only, never a respondent value.

        Added (2026-10-27, the card agent). Owner, 2026-10-26, to the list
        of the design: "Yes please" (short status lines while the agent
        works). The live line keeps its own words (_action_words), so the
        fill keeps its bytes. A tool with no words of its own gets the words
        of the live line with a capital letter."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        # Added (2026-11-14, earlier cards): the line of a read of a card.
        if _card_tool(self._cards, name):
            return self._cards.status_words(name, arguments) or name

        def shown(value: Any) -> str | None:
            return str(value) if self._shown_name(value) else None

        def names(value: Any) -> list[str]:
            return [str(item) for item in value if self._shown_name(item)] \
                if isinstance(value, list) else []

        def document(value: Any) -> str:
            return self._document_names.get(str(value), "a document")

        if name == SUBMIT_TOOL:
            return "Submitting the revised proposal"
        if name == REPAIR_TOOL:
            # CHANGED (2026-11-12, patch of the card proposal).
            if _card_patch(arguments.get("base_revision")):
                return "Changing the proposal of the card"
            return "Repairing the revised proposal"
        if name == section_session.CROSSTAB_TOOL:
            columns = names(arguments.get("columns"))
            if len(columns) >= 2:
                return (f"Running a cross-tab of {columns[0]} by "
                        + " and ".join(columns[1:]))
            return "Running a cross-tab" + (f" of {columns[0]}" if columns else "")
        if name == section_session.SUMMARY_TOOL:
            column, by = shown(arguments.get("column")), shown(arguments.get("by"))
            return ("Summarizing " + (column or "a column")
                    + (f" by {by}" if by else ""))
        if name == "read_column_profiles":
            columns = names(arguments.get("columns"))
            return ("Reading the profile of " + _names_text(columns)) if columns \
                else "Reading the column profiles"
        if name == "search_questionnaire":
            ids = arguments.get("document_ids")
            if isinstance(ids, list) and len(ids) == 1:
                return f"Searching {document(ids[0])}"
            return "Searching the documents"
        if name == "read_questionnaire_pages":
            pages = arguments.get("pages")
            pages = [page for page in pages if isinstance(page, int)
                     and not isinstance(page, bool)] if isinstance(pages, list) else []
            where = document(arguments.get("document_id"))
            if not pages:
                return f"Reading {where}"
            import progress  # noqa: PLC0415

            word = "page" if len(pages) == 1 else "pages"
            return f"Reading {where}, {word} {progress.page_ranges(pages)}"
        if name == section_session.FILE_TOOL:
            where = document(arguments.get("document_id"))
            if arguments.get("search") is not None:
                return f"Searching {where}"
            part = arguments.get("part")
            if isinstance(part, int) and not isinstance(part, bool) and part > 1:
                return f"Reading part {part} of {where}"
            return f"Reading {where}"
        if name == "read_blocks":
            return f"Reading {document(arguments.get('document_id'))}"
        if name == section_session.CALC_TOOL:
            return "Running a calculation"
        if name == EARLIER_TOOL:
            return "Reading an earlier GLD year"
        if name == README_TOOL:
            return "Preparing a note"
        if name == NOTES_TOOL:
            return "Setting the do-file notes"
        if name == section_session.benchmark_tools.SEARCH_ILOSTAT_TOOL:
            return "Searching the ILOSTAT series"
        if name == section_session.benchmark_tools.SEARCH_WDI_TOOL:
            return "Searching the WDI indicators"
        words = self._action_words(name, arguments)
        return words[:1].upper() + words[1:]

    def _status(self, name: str, arguments: Any) -> None:
        """One dim status line for a tool call, unless the request of the
        call brought the own line of the agent (Added 2026-10-27, the card
        agent)."""
        if self._interim_request == self.observed_requests + 1:
            return
        try:
            words = self.status_words(name, arguments)
        except Exception:  # noqa: BLE001 - the line is only a display
            return
        self._status_lines(words)

    def _interim(self, text: str) -> None:
        """The interim hook of the runner: the own line of the agent before
        a group of tool calls, as dim status lines (Added 2026-10-27, the
        card agent). It runs in the thread of the turn."""
        lines = [line for line in str(text).splitlines() if line.strip()]
        if not lines:
            return
        with self._lock:
            if self._fenced:
                return
            self._interim_request = self.observed_requests + 1
            # CHANGED (2026-11-14, card procedure): the first text of the
            # message is the plan that PROCEDURE_NOTE repeats.
            if self._plan_text is None:
                self._plan_text = "\n".join(lines)
        for line in lines:
            self._status_lines(line)

    def _status_lines(self, text: str) -> None:
        """Print ``text`` as dim lines at 4 spaces through the live line,
        folded at the card width, after the label "agent" once in each
        message. A folded line starts under the first letter. Nothing goes
        to a file."""
        said = " ".join(proposal_review._terminal_text(text).split())
        # A session with no live line shows no status line, so the reply
        # keeps its own label.
        if not said or self.status is None:
            return
        with self._lock:
            if self._fenced:
                return
            if not self.status_shown:
                # The label counts as shown only when the live line took it.
                self.status_shown = self._notice(AGENT_LABEL)
                if not self.status_shown:
                    return
            for line in textwrap.wrap(said, width=proposal_review.LINE_LIMIT - 6,
                                      break_long_words=False,
                                      break_on_hyphens=False) or [said]:
                self._notice(line)

    def _notice(self, line: str) -> bool:
        """One dim notice at 4 spaces through the live line. A live line
        that takes no style gets the plain notice. False when the live line
        took neither, because the line is only a display. Added
        (2026-10-27, the card agent)."""
        try:
            self.status(notice=line, notice_style="dim", notice_indent=4)
            return True
        except TypeError:
            pass
        except Exception:  # noqa: BLE001 - the line is only a display
            return False
        try:
            self.status(notice=line)
            return True
        except Exception:  # noqa: BLE001 - the line is only a display
            return False

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        """write_readme goes to the gated note tool; the rest to the fill.

        CHANGED (2026-10-08, no word triggers): every message offers the
        document tools. The first comparison tool of a message asks the
        token question (_compare_yes) in the main thread, outside the lock,
        as write_readme asks. After a no, each comparison tool of the
        message gets COMPARE_DECLINED.

        CHANGED (2026-10-02, Escape stops one message): a tool runs under
        the lock of the session, and after a cut (the fence) it does
        nothing. write_readme runs in the main thread (MainCalls), because
        it asks the person for a typed yes; it does not hold the lock.

        CHANGED (2026-10-27, the card agent): each call that runs prints
        its status line first. Every tool is offered in every message, and
        request_change is gone. A submit or repair call goes to the slot
        with the card events (_revision_call), also on a card that waits.

        CHANGED (2026-10-27, the card agent marks): the status line of a
        comparison tool comes after the yes to the token question, and a no
        prints no status line. Before, a declined comparison still showed
        its line, for example "Searching the ILOSTAT series"."""
        # Added (2026-11-14, change result): the request after an accepted
        # change changes nothing.
        if self._checking and name in CHECK_BLOCKED:
            return self._refused(CHECK_REFUSED)
        offered = name in COMPARE_TOOLS \
            and any(tool.get("name") == name for tool in self.tools)
        with self._lock:
            if not (self._fenced or self.should_stop()) \
                    and not (offered and self._compare_allowed is not True):
                self._status(name, arguments)
        if name == MAP_TOOL and self._kind() == "automatic":
            with self._lock:
                if self._fenced or self.should_stop():
                    return self._stopped_reply()
                return self._map_call(arguments)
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
            # CHANGED (2026-11-14, a run that waits): the live line shows
            # the seconds and the last step. An answer "running" is no
            # progress and no stall, so wait calls do not stop the message.
            answer = self.calc.call(
                arguments, ask=self._person_calc_ask,
                cancelled=lambda: self._fenced,
                progress=lambda seconds, limit, step: self._tell(
                    action=f"running a calculation, {seconds:.0f} s of "
                           f"{limit:.0f} s, {step}"))
            with self._lock:
                if self._fenced:
                    return self._stopped_reply()
                if answer.status != "running":
                    self._calc_progress(answer)
            return section_session._canonical_json({
                "tool": section_session.CALC_TOOL, "status": answer.status,
                "result": answer.text})
        # CHANGED (2026-10-08, no word triggers): the token question of a
        # comparison comes at the first comparison tool that the session
        # offers in a message.
        if offered and self._compare_allowed is None:
            with self._lock:
                if self._fenced or self.should_stop():
                    return self._stopped_reply()
                tokens = self._compare_tokens()
            allowed = self._compare_yes(tokens)
            with self._lock:
                if self._fenced:
                    return self._stopped_reply()
                self._compare_allowed = allowed
                if allowed and not self.should_stop():
                    self._status(name, arguments)
        with self._lock:
            if self._fenced:
                return self._stopped_reply()
            if name in COMPARE_TOOLS and self._compare_allowed is False:
                if self.should_stop():
                    return self._stopped_reply()
                return self._refused(COMPARE_DECLINED)
            # Added (2026-11-14, earlier cards): a read of the other cards of
            # the run. It changes nothing.
            if _card_tool(self._cards, name):
                if self.should_stop():
                    return self._stopped_reply()
                try:
                    return self._cards.call(self, name, arguments)
                except Exception as error:  # noqa: BLE001 - the agent reads the cause
                    return self._refused(
                        f"{name} failed ({section_session._safe_error_type(error)}).")
            # CHANGED (2026-10-06, earlier years): earlier_harmonization.
            if name == EARLIER_TOOL and self._earlier_provider is not None:
                return self._earlier_call(arguments)
            # CHANGED (2026-10-27, do-file notes): set_do_file_notes.
            if name == NOTES_TOOL and self.do_file_notes is not None:
                return self._notes_call(arguments)
            # CHANGED (2026-10-16, card log step 2): a submit or repair call
            # writes its card events.
            if name in CHANGE_TOOLS:
                return self._revision_call(name, arguments)
            return super().dispatch(name, arguments)

    def _take_fields(self, arguments: Any) -> Any:
        """The submit arguments without reason_for_change and reply, which
        the envelope check would refuse. A text is kept in
        ``reason_for_change`` or ``change_reply``; another value is dropped.
        Added (2026-10-16, card log step 2) as _take_reason. CHANGED
        (2026-10-27, the card agent): and the field reply. The reply keeps
        its line breaks, because it holds bullets."""
        held = arguments
        if isinstance(held, str):
            try:
                held = json.loads(held)
            except ValueError:
                return arguments
        if not isinstance(held, Mapping) \
                or not ({REASON_FIELD, REPLY_FIELD} & set(held)):
            return arguments
        held = dict(held)
        if REASON_FIELD in held:
            value = held.pop(REASON_FIELD)
            text = " ".join(value.split()) if isinstance(value, str) else ""
            if text:
                self.reason_for_change = text
        if REPLY_FIELD in held:
            value = held.pop(REPLY_FIELD)
            if isinstance(value, str) and value.strip():
                self.change_reply = value.strip()
        return held

    def _revision_call(self, name: str, arguments: Any) -> Any:
        """One submit or repair call, under the lock. The call goes to the
        fill as before. Then revision_submitted, and for a refusal
        revision_refused, go to the card log. A call that the session
        stopped writes nothing. Added (2026-10-16, card log step 2)."""
        # CHANGED (2026-11-12, patch of the card proposal): a patch carries
        # reason_for_change and reply too.
        arguments = self._take_fields(arguments)
        log = self._talk_log
        at = card_log.utc_text(datetime.now(timezone.utc))
        try:
            reply = super().dispatch(name, arguments)
        except Exception as error:
            if log is not None:
                self._log_revision(log, name, arguments, at,
                                   card_log.refused_payload(name, error=error))
            raise
        if log is not None and card_log.revision_status(reply) != "stopped":
            self._log_revision(log, name, arguments, at,
                               card_log.refused_payload(name, reply))
        return reply

    def _log_revision(self, log: Any, name: str, arguments: Any, at: str,
                      refused: Mapping[str, Any] | None) -> None:
        attempt = self.request_logger.attempt_id
        envelope = {"attempt_id": attempt, "parent": self.card_attempt}
        payload = card_log.submitted_payload(name, arguments)
        # Added (2026-11-12, patch of the card proposal): the event says
        # that the call was a patch of the proposal of the card.
        if name == REPAIR_TOOL and isinstance(arguments, Mapping) \
                and _card_patch(arguments.get("base_revision")):
            payload[card_log.PATCH_FIELD] = card_log.PATCH_OF_CARD
        log.write("revision_submitted", "model", payload, at=at, **envelope)
        if refused is not None:
            log.write("revision_refused", "code", refused, **envelope)

    def _compare_tokens(self) -> int | None:
        """The tokens of one request of this conversation for the token
        question (conversation_tokens), or None when code cannot tell. Added
        (2026-10-08, no word triggers)."""
        try:
            return conversation_tokens(self)
        except Exception:  # noqa: BLE001 - the question then names no size
            return None

    def _compare_yes(self, tokens: int | None) -> bool:
        """The answer to the token question of a comparison: True after a
        typed yes, or with no question (compare_ask None). A cut gives False,
        and the person is not asked. Added (2026-10-08, no word triggers):
        the question came before the message, from its words."""
        if self._compare_ask is None:
            return True
        try:
            return self._main_call(lambda: self._compare_ask(tokens)) is True
        except escape_keys.CallCancelled:
            return False

    # CHANGED (2026-10-27, the card agent): _change_call is gone with
    # request_change. It noted the change and stopped the turn of question
    # mode, and on a card that waits it refused with WAITS_CHANGE_RULE.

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

    def _notes_call(self, arguments: Any) -> str:
        """One call of set_do_file_notes, under the lock (Added 2026-10-27,
        do-file notes). The list replaces the do-file notes of the session:
        the safe text of each note (proposal_review.clean_note), each once,
        in order. A new list is progress, and the same list is no progress.
        The resolve turn has no person, so it gets NOTES_NO_PERSON: a note
        comes only on the request of the person. Nothing goes to a file
        here; the talk saves the list after the message."""
        if self.should_stop():
            return self._stopped_reply()
        if not self._typed:
            return self._refused(NOTES_NO_PERSON)
        held = arguments
        if isinstance(held, str):
            try:
                held = json.loads(held)
            except ValueError:
                held = None
        notes = held.get("notes") if isinstance(held, Mapping) else None
        if not isinstance(notes, list) or not all(isinstance(note, str) for note in notes):
            return self._refused(NOTES_NOT_A_LIST)
        cleaned = list(dict.fromkeys(
            text for note in notes if (text := proposal_review.clean_note(note))))
        if cleaned == self.do_file_notes:
            self._made_no_progress()
        else:
            self.do_file_notes = cleaned
            self._made_progress()
        return section_session._canonical_json({
            "tool": NOTES_TOOL, "status": "set", "notes": cleaned,
            "result": ("The do-file gets these notes when this message ends. "
                       "The app shows each new note to the person.")})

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
            # CHANGED (2026-11-12, talk transcript): the record goes to the
            # transcript, also the late record of a cut request, which has
            # the tokens that the request used.
            self._transcribe("request", **dict(record),
                             **({"after_cut": True} if self._fenced else {}))
            if self._fenced:
                return
            super()._observe_request(record)
            # CHANGED (2026-10-16, card log step 2): the cost and the tools
            # of the request, for agent_reply and revision_accepted.
            self._count_request(record)
            # CHANGED (2026-11-14, card procedure): the procedure note.
            self._queue_procedure_note(record)

    def _queue_procedure_note(self, record: Mapping[str, Any]) -> None:
        """Queue PROCEDURE_NOTE for the next request after requests 3, 6 and
        9 of one message. The note goes only after a reply with tool calls,
        and only when the runner queues it (queue_note). A runner with no
        queue_note gets no note. Added (2026-11-14, card procedure)."""
        if not self.CARD_PROCEDURE or self.message is None:
            return
        if record.get("status") == "error" or not record.get("tool_calls"):
            return
        used = self.observed_requests - (
            getattr(self, "_message_limit", MAX_TALK_REQUESTS)
            - MAX_TALK_REQUESTS)
        if used <= 0 or used % PROCEDURE_NOTE_EVERY \
                or used >= MAX_TALK_REQUESTS:
            return
        queue = getattr(self.runner, "queue_note", None)
        if not callable(queue):
            return
        plan = (PROCEDURE_PLAN.format(plan=self._plan_text)
                if self._plan_text else PROCEDURE_NO_PLAN)
        note = PROCEDURE_NOTE.format(
            message=self.message, plan=plan, used=used,
            limit=MAX_TALK_REQUESTS)
        try:
            queue(note)
        except Exception:  # noqa: BLE001 - a runner that refuses gets none
            return

    def _count_request(self, record: Mapping[str, Any]) -> None:
        for spent in (self._message_cost, self._session_cost):
            spent["requests"] += 1
            for name in ("input_tokens", "output_tokens"):
                value = record.get(name)
                if isinstance(value, int) and not isinstance(value, bool) \
                        and value > 0:
                    spent[name] += value
        for name in record.get("tool_calls") or []:
            if isinstance(name, str) and name and name not in self._message_tools:
                self._message_tools.append(name)

    def message_cost(self) -> dict[str, Any]:
        """payload.cost of the requests of the last message (Added
        2026-10-16, card log step 2)."""
        return card_log.cost(logged_as=self.request_logger.attempt_id,
                             **self._message_cost)

    def session_cost(self) -> dict[str, Any]:
        """payload.cost of every request of the session (Added 2026-10-16,
        card log step 2)."""
        return card_log.cost(logged_as=self.request_logger.attempt_id,
                             **self._session_cost)

    @property
    def message_tools(self) -> tuple[str, ...]:
        """The tool names of the requests of the last message (Added
        2026-10-16, card log step 2)."""
        return tuple(self._message_tools)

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

    # CHANGED (2026-10-27, the card agent): _question_parts is gone with
    # question mode. It gave the short opening of card-question.md.

    @property
    def accepted(self) -> bool:
        """True when the runtime accepted the revised proposal, or when
        code accepted the map of an automatic card (CHANGED 2026-11-14)."""
        return self.code_map is not None \
            or any(slot.accepted_persisted for slot in self.slots.values())

    def _kind(self) -> str | None:
        return self.host.get("kind") if self.host is not None else None

    def _map_call(self, arguments: Any) -> str:
        """The map tool of an automatic card (Added 2026-11-14, [s] on
        every card). Code refuses a parent code that the card does not
        count and a code outside the labels of the template. A map that
        passes is the result of the talk (code_map)."""
        labels = {str(code) for code in self.host.get("labels") or {}}
        parents = {str(code) for code in self.host.get("parent_codes") or []}
        rows = arguments.get("map") if isinstance(arguments, Mapping) else None
        errors = []
        if not isinstance(rows, list) or not rows:
            errors.append("The map needs at least one row.")
        for row in rows if isinstance(rows, list) else []:
            row = row if isinstance(row, Mapping) else {}
            parent, code = str(row.get("parent_code")), row.get("code")
            if parent not in parents:
                errors.append(f"The parent has no code {parent}.")
            if code is not None and str(code) not in labels:
                errors.append(f"The code {code} is not a code of the template.")
        if errors:
            self.consecutive_no_progress += 1
            return section_session._canonical_json(
                {"status": "repair_required", "errors": errors})
        reason = arguments.get("reason")
        self.reason_for_change = reason.strip() if isinstance(reason, str) else None
        reply = arguments.get("reply")
        self.change_reply = reply.strip() if isinstance(reply, str) else None
        self.code_map = {
            "parent": self.host["parent"],
            "map": {str(row["parent_code"]): (None if row["code"] is None
                                              else str(row["code"]))
                    for row in rows}}
        return section_session._canonical_json({"status": "accepted"})

    @property
    def accepted_proposal(self) -> dict[str, Any] | None:
        """The proposal that the runtime accepted in this talk, or None
        (Added 2026-10-27, the card agent)."""
        for slot in self.slots.values():
            if slot.accepted_persisted and slot._accepted_proposal is not None:
                return dict(slot._accepted_proposal)
        return None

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
        added 2026-10-02, Escape stops one message). CHANGED (2026-10-27,
        the card agent): request_change no longer ends a turn."""
        return (
            self._fenced
            or self.request_audit_failed
            or any(slot.accepted_persisted or slot.proposal_persisted
                   for slot in self.slots.values())
            or self.stalled
            or self.limit_reached
            # Added (2026-11-04, the override question): the end of input
            # at the override question.
            or getattr(self, "override_stopped", False)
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
            if not self.accepted:
                text = self._opening_text()
            # CHANGED (2026-11-12, talk transcript): the text of the retry.
            self._transcribe("sent", kind="retry_after_lost_chain", text=text)
            return text

    def _requests(self) -> int:
        try:
            return int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            return -1

    def _new_message(self) -> None:
        """The start of a new message: the slots, the lookup and report
        budgets of the comparison tools, the token question, the reply and
        the status lines start again. Added (2026-10-27, the card agent)."""
        for slot in self.slots.values():
            slot.new_message()
        bench = getattr(self, "benchmark_tools", None)
        new = getattr(bench, "new_message", None)
        if callable(new):
            new()
        self._compare_allowed = None
        self.change_reply = None
        # Added (2026-11-04, the override question): a no holds for one
        # message, and the end of input at the question stops one message.
        self.override_stopped = False
        for slot in self.slots.values():
            slot.draft.override_declined = set()
        # CHANGED (2026-10-27, the card agent marks): the reason of the last
        # submit call starts again too. Before, the reason of a refused
        # submission of an earlier message showed with a later accepted
        # change and went into its revision_accepted.
        self.reason_for_change = None
        self._interim_request = None
        self._plan_text = None
        self.status_shown = False

    def ask(self, message: str | None, *, keys: Any = None,
            waiting: Callable[[], None] | None = None) -> str:
        """Send one message of the person and return the agent's reply.

        The first call sends the opening, which holds the first message. A
        later call sends {"message_type": "person_message", "number": n,
        "text": ...}. Each call allows MAX_TALK_REQUESTS more requests.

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
        ``waiting`` once when it must wait).

        CHANGED (2026-10-27, the card agent): ``message`` None is the
        resolve turn of an unresolved card. It is the first turn only, and
        its opening holds ``resolve``. A typed message gets its number. Each
        message starts the slots and the budgets again (_new_message).

        CHANGED (2026-11-02, the general agent): the limit of each message is
        _request_limit(), MAX_TALK_REQUESTS for the card agent, and a later
        message is _later_message(). The general agent has its own limit
        and adds the events of the chat to a later message."""
        limit = self._request_limit()
        self.settle(waiting)
        if message is None and (self._asked or self.resolve is None):
            raise section_session.SectionSessionError(
                "Only the first turn of an unresolved card has no message")
        # The state that a cut of this message gives back, before the
        # message gets its number.
        saved = self._saved_state()
        # CHANGED (2026-10-16, card log step 2): the cost and the tools of
        # this message start at zero.
        with self._lock:
            self._message_cost = _new_cost()
            self._message_tools = []
        # CHANGED (2026-10-07, calculation tool): each message is a new turn
        # of run_calculation: its cap starts again.
        self._calc_lines.clear()
        if self.calc is not None:
            self.calc.new_turn()
        if message is not None:
            self._set_message(message)
        self._new_message()
        self.tools[:] = list(self._all_tools)
        self._message_limit = self.observed_requests + limit
        self.consecutive_no_progress = 0
        try:
            self.runner.configure_limits(max_requests=limit,
                                         should_stop=self.should_stop)
        except (TypeError, ValueError) as error:
            raise section_session.SectionSessionError(
                "The model runner refused the required request limit."
            ) from error
        before = self._requests()
        self._earlier_lines = []
        if self._asked:
            # CHANGED (2026-11-14, card procedure): the message gets the
            # short reminder of the procedure.
            # CHANGED (2026-11-14, the general agent): _later_message gives
            # the dict, so the general agent adds the events of its chat.
            later = self._later_message()
            if self.CARD_PROCEDURE:
                later["reminder"] = REMINDER_NOTE
            text = section_session._canonical_json(later)
        else:
            text = self._opening_text()
        asked = self._asked
        # CHANGED (2026-11-12, talk transcript): the text that goes to the
        # model for this message, in full.
        self._transcribe("sent", kind="person_message" if asked else "opening",
                         number=self.message_number, text=text)
        mark = _chain_mark(self.runner)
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
        # CHANGED (2026-11-14, a run that waits): a calculation ends with
        # its message.
        self._stop_calc()
        # CHANGED (2026-11-12, talk transcript): the reply of the runner.
        self._transcribe("turn_end", reply="" if reply is None else str(reply))
        requests = self._requests()
        if requests - before > limit:
            raise section_session.SectionSessionError(
                f"The model runner exceeded the {limit}-request "
                "message limit.")
        if (self.request_audit_failed or requests <= before
                or self.request_logger.records != requests):
            raise section_session.SectionSessionError(
                "The value-free request audit is incomplete.")
        return "" if reply is None else str(reply)

    def check_change(self, result: Mapping[str, Any]) -> str | None:
        """The reply to one more request after an accepted change, or None
        when the message has no request left. None sends nothing.

        Added (2026-11-14, change result). The request counts in the
        requests of the message. It holds ``result``, the new numbers of the
        new attempt, and CHECK_RULE. It offers no tool of CHECK_BLOCKED, and
        the runner stops after one request. Owner, 2026-11-13: "why is it
        that when a tool call is made, the result of the tool call is not
        used..."."""
        if self.observed_requests >= self._message_limit:
            return None
        with self._lock:
            self._message_cost = _new_cost()
            self._message_tools = []
        stop_at = self.observed_requests + 1
        self.runner.configure_limits(
            max_requests=1,
            should_stop=lambda: (self._fenced or self.request_audit_failed
                                 or self.observed_requests >= stop_at))
        text = section_session._canonical_json({
            "message_type": CHANGE_RESULT, "number": self.message_number,
            "rule": CHECK_RULE, "result": dict(result)})
        self._transcribe("sent", kind=CHANGE_RESULT, number=self.message_number,
                         text=text)
        before = self._requests()
        self.tools[:] = [tool for tool in self._all_tools
                         if tool.get("name") not in CHECK_BLOCKED]
        self._checking = True
        try:
            reply = self.runner.run_turn(text, retry_text=lambda: text)
        finally:
            self._checking = False
            self.tools[:] = list(self._all_tools)
        self._transcribe("turn_end", reply="" if reply is None else str(reply))
        requests = self._requests()
        if (self.request_audit_failed or requests <= before
                or self.request_logger.records != requests):
            raise section_session.SectionSessionError(
                "The value-free request audit is incomplete.")
        return "" if reply is None else str(reply)

    def _later_message(self) -> dict[str, Any]:
        """The message of a later turn: {"message_type": "person_message",
        "number": n, "text": ...}. Added (2026-11-02, the general agent): a
        hook, so the general agent adds the events of its chat. The card
        agent sends the same dict as before."""
        return {"message_type": "person_message",
                "number": self.message_number, "text": self.message}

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
        self._stop_calc()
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
        self._stop_calc()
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
        so a copy of the dict is enough.

        CHANGED (2026-10-27, the card agent): and the numbered messages of
        the person, so a cut message gives back its number."""
        slots = {}
        for name, slot in self.slots.items():
            fields = {field: copy.deepcopy(getattr(slot, field))
                      for field in _SLOT_FIELDS if hasattr(slot, field)}
            draft = {field: copy.deepcopy(getattr(slot.draft, field))
                     for field in _DRAFT_FIELDS if hasattr(slot.draft, field)}
            slots[name] = (fields, draft)
        temporary = (dict(self.crosstab.temporary)
                     if self.crosstab is not None else {})
        # CHANGED (2026-10-27, do-file notes): and the do-file notes, so a
        # cut message gives back the notes of before.
        return {"evidence_reads": set(self._evidence_reads), "slots": slots,
                "temporary": temporary,
                "person_messages": copy.deepcopy(self.person_messages),
                "message": self.message, "message_number": self.message_number,
                "typed": self._typed,
                "do_file_notes": copy.deepcopy(getattr(self, "do_file_notes", None))}

    def _restore(self, saved: Mapping[str, Any]) -> None:
        """Put back the state of _saved_state. A slot that saved a
        proposal keeps its state, because its file exists."""
        self._evidence_reads = set(saved["evidence_reads"])
        # CHANGED (2026-10-27, the card agent): the numbered messages, the
        # current message and the person of the slots of before.
        self.person_messages = copy.deepcopy(saved.get("person_messages") or [])
        self.message = saved.get("message")
        self.message_number = saved.get("message_number")
        self._typed = bool(saved.get("typed"))
        if "do_file_notes" in saved:
            self.do_file_notes = copy.deepcopy(saved["do_file_notes"])
        self.change_reply = None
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
            record = readiness_chat.request_record(
                request_no=self.request_logger.records + 1,
                status="interrupted", tool_names=names)
            # CHANGED (2026-11-12, talk transcript): the same row.
            self._transcribe("request", **record)
            super()._observe_request(record)


def _earlier_turn(item: Mapping[str, Any]) -> dict[str, Any]:
    """One turn of ``earlier_messages`` in the opening: the number, the
    message and the reply, or the reply of a resolve turn. Added
    (2026-10-27, the card agent)."""
    if item.get("resolve"):
        return {"resolve": True, "reply": str(item.get("reply") or "")}
    turn: dict[str, Any] = {}
    number = item.get("number")
    if isinstance(number, int) and not isinstance(number, bool):
        turn["number"] = number
    turn["person_message"] = str(item.get("person_message") or "")
    turn["reply"] = str(item.get("reply") or "")
    return turn


def _talk_tasks(tasks: Mapping[str, Any]) -> dict[str, Any]:
    """The tasks of the opening with PERSON_LINE first in the instructions
    of each task. The payload file keeps its bytes. Added (2026-10-27, the
    card agent)."""
    tasks = dict(tasks)
    variables = []
    for task in tasks.get("variables") or []:
        if isinstance(task, Mapping):
            task = dict(task)
            given = task.get("instructions")
            given = list(given) if isinstance(given, list) else (
                [given] if isinstance(given, str) and given else [])
            task["instructions"] = [PERSON_LINE, *given]
        variables.append(task)
    tasks["variables"] = variables
    return tasks


def _talk_runtime(runtime: Mapping[str, Any], *, lstatus: bool) -> dict[str, Any]:
    """The runtime part of the opening: TALK_RULE in place of FILL_RULE,
    and LSTATUS_STRATEGIES on the lstatus card. Added (2026-10-27, the card
    agent)."""
    runtime = dict(runtime)
    rules = runtime.get("rules")
    if isinstance(rules, list):
        runtime["rules"] = [TALK_RULE if rule == FILL_RULE else rule for rule in rules]
    if lstatus:
        runtime["executable_strategies"] = list(LSTATUS_STRATEGIES)
    return runtime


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


def _new_cost() -> dict[str, int]:
    return {"requests": 0, "input_tokens": 0, "output_tokens": 0}


def with_reason(tool: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of the submit tool with the optional string reason_for_change
    (Added 2026-10-16, card log step 2). ``required`` does not change."""
    tool = copy.deepcopy(dict(tool))
    schema = tool.get("input_schema")
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        schema["properties"][REASON_FIELD] = dict(REASON_SCHEMA)
    return tool


def with_talk_fields(tool: Mapping[str, Any]) -> dict[str, Any]:
    """with_reason and the optional string reply (Added 2026-10-27, the card
    agent). ``required`` does not change."""
    tool = with_reason(tool)
    schema = tool.get("input_schema")
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        schema["properties"][REPLY_FIELD] = dict(REPLY_SCHEMA)
    return tool


def with_card_patch(tool: Mapping[str, Any]) -> dict[str, Any]:
    """with_talk_fields of the repair tool, with PATCH_DESCRIPTION and
    base_revision from 0 (Added 2026-11-12, patch of the card proposal).
    The repair tool of the fill keeps its bytes."""
    tool = with_talk_fields(tool)
    tool["description"] = PATCH_DESCRIPTION
    schema = tool.get("input_schema")
    base = schema.get("properties", {}).get("base_revision") \
        if isinstance(schema, dict) else None
    if isinstance(base, dict):
        base["minimum"] = CARD_REVISION
    return tool


def _card_patch(value: Any) -> bool:
    """True when a base_revision names the proposal of the card."""
    return isinstance(value, int) and not isinstance(value, bool) \
        and value == CARD_REVISION


# CHANGED (2026-10-27, the card agent): change_schema, the schema of
# request_change, is gone with question mode.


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

    The change records live in the readiness metadata folder. ``pause``
    stops the live line before the panel and the question, and
    ``resume`` starts it again after the answer.

    CHANGED (2026-10-27, check audit): a survey with no readiness metadata
    folder keeps the change records in Work/harmonization (HARMONIZATION_
    RECORDS), so the talk has the note tool on every survey. Before, the
    function gave None, and the agent could only say that the note tool was
    missing. None stays only for a survey path that is not a folder. Owner,
    2026-10-26: "Stop being so anal."
    """
    import prep_paths  # noqa: PLC0415 - Codes/readiness
    import survey_tools  # noqa: PLC0415

    survey = Path(survey)
    if not survey.is_dir():
        return None
    work = prep_paths.prep_folder(survey).parent
    metadata = work / "harmonization-readiness" / "metadata"
    if not metadata.is_dir():
        metadata = work / HARMONIZATION_RECORDS
    tools = survey_tools.SurveyTools(survey, metadata_dir=metadata)

    def panel(title: str, lines: list[str]) -> None:  # noqa: ARG001
        screen.blank()
        for line in lines:
            screen.line(line, 4)

    def confirm(prompt: str) -> str:
        answer = screen.ask(prompt, color=QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            return ""
        return answer

    def write(arguments: Mapping[str, Any]) -> str:
        if pause is not None:
            pause()
        try:
            # The folder of the records exists before the first record. A
            # survey with a harmonization run has it already.
            metadata.mkdir(parents=True, exist_ok=True)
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
    """The typed yes of a calculation with a calculation flag, or of a
    held output.

    Added (2026-10-07, calculation tool). The panel shows the code and its
    flags, or the reason of the hold, with the real characters (control characters as escapes, as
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
            # CHANGED (2026-11-14, the output check): a held output asks to send
            # the output, and flagged code asks to run the code.
            prompt = ("Type yes to send this output to the agent: "
                      if lines and str(lines[0]).startswith("SEND ")
                      else "Type yes to run this calculation: ")
            answer = screen.ask(prompt, color=QUESTION_COLOR)
            if answer is None:
                screen.end_prompt_line()
                return None
            return ui.is_yes(answer)
        finally:
            if resume is not None:
                resume()

    return ask


def override_question(screen: Any, question: Mapping[str, Any]
                      ) -> tuple[str, list[str]]:
    """Show the override question on the card and read the answer.

    Added (2026-11-04, the override question). The card names each rule
    (``question["lines"]``), then asks the question of the owner
    (``question["prompt"]``). y or yes is yes; n, no or Enter is no. Other
    text gets one more ask, "Please type y or n.", and a second unclear
    answer is no (override_rules.read_answer). The lines of the answer
    (``question["after"]``) follow. The answer is "yes", "no" or "none" at
    the end of input, with the typed answers.

    CHANGED (2026-11-04, card spacing): the lines of the question have a
    blank line after the head line and after each rule
    (override_rules.question_lines). A blank line comes before the lines of
    the answer, between two of them and after them. They wrap at the prose
    width of the card, proposal_review.PROSE_WIDTH (72, was 76). Owner,
    2026-11-04: "Need more white space in that card. Its all packed
    text"."""
    screen.blank()
    for line in question.get("lines") or []:
        screen.line(str(line), 4)

    def ask(prompt: str) -> str | None:
        return screen.ask(prompt, color=QUESTION_COLOR)

    answer, typed = override_rules.read_answer(ask, str(question.get("prompt")))
    if answer == "none":
        screen.end_prompt_line()
    after = [str(line) for line in (question.get("after") or {}).get(answer) or []]
    for line in after:
        screen.blank()
        for piece in textwrap.wrap(line, proposal_review.PROSE_WIDTH,
                                   break_long_words=False,
                                   break_on_hyphens=False) or [line]:
            screen.line(piece, 4)
    if after:
        screen.blank()
    return answer, typed


def reply_lines(reply: str) -> list[str]:
    """The reply folded at the card width, one paragraph per line of the
    reply, with control characters removed. The transport text of a stopped
    session gives no line.

    CHANGED (2026-10-02, conversation reply): the markdown markers ** and
    backticks are removed, and a bullet line keeps its bullet. Its folded
    lines start two spaces in.

    CHANGED (2026-10-15, reply style): the lines are ui.plain_reply_lines,
    the one method of the plain screen of every chat. It also removes "# "
    and "> " at the start of a line, and it keeps a mark with no space
    after it (">15 years: 4,512 people"). A backtick that is not one of a
    pair stays, and a code block keeps its characters."""
    if str(reply).strip() == FINISHED:
        return []
    import ui  # noqa: PLC0415 - Codes/readiness

    return ui.plain_reply_lines(reply, proposal_review.LINE_LIMIT - 6)


def panel_lines(reply: str, width: int) -> list[str] | None:
    """The reply as ui.chat_reply shows it: the markdown in a dim panel,
    as ANSI lines of ``width`` characters. None when rich is missing.
    Control characters are removed first. Added (2026-10-02, conversation
    reply).

    CHANGED (2026-10-10, kb-c7-win2): the console takes ui.reply_theme(),
    the markdown styles of rich 13.7.1. With a newer rich the list bullets
    were bold, not bold yellow, and talk-screen-styled.txt failed on the
    owner's Windows laptop.

    CHANGED (2026-10-28, card bullets): the bullet and the number of a list
    item take the blue of the bullets of the card screen (LIST_MARK_STYLES).
    They were bold yellow, the style of the chat replies, and yellow is the
    color of a flag on the card. The words do not change."""
    try:
        from rich.console import Console  # noqa: PLC0415
        from rich.theme import Theme  # noqa: PLC0415
        import ui  # noqa: PLC0415 - Codes/readiness
    except ImportError:
        return None
    text = "\n".join(proposal_review._terminal_text(line).rstrip()
                     for line in str(reply).splitlines()).strip("\n")
    buffer = io.StringIO()
    console = Console(file=buffer, width=width, force_terminal=True,
                      color_system="standard", highlight=False, emoji=False,
                      legacy_windows=False,
                      theme=Theme({**ui.REPLY_STYLES, **LIST_MARK_STYLES}))
    console.print(ui.reply_panel(text))
    return buffer.getvalue().rstrip("\n").split("\n")


def _show_reply(screen: Any, reply: str, *, label: bool = True) -> None:
    """The reply under the dim label "agent". CHANGED (2026-10-02, the [s]
    conversation screen): the styled screen with the unicode glyphs shows
    the markdown panel of ui.chat_reply. Another screen shows the bar
    REPLY_BAR (dim when styled) before each folded line.

    CHANGED (2026-10-08): both show every line of the reply. They kept 40
    lines and said "(N more lines not shown)". Owner, 2026-10-08: "why is
    there a limit on wahts shown"; the owner's rule is no cut on the
    screens ("we don't like trunctation").

    CHANGED (2026-10-27, the card agent): ``label`` False leaves out the
    label, because the status lines of the message put it on the screen."""
    lines = reply_lines(reply)
    if not lines:
        return
    if label:
        screen.dim(AGENT_LABEL, 4)
    panel = (panel_lines(reply, proposal_review.LINE_LIMIT - 4)
             if screen.styled and getattr(screen, "glyph_set", "") == "unicode"
             else None)
    if panel is not None and len(panel) > 2:
        body = panel[1:-1]
        for line in [panel[0], *body, panel[-1]]:
            screen.line(line, 4)
    else:
        bar = screen.c("dim", REPLY_BAR.rstrip())
        for line in lines:
            screen.line(f"{bar} {line}" if line else bar, 4)


def new_limitations(old: Any, new: Any) -> list[str]:
    """The issue of each limitation of ``new`` that ``old`` does not have,
    in order (Added 2026-10-27, the card agent)."""
    def issues(proposal: Any) -> list[str]:
        items = proposal.get("limitations") if isinstance(proposal, Mapping) else None
        return [str(item["issue"]) for item in items or []
                if isinstance(item, Mapping) and isinstance(item.get("issue"), str)
                and item["issue"].strip()]

    known = set(issues(old))
    return list(dict.fromkeys(issue for issue in issues(new) if issue not in known))


def _show_changes(screen: Any, items: list[str], *, label: bool = True) -> None:
    """The reason of an accepted change and its new limitations, one bullet
    for each item, under the label "agent".

    Added (2026-10-27, the card agent). It shows when the agent gave no
    words for the person. The bullet is screen.marks["bullet"], painted
    blue. A folded line starts under the first letter of its text, and a
    blank line comes between two items when one of them takes more than
    one line. Nothing is cut."""
    shown = [" ".join(proposal_review._terminal_text(item).split()) for item in items]
    shown = [item for item in shown if item]
    if not shown:
        return
    if label:
        screen.dim(AGENT_LABEL, 4)
    width = proposal_review.LINE_LIMIT - 8
    folded = [textwrap.wrap(item, width=width, break_long_words=False,
                            break_on_hyphens=False) or [item] for item in shown]
    spaced = any(len(lines) > 1 for lines in folded)
    marks = getattr(screen, "marks", None) or theme.GLYPH_SETS["plain"]
    bullet = screen.c("c", marks["bullet"])
    for index, lines in enumerate(folded):
        if index and spaced:
            screen.blank()
        screen.line(f"{bullet} {lines[0]}", 4)
        for line in lines[1:]:
            screen.line(line, 6)


def _start_step(status: Callable[..., None] | None, name: str) -> None:
    """Tell the live line the start step ``name``. A status that takes no
    start step, or that fails, changes nothing. Added (2026-10-08,
    s-start-speed)."""
    if status is None:
        return
    try:
        status(phase=name)
    except Exception:  # noqa: BLE001 - the live line is only a display
        pass


def _stop_reason(error: BaseException) -> str:
    fault = section_session.gateway_fault(error)
    if fault is not None:
        return f"the gateway gave {fault}"
    return section_session._safe_error_type(error)


def terminal_screen(screen: Any) -> bool:
    """True when ``screen`` is the screen of a run on a terminal: a
    plan_page.Screen that reads the built-in input and writes its own lines
    (no ``ask`` and no ``say`` given), with stdin and its stream a terminal.

    Added (2026-10-16, multi-line messages). Only this screen reads the
    message of the talk with ui.ask_message. A test or a scripted screen
    gives its own ``ask``, so it keeps screen.ask.

    CHANGED (2026-10-17, later list): this reads the public property
    plan_page.Screen.reads_terminal. Before, it read the private fields
    ``_reads_input`` and ``_say`` of Screen. A screen with no such property
    is no terminal screen."""
    return getattr(screen, "reads_terminal", False) is True


def _talk_message(screen: Any, terminal: bool, *, first_unresolved: bool = False,
                  question: str = TALK_QUESTION,
                  placeholder: str = TALK_PLACEHOLDER) -> str | None:
    """The typed message of the talk, or None at the end of input.

    CHANGED (2026-11-02, the general agent): ``question`` and
    ``placeholder`` are the words of the prompt and of the empty chat box.
    The talk keeps TALK_QUESTION and TALK_PLACEHOLDER, and the chat of the
    general agent gives its own.

    Added (2026-10-16, multi-line messages). On the terminal screen of a
    run (``terminal``), ui.ask_message reads it. Every other screen reads
    one line with screen.ask, as before, and so does a terminal with no
    prompt_toolkit. ``screen.asking`` is True during the read, as in
    screen.ask, so a stop of the run at the question ends its line.

    CHANGED (2026-10-22, chat box): the message is typed in the chat box of
    ui.ask_message, with the keys of Claude Code. Enter sends it.
    Shift+Enter (Windows), Ctrl+J, Esc+Enter, a backslash then Enter, or a
    paste give a new line. The empty box shows TALK_PLACEHOLDER. Ctrl+C
    and Esc Esc clear the draft. Ctrl+C no longer stops the run at the
    question: Ctrl-Break does (Windows), and Ctrl+D in an empty box ends
    the talk.

    CHANGED (2026-11-12, chat box first): ``first_unresolved`` is True for
    the first box of an unresolved card. The question and the grey text are
    then RESOLVE_QUESTION and RESOLVE_PLACEHOLDER, on every screen.

    CHANGED (2026-11-14, stop key in the chat box): the chat box reads
    through screen.read_or_stop. After the first card, a Ctrl+Break
    (Windows) in the box asks the stop question of screen.ask. A plain
    Ctrl+C still clears the draft."""
    import ui  # noqa: PLC0415 - Codes/readiness

    # CHANGED (2026-11-14, the general agent): the first box of an
    # unresolved card has its own words. Other boxes use the given words.
    if first_unresolved:
        question, placeholder = RESOLVE_QUESTION, RESOLVE_PLACEHOLDER
    if not (terminal and ui.multiline_ready()):
        return screen.ask(question, color=QUESTION_COLOR)

    def read() -> str | None:
        try:
            return ui.ask_message(question, color=bool(screen.styled),
                                  placeholder=placeholder)
        except EOFError:
            return None

    screen.asking = True
    answer = screen.read_or_stop(read, QUESTION_COLOR)
    screen.asking = False
    return answer


def _recent_key(survey: Path | str, variable: str) -> tuple[str, str]:
    """The key of _RECENT: the survey folder and the variable (Added
    2026-10-27, the card agent)."""
    try:
        folder = str(Path(survey).resolve())
    except OSError:
        folder = str(survey)
    return folder, str(variable)


def _card_resolve(card_root: Path, waits_for: Mapping[str, Any] | None
                  ) -> dict[str, Any] | None:
    """The resolve part of the card, or None: a card that waits for a
    parent, a card folder that does not exist and a card whose facts cannot
    be read get None (Added 2026-10-27, the card agent)."""
    if waits_for is not None or not card_root.is_dir():
        return None
    try:
        return resolve_facts(proposal_review.conversation_facts(card_root))
    except Exception:  # noqa: BLE001 - the talk then waits for a message
        return None


def _card_notes(card_root: Path) -> list[str] | None:
    """The saved do-file notes of the variable of the card, or None for a
    card with no variable folder. A file that cannot be read gives [], so
    the talk can set the notes again (Added 2026-10-27, do-file notes)."""
    path = proposal_review.notes_path(card_root)
    if path is None or not path.parent.is_dir():
        return None
    try:
        return proposal_review.read_notes(path)
    except proposal_review.ProposalReviewError:
        return []


def _mark_lines(screen: Any, kind: str, text: str) -> None:
    """One mark line (done, flag or fail) that wraps at its words, with each
    next line under the first letter of the text and in the color of the
    mark. No text is cut (Added 2026-10-27, do-file notes)."""
    said = " ".join(proposal_review._terminal_text(text).split())
    marks = getattr(screen, "marks", None) or theme.GLYPH_SETS["plain"]
    lead = len(marks[kind]) + 1 if screen.styled else max(6, len(marks[kind]))
    pieces = textwrap.wrap(said, width=proposal_review.LINE_LIMIT - 4 - lead,
                           break_on_hyphens=False) or [said]
    screen.mark(kind, pieces[0], whole=True)
    color = {"done": "g", "flag": "y", "fail": "r"}[kind]
    for piece in pieces[1:]:
        screen.line(" " * lead + screen.c(color, piece))


def _save_notes(screen: Any, card_root: Path, session: Any,
                saved: list[str] | None) -> list[str] | None:
    """Save the do-file notes of the session when the message changed them,
    and confirm each new and each removed note in one line (NOTE_ADDED,
    NOTE_REMOVED). It returns the saved notes. A failed save prints
    NOTES_FAILED and keeps the notes of before. Added (2026-10-27, do-file
    notes)."""
    current = getattr(session, "do_file_notes", None)
    if saved is None or current is None or list(current) == list(saved):
        return saved
    try:
        proposal_review.save_do_file_notes(card_root, current)
        now = proposal_review.do_file_notes(card_root)
    except (proposal_review.ProposalReviewError, OSError) as error:
        _mark_lines(screen, "fail", NOTES_FAILED.format(reason=type(error).__name__))
        return saved
    for note in now:
        if note not in saved:
            _mark_lines(screen, "done", NOTE_ADDED.format(note=note))
    for note in saved:
        if note not in now:
            _mark_lines(screen, "done", NOTE_REMOVED.format(note=note))
    return now


def _record(transcript: Any, screen: Any, step: str | None = None,
            **fields: Any) -> None:
    """One step for the transcript of the talk, then the dim line of a
    failed write, one time. ``step`` None writes nothing, and ``screen``
    None prints nothing (the live line is open). A talk_end goes only to a
    transcript that has a step. Added (2026-11-12, talk transcript)."""
    if transcript is None:
        return
    if step == "talk_end":
        transcript.end(**fields)
    elif step is not None:
        transcript.write(step, **fields)
    if screen is not None:
        transcript.warn(screen)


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
    batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
    waits_for: Mapping[str, Any] | None = None,
    first_message: str | None = None,
    earlier_messages: Iterable[Mapping[str, Any]] = (),
    # Added (2026-11-14, earlier cards): the read tools of the other cards
    # of the run (general_tools.TalkCards), or None.
    cards: Any = None,
    # Added (2026-11-14, [s] on every card): the automatic card or the group
    # card that the talk hosts (talk_host), or None.
    host: Mapping[str, Any] | None = None,
    # Added (2026-11-14, change result): the card loop gets the check of the
    # new result, as after_change(variable, check), and calls check(root)
    # after it runs the new attempt and refreshes its COMPARE rows. None
    # sends no request after a change.
    after_change: Callable[[str, Callable[[Path], None]], None] | None = None,
) -> bool:
    """The conversation of one card. True when the runtime accepted a
    revised proposal: its attempt is then the current attempt. False when
    the person ended the conversation or a turn failed.

    An empty line or the end of input ends it (the first box of an
    unresolved card has its own rule for the empty line, see 2026-11-12
    below). A Ctrl-C at the question goes up. CHANGED (2026-10-02, stop one
    message): a cut while the agent works on a message cancels that message
    only (CUT_LINE), and the question comes again. CHANGED (2026-10-02, Escape stops one message):
    Escape makes the cut (KEYS gives the key source of each message). A
    Ctrl-C while the agent works goes up as a KeyboardInterrupt. The next
    message waits until the request of the cut message ends, with the dim
    line WAIT_LINE. Another error ends the conversation with one line, and
    nothing is saved. ``readme`` is the gated note tool (readme_tool), or
    None.

    CHANGED (2026-10-03, hotfix): ``find`` None means that no find is held
    or saved. The conversation then opens with the card facts and the
    columns of the card only (card_find).

    CHANGED (2026-10-05, option B): ``column_index`` puts the column index
    of the assembled dataset into the evidence (a card of LS).

    CHANGED (2026-10-06, earlier years): talk makes the provider of the
    earlier years once (earlier_years.EarlierYears.for_survey). Under each
    reply, one dim line names the source of each look-up of another year.

    CHANGED (2026-10-08, no word triggers): no word of a message chooses
    the tools. The token question of a comparison comes at the first
    comparison tool of a message (compare_ask, with
    stored_compare.call_question), with the tokens of a request of that
    session.

    CHANGED (2026-10-16, card log step 2): the talk writes its card events
    (card_log.TalkLog) when the card attempt folder exists: person_message
    at the Enter of each typed message, agent_reply after each reply, the
    revision events (CardConversation._revision_call), and
    revision_accepted, which waits for the result of the revision
    (card_log.hold_revision). A failed write gives one dim line
    (card_log.FAILED_LINE) in the talk.

    CHANGED (2026-10-27, the card agent): one session serves the whole
    talk. A message has no length cap. After the runtime accepts a
    proposal, the talk shows the reply of the agent, else the reason and
    the new limitations as bullets (_show_changes), then REVISED. On an
    unresolved card (resolve_facts) the first turn starts at once with no
    typed message (RESOLVE_LINE); when it ends with no accepted proposal,
    the talk prints RESOLVE_KEPT and the chat box comes back. CHANGED
    (2026-11-12, chat box first): the chat box comes first on an unresolved
    card too. Owner, 2026-11-12: "it doesnt let me ask a question... it
    just auto-prompts for me". A typed message in that first box is the
    first message of the talk, with no resolve turn. An empty Enter in it
    starts the resolve turn, and the end of input ends the talk. The turns of
    the talk go to _RECENT, so a later [s] on the same variable in the same
    run gets them. ``waits_for`` (waits_facts) goes into the opening of a
    card that waits; a change runs, and the dependency check decides.
    Before, a change on such a card was refused, and the line
    WAITS_NO_CHANGE came after the reply.

    CHANGED (2026-10-27, do-file notes): after each message that set the
    do-file notes (set_do_file_notes), the talk saves them for the variable
    (proposal_review.save_do_file_notes) and prints one green line for each
    new or removed note (_save_notes). A cut message saves no note.

    CHANGED (2026-11-12, talk transcript): the talk writes every step to
    its transcript file (talk_transcript.for_talk), and agent_reply of the
    card log names the file. A talk with no message makes no file. A failed
    write gives one dim line (talk_transcript.FAILED_LINE) in the talk.

    CHANGED (2026-11-02, the general agent): ``first_message`` is the exact
    text of a message that the person typed in the chat of the general
    agent, when that agent opened this card for a change. The first turn
    sends it at once, with no chat box, after RESOLVE_LINE. On an
    unresolved card it takes the place of the resolve turn.
    ``earlier_messages`` holds the other messages of that chat that hold
    the instruction, each {"at", "text", "reply"} with the reply of the
    general agent. They join the turns of the card as numbered earlier
    turns, with the next numbers after the turns of the card, so the
    opening holds them in order and a mark can cite them. The card log gets
    each of them, then ``first_message``, as person_message events. With
    None the talk is as before. Owner, 2026-11-02: "lets add the general
    harmonizaton agent, with lots of capabilities, to edit do fies and go
    back to previous cards"."""
    section = str(section).upper()
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", section):
        raise section_session.SectionSessionError("The section code is invalid")
    card_root = Path(card_attempt)
    talk_log = (card_log.TalkLog(survey, variable=variable, section=section,
                                 card_attempt=card_root)
                if card_root.is_dir() else None)
    transcript = talk_transcript.for_talk(survey, variable=variable,
                                          section=section, card_attempt=card_root)
    session: CardConversation | None = None
    held: dict[str, Any] = {}
    # The session of a cut message whose request can still run.
    pending: CardConversation | None = None
    # CHANGED (2026-10-27, the card agent): the turns of the earlier talk of
    # this card, then each turn of this talk (_RECENT).
    key = _recent_key(survey, variable)
    turns: list[dict[str, Any]] = [dict(turn) for turn in _RECENT.get(key, [])]
    # CHANGED (2026-11-02, the general agent): the message of the chat of
    # the general agent that opened this card, and the other messages of
    # that chat as numbered earlier turns after the turns of the card.
    first = str(first_message).strip() if first_message is not None else ""
    if not proposal_review._terminal_text(first).strip():
        first = ""
    if first:
        number = max((turn["number"] for turn in turns
                      if isinstance(turn.get("number"), int)
                      and not isinstance(turn.get("number"), bool)), default=0)
        for item in earlier_messages or ():
            text = str(item.get("text") or "").strip() if isinstance(item, Mapping) else ""
            if not text:
                continue
            number += 1
            turns.append({"number": number, "at": str(item.get("at") or _utc_date()),
                          "person_message": text, "reply": str(item.get("reply") or "")})
            if talk_log is not None:
                talk_log.message(LOG_MODE, text)
        if talk_log is not None:
            talk_log.warn(screen)
    resolve = _card_resolve(card_root, waits_for)
    # CHANGED (2026-11-12, chat box first): True for the first chat box of
    # an unresolved card only. An empty Enter in that box starts the resolve
    # turn. Before, the resolve turn started with no chat box.
    # CHANGED (2026-11-14, the general agent): a first message from the
    # chat of the general agent takes the place of that box.
    resolve_due = resolve is not None and not first
    # CHANGED (2026-10-27, do-file notes): the saved do-file notes of the
    # variable, or None for a card with no variable folder.
    saved_notes = _card_notes(card_root)

    # CHANGED (2026-10-06, earlier years): the provider of the earlier years
    # of this survey (None when the folder name gives no country and year).
    earlier_provider = earlier_years.EarlierYears.for_survey(survey)

    def start(text: str | None, factory: Callable[..., Any] | None,
              **extra: Any) -> CardConversation:
        # CHANGED (2026-10-27, the card agent marks): a fresh copy of the
        # turns at each start, so a session that follows a cut which the
        # runner cannot rewind (chain_lost) gets the turns of this talk too,
        # and its message numbers go on. Before, every start passed the copy
        # of the turns that the talk had at its first message.
        earlier = [dict(turn) for turn in turns]
        # CHANGED (2026-11-14, [s] on every card): a quiet start (the token
        # figure) gets no card log and no transcript.
        quiet = extra.pop("quiet", False)
        return _start(survey, payload, variable=variable, card_root=card_root,
                      section=section, find=find, message=text,
                      column_loader=column_loader, runner_factory=factory,
                      labor_universe=labor_universe, column_index=column_index,
                      batch_proposals=batch_proposals, earlier=earlier,
                      earlier_provider=earlier_provider,
                      talk_log=None if quiet else talk_log,
                      transcript=None if quiet else transcript,
                      cards=cards, host=host,
                      **({"waits_for": waits_for} if waits_for is not None else {}),
                      **({"resolve": resolve} if text is None else {}),
                      **extra)

    def compare_ask(tokens: int | None) -> bool:
        """The token question of a comparison, with the live line closed
        (Added 2026-10-08, no word triggers)."""
        if after_turn is not None:
            after_turn()
        try:
            return stored_compare.call_question(screen, tokens)
        finally:
            if before_turn is not None:
                before_turn()

    def override_ask(question: Mapping[str, Any]) -> tuple[str, list[str]]:
        """The override question on the card, with the live line closed
        (Added 2026-11-04, the override question)."""
        if after_turn is not None:
            after_turn()
        try:
            return override_question(screen, question)
        finally:
            if before_turn is not None:
                before_turn()

    def remember(message: str | None, reply: str) -> None:
        """One answered turn for _RECENT (Added 2026-10-27, the card
        agent)."""
        shown = "" if str(reply).strip() == FINISHED else str(reply)
        if message is None:
            turns.append({"resolve": True, "reply": shown})
        else:
            numbered = getattr(session, "person_messages", None) or []
            last = numbered[-1] if numbered else {}
            turns.append({"number": last.get("number"), "at": last.get("at"),
                          "person_message": message, "reply": shown})
        _RECENT[key] = [dict(turn) for turn in turns]

    def check_result(checked: CardConversation, name: str, log: Any,
                     root: Path) -> None:
        """One request with the new result of attempt ``root``, then its
        reply on the screen and in the card log (Added 2026-11-14, change
        result). An error gives one dim line, and the card shows."""
        result = proposal_review.conversation_facts(root)
        result = {key: result.get(key) for key in CHECK_KEYS}
        rows = compare_fact(root, name)
        if rows is not None:
            result["compare"] = rows
        failed = None
        if before_turn is not None:
            before_turn()
        try:
            reply = checked.check_change(result)
        except Exception as error:  # noqa: BLE001 - one line, and the card shows
            reply, failed = None, CHECK_FAILED.format(reason=_stop_reason(error))
        finally:
            if after_turn is not None:
                after_turn()
        if reply is None:
            screen.dim(failed or CHECK_NO_REQUEST)
            return
        shown = "" if reply.strip() == FINISHED else reply
        if shown.strip():
            _show_reply(screen, shown)
        if log is not None:
            log.reply(LOG_MODE, shown, checked.message_tools,
                      _spent(checked, "message_cost"),
                      transcript=(transcript.relative if transcript is not None
                                  and transcript.started else None))
            log.warn(screen)
        _record(transcript, screen)

    screen.dim(TALK_HELP)
    # CHANGED (2026-11-14, [s] on every card): the tokens of one request,
    # from a session with no runner. It makes no request and no folder. A
    # session that cannot start shows no figure here.
    # The first start of a message takes the result of these payload
    # checks (or their error), so the checks run once, as before.
    prepared: dict[str, Any] = {}
    tokens = None
    try:
        tokens = conversation_tokens(start(
            "-", lambda *_args, **_kwargs: _NoRequests(), status=None,
            held=prepared, quiet=True))
    except Exception:  # noqa: BLE001 - the start error shows at the message
        pass
    if "inputs_checked" in prepared:
        held["inputs"] = prepared["inputs_checked"]
    if tokens:
        screen.dim(TOKENS_LINE.format(tokens=tokens))
    # CHANGED (2026-10-16, multi-line messages): on the terminal screen of a
    # run, a message can hold several lines (_talk_message).
    # CHANGED (2026-10-22, chat box): the hint line of the keys sits under
    # the chat box (ui.message_hint), so the talk prints no hint line here.
    terminal = terminal_screen(screen)
    while True:
        message: str | None
        if first:
            # CHANGED (2026-11-02, the general agent): the message of the
            # chat goes at once, with no chat box, as a typed message.
            message, first = first, ""
            screen.dim(RESOLVE_LINE)
            if talk_log is not None:
                talk_log.message(LOG_MODE, message)
                talk_log.warn(screen)
        else:
            first_unresolved, resolve_due = resolve_due, False
            answer = _talk_message(screen, terminal,
                                   first_unresolved=first_unresolved)
            if answer is None:
                screen.end_prompt_line()
                _record(transcript, screen, "talk_end", reason="end_of_input")
                return False
            message = answer.strip()
            # CHANGED (2026-10-04, lstatus fix A1, F5): a message with no
            # printable character (an Escape and Enter) ends the talk as an
            # empty line does.
            if not proposal_review._terminal_text(message).strip():
                if not first_unresolved:
                    _record(transcript, screen, "talk_end", reason="empty_message")
                    return False
                # CHANGED (2026-11-12, chat box first): the person sent the
                # first box of an unresolved card empty, so the agent tries to
                # resolve the card with no typed message. Before, this turn
                # started at [s] with no chat box (2026-10-27, the card agent).
                message = None
                screen.dim(RESOLVE_LINE)
            else:
                # CHANGED (2026-10-27, the card agent): no length cap. It
                # printed TOO_LONG above 4,000 characters and sent nothing.
                # CHANGED (2026-10-16, card log step 2): the typed message, in
                # full. CHANGED (2026-10-27, the card agent): the mode is
                # always LOG_MODE.
                if talk_log is not None:
                    talk_log.message(LOG_MODE, message)
                    talk_log.warn(screen)
        resolving = message is None
        # CHANGED (2026-11-12, talk transcript): the message as typed, or
        # the resolve turn.
        if resolving:
            _record(transcript, screen, "resolve_turn")
        else:
            _record(transcript, screen, "person_message", text=message)
        # CHANGED (2026-10-08, s-start-speed): the start of the message for
        # the log row of request 1 (prep_seconds): the Enter.
        entered = readiness_chat.start_clock()
        try:
            if pending is not None:
                pending.settle(lambda: screen.dim(WAIT_LINE))
                pending = None
            # CHANGED (2026-10-08, s-start-speed): the live line starts
            # before the session is built, and names each start step with
            # its seconds.
            if before_turn is not None:
                before_turn()
            _start_step(status, PREPARING_CARD if session is None
                        else section_session.PREPARING_REQUEST)
            if session is None:
                session = start(message, runner_factory, status=status,
                                held=held, readme=readme,
                                calc_ask=calc_ask, compare_ask=compare_ask,
                                override_ask=override_ask,
                                prep_started=entered)
            reply = session.ask(message, keys=KEYS())
        except MessageCut:
            # CHANGED (2026-11-12, talk transcript): the cut. The dim line of
            # a failed write waits until the live line is closed.
            _record(transcript, None, "cut",
                    accepted=bool(session is not None and session.accepted))
            if session is None or not session.accepted:
                if after_turn is not None:
                    after_turn()
                _record(transcript, screen)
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
            _record(transcript, screen, "talk_end", reason="error",
                    error=_stop_reason(error))
            return False
        except BaseException:
            # CHANGED (2026-11-12, talk transcript): a Ctrl-C while the agent
            # works goes up as before, after the transcript gets its end.
            _record(transcript, None, "talk_end", reason="interrupted")
            raise
        if after_turn is not None:
            after_turn()
        label = not getattr(session, "status_shown", False)
        shown = "" if str(reply).strip() == FINISHED else str(reply)
        if session.accepted:
            # CHANGED (2026-10-27, the card agent): the words of the agent
            # (``reply`` of the submit call), else its text, else the
            # reason and the new limitations as bullets.
            words = getattr(session, "change_reply", None) or shown
            if words.strip():
                _show_reply(screen, words, label=label)
            else:
                _show_changes(screen, [
                    *([session.reason_for_change] if session.reason_for_change else []),
                    *new_limitations(session.card_facts.get("proposal"),
                                     session.accepted_proposal)], label=label)
        else:
            _show_reply(screen, reply, label=label)
        # CHANGED (2026-10-06, earlier years): one dim source line for each
        # look-up of another year, so the person sees the source even when
        # the agent does not cite it.
        for line in getattr(session, "earlier_lines", ()) or ():
            screen.dim(line, 4)
        # CHANGED (2026-10-07, calculation tool): one dim line for each
        # calculation of the message.
        for line in getattr(session, "calc_lines", ()) or ():
            screen.dim(line, 4)
        # CHANGED (2026-10-27, do-file notes): the do-file notes that the
        # message set are saved now, and one green line confirms each new
        # or removed note.
        saved_notes = _save_notes(screen, card_root, session, saved_notes)
        # CHANGED (2026-10-16, card log step 2): the reply in full, with the
        # tools and the cost of the requests of the message.
        # CHANGED (2026-11-12, talk transcript): the event names the
        # transcript file of the talk.
        if talk_log is not None:
            talk_log.reply(LOG_MODE, getattr(session, "change_reply", None) or shown,
                           getattr(session, "message_tools", ()),
                           _spent(session, "message_cost"),
                           transcript=(transcript.relative if transcript is not None
                                       and transcript.started else None))
            talk_log.warn(screen)
        _record(transcript, screen)
        remember(message, getattr(session, "change_reply", None) or shown)
        # CHANGED (2026-11-14, [s] on every card): code writes the record
        # of an accepted map (the accept callback of the host).
        if session.accepted and session.code_map is not None:
            host["accept"](session.code_map)
            _record(transcript, screen, "talk_end", reason="accepted")
            screen.mark("done", REVISED, whole=True)
            return True
        if session.accepted:
            # CHANGED (2026-11-14, [s] on every card): on a group card the
            # member of the accepted slot gets the new attempt.
            name = next((slot_name for slot_name, slot in session.slots.items()
                         if slot.accepted_persisted), variable)
            held["attempt_root"] = held.get("attempt_roots", {}).get(
                name, held["attempt_root"])
            # CHANGED (2026-11-14, group revision): the new attempt and its
            # card log event name the card attempt of the accepted member.
            member_root, member_log = card_root, talk_log
            if host is not None and host.get("kind") == "group" \
                    and name in host["members"]:
                member_root = Path(host["members"][name])
                member_log = (card_log.TalkLog(survey, variable=name,
                                               section=section,
                                               card_attempt=member_root)
                              if talk_log is not None else None)
            fields: dict[str, Any] = {"conversation_of": member_root.name}
            if message is not None:
                fields["human_review_feedback"] = message
                # CHANGED (2026-10-27, the card agent marks): the UTC date of
                # the message, so a later note fill names the date of the
                # note (section_session.NOTE_DATE_FIELD).
                numbered = getattr(session, "person_messages", None) or []
                if numbered and numbered[-1].get("at"):
                    fields[section_session.NOTE_DATE_FIELD] = numbered[-1]["at"]
                # Added (2026-11-04, the override question, text fixes): the
                # person kept the rules of the message, so the card does not
                # hold the change of the message. The card then does not
                # name the message as set by the person
                # (proposal_review.conversation_note). The card log keeps
                # the message.
                if kept_rules(session):
                    fields[override_rules.DECLINED_FIELD] = True
            section_session.write_fill_task(
                held["attempt_root"], held["root"], payload, variable=name,
                section=section, batch=session.batch_id,
                started_at=held["started_at"], agent=TALK_AGENT_NAME,
                fields=fields)
            # CHANGED (2026-10-16, card log step 2): revision_accepted waits
            # for the result of the revision; the card loop writes it after
            # the execution (card_log.release_revision).
            if member_log is not None:
                event = card_log.revision_event(
                    member_log, held["attempt_root"],
                    reason=getattr(session, "reason_for_change", None),
                    last_message=message, spent=_spent(session, "session_cost"))
                if event is None:
                    talk_log.failed = True
                    talk_log.warn(screen)
                else:
                    card_log.hold_revision(survey, held["attempt_root"], event,
                                           member_root)
            _record(transcript, screen, "talk_end", reason="accepted",
                    attempt=Path(held["attempt_root"]).name)
            screen.mark("done", REVISED, whole=True)
            # Added (2026-11-14, change result): the card loop calls the
            # check after it runs the new attempt.
            if after_change is not None:
                after_change(name, functools.partial(check_result, session,
                                                     name, member_log))
            return True
        # CHANGED (2026-10-27, the card agent): the line WAITS_NO_CHANGE and
        # the switch of request_change to a change session are gone.
        # CHANGED (2026-11-12, talk transcript): the two stops of a message.
        if session.stalled:
            screen.mark("flag", STALL_LINE.format(
                stalls=section_session.MAX_CONSECUTIVE_NO_PROGRESS), whole=True)
            _record(transcript, screen, "stop", reason="no_progress",
                    requests=section_session.MAX_CONSECUTIVE_NO_PROGRESS)
        elif session.limit_reached:
            screen.mark("flag", LIMIT_LINE.format(limit=MAX_TALK_REQUESTS),
                        whole=True)
            _record(transcript, screen, "stop", reason="request_limit",
                    limit=MAX_TALK_REQUESTS)
        if resolving:
            screen.mark("flag", RESOLVE_KEPT, whole=True)
        # Added (2026-11-14, go back to a card): the agent queued an earlier
        # card in this message (go_to_card). The talk ends with no change,
        # and the card loop opens that card.
        queued = getattr(cards, "queued", None)
        if isinstance(queued, str) and queued:
            screen.dim(GO_LINE.format(variable=queued))
            _record(transcript, screen, "talk_end", reason="go_back")
            return False


def kept_rules(session: Any) -> bool:
    """True when the person kept the rules of an override question in the
    current message, and no later yes of the message overrode a rule.

    Added (2026-11-04, the override question, text fixes). A no keeps the
    pairs of the rules in ``override_declined`` of the draft for the rest
    of the message. ``override_granted`` holds the rules of a yes of the
    last draft. A yes to a later question of the same message applies the
    change of that draft, so the card holds it."""
    drafts = [getattr(slot, "draft", None)
              for slot in (getattr(session, "slots", None) or {}).values()]
    return (any(getattr(draft, "override_declined", None) for draft in drafts)
            and not any(getattr(draft, "override_granted", None) for draft in drafts))


def _spent(session: Any, name: str) -> dict[str, Any] | None:
    """payload.cost of the session (message_cost or session_cost), or None
    when the session cannot tell (Added 2026-10-16, card log step 2)."""
    try:
        return dict(getattr(session, name)())
    except Exception:  # noqa: BLE001 - the event has no cost then
        return None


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


def compare_fact(card_root: Path, variable: str) -> list[str] | None:
    """The fact ``compare`` of the talk: the plain lines of the stored
    COMPARE rows that the card shows, or None when the card has none.

    Added (2026-11-14, fact compare). The lines hold the shares, counts,
    years, source ids and words that code computed. They hold no row of
    the data, and a figure that the card hides for a small group stays
    hidden. The talk starts on the card of the last accepted revision, so
    it gets the rows of that revision."""
    record = section_session.benchmark_tools.read_record(card_root)
    if (record is None or record.get("variable") != variable
            or not isinstance(record.get("stored"), Mapping)):
        return None
    import plan_page  # noqa: PLC0415 - only the plain screen of the lines

    screen = plan_page.Screen(say=lambda *_args, **_kwargs: None, plain=True)
    return [line.rstrip() for line in
            stored_compare.lines(screen, record["stored"])]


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
           section: str, find: Mapping[str, Any] | None, message: str | None,
           column_loader: Callable[[], Mapping[str, Any]] | None,
           runner_factory: Callable[..., Any] | None,
           status: Callable[..., None] | None,
           labor_universe: Mapping[str, Any] | None,
           held: dict[str, Any],
           readme: Callable[[Mapping[str, Any]], str] | None = None,
           column_index: bool = False,
           batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
           earlier: Iterable[Mapping[str, Any]] | None = None,
           temporary: Mapping[str, Any] | None = None,
           earlier_provider: Any = None,
           calc_ask: Callable[[list[str]], bool | None] | None = None,
           compare_ask: Callable[[int | None], bool | None] | None = None,
           prep_started: float | None = None,
           talk_log: Any = None,
           waits_for: Mapping[str, Any] | None = None,
           resolve: Mapping[str, Any] | None = None,
           override_ask: Callable[[Mapping[str, Any]], tuple[str, list[str]]]
           | None = None,
           transcript: Any = None,
           cards: Any = None,
           host: Mapping[str, Any] | None = None,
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
    variables of a question session that a change session takes over.

    CHANGED (2026-10-08, no word triggers): ``compare_ask`` goes to the
    session: the token question of its first comparison tool.

    CHANGED (2026-10-08, s-start-speed): ``prep_started`` is the start of
    the message on readiness_chat.start_clock. The log row of request 1
    counts its prep_seconds from it.

    CHANGED (2026-10-16, card log step 2): ``talk_log`` goes to the session:
    the card log of the talk, or None.

    CHANGED (2026-10-20, the waiting cards): ``waits_for`` goes to the
    session: the wait of a card whose parent has no approval, or None.

    CHANGED (2026-10-27, the card agent): the parameter ``mode`` is gone with
    the two modes. ``earlier`` holds the turns of the last talk of the card.
    ``message`` is None for the resolve turn, and ``resolve`` then goes to
    the session.

    CHANGED (2026-11-04, the override question): ``override_ask`` goes to
    the session: the override question on the card. The session also gets
    the override entries of the receipt of the card attempt.

    CHANGED (2026-11-12, talk transcript): ``transcript`` goes to the
    session: the transcript of the talk, or None."""
    # CHANGED (2026-11-14, [s] on every card): the host route. The talk of
    # an automatic card builds its session on the payload task of the
    # parent. Its one slot keeps the attempt root of the automatic variable,
    # and it has no submit tool, so the parent gets no new attempt. The
    # talk of a group card has one slot for each member.
    kind = host.get("kind") if host is not None else None
    names = (list(host["members"]) if kind == "group"
             else [str(host["parent"])] if kind == "automatic" else [variable])
    if find is not None and kind is None:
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
    inputs = held.pop("inputs", None)
    if isinstance(inputs, BaseException):
        raise inputs
    if inputs is None:
        try:
            inputs = section_session.fill_inputs(survey, payload, section=section,
                                                 names=names)
        except section_session.SectionSessionError as error:
            held["inputs_checked"] = error
            raise
    held["inputs_checked"] = inputs
    root = inputs.harmonization_root
    roots = {name: root / "variables" / (variable if kind == "automatic" else name)
             / "attempts" / f"{batch}-{variable if kind == 'automatic' else name}"
             for name in names}
    for name, attempt_root in roots.items():
        section_session._assert_confined_output(attempt_root, root)
        if attempt_root.exists():
            raise section_session.SectionSessionError(
                f"This {name} attempt id already exists; "
                "no existing result was changed.")
    attempt_root = roots[names[0]]
    card = None
    if kind == "automatic":
        facts = {**dict(host["facts"]), "words": AUTOMATIC_WORDS}
    elif kind == "group":
        facts = {"members": {name: proposal_review.conversation_facts(path)
                             for name, path in host["members"].items()},
                 "words": GROUP_WORDS}
    else:
        facts = proposal_review.conversation_facts(card_root)
        compare = compare_fact(card_root, variable)
        if compare is not None:
            facts = {**facts, "compare": compare}
    if find is None:
        find = {"questions": [], "shortlist": {}}
        for name in names:
            proposal = (facts["members"][name].get("proposal") if kind == "group"
                        else facts.get("proposal"))
            find["shortlist"].update(
                card_find(name, proposal, inputs.shared)["shortlist"])
    held.update(attempt_root=attempt_root, attempt_roots=roots, root=root,
                started_at=datetime.now(timezone.utc).isoformat())
    bench = section_session.benchmark_tools
    if kind is None:
        card = bench.CardBinding(
            root=card_root, variable=variable,
            values=bench.card_values(survey, payload, card_root, section=section,
                                     column_loader=column_loader))
    # CHANGED (2026-10-27, do-file notes): the do-file notes of the variable
    # (None for a card with no variable folder, which then offers no
    # set_do_file_notes).
    session = CardConversation(
        card_facts=facts, card_attempt=card_root.name, message=message,
        readme=readme, benchmark_card=card, earlier=earlier,
        earlier_provider=earlier_provider, calc_ask=calc_ask,
        compare_ask=compare_ask, talk_log=talk_log, waits_for=waits_for,
        resolve=resolve, do_file_notes=_card_notes(card_root),
        override_ask=override_ask,
        override_receipt=override_rules.receipt_overrides(card_root),
        transcript=transcript, cards=cards,
        shared_payload=inputs.shared, task_payloads=inputs.tasks,
        questionnaire_paths=inputs.questionnaire_paths,
        categorical_profiles=inputs.categorical, find=find,
        variables=names, attempt_roots=roots, host=host,
        request_log_path=inputs.log_path, batch_id=batch, output_root=root,
        runner_factory=runner_factory, column_loader=column_loader,
        status=status, labor_universe=labor_universe,
        # CHECKER K7: a weight or weight_q conversation gets the weight rule
        # facts of the fill.
        weight_rule=section_session.weight_rule_facts(
            inputs.survey, inputs.shared, find, names, column_loader),
        # CHANGED (2026-10-02, document access): the document list of the
        # fill, so the conversation reaches the files of Doc/Technical.
        documents=inputs.documents,
        # CHANGED (2026-10-04, routes build, addition D): the decision order
        # of the chain, as in the fill.
        chain_check=section_session.chain_check_of(inputs.survey, find, names),
        # CHANGED (2026-10-05, option B): the column index of an LS card.
        column_index=column_index,
        batch_proposals=batch_proposals,
        # CHANGED (2026-10-08, s-start-speed): the start of the message.
        prep_started=prep_started,
    )
    if temporary and session.crosstab is not None:
        session.crosstab.temporary = dict(temporary)
    return session
