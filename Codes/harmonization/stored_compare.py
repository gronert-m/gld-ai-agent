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
* ``refresh_held`` computes the stored part again for a card that holds
  one, after a new decision on the weight or the age (Added 2026-11-19).
* ``lines`` gives the stored part of the COMPARE block: one table for each
  source and year, the source line, the year flag when the year is not the
  survey year, and one line for each series with no value.
* ``call_question`` is the token question that [s] asks at the first
  comparison tool that the agent calls in a message. CHANGED (2026-10-27,
  check audit): ``gate`` and ``covers`` are gone. They read the words of a
  message against word lists (a word rule) for
  benchmark_compare.compare_card, a direct call that no [s] path reached
  since 2026-10-08. That module and its prompt card-compare.md are gone too.
* ``last_input_tokens``, ``opening_tokens`` and the dry runner give the
  estimate of the token question: the input tokens of the conversation's
  last request in the request log, or the size of its opening when it has
  none. The dry runner builds the opening and sends nothing.

CHANGED (2026-10-25, benchmark counts): the count table of lstatus, educat7
and empstat. Owner, 2026-10-25: "So can we pull the counts instead of the
percent" (on the lstatus mockup: "Yes that looks good to me!"), "Even for
education, can we disaggregate the one from ILO, the typology for
education?" (on the education mockup: "Yes do it") and the scope "lstatus,
educat7, empstat". The mockups are in gld-designs/benchmark-counts/SPEC.md.
``compute`` puts the count table in the part "counts" of the stored record:
ours is the weighted count of the card's result (benchmark_tools.card_count),
next to the published ILOSTAT count (shortlist.count_table). The ILOSTAT
group of the card stays in "groups" with the keys of before, and its shares
now come from the counts; it carries "counts": True, so ``lines`` draws it
once, under the count table. ``lines`` draws the count table first, then the
WDI tables, which do not change. A cache from before the counts keeps the
present rule, and one line says that the next run asks the fetch question
again.

CHANGED (2026-10-28, second look): the year limit, the column "limit" and
the column "before". Owner, 2026-10-28: "Yes, good Lets try to do
everything" and "Ok so all defaults". The default of the design
(gld-designs/second-look/DESIGN-2.md): an ILOSTAT row within 5 years
counts, with the limit 0.3 points at the survey year plus 1.0 point for
each year of distance, and a count gap counts only at the survey year with
the same total. ``year_limit`` gives that limit. The limit flag of the
lstatus, empstat, educat7 and industrycat10 cards uses it, and the second look (draft_results.py)
uses the same function, so the card and the trigger have one rule. The
table of rates of these cards gets the column "limit", and the year line
names the limit. ``compute`` takes ``before``, the stored record of the
draft of the fill, and the count table then gets the column "before".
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
# CHANGED (2026-10-27, check audit): COVERED is gone with gate.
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
# The widest line of a count table: LINE_LIMIT (99) less the label column
# (11) and the indent of the styled screen (2). A table line does not fold.
TABLE_WIDTH = benchmark_tools.CARD_WIDTH + 2
# The lines of the count table (Added 2026-10-25, benchmark counts; the
# mockups of SPEC.md section 2).
SAME_TOTAL = ("same total: ours is within 0.1% of the ILO total, so the survey and "
              "the weights are the same.")
SAME_TAIL = " A gap in the table is a definition or coding difference."
DIFFERENT_TOTAL = ("different total: ours differs from the ILO total by {percent}% "
                   "({people} people), so the weights or the survey round differ. "
                   "Compare the shares, not the counts.")
EDUCAT7_NOTE = ("educat7 7 also holds an incomplete university. ILO counts that person "
                "by the last level completed, mostly ISCED 3 or 4. A gap in the last "
                "three rows can come from this.")
GROUP6 = ' ICSE-93 group 6 is "not classifiable by status".'
SMALL = "fewer than {limit} people: {rows}"
BLANK_ROW = ("{label}: the people {people} with a blank {variable}. This row is not "
             "in the total of ours.")
# CHANGED (2026-10-25, benchmark counts, fix round 3): the blank row of
# empstat holds the employed people (lstatus 1) only, because empstat is
# blank for every person who is not employed. The line says so.
BLANK_EMPLOYED = ("{label}: the employed people {people} (lstatus 1) with a blank "
                  "{variable}. This row is not in the total of ours.")
COUNTS_DUE = ("no count table: benchmarks.json is from before the counts. The next "
              "run asks the fetch question again.")
NO_COMMON = ("{source} {ids}: no year with every count within {window} years of "
             "{year}")
PUBLISHED = "published in thousands"
# The units of a count table, and the line of a table that does not show
# whole people (Added 2026-10-25, benchmark counts, fix round 2).
UNITS = {1: "people", 1_000: "thousands", 1_000_000: "millions"}
UNIT_LINE = ("the table shows the counts in {unit} of people, because the whole "
             "numbers do not fit the screen.")
# A count row flags above 1% of its ILOSTAT value, with a same total only. A
# share flags above 0.3 points. The total is the same within 0.1%.
COUNT_LIMIT = 1.0
SHARE_LIMIT = 0.3
TOTAL_LIMIT = 1000
# A gap must pass a limit by more than this to flag, so that a floating
# point gap equal to the limit (60.3 - 60.0) does not flag.
LIMIT_EPSILON = 1e-9
# CHANGED (2026-10-28, second look): the share limit grows by YEAR_STEP
# points for each year between the ILOSTAT row and the survey year. A count
# row flags only at the survey year. Owner, 2026-10-28: "Ok so all
# defaults" (the default of the design for the year: "0.3 points plus 1.0 point for each
# year of distance").
YEAR_STEP = 1.0
YEAR_LIMIT = ("The limit is {limit} points: {base} at the survey year and {step} for "
              "each year of distance.")
# The column "before" of a count table and its line (the draft of the fill).
BEFORE_HEAD = "before"
BEFORE_LINE = "before: the draft of the fill, with the draft weight and age"
# CHANGED (2026-11-04, benchmark weights): a draft with no weight gives no
# figure in the column "before", and its line is a flag. Before, the column
# held counts of rows next to the ILOSTAT counts, and the line said "with
# no weight". Owner, 2026-11-04: "Yes please do the weights fix adn the
# spacing".
BEFORE_NO_WEIGHT = "before: no figure, because the weight has no draft"
# CHANGED (2026-11-04, check round 1): a draft whose weight is blank, or 0 or
# less, in every row gets the one message of every screen, which names the
# column (benchmark_tools.WEIGHT_BLANK). It got BEFORE_NO_WEIGHT before.
BEFORE_BLANK = "before: no figure. " + benchmark_tools.WEIGHT_BLANK
# The lines of a column "before" with no figure. The card shows them as a
# flag.
BEFORE_FLAGS = (BEFORE_NO_WEIGHT, BEFORE_BLANK)
# The weight marks of a draft record with no weighted figure
# (draft_results.NO_WEIGHT and draft_results.BLANK_WEIGHT).
NO_WEIGHT_MARKS = ("none", "blank")
LIMIT_HEAD = "limit"
# Added (2026-11-04, benchmark weights): the states of the weighted counts of
# the NUMBERS block of a card (weighted_numbers).
NUMBERS_WEIGHTED = "weighted"
NUMBERS_NONE = "none"
NUMBERS_BLANK = "blank"
NUMBERS_REFUSED = "refused"

# CHANGED (2026-10-27, check audit): the word lists of covers are gone
# (_REQUEST_WORDS, _VARIABLE_WORDS and the patterns _WORD, _POSSESSIVE,
# _SOURCES and _IDS). They served the word rule of covers and gate, which
# no live path called since 2026-10-08. Owner, 2026-10-08: "please no
# word triggers".

# ---------------------------------------------------------------------------
# the computation
# ---------------------------------------------------------------------------


def universe_words(variable: str) -> str:
    """"aged 15+" or "all ages": the age group of the measures."""
    ages = {spec.get("age_min") for _key, _label, spec in shortlist.measure_rows(variable)}
    low = ages.pop() if len(ages) == 1 else None
    return f"aged {low}+" if low is not None else "all ages"


def year_distance(used: Any, survey_year: Any) -> int | None:
    """The years between an ILOSTAT row and the survey year, or None when
    either year is not a whole number (Added 2026-10-28, second look)."""
    if isinstance(used, bool) or isinstance(survey_year, bool):
        return None
    try:
        return abs(int(used) - int(survey_year))
    except (TypeError, ValueError):
        return None


def year_limit(used: Any, survey_year: Any) -> float | None:
    """The share limit of an ILOSTAT row: SHARE_LIMIT at the survey year
    plus YEAR_STEP for each year of distance, or None for a row more than
    benchmarks.YEAR_WINDOW years away or with an unknown year (Added
    2026-10-28, second look). The fetch stores no row outside the window,
    so such a row counts for nothing."""
    distance = year_distance(used, survey_year)
    if distance is None or distance > benchmarks.YEAR_WINDOW:
        return None
    return round(SHARE_LIMIT + YEAR_STEP * distance, 6)


def _limit_words(limit: float) -> str:
    return f"{limit:.1f}"


def compute(found: Any, cache: Mapping[str, Any] | None, variable: str,
            values: Callable[[], Sequence[Any]],
            before: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """The stored comparison of one card.

    ``found`` is the run context (benchmark_tools.RunContext: the survey
    year and the approved columns), ``cache`` the read benchmarks.json and
    ``values`` the result column of the card. Each measure gets ours from
    benchmark_tools.card_share. Each stored series with a value goes into the
    group of its source and its year; a series with no value gives one line.
    The record holds percentages, years, ids and words only.

    CHANGED (2026-10-25, benchmark counts): for lstatus, educat7 and empstat
    the record also holds "counts", the count table (_count_part): weighted
    counts of ours and the published ILOSTAT counts. The series of the table
    then give no group of their own; the table gives the ILOSTAT group. A
    cache from before the counts gives "counts_due" and the groups of
    before.

    CHANGED (2026-10-28, second look): ``before`` is the stored record of
    the draft of the fill (draft_results.py), of the same variable. Each row,
    the total and each share of the count table then also holds "before",
    and the record holds "before" with the words of its line. A count of
    fewer than MIN_SHARE_ROWS people stays None in the draft too."""
    year = int(found.year)
    record: dict[str, Any] = {"variable": variable, "survey_year": year}
    series = shortlist.stored(cache, variable)
    if series is None:
        record["held"] = False
        return record
    record["held"] = True
    # CHANGED (2026-10-25, benchmark counts): one read of the result column
    # for every measure and every count.
    column: list[list[Any]] = []
    read = values

    def values_once() -> Sequence[Any]:
        if not column:
            column.append(list(read()))
        return column[0]

    # CHANGED (2026-11-14, industry counts): the approved isic_version picks
    # the ISIC sections of the industrycat10 table.
    table = shortlist.count_table(cache, variable, year, benchmarks.YEAR_WINDOW,
                                  version=_isic_version(found))
    in_table = ({item["id"] for item in shortlist.table_series(variable)}
                if table is not None and table.get("held") else set())
    values = values_once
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
        if item["id"] in in_table:
            continue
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
    universe = universe_words(variable)
    if table is not None and not table.get("held"):
        record["counts_due"] = True
    elif table is not None and table["status"] == shortlist.FOUND:
        counts, group, refusal = _count_part(found, variable, values, table, year)
        groups.append(group)
        record["counts"] = counts
        universe = shortlist.COUNT_TABLES[variable]["universe"]
        note = note or refusal
    elif table is not None:
        for item in table["series"]:
            if item["status"] != shortlist.FOUND:
                text = FAILED if item["status"] == shortlist.FAILED else NO_VALUE
                missing.append(text.format(source=item["source"], id=item["id"],
                                           window=benchmarks.YEAR_WINDOW, year=year))
        if all(item["status"] == shortlist.FOUND for item in table["series"]):
            missing.append(NO_COMMON.format(
                source="ILOSTAT", ids=", ".join(item["id"] for item in table["series"]),
                window=benchmarks.YEAR_WINDOW, year=year))
        else:
            # CHANGED (2026-10-25, benchmark counts, fix round 3): a series
            # of the table has no value or failed. Each rate of lstatus
            # whose two counts are held still shows, in the ILOSTAT group of
            # its year (_rate_groups). A table with no common year keeps the
            # rule of before: no rate.
            groups += _rate_groups(found, variable, values, cache, year)
    record.update({"groups": groups, "missing": missing, "ours_note": note,
                   "universe": universe})
    # CHANGED (2026-11-04, benchmark weights): the state of the weight.
    # "no_weight" is True when the store has no weight, or a weight that is
    # blank in every row: then no figure of ours is weighted, and the code
    # approval of a reused card does not pass (reuse_cards). A weight that is
    # blank in part of the rows gives the count of those rows, and the card
    # shows a flag with it.
    weight = found.store.column("weight") \
        if found.store is not None and "weight" in found.store else None
    if weight is None or benchmark_tools.weight_all_blank(weight):
        record["no_weight"] = True
    elif benchmark_tools.weight_blank_rows(weight):
        record["weight_blank_rows"] = benchmark_tools.weight_blank_rows(weight)
    if before is not None:
        _add_before(record, before)
    return record


def _isic_version(found: Any) -> str | None:
    """The approved isic_version of the run, or None.

    Added (2026-11-14, industry counts). The first value that is not blank
    gives the version. A run with no isic_version column gives None."""
    store = getattr(found, "store", None)
    if store is None or "isic_version" not in store:
        return None
    for value in store.column("isic_version") or []:
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _add_before(record: dict[str, Any], before: Mapping[str, Any]) -> None:
    """Put the draft of the fill into the count table of ``record`` (Added
    2026-10-28, second look).

    The draft is the stored record of the same variable, computed with the
    draft weight and age. Its count table must have the same ILOSTAT year,
    because the column "before" compares the same rows. A draft with no
    count table, or of another year, adds nothing. The values are counts
    and shares only, and a small row stays None."""
    counts = record.get("counts")
    held = before.get("counts") if isinstance(before, Mapping) else None
    if not isinstance(counts, dict) or not isinstance(held, Mapping) \
            or before.get("variable") != record.get("variable") \
            or held.get("year") != counts.get("year"):
        return
    # CHANGED (2026-11-04, benchmark weights): a draft with no weight, or a
    # weight that is blank in every row, gives no figure in the column. A
    # record from before this change held counts of rows there.
    unweighted = before.get("weight") in NO_WEIGHT_MARKS

    def figure(item: Any) -> Any:
        return None if unweighted or not isinstance(item, Mapping) else item.get("ours")

    rows = {row.get("key"): row for row in held.get("rows") or []
            if isinstance(row, Mapping)}
    for row in counts["rows"]:
        row["before"] = figure(rows.get(row["key"]))
    counts["total"]["before"] = figure(held.get("total"))
    blank = held.get("blank") if isinstance(held.get("blank"), Mapping) else None
    if counts.get("blank") is not None:
        counts["blank"]["before"] = figure(blank)
    shares = {row.get("key"): row for row in held.get("shares") or []
              if isinstance(row, Mapping)}
    for share in counts["shares"]:
        share["before"] = figure(shares.get(share["key"]))
    counts["before"] = True
    record["before"] = (BEFORE_LINE if not unweighted else BEFORE_BLANK
                        if before.get("weight") == "blank" else BEFORE_NO_WEIGHT)


def _rate_groups(found: Any, variable: str, values: Callable[[], Sequence[Any]],
                 cache: Mapping[str, Any] | None, year: int) -> list[dict[str, Any]]:
    """The ILOSTAT groups of the rates whose two counts are held, for a
    card with no count table (Added 2026-10-25, benchmark counts, fix round
    3).

    The count table needs the four lstatus series. When one of them has no
    value or failed, each rate of shortlist.part_rates still gets its row:
    ours is the share of benchmark_tools.card_count, and the gap is the gap
    of the two shares before they are rounded, as in the table. The rates
    of one year make one group. The line of the missing series stays."""
    rates = shortlist.part_rates(cache, variable, year, benchmarks.YEAR_WINDOW)
    labels = {name: label for name, label, _spec in shortlist.measure_rows(variable)}
    specs = {name: spec for name, _label, spec in shortlist.measure_rows(variable)}
    groups: list[dict[str, Any]] = []
    for rate in rates:
        group = next((entry for entry in groups if entry["year"] == rate["year"]), None)
        if group is None:
            group = {"source": "ILOSTAT", "year": rate["year"], "ids": [], "words": [],
                     "rows": [], "year_flag": benchmark_tools.year_flag(rate["year"], year)}
            groups.append(group)
        for item in rate["ids"]:
            if item not in group["ids"]:
                group["ids"].append(item)
        result = benchmark_tools.card_count(found.store, values, variable,
                                            {**specs[rate["key"]], "sex": "all"})[0]
        exact = result["exact"] if result is not None else None
        group["rows"].append({"key": rate["key"], "label": labels[rate["key"]],
                              "ours": round(exact, 1) if exact is not None else None,
                              "published": round(rate["value"], 1),
                              "gap": _gap(exact, rate["value"])})
    order = [item["id"] for item in shortlist.table_series(variable)]
    for group in groups:
        group["ids"].sort(key=order.index)
    return groups


def _gap(mine: float | None, published: float | None) -> float | None:
    """The gap of two shares that are not rounded, to one decimal (no -0.0)."""
    if mine is None or published is None:
        return None
    return round(mine - published, 1) + 0.0


def _count_part(found: Any, variable: str, values: Callable[[], Sequence[Any]],
                table: Mapping[str, Any], year: int
                ) -> tuple[dict[str, Any], dict[str, Any], str | None]:
    """(the count table, the ILOSTAT group, the first refusal of ours) of one
    card (Added 2026-10-25, benchmark counts).

    Ours of each row is benchmark_tools.card_count of its codes, among every
    code, with the approved weight and the age of the table. The total is
    the count of every code of the rows. A row of fewer than MIN_SHARE_ROWS
    people keeps no count ("small"), so no respondent value leaves the
    machine. The people of the age group with a blank result get the row
    ``blank`` when there are any; it is not in the total. For empstat the
    row holds only the people with lstatus 1 (fix round 3). The shares are the
    measures of shortlist.MEASURES, from the same counts: ours is
    card_count, whose share is the share of card_share."""
    spec = shortlist.COUNT_TABLES[variable]
    base = {"among": None, "age_min": spec["age_min"], "sex": "all"}

    def count(codes: list[int], blank_where: tuple[str, Any] | None = None
              ) -> tuple[dict[str, Any] | None, str | None]:
        return benchmark_tools.card_count(found.store, values, variable,
                                          {**base, "codes": codes},
                                          blank_where=blank_where)

    every = sorted({code for row in spec["rows"] for code in row["codes"]})
    # CHANGED (2026-10-25, benchmark counts, fix round 3): the blank row of
    # empstat counts only the people with lstatus 1 in the approved lstatus
    # column (spec "blank_where"). With no approved lstatus, blank_rows is
    # None and the table has no blank row.
    total, refusal = count(every, spec.get("blank_where"))
    limit = benchmark_tools.MIN_SHARE_ROWS

    def kept(result: Mapping[str, Any] | None) -> tuple[int | None, bool]:
        if result is None:
            return None, False
        if result["rows"] < limit:
            return None, True
        return result["people"], False

    rows = []
    for row in spec["rows"]:
        mine, small = kept(count(row["codes"])[0] if total is not None else None)
        # CHANGED (2026-11-14, industry counts): the table gives the codes
        # that it shows when they depend on the ISIC version.
        rows.append({"key": row["key"], "label": row["label"],
                     "isced": (table.get("isced") or {}).get(row["key"], row.get("isced")),
                     "shown": row.get("shown"), "ours": mine, "small": small,
                     "ilo": table["rows"].get(row["key"])})
    extra = [{"key": row["key"], "label": row["label"],
              "isced": (table.get("isced") or {}).get(row["key"], row.get("isced")),
              "ilo": table["extra"][row["key"]]}
             for row in spec["extra"] if row["key"] in table["extra"]]
    blank = None
    if total is not None and total["blank_rows"]:
        small = total["blank_rows"] < limit
        blank = {"label": spec["blank"], "ours": None if small else total["blank"],
                 "small": small}
    specs = {name: measure for name, _label, measure in shortlist.measure_rows(variable)}
    shares = []
    for share in spec["shares"]:
        result = (benchmark_tools.card_count(found.store, values, variable,
                                             {**specs[share["key"]], "sex": "all"})[0]
                  if total is not None else None)
        shares.append({"key": share["key"], "label": share["label"],
                       "flag": share["flag"],
                       "ours": result["exact"] if result is not None else None,
                       "ilo": table["shares"].get(share["key"])})
    used = table["year"]
    # CHANGED (2026-10-28, second look): the survey year, so that the limit
    # flag and the column "limit" use the year limit (year_limit).
    counts = {
        "source": "ILOSTAT", "year": used, "survey_year": year,
        "year_flag": benchmark_tools.year_flag(used, year),
        "ids": list(table["ids"]), "words": table.get("words"),
        "data_source": table.get("data_source"),
        "head": spec["head"], "total_label": spec["total"],
        "code_heads": list(spec["code_heads"]) if spec["code_heads"] else None,
        "label_width": spec["label_width"], "gap_width": spec["gap_width"],
        "total": {"ours": total["people"] if total is not None else None,
                  "ilo": table["total"]},
        "rows": rows, "extra": extra, "blank": blank,
        "shares_head": spec["shares_head"], "shares": shares,
        "limit_flag": spec["limit_flag"], "same_tail": spec["same_tail"],
        "note": spec["note"], "group6": bool(table.get("group6")),
        "group6_row": spec["group6"][0] if spec["group6"] else None,
        "people": spec["people"]}
    labels = {name: label for name, label, _measure in shortlist.measure_rows(variable)}
    group = {"source": "ILOSTAT", "year": used, "ids": list(table["ids"]),
             "words": [table["words"]] if table.get("words") else [], "rows": [],
             "year_flag": counts["year_flag"], "counts": True}
    for share in shares:
        if share["ilo"] is None and spec["absent"] == "none":
            continue
        mine = round(share["ours"], 1) if share["ours"] is not None else None
        published = round(share["ilo"], 1) if share["ilo"] is not None else None
        group["rows"].append({"key": share["key"], "label": labels[share["key"]],
                              "ours": mine, "published": published,
                              "gap": _gap(share["ours"], share["ilo"])})
    return counts, group, refusal


def refresh(survey: Path | str, payload: Any, root: Path | str, *, section: str,
            column_loader: Callable[[], Mapping[str, Any]] | None,
            before: Mapping[str, Any] | None = None) -> bool:
    """Compute the stored comparison of one card and keep it in the part
    "stored" of comparison.json of its attempt. True when the file changed.

    Nothing happens for a variable outside the shortlist, for a card with no
    result (result.json, for example an unresolved card), or for a run that
    asked no benchmark question (no run context). The other parts of
    comparison.json stay as they are. The same stored comparison writes
    nothing.

    CHANGED (2026-10-28, second look): ``before`` is the stored record of
    the draft of the fill (draft_results.DraftStore.before), for the column
    "before". None keeps the card of before.

    CHANGED (2026-11-04, benchmark weights): every card with a result and
    code rows also gets the weighted counts of its NUMBERS block
    (weighted_numbers), in memory only (keep_numbers). The card shows them
    next to the shares of rows. A failure of that step leaves the card with
    the shares of rows and their line."""
    root = Path(root)
    variable = root.parent.parent.name
    if not (root / RESULT_FILE).is_file():
        return False
    harmonization = root.parents[3]
    found = benchmark_tools.context(harmonization)
    if found is None:
        return False
    values = benchmark_tools.card_values(survey, payload, root, section=section,
                                         column_loader=column_loader)
    _refresh_numbers(found, root, variable, values)
    if variable not in shortlist.VARIABLES:
        return False
    try:
        cache = benchmarks.read_cache(found.cache)
    except ValueError:
        cache = None
    stored = compute(found, cache, variable, values, before=before)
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


def refresh_held(survey: Path | str, payload: Any, root: Path | str, *, section: str,
                 column_loader: Callable[[], Mapping[str, Any]] | None,
                 before: Mapping[str, Any] | None = None) -> bool:
    """Compute the stored comparison of a card again, with the approved
    columns of now, when its comparison.json already holds one. True when
    the file changed.

    Added (2026-11-19, stored benchmarks after a new weight). Each card
    computes its stored comparison once, before it shows, with the weight
    and the age approved at that moment. A later decision on the weight or
    the age did not reach it. Owner, 2026-11-19: "Yes add that, it should
    be like recalculate". section_run.recalculate calls this for each later
    approved card. A card with no stored comparison stays as it is, and
    the same figures write nothing. Code computes the figures. No model
    request goes and nothing leaves the machine."""
    root = Path(root)
    record = benchmark_tools.read_record(root)
    stored = record.get(STORED) if isinstance(record, Mapping) else None
    if not isinstance(stored, Mapping) or stored.get("variable") != root.parent.parent.name:
        return False
    return refresh(survey, payload, root, section=section, column_loader=column_loader,
                   before=before)


# ---------------------------------------------------------------------------
# the weighted counts of the NUMBERS block
# ---------------------------------------------------------------------------

# Added (2026-11-04, benchmark weights): the weighted counts of the NUMBERS
# block of each card of this process, by the variable and the result
# revision of the card. They stay in memory, so no weighted count of a small
# group goes into a file. Owner, 2026-11-04: "Yes please do the weights fix
# adn the spacing". The audit of 2026-11-04 found that the NUMBERS block
# showed shares of rows, with no word about the weight, right above the
# weighted COMPARE block.
_NUMBERS: dict[tuple[str, str], dict[str, Any]] = {}


def weighted_numbers(found: Any, variable: str,
                     values: Callable[[], Sequence[Any]]) -> dict[str, Any]:
    """The weighted counts of the codes of one card, for the column
    "weighted" of its NUMBERS block (Added 2026-11-04, benchmark weights).

    The counts come from benchmark_tools.card_tally: the approved weight of
    the run context, the rows of card_share and the same refusals, with
    every code, every age and both sexes. The record holds "state":
    NUMBERS_WEIGHTED with "codes" ({code: [people, weighted count]}),
    "among" (the weighted count of every code) and "no_weight_rows" (the
    people with a code and a blank weight, or a weight of 0 or less);
    NUMBERS_NONE when the weight has no approval; NUMBERS_BLANK when the
    approved weight is blank in every row; or NUMBERS_REFUSED with the
    "reason" of card_tally. With no approved weight, code reads no
    result."""
    store = getattr(found, "store", None)
    if store is None or "weight" not in store:
        return {"state": NUMBERS_NONE}
    weight = store.column("weight")
    if weight is None:
        return {"state": NUMBERS_NONE}
    if benchmark_tools.weight_all_blank(weight):
        return {"state": NUMBERS_BLANK}
    tally, refusal = benchmark_tools.card_tally(store, values, variable)
    if tally is None:
        if refusal == benchmark_tools.WEIGHT_BLANK:
            return {"state": NUMBERS_BLANK}
        return {"state": NUMBERS_REFUSED, "reason": refusal}
    return {"state": NUMBERS_WEIGHTED, "codes": tally["codes"], "among": tally["among"],
            "no_weight_rows": tally["no_weight_rows"]}


def keep_numbers(variable: str, revision: Any, record: Mapping[str, Any]) -> None:
    """Keep the weighted counts of one card (weighted_numbers) for its
    NUMBERS block, in memory only (Added 2026-11-04, benchmark weights)."""
    if isinstance(revision, str) and revision:
        _NUMBERS[(str(variable), revision)] = dict(record)


def numbers_of(variable: Any, revision: Any) -> dict[str, Any] | None:
    """The weighted counts of the card of ``variable`` with this result
    revision, or None when code has not computed them in this process
    (Added 2026-11-04, benchmark weights)."""
    if not isinstance(revision, str):
        return None
    return _NUMBERS.get((str(variable), revision))


def clear_numbers() -> None:
    """Forget every kept count of the NUMBERS block (for the tests)."""
    _NUMBERS.clear()


def _code_rows(root: Path) -> tuple[str | None, bool]:
    """(the result revision of a card, True when its NUMBERS block has code
    rows). A card of numbers, weights or text has no code row."""
    try:
        result = json.loads((root / RESULT_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None, False
    if not isinstance(result, Mapping):
        return None, False
    summary = result.get("summary")
    rows = summary.get("distribution") if isinstance(summary, Mapping) else None
    coded = any(isinstance(item, Mapping) and item.get("code") is not None
                for item in rows or [])
    revision = result.get("result_revision")
    return (revision if isinstance(revision, str) else None), coded


def _refresh_numbers(found: Any, root: Path, variable: str,
                     values: Callable[[], Sequence[Any]]) -> None:
    """Compute and keep the weighted counts of the NUMBERS block of one card
    with code rows (Added 2026-11-04, benchmark weights). A failure keeps
    nothing, and the card then says that its shares count rows."""
    revision, coded = _code_rows(root)
    if revision is None or not coded:
        return
    try:
        record = weighted_numbers(found, variable, values)
    except Exception:  # noqa: BLE001 - the card shows the shares of rows
        _NUMBERS.pop((variable, revision), None)
        return
    keep_numbers(variable, revision, record)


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
    # CHANGED (2026-10-27, night merge): a flag line folds by the width of
    # the real mark. The plain mark "flag " has 5 columns, not 2, so the card
    # block wrapped the line again and left one word alone on a line.
    mark = len(screen.marks["flag"]) + 1
    # CHANGED (2026-10-25, benchmark counts): the count table comes first,
    # and the ILOSTAT group that it holds is not drawn again.
    counts = stored.get("counts")
    if isinstance(counts, Mapping):
        out += count_lines(flag, counts, variable)
    every = [group for group in stored.get("groups") or [] if isinstance(group, Mapping)]
    groups = [group for group in every if not group.get("counts")]
    if isinstance(counts, Mapping) and groups:
        out.append("")
    # One width of the first column for every table of the card, so the
    # columns line up. The group of the count table counts too, so a WDI
    # table keeps the width that it had before the counts.
    label = max([len(base), *(len(str(row.get("label"))) for group in every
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
    if stored.get("counts_due"):
        out += _fold(COUNTS_DUE)
    # CHANGED (2026-10-28, second look): the line of the column "before".
    # CHANGED (2026-11-04, benchmark weights): the line of a draft with no
    # weight is a flag, because the column then holds no figure.
    if stored.get("before") and isinstance(counts, Mapping) and counts.get("before"):
        if stored["before"] in BEFORE_FLAGS:
            pieces = _fold(str(stored["before"]), mark)
            out += [flag + pieces[0], *pieces[1:]]
        else:
            out += _fold(str(stored["before"]))
    if stored.get("ours_note"):
        # CHANGED (2026-11-04, benchmark weights): a weight that is blank in
        # every row gives the one message of every screen, with no "no ours:"
        # before it.
        note = str(stored["ours_note"])
        text = note if note == benchmark_tools.WEIGHT_BLANK \
            else NO_OURS.format(reason=note.rstrip("."))
        pieces = _fold(text, mark)
        out += [flag + pieces[0], *pieces[1:]]
    elif stored.get("groups"):
        out += _fold(OURS.format(universe=stored.get("universe") or "all ages"))
    # CHANGED (2026-11-04, benchmark weights): a weight that is blank in part
    # of the rows gives a flag with the count of those rows. The weighted
    # figures leave them out, as the GLD rule does.
    blank = stored.get("weight_blank_rows")
    if isinstance(blank, int) and not isinstance(blank, bool) and blank > 0:
        pieces = _fold(benchmark_tools.weight_part_words(blank), mark)
        out += [flag + pieces[0], *pieces[1:]]
    return out


def _people(value: Any) -> str:
    return "-" if not isinstance(value, int) or isinstance(value, bool) else f"{value:,}"


def _signed(value: Any) -> str:
    if not isinstance(value, int) or isinstance(value, bool):
        return "-"
    return "0" if value == 0 else f"{value:+,}"


def _percent_of(gap: Any, published: Any) -> float | None:
    if not isinstance(gap, int) or not isinstance(published, int) or published <= 0:
        return None
    return 100.0 * gap / published


def _percent_text(value: float | None) -> str:
    """A gap in percent to one decimal. A gap of 1,000% or more is
    ">+999%", so that the column keeps a small width (Added 2026-10-25,
    benchmark counts, fix round 2)."""
    if value is None:
        return "-"
    if round(value, 1) >= 1000:
        return ">+999%"
    return "0.0%" if round(value, 1) == 0 else f"{value:+.1f}%"


def _in_unit(value: Any, unit: int) -> Any:
    """A count in a unit of people, rounded half away from zero; any other
    value as it is."""
    if not isinstance(value, int) or isinstance(value, bool) or unit == 1:
        return value
    whole = (abs(value) * 2 + unit) // (2 * unit)
    return whole if value >= 0 else -whole


def _fit(counts: Mapping[str, Any], table: Sequence[tuple[str, str, str, Any, Any, Any]],
         share_cells: Sequence[tuple[str, str, str, str, str, str]], bench: str,
         heads: bool, *, before: bool = False
         ) -> tuple[int, list[tuple[str, ...]], tuple[int, int, int, int, int, int]]:
    """(the unit, the cells, the widths of the label, ours, ILOSTAT, gap,
    gap % and before columns) of a count table that fits TABLE_WIDTH (Added
    2026-10-25, benchmark counts, fix round 2).

    The table first uses the widths of the mockups. A wider table takes
    the columns from the column "ours", then from the columns ILOSTAT, gap
    and gap % and the label column, each down to its widest text and 1
    space. When the people still do not fit, the table shows the counts
    in thousands of people, then in millions. The gap % always comes from
    the full counts.

    CHANGED (2026-10-28, second look): ``before`` adds the column "before"
    (the draft of the fill), as wide as the column "ours". It gives up its
    columns first. The column "limit" of the rates uses the width of the
    column "gap %", so both tables keep one width. With no "before", the
    widths do not change."""
    labels = [len(str(counts.get("head"))), len(str(counts.get("shares_head"))),
              *(len(row[0]) for row in table), *(len(cell[0]) for cell in share_cells)]
    codes = 13 if heads else 0
    for unit in UNITS:
        cells = []
        for label, isced, shown, mine, published, earlier in table:
            gap = (mine - published if isinstance(mine, int) and isinstance(published, int)
                   else None)
            cells.append((label, isced, shown, _people(_in_unit(mine, unit)),
                          _people(_in_unit(published, unit)), _signed(_in_unit(gap, unit)),
                          _percent_text(_percent_of(gap, published)),
                          _people(_in_unit(earlier, unit))))
        widths = [
            max([int(counts.get("label_width") or 30), *labels]),
            max([11, *(len(cell[3]) + 2 for cell in cells)]),
            max([14, len(bench) + 2, *(len(cell[4]) + 2 for cell in cells)]),
            max([int(counts.get("gap_width") or 9), *(len(cell[5]) + 1 for cell in cells)]),
            max([8, *(len(cell[6]) + 1 for cell in cells)]),
            max([11, *(len(cell[7]) + 2 for cell in cells)]) if before else 0]
        least = [
            max(labels),
            max([len("ours"), *(len(cell[3]) for cell in cells),
                 *(len(cell[1]) for cell in share_cells)]) + 1,
            max([len(bench), *(len(cell[4]) for cell in cells),
                 *(len(cell[2]) for cell in share_cells)]) + 1,
            max([len("gap"), *(len(cell[5]) for cell in cells),
                 *(len(cell[3]) for cell in share_cells)]) + 1,
            max([len("gap %"), *(len(cell[6]) for cell in cells),
                 *(len(cell[5]) for cell in share_cells)]) + 1,
            max([len(BEFORE_HEAD), *(len(cell[7]) for cell in cells),
                 *(len(cell[4]) for cell in share_cells)]) + 1 if before else 0]
        for index in (5, 1, 2, 3, 4, 0):
            over = codes + sum(widths) - TABLE_WIDTH
            if over <= 0:
                break
            widths[index] = max(least[index], widths[index] - over)
        if codes + sum(widths) <= TABLE_WIDTH or unit == max(UNITS):
            return unit, cells, tuple(widths)
    raise AssertionError("UNITS is empty")


def _share_gap(mine: Any, published: Any) -> str:
    gap = _gap(mine, published)
    if gap is None:
        return "-"
    return "0.0" if gap == 0 else f"{gap:+.1f}"


def _points(text: str) -> str:
    return text + (" point" if text == "1.0" else " points")


def _join(items: Sequence[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _survey_words(source: Any) -> str:
    """The kind of survey of an ILOSTAT data source in words: the label after
    " - " ("LFS - Labour Force Survey"), or "labour force survey" for a
    source code of type BA, or ""."""
    text = str(source or "").strip()
    if " - " in text:
        return text.split(" - ", 1)[1].strip().lower()
    if text.upper().startswith("BA:"):
        return "labour force survey"
    return ""


def count_lines(flag: str, counts: Mapping[str, Any], variable: str) -> list[str]:
    """The count table of the COMPARE block, the shares from the counts and
    the lines below them (Added 2026-10-25, benchmark counts; the mockups of
    SPEC.md section 2)."""
    # CHANGED (2026-10-27, night merge): the width of the mark as the screen
    # shows it, with no color code ("flag " in the plain screen).
    mark = len(re.sub(r"\x1b\[[0-9;]*m", "", flag))
    heads = counts.get("code_heads") or None
    rows = [row for row in counts.get("rows") or [] if isinstance(row, Mapping)]
    extra = [row for row in counts.get("extra") or [] if isinstance(row, Mapping)]
    blank = counts.get("blank") if isinstance(counts.get("blank"), Mapping) else None
    shares = [row for row in counts.get("shares") or [] if isinstance(row, Mapping)]
    total = counts.get("total") if isinstance(counts.get("total"), Mapping) else {}
    bench = f"{counts.get('source')} {counts.get('year')}"
    # CHANGED (2026-10-28, second look): the column "before" when the record
    # holds the draft of the fill, and the column "limit" in the table of
    # rates of a card with the limit flag (lstatus, empstat, educat7 and
    # industrycat10).
    before = bool(counts.get("before"))
    limits = bool(counts.get("limit_flag"))
    limit = _table_limit(counts)
    limit_cell = _limit_words(limit) if limit is not None else "-"
    table = [(str(counts.get("total_label")), "", "", total.get("ours"), total.get("ilo"),
              total.get("before"))]
    table += [("  " + str(row.get("label")), row.get("isced") or "", row.get("shown") or "",
               row.get("ours"), row.get("ilo"), row.get("before")) for row in rows]
    table += [("  " + str(row.get("label")), row.get("isced") or "", "", None,
               row.get("ilo"), None) for row in extra]
    if blank is not None:
        table.append(("  " + str(blank.get("label")), "", "", blank.get("ours"), None,
                      blank.get("before")))
    share_cells = [(str(row.get("label")), _cell(row.get("ours")), _cell(row.get("ilo")),
                    _share_gap(row.get("ours"), row.get("ilo")), _cell(row.get("before")),
                    limit_cell if limits else "") for row in shares]
    # CHANGED (2026-10-25, benchmark counts, fix rounds 1 and 2): the styled
    # screen puts 2 columns before the label column, so a table line holds
    # at most LINE_LIMIT - 2 - 11 = TABLE_WIDTH columns. _fit takes the
    # columns from the column "ours" first, then from the other columns,
    # and shows the counts in thousands or in millions when the people do
    # not fit. The educat7 and empstat tables of the mockups were 87
    # columns, so their column "ours" is 1 column narrower than in the
    # mockups.
    unit, cells, (width, mine_w, bench_w, gap_w, percent_w, before_w) = _fit(
        counts, table, share_cells, bench, bool(heads), before=before)
    codes = f"{heads[0]:>5}{heads[1]:>8}" if heads else ""
    blank_codes = " " * 13 if heads else ""
    first = f"{BEFORE_HEAD:>{before_w}}" if before else ""
    out = [f"{str(counts.get('head')):<{width}}{codes}{first}{'ours':>{mine_w}}"
           f"{bench:>{bench_w}}{'gap':>{gap_w}}{'gap %':>{percent_w}}"]
    for label, isced, shown, mine, published, gap, percent, earlier in cells:
        codes = f"{isced:>5}{shown:>8}" if heads else ""
        first = f"{earlier:>{before_w}}" if before else ""
        out.append(f"{label:<{width}}{codes}{first}{mine:>{mine_w}}{published:>{bench_w}}"
                   f"{gap:>{gap_w}}{percent:>{percent_w}}")
    if shares:
        out.append("")
        first = f"{BEFORE_HEAD:>{before_w}}" if before else ""
        last = f"{LIMIT_HEAD:>{percent_w}}" if limits else ""
        out.append(f"{str(counts.get('shares_head')):<{width}}{blank_codes}{first}"
                   f"{'ours':>{mine_w}}{bench:>{bench_w}}{'gap':>{gap_w}}{last}")
        for label, mine, published, gap, earlier, bound in share_cells:
            first = f"{earlier:>{before_w}}" if before else ""
            last = f"{bound:>{percent_w}}" if limits else ""
            out.append(f"{label:<{width}}{blank_codes}{first}"
                       f"{mine:>{mine_w}}{published:>{bench_w}}{gap:>{gap_w}}{last}")
    out.append("")
    said = ", ".join(str(item) for item in counts.get("ids") or [])
    if counts.get("words"):
        said += f", {counts['words']}"
    survey = _survey_words(counts.get("data_source"))
    out += _fold(f"source  {counts.get('source')} {said} ("
                 + (f"{survey}, " if survey else "") + PUBLISHED + ")")
    if unit > 1:
        out += _fold(UNIT_LINE.format(unit=UNITS[unit]))
    if counts.get("year_flag") and limits and limit is not None:
        # CHANGED (2026-10-28, second look): the year line of a card with
        # the limit flag names the year limit, as in the mockup of the
        # design: "flag 2020, 1 year before the survey. The limit is 1.3
        # points: 0.3 at the survey year and 1.0 for each year of distance."
        pieces = _fold(str(counts["year_flag"]) + ". " + YEAR_LIMIT.format(
            limit=_limit_words(limit), base=_limit_words(SHARE_LIMIT),
            step=_limit_words(YEAR_STEP)), mark)
        out += [flag + pieces[0], *pieces[1:]]
    elif counts.get("year_flag"):
        out.append(flag + str(counts["year_flag"]))
    mine, published = total.get("ours"), total.get("ilo")
    same = None
    if isinstance(mine, int) and isinstance(published, int) and published > 0:
        gap = mine - published
        same = abs(gap) * TOTAL_LIMIT <= published
        if same:
            out += _fold(SAME_TOTAL + (SAME_TAIL if counts.get("same_tail") else ""))
        else:
            percent = 100.0 * abs(gap) / published
            # CHANGED (2026-10-25, benchmark counts, fix round 2): a percent
            # below 1 gets the decimals that show it above the 0.1% limit.
            # Before, 1,001 people of 1,000,000 read "0.10%", as the limit.
            out += _fold(DIFFERENT_TOTAL.format(
                percent=f"{percent:.1f}" if percent >= 1
                else _above(percent, 100.0 / TOTAL_LIMIT, first=2),
                people=f"{abs(gap):,}"))
    if counts.get("limit_flag"):
        text = _limit_text(counts, rows, shares, bool(same))
        if text:
            pieces = _fold(text, mark)
            out += [flag + pieces[0], *pieces[1:]]
    if counts.get("note") == "educat7":
        pieces = _fold(EDUCAT7_NOTE, mark)
        out += [flag + pieces[0], *pieces[1:]]
    small = [str(row.get("label")) for row in rows if row.get("small")]
    if blank is not None and blank.get("small"):
        small.append(str(blank.get("label")))
    if small:
        out += _fold(SMALL.format(limit=benchmark_tools.MIN_SHARE_ROWS,
                                  rows=", ".join(small)))
    if blank is not None:
        # CHANGED (2026-11-14, industry counts): the blank row of
        # industrycat10 also holds the employed people only.
        text = BLANK_EMPLOYED if variable in {"empstat", "industrycat10"} else BLANK_ROW
        out += _fold(text.format(label=blank.get("label"), people=counts.get("people"),
                                 variable=variable))
    return out


def _above(value: float, limit: float, first: int = 1) -> str:
    """A gap above a limit as text: ``first`` decimals, or more decimals
    when they read as the limit or less (0.34 points is "0.34", not
    "0.3")."""
    for decimals in range(first, 10):
        text = f"{value:.{decimals}f}"
        if float(text) > limit:
            return text
    return f"{value:.9f}"


def _table_limit(counts: Mapping[str, Any]) -> float | None:
    """The share limit of a count table: year_limit of its ILOSTAT year,
    or SHARE_LIMIT for a record with no survey year (a record from before
    2026-10-28 or a test record), as before (Added 2026-10-28, second
    look)."""
    if counts.get("survey_year") is None:
        return SHARE_LIMIT
    return year_limit(counts.get("year"), counts.get("survey_year"))


def _at_survey_year(counts: Mapping[str, Any]) -> bool:
    """True when the ILOSTAT year of a count table is the survey year, or
    when the record names no survey year (Added 2026-10-28, second
    look)."""
    if counts.get("survey_year") is None:
        return True
    return year_distance(counts.get("year"), counts.get("survey_year")) == 0


def _limit_text(counts: Mapping[str, Any], rows: Sequence[Mapping[str, Any]],
                shares: Sequence[Mapping[str, Any]], same: bool) -> str:
    """The limit flag of the lstatus, empstat, educat7 and industrycat10
    cards: every count row above 1% of its ILOSTAT value (with a same
    total only) and every share above 0.3 points, or "" when there is none.

    CHANGED (2026-10-25, benchmark counts, fix round 1): the check compares
    the gap before it is rounded. Before, it compared the gap to one
    decimal, so a share gap of 0.34 points or a count gap of 1.04% gave no
    flag. The later alignment agent starts at the same limits. LIMIT_EPSILON
    keeps a gap that equals the limit in floating point (60.3 - 60.0) out
    of the flag.

    CHANGED (2026-10-28, second look): a share takes the year limit of the
    table (_table_limit): 0.3 points at the survey year plus 1.0 point for
    each year of distance. A count row flags only at the survey year.
    Before, the flag named every share above 0.3 points and every count row
    above 1% at any year of the window. Owner, 2026-10-28: "Ok so all
    defaults" (the default of the design for the year). The second look starts at the
    same rule (draft_results.ilostat_gaps)."""
    limit = _table_limit(counts)
    if limit is None:
        return ""
    words = _limit_words(limit)
    flagged = []
    for row in rows if same and _at_survey_year(counts) else []:
        mine, published = row.get("ours"), row.get("ilo")
        gap = mine - published if isinstance(mine, int) and isinstance(published, int) \
            else None
        percent = _percent_of(gap, published)
        if percent is not None and abs(percent) > COUNT_LIMIT + LIMIT_EPSILON:
            flagged.append((str(row.get("key")), str(row.get("label")),
                            _above(abs(percent), COUNT_LIMIT)))
    points = []
    for row in shares:
        mine, published = row.get("ours"), row.get("ilo")
        if not isinstance(mine, (int, float)) or not isinstance(published, (int, float)):
            continue
        if abs(mine - published) > limit + LIMIT_EPSILON:
            points.append((str(row.get("key")), str(row.get("flag")),
                           _above(abs(mine - published), limit)))
    pieces = []
    if flagged:
        items = [f"{flagged[0][1]} differs by {flagged[0][2]}%"] + \
            [f"{label} by {value}%" for _key, label, value in flagged[1:]]
        pieces.append(_join(items) + " (limit 1%)")
    if points:
        if flagged and [key for key, _l, _v in points] == [key for key, _l, _v in flagged]:
            numbers = [value for _key, _label, value in points]
            unit = " point" if numbers == ["1.0"] else " points"
            pieces.append("and their shares by " + _join(numbers) + unit
                          + f" (limit {words})")
        else:
            items = [f"{label} by {_points(value)}" for _key, label, value in points]
            if not flagged:
                items[0] = f"{points[0][1]} differs by {_points(points[0][2])}"
            pieces.append(_join(items) + f" (limit {words})")
    if not pieces:
        return ""
    text = ", ".join(pieces) + "."
    other = counts.get("group6_row")
    if counts.get("group6") and other in {key for key, _l, _v in flagged + points}:
        text += GROUP6
    return text


def _fold(text: str, mark: int = 0) -> list[str]:
    """One line of the block, folded at _WIDTH columns (less ``mark``, the
    width of a flag). The next lines start 2 columns in."""
    pieces = textwrap.wrap(text, width=_WIDTH - mark, break_on_hyphens=False) or [""]
    if len(pieces) > 1:
        pieces = [pieces[0], *textwrap.wrap(" ".join(pieces[1:]), width=_WIDTH - mark - 2,
                                            break_on_hyphens=False)]
    return [pieces[0], *("  " + piece for piece in pieces[1:])]


# ---------------------------------------------------------------------------
# [s]: the token question
# ---------------------------------------------------------------------------


# CHANGED (2026-10-27, check audit): _valued, _words, _REQUEST and covers
# are gone. covers read the words of a message against the word lists
# above.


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


# CHANGED (2026-10-27, check audit): gate is gone. It ran the word rule
# (covers) before a comparison request of benchmark_compare.compare_card,
# which is gone too. [s] asks call_question at the first comparison tool
# of a message.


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


__all__ = ["CALL_LEAD", "CALL_SKIPPED", "NOT_STORED", "QUESTION",
           "REQUESTS", "TOKENS", "call_question", "compute", "count_lines",
           "dry_factory", "dry_tokens", "last_input_tokens", "lines",
           "opening_tokens", "question", "refresh", "year_distance", "year_limit",
           "clear_numbers", "keep_numbers", "numbers_of", "weighted_numbers"]
