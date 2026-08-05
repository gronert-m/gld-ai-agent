from __future__ import annotations

from typing import Any

import requests


def fetch_world_bank_cpi(countrycode: str, timeout: float = 20.0) -> tuple[dict[int, float], dict[str, Any]]:
    url = (
        f"https://api.worldbank.org/v2/country/{countrycode}/indicator/"
        "FP.CPI.TOTL?per_page=1000&format=json"
    )
    event: dict[str, Any] = {
        "source": "World Bank API",
        "series": "FP.CPI.TOTL",
        "status": "not_accessible",
        "detail": "",
        "url": url,
    }
    try:
        response = requests.get(url, timeout=timeout)
        response.raise_for_status()
        payload = response.json()
        rows = payload[1] if isinstance(payload, list) and len(payload) > 1 else []
        values = {
            int(row["date"]): float(row["value"])
            for row in rows
            if row.get("date") and row.get("value") is not None and float(row["value"]) > 0
        }
        if not values:
            event["detail"] = "The API returned no positive CPI observations."
            return {}, event
        event["status"] = "passed"
        event["detail"] = f"Retrieved {len(values)} annual CPI observations."
        return values, event
    except Exception as exc:
        event["detail"] = f"{type(exc).__name__}: {exc}"
        return {}, event

