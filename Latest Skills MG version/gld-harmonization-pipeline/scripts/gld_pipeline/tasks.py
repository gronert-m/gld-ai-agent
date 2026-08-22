from __future__ import annotations

from pathlib import Path
from typing import Any

from jsonschema import validate

from . import outcomes
from .common import atomic_json, file_record, load_json, sha256_json


def task_id_for(stage: str, task_kind: str, fingerprint: str) -> str:
    """The one place a task id is spelled, so a caller can ask what it *would* be."""
    return f"{stage}_{task_kind}_{fingerprint[:16]}"


def create_task(
    stage: str, task_kind: str, objective: str, instruction_paths: list[Path],
    input_paths: list[Path], response_schema: Path, task_dir: Path, fingerprint: str,
) -> tuple[dict[str, Any], Path, Path]:
    task_id = task_id_for(stage, task_kind, fingerprint)
    response_path = task_dir / f"{task_id}_response.json"
    task_path = task_dir / f"{task_id}.json"
    task = {
        "schema_version": "gld-agent-task-1.0",
        "task_id": task_id,
        "stage": stage,
        "task_kind": task_kind,
        "objective": objective,
        "instructions": [file_record(path) for path in instruction_paths],
        "inputs": [file_record(path) for path in input_paths],
        "response_path": str(response_path.resolve()),
        "response_schema": str(response_schema.resolve()),
    }
    task_schema = load_json(Path(__file__).resolve().parents[2] / "references" / "agent_task.schema.json")
    validate(instance=task, schema=task_schema)
    task_dir.mkdir(parents=True, exist_ok=True)
    atomic_json(task_path, task)
    return task, task_path, response_path


def load_response(task: dict[str, Any], response_path: Path, schema_path: Path) -> dict[str, Any] | None:
    if not response_path.is_file():
        return None
    response = load_json(response_path)
    schema = load_json(schema_path)
    validate(instance=response, schema=schema)
    if response.get("task_id") != task["task_id"]:
        raise outcomes.pipeline_error(
            "Agent response task_id does not match the current task: response says "
            f"{response.get('task_id')!r}, task is {task['task_id']!r}.",
            "contract", "task_id_mismatch",
            response_task_id=response.get("task_id"), expected_task_id=task["task_id"],
        )
    drift = outcomes.drift_rows(task)
    if drift:
        roles = {row["role"] for row in drift}
        raise outcomes.pipeline_error(
            "An agent task input or instruction file changed after the task was created: "
            + ", ".join(row["path"] for row in drift),
            "contract", "instruction_drift" if roles == {"instruction"} else "input_drift",
            drift=drift,
        )
    return response


def task_fingerprint(stage: str, intake_fingerprint: str, paths: list[Path]) -> str:
    return sha256_json({
        "stage": stage,
        "intake": intake_fingerprint,
        "files": [file_record(path) for path in paths],
    })
