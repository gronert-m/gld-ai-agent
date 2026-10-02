"""The benchmark rates of a survey from the WDI and ILOSTAT APIs.

The fetch reads the published rates for the country and the year of
the survey and saves them in benchmarks.json, in the survey's durable
Work/harmonization folder. The owner approved the benchmark block on
2026-09-23 through a GEO 2024 mock; design note section 7.2 records
the approved shape.

This module moved from Codes/harmonization to Codes/benchmarks on the
harmonization-2 branch (2026-09-25). That branch removed the variable
cards, so the parts that attached the rates to a card (attach_benchmark,
sweep_section, attach_if_declared, ours_numbers, the allow-list gate of
the card block) and the billable report extraction were removed. The
fetch, the row table, the cache and the fetch CLI stay. The cache path
did not change, so a cache that an earlier run saved stays valid.

The rules this module enforces:

* A missing source is an honest hole. It stays None in the cache,
  never a zero.
* The band default is 1.5 percentage points and is PROVISIONAL (an
  open owner decision). It lives in benchmarks.json and a person may
  hand-edit it. A re-fetch keeps a hand-edited band.
* The web fetch is free but it is still a network call. It runs only
  after a plain yes (or --yes). What leaves the machine is the country
  code and the year, inside a URL to api.worldbank.org and
  rplumber.ilo.org, and no survey data.
* Reading the cache never touches the network.
* A report source that an earlier run saved in the cache is kept on a
  re-fetch, because its extraction was paid.

    python3 benchmarks.py <survey_dir> [--yes]
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys
import tempfile
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
# The screen modules (child_screen, progress, theme) are in
# Codes/readiness, and the Work folder convention (question_index,
# prep_paths) is in Codes/questionnaire_index and Codes/readiness.
for _folder in (HERE, CODES / "readiness", CODES / "questionnaire_index"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

# The tolerance band, in percentage points. PROVISIONAL: the owner has
# not ruled on the band yet. The cache stores it, and a person may
# hand-edit it there.
BAND = 1.5
BAND_NOTE = "provisional, owner decision open"

# The note a counts-derived ILOSTAT value carries in the cache.
COUNTS_NOTE = "computed from published counts"

CACHE_NAME = "benchmarks.json"
HARMONIZATION_DIRNAME = "harmonization"

# CHANGED (2026-10-01, B2 new constructions): the WDI total population. The
# weight card compares the sum of the weights with it. Owner, 2026-09-30:
# "Yes lets add that population". It goes into the one WDI request of the
# rates, so the fetch makes no new request.
POPULATION_INDICATOR = "SP.POP.TOTL"
# CHANGED (2026-10-01, B4b item 16): the population aged 15 and over is the
# sum of the WDI populations aged 15 to 64 and aged 65 and above. Owner,
# 2026-10-01: "The benchmark step also fetches the population aged 15 and
# over." The two series go into the one WDI request of the rates, so the
# fetch makes no new request (decision B4b-D12).
POPULATION_15_INDICATORS = ("SP.POP.1564.TO", "SP.POP.65UP.TO")

WDI_URL = ("https://api.worldbank.org/v2/country/{country}/indicator/"
           "{indicators}?source=2&date={year}&format=json&per_page=60")
ILOSTAT_URL = ("https://rplumber.ilo.org/data/indicator/?id={id}"
               "&ref_area={area}&timefrom={year}&timeto={year}"
               "&type=label&format=.csv")

# ---------------------------------------------------------------------------
# the row definitions
# ---------------------------------------------------------------------------

# One entry per benchmark row, in render order. Each entry names the
# row label, the WDI indicator id or None, the ILOSTAT series or None,
# the report key or None, and the "ours" measure. The report key and
# the "ours" measure served the removed variable cards; they stay in
# the table as data for the design that restarts. An ILOSTAT series is a dict: the indicator id, the sex
# code, the classif1 filter for a rate, the kind ("rate" reads the
# published rate; "counts" reads published counts and computes the
# share over the Total row), and the category label tail for counts.
ROW_DEFINITIONS: dict[str, dict[str, Any]] = {
    "employment_rate": {
        "label": "employment rate",
        "wdi": "SL.EMP.TOTL.SP.ZS", "ilostat": None,
        "report": "employment_rate", "ours": "employment_rate"},
    "employment_rate_male": {
        "label": "employment rate, male",
        "wdi": "SL.EMP.TOTL.SP.MA.ZS", "ilostat": None,
        "report": "employment_rate_male", "ours": "employment_rate_male"},
    "employment_rate_female": {
        "label": "employment rate, female",
        "wdi": "SL.EMP.TOTL.SP.FE.ZS", "ilostat": None,
        "report": "employment_rate_female",
        "ours": "employment_rate_female"},
    "unemployment_rate": {
        "label": "unemployment rate",
        "wdi": "SL.UEM.TOTL.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_T",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate", "ours": "unemployment_rate"},
    "unemployment_rate_male": {
        "label": "unemployment rate, male",
        "wdi": "SL.UEM.TOTL.MA.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_M",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate_male",
        "ours": "unemployment_rate_male"},
    "unemployment_rate_female": {
        "label": "unemployment rate, female",
        "wdi": "SL.UEM.TOTL.FE.ZS",
        "ilostat": {"id": "UNE_DEAP_SEX_AGE_RT_A", "sex": "SEX_F",
                    "classif1": "AGE_YTHADULT_YGE15", "kind": "rate"},
        "report": "unemployment_rate_female",
        "ours": "unemployment_rate_female"},
    "share_agriculture": {
        "label": "share agriculture",
        "wdi": "SL.AGR.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Agriculture"},
        "report": None, "ours": "share_agriculture"},
    "share_industry": {
        "label": "share industry",
        "wdi": "SL.IND.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Industry"},
        "report": None, "ours": "share_industry"},
    "share_services": {
        "label": "share services",
        "wdi": "SL.SRV.EMPL.ZS",
        "ilostat": {"id": "EMP_TEMP_SEX_ECO_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Services"},
        "report": None, "ours": "share_services"},
    "share_paid_employee": {
        "label": "share paid employee",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Employees"},
        "report": None, "ours": "share_paid_employee"},
    "share_employer": {
        "label": "share employer",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Employers"},
        "report": None, "ours": "share_employer"},
    "share_self_employed": {
        "label": "share self-employed",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Own-account workers"},
        "report": None, "ours": "share_self_employed"},
    "share_non_paid": {
        "label": "share non-paid",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_STE_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Contributing family workers"},
        "report": None, "ours": "share_non_paid"},
    "share_public_sector": {
        "label": "share public sector",
        "wdi": None,
        "ilostat": {"id": "EMP_TEMP_SEX_INS_NB_A", "sex": "SEX_T",
                    "classif1": None, "kind": "counts",
                    "category": "Public"},
        "report": None, "ours": "share_public_sector"},
}


# ---------------------------------------------------------------------------
# the number gates
# ---------------------------------------------------------------------------


def _number(value: Any) -> float | None:
    """The value as a float, or None. A bool and every non-number is
    None. This is the strict gate the block passes through."""
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _edited_number(value: Any) -> float | None:
    """The tolerant reader for a hand-edited cache: a numeric string
    also counts. Everything else is None."""
    held = _number(value)
    if held is not None:
        return held
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


# ---------------------------------------------------------------------------
# the fetchers (one GET each; the opener is injectable)
# ---------------------------------------------------------------------------


USER_AGENT = "gld-benchmarks/1.0"


def _default_opener(url: str) -> str:
    """The real opener. It exists only for a consented live fetch;
    tests always inject a fake.

    The request names itself with a User-Agent header, because
    rplumber.ilo.org refuses a request with the Python default
    agent (HTTP 403, measured on 2026-09-24)."""
    from urllib.request import Request, urlopen  # noqa: PLC0415

    request = Request(url, headers={"User-Agent": USER_AGENT})
    with urlopen(request, timeout=60) as response:
        return response.read().decode("utf-8-sig")


def _text(found: Any) -> str:
    if isinstance(found, bytes):
        return found.decode("utf-8-sig")
    return str(found).lstrip("﻿")


def fetch_wdi(country: str, year: int | str, indicators: list[str],
              opener) -> dict[str, Any]:
    """One GET to the WDI API for the named indicators.

    The answer is a two-element JSON list, [meta, rows]. Each row
    carries the indicator id, the date and the value or null. The
    result maps every requested indicator id to its value, with None
    for a null and for an unanswered indicator.
    """
    url = WDI_URL.format(country=country, indicators=";".join(indicators),
                         year=year)
    body = json.loads(_text(opener(url)))
    values: dict[str, float | None] = {ind: None for ind in indicators}
    rows = body[1] if isinstance(body, list) and len(body) > 1 else None
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        ind = (row.get("indicator") or {}).get("id")
        if ind in values and str(row.get("date")) == str(year):
            values[ind] = _number(row.get("value"))
    return {"url": url, "values": values}


def fetch_ilostat(indicator_id: str, ref_area: str, year: int | str,
                  opener, **filters: str) -> dict[str, Any]:
    """One GET to the ILOSTAT API for one series.

    The answer is a CSV with a UTF-8 BOM. The result carries the URL
    and the parsed rows, one dict per CSV row. Optional filters, such
    as ``sex`` or ``classif1``, append to the URL.
    """
    url = ILOSTAT_URL.format(id=indicator_id, area=ref_area, year=year)
    for name, value in filters.items():
        if value:
            url += f"&{name}={value}"
    rows = list(csv.DictReader(io.StringIO(_text(opener(url)))))
    return {"url": url, "rows": rows}


def _classif_tail(label: Any) -> str:
    """The category part of a classif1 label: the text after the last
    colon, stripped and lowercased, with a leading enumeration
    removed. ILOSTAT numbers the ICSE-93 categories, for example
    "Status in employment (ICSE-93): 2. Employers", measured on
    2026-09-24, and the number is not part of the category."""
    text = str(label or "")
    tail = text.rsplit(":", 1)[-1].strip().lower()
    return re.sub(r"^\d+\.\s*", "", tail)


def _obs_value(row: dict) -> float | None:
    try:
        return float(str(row.get("obs_value", "")).strip())
    except ValueError:
        return None


def _rate_value(rows: list[dict], year: int | str) -> float | None:
    """The published rate: the first numeric obs_value of the year."""
    for row in rows:
        if str(row.get("time")) != str(year):
            continue
        value = _obs_value(row)
        if value is not None:
            return value
    return None


def _counts_share(rows: list[dict], year: int | str,
                  category: str) -> float | None:
    """The category count over the Total row's count, in percent to
    one decimal. None when either count is missing or zero."""
    total = None
    count = None
    for row in rows:
        if str(row.get("time")) != str(year):
            continue
        tail = _classif_tail(row.get("classif1.label"))
        if tail == "total":
            total = _obs_value(row)
        elif tail == category.strip().lower():
            count = _obs_value(row)
    if total is None or count is None or total <= 0:
        return None
    return round(count / total * 100, 1)


# ---------------------------------------------------------------------------
# the cache
# ---------------------------------------------------------------------------


def cache_path(survey_root: Path | str) -> Path:
    """The cache file inside the survey's durable Work folder.

    The Work folder comes from the prep_paths convention, the same
    resolution every other module uses. A literal <survey>/Work would
    miss the GLD folder's Work and hide the cache from discovery,
    measured on the GEO 2024 folder on 2026-09-24. The fallback for a
    bare folder outside the convention stays the literal path.
    """
    survey_root = Path(survey_root)
    try:
        import question_index  # noqa: PLC0415
        folder = question_index.harmonization_folder(survey_root)
    except Exception:  # noqa: BLE001 - a bare folder outside the layout
        folder = survey_root / "Work" / HARMONIZATION_DIRNAME
    return folder / CACHE_NAME


def _write_json(value: dict[str, Any], path: Path) -> None:
    """Atomic write, so a killed process never leaves a truncated
    cache."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix=".benchmarks-",
                                        suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(json.dumps(value, indent=2, default=str))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def read_cache(path: Path | str) -> dict[str, Any] | None:
    """The saved cache, validated and tolerant of hand-edits.

    A missing file is None. A file that is not readable JSON raises
    ValueError with a plain sentence, because a person should hear
    that the hand-edit broke the file. Edited values pass through the
    tolerant number reader: a numeric string counts, anything else
    becomes None. Reading never touches the network.
    """
    path = Path(path)
    if not path.is_file():
        return None
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"{path.name} is not readable JSON after the "
                         f"edit: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{path.name} must hold one JSON object")
    held = deepcopy(value)
    band = _edited_number(held.get("band"))
    held["band"] = band if band is not None and band > 0 else BAND
    sources = held.get("sources")
    held["sources"] = sources if isinstance(sources, dict) else {}
    for name in ("wdi", "ilostat", "report"):
        source = held["sources"].get(name)
        if not isinstance(source, dict):
            continue
        values = source.get("values")
        source["values"] = {
            str(key): _edited_number(entry)
            for key, entry in (values.items()
                               if isinstance(values, dict) else ())}
    return held


def population(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI total population (SP.POP.TOTL) of the cache, or None.

    Added (2026-10-01, B2 new constructions). A cache from before the
    population, or a fetch with no value, gives None: an honest hole."""
    if not isinstance(cache, dict):
        return None
    wdi = (cache.get("sources") or {}).get("wdi")
    values = wdi.get("values") if isinstance(wdi, dict) else None
    if not isinstance(values, dict):
        return None
    return _edited_number(values.get(POPULATION_INDICATOR))


def population_15_plus(cache: dict[str, Any] | None) -> float | None:
    """The saved WDI population aged 15 and over of the cache, or None.

    Added (2026-10-01, B4b item 16). Owner, 2026-10-01: "The benchmark step
    also fetches the population aged 15 and over." It is the sum of the two
    series of POPULATION_15_INDICATORS when both are numbers above 0. A
    cache from before B4b, or a fetch with a null, gives None."""
    if not isinstance(cache, dict):
        return None
    wdi = (cache.get("sources") or {}).get("wdi")
    values = wdi.get("values") if isinstance(wdi, dict) else None
    if not isinstance(values, dict):
        return None
    parts = [_edited_number(values.get(name)) for name in POPULATION_15_INDICATORS]
    if any(part is None or part <= 0 for part in parts):
        return None
    return float(sum(parts))


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_consent_lines(country: str, year: int | str) -> list[str]:
    """The free question of the fetch and its two facts (the mock,
    section 18). The fetch is free, so it gets no box.

    CHANGED (2026-10-01, B2 new constructions): the question names the
    population too. What leaves the machine does not change."""
    return [
        f"Fetch the benchmark rates and the population for {country} {year}?",
        f"It is free. It sends the country code {country} and the year "
        f"{year} to api.worldbank.org",
        "and rplumber.ilo.org. No survey data leaves this machine.",
    ]


def _series_label(served: list[str]) -> str:
    """The words for one ILOSTAT request: the label of its first row,
    and how many more rows it serves."""
    labels = [ROW_DEFINITIONS[row_id]["label"] for row_id in served
              if row_id in ROW_DEFINITIONS]
    if not labels:
        return "a series"
    if len(labels) == 1:
        return labels[0]
    return f"{labels[0]} and {len(labels) - 1} more"


def _needed_series(rows: list[str]) -> dict[tuple, list[str]]:
    """{(indicator id, sex, classif1): the row ids it serves}."""
    needed: dict[tuple, list[str]] = {}
    for row_id in rows:
        series = (ROW_DEFINITIONS.get(row_id) or {}).get("ilostat")
        if not series:
            continue
        key = (series["id"], series["sex"], series.get("classif1"))
        needed.setdefault(key, []).append(row_id)
    return needed


def build_cache(survey_root: Path | str, *, country: str,
                year: int | str, rows: list[str] | None = None,
                opener=None, ask=None, on_request=None,
                consented: bool = False) -> dict[str, Any]:
    """Fetch the WDI and ILOSTAT values and write benchmarks.json.

    The fetch runs only after a plain yes. A declined consent makes
    no web request and writes nothing. A source that fails or answers
    nothing stays None, an honest hole. A report source already in
    the cache file is kept, because its extraction was paid.

    ``consented`` is the yes of --yes: the step asks nothing then.
    ``on_request(number, total, words)`` hears each web request before
    it is sent ("ILOSTAT unemployment rate, male"); the screen draws
    its live line from it. The result counts the values that each
    source answered (``counts``) and names the failed requests.
    """
    survey_root = Path(survey_root)
    rows = [row_id for row_id in (rows or list(ROW_DEFINITIONS))
            if row_id in ROW_DEFINITIONS]
    country = str(country).strip()
    lines = fetch_consent_lines(country, year)
    if not consented:
        import child_screen  # noqa: PLC0415

        screen = child_screen.Screen()
        screen.question(lines[0], lines[1:])
        answer = screen.ask("Type yes to fetch them (Enter skips): ", ask)
        if not child_screen.is_yes(answer):
            return {"status": "declined", "consent": lines,
                    "sentence": "You said no. The step fetched nothing."}
    if opener is None:
        opener = _default_opener

    def heard(number: int, total: int, words: str) -> None:
        if on_request is None:
            return
        try:
            on_request(number, total, words)
        except Exception:  # noqa: BLE001 - a screen never stops a fetch
            pass

    sentences: list[str] = []
    failed = {"wdi": 0, "ilostat": 0}
    indicators = [ROW_DEFINITIONS[row_id]["wdi"] for row_id in rows
                  if ROW_DEFINITIONS[row_id]["wdi"]]
    indicators = list(dict.fromkeys(indicators))
    series = _needed_series(rows)
    requests = (1 if indicators else 0) + len(series)
    number = 0
    wdi: dict[str, Any] = {"url": None, "values": {}}
    if indicators:
        number += 1
        # CHANGED (2026-10-01, B2 new constructions): the same request also
        # fetches the total population. The rate counts stay over the rates.
        # CHANGED (2026-10-01, B4b item 16): and the two series of the
        # population aged 15 and over. The live line keeps its words.
        requested = [*indicators, POPULATION_INDICATOR, *POPULATION_15_INDICATORS]
        heard(number, requests, f"WDI, {len(indicators)} rates and the population")
        try:
            wdi = fetch_wdi(country, year, requested, opener)
        except Exception as exc:  # noqa: BLE001 - transport or parse
            wdi = {"url": None,
                   "values": {ind: None for ind in requested}}
            sentences.append(f"the WDI fetch failed: {exc}")
            failed["wdi"] += 1

    ilostat: dict[str, Any] = {"urls": [], "values": {}, "notes": {}}
    for (series_id, sex, classif1), served in series.items():
        number += 1
        heard(number, requests, "ILOSTAT " + _series_label(served))
        try:
            found = fetch_ilostat(series_id, country, year, opener,
                                  sex=sex, classif1=classif1 or "")
        except Exception as exc:  # noqa: BLE001 - transport or parse
            for row_id in served:
                ilostat["values"][row_id] = None
            sentences.append(f"the ILOSTAT fetch for {series_id} "
                             f"failed: {exc}")
            failed["ilostat"] += 1
            continue
        ilostat["urls"].append(found["url"])
        for row_id in served:
            series_def = ROW_DEFINITIONS[row_id]["ilostat"]
            if series_def["kind"] == "rate":
                ilostat["values"][row_id] = _rate_value(found["rows"],
                                                       year)
            else:
                value = _counts_share(found["rows"], year,
                                      series_def["category"])
                ilostat["values"][row_id] = value
                if value is not None:
                    ilostat["notes"][row_id] = COUNTS_NOTE

    path = cache_path(survey_root)
    report = {"file": None, "values": {}, "receipts": {}}
    try:
        prior = read_cache(path)
    except ValueError:
        prior = None
    if prior is not None:
        held = (prior.get("sources") or {}).get("report")
        if isinstance(held, dict):
            report = held

    cache = {
        "survey": survey_root.name,
        "country": country,
        "year": year,
        "fetched_utc": _now(),
        "band": BAND,
        "band_note": BAND_NOTE,
        "sources": {"wdi": wdi, "ilostat": ilostat, "report": report},
    }
    if prior is not None and _edited_number(prior.get("band")) is not None:
        # A hand-edited band survives a re-fetch.
        cache["band"] = prior["band"]
    _write_json(cache, path)
    counts = {
        "wdi": (sum(1 for indicator in indicators
                    if wdi["values"].get(indicator) is not None), len(indicators)),
        "ilostat": (sum(1 for row_id in ilostat["values"]
                        if ilostat["values"][row_id] is not None),
                    len(ilostat["values"])),
    }
    return {"status": "written", "path": path, "cache": cache,
            "consent": lines, "sentences": sentences, "counts": counts,
            "requests": requests,
            "failed_requests": failed["wdi"] + failed["ilostat"]}


# ---------------------------------------------------------------------------
# the fetch CLI
# ---------------------------------------------------------------------------


def _context_identity(survey_root: Path | str) -> tuple[str, str]:
    """The country and the year of the survey.

    The saved survey context (survey_context.json) wins when it exists,
    because an earlier run may have saved it. The harmonization-2
    branch removed survey_context.py, which wrote that file, so without
    it the folder name CCC_YYYY_SURV gives the country and the year, the
    way template_locals splits it.
    """
    import question_index  # noqa: PLC0415

    path = (question_index.harmonization_folder(survey_root)
            / "survey_context.json")
    if Path(path).is_file():
        try:
            context = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"the survey context {path} is not readable: {exc}. Move "
                "it out of the folder, and the fetch uses the folder "
                "name; nothing was fetched.") from exc
        country = str(context.get("country") or "").strip()
        year = str(context.get("year") or "").strip()
        if not country or not year:
            raise ValueError(
                f"the survey context {path} names no country or year. "
                "Fill it before the fetch; nothing was fetched.")
        return country, year
    if str(CODES / "assembly") not in sys.path:
        sys.path.insert(0, str(CODES / "assembly"))
    import template_locals  # noqa: PLC0415

    name = Path(survey_root).name
    split = template_locals._NAME.fullmatch(name)
    if not split:
        raise ValueError(
            f"the folder name {name} does not split into CCC_YYYY_SURV, "
            "and no survey context names the country and the year; "
            "nothing was fetched.")
    country, year, _ = split.groups()
    return country, year


def fetch_result_lines(result: dict[str, Any], screen: Any, *,
                       seconds: float | None = None) -> None:
    """The one result line of the fetch, in the words of the mock.

    "✓ benchmark rates: WDI 9 of 9 · ILOSTAT 11 of 11 · 0:09". A fetch
    whose web requests all failed gets the yellow line of section
    14.6; the run goes on, and the cache keeps no value for it.
    """
    import progress  # noqa: PLC0415

    status = str(result.get("status"))
    if status == "declined":
        screen.dim(str(result.get("sentence")))
        return
    if status != "written":
        screen.mark("flag", "benchmark rates: the fetch stopped with an "
                            "error.", whole=True)
        return
    counts = result.get("counts") or {}
    wdi = counts.get("wdi") or (0, 0)
    ilostat = counts.get("ilostat") or (0, 0)
    text = screen.join(f"benchmark rates: WDI {wdi[0]} of {wdi[1]}",
                       f"ILOSTAT {ilostat[0]} of {ilostat[1]}")
    detail = [progress.task_clock(seconds)] if seconds is not None else []
    failed = int(result.get("failed_requests") or 0)
    requests = int(result.get("requests") or 0)
    if failed and failed >= requests:
        screen.mark("flag", text + ". The web requests failed.", whole=True)
    elif failed:
        screen.mark("flag", screen.join(
            text, progress.count(failed, "web request") + " failed"),
            detail=detail)
    else:
        screen.mark("done", text, detail=detail)
        return
    for sentence in result.get("sentences") or []:
        screen.dim(sentence[:1].upper() + sentence[1:], 4)
    screen.dim("The cache keeps no value for a failed request. The next "
               "fetch tries again.", 4)


def main(argv: list[str] | None = None, *, opener=None,
         ask=None) -> int:
    """The fetch CLI: one consented web fetch into the survey's cache.

    The country and the year come from the saved survey context or the
    folder name (``_context_identity``), so the caller passes only the
    folder. ``--yes`` is the consent of a
    run with no person; without it the plain question is asked.
    Inside the pilot the step prints its live line ("request 3 of 7 ·
    ILOSTAT unemployment rate, male · 0:04") and one result line.
    """
    import argparse  # noqa: PLC0415
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose benchmark rates "
                             "are fetched")
    parser.add_argument("--yes", action="store_true",
                        help="the consent for a run with no person")
    args = parser.parse_args(argv)
    screen = child_screen.Screen()
    try:
        country, year = _context_identity(args.survey_dir)
    except ValueError as exc:
        screen.mark("fail", "The survey context cannot be read.", whole=True)
        screen.line(str(exc), 4)
        return 1
    if args.yes and not progress.quiet():
        lines = fetch_consent_lines(country, year)
        screen.question(lines[0], lines[1:])
        screen.dim("You gave --yes, so the step fetches without a "
                   "question.")
    now = {"number": 0, "total": 0, "words": ""}

    def task(live) -> list[str]:
        if not now["number"]:
            return ["starting", live.clock()]
        return [f"request {now['number']} of {now['total']}", now["words"],
                live.clock()]

    live = child_screen.Live(screen, task, survey=args.survey_dir)

    def heard(number: int, total: int, words: str) -> None:
        now.update(number=number, total=total, words=words)
        if number == 1:
            if not progress.quiet():
                screen.running("Now running the benchmark fetch from WDI "
                               "and ILOSTAT (free)...")
            live.start()
        live.redraw()

    try:
        result = build_cache(args.survey_dir, country=country, year=year,
                             opener=opener, ask=ask, on_request=heard,
                             consented=args.yes)
    finally:
        live.finish()
    fetch_result_lines(result, screen,
                       seconds=live.elapsed() if now["number"] else None)
    status = str(result.get("status"))
    if status == "written":
        return 0
    return 0 if status == "declined" else 1


if __name__ == "__main__":
    import child_screen  # noqa: E402

    raise SystemExit(child_screen.guarded(main))
