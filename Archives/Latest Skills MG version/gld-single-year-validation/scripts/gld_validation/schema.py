from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if value in {"true", "True"}:
        return True
    if value in {"false", "False"}:
        return False
    if value.startswith("[") and value.endswith("]"):
        inner = value[1:-1].strip()
        if not inner:
            return []
        out = []
        for part in inner.split(","):
            out.append(_parse_scalar(part))
        return out
    try:
        if "." in value:
            return float(value)
        return int(value)
    except ValueError:
        return value.strip('"').strip("'")


def load_simple_yaml(path: Path) -> dict[str, Any]:
    """Load the limited YAML subset used by the scaffold without requiring PyYAML."""
    text = path.read_text(encoding="utf-8")
    try:
        return json.loads(text)
    except Exception:
        pass

    try:
        import yaml  # type: ignore

        return yaml.safe_load(text)
    except Exception:
        pass

    # Minimal fallback parser for references/gld_schema_seed.yaml shape.
    data: dict[str, Any] = {}
    current_section: str | None = None
    current_var: str | None = None
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#") or raw.strip().startswith(">"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        line = raw.strip()
        if indent == 0 and ":" in line:
            key, value = line.split(":", 1)
            if value.strip():
                data[key] = _parse_scalar(value)
                current_section = None
            else:
                data[key] = {}
                current_section = key
            current_var = None
        elif current_section == "variables" and indent == 2 and line.endswith(":"):
            current_var = line[:-1]
            data["variables"][current_var] = {}
        elif current_section == "variables" and current_var and indent >= 4 and ":" in line:
            key, value = line.split(":", 1)
            data["variables"][current_var][key] = _parse_scalar(value)
    return data


def schema_variables(schema: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return schema.get("variables", {})


def extract_template_variables(template_text: str) -> list[str]:
    variables = re.findall(r"\*<_([A-Za-z0-9_]+)_>", template_text)
    return [v for v in variables if not v.startswith("%")]


def extract_final_keep_order(template_text: str) -> list[str]:
    marker = "*<_% KEEP VARIABLES - ALL_>"
    marker_pos = template_text.find(marker)
    if marker_pos < 0:
        return []
    after_marker = template_text[marker_pos + len(marker):]
    match = re.search(r"^\s*keep\s+(.+)$", after_marker, re.M)
    if not match:
        return []
    return re.sub(r"\s+", " ", match.group(1)).strip().split()


def infer_type_from_gen_line(block: str) -> str | None:
    for line in block.splitlines():
        stripped = line.strip()
        if stripped.startswith("gen "):
            if re.search(r"\bstr\d*\b", stripped):
                return "string"
            return "numeric"
    return None


def schema_from_template(template_text: str) -> dict[str, Any]:
    order = extract_final_keep_order(template_text) or extract_template_variables(template_text)
    variables: dict[str, dict[str, Any]] = {}
    for var in order:
        block_match = re.search(
            rf"\*<_{re.escape(var)}_>(.*?)\*</_{re.escape(var)}_>",
            template_text,
            re.S,
        )
        spec: dict[str, Any] = {}
        if block_match:
            inferred = infer_type_from_gen_line(block_match.group(1))
            if inferred:
                spec["type"] = inferred
        variables[var] = spec
    schema = {
        "schema_version": "generated-draft",
        "source": "GLD_Harmonization_Template.do",
        "variable_order": order,
        "variables": variables,
    }
    return schema


def write_json_yaml_like(schema: dict[str, Any], path: Path) -> None:
    # JSON is valid YAML 1.2 and avoids adding a dependency during scaffolding.
    path.write_text(_format_json_like(schema) + "\n", encoding="utf-8")


def _format_json_like(value: Any, indent: int = 0) -> str:
    pad = " " * indent
    child_pad = " " * (indent + 2)
    if isinstance(value, dict):
        if not value:
            return "{}"
        lines = ["{"]
        items = list(value.items())
        for idx, (key, item) in enumerate(items):
            comma = "," if idx < len(items) - 1 else ""
            lines.append(f"{child_pad}{json.dumps(key, ensure_ascii=False)}: {_format_json_like(item, indent + 2)}{comma}")
        lines.append(f"{pad}}}")
        return "\n".join(lines)
    if isinstance(value, list):
        if not value:
            return "[]"
        if all(not isinstance(item, (dict, list)) for item in value):
            return "[" + ",".join(json.dumps(item, ensure_ascii=False) for item in value) + "]"
        lines = ["["]
        for idx, item in enumerate(value):
            comma = "," if idx < len(value) - 1 else ""
            lines.append(f"{child_pad}{_format_json_like(item, indent + 2)}{comma}")
        lines.append(f"{pad}]")
        return "\n".join(lines)
    return json.dumps(value, ensure_ascii=False)




