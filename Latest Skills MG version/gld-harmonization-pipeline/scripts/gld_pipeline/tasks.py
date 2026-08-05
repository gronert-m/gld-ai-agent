from __future__ import annotations

from pathlib import Path
from typing import Any

from jsonschema import validate

from .common import PipelineError, atomic_json, file_record, load_json, sha256_json


def create_task(
    stage: str, task_kind: str, objective: str, instruction_paths: list[Path],
    input_paths: list[Path], response_schema: Path, task_dir: Path, fingerprint: str,
) -> tuple[dict[str, Any], Path, Path]:
    task_id = f"{stage}_{task_kind}_{fingerprint[:16]}"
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
        raise PipelineError("Agent response task_id does not match the current task.")
    current_inputs = [file_record(Path(item["path"])) for item in task["inputs"]]
    current_instructions = [file_record(Path(item["path"])) for item in task["instructions"]]
    if current_inputs != task["inputs"] or current_instructions != task["instructions"]:
        raise PipelineError("An agent task input or instruction file changed after the task was created.")
    return response


def task_fingerprint(stage: str, intake_fingerprint: str, paths: list[Path]) -> str:
    return sha256_json({
        "stage": stage,
        "intake": intake_fingerprint,
        "files": [file_record(path) for path in paths],
    })
