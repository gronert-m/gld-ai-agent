"""External benchmarks for the variable card's BENCHMARK block.

The block compares our weighted rates against three sources: the WDI
API, the ILOSTAT API, and the survey's own published report. The owner
approved the block on 2026-09-23 through a GEO 2024 mock; design note
section 7.2 records the approved shape.

The rules this module enforces:

* A missing source is an honest hole. It stays None in the cache and
  renders as a dash, never as a zero, and it never flags.
* A breach is measured: |ours - source| over the band, on numeric
  pairs only. The band default is 1.5 percentage points and is
  PROVISIONAL (an open owner decision). It lives in benchmarks.json
  and a person may hand-edit it.
* The block persists only numeric aggregates and the labels of
  ROW_DEFINITIONS. ``clean_benchmark`` is the allow-list gate, in the
  pattern of enumeration.py: a value that is not a number becomes
  None, and a row whose label is foreign is dropped. Both
  ``attach_benchmark`` and the card renderer pass through it, so the
  screen stays clean by construction.
* The web fetch is free but it is still a network call. It runs only
  after a plain yes. What leaves the machine is the country code and
  the year, inside a URL to api.worldbank.org and rplumber.ilo.org,
  and no survey data.
* The report extraction is BILLABLE. It asks a typed consent first,
  in the pattern of question_index.py, and it refuses politely
  without one. Reading the cache never touches the network.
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
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

CODES = HERE.parent

# The tolerance band, in percentage points. PROVISIONAL: the owner has
# not ruled on the band yet. The cache stores it, and a person may
# hand-edit it there.
BAND = 1.5
BAND_NOTE = "provisional, owner decision open"

# The labor-module age floor. Every "ours" measure applies age >= 15.
MIN_LABOR_AGE = 15

# The note a counts-derived ILOSTAT value carries in the cache, and
# the one trailing line the card block shows when any such row is
# present.
COUNTS_NOTE = "computed from published counts"
BLOCK_NOTE = "ILOSTAT shares computed from published counts"

CACHE_NAME = "benchmarks.json"
HARMONIZATION_DIRNAME = "harmonization"

# At most this many characters of a report quote persist.
QUOTE_CAP = 300

WDI_URL = ("https://api.worldbank.org/v2/country/{country}/indicator/"
           "{indicators}?source=2&date={year}&format=json&per_page=60")
ILOSTAT_URL = ("https://rplumber.ilo.org/data/indicator/?id={id}"
               "&ref_area={area}&timefrom={year}&timeto={year}"
               "&type=label&format=.csv")

CONSENT_ACTION = "read the report benchmarks"

# ---------------------------------------------------------------------------
# the row definitions
# ---------------------------------------------------------------------------

# One entry per benchmark row, in render order. Each entry names the
# row label, the WDI indicator id or None, the ILOSTAT series or None,
# the report key or None, and the "ours" measure ``ours_numbers``
# computes. An ILOSTAT series is a dict: the indicator id, the sex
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

# The report keys the extraction may ask for.
REPORT_KEYS = tuple(row["report"] for row in ROW_DEFINITIONS.values()
                    if row["report"])


# ---------------------------------------------------------------------------
# the shared modules of the other steps
# ---------------------------------------------------------------------------


def _on_path(folder: str) -> None:
    path = str(CODES / folder)
    if path not in sys.path:
        sys.path.insert(0, path)


def _ui():
    _on_path("readiness")
    import ui  # noqa: PLC0415

    return ui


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


def _round1(value: Any) -> float | None:
    held = _number(value)
    return None if held is None else round(held, 1)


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
# the "ours" column
# ---------------------------------------------------------------------------


def ours_numbers(frame, weight_col: str,
                 rows_needed: list[str]) -> dict[str, float | None]:
    """The weighted "ours" values from an assembled frame.

    The measures use the harmonized columns lstatus, male, empstat,
    ocusec, industrycat4 or industrycat10 and age, with the age floor
    MIN_LABOR_AGE. The employment rate is the weighted share of
    lstatus 1 over the age 15 and over population. The unemployment
    rate is lstatus 2 over lstatus 1 or 2. The sector shares run over
    the employed with a sector value: industrycat4 as it is, or
    industrycat10 grouped 1, 2 to 5, and 6 to 10. The empstat and
    ocusec shares run over the employed with a nonmissing value.
    Percentages come back to one decimal. A measure whose columns are
    missing comes back None, an honest hole.
    """
    import numpy as np  # noqa: PLC0415

    import engine  # noqa: PLC0415

    nrows = len(frame)
    weights, usable = engine._weights(frame, weight_col, nrows)

    def column(name: str):
        if name not in frame.columns:
            return None
        value = engine._to_value(frame[name])
        if value.kind != "num":
            return None
        return value.arr

    def present(arr) -> Any:
        return ~engine._is_missing(arr)

    age = column("age")
    lstatus = column("lstatus")
    male = column("male")
    aged = None
    if age is not None:
        aged = usable & present(age) & (age >= MIN_LABOR_AGE)

    def in_age(mask):
        return mask & aged if aged is not None else mask

    def share(numerator, denominator) -> float | None:
        if numerator is None or denominator is None:
            return None
        total = float(np.sum(weights[denominator]))
        if total <= 0:
            return None
        part = float(np.sum(weights[numerator & denominator]))
        return round(part / total * 100, 1)

    employed = None
    labor_force = None
    if lstatus is not None:
        held = present(lstatus)
        employed = in_age(usable & held & (lstatus == 1))
        labor_force = in_age(usable & held
                             & ((lstatus == 1) | (lstatus == 2)))

    def by_sex(mask, code: int):
        if mask is None or male is None:
            return None
        return mask & present(male) & (male == code)

    sector = None
    cat4 = column("industrycat4")
    cat10 = column("industrycat10")
    if cat4 is not None:
        sector = np.where(present(cat4), cat4, np.nan)
    elif cat10 is not None:
        held = np.full(nrows, np.nan)
        ok = present(cat10)
        held[ok & (cat10 == 1)] = 1
        held[ok & (cat10 >= 2) & (cat10 <= 5)] = 2
        held[ok & (cat10 >= 6) & (cat10 <= 10)] = 3
        sector = held

    def sector_share(code: int) -> float | None:
        if sector is None or employed is None:
            return None
        placed = ~np.isnan(sector)
        return share(placed & (sector == code), employed & placed)

    empstat = column("empstat")

    def empstat_share(code: int) -> float | None:
        if empstat is None or employed is None:
            return None
        placed = present(empstat)
        return share(placed & (empstat == code), employed & placed)

    ocusec = column("ocusec")

    def public_share() -> float | None:
        if ocusec is None or employed is None:
            return None
        placed = present(ocusec)
        return share(placed & (ocusec == 1), employed & placed)

    measures = {
        "employment_rate": lambda: share(employed, aged),
        "employment_rate_male":
            lambda: share(by_sex(employed, 1), by_sex(aged, 1)),
        "employment_rate_female":
            lambda: share(by_sex(employed, 0), by_sex(aged, 0)),
        "unemployment_rate":
            lambda: share(in_age(usable & present(lstatus)
                                 & (lstatus == 2)) if lstatus is not None
                          else None, labor_force),
        "unemployment_rate_male":
            lambda: share(by_sex(in_age(usable & present(lstatus)
                                        & (lstatus == 2))
                                 if lstatus is not None else None, 1),
                          by_sex(labor_force, 1)),
        "unemployment_rate_female":
            lambda: share(by_sex(in_age(usable & present(lstatus)
                                        & (lstatus == 2))
                                 if lstatus is not None else None, 0),
                          by_sex(labor_force, 0)),
        "share_agriculture": lambda: sector_share(1),
        "share_industry": lambda: sector_share(2),
        "share_services": lambda: sector_share(3),
        "share_paid_employee": lambda: empstat_share(1),
        "share_non_paid": lambda: empstat_share(2),
        "share_employer": lambda: empstat_share(3),
        "share_self_employed": lambda: empstat_share(4),
        "share_public_sector": public_share,
    }
    return {row_id: measures[row_id]()
            for row_id in rows_needed if row_id in measures}


# ---------------------------------------------------------------------------
# the applicability declaration on a GLD schema page
# ---------------------------------------------------------------------------

_BENCH_KEY = re.compile(r"^benchmarks:\s*$")
_BENCH_ITEM = re.compile(r"^\s+-\s*([A-Za-z0-9_]+)\s*$")


def page_rows(path: Path | str) -> list[str]:
    """The benchmark row ids a GLD schema VAR page declares.

    The page declares them as a top-level ``benchmarks:`` YAML list in
    its front matter. A page without the key declares no block. An id
    the ROW_DEFINITIONS table does not hold is dropped.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return []
    return page_rows_text(text)


def page_rows_text(text: str) -> list[str]:
    """The declared row ids from a page's text. The variable session
    reads the page text from its brief, so the parser also works on
    text."""
    found: list[str] = []
    inside = False
    for line in text.splitlines():
        if _BENCH_KEY.match(line):
            inside = True
            continue
        if inside:
            item = _BENCH_ITEM.match(line)
            if item:
                row_id = item.group(1)
                if row_id in ROW_DEFINITIONS and row_id not in found:
                    found.append(row_id)
                continue
            if line.strip() and not line.strip().startswith("#"):
                inside = False
    return found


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


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch_consent_lines(country: str, year: int | str) -> list[str]:
    """The free question of the fetch and its two facts (the mock,
    section 18). The fetch is free, so it gets no box."""
    return [
        f"Fetch the benchmark rates for {country} {year}?",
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
        heard(number, requests, f"WDI, {len(indicators)} rates")
        try:
            wdi = fetch_wdi(country, year, indicators, opener)
        except Exception as exc:  # noqa: BLE001 - transport or parse
            wdi = {"url": None,
                   "values": {ind: None for ind in indicators}}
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
        "wdi": (sum(1 for value in wdi["values"].values()
                    if value is not None), len(indicators)),
        "ilostat": (sum(1 for row_id in ilostat["values"]
                        if ilostat["values"][row_id] is not None),
                    len(ilostat["values"])),
    }
    return {"status": "written", "path": path, "cache": cache,
            "consent": lines, "sentences": sentences, "counts": counts,
            "requests": requests,
            "failed_requests": failed["wdi"] + failed["ilostat"]}



# ---------------------------------------------------------------------------
# the report extraction (BILLABLE)
# ---------------------------------------------------------------------------


def report_consent_lines(document: Path, total: int,
                         keys: list[str]) -> list[str]:
    """The billable box of the report step (the mock, section 18: the
    report benchmarks use the same box shape), then the rates it asks
    for. The first three lines go inside the box; the last line prints
    under it, in dim."""
    pages = f"{total:,} page" + ("" if total == 1 else "s")
    return [
        f"{document.name} has {pages}. The model reads each page as a "
        "page image.",
        "It sends the pages to the model on the World Bank gateway. It "
        "opens no dataset.",
        "It makes 1 model call. The run keeps the value, the page and a "
        "short quote of each rate.",
        "The rates: " + ", ".join(keys),
    ]


def _ask_report_consent(lines: list[str], ask=None) -> bool:
    import child_screen  # noqa: PLC0415

    screen = child_screen.Screen()
    screen.box(CONSENT_ACTION, lines[:3])
    for line in lines[3:]:
        screen.dim(line)
    answer = screen.ask("Type yes to run it (Enter skips): ", ask)
    return child_screen.is_yes(answer)


def validate_report_answer(obj: Any, keys: list[str]) -> None:
    """Raise ValueError when the model's answer does not fit."""
    if not isinstance(obj, dict) or set(obj) != {"values"}:
        raise ValueError("expected exactly one key: values")
    values = obj["values"]
    if not isinstance(values, dict):
        raise ValueError("values must be an object")
    for key, entry in values.items():
        where = f"report value {key!r}"
        if key not in keys:
            continue
        if not isinstance(entry, dict):
            raise ValueError(f"{where} must be an object")
        unknown = set(entry) - {"value", "page", "quote", "sure"}
        if unknown:
            raise ValueError(f"{where}: unknown fields {sorted(unknown)}")
        value = entry.get("value")
        if value is not None and _number(value) is None:
            raise ValueError(f"{where}: value must be a number or null")
        if value is None:
            continue
        page = entry.get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValueError(f"{where}: page must be an integer of 1 "
                             "or more")
        if not isinstance(entry.get("quote"), str):
            raise ValueError(f"{where}: quote must be a string")
        if not isinstance(entry.get("sure"), bool):
            raise ValueError(f"{where}: sure must be true or false")


def extract_report(pdf_path: Path | str, keys: list[str], model,
                   consent=None,
                   cache_path: Path | str | None = None
                   ) -> dict[str, Any]:
    """Read the requested rates from the survey's published report.

    Every page goes to the injectable model adapter as a one-page PDF,
    split with the same page primitive the questionnaire steps use.
    The call is BILLABLE, so a typed consent comes first, in the
    pattern of question_index.py. ``consent`` is the ask seam the
    tests inject. Without the typed yes the step refuses politely,
    makes no model call and writes nothing. With ``cache_path`` the
    stored values land in the cache's report source.
    """
    import question_index  # noqa: PLC0415

    pdf_path = Path(pdf_path)
    for key in keys:
        if key not in REPORT_KEYS:
            raise ValueError(f"{key!r} is not a report key. The keys "
                             "are " + ", ".join(REPORT_KEYS) + ".")
    if not pdf_path.is_file() or pdf_path.suffix.lower() != ".pdf":
        return {"status": "bad_document", "sentence": (
            f"{pdf_path.name} is not a readable PDF. No model call "
            "was made.")}

    from pypdf import PdfReader  # noqa: PLC0415

    reader = PdfReader(str(pdf_path))
    total = len(reader.pages)
    lines = report_consent_lines(pdf_path, total, list(keys))
    if not _ask_report_consent(lines, consent):
        return {"status": "declined", "consent": lines,
                "sentence": "You said no. The step made no model call."}

    parts = question_index.page_parts(reader,
                                      list(range(1, total + 1)))
    packet = {
        "current_file_name": pdf_path.name,
        "extension": pdf_path.suffix,
        "payload_kind": question_index.KIND_PAGES,
        "total_pages": total,
        "page_selection": [part["page"] for part in parts],
        "requested_keys": list(keys),
        "notes": ["each attached file is one page of the survey "
                  "report, as a one-page PDF; return the requested "
                  "published rates with the page and a short quote"],
        "pages": parts,
    }
    try:
        outcome = model.classify(packet)
    except Exception as exc:  # noqa: BLE001 - transport, refusal, the cap
        return {"status": "failed", "consent": lines, "sentence": (
            f"the model call failed after the retries: {exc}. "
            "Nothing was written.")}
    if not getattr(outcome, "valid", False):
        return {"status": "failed", "consent": lines, "sentence": (
            "the answer did not fit the schema after the retries. "
            "Nothing was written.")}
    obj = outcome.obj
    try:
        validate_report_answer(obj, list(keys))
    except ValueError as exc:
        return {"status": "failed", "consent": lines, "sentence": (
            f"the answer did not fit the schema: {exc}. Nothing was "
            "written.")}

    values: dict[str, float | None] = {}
    receipts: dict[str, dict[str, Any]] = {}
    for key in keys:
        entry = (obj.get("values") or {}).get(key)
        if not isinstance(entry, dict):
            values[key] = None
            continue
        value = _number(entry.get("value"))
        values[key] = value
        if value is not None:
            receipts[key] = {"page": int(entry["page"]),
                             "quote": str(entry["quote"])[:QUOTE_CAP],
                             "sure": bool(entry["sure"])}
    report = {"file": pdf_path.name, "values": values,
              "receipts": receipts}
    result = {"status": "extracted", "consent": lines,
              "report": report}

    if cache_path is not None:
        cache = read_cache(cache_path)
        if cache is None:
            result["status"] = "no_cache"
            result["sentence"] = (
                "no benchmarks.json exists yet; run build_cache first. "
                "The extracted values are in this result and were not "
                "saved.")
            return result
        cache.setdefault("sources", {})["report"] = report
        _write_json(cache, Path(cache_path))
        result["path"] = Path(cache_path)
    return result


# ---------------------------------------------------------------------------
# the block and its allow-list gate
# ---------------------------------------------------------------------------


def clean_benchmark(found: Any) -> dict[str, Any]:
    """One BENCHMARK block as a writer or a renderer may use it.

    The gate, in the pattern of enumeration.py: a row whose label is
    not the ROW_DEFINITIONS label of its id is dropped, and a value
    that is not a number becomes None. The breach mark is recomputed
    from the cleaned values and the band, so the screen never carries
    an unjustified mark. The note passes only as the one known
    sentence.
    """
    if not isinstance(found, dict):
        return {"rows": [], "band": BAND, "note": None}
    band = _number(found.get("band"))
    if band is None or band <= 0:
        band = BAND
    rows: list[dict[str, Any]] = []
    for row in found.get("rows") or []:
        if not isinstance(row, dict):
            continue
        definition = ROW_DEFINITIONS.get(row.get("id"))
        if definition is None or row.get("label") != definition["label"]:
            continue
        ours = _round1(row.get("ours"))
        held = {"id": row["id"], "label": definition["label"],
                "ours": ours,
                "wdi": _round1(row.get("wdi")),
                "ilostat": _round1(row.get("ilostat")),
                "report": _round1(row.get("report"))}
        held["breach"] = bool(_breaches(held, band))
        rows.append(held)
    note = found.get("note")
    return {"rows": rows, "band": band,
            "note": note if note == BLOCK_NOTE else None}


def _breaches(row: dict[str, Any], band: float) -> list[tuple[str, float]]:
    """The sources this row breaches against: (name, value) pairs.
    A breach exists only on a numeric pair, over the band."""
    ours = row.get("ours")
    if ours is None:
        return []
    found = []
    for name, key in (("WDI", "wdi"), ("ILOSTAT", "ilostat"),
                      ("report", "report")):
        value = row.get(key)
        if value is not None and abs(ours - value) > band + 1e-9:
            found.append((name, value))
    return found


def attach_benchmark(card: dict, cache: dict,
                     rows: dict[str, Any] | list[str]) -> dict:
    """The card with its BENCHMARK block attached. Pure: no file, no
    network, and the given card is not changed.

    ``cache`` is the benchmarks.json content, as ``read_cache``
    returns it. ``rows`` is the mapping ``ours_numbers`` returns, the
    row id to the weighted "ours" value; a plain list of row ids
    attaches the block with the "ours" column empty. Each breached
    row appends one checker flag whose text states the numbers only,
    and any breach sets the checker verdict to "flag", so the card
    takes the existing FLAG key row. Approval stays possible: the
    approve key overrides the open flag.
    """
    if isinstance(rows, list):
        rows = {row_id: None for row_id in rows}
    band = _number((cache or {}).get("band"))
    if band is None or band <= 0:
        band = BAND
    sources = (cache or {}).get("sources") or {}
    wdi_values = (sources.get("wdi") or {}).get("values") or {}
    ilostat_source = sources.get("ilostat") or {}
    ilostat_values = ilostat_source.get("values") or {}
    report_values = (sources.get("report") or {}).get("values") or {}

    built: list[dict[str, Any]] = []
    noted = False
    for row_id, definition in ROW_DEFINITIONS.items():
        if row_id not in rows:
            continue
        row = {"id": row_id, "label": definition["label"],
               "ours": _round1(rows.get(row_id)),
               "wdi": (_round1(wdi_values.get(definition["wdi"]))
                       if definition["wdi"] else None),
               "ilostat": (_round1(ilostat_values.get(row_id))
                           if definition["ilostat"] else None),
               "report": (_round1(report_values.get(definition["report"]))
                          if definition["report"] else None),
               "breach": False}
        series = definition["ilostat"]
        if series and series["kind"] == "counts" \
                and row["ilostat"] is not None:
            noted = True
        built.append(row)

    block = clean_benchmark({"rows": built, "band": band,
                             "note": BLOCK_NOTE if noted else None})
    out = deepcopy(card)
    out["benchmark"] = block
    flags = []
    for row in block["rows"]:
        breaches = _breaches(row, block["band"])
        if not breaches:
            continue
        said = " / ".join(f"{name} {value:.1f}"
                          for name, value in breaches)
        flags.append({"kind": "benchmark",
                      "text": f"{row['label']}: ours {row['ours']:.1f} "
                              f"vs {said}, band {block['band']:g}"})
    if flags:
        checker = out.get("checker")
        if not isinstance(checker, dict):
            checker = {"verdict": "not_run", "flags": []}
        checker = {**checker,
                   "flags": list(checker.get("flags") or []) + flags,
                   "verdict": "flag"}
        out["checker"] = checker
    return out


# ---------------------------------------------------------------------------
# the pipeline attach: the save hook and the benchmark sweep
# ---------------------------------------------------------------------------

# The one weight column of the harmonized frame. The weight card
# creates it; a frame without it cannot compute a weighted "ours".
WEIGHT_COLUMN = "weight"

# The harmonized variables every block's measures can depend on. The
# dependency map on a block records these plus the card's own
# variable, and the sweep refreshes a block when any of them changes.
DEPENDENCY_VARIABLES = ("age", "lstatus", "male", "weight")

# The columns each row's measure needs beyond age, lstatus and the
# weight. "sector" stands for industrycat4 or industrycat10.
_ROW_COLUMNS: dict[str, tuple[str, ...]] = {
    "employment_rate": (),
    "employment_rate_male": ("male",),
    "employment_rate_female": ("male",),
    "unemployment_rate": (),
    "unemployment_rate_male": ("male",),
    "unemployment_rate_female": ("male",),
    "share_agriculture": ("sector",),
    "share_industry": ("sector",),
    "share_services": ("sector",),
    "share_paid_employee": ("empstat",),
    "share_employer": ("empstat",),
    "share_self_employed": ("empstat",),
    "share_non_paid": ("empstat",),
    "share_public_sector": ("ocusec",),
}


def file_sha256(path: Path | str) -> str:
    """The hex digest of the file's bytes. The block records it as
    the cache fingerprint."""
    import hashlib  # noqa: PLC0415

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def declared_rows(variable: str, gld_schema: Path | str | None
                  ) -> list[str]:
    """The declared row ids of the variable's VAR page under the GLD
    schema folder. A missing folder or page declares nothing."""
    if not gld_schema or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*",
                                          str(variable or "")):
        return []
    root = Path(gld_schema)
    if not root.is_dir():
        return []
    hits = sorted(root.rglob(f"VAR-{variable}.md"))
    return page_rows(hits[0]) if hits else []


def _missing_columns(rows: list[str], columns: set[str]) -> list[str]:
    missing = {name for name in ("age", "lstatus", WEIGHT_COLUMN)
               if name not in columns}
    sector = False
    for row_id in rows:
        for need in _ROW_COLUMNS.get(row_id, ()):
            if need == "sector":
                sector = True
            elif need not in columns:
                missing.add(need)
    if sector and "industrycat4" not in columns \
            and "industrycat10" not in columns:
        missing.add("industrycat10 or industrycat4")
    return sorted(missing)


def _dependency_map(card: dict, cards_dir: Path | str) -> dict[str, str]:
    """{variable: coding fingerprint} for the card's own variable and
    every dependency variable that has a card file. The fingerprint
    covers the coding members only, so a review stamp or a benchmark
    refresh on a dependency never makes a block stale."""
    import revisions  # noqa: PLC0415

    variable = str(card.get("variable") or "")
    held: dict[str, str] = {}
    for name in sorted({*DEPENDENCY_VARIABLES, variable}):
        if name == variable:
            held[name] = revisions.coding_fingerprint(card)
            continue
        path = Path(cards_dir) / (name + ".json")
        if not path.is_file():
            continue
        try:
            sibling = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(sibling, dict):
            held[name] = revisions.coding_fingerprint(sibling)
    return held


def _without_benchmark_flags(card: dict) -> dict:
    """The card with its prior benchmark flags removed, on a copy, so
    a refresh never stacks a second copy of the same flag."""
    out = deepcopy(card)
    checker = out.get("checker")
    if not isinstance(checker, dict):
        return out
    flags = [flag for flag in checker.get("flags") or []
             if not (isinstance(flag, dict)
                     and flag.get("kind") == "benchmark")]
    checker["flags"] = flags
    if not flags and checker.get("verdict") == "flag":
        checker["verdict"] = "ok"
    return out


def _block_stale(card: dict, cache_sha: str,
                 cards_dir: Path | str) -> bool:
    block = card.get("benchmark")
    if not isinstance(block, dict):
        return True
    if block.get("cache_sha256") != cache_sha:
        return True
    return block.get("upstream") != _dependency_map(card, cards_dir)


def attach_if_declared(card: dict, survey_dir: Path | str,
                       cards_dir: Path | str, frame, *,
                       gld_schema: Path | str | None = None,
                       rows: list[str] | None = None,
                       cache: dict[str, Any] | None = None
                       ) -> tuple[dict, str]:
    """The card with its block attached by code, and the status.

    The status is "attached", "no_declaration", "no_cache", or
    "missing_columns: <names>". ``rows`` overrides the page lookup
    when the caller already holds the declaration, as the variable
    session does through its brief. ``frame`` is the execution frame
    that carries the replayed harmonized columns. No network call
    happens here; a missing cache file is the status "no_cache". An
    unreadable cache raises ValueError, so the caller can warn.
    """
    if rows is None:
        rows = declared_rows(str(card.get("variable") or ""), gld_schema)
    rows = [row_id for row_id in rows if row_id in ROW_DEFINITIONS]
    if not rows:
        return card, "no_declaration"
    file = cache_path(survey_dir)
    if cache is None:
        if not file.is_file():
            return card, "no_cache"
        cache = read_cache(file)
    columns = {str(name) for name in frame.columns}
    missing = _missing_columns(rows, columns)
    if missing:
        return card, "missing_columns: " + ", ".join(missing)
    ours = ours_numbers(frame, WEIGHT_COLUMN, rows)
    out = attach_benchmark(_without_benchmark_flags(card), cache, ours)
    out["benchmark"]["cache_sha256"] = file_sha256(file)
    out["benchmark"]["upstream"] = _dependency_map(out, cards_dir)
    out.pop("benchmark_status", None)
    return out, "attached"


def _replayed_frame(survey_dir: Path | str, cards_dir: Path | str):
    """The execution frame with every current card replayed, through
    the option-b loader."""
    import execution_context as execution_mod  # noqa: PLC0415

    context = execution_mod.load(Path(survey_dir), cards_dir=cards_dir)
    return context.reader.frame(execution_mod.DATASET)


def sweep_section(survey_dir: Path | str, gld_schema: Path | str,
                  section: str, *, cards_dir: Path | str | None = None,
                  loader=None) -> dict[str, Any]:
    """Fill the holes and refresh the stale blocks of one section.

    For every current card of the section whose page declares rows:
    a card without a block gets one, and a card whose block is stale
    gets a fresh one. Stale means the cache file's fingerprint or the
    dependency map differs from the block's record. Saves go through
    revisions.save_current. Without a cache file the sweep does
    nothing. ``loader`` builds the frame; the default replays the
    current cards through the execution loader. An unreadable cache
    raises ValueError, so the caller can warn and continue.
    """
    import revisions  # noqa: PLC0415

    survey_dir = Path(survey_dir)
    if cards_dir is None:
        import execution_context as execution_mod  # noqa: PLC0415
        cards_dir = execution_mod.default_paths(survey_dir)["cards_dir"]
    cards_dir = Path(cards_dir)
    report: dict[str, Any] = {"section": str(section), "attached": [],
                              "refreshed": [], "skipped": {}}
    file = cache_path(survey_dir)
    if not file.is_file():
        return report
    cache = read_cache(file)
    cache_sha = file_sha256(file)
    cards = [card for card in revisions.load_current(cards_dir)
             if str(card.get("section") or "") == str(section)]
    todo: list[tuple[dict, list[str], str]] = []
    for card in cards:
        rows = declared_rows(str(card.get("variable") or ""), gld_schema)
        if not rows:
            continue
        if not isinstance(card.get("benchmark"), dict):
            todo.append((card, rows, "attached"))
        elif _block_stale(card, cache_sha, cards_dir):
            todo.append((card, rows, "refreshed"))
    if not todo:
        return report
    frame = (loader() if loader is not None
             else _replayed_frame(survey_dir, cards_dir))
    for card, rows, kind in todo:
        out, status = attach_if_declared(card, survey_dir, cards_dir,
                                         frame, rows=rows, cache=cache)
        name = str(card.get("variable") or "")
        if status == "attached":
            revisions.save_current(out, cards_dir)
            report[kind].append(name)
        else:
            report["skipped"][name] = status
    return report


def card_states(cache_file: Path | str, cards_dir: Path | str,
                gld_schema: Path | str, cards: list[dict]
                ) -> dict[str, int]:
    """The D6 counts: how many current cards declare rows, and how
    many carry a fresh block. Read-only."""
    cache_file = Path(cache_file)
    cache_sha = file_sha256(cache_file) if cache_file.is_file() else None
    declared = attached = 0
    for card in cards:
        rows = declared_rows(str(card.get("variable") or ""), gld_schema)
        if not rows:
            continue
        declared += 1
        if cache_sha is not None \
                and not _block_stale(card, cache_sha, cards_dir):
            attached += 1
    return {"declared": declared, "attached": attached}


def _context_identity(survey_root: Path | str) -> tuple[str, str]:
    """The country and the year from the saved survey context."""
    import question_index  # noqa: PLC0415

    path = (question_index.harmonization_folder(survey_root)
            / "survey_context.json")
    try:
        context = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(
            f"the survey context {path} is not readable: {exc}. Run "
            "survey_context.py first; nothing was fetched.") from exc
    country = str(context.get("country") or "").strip()
    year = str(context.get("year") or "").strip()
    if not country or not year:
        raise ValueError(
            f"the survey context {path} names no country or year. "
            "Fill it before the fetch; nothing was fetched.")
    return country, year


def fetch_result_lines(result: dict[str, Any], screen: Any, *,
                       seconds: float | None = None) -> None:
    """The one result line of the fetch, in the words of the mock.

    "✓ benchmark rates: WDI 9 of 9 · ILOSTAT 11 of 11 · 0:09". A fetch
    whose web requests all failed gets the yellow line of section
    14.6; the run goes on, and the cards show a dash.
    """
    import child_screen  # noqa: PLC0415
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
    screen.dim("The cards show a dash in the benchmark columns. The next "
               "run tries again.", 4)


def main(argv: list[str] | None = None, *, opener=None,
         ask=None) -> int:
    """The fetch CLI: one consented web fetch into the survey's cache.

    The country and the year come from the saved survey context, so
    the caller passes only the folder. ``--yes`` is the consent of a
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
