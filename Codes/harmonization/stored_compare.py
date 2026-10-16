"""The stored comparison of a card: computed by code, with no model request.

Added (2026-10-04, code compare). Owner, 2026-10-04: "so it shoudl shortlist
the relevant indicators already in our series rather than looking up the
entire series... and its just code i dont understand why its using
reasoning? its just code you can run", then "yes, do that shortlist, include
occupation... but sometimes we will ask for variables outside the series, we
need to ask that first, say, the information requested ins not part of the
stored series, do you want to use tokens to read? it would be 30,000 tokens
(say that)... do a mock up". He approved the mockup with "yes".

The parts of this module:

* ``refresh`` runs before a card of a variable of the shortlist shows
  (section_run). Code computes ours for each measure of the variable
  (Codes/benchmarks/shortlist.py) with the approved weight, and the approved
  age for an age group (benchmark_tools.card_share), and pairs it with the
  stored series of benchmarks.json. The result goes into the part "stored"
  of comparison.json of the card's attempt. Nothing leaves the machine and
  no model request is made.
* ``lines`` gives the stored part of the COMPARE block: one table for each
  source and year, the source line, the year flag when the year is not the
  survey year, and one line for each series with no value.
* ``gate`` runs before a comparison request of [s] sends anything. When the
  stored comparison covers the message (``covers``), one line says so and
  nothing is sent. Otherwise the token question comes, and only a yes sends
  the request. CHANGED (2026-10-08, no word triggers): [s] no longer calls
  ``gate``, because ``covers`` reads the words of the message. [s] asks
  ``call_question`` at the first comparison tool that the agent calls in a
  message. ``gate`` stays for benchmark_compare.compare_card, a direct call
  that no [s] path reaches.
* ``last_input_tokens``, ``opening_tokens`` and the dry runner give the
  estimate of the token question: the input tokens of the conversation's
  last request in the request log, or the size of its opening when it has
  none. The dry runner builds the opening and sends nothing.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
import re
import sys
import textwrap
from typing import Any, Callable, Mapping, Sequence

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent / "readiness", HERE.parent / "benchmarks"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import benchmark_tools  # noqa: E402
import benchmarks  # noqa: E402
import shortlist  # noqa: E402
import theme  # noqa: E402 - Codes/readiness
# CHANGED (2026-10-15, reply style): every yes question takes the one
# yes rule of ui.is_yes (y, yes, yeah, sure, ok and the others). Owner,
# 2026-10-15: "make sure that yes, y, yeah, yup, etc. is recognized".
import ui  # noqa: E402 - Codes/readiness

STORED = "stored"
# The result of a card (proposal_review.RESULT_RECORD).
RESULT_FILE = "result.json"
HEADING = "stored series, computed by code (no tokens)"
NOT_HELD = "no stored series in benchmarks.json (no fetch since 2026-10-04)"
NO_VALUE = "{source} {id}: no value within {window} years of {year}"
FAILED = ("{source} {id}: the request failed; the next run asks the fetch "
          "question again")
NO_OURS = "no ours: {reason}"
OURS = "ours: the result of this card with the approved weight, {universe}"
# The words of [s] (the mockup).
COVERED = ("The stored comparison for {variable} is on the card above ({what}). "
           "No tokens are needed.")
NOT_STORED = "The information requested is not part of the stored series."
TOKENS = ("Looking it up uses the agent: about {each:,} tokens a request, "
          "{low} to {high} requests (about {low_total:,} to {high_total:,} tokens).")
TOKENS_UNKNOWN = ("Looking it up uses the agent: {low} to {high} requests. The size "
                  "of a request is not known.")
QUESTION = "Type yes to use tokens to look it up (Enter skips): "
SKIPPED = "No request was sent."
# CHANGED (2026-10-08, no word triggers): the first line of the token
# question at a comparison tool of [s], and the line after a no. Owner,
# 2026-10-08: "Agree let th emodel judge by meaning not word rules. please
# no word triggers...".
CALL_LEAD = "The agent wants to compare with published figures."
CALL_SKIPPED = "No comparison tool runs for this message."
# The requests of one comparison request: a search, a lookup and a row at
# the least, and the limit of the stalls at the most.
REQUESTS = (3, 6)
# The characters of one token in the estimate of an opening (JSON and
# English text give about 3 to 4).
CHARS_PER_TOKEN = 4
# The widest stored line: benchmark_tools.CARD_WIDTH, the block less its
# label column. A longer line folds, and its next lines start 2 columns in.
_WIDTH = benchmark_tools.CARD_WIDTH

# The words that a covered message may hold (an allow-list). A message is
# covered only when each of its words is a request word, a stored source, a
# stored id or year, a word of the variable, or a word of a stored measure
# (its label, the base of its table and the words of its source line). Any
# other word, for example informality, literacy, growth, official or women,
# gives the token question. CHANGED (2026-10-04, code compare, check round
# 1): a fixed list of refused words let a series that is not stored through
# ("Compare the informality rate with ILOSTAT."). Owner, 2026-10-04:
# "sometimes we will ask for variables outside the series, we need to ask
# that first".
_REQUEST_WORDS = (
    "a an the and or of for with to in on at from about against versus vs "
    "compare compares compared comparing comparison comparisons benchmark "
    "benchmarks benchmarked benchmarking our ours we us my me i you your it "
    "its this that these those they them is are was were be been do does did "
    "can could would will should please show give see look check tell what how "
    "which here there now again also just all both card variable estimate "
    "estimates number numbers figure figures value values result results data "
    "stored series source sources published gap gaps difference differences "
    "rate rates ratio share shares percent percentage proportion")
# The words of the variable itself: on the card of male a sex word is the
# variable, and on the card of urban urban and rural are.
_VARIABLE_WORDS = {
    "male": "male males female females sex gender women woman men man",
    "urban": "urban rural",
}
_WORD = re.compile(r"[^\W_]+")
_POSSESSIVE = re.compile(r"['’]s\b", re.IGNORECASE)
_SOURCES = {"WDI": re.compile(r"\b(?:wdi|world\s+bank)\b", re.IGNORECASE),
            "ILOSTAT": re.compile(r"\b(?:ilostat|ilo)\b", re.IGNORECASE)}
_IDS = re.compile(r"\b(?:[A-Z0-9]{2,12}(?:_[A-Z0-9]{1,12}){1,8}_A"
                  r"|[A-Z][A-Z0-9]{0,11}(?:\.[A-Z0-9]{1,12}){1,7})\b")


# ---------------------------------------------------------------------------
# the computation
# ---------------------------------------------------------------------------


def universe_words(variable: str) -> str:
    """"aged 15+" or "all ages": the age group of the measures."""
    ages = {spec.get("age_min") for _key, _label, spec in shortlist.measure_rows(variable)}
    low = ages.pop() if len(ages) == 1 else None
    return f"aged {low}+" if low is not None else "all ages"


def compute(found: Any, cache: Mapping[str, Any] | None, variable: str,
            values: Callable[[], Sequence[Any]]) -> dict[str, Any]:
    """The stored comparison of one card.

    ``found`` is the run context (benchmark_tools.RunContext: the survey
    year and the approved columns), ``cache`` the read benchmarks.json and
    ``values`` the result column of the card. Each measure gets ours from
    benchmark_tools.card_share. Each stored series with a value goes into the
    group of its source and its year; a series with no value gives one line.
    The record holds percentages, years, ids and words only."""
    year = int(found.year)
    record: dict[str, Any] = {"variable": variable, "survey_year": year}
    series = shortlist.stored(cache, variable)
    if series is None:
        record["held"] = False
        return record
    record["held"] = True
    measures = shortlist.measure_rows(variable)
    ours: dict[str, float] = {}
    note = None
    for name, _label, spec in measures:
        share, refusal = benchmark_tools.card_share(
            found.store, values, variable, {**spec, "sex": "all"})
        if share is not None:
            ours[name] = share["percent"]
        elif note is None:
            note = refusal
    groups: list[dict[str, Any]] = []
    missing: list[str] = []
    for item in series:
        if item["status"] != shortlist.FOUND:
            text = FAILED if item["status"] == shortlist.FAILED else NO_VALUE
            missing.append(text.format(source=item["source"], id=item["id"],
                                       window=benchmarks.YEAR_WINDOW, year=year))
            continue
        for name, label, _spec in measures:
            if name not in item["rows"]:
                continue
            cell = item["rows"][name]
            # Added (2026-10-08, empstat benchmark): a row with no value of a
            # series with skip_empty (a status that ILOSTAT does not publish
            # for the country) shows no row. Owner, 2026-10-08: "how about
            # self-employed, etc???".
            if cell is None and item.get("skip_empty"):
                continue
            used = cell["year"] if cell else item.get("year")
            group = next((entry for entry in groups
                          if (entry["source"], entry["year"]) == (item["source"], used)),
                         None)
            if group is None:
                group = {"source": item["source"], "year": used, "ids": [],
                         "words": [], "rows": [],
                         "year_flag": benchmark_tools.year_flag(used, year)}
                groups.append(group)
            if item["id"] not in group["ids"]:
                group["ids"].append(item["id"])
            if item.get("words") and item["words"] not in group["words"]:
                group["words"].append(item["words"])
            published = cell["value"] if cell else None
            mine = ours.get(name)
            gap = (round(mine - published, 1)
                   if mine is not None and published is not None else None)
            group["rows"].append({"key": name, "label": label, "ours": mine,
                                  "published": published, "gap": gap})
    record.update({"groups": groups, "missing": missing, "ours_note": note,
                   "universe": universe_words(variable)})
    return record


def refresh(survey: Path | str, payload: Any, root: Path | str, *, section: str,
            column_loader: Callable[[], Mapping[str, Any]] | None) -> bool:
    """Compute the stored comparison of one card and keep it in the part
    "stored" of comparison.json of its attempt. True when the file changed.

    Nothing happens for a variable outside the shortlist, for a card with no
    result (result.json, for example an unresolved card), or for a run that
    asked no benchmark question (no run context). The other parts of
    comparison.json stay as they are. The same stored comparison writes
    nothing."""
    root = Path(root)
    variable = root.parent.parent.name
    if variable not in shortlist.VARIABLES or not (root / RESULT_FILE).is_file():
        return False
    harmonization = root.parents[3]
    found = benchmark_tools.context(harmonization)
    if found is None:
        return False
    try:
        cache = benchmarks.read_cache(found.cache)
    except ValueError:
        cache = None
    values = benchmark_tools.card_values(survey, payload, root, section=section,
                                         column_loader=column_loader)
    stored = compute(found, cache, variable, values)
    record = benchmark_tools.read_record(root)
    if record is not None and record.get("variable") == variable:
        if record.get(STORED) == stored:
            return False
        record = {**record, "schema_version": "1.2", STORED: stored}
    else:
        record = {"schema_version": "1.2", "variable": variable,
                  "country": found.country, "survey_year": found.year, STORED: stored}
    import section_session  # noqa: PLC0415 - it imports benchmark_tools

    section_session._atomic_json(root / benchmark_tools.COMPARISON_FILE, record,
                                 root=harmonization)
    return True


# ---------------------------------------------------------------------------
# the lines of the card
# ---------------------------------------------------------------------------


def _cell(value: Any) -> str:
    return "-" if not isinstance(value, (int, float)) or isinstance(value, bool) \
        else f"{float(value):.1f}"


def lines(screen: Any, stored: Mapping[str, Any]) -> list[str]:
    """The stored part of the COMPARE block (the mockup).

    The first line says that code computed it with no tokens. Each group of
    one source and one year gives a header (the base, ours, the source and
    the year, the gap), one line for each measure, the source line, and a
    flag for a year that is not the survey year. A series with no value gives
    one line. The last line says what ours is, or why code gives none."""
    out = [HEADING]
    if not stored.get("held"):
        return out + [NOT_HELD]
    variable = str(stored.get("variable"))
    base = (shortlist.MEASURES.get(variable) or {}).get("base") or "share"
    flag = screen.c("y", screen.marks["flag"]) + " "
    groups = [group for group in stored.get("groups") or [] if isinstance(group, Mapping)]
    # One width of the first column for every table of the card, so the
    # columns line up.
    label = max([len(base), *(len(str(row.get("label"))) for group in groups
                               for row in group.get("rows") or []
                               if isinstance(row, Mapping))]) + 2
    for group in groups:
        rows = [row for row in group.get("rows") or [] if isinstance(row, Mapping)]
        bench = f"{group.get('source')} {group.get('year')}"
        width = max(len(bench), 7) + 3
        out.append(f"{base:<{label}}{'ours':>6}{bench:>{width}}{'gap':>7}")
        for row in rows:
            out.append(f"{str(row.get('label')):<{label}}{_cell(row.get('ours')):>6}"
                       f"{_cell(row.get('published')):>{width}}{_cell(row.get('gap')):>7}")
        said = ", ".join(str(item) for item in group.get("ids") or [])
        words = ", ".join(str(item) for item in group.get("words") or [])
        out.append(f"source  {group.get('source')} {said}" + (f", {words}" if words else ""))
        if group.get("year_flag"):
            out.append(flag + str(group["year_flag"]))
    for line in stored.get("missing") or []:
        out += _fold(str(line))
    if stored.get("ours_note"):
        pieces = _fold(NO_OURS.format(reason=str(stored["ours_note"]).rstrip(".")), 2)
        out += [flag + pieces[0], *pieces[1:]]
    elif stored.get("groups"):
        out += _fold(OURS.format(universe=stored.get("universe") or "all ages"))
    return out


def _fold(text: str, mark: int = 0) -> list[str]:
    """One line of the block, folded at _WIDTH columns (less ``mark``, the
    width of a flag). The next lines start 2 columns in."""
    pieces = textwrap.wrap(text, width=_WIDTH - mark, break_on_hyphens=False) or [""]
    if len(pieces) > 1:
        pieces = [pieces[0], *textwrap.wrap(" ".join(pieces[1:]), width=_WIDTH - mark - 2,
                                            break_on_hyphens=False)]
    return [pieces[0], *("  " + piece for piece in pieces[1:])]


# ---------------------------------------------------------------------------
# [s]: a covered request, or the token question
# ---------------------------------------------------------------------------


def _valued(stored: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    """The groups with at least one published value."""
    return [group for group in stored.get("groups") or []
            if isinstance(group, Mapping)
            and any(isinstance(row, Mapping) and isinstance(row.get("published"),
                                                            (int, float))
                    for row in group.get("rows") or [])]


def _words(text: Any) -> set[str]:
    """The words of a text, folded: lower case, and the s of a plural of
    more than 3 letters dropped ("rates" is "rate")."""
    found = set()
    for word in _WORD.findall(str(text or "").casefold()):
        if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        found.add(word)
    return found


_REQUEST = frozenset(_words(_REQUEST_WORDS))


def covers(stored: Mapping[str, Any] | None, message: Any) -> str | None:
    """The words in the brackets of COVERED ("ILOSTAT 2025, 10 groups"), or
    None when the stored comparison does not cover the message.

    The stored comparison covers a message when it holds a published value,
    every source that the message names (WDI or ILOSTAT) has one, every id
    and year that it names is stored, and each other word of the message is
    on the allow-list: a request word (_REQUEST_WORDS), the variable and its
    words (_VARIABLE_WORDS), or a word of a stored measure with a published
    value of the named sources (its label, the base of its table and the
    words of its source line). Any other word gives None, so the message
    gets the token question. CHANGED (2026-10-04, code compare, check round
    1): an allow-list; it was a list of refused words."""
    if not isinstance(stored, Mapping) or not stored.get("held"):
        return None
    groups = _valued(stored)
    if not groups:
        return None
    text = _POSSESSIVE.sub("", str(message or ""))
    variable = str(stored.get("variable"))
    named = {source for source, pattern in _SOURCES.items() if pattern.search(text)}
    sources = {str(group.get("source")) for group in groups}
    if named - sources:
        return None
    ids = {str(item) for group in groups for item in group.get("ids") or []}
    if any(found not in ids for found in _IDS.findall(text)):
        return None
    # A year is a word too: a stored year is on the allow-list, and another
    # year is not.
    years = {str(group.get("year")) for group in groups}
    picked =[group for group in groups if not named or group.get("source") in named]
    valued = [row for group in picked for row in group.get("rows") or []
              if isinstance(row, Mapping) and isinstance(row.get("published"),
                                                         (int, float))]
    allowed = set(_REQUEST) | _words(variable) | _words(_VARIABLE_WORDS.get(variable))
    allowed |= years | _words((shortlist.MEASURES.get(variable) or {}).get("base"))
    for row in valued:
        allowed |= _words(row.get("label"))
    for group in picked:
        allowed |= _words(" ".join(str(item) for item in group.get("words") or []))
    rest = _IDS.sub(" ", text)
    for pattern in _SOURCES.values():
        rest = pattern.sub(" ", rest)
    if _words(rest) - allowed:
        return None
    count = len(valued)
    unit = (shortlist.MEASURES.get(variable) or {}).get("unit") or "row"
    # One source with two years reads "ILOSTAT 2024 and 2023".
    years_of: dict[str, list[str]] = {}
    for group in picked:
        held = years_of.setdefault(str(group.get("source")), [])
        if str(group.get("year")) not in held:
            held.append(str(group.get("year")))
    said = [f"{source} {' and '.join(years)}" for source, years in years_of.items()]
    return ", ".join(said) + f", {count} {unit}{'' if count == 1 else 's'}"


def question(screen: Any, tokens: int | None, *, lead: str = NOT_STORED,
             skipped: str = SKIPPED) -> bool:
    """The token question. True only after a typed yes. Enter, any other
    answer and the end of input send nothing and say so.

    CHANGED (2026-10-08, no word triggers): ``lead`` is the first line and
    ``skipped`` the line after a no (call_question gives its own)."""
    screen.line(lead)
    if tokens is not None and tokens > 0:
        each = max(1000, int(round(tokens / 1000.0)) * 1000)
        text = TOKENS.format(each=each, low=REQUESTS[0], high=REQUESTS[1],
                             low_total=each * REQUESTS[0], high_total=each * REQUESTS[1])
    else:
        text = TOKENS_UNKNOWN.format(low=REQUESTS[0], high=REQUESTS[1])
    for piece in textwrap.wrap(text, width=78):
        screen.line(piece)
    # CHANGED (2026-10-15, reply style): the question color of theme.py.
    answer = screen.ask(QUESTION, color=theme.QUESTION_COLOR)
    if answer is None:
        screen.end_prompt_line()
        screen.dim(skipped)
        return False
    if ui.is_yes(answer):
        return True
    screen.dim(skipped)
    return False


def call_question(screen: Any, tokens: int | None) -> bool:
    """The token question at the first comparison tool of a message of [s]
    (Added 2026-10-08, no word triggers). It says that the agent wants to
    compare, names ``tokens`` a request and the 3 to 6 requests, and only a
    typed yes gives True. It reads no word of the message."""
    return question(screen, tokens, lead=CALL_LEAD, skipped=CALL_SKIPPED)


def gate(screen: Any, root: Path | str, variable: str, message: Any,
         estimate: Callable[[], int | None]) -> bool:
    """True when the comparison request may be sent.

    A message that the stored comparison of the card covers gets one line,
    and False: nothing is sent. Another message gets the token question,
    with ``estimate()`` tokens a request; only a yes gives True."""
    record = benchmark_tools.read_record(root)
    stored = (record.get(STORED) if isinstance(record, Mapping)
              and record.get("variable") == variable else None)
    what = covers(stored, message)
    if what is not None:
        screen.line(COVERED.format(variable=variable, what=what))
        return False
    return question(screen, estimate())


# ---------------------------------------------------------------------------
# the estimate of the token question
# ---------------------------------------------------------------------------


def last_input_tokens(path: Path | str, *, agent: str, attempt_id: str) -> int | None:
    """The input tokens of the last request of one conversation in the
    request log (the rows of its agent and its attempt id), or None when the
    log holds none. A row with no input tokens (a cut request) is passed
    over."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return None
    found = None
    for line in text.splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, Mapping) or row.get("agent") != agent \
                or row.get("attempt_id") != attempt_id:
            continue
        tokens = row.get("input_tokens")
        if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens > 0:
            found = tokens
    return found


def opening_tokens(system: str, tools: Sequence[Mapping[str, Any]], opening: str) -> int:
    """The size of an opening in tokens: the characters of the system text,
    the tools and the opening message, over CHARS_PER_TOKEN."""
    chars = (len(str(system)) + len(json.dumps(list(tools), sort_keys=True,
                                               separators=(",", ":")))
             + len(str(opening)))
    return int(math.ceil(chars / CHARS_PER_TOKEN))


class DryRunner:
    """A runner that sends nothing. A session built with it gives the size
    of its opening before the person says yes; it never sends a request."""

    def __init__(self, system: str, tools: Sequence[Mapping[str, Any]]) -> None:
        self.system = str(system)
        self.tools = list(tools)

    def configure_limits(self, **_options: Any) -> None:
        return None

    def usage(self) -> dict[str, int]:
        return {"requests": 0}

    def run_turn(self, *_args: Any, **_options: Any) -> Any:
        raise AssertionError("A dry runner sends no request.")


def dry_factory() -> Callable[..., DryRunner]:
    """The runner factory of a dry session (no sign-in, no request)."""
    def factory(_provider: str, system: str, tools: Sequence[Mapping[str, Any]],
                _dispatch: Any, *, observer: Any = None) -> DryRunner:  # noqa: ARG001
        return DryRunner(system, tools)
    return factory


def dry_tokens(session: Any) -> int:
    """The opening size of a session built with dry_factory."""
    runner = session.runner
    return opening_tokens(runner.system, runner.tools, session._initial_text)


__all__ = ["CALL_LEAD", "CALL_SKIPPED", "COVERED", "NOT_STORED", "QUESTION",
           "REQUESTS", "TOKENS", "call_question", "compute", "covers",
           "dry_factory", "dry_tokens", "gate", "last_input_tokens", "lines",
           "opening_tokens", "question", "refresh"]
