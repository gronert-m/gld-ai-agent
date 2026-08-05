#!/usr/bin/env python3
"""
Check candidate GLD survey weights against WDI population benchmarks.

Input is a small CSV extract produced after the survey data have already been
loaded and assembled by the upstream process. The CSV should contain the
candidate weight columns needed for this check. A recommended location is:

  <...>_GLD/Work/2 - Identification/weights/intermediate/weights_check_input.csv

Each --weight-spec tells the script how to test one raw survey variable:

  raw_variable:target:scale_divisor[:logic]

where:
  raw_variable    column in the CSV extract
  target          GLD target: weight, weight_q, or weight_m
  scale_divisor   number to divide the raw value by before summing
  logic           optional: direct, documentation, or deduced

Examples:
  wgt:weight:1:direct
  wgt_q:weight_q:1:direct
  wgt_q:weight:4:documentation

The last example tests raw variable wgt_q as annual GLD weight by summing
wgt_q / 4, for example when four quarterly files are stacked. WDI comparators
are fetched from the World Bank API.
"""

from __future__ import annotations

import argparse
import csv
import json
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


TOTAL_POP = "SP.POP.TOTL"
SHARE_0014 = "SP.POP.0014.TO.ZS"
VALID_TARGETS = {"weight", "weight_q", "weight_m"}
VALID_LOGIC = {"direct", "documentation", "deduced"}
MISSING = {"", ".", "nan", "none", "missing"}


@dataclass
class WeightSpec:
    raw_variable: str
    target: str
    scale_divisor: float
    logic: str


@dataclass
class WeightResult:
    raw_variable: str
    target: str
    logic: str
    scale_divisor: float
    nonmissing_records: int
    expanded_population: float
    period_sums: list[dict[str, object]]
    comparison_applicable: bool
    pct_diff_wdi_total: float | None
    pct_diff_wdi_15plus: float | None
    closer_to: str
    note: str


def clean_value(value: object) -> str:
    if value is None:
        return ""
    text = str(value).strip()
    if text.lower() in MISSING:
        return ""
    return text.replace(",", "")


def parse_number(value: object) -> float | None:
    text = clean_value(value)
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_weight_spec(text: str) -> WeightSpec:
    parts = text.split(":")
    if len(parts) not in {3, 4}:
        raise ValueError("--weight-spec must be raw_variable:target:scale_divisor[:logic]")
    raw_variable, target, divisor_text = parts[:3]
    logic = parts[3] if len(parts) == 4 else "direct"
    if target not in VALID_TARGETS:
        raise ValueError(f"Invalid target '{target}'. Expected one of {sorted(VALID_TARGETS)}")
    if logic not in VALID_LOGIC:
        raise ValueError(f"Invalid logic '{logic}'. Expected one of {sorted(VALID_LOGIC)}")
    divisor = float(divisor_text)
    if divisor <= 0:
        raise ValueError("scale_divisor must be positive")
    return WeightSpec(raw_variable=raw_variable, target=target, scale_divisor=divisor, logic=logic)


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def pct_diff(value: float, benchmark: float | None) -> float | None:
    if benchmark is None or benchmark == 0:
        return None
    return round(100.0 * (value - benchmark) / benchmark, 2)


def closer_to(value: float, total: float | None, pop_15plus: float | None) -> str:
    distances: list[tuple[str, float]] = []
    if total is not None:
        distances.append(("wdi_total", abs(value - total)))
    if pop_15plus is not None:
        distances.append(("wdi_15plus", abs(value - pop_15plus)))
    if not distances:
        return "unknown"
    distances.sort(key=lambda item: item[1])
    if len(distances) > 1 and distances[0][1] == distances[1][1]:
        return "unclear"
    return distances[0][0]


def numeric_or_none(value: object) -> float | None:
    return value if isinstance(value, (int, float)) else None


def in_universe(row: dict[str, str], column: str | None, minimum: float | None, maximum: float | None) -> bool:
    if not column:
        return True
    value = parse_number(row.get(column))
    if value is None:
        return False
    return (minimum is None or value >= minimum) and (maximum is None or value <= maximum)


def check_weight(
    rows: list[dict[str, str]],
    spec: WeightSpec,
    wdi: dict[str, object],
    period_column: str | None,
    universe_column: str | None,
    universe_min: float | None,
    universe_max: float | None,
    comparison_applicable: bool,
) -> WeightResult:
    if rows and spec.raw_variable not in rows[0]:
        raise ValueError(f"Input CSV missing weight column: {spec.raw_variable}")
    total = 0.0
    nonmissing = 0
    by_period: dict[str, dict[str, float | int]] = {}
    for row in rows:
        if not in_universe(row, universe_column, universe_min, universe_max):
            continue
        value = parse_number(row.get(spec.raw_variable))
        if value is None:
            continue
        nonmissing += 1
        total += value / spec.scale_divisor
        if period_column:
            period = clean_value(row.get(period_column)) or "missing"
            group = by_period.setdefault(period, {"nonmissing_records": 0, "expanded_population": 0.0})
            group["nonmissing_records"] += 1
            group["expanded_population"] += value / spec.scale_divisor

    expanded = round(total, 3)
    wdi_total = numeric_or_none(wdi.get("total_population"))
    wdi_15plus = numeric_or_none(wdi.get("population_15plus"))
    period_sums = [
        {"period": period, "nonmissing_records": values["nonmissing_records"],
         "expanded_population": round(float(values["expanded_population"]), 3)}
        for period, values in sorted(by_period.items())
    ]
    return WeightResult(
        raw_variable=spec.raw_variable,
        target=spec.target,
        logic=spec.logic,
        scale_divisor=spec.scale_divisor,
        nonmissing_records=nonmissing,
        expanded_population=expanded,
        period_sums=period_sums,
        comparison_applicable=comparison_applicable,
        pct_diff_wdi_total=pct_diff(expanded, wdi_total) if comparison_applicable else None,
        pct_diff_wdi_15plus=pct_diff(expanded, wdi_15plus) if comparison_applicable else None,
        closer_to=closer_to(expanded, wdi_total, wdi_15plus) if comparison_applicable else "not_applicable",
        note="",
    )


def fetch_wdi_value(country: str, indicator: str, year: int) -> float | None:
    params = urllib.parse.urlencode({"format": "json", "date": str(year), "per_page": "1"})
    url = f"https://api.worldbank.org/v2/country/{country}/indicator/{indicator}?{params}"
    with urllib.request.urlopen(url, timeout=30) as response:
        payload: Any = json.loads(response.read().decode("utf-8"))
    if not isinstance(payload, list) or len(payload) < 2 or not payload[1]:
        return None
    value = payload[1][0].get("value")
    return float(value) if value is not None else None


def build_wdi(country: str, year: int) -> dict[str, object]:
    total = fetch_wdi_value(country, TOTAL_POP, year)
    share_0014 = fetch_wdi_value(country, SHARE_0014, year)
    pop_15plus = None
    if total is not None and share_0014 is not None:
        pop_15plus = total * (1 - share_0014 / 100.0)
    return {
        "country": country,
        "year": year,
        "total_population": round(total, 3) if total is not None else None,
        "share_population_0_14": round(share_0014, 6) if share_0014 is not None else None,
        "population_15plus": round(pop_15plus, 3) if pop_15plus is not None else None,
        "source": "World Bank WDI API",
        "indicators": [TOTAL_POP, SHARE_0014],
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare candidate survey weight sums to WDI population benchmarks.")
    parser.add_argument(
        "--input-csv",
        required=True,
        type=Path,
        help="CSV extract from the already-loaded survey data, containing candidate weight columns.",
    )
    parser.add_argument("--country-code", required=True, help="World Bank country code, usually ISO3.")
    parser.add_argument("--year", required=True, type=int)
    parser.add_argument("--period-column", help="Optional month, quarter, wave, or visit column for separate sums.")
    parser.add_argument("--universe-column", help="Optional numeric column used to restrict the comparison universe.")
    parser.add_argument("--universe-min", type=float)
    parser.add_argument("--universe-max", type=float)
    parser.add_argument(
        "--weight-purpose",
        default="cross_sectional",
        choices=["cross_sectional", "panel", "gross_flow", "longitudinal", "household", "person", "unclear"],
        help="Documented purpose. WDI comparison is disabled for panel, gross-flow, longitudinal, and unclear weights.",
    )
    parser.add_argument(
        "--weight-spec",
        required=True,
        action="append",
        help=(
            "Mapping to test, formatted raw_variable:target:scale_divisor[:logic]. "
            "Example: wgt_q:weight:4:documentation divides wgt_q by 4 before summing it as annual weight."
        ),
    )
    parser.add_argument("--out-json", required=True, type=Path)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    specs = [parse_weight_spec(item) for item in args.weight_spec]
    rows = read_rows(args.input_csv)
    wdi = build_wdi(args.country_code, args.year)
    comparison_applicable = args.weight_purpose not in {"panel", "gross_flow", "longitudinal", "unclear"}
    results = [
        check_weight(
            rows, spec, wdi, args.period_column, args.universe_column,
            args.universe_min, args.universe_max, comparison_applicable,
        )
        for spec in specs
    ]
    output = {
        "input_csv": str(args.input_csv),
        "weight_purpose": args.weight_purpose,
        "period_column": args.period_column,
        "universe": {"column": args.universe_column, "minimum": args.universe_min, "maximum": args.universe_max},
        "wdi": wdi,
        "weights": [asdict(result) for result in results],
    }
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(output, indent=2), encoding="utf-8")
    for result in results:
        print(
            f"{result.raw_variable} -> {result.target}: sum = {result.expanded_population}; "
            f"closer_to = {result.closer_to}"
        )
    print(f"WDI total population: {wdi['total_population']}")
    print(f"WDI 15+ population: {wdi['population_15plus']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

