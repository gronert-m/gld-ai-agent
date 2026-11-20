from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd
from jsonschema import validate


def validate_packet(summary_path: Path) -> dict:
    payload = json.loads(summary_path.read_text(encoding="utf-8-sig"))
    schema = json.loads((Path(__file__).resolve().parents[1] / "references" / "pipeline_output.schema.json").read_text(encoding="utf-8"))
    validate(instance=payload, schema=schema)
    required = {"summary_json", "report_md", "workbook"}
    if set(payload["outputs"]) != required:
        raise ValueError("Pipeline output inventory does not match the contract.")
    for path in payload["outputs"].values():
        if not Path(path).is_file():
            raise FileNotFoundError(path)
    with pd.ExcelFile(payload["outputs"]["workbook"]) as workbook:
        if set(workbook.sheet_names) != {"stages", "findings"}:
            raise ValueError("Final review workbook sheets do not match the contract.")
    if payload["status"] == "action_required":
        raise ValueError("An action-required state is not a finalized review packet.")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate a finalized GLD Steps 3-6 packet.")
    parser.add_argument("summary_json", type=Path)
    args = parser.parse_args()
    validate_packet(args.summary_json)
    print("Pipeline output packet is valid.")


if __name__ == "__main__":
    main()
