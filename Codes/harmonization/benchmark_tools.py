"""The benchmarks of a harmonization run: the fetch, the look-ups and the
comparison with published figures.

Added (2026-10-02, benchmarks). On GHA 2025 the weight card had no
population, because nothing in the run started the benchmark fetch. Owner,
2026-10-02: "we need to give the agent a WDI agent tool, like it can use the
ILOStat and WDI to look up values for population, etc...unemployment rates
for a given year, etc.." and "ok do it". His additions: "can it reason using
information from WDI, like the agent would say, oh, variable x gives too
high of a no education % relative to WDI but variable y is a little closer",
"or maybe can it look at the official report to see how they report
education rates?", "if it cannot find the report, then it should not keep
looking for it... and stop okay?" and "same thing for WDI if its not there,
then lets say the exact year is not there, then we can benchmark with other
available information".

The parts of this module:

* ``start`` runs before the first paid step of a run (run_start.check).
  When Work/harmonization/benchmarks.json is missing or holds no
  population, it asks the fetch question of
  benchmarks.fetch_consent_lines and runs benchmarks.build_cache. A no, the
  end of input and a failed fetch print one line, and the run goes on. The
  run context lives in this process only (``RunContext``).
  CHANGED (2026-10-03, compare): the look-up question is gone, and the
  look-ups are always allowed in a run. Owner, 2026-10-03: "ok pls remove
  the part where it asys "agents may look up WDI and ILOSTAT values for GHA"
  we dont care no need for permission". The fetch question also comes when
  the last fetch had a failed request (needs_fetch).
  CHANGED (2026-10-03, ilopop): when WDI gives no population, the fetch takes
  it from ILOSTAT (UN estimates), and the fetch line names the fallback in
  one dim line. Owner, 2026-10-03: "Yes. take it from ILOSTAT".
* ``SessionBenchmarks`` gives a session its tools. ``lookup_benchmark``
  (when the run context allows the look-ups) gives one WDI or ILOSTAT value,
  with the year fallback of benchmarks.lookup and the other series of
  ALTERNATES, within LOOKUP_BUDGET look-ups for each variable.
  ``compute_shares`` gives the weighted shares of a candidate coding of a
  variable of COMPARISONS, with the approved weight and the approved age.
  ``compare_with_report`` records one figure of the official report, after
  code finds the quote on its page. The reads of the report have a budget of
  REPORT_BUDGET calls. No report in the document list offers no report tool.
* ``card_lines`` gives the COMPARE block of the card from the comparison.json
  of the attempt, which the session writes when it accepts the proposal of a
  variable of COMPARISONS.

What leaves the machine: the country code, the years and the indicator id,
inside a URL to api.worldbank.org or rplumber.ilo.org. The fetch sends them
after a yes to the fetch question. Since 2026-10-03, a lookup and a
catalogue download ask no question.
No survey data leaves. The tools send the model percentages, years and the
published values, never a respondent value. No model call happens here.

CHANGED (2026-10-03, compare): a comparison on request. Owner, 2026-10-03:
"Yes, we need that, not just for ILOSTAT, but also for WDI and the official
report. so i can ask it, can you compare our estimates with the official
report or ILOSTAT? If not vailable taht year, it uses the nearest year by
default but flags it". The parts that this change adds:

* ``search_ilostat`` and ``search_wdi`` search the ILOSTAT catalogue and the
  WDI indicator list. The first search of a catalogue downloads it once,
  with no question, and keeps it in benchmark_catalogues.json. A search does
  not count against the lookups.
* ``lookup_benchmark`` also takes any ILOSTAT series id with the filters
  sex, classif1 and classif2. The answer names the year that it used.
* A session of one card (the [s] conversation, and the comparison of the
  lstatus card) is bound to the card (CardBinding). ``compute_shares`` then
  also gives the weighted share of chosen codes of the card's result among
  chosen codes, for an age group and a sex, and ``record_comparison`` keeps
  one row: the source, the id and the filters (or the report page and its
  checked quote), the year, the published value and the pairing in words.
  Code computes ours and the gap; a typed ours is refused. The row goes into
  comparison.json of the card's attempt at once, so the card shows it.
* ``card_lines`` shows each row on one line, then the pairing and the
  filters, a flag for a year that is not the survey year, and the flag of a
  gap of more than 10 points.

CHANGED (2026-10-04, code compare): the stored series. Owner, 2026-10-04: "so
it shoudl shortlist the relevant indicators already in our series rather than
looking up the entire series... and its just code i dont understand why its
using reasoning? its just code you can run". The parts that this change adds
or changes:

* ``card_share`` is the share of ``_ours`` as a function, so code computes
  the stored comparison of a card (stored_compare.py) with the same rules:
  the approved weight, the approved age for an age group, and at least 30
  people.
* ``card_lines`` shows the stored comparison first (stored_compare.lines),
  when comparison.json holds one.
* ``needs_fetch`` is also True when benchmarks.json holds no stored series
  (a cache from before 2026-10-04), so the next run asks the fetch question
  that it asks today. No new question.
* ``search_ilostat`` and ``search_wdi`` give the stored series of the
  session's variables that match the words first, then the catalogue.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path
import sys
import textwrap
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "benchmarks",
                CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmarks  # noqa: E402
import document_text  # noqa: E402
import shortlist  # noqa: E402
import theme  # noqa: E402 - Codes/readiness
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # noqa: E402 - Codes/readiness

LOOKUP_TOOL = "lookup_benchmark"
SHARES_TOOL = "compute_shares"
REPORT_TOOL = "compare_with_report"
# CHANGED (2026-10-03, compare): the search tools and the comparison rows.
SEARCH_ILOSTAT_TOOL = "search_ilostat"
SEARCH_WDI_TOOL = "search_wdi"
RECORD_TOOL = "record_comparison"
SEARCH_TOOLS = {SEARCH_ILOSTAT_TOOL: ("ilostat", "ILOSTAT"),
                SEARCH_WDI_TOOL: ("wdi", "WDI")}
# Added (2026-11-04, benchmark weights): the one weighted share tool of the
# agents (weighted_share_table). Owner, 2026-11-04: "Just do the one
# weighted share tool for the agents." Every session with lookup_benchmark
# gets it: the fill, the second look and the card talk.
WEIGHTED_TOOL = "weighted_shares"
TOOL_NAMES = frozenset({LOOKUP_TOOL, SHARES_TOOL, REPORT_TOOL, SEARCH_ILOSTAT_TOOL,
                        SEARCH_WDI_TOOL, RECORD_TOOL, WEIGHTED_TOOL})
# The comparison tools. CHANGED (2026-10-08, no word triggers): every
# message of the [s] conversation gets them, and the token question comes at
# the first of them that the agent calls (card_conversation). They came only
# with a message that asked to compare (asks_compare). lookup_benchmark
# stays in every message, as before.
COMPARE_TOOLS = frozenset({SEARCH_ILOSTAT_TOOL, SEARCH_WDI_TOOL, SHARES_TOOL,
                           REPORT_TOOL, RECORD_TOOL})
# CHANGED (2026-10-08, no word triggers): COMPARE_WORDS (compare,
# comparison, benchmark, official report, WDI, ILOSTAT), asks_compare and
# compare_only are gone. They read the words of the person's message in
# [s]. Owner, 2026-10-08: "Agree let th emodel judge by meaning not word
# rules. please no word triggers...".
# CHANGED (2026-10-27, check audit): _REPORT and asks_report are gone too,
# with their only caller benchmark_compare.compare_card.
SOURCES = ("report", "WDI", "ILOSTAT")
COMPARISON_FILE = "comparison.json"
# The budgets of one variable in one session (owner additions 6 and 7).
LOOKUP_BUDGET = 3
REPORT_BUDGET = 3
# A gap of more than this many points is a flag with its numbers, never a
# fail (owner addition 5).
GAP_FLAG_POINTS = 10.0
# compute_shares refuses an age group with fewer people than this that have
# a weight and a mapped code, so a share never describes a few people.
MIN_SHARE_ROWS = 30
# The approved columns that compute_shares reads.
SHARE_INPUTS = ("weight", "age")

# -- the words of the start ------------------------------------------------
FETCH_PROMPT = "Type yes to fetch them (Enter skips): "
FETCH_NO = "No benchmark fetch: you said no. The weight card shows no population."
FETCH_NO_ANSWER = ("No benchmark fetch: there was no answer. The weight card shows "
                   "no population.")
FETCH_NO_IDENTITY = "No benchmark fetch: {reason}"
FETCH_FAILED = ("The benchmark fetch failed: no web request answered. The weight "
                "card shows no population.")
FETCH_NO_POPULATION = ("benchmark fetch: no WDI population within {window} years of "
                       "{year}{sep}{counts}. The weight card shows no population.")
FETCH_DONE = "benchmark fetch: population of {year}{note}{sep}{counts}"
# CHANGED (2026-10-03, compare): LOOKUP_QUESTION is gone. It was "The agents
# may look up WDI and ILOSTAT values for {country}. Each lookup sends the
# country code, the year and the indicator id to api.worldbank.org or
# rplumber.ilo.org, and no survey data. Allow? (y/n)". Owner, 2026-10-03: "ok
# pls remove the part where it asys "agents may look up WDI and ILOSTAT values
# for GHA" we dont care no need for permission". A run allows the look-ups,
# the search tools and the two catalogue downloads with no question.

# -- the words of the tools ------------------------------------------------
NAME_VARIABLE = "Name a variable of this session: {names}."
BAD_YEAR = ("The year must be a whole number from {low} to {high} (at most 5 "
            "years from the survey year), or left out.")
UNKNOWN_ID = ("{indicator} is not a known indicator: give a WDI id such as "
              "SP.POP.TOTL or an ILOSTAT series such as ILOSTAT:unemployment_rate.")
LOOKUP_FAILED = "The lookup of {indicator} failed ({error}). Continue without it."
NO_BENCHMARK = "no benchmark found; continue without it"
BUDGET_USED = ("The {budget} lookups of {variable} are used. Continue with the "
               "values found.")
NONE_LINE = "no benchmark available for {what}"
CLOSED = "no benchmark available for {what}; continue without it"
REPORT_FIRST = ("Look in the official report first ({reports}). The WDI education "
                "values check a coding only when the report gives no figure.")
REPORT_GIVES = ("The official report gives the figure of {variable}, so the WDI "
                "education values are not used.")
REPORT_SPENT = ("the table was not found in {report}; continue without the "
                "comparison")
# CHANGED (2026-10-03, benchmarks finish): the line was "no official report in
# Doc: no comparison", and it showed above the WDI comparison table. Only the
# comparison with a report is off.
NO_REPORT = "no official report in Doc: no comparison with a report"
QUOTE_NOT_FOUND = ("The quote is not on page {page} of {report}. Copy the words "
                   "of the table as they are on the page.")
FIGURE_NOT_IN_QUOTE = "The figure {figure} is not in the quote."
# The shortest quote of a report table, in characters with no spaces, so a
# figure alone is never its own evidence.
MIN_QUOTE_CHARS = 12
SHORT_QUOTE = ("Quote at least {chars} characters of the table, with the words "
               "around the figure.")
# CHANGED (2026-10-03, compare): the words of the search tools and of the
# comparison rows.
BAD_WORDS = "Give the words of the search: 2 to 120 characters."
CATALOGUE_FAILED = ("The {source} catalogue did not download ({error}). Continue "
                    "without the search.")
SEARCH_NONE = "no {source} series matches {words}"
SEARCH_HOW = {
    "ILOSTAT": ("Look up a series with lookup_benchmark: its id, and the filters "
                "sex, classif1 and classif2 as codes, for example SEX_T, "
                "AGE_YTHADULT_YGE25 or EDU_ISCED11_3. A breakdown with no filter "
                "gives one row for each code."),
    "WDI": ("Look up an indicator with lookup_benchmark and its id. A WDI id holds "
            "no breakdown, and the catalogue gives no years; the lookup names the "
            "year that it used."),
}
TYPED_OURS = ("Code computes ours. Give in ours the codes, the among codes, the "
              "age group and the sex, not a number.")
LOOK_UP_FIRST = ("Look up {indicator}{filters} with lookup_benchmark in this "
                 "session first. Code takes the published value and its year from "
                 "that answer.")
CARD_RESULT_FAILED = ("The result of the card could not be computed again ({error}). "
                      "No comparison.")
NEEDS_APPROVAL = "{names} {verb} no approval in this run, so ours cannot use {them}."
# The flag of a row whose year is not the survey year (owner, 2026-10-03: "If
# not vailable taht year, it uses the nearest year by default but flags it").
OURS_LINE = "ours: the result of this card, with the approved weight"
# Added (2026-11-04, benchmark weights): the one message of a weight that is
# blank, or 0 or less, in every row. Every screen shows these words: the
# NUMBERS block, the COMPARE block, the BENCHMARKS table and the before and
# after lines of a second look. Before, the screens said "fewer than 30
# people with a weight", "no one in the people aged minlaborage or older"
# or "The approved weight is missing" for the same state. Owner,
# 2026-11-04: "Yes please do the weights fix adn the spacing".
# CHANGED (2026-11-04, check round 1): the words name a weight of 0 or less
# too. A weight of 0 in every row said "blank in every row" before.
WEIGHT_BLANK = ("The column weight is blank, or 0 or less, in every row, so code "
                "gives no weighted figure.")
# The flag of a weight that is blank, or 0 or less, in part of the rows
# (weight_part_words). The weighted figures leave those rows out, as the GLD
# rule leaves a blank weight out of the universe.
WEIGHT_PART = ("{rows} a blank weight or a weight of 0 or less, so the weighted "
               "figures leave them out.")
# Added (2026-11-04, benchmark weights): the answer of the weighted share
# tool when the weight has no draft and no approval. No count of rows takes
# the place of a population figure.
NO_WEIGHT_SHARE = ("The weight has no draft or approval, so code gives no weighted "
                   "share. A count of rows is not comparable with a published figure.")
NO_RESULT_SHARE = "{variable} has no draft and no approved result in this run."

# The words of a lookup in the live line.
_ACTION = {LOOKUP_TOOL: "looking up {indicator}",
           SHARES_TOOL: "computing the shares of {variable}",
           REPORT_TOOL: "checking a figure of the official report",
           SEARCH_ILOSTAT_TOOL: "searching the ILOSTAT catalogue",
           SEARCH_WDI_TOOL: "searching the WDI catalogue",
           RECORD_TOOL: "recording a comparison of {variable}",
           WEIGHTED_TOOL: "computing the weighted shares of {variable}"}

# The doc-review types and the name tags of an official report (owner
# addition 5: "doc-review type annual_report or quarterly_report, names _AR-,
# _QR-, _MR- in Doc/Technical"). monthly_report is the doc-review type of a
# name with _MR-.
REPORT_TYPES = frozenset({"annual_report", "quarterly_report", "monthly_report"})
REPORT_TAGS = ("_AR-", "_QR-", "_MR-")

# The other series that measure the same thing for the same population, by
# lookup id (owner addition 7, step c). The list is short and fixed.
ALTERNATES: dict[str, tuple[str, ...]] = {
    "SL.UEM.TOTL.ZS": ("ILOSTAT:unemployment_rate",),
    "SL.UEM.TOTL.MA.ZS": ("ILOSTAT:unemployment_rate_male",),
    "SL.UEM.TOTL.FE.ZS": ("ILOSTAT:unemployment_rate_female",),
    "ILOSTAT:unemployment_rate": ("SL.UEM.TOTL.ZS",),
    "ILOSTAT:unemployment_rate_male": ("SL.UEM.TOTL.MA.ZS",),
    "ILOSTAT:unemployment_rate_female": ("SL.UEM.TOTL.FE.ZS",),
    "SL.AGR.EMPL.ZS": ("ILOSTAT:share_agriculture",),
    "SL.IND.EMPL.ZS": ("ILOSTAT:share_industry",),
    "SL.SRV.EMPL.ZS": ("ILOSTAT:share_services",),
    "ILOSTAT:share_agriculture": ("SL.AGR.EMPL.ZS",),
    "ILOSTAT:share_industry": ("SL.IND.EMPL.ZS",),
    "ILOSTAT:share_services": ("SL.SRV.EMPL.ZS",),
}

# The comparisons of a coding with published figures, by GLD variable. Each
# WDI indicator that matches a threshold of the GLD codes names it; another
# education indicator is "not comparable" (owner addition 5: "Compare only
# the thresholds that match the GLD categories (upper secondary complete =
# educat7 >= 5); show the others as "not comparable"").
EDUCATION_PREFIX = "SE."
COMPARISONS: dict[str, dict[str, Any]] = {
    "educat7": {
        "codes": (1, 2, 3, 4, 5, 6, 7),
        "indicators": {
            "SE.PRM.CUAT.ZS": {"at_least": 3, "age_min": 25,
                               "words": "educat7 >= 3 (primary complete or more)"},
            "SE.SEC.CUAT.UP.ZS": {"at_least": 5, "age_min": 25,
                                  "words": "educat7 >= 5 (secondary complete or more)"},
        },
    },
}


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def _refused(reason: str) -> str:
    return _json({"status": "refused", "reason": reason})


def _key(folder: Path | str) -> str:
    return str(Path(folder).resolve())


def year_flag(used: Any, survey_year: Any) -> str | None:
    """"2024, 1 year before the survey", or None for the survey year or an
    unknown year (Added 2026-10-03, compare)."""
    note = benchmarks.year_note("", used, survey_year)
    return note.strip() if note else None


@dataclass
class CardBinding:
    """The card of a session that compares (Added 2026-10-03, compare).

    ``root`` is the attempt folder of the card, ``variable`` its variable
    and ``values`` gives the result column of the card (card_values). The
    rows of record_comparison go into comparison.json of ``root``."""

    root: Path
    variable: str
    values: Callable[[], Sequence[Any]]


class CardValuesError(RuntimeError):
    """The result column of a card cannot be computed again."""


def _card_error(error: BaseException) -> str:
    """The error text of CARD_RESULT_FAILED.

    Added (2026-11-14, card text has no limit). Owner, 2026-11-14: "No text
    cut please". A known error gives its whole message. Before, the card
    and the model got the first 120 characters of any error. An error of
    another type can hold a data value, so it gives its type name only."""
    import run_common  # noqa: PLC0415 - it imports the card modules

    if isinstance(error, CardValuesError):
        message = " ".join(str(error).split())
    else:
        message = run_common.known_error_text(error)
    return message or run_common.safe_error_name(error)


def card_values(survey: Path | str, payload: Any, card_root: Path | str, *,
                section: str,
                column_loader: Callable[[], Mapping[str, Any]] | None = None
                ) -> Callable[[], list[Any]]:
    """The result column of a card, computed once when a share needs it.

    Added (2026-10-03, compare). The column is the one that the run executed
    for the card in this pass (the store holds it), or the saved proposal of
    the card executed again with the approved columns of the run
    (approved_columns.replay). Its result revision must be the one of the
    card's result.json, so ours is a share of the result that the card
    shows. Nothing is written, and no value leaves this process."""
    root = Path(card_root)
    held: dict[str, list[Any]] = {}

    def values() -> list[Any]:
        if "column" in held:
            return held["column"]
        import approved_columns  # noqa: PLC0415 - it imports the card modules
        import proposal_review  # noqa: PLC0415

        variable = root.parent.parent.name
        result = proposal_review._read_result(root)
        revision = (result or {}).get("result_revision")
        if not revision:
            raise CardValuesError("the card has no result")
        found = context(root.parents[3])
        store = found.store if found is not None else None
        if store is None:
            raise CardValuesError("the run holds no approved columns")
        kept = store.held(root, variable) if hasattr(store, "held") else None
        if kept is not None and kept[1] == revision:
            column = list(kept[0])
        else:
            column, again = approved_columns.replay(
                Path(survey), payload, root, store=store, section=section,
                column_loader=column_loader)
            if again != revision:
                raise CardValuesError("the result came back with another revision")
        held["column"] = list(column)
        return held["column"]

    return values


# ---------------------------------------------------------------------------
# the run context
# ---------------------------------------------------------------------------


@dataclass
class RunContext:
    """The benchmark answers of one run, in this process only.

    ``lookups`` is True when the run allows the look-ups. CHANGED
    (2026-10-03, compare): ``start`` sets it True with no question; a test
    can register a context with False. ``store`` is the
    store of the approved columns of the run (section_run.RunState), bound
    by bind_store.

    CHANGED (2026-11-04, benchmark weights): ``drafts`` is the draft store
    of the run (draft_results.DraftStore), bound by bind_drafts. The
    weighted share tool reads it: an approved column, else the draft."""

    survey: Path
    folder: Path
    country: str
    year: int
    lookups: bool
    opener: Any = None
    store: Any = None
    drafts: Any = None

    @property
    def cache(self) -> Path:
        return self.folder / benchmarks.CACHE_NAME

    @property
    def catalogues(self) -> Path:
        """benchmark_catalogues.json (Added 2026-10-03, compare)."""
        return self.folder / benchmarks.CATALOGUE_NAME


_RUNS: dict[str, RunContext] = {}
# The web opener of start when its caller gives none. None is the real
# opener of benchmarks.py; a test sets a fake.
OPENER: Any = None


def clear() -> None:
    """Forget every run context (for the tests)."""
    _RUNS.clear()


def _folder(survey: Path | str) -> Path:
    import question_index  # noqa: PLC0415

    return Path(question_index.harmonization_folder(survey))


def register(found: RunContext) -> RunContext:
    """Keep the run context of one Work/harmonization folder (start, and
    the tests)."""
    _RUNS[_key(found.folder)] = found
    return found


def context(folder: Path | str | None) -> RunContext | None:
    """The run context of one Work/harmonization folder, or None."""
    if folder is None:
        return None
    return _RUNS.get(_key(folder))


def context_of(survey: Path | str) -> RunContext | None:
    """The run context of one survey, or None (Added 2026-10-03, compare)."""
    try:
        return _RUNS.get(_key(_folder(survey)))
    except Exception:  # noqa: BLE001 - a folder outside the layout has none
        return None


def bind_store(survey: Path | str, store: Any) -> None:
    """Give the run context of the survey its store of approved columns.
    Nothing happens when the run asked no benchmark question."""
    try:
        found = _RUNS.get(_key(_folder(survey)))
    except Exception:  # noqa: BLE001 - a folder outside the layout has none
        return
    if found is not None:
        found.store = store


def bind_drafts(survey: Path | str, drafts: Any) -> None:
    """Give the run context of the survey the draft store of the run, for
    the weighted share tool (Added 2026-11-04, benchmark weights). Nothing
    happens when the run asked no benchmark question."""
    try:
        found = _RUNS.get(_key(_folder(survey)))
    except Exception:  # noqa: BLE001 - a folder outside the layout has none
        return
    if found is not None:
        found.drafts = drafts


# ---------------------------------------------------------------------------
# the start: the fetch question (the look-up question is gone, 2026-10-03)
# ---------------------------------------------------------------------------


def _answer(screen: Any, prompt: str) -> str | None:
    """One answer without its end spaces, or None at the end of input."""
    # CHANGED (2026-10-15, reply style): the question color of theme.py.
    answer = screen.ask(prompt, color=theme.QUESTION_COLOR)
    if answer is None:
        try:
            screen.end_prompt_line()
            screen.asking = False
        except Exception:  # noqa: BLE001 - a screen with no prompt line
            pass
        return None
    return answer.strip()


def _counts_text(result: Mapping[str, Any], sep: str) -> str:
    counts = result.get("counts") or {}
    wdi = counts.get("wdi") or (0, 0)
    ilostat = counts.get("ilostat") or (0, 0)
    return sep.join((f"WDI {wdi[0]} of {wdi[1]}", f"ILOSTAT {ilostat[0]} of {ilostat[1]}"))


def fetch_line(screen: Any, result: Mapping[str, Any], year: int) -> None:
    """The one line of a fetch that ran.

    CHANGED (2026-10-03, ilopop): a population from ILOSTAT adds one dim line
    under it that names the fallback (benchmarks.population_note), for example
    "WDI did not answer; the population comes from ILOSTAT (UN estimates)."
    Owner, 2026-10-03: "Yes. take it from ILOSTAT". The year note of an
    ILOSTAT population names ILOSTAT. A fetch with no ILOSTAT population keeps
    its one line."""
    sep = getattr(screen, "sep", ", ")
    if str(result.get("status")) != "written":
        screen.mark("flag", FETCH_FAILED, whole=True)
        return
    requests = int(result.get("requests") or 0)
    failed = int(result.get("failed_requests") or 0)
    if requests and failed >= requests:
        screen.mark("flag", FETCH_FAILED, whole=True)
        return
    cache = result.get("cache")
    counts = _counts_text(result, sep)
    if failed:
        counts += sep + f"{failed} of {requests} web requests failed"
    if not benchmarks.holds_population(cache):
        # CHANGED (2026-10-03, benchmarks finish): the line also names the
        # failed requests, because a failed WDI request also gives no
        # population. A fetch with no failed request keeps the line as before.
        screen.mark("flag", FETCH_NO_POPULATION.format(
            window=benchmarks.YEAR_WINDOW, year=year, sep=sep,
            counts=counts), whole=True)
        _fallback_line(screen, result)
        return
    used = benchmarks.population_year(cache)
    source = ("ILOSTAT" if benchmarks.population_source(cache)
              == benchmarks.ILOSTAT_POPULATION else "WDI")
    note = benchmarks.year_note(source, used, year)
    screen.mark("flag" if failed else "done", FETCH_DONE.format(
        year=used, note=f" ({note})" if note else "", sep=sep,
        counts=counts), whole=bool(failed))
    _fallback_line(screen, result)


def _fallback_line(screen: Any, result: Mapping[str, Any]) -> None:
    """The dim line that names the ILOSTAT fallback, when the fetch took a
    population from ILOSTAT (Added 2026-10-03, ilopop)."""
    note = result.get("population_note")
    if note:
        screen.dim(str(note), 4)


def needs_fetch(survey: Path | str) -> bool:
    """True when benchmarks.json is missing, does not read, or holds no
    population.

    CHANGED (2026-10-03, compare): also True when the last fetch had a
    failed request (benchmarks.failed_requests), so the next run asks the
    fetch question again. Owner, 2026-10-03: "when i did the --fresh, the
    question of fetching the bencharm rates and population was not asked".
    A request that answered with no value is not a failure.

    CHANGED (2026-10-03, ilopop): an ILOSTAT total population counts as a
    population (benchmarks.holds_population). Owner, 2026-10-03: "Yes. take
    it from ILOSTAT". A failed WDI request still makes the next run ask the
    fetch question again, as above, because the WDI rates are missing.

    CHANGED (2026-10-04, code compare): also True when the cache holds no
    block of stored series (shortlist.held), so a cache from before
    2026-10-04 gets the stored series at the next run. Owner, 2026-10-04:
    "so it shoudl shortlist the relevant indicators already in our series".
    The question is the fetch question of today."""
    try:
        cache = benchmarks.read_cache(benchmarks.cache_path(survey))
    except ValueError:
        return True
    # CHANGED (2026-10-25, benchmark counts): also True when the cache holds
    # no counts of the count tables (shortlist.counts_held), so a cache from
    # before 2026-10-25 gets the counts at the next run. The question is the
    # fetch question of today.
    return (not benchmarks.holds_population(cache)
            or benchmarks.failed_requests(cache) > 0
            or not shortlist.held(cache)
            or not shortlist.counts_held(cache))


def start(survey: Path | str, screen: Any, *, opener: Any = None) -> RunContext | None:
    """The benchmark questions before the first paid step of a run.

    The fetch question comes when benchmarks.json is missing or holds no
    population; a yes runs build_cache. A no, the end of input and a failed
    fetch print one line, and the run goes on. The return value is the run
    context, or None when the folder does not give the country and the year
    (one line). ``opener`` is the web opener of the tests (None: the real
    one).

    CHANGED (2026-10-03, compare): no look-up question; the run context
    allows the look-ups (owner: "we dont care no need for permission")."""
    survey = Path(survey).resolve()
    opener = opener if opener is not None else OPENER
    try:
        country, year_text = benchmarks._context_identity(survey)
        year = int(str(year_text).strip())
        folder = _folder(survey)
    except (ValueError, OSError, ImportError) as error:
        screen.dim(FETCH_NO_IDENTITY.format(reason=" ".join(str(error).split())[:150]))
        return None
    if needs_fetch(survey):
        lines = benchmarks.fetch_consent_lines(country, year)
        screen.blank()
        screen.line(lines[0])
        for line in lines[1:]:
            screen.dim(line, 4)
        answer = _answer(screen, FETCH_PROMPT)
        if answer is None:
            screen.dim(FETCH_NO_ANSWER)
        elif not ui.is_yes(answer):
            screen.dim(FETCH_NO)
        else:
            try:
                result = benchmarks.build_cache(survey, country=country, year=year,
                                                opener=opener, consented=True)
            except Exception:  # noqa: BLE001 - one line, and the run goes on
                result = {"status": "failed"}
            fetch_line(screen, result, year)
    return register(RunContext(survey=survey, folder=folder, country=country,
                               year=year, lookups=True, opener=opener))


# ---------------------------------------------------------------------------
# the official report in the document list
# ---------------------------------------------------------------------------


def report_documents(documents: Any) -> dict[str, str]:
    """{document id: file name} of each official report in the document
    list: a Doc/Technical document whose doc-review type is a report type,
    or whose name holds _AR-, _QR- or _MR-."""
    found: dict[str, str] = {}
    for fact in getattr(documents, "facts", None) or ():
        if not isinstance(fact, Mapping):
            continue
        name = str(fact.get("file") or "")
        if str(fact.get("folder") or "").casefold() != "technical":
            continue
        if fact.get("type") in REPORT_TYPES or any(tag in name for tag in REPORT_TAGS):
            found[str(fact.get("document_id"))] = name
    return found


# ---------------------------------------------------------------------------
# the tools of a session
# ---------------------------------------------------------------------------


def _grouping_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "properties": {
            "categories": {"type": "boolean"},
            "at_least": {"type": "integer"},
            "codes": {"type": "array", "minItems": 1, "maxItems": 20,
                      "uniqueItems": True, "items": {"type": "integer"}},
        },
        "additionalProperties": False,
    }


def _filters_schema() -> dict[str, Any]:
    code = {"type": "string", "minLength": 1, "maxLength": 48}
    return {"type": "object",
            "properties": {name: code for name in benchmarks.FILTER_NAMES},
            "additionalProperties": False}


def lookup_schema(variables: Sequence[str]) -> dict[str, Any]:
    # CHANGED (2026-10-03, compare): any ILOSTAT series id, with filters.
    return {
        "name": LOOKUP_TOOL,
        "description": (
            "Look up one published value for the country of the survey: a WDI "
            "indicator (an id such as SP.POP.TOTL or SL.UEM.TOTL.ZS), an "
            "ILOSTAT series of the fixed table (ILOSTAT:<row>, such as "
            "ILOSTAT:unemployment_rate), or any annual ILOSTAT series id (such "
            "as POP_XWAP_SEX_AGE_EDU_NB_A) with filters: sex, classif1 (for "
            "example an age band) and classif2 (for example an education level), "
            "as codes. A breakdown with no filter gives one row for each code. "
            "The value is of the year (the survey year when left out), or of "
            f"the nearest year with a value at most {benchmarks.YEAR_WINDOW} "
            "years away, or of another series that measures the same thing. "
            "The answer names the source, the year that it used and the gap. "
            "Name the variable that the value checks; each variable has "
            f"{LOOKUP_BUDGET} lookups. The lookup sends the country code, the "
            "years, the id and the filters, and no survey data."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": list(variables)},
                "indicator": {"type": "string", "minLength": 3, "maxLength": 60},
                "year": {"type": ["integer", "null"]},
                "filters": _filters_schema(),
            },
            "required": ["variable", "indicator"],
            "additionalProperties": False,
        },
    }


def search_schema(name: str) -> dict[str, Any]:
    """The schema of search_ilostat or search_wdi (Added 2026-10-03,
    compare)."""
    label = SEARCH_TOOLS[name][1]
    what = ("the ILOSTAT catalogue of annual series. Each hit gives the id, the "
            "title, the years and the breakdowns (for example sex, age, "
            "education)") if label == "ILOSTAT" else (
        "the WDI indicator list. Each hit gives the id, the title and the topics")
    return {
        "name": name,
        "description": (
            f"Search {what}, at most {benchmarks.SEARCH_LIMIT} hits. Give a few "
            "words, for example \"working-age population education\". The "
            "catalogue is downloaded once, and a search makes no web call after "
            "that. A search does not count against the lookups."),
        "input_schema": {
            "type": "object",
            "properties": {"words": {"type": "string", "minLength": 2,
                                     "maxLength": 120}},
            "required": ["words"],
            "additionalProperties": False,
        },
    }


def _ours_schema() -> dict[str, Any]:
    """The ours of a row: the codes of the card's result, the among codes,
    the age group and the sex (Added 2026-10-03, compare)."""
    code = {"type": ["integer", "string"]}
    return {
        "type": "object",
        "properties": {
            "codes": {"type": "array", "minItems": 1, "maxItems": 30, "items": code},
            "among": {"type": ["array", "null"], "minItems": 1, "maxItems": 60,
                      "items": code},
            "age_min": {"type": ["integer", "null"], "minimum": 0, "maximum": 120},
            "age_max": {"type": ["integer", "null"], "minimum": 0, "maximum": 120},
            "sex": {"type": "string", "enum": ["all", "male", "female"]},
        },
        "required": ["codes"],
        "additionalProperties": False,
    }


def card_shares_schema(variable: str, *, coding: Mapping[str, Any] | None
                       ) -> dict[str, Any]:
    """compute_shares of a session of one card (Added 2026-10-03, compare).

    The share of chosen codes of the card's result among chosen codes, for
    an age group and a sex, with the approved weight. ``coding`` is the
    schema of a candidate coding (the fill form) for a variable of
    COMPARISONS, or None."""
    properties: dict[str, Any] = {
        "variable": {"type": "string", "enum": [variable]},
        **_ours_schema()["properties"],
    }
    if coding is not None:
        properties.update(coding)
    return {
        "name": SHARES_TOOL,
        "description": (
            f"Compute the weighted share of codes of the result of this card "
            f"({variable}) among other codes of it (among: null for every code), "
            "for an age group (age_min, age_max) and a sex, with the approved "
            "weight. Example: the unemployment rate is codes [2] among [1, 2] of "
            "lstatus, age_min 15. It returns a percentage only, and no respondent "
            "value; a group needs at least "
            f"{MIN_SHARE_ROWS} people with a weight."
            + (" With coding, universe and grouping it gives the shares of a "
               "candidate coding of a source column, as in the fill."
               if coding is not None else "")),
        "input_schema": {
            "type": "object",
            "properties": properties,
            "required": ["variable"],
            "additionalProperties": False,
        },
    }


def weighted_schema() -> dict[str, Any]:
    """The schema of weighted_shares (Added 2026-11-04, benchmark weights):
    one GLD variable of the run, and the universe of _ours_schema with no
    codes."""
    universe = {key: value for key, value in _ours_schema()["properties"].items()
                if key != "codes"}
    return {
        "name": WEIGHTED_TOOL,
        "description": (
            "Compute the weighted share of each value of one GLD variable of this "
            "run, with the approved weight, or with the weight draft when the "
            "weight has no approval. The variable is its approved result, or its "
            "draft. The universe is among (null for every value that is not "
            "blank, or a list of codes), an age group (age_min, age_max) and a "
            "sex. Example: the unemployment rate is the share of code 2 of lstatus "
            "among [1, 2], age_min 15. The answer names the weight column and "
            "counts the rows with a blank weight. A universe needs at least "
            f"{MIN_SHARE_ROWS} people with a weight. Compare a published figure "
            "only with a share of this tool."),
        "input_schema": {
            "type": "object",
            "properties": {"variable": {"type": "string", "minLength": 1,
                                        "maxLength": 64},
                           **universe},
            "required": ["variable"],
            "additionalProperties": False,
        },
    }


def record_schema(variable: str, reports: Mapping[str, str]) -> dict[str, Any]:
    """The schema of record_comparison (Added 2026-10-03, compare)."""
    return {
        "name": RECORD_TOOL,
        "description": (
            "Record one comparison of the result of this card with a published "
            "figure, as one row of the COMPARE block of the card. source is "
            "WDI, ILOSTAT or report. For WDI and ILOSTAT, name the indicator and "
            "the filters of a lookup that you made in this session; code takes "
            "the published value and its year from that answer. For a lookup "
            "with several rows, pick names the codes of the published part, and "
            "among the codes of its whole for a series of counts. For the "
            "report, give the document, the page, the table, the age group, the "
            "figure and the words of the table as they are on the page; code "
            "checks the quote. "
            + ("The listed reports: " + ", ".join(
                f"{key} ({name})" for key, name in sorted(reports.items())) + ". "
               if reports else "No official report is in Doc. ")
            + "ours names the codes, the among codes, the age group and the sex; "
            "code computes ours and the gap. pairing says in words what is "
            "compared with what, for example \"ILOSTAT ISCED 3 to 8 vs ours "
            "educat7 >= 5\". A comparison never changes the proposal."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": [variable]},
                "source": {"type": "string", "enum": list(SOURCES)},
                "indicator": {"type": "string", "minLength": 3, "maxLength": 60},
                "filters": _filters_schema(),
                "pick": {"type": "array", "minItems": 1, "maxItems": 40,
                         "items": {"type": "string", "maxLength": 48}},
                "among": {"type": "array", "minItems": 1, "maxItems": 40,
                          "items": {"type": "string", "maxLength": 48}},
                "year": {"type": ["integer", "null"]},
                "published": {"type": ["number", "null"]},
                "document_id": {"type": "string", "maxLength": 80},
                "page": {"type": "integer", "minimum": 1},
                "table": {"type": "string", "maxLength": 200},
                "age_group": {"type": "string", "maxLength": 60},
                "quote": {"type": "string", "maxLength": 600},
                "ours": _ours_schema(),
                "pairing": {"type": "string", "minLength": 3, "maxLength": 160},
            },
            "required": ["variable", "source", "ours", "pairing"],
            "additionalProperties": False,
        },
    }


def shares_schema(variables: Sequence[str], columns: Sequence[str]) -> dict[str, Any]:
    """CHANGED (2026-10-07, small [s] context): ``columns`` no longer goes
    into the schema. Owner, 2026-10-06: "no thats fine... we need
    descriptions"."""
    del columns  # source_id names any column; _shares checks the name
    return {
        "name": SHARES_TOOL,
        "description": (
            "Compute the weighted shares of a candidate coding of the variable, "
            "with the approved weight, for an age group of the approved age. "
            "coding is a recode of one categorical column: source_id and the "
            "mapping rows (source_codes and the GLD target code). grouping is "
            "categories (the share of each GLD code), at_least (the share with "
            "a code at or above it) or codes (the share of a set of codes). The "
            "shares are over the people of the age group with a mapped code; "
            "the answer also gives the share with no mapped code. It returns "
            "percentages only, and no respondent value."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": list(variables)},
                "coding": {
                    "type": "object",
                    "properties": {
                        # CHANGED (2026-10-07, small [s] context): a string
                        # with its description; it was an enum of
                        # ``columns``. _shares refuses another column.
                        "source_id": {
                            "type": "string", "minLength": 1,
                            "description": (
                                "A categorical column of the assembled dataset "
                                "whose codes the payload lists, as the first "
                                "message lists it.")},
                        "mapping": {
                            "type": "array", "minItems": 1, "maxItems": 60,
                            "items": {
                                "type": "object",
                                "properties": {
                                    "source_codes": {
                                        "type": "array", "minItems": 1,
                                        "maxItems": 60,
                                        "items": {"type": ["string", "number"]}},
                                    "target": {"type": "integer"},
                                },
                                "required": ["source_codes", "target"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": ["source_id", "mapping"],
                    "additionalProperties": False,
                },
                "universe": {
                    "type": "object",
                    "properties": {
                        "age_min": {"type": "integer", "minimum": 0, "maximum": 120},
                        "age_max": {"type": ["integer", "null"], "minimum": 0,
                                    "maximum": 120},
                    },
                    "required": ["age_min"],
                    "additionalProperties": False,
                },
                "grouping": _grouping_schema(),
            },
            "required": ["variable", "coding", "universe", "grouping"],
            "additionalProperties": False,
        },
    }


def report_schema(variables: Sequence[str], reports: Mapping[str, str]) -> dict[str, Any]:
    return {
        "name": REPORT_TOOL,
        "description": (
            "Record one figure of the official report for the comparison of a "
            "variable: the document, the page, the table, the age group, the "
            "published percent, the grouping of the GLD codes that it matches, "
            "and the words of the table as they are on the page. Code checks "
            "that the quote is on the page and that the figure is in the quote."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": list(variables)},
                "document_id": {"type": "string", "enum": sorted(reports)},
                "page": {"type": "integer", "minimum": 1},
                "table": {"type": "string", "minLength": 1, "maxLength": 200},
                "age_group": {"type": "string", "minLength": 1, "maxLength": 60},
                "figure": {"type": "number", "minimum": 0, "maximum": 100},
                "quote": {"type": "string", "minLength": 1, "maxLength": 600},
                "grouping": _grouping_schema(),
            },
            "required": ["variable", "document_id", "page", "table", "age_group",
                         "figure", "quote", "grouping"],
            "additionalProperties": False,
        },
    }


def _code(value: Any) -> Any:
    """One code in the form that the shares compare: None for a missing
    value, a number for a value that reads as a number, else the text in
    lower case."""
    import checker_layer  # noqa: PLC0415

    if isinstance(value, bool) or checker_layer.missing(value):
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        number = float(text)
    except ValueError:
        return text.casefold()
    if not math.isfinite(number):
        return None
    return int(number) if number.is_integer() else number


def _number(value: Any) -> float | None:
    import checker_layer  # noqa: PLC0415

    if isinstance(value, bool) or checker_layer.missing(value):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def grouping_key(grouping: Mapping[str, Any]) -> str:
    """The key of one grouping: "categories", "at_least 5" or "codes 1,2"."""
    if grouping.get("at_least") is not None:
        return f"at_least {int(grouping['at_least'])}"
    if grouping.get("codes"):
        return "codes " + ",".join(str(int(code)) for code in sorted(grouping["codes"]))
    return "categories"


def grouping_words(variable: str, grouping: Mapping[str, Any]) -> str:
    if grouping.get("at_least") is not None:
        return f"{variable} >= {int(grouping['at_least'])}"
    if grouping.get("codes"):
        return f"{variable} in " + ", ".join(str(int(code)) for code in sorted(grouping["codes"]))
    return f"each code of {variable}"


def universe_words(universe: Mapping[str, Any]) -> str:
    low = universe.get("age_min")
    high = universe.get("age_max")
    if high is None:
        return f"aged {low}+"
    return f"aged {low} to {high}"


# The fields of ours and of record_comparison (Added 2026-10-03, compare).
OURS_FIELDS = ("codes", "among", "age_min", "age_max", "sex")
RECORD_FIELDS = ("variable", "source", "indicator", "filters", "pick", "among", "year",
                 "published", "document_id", "page", "table", "age_group", "quote",
                 "ours", "pairing")


def _codes_text(codes: Sequence[Any]) -> str:
    return ", ".join(str(code) for code in codes)


def _people_words(spec: Mapping[str, Any]) -> list[str]:
    """["aged 15+", "both sexes"]: the age group and the sex of a spec, as
    ours_words names them (Added 2026-11-04, benchmark weights)."""
    low, high = spec.get("age_min"), spec.get("age_max")
    if low is None and high is None:
        ages = "all ages"
    elif high is None:
        ages = f"aged {low}+"
    elif low is None:
        ages = f"aged {high} and under"
    else:
        ages = f"aged {low} to {high}"
    return [ages, {"male": "men", "female": "women"}.get(str(spec.get("sex")), "both sexes")]


def ours_words(variable: str, spec: Mapping[str, Any]) -> str:
    """"lstatus 2 among 1, 2, aged 15+, both sexes" (Added 2026-10-03,
    compare).

    CHANGED (2026-11-04, benchmark weights): the age group and the sex come
    from _people_words, with no change to the words."""
    ages, sex = _people_words(spec)
    among = spec.get("among")
    whole = "every code" if among is None else _codes_text(among)
    return (f"{variable} {_codes_text(spec.get('codes') or [])} among {whole}, "
            f"{ages}, {sex}")


def _coding_form(coding: Mapping[str, Any]) -> tuple[Any, ...]:
    """The coding in a form that two codings compare: the source and the
    set of (code, target) pairs."""
    pairs = set()
    for row in coding.get("mapping") or []:
        if not isinstance(row, Mapping):
            continue
        for code in row.get("source_codes") or []:
            pairs.add((str(_code(code)), str(row.get("target"))))
    return (str(coding.get("source_id")), tuple(sorted(pairs)))


@dataclass
class _Variable:
    """The benchmark state of one variable in one session."""

    lookups: int = 0
    found: list = field(default_factory=list)
    none: list = field(default_factory=list)
    closed: set = field(default_factory=set)
    budget_spent: bool = False
    report_calls: int = 0
    figures: list = field(default_factory=list)
    shares: dict = field(default_factory=dict)
    # CHANGED (2026-10-03, compare): each found answer of a lookup, by its id
    # and filters, for record_comparison.
    answers: dict = field(default_factory=dict)


class SessionBenchmarks:
    """The benchmark tools of one session (the fill, the lstatus session or
    the [s] conversation).

    ``lookup_benchmark`` is offered when the person allowed the look-ups.
    ``compute_shares`` is offered for a variable of COMPARISONS when the run
    holds the approved weight and age and a comparison can exist (a listed
    report, or the look-ups). ``compare_with_report`` is offered with it when
    the document list holds an official report.

    CHANGED (2026-10-03, compare): ``search_ilostat`` and ``search_wdi`` come
    with the look-ups. A session of one card (``card``, a CardBinding) gets
    ``compute_shares`` of the card's result and ``record_comparison`` when the
    run holds the approved weight and a comparison can exist; it gets no
    ``compare_with_report`` (record_comparison keeps the quote check), and the
    order rule of the report does not apply, because the person names the
    source."""

    def __init__(self, found: RunContext, *, variables: Sequence[str],
                 documents: Any = None,
                 column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
                 profiles: Any = None, questionnaire_tools: Any = None,
                 card: CardBinding | None = None,
                 output_root: Path | str | None = None) -> None:
        self.ctx = found
        self.variables = tuple(dict.fromkeys(str(name) for name in variables))
        self.compared = tuple(name for name in self.variables if name in COMPARISONS)
        self.card = card if card is not None and card.variable in self.variables else None
        self.output_root = Path(output_root) if output_root is not None else found.folder
        # The variables whose reads of the report count (report_gate).
        self.tracked = (self.card.variable,) if self.card is not None else self.compared
        self.reports = report_documents(documents) if self.tracked else {}
        self._loader = column_loader
        self._profiles = profiles
        self._documents = questionnaire_tools
        store = found.store
        self.missing_inputs = tuple(name for name in SHARE_INPUTS
                                    if store is None or name not in store)
        self.lookup_offered = bool(found.lookups)
        self.search_offered = bool(found.lookups)
        self.shares_offered = bool(
            self.compared and column_loader is not None and profiles is not None
            and not self.missing_inputs and (found.lookups or self.reports))
        self.card_offered = bool(
            self.card is not None and store is not None and "weight" in store
            and (found.lookups or self.reports))
        self.report_offered = (self.shares_offered and bool(self.reports)
                               and self.card is None)
        # CHANGED (2026-11-04, benchmark weights): the weighted share tool
        # comes with lookup_benchmark, so an agent that can look up a
        # published figure can also compute the weighted figure of ours.
        # Owner, 2026-11-04: "Just do the one weighted share tool for the
        # agents."
        self.weighted_offered = self.lookup_offered
        self.state = {name: _Variable() for name in self.variables}
        self.saved: set[str] = set()

    # -- the tools ---------------------------------------------------------

    def schemas(self) -> list[dict[str, Any]]:
        tools = []
        if self.lookup_offered:
            tools.append(lookup_schema(self.variables))
        if self.search_offered:
            tools += [search_schema(SEARCH_ILOSTAT_TOOL), search_schema(SEARCH_WDI_TOOL)]
        if self.card_offered:
            coding = None
            if self.shares_offered and self.card.variable in self.compared:
                coding = shares_schema(self.compared, self._enumerated())[
                    "input_schema"]["properties"]
                coding = {key: value for key, value in coding.items()
                          if key != "variable"}
            tools.append(card_shares_schema(self.card.variable, coding=coding))
            tools.append(record_schema(self.card.variable, self.reports))
        elif self.shares_offered:
            tools.append(shares_schema(self.compared, self._enumerated()))
        if self.report_offered:
            tools.append(report_schema(self.compared, self.reports))
        # CHANGED (2026-11-04, benchmark weights): the weighted share tool
        # comes last, so the other tools keep their order.
        if self.weighted_offered:
            tools.append(weighted_schema())
        return tools

    def new_message(self) -> None:
        """Added (2026-10-27, the card agent): each message of the card talk
        gets the lookup and report budgets again."""
        for held in self.state.values():
            held.lookups, held.report_calls, held.budget_spent = 0, 0, False

    def offered(self) -> frozenset[str]:
        return frozenset(tool["name"] for tool in self.schemas())

    def handles(self, name: str) -> bool:
        return name in self.offered()

    def action_words(self, name: str, arguments: Mapping[str, Any]) -> str:
        """The tool call in plain words: an id or a variable name only."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        indicator = benchmarks.lookup_series(arguments.get("indicator"))
        variable = arguments.get("variable")
        # CHANGED (2026-11-04, benchmark weights): the weighted share tool
        # names any GLD variable of the run, not only one of this session.
        named = variable in self.variables or (
            name == WEIGHTED_TOOL and isinstance(variable, str)
            and variable.replace("_", "").isalnum() and len(variable) <= 64)
        return _ACTION.get(name, "checking a benchmark").format(
            indicator=indicator["id"] if indicator else "a value",
            variable=variable if named else "a coding")

    def dispatch(self, name: str, arguments: Any) -> tuple[str, tuple | None]:
        """(the reply, the progress key or None). A refusal has no key, so
        it is no progress."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        if name == LOOKUP_TOOL and self.lookup_offered:
            return self._lookup(arguments)
        if name in SEARCH_TOOLS and self.search_offered:
            return self._search(name, arguments)
        if name == SHARES_TOOL and self.card_offered and "coding" not in arguments:
            return self._card_shares(arguments)
        if name == SHARES_TOOL and self.shares_offered:
            return self._shares(arguments)
        if name == RECORD_TOOL and self.card_offered:
            return self._record(arguments)
        if name == REPORT_TOOL and self.report_offered:
            return self._report(arguments)
        if name == WEIGHTED_TOOL and self.weighted_offered:
            return self._weighted(arguments)
        return _refused("This session does not offer that tool."), None

    # -- weighted_shares (Added 2026-11-04, benchmark weights) ---------------

    def _weighted(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        """One call of weighted_shares: the weighted share of each value of
        one GLD variable of the run (weighted_share_table).

        The store is the draft store of the run (an approved column, else
        the draft), or the approved columns when the run bound no draft
        store. In a session of one card, the card's variable reads the
        result of the card (card_values). A new answer is progress once,
        also the answer that the weight is missing. A refusal is no
        progress."""
        variable = arguments.get("variable")
        if not isinstance(variable, str) or not variable.strip():
            return _refused("Name one GLD variable of this run."), None
        variable = variable.strip()
        spec = {key: arguments[key] for key in OURS_FIELDS
                if key != "codes" and key in arguments}
        store = self.ctx.drafts if self.ctx.drafts is not None else self.ctx.store
        if self.card is not None and variable == self.card.variable:
            values = self.card.values
        elif store is not None and variable in store \
                and store.column(variable) is not None:
            def values() -> Sequence[Any]:
                return store.column(variable)
        else:
            return _refused(NO_RESULT_SHARE.format(variable=variable[:64])), None
        record = weighted_share_table(store, values, variable, spec)
        if record["status"] == "refused":
            return _refused(record["reason"]), None
        # A new draft of the variable (a second look) gives a new answer.
        revision = getattr(store, "revision", None)
        held = revision(variable) if callable(revision) else None
        return _json(record), (WEIGHTED_TOOL, variable, _json(spec), str(held))

    # -- lookup_benchmark --------------------------------------------------

    def _lookup(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        variable = arguments.get("variable")
        if variable not in self.state:
            return _refused(NAME_VARIABLE.format(names=", ".join(self.variables))), None
        year = arguments.get("year")
        low, high = benchmarks.year_window(self.ctx.year)
        if year is not None and (isinstance(year, bool) or not isinstance(year, int)
                                 or not low <= year <= high):
            return _refused(BAD_YEAR.format(low=low, high=high)), None
        series = benchmarks.lookup_series(arguments.get("indicator"))
        if series is None:
            shown = str(arguments.get("indicator"))[:60]
            return _refused(UNKNOWN_ID.format(indicator=repr(shown))), None
        # CHANGED (2026-10-03, compare): the filters of an ILOSTAT series id.
        # A refused filter is no lookup.
        try:
            filters = benchmarks.check_filters(arguments.get("filters"))
        except benchmarks.BadFilter as error:
            return _refused(str(error)), None
        wide = series["source"] == "ILOSTAT" and series.get("series") is None
        if filters and not wide:
            return _refused("Only an ILOSTAT series id, such as "
                            "POP_XWAP_SEX_AGE_EDU_NB_A, takes filters."), None
        shown_filters = benchmarks.filters_text(filters)
        held = self.state[variable]
        if held.lookups >= LOOKUP_BUDGET:
            held.budget_spent = True
            return _refused(BUDGET_USED.format(budget=LOOKUP_BUDGET, variable=variable)
                            if held.found else NO_BENCHMARK), None
        alternates = () if wide else ALTERNATES.get(series["id"], ())
        group = {(series["id"], shown_filters), *((item, "") for item in alternates)}
        if group & held.closed:
            return _refused(CLOSED.format(what=series["label"])), None
        refusal = self._order_refusal(variable, series["id"])
        if refusal is not None:
            return _refused(refusal), None
        asked = self.ctx.year if year is None else year
        tried: list[str] = []
        for candidate in (series["id"], *alternates):
            mine = filters if candidate == series["id"] else {}
            if held.lookups >= LOOKUP_BUDGET:
                # The budget stops the chain. The call made a lookup before
                # it, so the call counts as progress once.
                held.budget_spent = True
                return _refused(NO_BENCHMARK if not held.found else BUDGET_USED.format(
                    budget=LOOKUP_BUDGET, variable=variable)), \
                    (LOOKUP_TOOL, variable, series["id"], shown_filters, asked, "budget")
            held.lookups += 1
            try:
                answer, _fetched = benchmarks.lookup(
                    self.ctx.cache, country=self.ctx.country,
                    survey_year=self.ctx.year, indicator=candidate, year=year,
                    opener=self.ctx.opener, filters=mine or None)
            except benchmarks.UnknownIndicator as error:
                if candidate == series["id"]:
                    return _refused(UNKNOWN_ID.format(indicator=series["id"])
                                    + f" ({' '.join(str(error).split())[:120]})"), None
                tried.append(candidate)
                continue
            except Exception as error:  # noqa: BLE001 - a failed call
                return _refused(LOOKUP_FAILED.format(
                    indicator=candidate, error=type(error).__name__)), None
            used = answer.get("year")
            if answer.get("status") == "found" and isinstance(used, int) \
                    and abs(used - self.ctx.year) <= benchmarks.YEAR_WINDOW:
                # A value more than 5 years from the survey year is not used
                # (an asked year moves the window of the request).
                entry = self._entry(variable, answer, series["id"])
                held.found = [item for item in held.found
                              if (item["indicator"], item.get("filters") or {},
                                  item["year"])
                              != (entry["indicator"], entry.get("filters") or {},
                                  entry["year"])] + [entry]
                held.answers[(entry["indicator"],
                              benchmarks.filters_text(entry.get("filters")))] = entry
                reply = {"status": "found", **entry,
                         "lookups_left": LOOKUP_BUDGET - held.lookups}
                return _json(reply), (LOOKUP_TOOL, variable, candidate,
                                      benchmarks.filters_text(mine), asked)
            tried.append(candidate)
        held.closed |= group
        line = NONE_LINE.format(what=series["label"]
                                + (f" ({shown_filters})" if shown_filters else ""))
        held.none.append(line)
        return _json({"status": "none", "line": line, "tried": tried,
                      "lookups_left": LOOKUP_BUDGET - held.lookups}), \
            (LOOKUP_TOOL, variable, series["id"], shown_filters, asked, "none")

    def _order_refusal(self, variable: str, series_id: str) -> str | None:
        """The order of the comparison: the official report comes before the
        WDI education values (owner addition 5). A variable of COMPARISONS
        with a listed report and no report call yet gets REPORT_FIRST; one
        with a recorded report figure gets REPORT_GIVES.

        CHANGED (2026-10-03, compare): a session of one card has no order
        rule. Owner, 2026-10-03: "can you compare our estimates with the
        official report or ILOSTAT?"; the source that the person names comes
        first."""
        if self.card is not None:
            return None
        if variable not in self.compared or not series_id.startswith(EDUCATION_PREFIX):
            return None
        held = self.state[variable]
        if held.figures:
            return REPORT_GIVES.format(variable=variable)
        if self.report_offered and held.report_calls == 0:
            return REPORT_FIRST.format(reports=", ".join(sorted(self.reports.values())))
        return None

    def _entry(self, variable: str, answer: Mapping[str, Any],
               asked_id: str) -> dict[str, Any]:
        """One found value, with its year note and its threshold."""
        series_id = str(answer.get("indicator"))
        entry = {
            "indicator": series_id, "source": answer.get("source"),
            "label": answer.get("label"), "value": answer.get("value"),
            "year": answer.get("year"),
            "note": benchmarks.year_note(str(answer.get("source")), answer.get("year"),
                                         self.ctx.year),
        }
        # CHANGED (2026-10-03, compare): the parts of an answer of an ILOSTAT
        # series id with filters.
        for name in ("filters", "unit", "data_source", "other_sources", "breakdown",
                     "fixed", "rows", "more_rows"):
            if answer.get(name) not in (None, [], {}):
                entry[name] = answer[name]
        if series_id != asked_id:
            entry["instead_of"] = asked_id
        threshold = (COMPARISONS.get(variable) or {}).get("indicators", {}).get(series_id)
        if variable in self.compared:
            entry["comparable"] = threshold is not None
            if threshold is not None:
                entry["grouping"] = {"at_least": threshold["at_least"]}
                entry["age_min"] = threshold["age_min"]
                entry["words"] = threshold["words"]
        return entry

    # -- compute_shares ----------------------------------------------------

    def _enumerated(self) -> list[str]:
        """The categorical columns whose categories the privacy gate
        enumerated: the only columns that compute_shares reads."""
        categories = getattr(self._profiles, "_categories", {}) or {}
        return sorted(name for name in getattr(self._profiles, "names", ())
                      if isinstance(categories.get(name), Mapping)
                      and categories[name].get("status") == "enumerated")

    def _shares(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        variable = arguments.get("variable")
        if variable not in self.compared:
            return _refused(NAME_VARIABLE.format(names=", ".join(self.compared))), None
        coding = arguments.get("coding")
        universe = arguments.get("universe")
        grouping = arguments.get("grouping")
        if not isinstance(coding, Mapping) or not isinstance(universe, Mapping) \
                or not isinstance(grouping, Mapping):
            return _refused("Give the coding, the universe and the grouping."), None
        source = coding.get("source_id")
        if source not in self._enumerated():
            return _refused(f"{str(source)[:60]} is not a categorical column whose "
                            "codes the payload lists."), None
        allowed = set(COMPARISONS[variable]["codes"])
        rows = coding.get("mapping")
        mapping: dict[Any, int] = {}
        for row in rows if isinstance(rows, list) else []:
            target = row.get("target") if isinstance(row, Mapping) else None
            if isinstance(target, bool) or not isinstance(target, int) or target not in allowed:
                return _refused(f"Each target must be a code of {variable}: "
                                + ", ".join(str(code) for code in sorted(allowed)) + "."), None
            for code in row.get("source_codes") or []:
                key = _code(code)
                if key is None or mapping.get(key, target) != target:
                    return _refused("Each source code goes to one target."), None
                mapping[key] = target
        if not mapping:
            return _refused("The coding maps no source code."), None
        low = universe.get("age_min")
        high = universe.get("age_max")
        if isinstance(low, bool) or not isinstance(low, int) or not 0 <= low <= 120 \
                or (high is not None and (isinstance(high, bool) or not isinstance(high, int)
                                          or not low <= high <= 120)):
            return _refused("The age group needs age_min, and age_max at or above it."), None
        try:
            key = grouping_key(grouping)
        except (TypeError, ValueError):
            return _refused("The grouping is categories, at_least or codes."), None
        store = self.ctx.store
        weight = store.column("weight") if store is not None else None
        age = store.column("age") if store is not None else None
        try:
            column = (self._loader() or {}).get(source)
        except Exception:  # noqa: BLE001 - the data does not load
            column = None
        if weight is None or age is None or column is None \
                or not len(weight) == len(age) == len(column):
            return _refused("The approved weight, the approved age and the column "
                            "do not have the same rows."), None
        total = mapped_weight = 0.0
        mapped_rows = 0
        sums: dict[int, float] = {}
        for index, value in enumerate(column):
            years = _number(age[index])
            share = _number(weight[index])
            if years is None or share is None or share <= 0 or years < low \
                    or (high is not None and years > high):
                continue
            total += share
            target = mapping.get(_code(value))
            if target is None:
                continue
            mapped_rows += 1
            mapped_weight += share
            sums[target] = sums.get(target, 0.0) + share
        if mapped_rows < MIN_SHARE_ROWS or mapped_weight <= 0:
            return _refused(f"The age group holds fewer than {MIN_SHARE_ROWS} people "
                            "with a weight and a mapped code."), None

        def percent(part: float) -> float:
            return round(100.0 * part / mapped_weight, 1)

        record: dict[str, Any] = {
            "grouping": dict(grouping), "key": key,
            "universe": {"age_min": low, "age_max": high},
            "not_mapped_percent": round(100.0 * (total - mapped_weight) / total, 1),
            "coding": {"source_id": source,
                       "form": _coding_form(coding)},
        }
        if grouping.get("at_least") is not None:
            record["percent"] = percent(sum(part for code, part in sums.items()
                                            if code >= int(grouping["at_least"])))
        elif grouping.get("codes"):
            wanted = {int(code) for code in grouping["codes"]}
            record["percent"] = percent(sum(part for code, part in sums.items()
                                            if code in wanted))
        else:
            record["percents"] = {str(code): percent(sums.get(code, 0.0))
                                  for code in sorted(allowed)}
        self.state[variable].shares[key] = record
        reply = {"status": "computed", "variable": variable,
                 "universe": universe_words(record["universe"]),
                 "grouping": grouping_words(variable, grouping),
                 "weight": "the approved weight",
                 "not_mapped_percent": record["not_mapped_percent"]}
        for name in ("percent", "percents"):
            if name in record:
                reply[name] = record[name]
        return _json(reply), (SHARES_TOOL, _json({
            "variable": variable, "coding": list(_coding_form(coding)),
            "universe": record["universe"], "grouping": key}))

    # -- compare_with_report -----------------------------------------------

    def _report(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        variable = arguments.get("variable")
        if variable not in self.compared:
            return _refused(NAME_VARIABLE.format(names=", ".join(self.compared))), None
        document = str(arguments.get("document_id"))
        if document not in self.reports:
            return _refused("Name the document id of the official report."), None
        page = arguments.get("page")
        figure = _number(arguments.get("figure"))
        quote = str(arguments.get("quote") or "")
        grouping = arguments.get("grouping")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1 \
                or figure is None or not isinstance(grouping, Mapping):
            return _refused("Give the page, the figure and the grouping."), None
        name = self.reports[document]
        if len(document_text.fold_tight(quote)) < MIN_QUOTE_CHARS:
            return _refused(SHORT_QUOTE.format(chars=MIN_QUOTE_CHARS)), None
        try:
            text = self._documents.page_text(document, page)
        except Exception:  # noqa: BLE001 - a page that does not read
            text = None
        if not text or document_text.fold_tight(quote) not in document_text.fold_tight(text):
            return _refused(QUOTE_NOT_FOUND.format(page=page, report=name)), None
        shown = {f"{figure:g}", f"{figure:.1f}", f"{figure:.2f}"}
        shown |= {item.replace(".", ",") for item in shown}
        tight = document_text.fold_tight(quote)
        if not any(document_text.fold_tight(item) in tight for item in shown):
            return _refused(FIGURE_NOT_IN_QUOTE.format(figure=f"{figure:g}")), None
        try:
            key = grouping_key(grouping)
        except (TypeError, ValueError):
            return _refused("The grouping is categories, at_least or codes."), None
        entry = {"document": name, "page": page,
                 "table": " ".join(str(arguments.get("table") or "").split())[:200],
                 "age_group": " ".join(str(arguments.get("age_group") or "").split())[:60],
                 "published": figure, "grouping": dict(grouping), "key": key,
                 "quote_checked": True}
        held = self.state[variable]
        held.figures = [item for item in held.figures if item["key"] != key] + [entry]
        ours = held.shares.get(key, {}).get("percent")
        reply = {"status": "recorded", "variable": variable, "published": figure,
                 "ours": ours,
                 "gap": round(ours - figure, 1) if ours is not None else None}
        return _json(reply), (REPORT_TOOL, variable, document, page, key)

    # -- search_ilostat and search_wdi (Added 2026-10-03, compare) ---------

    def _search(self, name: str, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        """One search of a catalogue. The first search of a catalogue
        downloads it; a later one makes no web call. A search does not count
        against the lookups; a new search is progress once."""
        words = arguments.get("words")
        if not isinstance(words, str) or not 2 <= len(words.strip()) <= 120:
            return _refused(BAD_WORDS), None
        source, label = SEARCH_TOOLS[name]
        try:
            series, _fetched = benchmarks.load_catalogue(
                self.ctx.catalogues, source, opener=self.ctx.opener)
        except Exception as error:  # noqa: BLE001 - one plain refusal
            return _refused(CATALOGUE_FAILED.format(
                source=label, error=type(error).__name__)), None
        hits = benchmarks.search_catalogue(series, words)
        # CHANGED (2026-10-04, code compare): the stored series of the
        # session's variables that match the words come first, then the
        # catalogue. Owner, 2026-10-04: "so it shoudl shortlist the relevant
        # indicators already in our series rather than looking up the entire
        # series".
        first = shortlist.search_hits(self.variables, label, words)
        named = {item["id"] for item in first}
        hits = (first + [item for item in hits if item.get("id") not in named]
                )[:benchmarks.SEARCH_LIMIT]
        key = (name, " ".join(words.casefold().split()))
        shown = " ".join(words.split())[:120]
        if not hits:
            return _json({"status": "none",
                          "line": SEARCH_NONE.format(source=label, words=shown)}), key
        return _json({"status": "found", "source": label, "series": hits,
                      "how": SEARCH_HOW[label]}), key

    # -- the share of the card's result (Added 2026-10-03, compare) --------

    def _ours(self, spec: Any) -> tuple[dict[str, Any] | None, str | None]:
        """(the share of the card's result, None) or (None, a refusal).

        CHANGED (2026-10-04, code compare): the rules moved to card_share,
        so the stored comparison of a card uses them too. They did not
        change."""
        return card_share(self.ctx.store, self.card.values, self.card.variable, spec)

    def _card_shares(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        """compute_shares on the result of the card."""
        if arguments.get("variable") != self.card.variable:
            return _refused(NAME_VARIABLE.format(names=self.card.variable)), None
        spec = {name: arguments.get(name) for name in
                ("codes", "among", "age_min", "age_max", "sex") if name in arguments}
        share, refusal = self._ours(spec)
        if refusal is not None:
            return _refused(refusal), None
        reply = {"status": "computed", "variable": self.card.variable,
                 "percent": share["percent"], "ours": share["words"],
                 "weight": "the approved weight"}
        return _json(reply), (SHARES_TOOL, "card", _json(share["spec"]))

    # -- record_comparison (Added 2026-10-03, compare) ---------------------

    def _published(self, arguments: Mapping[str, Any], source: str
                   ) -> tuple[dict[str, Any] | None, str | None]:
        """(the published part of a WDI or ILOSTAT row, None) or (None, a
        refusal). Code takes the value and its year from a lookup of this
        session."""
        series = benchmarks.lookup_series(arguments.get("indicator"))
        if series is None or series["source"] != source:
            return None, (f"Name the {source} indicator of a lookup that you made, "
                          "for example "
                          + ("SL.UEM.TOTL.ZS." if source == "WDI"
                             else "UNE_DEAP_SEX_AGE_RT_A."))
        try:
            filters = benchmarks.check_filters(arguments.get("filters"))
        except benchmarks.BadFilter as error:
            return None, str(error)
        shown = benchmarks.filters_text(filters)
        entry = self.state[self.card.variable].answers.get((series["id"], shown))
        if entry is None:
            return None, LOOK_UP_FIRST.format(indicator=series["id"],
                                              filters=f" ({shown})" if shown else "")
        pick, among = arguments.get("pick"), arguments.get("among")
        rows = entry.get("rows") or []
        if entry.get("value") is not None and len(rows) <= 1:
            if pick or among:
                return None, "This lookup gave one value. Leave pick and among out."
            published = float(entry["value"])
            picked = None
        else:
            breakdown = entry.get("breakdown") or []
            if len(breakdown) != 1:
                return None, ("This lookup gave rows of more than one breakdown ("
                              + ", ".join(breakdown) + "). Look it up again with a "
                              "filter, so that one breakdown is left.")
            dimension = breakdown[0]
            values = {str(row["codes"].get(dimension)): row.get("value") for row in rows
                      if isinstance(row, Mapping) and isinstance(row.get("codes"), Mapping)}
            if not isinstance(pick, list) or not pick:
                return None, ("This lookup gave one row for each code of " + dimension
                              + ". Name the codes of the published part in pick.")
            names = [str(item).strip().upper() for item in pick]
            whole = [str(item).strip().upper() for item in among] \
                if isinstance(among, list) and among else None
            unknown = [name for name in [*names, *(whole or [])] if name not in values]
            if unknown:
                return None, ("These codes are not rows of the lookup: "
                              + ", ".join(unknown[:5]) + ".")
            percent = entry.get("unit") == "%" or "_RT_" in series["id"] \
                or "_DT_" in series["id"]
            if percent:
                if whole is not None:
                    return None, "This series gives percents. Leave among out."
                if len(names) > 1 and "_DT_" not in series["id"]:
                    return None, ("Rates do not add up. Pick one code of this series, "
                                  "or look up a distribution or a series of counts.")
                published = round(sum(float(values[name]) for name in names), 1)
            else:
                if whole is None:
                    return None, ("This series gives counts. Name in among the codes "
                                  "of the whole, for example the code of the total.")
                bottom = sum(float(values[name]) for name in whole)
                if bottom <= 0:
                    return None, "The among rows add up to 0."
                published = round(100.0 * sum(float(values[name]) for name in names)
                                  / bottom, 1)
            picked = {"pick": names, "among": whole, "breakdown": dimension}
        given = arguments.get("published")
        if given is not None and (isinstance(given, bool) or not isinstance(given, (int, float))
                                  or abs(float(given) - published) > 0.05):
            return None, (f"The lookup gives {published:g}. Leave published out, or "
                          "give that value.")
        used = entry.get("year")
        asked = arguments.get("year")
        if asked is not None and asked != used:
            return None, (f"The lookup used the year {used}. Leave year out, or give "
                          "that year.")
        row = {"source": source, "indicator": series["id"], "filters": filters,
               "published": published, "year": used,
               "label": entry.get("label"), "data_source": entry.get("data_source")}
        if picked is not None:
            row.update(picked)
        return row, None

    def _report_row(self, arguments: Mapping[str, Any]) -> tuple[dict[str, Any] | None,
                                                                   str | None]:
        """(the published part of a report row, None) or (None, a refusal).
        The quote check of compare_with_report applies."""
        if not self.reports:
            return None, NO_REPORT + "."
        document = str(arguments.get("document_id"))
        if document not in self.reports:
            return None, "Name the document id of the official report."
        page = arguments.get("page")
        figure = arguments.get("published")
        figure = _number(figure) if not isinstance(figure, bool) else None
        quote = str(arguments.get("quote") or "")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1 or figure is None:
            return None, "Give the page and the published figure of the report."
        name = self.reports[document]
        if len(document_text.fold_tight(quote)) < MIN_QUOTE_CHARS:
            return None, SHORT_QUOTE.format(chars=MIN_QUOTE_CHARS)
        try:
            text = self._documents.page_text(document, page)
        except Exception:  # noqa: BLE001 - a page that does not read
            text = None
        tight = document_text.fold_tight(quote)
        if not text or tight not in document_text.fold_tight(text):
            return None, QUOTE_NOT_FOUND.format(page=page, report=name)
        shown = {f"{figure:g}", f"{figure:.1f}", f"{figure:.2f}"}
        shown |= {item.replace(".", ",") for item in shown}
        if not any(document_text.fold_tight(item) in tight for item in shown):
            return None, FIGURE_NOT_IN_QUOTE.format(figure=f"{figure:g}")
        year = arguments.get("year")
        if year is not None and (isinstance(year, bool) or not isinstance(year, int)
                                 or abs(year - self.ctx.year) > benchmarks.YEAR_WINDOW):
            return None, BAD_YEAR.format(low=self.ctx.year - benchmarks.YEAR_WINDOW,
                                         high=self.ctx.year + benchmarks.YEAR_WINDOW)
        return {"source": "report", "document": name, "page": page,
                "table": " ".join(str(arguments.get("table") or "").split())[:200],
                "age_group": " ".join(str(arguments.get("age_group") or "").split())[:60],
                "published": float(figure),
                "year": self.ctx.year if year is None else year,
                "quote_checked": True}, None

    def _record(self, arguments: Mapping[str, Any]) -> tuple[str, tuple | None]:
        """One row of the COMPARE block of the card. Code computes ours and
        the gap; the row goes into comparison.json of the card's attempt."""
        variable = self.card.variable
        if arguments.get("variable") != variable:
            return _refused(NAME_VARIABLE.format(names=variable)), None
        extra = sorted(set(arguments) - set(RECORD_FIELDS))
        if extra:
            # A typed ours (for example "ours_percent") is one of them.
            return _refused(TYPED_OURS if any("ours" in str(name) for name in extra)
                            else "record_comparison takes only these fields: "
                            + ", ".join(RECORD_FIELDS) + "."), None
        source = arguments.get("source")
        if source not in SOURCES:
            return _refused("source is report, WDI or ILOSTAT."), None
        if source == "WDI" and arguments.get("filters"):
            return _refused("A WDI indicator takes no filters."), None
        pairing = " ".join(str(arguments.get("pairing") or "").split())
        if not 3 <= len(pairing) <= 160:
            return _refused("Say in pairing, in 3 to 160 characters, what is compared "
                            "with what."), None
        share, refusal = self._ours(arguments.get("ours"))
        if refusal is not None:
            return _refused(refusal), None
        if source == "report":
            row, refusal = self._report_row(arguments)
        else:
            row, refusal = self._published(arguments, source)
        if refusal is not None:
            return _refused(refusal), None
        ours = share["percent"]
        gap = round(ours - row["published"], 1)
        row.update({"ours": ours, "gap": gap, "ours_spec": share["spec"],
                    "ours_words": share["words"], "pairing": pairing,
                    "year_flag": year_flag(row.get("year"), self.ctx.year)})
        row["key"] = _json({name: row.get(name) for name in (
            "source", "indicator", "filters", "pick", "among", "document", "page",
            "published", "ours_spec")})
        try:
            self._write_row(row)
        except Exception as error:  # noqa: BLE001 - the card shows no new row
            return _refused(f"The row could not be saved ({type(error).__name__})."), None
        flags = [item for item in (row["year_flag"],) if item]
        if abs(gap) > GAP_FLAG_POINTS:
            flags.append(f"a gap of {abs(gap):.1f} points")
        shown = {name: row.get(name) for name in (
            "source", "indicator", "filters", "pick", "among", "document", "page",
            "year", "published", "ours", "gap", "pairing", "ours_words")
            if row.get(name) not in (None, {}, [])}
        return _json({"status": "recorded", "row": shown, "flags": flags}), \
            (RECORD_TOOL, row["key"])

    def _write_row(self, row: Mapping[str, Any]) -> None:
        """Add one row to comparison.json of the card's attempt: a new file,
        or the record of the fill with the row added. A row with the same key
        is replaced."""
        import section_session  # noqa: PLC0415 - it imports this module

        root = Path(self.card.root)
        record = read_record(root)
        if record is None or record.get("variable") != self.card.variable:
            record = {"schema_version": "1.1", "variable": self.card.variable,
                      "country": self.ctx.country, "survey_year": self.ctx.year}
        rows = [item for item in record.get("rows") or []
                if isinstance(item, Mapping) and item.get("key") != row["key"]]
        # CHANGED (2026-10-04, code compare): a record with the stored
        # comparison keeps its version 1.2 (stored_compare.py).
        version = "1.2" if "stored" in record else "1.1"
        record = {**record, "schema_version": version, "rows": [*rows, dict(row)]}
        section_session._atomic_json(root / COMPARISON_FILE, record,
                                     root=self.output_root)

    # -- the reads of the report -------------------------------------------

    def report_gate(self, name: str, arguments: Mapping[str, Any]
                    ) -> tuple[str | None, Mapping[str, Any]]:
        """(a refusal or None, the arguments to use) of one document call.

        A search that names a report, a page read of a report and a file
        read of a report count as a call on the report for each variable of
        COMPARISONS in the session (a search with no document_ids searches
        every PDF, the reports included). After REPORT_BUDGET calls, a call
        on a report gets REPORT_SPENT, and a search with no document_ids
        searches the other PDFs only."""
        # CHANGED (2026-10-03, compare): a session of one card with a listed
        # report has the budget too.
        if not (self.report_offered or (self.card_offered and self.reports)) \
                or not isinstance(arguments, Mapping):
            return None, arguments
        ids = set(self.reports)
        searched: set[str]
        asked = None
        if name == "search_questionnaire":
            asked = arguments.get("document_ids")
            pool = tuple(getattr(self._documents, "tool_document_ids", ()) or ())
            searched = set(pool) if asked is None else {
                str(item) for item in asked} if isinstance(asked, list) else set()
        elif name in {"read_questionnaire_pages", "read_questionnaire_file"}:
            searched = {str(arguments.get("document_id"))}
        else:
            return None, arguments
        touched = searched & ids
        if not touched:
            return None, arguments
        # CHANGED (2026-10-03, compare): the variables of ``tracked``: the card's
        # variable in a session of one card, else those of COMPARISONS.
        states = [self.state[variable] for variable in self.tracked]
        if all(held.report_calls >= REPORT_BUDGET for held in states):
            if name == "search_questionnaire" and asked is None:
                rest = [item for item in pool if item not in ids]
                if rest:
                    return None, {**arguments, "document_ids": rest}
            report = ", ".join(sorted(self.reports[item] for item in touched))
            return _refused(REPORT_SPENT.format(report=report)), arguments
        for held in states:
            held.report_calls += 1
        return None, arguments

    # -- the record of the card ----------------------------------------------

    def record(self, variable: str, proposal: Mapping[str, Any] | None) -> dict[str, Any]:
        """The value-free comparison record of one variable of COMPARISONS."""
        held = self.state[variable]
        construction = proposal.get("construction") if isinstance(proposal, Mapping) else None
        proposed = (_coding_form(construction)
                    if isinstance(construction, Mapping)
                    and isinstance(construction.get("mapping"), list) else None)
        shares = []
        for key, item in held.shares.items():
            form = item["coding"]["form"]
            shares.append({
                "key": key, "grouping": item["grouping"], "universe": item["universe"],
                "not_mapped_percent": item["not_mapped_percent"],
                **{name: item[name] for name in ("percent", "percents") if name in item},
                "source_id": item["coding"]["source_id"],
                "coding_is_proposal": None if proposed is None else form == proposed,
            })
        if not self.reports:
            report_status = "none"
        elif held.figures:
            report_status = "found"
        elif held.report_calls >= REPORT_BUDGET:
            report_status = "not_found"
        else:
            report_status = "listed"
        return {
            "schema_version": "1.0", "variable": variable,
            "country": self.ctx.country, "survey_year": self.ctx.year,
            "inputs_missing": list(self.missing_inputs),
            "report": {"status": report_status,
                       "documents": sorted(self.reports.values()),
                       "calls": held.report_calls, "figures": held.figures},
            # CHANGED (2026-10-03, compare): the rows of a breakdown stay out.
            "lookups": {"allowed": self.lookup_offered,
                        "found": [{key: value for key, value in item.items()
                                   if key != "rows"} for item in held.found],
                        "none": held.none, "budget_spent": held.budget_spent},
            "shares": shares,
        }

    def save(self, variable: str, attempt_root: Path, output_root: Path,
             proposal: Mapping[str, Any] | None) -> None:
        """Write comparison.json of one accepted variable of COMPARISONS, once."""
        if variable not in self.compared or variable in self.saved:
            return
        import section_session  # noqa: PLC0415 - it imports this module

        section_session._atomic_json(Path(attempt_root) / COMPARISON_FILE,
                                     self.record(variable, proposal),
                                     root=Path(output_root))
        self.saved.add(variable)


def card_share(store: Any, values: Callable[[], Sequence[Any]], variable: str,
               spec: Any) -> tuple[dict[str, Any] | None, str | None]:
    """(the share of a card's result, None) or (None, a refusal).

    The share is the weighted percent of the rows with one of ``codes``
    among the rows with one of ``among`` (null: every code that is not
    blank), for an age group and a sex, with the approved weight. The group
    needs MIN_SHARE_ROWS people with a weight above 0. ``values`` gives the
    result column of the card, and ``store`` the approved columns.

    Added (2026-10-04, code compare): the body of SessionBenchmarks._ours,
    with no change, so the stored comparison of a card (stored_compare.py)
    and record_comparison compute ours in the same way.

    CHANGED (2026-10-25, benchmark counts): the body moved to _card_sums, with
    no change, so card_count sums the same rows in the same order."""
    sums, refusal = _card_sums(store, values, variable, spec)
    if sums is None:
        return None, refusal
    canonical = sums["spec"]
    return {"percent": round(100.0 * sums["part"] / sums["total"], 1), "spec": canonical,
            "words": ours_words(variable, canonical)}, None


def card_count(store: Any, values: Callable[[], Sequence[Any]], variable: str,
               spec: Any, *, blank_where: tuple[str, Any] | None = None
               ) -> tuple[dict[str, Any] | None, str | None]:
    """(the weighted count of a card's result, None) or (None, a refusal).

    Added (2026-10-25, benchmark counts). Owner, 2026-10-25: "So can we pull
    the counts instead of the percent". The inputs and the refusals are the
    ones of card_share. The count is the weighted number of people with one
    of ``codes`` (the approved weight), for the age group and the sex.

    The result: "people" (the count, rounded to whole people), "rows" (the
    people with a weight in ``codes``), "weighted" and "among" (the weighted
    counts of ``codes`` and of ``among``, not rounded), "exact" (the share of
    card_share before it is rounded), "blank" and "blank_rows" (the people of
    the age group and the sex with a blank result) and "spec". A row of
    fewer than MIN_SHARE_ROWS people is the caller's to hide: "rows" gives
    the number. 100 * weighted / among is the share of card_share, to the
    last digit, because both sum the same rows in the same order.

    CHANGED (2026-10-25, benchmark counts, fix round 3): ``blank_where`` is
    (the name of an approved column, a code). With it, "blank" and
    "blank_rows" count only the people with a blank result whose approved
    column has that code. The empstat card counts the employed (lstatus 1)
    only, because empstat is blank for every person who is not employed.
    When the store holds no such column, or the column does not have the
    rows of the result, "blank" and "blank_rows" are None. The other
    numbers do not change."""
    sums, refusal = _card_sums(store, values, variable, spec, blank_where=blank_where)
    if sums is None:
        return None, refusal
    exact = 100.0 * sums["part"] / sums["total"]
    blank = sums["blank"]
    return {"people": int(round(sums["part"])), "rows": sums["rows"],
            "weighted": sums["part"], "among": sums["total"], "exact": exact,
            "percent": round(exact, 1),
            "blank": None if blank is None else int(round(blank)),
            "blank_rows": sums["blank_rows"], "spec": sums["spec"]}, None


def card_tally(store: Any, values: Callable[[], Sequence[Any]], variable: str,
               spec: Mapping[str, Any] | None = None
               ) -> tuple[dict[str, Any] | None, str | None]:
    """(the weighted count of each code of a result, None) or (None, a
    refusal).

    Added (2026-11-04, benchmark weights) for the column "weighted" of the
    NUMBERS block and for the weighted share tool. Owner, 2026-11-04: "Yes
    please do the weights fix adn the spacing". The rows, the order and the
    refusals are the ones of card_share (_card_sums): a person counts with a
    weight above 0, in the universe of ``spec`` (among, the age group and
    the sex; None is every code, every age and both sexes). One pass gives
    "codes" ({code: [people, weighted count]}, by the form of _code),
    "among" (the weighted count of every code), "people" (the people with a
    code and a weight), "no_weight_rows" (the people with a code and a blank
    weight, or a weight of 0 or less), "blank" and "blank_rows" (the people
    with a blank result) and "spec". The counts are not rounded, and they
    stay in memory."""
    tally: dict[Any, list] = {}
    asked = {**(spec or {}), "codes": []}
    asked.setdefault("among", None)
    sums, refusal = _card_sums(store, values, variable, asked, tally=tally)
    if sums is None:
        return None, refusal
    return {"codes": tally, "among": sums["total"], "blank": sums["blank"],
            "blank_rows": sums["blank_rows"], "people": sums["people"],
            "no_weight_rows": sums["no_weight_rows"], "spec": sums["spec"]}, None


def _code_labels(variable: str) -> dict[Any, str] | None:
    """{code: label} of the GLD codes of one variable, from its contract, or
    None for a variable that is not a variable of codes (a number or a
    text). The weighted share tool gives no share of such a value, so no
    value of one person reaches a model."""
    import checker_layer  # noqa: PLC0415

    record = checker_layer.contract(variable) or {}
    knowledge = record.get("x-gld") if isinstance(record, Mapping) else None
    knowledge = knowledge if isinstance(knowledge, Mapping) else {}
    found: dict[Any, str] = {}
    for item in knowledge.get("value_labels") or []:
        if isinstance(item, Mapping) and "value" in item:
            found[_code(item["value"])] = str(item.get("label") or "").strip()
    if not found and knowledge.get("data_type") not in {
            "categorical_unordered", "categorical_ordered", "binary"}:
        return None
    return found


# The label of the share of every text outside the GLD codes, which the
# weighted share tool never lists one by one.
OTHER_TEXT = "a text outside the GLD codes"
NOT_CODES = "{variable} is not a variable of codes, so code gives no share of its values."
# Added (2026-11-04, benchmark weights, check round 1): the refusal of a text
# in codes or among that is not a GLD code of the variable.
NOT_A_CODE = ("A text that is not a GLD code of {variable} gets no share. Name only the "
              "GLD codes in codes and among.")


def code_share_refusal(variable: str, spec: Mapping[str, Any] | None = None) -> str | None:
    """None when code can give a weighted share of ``variable`` for
    ``spec``, else the plain reason (Added 2026-11-04, benchmark weights,
    check round 1).

    It is the one rule of weighted_shares and of the figure of "recreated"
    of a second look. A variable that is not a variable of codes (a number,
    a free text, hhid or pid) gets NOT_CODES. A text in codes or among that
    is not a GLD code of the variable gets NOT_A_CODE. Without this rule, a
    share of one typed text or of one person id told a model whether that
    value was in the data. Owner, 2026-11-04: "Yes please do the weights
    fix adn the spacing"."""
    labels = _code_labels(variable)
    if labels is None:
        return NOT_CODES.format(variable=variable)
    for key in ("codes", "among"):
        named = (spec or {}).get(key)
        for value in named if isinstance(named, list) else []:
            code = _code(value)
            if isinstance(code, str) and code not in labels:
                return NOT_A_CODE.format(variable=variable)
    return None


def weight_words(store: Any) -> str:
    """"the approved weight" or "the draft weight": the weight that the
    store gives (Added 2026-11-04, benchmark weights)."""
    source = getattr(store, "source", None)
    held = source("weight") if callable(source) else "approved"
    return "the draft weight" if held == "draft" else "the approved weight"


def weighted_share_table(store: Any, values: Callable[[], Sequence[Any]], variable: str,
                         spec: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The weighted share of each value of one result, for a universe, or
    the plain reason why code gives none.

    Added (2026-11-04, benchmark weights): the answer of weighted_shares and
    the figure of "recreated" of a second look. Owner, 2026-11-04: "Just do
    the one weighted share tool for the agents." The weighting is the one of
    card_share (card_tally): the column weight of ``store``, a person with a
    weight above 0, and at least MIN_SHARE_ROWS people. "status" is
    "computed" with "shares" (the code, its label and its percent), "weight"
    in words, "weight_column", "people" and "blank_weight_rows"; "no_weight"
    or "blank_weight" with "line" (no figure at all); or "refused" with
    "reason". A share of rows never takes the place of a weighted share.
    A variable that is not a variable of codes is refused, and every text
    outside the GLD codes makes one share, OTHER_TEXT, so no value of one
    person is in the answer.

    CHANGED (2026-11-04, benchmark weights, check round 1): the refusals
    come from code_share_refusal, the rule that "recreated" uses too. A
    text in among that is not a GLD code is refused as well."""
    refusal = code_share_refusal(variable, spec)
    if refusal is not None:
        return {"status": "refused", "variable": variable, "reason": refusal}
    labels = _code_labels(variable) or {}
    weight = store.column("weight") if store is not None and "weight" in store else None
    if weight is None:
        return {"status": "no_weight", "variable": variable, "line": NO_WEIGHT_SHARE}
    if weight_all_blank(weight):
        return {"status": "blank_weight", "variable": variable, "weight_column": "weight",
                "line": WEIGHT_BLANK}
    tally, refusal = card_tally(store, values, variable, spec)
    if tally is None:
        return {"status": "refused", "variable": variable, "reason": refusal}
    order = list(labels)
    parts: dict[Any, float] = {}
    for code, (_people, part) in tally["codes"].items():
        key = OTHER_TEXT if isinstance(code, str) and code not in labels else code
        parts[key] = parts.get(key, 0.0) + part

    def place(code: Any) -> tuple[int, str]:
        return (order.index(code), "") if code in order else (len(order), str(code))

    shares = []
    for code in sorted(parts, key=place):
        percent = round(100.0 * parts[code] / tally["among"], 1)
        if code == OTHER_TEXT:
            shares.append({"code": None, "label": OTHER_TEXT, "percent": percent})
            continue
        item = {"code": code, "percent": percent}
        if labels.get(code):
            item["label"] = labels[code]
        shares.append(item)
    canonical = tally["spec"]
    whole = canonical.get("among")
    universe = ", ".join([
        f"every value of {variable} that is not blank" if whole is None
        else f"{variable} {_codes_text(whole)}", *_people_words(canonical)])
    return {"status": "computed", "variable": variable, "universe": universe,
            "weight": weight_words(store), "weight_column": "weight",
            "people": tally["people"], "blank_weight_rows": tally["no_weight_rows"],
            "shares": shares}


def weight_blank_rows(column: Sequence[Any] | None) -> int:
    """The rows of a weight column whose weight is blank, or 0 or less
    (Added 2026-11-04, benchmark weights). card_share leaves these rows
    out."""
    count = 0
    for value in column or []:
        share = _number(value)
        if share is None or share <= 0:
            count += 1
    return count


def weight_all_blank(column: Sequence[Any] | None) -> bool:
    """True when a weight column has rows and every weight is blank, or 0
    or less (Added 2026-11-04, benchmark weights). Code then gives no
    weighted figure, and the screens say WEIGHT_BLANK."""
    return bool(column) and weight_blank_rows(column) == len(column)


def weight_part_words(rows: int) -> str:
    """The flag of a weight that is blank in ``rows`` rows (Added
    2026-11-04, benchmark weights), for example "12 rows have a blank weight
    or a weight of 0 or less, so the weighted figures leave them out." """
    return WEIGHT_PART.format(rows=f"{rows:,} row has" if rows == 1 else f"{rows:,} rows have")


def _card_sums(store: Any, values: Callable[[], Sequence[Any]], variable: str,
               spec: Any, *, blank_where: tuple[str, Any] | None = None,
               tally: dict[Any, float] | None = None
               ) -> tuple[dict[str, Any] | None, str | None]:
    """The weighted sums of card_share and card_count, or (None, a refusal).

    Added (2026-10-25, benchmark counts): the body of card_share, with no
    change to its sums or its refusals. It also counts the people with a
    blank result: every one of them, or, with ``blank_where`` (card_count),
    only the people whose approved column has the code.

    CHANGED (2026-11-04, benchmark weights): a weight that is blank, or 0 or
    less, in every row gives the refusal WEIGHT_BLANK. Before, it gave "The
    group holds fewer than 30 people with a weight", and the screens did not
    name the weight. ``tally`` (card_tally) gets the people and the weighted
    count of each code in the same pass, and ``codes`` can then be empty.
    "no_weight_rows" counts the people of the universe with a code and a
    blank weight, or a weight of 0 or less; the sums leave them out, as
    before. The sums of a call with no tally do not change."""
    if not isinstance(spec, Mapping):
        typed = not isinstance(spec, bool) and _number(spec) is not None
        return None, TYPED_OURS if typed else (
            "Give ours: the codes, the among codes, the age group and the sex.")
    if set(spec) - set(OURS_FIELDS):
        return None, TYPED_OURS
    codes = spec.get("codes")
    among = spec.get("among")
    if not isinstance(codes, list) or (not codes and tally is None) or len(codes) > 30:
        return None, f"Give 1 to 30 codes of {variable} in codes."
    if among is not None and (not isinstance(among, list) or not among
                              or len(among) > 60):
        return None, "among is null (every code) or a list of 1 to 60 codes."
    wanted = {_code(code) for code in codes}
    whole = None if among is None else {_code(code) for code in among}
    if None in wanted or (whole is not None and None in whole):
        return None, "A code cannot be blank."
    if whole is not None and not wanted <= whole:
        return None, "Each code of codes must also be a code of among."
    low, high = spec.get("age_min"), spec.get("age_max")
    for bound in (low, high):
        if bound is not None and (isinstance(bound, bool) or not isinstance(bound, int)
                                  or not 0 <= bound <= 120):
            return None, "age_min and age_max are whole numbers from 0 to 120, or null."
    if low is not None and high is not None and high < low:
        return None, "age_max must be at or above age_min."
    sex = spec.get("sex") or "all"
    if sex not in {"all", "male", "female"}:
        return None, "sex is all, male or female."
    needed = ["weight"] + (["age"] if low is not None or high is not None else []) \
        + (["male"] if sex != "all" else [])
    missing = [name for name in needed if store is None or name not in store]
    if missing:
        return None, NEEDS_APPROVAL.format(
            names=" and ".join(missing), verb="has" if len(missing) == 1 else "have",
            them="it" if len(missing) == 1 else "them")
    try:
        column = list(values())
    except Exception as error:  # noqa: BLE001 - one plain refusal
        return None, CARD_RESULT_FAILED.format(error=_card_error(error))
    weight = store.column("weight")
    age = store.column("age") if "age" in needed else None
    male = store.column("male") if "male" in needed else None
    if any(item is not None and len(item) != len(column) for item in (weight, age, male)):
        return None, "The approved columns and the result of the card do not have the same rows."
    if weight_all_blank(weight):
        return None, WEIGHT_BLANK
    # The column of blank_where, or None when the store does not hold it with
    # the rows of the result: then the sums give no blank count.
    other = wanted_other = None
    if blank_where is not None:
        name, wanted_other = blank_where[0], _code(blank_where[1])
        other = store.column(name) if name in store else None
        if other is not None and len(other) != len(column):
            other = None
    part = total = blank = 0.0
    people = rows = blank_rows = no_weight = 0
    for index, value in enumerate(column):
        share = _number(weight[index])
        weighted = share is not None and share > 0
        # A row with no weight adds nothing to the sums. With a tally, the
        # row still counts in no_weight when it is in the universe.
        if not weighted and tally is None:
            continue
        if age is not None:
            years = _number(age[index])
            if years is None or (low is not None and years < low) \
                    or (high is not None and years > high):
                continue
        if male is not None and _code(male[index]) != (1 if sex == "male" else 0):
            continue
        code = _code(value)
        if not weighted:
            if code is not None and (whole is None or code in whole):
                no_weight += 1
            continue
        if code is None:
            if blank_where is None or (other is not None
                                       and _code(other[index]) == wanted_other):
                blank_rows += 1
                blank += share
            continue
        if whole is not None and code not in whole:
            continue
        people += 1
        total += share
        if tally is not None:
            held = tally.setdefault(code, [0, 0.0])
            held[0] += 1
            held[1] += share
        if code in wanted:
            part += share
            rows += 1
    if people < MIN_SHARE_ROWS or total <= 0:
        return None, (f"The group holds fewer than {MIN_SHARE_ROWS} people with a "
                      "weight, so code gives no share.")
    canonical = {"codes": sorted(wanted, key=str),
                 "among": None if whole is None else sorted(whole, key=str),
                 "age_min": low, "age_max": high, "sex": sex}
    known = blank_where is None or other is not None
    return {"part": part, "total": total, "rows": rows, "people": people,
            "no_weight_rows": no_weight,
            "blank": blank if known else None,
            "blank_rows": blank_rows if known else None, "spec": canonical}, None


def for_session(output_root: Path | str | None, *, variables: Sequence[str],
                documents: Any = None,
                column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
                profiles: Any = None,
                questionnaire_tools: Any = None,
                card: CardBinding | None = None) -> SessionBenchmarks | None:
    """The benchmark tools of a session whose output root is the
    Work/harmonization folder of a run that asked the benchmark questions,
    or None (a direct call, the tests).

    CHANGED (2026-10-03, compare): ``card`` binds a session of one card."""
    found = context(output_root)
    if found is None:
        return None
    return SessionBenchmarks(found, variables=variables, documents=documents,
                             column_loader=column_loader, profiles=profiles,
                             questionnaire_tools=questionnaire_tools, card=card,
                             output_root=output_root)


# ---------------------------------------------------------------------------
# the COMPARE block of the card
# ---------------------------------------------------------------------------

# The widths of the comparison table: the source, the year, the published
# percent, our percent and the gap.
_TABLE = (34, 6, 10, 8, 8)
# The widest line of a card block: proposal_review.LINE_LIMIT (99) less the
# label column (11) and the indent (4).
CARD_WIDTH = 84


def _row(source: str, year: Any, published: Any, ours: Any, gap: Any) -> list[str]:
    """The lines of one row of the comparison table. The last line holds
    the figures. CHANGED (2026-11-14): a long source goes whole on its own
    line, and the figures follow on the next line. Before, the row cut the
    source with "...". Owner, 2026-11-14: "No text cut please"."""
    def cell(value: Any) -> str:
        return "-" if value is None else (f"{value:.1f}" if isinstance(value, float)
                                          else str(value))
    long = len(source) > _TABLE[0] - 2
    figures = (f"{'' if long else source:<{_TABLE[0]}}{cell(year):>{_TABLE[1]}}"
               f"{cell(published):>{_TABLE[2]}}{cell(ours):>{_TABLE[3]}}"
               f"{cell(gap):>{_TABLE[4]}}")
    return [source, figures] if long else [figures]


def read_record(root: Path | str) -> dict[str, Any] | None:
    """The comparison.json of one attempt, or None."""
    path = Path(root) / COMPARISON_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def record_stamp(root: Path | str) -> str | None:
    """The sha256 of comparison.json of one attempt, or None when it is
    missing (Added 2026-10-03, compare). The card shows again when it
    changes."""
    try:
        return hashlib.sha256((Path(root) / COMPARISON_FILE).read_bytes()).hexdigest()
    except OSError:
        return None


def _filter_words(item: Mapping[str, Any]) -> str:
    """The filters and the picked codes of one row in words."""
    parts = [f"{name} {code}" for name, code in sorted((item.get("filters") or {}).items())]
    if item.get("pick"):
        parts.append("pick " + _codes_text(item["pick"]))
    if item.get("among"):
        parts.append("among " + _codes_text(item["among"]))
    if item.get("data_source"):
        parts.append(str(item["data_source"]))
    if item.get("source") == "report":
        parts += [str(item.get(name)) for name in ("document", "age_group") if item.get(name)]
    return ", ".join(parts)


def card_lines(screen: Any, root: Path | str, variable: str) -> list[str]:
    """The lines of the COMPARE block of one card, or [] when the attempt
    has no comparison.json. Percentages, years and names only. A long line
    folds at CARD_WIDTH columns.

    CHANGED (2026-10-03, compare): the rows of record_comparison. Each row
    is one line (the source, the year, the published value, ours and the
    gap), then the pairing, the filters and ours in words, then a flag for a
    year that is not the survey year ("2024, 1 year before the survey"). A
    gap of more than 10 points gets the flag of before. A record of rows
    only (no fill comparison) has none of the lines of the fill."""
    record = read_record(root)
    if record is None or record.get("variable") != variable:
        return []
    lines: list[str] = []
    # CHANGED (2026-10-04, code compare): the stored comparison of code comes
    # first. Owner, 2026-10-04: "its just code you can run".
    if isinstance(record.get("stored"), Mapping):
        import stored_compare  # noqa: PLC0415 - it imports this module

        lines += stored_compare.lines(screen, record["stored"])

    def add(text: str, *, flag: bool = False) -> None:
        indent = len(text) - len(text.lstrip(" "))
        mark = 2 if flag else 0
        pieces = textwrap.wrap(text.strip(), width=CARD_WIDTH - indent - mark,
                               break_on_hyphens=False) or [""]
        # CHANGED (2026-10-03, compare): a folded line starts 2 columns
        # further in, so the rest folds 2 columns shorter. Before, a folded
        # line of a long row could pass CARD_WIDTH by 2 columns. A line that
        # fitted before folds as before.
        if len(pieces) > 1:
            pieces = [pieces[0], *textwrap.wrap(
                " ".join(pieces[1:]), width=CARD_WIDTH - indent - mark - 2,
                break_on_hyphens=False)]
        for number, piece in enumerate(pieces):
            if number == 0:
                head = (screen.c("y", screen.marks["flag"]) + " ") if flag else ""
                lines.append(" " * indent + head + piece)
            else:
                lines.append(" " * (indent + 2 + mark) + piece)

    shares = {item.get("key"): item for item in record.get("shares") or []
              if isinstance(item, Mapping)}
    missing = record.get("inputs_missing") or []
    if missing:
        add("no comparison: " + " and ".join(str(name) for name in missing)
            + (" has" if len(missing) == 1 else " have") + " no approval in this run")
    report = record.get("report") if isinstance(record.get("report"), Mapping) else {}
    status = report.get("status")
    documents = ", ".join(str(name) for name in report.get("documents") or [])
    if status == "none":
        add(NO_REPORT)
    elif status == "not_found":
        add(REPORT_SPENT.format(report=documents).replace(
            "; continue without the comparison", "; no comparison with the report"),
            flag=True)
    elif status == "listed":
        add(f"official report {documents}: the agent recorded no figure")
    rows: list[tuple[str, bool]] = []
    flags: list[str] = []
    for figure in report.get("figures") or []:
        if not isinstance(figure, Mapping):
            continue
        ours = (shares.get(figure.get("key")) or {}).get("percent")
        published = figure.get("published")
        gap = round(ours - published, 1) if isinstance(ours, (int, float)) \
            and isinstance(published, (int, float)) else None
        rows += [(line, False) for line in _row(
            f"report p.{figure.get('page')} {figure.get('table')}",
            record.get("survey_year"), published, ours, gap)]
        rows.append((f"  {figure.get('document')}, {figure.get('age_group')}, "
                     f"{grouping_words(variable, figure.get('grouping') or {})}", False))
        if gap is not None and abs(gap) > GAP_FLAG_POINTS:
            flags.append(f"a gap of {abs(gap):.1f} points: ours {ours:.1f}%, "
                         f"report {published:.1f}% (page {figure.get('page')})")
    lookups = record.get("lookups") if isinstance(record.get("lookups"), Mapping) else {}
    for found in lookups.get("found") or []:
        if not isinstance(found, Mapping):
            continue
        name = f"{found.get('source')} {found.get('indicator')}"
        if not found.get("comparable"):
            *head, last = _row(name, found.get("year"), found.get("value"), None, None)
            rows += [*((line, False) for line in head), (last + "  not comparable", False)]
            continue
        key = grouping_key(found.get("grouping") or {})
        share = shares.get(key) or {}
        ours = share.get("percent")
        value = found.get("value")
        gap = round(ours - value, 1) if isinstance(ours, (int, float)) \
            and isinstance(value, (int, float)) else None
        rows += [(line, False) for line in _row(name, found.get("year"), value, ours, gap)]
        detail = [str(found.get("words")), f"aged {found.get('age_min')}+"]
        if found.get("note"):
            detail.append(str(found["note"]))
        if found.get("instead_of"):
            detail.append(f"in place of {found['instead_of']}")
        universe = share.get("universe")
        if isinstance(universe, Mapping) and universe.get("age_min") != found.get("age_min"):
            detail.append(f"ours {universe_words(universe)}")
        rows.append(("  " + ", ".join(detail), False))
        if gap is not None and abs(gap) > GAP_FLAG_POINTS:
            flags.append(f"a gap of {abs(gap):.1f} points: ours {ours:.1f}%, "
                         f"{found.get('source')} {value:.1f}% ({found.get('indicator')}, "
                         f"{found.get('year')})")
    # CHANGED (2026-10-03, compare): the rows of record_comparison.
    recorded = [item for item in record.get("rows") or [] if isinstance(item, Mapping)]
    for item in recorded:
        source = str(item.get("source"))
        name = (f"report p.{item.get('page')} {item.get('table') or ''}".strip()
                if source == "report" else f"{source} {item.get('indicator')}")
        # A long id goes to the next line, so the table cuts no id.
        lead = ""
        if source != "report" and len(name) > _TABLE[0] - 2:
            name, lead = source, f"{item.get('indicator')}: "
        ours, published, gap = item.get("ours"), item.get("published"), item.get("gap")
        rows += [(line, False) for line in _row(name, item.get("year"), published, ours, gap)]
        detail = lead + str(item.get("pairing") or "")
        said = _filter_words(item)
        if said:
            detail += f" ({said})"
        if item.get("ours_words"):
            detail += f"; ours {item['ours_words']}"
        rows.append(("  " + detail, False))
        if item.get("year_flag"):
            rows.append(("  " + str(item["year_flag"]), True))
        if isinstance(gap, (int, float)) and abs(gap) > GAP_FLAG_POINTS \
                and isinstance(ours, (int, float)) and isinstance(published, (int, float)):
            where = (f"page {item.get('page')}" if source == "report"
                     else f"{item.get('indicator')}, {item.get('year')}")
            flags.append(f"a gap of {abs(gap):.1f} points: ours {ours:.1f}%, "
                         f"{source} {published:.1f}% ({where})")
    if rows:
        add(_row("source", "year", "published", "ours", "gap")[0])
        for row, flagged in rows:
            add(row, flag=flagged)
    for line in lookups.get("none") or []:
        add(str(line))
    if lookups.get("budget_spent") and not lookups.get("found"):
        add(NO_BENCHMARK.replace("; continue without it", f" within {LOOKUP_BUDGET} lookups"))
    if "lookups" in record and not lookups.get("allowed") and status != "found":
        add("WDI and ILOSTAT: the lookups are off in this run")
    for text in flags:
        add(text, flag=True)
    sources = {item.get("source_id") for item in shares.values()}
    proposal = [item.get("coding_is_proposal") for item in shares.values()]
    if shares:
        if all(item is True for item in proposal):
            add("ours: the shares of the proposed coding, with the approved weight")
        else:
            add("ours: the shares of a coding that is not the proposal ("
                + ", ".join(sorted(str(name) for name in sources)) + ")", flag=True)
    if recorded:
        add(OURS_LINE)
    return lines


__all__ = [
    "ALTERNATES", "COMPARISONS", "COMPARISON_FILE", "LOOKUP_BUDGET",
    "REPORT_BUDGET", "RunContext", "SessionBenchmarks", "bind_store", "card_lines",
    "clear", "context", "for_session", "needs_fetch", "register", "report_documents",
    "start", "CardBinding", "COMPARE_TOOLS", "RECORD_TOOL",
    "card_values", "record_stamp", "card_share", "card_count",
    "card_tally", "weight_all_blank", "weight_blank_rows", "weight_part_words",
    "WEIGHT_BLANK", "WEIGHT_PART", "WEIGHTED_TOOL", "NO_WEIGHT_SHARE", "bind_drafts",
    "weighted_share_table", "weighted_schema", "weight_words",
]
