"""Run or resume one agent of the harmonization run.

Added (2026-09-30, GEO section run). The owner's go-ahead: "Ok i would rather
build that now than use a variable session."

CHANGED (2026-09-30, B1 run loop): this module runs one agent of the agent
table (schema_catalog.AGENTS). survey_run.py runs the 10 agents in order with
run_agent(). The one-agent command is for tests and reruns:

    python3 Codes/harmonization/harmonize.py <survey folder> --section GEO

After the plan page and its yes, one agent does these steps:

1. It builds or loads the payload of the agent. Each agent has its own
   current pointer, so one payload does not replace another.
2. It reads the saved state of each variable of the agent.
3. The find session runs once per payload revision (billable, within its
   request limit). Its result is saved and reused on a rerun. CHANGED
   (2026-10-04, find variables): it covers only the find variables of the
   agent, the variables that go to the model (run_agent, step 12). The
   labor-status agent (LS) makes no model find when the survey has a
   document: code builds its find from the questionnaire extract
   (questionnaire_extract.find_from_extract). CHANGED (2026-10-05, option
   B): with no document, or with an extract that holds no question, the LS
   find is a model find from the column index, as for every other agent.
4. The fill session runs once for the variables that need a proposal
   (billable, within its request limit). The evidence is trimmed to the shortlist
   of the find. A variable that the find marks ``no_source``, and a variable
   whose fill gives no proposal, get an unresolved proposal from code, with
   no model call. A failed find gives each variable of the agent an
   unresolved card, and the run goes on (decision D5).
5. For each variable in card order: the local Python executor and the
   Stata block, the checks, the card and the decision. [a] or [k] moves to
   the next variable. [s] on a model card opens a conversation with the
   variable's agent (card_conversation.talk, B4b item 13). On the cards
   that code rules decide, the "waits for" cards and the local-failure
   card, [s] asks for a note as before. CHANGED (2026-10-05, option B):
   lstatus is a variable of the LS fill and gets its card between the
   cards of minlaborage and icls_v. It ran on its own route path
   (lstatus_pilot.run).

A rerun skips every saved step and starts at the first variable with no
decision. A skip counts as a decision, for every variable, lstatus
included. The end line gives the decisions, the requests and the tokens.
No line holds a data value: names, labels, codes and counts only.

CHANGED (2026-09-30, B1 run loop): approved results feed later cards (spec
R5). After [a], the run keeps the approved column in memory
(approved_columns.py). A later payload lists the approvals of the earlier
agents. The executor and the checker of a later card get the approved
columns of its parents (schema_catalog.NEEDS). A variable whose parent is
decided and not approved gets an unresolved card from code, with no model
call (decision D3). On a rerun, each approval is replayed for free and
compared with approval.json. The one-agent command replays the approvals of
the earlier agents and writes nothing for them.

CHANGED (2026-10-01, B4a items 1 to 3): stopping and resuming. Owner (the
investigation fixes 1 to 3, approved with "yes approve"). With the start
check of the command (run_start.StartCheck), a saved payload that no longer
loads is rebuilt only for an agent that the person named in the rebuild
question; another one stops the run with its cause (decision D8).
CHANGED (2026-10-27, check audit): another one gets the resume question at
that point (ask_midrun), and only the answer stop stops the run. A direct
call with no start check keeps the old silent rebuild. A rerun shows
"replaying, free" while it loads the saved payload and replays each
approved card. A gateway error (HTTP 429, 500, 502, 503 or 504, a
connection error or a timeout) in a paid step stops the run with one line
that names the agent, the step and the status: "Run the command again to
retry it." The receipt of the interrupted fill says "interrupted", so the
rerun repeats that fill by itself.

CHANGED (2026-10-03, hotfix): [s] never runs a find or a questionnaire
read. It uses the held or saved find (saved_find_of), and with none the
conversation works from the card and the message (owner: "Thats wrong"
about a new find). The compare build had the same rule; the stack keeps
the hotfix code.

CHANGED (2026-10-03, compare): when the run asked the benchmark questions,
[s] on the lstatus card with a note that asks to compare runs one
comparison session (benchmark_compare.compare_card) in place of the retry.
Owner, 2026-10-03: "so i can ask it, can you compare our estimates with the
official report or ILOSTAT?". The card keeps its attempt, and it shows again
with its COMPARE rows. Another note is the retry of before. (CHANGED
2026-10-04, lstatus fix A1: the lstatus card opens the card conversation,
which compares as on every card. The note and this session are gone from the
run.)

CHANGED (2026-10-04, code compare): before a card of a variable of the
shortlist shows (Codes/benchmarks/shortlist.py), code computes its stored
comparison (stored_compare.refresh), so the card shows the COMPARE block
"stored series, computed by code (no tokens)" with no model request. Owner,
2026-10-04: "its just code i dont understand why its using reasoning? its
just code you can run". A run that asked no benchmark question computes
nothing new. The comparison of the lstatus card starts its live line after
the token question (before_turn). (The lstatus fix A1 removed that
comparison from the run: [s] on the lstatus card opens the card
conversation, which asks the token question first. The lstatus card gets
its stored comparison in route_review.)

CHANGED (2026-10-03, retry question): the start check asks whether to run
a failed find again when its agent has find_failed cards with no decision
and no saved find (run_start.confirm_retry). Owner, 2026-10-03, to the
question "should a run ask 'The DEM find failed. Run it again? (billable)'
at the start?": "yes". After a yes, the pre-pass of the agent puts those
cards into the fill batch, as the refill from a saved find does, so the
find runs (paid; for LS, the questionnaire read) and the fill gives the
cards. With no yes, nothing changes and no request starts.

CHANGED (2026-10-04, lstatus fix A1 and A2). Owner, 2026-10-04: "Can you fix
lstatus? its still based on the old system i think... then the spawn agent
still ask what should the agent change". The review of lstatus
(scratchpad/lsreview/REPORT.md, option A) found that the lstatus card kept
the pilot loop of 2026-09-29.

1. [s] on every lstatus card (the model card, the fill_failed and
   result_changed cards, and the free copy card labor_age_rule) opens the
   card conversation with the LAB payload. It replaces the note and the
   one-message comparison of the lstatus card. A question gets an answer,
   and a change gives a revised card with no automatic revision. [s] on
   the lstatus card that waits for a parent says why no agent runs.
2. The questionnaire read of LS runs only in the pre-pass of the agent (for
   the find of the batch, or for an lstatus session of this pass), or after
   a yes to the retry question. The lstatus session and [s] never read. A
   read that failed earlier, with its find_failed cards, waits for the retry
   question. A failed lstatus session shows its reason and its requests.

CHANGED (2026-10-05, option B). The lstatus review (2026-10-04), option B:
"move lstatus onto the normal LS fill with the coming routes". The owner,
2026-10-05: "yes, we have to make that fix, add that... but please push the
whole thing". lstatus is a payload variable of LS (schema_catalog.AGENTS), so
the LS fill fills minlaborage, lstatus and icls_v. The LAB payload, the
route step, the lstatus session, its live line and its automatic revision
are gone (lstatus_pilot.py is gone; its shared helpers are in
run_common.py). These parts stay as code: the labor-age rule and its wait
(_execute_lstatus, NEEDS), the free copy of a routing-only approval
(_copied_attempt), the provided comparison, the labor universe in the LS
fill evidence, the route executor of lstatus and its row-unit gate. The LS
find: with a document, the questionnaire read and the find that code builds
from the extract; with no document, the model find from the column index.
The LS fill evidence holds the column index. [s] on every lstatus card opens
the card conversation, and [s] on the lstatus card that waits for a parent
says why no agent runs.

CHANGED (2026-10-04, build D2b, item 6 of BUILD-PLAN.md section D: "The
version pairs on one card"). Owner, 2026-10-04: "1 2 6 7 ... I think pretty
much they are all important". At the card of industrycat_isic or
occup_isco, code sets the version from the executed codes (pair_step),
writes the version attempt and runs its free local stages. The card shows
the version, and one decision decides both. A version that code cannot set
keeps its own unresolved card after the partner card.

CHANGED (2026-10-07, harmonize-compare, part B). Owner, 2026-10-06: "it only
needs the one that are not recyclable, and it creates the variable cards
built by the harmonization from there". When the survey has a current reuse
plan (<Work>/harmonization/reuse/plan.json of harmonize-compare), each agent
writes the reused attempts of its variables right after the code attempts
and before the pre-pass (reuse_attempts, reuse_cards.build_attempts). A
reused attempt has the origin "reused". It is past the proposal stage, so
it leaves the fill batch, and find_variables leaves it out of the find. Its
card shows like a model card, with [a] [s] [k] [c]: [s] opens the
conversation with the agent (_TALK_FROM), and a parent with no approval
gives "waits for", as for a model card. A survey with no plan file runs as
before.

CHANGED (2026-10-16, card log step 2). The free local stages of an
attempt (check in run_agent) end with card_log.release_revision: an [s]
revision that the runtime accepted gets its card event revision_accepted
with the counts that moved, after its result exists. The screen does not
change. A failed write gives one dim line (card_log.FAILED_LINE).

CHANGED (2026-10-20, the waiting cards). Owner, 2026-10-20, issue 4
options A and B: "Yes do this". [s] on every "waits for" card of a variable
that an agent fills opens the card conversation. While a parent has no
approved result, the conversation answers questions only: it explains the
wait and the way to the parent card, and a change request gets one plain
line, so the card does not change. A "waits for" card of a variable that
code makes gives one line with no request. The key [s] says "(billable)"
only when [s] can make a model call (spawn_billable). Before, [s] kept the
note on every "waits for" card but the lstatus card.

CHANGED (2026-10-26, cards at the end). Owner, 2026-10-26: "It's not one
find for all variables. It's just that you have still the 9 agents, like
the 9 separate find and fill sessions ... And then all the proposals, all
the variable cards would just happen in the end." The whole run calls
run_agent two times for each agent (survey_run.py). The phase FILLS runs
steps 1 to 4 and keeps the payload for the second call. The phase CARDS
runs step 5. A later payload lists the open variables of the earlier
agents (deferred_dependencies), so a fill can name such a parent with the
pin DRAFT, as fill 2 of tier 1 does. Each card
executes and checks with the approved columns of the moment it shows.
A --section run and a tier 1 run keep one call (phase None).

CHANGED (2026-10-26, set to missing and the end of the run). Owner,
2026-10-26: "a s k c and m for missing", "all skipped will be reviewed
again in the end" and "Can't I go back to it?". A card that the person set
to missing ([m], proposal_review.save_missing) is decided: its all-missing
column goes in the store of the run (adopt_missing), as an approved column
does, so a later card that reads it runs with blank values. The card pass
of each agent gives a CardReview for each card (state.reviews).
end_review uses them after the last card of the whole run: the skipped
cards again (skipped_review), the BENCHMARKS table (benchmark_table) and
the question of a review (review_question). A new decision replaces the
old one in a copy of the attempt (reopen), and the later cards that read
the variable run again (recalculate). The end of input at such a card
names the attempt of before again, so its decision stays.

CHANGED (2026-10-27, from the comparison to the run). Owner, 2026-10-26:
the reused variables are "approved in the end", with "an option to just
inspect". In the card pass of the whole run, a reused card that passes
every check of reuse_cards.code_reason gets its approval from code at its
place in the pass (code_approves), so a later card that reads it runs with
its column. No card shows. The attempt holds the record of reuse_cards
(code-approval.json) beside the normal approval.json. Every other reused
card shows as a normal card. end_review starts with one green count line
(code_line), and the question of a review opens a code-approved card with
all its keys; the new decision replaces the code approval. When a parent
changes, a code-approved card runs again by the rule of recheck: the same
numbers keep the approval (with its record), and other numbers show the
card for the person. A --section run and a tier 1 run show every card.

CHANGED (2026-10-28, the section run): a --section run and a tier 1 run end
with section_end: the count line names a code approval of an earlier whole
run, and the question of a review opens it by its name. The error of the
last group of a --section run gives unresolved cards (agent_failed), and the
run goes on to section_end, as an error of an agent of the whole run goes on
to end_review.
"""
from __future__ import annotations

import contextlib
import copy
from dataclasses import dataclass
from datetime import datetime, timezone
import functools
import hashlib
import inspect
import json
import math
import operator
from pathlib import Path
import re
import sys
import textwrap
import threading
import types
from typing import Any, Callable, Mapping, Sequence
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import benchmark_tools  # noqa: E402
import card_conversation  # noqa: E402
import card_log  # noqa: E402
import checker_layer  # noqa: E402
import child_screen  # noqa: E402
import code_built  # noqa: E402
import rotation_panel  # noqa: E402
import code_cards  # noqa: E402
import constructions  # noqa: E402
import data_checks  # noqa: E402
import document_access  # noqa: E402
import draft_results  # noqa: E402
import escape_keys  # noqa: E402
import payload_builder  # noqa: E402
import plan_choices  # noqa: E402
import plan_page  # noqa: E402
import progress  # noqa: E402
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # noqa: E402 - Codes/readiness, through plan_page
import proposal_runtime  # noqa: E402
import proposal_transport  # noqa: E402
import questionnaire_extract  # noqa: E402
import resume_scan  # noqa: E402
import reference_payload  # noqa: E402 - Added (2026-11-12, reference payload)
import reuse_cards  # noqa: E402
import route_chain  # noqa: E402
import run_common  # noqa: E402
import schema_catalog  # noqa: E402
import second_look  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import stored_compare  # noqa: E402
import template_adapter  # noqa: E402

INTERRUPTED = 130
REVIEW_PENDING = 2
# CHANGED (2026-09-30, B1 run loop): every agent of the agent table can run.
# Spec R3: "`--section <code>` runs one agent, for tests and reruns."
SECTIONS = schema_catalog.AGENT_CODES
AGENT = "section-run"
# CHANGED (2026-10-26, cards at the end): the two phases of run_agent in the
# whole run, and the result of the phase FILLS. Owner, 2026-10-26: "all the
# variable cards would just happen in the end".
FILLS = "fills"
CARDS = "cards"
FILLED = "filled"
# Added (2026-11-21, the card list of a finished survey): the phase of
# run_agent that loads the saved payload of the agent and gives each of its
# cards a review, with no card on the screen, no find, no fill and no write.
# The card list of a harmonized survey opens after this phase. Owner,
# 2026-11-16: the command on a finished survey opens the variable card list
# at once.
LIST = "list"
# The limitation text of an unresolved proposal from code, by its origin.
# CHANGED (2026-09-30, B1 run loop): spec R6 adds four reasons: the find
# failed, the parent is not approved, the construction cannot run yet, and
# the approved result changed. The unresolved card shows each one.
_NEEDED = {
    "no_source": "A column or a question that holds this variable.",
    "fill_failed": "A valid proposal from a new fill ([s] on the card).",
    # CHANGED (2026-10-03, hotfix): [s] no longer runs the find (the text
    # was "A valid find result. [s] runs the find again."). A rerun runs no
    # find either: it fills the card only from a saved find (the pre-pass of
    # run_agent).
    # CHANGED (2026-10-03, retry question): the text was "A valid find
    # result. A rerun fills this card when a find is saved." With no saved
    # find, a rerun now asks to run the find again (run_start.confirm_retry).
    # Owner, 2026-10-03: "yes".
    "find_failed": ("A valid find result. A rerun loads a saved find or "
                    "asks to run it again."),
    "waits_for": "An approved result of the parent variable.",
    # CHANGED (2026-10-16, the leftover plan labels): plain words. It was
    # "The build that runs this construction." Owner, 2026-10-15: no build
    # label in any text a person or a model sees.
    "cannot_run": "A later version of the app that runs this construction.",
    "result_changed": "A new approval of the new result.",
    # CHANGED (2026-10-01, B2 new constructions): spec S2, "When prep's
    # findings are not clear (no household role, no confirmed key, or several
    # candidates), code builds nothing. hhid and pid then get an unresolved
    # card that names the problem."
    "keys_unclear": ("A confirmed unique key from harmonization-prep with a "
                     "household part and one person-line part."),
    # CHANGED (2026-10-01, B4a item 5): a fill that stopped at its request
    # limit, or after 3 requests with no progress, before it finished this
    # variable. Owner, 2026-10-01: "we need to know if the variable is
    # missing because its not looked at."
    "fill_stopped": "A fill that reaches this variable ([s] on the card).",
    # CHANGED (2026-10-06, Escape stops one variable): a variable that the
    # person stopped with Escape during the fill. Owner, 2026-10-06: "Yes,
    # create a key to stop one variable".
    # CHANGED (2026-11-14, [s] on every card): [s] opens the talk now.
    "person_stopped": "A proposal from the talk with the agent ([s] on the card).",
    # CHANGED (2026-10-20, the derivation fallback): the card of a derived
    # variable that code cannot build and the agent gave no proposal for.
    # It said "A later version of the app that runs this construction." (the
    # text of cannot_run), which was wrong here.
    "derive_refused": "A valid proposal from the agent ([s] on the card).",
}
# CHANGED (2026-10-01, B2 new constructions): the variables whose checker
# context takes the keys of the B2 key plan (decision B2-D32).
# CHANGED (2026-10-04, build D2a): and hsize, whose household checks group
# the rows by hhid and the period part of the key.
_KEY_PLAN_VARIABLES = ("hhid", "pid", "weight", "weight_q", "hsize")
# CHANGED (2026-10-01, B2 new constructions, stage 3): the origins of a
# current attempt of industrycat10 or occup after which code derives the
# variable, when its detailed variable and the version are approved (spec
# S7). A cannot_run card counts only when the gate wrote it for a model
# construction (task.json "strategy"), so a card that the derivation step
# writes itself never starts the step again.
# CHANGED (2026-10-01, B4a item 5): fill_stopped counts as fill_failed did,
# because a stopped fill now writes fill_stopped in place of fill_failed.
_DERIVE_FROM = (None, "no_source", "fill_failed", "fill_stopped", "find_failed",
                "result_changed", "result_changed_copy")
# CHANGED (2026-10-01, B4b item 13): the origins of a card on which [s] opens
# a conversation with the agent (decision B4b-D8): a model card (None) and
# the unresolved cards of the reasons no_source, find_failed, fill_failed,
# fill_stopped, cannot_run and result_changed. Owner, 2026-10-01: "lets just
# do A... then that convesatoin agent can also revise the proposal".
# CHANGED (2026-10-04, lstatus fix A1): and the free copy card of lstatus
# (labor_age_rule), whose proposal is a model proposal that runs again with
# the labor-age rule.
# CHANGED (2026-10-07, harmonize-compare, part B): and the reused card of
# the reuse plan (reuse_cards.REUSED). Design section 5.3: "Add "reused" to
# _TALK_FROM, so [s] opens the card conversation."
# CHANGED (2026-10-08, the education-age rule): the origin of the free copy
# of an education result that was saved with the rule pending or before the
# rule (_copied_attempt). Its proposal is a model proposal that runs again
# with the rule, as the copy of lstatus with the labor-age rule.
EDUCATION_AGE_COPY = "education_age_rule"
# CHANGED (2026-10-09, the lstatus group): the origin of the free copy of a
# result of an lstatus group variable that was saved without the group
# record (_group_rule_pending), so it runs again with the group rule. Its
# proposal is a model proposal, as the copy of the education-age rule.
# Owner, 2026-10-09: "It should just be everyone in lstatus = 1".
GROUP_RULE_COPY = "lstatus_group_rule"
# CHANGED (2026-10-20, the derivation fallback): the origin of the card of
# industrycat10 or occup when code cannot derive it from the approved
# detailed variable (derive_step, cannot_derive). The card is a free copy of
# the fill agent's own proposal with the flag DERIVE_FLAG, or, with no agent
# proposal, an unresolved card. [s] opens the conversation on both. Owner,
# 2026-10-20, issue 2: "Yes".
DERIVE_REFUSED = proposal_review.DERIVE_REFUSED
DERIVE_FLAG = ("Code could not derive {variable} from {detail}: {reason}. This "
               "card shows the agent's proposal.")
DERIVE_LOGIC = "code could not derive {variable} from {detail}: {reason}"
# Added (2026-11-12, the talk on a derived card): the NOTES flag of the card
# that code derives again, when the card of before was a result of the talk
# and the approved detailed variable or its version has a new result. The
# attempt of the talk stays in its folder.
DERIVED_AGAIN_FLAG = ("Code derived {variable} again, for example after a new "
                      "approved result of {detail} or {version}. Your change "
                      "of {variable} in the talk is not in this result. [s] "
                      "opens the talk to make the change again.")
# CHANGED (2026-10-27, check audit): the origin of the free copy of an
# approved model proposal whose new run gave another result (adopt,
# changed_copy), and its NOTES flag. [a] approves the new result with no
# model call. Owner, 2026-10-26: "Stop being so anal".
RESULT_CHANGED_COPY = proposal_review.RESULT_CHANGED_COPY
# The task.json mark of such a copy. A copy of a code proposal of a group
# card (the keys, the constants) gets its own card, so NOTES shows the flag
# and [s] opens the talk.
CHANGED_RESULT = "changed_result"
RESULT_CHANGED_FLAG = ("A new run of the approved {variable} proposal gave "
                       "another result, for example after a parent changed. "
                       "This card shows the new result for your decision.")
# CHANGED (2026-11-14, [s] on every card): and the card of a stop of the
# person and the card of an unclear key. Before, [s] asked for a note there.
_TALK_FROM = (None, "no_source", "find_failed", "fill_failed", "fill_stopped",
              "cannot_run", "result_changed", "labor_age_rule",
              reuse_cards.REUSED, EDUCATION_AGE_COPY, GROUP_RULE_COPY,
              DERIVE_REFUSED, RESULT_CHANGED_COPY,
              proposal_review.PERSON_STOPPED, "keys_unclear")
# CHANGED (2026-10-07, harmonize-compare, part B): the origins whose
# proposal meets the parent check (decision D3) like a model proposal.
_PARENT_CHECKED = (None, "labor_age_rule", reuse_cards.REUSED, EDUCATION_AGE_COPY,
                   GROUP_RULE_COPY, DERIVE_REFUSED, RESULT_CHANGED_COPY)
# CHANGED (2026-10-26, cards at the end): the origins of a card of the fill
# pass with no proposal, which the card of the whole run checks for a parent
# of an earlier agent with no approval (the_card).
_NO_PROPOSAL = ("no_source", "find_failed", "fill_failed", "fill_stopped",
                proposal_review.PERSON_STOPPED)
# CHANGED (2026-10-08, the data-minimum candidates): the origins of a
# minimum-age attempt that the data-minimum step reads (minimum_step): a model
# proposal (None) and the no-source card of code, whose proposal names no
# column. Owner, 2026-10-08: "it will check the minimum age, it should just
# present that".
_MINIMUM_FROM = (None, "no_source")
# CHANGED (2026-10-04, lstatus fix A1, F8): the line of [s] on the lstatus
# card that waits for a parent. No agent runs and no note is saved. Before,
# [s] asked for a note, said "Agent revision requested", and wrote the same
# card again.
# CHANGED (2026-10-20, the waiting cards): [s] on every "waits for" card of
# a variable that an agent fills opens the talk (conversation_for), the
# lstatus card included. This line is for a "waits for" card of a variable
# that code makes (a version, hsize, and industrycat10 or occup after their
# approved detailed variable), for every such variable. Owner, 2026-10-20,
# issue 4 options A and B: "Yes do this". It said "No agent runs until
# {them} an approved result." for lstatus only.
# CHANGED (2026-11-14, [s] on every card): no card shows this line now,
# because [s] on a waiting card of code opens the talk with the wait. The
# constant stays for the tests that read it.
WAITS_NO_AGENT = ("{variable} waits for {names}. Code makes {variable} after "
                  "{them} an approved result, so no agent runs.")
# The words of the origin of a "waits for" card (Added 2026-10-20).
WAITS_FOR = "waits_for"
# CHANGED (2026-10-05, option B): SESSION_FAILED, the flag line of a failed
# lstatus session (lstatus fix A2, F13), is gone with that session. A failed
# lstatus proposal is a failed fill, as for every variable.
_FAILED_FILL = "The fill gave no valid proposal for this variable."
# CHANGED (2026-10-01, B4a item 2): the stop line of a gateway error. Owner
# (the investigation fixes 1 and 2, approved with "yes approve"): "The stop
# line names the agent, the step and the HTTP status, and says "Run the
# command again to retry it.""
GATEWAY_STOP = ("The {agent} {step} stopped: the gateway gave {fault}. Run the "
                "command again to retry it.")
# CHANGED (2026-10-03, hotfix): the dim line of [s] when no find is held or
# saved. [s] then runs no find and no read.
NO_SAVED_FIND = ("No saved find for {agent}: the agent works from the card "
                 "and your message.")
# Added (2026-10-22, reuse review fix): the dim line of a reuse record that
# the run could not write. The record is for the card only.
RECORD_NOT_SAVED = ("{variable}: the run could not save the reuse record of the "
                    "card. The run goes on, and the next run saves it.")
# Added (2026-10-27, from the comparison to the run): the dim line of a code
# approval whose record the run could not copy to the kept card, and the
# green count line of the code approvals at the end of the whole run
# (code_line). Owner, 2026-10-26: the reused variables are "approved in the
# end", with "an option to just inspect".
CODE_RECORD_NOT_SAVED = ("{variable}: the run could not copy the record of the "
                         "code approval. The approval stays.")
CODE_APPROVED_LINE = ("Code approved {count} reused variable{s} from the reuse "
                      "plan of {reference}. Type a name at the last question "
                      "to open one.")
# CHANGED (2026-10-04, find variables): the dim line of a variable that goes
# to the model when the find of its agent does not cover it. That happens
# when prep or the folder names change after the find was saved, with the
# same payload, or when a later build sends a variable to the model. The run
# starts no new find; the variable gets an entry with no question
# (covering).
NOT_IN_FIND = ("The {agent} find does not cover {variable}, so the agent gets "
               "no question of the find for it.")
GATEWAY_STOP_NO_STEP = ("The run stopped: the gateway gave {fault}. Run the "
                        "command again to retry it.")
# CHANGED (2026-10-06, Escape stops one variable). Owner, 2026-10-05: "so
# lets say the model is running for a variabel and i want this to stop. how
# do i do taht", and 2026-10-06: "Yes, create a key to stop one variable".
# While a fill runs, Escape asks which variable to stop (ask_stop). KEYS
# gives the key source of each fill (None when stdin is not a terminal), as
# card_conversation.KEYS does for the [s] conversation. A stopped variable
# gets the unresolved card of the origin person_stopped: [s] asks for a note
# and runs one small fill (billable), and [k] skips. A rerun treats that
# card as a skipped card. Ctrl-C (Ctrl-Break on Windows) still stops the run.
KEYS: Callable[[], Any] = escape_keys.terminal_keys
PERSON_STOPPED = proposal_review.PERSON_STOPPED
STOP_HELP = "Esc stops one variable of this fill."
STOP_CHOICE = "Stop which variable? {choices} (Enter goes back): "
STOP_ONE = "Stop {variable}? Type yes to stop it (Enter goes back): "
STOP_NUMBER = "Type a number from 1 to {count}, or press Enter to go back."
STOP_NONE = "Nothing was stopped."
STOPPED_GO_ON = "{variable} stopped. The other variables go on."
STOPPED_LAST = "{variable} stopped. No variable is left, so the fill stops."
STOP_TOO_LATE = "{variable} is not open now. Nothing was stopped."
PERSON_STOP_ISSUE = "You stopped this variable during the fill."
NO_REVISED_STOPPED = "No revised {variable} proposal: you stopped it."
# CHANGED (2026-10-20, the earlier decisions). Owner, 2026-10-20, issue 3:
# "Yes, but i want the option to revisit it rather than it being no card",
# and the choice of design B: one list at the end of the run of the cards
# that an earlier run decided, with a number to reopen each one. The list
# is free: no model call.
EARLIER_ONE = "1 card was kept from an earlier run:"
EARLIER_MANY = "{count} cards were kept from earlier runs:"
EARLIER_QUESTION = "Type a number to reopen a card, or press Enter to go on: "
EARLIER_NUMBER = "Type a number from 1 to {count}, or press Enter to go on."
# CHANGED (2026-10-27, check audit): the reopen is never refused. A card that
# changed opens as it is now, and a saved card that does not pass the check
# of this run opens as an unresolved card result_changed with [s]. The texts
# said "so this decision cannot be reopened here" and "{variable} cannot be
# reopened: its saved card does not pass the check of this run." Owner,
# 2026-10-26: "Stop being so anal".
EARLIER_GONE = "{variable} has another card now. The card shows as it is now."
EARLIER_FAILED = ("The saved {variable} card does not pass the check of this "
                  "run, so it opens as an unresolved card. [s] can give it a "
                  "new proposal.")
EARLIER_FAILED_REASON = ("The saved {variable} card does not pass the check of "
                         "this run.")
EARLIER_NO_CARD = ("{variable} has no card that the run can write now. The "
                   "decision of before stays.")
EARLIER_WAITED = "skipped while it waited for {names}"
EARLIER_APPROVED_NOW = "{names} {verb} approved now"
# The task.json field of the copy of a reopened card: the attempt that held
# the earlier decision.
REOPENED_FROM = "reopened_from"


@dataclass
class EarlierCard:
    """One card that an earlier run decided, so it showed no card in this
    run (Added 2026-10-20, the earlier decisions).

    ``decision`` is the words of the decision, ``mode`` the run mode of the
    attempt ("IND run", "tier 1 run"), ``date`` the day of the decision,
    ``waited`` the parents of a skipped "waits for" card, ``approved`` tells
    whether a parent is approved now (read each time the list shows), and
    ``reopen`` shows the card again in its own agent."""

    variable: str
    decision: str
    mode: str
    date: str
    waited: tuple[str, ...]
    approved: Callable[[str], bool]
    reopen: Callable[[], str]

    def text(self) -> str:
        parts = [self.decision, self.mode] + ([self.date] if self.date else [])
        line = ", ".join(parts)
        if self.waited and all(self.approved(name) for name in self.waited):
            line += "; " + EARLIER_APPROVED_NOW.format(
                names=approved_columns.names_text(self.waited),
                verb="is" if len(self.waited) == 1 else "are")
        return line


@dataclass
class CardReview:
    """The review of one card at the end of the whole run (Added
    2026-10-26, the end of the run).

    The card pass of each agent gives one for each variable of its cards
    and for each automatic variable after its parent, in run order.
    ``outcome`` is the class of the counts, ``reason`` the short reason of
    a skipped card, ``has_card`` tells whether the variable has a card or a
    decision, ``again`` shows the card again with its keys, ``reads`` tells
    whether the card reads one of the names, and ``recheck`` runs the card
    again after a parent changed. ``earlier`` is True for a card that an
    earlier run decided (earlier_review lists it).

    CHANGED (2026-11-02, the general agent): ``talks`` tells whether the
    card opens its card agent: a talk with a model call, and not the
    failure card of a card that code built. An automatic card has False.
    ``keep`` takes the attempt that held the decision before a reopen and
    names it again (keep_before), after an error at the reopened card. A
    card that already holds a new decision keeps it. It is True when it
    gave the decision back. None for a card that has neither, for example
    a card of a test.

    CHANGED (2026-11-19, stored benchmarks after a new weight):
    ``benchmark`` computes the stored comparison of the card again with the
    approved columns of now (stored_compare.refresh_held). It is True when
    the figures changed. recalculate calls it after a new decision on the
    weight or the age. None for a card that has no stored comparison, for
    example an automatic card or a card of a test."""

    variable: str
    outcome: Callable[[], str]
    reason: Callable[[], str]
    has_card: Callable[[], bool]
    again: Callable[[], str]
    reads: Callable[[set], bool]
    recheck: Callable[[], str]
    identity: Callable[[], Any]
    group: tuple[str, ...] = ()
    again_group: Callable[[], tuple[str, tuple[str, ...]]] | None = None
    attempt: Callable[[], Path | None] | None = None
    earlier: bool = False
    talks: Callable[[], bool] | None = None
    keep: Callable[[Path], bool] | None = None
    benchmark: Callable[[], bool] | None = None


def earlier_review(screen: plan_page.Screen, state: "RunState") -> str:
    """The list of the cards that an earlier run decided, at the end of a
    run, and the reopen of one card by its number (Added 2026-10-20, the
    earlier decisions). It returns "paused" when a reopened card waits for
    a decision at the end of input, else "done".

    Owner, 2026-10-20, issue 3, design B. Each line gives the variable, the
    decision, the run mode and the date, and a skipped "waits for" card
    whose parent is approved now says so. A number reopens that card with
    its normal keys, and its new decision replaces the old one (a new
    attempt with its approval.json or skip.json, which the card log reads).
    Then the list shows again with the other cards. Enter, an empty line
    and the end of input go on. Another answer gives one line and asks
    again. No text is cut. No model call runs, except an [s] that the person
    types on a reopened card."""
    while state.earlier:
        entries = list(state.earlier)
        screen.blank()
        screen.line(EARLIER_ONE if len(entries) == 1
                    else EARLIER_MANY.format(count=len(entries)))
        number_width = len(str(len(entries)))
        name_width = max(len(entry.variable) for entry in entries)
        for number, entry in enumerate(entries, 1):
            screen.line(f"  {number:>{number_width}} {entry.variable:<{name_width}}"
                        f"   {entry.text()}")
        answer = screen.ask(EARLIER_QUESTION, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            return "done"
        typed = proposal_review._terminal_text(answer).strip()
        if not typed:
            return "done"
        if not typed.isdigit() or not 1 <= int(typed) <= len(entries):
            screen.dim(EARLIER_NUMBER.format(count=len(entries)))
            continue
        entry = entries[int(typed) - 1]
        state.earlier.remove(entry)
        if entry.reopen() == "paused":
            return "paused"
    return "done"


# CHANGED (2026-10-26, the end of the run): the words of the review after
# the last card. Owner, 2026-10-26: "So it should separate those that were
# skipped. It should only show skipped.", "all skipped will be reviewed
# again in the end", "Then it should ask would you like to review other
# variables approved or set to missing? Understand?" and "if I approve the
# harmonization, then I realize I made a mistake. Can't I go back to it?".
SKIPPED_ONE = "1 card was {skipped}. It shows again now, with all its keys:"
SKIPPED_MANY = ("{count} cards were {skipped}. They show again now, in run order, "
                "with all their keys:")
# CHANGED (2026-10-28, the review question): the question is two lines, the
# head and the prompt, each folded at the line limit (ask_folded). It was one
# prompt of 119 columns that did not wrap.
REVIEW_HEAD = "Would you like to review other variables, approved or set to missing?"
REVIEW_QUESTION = "Type a name or a number, or press Enter to make the do-file: "
# Added (2026-11-12, the list of all cards): the list above the question of a
# review. Owner, 2026-11-12: "when it shows me in the end which variable cards
# to go back to, i should be able to see all the variable cards. It doesnt
# show all of them". Before, the names showed only after an unknown name.
REVIEW_LIST = "The cards of this run ({count}):"
REVIEW_WORDS = {"approved": "approved", "missing": "set to missing",
                "skipped": "skipped", "open": "no decision",
                "unresolved": "unresolved"}
REVIEW_EARLIER = "decided in an earlier run"
# Added (2026-10-28, the section run): the prompt of a --section run and a
# tier 1 run (section_end), which make no do-file after the question.
REVIEW_SECTION = "Type a name or a number, or press Enter to end the run: "
REVIEW_NAMES = "Type one of these names: "
NO_CARD = "{variable} has no card in this run."
# Added (2026-11-14, go back to a card): the outcome of the_card when the
# talk on the card queued an earlier card (RunState.go_to).
GO_BACK = "go_back"
# Added (2026-11-20, the review key): the outcome of a card after [r], and
# the words of the list that [r] shows. Owner, 2026-11-15: "i want an option
# in each variable card to type [r] to show me to main screen where i can see
# the previous variables harmonized, the current variable card, then i can
# jump back to the previous one from there". The mockup of 2026-11-16 has
# these words.
CARD_LIST = proposal_review.LIST_OUTCOME
LIST_PROMPT = ("Type a name or a number to open an earlier card, or press Enter "
               "to go back to {variable}: ")
LIST_THIS = "this card"
LIST_KEPT = "{variable} keeps its decision: {words}."
# Added (2026-11-02, the general agent): the dim line of a card that the
# general agent opens for a change when the card has no card agent. The
# card opens with its keys, and no request goes to a model.
NO_CARD_AGENT = "{variable} has no card agent, so its card opens with its keys."
# Added (2026-11-14, the general agent): the agent question after the
# question of a review. Owner, 2026-11-13: a yes-or-no question first, and a
# yes opens the chat box. The token figure is the mean size of one request
# of this run (request_tokens).
AGENT_HEAD = "Before we export the do-file, would you like to spawn an agent?"
AGENT_CAN = ("The agent can change cards, read the documents and the GLD pages, "
             "and answer questions.")
AGENT_COST = ("Each message uses at most {requests} requests, "
              "about {each:,} tokens a request.")
AGENT_COST_UNKNOWN = ("Each message uses at most {requests} requests. "
                      "The size of a request is not known yet.")
AGENT_CARDS = ("Each card that the agent changes adds at most {requests} requests "
               "of its card agent.")
AGENT_ASK = "Type yes to spawn the agent (billable), or press Enter to export the do-file: "
AGENT_SKIPPED = "No request was sent."
KEPT_SAME = "{variable} keeps its approval: its numbers did not change."
# Added (2026-10-27, do-file notes): the dim line of keep_before when the
# talk of the card changed the do-file notes and the person decided
# nothing. The decision of before keeps its notes.
NOTES_KEPT = ("{variable} keeps the do-file notes of its earlier decision. Decide "
              "on the card to change them.")
BENCHMARK_INPUTS = ("The approved {names} {verb} missing, so the column ours has no "
                    "value.")
BENCHMARK_HEAD = ("variable", "measure", "ours", "published", "source", "gap")
_VERDICT_WORDS = {"pass": "ready for your decision", "review": "ready for your decision",
                  "fail": "approval is unavailable for this result",
                  "blocked": "approval is unavailable for this result"}


def verdict_words(status: Any) -> str:
    """The short reason of a skipped card: the words of its verdict."""
    return _VERDICT_WORDS.get(str(status), "no checked result")


def _point_current(survey: Path, payload: Any, variable: str, attempt: Path) -> None:
    """Name ``attempt`` in current.json of the variable again (Added
    2026-10-26, the end of the run). The attempt is one that the pointer
    named before, under the same payload."""
    root = run_common._harmonization_root(survey)
    task = run_common._read_json(attempt / "task.json", "attempt task")
    section_session._atomic_json(root / "variables" / variable / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt.name,
        "attempt_ref": attempt.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (attempt / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(attempt / "task.json"),
        },
        "started_at_utc": task.get("started_at_utc")
        or datetime.now(timezone.utc).isoformat(),
    }, root=root)


def _hanging(screen: plan_page.Screen, head: str, words: Sequence[str], *,
             color: str = "dim") -> None:
    """One line of ``head`` and words joined with ", ". A wrapped line starts
    under the first word. No word is cut."""
    pad = 2 if screen.styled else 0
    room = max(20, survey_width() - pad - len(head))
    pieces = textwrap.wrap(", ".join(words) + ".", room, break_on_hyphens=False,
                           break_long_words=False) or [""]
    screen.line(screen.c(color, head + pieces[0]))
    for piece in pieces[1:]:
        screen.line(screen.c(color, " " * len(head) + piece))


def survey_width() -> int:
    """The widest line of the screens of the run, in columns."""
    return proposal_review.LINE_LIMIT


def ask_folded(screen: plan_page.Screen, head: str, prompt: str) -> str | None:
    """One question in the question color: ``head`` on its own lines, then
    ``prompt``, which the person answers on its line. Each part folds at the
    line limit of the card screen (survey_width), and no word is cut. A
    prompt that folds asks on its last piece. The answer of screen.ask, or
    None at the end of input.

    Added (2026-10-28, the review question). The question of a review was one
    prompt of 119 columns.

    CHANGED (2026-11-02, the general agent): the fold and the print of the
    lines before the prompt are print_folded, which the chat of the general
    agent calls alone on a terminal. The lines do not change."""
    color = plan_page.theme.QUESTION_COLOR
    lines = _folded(head) + (_folded(prompt.rstrip()) or [prompt.rstrip()])
    for piece in lines[:-1]:
        screen.emit(screen.c(color, piece))
    tail = prompt[len(prompt.rstrip()):]
    return screen.ask(lines[-1] + tail, color=color)


def _folded(text: str) -> list[str]:
    """``text`` folded at survey_width with no word cut, or [] for a text
    with no character (Added 2026-11-02, the general agent, from
    ask_folded)."""
    if not text.strip():
        return []
    return textwrap.wrap(text, survey_width(), break_long_words=False,
                         break_on_hyphens=False) or [text]


def print_folded(screen: plan_page.Screen, head: str) -> None:
    """Print ``head`` in the question color, folded at the line limit of the
    card screen, with no word cut (Added 2026-11-02, the general agent).
    ask_folded prints its head in the same way. On a terminal the chat of
    the general agent prints the head of the review this way, and the chat
    box asks under it."""
    color = plan_page.theme.QUESTION_COLOR
    for piece in _folded(head):
        screen.emit(screen.c(color, piece))


def _bullet_rows(screen: plan_page.Screen,
                 rows: Sequence[tuple[str, str]]) -> None:
    """One bullet for each (name, words) row: the name in bold, the words
    in the normal color, the words of every row in one column. A wrapped
    line starts under the words of its row."""
    pad = 2 if screen.styled else 0
    width = max(len(name) for name, _words in rows) + 2
    lead = len(screen.marks["bullet"]) + 1
    room = max(20, survey_width() - pad - lead - width)
    for name, words in rows:
        pieces = textwrap.wrap(words, room, break_on_hyphens=False) or [""]
        # CHANGED (2026-10-27, screen layout): the bullet is blue, as on
        # the cards and the compare page.
        screen.line(screen.c("c", screen.marks["bullet"]) + " "
                    + screen.c("b", f"{name:<{width}}")
                    + pieces[0])
        for piece in pieces[1:]:
            screen.line(" " * (lead + width) + piece)


def recalculate(state: RunState, name: str, before: Any) -> str:
    """Run again the later cards that read ``name`` after its new decision,
    in run order, as the card pass does. A card whose new result is the
    same keeps its decision and changes nothing after it. "end" at the end
    of input, else "done".

    CHANGED (2026-11-19, stored benchmarks after a new weight): after a new
    decision on the weight or the age (benchmark_tools.SHARE_INPUTS), code
    also computes the stored comparison of each later approved card again,
    in run order (_benchmark_again). No agent runs and no model request
    goes. Each approval stays, and the figures and the gap flags follow the
    new weight. Before, each card kept the figures of the weight that was
    approved when the card showed. Owner, 2026-11-19: "Yes add that, it
    should be like recalculate"."""
    reviews = state.reviews
    if name not in reviews or reviews[name].identity() == before:
        return "done"
    changed = {name}
    shares = name in benchmark_tools.SHARE_INPUTS
    order = list(reviews)
    for other in order[order.index(name) + 1:]:
        review = reviews[other]
        try:
            reads = review.reads(changed)
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError):
            reads = False
        if reads:
            prior = review.identity()
            result = review.recheck()
            if result in {"end", "paused"}:
                return "end"
            if result != "kept" or review.identity() != prior:
                changed.add(other)
        if shares:
            _benchmark_again(review)
    return "done"


def _benchmark_again(review: CardReview) -> None:
    """Compute the stored comparison of one approved card again (Added
    2026-11-19, stored benchmarks after a new weight). A card with no
    ``benchmark``, a card that is not approved, and a card with no stored
    benchmark stay as they are. A failure leaves the figures of before, as
    the card does before it shows."""
    if review.benchmark is None:
        return
    try:
        if review.outcome() != "approved":
            return
        review.benchmark()
    except Exception:  # noqa: BLE001 - the card keeps the figures of before
        return


def skipped_review(screen: plan_page.Screen, state: RunState) -> str:
    """The first part of the end of the run: the skipped cards of this run.

    One header line with the count, one bullet for each skipped variable
    with its short reason, then each skipped card again, in run order, with
    all its keys. A card that the person skips again stays skipped. A new
    decision runs the later cards that read the variable again
    (recalculate). A card that an earlier run decided is on the list of
    earlier_review instead. With no skipped card nothing prints. "end" at
    the end of input: every skip that is left stays."""
    entries = [item for item in state.reviews.values()
               if not item.earlier and item.outcome() == "skipped"]
    if not entries:
        return "done"
    screen.blank()
    skipped = screen.c("y", "skipped")
    screen.line(SKIPPED_ONE.format(skipped=skipped) if len(entries) == 1
                else SKIPPED_MANY.format(count=len(entries), skipped=skipped))
    _bullet_rows(screen, [(item.variable, item.reason()) for item in entries])
    groups: set[tuple[str, ...]] = set()
    shown: set[str] = set()
    for item in entries:
        if item.variable in shown or item.outcome() != "skipped":
            continue
        if item.group and item.again_group is not None and item.group not in groups:
            groups.add(item.group)
            members = [state.reviews[name] for name in item.group if name in state.reviews]
            before = {member.variable: member.identity() for member in members}
            result, names = item.again_group()
            shown |= set(names)
            if result == "end":
                return "end"
            for member in members:
                if member.variable in names and recalculate(
                        state, member.variable, before[member.variable]) == "end":
                    return "end"
            # A member that code did not build shows its own card below.
            if item.variable in shown:
                continue
        before = item.identity()
        if item.again() == "end":
            return "end"
        if recalculate(state, item.variable, before) == "end":
            return "end"
    return "done"


def benchmark_table(screen: plan_page.Screen, state: RunState) -> None:
    """The second part of the end of the run: one BENCHMARKS table of the
    approved variables that have a stored published figure.

    The rows come from the stored comparison of each card (stored_compare,
    the part "stored" of comparison.json), which code computed with no
    lookup and no network call. One row for each measure with a published
    figure. A gap of more than benchmark_tools.GAP_FLAG_POINTS is yellow.
    When the approved weight or the approved age is missing, one line says
    so. With no stored figure nothing prints."""
    rows: list[tuple[str, ...]] = []
    for name, item in state.reviews.items():
        if item.outcome() != "approved":
            continue
        attempt = item.attempt() if item.attempt is not None else None
        record = benchmark_tools.read_record(attempt) if attempt is not None else None
        stored = record.get(stored_compare.STORED) if isinstance(record, Mapping) else None
        if not isinstance(stored, Mapping) or stored.get("variable") != name:
            continue
        for group in stored.get("groups") or []:
            if not isinstance(group, Mapping):
                continue
            for row in group.get("rows") or []:
                if not isinstance(row, Mapping) \
                        or not isinstance(row.get("published"), (int, float)) \
                        or isinstance(row.get("published"), bool):
                    continue
                rows.append((name, proposal_review._terminal_text(row.get("label")).strip(),
                             stored_compare._cell(row.get("ours")),
                             stored_compare._cell(row.get("published")),
                             f"{group.get('source')} {group.get('year')}",
                             stored_compare._cell(row.get("gap"))))
    if not rows:
        return
    widths = [max(len(BENCHMARK_HEAD[index]), *(len(row[index]) for row in rows)) + 2
              for index in range(len(BENCHMARK_HEAD))]

    def line(cells: Sequence[str], *, head: bool = False) -> str:
        parts = []
        for index, (cell, width) in enumerate(zip(cells, widths)):
            text = f"{cell:>{width - 2}}  " if index in (2, 3, 5) else f"{cell:<{width}}"
            if head:
                text = screen.c("dim", text)
            elif index == 0:
                text = screen.c("b", text)
            elif index == 5:
                try:
                    flagged = abs(float(cell)) > benchmark_tools.GAP_FLAG_POINTS
                except ValueError:
                    flagged = False
                text = screen.c("y", text) if flagged else text
            parts.append(text)
        return "".join(parts).rstrip()

    lines = [line(BENCHMARK_HEAD, head=True), *(line(row) for row in rows)]
    missing = [name for name in benchmark_tools.SHARE_INPUTS
               if not any(value is not None for value in state.approved.column(name) or [])]
    # CHANGED (2026-11-04, benchmark weights): a weight that is blank in
    # every row gives the one message of every screen, which names the
    # column, and a weight that is blank in part of the rows gives a flag
    # with the count of those rows. Before, an approved weight of blanks
    # gave "-" in the column ours with no line. Owner, 2026-11-04: "Yes
    # please do the weights fix adn the spacing".
    weight = state.approved.column("weight")
    blank = weight is not None and benchmark_tools.weight_all_blank(weight)
    if blank:
        missing = [name for name in missing if name != "weight"]
    flags: list[str] = []
    if missing:
        flags.append(BENCHMARK_INPUTS.format(names=approved_columns.names_text(missing),
                                             verb="is" if len(missing) == 1 else "are"))
    if blank:
        flags.append(benchmark_tools.WEIGHT_BLANK)
    elif weight is not None and benchmark_tools.weight_blank_rows(weight):
        flags.append(benchmark_tools.weight_part_words(
            benchmark_tools.weight_blank_rows(weight)))
    for index, text in enumerate(flags):
        lines += ([""] if index == 0 else []) + [
            screen.c("y", screen.marks["flag"]) + " " + piece if number == 0
            else "  " + piece for number, piece in enumerate(
                textwrap.wrap(text, proposal_review.LINE_LIMIT
                              - proposal_review.CARD_LABEL - 6))]
    # The block starts with one blank line and the thin rule (_block).
    proposal_review._block(screen, "BENCHMARKS", lines)


def card_lines(state: Any, names: Sequence[str], *,
               current: Sequence[str] = (),
               words_of: Mapping[str, str] = REVIEW_WORDS) -> list[str]:
    """The lines of a list of cards: the head with the count, then one line
    for each name, in the order of ``names``, with its number and its
    decision (Added 2026-11-20, the review key, from review_question).

    The list at the end of the run and the list of the key [r] both use
    it. A name in ``current`` is the card on the screen, so its words start
    with LIST_THIS. A card that an earlier run decided says so after a
    comma. A decision that cannot be read gives "no decision", and the line
    stays.

    CHANGED (2026-11-21, the card list of a finished survey): ``words_of``
    gives the words of each decision. The list of a finished survey uses
    FINISHED_WORDS, so a card with no decision says "undecided". The other
    lists keep REVIEW_WORDS."""
    lines = [REVIEW_LIST.format(count=len(names))]
    number_width, name_width = len(str(len(names))), max(map(len, names), default=0)
    for number, name in enumerate(names, 1):
        item = state.reviews[name]
        try:
            found = item.outcome()
        except Exception:  # noqa: BLE001 - the list still shows the name
            found = "open"
        words = words_of.get(found, str(found))
        if name in current:
            words = LIST_THIS + ", " + words
        elif item.earlier:
            words += ", " + REVIEW_EARLIER
        lines.append(f"  {number:>{number_width}} {name:<{name_width}}   {words}")
    return lines


def card_list(screen: plan_page.Screen, state: Any, current: Sequence[str],
              back: str) -> str | None:
    """The list of the key [r] on a card of the run: the name of the earlier
    card to open, or None to go back to the card (Added 2026-11-20, the
    review key).

    The list holds the cards that the card pass of this run ended
    (RunState.passed) and then the card on the screen (``current``), in run
    order. A number or a name of an earlier card gives that name. Enter, an
    empty line, the name or the number of the card on the screen, and the
    end of input give None. Another answer gives the line REVIEW_NAMES with
    the names, and the list shows again. ``back`` is the name of the card
    in the prompt. No request goes to a model."""
    passed = getattr(state, "passed", set())
    while True:
        names = [name for name, item in state.reviews.items()
                 if name in current or (name in passed and item.has_card())]
        screen.blank()
        for line in card_lines(state, names, current=current):
            screen.line(line)
        answer = ask_folded(screen, "", LIST_PROMPT.format(variable=back))
        if answer is None:
            screen.end_prompt_line()
            return None
        typed = proposal_review._terminal_text(answer).strip()
        if not typed:
            return None
        if typed.isdigit() and 1 <= int(typed) <= len(names):
            typed = names[int(typed) - 1]
        match = next((name for name in names if name.casefold() == typed.casefold()),
                     None)
        if match is None:
            _hanging(screen, REVIEW_NAMES, names)
            continue
        return None if match in current else match


def review_question(screen: plan_page.Screen, state: RunState, *,
                    prompt: str = REVIEW_QUESTION) -> str:
    """The third part of the end of the run: the question of a review.

    CHANGED (2026-11-12, the list of all cards): the list of every card of
    the run, with its decision, shows above the question each time, and a
    number opens a card as its name does.

    A name opens the card of that variable with its keys. The new decision
    replaces the old one, and the later cards that read the variable run
    again (recalculate). Then the question comes again. An unknown name
    gives one line with the names that can be reviewed. Enter, an empty
    line and the end of input go on to the do-file step. "end" after the
    end of input at a card, else "done".

    CHANGED (2026-10-28, the section run): ``prompt`` is the line that the
    person answers, REVIEW_SECTION in a --section run.

    CHANGED (2026-11-20, the review key): card_lines makes the lines of the
    list. The list of the key [r] uses the same function, so both lists
    have the same form and the same words. The lines do not change."""
    while True:
        names = [name for name, item in state.reviews.items() if item.has_card()]
        if not names:
            return "done"
        screen.blank()
        # Every card of the run, in run order, with its decision. A number
        # or a name opens the card.
        for line in card_lines(state, names):
            screen.line(line)
        answer = ask_folded(screen, REVIEW_HEAD, prompt)
        if answer is None:
            screen.end_prompt_line()
            return "done"
        typed = proposal_review._terminal_text(answer).strip()
        if not typed:
            return "done"
        if typed.isdigit() and 1 <= int(typed) <= len(names):
            typed = names[int(typed) - 1]
        match = next((name for name in names if name.casefold() == typed.casefold()),
                     None)
        if match is None:
            _hanging(screen, REVIEW_NAMES, names)
            continue
        item = state.reviews[match]
        before = item.identity()
        if item.again() == "end":
            return "end"
        if recalculate(state, match, before) == "end":
            return "end"


def code_line(screen: plan_page.Screen, state: RunState) -> int:
    """The one count line of the code approvals of the reused cards, in
    green, before the skipped cards (Added 2026-10-27, from the comparison
    to the run). It counts the current approvals with a record of
    reuse_cards.code_approval, and it names their reference surveys. With
    none, nothing prints. A wrapped line starts under the first letter of
    the text.

    CHANGED (2026-10-28, the section run): it returns the count, 0 with no
    line, so section_end asks the question of a review only after the
    line."""
    names: list[str] = []
    references: list[str] = []
    for name, item in state.reviews.items():
        try:
            attempt = item.attempt() if item.attempt is not None else None
            record = reuse_cards.code_approval(attempt)
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError):
            record = None
        if record is None:
            continue
        names.append(name)
        reference = proposal_review._terminal_text(record.get("reference") or "").strip()
        if reference and reference not in references:
            references.append(reference)
    if not names:
        return 0
    count = len(names)
    text = CODE_APPROVED_LINE.format(
        count=count, s="s" if count != 1 else "",
        reference=approved_columns.names_text(references) or "the reference survey")
    glyph = screen.marks["done"]
    pad = 2 if screen.styled else 0
    lead = len(glyph) + 1 if screen.styled else 6
    pieces = textwrap.wrap(text, max(20, survey_width() - pad - lead),
                           break_long_words=False, break_on_hyphens=False) or [""]
    screen.blank()
    screen.mark("done", pieces[0], whole=True)
    for piece in pieces[1:]:
        screen.line(screen.c("g", " " * lead + piece))
    return count


def request_tokens(state: RunState) -> int | None:
    """The mean tokens of one request of this run, rounded to the nearest
    1,000 and at least 1,000. None when the run sent no request (Added
    2026-11-14, the general agent)."""
    usage = getattr(state, "usage", None) or {}
    requests = int(usage.get("requests") or 0)
    tokens = int(usage.get("tokens") or 0)
    if requests <= 0 or tokens <= 0:
        return None
    return max(1000, int(round(tokens / requests / 1000.0)) * 1000)


def agent_question(screen: plan_page.Screen, state: RunState) -> bool:
    """The agent question at the end of the run. True only after a typed
    yes (ui.is_yes). Enter, any other answer and the end of input send
    nothing, and the line AGENT_SKIPPED says so. A yes sends nothing too:
    the first message to the agent sends request 1 (Added 2026-11-14, the
    general agent)."""
    each = request_tokens(state)
    requests = session_limits.GENERAL_REQUESTS
    cost = (AGENT_COST.format(requests=requests, each=each) if each is not None
            else AGENT_COST_UNKNOWN.format(requests=requests))
    for line in (AGENT_HEAD, AGENT_CAN, cost,
                 AGENT_CARDS.format(requests=session_limits.MAX_TALK_REQUESTS)):
        print_folded(screen, line)
    answer = ask_folded(screen, "", AGENT_ASK)
    if answer is None:
        screen.end_prompt_line()
    elif ui.is_yes(answer):
        return True
    screen.dim(AGENT_SKIPPED)
    return False


def end_review(screen: plan_page.Screen, state: RunState, *,
               chat: Callable[[plan_page.Screen, RunState], str] | None = None
               ) -> str:
    """The end of the whole run, after the last card (Added 2026-10-26,
    the end of the run): the skipped cards, the list of the cards of an
    earlier run (earlier_review), the BENCHMARKS table and the question of
    a review. "paused" when a card of earlier_review waits for a decision,
    else "done". The end of input at a card keeps the decision of before,
    and the run goes on to the do-file step.

    CHANGED (2026-10-27, from the comparison to the run): one green count
    line of the code approvals comes first (code_line).

    CHANGED (2026-11-02, the general agent): ``chat`` is the chat of the
    general agent (general_agent.chat_for): a name still opens its card for
    free, other text goes to the agent, and Enter goes on to the do-file
    step. CHANGED (2026-11-14, the general agent): the question of a review
    with the list of all cards stays. After it, the agent question comes
    (agent_question), and only a yes opens the chat. With None, or after
    the end of input at a card, no agent question comes. Owner, 2026-11-02: "lets add the general
    harmonizaton agent, with lots of capabilities, to edit do fies and go
    back to previous cards, etc... and address GLD variables not covered in
    the cards. Get it?"."""
    code_line(screen, state)
    ended = skipped_review(screen, state) == "end"
    if earlier_review(screen, state) == "paused":
        return "paused"
    benchmark_table(screen, state)
    if not ended:
        # CHANGED (2026-11-14, the general agent): the question of a review
        # first, then the agent question.
        reviewed = review_question(screen, state)
        if chat is not None and reviewed != "end" and agent_question(screen, state):
            chat(screen, state)
    return "done"


def section_end(screen: plan_page.Screen, state: RunState) -> str:
    """The end of a --section run and of a tier 1 run, after the last card:
    the green count line of the code approvals (code_line), the list of the
    cards of an earlier run (earlier_review), then the question of a review
    when the count line showed, so a code-approved card opens by its name.
    "paused" when a card of earlier_review waits for a decision, else
    "done".

    Added (2026-10-28, the section run). card_pass leaves a code approval
    of an earlier whole run off the list of earlier_review, because the
    count line names it. These runs called earlier_review only, so the
    person could not see or open such a card. The prompt is REVIEW_SECTION,
    because no do-file step follows these runs. A run with no code approval
    ends as before."""
    shown = code_line(screen, state)
    if earlier_review(screen, state) == "paused":
        return "paused"
    if shown:
        review_question(screen, state, prompt=REVIEW_SECTION)
    return "done"


# Added (2026-11-21, the card list of a finished survey): the words of the
# list of a harmonized survey. Owner, 2026-11-19: "when a do file has been
# created is the only requirement, not every variable card decided", so a
# card with no decision is on the list as undecided. The answer fresh does
# what "start fresh" does on the plan page. Owner, 2026-11-19: "dont use
# again use fresh".
FINISHED_WORDS = {**REVIEW_WORDS, "open": "undecided"}
FRESH_WORDS = ("fresh", "start fresh")
FRESH_LINE = ("Type fresh to harmonize the whole survey from scratch. The saved run "
              "is set aside, and nothing starts before your yes.")
NO_CHANGE = "No decision changed. The do-file in Programs stays as it is."
# The results of finished_review.
LIST_UNCHANGED = "unchanged"
LIST_CHANGED = "changed"
LIST_FRESH = "fresh"
LIST_FRESH_FAILED = "fresh_failed"


def decision_marks(state: Any) -> dict[str, tuple[Any, ...]]:
    """One mark for each card of the run: its decision, the identity of its
    approved result and the do-file notes of its decision (Added
    2026-11-21, the card list of a finished survey).

    Two equal sets of marks mean that no decision changed. A card
    that the person opens and approves again with the same result keeps
    its mark, because the identity of a result does not name the attempt.
    A part that cannot be read gives None, and the mark stays."""
    marks: dict[str, tuple[Any, ...]] = {}
    store = getattr(state, "approved", None)
    for name, item in state.reviews.items():
        try:
            found = item.outcome()
        except Exception:  # noqa: BLE001 - the mark still has the name
            found = "open"
        identity = store.identity(name) if store is not None else None
        notes = None
        try:
            attempt = item.attempt() if item.attempt is not None else None
            if attempt is not None:
                notes = proposal_review.decision_notes(attempt)
        except (proposal_review.ProposalReviewError, run_common.RunError,
                OSError, ValueError):
            notes = None
        marks[name] = (found, json.dumps(identity, sort_keys=True, default=str),
                       json.dumps(notes))
    return marks


def finished_review(screen: plan_page.Screen, state: Any, *,
                    fresh: Callable[[], str]) -> str:
    """The card list of a harmonized survey, at the start of the command
    (Added 2026-11-21, the card list of a finished survey).

    The list holds each card of the run, in run order, with its decision,
    and a card with no decision says "undecided". A name or a number opens
    the card with its keys, as at the end of a run, and a new decision
    runs again the later cards that read it (recalculate). The answer fresh
    calls ``fresh``: the list of "start fresh" and its typed yes. It gives
    the status of the fresh question ("moved", "nothing", "kept" or
    "failed"), and "kept" shows the list again. Before a changed decision
    the prompt is REVIEW_SECTION. After one it is the prompt of the end of a
    run (REVIEW_QUESTION).

    The result: LIST_UNCHANGED for Enter, an empty line or the end of
    input with no changed decision, LIST_CHANGED for the same after a
    changed decision, LIST_FRESH after the move of the saved run, and
    LIST_FRESH_FAILED when the move failed. The end of input at a card
    keeps its decision of before, and the list ends. No request goes to a
    model, except an [s] that the person types on a card."""
    start = decision_marks(state)
    while True:
        names = [name for name, item in state.reviews.items() if item.has_card()]
        changed = decision_marks(state) != start
        screen.blank()
        for line in card_lines(state, names, words_of=FINISHED_WORDS):
            screen.line(line)
        print_folded(screen, REVIEW_HEAD)
        for piece in _folded(FRESH_LINE):
            screen.dim(piece)
        answer = ask_folded(screen, "", REVIEW_QUESTION if changed else REVIEW_SECTION)
        if answer is None:
            screen.end_prompt_line()
        typed = proposal_review._terminal_text(answer or "").strip()
        if not typed:
            return LIST_CHANGED if changed else LIST_UNCHANGED
        if " ".join(typed.split()).casefold() in FRESH_WORDS:
            status = fresh()
            if status in ("moved", "nothing"):
                return LIST_FRESH
            if status == "failed":
                return LIST_FRESH_FAILED
            continue
        if typed.isdigit() and 1 <= int(typed) <= len(names):
            typed = names[int(typed) - 1]
        match = next((name for name in names if name.casefold() == typed.casefold()),
                     None)
        if match is None:
            _hanging(screen, REVIEW_NAMES, names)
            continue
        item = state.reviews[match]
        before = item.identity()
        if item.again() == "end" or recalculate(state, match, before) == "end":
            return LIST_CHANGED if decision_marks(state) != start else LIST_UNCHANGED


def ask_stop(screen: Any, names: Sequence[str]) -> str | None:
    """The stop question of Escape during a fill: the variable to stop, or
    None.

    Added (2026-10-06, Escape stops one variable). With two or more open
    variables, one line numbers them, and the person types a number. Enter
    alone, a line with no printable character (an Escape and Enter) and the
    end of input go back. Another answer gives one line and asks again. With
    one open variable, only a typed yes stops it, and any other answer goes
    back. A Ctrl-C at the question goes up and stops the run."""
    names = [str(name) for name in names]
    if not names:
        return None

    def typed(prompt: str) -> str | None:
        # CHANGED (2026-10-15, reply style): the question color of
        # theme.py (cyan).
        answer = screen.ask(prompt, color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            return None
        return proposal_review._terminal_text(answer).strip()

    if len(names) == 1:
        answer = typed(STOP_ONE.format(variable=names[0]))
        return names[0] if answer is not None \
            and ui.is_yes(answer) else None
    choices = "  ".join(f"{number} {name}"
                        for number, name in enumerate(names, 1))
    while True:
        answer = typed(STOP_CHOICE.format(choices=choices))
        if not answer:
            return None
        # CHANGED (2026-10-06, check round 1): a digit that int() does not
        # read ("²", "①") or a number of more than 4,300 digits asks again.
        # Before, its ValueError stopped the run.
        try:
            number = int(answer) if answer.isdecimal() else 0
        except ValueError:
            number = 0
        if 1 <= number <= len(names):
            return names[number - 1]
        screen.mark("fail", STOP_NUMBER.format(count=len(names)), whole=True)


def _takes(function: Callable, name: str) -> bool:
    """True when ``function`` takes the keyword ``name`` (Added 2026-10-20,
    the waiting cards)."""
    try:
        return name in inspect.signature(function).parameters
    except (TypeError, ValueError):
        return False


def _takes_stop(fill: Callable) -> bool:
    """True when the fill takes the key source and the stop question (the
    default fill does; a fill of a test may not). Added (2026-10-06, Escape
    stops one variable)."""
    try:
        parameters = inspect.signature(fill).parameters
    except (TypeError, ValueError):
        return False
    return "keys" in parameters and "stop_question" in parameters


# Decision D4: the error types of a receipt written before B4a that a
# gateway error caused. Such a receipt counts as an interruption, so the
# rerun repeats its fill.
_LEGACY_GATEWAY_ERRORS = frozenset({"InternalServerError", "RateLimitError",
                                    "APIConnectionError", "APITimeoutError"})
# CHANGED (2026-10-01, B4a item 3): the stop of decision D8.
REBUILD_MIDRUN = resume_scan.REBUILD_MIDRUN
# CHANGED (2026-10-27, check audit): in place of the stop, the resume
# question for that agent. The flag line names the agent and the cause.
# The answer stop (run_start.STOP) still stops the run.
MIDRUN_FLAG = ("The saved {code} payload stopped loading during the run: "
               "{cause}.")
MIDRUN_STOP = "stop"
# Added (2026-10-28, the resume question): the dim line of a later stale agent
# when the person typed yes for an earlier one in the same run.
MIDRUN_COVERED = "Your yes above keeps the saved {code} work too. It is free."
# CHANGED (2026-10-20, saved profile): the words of the payload step. The
# line names the dataset and its size, its clock ticks (the payload step is
# the first step of the line), and the last line gives the time of the
# build. Owner, 2026-10-19: "Whats going on here
# exactly why taking too long"; 2026-10-20: "Yes! no need to redo it...".
PAYLOAD_STEP = "building the payload"
PAYLOAD_DATASET = "{name}, {size}"
PAYLOAD_ANY_DATASET = "the assembled dataset"
READING_DATASET = "reading {dataset}"
PAYLOAD_READY = "payload ready in {clock}"
PAYLOAD_SAVED = "payload ready in {clock}, from the saved profile of {name}"
# CHANGED (2026-10-27, check audit): the flag line of a questionnaire PDF
# that the payload leaves out, before the first find of the run.
UNREADABLE_PDF = ("{name} cannot be read as a PDF, so no find and no fill gets "
                  "it. Replace the file to use it.")
UNREADABLE_KEY = "unreadable questionnaires"
# CHANGED (2026-10-27, check audit): the lines of a saved find or extract
# that went to the archive, and of the retry question at once after a failed
# find. The question asks before a paid step, so it stays a typed yes.
SET_ASIDE = ("The saved {agent} {what} does not pass the check of this run, so "
             "it moved to {folder}. Nothing was deleted.")
SET_ASIDE_FAILED = ("The saved {agent} {what} does not pass the check of this "
                    "run, and it could not move to the archive. The run goes on "
                    "without it.")
FIND_AGAIN_LEAD = "The {agent} find gave no valid result, and it can run again now."
FIND_AGAIN_SAVED = ("The {agent} find has no valid saved result now, and it can run "
                    "again now.")
FIND_AGAIN_PROMPT = "Type yes to run the {agent} find again now (Enter skips): "
FIND_AGAIN_SKIPPED = "The next run runs this find again, with no question."


def flag_line(screen: Any, text: str, *, kind: str = "flag") -> None:
    """One flag line folded under its first letter (Screen.mark_wrapped).
    A screen of a test with only mark() gets the whole text on one line.
    Added (2026-10-27, check audit)."""
    folded = getattr(screen, "mark_wrapped", None)
    if callable(folded):
        folded(kind, text, whole=kind == "flag")
    else:
        screen.mark(kind, text, whole=kind == "flag")


def size_text(size: int) -> str:
    """A file size for a person: "1.2 GB", "350 MB", "12 KB" or "512 bytes"."""
    size = max(int(size), 0)
    if size >= 1024 ** 3:
        return f"{size / 1024 ** 3:,.1f} GB"
    if size >= 1024 ** 2:
        return f"{size / 1024 ** 2:,.0f} MB"
    if size >= 1024:
        return f"{size / 1024:,.0f} KB"
    return progress.count(size, "byte")


def _dataset_words(confirmation: Any) -> tuple[str, str]:
    """("assembled.dta, 1.2 GB", "assembled.dta") from the dataset
    confirmation, or the plain words when the run has none."""
    try:
        name = Path(confirmation.path).name
        return PAYLOAD_DATASET.format(name=name,
                                      size=size_text(confirmation.bytes)), name
    except (AttributeError, TypeError, ValueError):
        return PAYLOAD_ANY_DATASET, PAYLOAD_ANY_DATASET


class SectionRunError(run_common.RunError):
    """The section run cannot continue safely. The message is value-free."""


class RebuildNotConfirmed(SectionRunError):
    """A saved payload stopped loading after the start check, and the
    person did not agree to rebuild it (B4a item 3, decision D8).

    CHANGED (2026-10-27, check audit): ``asked`` is True when the resume
    question asked the person (ask_midrun), so the question printed the
    stop line. The run then ends with exit code 0."""

    def __init__(self, message: str, *, asked: bool = False) -> None:
        super().__init__(message)
        self.asked = asked


def stop_lines(screen: plan_page.Screen, error: RebuildNotConfirmed) -> None:
    """The stop line of RebuildNotConfirmed when no question printed one
    (Added 2026-10-27, check audit)."""
    if not getattr(error, "asked", False):
        flag_line(screen, " ".join(str(error).split()))


def _failed_receipt(failure: Mapping[str, Any] | None) -> bool:
    """Whether a failure receipt gives the card fill_failed.

    Added (2026-10-01, B4a item 2). A receipt with the status "failed"
    does, except a receipt written before B4a whose error type is a gateway
    error (decision D4): that one is an interruption, and the rerun repeats
    the fill. An "interrupted" receipt never does."""
    if not isinstance(failure, Mapping) or failure.get("status") != "failed":
        return False
    return failure.get("error_type") not in _LEGACY_GATEWAY_ERRORS


class RunState:
    """The state that the agents of one harmonization run share.

    Added (2026-09-30, B1 run loop). ``usage`` is the one counter of the
    requests and the tokens of the whole run (spec R3: "One counter serves
    all agents. A reused saved step counts 0 requests."). ``payloads`` gives
    the payload of each variable whose agent ran, so the summary line can
    find its current attempt. ``attempt`` is the attempt of the card that is
    open, for the "Saved work" line after a safe failure.

    CHANGED (2026-09-30, B1 run loop): ``approved`` holds the approved result
    columns of the run in memory (spec R5, approved_columns.py).

    CHANGED (2026-10-01, B4a items 1 to 3): ``rebuild`` holds the agents
    whose saved payload the person agreed to rebuild (None: a direct call,
    which keeps the silent rebuild). ``resume`` is the saved run of the
    start check (resume_scan.ResumeScan). ``paid_step`` is (agent, step)
    while a paid step runs, so a gateway stop can name them.

    CHANGED (2026-10-03, retry question): ``retry`` holds the agents whose
    failed find the person agreed to run again at the start
    (run_start.StartCheck.retry). Empty: no find runs again.

    CHANGED (2026-11-14, sections in parallel): ``lock`` guards the counter
    and the open variables when agents run at the same time. Each thread
    has its own ``paid_step``, so a gateway stop names the step of the
    agent that failed. ``gates`` are the gates of a parallel run
    (survey_run), or None in a run of one agent after the other.
    """

    def __init__(self) -> None:
        self.lock = threading.RLock()
        self._local = threading.local()
        self.gates: Any = None
        self.usage: dict[str, int] = {"requests": 0, "tokens": 0}
        self.payloads: dict[str, payload_builder.PayloadBuild] = {}
        self.payload_sections: dict[str, str] = {}
        self.attempt: Path | None = None
        self.approved = approved_columns.ApprovedColumns()
        self.rebuild: frozenset[str] | None = None
        self.resume: Any = None
        self.paid_step: tuple[str, str] | None = None
        self.retry: frozenset[str] = frozenset()
        # CHANGED (2026-10-07, harmonize-compare, part B): the lines of a
        # reuse plan that is not used, said once in a run.
        self.reuse_said: set[str] = set()
        # CHANGED (2026-10-07, final guard check, B4): the calculation
        # binding of the run (section_session.bind_calculations). A change
        # that a calculation makes turns the tool off for the whole run.
        self.calc: Any = None
        # CHANGED (2026-10-16, resume change): the stale agents whose saved
        # work the run keeps after a yes to the resume question
        # (run_start.StartCheck.carry), and the variables whose GLD rules a
        # code update changed (StartCheck.old_rules).
        self.carry: frozenset[str] = frozenset()
        self.old_rules: frozenset[str] = frozenset()
        # CHANGED (2026-10-20, the earlier decisions): the cards that an
        # earlier run decided and that showed no card in this run, in card
        # order (EarlierCard). earlier_review shows them at the end.
        self.earlier: list[EarlierCard] = []
        # CHANGED (2026-10-26, cards at the end): the variables of the
        # earlier agents that have no decision and do not wait for a parent
        # after their fill (the phase FILLS of run_agent). A later payload
        # lists them as deferred dependencies, and the pre-pass of a later
        # agent counts them as open, so their dependents go to the fill.
        self.open_earlier: set[str] = set()
        # The payload, the held records (with no column loader) and the
        # attempt names of the Escape stops of each agent, from its phase
        # FILLS to its phase CARDS.
        self.filled: dict[str, tuple[Any, dict[str, Any], set[str]]] = {}
        # CHANGED (2026-10-26, the end of the run): the review of each card
        # of the run, in run order (CardReview). end_review reads them.
        self.reviews: dict[str, CardReview] = {}
        # CHANGED (2026-10-27, check audit): the flags that the run says
        # once: the questionnaire PDFs that no agent gets, the saved finds
        # that went to the archive, and the agents whose find asked the
        # retry question in this run.
        self.said_once: set[str] = set()
        self.retried: set[str] = set()
        # CHANGED (2026-10-28, second look): the draft results of the run
        # (draft_results.DraftStore), in memory only, next to the approved
        # columns. The step after each fill of a fill group puts the draft
        # of each variable of the agent here, so a later agent reads the
        # drafts of its parents. Owner, 2026-10-28: "Yes, good Lets try to
        # do everything".
        self.drafts = draft_results.DraftStore(self.approved)
        # CHANGED (2026-10-28, second look): the state of the user lens and
        # the second looks of the run (second_look.RunLooks): the stop after
        # 3 sessions in a row with no answer or after a gateway error.
        self.looks = second_look.RunLooks()
        # CHANGED (2026-10-28, the resume question): True after a yes to the
        # resume question during the run (ask_midrun). The yes then keeps the
        # saved work of every later stale agent of the run, with no new
        # question.
        self.midrun_yes = False
        # CHANGED (2026-10-30, card issue): the issue cards that this run
        # wrote (run_agent, issue_card). The free retry of a later run
        # (retry_issue_cards) leaves them as they are.
        self.issue_cards: set[str] = set()
        # CHANGED (2026-11-02, the general agent): the change that the person
        # asked for in the chat of the general agent, for each card that the
        # chat opens: {"first": <text>, "earlier": [{"at", "text", "reply"},
        # ...]}. The talk of the card (conversation_for) takes it and starts
        # on it. The chat sets it before the card opens and takes it away
        # after, so a later card never gets it.
        self.card_requests: dict[str, dict[str, Any]] = {}
        # Added (2026-11-14, go back to a card): the earlier card that the
        # talk on the current card queued (general_tools.TalkCards), or None.
        # The card pass opens it after the talk (go_back).
        self.go_to: str | None = None
        # The card that the card pass shows now. Only its talk gets
        # go_to_card, so a card that opens again offers no second go back.
        self.go_back_from: str | None = None
        # Added (2026-11-20, the review key): the variable whose card shows
        # the key [r] now, or None. The card pass sets it for the card that
        # it shows, and the list of [r] sets it for the earlier card that it
        # opens. Every other card keeps the keys of before, for example a
        # card of the end of the run or a card that runs again after a
        # change.
        self.review_key: str | None = None
        # The variables whose card the card pass of this run ended. The
        # list of [r] shows them as the earlier cards.
        self.passed: set[str] = set()

    @property
    def paid_step(self) -> tuple[str, str] | None:
        return getattr(self._local, "paid_step", None)

    @paid_step.setter
    def paid_step(self, value: tuple[str, str] | None) -> None:
        self._local.paid_step = value


class SharedScreen:
    """The screen of one agent in a parallel run.

    Added (2026-11-14, sections in parallel). The agents share one screen.
    Each call holds one lock, so two agents never draw at the same time.
    The live line shows one plain line for each step (``parallel``)."""

    parallel = True

    def __init__(self, screen: Any, lock: Any) -> None:
        object.__setattr__(self, "_screen", screen)
        object.__setattr__(self, "lock", lock)

    def __getattr__(self, name: str) -> Any:
        value = getattr(self._screen, name)
        if not callable(value):
            return value
        lock = self.lock

        def locked(*args: Any, **kwargs: Any) -> Any:
            with lock:
                return value(*args, **kwargs)
        return locked

    def __setattr__(self, name: str, value: Any) -> None:
        setattr(self._screen, name, value)


def draft_step(survey: Path, payload: Any, section: str, *, state: RunState,
               variables: Sequence[str], names: Sequence[str],
               noted: Sequence[str], column_loader: Callable[[], Mapping[str, Any]],
               screen: Any) -> bool:
    """Compute the draft results of one agent right after one fill (Added
    2026-10-28, second look). It returns True when the drafts are there.

    The step makes no model request and writes no file
    (draft_results.compute_agent). It never stops the run: a fault gives
    one dim line, the agent keeps no draft, and the run goes on. A
    Ctrl-C still goes up to the caller. ``names`` are the variables of the
    fill, whose triggers code computes, and ``noted`` the variables with a
    note of the person."""
    drafts = getattr(state, "drafts", None)
    if drafts is None:
        drafts = state.drafts = draft_results.DraftStore(state.approved)
    drafts.bind(state.approved)
    try:
        draft_results.compute_agent(
            survey, payload, section=section, variables=variables, drafts=drafts,
            column_loader=column_loader, names=names, noted=noted,
            context=benchmark_tools.context_of(survey))
    except Exception:  # noqa: BLE001 - the draft step never stops a run
        drafts.drop(variables)
        screen.dim(draft_results.FAULT_LINE.format(agent=section))
        return False
    return True


def gateway_stop_text(state: RunState, error: BaseException) -> str | None:
    """The stop line of a gateway error, or None for another error.

    Added (2026-10-01, B4a item 2). It names the agent and the step of
    ``state.paid_step`` and the fault (for example "HTTP 500")."""
    fault = section_session.gateway_fault(error)
    if fault is None:
        return None
    if state.paid_step is None:
        return GATEWAY_STOP_NO_STEP.format(fault=fault)
    agent, step = state.paid_step
    return GATEWAY_STOP.format(agent=agent, step=step, fault=fault)


def _agent(section: str) -> schema_catalog.Agent:
    import run_selection

    try:
        return run_selection.agent_for(section)
    except ValueError as error:
        raise SectionRunError(str(error)) from None


def _agent_code_of(variable: str) -> str | None:
    """The code of the agent of the agent table that fills ``variable``, or
    None for a variable of no agent, for example an automatic variable
    (Added 2026-10-20, the waiting cards)."""
    return next((agent.code for agent in schema_catalog.AGENTS
                 if variable in agent.variables), None)


def payload_variables(section: str) -> tuple[str, ...]:
    """The variables of the payload of one agent: its variables in card
    order.

    CHANGED (2026-10-05, option B): every variable of the agent. Before, the
    variable of the route path (lstatus) had its own payload (LAB)."""
    return tuple(_agent(str(section).upper()).variables)


def _load_or_build_payload(
    survey: Path,
    *,
    section: str,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    rebuild: Any = None,
    on_read: Callable[[], None] | None = None,
    deferred_dependencies: Sequence[str] = (),
    ask_resume: Callable[[str], str] | None = None,
) -> payload_builder.PayloadBuild:
    """The current payload of the agent, or a new build when it is stale
    or its tasks differ from the payload variables of the agent.

    CHANGED (2026-10-27, check audit): ``ask_resume`` asks the resume
    question for an agent outside ``rebuild`` whose saved payload stops
    loading during the run. It gets the cause and returns the answer of
    run_start (yes, fresh or stop). yes and fresh build the payload, and
    the caller keeps the saved work after yes. stop raises
    RebuildNotConfirmed. With no ``ask_resume``, the stop of decision D8
    stays. Before, the run always stopped here. Owner, 2026-10-26: "Stop
    being so anal".

    CHANGED (2026-10-26, cards at the end): ``deferred_dependencies`` names
    the open variables of the earlier agents. Only a new build gets them,
    so a current payload keeps its bytes.

    CHANGED (2026-10-20, saved profile): ``on_read`` goes to the build. It
    is called just before a full read of the dataset.

    CHANGED (2026-10-01, B4a item 3): ``rebuild`` is the set of agents
    that the person agreed to rebuild at the start check. When a saved
    pointer exists and its payload does not load (or its tasks differ), an
    agent outside the set stops the run with REBUILD_MIDRUN and its cause.
    Nothing is rebuilt (decision D8). With ``rebuild`` None (a direct call)
    the old silent rebuild stays. A missing pointer is a first build and
    needs no yes.

    CHANGED (2026-09-30, B1 run loop): the variables come from the agent
    table, without the route variable (CHANGED 2026-10-05, option B: with
    every variable of the agent, lstatus included). A new build holds the
    identities of
    the complete approvals of the earlier agents (``approved_dependencies``),
    so a fill can declare a dependency on them (spec R5). A current payload
    whose tasks match is reused as it is, whatever approvals it holds, so its
    saved attempts stay valid. Decision D4: the run does not reopen them."""
    variables = payload_variables(section)
    if not variables:
        raise SectionRunError(f"The section {section} has no active variable.")
    if confirmation is None:
        try:
            confirmation = plan_choices.confirmed_dataset_confirmation(survey)
        except plan_choices.DatasetError as error:
            raise SectionRunError(str(error)) from None
    try:
        current = payload_builder.load_current_payload(
            survey, confirmation=confirmation, section=section)
        if tuple(current.task_paths) == variables:
            return current
        problem = payload_builder.PayloadBuildError(
            "The payload tasks differ from the agent variables.", cause="code",
            detail=resume_scan.VARIABLES_CHANGED)
    except payload_builder.PayloadBuildError as error:
        problem = error
    if rebuild is not None and section not in rebuild \
            and resume_scan.pointer_exists(survey, section):
        cause = resume_scan.cause_text(
            getattr(problem, "cause", None), getattr(problem, "detail", None))
        if ask_resume is None:
            raise RebuildNotConfirmed(REBUILD_MIDRUN.format(code=section,
                                                            cause=cause))
        if ask_resume(cause) == MIDRUN_STOP:
            raise RebuildNotConfirmed(REBUILD_MIDRUN.format(code=section,
                                                            cause=cause),
                                      asked=True)
    return payload_builder.build_and_persist_payload(
        survey, section=section, assigned_variables=variables,
        approved_dependencies=dict(approved_dependencies or {}),
        confirmation=confirmation, on_read=on_read,
        **({"deferred_dependencies": tuple(deferred_dependencies)}
           if deferred_dependencies else {}))


# Added (2026-11-12, reference payload): the lines of a run with a reference.
REFERENCE_FAILED = ("The run could not read the reference {name} ({error}). It runs "
                    "with no reference.")
REFERENCE_COLUMNS = ("{variable}: the find gave no source. The fill gets {columns} from "
                     "the reference {name}.")
FIND_FAILED_REFERENCE = ("The {agent} find gave no valid result. Its variables go to the "
                         "fill with the columns of the reference {name}.")


def reference_of(survey: Path, state: Any, screen: plan_page.Screen | None = None
                 ) -> Mapping[str, Any] | None:
    """The reference payload of the run, or None for a run with no reference.

    Added (2026-11-12, reference payload). Owner, 2026-11-12: "it will only
    create the reference packet only if the survehy is the same, i.e., LFS,
    and the year is not more than 3 years ago" and "it iwll only look at the
    year immediately before it". Code looks for the reference once for each
    run, builds the payload with no model call, saves it as
    Work/harmonization/reference-payload.json of the target, and says one
    line. Each agent of the run then reads the held payload. A reference
    that code cannot read gives one flag line, and the run goes on with no
    reference."""
    if hasattr(state, "reference"):
        return state.reference
    state.reference = None
    try:
        found = reference_payload.find_reference(survey)
    except Exception:  # noqa: BLE001 - a run with no reference
        found = None
    if found is None:
        return None
    try:
        payload = reference_payload.build(found)
        reference_payload.save(run_common._harmonization_root(survey), payload)
    except Exception as error:  # noqa: BLE001 - the flag, then the run of before
        if screen is not None:
            screen.mark("flag", REFERENCE_FAILED.format(
                name=found["name"], error=type(error).__name__), whole=True)
        return None
    state.reference = payload
    if screen is not None:
        screen.dim(reference_payload.run_line(payload))
    return payload


def _verified_records(payload: payload_builder.PayloadBuild, section: str):
    """The shared payload, the tasks and the categorical profile, after the
    manifest check and the categorical profile hash check (the find's own
    check)."""
    return questionnaire_extract._verified_find_inputs(payload, section)


def _unresolved_attempt(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    variable: str,
    *,
    section: str,
    origin: str,
    reason: str | None,
    waits_for: str | None = None,
    strategy: str | None = None,
    model_attempt: str | None = None,
    sources: list[Mapping[str, Any]] | None = None,
    logic: str | None = None,
) -> Path:
    """Write an unresolved proposal from code in a new attempt, with its
    task.json and the moved current.json, as a model attempt has them.

    CHANGED (2026-11-14, card text has no limit): the proposal keeps the
    whole reason, and the card wraps it at the card width. The reason was
    cut at 300 characters, sometimes inside a word. Owner, 2026-11-14: "No
    text cut please, no interruptions, none of these rules of this nature.
    Card text should flow to no limit."

    The execute step writes acceptance.json through the recovery path. The
    checker gives ``blocked`` for the mapping of an unresolved proposal, so
    the card cannot be approved. [k] and [s] work as on any card.

    CHANGED (2026-09-30, B1 run loop): task.json can also hold ``waits_for``
    (the parent name), ``strategy`` (the construction that cannot run yet)
    and ``model_attempt`` (the id of the model attempt that stays in its
    folder, so that build B2 can use it). ``sources`` are the assembled
    source columns of that model proposal, so the card names them.

    CHANGED (2026-10-01, B2 new constructions): ``logic`` is the reason of
    an operation that cannot run, for example "the operation
    concatenate_padded is built by code only". The card shows it as its
    LOGIC line. It holds a column name at most, never a value. Stage 2 of B2
    also writes the problem of prep's key in it, for the origin keys_unclear
    (for example "prep found no household part in the confirmed key").
    """
    if origin not in _NEEDED:
        raise SectionRunError("The origin of the unresolved proposal is unknown.")
    shared, tasks, _categorical, _assigned = _verified_records(payload, section)
    task = tasks[variable]
    schema = task["output"]["schema"]
    version = ((schema.get("properties") or {}).get("schema_version") or {}).get(
        "const", schema_catalog.PROPOSAL_SCHEMA_VERSION)
    issue = " ".join(str(reason or "").split())
    issue = issue or _FAILED_FILL
    proposal = {
        "schema_version": version,
        "variable": variable,
        "survey_id": shared["survey"]["id"],
        "input_revision": copy.deepcopy(payload.input_revision),
        "shared_payload_sha256": task["shared_payload"]["sha256"],
        "status": "unresolved",
        "scope": {"row_unit": shared["scope"]["row_unit"],
                  "applies_if": {"always": True}, "reference_period": None},
        "dependencies": [], "dependency_revisions": {},
        "sources": [copy.deepcopy(dict(item)) for item in sources or []],
        "evidence": [], "questions": [], "bindings": [],
        "construction": None, "domain": None,
        "preserve_and_compare": {
            "provided_source_ids": [], "preserved_names": [],
            "comparison": "not_needed",
            "reason": "An unresolved proposal has no result to compare.",
        },
        "limitations": [{"affected_refs": [], "issue": issue,
                         "needed_evidence": _NEEDED[origin]}],
    }
    inputs = run_common._validation_inputs(payload, proposal, shared, task,
                                           variable=variable)
    validated, _validation = proposal_runtime.validate_submission(
        {"variable": variable, "proposal": proposal}, **inputs)
    root = run_common._harmonization_root(survey)
    attempts = root / "variables" / variable / "attempts"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-{origin.replace('_', '-')}-"
                  + uuid.uuid4().hex[:8])
    attempt = attempts / attempt_id
    section_session._assert_confined_output(attempt, root)
    attempts.mkdir(parents=True, exist_ok=True)
    section_session._assert_confined_output(attempt, root)
    attempt.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(attempt / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": AGENT,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": section,
        "origin": origin,
        **({"waits_for": waits_for} if waits_for else {}),
        **({"strategy": strategy} if strategy else {}),
        **({"model_attempt": model_attempt} if model_attempt else {}),
        **({"logic": logic} if logic else {}),
    }, root=root)
    section_session._atomic_json(attempt / "proposal.json", validated, root=root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": attempt.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (attempt / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(attempt / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return attempt


def _copied_attempt(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    variable: str = "lstatus",
    origin: str = "labor_age_rule",
    fields: Mapping[str, Any] | None = None,
) -> Path:
    """Copy a saved lstatus proposal into a new attempt from code, so that it
    runs again with the labor-age rule (free).

    CHANGED (2026-10-20, the derivation fallback): ``fields`` are more
    task.json fields of the copy, for example the flag and the model
    attempt of the origin DERIVE_REFUSED. They cannot take the place of a
    field that this function writes.

    Added (2026-09-30, B1 run loop). Decision D1: "after age (DEM) and
    minlaborage are approved, the run applies the GLD labor-age rule to
    lstatus ... Then the lstatus approval is complete". A saved lstatus result
    with the rule pending cannot change, so the copy holds the same proposal
    in a new attempt. task.json has the origin ``labor_age_rule``,
    ``copied_from`` and ``revision_of``, so no automatic revision runs. The
    copy is valid for the same lstatus payload only.

    CHANGED (2026-10-05, option B): the payload is the LS payload of
    ``section``, and task.json names that section. It was the LAB payload.
    The rule and the copy do not change.

    CHANGED (2026-10-08, the education-age rule): ``variable`` and
    ``origin`` give the copy of an education result with the origin
    EDUCATION_AGE_COPY, so it runs again with the education-age rule
    (free). The defaults keep the copy of lstatus.

    CHANGED (2026-10-09, the lstatus group): the origin GROUP_RULE_COPY
    gives the free copy of a result of an lstatus group variable, so it
    runs again with the group rule."""
    shared, tasks, _categorical, _assigned = _verified_records(payload, section)
    task = tasks[variable]
    proposal = run_common._read_json(
        attempt / "proposal.json",
        "labor-status proposal" if variable == "lstatus" else f"{variable} proposal")
    if proposal.get("variable") != variable:
        raise SectionRunError(f"The saved proposal is not a {variable} proposal.")
    # CHANGED (2026-10-26, cards at the end): the copy validates with the
    # trusted names of the payload whose proposals may hold the pin DRAFT
    # (run_common._batch_dependency_context), as _carried_attempt does.
    # Before, the copy of such a proposal failed its validation.
    inputs = run_common._validation_inputs(
        payload, proposal, shared, task, variable=variable,
        **run_common._batch_dependency_context(shared))
    validated, _validation = proposal_runtime.validate_submission(
        {"variable": variable, "proposal": proposal}, **inputs)
    root = run_common._harmonization_root(survey)
    attempts = root / "variables" / variable / "attempts"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-{origin.replace('_', '-')}-" + uuid.uuid4().hex[:8])
    copy_root = attempts / attempt_id
    section_session._assert_confined_output(copy_root, root)
    copy_root.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(copy_root / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "agent": AGENT,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": section,
        **{key: value for key, value in (fields or {}).items()
           if key not in {"schema_version", "attempt_id", "agent", "variable",
                          "payload_revision", "shared_payload", "variable_task",
                          "started_at_utc", "section", "origin", "copied_from",
                          "revision_of"}},
        "origin": origin,
        "copied_from": attempt.name,
        "revision_of": attempt.name,
    }, root=root)
    section_session._atomic_json(copy_root / "proposal.json", validated, root=root)
    reuse_cards.copy_assessment(attempt, copy_root)
    # CHANGED (2026-10-28, second look): the free copy keeps the record of a
    # second look of the same proposal, so its card keeps the NOTES lines and
    # the column "before".
    looked = proposal_review.second_look_record(attempt)
    if looked is not None:
        section_session._atomic_json(copy_root / proposal_review.SECOND_LOOK_FILE,
                                     looked, root=root)
    # CHANGED (2026-11-12, reference payload): and the match record of the
    # same proposal, so its card keeps the reference lines of NOTES.
    matched = reference_payload.read_record(attempt)
    if matched is not None:
        section_session._atomic_json(copy_root / reference_payload.MATCH_NAME,
                                     matched, root=root)
    # CHANGED (2026-11-12, section 10): and the record of the primary card
    # of a second-job proposal, so the copy keeps the flag of a primary card
    # that changed.
    if (attempt / reference_payload.PRIMARY_NAME).is_file():
        section_session._atomic_json(
            copy_root / reference_payload.PRIMARY_NAME,
            run_common._read_json(attempt / reference_payload.PRIMARY_NAME,
                                  "primary card record"), root=root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": copy_root.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (copy_root / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(copy_root / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return copy_root


# CHANGED (2026-10-16, resume change): the carry of saved work. Owner,
# 2026-10-15: "It should not make that decision, instead, it should flag and
# say, something has changed... Then, ask the human user... should we still
# continue from where we left off?". After a yes to the resume question
# (run_start.StartCheck.carry), each saved attempt of a stale agent gets a
# copy for the rebuilt payload (_carried_attempt). The fields of task.json
# below come from the rebuilt payload; every other field stays as the saved
# attempt holds it (the origin, the parent attempt, the logic and the
# others), so the card behaves as it did before the stop.
_CARRY_IDENTITY = frozenset({"schema_version", "attempt_id", "variable",
                             "payload_revision", "shared_payload",
                             "variable_task", "started_at_utc", "section"})
# The task.json fields of a carried copy: the saved attempt, and the mark of
# a decided card under GLD rules that a code update changed.
CARRIED_FROM = "carried_from"
OLD_RULES = "old_rules"
# The live line and the summary lines of the carry. They hold the agent
# code and counts only.
CARRY_STEP = "checking again, free"
CARRY_KEPT = "{code}: {cards} kept and checked again for free{noted}."
CARRY_NOTED = ", {count} made under the old rules"
CARRY_AGAIN = ("{code}: {cards} {verb} again: the check on the new inputs "
               "gave another result.")
CARRY_REFUSED = ("The saved {variable} proposal does not pass the rebuilt "
                 "inputs.")


def _earlier_attempt(survey: Path, variable: str, revision: str,
                     section: str, carry: frozenset[str]) -> Path | None:
    """The current attempt of ``variable`` when its pointer names another
    payload revision than ``revision``, or None (Added 2026-10-16, resume
    change).

    The checks are those of resume_scan._current_attempt for the revision
    of the pointer. The attempt is carried only when its agent (task.json
    "section") is one of ``carry``, the stale agents of the yes. A model
    attempt of a session with no section field counts as one of
    ``section``. Any read error gives None.

    CHANGED (2026-10-16, check round 1): an attempt of another run mode is
    carried too, when its agent is in ``carry``. A card of the tier run is
    an attempt of TIER1, and a card of an agent run is an attempt of the
    agent, so a yes after a switch of run modes kept no saved card of the
    other mode. Item rule: "yes keeps every decided card ... NO model call
    on yes"."""
    try:
        root = run_common._harmonization_root(survey)
        pointer = json.loads((root / "variables" / variable / "current.json")
                             .read_text(encoding="utf-8"))
        held = pointer.get("payload_revision") if isinstance(pointer, dict) else None
        if not isinstance(held, str) or held == revision:
            return None
        attempt = resume_scan._current_attempt(survey, variable, held)
        if attempt is None:
            return None
        task = run_common._read_json(attempt / "task.json", "attempt task")
    except Exception:  # noqa: BLE001 - an unreadable attempt is not carried
        return None
    if task.get("section", section) not in carry:
        return None
    return attempt


def _carried_attempt(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    variable: str,
    renamed: Mapping[str, str] | None = None,
    old_rules: bool = False,
    marker: str = CARRIED_FROM,
    task_fields: Mapping[str, Any] | None = None,
) -> Path | None:
    """Copy one saved attempt into a new attempt for the rebuilt payload
    (Added 2026-10-16, resume change). Free: no model call.

    CHANGED (2026-11-04, rotation panel, check round 4 of the build):
    ``task_fields`` sets task.json fields of the copy, and a value None
    removes the field. The carry uses it for the flag of a key that keeps
    the form of an earlier run (the field flag, which the card shows).

    CHANGED (2026-10-20, the earlier decisions): ``marker`` is the task.json
    field that names the saved attempt: CARRIED_FROM for the carry, and
    REOPENED_FROM for the copy of a card that the person reopens from the
    list of earlier decisions (same payload).

    The proposal gets the input revision and the shared payload of the
    rebuilt payload, and it must pass the same validation as a new
    proposal; a refusal raises. A saved attempt with no proposal and a
    failure receipt of its fill gets a copy of the receipt, so the pre-pass
    gives its card as before. An attempt with neither gives None, and its
    variable has no copy. task.json keeps the fields of the saved attempt
    (_CARRY_IDENTITY aside) and names it (carried_from). ``renamed`` maps the
    saved attempts of this carry to their copies, for the partner of a
    version (paired_with). ``old_rules`` marks a decided card whose GLD
    rules a code update changed. The copy has no acceptance and no result:
    the run executes it."""
    shared, tasks, _categorical, _assigned = _verified_records(payload, section)
    if variable not in tasks:
        raise SectionRunError(f"The {section} payload has no {variable} task.")
    task = tasks[variable]
    saved_task = run_common._read_json(attempt / "task.json", "attempt task")
    proposal: dict[str, Any] | None = None
    failure: dict[str, Any] | None = None
    if (attempt / "proposal.json").is_file():
        saved = run_common._read_json(attempt / "proposal.json", f"{variable} proposal")
        if saved.get("variable") != variable:
            raise SectionRunError(f"The saved proposal is not a {variable} proposal.")
        restamped = copy.deepcopy(dict(saved))
        restamped["input_revision"] = copy.deepcopy(payload.input_revision)
        restamped["shared_payload_sha256"] = task["shared_payload"]["sha256"]
        # CHANGED (2026-10-26, cards at the end): a DRAFT pin of a parent that
        # the rebuilt payload approves gets the pin of that approval, so a
        # kept card of the whole run passes the check of the rebuilt inputs.
        # A DRAFT pin of a name that the rebuilt payload still defers stays.
        # Before, every such kept card got the card result_changed.
        pins = restamped.get("dependency_revisions")
        approvals = shared.get("approved_dependencies")
        if isinstance(pins, dict) and isinstance(approvals, Mapping):
            for name, pin in list(pins.items()):
                if pin == proposal_transport.DRAFT_DEPENDENCY_REVISION \
                        and isinstance(approvals.get(name), Mapping):
                    pins[name] = approvals[name].get("result_revision")
        inputs = run_common._validation_inputs(
            payload, restamped, shared, task, variable=variable,
            **run_common._batch_dependency_context(shared))
        proposal, _validation = proposal_runtime.validate_submission(
            {"variable": variable, "proposal": restamped}, **inputs)
    else:
        failure = _failure_record(attempt)
        if failure is None:
            return None
    fields = {key: value for key, value in saved_task.items()
              if key not in _CARRY_IDENTITY}
    for key, value in (task_fields or {}).items():
        if value is None:
            fields.pop(key, None)
        else:
            fields[key] = value
    paired = fields.get("paired_with")
    if isinstance(paired, str) and renamed and paired in renamed:
        fields["paired_with"] = renamed[paired]
    root = run_common._harmonization_root(survey)
    attempts = root / "variables" / variable / "attempts"
    word = "reopened" if marker == REOPENED_FROM else "carried"
    attempt_id = (datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f-")
                  + f"{variable}-{word}-" + uuid.uuid4().hex[:8])
    copy_root = attempts / attempt_id
    section_session._assert_confined_output(copy_root, root)
    copy_root.mkdir(exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    section_session._atomic_json(copy_root / "task.json", {
        "schema_version": "1.0",
        "attempt_id": attempt_id,
        "variable": variable,
        "payload_revision": payload.revision,
        "shared_payload": section_session._artifact_pointer(
            Path(payload.shared_path), root),
        "variable_task": section_session._artifact_pointer(
            Path(payload.task_paths[variable]), root),
        "started_at_utc": started,
        "section": section,
        **fields,
        marker: attempt.name,
        **({OLD_RULES: True} if old_rules else {}),
    }, root=root)
    if proposal is not None:
        section_session._atomic_json(copy_root / "proposal.json", proposal, root=root)
    else:
        section_session._atomic_json(copy_root / "failure.json",
                                     {**dict(failure or {}), "attempt_id": attempt_id},
                                     root=root)
    reuse_cards.copy_assessment(attempt, copy_root)
    section_session._atomic_json(attempts.parent / "current.json", {
        "schema_version": "1.0",
        "variable": variable,
        "attempt_id": attempt_id,
        "attempt_ref": copy_root.relative_to(root).as_posix(),
        "payload_revision": payload.revision,
        "task": {
            "ref": (copy_root / "task.json").relative_to(root).as_posix(),
            "sha256": section_session._sha256(copy_root / "task.json"),
        },
        "started_at_utc": started,
    }, root=root)
    return copy_root


def _carried_record(survey: Path, payload: payload_builder.PayloadBuild,
                    old_revision: str | None, section: str, *,
                    extract: bool) -> None:
    """Copy the saved find of the agent (or, with ``extract``, the saved
    lstatus extract) of ``old_revision`` for the rebuilt payload, when the
    rebuilt payload has none (Added 2026-10-16, resume change). The copy
    names the revision that it came from (copied_from), as the extract of
    questionnaire_extract._legacy_extract does. A copy that does not pass
    the check of the rebuilt payload is removed, so the run never stops on
    it. Free: no model call."""
    if not old_revision or old_revision == payload.revision:
        return
    root = run_common._harmonization_root(survey)
    if extract:
        old = resume_scan.extract_path(root, old_revision)
        new = resume_scan.extract_path(root, payload.revision)
    else:
        old = resume_scan.find_path(root, section, old_revision)
        new = resume_scan.find_path(root, section, payload.revision)
    if new.exists() or not old.is_file():
        return
    try:
        record = json.loads(old.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("payload_revision") != old_revision:
            return
        section_session._atomic_json(new, {
            **record, "payload_revision": payload.revision,
            questionnaire_extract.COPIED_FROM: old_revision}, root=root)
        if extract:
            shared, tasks, _categorical, _assigned = _verified_records(payload, section)
            questionnaire_extract.saved_extract(survey, payload, shared,
                                                tasks[resume_scan.EXTRACT_VARIABLE])
        else:
            questionnaire_extract.load_saved_find(survey, payload, section=section)
    except Exception:  # noqa: BLE001 - a copy that fails its check is removed
        try:
            if new.is_file():
                new.unlink()
        except OSError:
            pass


def _labor_age_pending(attempt: Path) -> bool:
    """True when the saved lstatus result of the attempt has the labor-age
    rule pending."""
    try:
        result = proposal_review._read_result(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        return False
    gate = ((result or {}).get("diagnostics") or {}).get("labor_age_gate")
    return isinstance(gate, Mapping) and gate.get("status") == "pending_dependencies"


def _education_age_pending(attempt: Path) -> bool:
    """True when the saved result of a variable of the education-age rule
    has the rule pending, or was saved before the rule and has no record of
    it (Added 2026-10-08, the education-age rule)."""
    variable = attempt.parent.parent.name
    try:
        if not template_adapter.education_age_rules(variable):
            return False
        result = proposal_review._read_result(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        return False
    if not isinstance(result, Mapping):
        return False
    gate = (result.get("diagnostics") or {}).get(
        proposal_executor.EDUCATION_AGE_GATE)
    return not isinstance(gate, Mapping) or gate.get("status") != "applied"


def _group_rule_pending(attempt: Path) -> bool:
    """True when the saved result of a variable of an lstatus group has no
    record of the group rule of this build: no template universe (saved
    before the rule, or with lstatus not approved), or a template universe
    with no "answered" (saved on 2026-10-08).

    Added (2026-10-09, the lstatus group)."""
    variable = attempt.parent.parent.name
    try:
        if template_adapter.lstatus_rule(variable) is None:
            return False
        result = proposal_review._read_result(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        return False
    if not isinstance(result, Mapping):
        return False
    held = (result.get("diagnostics") or {}).get(proposal_executor.TEMPLATE_UNIVERSE)
    return not isinstance(held, Mapping) or "answered" not in held


def _failed_on_group_checks(attempt: Path) -> bool:
    """True when the saved checker report of the attempt failed, and each
    failed or blocked check is one of the three universe checks of the
    lstatus groups (checker_layer.LSTATUS_GROUP_CODES).

    Added (2026-10-09, the lstatus group). These checks are review lines
    now, so the free copy of such a result is approvable."""
    try:
        checker = proposal_review._read_checker(attempt)
    except (proposal_review.ProposalReviewError, OSError, ValueError):
        return False
    report = checker.get("report") if isinstance(checker, Mapping) else None
    findings = report.get("findings") if isinstance(report, Mapping) else None
    blocking = [item.get("check") for item in findings or []
                if isinstance(item, Mapping)
                and item.get("status") in proposal_review.BLOCKING_STATUSES]
    return isinstance(checker, Mapping) and checker.get("status") == "fail" \
        and bool(blocking) \
        and all(check in checker_layer.LSTATUS_GROUP_CODES for check in blocking)


def _origin(attempt: Path | None) -> str | None:
    """The origin of an attempt from code, or None for a model attempt."""
    if attempt is None:
        return None
    try:
        task = run_common._read_json(attempt / "task.json", "attempt task")
    except run_common.RunError:
        return None
    origin = task.get("origin")
    return origin if isinstance(origin, str) else None


def _current_proposals(survey: Path, payload: payload_builder.PayloadBuild,
                       variable: str, names: Sequence[str]
                       ) -> dict[str, Mapping[str, Any]]:
    """The proposals of the current attempts of ``names`` under the same
    payload, for the data minimum of ed_mod_age or minlaborage, else {}.

    Added (2026-10-07, the later list, item b). A variable with no current
    attempt of this payload, or with no readable proposal, is left out. The
    read never stops the run: the record only adds a flag.

    CHANGED (2026-10-08, the data-minimum candidates): minlaborage reads
    the lstatus proposal too, for the candidates of its data minimum
    (proposal_executor.DATA_MINIMUM_PROPOSALS). It was ed_mod_age only."""
    if variable not in proposal_executor.MINIMUM_AGE_VARIABLES:
        return {}
    found: dict[str, Mapping[str, Any]] = {}
    for name in names:
        try:
            attempt = run_common._current_attempt(survey, payload, variable=name)
            if attempt is None or not (attempt / "proposal.json").is_file():
                continue
            proposal = run_common._read_json(attempt / "proposal.json",
                                             f"{name} proposal")
        except (run_common.RunError, OSError, ValueError):
            continue
        if isinstance(proposal, Mapping) and proposal.get("variable") == name:
            found[name] = proposal
    return found


def _data_minimum_inputs(survey: Path, payload: payload_builder.PayloadBuild,
                         section: str, variable: str
                         ) -> tuple[dict[str, Mapping[str, Any]], list[dict[str, Any]]]:
    """The current proposals that the data minimum of ``variable`` reads, and
    its candidate columns (proposal_executor.data_minimum_candidates).

    Added (2026-10-08, the data-minimum candidates). Owner, 2026-10-08: "it
    needs to identfiy out of all the candidates it addressed during the
    fill, it will check the minimum age, it should just present that". The
    candidates come from the current proposals and from the shortlist of the
    saved find. A find that does not load gives no shortlist. The read never
    stops the run and never starts a model request. Names only."""
    others = _current_proposals(
        survey, payload, variable,
        proposal_executor.DATA_MINIMUM_PROPOSALS.get(variable, ()))
    try:
        saved = questionnaire_extract.load_saved_find(survey, payload,
                                                      section=section)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        saved = None
    shortlist = saved.get("shortlist") if isinstance(saved, Mapping) else None
    return others, proposal_executor.data_minimum_candidates(variable, others,
                                                             shortlist)


def _data_minimum_origin(attempt: Path) -> str | None:
    """The place of the column of a code attempt of a minimum age that code
    picked from the candidates (task.json data_minimum_origin), else None
    (Added 2026-10-08, the data-minimum candidates)."""
    try:
        task = run_common._read_json(attempt / "task.json", "attempt task")
    except run_common.RunError:
        return None
    found = task.get("data_minimum_origin")
    return found if task.get("origin") == code_built.CODE_BUILT \
        and isinstance(found, str) and found else None


# CHANGED (2026-10-27, check audit): the basis of the person keys of the key
# checks when prep gives no confirmed key (_key_context).
ROW_KEY_BASIS = "payload_row_key"


def _key_context(survey: Path, payload: payload_builder.PayloadBuild,
                 row_key: Sequence[str] | None = None, *,
                 before: Mapping[str, Any] | None = None,
                 column_types: Mapping[str, str] | None = None) -> dict[str, Any]:
    """The person keys and the period keys of the assembled dataset, for
    the key checks of wave. Names only.

    Added (2026-09-30, B1 run loop). Spec R5: "The key checks of wave get
    person_keys and period_keys from unique-id-findings.json." The person
    keys are the confirmed unique key of the master dataset, when each key
    is an assembled column. The period keys hold the shared period column of
    the assembly plan when it is in that key. With no file, no key goes in,
    and the check stays blocked.

    CHANGED (2026-10-07, the later list, item d): the period keys are the
    parts of the person keys whose prep role is period
    (payload_builder.period_key_columns), the rule of the payload scope and
    of the key plan of hhid and pid. They were the shared period column of
    the assembly plan, so the wave check and the payload could name two
    different period keys. The master record is the one of
    payload_builder.prep_master_records, so a key that the duplicate step
    resolved counts too."""
    # CHANGED (2026-11-04, rotation panel): when the key plan of hhid and
    # pid is clear, the person keys and the time keys come from the plan
    # (code_built.survey_key_plan). So a time part with the prep role visit,
    # and a time column of a file in slices that the rule took, count as
    # time keys too, and the wave card gets the time parts of a rotation
    # panel (panel_time_parts) for its flag.
    if before is not None:
        plan = code_built.survey_key_plan(survey, before, column_types,
                                          household=False)
        if isinstance(plan, code_built.KeyPlan) \
                and all(name in payload.available_columns for name in plan.person_keys):
            found: dict[str, Any] = {"person_keys": plan.person_keys,
                                     "period_keys": plan.time_keys}
            # CHANGED (2026-11-04, check round 2 of the build): the wave card
            # reads the time parts of the record key with the prep role
            # period. A visit goes to visit_no, not to wave (VAR-wave.md), so
            # the wave check keeps a visit in the person key
            # (panel_visit_parts). After [t] keep, the record key is pid
            # alone, and the wave card gets no flag.
            record_times = set(plan.record_key[1:])
            periods = [part.column for part in plan.time_parts
                       if part.column in record_times and part.prep_role != "visit"]
            visits = [part.column for part in plan.time_parts
                      if part.column in record_times and part.prep_role == "visit"]
            if periods:
                found["panel_time_parts"] = periods
            if visits:
                found["panel_visit_parts"] = visits
            return found
    # CHANGED (2026-10-01, B2 new constructions): the trusted file read is
    # code_built.findings_masters, which the B2 key plan also reads (B2 plan,
    # R5). The rule here does not change: the first master record.
    masters = code_built.findings_masters(survey)
    record = masters[0] if masters else {}
    key = record.get("candidate_key")
    keys: list[str] | None = None
    if record.get("status") == "unique_primary_key_found" \
            and isinstance(key, list) and key \
            and all(isinstance(name, str) and name in payload.available_columns
                    for name in key):
        keys = list(key)
    if keys is None:
        # CHANGED (2026-10-27, check audit): with no confirmed key of prep,
        # the key checks use the row key of the payload, which is unique
        # and complete, and the check gives one review line that says so
        # (specialized_checks, person_key_basis). Before, the check had no
        # key, its blocked line refused [a] on the wave card, and the person
        # could not approve wave. Owner, 2026-10-26: "Stop being so anal".
        rows = [str(name) for name in row_key or ()
                if isinstance(name, str) and name in payload.available_columns]
        if not rows or len(rows) != len(list(row_key or ())):
            return {}
        return {"person_keys": rows,
                "period_keys": payload_builder.period_key_columns(masters, rows)
                if masters else [],
                "person_keys_basis": ROW_KEY_BASIS}
    period = payload_builder.period_key_columns(masters, keys)
    return {"person_keys": keys, "period_keys": period}


def _b2_context(survey: Path, variable: str, before: Mapping[str, Any],
                shared: Mapping[str, Any], *,
                proposal: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The checker context keys of build B2 for one variable.

    Added (2026-10-01, B2 new constructions). The six survey constants get
    ``metadata_expected``, the folder values (spec S1), so the check
    metadata_value compares each value with the folder. hhid, pid, weight
    and weight_q get the keys of the B2 key plan when prep's key is clear
    (decision B2-D32): ``period_keys`` for all four, and ``person_keys``,
    ``household_keys`` and, for pid, ``unique_pid`` for hhid and pid. These
    keys come after the B1 keys, so they win. wave keeps the B1 keys. With
    no clear key, every variable keeps the B1 keys. Names only.

    CHANGED (2026-10-01, B4b item 16): weight and weight_q get the key
    ``weight_rule``, the facts of code_built.weight_facts for the source
    column of the proposal (the source of a copy, of a retained column, of
    divide_by_periods, or the sole distinct source of an arithmetic formula).
    Owner, 2026-10-01: "compare the sums with the
    population of the weight's universe". The facts hold sums and ratios
    only."""
    found: dict[str, Any] = {}
    if variable in code_built.CONSTANTS:
        found["metadata_expected"] = code_built.expected_constants(survey)
    if variable in _KEY_PLAN_VARIABLES:
        types = run_common._column_types(shared)
        # CHANGED (2026-11-04, rotation panel): one plan for every reader
        # (code_built.survey_key_plan), with the person's choice. hhid, pid
        # and hsize get every time part (period and visit) as their time
        # keys, and weight and weight_q the time parts with the role period
        # only, so the weight rule never reads a visit. pid gets the record
        # key, so pid_unique counts pid and the time parts of a rotation
        # panel.
        plan = code_built.survey_key_plan(survey, before, types, household=False)
        if isinstance(plan, code_built.KeyPlan):
            found["period_keys"] = (plan.period_keys
                                    if variable in schema_catalog.WEIGHT_VARIABLES
                                    else plan.time_keys)
            if variable in code_built.KEYS:
                found["person_keys"] = plan.person_keys
                found["household_keys"] = plan.household_keys
                if variable == "pid":
                    found["unique_pid"] = True
                    found["record_key"] = list(plan.record_key)
        else:
            # CHANGED (2026-10-27, check audit): when only the person-line
            # part is not clear, the plan of hhid (code_built.household_plan)
            # gives the period keys, and hhid gets the household keys, so
            # its checks run. pid keeps the keys of before.
            house = code_built.survey_key_plan(survey, before, types)
            if isinstance(house, code_built.KeyPlan):
                found["period_keys"] = (house.period_keys
                                        if variable in schema_catalog.WEIGHT_VARIABLES
                                        else house.time_keys)
                if variable == "hhid":
                    found["household_keys"] = house.household_keys
    # CHANGED (2026-11-04, rotation panel): hsize and the head rule of
    # relationharm group by the household of one period in a rotation panel.
    # The trusted time parts and widths reach the checker under the key
    # household_period.
    if variable in code_built.HOUSEHOLD_PERIOD_VARIABLES:
        period = code_built.household_period_for(
            survey, variable, before, run_common._column_types(shared))
        if period:
            found["household_period"] = [{"column": column, "width": width}
                                         for column, width in period]
    if variable in schema_catalog.WEIGHT_VARIABLES and isinstance(proposal, Mapping):
        construction = proposal.get("construction")
        source = construction.get("source_id") if isinstance(construction, Mapping) else None
        if isinstance(construction, Mapping) and construction.get("operation") == "arithmetic":
            try:
                columns = schema_catalog.formula_columns(construction.get("formula"))
                sources = {node.get("source_id") for node in columns}
            except ValueError:
                sources = set()
            # A one-source adjustment still has useful raw-weight facts.
            # Several inputs have no single source whose annual/period
            # verdict describes the formula, so do not choose one.
            source = next(iter(sources)) if len(sources) == 1 else None
        if isinstance(source, str):
            facts = code_built.weight_facts(survey, shared, before, source)
            if facts is not None:
                found["weight_rule"] = facts
    return found


def _documented_version(survey: Path, payload: payload_builder.PayloadBuild,
                        section: str, detail: Mapping[str, Any]
                        ) -> tuple[str | None, str | None]:
    """The version that a checked document of the approved detailed proposal
    names, and the words of its evidence (code_built.documented_version).

    Added (2026-10-01, B3, R2). The page texts come from the trusted shared
    payload and the saved find, as for the checker (_runtime_inputs). The
    labels are the variable label and the effective label of each payload
    column. An error of a page read gives no page text. This step makes no
    paid request."""
    shared, _tasks, _categorical, _assigned = _verified_records(payload, section)
    try:
        saved = questionnaire_extract.load_saved_find(survey, payload, section=section)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        saved = None
    try:
        documents = run_common._questionnaire_text(survey, shared, detail, saved)
    except run_common.RunError:
        documents = {}
    labels: dict[str, list[str]] = {}
    for column in shared.get("columns") or []:
        if isinstance(column, Mapping) and isinstance(column.get("variable"), str):
            labels[column["variable"]] = [
                text for text in (column.get("variable_label"),
                                  column.get("effective_variable_label"))
                if isinstance(text, str) and text]
    return code_built.documented_version(detail, documents, labels)


def _classification_context(variable: str, proposal: Mapping[str, Any],
                            saved: Mapping[str, Any] | None,
                            attempt: Path | None) -> dict[str, Any]:
    """The checker context keys of the industry and occupation cards.

    Added (2026-10-01, B2 new constructions, stage 3). Spec S7: "give the
    classification_reference check its reference from the bundled lists, so
    it no longer shows "blocked"". industrycat_isic and occup_isco get
    ``classification_reference`` (the declared version and its bundled list)
    and ``classification_candidate_columns`` (the saved find shortlist of the
    variable, decision B2-D19). A derived industrycat10 or occup that
    compares with a broad column gets ``comparison_maps``: the map of the
    model's broad proposal, which task.json names (``model_attempt``). Codes,
    names and versions only."""
    found: dict[str, Any] = {}
    kind = code_built.CLASSIFICATION_OF.get(variable)
    if kind is not None:
        domain = proposal.get("domain")
        revision = domain.get("target_revision") if isinstance(domain, Mapping) else None
        lists = constructions.classifications.code_lists(kind)
        if isinstance(revision, str) and revision in lists:
            found["classification_reference"] = {
                "revision": revision, "codes": sorted(lists[revision])}
        entry = ((saved or {}).get("shortlist") or {}).get(variable) \
            if isinstance(saved, Mapping) else None
        if isinstance(entry, Mapping):
            columns = entry.get("columns") if not entry.get("no_source") else []
            found["classification_candidate_columns"] = sorted(
                str(name) for name in columns or [] if isinstance(name, str))
    # CHANGED (2026-10-01, B3, R2): a version card whose task.json holds the
    # documented version (version_step) gets it as the trusted value of the
    # check metadata_value. Owner: "Yes, the documented version wins!"
    if variable in schema_catalog.CODE_DERIVED and attempt is not None:
        documented = proposal_review._task_record(attempt).get("documented_version")
        # CHANGED (2026-10-04, build D2b): the target version of a crosswalk
        # table is a trusted value too (task.json table_version).
        documented = documented or proposal_review._task_record(attempt).get(
            "table_version")
        if isinstance(documented, str) and documented:
            found["metadata_expected"] = {variable: documented}
    compare = proposal.get("preserve_and_compare")
    provided = compare.get("provided_source_ids") if isinstance(compare, Mapping) else None
    if variable in schema_catalog.CODE_INPUTS and attempt is not None \
            and constructions.operation_of(proposal.get("construction")) \
            in constructions.DERIVED_OPERATIONS and provided:
        task = proposal_review._task_record(attempt)
        model = task.get("model_attempt")
        if isinstance(model, str) and model and "/" not in model and model != ".." \
                and (attempt.parent / model / "proposal.json").is_file():
            model_proposal = run_common._read_json(
                attempt.parent / model / "proposal.json", "model proposal")
            maps = {}
            for source in provided:
                rows = code_built.model_map(model_proposal, source)
                if rows is not None:
                    maps[source] = rows
            if maps:
                found["comparison_maps"] = maps
    return found


def _runtime_inputs(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    proposal: Mapping[str, Any],
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
    *,
    section: str,
    variable: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved_names: Sequence[str] = (),
    attempt: Path | None = None,
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    allowed_batch_variables: Sequence[str] | None = None,
    deferred_dependencies: Sequence[str] | None = None,
) -> dict[str, Any]:
    """The trusted runtime inputs of one variable.

    The quotes are checked against the page text and the saved find only.
    This step never starts a find, so it never makes a paid request.

    CHANGED (2026-09-30, B1 run loop): the refusal of a dependency is gone
    (spec R5). ``approved_names`` are the approved columns that the executor
    takes outside the declared dependencies; the checker reads only these
    names as trusted columns (the context key ``approved_columns``). The
    context also gets the keys of the key checks (_key_context).

    CHANGED (2026-10-01, B2 new constructions): the context key
    ``column_formats`` holds the trusted display format of each column, for
    the date operations of the executor and the checker. It stays in the
    checker context, because run_submission takes no such parameter.

    CHANGED (2026-10-01, B2 new constructions, stage 3): the keys of the
    industry and occupation cards (_classification_context). ``attempt`` is
    the attempt of the proposal, so a derived card finds the model's map."""
    inputs = run_common._validation_inputs(
        payload, proposal, shared, task, variable=variable,
        approved_dependencies=approved_dependencies,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
    )
    before = column_loader() if column_loader is not None \
        else run_common._load_columns(payload)
    try:
        saved = questionnaire_extract.load_saved_find(survey, payload,
                                                      section=section)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        saved = None
    scope = shared["scope"]
    inputs.update({
        "before": before,
        "checker_context": {
            "actual_revision": payload.input_revision,
            "row_keys": list(scope["row_key"]),
            "row_key_receipt": {
                "input_revision": payload.input_revision,
                "row_keys": list(scope["row_key"]),
                "row_count": scope["row_count"],
            },
            "evidence_documents": run_common._questionnaire_text(
                survey, shared, proposal, saved),
            "approved_columns": sorted(str(name) for name in approved_names),
            "column_formats": run_common._column_formats(shared),
            **_key_context(survey, payload, row_key=scope["row_key"], before=before,
                           column_types=run_common._column_types(shared)),
            **_b2_context(survey, variable, before, shared, proposal=proposal),
            **_classification_context(variable, proposal, saved, attempt),
        },
        "column_types": run_common._column_types(shared),
        # CHANGED (2026-11-04, rotation panel): the time parts that the Stata
        # block reads: the household of one period of hsize and of the head
        # rule, and the check line of the pid block.
        "household_period": code_built.render_period_for(
            survey, variable, before, run_common._column_types(shared)),
    })
    return inputs


# Added (2026-11-21, the next card in the background): while the person
# reads a card, a thread computes the result and the checks of the next card
# in card order. The thread sends no model request and writes no file. The
# next card uses that result only when each input of its computation is
# equal to the input of now, so a new decision on an earlier card drops it.
# False turns the thread off, and each card computes when it opens.
EARLY_CARD = True
# The seconds that the thread waits before it starts. A person who answers
# a card faster gets the computation of before, with no second computation
# that shares the processor. The value is a choice, not a measurement.
EARLY_DELAY = 0.5


def _quiet(**_fields: Any) -> None:
    """The live line of a computation in the background: it shows nothing."""


_PLAIN = frozenset({str, int, bool, type(None)})


def _same(one: Any, other: Any) -> bool:
    """True when two inputs of a computation are equal and have the same
    types (Added 2026-11-21, the next card in the background).

    The rule is stricter than ==, because 1 == 1.0 == True and 0.0 == -0.0
    can give another result. A float is the same only with the same sign,
    and NaN is never the same as a NaN that is another object. A value that
    cannot compare is not the same. The same object is always the same, so
    two columns that hold the same values in the same objects compare
    quickly."""
    if one is other:
        return True
    kind = type(one)
    if kind is not type(other):
        return False
    try:
        if kind in _PLAIN:
            return bool(one == other)
        if kind is float:
            return one == other and math.copysign(1.0, one) == math.copysign(1.0, other)
        if isinstance(one, Mapping):
            return list(one) == list(other) \
                and all(_same(one[name], other[name]) for name in one)
        if isinstance(one, (list, tuple)):
            if len(one) != len(other):
                return False
            if all(map(operator.is_, one, other)):
                return True
            return all(first is second or _same(first, second)
                       for first, second in zip(one, other))
        if isinstance(one, (set, frozenset)):
            return all(type(item) in _PLAIN or type(item) is float
                       for item in (*one, *other)) \
                and {(type(item), repr(item)) for item in one} \
                == {(type(item), repr(item)) for item in other}
        return bool(one == other)
    except Exception:  # noqa: BLE001 - a value that cannot compare is not the same
        return False


class _CheckPlan:
    """The computation of one card with its inputs (Added 2026-11-21, the
    next card in the background).

    ``key`` holds each input of the computation. ``compute`` runs the
    executor and the checks and writes nothing. ``finish`` keeps the column
    in the store and writes the files of the attempt. ``words`` gives the two
    actions of the live line."""

    def __init__(self, attempt: Path, key: Any,
                 compute: Callable[[Callable[..., None]], Any],
                 finish: Callable[[Any], Any],
                 words: Callable[[], tuple[str, str]]) -> None:
        self.attempt = Path(attempt)
        self.key = key
        self.compute = compute
        self.finish = finish
        self.words = words

    def run(self, status: Callable[..., None] | None,
            early: Callable[["_CheckPlan"], Any] | None = None) -> Any:
        """Compute, or take the early result, then write. With an early
        result the live line shows the same two actions."""
        tell = status or _quiet
        computed = None
        if early is not None:
            try:
                computed = early(self)
            except Exception:  # noqa: BLE001 - the card then computes as before
                computed = None
        if computed is None:
            computed = self.compute(tell)
        else:
            for words in self.words():
                tell(action=words)
        return self.finish(computed)


def _attempt_key(attempt: Path) -> str:
    return str(Path(attempt).absolute())


class _EarlyGuess:
    """One guess of the inputs of the next card, and its result."""

    def __init__(self, plan: _CheckPlan) -> None:
        self.plan = plan
        self.computed: Any = None
        self.started = False
        self.done = threading.Event()


class _EarlyEntry:
    """The computations in the background for one attempt.

    The thread first waits EARLY_DELAY seconds, so a card that the person
    answers at once does not share the processor with a computation that
    nobody uses. Then it makes the plan of each guess, and it computes the
    guesses in order. A drop stops the thread before its next step."""

    def __init__(self, attempt: Path) -> None:
        self.attempt = Path(attempt)
        self.guesses: list[_EarlyGuess] = []
        self.dropped = False
        self.begun = False
        self.planned = threading.Event()
        self.stop = threading.Event()
        self.lock = threading.Lock()

    def drop(self) -> None:
        with self.lock:
            self.dropped = True
        self.stop.set()

    def _step(self, guess: _EarlyGuess | None = None) -> bool:
        """True when the thread can go on. It marks the step as begun."""
        with self.lock:
            if self.dropped:
                return False
            if guess is None:
                self.begun = True
            else:
                guess.started = True
            return True

    def run(self, makes: Sequence[Callable[[], _CheckPlan]]) -> None:
        # Each error leaves no result for its guess, and the card computes
        # when it opens.
        try:
            self.stop.wait(EARLY_DELAY)
            if not self._step():
                return
            for make in makes:
                if self.dropped:
                    break
                try:
                    self.guesses.append(_EarlyGuess(make()))
                except Exception:  # noqa: BLE001 - the card computes when it opens
                    continue
        finally:
            self.planned.set()
        try:
            for guess in self.guesses:
                if not self._step(guess):
                    break
                try:
                    guess.computed = guess.plan.compute(_quiet)
                except Exception:  # noqa: BLE001 - the card computes when it opens
                    guess.computed = None
                finally:
                    guess.done.set()
        finally:
            for guess in self.guesses:
                guess.done.set()


class _EarlyCard:
    """The early result of the next card (Added 2026-11-21, the next card in
    the background).

    It holds the guesses for one attempt at most: the inputs after [a] on
    the card that shows, and the inputs of now. take() gives a result to the
    check of the same attempt only when the plan of now has the same key as
    a guess. A guess whose computation did not start then gives no result,
    because the card can compute it as fast. Each other check, and drop(),
    let the guesses go. The thread is a daemon, so a run that stops does not
    wait for it. ``upcoming`` holds the names after the card that shows, in
    card order. ``started`` and ``used`` count the computations that
    started and the results that a card used."""

    def __init__(self) -> None:
        self.upcoming: tuple[str, ...] = ()
        self.started = 0
        self.used = 0
        self._entry: _EarlyEntry | None = None
        self._lock = threading.Lock()

    def start(self, attempt: Path,
              makes: Sequence[Callable[[], _CheckPlan]]) -> None:
        entry = _EarlyEntry(attempt)
        with self._lock:
            old, self._entry = self._entry, entry
        if old is not None:
            old.drop()
        self.started += 1
        threading.Thread(target=entry.run, args=(tuple(makes),),
                         name="next card", daemon=True).start()

    def drop(self) -> None:
        with self._lock:
            entry, self._entry = self._entry, None
        if entry is not None:
            entry.drop()

    def take(self, plan: _CheckPlan) -> Any:
        with self._lock:
            entry, self._entry = self._entry, None
        if entry is None:
            return None
        if _attempt_key(entry.attempt) != _attempt_key(plan.attempt):
            entry.drop()
            return None
        with entry.lock:
            if not entry.begun:
                entry.dropped = True
        if entry.dropped:
            entry.stop.set()
            return None
        entry.planned.wait()
        for guess in entry.guesses:
            if not _same(guess.plan.key, plan.key):
                continue
            with entry.lock:
                started = guess.started
                entry.dropped = True
            if not started:
                break
            guess.done.wait()
            if guess.computed is not None:
                self.used += 1
            return guess.computed
        entry.drop()
        return None


def _execute_and_persist(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    status: Callable[..., None] | None = None,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved: approved_columns.ApprovedColumns | None = None,
    pins: Mapping[str, str] | None = None,
    early: Callable[["_CheckPlan"], Any] | None = None,
) -> proposal_review.ResumeState:
    """Validate, execute and check one saved proposal, then persist aggregates.

    CHANGED (2026-10-04, build D2b): ``pins`` are more result revisions for
    ``approved_inputs`` of result.json. The version of the pair card pins
    the result of its partner attempt, which [a] then approves with it, so
    a later new approval of the partner makes the version stale (decision
    D4), as before the pair card.

    The Stata block must write the proposal (render_required=True), so no
    person can approve a number that the do-file cannot make.

    CHANGED (2026-10-01, B1 run loop, verifier round 2): an unresolved
    proposal does not need its block, because a person cannot approve its
    card. Spec R6: "One short card for every unresolved case". The template
    refuses an unresolved block over an assembled column with the name of
    the variable (for example a raw weight). The saved block is then one
    Stata comment, and the card shows its LOGIC reason.

    CHANGED (2026-09-30, B1 run loop): ``approved`` is the store of the
    approved columns of the run. The executor takes the declared dependencies
    and the parents of the variable (schema_catalog.NEEDS) from it, and the
    store keeps the result column for [a]. result.json records the
    revisions of those columns (``approved_inputs``).

    CHANGED (2026-10-05, option B): an lstatus attempt runs _execute_lstatus,
    the step of lstatus_pilot._execute_and_persist: the lstatus executor, the
    labor-age rule and the block that may not write every route.

    CHANGED (2026-11-21, the next card in the background): the steps are
    the plan (_variable_plan), the computation and the write
    (_CheckPlan.run). ``early`` gives the computation that a thread made
    while the person read the card before, or None (_EarlyCard.take). With
    no ``early``, the steps run as before, in the same order."""
    variable = attempt.parent.parent.name
    if variable == LSTATUS:
        return _execute_lstatus(survey, payload, attempt, section=section,
                                status=status, column_loader=column_loader,
                                approved=approved, early=early)
    return _variable_plan(survey, payload, attempt, section=section,
                          column_loader=column_loader, approved=approved,
                          pins=pins).run(status, early)


def _variable_plan(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved: approved_columns.ApprovedColumns | None = None,
    pins: Mapping[str, str] | None = None,
    write: bool = True,
) -> "_CheckPlan":
    """The inputs of the computation of one saved proposal, and its two
    steps (Added 2026-11-21, the next card in the background). The lines
    are the lines of _execute_and_persist of before, in the same order.

    With ``write`` False the plan writes no file. An attempt with no
    acceptance receipt then gets the same validation, and no receipt. No
    later step reads the receipt, so the key of the plan is the same."""
    variable = attempt.parent.parent.name
    shared, tasks, categorical, assigned = _verified_records(payload, section)
    if variable not in tasks:
        raise SectionRunError(f"The {section} payload has no {variable} task.")
    task = tasks[variable]
    proposal, proposal_sha256 = run_common._read_json_snapshot(
        attempt / "proposal.json", f"{variable} proposal")
    if proposal.get("variable") != variable:
        raise SectionRunError(f"The saved proposal is not a {variable} proposal.")
    batch_context = run_common._batch_dependency_context(shared)
    if not (attempt / section_session.ACCEPTANCE_RECEIPT).exists():
        inputs = run_common._validation_inputs(payload, proposal, shared, task,
                                               variable=variable,
                                               **batch_context)
        validated, validation = proposal_runtime.validate_submission(
            {"variable": variable, "proposal": proposal}, **inputs)
        if validated != proposal:
            raise SectionRunError(
                f"Local validation returned a different {variable} proposal.")
        if write:
            run_common._recover_acceptance(
                attempt, validation, proposal_sha256=proposal_sha256,
                variable=variable)
    else:
        run_common._verify_acceptance(attempt, proposal_sha256,
                                      variable=variable)
    chosen = (approved.inputs_for(variable, proposal) if approved is not None
              else approved_columns.NO_INPUTS)
    frozen_dependencies = shared.get("approved_dependencies", {})
    if not isinstance(frozen_dependencies, Mapping):
        raise SectionRunError("The shared approved dependencies are malformed.")
    live_dependencies = (approved.complete() if approved is not None
                         else dict(frozen_dependencies))
    inputs = _runtime_inputs(survey, payload, proposal, shared, task,
                             section=section, variable=variable,
                             column_loader=column_loader,
                             approved_names=tuple(chosen.approved_columns),
                             attempt=attempt,
                             approved_dependencies=live_dependencies,
                             **batch_context)
    # CHANGED (2026-10-01, B1 run loop, verifier round 1): an approved
    # column takes the place of the assembled column with its name, as in
    # the do-file after the earlier block. The executor and the checker read
    # the same columns.
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency takes that place too.
    # CHANGED (2026-11-04, rotation panel): the key plan reads the raw
    # assembled columns, before an approved column takes the place of an
    # assembled column with its name (a raw key part named hhid, for example).
    period = code_built.household_period_for(survey, variable, inputs["before"],
                                              inputs["column_types"])
    inputs["before"] = proposal_executor.columns_for_block(
        inputs["before"], chosen.approved_columns,
        dependency_columns=chosen.dependency_columns)
    execution_proposal = proposal
    if proposal_runtime.deferred_dependency_names(proposal):
        execution_proposal = proposal_runtime.bind_deferred_dependencies(
            proposal,
            approved_dependencies=live_dependencies,
            expected_survey_id=inputs["expected_survey_id"],
            expected_input_revision=inputs["expected_input_revision"],
        )
    # CHANGED (2026-11-04, rotation panel): hsize and the head rule of
    # relationharm get the trusted time parts of a rotation panel
    # (household_period), from the one plan of the run.
    executor = proposal_executor.VariableRuntimeExecutor(
        execution_proposal, inputs["before"], copy_inputs=False,
        dependency_columns=dict(chosen.dependency_columns),
        dependency_revisions=dict(chosen.dependency_revisions),
        approved_columns=dict(chosen.approved_columns),
        column_types=inputs["column_types"], categorical_profiles=categorical,
        column_formats=inputs["checker_context"]["column_formats"],
        household_period=period)
    render_required = proposal.get("status") != "unresolved"
    # The words read the payload only when the live line shows them, as
    # before.
    def words() -> tuple[str, str]:
        return (f"calculating {variable} for "
                f"{shared['scope']['row_count']:,} rows", "running checks")

    def compute(tell: Callable[..., None]) -> tuple[Any, Any]:
        def run_block(block: str) -> Any:
            tell(action=words()[0])
            execution = executor(block)
            tell(action=words()[1])
            return execution

        checked = proposal_runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            executor=run_block,
            defensive_copy_before=False,
            render_required=render_required,
            **inputs,
        )
        if executor.last_execution is None:
            raise SectionRunError(
                f"The restricted {variable} executor returned no result.")
        return checked, executor.last_execution

    def finish(computed: tuple[Any, Any]) -> proposal_review.ResumeState:
        checked, last = computed
        return _variable_finish(survey, payload, attempt, section=section,
                                variable=variable, proposal=proposal,
                                inputs=inputs, approved=approved,
                                checked=checked, last=last,
                                pins={**dict(pins or {}), **dict(chosen.pins)})

    # Each input of the computation, in one value. Two plans with the same
    # key give the same result, so an early result can take the place of
    # the computation (_EarlyCard.take).
    key = ("variable", variable, str(Path(attempt).absolute()), proposal_sha256,
           proposal, execution_proposal, inputs,
           dict(chosen.dependency_columns), dict(chosen.dependency_revisions),
           dict(chosen.approved_columns), categorical, period, render_required)
    return _CheckPlan(attempt, key, compute, finish, words)


def _variable_finish(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    variable: str,
    proposal: Mapping[str, Any],
    inputs: Mapping[str, Any],
    approved: approved_columns.ApprovedColumns | None,
    checked: Any,
    last: Any,
    pins: Mapping[str, str],
) -> proposal_review.ResumeState:
    """The last step of _execute_and_persist: the store keeps the column, the
    display gets its records, and the attempt gets its files (Added
    2026-11-21, the next card in the background, from the lines of
    before)."""
    result = last.result
    if approved is not None:
        approved.hold(attempt, variable, result.after[variable],
                      result.result_revision)
    display = last.display
    if variable in proposal_executor.MINIMUM_AGE_VARIABLES:
        # CHANGED (2026-10-04, the minimum ages): the youngest approved age
        # with an answer in the column that the proposal names. Owner,
        # 2026-10-04: "it should still show unresolved, BUT somewhere it
        # should show the minimum age with non-missing values". It is a
        # display only: the result and its pins do not change, and a
        # skipped age gives no "waits for age" card.
        # CHANGED (2026-10-07, the later list, item b): the current
        # proposals of school, educat7 and educat_orig too, so the record
        # names the attainment variable when the column of ed_mod_age is the
        # attainment question.
        # CHANGED (2026-10-08, the data-minimum candidates): a proposal that
        # names no column gets the candidates that code picks, and so does
        # a code attempt whose column code picked (task.json
        # data_minimum_origin). So a resolved card keeps its cross-check.
        # A proposal that names its own column keeps the record of before.
        others, candidates = _data_minimum_inputs(survey, payload, section,
                                                  variable)
        origin = _data_minimum_origin(attempt)
        named = proposal_executor.data_minimum_source(proposal) is not None
        display = {**display, proposal_executor.DATA_MINIMUM:
                   proposal_executor.data_minimum(
                       proposal, inputs["before"],
                       approved.column("age") if approved is not None else None,
                       others=others,
                       candidates=candidates if origin is not None or not named
                       else None,
                       origin=origin)}
    if variable in schema_catalog.ROUTE_VARIABLES:
        # CHANGED (2026-10-04, routes build, addition C): the classification
        # of the saved find ("one question" or "several questions"), read
        # again on each run. A card conversation attempt that changed it
        # names the person. Owner, 2026-10-04: "it should first classify if
        # this is a multi-varianle of multi-qeuestion resopnse".
        try:
            saved = questionnaire_extract.load_saved_find(survey, payload,
                                                          section=section)
        except (section_session.SectionSessionError, OSError, ValueError,
                AttributeError, TypeError, KeyError):
            saved = None
        record = route_chain.classification_record(saved, variable, proposal,
                                                   attempt.name)
        if record is not None:
            display = {**display, proposal_review.CLASSIFICATION: record}
    return proposal_review.persist_checked_attempt(
        attempt, checked, execution_display=display,
        approved_inputs=dict(pins))


# CHANGED (2026-10-05, option B): the variable with the labor-age rule, the
# provided comparison and the free copy (decision D1).
LSTATUS = "lstatus"


def _lstatus_runtime_inputs(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    proposal: Mapping[str, Any],
    shared: Mapping[str, Any],
    task: Mapping[str, Any],
    *,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved_names: Sequence[str] = (),
    approved_dependencies: Mapping[str, Mapping[str, Any]] | None = None,
    allowed_batch_variables: Sequence[str] | None = None,
    deferred_dependencies: Sequence[str] | None = None,
) -> dict[str, Any]:
    """The trusted runtime inputs of an lstatus proposal: the validation
    inputs with the row units person and person_period, the assembled
    columns, and the checker context.

    Moved (2026-10-05, option B) from lstatus_pilot._runtime_inputs, with no
    change to the rule. A quote matches the page text or the saved
    questionnaire extract (questionnaire_extract.saved_extract), as before.
    The columns come from the column loader of the run when it is given.

    CHANGED (2026-09-30, B1 run loop): the refusal of a dependency is gone.
    Spec R5: "Remove the two refusals (section_run.py:216,
    lstatus_pilot.py:527) and pass the dependency columns and revisions to
    both executors." ``approved_names`` are the approved columns that the
    executor takes outside the declared dependencies (decision D1: age and
    minlaborage). The checker reads only these names as trusted columns
    (the context key ``approved_columns``)."""
    inputs = run_common._validation_inputs(
        payload, proposal, shared, task,
        approved_dependencies=approved_dependencies,
        allowed_batch_variables=allowed_batch_variables,
        deferred_dependencies=deferred_dependencies,
    )
    scope = shared["scope"]
    row_count = scope["row_count"]
    before = column_loader() if column_loader is not None \
        else run_common._load_columns(payload)
    try:
        extract = questionnaire_extract.saved_extract(
            survey, payload, shared, task)
    except (section_session.SectionSessionError, OSError, ValueError,
            AttributeError, TypeError, KeyError):
        # A quote then matches the page text only, as before.
        extract = None
    inputs.update({
        "before": before,
        "checker_context": {
            "actual_revision": payload.input_revision,
            "row_keys": list(scope["row_key"]),
            "row_key_receipt": {
                "input_revision": payload.input_revision,
                "row_keys": list(scope["row_key"]),
                "row_count": row_count,
            },
            "evidence_documents": run_common._questionnaire_text(
                survey, shared, proposal, extract),
            "approved_columns": sorted(str(name) for name in approved_names),
        },
        "column_types": run_common._column_types(shared),
    })
    return inputs


def _execute_lstatus(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    status: Callable[..., None] | None = None,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved: approved_columns.ApprovedColumns | None = None,
    early: Callable[["_CheckPlan"], Any] | None = None,
) -> proposal_review.ResumeState:
    """Validate, execute and check one saved lstatus proposal, then persist
    aggregates.

    Moved (2026-10-05, option B) from lstatus_pilot._execute_and_persist,
    with no change to the rule. The lstatus review (2026-10-04), option B:
    "B must keep these parts as code: The labor-age rule and its wait (D1
    and D3). Only lstatus_pilot._execute_and_persist sets labor_age_rule."
    The payload is the LS payload; it was the LAB payload. The payload
    records come through the manifest check of the lstatus task
    (run_common._payload_records), as before. ``section`` names the agent of
    the attempt. The columns come from the column loader of the run when it
    is given.

    CHANGED (2026-09-30, B1 run loop): ``approved`` is the store of the
    approved columns of the run (approved_columns.ApprovedColumns). The
    executor takes the approved age and minlaborage, and the run applies the
    labor-age rule in Python and in the Stata block. Decision D1: "after age
    (DEM) and minlaborage are approved, the run applies the GLD labor-age
    rule to lstatus". The store keeps the result column for [a].

    CHANGED (2026-11-21, the next card in the background): the plan is
    _lstatus_plan, and ``early`` works as in _execute_and_persist."""
    return _lstatus_plan(survey, payload, attempt, section=section,
                         column_loader=column_loader,
                         approved=approved).run(status, early)


def _lstatus_plan(
    survey: Path,
    payload: payload_builder.PayloadBuild,
    attempt: Path,
    *,
    section: str,
    column_loader: Callable[[], Mapping[str, Any]] | None = None,
    approved: approved_columns.ApprovedColumns | None = None,
    write: bool = True,
) -> "_CheckPlan":
    """The inputs of the computation of one saved lstatus proposal, and its
    two steps (Added 2026-11-21, the next card in the background). The
    lines are the lines of _execute_lstatus of before, in the same order.
    ``write`` works as in _variable_plan."""
    shared, task = run_common._payload_records(payload)
    proposal, proposal_sha256 = run_common._read_json_snapshot(
        attempt / "proposal.json", "labor-status proposal"
    )
    batch_context = run_common._batch_dependency_context(shared)
    acceptance_path = attempt / section_session.ACCEPTANCE_RECEIPT
    if not acceptance_path.exists():
        validation_inputs = run_common._validation_inputs(payload, proposal,
                                                          shared, task,
                                                          **batch_context)
        validated, validation = proposal_runtime.validate_submission(
            {"variable": LSTATUS, "proposal": proposal},
            **validation_inputs,
        )
        if validated != proposal:
            raise SectionRunError(
                "Local validation returned a different labor-status proposal."
            )
        if write:
            run_common._recover_acceptance(
                attempt, validation, proposal_sha256=proposal_sha256
            )
    else:
        run_common._verify_acceptance(attempt, proposal_sha256)
    chosen = (approved.inputs_for(LSTATUS, proposal) if approved is not None
              else None)
    dependency_columns = dict(chosen.dependency_columns) if chosen else {}
    approved_names = dict(chosen.approved_columns) if chosen else {}
    frozen_dependencies = shared.get("approved_dependencies", {})
    if not isinstance(frozen_dependencies, Mapping):
        raise SectionRunError("The shared approved dependencies are malformed.")
    live_dependencies = (approved.complete() if approved is not None
                         else dict(frozen_dependencies))
    inputs = _lstatus_runtime_inputs(survey, payload, proposal, shared, task,
                                     column_loader=column_loader,
                                     approved_names=tuple(approved_names),
                                     approved_dependencies=live_dependencies,
                                     **batch_context)
    # CHANGED (2026-10-01, B1 run loop, verifier round 1): the approved age
    # takes the place of a raw column age, as in the do-file after the age
    # block (`clonevar age_orig = age`, `drop age`, `rename ... age`). The
    # executor and the checker read the same columns.
    # CHANGED (2026-10-01, B1 run loop, verifier round 2): a declared
    # dependency takes that place too.
    inputs["before"] = proposal_executor.columns_for_block(
        inputs["before"], approved_names,
        dependency_columns=dependency_columns)
    execution_proposal = proposal
    if proposal_runtime.deferred_dependency_names(proposal):
        execution_proposal = proposal_runtime.bind_deferred_dependencies(
            proposal,
            approved_dependencies=live_dependencies,
            expected_survey_id=inputs["expected_survey_id"],
            expected_input_revision=inputs["expected_input_revision"],
        )
    executor = proposal_executor.LstatusRuntimeExecutor(
        execution_proposal, inputs["before"], copy_inputs=False,
        column_types=inputs.get("column_types"),
        dependency_columns=dependency_columns,
        dependency_revisions=dict(chosen.dependency_revisions) if chosen else {},
        approved_columns=approved_names,
    )
    labor_age_rule = {"age", "minlaborage"} <= {*dependency_columns,
                                                 *approved_names}
    # Existing routes may continue with a rendering note. An operation must
    # render successfully so its approved Python result has a Stata block.
    render_required = constructions.operation_of(proposal.get("construction")) is not None
    def words() -> tuple[str, str]:
        return (f"applying routes to {shared['scope']['row_count']:,} rows",
                "running checks")

    def compute(tell: Callable[..., None]) -> tuple[Any, Any]:
        def run_routes(block: str) -> Any:
            tell(action=words()[0])
            execution = executor(block)
            tell(action=words()[1])
            return execution

        checked = proposal_runtime.run_submission(
            {"variable": LSTATUS, "proposal": proposal},
            executor=run_routes,
            defensive_copy_before=False,
            render_required=render_required,
            labor_age_rule=labor_age_rule,
            **inputs,
        )
        if executor.last_execution is None:
            raise SectionRunError(
                "The restricted labor-status executor returned no result."
            )
        return checked, executor.last_execution

    def finish(computed: tuple[Any, Any]) -> proposal_review.ResumeState:
        checked, last = computed
        result = last.result
        if approved is not None:
            approved.hold(attempt, LSTATUS, result.after[LSTATUS],
                          result.result_revision)
        return proposal_review.persist_checked_attempt(
            attempt,
            checked,
            execution_display=last.display,
            approved_inputs=dict(chosen.pins) if chosen else None,
        )

    key = ("lstatus", str(Path(attempt).absolute()), proposal_sha256, proposal,
           execution_proposal, inputs, dependency_columns,
           dict(chosen.dependency_revisions) if chosen else {}, approved_names,
           labor_age_rule, render_required)
    return _CheckPlan(attempt, key, compute, finish, words)


def _cannot_run(
    attempt: Path,
    *,
    column_formats: Mapping[str, str] | None = None,
) -> tuple[str, list[dict[str, Any]], str | None] | None:
    """The strategy of a proposal that the runtime cannot run, with its
    assembled source columns and the reason of an operation, or None.

    Added (2026-09-30, B1 run loop). Spec R6: "A model proposal whose
    strategy is outside the four that run gets this card. Keep the model
    proposal in its attempt, so that B2 can use it." An unresolved proposal
    has no construction, so it runs as before.

    CHANGED (2026-10-01, B2 new constructions): the runnable gate of the B2
    plan (section 1.4). A model construction runs when its strategy is one
    of the four and it has no operation, or when its operation is not
    code-only. A code attempt (origin code_built) runs with its code-only
    operation. A date operation runs only on a Stata daily date or datetime
    column (``column_formats``, the trusted display formats). The third
    value is the reason of an operation for task.json ``logic``, or None
    for a strategy outside the four."""
    proposal = run_common._read_json(attempt / "proposal.json",
                                     "attempt proposal")
    construction = proposal.get("construction")
    if not isinstance(construction, Mapping):
        return None
    strategy = construction.get("strategy")
    sources = [dict(item) for item in proposal.get("sources") or []
               if isinstance(item, Mapping)
               and item.get("kind") in {"raw_answer", "provided_classification"}]
    operation = constructions.operation_of(construction)
    if operation is not None:
        known = schema_catalog.OPERATIONS.get(operation)
        if known is None:
            return str(strategy), sources, None
        # CHANGED (2026-10-27, the card agent marks): a model proposal with a
        # code-only operation runs when the person directed the whole
        # construction (schema_catalog.person_parts holds /construction).
        if known.code_only and _origin(attempt) != "code_built" \
                and "/construction" not in schema_catalog.person_parts(dict(proposal)):
            return str(strategy), sources, constructions.code_only_reason(operation)
        if operation in constructions.DATE_OPERATIONS:
            source = construction.get("source_id")
            if constructions.date_kind((column_formats or {}).get(source)) is None:
                return str(strategy), sources, constructions.not_a_date(str(source))
        return None
    if strategy in section_session.EXECUTABLE_STRATEGIES:
        return None
    # CHANGED (2026-10-04, routes for every category variable): the routes
    # of a category variable run (section_session.route_variables). The
    # routes of another variable still get this card. Owner, 2026-10-04: "yes
    # do that".
    # CHANGED (2026-10-05, the number routes): the routes of firmsize_l,
    # firmsize_u and wage_no_compen run too. The comment named
    # wage_no_compen as a variable whose routes get this card.
    if strategy == section_session.ROUTE_STRATEGY and \
            section_session.route_variables([str(proposal.get("variable"))]):
        return None
    return str(strategy), sources, None


def _failure_record(attempt: Path) -> dict[str, Any] | None:
    """The failure.json of a model attempt, or None when it has none."""
    path = attempt / "failure.json"
    if not path.is_file():
        return None
    return run_common._read_json(path, "attempt failure receipt")


def adopt_missing(store: approved_columns.ApprovedColumns,
                  attempt: Path | None) -> bool:
    """Put the all-missing column of a card that the person set to missing
    in the store of the run. True when the store holds that column now.

    Added (2026-10-26, set to missing). The brief: "treat [m] like the
    approval of an all-missing result: a later card that reads this variable
    recalculates". Another attempt, and a record that does not load, give
    False and change nothing. No model call and no write."""
    if attempt is None:
        return False
    try:
        found = proposal_review.missing_values(attempt)
    except (proposal_review.ProposalReviewError, run_common.RunError,
            OSError, ValueError, KeyError, TypeError):
        return False
    if found is None:
        return False
    values, identity = found
    variable = Path(attempt).parent.parent.name
    if store.identity(variable) == identity:
        return True
    try:
        store.add(variable, values, identity)
    except approved_columns.ApprovedColumnsError:
        return False
    return True


def parent_state(survey: Path, state: RunState,
                 parent: str) -> code_cards.ParentState | None:
    """The decision of the parent of an automatic variable, or None while
    the parent is open.

    Added (2026-10-01, B2 new constructions). Spec S4: "A parent that is
    skipped or unresolved makes it unresolved". The parent is approved when
    its column is in the store of the run (state.approved). Else the class
    of its current attempt decides: skipped or unresolved. The card loop and
    the counts call this one function, so both give the same record id."""
    payload = state.payloads.get(parent)
    if payload is None:
        return None
    attempt = run_common._current_attempt(survey, payload, variable=parent)
    if attempt is None:
        return None
    if parent in state.approved:
        proposal = run_common._read_json(attempt / "proposal.json",
                                         "attempt proposal")
        result = proposal_review._read_result(attempt) or {}
        diagnostics = result.get("diagnostics")
        return code_cards.ParentState(
            name=parent, decision="approved", attempt=attempt.name,
            values=state.approved.column(parent),
            identity=state.approved.identity(parent), proposal=proposal,
            diagnostics=diagnostics if isinstance(diagnostics, Mapping) else None)
    kind = proposal_review.outcome(attempt)
    if kind in {"skipped", "unresolved"}:
        return code_cards.ParentState(name=parent, decision=kind,
                                      attempt=attempt.name)
    return None


def automatic_names(variables: Sequence[str]) -> list[str]:
    """The automatic variables whose parent is in ``variables``, in card
    order (Added 2026-10-01, B2 new constructions)."""
    return [child for name in variables
            for child in schema_catalog.AUTOMATIC_AFTER.get(name, ())]


# CHANGED (2026-10-27, check audit): the texts of an agent that stops with an
# error. The run gives its open variables unresolved cards and goes on to the
# next agent. Before, the error stopped the whole run. Owner, 2026-10-26:
# "Stop being so anal", and his rule "checks flag, never block". The card
# text holds the error type and fixed words only, never the text of the
# error, because a card is a saved output.
AGENT_STOPPED_REASON = ("The {code} agent stopped with an error ({name}) before "
                        "it gave a proposal for this variable.")
AGENT_STOPPED = ("The {code} agent stopped. {cards} got an unresolved card, and "
                 "the run goes on with the next agent.")
AGENT_STOPPED_KEPT = ("The {code} agent stopped. Its variables keep their cards, "
                      "and the run goes on with the next agent.")
AGENT_STOPPED_NO_CARD = ("The {code} agent stopped before its payload was built, "
                         "so its variables have no card in this run. The run "
                         "goes on with the next agent.")
# Added (2026-10-28, the section run): the words that the line of the last
# group of a --section run leaves out.
NEXT_AGENT = " with the next agent"
# CHANGED (2026-10-30, card issue): the texts of an error of one variable
# after the payload of its agent exists. The variable gets an unresolved
# card fill_failed with ISSUE_REASON, the card shows at its place, and the
# agent goes on with its next variable (run_agent, issue_card). The message
# is the safe line of run_common._safe_error, which the FAIL line showed
# before. [s] on the card gives it to the card agent, which can fix the
# proposal. Owner, 2026-10-30: "it should not move to the next or skip the
# variable card. it should just say there is an issue..."
ISSUE_REASON = "There is an issue: {message}"
ISSUE_LINE = "There is an issue with {variable}: {message}"
# The LOGIC line of the issue card (proposal_review.unresolved_logic).
ISSUE_LOGIC = "there is an issue"
# The issue cards of one variable in a row. After the last one, the agent
# goes on with its next variable, and the issue card stays for the next run.
ISSUE_LIMIT = 3
ISSUE_LAST = ("The {variable} card has the issue again. The run keeps its issue "
              "card, and the {code} agent goes on with the next variable.")


def stops_run(error: BaseException) -> bool:
    """True for an error of one variable that still stops the agent or the
    run, as before: a gateway fault, the answer stop of the resume question
    (RebuildNotConfirmed) and Escape (escape_keys.Escaped). A Ctrl-C is no
    Exception, so it goes up too. Added (2026-10-30, card issue)."""
    return isinstance(error, (RebuildNotConfirmed, escape_keys.Escaped)) \
        or section_session.gateway_fault(error) is not None


def error_name(error: BaseException) -> str:
    """The type name of an error, or RunFailure for a name that is not a
    plain identifier. It never holds the text of the error."""
    name = type(error).__name__
    return name if re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", name) else "RunFailure"


def unresolved_after_error(survey: Path, code: str, state: RunState,
                           error: BaseException) -> int | None:
    """Give each variable of the agent ``code`` with no card an unresolved
    card fill_failed after an error inside the agent, and return the count
    of the new cards. None when the agent has no payload in this run, so no
    card can be written (Added 2026-10-27, check audit).

    The reason of the card is AGENT_STOPPED_REASON with the type of the
    error. [s] on the card opens the talk, as on every fill_failed card. A
    variable that has a card keeps it. The variables with no decision stay
    open for the later agents (state.open_earlier), as after a failed find.
    No model call runs."""
    survey = Path(survey).resolve()
    code = str(code).upper()
    agent = _agent(code)
    reason = AGENT_STOPPED_REASON.format(code=code, name=error_name(error))
    written = 0
    with_payload = False
    for variable in agent.variables:
        payload = state.payloads.get(variable)
        if payload is None:
            continue
        with_payload = True
        try:
            if run_common._current_attempt(survey, payload, variable=variable) is not None:
                continue
            _unresolved_attempt(survey, payload, variable,
                                section=state.payload_sections.get(variable, code),
                                origin="fill_failed", reason=reason)
        except Exception:  # noqa: BLE001 - the variable stays open with no card
            continue
        written += 1
    state.open_earlier |= {name for name in agent.variables
                           if name not in state.approved}
    return written if with_payload else None


def agent_failed(screen: plan_page.Screen, survey: Path, state: RunState,
                 code: str, error: BaseException, *,
                 run: str = "harmonization", last: bool = False) -> int | None:
    """The lines of an agent that stopped with an error, and its unresolved
    cards (unresolved_after_error). It returns the count of the new cards,
    or None when the agent had no payload, so it has no card.

    Added (2026-10-27, check audit). The fail line is the safe line of
    run_common._safe_error, as before. "Saved work" names the open card,
    when one was open. Each other line is one dim line, folded at words.
    Owner, 2026-10-26: "Stop being so anal".

    CHANGED (2026-10-28, the section run): ``last`` True is the last group
    of a --section run. Its dim line ends "the run goes on", because no
    agent comes next."""
    if screen.asking:
        screen.end_prompt_line()
    screen.asking = False
    screen.mark("fail", run_common._safe_error(error, run=run), whole=True)
    if state.attempt is not None:
        screen.dim(f"Saved work: {run_common._durable(state.attempt)}")
        state.attempt = None
    state.paid_step = None
    written = unresolved_after_error(survey, code, state, error)
    if written is None:
        text = AGENT_STOPPED_NO_CARD.format(code=code)
    elif written == 0:
        text = AGENT_STOPPED_KEPT.format(code=code)
    else:
        text = AGENT_STOPPED.format(code=code,
                                    cards=progress.count(written, "open variable"))
    if last:
        text = text.replace(NEXT_AGENT, "")
    for piece in textwrap.wrap(text, plan_page.LINE_LIMIT - 4):
        screen.dim(piece)
    return written


def count_outcomes(survey: Path, state: RunState,
                   variables: tuple[str, ...] | list[str]) -> dict[str, int]:
    """The counts of approved, skipped, unresolved and open variables.

    Added (2026-09-30, B1 run loop). A variable whose agent did not run, or
    whose saved state cannot be read, is open. Spec R6: "The counts keep
    unresolved apart from skipped."

    CHANGED (2026-10-01, B2 new constructions): an automatic variable counts
    from its records in code_cards: an approval is approved, a skip of a
    card with a result is skipped, a skip of a "waits for" card is
    unresolved, and no decision is open (B2 plan, section 3.4).
    """
    # CHANGED (2026-10-26, set to missing): the count of the cards that the
    # person set to missing.
    counts = {"approved": 0, "missing": 0, "skipped": 0, "unresolved": 0, "open": 0}
    for variable in variables:
        parent = constructions.AUTOMATIC_PARENT.get(variable)
        if parent is not None:
            kind = "open"
            try:
                found = parent_state(survey, state, parent)
                if found is not None:
                    kind = code_cards.automatic_outcome(survey, variable, found)
            except (run_common.RunError,
                    proposal_review.ProposalReviewError, OSError, ValueError):
                kind = "open"
            counts[kind] += 1
            continue
        payload = state.payloads.get(variable)
        kind = "open"
        if payload is not None:
            try:
                found = run_common._current_attempt(survey, payload,
                                                    variable=variable)
                if found is not None:
                    kind = proposal_review.outcome(found)
            except (run_common.RunError,
                    proposal_review.ProposalReviewError, OSError, ValueError):
                kind = "open"
        counts[kind] += 1
    return counts


def counts_text(counts: Mapping[str, int], stale: int = 0) -> str:
    """"N approved, N skipped, N unresolved, N open".

    CHANGED (2026-09-30, B1 run loop): decision D4. A stale approval is a
    part of the approved count, and "(N stale)" follows that count when N is
    above 0."""
    approved = f"{counts['approved']} approved"
    if stale > 0:
        approved += f" ({stale} stale)"
    # CHANGED (2026-10-26, set to missing): "N set to missing" follows the
    # approved count when N is above 0. A run with no such card keeps its
    # words.
    if counts.get("missing", 0) > 0:
        approved += f", {counts['missing']} set to missing"
    return (f"{approved}, {counts['skipped']} skipped, "
            f"{counts['unresolved']} unresolved, {counts['open']} open")


def stale_count(state: RunState, variables: Sequence[str]) -> int:
    """The stale approvals among the variables (decision D4)."""
    return len(set(variables) & state.approved.stale)


def end_line(screen: plan_page.Screen, survey: Path, section: str,
             state: RunState, *, selected: Sequence[str] | None = None) -> None:
    """The end line of the one-agent command.

    CHANGED (2026-09-30, B1 run loop): spec R6, "The counts keep unresolved
    apart from skipped." The counts cover the variables of the agent.

    CHANGED (2026-10-01, B2 new constructions): and the automatic variables
    whose parent is in the agent (B2 plan, section 3.4)."""
    own = tuple(selected) if selected is not None else _agent(section).variables
    variables = [*own, *automatic_names(own)]
    counts = count_outcomes(survey, state, variables)
    screen.mark("done" if not counts["open"] else "flag", screen.sep.join([
        f"{section}: {counts_text(counts, stale_count(state, variables))}",
        progress.count(state.usage["requests"], "request"),
        progress.tokens_text(state.usage["tokens"]) or "0 tokens",
    ]), whole=True)


def run_agent(
    survey: Path,
    section: str,
    *,
    screen: plan_page.Screen,
    state: RunState,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    runner_factory: Callable | None = None,
    build_payload: Callable = _load_or_build_payload,
    find: Callable = questionnaire_extract.find_or_load,
    fill: Callable = section_session.run_section_fill,
    execute_and_persist: Callable = _execute_and_persist,
    inspect_attempt: Callable = proposal_review.inspect_attempt,
    review_attempt: Callable = proposal_review.review_attempt,
    review_failed_attempt: Callable = proposal_review.review_failed_attempt,
    persist_failed_attempt: Callable = proposal_review.persist_failed_attempt,
    load_review_feedback: Callable = section_session.load_review_feedback,
    read_questionnaire: Callable = questionnaire_extract.read_or_load,
    extract_find: Callable = questionnaire_extract.find_from_extract,
    talk: Callable = card_conversation.talk,
    active_variables: Sequence[str] | None = None,
    phase: str | None = None,
) -> str:
    """Run or resume one agent of the harmonization run.

    CHANGED (2026-10-26, cards at the end): ``phase`` splits the steps of
    the whole run in two calls. FILLS runs the payload, the replay, the code
    and reused attempts, the pre-pass, the find and the fills, and returns
    FILLED with no card. It counts the open variables of the earlier agents
    as open (state.open_earlier), and a new payload lists them as deferred
    dependencies. CARDS shows the cards (card_pass)
    with the payload and the held records of FILLS. None runs both in one
    call, as before, for --section and tier 1. Owner, 2026-10-26: "It's
    just that you have still the 9 agents, like the 9 separate find and
    fill sessions ... And then all the proposals, all the variable cards
    would just happen in the end."

    Added (2026-09-30, B1 run loop). It returns "done" when every variable
    of the agent has a decision and "paused" when a card waits for a
    decision. A Ctrl-C and an error go up to the caller, which prints the
    end texts. ``state`` holds the one request counter of the run.

    CHANGED (2026-10-05, option B): the agent LS has one payload with
    minlaborage, lstatus and icls_v. With a document, its questionnaire read
    runs at most once in the agent, and its extract gives the find of the
    agent (extract_find); a failed read is not read again. With no document,
    or an extract with no question, the LS find is the model find. Before,
    lstatus had its own LAB payload and its own route step (lstatus_pilot.run)
    with its own session. CHANGED (2026-10-03, hotfix):
    [s] on a card whose find failed no longer reads again; it uses a saved
    find or extract, or talks with no find. A find_failed card with no
    decision gets its fill in the pre-pass when the find of the agent is
    held or its file (for LS, the extract) loads; with none, nothing
    changes and no request starts. CHANGED (2026-10-03, retry question):
    with none and a yes to the retry question (``state.retry``), the card
    gets its fill too, after the find (for LS, the read) runs in the
    pre-pass.

    CHANGED (2026-09-30, B1 run loop): spec R5, approved results feed later
    cards. ``state.approved`` holds the approved columns of the run.

    1. The payload of the agent is built with the identities of the complete
       approvals of the earlier agents.
    2. Each variable of the agent with an approval is replayed in card order
       (free). An equal revision adds its column to the store. Another
       revision gives an unresolved card ("the approved result changed").
    3. Decision D3: a variable whose parent (schema_catalog.NEEDS) is decided
       and not approved gets an unresolved card from code ("waits for
       lstatus") and leaves the fill batch, with no model call. The check
       runs before every fill and before every card, [s] included. lstatus
       waits for age and minlaborage.
    4. After [a], the store keeps the executed column.
    5. Decision D1: a saved lstatus result with the labor-age rule pending
       gets a free copy (_copied_attempt) when age and minlaborage are
       approved, so its approval can be complete.

    CHANGED (2026-10-01, B2 new constructions): three steps of build B2.

    6. Before the fill, each code-built variable (schema_catalog.CODE_BUILT)
       with no current attempt gets its code attempt: a survey constant from
       the folder names (spec S1), and hhid and pid from the confirmed key of
       harmonization-prep (spec S2). A constant whose folder name does not
       fit gets no attempt, so it joins the fill batch. hhid and pid with an
       unclear key get the unresolved card keys_unclear, with no model call.
    7. The constants and the keys are group cards: each member runs its free
       local stages, then one card shows the group, and one decision saves
       one record per member (B2 plan, section 1.3).
    8. After the card of a parent, each automatic variable of
       schema_catalog.AUTOMATIC_AFTER gets its card from code_cards (spec
       S4): the card computed by code, or "waits for <parent>".

    CHANGED (2026-10-01, B2 new constructions, stage 3): spec S7.

    9. isic_version and isco_version leave the fill batch. At their card,
       an approved partner gives a code attempt with the version of the
       full-match rule (version_step); a partner that is not approved gives
       "waits for <partner>".
    10. At the card of industrycat10 and occup, an approved detailed variable
        and an approved version give a code attempt that derives the
        variable (derive_step). An approved detailed variable with a version
        that is not approved gives "waits for <version>". A detailed
        variable that is not approved leaves the model's broad map as the
        card (the broad fallback).

    CHANGED (2026-10-04, build D2a): 11. hsize leaves the fill batch. At its
    card an approved hhid gives a code attempt with the count of each
    household (count_step); a hhid that is not approved gives "waits for
    hhid".

    CHANGED (2026-10-04, find variables): 12. The find covers only the
    find variables of the agent (find_variables): its payload variables less
    the versions (CODE_DERIVED), hsize (CODE_COUNTED) and each code-built
    variable that code builds (constants_by_code, keys_by_code). A survey
    constant whose folder name does not fit, and hhid and pid with an
    unclear key, stay in the find, because the model fills them (the
    constant in the fill batch, the keys after [s] with a note). No code
    reads the find entry of a variable that leaves. A held or saved find
    that does not cover a variable that goes to the model starts no new
    find: the fill or the conversation gets an entry for it with no question
    (covering) and one dim line. Owner, 2026-10-04: "Ok make sure that the
    find also does not happen for the 8 of the 14 SUR variables... that
    indeed doesnt make sense!"

    CHANGED (2026-10-01, B4b item 13): ``talk`` runs the card conversation.
    [s] on a model card opens it (decision B4b-D8, the guards of
    conversation_for). A revised proposal that the runtime accepts becomes
    the current attempt, and its card comes back with its keys.
    """
    section = str(section).upper()
    survey = Path(survey).resolve()
    # CHANGED (2026-10-27, check audit): a bad GLD_ATTACH_MAX_PAGES no longer
    # stops the agent. session_limits.attach_max_pages gives the default, and
    # the start check shows the flag line. Owner, 2026-10-26: "Stop being so
    # anal".
    agent = _agent(section)
    variables = tuple(active_variables) if active_variables is not None else agent.variables
    if not set(variables) <= set(agent.variables):
        raise SectionRunError(f"The {section} selection contains another agent's variables.")
    if not variables:
        return "done"
    # CHANGED (2026-11-12, reference payload): the reference of the run, once
    # for each run. With no reference this is None and the agent runs as
    # before.
    reference = reference_of(survey, state, screen)
    # CHANGED (2026-10-05, option B): the agent whose find code builds from
    # the questionnaire read (LS). It replaces the route variable of the
    # agent (lstatus).
    extract_agent = agent.extract_find
    own = payload_variables(section)
    live = run_common._LiveLine(screen, label=section)
    live.checked_words = "result checked"
    default_checks = execute_and_persist is _execute_and_persist
    # Added (2026-11-21, the next card in the background): the early result
    # of the next card. A run with its own execution (a test) has none.
    early = _EarlyCard() if EARLY_CARD and default_checks else None
    usage = state.usage
    store = state.approved
    # CHANGED (2026-10-02, benchmarks): compute_shares reads the approved
    # weight and age of the run from this store.
    benchmark_tools.bind_store(survey, store)
    # CHANGED (2026-11-04, benchmark weights): the weighted share tool reads
    # the draft store of the run: an approved column, else the draft. Owner,
    # 2026-11-04: "Just do the one weighted share tool for the agents."
    benchmark_tools.bind_drafts(survey, getattr(state, "drafts", None))
    # CHANGED (2026-10-04, checks): count_where and household_check read the
    # approved results of the run, and the survey of the prep key, from this
    # binding. Owner, 2026-10-04: "ok do 1 and 2".
    data_checks.bind_run(survey, store)

    # CHANGED (2026-10-07, final guard check, B4): the WARNING line of a
    # calculation that changed survey files is one flag line on the screen
    # of the run, in the find, the fill and the card conversation. The off
    # state of the binding holds for the whole run.
    def calc_warning(text: str) -> None:
        held_line = live.held
        if not held_line:
            live.hold()
        try:
            screen.mark("flag", text, whole=True)
        finally:
            if not held_line:
                live.release()

    state.calc = section_session.bind_calculations(
        survey, getattr(state, "calc", None), calc_warning)
    held: dict[str, Any] = {}
    payload: Any = None
    # CHANGED (2026-10-06, Escape stops one variable): the attempt names of
    # the cards of the variables that the person stopped in this run.
    fresh: set[str] = set()

    def tell(**fields: Any) -> None:
        tokens = fields.get("tokens")
        if tokens is not None:
            # CHANGED (2026-11-14, sections in parallel): agents that run at
            # the same time add to the one counter of the run.
            with getattr(state, "lock", None) or contextlib.nullcontext():
                usage["requests"] += 1
                usage["tokens"] += max(int(tokens), 0)
        live.tell(**fields)

    def refresh_stored(root: Path, *, held: bool = False) -> bool:
        """The stored comparison of a card, before it shows (Added
        2026-10-04, code compare). A failure leaves the card as it was.

        CHANGED (2026-11-19, stored benchmarks after a new weight): with
        ``held``, only a card that already holds a stored comparison gets
        it again (stored_compare.refresh_held), for recalculate. It returns
        True when comparison.json changed."""
        if benchmark_tools.context_of(survey) is None:
            return False
        variable = Path(root).parent.parent.name
        step = stored_compare.refresh_held if held else stored_compare.refresh
        try:
            # CHANGED (2026-10-28, second look): a card that the second look
            # changed gets the column "before", the draft of the fill.
            return step(survey, payload_of(variable), root,
                        section=section_of(variable),
                        column_loader=loader_of(variable),
                        before=second_look.before_record(root))
        except Exception:  # noqa: BLE001 - the card shows with no stored part
            return False

    def benchmark_of(variable: str) -> bool:
        """Compute the stored comparison of the current card of ``variable``
        again with the approved columns of now (Added 2026-11-19, stored
        benchmarks after a new weight). recalculate calls it after a new
        decision on the weight or the age."""
        attempt = state_of(variable)[0]
        return attempt is not None and refresh_stored(attempt, held=True)

    def before_review(review: Callable, finish: Callable[[], None], *,
                      stored: bool = False) -> Callable:
        # CHANGED (2026-10-01, B4b item 13): the keyword options (the
        # ``converse`` callback of a card) go to the review.
        # CHANGED (2026-10-04, code compare): a card that shows a result gets
        # its stored comparison first.
        # CHANGED (2026-11-21, the next card in the background): the next
        # card starts its computation when this card shows (start_early).
        def call(root: Path, *, screen: plan_page.Screen, **options: Any):
            finish()
            if stored:
                refresh_stored(root)
                start_early(root)
            return review(root, screen=screen, **options)
        return call

    def early_identity(root: Path, variable: str,
                       revision: str) -> dict[str, Any] | None:
        """The identity that [a] on the card of ``root`` gives, read from
        its proposal and its result. None when [a] gives no complete
        approval, as for lstatus with the labor-age rule pending."""
        proposal = run_common._read_json(Path(root) / "proposal.json",
                                         f"{variable} proposal")
        if variable == LSTATUS:
            result = run_common._read_json(Path(root) / "result.json",
                                           "labor-status result")
            gate = ((result.get("diagnostics") or {}).get("labor_age_gate") or {})
            if gate.get("status") != "applied":
                return None
        # The approval record keeps its keys in sorted order, and the
        # store reads them in that order.
        return dict(sorted({
            "survey_id": proposal["survey_id"],
            "input_revision": proposal["input_revision"],
            "shared_payload_sha256": proposal["shared_payload_sha256"],
            "result_revision": revision,
            "approval_scope": proposal_runtime.COMPLETE_APPROVAL_SCOPE}.items()))

    def early_store(root: Path, *, approve: bool) -> approved_columns.ApprovedColumns:
        """The approved columns of now. With ``approve``, also the column of
        the card of ``root`` as [a] would add it."""
        variable = Path(root).parent.parent.name
        guess = approved_columns.ApprovedColumns()
        for name in store.names():
            column, identity = store.column(name), store.identity(name)
            if column is not None and identity is not None:
                guess.add(name, column, identity)
        found = store.held(root, variable) if approve else None
        if found is not None:
            try:
                identity = early_identity(root, variable, found[1])
            except (run_common.RunError, OSError, ValueError, KeyError, TypeError):
                identity = None
            if identity is not None:
                guess.add(variable, found[0], identity)
        return guess

    def next_early(current: str) -> tuple[str, Path] | None:
        """The next card that shows a result after ``current``, when its
        computation can run now with no write. Else None."""
        if schema_catalog.AUTOMATIC_AFTER.get(current):
            return None
        for name in early.upcoming:
            attempt, state_record = state_of(name)
            if attempt is not None and state_record is not None \
                    and decided(state_record) is not None:
                continue
            if attempt is None or state_record is None \
                    or state_record.decision is not None \
                    or state_record.next_action not in {
                        "acceptance", "execution", "result", "checker"} \
                    or name in code_built.CONSTANTS or name in code_built.KEYS \
                    or name in schema_catalog.CODE_DERIVED \
                    or name in schema_catalog.CODE_COUNTED \
                    or name in schema_catalog.CODE_INPUTS:
                return None
            return name, attempt
        return None

    def start_early(root: Path) -> None:
        """Start the computation of the next card in the background, while
        the person reads the card of ``root`` (Added 2026-11-21, the next
        card in the background). The thread sends no model request and
        writes no file. Each error leaves no early result."""
        if early is None or not early.upcoming:
            return
        early.drop()
        current = Path(root).parent.parent.name
        try:
            found = next_early(current)
        except Exception:  # noqa: BLE001 - the next card computes when it opens
            found = None
        if found is None:
            return
        name, attempt = found
        plan = _lstatus_plan if name == LSTATUS else functools.partial(
            _variable_plan, pins=None)

        def make(approve: bool) -> Callable[[], _CheckPlan]:
            return lambda: plan(survey, payload_of(name), attempt,
                                section=section_of(name),
                                column_loader=held["columns"],
                                approved=early_store(root, approve=approve),
                                write=False)
        # Two guesses: the person approves the card that shows, or the
        # person gives another decision and the store stays as it is now.
        makes = [make(False)]
        if store.held(root, current) is not None:
            makes.insert(0, make(True))
        early.start(attempt, makes)

    review_card = before_review(review_attempt, live.done, stored=True)
    review_failure = before_review(review_failed_attempt, live.close)
    # CHANGED (2026-10-04, build D2b): the pair card needs a review that
    # takes ``pair`` (proposal_review.review_attempt does). A review of a
    # test that does not take it keeps the cards of before.
    try:
        pair_review = "pair" in inspect.signature(review_attempt).parameters
    except (TypeError, ValueError):
        pair_review = False
    # CHANGED (2026-10-20, the waiting cards): the reviews that take
    # ``billable`` (proposal_review does). A review of a test that does not
    # take it keeps the key row of before.
    review_billable = _takes(review_attempt, "billable")
    failure_billable = _takes(review_failed_attempt, "billable")
    # CHANGED (2026-10-27, the card agent marks): the local-failure reviews
    # that take the talk (proposal_review does).
    failure_converse = _takes(review_failed_attempt, "converse")
    # CHANGED (2026-11-02, the general agent): the reviews that open the talk
    # first (proposal_review does). A review of a test that does not take
    # it shows NO_CARD_AGENT for a card that the general agent opened.
    review_talk_first = _takes(review_attempt, "talk_first")
    failure_talk_first = _takes(review_failed_attempt, "talk_first")
    # CHANGED (2026-11-20, the review key): the reviews that show [r] (the
    # cards of proposal_review do). A review of a test that does not take
    # ``lister`` keeps the keys of before.
    review_lists = _takes(review_attempt, "lister")
    failure_lists = _takes(review_failed_attempt, "lister")

    def check(survey: Path, payload: Any, root: Path,
              pins: Mapping[str, str] | None = None) -> Any:
        variable = root.parent.parent.name
        live.label = f"{section} {variable}"
        live.step("checking", "reading the assembled dataset")
        # CHANGED (2026-10-05, option B): lstatus runs here too, with the
        # labor-age rule (_execute_and_persist gives it _execute_lstatus).
        try:
            if default_checks:
                # CHANGED (2026-10-04, build D2b): the pins of a version of
                # the pair card (pair_step).
                # CHANGED (2026-10-20, the earlier decisions): the section of
                # the payload of the variable (section_of), so a card of a
                # variable that an earlier run of another agent approved
                # checks with its own payload. It is the section of the run
                # for every variable of the agent.
                # CHANGED (2026-11-21, the next card in the background):
                # the early result of this card, when its inputs are equal.
                return execute_and_persist(survey, payload, root,
                                           section=section_of(variable),
                                           status=tell,
                                           column_loader=held["columns"],
                                           approved=store,
                                           **({"pins": pins} if pins else {}),
                                           **({"early": early.take}
                                              if early is not None else {}))
            return execute_and_persist(survey, payload, root)
        finally:
            # CHANGED (2026-10-16, card log step 2): the revision_accepted
            # of an [s] revision waits for this result, for its moved
            # counts. Nothing is written for another attempt, and nothing
            # shows unless the write fails.
            release_revision(root)

    def release_revision(root: Path) -> None:
        try:
            written = card_log.release_revision(survey, root)
        except Exception:  # noqa: BLE001 - a failed append never stops a run
            written = False
        if written is False:
            live.close()
            screen.dim(card_log.FAILED_LINE)

    # CHANGED (2026-10-05, option B): one payload, one section and one
    # column loader for every variable of the agent. lstatus had the LAB
    # payload, the section LAB and the columns of that payload.
    def payload_of(variable: str) -> Any:
        return state.payloads.get(variable, payload)

    def section_of(variable: str) -> str:
        return state.payload_sections.get(variable, section)

    def loader_of(_variable: str) -> Callable[[], Mapping[str, Any]]:
        return held["columns"]

    def formats_of(_variable: str) -> dict[str, str]:
        """The trusted display formats of the payload columns (B2)."""
        if "formats" not in held:
            shared, _tasks, _categorical, _assigned = _verified_records(
                payload, section)
            held["formats"] = run_common._column_formats(shared)
        return held["formats"]

    def state_of(variable: str):
        found = run_common._current_attempt(survey, payload_of(variable),
                                            variable=variable)
        return found, (inspect_attempt(found) if found is not None else None)

    def decided(state_record: Any) -> str | None:
        if state_record is None:
            return None
        if state_record.decision == "approve" \
                and state_record.next_action == "complete":
            return "approve"
        # CHANGED (2026-10-26, set to missing): a card that the person set
        # to missing is decided, as an approved card is.
        if state_record.decision == "missing" \
                and state_record.next_action == "complete":
            return "missing"
        if state_record.decision == "skip":
            return "skip"
        # CHANGED (2026-10-06, Escape stops one variable): the card of a
        # variable that the person stopped, with no decision, counts as a
        # skipped card. The card of a stop of this run shows once (fresh).
        root = getattr(state_record, "attempt_root", None)
        if state_record.decision is None and root is not None \
                and Path(root).name not in fresh \
                and proposal_review.stopped_by_person(root):
            return "skip"
        return None

    def proposal_of(attempt: Path | None) -> Mapping[str, Any] | None:
        if attempt is None or not (attempt / "proposal.json").is_file():
            return None
        return run_common._read_json(attempt / "proposal.json",
                                     "attempt proposal")

    def saved_batch_proposals() -> dict[str, Mapping[str, Any]]:
        """Include earlier accepted drafts in the shared session's graph.

        Only current model attempts of this exact payload participate. The
        receipt and full local schema are checked before any paid request.
        Code-built proposals have fixed dependencies in the catalog.
        """
        if section != "TIER1":
            return {}
        shared, tasks, _categorical, assigned = _verified_records(payload, section)
        batch_context = run_common._batch_dependency_context(shared)
        saved: dict[str, Mapping[str, Any]] = {}
        for variable in assigned:
            attempt = run_common._current_attempt(survey, payload, variable=variable)
            if attempt is None or _origin(attempt) is not None \
                    or not (attempt / section_session.ACCEPTANCE_RECEIPT).is_file():
                continue
            proposal, sha = run_common._read_json_snapshot(
                attempt / "proposal.json", f"{variable} accepted proposal")
            run_common._verify_acceptance(attempt, sha, variable=variable)
            inputs = run_common._validation_inputs(
                payload, proposal, shared, tasks[variable], variable=variable,
                **batch_context)
            verified, _validation = proposal_runtime.validate_submission(
                {"variable": variable, "proposal": proposal},
                batch_proposals=saved, **inputs)
            if verified != proposal:
                raise SectionRunError(f"The saved {variable} proposal changed during validation.")
            saved[variable] = proposal
        return saved

    def route_read(*, status: Callable | None = None,
                   before_read: Callable | None = None) -> Any:
        """The questionnaire read of the LS payload, at most once. None when
        the survey has no document.

        A failed read keeps its error, so a second call raises it again with
        no new request. CHANGED (2026-10-05, option B): the read runs for
        the payload of the agent (LS). It ran for the LAB payload."""
        if "read_error" in held:
            raise held["read_error"]
        if "extract" not in held:
            # CHANGED (2026-10-01, B4a item 2): the paid step of a gateway
            # stop. The earlier step comes back after a normal return.
            earlier = state.paid_step
            state.paid_step = (section, "questionnaire read")
            try:
                # CHANGED (2026-10-27, check audit): the ``dim`` of the
                # default read prints the one dim line of the items at fault
                # that the check dropped (dim_option), as for the find.
                held["extract"] = read_questionnaire(
                    survey, payload, runner_factory=runner_factory,
                    status=status, before_read=before_read,
                    **say_option(read_questionnaire,
                                 questionnaire_extract.read_or_load),
                    **dim_option(read_questionnaire,
                                 questionnaire_extract.read_or_load))
            except questionnaire_extract.SavedExtractError:
                raise
            except Exception as error:
                held["read_error"] = error
                raise
            state.paid_step = earlier
        return held["extract"]

    def say_option(given: Callable, default: Callable) -> dict[str, Any]:
        """The ``say`` of the default find and read (document access): the
        line of a log write that fails is one flag line."""
        if given is not default:
            return {}
        def say(text: str) -> None:
            if text.startswith("▶ "):
                screen.line(text)
            else:
                screen.mark("flag", text.removeprefix("⚑ "), whole=True)
        return {"say": say}

    def dim_option(given: Callable, default: Callable) -> dict[str, Any]:
        """The ``dim`` of the default find (Added 2026-10-05, find check):
        the line of the entries that the find check dropped is one dim
        line, after the live line closes."""
        if given is not default:
            return {}

        def dim(text: str) -> None:
            live.close()
            screen.dim(text)

        return {"dim": dim}

    def ask_midrun(cause: str) -> str:
        """The resume question for this agent when its saved payload stops
        loading during the run (Added 2026-10-27, check audit). It returns
        the answer of run_start.ask_resume: yes keeps the saved work for the
        rebuilt payload (the carry, free), fresh rebuilds the agent (its
        find and fill are billable), and stop stops the run. The end of
        input and an empty line stop, as at the start. Before, the run
        always stopped here (decision D8). Owner, 2026-10-26: "Stop being so
        anal"."""
        import run_start  # noqa: PLC0415 - it imports no module of the run

        live.close()
        screen.blank()
        flag_line(screen, MIDRUN_FLAG.format(code=section, cause=cause))
        # CHANGED (2026-10-28, the resume question): one yes covers every
        # stale agent of the run. A later stale agent gets the flag line and
        # one dim line, and its saved work stays, with no new question. The
        # start log and the card log record the yes for that agent too. A
        # fresh or a stop asks again at the next stale agent, as before.
        if getattr(state, "midrun_yes", False):
            screen.dim(MIDRUN_COVERED.format(code=section))
            try:
                import resume_change  # noqa: PLC0415

                scan = resume_scan.scan(survey, confirmation=confirmation,
                                        codes=(section,))
                try:
                    changes = resume_change.detect(survey, scan,
                                                   confirmation=confirmation)
                except Exception:  # noqa: BLE001 - the words of each cause
                    changes = resume_change.from_scan(scan)
                run_start.record_answer(survey, run_start.YES, None, changes, screen)
            except Exception:  # noqa: BLE001 - a record never stops the run
                pass
            state.rebuild = frozenset({*(state.rebuild or ()), section})
            state.carry = frozenset({*state.carry, section})
            return run_start.YES
        try:
            scan = resume_scan.scan(survey, confirmation=confirmation,
                                    codes=(section,))
            choice, _changes = run_start.ask_resume(
                scan, screen, survey=survey, confirmation=confirmation)
        except Exception:  # noqa: BLE001 - a scan that fails asks the plain question
            import resume_change  # noqa: PLC0415

            choice = run_start.choice_of(screen.ask(
                resume_change.PROMPT.format(
                    what=resume_change.FRESH_ONE.format(code=section)),
                color=plan_page.theme.QUESTION_COLOR))
        if choice == run_start.STOP:
            return MIDRUN_STOP
        state.rebuild = frozenset({*(state.rebuild or ()), section})
        if choice == run_start.YES:
            state.carry = frozenset({*state.carry, section})
            state.midrun_yes = True
        return choice

    def ask_exports() -> None:
        """CHANGED (2026-10-02, document access): before the first find or
        read of the process, the one question about the Doc/Technical tables
        that look like data exports, and the flag lines of the document
        list (document_access.confirm_exports)."""
        if "documents_asked" in held:
            return
        held["documents_asked"] = True
        # CHANGED (2026-10-27, check audit): one flag line, once in a run, for
        # each questionnaire PDF that the payload leaves out because it
        # cannot be read. The payload build stopped the run before. Owner,
        # 2026-10-26: "Stop being so anal".
        said = getattr(state, "said_once", None)
        if isinstance(said, set) and UNREADABLE_KEY not in said:
            said.add(UNREADABLE_KEY)
            try:
                names = payload_builder.unreadable_questionnaires(survey)
            except Exception:  # noqa: BLE001 - no flag line
                names = []
            for name in names:
                live.close()
                flag_line(screen, UNREADABLE_PDF.format(name=name))
        try:
            shared, _tasks, _categorical, _assigned = _verified_records(
                payload, section)
        except Exception:  # noqa: BLE001 - the find gives the real error
            return
        # CHANGED (2026-11-14, sections in parallel): in a parallel run the
        # question holds the lock of the screen until the answer. The
        # question marks the survey as asked before the answer, so another
        # agent waits here and then reads the answer.
        with getattr(screen, "lock", None) or contextlib.nullcontext():
            document_access.confirm_exports(survey, shared, screen,
                                            before_ask=live.close)

    def model_find() -> Mapping[str, Any]:
        """The find session of the agent, or its saved find (find_or_load).

        CHANGED (2026-10-04, find variables): the find covers the find
        variables only."""
        return find(
            survey, payload, section=section,
            variables=find_variables(),
            runner_factory=runner_factory, status=tell,
            before_find=lambda: live.step("find", child_screen.WAITING),
            **say_option(find, questionnaire_extract.find_or_load),
            **dim_option(find, questionnaire_extract.find_or_load))

    def reference_fallback(found: Mapping[str, Any],
                           names: Sequence[str]) -> Mapping[str, Any]:
        """``found``, where each of ``names`` with no source gets the columns
        of its reference block that assembled.dta holds with the same name
        and label (Added 2026-11-12, reference payload).

        A name has no source when the find has no entry for it (the Find
        failed) or when its entry says no_source. With the columns in its
        entry, the variable stays in the Fill. Owner, 2026-11-12: "if you
        only have fill and fill uses the packet from find, and find does not
        run there, then fill does not run for that variable". A variable
        with no such column keeps its entry, so its unresolved card stays.
        With no reference, ``found`` is the same object."""
        if reference is None or not names:
            return found
        shared = _verified_records(payload, section)[0]
        columns = {str(row.get("name") or row.get("variable")):
                   str(row.get("variable_label") or "")
                   for row in shared.get("columns") or [] if isinstance(row, Mapping)}
        entries = reference_payload.fallback_entries(reference, names, found, columns)
        if not entries:
            return found
        result = dict(found)
        result["shortlist"] = {**dict(found.get("shortlist") or {}), **entries}
        held.setdefault("reference_fallback", set()).update(entries)
        live.close()
        for name, entry in entries.items():
            one = len(entry["columns"]) == 1
            screen.dim(REFERENCE_COLUMNS.format(
                variable=name, name=reference["reference_survey"],
                columns=("the column " if one else "the columns ")
                + reference_payload._listed(entry["columns"])))
        return result

    def reference_versions() -> dict[str, Any]:
        """The value of isic_version and isco_version of this year, for each
        one that has an approved result in the run (Added 2026-11-12,
        reference payload). Code sets these versions from the codes of this
        year at their cards, so a first run has none yet."""
        found: dict[str, Any] = {}
        for name in schema_catalog.CODE_DERIVED:
            if name not in store:
                continue
            values = {str(value).strip() for value in store.column(name) or []
                      if value is not None and str(value).strip()}
            if len(values) == 1:
                found[name] = values.pop()
        return found

    def reuse_inputs() -> Mapping[str, Any]:
        """Known assessed sources bypass Find; their construction still needs review."""
        if "reuse_inputs" not in held:
            plan, _problem = reuse_cards.load_plan(survey)
            held["reuse_plan"] = plan
            found, refused = (reuse_cards.assessed_find(survey, payload, plan, variables)
                              if plan is not None else ({"questions": [], "shortlist": {}}, []))
            held["reuse_inputs"] = found
            for name, reason in refused:
                live.close()
                screen.mark("flag", f"{name}: Find will check its source because {reason}.",
                            whole=True)
        return held["reuse_inputs"]

    def reuse_run(variable: str, attempt: Path,
                  plan: reuse_cards.Plan) -> tuple[str | None, list[str] | None]:
        """What the run did with the assessment of the variable (a line of
        reuse_cards.RUN_LINES), and the assessed columns that Fill got.
        (None, None) when the run did not use the assessment, for example
        when Find chose the source of a refused assessed source, or the card
        waits for its parent. Added (2026-10-22, reuse review fix)."""
        origin = _origin(attempt)
        entry = (reuse_inputs().get("shortlist") or {}).get(variable)
        filled = origin in (None, "fill_failed", "fill_stopped", PERSON_STOPPED)
        if origin == reuse_cards.REUSED:
            return reuse_cards.RUN_LINES["code"], None
        if isinstance(entry, Mapping) and entry.get("no_source"):
            return (reuse_cards.RUN_LINES["no_source"], None) \
                if origin == "no_source" else (None, None)
        if isinstance(entry, Mapping):
            return (reuse_cards.RUN_LINES["fill"], list(entry.get("columns") or [])) \
                if filled else (None, None)
        if plan.assessed[variable].get("execution_route") == "find_fill":
            if filled:
                return reuse_cards.RUN_LINES["find"], None
            if origin == "no_source":
                return reuse_cards.RUN_LINES["find_none"], None
        return None, None

    def remember_reuse(variable: str, attempt: Path | None) -> None:
        # CHANGED (2026-10-22, reuse review fix): a write that fails gives one
        # dim line, and the run goes on; a rerun writes the record again.
        # The record holds what the run did, and the run writes it only when
        # the run used the assessment (reuse_run).
        reuse_inputs()
        plan = held.get("reuse_plan")
        if attempt is None or plan is None or variable not in plan.assessed:
            return
        run, columns = reuse_run(variable, attempt, plan)
        if run is not None and not reuse_cards.save_assessment(
                attempt, plan.assessed[variable], plan.reference, run=run, columns=columns):
            live.close()
            screen.dim(RECORD_NOT_SAVED.format(variable=variable))

    def the_find() -> Mapping[str, Any]:
        if "find" not in held:
            assessed = reuse_inputs()
            live.label = section
            # CHANGED (2026-10-22, reuse review fix): the export question
            # comes first, also when no Find runs. The early return needs
            # assessed sources, so a run with no reuse plan is the run of
            # before. The mark "assessed_only" says that the held find is
            # no real find (saved_find_covers).
            ask_exports()
            if assessed.get("shortlist") and not find_variables():
                held["find"] = reuse_cards.merge_find(None, assessed)
                held["assessed_only"] = True
                return held["find"]
            # CHANGED (2026-10-01, B4a item 2): the paid step of a gateway
            # stop, cleared after a normal return.
            state.paid_step = (section, "find")
            if not extract_agent:
                held["find"] = model_find()
            else:
                # CHANGED (2026-10-05, option B): the LS find follows the
                # owner's order. The read takes the file names of
                # Doc/Questionnaires and the files of Doc/Technical
                # (read_or_load gives None with no document, and since
                # 2026-10-07 with codebooks only). With a
                # document, code builds the find from the extract. With no
                # document, or an extract with no question, the find is the
                # model find from the column index, as for every other
                # agent. Owner, 2026-10-04: "if no questionnaire, then it
                # should imply the route based on the missing, or near
                # missing responses". Before, LS got find_failed cards with
                # the reason "no document" (F12), and an extract with no
                # question left its cards with no exit (F29).
                extract = route_read(status=tell, before_read=lambda: live.step(
                    "reading the questionnaire", child_screen.WAITING))
                if has_questions(extract):
                    held["find"] = extract_find(
                        survey, payload, extract, section=section,
                        extract_revision=payload.revision)
                else:
                    state.paid_step = (section, "find")
                    held["find"] = model_find()
            state.paid_step = None
            held["find"] = reuse_cards.merge_find(held["find"], assessed)
        return held["find"]

    def saved_find_of() -> Mapping[str, Any] | None:
        """The find of [s] with no model request (Added 2026-10-03,
        hotfix): the held find, else the saved find of the payload, else
        (for LS) the find that code builds from the saved extract. None
        when none loads. A saved find or extract that does not validate
        stops the run, as in found_or_failed. Another error of these free
        steps gives None, and the conversation says its own line.

        CHANGED (2026-10-05, option B): LS reads its saved find first (the
        find from the extract, or its model find), then its saved extract.
        The extract belongs to the LS payload; it belonged to the LAB
        payload."""
        if "find" in held:
            return held["find"]
        try:
            found = questionnaire_extract.load_saved_find(
                survey, payload, section=section)
            if found is None and extract_agent:
                extract = saved_extract_of()
                if not has_questions(extract):
                    found = None
                else:
                    found = extract_find(
                        survey, payload, extract, section=section,
                        extract_revision=payload.revision)
        except (questionnaire_extract.SavedFindError,
                questionnaire_extract.SavedExtractError) as error:
            # CHANGED (2026-10-27, check audit): the bad file moves into the
            # archive with one flag line (set_aside), and this free step
            # gives no find. It stopped the run before. Owner, 2026-10-26:
            # "Stop being so anal".
            set_aside(error)
            return None
        except section_session.SectionSessionError:
            return None
        assessed = reuse_inputs()
        if found is not None:
            found = reuse_cards.merge_find(found, assessed)
            held["find"] = found
        elif assessed.get("shortlist"):
            # A partial assessed packet is enough for chat, but must not
            # suppress a later Find for other variables of this section.
            return reuse_cards.merge_find(None, assessed)
        return found

    def saved_find_covers(variable: str) -> bool:
        """True when the held or saved find covers the variable.

        CHANGED (2026-10-22, reuse review fix): a real find (held, or a saved
        find that loads) covers every variable, as before the reuse plan:
        covering() gives the entry of a variable that it does not list. Only
        a packet that holds assessed sources alone covers just its own
        variables, so it does not hide the Find of the other variables."""
        found = saved_find_of()
        if "find" in held and not held.get("assessed_only"):
            return True
        return isinstance(found, Mapping) and variable in (found.get("shortlist") or {})

    def has_questions(extract: Any) -> bool:
        """True when an extract holds a question with an id (Added
        2026-10-05, option B). Code builds the LS find only from such an
        extract (find_from_extract)."""
        return isinstance(extract, Mapping) and any(
            isinstance(item, Mapping) and item.get("id")
            for item in extract.get("questions") or [])

    def labor_universe() -> Mapping[str, Any] | None:
        """The printed labor universe of the LS extract, from the held or
        the saved extract (free), or None (Added 2026-10-05, option B). The
        LS fill and the conversation of an LS card get it in the evidence.
        A saved extract that does not validate stops the run, as in
        saved_find_of."""
        if not extract_agent:
            return None
        extract = held.get("extract")
        if extract is None:
            try:
                extract = saved_extract_of()
            except questionnaire_extract.SavedExtractError as error:
                # CHANGED (2026-10-27, check audit): the bad extract moves
                # into the archive with one flag line, and the evidence gets
                # no printed universe. It stopped the run before.
                set_aside(error)
                return None
            except section_session.SectionSessionError:
                return None
        universe = extract.get("labor_universe") if isinstance(extract, Mapping) \
            else None
        return universe if isinstance(universe, Mapping) else None

    def constants_by_code() -> dict[str, tuple[dict[str, Any], str]]:
        """The proposal and the basis of each survey constant of the agent
        that code builds from the folder names (spec S1), read once. A
        constant whose folder name does not fit, or whose <name>_src is also
        a column, has none, so it joins the fill batch.

        Added (2026-10-04, find variables) from code_attempts, so that
        code_attempts and find_variables read one plan."""
        if "constants_by_code" not in held:
            found: dict[str, tuple[dict[str, Any], str]] = {}
            names = [name for name in variables if name in code_built.CONSTANTS]
            if names:
                columns = set(payload.available_columns)
                values = code_built.survey_constants(survey)
                for name in names:
                    value, basis = values[name]
                    if value is None:
                        continue
                    proposal = code_built.constant_proposal(
                        payload, name, value, basis, section=section,
                        columns=columns)
                    if proposal is not None:
                        found[name] = (proposal, basis)
            held["constants_by_code"] = found
        return held["constants_by_code"]

    def keys_by_code() -> tuple[Any, dict[str, dict[str, Any]], dict[str, str]]:
        """hhid and pid from the confirmed key of prep (spec S2), read once:
        the key plan (code_built.KeyPlan, or the reason that the key is not
        clear), the proposal of each key that code builds, and the problem of
        each key that code cannot build.

        Added (2026-10-04, find variables) from code_attempts, so that
        code_attempts and find_variables read one plan."""
        if "keys_by_code" not in held:
            names = [name for name in variables if name in code_built.KEYS]
            plan: Any = None
            built: dict[str, dict[str, Any]] = {}
            problems: dict[str, str] = {}
            if names:
                shared = _verified_records(payload, section)[0]
                types = run_common._column_types(shared)
                # CHANGED (2026-11-04, rotation panel): the plan runs the
                # rotation panel rule, with the person's choice of the saved
                # record (code_built.survey_key_plan).
                plan = code_built.survey_key_plan(survey, held["columns"](), types,
                                                  household=False)
                reason = plan if isinstance(plan, str) else None
                # CHANGED (2026-11-04, rotation panel): code writes the record
                # of the assessment once in the run, before the key
                # proposals. A record that fails its check is a fault of the
                # program: code writes no record, and the keys get the card
                # of the reason. The run goes on.
                problem = (code_built.write_panel_record(survey, payload, plan)
                           if isinstance(plan, code_built.KeyPlan) else None)
                if problem is not None:
                    plan = reason = problem
                proposals = (code_built.key_proposals(
                    plan, payload, section=section,
                    columns=set(payload.available_columns))
                    if isinstance(plan, code_built.KeyPlan) else {})
                # CHANGED (2026-10-27, check audit): when only the person-line
                # part of the key is not clear, code builds hhid from the
                # household parts (code_built.household_plan), and only pid
                # gets the card keys_unclear. The plan of the attempts is
                # then the plan of hhid. Before, both got that card, and
                # hsize and relationharm waited for hhid. Owner, 2026-10-26:
                # "Stop being so anal".
                house = None
                if reason is not None and reason in code_built.PERSON_PROBLEMS:
                    found = code_built.survey_key_plan(survey, held["columns"](), types)
                    house = found if isinstance(found, code_built.KeyPlan) else None
                if house is not None:
                    plan = house
                    problem = code_built.write_panel_record(survey, payload, house)
                    if problem is not None:
                        plan = reason = problem
                        house = None
                        proposals = {}
                    else:
                        proposals = {"hhid": code_built.key_proposals(
                            house, payload, section=section,
                            columns=set(payload.available_columns)).get("hhid")}
                for name in names:
                    proposal = proposals.get(name)
                    if proposal is not None:
                        built[name] = proposal
                    elif reason is not None and not (house is not None
                                                     and name == "hhid"):
                        problems[name] = reason
                    elif name == "hhid" and isinstance(plan, code_built.KeyPlan) \
                            and not plan.has_household:
                        # CHANGED (2026-11-04, rotation panel): a key with a
                        # person line and no household part builds pid, and
                        # hhid gets its own card (the lead's decision 10).
                        problems[name] = "prep found no household part in the confirmed key"
                    else:
                        problems[name] = (f"the assembled data holds {name} and "
                                          f"{name}_src")
            held["keys_by_code"] = (plan, built, problems)
        return held["keys_by_code"]

    def find_variables() -> list[str]:
        """The find variables of the agent, in card order: its payload
        variables less the versions (CODE_DERIVED) and hsize (CODE_COUNTED),
        which code sets at their cards, and less each code-built variable
        that code builds (constants_by_code, keys_by_code).

        Added (2026-10-04, find variables). No code reads the find entry of
        a variable that leaves: the constants card and the keys card read
        the folder names and prep's key, version_step reads the approved
        partner and its proposal, and count_step reads the approved hhid. A
        constant whose folder name does not fit and a key that code cannot
        build stay, because the model fills them."""
        if "find_variables" not in held:
            built = set(constants_by_code())
            if any(name in code_built.KEYS for name in variables):
                built |= set(keys_by_code()[1])
            # CHANGED (2026-10-07, harmonize-compare, part B): a variable
            # whose current attempt is a reused card leaves the find.
            built |= {name for name in variables
                      if _origin(state_of(name)[0]) == reuse_cards.REUSED}
            built |= set(reuse_inputs().get("shortlist") or {})
            held["find_variables"] = [
                name for name in variables
                if name not in store
                if name not in schema_catalog.CODE_DERIVED
                and name not in schema_catalog.CODE_COUNTED
                and name not in built]
        return held["find_variables"]

    def covering(found: Mapping[str, Any],
                 names: Sequence[str]) -> Mapping[str, Any]:
        """``found`` with an entry for each of ``names``.

        Added (2026-10-04, find variables). A name that the find does not
        cover gets the entry of card_conversation.card_find: the assembled
        source columns of the proposal of its card (none when it has no
        proposal) and no question, with one dim line (NOT_IN_FIND). That
        happens when a variable goes to the model that the held or saved
        find does not cover: prep or the folder names changed after the
        find was saved, with the same payload revision, or a later build
        sends a variable to the model. No new find runs. The fill and the conversation still read every column and
        page that they need with their tools.

        CHANGED (2026-10-04, find check round 1): a card with no model
        attempt behind it gives the source columns of its own proposal. The
        failure card of a code attempt (for example a hhid whose execution
        failed) and the cannot_run card of a code attempt are such cards.
        Before, model_attempt_of gave None for them, so the entry had no
        column. A card from code with no source (keys_unclear) still gives
        none.

        CHANGED (2026-10-05, find check round 2): when the card gives no
        column and code builds the variable (schema_catalog.CODE_BUILT), the
        entry holds the source columns of the code proposal of the plan
        (code_plan_of). Three cards gave no column before: a result_changed
        card (its chain stops at the code attempt), a fill_failed or
        fill_stopped card after an [s] fill, and the interrupted model
        attempt of an [s] fill that the rerun repeats (no proposal yet). A
        key that is not clear has no code proposal, so it still gives none."""
        found = reuse_cards.merge_find(found, reuse_inputs())
        shortlist = found.get("shortlist") if isinstance(found, Mapping) else None
        shortlist = shortlist if isinstance(shortlist, Mapping) else {}
        missing = [name for name in names
                   if not isinstance(shortlist.get(name), Mapping)]
        if not missing:
            return found
        live.close()
        shared = _verified_records(payload, section)[0]
        result = dict(found)
        result["shortlist"] = dict(shortlist)
        for name in missing:
            attempt = state_of(name)[0]
            proposal = proposal_of(model_attempt_of(attempt) or attempt)
            entry = card_conversation.card_find(
                name, proposal, shared)["shortlist"][name]
            if not entry["columns"] and name in schema_catalog.CODE_BUILT:
                entry = card_conversation.card_find(
                    name, code_plan_of(name), shared)["shortlist"][name]
            result["shortlist"][name] = entry
            screen.dim(NOT_IN_FIND.format(agent=section, variable=name))
        return result

    def code_plan_of(name: str) -> Mapping[str, Any] | None:
        """The code proposal of a code-built variable from the plan that
        find_variables reads (constants_by_code, keys_by_code), or None when
        code does not build it. Added (2026-10-05, find check round 2)."""
        if name in code_built.KEYS:
            return keys_by_code()[1].get(name)
        built = constants_by_code().get(name)
        return built[0] if built is not None else None

    def unresolved(variable: str, origin: str, reason: str | None,
                   **fields: Any) -> Path:
        # CHANGED (2026-10-06, Escape stops one variable): it returns the
        # attempt.
        attempt = _unresolved_attempt(survey, payload_of(variable), variable,
                                      section=section_of(variable), origin=origin,
                                      reason=reason, **fields)
        remember_reuse(variable, attempt)
        return attempt

    def current_attempt(variable: str) -> Path | None:
        """The current attempt of the variable, or None when there is none
        or its pointer cannot be read (Added 2026-10-30, card issue)."""
        try:
            return run_common._current_attempt(survey, payload_of(variable),
                                               variable=variable)
        except Exception:  # noqa: BLE001 - an unreadable pointer names no attempt
            return None

    def saved_decision(attempt: Path) -> bool:
        """True when the attempt holds a decision of the person (Added
        2026-10-30, card issue, check round 1). An unreadable state counts
        as no decision."""
        try:
            return inspect_attempt(attempt).decision is not None
        except Exception:  # noqa: BLE001 - an unreadable state holds no decision
            return False

    def is_issue(attempt: Path) -> bool:
        """True for an issue card (issue_card). Added (2026-10-30, card
        issue, check round 1)."""
        task = proposal_review._task_record(attempt)
        return task.get("origin") == "fill_failed" and task.get("logic") == ISSUE_LOGIC

    def issue_link(attempt: Path) -> Path | None:
        """The attempt that an issue card names in model_attempt, or None
        for another card, a name that is not an attempt id and a folder
        that is gone. Added (2026-10-30, card issue, check round 1)."""
        if not is_issue(attempt):
            return None
        name = proposal_review._task_record(attempt).get("model_attempt")
        if not isinstance(name, str) or ".." in name \
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", name):
            return None
        linked = attempt.parent / name
        return linked if linked.is_dir() else None

    def retry_issue_cards() -> None:
        """The free retry of the issue cards of an earlier run (Added
        2026-10-30, card issue, check round 1).

        An issue card of an earlier run with no decision, or with a skip,
        gives its place back to the card that hit the error: current.json
        names that attempt again (_point_current). Its card then shows as
        it did before the error, with no model call, and [a] can approve
        it. If the error comes back, the variable gets a new issue card.
        The retry runs only when that attempt holds its proposal, is of the
        same payload revision and is no issue card. Any other issue card,
        an issue card of this run and an issue card with [m] stay as they
        are. Before, the issue card stayed, and only a paid [s] could give
        the card back."""
        for variable in variables:
            if variable in store:
                continue
            attempt = current_attempt(variable)
            if attempt is None or attempt.name in state.issue_cards:
                continue
            linked = issue_link(attempt)
            if linked is None or is_issue(linked) \
                    or not (linked / "proposal.json").is_file() \
                    or proposal_review._task_record(linked).get("payload_revision") \
                    != payload_of(variable).revision:
                continue
            try:
                if inspect_attempt(attempt).decision not in (None, "skip"):
                    continue
                _point_current(survey, payload_of(variable), variable, linked)
            except (run_common.RunError, proposal_review.ProposalReviewError,
                    section_session.SectionSessionError, OSError, ValueError):
                continue

    def issue_card(variable: str, error: BaseException,
                   attempt: Path | None = None) -> Path | None:
        """The issue card of an error of one variable after the payload of
        the agent exists. It returns the attempt of the card. Added
        (2026-10-30, card issue).

        The card is an unresolved card fill_failed with the reason
        ISSUE_REASON and the safe message of the error, whole. One flag line
        (ISSUE_LINE) and the "Saved work" line show first. The "Saved work"
        line names ``attempt``, else the current attempt of the variable,
        else the open card. The attempt folder stays as it is. The caller
        then shows the card at its place and goes on with the next
        variable. None when the card cannot be written; the caller then
        raises the error, and the agent stops as before (agent_failed). The
        caller checks stops_run first.

        CHANGED (2026-10-30, card issue, check round 1): an attempt with a
        saved decision (an approval, [m], the note of [s] or a skip) keeps
        it. The two lines show, no issue card is written, and the function
        returns that attempt, so the next run uses the decision again.
        Before, the issue card took its place, and a short error (for
        example a file that another program holds) lost an approval. The
        issue card names the attempt that hit the error in model_attempt,
        so the next run shows that card again for free
        (retry_issue_cards)."""
        message = run_common._safe_error(error, run=section)
        source = attempt or current_attempt(variable)
        saved = source or state.attempt
        written = source if source is not None and saved_decision(source) else None
        if written is None:
            # The link of an issue card goes to the card behind it, so a
            # retry never shows an issue card in place of that card.
            linked = issue_link(source) if source is not None else None
            if linked is None and source is not None and not is_issue(source):
                linked = source
            try:
                written = unresolved(variable, "fill_failed",
                                     ISSUE_REASON.format(message=message),
                                     logic=ISSUE_LOGIC,
                                     model_attempt=linked.name if linked else None)
            except Exception:  # noqa: BLE001 - the agent then stops as before
                return None
            state.issue_cards.add(written.name)
        live.close()
        if screen.asking:
            screen.end_prompt_line()
        screen.asking = False
        screen.mark("flag", ISSUE_LINE.format(variable=variable, message=message),
                    whole=True)
        if saved is not None:
            screen.dim(f"Saved work: {run_common._durable(saved)}")
        state.attempt = None
        state.paid_step = None
        return written

    def waits(variable: str, names: Sequence[str],
              attempt: Path | None = None) -> None:
        """Decision D3: an unresolved card from code that names the parents
        with no approved result. A model attempt stays in its folder, and
        task.json names it."""
        text = approved_columns.names_text(names)
        model: str | None = None
        origin = _origin(attempt)
        if attempt is not None and origin in {None, "labor_age_rule",
                                              EDUCATION_AGE_COPY, GROUP_RULE_COPY,
                                              DERIVE_REFUSED}:
            model = attempt.name
        elif attempt is not None and origin == "waits_for":
            task = run_common._read_json(attempt / "task.json", "attempt task")
            model = task.get("model_attempt") if isinstance(
                task.get("model_attempt"), str) else None
        unresolved(variable, "waits_for",
                   f"{text} {'has' if len(names) == 1 else 'have'} no approved "
                   "result.", waits_for=text, model_attempt=model)

    def changed_copy(variable: str, attempt: Path) -> bool:
        """The free copy of an approved proposal whose new run gave another
        result (Added 2026-10-27, check audit). True when the copy is
        written. A model proposal gets the origin RESULT_CHANGED_COPY, and a
        proposal that code built keeps the origin code_built, so its card
        keeps the keys of a card from code. task.json holds the flag
        RESULT_CHANGED_FLAG, which NOTES shows, and the model attempt. No
        model call runs. False for an origin with no proposal to copy, and
        when the check of the copy refuses it."""
        origin = _origin(attempt)
        if origin not in (*_PARENT_CHECKED, RESULT_CHANGED_COPY,
                          proposal_review.CODE_BUILT):
            return False
        model = model_attempt_of(attempt)
        try:
            _copied_attempt(
                survey, payload_of(variable), attempt,
                section=section_of(variable), variable=variable,
                origin=(proposal_review.CODE_BUILT
                        if origin == proposal_review.CODE_BUILT
                        else RESULT_CHANGED_COPY),
                fields={"flag": RESULT_CHANGED_FLAG.format(variable=variable),
                        CHANGED_RESULT: True,
                        **({"model_attempt": model.name} if model is not None else {}),
                        **{key: value for key, value in
                           proposal_review._task_record(attempt).items()
                           if key in ("basis", "prep_roles", "logic")}})
        except (ValueError, KeyError, TypeError, run_common.RunError,
                section_session.SectionSessionError,
                proposal_runtime.ProposalRuntimeError,
                proposal_transport.ProposalTransportError,
                payload_builder.PayloadBuildError):
            return False
        return True

    def adopt(variable: str, attempt: Path) -> str:
        """Put the approved column of one attempt in the store, or write the
        unresolved card of a changed result or of a parent with no
        approval.

        CHANGED (2026-10-26, set to missing): a card that the person set to
        missing puts its all-missing column in the store, with no replay."""
        if adopt_missing(store, attempt):
            return approved_columns.ADDED
        # CHANGED (2026-11-12, the talk on a derived card): an approved
        # result of the talk on a derived card does not stay in silence
        # after the detailed variable or its version got a new approved
        # result. Code derives the variable again, and the new card has the
        # flag DERIVED_AGAIN_FLAG and no decision.
        if talk_outdated(variable, attempt) and derive_step(variable, attempt):
            store.discard(variable)
            return approved_columns.CHANGED
        # CHANGED (2026-11-12, saved approved values): a values file that
        # code could not write gives one dim line.
        kind, names = approved_columns.adopt(
            survey, payload_of(variable), attempt, store=store,
            section=section_of(variable), column_loader=loader_of(variable),
            note=screen.dim)
        if kind == approved_columns.CHANGED and education_age_copy(attempt):
            # CHANGED (2026-10-08, the education-age rule): an approval of an
            # education result without the rule, now that age and ed_mod_age
            # are approved, gets the free copy that runs with the rule. Its
            # card asks for a new approval. Before, it got the card "the
            # approved result changed", whose [s] is a paid conversation.
            _copied_attempt(survey, payload_of(variable), attempt,
                            section=section_of(variable), variable=variable,
                            origin=EDUCATION_AGE_COPY)
        elif kind == approved_columns.CHANGED and group_copy(attempt):
            # CHANGED (2026-10-09, the lstatus group): an approval of a
            # result of an lstatus group variable without the group rule,
            # whose replay with the rule changed, gets the free copy that
            # runs with the rule. Its card asks for a new approval. No model
            # call runs.
            _copied_attempt(survey, payload_of(variable), attempt,
                            section=section_of(variable), variable=variable,
                            origin=GROUP_RULE_COPY)
        elif kind == approved_columns.CHANGED:
            # CHANGED (2026-10-27, check audit): a free copy of the same
            # proposal (changed_copy), so the card shows the new result with
            # one flag, and [a] approves it with no model call. Before, the
            # card was the unresolved card result_changed, and only a paid
            # [s] gave a card to approve. A copy that the check refuses still
            # gives that card. Owner, 2026-10-26: "Stop being so anal".
            if not changed_copy(variable, attempt):
                unresolved(variable, "result_changed",
                           f"A new run of the approved {variable} proposal gave "
                           "another result.", model_attempt=attempt.name)
        elif kind == approved_columns.WAITS:
            waits(variable, names, attempt)
        return kind

    def education_age_copy(attempt: Path) -> bool:
        """True when a saved model result of a variable of the education-age
        rule has the rule pending or no record of it, and the store now
        holds the approved age and ed_mod_age, so the free copy runs it
        again with the rule (Added 2026-10-08, the education-age rule)."""
        return _origin(attempt) is None \
            and all(name in store for name in schema_catalog.EDUCATION_AGE_INPUTS) \
            and _education_age_pending(attempt)

    def group_copy(attempt: Path) -> bool:
        """True when a saved model result of a variable of an lstatus group
        has no record of the group rule, and the store holds the approved
        lstatus, so the free copy runs it again with the rule (Added
        2026-10-09, the lstatus group)."""
        return _origin(attempt) is None and "lstatus" in store \
            and _group_rule_pending(attempt)

    def find_failed(names: list[str], error: BaseException | None = None,
                    *, quiet: bool = False) -> None:
        """D5: each variable gets an unresolved card, and the run goes on.

        CHANGED (2026-10-03, hotfix): one dim line under the flag gives the
        reason (questionnaire_extract.failure_reason): the requests, the
        submissions and the error codes of the last check, with no data
        value. The unresolved card keeps the same reason in NOTES. Owner,
        2026-10-03: "So i got this issue sayinh EDM find gave no valid
        result. Its variables get unresoled cards... Why does that happen"
        and "I think it didnt even make an effort".

        CHANGED (2026-10-27, check audit): with ``quiet`` (after an answer
        other than yes to the retry question, find_again) the reason line
        does not come again, because the question showed it, and one dim
        line says that the next run runs the find again."""
        live.close()
        reason = (questionnaire_extract.failure_reason(error)
                  if error is not None else None)
        screen.mark("flag", f"The {section} find gave no valid result. Its "
                    "variables get unresolved cards.", whole=True)
        if reason and not quiet:
            screen.dim(f"Reason: {reason}.", 4)
        if quiet:
            screen.dim(FIND_AGAIN_SKIPPED)
        # CHANGED (2026-11-12, reference payload): with a reference, the card
        # also names the columns that the reference used (used_text gives ""
        # with no reference).
        for name in names:
            unresolved(name, "find_failed",
                       f"The {section} find gave no valid result"
                       + (f": {reason}." if reason else ".")
                       + reference_payload.used_text(reference, name))

    def set_aside(error: BaseException) -> Path | None:
        """Move the saved find or extract that ``error`` names into a new
        folder of Work/harmonization/archive, with one flag line, and forget
        the held find and extract (Added 2026-10-27, check audit). It
        returns the archive folder, or None when no file moved. Nothing is
        deleted. A file that cannot move gives one flag line too, and the
        run goes on. Before, the run stopped and said to delete the file.
        Owner, 2026-10-26: "Stop being so anal"."""
        import fresh_run  # noqa: PLC0415 - it does not import this module

        for key in ("find", "extract", "read_error"):
            held.pop(key, None)
        path = getattr(error, "path", None)
        what = ("questionnaire extract"
                if isinstance(error, questionnaire_extract.SavedExtractError)
                else "find")
        live.close()
        if path is None or not Path(path).exists():
            flag_line(screen, SET_ASIDE_FAILED.format(agent=section, what=what))
            return None
        root = run_common._harmonization_root(survey)
        try:
            folder = fresh_run.set_aside_file(root, Path(path))
        except fresh_run.FreshRunError:
            flag_line(screen, SET_ASIDE_FAILED.format(agent=section, what=what))
            return None
        flag_line(screen, SET_ASIDE.format(
            agent=section, what=what,
            folder=plan_page.durable(str(Path("Work") / "harmonization"
                                         / folder.relative_to(root)))))
        return folder

    def find_again(error: BaseException | None) -> bool:
        # CHANGED (2026-11-14, sections in parallel): in a parallel run the
        # question holds the lock of the screen until the answer, so no
        # other agent draws into it.
        with getattr(screen, "lock", None) or contextlib.nullcontext():
            return _find_again(error)

    def _find_again(error: BaseException | None) -> bool:
        """The retry question at once after a failed find or a saved find
        that went to the archive (Added 2026-10-27, check audit). True on a
        yes, so the find runs again in this run (paid). Enter, another
        answer and the end of input give False. The question comes at most
        once for each agent in a run (state.retried). Owner, 2026-10-26:
        "Stop being so anal", and the audit fix: "Ask the retry question at
        once after the failed find (Enter skips)"."""
        import run_start  # noqa: PLC0415 - it imports no module of the run

        # A find that this run already ran again by the yes at the start
        # (state.retry) asks nothing more: its cards come, and the next run
        # runs it again, as the owner chose for the retry at the start.
        if section in state.retried or section in state.retry:
            return False
        state.retried.add(section)
        live.close()
        saved = isinstance(error, (questionnaire_extract.SavedFindError,
                                   questionnaire_extract.SavedExtractError))
        reason = (questionnaire_extract.failure_reason(error)
                  if error is not None and not saved else None)
        screen.blank()
        flag_line(screen, (FIND_AGAIN_SAVED if saved else FIND_AGAIN_LEAD)
                  .format(agent=section))
        if reason:
            for piece in textwrap.wrap(f"Reason: {reason}.", plan_page.LINE_LIMIT - 6):
                screen.dim(piece, 4)
        failed = types.SimpleNamespace(code=section, read=bool(extract_agent))
        screen.line(screen.c("y", run_start.retry_cost([failed])))
        answer = screen.ask(FIND_AGAIN_PROMPT.format(agent=section),
                            color=plan_page.theme.QUESTION_COLOR)
        if answer is None:
            screen.end_prompt_line()
            screen.asking = False
        if answer is not None and ui.is_yes(answer):
            return True
        # find_failed then gives its flag line with no second reason line.
        held["find_again_asked"] = True
        return False

    def found_or_failed(names: list[str]) -> Mapping[str, Any] | None:
        """The find, or None after the unresolved cards of a failed find.

        A saved find or a saved extract that does not validate stops the
        run, so a second paid step never runs without the person knowing.

        CHANGED (2026-10-01, B4a item 2): a gateway error stops the run in
        place of the D5 unresolved cards. The approved default: "a gateway
        error in a find stops the run, in place of the D5 unresolved
        cards".

        CHANGED (2026-10-22, reuse review fix): when every name has
        assessed sources, no Find runs. The result is the saved find with
        the assessed sources (saved_find_of), after the export question.
        Before, a declined retry of a failed find still started the paid
        Find of the other variables. A failed Find gives the find_failed
        card only to the names with no assessed source, and
        held["find_failed_names"] holds them until the next call, so the
        caller leaves them out. They get no no_source entry: their
        find_failed card stays, and the next run asks the retry question.
        Before, they got a second card that said that the find found no
        column."""
        assessed = reuse_inputs()
        known = set(assessed.get("shortlist") or {})
        held["find_failed_names"] = set()
        if names and known.issuperset(names):
            live.label = section
            ask_exports()
            found = saved_find_of()
            return found if found is not None else reuse_cards.merge_find(None, assessed)
        unknown = [name for name in names if name not in known]
        # CHANGED (2026-10-27, check audit): a saved find or extract that
        # does not pass the check moves into the archive with one flag line
        # (set_aside), and a find that fails asks the retry question at once
        # (find_again). A yes runs the find again (paid) in this run. Enter,
        # another answer and the end of input give the find_failed cards, as
        # before. Before, a bad saved file stopped the whole run, and a
        # failed find waited for the start of the next run. Owner,
        # 2026-10-26: "Stop being so anal". The retry question comes at most
        # once for each agent in a run, so a find that fails again gives its
        # cards.
        error: BaseException | None = None
        for _round in range(2):
            try:
                return the_find()
            except (questionnaire_extract.SavedFindError,
                    questionnaire_extract.SavedExtractError) as bad:
                state.paid_step = None
                error = bad
                set_aside(bad)
            except Exception as failed:  # noqa: BLE001 - D5: unresolved cards, then go on
                if section_session.gateway_fault(failed) is not None:
                    raise
                state.paid_step = None
                error = failed
            if not unknown or not find_again(error):
                break
            # A failed read keeps its error for the next call (route_read),
            # so the yes clears it.
            held.pop("find", None)
            held.pop("read_error", None)
        # CHANGED (2026-11-12, reference payload): a variable of the failed
        # Find whose reference block has a column in assembled.dta gets that
        # column as its entry and stays in the Fill (reference_fallback).
        # Only the others get the find_failed card. With no reference,
        # ``rescued`` is empty and the cards are the cards of before.
        rescued = dict(reference_fallback(
            {"questions": [], "shortlist": {}}, unknown)["shortlist"])
        lost = [name for name in unknown if name not in rescued]
        held["find_failed_names"] = set(lost)
        if lost:
            find_failed(lost, error,
                        quiet=bool(held.pop("find_again_asked", False)))
        elif unknown:
            held.pop("find_again_asked", None)
            live.close()
            screen.mark("flag", FIND_FAILED_REFERENCE.format(
                agent=section, name=reference["reference_survey"]), whole=True)
        if rescued or known.intersection(names):
            found = dict(reuse_cards.merge_find(None, assessed))
            found["shortlist"] = {**dict(found.get("shortlist") or {}), **rescued}
            return found
        return None

    def open_without_proposal(variable: str) -> bool:
        _found, state_record = state_of(variable)
        return state_record is None or state_record.next_action == "proposal"

    def failed_fill_card(variable: str, failure: Mapping[str, Any]) -> None:
        """The card of a failed fill from its receipt.

        CHANGED (2026-10-01, B4a item 5): a receipt with a stop (a rerun
        after a stop between the receipt and the card) gives the card
        fill_stopped, "not looked at" or "not finished". Another failed
        receipt gives fill_failed, as before."""
        # CHANGED (2026-10-06, Escape stops one variable): a receipt of a
        # variable that the person stopped gives its card, which a rerun
        # treats as a skipped card.
        if failure.get("stopped_by") == section_session.STOPPED_BY_PERSON:
            person_card(variable, fresh_card=False)
            return
        stop = failure.get("stop")
        if isinstance(stop, str) and stop in section_session.FILL_STOPS:
            # CHANGED (2026-10-08, JOB fill of 20): the text names the fill
            # limit of the agent.
            stopped_card(variable, section_session.fill_stop_logic(
                stop, bool(failure.get("looked_at")),
                session_limits.fill_requests(section)))
            return
        unresolved(variable, "fill_failed", failure.get("reason"))

    def person_card(variable: str, *, fresh_card: bool) -> None:
        """The unresolved card of a variable that the person stopped with
        Escape during the fill (origin person_stopped). A card of a stop of
        this run shows once (``fresh_card``); a rerun treats the card with
        no decision as a skipped card. Added (2026-10-06, Escape stops one
        variable)."""
        attempt = unresolved(variable, PERSON_STOPPED, PERSON_STOP_ISSUE)
        if fresh_card:
            fresh.add(attempt.name)

    def stopped_by_person(variable: str) -> bool:
        """True when the failure receipt of the current attempt says that
        the person stopped the variable (Added 2026-10-06)."""
        attempt = state_of(variable)[0]
        failure = _failure_record(attempt) if attempt is not None else None
        return isinstance(failure, Mapping) \
            and failure.get("stopped_by") == section_session.STOPPED_BY_PERSON

    def stop_question(names: list[str], stop: Callable[[str], bool]) -> None:
        """Escape during the fill, in the main thread (ask_stop). The live
        line holds while the person answers, and the fill goes on. A
        Ctrl-C at the question goes up and stops the run. Added
        (2026-10-06, Escape stops one variable)."""
        live.hold()
        name = ask_stop(screen, names)
        if name is None:
            screen.dim(STOP_NONE)
        elif not stop(name):
            screen.mark("flag", STOP_TOO_LATE.format(variable=name), whole=True)
        else:
            screen.mark("flag", (STOPPED_GO_ON if len(names) > 1
                                 else STOPPED_LAST).format(variable=name),
                        whole=True)
        live.release()

    def stopped_card(variable: str, logic: str) -> None:
        """B4a item 5: the unresolved card of a variable that a stopped fill
        left open. The LOGIC line is the logic text, and the limitation is
        the same text as a sentence."""
        unresolved(variable, "fill_stopped", f"{logic[:1].upper()}{logic[1:]}.",
                   logic=logic)

    def the_fill(names: list[str], note: str | None = None,
                 given: Mapping[str, Any] | None = None, step: str = "fill"
                 ) -> tuple[dict[str, str], str | None, dict[str, str]]:
        """Run one fill; return the variables with no proposal and why.

        CHANGED (2026-10-21, tier 1 in one run): ``step`` is the name of
        the fill on the live line, for example "fill 1 of 2" for the first
        of the two tier 1 fills.

        CHANGED (2026-10-01, B4a item 5): it also returns the stop of the
        fill (a key of section_session.FILL_STOPS, or None) and the
        variables that the stop left open, with their LOGIC text.

        CHANGED (2026-10-03, hotfix): ``given`` is the find of an [s] fill
        with a note (saved_find_of, or the card find). With None, the fill
        uses the_find as before.

        CHANGED (2026-10-04, find variables): fill_and_mark passes
        ``given`` for every fill, after covering, so each variable of the
        batch has an entry."""
        found = the_find() if given is None else given
        # CHANGED (2026-11-12, reference payload): the payload entries of the
        # variables of this fill go with the find, and the fill session puts
        # them into its evidence. With no reference, the find is the same
        # object.
        if reference is not None:
            found = reference_payload.with_payload(
                found, reference, names, versions=reference_versions(),
                fallback=held.get("reference_fallback", ()))
        # CHANGED (2026-11-12, section 10): the card of the primary
        # counterpart of each second-job variable of this fill, as it is now
        # in this run (approved or a draft). A batch with no second-job
        # variable keeps the same find. A primary card with no proposal gives
        # one line, and its variable has the normal fill.
        found, none_lines = reference_payload.with_primary(
            found, run_common._harmonization_root(survey), names)
        if none_lines:
            live.close()
            for line in none_lines:
                screen.dim(line)
        # CHANGED (2026-10-06, Escape stops one variable): the key source of
        # the fill and its help line, when the fill takes them and stdin is
        # a terminal.
        options: dict[str, Any] = {}
        if section == "TIER1" and fill is section_session.run_section_fill:
            options["batch_proposals"] = saved_batch_proposals()
        # CHANGED (2026-11-14, sections in parallel): Escape is off when
        # agents run at the same time (state.gates).
        keys = (KEYS() if _takes_stop(fill) and getattr(state, "gates", None) is None
                else None)
        if keys is not None:
            options.update(keys=keys, stop_question=stop_question)
            screen.dim(STOP_HELP)
        live.label = section
        live.step(step, child_screen.WAITING)
        before = {name: state_of(name)[0] for name in names}
        if extract_agent:
            universe = labor_universe()
            if universe is not None:
                options["labor_universe"] = universe
            # CHANGED (2026-10-05, option B): the LS fill fills lstatus,
            # whose columns the find from the extract does not shortlist,
            # so its evidence holds the column index, as the opening of the
            # lstatus session held it.
            options["column_index"] = True
        # CHANGED (2026-10-01, B4a item 2): the paid step of a gateway stop.
        state.paid_step = (section, "fill")
        try:
            result = fill(survey, payload, section=section, variables=names,
                          find=found, runner_factory=runner_factory,
                          column_loader=held["columns"], review_feedback=note,
                          status=tell, **options)
            state.paid_step = None
            stop = getattr(result, "stop", None)
            stopped = dict(getattr(result, "stopped", None) or {})
            if stop not in section_session.FILL_STOPS:
                stop, stopped = None, {}
            return dict(result.failed), stop, stopped
        except section_session.SectionSessionError as error:
            state.paid_step = None
            if any(state_of(name)[0] == before[name] for name in names):
                # The fill stopped before its attempts existed, so another
                # fill would stop in the same way.
                raise
            # Each variable of the batch has its failure.json. An accepted
            # proposal stays; the others get an unresolved card.
            return ({name: str(error) for name in names
                     if open_without_proposal(name)}, None, {})

    def fill_and_mark(names: list[str], note: str | None = None,
                      given: Mapping[str, Any] | None = None,
                      step: str = "fill") -> None:
        if given is None:
            found = found_or_failed(names)
            if found is None:
                return
            # CHANGED (2026-10-22, reuse review fix): a name whose card the
            # failed Find just marked leaves the fill.
            names = [name for name in names
                     if name not in held.get("find_failed_names", set())]
            if not names:
                return
            # CHANGED (2026-10-04, find variables): every fill gets an entry
            # for each of its variables (covering), also a fill that the
            # card loop starts. Before, every variable was in the find.
            # CHANGED (2026-11-12, reference payload): a no_source entry
            # gets the columns of the reference block (reference_fallback).
            given = reference_fallback(covering(found, names), names)
        failed, stop, stopped = the_fill(names, note, given, step)
        for variable in names:
            remember_reuse(variable, state_of(variable)[0])
        # CHANGED (2026-10-06, Escape stops one variable): the variables that
        # the person stopped, from their receipts.
        by_person = [name for name in failed
                     if name not in stopped and stopped_by_person(name)]
        for name, reason in failed.items():
            # CHANGED (2026-10-01, B4a item 5): a variable that the stop left
            # open gets the card fill_stopped ("not looked at" or "not
            # finished"). Another failed variable gets fill_failed as before.
            if name in stopped:
                stopped_card(name, stopped[name])
            elif name in by_person:
                person_card(name, fresh_card=True)
            else:
                unresolved(name, "fill_failed", reason)
        # CHANGED (2026-10-01, B4a item 5): with a stop, the end line of the
        # fill is a flag that says which limit stopped it.
        # CHANGED (2026-10-08, JOB fill of 20): the text names the fill
        # limit of the agent, 20 for JOB.
        limit = (section_session.fill_stop_text(
            stop, session_limits.fill_requests(section))
                 if stop is not None else None)
        # CHANGED (2026-10-06, Escape stops one variable): the line counts
        # the variables that the person stopped, when there are any.
        mine = f", {len(by_person)} stopped by you" if by_person else ""
        if note is None and limit is not None:
            screen.mark("flag", f"{section} proposals received: "
                        f"{len(names) - len(failed)} of {len(names)}{mine}. "
                        f"{limit[:1].upper()}{limit[1:]}.", whole=True)
        elif note is None:
            screen.mark("done", f"{section} proposals received: "
                        f"{len(names) - len(failed)} of {len(names)}{mine}",
                        whole=True)
        elif limit is not None:
            screen.mark("flag", f"No revised {names[0]} proposal: {limit}.",
                        whole=True)
        elif by_person:
            screen.mark("flag", NO_REVISED_STOPPED.format(variable=names[0]),
                        whole=True)
        elif not failed:
            screen.mark("done", f"Revised {names[0]} proposal received", whole=True)

    def look_after(names: list[str], found: Mapping[str, Any],
                   noted: list[str]) -> None:
        """The user lens and the second look of one fill (Added 2026-10-28,
        second look). Owner, 2026-10-28: "Yes, good Lets try to do
        everything" and "Ok so all defaults".

        It runs right after the draft step of the fill, before the next
        fill or agent, so a corrected result reaches the later agents. The
        second look takes the fill options of the agent: the drafts of fill
        1 for tier 1, and the labor universe and the column index for LS. A
        variable that the second look changed gets its draft again, with
        no request. The run stops the lens and the second looks after 3
        sessions in a row with no answer, and at once on a gateway error
        (second_look.after_fill); the fills and the cards go on. A resumed
        run reaches this step only after a fill of that run, and
        --plan-only never reaches it."""
        looks = getattr(state, "looks", None)
        if looks is None:
            looks = state.looks = second_look.RunLooks()
        if looks.stopped is not None or not second_look.offered(runner_factory):
            return
        options: dict[str, Any] = {}
        try:
            if section == "TIER1":
                options["batch_proposals"] = saved_batch_proposals()
            if extract_agent:
                universe = labor_universe()
                if universe is not None:
                    options["labor_universe"] = universe
                options["column_index"] = True
        except Exception as error:  # noqa: BLE001 - the fills and the cards go on
            screen.dim(second_look.LOOK_FAULT.format(agent=section,
                                                     error=type(error).__name__))
            looks.answered(False)
            return
        live.label = section
        changed = second_look.after_fill(
            survey, payload, section=section, names=names, variables=variables,
            find=found, drafts=state.drafts, looks=looks, runner_factory=runner_factory,
            column_loader=held["columns"], status=tell, screen=screen,
            step=lambda name: live.step(name, child_screen.WAITING), **options)
        if changed:
            draft_step(survey, payload, section, state=state, variables=variables,
                       names=[], noted=noted, column_loader=held["columns"],
                       screen=screen)

    def saved_extract_of() -> Mapping[str, Any] | None:
        """The questionnaire extract of the LS payload with no model request
        (Added 2026-10-04, lstatus fix A2): the held extract, else the saved
        extract, else None. A saved extract that does not validate stops the
        run (SavedExtractError), as in saved_find_of. A held None means that
        the survey has no document (read_or_load).

        CHANGED (2026-10-05, option B): the extract of the payload of the
        agent (LS). It was the extract of the LAB payload."""
        if "extract" in held:
            return held["extract"]
        shared, task = questionnaire_extract._payload_records(payload)
        extract = questionnaire_extract.saved_extract(survey, payload, shared, task)
        if extract is not None:
            held["extract"] = extract
            held.pop("read_error", None)
        return extract

    # CHANGED (2026-10-05, option B): extract_for_route, route_needs_session,
    # read_failed_before, route_pre_read and route_find are gone. They gave
    # the lstatus session its extract and its read in the pre-pass, and the
    # lstatus card its conversation find. lstatus is filled in the LS fill
    # now, so the read runs in the find of the agent (the_find) before the
    # fill, and the conversation of every LS card takes the find of the
    # agent (saved_find_of).

    def with_card_columns(found: Mapping[str, Any], variable: str,
                          card: Path) -> Mapping[str, Any]:
        """``found`` where the entry of an LS variable with no column holds
        the source columns of the proposal of its card (card_conversation.
        card_find).

        Added (2026-10-05, option B). The LS find from the extract
        shortlists no column. The conversation of the lstatus card then
        still shows the profiles of the columns that its routes read, as
        the conversation of the lstatus fix did (card_conversation.
        extract_find). Another agent, an entry with columns and an entry
        with no_source do not change."""
        shortlist = found.get("shortlist") if isinstance(found, Mapping) else None
        entry = shortlist.get(variable) if isinstance(shortlist, Mapping) else None
        if not extract_agent or not isinstance(entry, Mapping) \
                or entry.get("no_source") or entry.get("columns"):
            return found
        shared = _verified_records(payload, section)[0]
        columns = card_conversation.card_find(
            variable, proposal_of(model_attempt_of(card)), shared
        )["shortlist"][variable]["columns"]
        if not columns:
            return found
        result = dict(found)
        result["shortlist"] = dict(shortlist)
        result["shortlist"][variable] = {**dict(entry), "columns": list(columns)}
        return result

    def code_rule(variable: str) -> bool:
        """True when code makes the card of ``variable``: isic_version,
        isco_version, hsize, and industrycat10 and occup when the detailed
        variable is approved (Added 2026-10-20, the waiting cards). While
        such a card waits for a parent, [s] asks no agent.

        CHANGED (2026-11-12, the talk on a derived card): the words "so [s]
        asks no agent" held for every card of these variables. Now they
        hold only for a card that waits (conversation_for)."""
        if variable in schema_catalog.CODE_DERIVED \
                or variable in schema_catalog.CODE_COUNTED:
            return True
        detail = schema_catalog.CODE_INPUTS.get(variable)
        return detail is not None and detail in store

    def waited_names(variable: str, attempt: Path | None) -> list[str]:
        """The parents of a "waits for" card that have no approved result
        now: the names in its task.json (waits_for) and the parents of its
        model proposal (Added 2026-10-20, the waiting cards)."""
        names: list[str] = []
        text = proposal_review._task_record(attempt).get(WAITS_FOR) \
            if attempt is not None else None
        if isinstance(text, str):
            names = [name for name in re.split(r", | and ", text.strip()) if name]
        names += store.missing(variable, proposal_of(model_attempt_of(attempt)))
        return [name for name in dict.fromkeys(names) if name not in store]

    def spawn_billable(variable: str, attempt: Path,
                       converse: Callable[[Path], bool] | None) -> bool:
        """True when [s] on the card can make a model call, so its key says
        "(billable)". One rule for every card (Added 2026-10-20, the
        waiting cards; owner, issue 4 option B: "Yes do this").

        A talk can make a call. With no
        talk, [s] asks for a note, and the card loop then makes a call only
        for a fill: a card that code rules decide runs code again, and a
        card whose parent has no approval gets the "waits for" card again,
        both with no call.

        CHANGED (2026-11-14, [s] on every card): waits_converse and its
        callback with no call are gone, so every talk is billable."""
        if converse is not None:
            return True
        if code_rule(variable):
            return False
        return not store.missing(variable, proposal_of(model_attempt_of(attempt)))

    def conversation_for(variable: str, attempt: Path
                         ) -> Callable[[Path], bool] | None:
        """The [s] callback of a card: the card conversation, or None when
        [s] keeps the note (B4b item 13, decision B4b-D8).

        [s] keeps the note on a card whose origin is not in _TALK_FROM
        (every "waits for" card and every card from code), on a card whose
        variable has a parent with no approval (CHECKER K2: the parents of
        the model proposal, operation inputs included), on isic_version and
        isco_version, and on industrycat10 and occup when the detailed
        variable is approved, because code rules decide those cards. The
        broad fallback card (no approved detailed code) opens a
        conversation.

        CHANGED (2026-10-04, lstatus fix A1): the lstatus card opens the
        conversation too. Before, [s] on it asked "What should the agent
        change?", and each note bought a new paid session that saw neither
        the card nor the earlier proposal. Owner, 2026-10-04: "the spawn
        agent still ask what should the agent change, you need to do a deep
        review of lstatus somethings wrong there".

        CHANGED (2026-10-05, option B): the conversation of an lstatus card
        gets the LS payload, the find of the agent (with the source columns
        of the card, with_card_columns), the printed labor universe and the
        column index, as every LS card does. It never reads.

        CHANGED (2026-10-20, the waiting cards): every "waits for" card of a
        variable that an agent fills opens the talk. While a parent has no
        approved result, the talk gets the wait (card_conversation.
        waits_facts): it answers questions, explains the wait and the route
        to the parent card, and a change request gets one plain line and
        no change. When every parent is approved now, it is the normal
        talk, so a change gives the card its proposal. A "waits for" card
        of a variable that code makes gets waits_converse while it waits.
        Before, [s] kept the note on every "waits for" card, and only the
        lstatus card got one line (waits_converse). Owner, 2026-10-20,
        issue 4 option A: "Yes do this".

        CHANGED (2026-11-12, the talk on a derived card): [s] opens the talk
        on the card of industrycat10 and of occup that code derived from
        the approved detailed variable, as on every other card that code
        computed. Before, [s] kept the note there, and the note ran the same
        code again. A change that the runtime accepts stays (talk_stays).
        Owner, 2026-11-12: "There ahould be spawn agent option for
        industrycat10 and occup"."""
        origin = _origin(attempt)
        waiting = waited_names(variable, attempt) if origin == WAITS_FOR else []
        # CHANGED (2026-10-04, build D2a): hsize too, because code counts it.
        # CHANGED (2026-10-20, the derivation fallback): the card of the
        # derivation fallback talks, also when the detailed variable is
        # approved.
        # CHANGED (2026-10-27, the card agent marks): a card that code
        # computed opens the talk (below), also a version and the count of
        # hsize. A card that waits keeps the line of waits_converse.
        # CHANGED (2026-11-12, the talk on a derived card): the derived card
        # of industrycat10 and of occup opens the talk too. It kept no talk,
        # because derive_step built the variable again on the next pass. Now
        # a change of the talk stays (talk_stays). The "waits for" card of
        # these two variables keeps its behavior: the line while it waits,
        # and the note when the parent is approved now, so code derives the
        # variable with no model call.
        # CHANGED (2026-11-14, [s] on every card): a card of code that waits
        # opens the talk with the wait, as a waiting card of an agent
        # variable does. Only a "waits for" card of industrycat10 or occup
        # whose parents have an approval now keeps the note. The card loop
        # derives such a card before it shows (card_loop).
        if code_rule(variable) and not fallback_card(attempt) \
                and not waiting and origin == WAITS_FOR \
                and variable in schema_catalog.CODE_INPUTS:
            return None
        # CHANGED (2026-10-05, the minimum ages from the data): the card of a
        # minimum age that code took from the data opens the conversation,
        # so the person can give a documented age. A documented age wins.
        # CHANGED (2026-10-27, the card agent marks): every card that code
        # computed (code_built) opens the talk, so the value or the rule of
        # the person wins over the result of code. Before, [s] said "Code
        # computed this result, so no agent can be spawned."
        if origin not in _TALK_FROM and origin != WAITS_FOR \
                and origin != code_built.CODE_BUILT and not from_data(attempt):
            return None
        # CHANGED (2026-10-27, the card agent marks): a card whose model
        # proposal has a parent with no approval opens the talk with the
        # wait (card_conversation.waits_facts). A change that removes the
        # parent runs, and the dependency check decides. Before, [s] kept
        # the note on such a card.
        # CHANGED (2026-11-14, [s] on every card): a card with no model
        # proposal (for example a failed find) whose variable needs a parent
        # with no approval opens the talk with the wait too. Before, it kept
        # the note.
        if origin != WAITS_FOR:
            waiting = list(store.missing(variable,
                                         proposal_of(model_attempt_of(attempt))))
        wait: dict[str, Any] = {}
        if waiting:
            wait["waits_for"] = card_conversation.waits_facts(
                waiting, {name: plan_page.front_door("<survey folder>", "--section",
                                                     code)
                          for name in waiting if (code := _agent_code_of(name))})

        def converse(card: Path) -> bool:
            # CHANGED (2026-10-03, hotfix): [s] never starts a find or a
            # questionnaire read. Owner, 2026-10-03: "when i spawned an
            # agent, it just started readin g the questionnaire files and
            # started doing the find again? Thats wrong". It uses the held
            # find, else the saved find or extract (free). With none, the
            # conversation opens with the card facts and the columns only.
            # Before, a missing find ran the find again (for LS, the read).
            # The talk question must not wait under a live line that still
            # ticks (the old [s] left "checking the find result" running
            # over the question).
            live.close()
            options: dict[str, Any] = {}
            found = saved_find_of()
            if found is None:
                screen.dim(NO_SAVED_FIND.format(agent=section))
            else:
                # CHANGED (2026-10-04, find variables): a find that does
                # not cover the variable gives it the entry of its card.
                found = with_card_columns(covering(found, [variable]),
                                          variable, card)
            universe = labor_universe()
            if universe is not None:
                options["labor_universe"] = universe
            if extract_agent:
                # CHANGED (2026-10-05, option B): the column index, as in
                # the LS fill.
                options["column_index"] = True

            def before_turn() -> None:
                live.label = f"{section} {variable}"
                live.step("talk", child_screen.WAITING)

            # CHANGED (2026-10-02, write_readme): the conversation offers
            # the gated note tool when the survey has its readiness
            # metadata folder. The live line stops for the panel and the
            # typed yes, and starts again after the answer.
            readme = card_conversation.readme_tool(
                survey, screen, pause=live.close, resume=before_turn)
            if readme is not None:
                options["readme"] = readme
            # CHANGED (2026-10-07, calculation tool): the typed yes of a
            # calculation with a calculation flag, with the same pause of
            # the live line.
            options["calc_ask"] = card_conversation.calc_asker(
                screen, pause=live.close, resume=before_turn)
            if section_of(variable) == "TIER1" and talk is card_conversation.talk:
                options["batch_proposals"] = saved_batch_proposals()
            # CHANGED (2026-10-20, the waiting cards): the wait of a card
            # whose parent has no approved result.
            options.update(wait)
            # CHANGED (2026-11-02, the general agent): the change that the
            # person asked for in the chat of the general agent. The talk
            # starts on the exact words, once. A talk of a test that takes
            # no first message gets none.
            request = state.card_requests.pop(variable, None)
            if request is not None and _takes(talk, "first_message"):
                options["first_message"] = request.get("first")
                if _takes(talk, "earlier_messages"):
                    options["earlier_messages"] = list(request.get("earlier") or ())
            # Added (2026-11-14, earlier cards): the talk reads the other
            # cards of the run with the read tools of the general agent. A
            # talk of a test that takes no cards gets none. general_tools
            # imports this module, so the import is here.
            if _takes(talk, "cards"):
                import general_tools  # noqa: PLC0415
                # CHANGED (2026-11-14, go back to a card): the talk on the
                # card of the card pass also gets go_to_card.
                options["cards"] = general_tools.TalkCards(
                    state, survey,
                    current=variable if state.go_back_from == variable else None)
            earlier = state.paid_step
            try:
                changed = talk(survey, payload_of(variable), variable=variable,
                               card_attempt=card, section=section_of(variable),
                               find=found, column_loader=loader_of(variable),
                               runner_factory=runner_factory, screen=screen,
                               status=tell, before_turn=before_turn,
                               after_turn=live.close, **options)
                current = state_of(variable)[0]
                if changed and current is not None and current != card \
                        and not reuse_cards.copy_assessment(card, current):
                    live.close()
                    screen.dim(RECORD_NOT_SAVED.format(variable=variable))
                # CHANGED (2026-11-14, go back to a card): True also when the
                # talk queued an earlier card, so the card closes with no
                # decision (the_card gives GO_BACK).
                return changed or state.go_to is not None
            finally:
                # B4a's gateway stop reads the paid step. A failed turn does
                # not stop the run, so no paid step stays open.
                state.paid_step = earlier

        return converse

    def no_talk(variable: str, review: Callable) -> Callable:
        """``review`` after one dim line NO_CARD_AGENT, when the chat of the
        general agent asked for a change on this card and the request is
        still there. The request goes, so the line shows once (Added
        2026-11-02, the general agent)."""
        def call(root: Path, *args: Any, **options: Any):
            if state.card_requests.pop(variable, None) is not None:
                live.close()
                screen.dim(NO_CARD_AGENT.format(variable=variable))
            return review(root, *args, **options)
        return call

    def show_card(variable: str, attempt: Path, state_record: Any,
                  converse: Callable[[Path], bool] | None = None):
        """The free local stages and the card of one attempt.

        CHANGED (2026-10-01, B4b item 13): ``converse`` is the [s] callback
        of the card (conversation_for), or None.

        CHANGED (2026-10-04, build D2b): the card of industrycat_isic or
        occup_isco gets its version (pair_step) after its free local
        stages, so one decision decides both.

        CHANGED (2026-10-20, the waiting cards): the card gets ``billable``
        from spawn_billable, when the review takes it. The local-failure
        card takes the note of [s], so its value comes with no talk.

        CHANGED (2026-11-02, the general agent): a card that the chat of the
        general agent opened for a change (state.card_requests) gets
        ``talk_first`` when its review takes it and gets a talk with a
        model call, so its card agent starts on the words of the person.
        When the card that shows gets no such talk (a card with no talk, a
        review that takes no ``talk_first``), one dim line NO_CARD_AGENT says so,
        the request goes, and the card shows with its keys.

        CHANGED (2026-11-20, the review key): the card of the variable of
        state.review_key gets ``lister``, when its review takes it, so its
        keys end with [r]. Every other card keeps the keys of before."""
        options: dict[str, Any] = {}
        listing = getattr(state, "review_key", None) == variable
        if listing and review_lists:
            options["lister"] = True
        if converse is not None:
            options["converse"] = converse
        if review_billable:
            options["billable"] = spawn_billable(variable, attempt, converse)
        asked = variable in state.card_requests
        talking = converse is not None
        if asked and talking and review_talk_first:
            options["talk_first"] = True
        review = (functools.partial(review_card, **options)
                  if options else review_card)
        # CHANGED (2026-10-27, the card agent marks): the local-failure card
        # gets the talk too, when the review takes it (design section 5.3).
        # [s] then starts the resolve turn with the safe failure text
        # (since 2026-11-12, after an empty Enter in the first chat box).
        # CHANGED (2026-11-14, [s] on every card): a failed attempt of code
        # gets the talk too. Before, it kept the note.
        failure_options: dict[str, Any] = {}
        if listing and failure_lists:
            failure_options["lister"] = True
        if converse is not None and failure_converse:
            failure_options["converse"] = converse
        if failure_billable:
            failure_options["billable"] = spawn_billable(
                variable, attempt, failure_options.get("converse"))
        if asked and talking and "converse" in failure_options and failure_talk_first:
            failure_options["talk_first"] = True
        failure = (functools.partial(review_failure, **failure_options)
                   if failure_options else review_failure)
        if variable in code_built.VERSION_OF and pair_review:
            review = with_pair(variable, review)
        if asked:
            if "talk_first" not in options:
                review = no_talk(variable, review)
            if "talk_first" not in failure_options:
                failure = no_talk(variable, failure)
        action = state_record.next_action
        if action in {"acceptance", "execution", "result", "checker"}:
            return run_common._execute_then_review(
                survey, payload_of(variable), attempt, screen=screen,
                execute_and_persist=check,
                review_attempt=review,
                persist_failed_attempt=persist_failed_attempt,
                review_failed_attempt=failure,
            )
        if action == "review" or (action == "complete"
                                  and state_record.failure_stage is None):
            return review(attempt, screen=screen)
        if action in {"failure_review", "complete"}:
            return failure(attempt, screen=screen)
        raise SectionRunError(f"The {variable} attempt has an unknown state.")

    def the_card(variable: str) -> str:
        """The card loop of one variable: "done" after a decision, or
        "paused".

        CHANGED (2026-10-05, option B): lstatus has its card here, as every
        variable has. Two steps of the route step of before stay for
        lstatus. Decision D1: a saved lstatus result with the labor-age rule
        pending (a routing-only approval, or a result with no decision) gets
        a free copy (_copied_attempt) when age and minlaborage are approved,
        so that its approval can be complete. And [s] on its card that waits
        for a parent says why no agent runs (waits_converse, F8).

        CHANGED (2026-11-20, the review key): CARD_LIST after [r] on the
        card. The card saved nothing."""
        copied: set[str] = set()
        while True:
            attempt, state_record = state_of(variable)
            state.attempt = attempt
            kind = decided(state_record)
            if kind == "approve":
                # CHANGED (2026-11-12, the talk on a derived card): an
                # approved result of the talk on a derived card goes to
                # adopt again when the detailed variable got a new approved
                # result in this pass, after the replay of the approvals.
                if variable in store and not talk_outdated(variable, attempt):
                    return "done"
                outcome = adopt(variable, attempt)
                if outcome in {approved_columns.CHANGED, approved_columns.WAITS}:
                    continue
                if variable == LSTATUS \
                        and outcome == approved_columns.PENDING \
                        and not store.missing(variable) \
                        and _origin(attempt) != "labor_age_rule" \
                        and attempt.name not in copied \
                        and _labor_age_pending(attempt):
                    # A routing-only approval: the copy runs with the rule.
                    copied.add(attempt.name)
                    _copied_attempt(survey, payload, attempt, section=section)
                    continue
                return "done"
            # CHANGED (2026-10-09, the lstatus group): a skipped result of an
            # lstatus group variable that failed only on one of the three
            # universe checks gets the free copy with the group rule, so its
            # card shows again and can be approved. Another skip stays a
            # skip.
            if kind == "skip" and attempt is not None \
                    and state_record.decision == "skip" \
                    and attempt.name not in copied \
                    and group_copy(attempt) and _failed_on_group_checks(attempt):
                copied.add(attempt.name)
                _copied_attempt(survey, payload_of(variable), attempt,
                                section=section_of(variable), variable=variable,
                                origin=GROUP_RULE_COPY)
                continue
            if kind == "skip":
                return "done"
            # CHANGED (2026-10-26, set to missing): the all-missing column of
            # a card set to missing goes in the store, as an approved column
            # does, so a later card that reads the variable runs with it.
            if kind == "missing":
                if variable not in store:
                    adopt_missing(store, attempt)
                return "done"
            # S7 (B2): a version with no attempt gets its code attempt, or
            # the card that waits for its partner.
            if variable in schema_catalog.CODE_DERIVED and attempt is None:
                version_step(variable)
                continue
            # CHANGED (2026-10-04, build D2b): a version attempt of the pair
            # card that the pair decision did not decide. A partner with no
            # approval gives "waits for <partner>", and a version of another
            # partner attempt is built again from the approved partner, with
            # its own card. A version whose result could not be approved
            # shows its own card.
            if variable in schema_catalog.CODE_DERIVED and attempt is not None \
                    and _origin(attempt) == code_built.CODE_BUILT:
                paired = proposal_review._task_record(attempt).get("paired_with")
                if isinstance(paired, str) and paired:
                    partner = schema_catalog.VERSION_PARTNERS[variable]
                    if partner not in store:
                        waits(variable, [partner], attempt)
                        continue
                    current = state_of(partner)[0]
                    if current is None or current.name != paired:
                        version_step(variable, attempt)
                        continue
            # CHANGED (2026-10-04, build D2a): hsize with no attempt gets its
            # code attempt (the count of the approved hhid), or the card that
            # waits for hhid.
            if variable in schema_catalog.CODE_COUNTED and attempt is None:
                count_step(variable)
                continue
            if attempt is None or state_record is None:
                raise SectionRunError(f"The {variable} attempt is missing.")
            # CHANGED (2026-10-05, the minimum ages from the data): a
            # minlaborage or ed_mod_age proposal whose documents state no
            # minimum age gets its value from the data (minimum_step).
            if minimum_step(variable, attempt, state_record):
                continue
            # S7 (B2): industrycat10 and occup by code when the detailed
            # variable and its version are approved. Else the model's broad
            # map is the card (the broad fallback).
            # CHANGED (2026-11-12, the talk on a derived card): a result of
            # the talk on the derived card stays (talk_stays), so the change
            # of the person wins over the result of code. Before, code built
            # the variable again here.
            if variable in schema_catalog.CODE_INPUTS and derive_source(attempt) \
                    and not talk_stays(variable, attempt) \
                    and derive_step(variable, attempt):
                continue
            # CHANGED (2026-11-14, [s] on every card): a "waits for" card of
            # industrycat10 or occup whose parents have an approval now gets
            # its result from code before it shows. Before, [s] asked for a
            # note, and the note ran the same code.
            if variable in schema_catalog.CODE_INPUTS \
                    and _origin(attempt) == WAITS_FOR \
                    and not waited_names(variable, attempt) \
                    and derive_step(variable, attempt):
                continue
            # CHANGED (2026-10-26, cards at the end): in the whole run, a
            # card of the fill pass with no proposal (no source, a failed
            # find or fill, a stop) waits for a parent of an earlier agent
            # that has no approval now. Before the cards came at the end,
            # the pre-pass of the agent gave this card and ran no find and
            # no fill for the variable, so the card is the same as before.
            # A parent of this agent counts when its own card waits, as in
            # that pre-pass, where the wait goes down the chain.
            if phase == CARDS and _origin(attempt) in _NO_PROPOSAL \
                    and state_record.decision is None:
                missing = [name for name in store.missing(variable)
                           if name not in variables
                           or _origin(state_of(name)[0]) == WAITS_FOR]
                if any(name not in variables for name in missing):
                    waits(variable, missing, attempt)
                    continue
            # D3: a parent that is decided and not approved. A model
            # proposal (or a copy) then gets the card from code, and the
            # model attempt stays. A card from code is unresolved already;
            # its [s] meets the same check below.
            if _origin(attempt) in _PARENT_CHECKED:
                missing = store.missing(variable, proposal_of(attempt))
                if missing:
                    waits(variable, missing, attempt)
                    continue
            action = state_record.next_action
            if action == "proposal":
                failure = _failure_record(attempt)
                # CHANGED (2026-10-01, B4a item 2): an interrupted receipt
                # (and a receipt of a gateway error before B4a) repeats the
                # fill; only a failed one gives the card (decision D4).
                if _failed_receipt(failure):
                    failed_fill_card(variable, failure)
                else:
                    fill_and_mark([variable], load_review_feedback(
                        attempt, variable=variable,
                        payload_revision=payload.revision))
                continue
            if action in {"acceptance", "execution"}:
                refused = _cannot_run(attempt, column_formats=formats_of(variable))
                if refused is not None:
                    strategy, sources, logic = refused
                    # CHANGED (2026-10-16, the leftover plan labels): the
                    # fallback is LATER_VERSION. It was "a later build".
                    words, build = schema_catalog.STRATEGY_BUILDS.get(
                        strategy, ("a construction", schema_catalog.LATER_VERSION))
                    reason = (f"{logic[:1].upper()}{logic[1:]}." if logic
                              else f"The proposal needs {words}, which {build} runs.")
                    unresolved(variable, "cannot_run", reason,
                               strategy=strategy, model_attempt=attempt.name,
                               sources=sources, logic=logic)
                    continue
            # CHANGED (2026-10-05, option B): decision D1 for a result with
            # no decision, as in the route step of before: the copy runs
            # with the labor-age rule.
            if variable == LSTATUS \
                    and state_record.next_action == "review" \
                    and state_record.decision is None \
                    and _origin(attempt) != "labor_age_rule" \
                    and attempt.name not in copied \
                    and _labor_age_pending(attempt):
                copied.add(attempt.name)
                _copied_attempt(survey, payload, attempt, section=section)
                continue
            # CHANGED (2026-10-08, the education-age rule): a saved education
            # result with no decision, without the rule, gets the free copy
            # that runs with the rule once age and ed_mod_age are approved.
            # Before, the card showed the saved numbers with everyone in
            # the universe.
            if state_record.next_action == "review" \
                    and state_record.decision is None \
                    and attempt.name not in copied \
                    and education_age_copy(attempt):
                copied.add(attempt.name)
                _copied_attempt(survey, payload_of(variable), attempt,
                                section=section_of(variable), variable=variable,
                                origin=EDUCATION_AGE_COPY)
                continue
            # CHANGED (2026-10-09, the lstatus group): a saved result of an
            # lstatus group variable with no decision, without the group
            # record, gets the free copy that runs with the group rule once
            # lstatus is approved. A result that failed only on one of the
            # three universe checks is then approvable, because those checks
            # are review lines now. No model call runs.
            if state_record.next_action == "review" \
                    and state_record.decision is None \
                    and attempt.name not in copied \
                    and group_copy(attempt):
                copied.add(attempt.name)
                _copied_attempt(survey, payload_of(variable), attempt,
                                section=section_of(variable), variable=variable,
                                origin=GROUP_RULE_COPY)
                continue
            # CHANGED (2026-10-27, from the comparison to the run): a reused
            # card that passes every check of reuse_cards.code_reason gets
            # its approval from code in the card pass of the whole run, and
            # no card shows. Code checks the result first (free).
            if code_approves(variable, attempt, state_record) is not None:
                continue
            # CHANGED (2026-10-01, B4b item 13): [s] on a model card opens the
            # card conversation. A revised proposal ("revised") is the new
            # current attempt, so the loop shows its card.
            converse = conversation_for(variable, attempt)
            # CHANGED (2026-10-20, the waiting cards): the lstatus card that
            # waits for a parent opens the talk, as every "waits for" card
            # of a variable that an agent fills (conversation_for). The
            # branch that gave it the line of waits_converse is gone.
            decision = show_card(variable, attempt, state_record, converse)
            # Added (2026-11-20, the review key): [r] saved nothing. The
            # caller shows the list of the cards.
            if decision.decision == CARD_LIST:
                return CARD_LIST
            # Added (2026-11-14, go back to a card): the talk queued an
            # earlier card (converse gives True). This card keeps no
            # decision, and the card pass shows it again after that card.
            if decision.decision == "revised" and state.go_to is not None:
                return GO_BACK
            # CHANGED (2026-10-26, set to missing): "missing" is a decision.
            if decision.decision in {"approve", "skip", "revised", "missing"}:
                if decision.decision == "revised" and section == "TIER1":
                    return "reordered"
                continue
            if decision.decision == "none":
                return "paused"
            if decision.decision != "retry" or not decision.instructions:
                raise SectionRunError(
                    f"The {variable} review returned an unknown decision.")
            # C6: the D3 check runs before the [s] fill too. While a parent
            # has no approval, [s] gives the same card with no model call.
            # CHANGED (2026-10-01, B4b item 17, CHECKER K2): the check reads
            # the proposal of the model attempt, so an operation input
            # counts too. [s] on "waits for empstat" then gives the same
            # card with no request, as [s] on "waits for lstatus" does.
            missing = store.missing(variable,
                                    proposal_of(model_attempt_of(attempt)))
            if missing:
                waits(variable, missing, attempt)
                continue
            # S7 (B2): [s] on the card of a version or of a derived variable
            # meets the code rule first, with no model call.
            if variable in schema_catalog.CODE_DERIVED:
                version_step(variable, attempt)
                continue
            # CHANGED (2026-10-04, build D2a): [s] on the hsize card counts
            # again, with no model call.
            if variable in schema_catalog.CODE_COUNTED:
                count_step(variable, attempt)
                continue
            if variable in schema_catalog.CODE_INPUTS and derive_step(variable, attempt):
                continue
            # [s] with a note (a card that keeps the note, or a retry.json of
            # an earlier build): one small fill for this variable with the
            # note. CHANGED (2026-10-03, hotfix): the fill uses the held or
            # saved find (saved_find_of). With none, it runs no find and no
            # read: the fill gets the find of the card (card_find) and the
            # dim line NO_SAVED_FIND. Before, a missing find ran the find
            # again (for LS, the read). Owner, 2026-10-03: "when i spawned
            # an agent, it just started readin g the questionnaire files
            # and started doing the find again? Thats wrong".
            given = saved_find_of()
            if given is None:
                screen.dim(NO_SAVED_FIND.format(agent=section))
                shared, _tasks, _categorical, _assigned = _verified_records(
                    payload, section)
                given = card_conversation.card_find(
                    variable, proposal_of(model_attempt_of(attempt)), shared)
            else:
                # CHANGED (2026-10-04, find variables): a find that does not
                # cover the variable (for example hhid with no code attempt
                # and a key that is not clear) gives it the entry of its
                # card. Before, every variable was in the find.
                given = covering(given, [variable])
            fill_and_mark([variable], decision.instructions, given)

    def code_approves(variable: str, attempt: Path, state_record: Any) -> str | None:
        """The approval of a reused card by code (Added 2026-10-27, from
        the comparison to the run). Owner, 2026-10-26: the reused variables
        are "approved in the end", with "an option to just inspect".

        Only the card pass of the whole run (phase CARDS) approves by code;
        a --section run and tier 1 show every card. "checked" when code ran
        the free local stages of the card, so the loop reads its state
        again. "approved" when code saved the record of reuse_cards and the
        approval: the card does not show, and the loop adds the column to
        the store before a later card reads it. None shows the card as
        before. A copy that a review or a carry made (REOPENED_FROM,
        CARRIED_FROM) always shows, so a person decides it."""
        if phase != CARDS or state_record is None or state_record.decision is not None \
                or _origin(attempt) != reuse_cards.REUSED:
            return None
        reuse_inputs()
        plan = held.get("reuse_plan")
        copies = (REOPENED_FROM, CARRIED_FROM)
        if plan is None or reuse_cards.code_reason(
                attempt, plan, variable, copies=copies, checked=False) is not None:
            return None
        action = state_record.next_action
        if action in {"acceptance", "execution", "result", "checker"}:
            try:
                check(survey, payload_of(variable), attempt)
            except (proposal_executor.ProposalExecutionError,
                    proposal_runtime.ProposalConstructionError) as error:
                persist_failed_attempt(attempt, stage="execution", error=error)
            return "checked"
        if action != "review" or state_record.failure_stage is not None:
            return None
        refresh_stored(attempt)
        if reuse_cards.code_reason(attempt, plan, variable, copies=copies) is not None:
            return None
        try:
            record = reuse_cards.save_code_approval(attempt, plan, variable)
            proposal_review.save_approval(attempt)
        except (proposal_review.ProposalReviewError, run_common.RunError,
                OSError, ValueError):
            return None
        # CHANGED (2026-10-27, the card agent marks): the card log records the
        # approval as an approval of code (the event code_approval). The
        # rebuild of the log gave it the actor person, which was wrong. A
        # failed write gives one dim line, and the run goes on.
        if not card_log.record_code_approval(survey, attempt, record,
                                             section=section_of(variable)):
            live.close()
            screen.dim(card_log.FAILED_LINE)
        # The line closes with no done line, so the run lists no code
        # approval one by one. The end of the run counts them (code_line).
        live.checked = False
        live.close()
        return "approved"

    def code_unresolved(variable: str, problem: str,
                        attempt: Path | None = None) -> None:
        """An unresolved card from code with the problem as its LOGIC line.
        A model attempt stays in its folder, and task.json names it."""
        model = attempt.name if attempt is not None and _origin(attempt) is None \
            else None
        unresolved(variable, "cannot_run", f"{problem[:1].upper()}{problem[1:]}.",
                   logic=problem, model_attempt=model)

    def version_step(variable: str, attempt: Path | None = None) -> None:
        """S7: the code attempt of isic_version or isco_version from the
        approved codes of its partner (the full-match rule), or the card that
        waits for the partner (B2 plan, section 4.2).

        CHANGED (2026-10-01, B3, R2): a version that a checked document of
        the partner names wins (_documented_version). task.json then holds
        it in ``documented_version``."""
        partner = schema_catalog.VERSION_PARTNERS[variable]
        if partner not in store:
            waits(variable, [partner], attempt)
            return
        detail = proposal_of(state_of(partner)[0])
        if detail is None:
            raise SectionRunError(f"The approved {partner} has no proposal.")
        # CHANGED (2026-10-01, B3, R2): the documented version wins. Owner:
        # "Yes, the documented version wins!"
        # CHANGED (2026-10-04, build D2b): version_choice, version_problem
        # and version_fields hold the rule, so the pair card (pair_step)
        # sets the same version.
        choice = version_choice(partner, detail, store.column(partner) or [])
        proposal = code_built.version_proposal(
            payload, variable, choice, section=section,
            columns=set(payload.available_columns))
        if proposal is None:
            code_unresolved(variable, version_problem(variable, partner, choice))
            return
        fields = version_fields(choice)
        try:
            code_built.write_code_attempt(
                survey, payload, variable, proposal, section=section,
                basis=f"set by code from the codes of the approved {partner}",
                fields=fields or None)
        except (ValueError, run_common.RunError) as error:
            code_unresolved(variable, f"code could not build a valid {variable} "
                            f"proposal ({type(error).__name__})")

    def version_choice(partner: str, detail: Mapping[str, Any],
                       values: Sequence[Any]) -> code_built.VersionChoice:
        """The version of a detailed result: the documented version first,
        then the rule of code_built.version_rule (Added 2026-10-04, build
        D2b, from version_step)."""
        documented, evidence = _documented_version(survey, payload, section, detail)
        return code_built.version_rule(partner, detail, held["columns"](), values,
                                       documented=documented, evidence=evidence)

    def version_problem(variable: str, partner: str,
                        choice: code_built.VersionChoice) -> str:
        """Why code builds no version proposal (Added 2026-10-04, build D2b,
        from version_step)."""
        if choice.version is not None:
            return f"the assembled data holds {variable} and {variable}_src"
        return (f"no version fully matches the {partner} codes, and its proposal "
                "declares none")

    def version_fields(choice: code_built.VersionChoice,
                       **extra: Any) -> dict[str, Any] | None:
        """The task.json fields of a version attempt: the flag, the
        documented version and, for a crosswalk, the target version of the
        table (table_version, the trusted value of metadata_value). Added
        2026-10-04, build D2b."""
        fields: dict[str, Any] = {"flag": choice.flag} if choice.flag else {}
        if choice.documented:
            fields["documented_version"] = choice.documented
        if choice.source == code_built.CROSSWALK_SOURCE and choice.version:
            fields["table_version"] = choice.version
        fields.update(extra)
        return fields or None

    def executed_column(partner: str, root: Path) -> list[Any] | None:
        """The executed column of a partner attempt before its decision:
        the column that this pass executed, else a free replay. None when the
        replay fails. Added 2026-10-04, build D2b."""
        found = store.held(root, partner)
        if found is not None:
            return list(found[0])
        try:
            values, _revision = approved_columns.replay(
                survey, payload, root, store=store, section=section,
                column_loader=held["columns"])
        except (proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalConstructionError,
                run_common.RunError, ValueError, KeyError):
            return None
        return values

    def pair_step(partner: str, root: Path) -> proposal_review.VersionPair | None:
        """The version of the card of ``partner`` (industrycat_isic or
        occup_isco), or None when the card has no version line.

        Added (2026-10-04, build D2b, item 6 of BUILD-PLAN.md section D:
        "The version pairs on one card"). Owner, 2026-10-04: "1 2 6 7 ... I
        think pretty much they are all important". Code sets the version
        from the executed codes of the partner attempt, as version_step does
        after an approval. When code can set it, the version attempt is
        written at once (task.json paired_with: the partner attempt) and
        runs its free local stages, so [c] shows its block and [a] approves
        it with the partner. An attempt of the same partner attempt is used
        again. When code cannot set the version, the pair has no attempt
        and a reason, and the version keeps its own card. A version that
        already has a decision, and an unresolved partner, give None."""
        variable = code_built.VERSION_OF[partner]
        if variable not in variables:
            return None
        found, record = state_of(variable)
        if decided(record) is not None:
            return None
        detail = proposal_of(root)
        if not isinstance(detail, Mapping) or detail.get("status") == "unresolved":
            return None
        values = executed_column(partner, root)
        if values is None:
            return proposal_review.VersionPair(
                variable, None, reason=f"code could not read the {partner} codes again")
        choice = version_choice(partner, detail, values)
        proposal = code_built.version_proposal(
            payload, variable, choice, section=section,
            columns=set(payload.available_columns))
        if proposal is None:
            return proposal_review.VersionPair(
                variable, None, reason=version_problem(variable, partner, choice))
        if found is None or _origin(found) != code_built.CODE_BUILT \
                or proposal_review._task_record(found).get("paired_with") != root.name:
            try:
                found = code_built.write_code_attempt(
                    survey, payload, variable, proposal, section=section,
                    basis=f"set by code from the codes of {partner}, on the "
                          f"{partner} card",
                    fields=version_fields(choice, paired_with=root.name))
            except (ValueError, run_common.RunError) as error:
                return proposal_review.VersionPair(
                    variable, None, reason=f"code could not build a valid {variable} "
                                           f"proposal ({type(error).__name__})")
            record = inspect_attempt(found)
        if record is not None and record.next_action in {
                "acceptance", "execution", "result", "checker"}:
            # The version result pins the result of the partner attempt, as
            # it pins the approved partner after version_step.
            revision = (proposal_review._read_result(root) or {}).get("result_revision")
            pins = {partner: revision} if isinstance(revision, str) else None
            try:
                check(survey, payload, found, pins=pins)
            except (proposal_executor.ProposalExecutionError,
                    proposal_runtime.ProposalConstructionError) as error:
                persist_failed_attempt(found, stage="execution", error=error)
                return proposal_review.VersionPair(
                    variable, None, reason=f"code could not run the {variable} block")
            record = inspect_attempt(found)
        if record is None or record.next_action != "review":
            return proposal_review.VersionPair(
                variable, None, reason=f"the {variable} result is not ready for review")
        construction = (proposal_of(found) or {}).get("construction") or {}
        checker = proposal_review._read_checker(found) or {}
        return proposal_review.VersionPair(
            variable, found, value=construction.get("value"),
            source=code_built.version_source(choice, detail), basis=choice.basis,
            flag=choice.flag, status=checker.get("status"))

    def with_pair(partner: str, review: Callable) -> Callable:
        """The review of the partner card with its version (pair_step), only
        while the partner attempt waits for its review: an attempt with a
        saved decision gets no new version attempt. Added 2026-10-04, build
        D2b."""
        def call(root: Path, *, screen: plan_page.Screen, **options: Any):
            if inspect_attempt(root).next_action == "review":
                pair = pair_step(partner, root)
                if pair is not None:
                    options["pair"] = pair
            return review(root, screen=screen, **options)
        return call

    def count_step(variable: str, attempt: Path | None = None) -> None:
        """The code attempt of hsize: the count of the approved hhid
        (schema_catalog.CODE_COUNTED), or the card that waits for hhid.

        Added (2026-10-04, build D2a). Owner, 2026-10-04: "1 2 6 7" (build
        D, item 2: "hsize: a count per household"). No model call."""
        key = schema_catalog.CODE_COUNTED[variable]
        if key not in store:
            waits(variable, [key], attempt)
            return
        proposal = code_built.count_proposal(
            payload, variable, section=section,
            columns=set(payload.available_columns))
        if proposal is None:
            code_unresolved(variable, f"the assembled data holds {variable} and "
                            f"{variable}_src", attempt)
            return
        try:
            code_built.write_code_attempt(survey, payload, variable, proposal,
                                          section=section,
                                          basis=code_built.COUNT_BASIS)
        except (ValueError, run_common.RunError) as error:
            code_unresolved(variable, f"code could not build a valid {variable} "
                            f"proposal ({type(error).__name__})", attempt)

    def model_attempt_of(attempt: Path | None) -> Path | None:
        """The model attempt behind the current attempt of a broad variable:
        the attempt itself for a model attempt, else the attempt that
        task.json names in model_attempt, at most three links back. A card
        from code (for example "the approved result changed") keeps the
        model's map for the comparison this way."""
        for _link in range(3):
            if attempt is None:
                return None
            if _origin(attempt) is None:
                return attempt
            task = run_common._read_json(attempt / "task.json", "attempt task")
            name = task.get("model_attempt")
            if not isinstance(name, str) or not name or "/" in name or name == "..":
                return None
            attempt = attempt.parent / name
            if not attempt.is_dir():
                return None
        return None

    def from_data(attempt: Path | None) -> bool:
        """True for a code attempt of a minimum age from the data (the
        operation data_minimum). Added (2026-10-05, the minimum ages from
        the data)."""
        if attempt is None or _origin(attempt) != code_built.CODE_BUILT:
            return False
        proposal = proposal_of(attempt)
        construction = proposal.get("construction") \
            if isinstance(proposal, Mapping) else None
        return isinstance(construction, Mapping) \
            and construction.get("operation") == proposal_executor.DATA_MINIMUM

    def minimum_step(variable: str, attempt: Path, state_record: Any) -> bool:
        """The minimum age from the data: a code attempt with the operation
        data_minimum, or the card that says why code cannot take it. It
        returns True when it wrote an attempt.

        Added (2026-10-05, the minimum ages from the data). Owner,
        2026-10-05: "if its not in the quesitonnaire in one go, we just look
        at the minimum value where the education or labor questona are non
        missing", and the choice "Use the data minimum". The step reads a
        model proposal of minlaborage or ed_mod_age with no decision that is
        unresolved with the reason "the questionnaire states no minimum age"
        or "no document states a minimum age". When age is approved and the
        column that the proposal names has an answer, code writes the
        attempt, and its card says "from the data". Else the model card
        stays, and its data minimum line says why (no column named, age not
        approved, the column not in the data, or nobody with an answer). A
        proposal with a documented age is not read: a documented age wins.
        No model call.

        CHANGED (2026-10-07, the later list, item c): the step reads the
        state of the proposal (proposal_review.minimum_age_unstated: the
        proposal is unresolved and holds no value), not the words of its
        limitation. An agent that wrote other words got no value from the
        data. The basis keeps the words when they match, else it says
        NO_STATED_AGE.

        CHANGED (2026-10-08, the data-minimum candidates): a proposal that
        names no column gets the column of the first candidate with an
        answer: for ed_mod_age the school proposal, the find shortlist of
        school, then the find shortlist of ed_mod_age; for minlaborage the
        find shortlist of minlaborage, then the lstatus proposal. The basis
        and task.json (data_minimum_origin) name the place of the column.
        With no candidate with an answer, the model card stays and names the
        candidates. Before, the card stayed with "no column ... is named".
        The no-source card of code (the find named no column for the
        variable, so no fill ran) names no column either, so it gets the
        same step; its card showed the same "no column ... is named" line."""
        if variable not in proposal_executor.MINIMUM_AGE_VARIABLES \
                or _origin(attempt) not in _MINIMUM_FROM \
                or state_record.failure_stage is not None:
            return False
        proposal = proposal_of(attempt)
        if not isinstance(proposal, Mapping) \
                or not proposal_review.minimum_age_unstated(proposal):
            return False
        age = store.column(schema_catalog.DATA_MINIMUM_AGE)
        if age is None:
            return False
        # CHANGED (2026-10-08, the data-minimum candidates): a proposal that
        # names no column gets the column of the first candidate with an
        # answer (_data_minimum_inputs). Owner, 2026-10-08: "it will check
        # the minimum age, it should just present that". A proposal that
        # names its own column keeps it.
        candidates = None
        if proposal_executor.data_minimum_source(proposal) is None:
            candidates = _data_minimum_inputs(survey, payload, section, variable)[1]
        found = proposal_executor.data_minimum(proposal, loader_of(variable)(), age,
                                               candidates=candidates)
        if found.get("status") != "counted":
            return False
        origin = found.get("origin")
        candidate = next((item for item in candidates or []
                          if origin and item["column"] == found["column"]), None)
        try:
            built = code_built.data_minimum_proposal(
                payload, variable, proposal, section=section,
                columns=set(payload.available_columns), candidate=candidate)
        except run_common.RunError as error:
            code_unresolved(variable, f"code could not build a valid {variable} "
                            f"proposal ({type(error).__name__})", attempt)
            return True
        if built is None:
            code_unresolved(variable, f"the assembled data holds {variable} and "
                            f"{variable}_src", attempt)
            return True
        try:
            code_built.write_code_attempt(
                survey, payload, variable, built, section=section,
                basis=code_built.data_minimum_basis(
                    str(found["column"]), found.get("question"),
                    proposal_review.minimum_age_reason(proposal)
                    or proposal_review.NO_STATED_AGE, origin=origin),
                fields={"model_attempt": attempt.name,
                        **({"data_minimum_origin": origin} if origin else {})})
        except (ValueError, run_common.RunError) as error:
            code_unresolved(variable, f"code could not build a valid {variable} "
                            f"proposal ({type(error).__name__})", attempt)
        return True

    def derive_source(attempt: Path) -> bool:
        """True when the current attempt of a broad variable is one after
        which code derives it (_DERIVE_FROM).

        CHANGED (2026-10-20, the derivation fallback): a cannot_run card of
        the agent's proposal that the derivation fallback showed (its model
        attempt has the origin DERIVE_REFUSED) does not start the
        derivation again, so the card loop never runs in a circle."""
        origin = _origin(attempt)
        if origin in _DERIVE_FROM:
            return True
        if origin == "cannot_run" and not fallback_card(attempt):
            task = run_common._read_json(attempt / "task.json", "attempt task")
            return isinstance(task.get("strategy"), str) and bool(task["strategy"])
        return False

    def talk_stays(variable: str, attempt: Path | None) -> bool:
        """True when the current attempt of industrycat10 or occup is a
        result of the talk on its derived card, and the approved detailed
        variable and its version still have the results that the derived
        card used (result.json approved_inputs of that card).

        Added (2026-11-12, the talk on a derived card). Owner, 2026-11-12:
        "There ahould be spawn agent option for industrycat10 and occup".
        Code then does not derive the variable again, as a version and
        hsize keep a result of the talk. A new approved result of the
        detailed variable or of its version ends this: code derives the
        variable again, and the card has the flag DERIVED_AGAIN_FLAG. A
        detailed variable or a version with no approval now changes
        nothing."""
        card = proposal_review.talk_card(attempt)
        if card is None:
            return False
        detail = schema_catalog.CODE_INPUTS[variable]
        used = proposal_review.approved_inputs(card)
        # CHANGED (2026-11-13, join of release 24): the version comes from
        # schema_catalog.version_variable, as in derive_step, so a derived
        # card of the second job (industrycat10_2, occup_2) gets the version
        # of the primary job. code_built.VERSION_OF holds only the detailed
        # codes of the primary job and gave a KeyError for
        # industrycat_isic_2 and occup_isco_2.
        version = schema_catalog.version_variable(detail)
        for name in (detail, *([version] if version else [])):
            identity = store.identity(name)
            if identity is not None \
                    and identity.get("result_revision") != used.get(name):
                return False
        return True

    def talk_outdated(variable: str, attempt: Path | None) -> bool:
        """True when the current attempt of industrycat10 or occup is a
        result of the talk on its derived card, and the detailed variable
        or its version has a new approved result since that card (Added
        2026-11-12, the talk on a derived card)."""
        return variable in schema_catalog.CODE_INPUTS \
            and proposal_review.talk_card(attempt) is not None \
            and not talk_stays(variable, attempt)

    def fallback_card(attempt: Path | None) -> bool:
        """True for a card of the derivation fallback: the origin
        DERIVE_REFUSED, or the cannot_run card of its copy of the agent's
        proposal (Added 2026-10-20, the derivation fallback)."""
        origin = _origin(attempt)
        if origin == DERIVE_REFUSED:
            return True
        if attempt is None or origin != "cannot_run":
            return False
        model = proposal_review._task_record(attempt).get("model_attempt")
        return isinstance(model, str) and bool(model) and "/" not in model \
            and model != ".." and _origin(attempt.parent / model) == DERIVE_REFUSED

    def cannot_derive(variable: str, attempt: Path | None, reason: str) -> None:
        """The card of industrycat10 or occup when code cannot derive it
        from the approved detailed variable (Added 2026-10-20, the
        derivation fallback). Free: no model call.

        Owner, 2026-10-20, issue 2: "Yes". The card shows the fill agent's
        own proposal of the same payload: a free copy of its model attempt
        with the origin DERIVE_REFUSED and the NOTES flag DERIVE_FLAG, which
        names the reason. [a], [s], [k] and [c] work as on a model card.
        With no agent proposal (or one that the check of the copy refuses),
        the card is an unresolved card of the same origin: its LOGIC line
        gives the reason, and [s] opens the conversation. Before, the card
        was cannot_run with only the error class and "needed: A later
        version of the app that runs this construction"."""
        detail = schema_catalog.CODE_INPUTS[variable]
        reason = " ".join(str(reason).split()).rstrip(".") or "no reason given"
        model_root = model_attempt_of(attempt)
        model = proposal_of(model_root)
        if model_root is not None and isinstance(model, Mapping) \
                and model.get("status") != "unresolved":
            try:
                _copied_attempt(survey, payload_of(variable), model_root,
                                section=section_of(variable), variable=variable,
                                origin=DERIVE_REFUSED, fields={
                                    "flag": DERIVE_FLAG.format(
                                        variable=variable, detail=detail,
                                        reason=reason),
                                    "model_attempt": model_root.name})
                return
            except (ValueError, run_common.RunError,
                    section_session.SectionSessionError):
                pass
        logic = DERIVE_LOGIC.format(variable=variable, detail=detail, reason=reason)
        unresolved(variable, DERIVE_REFUSED, f"{logic[:1].upper()}{logic[1:]}.",
                   logic=logic,
                   model_attempt=model_root.name if model_root is not None else None)

    def derive_step(variable: str, attempt: Path | None) -> bool:
        """S7: industrycat10 or occup by code from the approved detailed
        variable and its approved version. It returns True when it wrote an
        attempt, and False for the broad fallback (no approved detailed
        code: the model's proposal is the card, decision B2-D27).

        CHANGED (2026-11-12, the talk on a derived card): when the attempt
        behind the new card is a result of the talk on the derived card of
        before, the new card gets the flag DERIVED_AGAIN_FLAG. The card
        loop calls this step for such an attempt only after a new approved
        result of the detailed variable or of its version (talk_stays)."""
        detail_name = schema_catalog.CODE_INPUTS[variable]
        # CHANGED (2026-11-12, section 10): the version of a detailed code of
        # the second job is the version of the primary job
        # (schema_catalog.version_variable). The rule of the broad group is
        # the rule of the primary counterpart.
        version_name = schema_catalog.version_variable(detail_name)
        primary = schema_catalog.primary_of(variable)
        if detail_name not in store:
            return False
        if version_name not in store:
            waits(variable, [version_name], attempt)
            return True
        versions = {value for value in store.column(version_name) or []
                    if isinstance(value, str) and value}
        allowed = (schema_catalog.ISIC_VERSIONS if primary == "industrycat10"
                   else schema_catalog.ISCO_DERIVED_VERSIONS)
        # CHANGED (2026-10-20, the derivation fallback): each case where
        # code cannot derive the variable gives cannot_derive, with the
        # reason. It gave the unresolved card of code_unresolved.
        if len(versions) != 1:
            cannot_derive(variable, attempt, f"the approved {version_name} does "
                          "not hold one version")
            return True
        version = versions.pop()
        if version not in allowed:
            cannot_derive(variable, attempt, code_built.ISCO_RULE_LIMIT
                          if primary == "occup" else
                          f"the approved {version_name} is not an ISIC version")
            return True
        detail = proposal_of(state_of(detail_name)[0])
        if detail is None:
            raise SectionRunError(f"The approved {detail_name} has no proposal.")
        model_root = model_attempt_of(attempt)
        model = proposal_of(model_root)
        broad = code_built.broad_map(model, detail)
        proposal = code_built.derived_proposal(
            payload, variable, detail, version, section=section,
            columns=set(payload.available_columns), broad=broad)
        if proposal is None:
            cannot_derive(variable, attempt, f"the assembled data holds {variable} "
                          f"and {variable}_src")
            return True
        fields: dict[str, Any] = {}
        if model_root is not None:
            fields["model_attempt"] = model_root.name
        if proposal_review.talk_card(model_root) is not None:
            fields["flag"] = DERIVED_AGAIN_FLAG.format(
                variable=variable, detail=detail_name, version=version_name)
        try:
            code_built.write_code_attempt(
                survey, payload, variable, proposal, section=section,
                basis=code_built.derived_basis(variable, version),
                fields=fields or None)
        except (ValueError, run_common.RunError) as error:
            # CHANGED (2026-10-20, the derivation fallback): the reason is
            # the message of the refusal, not only the error class. Owner,
            # 2026-10-19: the occup card showed only "ProposalTransportError".
            message = " ".join(str(error).split())
            cannot_derive(variable, attempt, "the check refused the code "
                          f"proposal: {message or type(error).__name__}")
        return True

    def code_attempts() -> None:
        """Step 6: the code attempts of the code-built variables with no
        current attempt (B2 plan, section 3.1, the SUR agent step)."""
        names = [name for name in variables if name in schema_catalog.CODE_BUILT
                 and state_of(name)[0] is None]
        if not names:
            return
        # CHANGED (2026-10-04, find variables): the proposals come from
        # constants_by_code and keys_by_code, which find_variables reads too.
        # The attempts do not change.
        constants = [name for name in names if name in code_built.CONSTANTS]
        if constants:
            built = constants_by_code()
            for name in constants:
                if name in built:
                    proposal, basis = built[name]
                    code_built.write_code_attempt(survey, payload, name, proposal,
                                                  section=section, basis=basis)
        keys = [name for name in names if name in code_built.KEYS]
        if not keys:
            return
        plan, proposals, problems = keys_by_code()
        for name in keys:
            proposal = proposals.get(name)
            if proposal is not None:
                code_built.write_code_attempt(
                    survey, payload, name, proposal, section=section,
                    basis=code_built.key_basis(plan, name),
                    fields=code_built.key_fields(plan))
                continue
            problem = problems[name]
            unresolved(name, "keys_unclear", f"{problem[:1].upper()}{problem[1:]}.",
                       logic=problem)

    def reuse_attempts() -> None:
        """The reused attempts of the agent from the reuse plan (Added
        2026-10-07, harmonize-compare, part B). After the code attempts and
        before the pre-pass, so a reused variable does not join the fill
        batch. A variable whose card code cannot build goes to its agent,
        and one flag line says why. A plan that is not used gives its line
        once in the run. No model call.

        CHANGED (2026-10-22, reuse review fix): the plan loads first here, so
        its notes (a changed input of the assessment, a reference folder
        that the plan found again) show once in the run."""
        reuse_inputs()
        plan = held.get("reuse_plan")
        for kind, text in (plan.notes if plan is not None else []):
            if text not in state.reuse_said:
                state.reuse_said.add(text)
                live.close()
                if kind == "flag":
                    screen.mark("flag", text, whole=True)
                else:
                    screen.dim(text)
        built, refused, problem = reuse_cards.build_attempts(
            survey, payload, section=section, variables=variables,
            has_attempt=lambda name: state_of(name)[0] is not None)
        if problem and problem not in state.reuse_said:
            state.reuse_said.add(problem)
            live.close()
            screen.mark("flag", problem, whole=True)
        if built:
            live.close()
            screen.dim(f"{section}: code built {len(built)} reused "
                       f"card{'s' if len(built) != 1 else ''} from the reuse "
                       f"plan: {', '.join(built)}.")
        for name, reason in refused:
            live.close()
            screen.mark("flag", f"{name} goes to its agent: code cannot build "
                        f"its reused card, because {reason}.", whole=True)
        # The reuse record of each new reused card, and of a current attempt
        # of this plan whose record a short file hold stopped before.
        if plan is not None:
            for name in variables:
                attempt = state_of(name)[0]
                if attempt is not None and reuse_cards.record_missing(attempt, plan, name):
                    remember_reuse(name, attempt)
        assessed = reuse_inputs().get("shortlist") or {}
        fill_only = [name for name in variables if name in assessed
                     and not assessed[name].get("no_source")
                     and state_of(name)[0] is None]
        if fill_only:
            live.close()
            screen.dim(f"{section}: sources already assessed for {', '.join(fill_only)}. "
                       "Fill will prepare their cards; Find is not repeated.")

    def group_step(members: Sequence[str], *, lister: bool = False,
                   on_card: list[str] | None = None) -> str:
        """Step 7: the free local stages of each member with a code attempt
        and no decision, then one group card. "paused" at the end of input.

        A member whose execution fails, or that cannot run, leaves the group
        and gets its own card in the_card.

        CHANGED (2026-11-20, the review key): with ``lister``, the group card
        shows [r], and [r] gives CARD_LIST with no decision. ``on_card``
        gets the names of the members on the card that showed last."""
        roots: list[Path] = []
        for name in members:
            if name not in variables:
                continue
            attempt, record = state_of(name)
            if attempt is None or record is None or decided(record) is not None \
                    or _origin(attempt) != code_built.CODE_BUILT:
                continue
            # CHANGED (2026-10-27, check audit): the free copy of a changed
            # result gets its own card (the_card), with its flag and [s].
            if proposal_review._task_record(attempt).get(CHANGED_RESULT) is True:
                continue
            if record.next_action in {"acceptance", "execution", "result", "checker"}:
                if _cannot_run(attempt, column_formats=formats_of(name)) is not None:
                    continue
                try:
                    check(survey, payload, attempt)
                except (proposal_executor.ProposalExecutionError,
                        proposal_runtime.ProposalConstructionError) as error:
                    persist_failed_attempt(attempt, stage="execution", error=error)
                    continue
                except Exception as error:  # noqa: BLE001 - the member shows the issue
                    # CHANGED (2026-10-30, card issue): another error of the
                    # check gives the member its issue card, which shows in
                    # the_card after the group card. Before, it stopped the
                    # agent.
                    if stops_run(error) or issue_card(name, error, attempt) is None:
                        raise
                    continue
                attempt, record = state_of(name)
            if record is not None and record.next_action == "review" \
                    and record.decision is None:
                roots.append(attempt)
        if not roots:
            return "done"
        live.done()
        state.attempt = roots[0]
        if on_card is not None:
            on_card[:] = [Path(root).parents[1].name for root in roots]
        # CHANGED (2026-11-14, [s] on every card): the group card gets its
        # talk. A member that the talk changed leaves the group, because its
        # new attempt is no code attempt, so the group card shows again.
        found = code_cards.review_group(roots, screen=screen,
                                        converse=group_converse(members),
                                        **({"lister": True} if lister else {}))
        # CHANGED (2026-11-04, rotation panel): [t] of the keys card keeps or
        # leaves out the time part of hhid and pid. Code saves the choice,
        # builds new attempts of both keys, and shows the card again. The
        # person's word is final.
        if found in (code_cards.TIME_PART, code_cards.TALKED):
            if found == code_cards.TIME_PART:
                toggle_time_part()
            return group_step(members, lister=lister, on_card=on_card)
        return found

    def toggle_time_part() -> None:
        """Save the person's choice of [t] in the rotation panel record and
        write new attempts of hhid and pid with it (Added 2026-11-04,
        rotation panel). The lead's decision 3: the key [t] keeps or leaves
        out the time part for this survey."""
        shared = _verified_records(payload, section)[0]
        types = run_common._column_types(shared)
        columns = held["columns"]()
        old = code_built.survey_key_plan(survey, columns, types)
        if not isinstance(old, code_built.KeyPlan) or old.assessment is None:
            return
        keep = not old.keep_time
        masters = code_built.findings_masters(survey)
        chosen = rotation_panel.choice(rotation_panel.KEEP if keep
                                       else rotation_panel.LEAVE_OUT)
        new: Any = code_built.key_plan(masters, columns, types, override=chosen,
                                       survey=survey.name)
        if not isinstance(new, code_built.KeyPlan):
            new = code_built.household_plan(masters, columns, types, override=chosen,
                                            survey=survey.name)
        if not isinstance(new, code_built.KeyPlan):
            return
        problem = code_built.write_panel_record(survey, payload, new)
        held.pop("keys_by_code", None)
        held.pop("find_variables", None)
        live.close()
        if problem is not None:
            screen.mark("fail", f"{problem[:1].upper()}{problem[1:]}.", whole=True)
            return
        proposals = code_built.key_proposals(new, payload, section=section,
                                             columns=set(payload.available_columns))
        for name in code_built.KEYS:
            proposal = proposals.get(name)
            if name in variables and proposal is not None:
                code_built.write_code_attempt(
                    survey, payload, name, proposal, section=section,
                    basis=code_built.key_basis(new, name),
                    fields=code_built.key_fields(new))
        times = rotation_panel.names_text([part.column for part in new.time_parts])
        # CHANGED (2026-11-04, check round 2 of the build): with no household
        # part in the key, hhid comes from its own card, so [t] changes pid
        # only, and the line says so.
        if new.has_household:
            done = (f"hhid and pid keep {times}." if keep
                    else f"hhid and pid leave out {times}.")
        else:
            done = f"pid keeps {times}." if keep else f"pid leaves out {times}."
        screen.mark("done", done, whole=True)

    def automatic_inputs() -> code_cards.AutomaticInputs:
        """The trusted row keys of the automatic checks, read once."""
        if "automatic" not in held:
            shared = _verified_records(payload, section)[0]
            keys = tuple(shared["scope"]["row_key"])
            columns = held["columns"]()
            held["automatic"] = code_cards.AutomaticInputs(
                survey_id=shared["survey"]["id"],
                input_revision=payload.input_revision, row_keys=keys,
                key_columns={name: columns[name] for name in keys},
                row_count=shared["scope"]["row_count"])
        return held["automatic"]

    def host_converse(variable: str, owner: str,
                      host: Callable[[Any], dict[str, Any]],
                      waiting: Sequence[str] = ()) -> Callable[[Any], bool] | None:
        """[s] on an automatic card or a group card: the talk that hosts the
        card (card_conversation, the host route), or None when the talk of
        the run takes no host (Added 2026-11-14, [s] on every card).

        ``owner`` is the agent variable whose payload task the session
        uses: the parent of an automatic variable, or the first member of
        a group. ``host`` builds the host from the argument of [s]. A card
        whose parent has no approval gets the wait."""
        if not _takes(talk, "host"):
            return None

        def converse(card: Any) -> bool:
            live.close()
            built = host(card)
            options: dict[str, Any] = {}
            if waiting:
                options["waits_for"] = card_conversation.waits_facts(
                    waiting, {name: plan_page.front_door("<survey folder>",
                                                         "--section", code)
                              for name in waiting if (code := _agent_code_of(name))})
            # CHANGED (2026-11-14, final fixes): the talk on an automatic
            # card or a group card also reads the other cards. It gets no
            # go_to_card. general_tools imports this module, so the import
            # is here.
            if _takes(talk, "cards"):
                import general_tools  # noqa: PLC0415
                options["cards"] = general_tools.TalkCards(state, survey)

            def before_turn() -> None:
                live.label = f"{section} {variable}"
                live.step("talk", child_screen.WAITING)

            first = Path(card[0] if isinstance(card, (list, tuple)) else card)
            earlier = state.paid_step
            try:
                return talk(survey, payload_of(owner), variable=variable,
                            card_attempt=first, section=section_of(owner),
                            find=None, column_loader=loader_of(owner),
                            runner_factory=runner_factory, screen=screen,
                            status=tell, before_turn=before_turn,
                            after_turn=live.close, host=built, **options)
            finally:
                state.paid_step = earlier

        return converse

    def automatic_converse(child: str, parent: str,
                           found: code_cards.ParentState) -> Callable[[Any], bool] | None:
        """The talk of the card of one automatic variable (Added 2026-11-14,
        [s] on every card). The facts hold the parent, its approved result
        revision, the template block, the template labels and the counts of
        the card, and no data value. A map applies only after an approval
        of the parent, so a waiting card offers no parent code."""
        approved = found.decision == "approved"
        labels = code_cards.template_labels(child)
        codes = [code_cards.code_key(item.get("value"))
                 for item in proposal_review._knowledge(parent).get("value_labels") or []
                 if isinstance(item, Mapping)] if approved else []

        def host(folder: Any) -> dict[str, Any]:
            result = Path(folder) / code_cards.RESULT
            summary = (json.loads(result.read_text(encoding="utf-8")).get("summary")
                       if result.is_file() else None)
            return {"kind": "automatic", "variable": child, "parent": parent,
                    "labels": {str(code): label for code, label in labels.items()},
                    "parent_codes": codes,
                    "facts": {"variable": child, "parent": parent,
                              "parent_result_revision": (found.identity or {}).get(
                                  "result_revision"),
                              "template_block": code_cards.template_block(child),
                              "template_labels": {str(code): label
                                                  for code, label in labels.items()},
                              "counts": summary},
                    "accept": lambda code_map: code_cards.save_map(
                        survey, child, found, code_map)}

        return host_converse(child, parent, host, () if approved else (parent,))

    def group_converse(members: Sequence[str]) -> Callable[[Any], bool] | None:
        """The talk of a group card, one session for every member on the
        card (Added 2026-11-14, [s] on every card)."""
        def host(roots: Any) -> dict[str, Any]:
            return {"kind": "group",
                    "members": {Path(root).parents[1].name: Path(root)
                                for root in roots}}

        return host_converse(members[0], members[0], host)

    def automatic(child: str, parent: str) -> str:
        """Step 8: the card of one automatic variable after its parent.

        CHANGED (2026-11-14, [s] on every card): the card gets its talk.

        CHANGED (2026-11-20, the review key): the card of the variable of
        state.review_key shows [r], and [r] gives CARD_LIST."""
        found = parent_state(survey, state, parent)
        if found is None:
            raise SectionRunError(f"The {parent} card has no decision.")
        live.done()
        state.attempt = None
        return code_cards.automatic_step(survey, child, found,
                                         inputs=automatic_inputs(), screen=screen,
                                         converse=automatic_converse(child, parent, found),
                                         **({"lister": True} if getattr(
                                             state, "review_key", None) == child else {}))

    # CHANGED (2026-10-05, option B): route_review is gone. Every lstatus
    # card shows through show_card, with the stored comparison
    # (review_card) and the card conversation (conversation_for).

    # CHANGED (2026-11-14, [s] on every card): waits_converse is gone. [s]
    # on a "waits for" card of code opens the talk with the wait
    # (conversation_for).

    # CHANGED (2026-10-16, resume change): the carry of the saved work of a
    # stale agent after a yes to the resume question.
    def keep_approval(variable: str, old: Path, new: Path,
                      old_state: Any) -> bool:
        """Execute the copy of an approved card (free) and keep the approval
        when the result revision is the one that the person approved. False
        leaves the copy with no decision, so its card shows again."""
        try:
            identity = approved_columns.approval_identity(old)
        except (approved_columns.ApprovedColumnsError, run_common.RunError,
                proposal_review.ProposalReviewError, OSError, ValueError):
            return False
        if identity is None or store.missing(variable, proposal_of(new)):
            return False
        try:
            check(survey, payload, new)
        except (proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalConstructionError) as error:
            persist_failed_attempt(new, stage="execution", error=error)
            return False
        try:
            result = proposal_review._read_result(new)
            if not isinstance(result, Mapping) \
                    or result.get("result_revision") != identity.get("result_revision"):
                return False
            record = run_common._read_json(old_state.decision_path, "saved approval")
            proposal_review.save_approval(
                new, review_acknowledged=record.get("review_acknowledged") is True)
        except (proposal_review.ProposalReviewError, run_common.RunError,
                OSError, ValueError):
            return False
        # CHANGED (2026-10-27, from the comparison to the run): a kept code
        # approval stays a code approval: its record goes to the copy. A
        # copy that cannot be written gives one dim line, and the approval
        # stays.
        if not reuse_cards.keep_code_approval(old, new):
            live.close()
            screen.dim(CODE_RECORD_NOT_SAVED.format(variable=variable))
        adopt(variable, new)
        return True

    def keep_skip(new: Path) -> bool:
        """Execute the copy of a skipped card (free) and save its skip."""
        if not (new / "proposal.json").is_file():
            return False
        try:
            check(survey, payload, new)
        except (proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalConstructionError) as error:
            persist_failed_attempt(new, stage="execution", error=error)
        try:
            proposal_review.save_skip(new)
        except proposal_review.ProposalReviewError:
            return False
        return True

    def keep_missing(new: Path) -> bool:
        """Execute the copy of a card set to missing (free) and save its
        decision again (Added 2026-10-26, set to missing)."""
        if not (new / "proposal.json").is_file():
            return False
        try:
            check(survey, payload, new)
        except (proposal_executor.ProposalExecutionError,
                proposal_runtime.ProposalConstructionError) as error:
            persist_failed_attempt(new, stage="execution", error=error)
        try:
            proposal_review.save_missing(new)
        except proposal_review.ProposalReviewError:
            return False
        return True

    def carry_saved() -> None:
        """Keep the saved work of this agent for the rebuilt payload (Added
        2026-10-16, resume change). Free: no model call.

        The saved find (for LS, the saved extract too) gets a copy for the
        rebuilt payload. Then each variable, in card order, whose current
        attempt belongs to an earlier payload gets a copy
        (_carried_attempt). An approved card runs again on the new inputs
        and keeps its approval when its result is the same; else its card
        shows again for the person's decision. A skipped card runs again and
        keeps its skip. A card with no decision is copied, so the run goes
        on from where the person stopped. A copy that does not pass the
        rebuilt inputs gives the unresolved card result_changed. A decided
        card whose GLD rules changed gets the mark old_rules ("made under the
        old rules"). One dim line per agent gives the counts.

        CHANGED (2026-10-16, check round 1): a saved card of another run
        mode is carried when its agent is stale (_earlier_attempt), so this
        runs after a yes for any stale agent. The skip of a "waits for"
        card gets a copy for the carried attempt of its parent
        (code_cards.carry_waits), so the run goes on from where the person
        stopped."""
        if section in state.carry:
            resumed = state.resume.agent(section) if state.resume is not None else None
            old_revision = (resumed.payloads[0].revision
                            if resumed is not None and resumed.payloads else None)
            _carried_record(survey, payload, old_revision, section, extract=False)
            if extract_agent:
                _carried_record(survey, payload, old_revision, section, extract=True)
        # A variable that the replay put in the store keeps its approval
        # under its own payload (payload_of), so it gets no copy.
        found = [(name, _earlier_attempt(survey, name, payload.revision, section,
                                         state.carry))
                 for name in variables if name not in store]
        found = [(name, old) for name, old in found if old is not None]
        renamed: dict[str, str] = {}
        copies: dict[str, tuple[Path, Path]] = {}
        kept = noted = again = 0
        # CHANGED (2026-11-04, rotation panel, check round 4 of the build):
        # ``earlier`` is the one line of an approved key that keeps the form
        # of an earlier run, and ``stale`` names the key cards whose form
        # differs from the rule of now (key_forms). ``kept_keys`` is True
        # when the carry keeps the approval of a key from code.
        earlier, stale = key_forms(found)
        kept_keys = False
        for number, (variable, old) in enumerate(found, 1):
            live.step(CARRY_STEP, f"{variable}, saved card {number} of {len(found)}")
            try:
                old_state = inspect_attempt(old)
                kind = decided(old_state)
            except (proposal_review.ProposalReviewError, run_common.RunError,
                    OSError, ValueError):
                continue
            # CHANGED (2026-11-04, rotation panel, check round 3 of the
            # build): a key card from code with no decision is not copied.
            # Code builds it again for free with the rule of now
            # (code_attempts), so the card shows the new form. A decided key
            # keeps its form (the lead's decision 4).
            # CHANGED (2026-11-04, check round 4 of the build): only an
            # approved key card keeps an earlier form. A key card that you
            # skipped or set to missing has no approved form, so code builds
            # it again too when its form differs from the rule of now. A
            # skipped card in the form of now keeps its skip, as before. The
            # copy of an approved key card gets the line of the earlier form
            # in the field flag of task.json, so every card of hhid and pid
            # shows it: the keys card, and the card of a reopen by number or
            # by name (each reopen copies task.json).
            by_code = variable in code_built.KEYS \
                and _origin(old) in (code_built.CODE_BUILT, "keys_unclear")
            if by_code and (kind is None or (kind != "approve" and variable in stale)):
                continue
            marked = kind is not None and variable in state.old_rules
            try:
                new = _carried_attempt(survey, payload, old, section=section,
                                       variable=variable, renamed=renamed,
                                       old_rules=marked,
                                       task_fields={"flag": earlier} if by_code else None)
            except (proposal_runtime.ProposalRuntimeError,
                    proposal_transport.ProposalTransportError,
                    run_common.RunError, section_session.SectionSessionError,
                    payload_builder.PayloadBuildError, KeyError, TypeError,
                    ValueError):
                unresolved(variable, "result_changed",
                           CARRY_REFUSED.format(variable=variable),
                           model_attempt=old.name)
                again += kind is not None
                continue
            if new is None:
                continue
            renamed[old.name] = new.name
            copies[variable] = (old, new)
            if kind == "approve":
                if keep_approval(variable, old, new, old_state):
                    kept += 1
                    noted += marked
                    kept_keys = kept_keys or by_code
                else:
                    again += 1
            elif kind == "skip":
                # A card that the person stopped with Escape keeps its origin,
                # so the copy is a skipped card with no execution.
                if old_state.decision != "skip" or keep_skip(new):
                    kept += 1
                    noted += marked
                else:
                    again += 1
            elif kind == "missing":
                # CHANGED (2026-10-26, set to missing): the copy of a card
                # set to missing runs again (free) and keeps the decision.
                if keep_missing(new):
                    kept += 1
                    noted += marked
                    adopt_missing(store, new)
                else:
                    again += 1
        # The "waits for" skips name the parent attempt (code_cards.waits_id).
        for variable, (old, new) in copies.items():
            for child in schema_catalog.AUTOMATIC_AFTER.get(variable, ()):
                try:
                    code_cards.carry_waits(
                        survey, child,
                        code_cards.ParentState(variable, proposal_review.outcome(old),
                                               old.name),
                        code_cards.ParentState(variable, proposal_review.outcome(new),
                                               new.name))
                except (code_cards.CodeCardsError, proposal_review.ProposalReviewError,
                        run_common.RunError, OSError, ValueError):
                    continue
        if kept:
            screen.dim(CARRY_KEPT.format(
                code=section, cards=progress.count(kept, "decided card"),
                noted=CARRY_NOTED.format(count=noted) if noted else ""))
        if again:
            screen.mark("flag", CARRY_AGAIN.format(
                code=section, cards=progress.count(again, "decided card"),
                verb="shows" if again == 1 else "show"), whole=True)
        # CHANGED (2026-11-04, check round 4 of the build): a kept approval
        # shows no card, so the line shows here once too.
        if kept_keys and earlier is not None:
            live.close()
            screen.mark("flag", earlier, whole=True)

    def key_forms(found: Sequence[tuple[str, Path]]) -> tuple[str | None, set[str]]:
        """Write the rotation panel record when the carry holds a key card.
        Give the one flag line of the approved keys from code whose form
        differs from the rule of now (or None), and the names of the key
        cards whose form differs (Added 2026-11-04, rotation panel, check
        round 3 of the build; CHANGED in check round 4).

        The lead's decision 4: a survey in progress keeps the approved form
        of hhid and pid, and one flag line says so. keys_by_code writes the
        record, so every resume of a survey with confirmed keys writes it,
        also when the carry copies no key. When the key of now is not clear,
        no card counts as different. Any error gives no line: it never
        stops the run."""
        keys = [(name, old) for name, old in found if name in code_built.KEYS]
        if not keys:
            return None, set()
        try:
            plan = keys_by_code()[0]
        except Exception:  # noqa: BLE001 - the line never stops the run
            return None, set()
        if not isinstance(plan, code_built.KeyPlan):
            return None, set()
        forms = []
        stale: set[str] = set()
        for name, old in keys:
            want = [part.column for part in (plan.hhid_parts if name == "hhid"
                                             else plan.pid_parts)]
            built = code_cards.built_parts(old)
            if built != want:
                stale.add(name)
            try:
                approved = _origin(old) == code_built.CODE_BUILT \
                    and decided(inspect_attempt(old)) == "approve"
            except (proposal_review.ProposalReviewError, run_common.RunError,
                    OSError, ValueError):
                continue
            if approved:
                forms.append((name, built, want))
        return code_cards.earlier_form_text(forms), stale

    def earlier_card(variable: str, attempt: Path, state_record: Any,
                     kind: str) -> EarlierCard:
        """The line of a card that an earlier run decided (Added
        2026-10-20, the earlier decisions): the decision, the run mode of
        the attempt (task.json "section"), the day of the decision (the
        decision record, else the start of the attempt), and the parents of
        a skipped "waits for" card when they are approved now."""
        task = proposal_review._task_record(attempt)
        code = task.get("section") if isinstance(task.get("section"), str) \
            else section_of(variable)
        mode = "tier 1 run" if code == "TIER1" else f"{code} run"
        when = task.get("started_at_utc")
        try:
            path = state_record.decision_path
            if path is not None:
                when = run_common._read_json(Path(path), "decision").get(
                    "decided_at_utc") or when
        except (run_common.RunError, OSError, ValueError):
            pass
        # The day of the decision on the clock of this computer.
        try:
            date = datetime.fromisoformat(str(when).replace("Z", "+00:00")) \
                .astimezone().strftime("%Y-%m-%d")
        except ValueError:
            date = ""
        names: list[str] = []
        if kind == "approve":
            words = "approved"
        elif kind == "missing":
            # CHANGED (2026-10-26, set to missing): the words of the list.
            words = "set to missing"
        elif state_record.decision != "skip":
            words = "stopped with Esc (counts as skipped)"
        elif _origin(attempt) == WAITS_FOR:
            text = task.get(WAITS_FOR)
            names = [name for name in re.split(r", | and ", text.strip()) if name] \
                if isinstance(text, str) else []
            words = EARLIER_WAITED.format(
                names=approved_columns.names_text(names) or "its parent")
        else:
            words = "skipped"
        return EarlierCard(variable, words, mode, date, tuple(names),
                           lambda name: name in store,
                           functools.partial(reopen, variable, attempt.name))

    def reopen(variable: str, kept: str | None, *, restore: bool = False) -> str:
        """Show again one card that an earlier run decided (Added
        2026-10-20, the earlier decisions). Free: no model call.

        The card gets a copy of the decided attempt (_carried_attempt with
        REOPENED_FROM), with no decision, so the card loop shows it with its
        normal keys. A skipped "waits for" card whose parents are approved
        now gets a copy of the agent's proposal behind it, so the card shows
        that proposal. An approved variable leaves the store until its new
        decision. The new decision goes in the copy, and current.json names
        the copy; the old attempt keeps its record. It returns "paused" at
        the end of input, else "done".

        CHANGED (2026-10-26, the end of the run): ``kept`` None takes the
        current attempt, whatever its name. With ``restore``, the end of
        input names the attempt of before again (keep_before), so its
        decision stays, and the result is "end"."""
        attempt, state_record = state_of(variable)
        kind = decided(state_record)
        # CHANGED (2026-10-27, check audit): the reopen is never refused. A
        # card that changed since the list showed opens as it is now
        # (EARLIER_GONE). A variable with no card, and a saved card that
        # does not pass the check of this run, open as an unresolved card
        # result_changed with the reason and [s] (reopen_changed). Before,
        # each case refused the reopen, and only --section <agent> --fresh,
        # which pays every find and fill of the agent again, could change
        # the card. Owner, 2026-10-26: "Stop being so anal".
        if attempt is None:
            return reopen_changed(variable, None, None, restore=restore)
        if kind is None:
            screen.dim(EARLIER_GONE.format(variable=variable))
            try:
                return "paused" if card_loop(variable) == "paused" else "done"
            finally:
                state.attempt = None
                live.close()
        if kept is not None and attempt.name != kept:
            screen.dim(EARLIER_GONE.format(variable=variable))
        source = attempt
        if kind == "skip" and state_record.decision == "skip" \
                and _origin(attempt) == WAITS_FOR \
                and not waited_names(variable, attempt):
            model = model_attempt_of(attempt)
            if model is not None and (model / "proposal.json").is_file():
                source = model
        try:
            copy_root = _carried_attempt(survey, payload_of(variable), source,
                                         section=section_of(variable),
                                         variable=variable, marker=REOPENED_FROM)
        except (proposal_runtime.ProposalRuntimeError,
                proposal_transport.ProposalTransportError,
                run_common.RunError, section_session.SectionSessionError,
                payload_builder.PayloadBuildError, KeyError, TypeError,
                ValueError):
            copy_root = None
        if copy_root is None or not (copy_root / "proposal.json").is_file():
            return reopen_changed(variable, attempt, kind, restore=restore)
        if proposal_review.stopped_by_person(copy_root):
            # The copy of an Escape stop shows once, as a stop of this run.
            fresh.add(copy_root.name)
        store.discard(variable)
        try:
            outcome = the_card(variable)
            while outcome == "reordered":
                outcome = the_card(variable)
            # CHANGED (2026-11-20, the review key): [r] on a card that the
            # list of [r] opened closes the card. The decision of before
            # stays, with its column and its do-file notes.
            if outcome == CARD_LIST:
                keep_before(variable, attempt, kind)
                kept_line(variable)
                return "done"
            if outcome == "paused":
                if restore:
                    keep_before(variable, attempt, kind)
                    return "end"
                return "paused"
            for child in schema_catalog.AUTOMATIC_AFTER.get(variable, ()):
                if automatic(child, variable) == "paused":
                    return "end" if restore else "paused"
            return "done"
        finally:
            state.attempt = None
            live.close()

    def reopen_changed(variable: str, old: Path | None, kind: str | None, *,
                       restore: bool = False) -> str:
        """The reopen of a card whose saved card does not pass the check of
        this run, or of a variable with no card (Added 2026-10-27, check
        audit). One flag line gives the reason, and the card opens as an
        unresolved card result_changed with the reason, [s] and [k]. The
        approved column leaves the store until the new decision. With
        ``restore``, the end of input names the attempt of before again
        (keep_before). No model call runs, except an [s] that the person
        types. Before, the reopen was refused (EARLIER_FAILED). Owner,
        2026-10-26: "Stop being so anal"."""
        flag_line(screen, EARLIER_FAILED.format(variable=variable))
        model = model_attempt_of(old) if old is not None else None
        try:
            unresolved(variable, "result_changed",
                       EARLIER_FAILED_REASON.format(variable=variable),
                       **({"model_attempt": (model or old).name}
                          if (model or old) is not None else {}))
        except (run_common.RunError, section_session.SectionSessionError,
                proposal_runtime.ProposalRuntimeError,
                payload_builder.PayloadBuildError, KeyError, ValueError):
            screen.dim(EARLIER_NO_CARD.format(variable=variable))
            return "done"
        store.discard(variable)
        try:
            found = card_loop(variable)
            if found == "paused":
                if restore and old is not None:
                    keep_before(variable, old, kind)
                    return "end"
                return "paused"
            # CHANGED (2026-11-20, the review key): [r] keeps the decision
            # of before, as in reopen.
            if found == CARD_LIST and old is not None:
                keep_before(variable, old, kind)
                kept_line(variable)
            return "done"
        finally:
            state.attempt = None
            live.close()

    # CHANGED (2026-10-26, the end of the run): the review of the cards
    # after the last card (end_review). Owner, 2026-10-26: "all skipped will
    # be reviewed again in the end", "Then it should ask would you like to
    # review other variables approved or set to missing? Understand?" and
    # "if I approve the harmonization, then I realize I made a mistake.
    # Can't I go back to it?". No model call, except an [s] that the person
    # types on a card.

    def restore_notes(variable: str, old: Path) -> None:
        """Give the variable the do-file notes that the decision of ``old``
        keeps, when the notes file holds other notes, and print NOTES_KEPT
        (Added 2026-10-27, do-file notes). A decision or a file that cannot
        be read, or a failed write, changes nothing: the export then writes
        the notes of the decision and flags the difference."""
        try:
            kept = proposal_review.decision_notes(old)
            if kept is None:
                return
            try:
                now = proposal_review.do_file_notes(old)
            except proposal_review.ProposalReviewError:
                now = None
            if now == kept:
                return
            proposal_review.save_do_file_notes(old, kept)
        except (proposal_review.ProposalReviewError, OSError, ValueError):
            return
        live.close()
        screen.dim(NOTES_KEPT.format(variable=variable))

    def keep_before(variable: str, old: Path, kind: str | None) -> None:
        """The end of input on a card that the review opened again:
        current.json names the attempt of before again, so its decision
        stays, and the store gets its column back.

        CHANGED (2026-10-27, do-file notes, check round 1): the do-file
        notes of the variable go back to the notes that the decision of
        before keeps (proposal_review.decision_notes), with one dim line
        (NOTES_KEPT) when the talk changed them. Before, a note of the card
        stayed with no decision, and the next export wrote it into the old
        approved block. Nothing else is written."""
        _point_current(survey, payload_of(variable), variable, old)
        restore_notes(variable, old)
        store.discard(variable)
        try:
            if kind == "missing":
                adopt_missing(store, old)
            elif kind == "approve":
                approved_columns.adopt(
                    survey, payload_of(variable), old, store=store,
                    section=section_of(variable), column_loader=loader_of(variable),
                    note=screen.dim)
        except (approved_columns.ApprovedColumnsError, run_common.RunError,
                proposal_review.ProposalReviewError, OSError, ValueError):
            pass

    def kept_line(variable: str) -> None:
        """The dim line LIST_KEPT after [r] on a card that the list of [r]
        opened, with the words of the list for the decision that stays
        (Added 2026-11-20, the review key)."""
        found = outcome_of(variable)
        live.close()
        screen.dim(LIST_KEPT.format(variable=variable,
                                    words=REVIEW_WORDS.get(found, found)))

    def card_or_issue(variable: str) -> str:
        """the_card of one variable, with the issue card of an error.

        Added (2026-10-30, card issue). An error in the card of one variable
        (the check, the fingerprint of the result, the card, the talk or the
        fill of [s]) gives the variable its issue card (issue_card). The
        issue card then shows at once, at the place of the card, and the
        agent goes on with its next variable. This covers the cards of the
        run (card_pass) and the cards that the end review shows again
        (card_loop). An error while the issue card is still the current
        attempt means that the issue card itself cannot show, so no new
        issue card is written. That, or ISSUE_LIMIT issue cards of the
        variable in a row (for example [s] gives a new proposal and its
        check fails again), gives one dim line, the agent goes on, and the
        issue card stays for the next run. A current attempt with a saved
        decision gets no issue card: it keeps the decision (issue_card), and
        the agent goes on. An error of stops_run, and an
        issue card that cannot be written, go up as before. Owner,
        2026-10-30: "it should not move to the next or skip the variable
        card. it should just say there is an issue..."."""
        issues = 0
        written: Path | None = None
        while True:
            try:
                return the_card(variable)
            except Exception as error:  # noqa: BLE001 - the card shows the issue
                if stops_run(error):
                    raise
                current = current_attempt(variable)
                if issues == ISSUE_LIMIT or (written is not None and current is not None
                                             and current.name == written.name):
                    break
                written = issue_card(variable, error)
                if written is None:
                    raise
                if current is not None and written.name == current.name:
                    # CHANGED (2026-10-30, card issue, check round 1): the
                    # current attempt holds a decision, and it stays for the
                    # next run (issue_card). The agent goes on.
                    return "done"
                issues += 1
        live.close()
        for piece in textwrap.wrap(ISSUE_LAST.format(variable=variable, code=section),
                                   plan_page.LINE_LIMIT - 4):
            screen.dim(piece)
        state.attempt = None
        return "done"

    def go_back(variable: str) -> str:
        """Open the earlier card that the talk on ``variable`` queued
        (state.go_to), as the review at the end of the run opens a card
        (Added 2026-11-14, go back to a card). The new decision replaces
        the old one, and the later cards that read it run again
        (recalculate). ``variable`` has no decision. When it reads a card
        that changed, it gets a copy (REOPENED_FROM), so its result runs
        again. The card pass then shows it again. "end" at the end of
        input, else "done". Owner, 2026-11-13: "Or it can even let me
        return to previous cards if I asked it to do that"."""
        name, state.go_to = state.go_to, None
        item = state.reviews.get(name) if name else None
        if item is None:
            return "done"
        live.close()
        before = {key: review.identity() for key, review in state.reviews.items()}
        if item.again() == "end":
            return "end"
        if recalculate(state, name, before[name]) == "end":
            return "end"
        changed = {key for key, review in state.reviews.items()
                   if key in before and review.identity() != before[key]}
        current = state.reviews.get(variable)
        try:
            stale = bool(changed) and current is not None and current.reads(changed)
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError):
            stale = False
        attempt = state_of(variable)[0]
        if stale and attempt is not None:
            try:
                _carried_attempt(survey, payload_of(variable), attempt,
                                 section=section_of(variable), variable=variable,
                                 marker=REOPENED_FROM)
            except (proposal_runtime.ProposalRuntimeError,
                    proposal_transport.ProposalTransportError,
                    run_common.RunError, section_session.SectionSessionError,
                    payload_builder.PayloadBuildError, KeyError, TypeError,
                    ValueError):
                pass
        return "done"

    def list_step(current: Sequence[str], back: str) -> str:
        """The list of the key [r] on the card of ``current`` (Added
        2026-11-20, the review key, mockup of 2026-11-16).

        The list shows the earlier cards of the run and this card
        (card_list). A number or a name of an earlier card opens it through
        go_back, as the talk on a card does. That card shows [r] too, and
        [r] there keeps its decision of before (reopen). A new decision
        replaces the old one, and the later cards that read it run again
        with the keys of before (recalculate). Then the list shows again.
        Enter goes back, and the caller shows the card of ``current``
        again. "paused" after the end of input at an opened card, which
        keeps its decision of before, else "done". No request goes to a
        model, except an [s] that the person types on an opened card."""
        while True:
            live.close()
            name = card_list(screen, state, current, back)
            if name is None:
                return "done"
            state.go_to = name
            state.review_key = name
            try:
                result = go_back(current[0])
            finally:
                state.review_key = None
                state.go_to = None
            if result == "end":
                return "paused"

    def card_loop(variable: str) -> str:
        """The card loop of one variable and the automatic cards after it:
        "done" or "paused".

        CHANGED (2026-10-30, card issue): the card of the variable comes
        from card_or_issue, so an error gives its issue card.

        CHANGED (2026-11-20, the review key): CARD_LIST after [r], with no
        automatic card after it, because the card saved nothing."""
        outcome = card_or_issue(variable)
        while outcome == "reordered":
            outcome = card_or_issue(variable)
        if outcome in {"paused", CARD_LIST}:
            return outcome
        for child in schema_catalog.AUTOMATIC_AFTER.get(variable, ()):
            if automatic(child, variable) == "paused":
                return "paused"
        return "done"

    def review_again(variable: str) -> str:
        """Show the card of one variable again, with all its keys. A decided
        card gets a copy (reopen), so its new decision replaces the old one.
        "end" at the end of input: the decision of before stays."""
        attempt, state_record = state_of(variable)
        if attempt is None:
            screen.dim(NO_CARD.format(variable=variable))
            return "done"
        if decided(state_record) is None:
            try:
                return "end" if card_loop(variable) == "paused" else "done"
            finally:
                state.attempt = None
                live.close()
        return reopen(variable, None, restore=True)

    def recheck(variable: str) -> str:
        """Run the card of one variable again after a card that it reads got
        a new decision, as the card pass does. An approval whose new result
        is the same stays ("kept", one dim line). Another approval and a
        skipped "waits for" card whose parents are approved now show the
        card again. Any other card does not change ("kept"). "end" at the
        end of input."""
        attempt, state_record = state_of(variable)
        kind = decided(state_record)
        if attempt is None:
            return "kept"
        if kind == "skip" and state_record.decision == "skip" \
                and _origin(attempt) == WAITS_FOR:
            if waited_names(variable, attempt):
                return "kept"
            if variable in schema_catalog.CODE_COUNTED \
                    or variable in schema_catalog.CODE_DERIVED:
                # Code makes the variable from its parent at its card.
                if variable in schema_catalog.CODE_COUNTED:
                    count_step(variable, attempt)
                else:
                    version_step(variable, attempt)
                try:
                    if card_loop(variable) == "paused":
                        keep_before(variable, attempt, kind)
                        return "end"
                    return "done"
                finally:
                    state.attempt = None
                    live.close()
            return reopen(variable, None, restore=True)
        if kind != "approve":
            return "kept"
        # CHANGED (2026-11-12, the talk on a derived card): an approved
        # result of the talk on a derived card gets no copy after a new
        # result of the detailed variable or of its version. The card loop
        # derives the variable again, with its flag (adopt).
        again = talk_outdated(variable, attempt)
        try:
            copy_root = None if again else _carried_attempt(
                survey, payload_of(variable), attempt,
                section=section_of(variable), variable=variable,
                marker=REOPENED_FROM)
        except (proposal_runtime.ProposalRuntimeError,
                proposal_transport.ProposalTransportError,
                run_common.RunError, section_session.SectionSessionError,
                payload_builder.PayloadBuildError, KeyError, TypeError, ValueError):
            copy_root = None
        store.discard(variable)
        # CHANGED (2026-11-12, section 10): a second-job card whose primary
        # card changed after it was built does not keep its approval in
        # silence, even with the same numbers. Its card shows with the flag
        # (reference_payload.primary_lines).
        changed_primary = copy_root is not None \
            and reference_payload.primary_changed(copy_root)
        try:
            if copy_root is not None and (copy_root / "proposal.json").is_file() \
                    and not changed_primary \
                    and keep_approval(variable, attempt, copy_root, state_record):
                live.close()
                screen.dim(KEPT_SAME.format(variable=variable))
                return "kept"
            if card_loop(variable) == "paused":
                keep_before(variable, attempt, kind)
                return "end"
            return "done"
        finally:
            state.attempt = None
            live.close()

    def reads(variable: str, names: set) -> bool:
        """True when the card of the variable reads one of the names: a
        parent, an approved input of its result, or a name that it waits
        for."""
        attempt = state_of(variable)[0]
        if attempt is None:
            return False
        found = set(store.parents(variable, proposal_of(model_attempt_of(attempt))))
        try:
            found |= set(proposal_review.approved_inputs(attempt))
        except (proposal_review.ProposalReviewError, OSError, ValueError):
            pass
        text = proposal_review._task_record(attempt).get(WAITS_FOR)
        if isinstance(text, str):
            found |= {name for name in re.split(r", | and ", text.strip()) if name}
        partner = schema_catalog.VERSION_PARTNERS.get(variable)
        if partner:
            found.add(partner)
        # CHANGED (2026-11-12, the talk on a derived card): a result of the
        # talk on a derived card follows the detailed variable and its
        # version, also when its proposal reads neither.
        detail = schema_catalog.CODE_INPUTS.get(variable)
        if detail and proposal_review.talk_card(attempt) is not None:
            # CHANGED (2026-11-13, join of release 24): the version comes
            # from schema_catalog.version_variable, as in talk_stays.
            version = schema_catalog.version_variable(detail)
            found |= {detail, *([version] if version else [])}
        # CHANGED (2026-11-12, section 10): a second-job card reads the card
        # of its primary counterpart, as a card reads its parent.
        primary = schema_catalog.SECOND_JOB.get(variable)
        if primary:
            found.add(primary)
        return bool(found & set(names))

    def outcome_of(variable: str) -> str:
        attempt = state_of(variable)[0]
        if attempt is None:
            return "open"
        try:
            return proposal_review.outcome(attempt)
        except (proposal_review.ProposalReviewError, OSError, ValueError):
            return "open"

    def reason_of(variable: str) -> str:
        """The short reason of a skipped card: the words of its verdict."""
        attempt = state_of(variable)[0]
        try:
            checker = proposal_review._read_checker(attempt) if attempt else None
        except (proposal_review.ProposalReviewError, OSError, ValueError):
            checker = None
        return verdict_words(checker.get("status") if isinstance(checker, Mapping)
                             else None)

    def group_again(members: Sequence[str]) -> tuple[str, tuple[str, ...]]:
        """Show the group card of the skipped members of a group again, and
        give the result with the names of the members on that card. A member
        that code did not build is not on the group card; it shows its own
        card. The skip of each member stays at the end of input."""
        roots: list[Path] = []
        names: list[str] = []
        for name in members:
            attempt, record = state_of(name)
            if attempt is not None and record is not None \
                    and record.decision == "skip" and record.next_action == "review" \
                    and _origin(attempt) == code_built.CODE_BUILT:
                roots.append(attempt)
                names.append(name)
        if not roots:
            return "done", ()
        try:
            found = code_cards.review_group(roots, screen=screen,
                                            converse=group_converse(members))
            # CHANGED (2026-11-04, rotation panel): [t] of the keys card.
            if found in (code_cards.TIME_PART, code_cards.TALKED):
                if found == code_cards.TIME_PART:
                    toggle_time_part()
                return ("end" if group_step(members) == "paused" else "done"), tuple(names)
            if found == "paused":
                return "end", tuple(names)
            for name in members:
                if name in variables and card_loop(name) == "paused":
                    return "end", tuple(names)
            return "done", tuple(names)
        finally:
            state.attempt = None
            live.close()

    def automatic_review(child: str, parent: str) -> CardReview:
        """The review of one automatic card.

        CHANGED (2026-10-27, the review of an automatic card): its card
        shows again with all its keys, whatever its decision, and a new
        decision replaces the old one (code_cards.automatic_step with
        ``again``). Before, an approval or a missing.json showed one line
        that sent the person to the parent, and the parent review kept the
        approval when its numbers did not change. Owner, 2026-10-26: "if I
        approve the harmonization, then I realize I made a mistake. Can't I
        go back to it?"."""

        def found() -> code_cards.ParentState | None:
            try:
                return parent_state(survey, state, parent)
            except (run_common.RunError, proposal_review.ProposalReviewError,
                    OSError, ValueError):
                return None

        def outcome() -> str:
            held = found()
            try:
                return code_cards.automatic_outcome(survey, child, held) \
                    if held is not None else "open"
            except (code_cards.CodeCardsError, OSError, ValueError):
                return "open"

        def again() -> str:
            held = found()
            if held is None:
                screen.dim(NO_CARD.format(variable=child))
                return "done"
            live.done()
            state.attempt = None
            # CHANGED (2026-11-20, the review key): the card that the list of
            # [r] opens shows [r]. [r] saves nothing, so the decision of
            # before stays, and one dim line says so.
            listing = getattr(state, "review_key", None) == child
            found_step = code_cards.automatic_step(
                survey, child, held, inputs=automatic_inputs(), screen=screen,
                again=True, converse=automatic_converse(child, parent, held),
                **({"lister": True} if listing else {}))
            if found_step == CARD_LIST:
                words = outcome()
                live.close()
                screen.dim(LIST_KEPT.format(variable=child,
                                            words=REVIEW_WORDS.get(words, words)))
                return "done"
            return "end" if found_step == "paused" else "done"

        def recheck_child() -> str:
            if found() is None:
                return "kept"
            live.done()
            state.attempt = None
            return "end" if automatic(child, parent) == "paused" else "done"

        def reason() -> str:
            held = found()
            if held is None or held.decision != "approved":
                return verdict_words(None)
            folder = code_cards.record_folder(survey, child, held)
            try:
                status = json.loads((folder / code_cards.CHECKER).read_text(
                    encoding="utf-8")).get("status")
            except (OSError, ValueError):
                status = None
            return verdict_words(status)

        def identity() -> Any:
            held = found()
            return None if held is None else (held.decision, held.attempt, outcome())

        # CHANGED (2026-11-02, the general agent): an automatic card opens
        # through code_cards.automatic_step and never through show_card, so
        # it has no card agent (talks False).
        return CardReview(child, outcome, reason, lambda: found() is not None, again,
                          lambda names: parent in names, recheck_child, identity,
                          talks=lambda: False)

    def talks_of(variable: str) -> bool:
        """True when the current card of ``variable`` opens its card agent:
        conversation_for gives a talk with a model call, and the card is not
        the failure card of a card that code built (Added 2026-11-02, the
        general agent). A card that cannot be read gives False."""
        try:
            attempt, state_record = state_of(variable)
            if attempt is None:
                return False
            converse = conversation_for(variable, attempt)
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError, KeyError, TypeError):
            return False
        if converse is None:
            return False
        failing = state_record is not None and (
            state_record.next_action == "failure_review"
            or (state_record.next_action == "complete"
                and state_record.failure_stage is not None))
        # CHANGED (2026-11-14, [s] on every card): a failed attempt of code
        # gets the talk too (show_card).
        if failing:
            return failure_converse
        return True

    def keep_of(variable: str, old: Path) -> bool:
        """After an error at a card that the chat of the general agent
        opened again: when ``old`` held a decision, and current.json names
        another attempt with no decision now, keep_before names ``old``
        again, so its decision, its column and its notes stay. True when it
        did so (Added 2026-11-02, the general agent). reopen calls the card
        with no catch, so an error inside the card left the copy with no
        decision.

        A current attempt with a decision keeps it. So an error after [a] on
        the new card, for example in the later cards that read it, keeps
        the decision that the person typed. The change log of the card
        issue (2026-10-30) says: "An error after your decision on a card
        (for example after [a]) keeps the decision"."""
        try:
            kind = decided(inspect_attempt(old))
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError):
            return False
        if kind is None:
            return False
        try:
            current, record = state_of(variable)
            now = decided(record)
        except (run_common.RunError, proposal_review.ProposalReviewError,
                OSError, ValueError):
            current, now = None, None
        if current is not None and current.name == Path(old).name:
            return False
        if now is not None:
            return False
        keep_before(variable, Path(old), kind)
        return True

    def register_reviews() -> None:
        """One CardReview for each variable of the agent and each automatic
        variable after it, in card order (Added 2026-10-26, the end of the
        run).

        CHANGED (2026-11-02, the general agent): each card review gets
        ``talks`` (talks_of) and ``keep`` (keep_of).

        CHANGED (2026-11-19, stored benchmarks after a new weight): each
        card review also gets ``benchmark`` (benchmark_of)."""
        for name in variables:
            group = next((tuple(members) for members in (code_built.CONSTANTS,
                                                         code_built.KEYS)
                          if name in members), ())
            state.reviews[name] = CardReview(
                name, functools.partial(outcome_of, name),
                functools.partial(reason_of, name),
                functools.partial(lambda item: state_of(item)[0] is not None, name),
                functools.partial(review_again, name),
                functools.partial(reads, name),
                functools.partial(recheck, name),
                functools.partial(store.identity, name),
                group=group,
                again_group=functools.partial(group_again, group) if group else None,
                attempt=functools.partial(lambda item: state_of(item)[0], name),
                talks=functools.partial(talks_of, name),
                keep=functools.partial(keep_of, name),
                benchmark=functools.partial(benchmark_of, name))
            for child in schema_catalog.AUTOMATIC_AFTER.get(name, ()):
                state.reviews[child] = automatic_review(child, name)

    # CHANGED (2026-10-05, option B): the_route_step is gone. It ran the
    # lstatus session of the pilot loop (lstatus_pilot.run) between the
    # cards of minlaborage and icls_v. lstatus has its card in the_card.

    def card_pass() -> str:
        """Step 5: the card of each variable of the agent in card order.
        It returns "done" or "paused".

        CHANGED (2026-10-26, cards at the end): the card loop of before,
        in one closure with no change to its lines, so the phase CARDS of
        the whole run shows the cards with no payload step and no
        pre-pass. Owner, 2026-10-26: "all the variable cards would just
        happen in the end"."""
        shown: set[tuple[str, ...]] = set()
        remaining = set(variables)
        card_order = variables
        reorder = section == "TIER1"
        # CHANGED (2026-10-26, the end of the run): the review of each card,
        # for the review at the end of the whole run.
        register_reviews()
        # CHANGED (2026-10-20, the earlier decisions): the decided attempt
        # of each variable before its card, so a card that an earlier run
        # decided, and that shows no card now, goes on the list of
        # earlier_review (state.earlier).
        before: dict[str, str] = {}
        for name in variables:
            found, record = state_of(name)
            if found is not None and decided(record) is not None:
                before[name] = found.name
        while remaining:
            if reorder:
                card_order = proposal_transport.validate_batch_dependency_graph(
                    saved_batch_proposals(), allowed_batch_variables=variables,
                    approved_variables=store.names())
                reorder = False
            variable = next(name for name in card_order if name in remaining)
            # Step 7 (B2): a group card at its first member.
            # CHANGED (2026-11-20, the review key): the group card shows [r].
            # The list of [r] names the members on the card, and Enter shows
            # the group card again.
            for members in (code_built.CONSTANTS, code_built.KEYS):
                if variable in members and members not in shown:
                    shown.add(members)
                    while True:
                        on_card: list[str] = []
                        found = group_step(members, lister=True, on_card=on_card)
                        if found != CARD_LIST:
                            break
                        title = (code_cards.KEYS_TITLE
                                 if set(on_card) <= set(code_built.KEYS)
                                 else code_cards.CONSTANTS_TITLE)
                        if list_step(tuple(on_card), title) == "paused":
                            return "paused"
                    if found == "paused":
                        return "paused"
            # CHANGED (2026-10-30, card issue): an error of the card gives the
            # issue card of the variable here, and the pass goes on with the
            # next variable (card_or_issue). Before, it stopped the agent.
            # CHANGED (2026-11-14, go back to a card): the talk on this card
            # can queue an earlier card (go_to_card). This card then has no
            # decision. The earlier card opens (go_back), and this card
            # shows again.
            # CHANGED (2026-11-20, the review key): the card shows [r]
            # (state.review_key). [r] shows the list of the cards
            # (list_step), and Enter shows this card again with no decision.
            state.go_back_from = variable
            state.review_key = variable
            # CHANGED (2026-11-21, the next card in the background): the
            # names after this card, for the computation of the next card
            # while this card shows. [r], a way back to an earlier card, a
            # new card order and a pause drop the early result.
            if early is not None:
                early.upcoming = tuple(name for name in card_order
                                       if name in remaining and name != variable)
            try:
                outcome = card_or_issue(variable)
            finally:
                state.go_back_from = None
                state.review_key = None
                if early is not None:
                    early.upcoming = ()
            if early is not None and outcome in {CARD_LIST, GO_BACK, "paused",
                                                 "reordered"}:
                early.drop()
            if outcome == CARD_LIST:
                if list_step((variable,), variable) == "paused":
                    return "paused"
                reorder = section == "TIER1"
                continue
            if outcome == GO_BACK:
                if go_back(variable) == "end":
                    return "paused"
                reorder = section == "TIER1"
                continue
            state.go_to = None
            if outcome == "paused":
                return "paused"
            if outcome == "reordered":
                reorder = True
                continue
            if variable in before \
                    and all(item.variable != variable for item in state.earlier):
                found, record = state_of(variable)
                kind = decided(record)
                # CHANGED (2026-10-27, from the comparison to the run): a
                # code approval of an earlier run is not on the list, because
                # the count line names the code approvals once (code_line).
                if found is not None and found.name == before[variable] \
                        and kind is not None \
                        and reuse_cards.code_approval(found) is None:
                    state.earlier.append(earlier_card(variable, found, record, kind))
                    if variable in state.reviews:
                        state.reviews[variable].earlier = True
            state.passed.add(variable)
            # Step 8 (B2): the automatic cards after their parent.
            # CHANGED (2026-11-20, the review key): each automatic card shows
            # [r], as the card of its parent does.
            for child in schema_catalog.AUTOMATIC_AFTER.get(variable, ()):
                while True:
                    state.review_key = child
                    try:
                        found = automatic(child, variable)
                    finally:
                        state.review_key = None
                    if found != CARD_LIST:
                        break
                    if list_step((child,), child) == "paused":
                        return "paused"
                if found == "paused":
                    return "paused"
                state.passed.add(child)
            remaining.remove(variable)
        state.attempt = None
        return "done"

    try:
        # CHANGED (2026-10-26, cards at the end): the phase CARDS of the
        # whole run. The phase FILLS of this agent ran the payload step,
        # the replay, the code and reused attempts, the pre-pass, the find
        # and the fills, so this call shows the cards only. The column
        # loader is new, so one dataset copy stays in memory at a time.
        if phase == CARDS and section in state.filled:
            payload, kept, stopped = state.filled.pop(section)
            held.update(kept)
            fresh.update(stopped)
            held["columns"] = run_common._column_loader(payload)
            return card_pass()
        # Added (2026-11-21, the card list of a finished survey): the phase
        # LIST loads the saved payload and builds none. A payload that does
        # not load raises PayloadBuildError, and the caller decides. Each
        # card gets its review and counts as passed, so the list of a
        # finished survey shows it. No card shows, and no find, no fill and
        # no write runs. The columns load only when a card opens.
        if phase == LIST:
            payload = payload_builder.load_current_payload(
                survey, section=section, confirmation=confirmation)
            if tuple(payload.task_paths) != tuple(own):
                raise payload_builder.PayloadBuildError(
                    f"The saved {section} payload holds other variables.")
            for name in own:
                if name not in store:
                    state.payloads[name] = payload
                    state.payload_sections[name] = section
            held["columns"] = run_common._column_loader(payload)
            register_reviews()
            for name in variables:
                state.passed.add(name)
                state.passed.update(schema_catalog.AUTOMATIC_AFTER.get(name, ()))
            return "done"
        # CHANGED (2026-10-01, B4a item 1): a rerun whose saved payload is
        # current says "replaying, free". Owner, 2026-10-01: "The replay
        # lines say "replaying, free"."
        resumed = state.resume.agent(section) if state.resume is not None else None
        dataset_words: str | None = None
        if resumed is not None and resumed.payloads \
                and resumed.payloads[0].state == "current":
            live.step("replaying, free", "loading the saved payload")
        else:
            # CHANGED (2026-10-20, saved profile): the line names the
            # dataset and its size. It said "reading the assembled dataset",
            # also when nothing was read. The clock of the line counts from
            # this step.
            dataset_words, dataset_name = _dataset_words(confirmation)
            live.step(PAYLOAD_STEP, dataset_words)
            began = live._now()
        options: dict[str, Any] = {"approved_dependencies": store.complete()}
        if confirmation is not None:
            options["confirmation"] = confirmation
        # CHANGED (2026-10-01, B4a item 3): the agents that the person agreed
        # to rebuild (decision D8). A custom builder gets no new keyword.
        if build_payload is _load_or_build_payload and state.rebuild is not None:
            options["rebuild"] = state.rebuild
            # CHANGED (2026-10-27, check audit): the resume question in place
            # of the stop of decision D8 (ask_midrun).
            options["ask_resume"] = ask_midrun
        # CHANGED (2026-10-26, cards at the end): the drafts of the earlier
        # agents, in agent order, for a new payload of the phase FILLS. A
        # custom builder gets no new keyword.
        deferred = [name for item in schema_catalog.AGENTS for name in item.variables
                    if name in state.open_earlier and name not in store
                    and name not in own]
        if build_payload is _load_or_build_payload and phase == FILLS and deferred:
            options["deferred_dependencies"] = deferred
        if build_payload is _load_or_build_payload and dataset_words is not None:
            words = dataset_words
            options["on_read"] = lambda: live.tell(
                action=READING_DATASET.format(dataset=words))
        payload = build_payload(survey, section=section, **options)
        if dataset_words is not None:
            clock = progress.task_clock(live._now() - began)
            saved = getattr(payload, "profile", None) == "saved"
            live.step(PAYLOAD_STEP, PAYLOAD_SAVED.format(
                clock=clock, name=dataset_name) if saved
                else PAYLOAD_READY.format(clock=clock))
        for name in own:
            if name not in store:
                state.payloads[name] = payload
                state.payload_sections[name] = section
        held["columns"] = run_common._column_loader(payload)
        # CHANGED (2026-10-05, option B): no second payload. The LAB payload
        # of lstatus (section LAB, current.json) is no longer built or read;
        # lstatus is a task of the payload of the agent.

        # CHANGED (2026-10-16, resume change): after a yes to the resume
        # question, the saved work of a stale agent is kept for the rebuilt
        # payload, before the replay and the pre-pass, so no find and no
        # fill runs for it.
        # CHANGED (2026-10-16, check round 1): after a yes for any stale
        # agent, so a card of another run mode is carried too.
        if state.carry:
            carry_saved()
        # CHANGED (2026-10-30, card issue, check round 1): an issue card of
        # an earlier run gives its place back to the card that hit the
        # error, before the replay and the pre-pass (free).
        retry_issue_cards()

        # The approvals of an earlier pass, in card order (free).
        # CHANGED (2026-10-01, B4a item 1): one "replaying, free" line per
        # approved card, "<variable>, approved card <i> of <n>".
        # CHANGED (2026-10-26, set to missing): a card set to missing puts its
        # all-missing column in the store at its place in card order (free),
        # so a later approval that read it replays with it.
        replayed = [variable for variable in variables
                    if variable not in store
                    and decided(state_of(variable)[1]) == "approve"]
        number = 0
        for variable in variables:
            if variable in store:
                continue
            attempt, state_record = state_of(variable)
            kind = decided(state_record)
            if kind == "missing":
                adopt_missing(store, attempt)
            elif kind == "approve" and variable in replayed:
                number += 1
                live.step("replaying, free", f"{variable}, approved card "
                          f"{number} of {len(replayed)}")
                adopt(variable, attempt)

        # Step 6 (B2): the code attempts, before the pre-pass, so a variable
        # with a code attempt does not join the fill batch.
        code_attempts()
        # CHANGED (2026-10-07, harmonize-compare, part B): the reused
        # attempts of the reuse plan, next to the code attempts.
        reuse_attempts()

        # The variables that need a model proposal before the cards. A
        # parent with no decision is open: its card comes first, so its
        # dependents stay in the batch. A variable whose card waits for a
        # parent is not open for its own dependents, so D3 goes down the
        # chain (lstatus, then industrycat_isic, then isic_version).
        open_names = {name for name in variables if not decided(state_of(name)[1])}
        # CHANGED (2026-10-26, cards at the end): in the phase FILLS, the
        # open variables of the earlier agents are open too, because their
        # cards come later. So their dependents go to the fill, and the
        # parent check gives "waits for" only for a parent with a decision
        # and no approval, or a parent that waits itself.
        if phase == FILLS:
            open_names |= state.open_earlier
        if LSTATUS in variables and LSTATUS not in store:
            found, state_record = state_of(LSTATUS)
            if decided(state_record) == "approve" and _labor_age_pending(found):
                # A routing-only lstatus approval can still get its free
                # copy with the labor-age rule in this pass (D1).
                open_names.add(LSTATUS)
        batch: list[str] = []
        small: list[tuple[str, str]] = []
        # CHANGED (2026-10-05, option B): lstatus takes the steps of every
        # variable here, so it joins the fill batch of LS. It had its own
        # route session and its own read in the pre-pass.
        for variable in variables:
            if variable not in open_names:
                continue
            attempt, state_record = state_of(variable)
            if state_record is not None and state_record.next_action != "proposal":
                # CHANGED (2026-10-03, hotfix): a find_failed card with no
                # decision goes back into the fill batch when the find of the
                # agent is held or its file loads (saved_find_of, free). The
                # fill is paid as normal. With no saved find, nothing changes
                # and no request starts. Owner, 2026-10-03: "so its weird
                # because find worked? and it still didnt save".
                # CHANGED (2026-10-03, retry question): the card also goes
                # into the batch when the person agreed at the start to run
                # the failed find of the agent again (state.retry). The
                # found_or_failed below then runs that find once (paid).
                # Owner: "yes".
                if _origin(attempt) == "find_failed" \
                        and state_record.decision is None \
                        and (saved_find_covers(variable)
                             or section in state.retry):
                    missing = store.missing(variable, open_names=open_names)
                    if missing:
                        waits(variable, missing, attempt)
                        open_names.discard(variable)
                    else:
                        batch.append(variable)
                    continue
                if _origin(attempt) in _PARENT_CHECKED and store.missing(
                        variable, proposal_of(attempt), open_names=open_names):
                    open_names.discard(variable)
                continue
            # D3: a parent that is decided and not approved. The variable
            # leaves the batch, so an agent with no variable left makes no
            # find and no fill.
            missing = store.missing(variable, open_names=open_names)
            if missing:
                waits(variable, missing, attempt)
                open_names.discard(variable)
                continue
            if attempt is None:
                # CHANGED (2026-10-01, B2 new constructions, stage 3): code
                # sets isic_version and isco_version at their card, so they
                # leave the fill batch (B2 plan, section 4.2).
                # CHANGED (2026-10-04, build D2a): code counts hsize at its
                # card, so it leaves the fill batch too.
                if variable not in schema_catalog.CODE_DERIVED \
                        and variable not in schema_catalog.CODE_COUNTED:
                    batch.append(variable)
                continue
            failure = _failure_record(attempt)
            # CHANGED (2026-10-01, B4a item 2): an interrupted receipt goes
            # back into the fill batch, so the rerun repeats the interrupted
            # fill (decision D4).
            if _failed_receipt(failure):
                # The model attempt keeps its failure.json with the reason.
                failed_fill_card(variable, failure)
                continue
            note = load_review_feedback(attempt, variable=variable,
                                        payload_revision=payload.revision)
            if note:
                small.append((variable, note))
            else:
                batch.append(variable)
        # CHANGED (2026-11-14, sections in parallel): in a parallel run the
        # open variables of this agent are open for the later agents right
        # after the pre-pass, and the next agent can start. A variable that
        # waits for a parent stays open when it goes to a fill, because its
        # fill comes. The update after the fills below then does not run.
        gates = getattr(state, "gates", None) if phase == FILLS else None
        if gates is not None:
            filling = {*batch, *(name for name, _note in small)}
            with state.lock:
                state.open_earlier |= {
                    name for name in variables if name in open_names
                    and (name in filling or _origin(state_of(name)[0]) != WAITS_FOR)}
            gates.prepared(section)
        if batch or small:
            needed = [*batch, *(name for name, _note in small)]
            # CHANGED (2026-10-04, find variables): the find variables are
            # read before the find, so an error of prep's key file stops
            # the run as in code_attempts, and gives no find_failed card.
            find_variables()
            found = found_or_failed(needed)
            if found is not None:
                # CHANGED (2026-10-22, reuse review fix): the variables whose
                # card the failed Find just marked find_failed leave the
                # batch and the small list. Before, they got a second card.
                failed = held.get("find_failed_names", set())
                batch[:] = [name for name in batch if name not in failed]
                small[:] = [item for item in small if item[0] not in failed]
                needed = [name for name in needed if name not in failed]
                # CHANGED (2026-10-04, find variables): a variable that the
                # held or saved find does not cover gets an entry with no
                # question (covering), and no new find runs. Before, every
                # variable was in the find.
                found = covering(found, needed)
                # CHANGED (2026-11-12, reference payload): a variable that
                # the find marks no_source keeps its place in the fill when
                # assembled.dta holds a column of its reference block
                # (reference_fallback). With none, its no_source card stays,
                # and the card also names the columns that the reference
                # used. With no reference, nothing changes.
                found = reference_fallback(found, needed)
                for variable in list(batch):
                    entry = found["shortlist"][variable]
                    if entry.get("no_source"):
                        batch.remove(variable)
                        used = reference_payload.used_text(reference, variable)
                        # CHANGED (2026-10-22, reuse review fix): an
                        # assessed no_source entry gives its LOGIC line.
                        unresolved(variable, "no_source",
                                   (str(entry.get("reason") or "").rstrip() + used)
                                   if used else entry.get("reason"),
                                   **({"logic": entry["logic"]}
                                      if isinstance(entry.get("logic"), str) else {}))
                # CHANGED (2026-10-21, tier 1 in one run): one fill for
                # each fill group of the agent (schema_catalog.fill_groups),
                # one after the other, with no question between them. Tier 1
                # has two groups: fill 1 ends with lstatus and icls_v, and
                # fill 2 holds the variables that need lstatus. Each fill is
                # a new session with no conversation of the other. the_fill
                # reads saved_batch_proposals at its start, so fill 2 gets
                # the accepted drafts of fill 1, lstatus included. Every
                # other agent has one group, so its fill does not change.
                # Before, tier 1 had one fill for the whole batch. Owner,
                # 2026-10-20: "i dont want to approv elstatus, i want it in
                # one run.. all of them".
                # CHANGED (2026-11-14, sections in parallel): the fills wait
                # until the agents of schema_catalog.FILL_PARENTS end.
                if gates is not None:
                    gates.wait_for_parents(section)
                groups = [names for group in schema_catalog.fill_groups(section)
                          for names in [[name for name in batch if name in group]]
                          if names]
                for number, names in enumerate(groups, 1):
                    fill_and_mark(names, None, found,
                                  f"fill {number} of {len(groups)}"
                                  if len(groups) > 1 else "fill")
                    # CHANGED (2026-10-28, second look): right after each
                    # fill, code computes the draft result of each variable
                    # of the agent, with no request (draft_step). The
                    # triggers read the variables of this fill group, the
                    # "no source" cards included. A run with its own
                    # execution or its own payload (a test) has no draft.
                    # Owner, 2026-10-28: "Ok so all defaults".
                    if default_checks and isinstance(payload, payload_builder.PayloadBuild):
                        group = next((items for items in schema_catalog.fill_groups(section)
                                      if names[0] in items), names)
                        looked = [name for name in needed if name in group]
                        noted = [name for name, _note in small]
                        # CHANGED (2026-11-14, sections in parallel): the
                        # first draft step waits until each earlier agent
                        # ends, so the drafts and the second looks keep the
                        # agent order.
                        if gates is not None and number == 1:
                            gates.wait_for_drafts(section)
                        if draft_step(survey, payload, section, state=state,
                                      variables=variables, names=looked, noted=noted,
                                      column_loader=held["columns"], screen=screen):
                            # CHANGED (2026-10-28, second look): the user
                            # lens and the second look of this fill, before
                            # the next fill or agent (look_after).
                            look_after(looked, found, noted)
                for variable, note in small:
                    # CHANGED (2026-10-30, card issue): an error of the fill of
                    # one variable with a note gives its issue card, which
                    # shows at its place in the cards, and the next fill
                    # runs. Before, it stopped the agent.
                    try:
                        fill_and_mark([variable], note, found)
                    except Exception as error:  # noqa: BLE001 - the card shows the issue
                        if stops_run(error) or issue_card(variable, error) is None:
                            raise
        if phase == FILLS:
            # CHANGED (2026-10-26, cards at the end): the open variables
            # of this agent are open for the later agents, because their
            # cards come first. A variable whose card waits for a parent is
            # not open, as in the pre-pass, where the wait goes down the
            # chain. The cards wait for the phase CARDS. Before, only an
            # open variable with a proposal counted, so the dependents of a
            # failed fill, a "no source" card or an unclear key waited, also
            # after [s] on that card gave an approval. Owner, 2026-10-26:
            # "The stale benchmarks need to be updated".
            if gates is None:
                state.open_earlier |= {name for name in variables
                                       if name in open_names
                                       and _origin(state_of(name)[0]) != WAITS_FOR}
            state.filled[section] = (
                payload, {key: value for key, value in held.items()
                          if key != "columns"}, set(fresh))
            return FILLED
        return card_pass()
    finally:
        # CHANGED (2026-11-21, the next card in the background): an early
        # result does not go to another agent or to a later run.
        if early is not None:
            early.drop()
        live.close()


def replay_earlier(
    survey: Path,
    section: str,
    *,
    state: RunState,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    note: Callable[[str], None] | None = None,
) -> None:
    """Rebuild the approved columns of the agents before one agent (free).

    CHANGED (2026-11-12, saved approved values): ``note`` gets the dim line
    of a values file that code could not write (approved_columns.adopt).

    Added (2026-09-30, B1 run loop). The one-agent command (``--section``)
    needs the approved results of the earlier agents, for example lstatus
    for JOB. It loads their current payloads and never builds one. It
    writes nothing. A variable of an earlier agent whose payload does not
    load, or whose replay fails, counts as not approved.
    """
    store = state.approved
    loaders: dict[str, Callable[[], Mapping[str, Any]]] = {}

    def loaded(code: str, variables: tuple[str, ...]):
        try:
            found = payload_builder.load_current_payload(
                survey, confirmation=confirmation, section=code)
        except payload_builder.PayloadBuildError:
            return None
        return found if tuple(found.task_paths) == variables else None

    # CHANGED (2026-10-05, option B): every variable of an agent replays
    # from the payload of its agent; lstatus replayed from the LAB payload.
    for agent in schema_catalog.AGENTS:
        if agent.code == section:
            return
        own = loaded(agent.code, payload_variables(agent.code))
        for variable in agent.variables:
            payload = own
            if payload is None or variable in store:
                continue
            key = json.dumps(payload.input_revision, sort_keys=True)
            loader = loaders.setdefault(key, run_common._column_loader(payload))
            try:
                attempt = run_common._current_attempt(survey, payload,
                                                      variable=variable)
                if attempt is None:
                    continue
                # CHANGED (2026-10-26, set to missing): a card set to
                # missing gives its all-missing column.
                if not adopt_missing(store, attempt):
                    approved_columns.adopt(
                        survey, payload, attempt, store=store,
                        section=agent.code, column_loader=loader, note=note)
                if variable in store:
                    state.payloads[variable] = payload
                    state.payload_sections[variable] = agent.code
            except (run_common.RunError,
                    proposal_review.ProposalReviewError,
                    section_session.SectionSessionError, OSError, ValueError):
                continue


def replay_saved(
    survey: Path, *, state: RunState,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    codes: Sequence[str] | None = None,
    note: Callable[[str], None] | None = None,
) -> None:
    """Reuse current approvals across a tier run and ordinary section runs.

    The current variable pointer chooses its payload; an older approval is
    never resurrected. Replaying in the usual variable order supplies the
    reviewed parents before their children, without a model call.

    CHANGED (2026-11-12, saved approved values): the text said "without a
    model call or a write". approved_columns.adopt now writes the values
    file of a variable that has no file of this approval. It writes no
    other file. ``note`` gets the dim line of a values file that code could
    not write.
    """
    import run_selection

    available: dict[str, Any] = {}
    for code in codes or (*schema_catalog.AGENT_CODES, "TIER1"):
        try:
            found = payload_builder.load_current_payload(
                survey, section=code, confirmation=confirmation)
            if tuple(found.task_paths) == tuple(run_selection.agent_for(code).variables):
                available[code] = found
        except payload_builder.PayloadBuildError:
            continue
    loaders: dict[str, Callable] = {}
    pending = []
    for agent in schema_catalog.AGENTS:
        for variable in agent.variables:
            if variable in state.approved:
                continue
            for code in (agent.code, "TIER1"):
                payload = available.get(code)
                if payload is None or variable not in payload.task_paths:
                    continue
                try:
                    attempt = run_common._current_attempt(survey, payload, variable=variable)
                    if attempt is None:
                        continue
                    # CHANGED (2026-10-26, set to missing): a card set to
                    # missing gives its all-missing column at once; it reads
                    # no parent.
                    if adopt_missing(state.approved, attempt):
                        state.payloads[variable] = payload
                        state.payload_sections[variable] = code
                        break
                    if approved_columns.approval_identity(attempt) is not None:
                        proposal = run_common._read_json(attempt / "proposal.json",
                                                         "approved proposal")
                        pending.append((variable, payload, attempt, code, proposal))
                    break
                except (run_common.RunError, proposal_review.ProposalReviewError,
                        section_session.SectionSessionError, OSError, ValueError):
                    continue
    # A tier proposal may name a parent from a later ordinary section.
    # Retry only waiting children after a new parent enters the store.
    while pending:
        waiting = []
        added = False
        for variable, payload, attempt, code, proposal in pending:
            if state.approved.missing(variable, proposal):
                waiting.append((variable, payload, attempt, code, proposal))
                continue
            try:
                if payload.revision not in loaders:
                    loaders[payload.revision] = run_common._column_loader(payload)
                approved_columns.adopt(survey, payload, attempt,
                                       store=state.approved, section=code,
                                       column_loader=loaders[payload.revision],
                                       note=note)
                if variable in state.approved:
                    state.payloads[variable] = payload
                    state.payload_sections[variable] = code
                    added = True
            except (run_common.RunError, proposal_review.ProposalReviewError,
                    section_session.SectionSessionError, OSError, ValueError):
                continue
        if not added:
            break
        pending = waiting


# CHANGED (2026-10-27, check audit): the section run has the switch that
# leaves an unreadable questionnaire PDF out of the manifest. Prep keeps the
# error (payload_builder._LEAVE_OUT_UNREADABLE). run_agent has no switch of
# its own, because only this run and survey_run.run call it.
@payload_builder.leaving_out_unreadable()
def run(
    survey_dir: Path | str,
    *,
    section: str,
    screen: plan_page.Screen | None = None,
    say: Callable[[str], None] = print,
    ask: Callable[[str], str | None] | None = None,
    runner_factory: Callable | None = None,
    confirmation: plan_choices.DatasetConfirmation | None = None,
    start: Any = None,
    with_prerequisites: bool = False,
    **injectables: Any,
) -> int:
    """Run or resume one agent (``--section <code>``). The return value is
    the exit code: 0 when every variable has a decision, 2 for a paused
    review, 1 for a safe failure and 130 after a Ctrl-C.

    CHANGED (2026-09-30, B1 run loop): the body is run_agent(), which the
    whole run also uses. ``injectables`` are the keyword injectables of
    run_agent().

    CHANGED (2026-10-01, B4a items 1 to 3): ``start`` is the start check of
    the command (run_start.StartCheck). A gateway error prints one flag
    line that names the agent, the step and the status, and returns 1."""
    section = str(section).upper()
    survey = Path(survey_dir).resolve()
    screen = screen or plan_page.Screen(say=say, ask=ask)
    if section not in (*SECTIONS, "TIER1"):
        screen.mark("fail", f"The section run supports {', '.join(SECTIONS)} only.",
                    whole=True)
        return 1
    state = RunState()
    state.rebuild = start.rebuild if start is not None else None
    state.resume = start.scan if start is not None else None
    # CHANGED (2026-10-03, retry question): state.retry holds the agent of a
    # yes to the retry question.
    state.retry = frozenset(getattr(start, "retry", None) or ())
    # CHANGED (2026-10-16, resume change): the agents whose saved work the
    # run keeps, after a yes to the resume question.
    state.carry = frozenset(getattr(start, "carry", None) or ())
    state.old_rules = frozenset(getattr(start, "old_rules", None) or ())
    selected: Sequence[str] | None = None
    try:
        # CHANGED (2026-09-30, B1 run loop): the approved results of the
        # earlier agents, for free and with no write (spec R5).
        if with_prerequisites or section == "TIER1":
            import run_selection

            replay_saved(survey, state=state, confirmation=confirmation,
                         note=screen.dim)
            selection = run_selection.plan(
                tier=1 if section == "TIER1" else None,
                section=None if section == "TIER1" else section,
                approved=state.approved.complete())
            selected = selection.variables
            result = "done"
            for group in selection.groups:
                if group.prerequisite:
                    screen.dim("Required first: " + ", ".join(group.variables) + ".")
                # CHANGED (2026-10-27, check audit): an error inside a
                # prerequisite agent gives its open variables unresolved
                # cards (agent_failed), and the run goes on with the next
                # group. Owner, 2026-10-26: "Stop being so anal".
                # CHANGED (2026-10-28, the section run): the error of the last
                # group does the same, as in the whole run. It ended the run
                # with the FAIL line and gave its open variables no card. A
                # gateway error and a Ctrl-C still stop the run.
                try:
                    result = run_agent(
                        survey, group.section, screen=screen, state=state,
                        active_variables=group.variables, confirmation=confirmation,
                        runner_factory=runner_factory, **injectables)
                except RebuildNotConfirmed:
                    raise
                except Exception as error:  # noqa: BLE001 - one group, then go on
                    if section_session.gateway_fault(error) is not None:
                        raise
                    agent_failed(screen, survey, state, group.section, error,
                                 run=group.section,
                                 last=group is selection.groups[-1])
                    result = "done"
                    continue
                if result == "paused":
                    break
        else:
            replay_earlier(survey, section, state=state, confirmation=confirmation,
                           note=screen.dim)
            result = run_agent(survey, section, screen=screen, state=state,
                               confirmation=confirmation,
                               runner_factory=runner_factory, **injectables)
        # CHANGED (2026-10-20, the earlier decisions): the list of the
        # cards that an earlier run decided, at the end of a run with no
        # pause (earlier_review).
        # CHANGED (2026-10-28, the section run): section_end gives the count
        # line of the code approvals before that list, and the question of a
        # review after it when the line showed. The run called
        # earlier_review only, so a code approval of an earlier whole run had
        # no line and no way to open it.
        if result != "paused":
            result = section_end(screen, state)
        if result == "paused":
            screen.dim(f"The {section} review is waiting for your "
                       "decision. Run the command again to resume.")
            end_line(screen, survey, section, state, selected=selected)
            return REVIEW_PENDING
        end_line(screen, survey, section, state, selected=selected)
        return 0
    except KeyboardInterrupt:
        if screen.asking:
            screen.end_prompt_line()
        screen.mark("flag", f"The {section} run was interrupted. Its completed "
                    "work was kept.", whole=True)
        return INTERRUPTED
    except RebuildNotConfirmed as error:
        # CHANGED (2026-10-27, check audit): the answer stop of the resume
        # question during the run (ask_midrun). The question printed its stop
        # line, and the saved work stays.
        stop_lines(screen, error)
        return 0 if error.asked else 1
    except Exception as error:  # the command must never print a false completion
        # CHANGED (2026-10-01, B4a item 2): a gateway error is an
        # interruption, not a failure of the model (decision D6).
        stop = gateway_stop_text(state, error)
        if stop is not None:
            if screen.asking:
                screen.end_prompt_line()
            screen.asking = False
            screen.mark("flag", stop, whole=True)
            return 1
        screen.mark("fail", run_common._safe_error(error, run=section),
                    whole=True)
        if state.attempt is not None:
            screen.dim(f"Saved work: {run_common._durable(state.attempt)}")
        screen.dim(f"The {section} run stopped safely before review was completed.")
        return 1
