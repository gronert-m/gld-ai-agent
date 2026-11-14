"""The real ILOSTAT answers of GEO 2024 for the count tables, as fixtures.

Added (2026-10-25, benchmark counts). The six CSV files in
fixtures/ilostat_geo_2024 are the public ILOSTAT answers (type=code) that
the spec gld-designs/benchmark-counts/SPEC.md names: the four lstatus count
series, POP_XWAP_SEX_AGE_EDU_NB_A (ilo_edu.csv) and EMP_TEMP_SEX_STE_NB_A
(ilo_ste.csv). Each file holds every sex and age group of its series, as an
answer with no filter. ``Opener`` answers a request of the fetch as the API
does: it keeps the rows of the sex, classif1 and classif2 of the URL. It
makes no network call.

CHANGED (2026-11-14, industry counts): ilo_eco.csv in both folders is the
public answer of the industry series in code form, with the broad sectors
and the ISIC sections. fixtures/ilostat_gha_2025 holds the GHA copy.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

FOLDER = Path(__file__).resolve().parent / "fixtures" / "ilostat_geo_2024"
FILES = {
    "EMP_TEMP_SEX_AGE_NB_A": "ilo_EMP_TEMP_SEX_AGE_NB_A.csv",
    "UNE_TUNE_SEX_AGE_NB_A": "ilo_UNE_TUNE_SEX_AGE_NB_A.csv",
    "EAP_TEAP_SEX_AGE_NB_A": "ilo_EAP_TEAP_SEX_AGE_NB_A.csv",
    "POP_XWAP_SEX_AGE_NB_A": "ilo_POP_XWAP_SEX_AGE_NB_A.csv",
    "POP_XWAP_SEX_AGE_EDU_NB_A": "ilo_edu.csv",
    "EMP_TEMP_SEX_STE_NB_A": "ilo_ste.csv",
    "EMP_TEMP_SEX_ECO_NB_A": "ilo_eco.csv",
}
FILTERS = ("sex", "classif1", "classif2")
EMPTY = '"ref_area","source","indicator","sex","classif1","time","obs_value"\n'


def rows(series_id: str) -> list[dict[str, str]]:
    """Every row of the fixture of one series."""
    text = (FOLDER / FILES[series_id]).read_text(encoding="utf-8-sig")
    return list(csv.DictReader(io.StringIO(text)))


def answer(series_id: str, query: dict[str, str] | None = None,
           extra: list[dict[str, str]] | None = None) -> str:
    """The CSV answer of one request: the rows of the filters of ``query``,
    with a BOM, as the API answers. ``extra`` adds rows (an invented level);
    an extra row takes the place of a row of the same sex, groups and year."""
    def same(row: dict[str, str]) -> tuple:
        return tuple(row.get(name) for name in (*FILTERS, "time"))

    held = {same(row) for row in extra or []}
    found = [row for row in rows(series_id) if same(row) not in held] + list(extra or [])
    query = query or {}
    kept = [row for row in found
            if all(query.get(name) in (None, row.get(name)) for name in FILTERS)]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows(series_id)[0]),
                            quoting=csv.QUOTE_ALL, extrasaction="ignore")
    writer.writeheader()
    for row in kept:
        writer.writerow(row)
    return "﻿" + buffer.getvalue()


class Opener:
    """The fake web of the fetch. ILOSTAT answers from the fixtures; a series
    with no fixture answers with no row. WDI answers ``wdi`` ({id: [(year,
    value)]}), or no value. ``extra`` adds rows to a series ({id: [row]})."""

    def __init__(self, *, wdi: dict[str, Any] | None = None,
                 extra: dict[str, list[dict[str, str]]] | None = None) -> None:
        self.wdi = dict(wdi or {})
        self.extra = dict(extra or {})
        self.urls: list[str] = []

    def __call__(self, url: str) -> str:
        self.urls.append(url)
        if "api.worldbank.org" in url:
            asked = url.split("/indicator/", 1)[1].split("?", 1)[0].split(";")
            return json.dumps([{"page": 1}, [
                {"indicator": {"id": ind}, "date": str(year), "value": value}
                for ind in asked for year, value in self.wdi.get(ind, [])]])
        if "rplumber.ilo.org/data/indicator/" in url:
            query = {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}
            if query["id"] not in FILES:
                return EMPTY
            return answer(query["id"], query, self.extra.get(query["id"]))
        raise AssertionError(f"unexpected URL: {url}")
