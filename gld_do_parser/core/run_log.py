"""Create machine-readable logs for each pipeline execution."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo


def write_run_log(project_root: Path, phase: str, status: str, *, inputs: dict[str, Any], outputs: list[str], metrics: dict[str, Any], error: str | None = None, run_id: str | None = None) -> Path:
    now = datetime.now(ZoneInfo("America/New_York"))
    log_run_id = run_id or f"{phase}_{now.strftime('%Y%m%dT%H%M%S%f_%Z')}"
    log_dir = project_root / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "run_id": log_run_id,
        "timestamp_utc": now.astimezone(timezone.utc).isoformat(),
        "phase": phase,
        "status": status,
        "inputs": inputs,
        "outputs": outputs,
        "metrics": metrics,
    }
    if error:
        payload["error"] = error
    path = log_dir / f"{log_run_id}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path
