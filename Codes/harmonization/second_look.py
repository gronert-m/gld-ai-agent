"""The user lens and the second look after each fill.

Added (2026-10-28, second look). Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Ok so all defaults, with the caveat that some of them are
more general than you made it sound. The literacy is just an example, like
an agent who uses common sense and practical information about the country,
and does a check of the fill agents responses rather than something specific
to literacy." The design is gld-designs/second-look/DESIGN-2.md with the
owner's answers of 2026-10-28. draft_results.py is its first step (the
draft results and the triggers of code). This module is the rest of the
minimum version.

The parts of this module:

* ``Lens`` is the user lens: one short session after each fill, with no
  document. It reads the draft results of every variable of the agent, the
  GLD labels, the ILOSTAT rows with their year and the observed codes that
  the fill sent to missing. It judges each variable of the fill as an
  economist who uses the data and knows the country, and it answers with
  one call of flag_results. It has at most LENS_REQUESTS requests: one
  answer and one repair of a bad answer.
* ``SecondLookSession`` is one fill session for each fill, on all the
  variables that the lens or a trigger of code flagged. It gets the fill
  opening for those variables, the part ``second_look``, the fill tools
  with no WDI figure, submit with reason_for_change, repair, and
  keep_proposal. Code runs the draft of an accepted proposal at once, and
  the submit reply gives the new shares, the new gap and the total check.
  It has the fill limit of its agent and the stop after 3 requests with no
  progress. It approves nothing and sets no person mark.
* ``after_fill`` runs both after one fill of the run (section_run.run_agent)
  and writes the records: a new attempt for each changed variable, the
  record second-look.json (proposal_review.SECOND_LOOK_FILE) for the card,
  and one card-log event for each flagged variable.

The three fill rules that refused a proposal (the route rules, the
one-question rule and the question-required rule) are flags for every fill
since the check audit (proposal_transport._record_fill_flags), so the second
look reuses them with no code of its own. A schema type fault still gets a
refusal.

No text of this module holds a value of one person. The lens and the
opening hold codes, labels, counts and shares, and a code with fewer than
MIN_PEOPLE people has no count and no share.

CHANGED (2026-10-28, second look follow-up): the submit and the keep take
the optional field ``recreated`` (step 2 of an ILOSTAT gap), and
second-look.json keeps it. A metadata item counts as a citation. A submit or
a repair after a keep is refused. The repair of an implied answer gets the
note of the implied value. The card lines and the screen lines use short
plain words. Owner, 2026-10-28: "Avoid ai sounding comments or prose."
"""
from __future__ import annotations

from collections import Counter
import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Mapping, Sequence
import uuid

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import approved_columns  # noqa: E402
import benchmark_tools  # noqa: E402
import benchmarks  # noqa: E402
import card_log  # noqa: E402
import checker_layer  # noqa: E402
import draft_results  # noqa: E402
import ilo_approach  # noqa: E402 - Added (2026-11-14, ILO approach)
import proposal_executor  # noqa: E402
import proposal_review  # noqa: E402
import proposal_runtime  # noqa: E402
import proposal_transport  # noqa: E402
import questionnaire_extract  # noqa: E402
import readiness_chat  # noqa: E402
import run_common  # noqa: E402
import section_session  # noqa: E402
import session_limits  # noqa: E402
import source_labels  # noqa: E402
import stored_compare  # noqa: E402
import talk_transcript  # noqa: E402 - Added (2026-11-12, session record)

# The names of the two sessions, their message types and their tools.
LENS_AGENT = "user-lens"
LOOK_AGENT = "second-look"
LENS_TASK = "user_lens_task"
LOOK_TASK = "second_look_task"
LENS_TOOL = "flag_results"
KEEP_TOOL = "keep_proposal"
SUBMIT_TOOL = proposal_transport.TOOL_NAME
REPAIR_TOOL = proposal_transport.REPAIR_TOOL_NAME
LENS_PROMPT = HERE / "prompts" / "second-look-lens.md"
LOOK_PROMPT = HERE / "prompts" / "second-look.md"
LENS_REQUESTS = session_limits.LENS_REQUESTS
MIN_PEOPLE = draft_results.MIN_PEOPLE
# The longest reason of a lens flag and of a keep, and of a change.
MAX_REASON = 300
MAX_CHANGE = 600
# The run stops the lens and the second looks after this many sessions in a
# row with no answer.
STOP_AFTER = 3
# The most codes to missing of one variable that the lens and the opening
# list. A longer list names how many more codes there are.
MAX_CODES = 50
RECORD_FILE = proposal_review.SECOND_LOOK_FILE
# The trigger of the user lens (the triggers of code are in draft_results).
LENS = "user_lens"
# The kinds of cause of a change and of a keep.
VALID_INCLUSION = "valid_inclusion"
IMPLIED_ANSWER = "implied_answer"
OTHER_FAULT = "other_fault"
DEFINITION = "assumption_or_definition"
TOTAL_GAP = "total_gap"
TRUE_RESULT = "true_result"
NO_FIX = "no_fix"
SUBMIT_CAUSES = (VALID_INCLUSION, IMPLIED_ANSWER, OTHER_FAULT)
KEEP_CAUSES = (DEFINITION, TOTAL_GAP, TRUE_RESULT, NO_FIX)
# The outcomes of one flagged variable (proposal_review reads them).
CHANGED = proposal_review.SECOND_LOOK_CHANGED
KEPT = proposal_review.SECOND_LOOK_KEPT
STOPPED = proposal_review.SECOND_LOOK_STOPPED
# The evidence kinds that cite a question, a page or a data fact. An item of
# another kind cites one only with a page.
# CHANGED (2026-10-28, second look follow-up): "metadata" counts, as it does
# for a document citation of schema_catalog. A changed part that cited only
# a metadata item got the flag "cites no question or data fact".
CITED_KINDS = frozenset({"questionnaire", "codebook", "survey_document", "metadata",
                         "profile"})
# The fixed words. They name no person and no value.
NO_ROWS = "no ILOSTAT rows in this run"
NO_SERIES = "no stored ILOSTAT series for this variable"
WDI_REFUSED = ("This session uses no WDI figure. Look up an ILOSTAT series, for "
               "example ILOSTAT:unemployment_rate or POP_XWAP_SEX_AGE_NB_A.")
WDI_ANSWER = ("The answer came from WDI, and this session uses no WDI figure. "
              "Use the ILOSTAT rows of the first message.")
REASON_SHORT = "Give a reason in plain words."
REASON_LONG = "The reason has {count} characters. Give at most {limit}."
# CHANGED (2026-11-04, benchmark weights): RECREATED_LONG is gone. The
# field recreated names a share now, and its schema holds the limit of the
# way (RECREATED_FIELD).
CAUSE_UNKNOWN = "Give cause_kind, one of: {names}."
ALREADY_CLOSED = "This variable already has a proposal or a keep."
NOT_IN_BATCH = "This variable is not in this batch."
YEAR_LINE = ("{year}. The limit is {limit} points: {base} at the survey year and {step} "
             "for each year of distance.")
SURVEY_YEAR = "the survey year"
# The do-file note that code adds when the second look keeps a coding for an
# assumption or a definition of ILOSTAT, and the note of an implied answer
# when the proposal adds none. They name no agent and no person.
# CHANGED (2026-10-28, second look): the notes read like a harmonizer's own
# notes. Owner, 2026-10-28: "Avoid ai sounding comments or prose."
DEFINITION_NOTE = ("Differs from the ILOSTAT figure for {year} because of a difference "
                   "in definitions or assumptions: {reason}")
DEFINITION_PLAIN = ("Differs from published figures because of a difference in "
                    "definitions or assumptions: {reason}")
IMPLIED_NOTE = "Coded from the skip pattern, not from an answer: {reason}"
NOTE_EVIDENCE = "the questions of the survey and the ILOSTAT definition"
IMPLIED_EVIDENCE = "the skip of the questionnaire and the count of the people that it skips"
# CHANGED (2026-10-28, second look follow-up): the card lines and the screen
# lines below use short plain words, as a harmonizer writes them. Owner,
# 2026-10-28: "Avoid ai sounding comments or prose." For example NOTE_FAULT
# said "Code could not add the do-file note of this keep, because the copy of
# the proposal did not pass the check ({error})." and LOOK_FAULT said "{agent}:
# the second look stopped with an error ({error}). The fill's proposals stay.
# The run goes on."
NOTE_FAULT = ("No do-file note for this keep: code could not save the coding with the "
              "note ({error}). [s] can add the note.")
# The screen lines of the run. They follow the style of the fill lines.
LENS_STEP = "user lens"
LOOK_STEP = "second look"
NOTHING_FLAGGED = "{agent} user lens: nothing to look at again"
LENS_NO_ANSWER = "{agent} user lens gave no answer. The run goes on."
FLAGGED_LINE = "{agent} second look on {names}"
LOOK_DONE = "{agent} second look: {changed} changed, {kept} kept"
LOOK_NOTHING = "{agent} second look did not finish ({stop}). The fill's coding stays."
LOOK_FAULT = ("{agent} second look stopped on an error ({error}). The fill's coding "
              "stays, and the run goes on.")
RUN_STOP = ("No more user lens or second look in this run: {reason}. The fills and "
            "the cards go on.")
STOP_NO_ANSWER = f"{STOP_AFTER} sessions in a row gave no answer"
STOP_GATEWAY = "the gateway gave an error ({status})"
STOP_WORDS = {
    "no_progress": "{count} requests in a row made no progress",
    "request_limit": "it used all {limit} requests",
    "ended": "it ended with no change and no keep",
    "error": "it stopped on an error ({error})",
    "interrupted": "the run stopped during it",
}
# The verdict of a second look on an ILOSTAT gap (verdict). The card shows it
# after the first NOTES line.
VERDICT_ALIGNED = "now matches ILOSTAT"
VERDICT_NARROWED = "the gap to ILOSTAT is smaller"
VERDICT_STAYS = "the gap to ILOSTAT stays"
VERDICT_REAL = "a real difference from ILOSTAT"
VERDICT_NO_FIX = "no fix found"
# Added (2026-11-04, benchmark weights): the verdict of a change when no
# weighted comparison ran after it. Before, such a change said "now matches
# ILOSTAT" above "after: no result". Owner, 2026-11-04: "Yes please do the
# weights fix adn the spacing".
VERDICT_NOT_COMPUTED = ("no new comparison: code has no weighted figure of the draft "
                        "after the change")
VERDICT_NO_WEIGHT = ("no new comparison: the weight is missing, so the draft after the "
                     "change has no weighted figure")
# Added (2026-11-04, benchmark weights): the words of a draft with no
# weighted figure, for the lens, the second look and the card lines.
ROWS_NO_WEIGHT = "shares of rows, with no weight"
ROWS_NOTE = ("These shares count rows, with no weight. Do not compare them with a "
             "published figure.")
NO_OURS_WEIGHT = "no figure of ours: {reason}"
# Added (2026-11-04, benchmark weights): the figure of "recreated" comes from
# code (recreated_text), with the weighting of the weighted share tool. The
# model names the share and the way; it never types the figure. Owner,
# 2026-11-04: "Just do the one weighted share tool for the agents."
RECREATED_FORM = ("Give recreated as the share to compute: the variable, the codes, "
                  "the universe (among, age_min, age_max, sex) and the way in one line. "
                  "Code computes the figure with the weight. Do not type the figure.")
RECREATED_WORDS = "{percent}% {words}, with {weight}. Way: {way}"
# Added (2026-11-14, ILO approach): the refusal of a field ilo_approach that
# does not have its form.
ILO_FORM = ("Give ilo_approach as words (the approach), patch (a patch of the fill's "
            "proposal) and not_used (the GLD rule or the question that it goes "
            "against). Code computes every figure. Do not type a figure.")
RECREATED_NONE = "no weighted figure ({reason}). Way: {way}"
# Added (2026-11-14, lstatus candidates): the two tools of the codings of
# lstatus. test_coding runs one coding in memory, and use_coding submits the
# closest defensible coding. Owner, 2026-11-13: "whichever one of those can
# replicate the closest should be used".
TEST_TOOL = "test_coding"
USE_TOOL = "use_coding"
CODING_FORM = ("Give test_coding as variable, words, reason, defensible, own_use_work and "
               "patch (a patch of the fill's proposal). Give against when the coding is "
               "not defensible. Code computes every figure. Do not type a figure.")
AGAINST_MISSING = ("A coding that is not defensible needs against: the GLD rule or the "
                   "question that it goes against.")
CODING_LIMIT = ("Code tests at most {limit} codings of {variable}. Use or keep one of the "
                "codings that you tested.")
NOT_TESTED = "Test the codings of {variable} with test_coding before you use one."
USE_FORM = "Give use_coding as variable and number, the number of a tested coding."
NOT_CLOSEST = ("Coding {number} is not the closest defensible coding. The closest is "
               "coding {winner}.")
NO_CLOSEST = ("No tested coding of {variable} is defensible with figures. Keep the "
              "proposal with keep_proposal.")
FILL_USED = "Coding 0 is the coding of the fill. Keep it with keep_proposal."
USE_FIRST = ("You tested codings of {variable}. Use the closest coding with use_coding, "
             "or keep the proposal with keep_proposal.")
FILL_REASON = "The proposal of the fill."
ICLS_19 = "ICLS-19"


class SecondLookError(RuntimeError):
    """A part of the second look cannot run. The message names no value."""


# The runner builder of the gateway, as this module finds it at its import.
_GATEWAY_BUILD = readiness_chat.build_runner


def offered(runner_factory: Any) -> bool:
    """True when the run may start the user lens and the second look.

    The gateway runner of a real run answers every session: the run then
    has no ``runner_factory``, and readiness_chat.build_runner is the
    builder of the gateway. A scripted runner of a test answers only the
    sessions that it knows, so the second look runs with it only when the
    factory, or the builder that a test puts in place of the gateway, says
    that it knows them (the attribute ``second_look`` True). So the
    whole-run tests of before keep their requests and their lines."""
    if runner_factory is None:
        build = readiness_chat.build_runner
        return build is _GATEWAY_BUILD or getattr(build, "second_look", False) is True
    return getattr(runner_factory, "second_look", False) is True


@dataclass
class RunLooks:
    """The state of the lens and the second looks in one run.

    ``stopped`` holds the reason of the stop for the rest of the run, or
    None. ``misses`` counts the sessions in a row with no answer."""

    stopped: str | None = None
    misses: int = 0
    sessions: list[dict[str, Any]] = field(default_factory=list)
    # True after the flag line of the stop of the run (_stop_line).
    said: bool = False

    def answered(self, yes: bool) -> None:
        self.misses = 0 if yes else self.misses + 1
        if self.misses >= STOP_AFTER and self.stopped is None:
            self.stopped = STOP_NO_ANSWER


# ---------------------------------------------------------------------------
# the views of a draft result (the lens, the opening and the submit reply)
# ---------------------------------------------------------------------------


def _knowledge(variable: str) -> Mapping[str, Any]:
    record = checker_layer.contract(variable) or {}
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    return knowledge if isinstance(knowledge, Mapping) else {}


def gld_codes(variable: str) -> list[dict[str, Any]]:
    """The GLD codes and labels of the contract, in their order."""
    found = []
    for item in _knowledge(variable).get("value_labels") or []:
        if isinstance(item, Mapping) and "value" in item:
            found.append({"code": item["value"], "label": str(item.get("label") or "")})
    return found


def year_line(used: Any, survey_year: Any) -> str | None:
    """"2023, 1 year before the survey. The limit is 1.3 points: ..." for
    the year of one ILOSTAT rate, or None for a year out of the window."""
    limit = stored_compare.year_limit(used, survey_year)
    if limit is None:
        return None
    flag = benchmark_tools.year_flag(used, survey_year) or f"{used}, {SURVEY_YEAR}"
    return YEAR_LINE.format(year=flag, limit=f"{limit:.1f}",
                            base=f"{stored_compare.SHARE_LIMIT:.1f}",
                            step=f"{stored_compare.YEAR_STEP:.1f}")


def _rate_row(variable: str, key: Any, label: Any, ours: Any, published: Any,
              used: Any, survey_year: Any) -> dict[str, Any]:
    row = {"kind": "rate", "key": key, "label": label, "ours": ours,
           "ilostat": published, "year": used,
           "distance": stored_compare.year_distance(used, survey_year)}
    if variable in draft_results.TRIGGER_VARIABLES:
        row["limit"] = stored_compare.year_limit(used, survey_year)
        row["year_line"] = year_line(used, survey_year)
    return row


def ilostat_view(variable: str, record: Mapping[str, Any]) -> dict[str, Any] | None:
    """The stored ILOSTAT rows of one draft record, with their year, the
    limit and the year line of each rate, or None when the record holds no
    ILOSTAT part. Each figure of ours is the figure of the record, so a
    small group has none."""
    part = record.get("ilostat")
    if not isinstance(part, Mapping):
        return None
    if not part.get("held"):
        return {"rows": [], "line": NO_SERIES}
    survey_year = part.get("survey_year")
    rows: list[dict[str, Any]] = []
    counts = part.get("counts")
    if isinstance(counts, Mapping):
        used = counts.get("year")
        for share in counts.get("shares") or []:
            rows.append(_rate_row(variable, share.get("key"), share.get("label"),
                                  share.get("ours"), share.get("ilo"), used, survey_year))
        total = counts.get("total") if isinstance(counts.get("total"), Mapping) else {}
        rows.append({"kind": "count", "key": "total", "label": counts.get("total_label"),
                     "ours": total.get("ours"), "ilostat": total.get("ilo"), "year": used})
        for row in counts.get("rows") or []:
            rows.append({"kind": "count", "key": row.get("key"), "label": row.get("label"),
                         "ours": row.get("ours"), "ilostat": row.get("ilo"), "year": used})
    for group in part.get("groups") or []:
        if group.get("counts"):
            continue
        for row in group.get("rows") or []:
            rows.append(_rate_row(variable, row.get("key"), row.get("label"),
                                  row.get("ours"), row.get("published"),
                                  group.get("year"), survey_year))
    view: dict[str, Any] = {"rows": rows, "gaps": list(part.get("gaps") or [])}
    if part.get("missing"):
        view["missing"] = list(part["missing"])
    # CHANGED (2026-11-04, benchmark weights): a part with no weighted figure
    # says why, in plain words, next to its rows. Each figure of ours is then
    # None, and the ILOSTAT figures stay.
    if part.get("weight") in draft_results.UNWEIGHTED:
        view["weight"] = part["weight"]
        reason = part.get("ours_note") or draft_results.WORDS["no_weight"]
        view["line"] = NO_OURS_WEIGHT.format(reason=str(reason))
    # CHANGED (2026-11-04, check round 1): a weight that is blank in part of
    # the rows gives the count of those rows, as the card flags it. The
    # weighted figures of ours leave those rows out, and that can cause an
    # ILOSTAT gap, so the lens and the second look see the count. Owner,
    # 2026-11-04: "Yes please do the weights fix adn the spacing".
    blank = part.get("weight_blank_rows")
    if isinstance(blank, int) and not isinstance(blank, bool) and blank > 0:
        view["weight_blank_rows"] = blank
        view["weight_flag"] = benchmark_tools.weight_part_words(blank)
    return view


def result_view(variable: str, record: Mapping[str, Any] | None) -> dict[str, Any]:
    """The draft result of one variable for a model: the status, the
    numbers of the summary, the GLD codes, the ILOSTAT rows and the total
    checks. It holds codes, labels, counts, shares and fixed words only."""
    record = record or {}
    view: dict[str, Any] = {"variable": variable,
                            "label": _knowledge(variable).get("canonical_label"),
                            "status": record.get("status")}
    if record.get("reason"):
        view["reason"] = record["reason"]
    if record.get("skip"):
        view["skip"] = draft_results.WORDS.get(record["skip"], record["skip"])
    codes = gld_codes(variable)
    if codes:
        view["gld_codes"] = codes
    if isinstance(record.get("summary"), Mapping):
        view["result"] = copy.deepcopy(dict(record["summary"]))
        # CHANGED (2026-11-04, benchmark weights): the shares of a summary
        # with no weight count rows. The view says so in plain words.
        if view["result"].get("weight") in draft_results.UNWEIGHTED:
            view["result"]["weight_note"] = ROWS_NOTE
            if view["result"].get("weight") == draft_results.BLANK_WEIGHT:
                view["result"]["weight_note"] += " " + benchmark_tools.WEIGHT_BLANK
    found = ilostat_view(variable, record)
    if found is not None:
        view["ilostat"] = found
    if record.get("totals"):
        view["total_checks"] = copy.deepcopy(list(record["totals"]))
    return view


def _proposal_of(attempt: Path | None) -> dict[str, Any] | None:
    """The saved proposal of an attempt, or None."""
    if attempt is None or not (attempt / "proposal.json").is_file():
        return None
    try:
        found = run_common._read_json(attempt / "proposal.json", "proposal")
    except run_common.RunError:
        return None
    return found if isinstance(found.get("construction"), Mapping) else found


def codes_to_missing(proposal: Mapping[str, Any] | None, columns: Mapping[str, Any],
                     profiles: Any, mask: Sequence[bool] | None) -> list[dict[str, Any]]:
    """The observed source codes that a recode sends to missing, for the
    lens to judge (the owner's default: the lens judges each observed code
    that the fill sends to missing).

    Only a recode of one source column counts: a code that no mapping row
    lists, or a row with no target. A code is named only when the
    categorical profile lists it, with its label, so no raw value of a
    column with no listed codes leaves the data. The count of people is
    shown only for MIN_PEOPLE people or more. ``mask`` keeps the people of
    the universe of the variable."""
    construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
    if not isinstance(construction, Mapping) \
            or construction.get("strategy") != "recode_or_standardize" \
            or construction.get("operation") is not None \
            or construction.get("unmapped") == "preserve_nonmissing_source":
        return []
    source = construction.get("source_id")
    values = columns.get(source) if isinstance(source, str) else None
    if values is None:
        return []
    labels = profiles.observed_labels(source) if profiles is not None else None
    kind = getattr(labels, "kind", None)
    listed = set()
    for row in construction.get("mapping") or []:
        if not isinstance(row, Mapping) or row.get("target") is None:
            continue
        for code in row.get("source_codes") or []:
            listed.add(source_labels.stored_key(code, kind))
    counts: Counter = Counter()
    other = 0
    for index, value in enumerate(values):
        if mask is not None and index < len(mask) and not mask[index]:
            continue
        if value is None or checker_layer.stata_missing(value) \
                or (isinstance(value, str) and not value.strip()):
            continue
        key = source_labels.stored_key(value, kind)
        if key in listed:
            continue
        if labels is not None and key in labels:
            counts[key] += 1
        else:
            other += 1
    found = []
    for key, people in sorted(counts.items(), key=lambda item: (-item[1], item[0])):
        found.append({"source": source, "code": key, "label": labels.get(key) or "",
                      "people": people if people >= MIN_PEOPLE else None})
    if len(found) > MAX_CODES:
        more = len(found) - MAX_CODES
        found = found[:MAX_CODES] + [{"source": source, "more_codes": more}]
    if other:
        found.append({"source": source, "codes_not_listed": True,
                      "people": other if other >= MIN_PEOPLE else None})
    return found


# ---------------------------------------------------------------------------
# the words of the card (second-look.json)
# ---------------------------------------------------------------------------


def _number(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "-"
    return f"{value:,}" if isinstance(value, int) else f"{value:.1f}"


def gap_words(row: Mapping[str, Any]) -> str:
    """One gap row of a trigger in plain words, with no figure of ours when
    code hides it."""
    # CHANGED (2026-10-28, second look follow-up): shorter words. A rate said
    # "<label> is 16.7, and ILOSTAT 2024 gives 33.3. The gap of -16.7 points
    # is above the limit of 0.3 points."
    label = str(row.get("label") or row.get("key") or "a row")
    year = row.get("year")
    if row.get("kind") == "count":
        if row.get("hidden"):
            return (f"{label}: ours is {row.get('direction')} ILOSTAT {year} by more "
                    f"than {stored_compare.COUNT_LIMIT:g}%.")
        percent = row.get("percent")
        side = "below" if isinstance(percent, (int, float)) and percent < 0 else "above"
        size = abs(percent) if isinstance(percent, (int, float)) else 0.0
        return (f"{label}: ours is {size:.1f}% {side} ILOSTAT {year} "
                f"(limit {stored_compare.COUNT_LIMIT:g}%).")
    limit = row.get("limit")
    limit_text = f"{limit:.1f}" if isinstance(limit, (int, float)) else "-"
    if row.get("hidden"):
        return (f"{label}: ours is {row.get('direction')} ILOSTAT {year} "
                f"({_number(row.get('ilostat'))}) by more than {limit_text} points.")
    return (f"{label} is {_number(row.get('ours'))} against {_number(row.get('ilostat'))} "
            f"in ILOSTAT {year}, a gap of {row.get('gap'):+.1f} points (limit "
            f"{limit_text}).")


def found_words(triggers: Sequence[Mapping[str, Any]]) -> list[str]:
    """What the triggers found, one text for each trigger."""
    found = []
    for item in triggers:
        kind = item.get("kind")
        if kind == LENS:
            found.append(str(item.get("reason") or ""))
        elif kind == draft_results.NO_PROPOSAL:
            found.append(str(item.get("reason") or draft_results.WORDS["no_proposal"]))
        elif kind == draft_results.NO_VALUE:
            found.append(f"the draft gives no value to {item.get('universe')}")
        elif kind == draft_results.ILOSTAT_GAP:
            found.append(" ".join(gap_words(row) for row in item.get("rows") or []))
    return [text for text in found if text.strip()]


def total_words(check: Mapping[str, Any]) -> str:
    """One total check in plain words, with our count only when the check
    shows it."""
    # CHANGED (2026-10-28, second look follow-up): shorter words, with our
    # count first. An equal check said "our people aged 15 and older
    # (400,000) equal the ILOSTAT population aged 15 and older of 2024
    # (400,000) within 0.1%".
    year = check.get("year")
    status = check.get("status")
    ours, ilostat = check.get("ours"), check.get("ilostat")
    shown = isinstance(ours, int) and isinstance(ilostat, int)
    cause = "so the weights or the ages may explain the gap"
    who = "the people aged 15 and older"
    if status == "equal":
        if shown:
            return (f"{ours:,} people aged 15 and older in ours and {ilostat:,} in "
                    f"ILOSTAT {year}, equal within 0.1%")
        return f"ours and ILOSTAT {year} are equal within 0.1% for {who}"
    if status == "different":
        percent = check.get("percent")
        if shown and isinstance(percent, (int, float)):
            side = "below" if percent < 0 else "above"
            return (f"{ours:,} people aged 15 and older in ours and {ilostat:,} in "
                    f"ILOSTAT {year}: ours is {abs(percent):.2f}% {side}, {cause}")
        return f"ours and ILOSTAT {year} differ by more than 0.1% for {who}, {cause}"
    # CHANGED (2026-11-04, benchmark weights): a weight that is blank in
    # every row gives the one message of every screen.
    if status == "blank_weight":
        return (f"code cannot compare ours with ILOSTAT {year} for {who}. "
                f"{benchmark_tools.WEIGHT_BLANK}")
    reason = {"no_weight": "the weight has no draft or approval",
              "no_age": "age has no draft or approval",
              "no_population": "the stored ILOSTAT data has no population for that year",
              "small": "fewer than 30 people are aged 15 or older"}.get(
                  status, "the reason is not known")
    return f"code cannot compare ours with ILOSTAT {year} for {who}, because {reason}"


def summary_words(summary: Mapping[str, Any] | None) -> str:
    """The numbers of one draft summary in one line: the share of each
    shown code, the hidden codes, the share with no value in the universe,
    and the mean of a number."""
    if not isinstance(summary, Mapping):
        return "no result"
    parts = []
    for row in summary.get("codes") or []:
        code = row.get("code")
        label = row.get("label") or ""
        name = f"{code} ({label})" if code is not None and label else str(
            label or code)
        share = row.get("share")
        parts.append(f"{name} {share:.1f}%" if isinstance(share, (int, float)) else name)
    # CHANGED (2026-10-28, second look follow-up): plain words for the hidden
    # codes and the hidden share. They said "N codes of fewer than 30 people
    # together" and "fewer than 30 people of <universe> have no value, or
    # have a value".
    hidden = summary.get("hidden")
    if isinstance(hidden, Mapping) and hidden.get("codes"):
        parts.append(f"{hidden['codes']} codes not shown, to hide counts under "
                     f"{MIN_PEOPLE}")
    if isinstance(summary.get("mean"), (int, float)):
        parts.append(f"mean {summary['mean']:,}")
    text = ", ".join(parts)
    universe = summary.get("universe")
    if isinstance(summary.get("no_value"), (int, float)):
        text += ("; " if text else "") + f"no value for {summary['no_value']:.1f}% of {universe}"
    elif summary.get("no_value_small"):
        text += ("; " if text else "") + (f"the share of {universe} with no value is not "
                                          f"shown, because one side has fewer than "
                                          f"{MIN_PEOPLE} people")
    elif summary.get("status") == "empty":
        text = f"no one in {universe}"
    # CHANGED (2026-11-04, benchmark weights): with no weight, or a weight
    # that is blank in every row, the shares count rows. The line says so
    # first, so no count of rows reads as a share of the population. With a
    # draft or an approved weight, the shares are weighted, as before.
    weight = summary.get("weight")
    if weight in draft_results.UNWEIGHTED:
        text = f"{ROWS_NO_WEIGHT}: {text or 'no code to show'}"
        if weight == draft_results.BLANK_WEIGHT:
            text += f". {benchmark_tools.WEIGHT_BLANK}"
        return text
    return text or "no code to show"


def _compared_keys(part: Mapping[str, Any]) -> set[tuple[str, Any]]:
    """The (kind, key) of each ILOSTAT row of a draft part that code
    compared with a weighted figure of ours: a rate or a count with ours, or
    with ours hidden because its group is small (Added 2026-11-04, benchmark
    weights). A row with no figure of ours for another reason, for example
    a refused share, was not compared."""
    found: set[tuple[str, Any]] = set()
    counts = part.get("counts") if isinstance(part.get("counts"), Mapping) else None
    if counts is not None:
        for share in counts.get("shares") or []:
            if isinstance(share, Mapping) and (share.get("ours") is not None
                                               or share.get("small")):
                found.add(("rate", share.get("key")))
        total = counts.get("total") if isinstance(counts.get("total"), Mapping) else {}
        if total.get("ours") is not None or counts.get("counts_small"):
            for row in counts.get("rows") or []:
                if isinstance(row, Mapping):
                    found.add(("count", row.get("key")))
    for group in part.get("groups") or []:
        for row in group.get("rows") or [] if isinstance(group, Mapping) else []:
            if isinstance(row, Mapping) and (row.get("ours") is not None or row.get("small")):
                found.add(("rate", row.get("key")))
    return found


def _max_gap(rows: Sequence[Mapping[str, Any]]) -> float | None:
    gaps = [abs(row["gap"]) for row in rows
            if row.get("kind") == "rate" and isinstance(row.get("gap"), (int, float))]
    return max(gaps) if gaps else None


def verdict(triggers: Sequence[Mapping[str, Any]], after: Mapping[str, Any] | None,
            *, outcome: str, cause_kind: str | None) -> str | None:
    """The verdict of a second look on an ILOSTAT trigger, or None for a
    second look with no such trigger: VERDICT_ALIGNED, VERDICT_NARROWED or
    VERDICT_STAYS for a change, and VERDICT_REAL or VERDICT_NO_FIX for a
    keep.

    CHANGED (2026-10-28, second look follow-up): the words read as a
    harmonizer's words. They were "aligned with ILOSTAT", "narrowed the gap",
    "the gap stays", "real difference" and "not fixable"."""
    gap = next((item for item in triggers if item.get("kind") == draft_results.ILOSTAT_GAP),
               None)
    if gap is None:
        return None
    if outcome == KEPT:
        return VERDICT_NO_FIX if cause_kind == NO_FIX else VERDICT_REAL
    keys = {(row.get("kind"), row.get("key")) for row in gap.get("rows") or []}
    part = after.get("ilostat") if isinstance(after, Mapping) else None
    # CHANGED (2026-11-04, benchmark weights): a match or a smaller gap needs
    # a weighted comparison after the change. A draft that did not compute,
    # or that has no ILOSTAT part, gives VERDICT_NOT_COMPUTED. A draft with no
    # weight, or a weight that is blank in every row, gives VERDICT_NO_WEIGHT.
    # Before, both said "now matches ILOSTAT".
    if not isinstance(part, Mapping) or not part.get("held"):
        return VERDICT_NOT_COMPUTED
    if part.get("weight") in draft_results.UNWEIGHTED:
        return VERDICT_NO_WEIGHT
    if not keys <= _compared_keys(part):
        return VERDICT_NOT_COMPUTED
    left = [row for row in (part.get("gaps") or [] if isinstance(part, Mapping) else [])
            if (row.get("kind"), row.get("key")) in keys]
    if not left:
        return VERDICT_ALIGNED
    before, now = _max_gap(gap.get("rows") or []), _max_gap(left)
    if before is not None and now is not None and now < before:
        return VERDICT_NARROWED
    return VERDICT_STAYS


def _evidence_cites(proposal: Mapping[str, Any], refs: Any) -> bool:
    """True when one of ``refs`` names an evidence item that cites a
    question, a page or a data fact."""
    items = {item.get("id"): item for item in proposal.get("evidence") or []
             if isinstance(item, Mapping)}
    for ref in refs if isinstance(refs, list) else []:
        item = items.get(ref)
        if not isinstance(item, Mapping):
            continue
        if item.get("kind") in CITED_KINDS or isinstance(item.get("page"), int):
            return True
    return False


def _part_key(part: Any) -> str:
    if not isinstance(part, Mapping):
        return json.dumps(part, sort_keys=True, default=str)
    return json.dumps({key: value for key, value in part.items() if key != "evidence_refs"},
                      sort_keys=True, default=str)


def uncited_parts(old: Mapping[str, Any] | None, new: Mapping[str, Any]) -> list[str]:
    """The changed parts of ``new`` that cite no question, page or data
    fact: each mapping row or route that the fill's proposal ``old`` does
    not hold, or the whole construction when it has no rows. Code checks the
    structure only. The answer is the names of the parts, for example
    "route 2" or "mapping row 1"."""
    construction = new.get("construction") if isinstance(new, Mapping) else None
    if not isinstance(construction, Mapping):
        return []
    held = old.get("construction") if isinstance(old, Mapping) else None
    held = held if isinstance(held, Mapping) else {}
    found = []
    rows_seen = False
    for key, word in (("routes", "route"), ("mapping", "mapping row")):
        rows = construction.get(key)
        if not isinstance(rows, list):
            continue
        rows_seen = True
        before = {_part_key(row) for row in held.get(key) or []}
        for index, row in enumerate(rows, 1):
            if _part_key(row) in before:
                continue
            refs = row.get("evidence_refs") if isinstance(row, Mapping) else None
            if not _evidence_cites(new, refs):
                found.append(f"{word} {index}")
    if not rows_seen and _part_key(construction) != _part_key(held) \
            and not _evidence_cites(new, construction.get("evidence_refs")):
        found.append("the construction")
    return found


# ---------------------------------------------------------------------------
# the user lens
# ---------------------------------------------------------------------------


def lens_schema(judged: Sequence[str]) -> dict[str, Any]:
    """The tool flag_results of the lens."""
    return {
        "name": LENS_TOOL,
        "description": (
            "Flag each result of the variables in judge that no user of the data "
            "would believe for this country and this year, with one line of reason. "
            "Send an empty list when no result is wrong. Call it once."),
        "input_schema": {
            "type": "object",
            "properties": {
                "flags": {
                    "type": "array", "maxItems": max(1, len(judged)),
                    "items": {
                        "type": "object",
                        "properties": {
                            "variable": {"type": "string", "enum": list(judged)},
                            "reason": {"type": "string", "minLength": 1,
                                       "maxLength": MAX_REASON},
                        },
                        "required": ["variable", "reason"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["flags"],
            "additionalProperties": False,
        },
    }


def check_flags(arguments: Any, judged: Sequence[str]) -> dict[str, str]:
    """{variable: reason} of one flag_results call. A fault raises
    SecondLookError with a message that names the fault and no value."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            raise SecondLookError("The arguments are not one JSON object.") from None
    flags = arguments.get("flags") if isinstance(arguments, Mapping) else None
    if not isinstance(flags, list) or set(arguments) - {"flags"}:
        raise SecondLookError("Send one object with the list flags and no other field.")
    found: dict[str, str] = {}
    for item in flags:
        variable = item.get("variable") if isinstance(item, Mapping) else None
        if variable not in judged:
            raise SecondLookError("Name only the variables in judge: "
                                  + ", ".join(judged) + ".")
        if variable in found:
            raise SecondLookError(f"Name {variable} once.")
        reason = item.get("reason")
        text = " ".join(reason.split()) if isinstance(reason, str) else ""
        if not text:
            raise SecondLookError(f"{variable}: " + REASON_SHORT)
        if len(text) > MAX_REASON:
            raise SecondLookError(f"{variable}: " + REASON_LONG.format(
                count=len(text), limit=MAX_REASON))
        found[variable] = text
    return found


class Lens:
    """The user lens of one fill: one session of at most LENS_REQUESTS
    requests with the tool flag_results only, and no document.

    ``part`` is the opening part (lens_part). The answer of run() is
    {variable: reason}, {} for no flag, or None when the lens gave no valid
    answer. A gateway error and a Ctrl-C go up."""

    REQUEST_LIMIT = LENS_REQUESTS

    def __init__(self, *, section: str, part: Mapping[str, Any], judged: Sequence[str],
                 runner_factory: Callable[..., Any] | None, status: Callable[..., None] | None,
                 request_log_path: Path, output_root: Path, batch_id: str,
                 survey_id: str) -> None:
        self.section = section
        self.judged = list(judged)
        self.status = status
        self.flags: dict[str, str] | None = None
        self.requests = 0
        self.tools = [lens_schema(self.judged)]
        self.request_logger = section_session.ValueFreeRequestLog(
            request_log_path, agent=LENS_AGENT, section=section, variable=section,
            attempt_id=batch_id, output_root=output_root)
        self.opening = section_session._canonical_json({
            "message_type": LENS_TASK, "agent": LENS_AGENT, "section": section,
            "request_limit": self.REQUEST_LIMIT, "lens": dict(part)})
        build = runner_factory or readiness_chat.build_runner
        system = LENS_PROMPT.read_text(encoding="utf-8")
        self.runner = section_session.build_signed_in(
            build, self._tell, readiness_chat.start_clock(), "company",
            system, self.tools, self.dispatch,
            observer=self._observe)
        # Added (2026-11-12, session record): every step of the second
        # look goes to its transcript file. It changes no request.
        self.transcript = talk_transcript.record_session(
            self.runner, output_root, agent=LENS_AGENT, session_id=batch_id,
            survey_id=survey_id, section=section, system=system,
            tools=self.tools, prompt_name=LENS_PROMPT.name,
            request_limit=self.REQUEST_LIMIT)
        section_session.set_prompt_cache_key(
            self.runner, section_session.prompt_cache_key(survey_id, f"{section}-lens"))
        section_session.set_server_retries(self.runner, session_limits.SERVER_RETRIES)
        section_session.set_wait_hook(self.runner, self._tell)
        configure = getattr(self.runner, "configure_limits", None)
        if not callable(configure):
            raise SecondLookError("The model runner does not expose the request limit.")
        configure(max_requests=self.REQUEST_LIMIT, should_stop=self.should_stop)

    def _tell(self, **fields: Any) -> None:
        if self.status is None:
            return
        try:
            self.status(**fields)
        except Exception:  # noqa: BLE001 - the live line is only a display
            pass

    def should_stop(self) -> bool:
        return self.flags is not None or self.requests >= self.REQUEST_LIMIT

    def dispatch(self, name: str, arguments: Any) -> str:
        if self.flags is not None:
            return section_session._canonical_json(
                {"status": "stopped", "reason": "The answer is already accepted."})
        if name != LENS_TOOL:
            return section_session.unknown_tool_reply(self.tools)
        try:
            flags = check_flags(arguments, self.judged)
        except SecondLookError as error:
            return section_session._canonical_json({"status": "refused",
                                                    "reason": str(error)})
        self.flags = flags
        return section_session._canonical_json({"status": "accepted",
                                                "flagged": sorted(flags)})

    def _observe(self, record: Mapping[str, Any]) -> None:
        self.requests += 1
        tokens = sum(value for value in (record.get("input_tokens"),
                                         record.get("output_tokens"))
                     if isinstance(value, int) and not isinstance(value, bool))
        self._tell(tokens=tokens)
        entry = {**record}
        entry.pop("server_retry", None)
        self.request_logger(entry)

    def run(self) -> dict[str, str] | None:
        self.runner.run_turn(self.opening, retry_text=lambda: self.opening)
        try:
            requests = int(dict(self.runner.usage()).get("requests", 0))
        except (TypeError, ValueError):
            requests = -1
        if requests > self.REQUEST_LIMIT or requests != self.request_logger.records:
            raise SecondLookError("The value-free request audit of the lens is incomplete.")
        return self.flags


def lens_part(survey_id: str, section: str, variables: Sequence[str],
              judged: Sequence[str], drafts: Any, context: Any,
              missing_codes: Mapping[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """The opening part of the lens: the survey id, the variables to judge,
    and the draft result of every variable of the agent."""
    results = []
    for name in variables:
        record = drafts.results.get(name)
        if record is None:
            continue
        view = result_view(name, record)
        view["judge"] = name in judged
        if missing_codes.get(name):
            view["codes_to_missing"] = missing_codes[name]
        results.append(view)
    part: dict[str, Any] = {"survey_id": survey_id, "agent": section,
                            "judge": list(judged), "min_people": MIN_PEOPLE,
                            "results": results}
    if context is not None:
        part["survey_year"] = int(context.year)
        part["country"] = getattr(context, "country", None)
    else:
        part["ilostat"] = NO_ROWS
    return part


# ---------------------------------------------------------------------------
# the second look session
# ---------------------------------------------------------------------------


SUBMIT_FIELDS = {
    "reason_for_change": {
        "type": "string", "minLength": 1, "maxLength": MAX_CHANGE,
        "description": ("One sentence that says what changes and cites the question, "
                        "the page or the data fact. No respondent value.")},
    "cause": {
        "type": "string", "minLength": 1, "maxLength": MAX_REASON,
        "description": ("The cause of the fault of the fill's proposal, in plain words. "
                        "No respondent value.")},
    "cause_kind": {
        "type": "string", "enum": list(SUBMIT_CAUSES),
        "description": ("valid_inclusion: a group that the data and the questions "
                        "identify and that the fill left out or put in another category. "
                        "implied_answer: a group that the questionnaire skips because the "
                        "survey assumes its answer. other_fault: another fault of the "
                        "fill's proposal.")},
}
# Added (2026-10-28, second look follow-up): the optional field of step 2 of
# the owner's procedure for an ILOSTAT gap, on the submit and on the keep.
# Owner, 2026-10-28: "whether the existing data can recreate the
# unemployment in ILO". second-look.json keeps it, and the card shows it on
# one NOTES line.
RECREATED = "recreated"
# CHANGED (2026-11-04, benchmark weights): the field names the share and the
# way, and code computes the figure (recreated_text) with the weighting of
# the weighted share tool. It was a string with the figure that the model
# typed, often from the row counts of the cross-tab. Owner, 2026-11-04:
# "Just do the one weighted share tool for the agents."
# CHANGED (2026-11-04, check round 1): the description asks for a variable of
# codes and its GLD codes (code_share_refusal), and it does not name
# weighted_shares, because a second look with no benchmark context has no
# such tool.
RECREATED_FIELD = {
    "type": "object",
    "description": ("Step 2 of an ILOSTAT gap: the share that the data can recreate "
                    "under the ILOSTAT definition. Name a GLD variable of codes of this "
                    "run, its GLD codes and the universe (among, age_min, age_max, sex). "
                    "Code computes the figure with the weight. Give the way in one line, "
                    "with no figure. No respondent value."),
    "properties": {
        "variable": {"type": "string", "minLength": 1, "maxLength": 64},
        **benchmark_tools._ours_schema()["properties"],
        "way": {"type": "string", "minLength": 1, "maxLength": MAX_REASON},
    },
    "required": ["variable", "codes", "way"],
    "additionalProperties": False,
}
SUBMIT_FIELDS[RECREATED] = RECREATED_FIELD


def recreated_spec(value: Any) -> dict[str, Any] | None:
    """The share and the way of a field ``recreated``, or None when the
    field does not name a share (Added 2026-11-04, benchmark weights). The
    way holds no "%", because code gives the figure."""
    if not isinstance(value, Mapping) or set(value) - set(RECREATED_FIELD["properties"]):
        return None
    variable, way = value.get("variable"), value.get("way")
    if not isinstance(variable, str) or not variable.strip() or len(variable) > 64:
        return None
    if not isinstance(way, str) or not " ".join(way.split()) or "%" in way:
        return None
    way = " ".join(way.split())
    if len(way) > MAX_REASON or not isinstance(value.get("codes"), list):
        return None
    spec = {key: value[key] for key in benchmark_tools.OURS_FIELDS if key in value}
    return {"variable": variable.strip(), "spec": spec, "way": way}


def recreated_text(drafts: Any, held: Mapping[str, Any]) -> str:
    """The line of a recreated share: the figure that code computes with
    the weight of ``drafts`` (an approved column, else the draft), as
    weighted_shares does, then the way of the model (Added 2026-11-04,
    benchmark weights). With no weight, or no result of the variable, the
    line says "no weighted figure" and why. A share of rows never takes
    its place.

    CHANGED (2026-11-04, benchmark weights, check round 1): the line uses
    the rule of weighted_shares (benchmark_tools.code_share_refusal). A
    variable that is not a variable of codes (a number, a free text, hhid or
    pid), or a text that is not a GLD code, gets no figure and one plain
    reason. Before, a share of one typed text or of one person id told the
    model whether that value was in the data."""
    variable, spec, way = held["variable"], held["spec"], held["way"]
    refusal = benchmark_tools.code_share_refusal(variable, spec)
    if refusal is not None:
        return RECREATED_NONE.format(reason=refusal.rstrip("."), way=way)
    if drafts is None or variable not in drafts or drafts.column(variable) is None:
        reason = benchmark_tools.NO_RESULT_SHARE.format(variable=variable).rstrip(".")
        return RECREATED_NONE.format(reason=reason, way=way)
    weight = drafts.column(draft_results.WEIGHT) if draft_results.WEIGHT in drafts else None
    if weight is None:
        return RECREATED_NONE.format(reason="the weight has no draft or approval", way=way)
    if benchmark_tools.weight_all_blank(weight):
        return RECREATED_NONE.format(reason=benchmark_tools.WEIGHT_BLANK.rstrip("."), way=way)
    share, refusal = benchmark_tools.card_share(drafts, lambda: drafts.column(variable),
                                                variable, spec)
    if share is None:
        return RECREATED_NONE.format(reason=str(refusal).rstrip("."), way=way)
    return RECREATED_WORDS.format(percent=f"{share['percent']:.1f}", words=share["words"],
                                  weight=benchmark_tools.weight_words(drafts), way=way)


def keep_schema(variables: Sequence[str]) -> dict[str, Any]:
    """The tool keep_proposal of the second look."""
    return {
        "name": KEEP_TOOL,
        "description": (
            "Keep the fill's proposal of one variable, with a reason of at most "
            f"{MAX_REASON} characters and the kind of cause. One call is one variable."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": list(variables)},
                "reason": {"type": "string", "minLength": 1, "maxLength": MAX_REASON},
                "cause_kind": {
                    "type": "string", "enum": list(KEEP_CAUSES),
                    "description": (
                        "assumption_or_definition: an assumption or a definition of "
                        "ILOSTAT causes the gap. total_gap: our people aged 15 and older "
                        "differ from the ILOSTAT population. true_result: the result is "
                        "right. no_fix: the documents and the data give no fix.")},
                RECREATED: copy.deepcopy(RECREATED_FIELD),
                # CHANGED (2026-11-14, ILO approach): the ILOSTAT approach that
                # the keep sets aside. Code runs its patch in memory.
                ilo_approach.FIELD: ilo_approach.field_schema(MAX_REASON),
            },
            "required": ["variable", "reason", "cause_kind"],
            "additionalProperties": False,
        },
    }


def coding_schemas(variables: Sequence[str]) -> list[dict[str, Any]]:
    """The tools test_coding and use_coding of the second look (Added
    2026-11-14, lstatus candidates). A strict schema has no conditional
    field, so against is optional and code refuses a coding that is not
    defensible with no against."""
    text = {"type": "string", "minLength": 1, "maxLength": MAX_REASON}
    name = {"type": "string", "enum": list(variables)}
    patch = ilo_approach.field_schema(MAX_REASON)["properties"]["patch"]
    test = {
        "name": TEST_TOOL,
        "description": (
            "Test one defensible coding of a variable in memory. words: the coding. "
            "reason: its reason from the questionnaire and the GLD contract. patch: a "
            "patch of the fill's proposal that codes it. defensible: false when it goes "
            "against a GLD rule or a question, and then against names it. own_use_work: "
            "true when the coding counts own-use production as work. Code computes the "
            "counts, the gaps to ILOSTAT and the rates with the weight. Give no figure. "
            f"At most {ilo_approach.MAX_CANDIDATES} codings."),
        "input_schema": {
            "type": "object",
            "properties": {"variable": dict(name), "words": dict(text),
                           "reason": dict(text), "defensible": {"type": "boolean"},
                           "against": dict(text), "own_use_work": {"type": "boolean"},
                           "patch": copy.deepcopy(patch)},
            "required": ["variable", "words", "reason", "defensible", "own_use_work",
                         "patch"],
            "additionalProperties": False,
        },
    }
    use = {
        "name": USE_TOOL,
        "description": (
            "Submit the closest defensible coding that test_coding tested, by its "
            "number. Code submits the tested proposal once. Coding 0 is the coding of "
            "the fill: keep it with keep_proposal."),
        "input_schema": {
            "type": "object",
            "properties": {"variable": dict(name),
                           "number": {"type": "integer", "minimum": 0},
                           **{key: copy.deepcopy(SUBMIT_FIELDS[key])
                              for key in ("reason_for_change", "cause", "cause_kind")}},
            "required": ["variable", "number", "reason_for_change", "cause_kind"],
            "additionalProperties": False,
        },
    }
    return [test, use]


def _parsed(arguments: Any) -> Mapping[str, Any]:
    """The arguments of a tool call as a mapping. A call in JSON text is
    read, and any other form gives an empty mapping."""
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except ValueError:
            return {}
    return arguments if isinstance(arguments, Mapping) else {}


def coding_spec(arguments: Mapping[str, Any]) -> dict[str, Any] | None:
    """The words, reason, defensible, against, own_use_work and patch of one
    test_coding call, or None when the call does not have the form of the
    schema (Added 2026-11-14, lstatus candidates)."""
    if not isinstance(arguments.get("defensible"), bool) \
            or not isinstance(arguments.get("own_use_work"), bool):
        return None
    spec = ilo_approach.spec_of({"words": arguments.get("words"),
                                 "patch": arguments.get("patch"),
                                 "not_used": arguments.get("reason")}, MAX_REASON)
    if spec is None:
        return None
    against = arguments.get("against")
    against = " ".join(against.split()) if isinstance(against, str) else ""
    if len(against) > MAX_REASON:
        return None
    return {"words": spec["words"], "reason": spec["not_used"],
            "defensible": arguments["defensible"], "against": against or None,
            "own_use_work": arguments["own_use_work"], "patch": spec["patch"]}


def icls_flag(drafts: Any, rows: Sequence[Mapping[str, Any]], used: Any) -> str | None:
    """ICLS_19 when the used coding counts own-use production as work and
    the draft of icls_v holds ICLS-19, else None (Added 2026-11-14, lstatus
    candidates). The lstatus agent fills icls_v and lstatus together, so the
    card flags the pair."""
    row = next((item for item in rows if item.get("number") == used), None)
    if row is None or row.get("own_use_work") is not True or drafts is None:
        return None
    column = drafts.column("icls_v")
    return ICLS_19 if column is not None and any(
        isinstance(value, str) and value.strip() == ICLS_19 for value in column) else None


def with_submit_fields(tool: Mapping[str, Any]) -> dict[str, Any]:
    """A copy of the submit tool with the optional fields of the second
    look. ``required`` does not change."""
    tool = copy.deepcopy(dict(tool))
    schema = tool.get("input_schema")
    if isinstance(schema, dict) and isinstance(schema.get("properties"), dict):
        for name, value in SUBMIT_FIELDS.items():
            schema["properties"][name] = copy.deepcopy(value)
    return tool


class _Drafter:
    """Code runs the draft of an accepted proposal of the second look at
    once, as draft_results._draft_one runs the draft of a fill, and puts
    the record into the draft store of the run."""

    def __init__(self, survey: Path, payload: Any, section: str, drafts: Any,
                 column_loader: Callable[[], Mapping[str, Any]], context: Any) -> None:
        self.survey = survey
        self.payload = payload
        self.section = section
        self.drafts = drafts
        self.column_loader = column_loader
        self.year = int(context.year) if context is not None else None
        self.cache = draft_results._read_cache(context)
        shared, _tasks, categorical, _assigned = questionnaire_extract._verified_find_inputs(
            payload, section)
        self.types = run_common._column_types(shared)
        self.formats = run_common._column_formats(shared)
        self.categorical = categorical

    def run(self, variable: str, proposal: Mapping[str, Any], attempt: str) -> dict[str, Any]:
        record: dict[str, Any] = {"variable": variable, "agent": self.section,
                                  "attempt": attempt}
        drafts = self.drafts
        try:
            missing = [name for name in drafts.parents(variable, proposal)
                       if name not in drafts]
            if missing:
                record.update(status=draft_results.NOT_COMPUTED,
                              reason=draft_results.WORDS["waits"].format(
                                  names=approved_columns.names_text(missing)))
                return record
            chosen = drafts.inputs_for(variable, proposal)
            execution_proposal = dict(proposal)
            if approved_columns.declared(proposal):
                execution_proposal = proposal_runtime.bind_draft_dependencies(
                    proposal, approved_dependencies=drafts.complete(),
                    draft_revisions=drafts.draft_revisions(
                        approved_columns.declared(proposal)),
                    expected_survey_id=self.survey.name,
                    expected_input_revision=self.payload.input_revision)
            before = proposal_executor.columns_for_block(
                self.column_loader(), chosen.approved_columns,
                dependency_columns=chosen.dependency_columns)
            # CHANGED (2026-11-04, rotation panel): hsize and the head rule
            # of relationharm get the time parts of a rotation panel, as in
            # the run (code_built.household_period_for).
            import code_built  # noqa: PLC0415 - it imports modules that import this one

            execution = proposal_executor.execute_variable(
                execution_proposal, before, dependency_columns=chosen.dependency_columns,
                dependency_revisions=chosen.dependency_revisions, copy_inputs=False,
                column_types=self.types, categorical_profiles=self.categorical,
                approved_columns=chosen.approved_columns, column_formats=self.formats,
                household_period=code_built.household_period_for(
                    self.survey, variable, self.column_loader(), self.types))
            column = execution.result.after[variable]
            drafts.add(variable, attempt, column, execution.result.result_revision)
        except Exception as error:  # noqa: BLE001 - the reply says so, no stop
            drafts.discard(variable)
            record.update(status=draft_results.NOT_COMPUTED,
                          reason=draft_results.WORDS["failed"].format(
                              error=type(error).__name__))
            drafts.results[variable] = record
            return record
        record["status"] = draft_results.DRAFT
        draft_results.add_numbers(record, variable, column, drafts, year=self.year,
                                  cache=self.cache)
        drafts.results[variable] = record
        drafts.guard_totals()
        return record


class SecondLookSession(section_session.SectionFillSession):
    """The second look of one fill, on all its flagged variables.

    It is the fill session of those variables with three changes. The
    opening has its own message type and the part ``second_look``. The
    tools have no search_wdi, the submit tool takes reason_for_change,
    cause, cause_kind and recreated, and keep_proposal keeps the fill's
    proposal of one variable (CHANGED 2026-10-28: with the optional
    recreated too). lookup_benchmark refuses a WDI id and a WDI answer. After the
    runtime accepts a proposal, code runs its draft at once, and the reply
    gives the new shares, the new gap and the total check. The calculation
    tool is mounted, and with no person a flagged calculation does not run,
    as in a fill. The slots have no person, so no part can carry the mark of
    the person."""

    CALC_MOUNTED = True
    # Added (2026-11-14, Fill procedure): the second look has no steps of a
    # Fill batch in its prompt.
    FILL_PROCEDURE = False
    AGENT_NAME = LOOK_AGENT

    def __init__(self, *, look_part: Mapping[str, Any],
                 fill_proposals: Mapping[str, Mapping[str, Any] | None],
                 drafter: _Drafter | None, **fill_options: Any) -> None:
        # These exist before the fill __init__, because it builds the tools
        # and the opening at its end.
        self.look_part = copy.deepcopy(dict(look_part))
        self.fill_proposals = {name: copy.deepcopy(dict(value))
                               for name, value in fill_proposals.items()
                               if isinstance(value, Mapping)}
        self.drafter = drafter
        self.kept: dict[str, dict[str, Any]] = {}
        self.fields: dict[str, dict[str, Any]] = {}
        self.changed: dict[str, dict[str, Any]] = {}
        # Added (2026-11-14, lstatus candidates): the tested codings of each
        # variable. "rows" goes to the record. "proposals" stays in memory.
        self.candidates: dict[str, dict[str, Any]] = {}
        super().__init__(review_feedback=None, **fill_options)

    def _prompt_text(self) -> str:
        return (super()._prompt_text().rstrip("\n") + "\n\n"
                + LOOK_PROMPT.read_text(encoding="utf-8"))

    def _session_tools(self, tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
        kept = []
        for tool in tools:
            name = tool.get("name")
            if name == benchmark_tools.SEARCH_WDI_TOOL:
                continue
            kept.append(with_submit_fields(tool) if name == SUBMIT_TOOL else tool)
        # CHANGED (2026-11-14, lstatus candidates): the tools of the codings,
        # only for a batch with lstatus.
        coded = [name for name in self.variables if name in ilo_approach.CANDIDATE_VARIABLES]
        return kept + [keep_schema(self.variables)] + (coding_schemas(coded) if coded else [])

    def _opening_parts(self) -> list[tuple[str, Any]]:
        parts = []
        for key, value in super()._opening_parts():
            if key == "message_type":
                value = LOOK_TASK
            parts.append((key, value))
        return [*parts, ("second_look", self.look_part)]

    def _slot_open(self, slot: Any) -> bool:
        return super()._slot_open(slot) and not getattr(slot, "kept_by_look", False)

    def dispatch(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if name == KEEP_TOOL:
            return self._keep(arguments)
        if name == TEST_TOOL:
            return self._test(arguments)
        if name == USE_TOOL:
            return self._use(arguments)
        if name == benchmark_tools.SEARCH_WDI_TOOL:
            return self._refused(section_session.UNKNOWN_TOOL.format(names=", ".join(
                str(tool.get("name")) for tool in self.tools)))
        if name == benchmark_tools.LOOKUP_TOOL:
            series = benchmarks.lookup_series(
                arguments.get("indicator") if isinstance(arguments, Mapping) else None)
            if series is not None and series.get("source") != "ILOSTAT":
                return self._refused(WDI_REFUSED)
            return self._ilostat_only(super().dispatch(name, arguments))
        variable = None
        if name in {SUBMIT_TOOL, REPAIR_TOOL}:
            # CHANGED (2026-10-28, second look follow-up): a submit or a
            # repair of a variable that keep_proposal closed gets the
            # refusal of a keep after a keep. The fill's slot does not read
            # the keep, so the submit was accepted and the keep reason was
            # lost.
            if self._kept(arguments):
                return self._refused(ALREADY_CLOSED)
            # CHANGED (2026-11-04, benchmark weights): a recreated field that
            # names no share, or that types the figure, is refused. Code
            # computes the figure.
            if name == SUBMIT_TOOL and self._bad_recreated(arguments):
                return self._refused(RECREATED_FORM)
            # CHANGED (2026-11-14, lstatus candidates): after a test, only
            # use_coding submits, so a tested coding never becomes the
            # proposal by mistake. A repair stays open.
            tested = _parsed(arguments).get("variable")
            if name == SUBMIT_TOOL and isinstance(tested, str) and tested in self.candidates:
                return self._refused(USE_FIRST.format(variable=tested))
            arguments, variable = self._take_fields(name, arguments)
        reply = super().dispatch(name, arguments)
        if variable is not None:
            reply = self._with_draft(variable, reply)
        return reply

    def _ilostat_only(self, reply: Any) -> Any:
        """A lookup answer with a WDI figure becomes a refusal."""
        try:
            value = json.loads(str(reply))
        except ValueError:
            return reply
        indicator = value.get("indicator") if isinstance(value, dict) else None
        series = benchmarks.lookup_series(indicator) if indicator else None
        if isinstance(value, dict) and value.get("status") == "found" \
                and (value.get("source") == "WDI"
                     or (series is not None and series.get("source") != "ILOSTAT")):
            return self._refused(WDI_ANSWER)
        return reply

    @staticmethod
    def _bad_recreated(arguments: Any) -> bool:
        """True when the call holds a field recreated that does not name a
        share (recreated_spec). Added 2026-11-04, benchmark weights."""
        held = arguments
        if isinstance(held, str):
            try:
                held = json.loads(held)
            except ValueError:
                return False
        if not isinstance(held, Mapping) or RECREATED not in held:
            return False
        return recreated_spec(held[RECREATED]) is None

    def _recreated(self, held: Mapping[str, Any]) -> str:
        """The line of a recreated share, with the draft store of this run
        (recreated_text). Added 2026-11-04, benchmark weights."""
        drafts = self.drafter.drafts if self.drafter is not None else None
        return recreated_text(drafts, held)

    def _kept(self, arguments: Any) -> bool:
        """True when the call names a variable that keep_proposal closed
        (Added 2026-10-28, second look follow-up)."""
        held = arguments
        if isinstance(held, str):
            try:
                held = json.loads(held)
            except ValueError:
                return False
        variable = held.get("variable") if isinstance(held, Mapping) else None
        slot = self.slots.get(variable) if isinstance(variable, str) else None
        return slot is not None and getattr(slot, "kept_by_look", False) is True

    def _take_fields(self, name: str, arguments: Any) -> tuple[Any, str | None]:
        """The submit arguments with no field of the second look, which the
        envelope check would refuse, and the variable of the call. The
        fields are kept for the record. A proposal with the cause
        implied_answer and no new limitation gets IMPLIED_NOTE, so the
        do-file names the implied value.

        CHANGED (2026-10-28, second look follow-up): a repair of such a
        proposal gets the note too (_repair_with_note). The repair of a
        refused submit could drop the note, and the accepted proposal then
        had no note of the implied value."""
        held = arguments
        if isinstance(held, str):
            try:
                held = json.loads(held)
            except ValueError:
                return arguments, None
        if not isinstance(held, Mapping):
            return arguments, None
        variable = held.get("variable")
        if not isinstance(variable, str) or variable not in self.slots:
            return arguments, None
        if name == REPAIR_TOOL:
            fields = self.fields.get(variable) or {}
            if fields.get("cause_kind") == IMPLIED_ANSWER:
                return self._repair_with_note(variable, held, fields.get("cause")), variable
            return arguments, variable
        held = dict(held)
        fields: dict[str, Any] = {}
        for key in SUBMIT_FIELDS:
            if key in held:
                value = held.pop(key)
                # CHANGED (2026-11-04, benchmark weights): recreated names a
                # share. Code computes its figure after the draft
                # (_with_draft).
                if key == RECREATED:
                    spec = recreated_spec(value)
                    if spec is not None:
                        fields[key] = spec
                elif isinstance(value, str) and " ".join(value.split()):
                    fields[key] = " ".join(value.split())
        if fields.get("cause_kind") not in SUBMIT_CAUSES:
            fields.pop("cause_kind", None)
        self.fields[variable] = fields
        proposal = held.get("proposal")
        if fields.get("cause_kind") == IMPLIED_ANSWER and isinstance(proposal, Mapping):
            held["proposal"] = with_implied_note(proposal, self.fill_proposals.get(variable),
                                                 fields.get("cause"))
        return held, variable

    def _repair_with_note(self, variable: str, held: Mapping[str, Any],
                          cause: str | None) -> Mapping[str, Any]:
        """The repair arguments with one more patch step that adds
        IMPLIED_NOTE, when the draft after the patch would hold no new
        limitation (with_implied_note). A patch that does not apply, or that
        has no room for one more step, goes as it is, and the transport
        gives its own reply (Added 2026-10-28, second look follow-up)."""
        slot = self.slots[variable]
        transport = getattr(slot, "draft", None)
        draft = getattr(transport, "_draft", None)
        patch = held.get("patch")
        if not isinstance(draft, Mapping) or not isinstance(patch, list):
            return held
        limit = getattr(transport, "_max_patch_operations",
                        proposal_transport.DEFAULT_MAX_PATCH_OPERATIONS)
        if len(patch) >= limit:
            return held
        try:
            candidate = proposal_transport._apply_patch(draft, patch)
        except Exception:  # noqa: BLE001 - the transport refuses it with its reason
            return held
        noted = with_implied_note(candidate, self.fill_proposals.get(variable), cause)
        if noted == candidate:
            return held
        note = noted["limitations"][-1]
        step = ({"op": "add", "path": "/limitations/-", "value": note}
                if isinstance(candidate.get("limitations"), list)
                else {"op": "add", "path": "/limitations", "value": [note]})
        return {**held, "patch": [*patch, step]}

    def _with_draft(self, variable: str, reply: Any) -> Any:
        """The reply of an accepted proposal, with its draft. Code runs the
        draft once, at the acceptance."""
        slot = self.slots.get(variable)
        if slot is None or not slot.accepted_persisted or variable in self.changed:
            return reply
        proposal = dict(slot._accepted_proposal or {})
        record = (self.drafter.run(variable, proposal, slot.proposal_path.parent.name)
                  if self.drafter is not None else {"status": draft_results.NOT_COMPUTED})
        flags = uncited_parts(self.fill_proposals.get(variable), proposal)
        self.changed[variable] = {"after": record, "uncited": flags}
        # CHANGED (2026-11-04, benchmark weights): code computes the figure
        # of recreated on the new draft, with the weight, and keeps the line.
        fields = self.fields.get(variable) or {}
        if isinstance(fields.get(RECREATED), Mapping):
            fields[RECREATED] = self._recreated(fields[RECREATED])
        try:
            value = json.loads(str(reply))
        except ValueError:
            return reply
        if not isinstance(value, dict):
            return reply
        view = result_view(variable, record)
        value["draft"] = {key: view[key] for key in ("status", "reason", "result",
                                                     "ilostat", "total_checks")
                          if key in view}
        if isinstance(fields.get(RECREATED), str):
            value[RECREATED] = fields[RECREATED]
        if flags:
            value["flags"] = [proposal_review.SECOND_LOOK_UNCITED + ": " + ", ".join(flags)]
        return section_session._canonical_json(value)

    def _keep(self, arguments: Any) -> str:
        """One keep_proposal call: the slot of the variable closes, and the
        fill's proposal stays."""
        if self.should_stop():
            return self._stopped_reply()
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except ValueError:
                arguments = None
        arguments = arguments if isinstance(arguments, Mapping) else {}
        variable = arguments.get("variable")
        slot = self.slots.get(variable) if isinstance(variable, str) else None
        if slot is None:
            return self._refused(NOT_IN_BATCH)
        if not self._slot_open(slot):
            return self._refused(ALREADY_CLOSED)
        reason = arguments.get("reason")
        text = " ".join(reason.split()) if isinstance(reason, str) else ""
        if not text:
            return self._refused(REASON_SHORT)
        if len(text) > MAX_REASON:
            return self._refused(REASON_LONG.format(count=len(text), limit=MAX_REASON))
        cause = arguments.get("cause_kind")
        if cause not in KEEP_CAUSES:
            return self._refused(CAUSE_UNKNOWN.format(names=", ".join(KEEP_CAUSES)))
        # CHANGED (2026-10-28, second look follow-up): the optional figure of
        # the recreation, with the limit of a reason.
        # CHANGED (2026-11-04, benchmark weights): the field names a share,
        # and code computes its figure with the weight (recreated_text). A
        # field that types the figure is refused.
        figure = ""
        if RECREATED in arguments:
            held = recreated_spec(arguments.get(RECREATED))
            if held is None:
                return self._refused(RECREATED_FORM)
            figure = self._recreated(held)
        # CHANGED (2026-11-14, ILO approach): code checks the patch of the
        # approach and runs it in memory. No session accepts it. A refused
        # patch gives a fault line, and the keep stays.
        approach = None
        if ilo_approach.FIELD in arguments:
            spec = ilo_approach.spec_of(arguments.get(ilo_approach.FIELD), MAX_REASON)
            if spec is None:
                return self._refused(ILO_FORM)
            approach = ilo_approach.compute(self.drafter, slot, variable,
                                            self.fill_proposals.get(variable), spec)
        with self._stop_lock:
            slot.kept_by_look = True
            self.kept[variable] = {"reason": text, "cause_kind": cause}
            if figure:
                self.kept[variable][RECREATED] = figure
            if approach is not None:
                self.kept[variable][ilo_approach.FIELD] = approach
            self._note_request_variable(variable)
            self._made_progress()
        reply = {"status": "kept", "variable": variable}
        if figure:
            reply[RECREATED] = figure
        if approach is not None:
            reply[ilo_approach.FIELD] = approach.get("fault") or "code computed the figures"
        return section_session._canonical_json(reply)

    def _test(self, arguments: Any) -> str:
        """One test_coding call (Added 2026-11-14, lstatus candidates). Code
        runs the coding in memory and records its figures. No session
        accepts it. The first test adds the coding of the fill as coding 0."""
        if self.should_stop():
            return self._stopped_reply()
        arguments = _parsed(arguments)
        variable = arguments.get("variable")
        slot = self.slots.get(variable) if isinstance(variable, str) else None
        if slot is None or variable not in ilo_approach.CANDIDATE_VARIABLES:
            return self._refused(NOT_IN_BATCH)
        if not self._slot_open(slot):
            return self._refused(ALREADY_CLOSED)
        spec = coding_spec(arguments)
        if spec is None:
            return self._refused(CODING_FORM)
        if not spec["defensible"] and not spec["against"]:
            return self._refused(AGAINST_MISSING)
        limit = CODING_LIMIT.format(limit=ilo_approach.MAX_CANDIDATES, variable=variable)
        if self._tested_count(variable) >= ilo_approach.MAX_CANDIDATES:
            return self._refused(limit)
        base = self.fill_proposals.get(variable)
        drafts = getattr(self.drafter, "drafts", None)
        fill_column = drafts.column(variable) if drafts is not None else None
        if base is None or fill_column is None:
            return self._refused(ilo_approach.NO_TABLE.format(variable=variable))
        try:
            proposal = ilo_approach.checked_proposal(slot, base, spec["patch"])
        except Exception as error:  # noqa: BLE001 - a refusal, the proposal stays
            return self._refused(ilo_approach.REFUSED.format(error=type(error).__name__))
        try:
            column = ilo_approach.draft_column(self.drafter, variable, proposal)
        except ilo_approach._Waits as waits:
            return self._refused(ilo_approach.WAITS.format(
                names=approved_columns.names_text(waits.names)))
        except Exception as error:  # noqa: BLE001 - a refusal, the proposal stays
            return self._refused(ilo_approach.FAILED.format(error=type(error).__name__))
        options = {"year": self.drafter.year, "cache": self.drafter.cache}
        figures = ilo_approach.candidate_figures(variable, column, drafts, **options)
        if figures.get("fault"):
            return self._refused(figures["fault"])
        fill = None
        if variable not in self.candidates:
            fill = ilo_approach.candidate_figures(variable, list(fill_column), drafts,
                                                  **options)
        with self._stop_lock:
            if self._tested_count(variable) >= ilo_approach.MAX_CANDIDATES:
                return self._refused(limit)
            held = self.candidates.get(variable)
            if held is None:
                held = self.candidates[variable] = {"rows": [], "proposals": {}}
                held["rows"].append({
                    "number": 0, "words": ilo_approach.FILL_CODING, "reason": FILL_REASON,
                    "defensible": True, "against": None, "own_use_work": None,
                    **{key: value for key, value in (fill or {}).items() if key != "fault"}})
                held["proposals"][0] = copy.deepcopy(dict(base))
            number = len(held["rows"])
            row = {"number": number, **{key: value for key, value in spec.items()
                                        if key != "patch"}, **figures}
            held["rows"].append(row)
            held["proposals"][number] = proposal
            ranked = ilo_approach.rank(held["rows"])
            codings = [{"number": item["number"], "distance": item.get("distance"),
                        "defensible": item["defensible"]} for item in held["rows"]]
            self._note_request_variable(variable)
            self._made_progress()
        reply = {"status": "tested", "variable": variable, "number": number,
                 "counts": row["counts"], "rates": row["rates"],
                 "distance": row["distance"], "codings": codings, **ranked,
                 "tested": f"{number} of {ilo_approach.MAX_CANDIDATES}"}
        return section_session._canonical_json(reply)

    def _tested_count(self, variable: str) -> int:
        """The number of codings that the model tested, with no coding 0."""
        return max(0, len((self.candidates.get(variable) or {}).get("rows") or []) - 1)

    def _use(self, arguments: Any) -> Any:
        """One use_coding call (Added 2026-11-14, lstatus candidates): one
        submit of the tested proposal of the winner or of a close coding,
        through the submit path of the second look. A refused submit leaves
        the fill's proposal, and a repair stays open."""
        if self.should_stop():
            return self._stopped_reply()
        arguments = _parsed(arguments)
        variable = arguments.get("variable")
        slot = self.slots.get(variable) if isinstance(variable, str) else None
        if slot is None:
            return self._refused(NOT_IN_BATCH)
        if not self._slot_open(slot):
            return self._refused(ALREADY_CLOSED)
        held = self.candidates.get(variable)
        if held is None:
            return self._refused(NOT_TESTED.format(variable=variable))
        number = arguments.get("number")
        if not isinstance(number, int) or isinstance(number, bool):
            return self._refused(USE_FORM)
        if number == 0:
            return self._refused(FILL_USED)
        with self._stop_lock:
            ranked = ilo_approach.rank(held["rows"])
            proposal = copy.deepcopy(held["proposals"].get(number))
        if ranked["winner"] is None:
            return self._refused(NO_CLOSEST.format(variable=variable))
        if number not in {ranked["winner"], *ranked["close"]} or proposal is None:
            return self._refused(NOT_CLOSEST.format(number=number, winner=ranked["winner"]))
        call = {"variable": variable, "proposal": proposal,
                **{key: arguments[key] for key in ("reason_for_change", "cause", "cause_kind")
                   if key in arguments}}
        held["used"] = number
        call, _variable = self._take_fields(SUBMIT_TOOL, call)
        reply = super().dispatch(SUBMIT_TOOL, call)
        return self._with_draft(variable, reply)

    def stop_text(self) -> str:
        """Why the session ended with open variables, in plain words."""
        if self.consecutive_no_progress >= section_session.MAX_CONSECUTIVE_NO_PROGRESS:
            return STOP_WORDS["no_progress"].format(
                count=section_session.MAX_CONSECUTIVE_NO_PROGRESS)
        if self.observed_requests >= self.REQUEST_LIMIT:
            return STOP_WORDS["request_limit"].format(limit=self.REQUEST_LIMIT)
        return STOP_WORDS["ended"]


def with_implied_note(proposal: Mapping[str, Any], old: Mapping[str, Any] | None,
                      cause: str | None) -> dict[str, Any]:
    """``proposal`` with IMPLIED_NOTE as one more limitation when it adds no
    limitation that the fill's proposal ``old`` does not hold. A proposal
    with a new limitation does not change."""
    held = {str(item.get("issue")) for item in (old or {}).get("limitations") or []
            if isinstance(item, Mapping)}
    found = copy.deepcopy(dict(proposal))
    limitations = found.get("limitations")
    limitations = list(limitations) if isinstance(limitations, list) else []
    if any(isinstance(item, Mapping) and str(item.get("issue")) not in held
           for item in limitations):
        return found
    reason = (cause or "the skip of the questionnaire implies it").rstrip(".") + "."
    limitations.append({"affected_refs": [], "issue": IMPLIED_NOTE.format(reason=reason),
                        "needed_evidence": IMPLIED_EVIDENCE})
    found["limitations"] = limitations
    return found


def with_definition_note(proposal: Mapping[str, Any], year: Any, reason: str,
                         note: str | None = None) -> dict[str, Any]:
    """The fill's proposal with DEFINITION_NOTE as one more limitation. The
    construction does not change. With no ILOSTAT year (a keep of a flag of
    the lens with no ILOSTAT gap), the note is DEFINITION_PLAIN.

    CHANGED (2026-11-14, ILO approach): ``note`` takes the place of
    DEFINITION_NOTE. A set-aside ILO approach gives the note "ILO approach
    not used" (ilo_approach.note_text)."""
    found = copy.deepcopy(dict(proposal))
    text = reason.rstrip(".") + "."
    limitations = found.get("limitations")
    limitations = list(limitations) if isinstance(limitations, list) else []
    limitations.append({"affected_refs": [],
                        "issue": (note if note
                                  else DEFINITION_NOTE.format(year=year, reason=text)
                                  if year is not None
                                  else DEFINITION_PLAIN.format(reason=text)),
                        "needed_evidence": NOTE_EVIDENCE})
    found["limitations"] = limitations
    return found


# ---------------------------------------------------------------------------
# one second look after one fill
# ---------------------------------------------------------------------------


@dataclass
class LookResult:
    """The outcome of one second look: the record of each flagged
    variable, the request count, and True when the session gave an answer
    (a change or a keep)."""

    records: dict[str, dict[str, Any]]
    requests: int
    answered: bool
    changed: tuple[str, ...]
    stop: str | None = None


def _gap_year(triggers: Sequence[Mapping[str, Any]]) -> Any:
    for item in triggers:
        if item.get("kind") == draft_results.ILOSTAT_GAP:
            for row in item.get("rows") or []:
                if row.get("year") is not None:
                    return row["year"]
    return None


def _trigger_totals(triggers: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    for item in triggers:
        if item.get("kind") == draft_results.ILOSTAT_GAP:
            return [dict(check) for check in item.get("totals") or []]
    return []


def _row_year_lines(item: dict[str, Any], survey_year: Any) -> dict[str, Any]:
    """One trigger with the year line of each gap row of a rate."""
    if item.get("kind") == draft_results.ILOSTAT_GAP:
        for row in item.get("rows") or []:
            if row.get("kind") == "rate":
                row["year_line"] = year_line(row.get("year"), survey_year)
    return item


def run_look(survey: Path, payload: Any, *, section: str,
             flagged: Mapping[str, list[dict[str, Any]]], find: Mapping[str, Any],
             drafts: Any, runner_factory: Callable[..., Any] | None,
             column_loader: Callable[[], Mapping[str, Any]],
             status: Callable[..., None] | None, context: Any,
             labor_universe: Mapping[str, Any] | None = None,
             column_index: bool = False,
             batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
             missing_codes: Mapping[str, list[dict[str, Any]]] | None = None,
             ) -> LookResult:
    """Run one second look on the flagged variables of one fill and write
    its records. A Ctrl-C and a gateway error go up after the records of
    the accepted proposals are written."""
    names = list(flagged)
    inputs = section_session.fill_inputs(survey, payload, section=section, names=names)
    root = inputs.harmonization_root
    batch = (datetime.now(timezone.utc).strftime(f"%Y%m%d-%H%M%S-%f-{section}-look-")
             + uuid.uuid4().hex[:8])
    roots: dict[str, Path] = {}
    fill_attempts: dict[str, Path | None] = {}
    fill_proposals: dict[str, dict[str, Any] | None] = {}
    for name in names:
        attempt = root / "variables" / name / "attempts" / f"{batch}-{name}"
        if not section_session._SAFE_SEGMENT.fullmatch(attempt.name):
            raise SecondLookError("The second look attempt id must be one safe path segment.")
        section_session._assert_confined_output(attempt, root)
        roots[name] = attempt
        current = run_common._current_attempt(survey, payload, variable=name)
        fill_attempts[name] = current
        fill_proposals[name] = _proposal_of(current)
    survey_year = int(context.year) if context is not None else None
    look_part: dict[str, Any] = {"variables": []}
    for name in names:
        record = drafts.results.get(name) or {}
        proposal = fill_proposals[name]
        entry: dict[str, Any] = {
            "variable": name,
            "triggers": [_row_year_lines(copy.deepcopy(dict(item)), survey_year)
                         for item in flagged[name]],
            "fill_attempt": fill_attempts[name].name if fill_attempts[name] else None,
            "fill_proposal": proposal,
            "fill_limitations": list((proposal or {}).get("limitations") or []),
            "draft": result_view(name, record),
        }
        if (missing_codes or {}).get(name):
            entry["codes_to_missing"] = missing_codes[name]
        look_part["variables"].append(entry)
    if context is None:
        look_part["ilostat"] = NO_ROWS
    else:
        look_part["survey_year"] = survey_year
    before = {name: copy.deepcopy(drafts.results.get(name) or {}) for name in names}
    before_ilostat = {name: copy.deepcopy(drafts.before(name)) for name in names}
    started_at = datetime.now(timezone.utc).isoformat()
    drafter = _Drafter(survey, payload, section, drafts, column_loader, context)
    session: SecondLookSession | None = None
    error: BaseException | None = None
    try:
        session = SecondLookSession(
            look_part=look_part, fill_proposals=fill_proposals, drafter=drafter,
            shared_payload=inputs.shared, task_payloads=inputs.tasks,
            questionnaire_paths=inputs.questionnaire_paths,
            categorical_profiles=inputs.categorical, find=find, variables=names,
            attempt_roots=roots, request_log_path=inputs.log_path, batch_id=batch,
            output_root=root, runner_factory=runner_factory, column_loader=column_loader,
            status=status, labor_universe=labor_universe,
            weight_rule=section_session.weight_rule_facts(
                inputs.survey, inputs.shared, find, names, column_loader),
            documents=inputs.documents,
            chain_check=section_session.chain_check_of(inputs.survey, find, names),
            column_index=column_index, batch_proposals=batch_proposals)
        session.run()
    except BaseException as caught:  # noqa: BLE001 - the records first, then up
        error = caught
    if session is None:
        raise error if error is not None else SecondLookError("No session was built.")
    requests = session.observed_requests
    records: dict[str, dict[str, Any]] = {}
    changed: list[str] = []
    if isinstance(error, KeyboardInterrupt):
        stop = STOP_WORDS["interrupted"]
    elif error is not None:
        stop = STOP_WORDS["error"].format(error=type(error).__name__)
    else:
        stop = session.stop_text()
    for name in names:
        triggers = list(flagged[name])
        slot = session.slots[name]
        base = {"schema_version": "1.0", "variable": name,
                "fill_attempt": fill_attempts[name].name if fill_attempts[name] else None,
                "triggers": [_row_year_lines(copy.deepcopy(dict(item)), survey_year)
                             for item in triggers],
                "found": found_words(triggers), "requests": requests,
                "totals": _trigger_totals(triggers),
                "before": summary_words(before[name].get("summary"))}
        # CHANGED (2026-11-14, lstatus candidates): the tested codings, for
        # each outcome. used is the number of a change, 0 for a keep and
        # None for a stop.
        tested = session.candidates.get(name)
        if tested:
            used = (tested.get("used") if slot.accepted_persisted
                    else 0 if name in session.kept else None)
            base[ilo_approach.CANDIDATES] = {
                "rows": copy.deepcopy(tested["rows"]), **ilo_approach.rank(tested["rows"]),
                "used": used, "icls_v": icls_flag(drafts, tested["rows"], used)}
        if slot.accepted_persisted:
            fields = session.fields.get(name, {})
            after = (session.changed.get(name) or {}).get("after") or {}
            record = {**base, "outcome": CHANGED,
                      "cause_kind": fields.get("cause_kind"),
                      "cause": fields.get("cause"),
                      "change": fields.get("reason_for_change"),
                      "after": summary_words(after.get("summary")),
                      "verdict": verdict(triggers, after, outcome=CHANGED, cause_kind=None),
                      "uncited": (session.changed.get(name) or {}).get("uncited") or [],
                      "before_ilostat": before_ilostat[name]}
            if after.get("totals"):
                record["totals_after"] = list(after["totals"])
            # CHANGED (2026-11-04, benchmark weights): the line that code
            # computed with the weight (recreated_text).
            if isinstance(fields.get(RECREATED), Mapping):
                record[RECREATED] = recreated_text(drafts, fields[RECREATED])
            elif fields.get(RECREATED):
                record[RECREATED] = fields[RECREATED]
            _finish_change(survey, payload, root, roots[name], name, section, batch,
                           started_at, fill_attempts[name], record)
            records[name] = record
            changed.append(name)
            continue
        if name in session.kept:
            keep = session.kept[name]
            record = {**base, "outcome": KEPT, "cause_kind": keep["cause_kind"],
                      "reason": keep["reason"],
                      "verdict": verdict(triggers, None, outcome=KEPT,
                                         cause_kind=keep["cause_kind"])}
            if keep.get(RECREATED):
                record[RECREATED] = keep[RECREATED]
            # CHANGED (2026-11-14, ILO approach): the record keeps the set-aside
            # approach with the figures of code, and its note replaces the
            # definition note.
            approach = keep.get(ilo_approach.FIELD)
            if approach is not None:
                record[ilo_approach.FIELD] = approach
            target = fill_attempts[name]
            if keep["cause_kind"] == DEFINITION and fill_proposals[name] is not None \
                    and error is None:
                note, fault = _note_by_code(
                    session, name, fill_proposals[name], _gap_year(triggers), keep["reason"],
                    text=ilo_approach.note_text(name, approach) if approach else None)
                if note is not None:
                    record["note"] = note
                    record["before_ilostat"] = before_ilostat[name]
                    _finish_change(survey, payload, root, roots[name], name, section,
                                   batch, started_at, fill_attempts[name], record)
                    records[name] = record
                    changed.append(name)
                    continue
                record["note_fault"] = fault
            if target is not None:
                _write_record(target, root, record)
            records[name] = record
            continue
        record = {**base, "outcome": STOPPED,
                  "stop": stop or STOP_WORDS["ended"]}
        if fill_attempts[name] is not None:
            _write_record(fill_attempts[name], root, record)
        records[name] = record
    for name, record in records.items():
        _log_event(survey, section, name, record, batch, session)
    if error is not None:
        raise error
    answered = any(record["outcome"] in {CHANGED, KEPT} for record in records.values())
    return LookResult(records=records, requests=requests, answered=answered,
                      changed=tuple(changed), stop=None if answered else stop)


def _note_by_code(session: SecondLookSession, variable: str, proposal: Mapping[str, Any],
                  year: Any, reason: str,
                  text: str | None = None) -> tuple[str | None, str | None]:
    """Submit the fill's proposal with DEFINITION_NOTE (or ``text``)
    through the slot of the variable, with no request. (the note, None) when
    the runtime accepts it, else (None, the fault in fixed words)."""
    slot = session.slots[variable]
    copied = with_definition_note(proposal, year, reason, note=text)
    try:
        # The transport fills the task identity again from the trusted task.
        slot.dispatch(SUBMIT_TOOL, {"variable": variable, "proposal": copied})
    except Exception as error:  # noqa: BLE001 - the keep stays, with a flag
        return None, NOTE_FAULT.format(error=type(error).__name__)
    if not slot.accepted_persisted:
        return None, NOTE_FAULT.format(error="the check refused it")
    return copied["limitations"][-1]["issue"], None


def _write_record(attempt: Path, root: Path, record: Mapping[str, Any]) -> None:
    section_session._atomic_json(attempt / RECORD_FILE, dict(record), root=root)


def _finish_change(survey: Path, payload: Any, root: Path, attempt: Path, variable: str,
                   section: str, batch: str, started_at: str, fill_attempt: Path | None,
                   record: Mapping[str, Any]) -> None:
    """The task record of a new attempt of the second look, which makes it
    the current attempt, and its second-look.json. The task names the
    fill's attempt (revision_of), so the card log links them."""
    fields: dict[str, Any] = {"second_look": True}
    if fill_attempt is not None:
        fields["revision_of"] = fill_attempt.name
    section_session.write_fill_task(attempt, root, payload, variable=variable,
                                    section=section, batch=batch, started_at=started_at,
                                    agent=LOOK_AGENT, fields=fields)
    _write_record(attempt, root, record)


def _log_event(survey: Path, section: str, variable: str, record: Mapping[str, Any],
               batch: str, session: SecondLookSession) -> None:
    """One card-log event of the second look of one variable: the triggers,
    the outcome and the requests of the session. A failed write never stops
    the run."""
    attempt = f"{batch}-{variable}" if record.get("outcome") == CHANGED \
        or record.get("note") else record.get("fill_attempt")
    try:
        usage = dict(session.runner.usage())
    except Exception:  # noqa: BLE001 - the cost then holds the requests only
        usage = {}
    card_log.second_look_event(
        survey, agent=section, variable=variable, attempt_id=attempt,
        parent_attempt_id=record.get("fill_attempt"),
        triggers=[str(item.get("kind")) for item in record.get("triggers") or []],
        outcome=str(record.get("outcome")), cause_kind=record.get("cause_kind"),
        requests=int(record.get("requests") or 0),
        input_tokens=int(usage.get("input_tokens") or 0),
        output_tokens=int(usage.get("output_tokens") or 0),
        logged_as=batch)


# ---------------------------------------------------------------------------
# the lens and the second look after one fill of the run
# ---------------------------------------------------------------------------


def eligible(record: Mapping[str, Any] | None) -> bool:
    """True for a record of the fill that a second look may take: not a
    skip of the design and not a decided card."""
    return isinstance(record, Mapping) and not record.get("skip") \
        and not record.get("decided")


def after_fill(survey: Path, payload: Any, *, section: str, names: Sequence[str],
               variables: Sequence[str], find: Mapping[str, Any], drafts: Any,
               looks: RunLooks, runner_factory: Callable[..., Any] | None,
               column_loader: Callable[[], Mapping[str, Any]],
               status: Callable[..., None] | None, screen: Any,
               step: Callable[[str], None] | None = None,
               labor_universe: Mapping[str, Any] | None = None,
               column_index: bool = False,
               batch_proposals: Mapping[str, Mapping[str, Any]] | None = None,
               ) -> tuple[str, ...]:
    """The user lens and the second look after one fill.

    ``names`` are the variables of the fill and ``variables`` every
    variable of the agent. The answer is the variables that got a new
    attempt, so the run computes their drafts again. The run stops the lens
    and the second looks for the rest of the run after STOP_AFTER sessions
    in a row with no answer, and at once on a gateway error, with one flag
    line. Another error gives one dim line, and the run goes on. A Ctrl-C
    goes up."""
    if looks.stopped is not None:
        return ()
    context = benchmark_tools.context_of(survey)
    records = {name: drafts.results.get(name) for name in names}
    code_flags = {name: list(record.get("triggers") or [])
                  for name, record in records.items()
                  if eligible(record) and record.get("triggers")}
    judged = [name for name, record in records.items()
              if eligible(record) and record.get("status") == draft_results.DRAFT]
    missing_codes: dict[str, list[dict[str, Any]]] = {}
    try:
        missing_codes = _missing_codes(survey, payload, section, judged, drafts,
                                       column_loader)
    except Exception:  # noqa: BLE001 - the lens then sees no code list
        missing_codes = {}
    lens_flags: dict[str, str] = {}
    try:
        if judged:
            if step is not None:
                step(LENS_STEP)
            lens_flags = _run_lens(survey, payload, section=section, variables=variables,
                                   judged=judged, drafts=drafts, context=context,
                                   missing_codes=missing_codes,
                                   runner_factory=runner_factory, status=status,
                                   screen=screen, looks=looks)
            if looks.stopped is not None:
                return ()
        flagged: dict[str, list[dict[str, Any]]] = {}
        for name in names:
            found = list(code_flags.get(name) or [])
            if name in lens_flags:
                found.append({"kind": LENS, "reason": lens_flags[name]})
            if found:
                flagged[name] = found
        if not flagged:
            screen.dim(NOTHING_FLAGGED.format(agent=section))
            return ()
        screen.mark("flag", FLAGGED_LINE.format(agent=section, names=", ".join(flagged)),
                    whole=True)
        if step is not None:
            step(LOOK_STEP)
        result = run_look(survey, payload, section=section, flagged=flagged, find=find,
                          drafts=drafts, runner_factory=runner_factory,
                          column_loader=column_loader, status=status, context=context,
                          labor_universe=labor_universe, column_index=column_index,
                          batch_proposals=batch_proposals, missing_codes=missing_codes)
    except KeyboardInterrupt:
        raise
    except Exception as error:  # noqa: BLE001 - the fills and the cards go on
        fault = section_session.gateway_fault(error)
        if fault is not None:
            _stop(screen, looks, STOP_GATEWAY.format(status=fault))
            return ()
        screen.dim(LOOK_FAULT.format(agent=section, error=type(error).__name__))
        looks.answered(False)
        _stop_line(screen, looks)
        return ()
    looks.sessions.append({"agent": section, "kind": "look", "requests": result.requests,
                           "flagged": list(flagged), "changed": list(result.changed)})
    looks.answered(result.answered)
    if result.answered:
        changed = sum(1 for record in result.records.values()
                      if record["outcome"] == CHANGED)
        kept = sum(1 for record in result.records.values() if record["outcome"] == KEPT)
        screen.mark("done", LOOK_DONE.format(agent=section, changed=changed, kept=kept),
                    whole=True)
    else:
        screen.mark("flag", LOOK_NOTHING.format(agent=section,
                                                stop=result.stop or STOP_WORDS["ended"]),
                    whole=True)
    _stop_line(screen, looks)
    return result.changed


def _stop(screen: Any, looks: RunLooks, reason: str) -> None:
    looks.stopped = reason
    screen.mark("flag", RUN_STOP.format(reason=reason), whole=True)


def _stop_line(screen: Any, looks: RunLooks) -> None:
    """The flag line of a stop after STOP_AFTER sessions with no answer,
    once."""
    if looks.stopped == STOP_NO_ANSWER and not looks.said:
        looks.said = True
        screen.mark("flag", RUN_STOP.format(reason=looks.stopped), whole=True)


def _run_lens(survey: Path, payload: Any, *, section: str, variables: Sequence[str],
              judged: Sequence[str], drafts: Any, context: Any,
              missing_codes: Mapping[str, list[dict[str, Any]]],
              runner_factory: Callable[..., Any] | None,
              status: Callable[..., None] | None, screen: Any,
              looks: RunLooks) -> dict[str, str]:
    """The lens of one fill. A lens with no valid answer counts as a
    session with no answer and flags nothing. A gateway error goes up."""
    inputs = section_session.fill_inputs(survey, payload, section=section,
                                         names=list(judged))
    batch = (datetime.now(timezone.utc).strftime(f"%Y%m%d-%H%M%S-%f-{section}-lens-")
             + uuid.uuid4().hex[:8])
    part = lens_part(Path(survey).name, section, variables, judged, drafts, context,
                     missing_codes)
    flags: dict[str, str] | None = None
    requests = 0
    try:
        lens = Lens(section=section, part=part, judged=judged,
                    runner_factory=runner_factory, status=status,
                    request_log_path=inputs.log_path,
                    output_root=inputs.harmonization_root, batch_id=batch,
                    survey_id=Path(survey).name)
        try:
            flags = lens.run()
        finally:
            requests = lens.requests
    except KeyboardInterrupt:
        raise
    except Exception as error:  # noqa: BLE001 - a lens fault flags nothing
        if section_session.gateway_fault(error) is not None:
            raise
        flags = None
    looks.sessions.append({"agent": section, "kind": "lens", "requests": requests,
                           "flagged": sorted(flags or {})})
    looks.answered(flags is not None)
    if flags is None:
        screen.dim(LENS_NO_ANSWER.format(agent=section))
        _stop_line(screen, looks)
        return {}
    return flags


def _missing_codes(survey: Path, payload: Any, section: str, judged: Sequence[str],
                   drafts: Any, column_loader: Callable[[], Mapping[str, Any]]
                   ) -> dict[str, list[dict[str, Any]]]:
    """The codes to missing of each judged variable (codes_to_missing)."""
    if not judged:
        return {}
    shared, _tasks, categorical, _assigned = questionnaire_extract._verified_find_inputs(
        payload, section)
    profiles = section_session.ColumnProfileStore(shared.get("columns") or [], categorical)
    columns = column_loader()
    found = {}
    for name in judged:
        proposal = _proposal_of(run_common._current_attempt(survey, payload, variable=name))
        if proposal is None:
            continue
        column = drafts.column(name) if name in drafts else None
        rows = len(column) if column is not None else 0
        mask, _words = draft_results.universe(name, drafts, rows) if rows else (None, "")
        codes = codes_to_missing(proposal, columns, profiles, mask)
        if codes:
            found[name] = codes
    return found


def before_record(attempt_root: Path | str) -> dict[str, Any] | None:
    """The stored ILOSTAT record of the fill's draft for the column "before"
    of the card (stored_compare.refresh), from second-look.json of a card
    that the second look changed, or None."""
    record = proposal_review.second_look_record(attempt_root)
    found = record.get("before_ilostat") if isinstance(record, Mapping) else None
    return dict(found) if isinstance(found, Mapping) else None


__all__ = ["CHANGED", "DEFINITION", "IMPLIED_ANSWER", "KEEP_TOOL", "KEPT", "LENS",
           "LENS_AGENT", "LENS_TOOL", "LOOK_AGENT", "Lens", "LookResult", "RunLooks",
           "SecondLookError", "SecondLookSession", "STOPPED", "TOTAL_GAP", "TRUE_RESULT",
           "VALID_INCLUSION", "after_fill", "before_record", "check_flags",
           "codes_to_missing", "found_words", "lens_part", "offered", "result_view",
           "run_look", "summary_words", "total_words", "uncited_parts", "verdict"]
