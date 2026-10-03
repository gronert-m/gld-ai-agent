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
  end of input and a failed fetch print one line, and the run goes on. Then
  it asks the look-up question once (LOOKUP_QUESTION). The answers live in
  this process only (``RunContext``), so every run asks again.
* ``SessionBenchmarks`` gives a session its tools. ``lookup_benchmark``
  (when the person allowed the look-ups) gives one WDI or ILOSTAT value,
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
inside a URL to api.worldbank.org or rplumber.ilo.org, after a yes. No
survey data leaves. The tools send the model percentages, years and the
published values, never a respondent value. No model call happens here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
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

LOOKUP_TOOL = "lookup_benchmark"
SHARES_TOOL = "compute_shares"
REPORT_TOOL = "compare_with_report"
TOOL_NAMES = frozenset({LOOKUP_TOOL, SHARES_TOOL, REPORT_TOOL})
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
LOOKUP_QUESTION = ("The agents may look up WDI and ILOSTAT values for {country}. "
                   "Each lookup sends the country code, the year and the indicator "
                   "id to api.worldbank.org or rplumber.ilo.org, and no survey "
                   "data. Allow? (y/n)")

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

# The words of a lookup in the live line.
_ACTION = {LOOKUP_TOOL: "looking up {indicator}",
           SHARES_TOOL: "computing the shares of {variable}",
           REPORT_TOOL: "checking a figure of the official report"}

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


# ---------------------------------------------------------------------------
# the run context
# ---------------------------------------------------------------------------


@dataclass
class RunContext:
    """The benchmark answers of one run, in this process only.

    ``lookups`` is the answer to the look-up question. ``store`` is the
    store of the approved columns of the run (section_run.RunState), bound
    by bind_store."""

    survey: Path
    folder: Path
    country: str
    year: int
    lookups: bool
    opener: Any = None
    store: Any = None

    @property
    def cache(self) -> Path:
        return self.folder / benchmarks.CACHE_NAME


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


def bind_store(survey: Path | str, store: Any) -> None:
    """Give the run context of the survey its store of approved columns.
    Nothing happens when the run asked no benchmark question."""
    try:
        found = _RUNS.get(_key(_folder(survey)))
    except Exception:  # noqa: BLE001 - a folder outside the layout has none
        return
    if found is not None:
        found.store = store


# ---------------------------------------------------------------------------
# the start: the fetch and the look-up question
# ---------------------------------------------------------------------------


def _answer(screen: Any, prompt: str) -> str | None:
    """One answer without its end spaces, or None at the end of input."""
    answer = screen.ask(prompt)
    if answer is None:
        try:
            screen.end_prompt_line()
            screen.asking = False
        except Exception:  # noqa: BLE001 - a screen with no prompt line
            pass
        return None
    return answer.strip()


def _yes_no(screen: Any, question: str) -> bool:
    """One y/n answer. An empty line asks again; the end of input, or any
    answer other than y or yes, is no."""
    while True:
        answer = _answer(screen, question + " ")
        if answer is None:
            return False
        if answer:
            return answer.casefold() in {"y", "yes"}


def _counts_text(result: Mapping[str, Any], sep: str) -> str:
    counts = result.get("counts") or {}
    wdi = counts.get("wdi") or (0, 0)
    ilostat = counts.get("ilostat") or (0, 0)
    return sep.join((f"WDI {wdi[0]} of {wdi[1]}", f"ILOSTAT {ilostat[0]} of {ilostat[1]}"))


def fetch_line(screen: Any, result: Mapping[str, Any], year: int) -> None:
    """The one line of a fetch that ran."""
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
        return
    used = benchmarks.population_year(cache)
    note = benchmarks.year_note("WDI", used, year)
    screen.mark("flag" if failed else "done", FETCH_DONE.format(
        year=used, note=f" ({note})" if note else "", sep=sep,
        counts=counts), whole=bool(failed))


def needs_fetch(survey: Path | str) -> bool:
    """True when benchmarks.json is missing, does not read, or holds no
    population."""
    try:
        cache = benchmarks.read_cache(benchmarks.cache_path(survey))
    except ValueError:
        return True
    return not benchmarks.holds_population(cache)


def start(survey: Path | str, screen: Any, *, opener: Any = None) -> RunContext | None:
    """The benchmark questions before the first paid step of a run.

    The fetch question comes when benchmarks.json is missing or holds no
    population; a yes runs build_cache. A no, the end of input and a failed
    fetch print one line, and the run goes on. Then the look-up question
    comes once. The return value is the run context, or None when the
    folder does not give the country and the year (one line). ``opener`` is
    the web opener of the tests (None: the real one)."""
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
        elif answer.casefold() not in {"y", "yes"}:
            screen.dim(FETCH_NO)
        else:
            try:
                result = benchmarks.build_cache(survey, country=country, year=year,
                                                opener=opener, consented=True)
            except Exception:  # noqa: BLE001 - one line, and the run goes on
                result = {"status": "failed"}
            fetch_line(screen, result, year)
    screen.blank()
    allowed = _yes_no(screen, LOOKUP_QUESTION.format(country=country))
    return register(RunContext(survey=survey, folder=folder, country=country,
                               year=year, lookups=allowed, opener=opener))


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


def lookup_schema(variables: Sequence[str]) -> dict[str, Any]:
    return {
        "name": LOOKUP_TOOL,
        "description": (
            "Look up one published value for the country of the survey: a WDI "
            "indicator (an id such as SP.POP.TOTL or SL.UEM.TOTL.ZS) or an "
            "ILOSTAT series (ILOSTAT:<row>, such as ILOSTAT:unemployment_rate). "
            "The value is of the year (the survey year when left out), or of "
            f"the nearest year with a value at most {benchmarks.YEAR_WINDOW} "
            "years away, or of another series that measures the same thing. "
            "The answer names the source, the year and the gap. Name the "
            f"variable that the value checks; each variable has {LOOKUP_BUDGET} "
            "lookups. The lookup sends the country code, the year and the id, "
            "and no survey data."),
        "input_schema": {
            "type": "object",
            "properties": {
                "variable": {"type": "string", "enum": list(variables)},
                "indicator": {"type": "string", "minLength": 3, "maxLength": 60},
                "year": {"type": ["integer", "null"]},
            },
            "required": ["variable", "indicator"],
            "additionalProperties": False,
        },
    }


def shares_schema(variables: Sequence[str], columns: Sequence[str]) -> dict[str, Any]:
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
                        "source_id": {"type": "string", "enum": list(columns)},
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


class SessionBenchmarks:
    """The benchmark tools of one session (the fill, the lstatus session or
    the [s] conversation).

    ``lookup_benchmark`` is offered when the person allowed the look-ups.
    ``compute_shares`` is offered for a variable of COMPARISONS when the run
    holds the approved weight and age and a comparison can exist (a listed
    report, or the look-ups). ``compare_with_report`` is offered with it when
    the document list holds an official report."""

    def __init__(self, found: RunContext, *, variables: Sequence[str],
                 documents: Any = None,
                 column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
                 profiles: Any = None, questionnaire_tools: Any = None) -> None:
        self.ctx = found
        self.variables = tuple(dict.fromkeys(str(name) for name in variables))
        self.compared = tuple(name for name in self.variables if name in COMPARISONS)
        self.reports = report_documents(documents) if self.compared else {}
        self._loader = column_loader
        self._profiles = profiles
        self._documents = questionnaire_tools
        store = found.store
        self.missing_inputs = tuple(name for name in SHARE_INPUTS
                                    if store is None or name not in store)
        self.lookup_offered = bool(found.lookups)
        self.shares_offered = bool(
            self.compared and column_loader is not None and profiles is not None
            and not self.missing_inputs and (found.lookups or self.reports))
        self.report_offered = self.shares_offered and bool(self.reports)
        self.state = {name: _Variable() for name in self.variables}
        self.saved: set[str] = set()

    # -- the tools ---------------------------------------------------------

    def schemas(self) -> list[dict[str, Any]]:
        tools = []
        if self.lookup_offered:
            tools.append(lookup_schema(self.variables))
        if self.shares_offered:
            tools.append(shares_schema(self.compared, self._enumerated()))
        if self.report_offered:
            tools.append(report_schema(self.compared, self.reports))
        return tools

    def offered(self) -> frozenset[str]:
        return frozenset(tool["name"] for tool in self.schemas())

    def handles(self, name: str) -> bool:
        return name in self.offered()

    def action_words(self, name: str, arguments: Mapping[str, Any]) -> str:
        """The tool call in plain words: an id or a variable name only."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        indicator = benchmarks.lookup_series(arguments.get("indicator"))
        variable = arguments.get("variable")
        return _ACTION.get(name, "checking a benchmark").format(
            indicator=indicator["id"] if indicator else "a value",
            variable=variable if variable in self.variables else "a coding")

    def dispatch(self, name: str, arguments: Any) -> tuple[str, tuple | None]:
        """(the reply, the progress key or None). A refusal has no key, so
        it is no progress."""
        arguments = arguments if isinstance(arguments, Mapping) else {}
        if name == LOOKUP_TOOL and self.lookup_offered:
            return self._lookup(arguments)
        if name == SHARES_TOOL and self.shares_offered:
            return self._shares(arguments)
        if name == REPORT_TOOL and self.report_offered:
            return self._report(arguments)
        return _refused("This session does not offer that tool."), None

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
        held = self.state[variable]
        if held.lookups >= LOOKUP_BUDGET:
            held.budget_spent = True
            return _refused(BUDGET_USED.format(budget=LOOKUP_BUDGET, variable=variable)
                            if held.found else NO_BENCHMARK), None
        group = {series["id"], *ALTERNATES.get(series["id"], ())}
        if group & held.closed:
            return _refused(CLOSED.format(what=series["label"])), None
        refusal = self._order_refusal(variable, series["id"])
        if refusal is not None:
            return _refused(refusal), None
        asked = self.ctx.year if year is None else year
        tried: list[str] = []
        for candidate in (series["id"], *ALTERNATES.get(series["id"], ())):
            if held.lookups >= LOOKUP_BUDGET:
                # The budget stops the chain. The call made a lookup before
                # it, so the call counts as progress once.
                held.budget_spent = True
                return _refused(NO_BENCHMARK if not held.found else BUDGET_USED.format(
                    budget=LOOKUP_BUDGET, variable=variable)), \
                    (LOOKUP_TOOL, variable, series["id"], asked, "budget")
            held.lookups += 1
            try:
                answer, _fetched = benchmarks.lookup(
                    self.ctx.cache, country=self.ctx.country,
                    survey_year=self.ctx.year, indicator=candidate, year=year,
                    opener=self.ctx.opener)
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
                              if (item["indicator"], item["year"])
                              != (entry["indicator"], entry["year"])] + [entry]
                reply = {"status": "found", **entry,
                         "lookups_left": LOOKUP_BUDGET - held.lookups}
                return _json(reply), (LOOKUP_TOOL, variable, candidate, asked)
            tried.append(candidate)
        held.closed |= group
        line = NONE_LINE.format(what=series["label"])
        held.none.append(line)
        return _json({"status": "none", "line": line, "tried": tried,
                      "lookups_left": LOOKUP_BUDGET - held.lookups}), \
            (LOOKUP_TOOL, variable, series["id"], asked, "none")

    def _order_refusal(self, variable: str, series_id: str) -> str | None:
        """The order of the comparison: the official report comes before the
        WDI education values (owner addition 5). A variable of COMPARISONS
        with a listed report and no report call yet gets REPORT_FIRST; one
        with a recorded report figure gets REPORT_GIVES."""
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
        if not self.report_offered or not isinstance(arguments, Mapping):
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
        states = [self.state[variable] for variable in self.compared]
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
            "lookups": {"allowed": self.lookup_offered, "found": held.found,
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


def for_session(output_root: Path | str | None, *, variables: Sequence[str],
                documents: Any = None,
                column_loader: Callable[[], Mapping[str, Sequence[Any]]] | None = None,
                profiles: Any = None,
                questionnaire_tools: Any = None) -> SessionBenchmarks | None:
    """The benchmark tools of a session whose output root is the
    Work/harmonization folder of a run that asked the benchmark questions,
    or None (a direct call, the tests)."""
    found = context(output_root)
    if found is None:
        return None
    return SessionBenchmarks(found, variables=variables, documents=documents,
                             column_loader=column_loader, profiles=profiles,
                             questionnaire_tools=questionnaire_tools)


# ---------------------------------------------------------------------------
# the COMPARE block of the card
# ---------------------------------------------------------------------------

# The widths of the comparison table: the source, the year, the published
# percent, our percent and the gap.
_TABLE = (34, 6, 10, 8, 8)
# The widest line of a card block: proposal_review.LINE_LIMIT (99) less the
# label column (11) and the indent (4).
CARD_WIDTH = 84


def _row(source: str, year: Any, published: Any, ours: Any, gap: Any) -> str:
    def cell(value: Any) -> str:
        return "-" if value is None else (f"{value:.1f}" if isinstance(value, float)
                                          else str(value))
    text = source if len(source) <= _TABLE[0] - 2 else source[:_TABLE[0] - 5] + "..."
    return (f"{text:<{_TABLE[0]}}{cell(year):>{_TABLE[1]}}{cell(published):>{_TABLE[2]}}"
            f"{cell(ours):>{_TABLE[3]}}{cell(gap):>{_TABLE[4]}}")


def read_record(root: Path | str) -> dict[str, Any] | None:
    """The comparison.json of one attempt, or None."""
    path = Path(root) / COMPARISON_FILE
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def card_lines(screen: Any, root: Path | str, variable: str) -> list[str]:
    """The lines of the COMPARE block of one card, or [] when the attempt
    has no comparison.json. Percentages, years and names only. A long line
    folds at CARD_WIDTH columns."""
    record = read_record(root)
    if record is None or record.get("variable") != variable:
        return []
    lines: list[str] = []

    def add(text: str, *, flag: bool = False) -> None:
        indent = len(text) - len(text.lstrip(" "))
        mark = 2 if flag else 0
        pieces = textwrap.wrap(text.strip(), width=CARD_WIDTH - indent - mark,
                               break_on_hyphens=False) or [""]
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
    rows: list[str] = []
    flags: list[str] = []
    for figure in report.get("figures") or []:
        if not isinstance(figure, Mapping):
            continue
        ours = (shares.get(figure.get("key")) or {}).get("percent")
        published = figure.get("published")
        gap = round(ours - published, 1) if isinstance(ours, (int, float)) \
            and isinstance(published, (int, float)) else None
        rows.append(_row(f"report p.{figure.get('page')} {figure.get('table')}",
                         record.get("survey_year"), published, ours, gap))
        rows.append(f"  {figure.get('document')}, {figure.get('age_group')}, "
                    f"{grouping_words(variable, figure.get('grouping') or {})}")
        if gap is not None and abs(gap) > GAP_FLAG_POINTS:
            flags.append(f"a gap of {abs(gap):.1f} points: ours {ours:.1f}%, "
                         f"report {published:.1f}% (page {figure.get('page')})")
    lookups = record.get("lookups") if isinstance(record.get("lookups"), Mapping) else {}
    for found in lookups.get("found") or []:
        if not isinstance(found, Mapping):
            continue
        name = f"{found.get('source')} {found.get('indicator')}"
        if not found.get("comparable"):
            rows.append(_row(name, found.get("year"), found.get("value"), None, None)
                        + "  not comparable")
            continue
        key = grouping_key(found.get("grouping") or {})
        share = shares.get(key) or {}
        ours = share.get("percent")
        value = found.get("value")
        gap = round(ours - value, 1) if isinstance(ours, (int, float)) \
            and isinstance(value, (int, float)) else None
        rows.append(_row(name, found.get("year"), value, ours, gap))
        detail = [str(found.get("words")), f"aged {found.get('age_min')}+"]
        if found.get("note"):
            detail.append(str(found["note"]))
        if found.get("instead_of"):
            detail.append(f"in place of {found['instead_of']}")
        universe = share.get("universe")
        if isinstance(universe, Mapping) and universe.get("age_min") != found.get("age_min"):
            detail.append(f"ours {universe_words(universe)}")
        rows.append("  " + ", ".join(detail))
        if gap is not None and abs(gap) > GAP_FLAG_POINTS:
            flags.append(f"a gap of {abs(gap):.1f} points: ours {ours:.1f}%, "
                         f"{found.get('source')} {value:.1f}% ({found.get('indicator')}, "
                         f"{found.get('year')})")
    if rows:
        add(_row("source", "year", "published", "ours", "gap"))
        for row in rows:
            add(row)
    for line in lookups.get("none") or []:
        add(str(line))
    if lookups.get("budget_spent") and not lookups.get("found"):
        add(NO_BENCHMARK.replace("; continue without it", f" within {LOOKUP_BUDGET} lookups"))
    if not lookups.get("allowed") and status != "found":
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
    return lines


__all__ = [
    "ALTERNATES", "COMPARISONS", "COMPARISON_FILE", "LOOKUP_BUDGET", "LOOKUP_QUESTION",
    "REPORT_BUDGET", "RunContext", "SessionBenchmarks", "bind_store", "card_lines",
    "clear", "context", "for_session", "needs_fetch", "register", "report_documents",
    "start",
]
