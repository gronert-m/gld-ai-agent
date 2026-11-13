# Generated from the pinned gld-stable gld_pack function.
from pathlib import Path
import gld_audit
import classifications
from registry import ToolRegistry
CHECK_NAMES = list(gld_audit.DEFAULT_CHECKS)

def gld_pack(registry: ToolRegistry, workspace: Path | str) -> None:
    """Mount the GLD audit tools, confined to ``workspace``."""
    ws = Path(workspace).resolve()

    registry.register(
        name="run_gld_audit",
        function=lambda **kw: gld_audit.run_gld_audit(workspace=ws, **kw),
        description=(
            "Run selected deterministic checks across every GLD survey folder "
            "under a root and return structured, line-level findings. Checks: "
            + ", ".join(CHECK_NAMES) + ". Read-only."
        ),
        parameters={
            "type": "object",
            "properties": {
                "root": {"type": "string", "default": "."},
                "checks": {
                    "type": "array",
                    "items": {"type": "string", "enum": CHECK_NAMES},
                },
                "variables": {
                    "type": "array",
                    "items": {"type": "string"},
                    "default": ["weight"],
                },
                "max_surveys": {"type": "integer", "minimum": 1,
                                "maximum": 10000, "default": 1000},
                "max_issues": {"type": "integer", "minimum": 1,
                               "maximum": 20000, "default": 2000},
                "max_reports": {"type": "integer", "minimum": 1,
                                "maximum": 10000, "default": 100,
                                "description": "Cap on the per-do-file "
                                               "variable_coding and "
                                               "classification_coding reports."},
            },
            "additionalProperties": False,
        },
    )
    registry.register(
        name="audit_gld_variable_coding",
        function=lambda **kw: gld_audit.audit_gld_variable_coding(workspace=ws, **kw),
        description=(
            "Explain how one GLD variable is coded across harmonization "
            "do-files: placeholders, references, marker placement, and the "
            "evidence lines. Read-only."
        ),
        parameters={
            "type": "object",
            "properties": {
                "variable": {"type": "string"},
                "root": {"type": "string", "default": "."},
                "max_files": {"type": "integer", "minimum": 1,
                              "maximum": 20000, "default": 2000},
            },
            "required": ["variable"],
            "additionalProperties": False,
        },
    )
    registry.register(
        name="analyze_gld_classification",
        function=lambda **kw: classifications.analyze_gld_classification(workspace=ws, **kw),
        description=(
            "Inspect ISIC or ISCO raw code shape and compare code formats "
            "against the official code list of each version. The formats are "
            "raw, padded, two_digit (the first two digits and 00), first4 "
            "(width 5 or 6) and group_plus_0 (width 3). Every format except "
            "raw pads the code on the left to its full width first. Give "
            "width from the documentation. Without it the tool uses the "
            "length of the longest code, and for mixed lengths a "
            "pad_direction_warning counts the codes whose division depends "
            "on the pad direction. Without helper_path the tool reads the one "
            "list in the workspace, else its own copy of the GLD lists. It "
            "never downloads. Reports match rates and human-review flags; "
            "never picks the version by itself. Read-only."
        ),
        parameters={
            "type": "object",
            "properties": {
                "classification": {"type": "string", "enum": ["isic", "isco"]},
                "helper_path": {
                    "type": "string",
                    "description": "Workspace path to isic_codes.txt or "
                                   "isco_codes.txt; auto-discovered when unique, "
                                   "else the tool's own copy of the GLD lists.",
                },
                "codes": {"type": "array", "items": {"type": "string"}},
                "counts": {
                    "type": "object",
                    "additionalProperties": {"type": "integer", "minimum": 0},
                },
                "data_path": {"type": "string",
                              "description": "Workspace path to a .csv or .dta"},
                "variable": {"type": "string",
                             "description": "Column name when data_path is given"},
                "documented_version": {"type": "string"},
                "width": {"type": "integer", "minimum": 2, "maximum": 6,
                          "description": "The full width of the code from "
                                         "the documentation, for example 4 "
                                         "for a four-digit NACE or ISCO "
                                         "code. Without it the tool uses "
                                         "the length of the longest "
                                         "observed code."},
                "max_unmatched": {"type": "integer", "minimum": 1,
                                  "maximum": 100, "default": 20},
            },
            "required": ["classification"],
            "additionalProperties": False,
        },
    )
