"""Tool packs: groups of tools an agent mounts in one call.

A pack binds tools to a workspace and registers them. The GLD pack carries the
three post-harmonization audit tools, all read-only, so they need no gate. The
Nesstar pack carries the one tool that writes, so it is gated: the agent's own
red confirmation box stands between the model and the disk. The calculation
pack carries run_calculation, and with a check interval stop_calculation.
They are not gated: code that only reads asks nothing, and the tool itself
asks its own typed yes for code with a calculation flag, or runs such code
with no question (the option flagged "run").
"""
from __future__ import annotations

from pathlib import Path

import calc
import classifications
import gld_audit
import nesstar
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


def nesstar_pack(
    registry: ToolRegistry,
    workspace: Path | str,
    metadata_dir: Path | str | None = None,
    recorded_by: str | None = None,
) -> None:
    """Mount the raw-data conversion tools, confined to ``workspace``.

    One tool, and it writes. It is registered gated, so nothing reaches the
    disk until the person at the keyboard reads the box and types yes.

    ``metadata_dir`` is where the conversion report and the two receipts go.
    It is bound here rather than exposed in the schema, so the model cannot
    redirect the records; left out, it is inferred from the survey layout.
    ``recorded_by`` names who confirmed the conversion, defaulting to the
    account running the agent.
    """
    ws = Path(workspace).resolve()

    registry.register(
        name="convert_nesstar_to_dta",
        function=lambda **kw: nesstar.convert_nesstar_to_dta(
            workspace=ws,
            metadata_dir=metadata_dir,
            recorded_by=recorded_by,
            **kw,
        ),
        description=(
            "Convert every dataset inside a .Nesstar container to a separate "
            "validated Stata .dta file, using the companion DDI XML for "
            "variable labels. The source container is never modified and "
            "every output is reopened before it is published. Values are "
            "written as text, so survey codes keep their leading zeros. It "
            "also writes a re-runnable conversion script into Programs/, a "
            "report, and a provenance entry data-check reads, so the .dta "
            "files it makes are explained by a record on disk. "
            "WRITES FILES: the person at the keyboard must type yes first."
        ),
        parameters={
            "type": "object",
            "properties": {
                "input_path": {
                    "type": "string",
                    "description": "Workspace path to the source .Nesstar file.",
                },
                "ddi_path": {
                    "type": "string",
                    "description": "Optional workspace path to the companion DDI "
                                   "XML; a unique file beside the source is found "
                                   "when this is omitted.",
                },
                "output_directory": {
                    "type": "string",
                    "description": "Optional workspace output folder. For a source "
                                   "in _V##_M/Data/Original, _V##_M/Data/Stata is "
                                   "used by default.",
                },
                "overwrite": {
                    "type": "boolean",
                    "default": False,
                    "description": "Replace existing .dta files of the same "
                                   "name. Off by default, and then the tool "
                                   "refuses and names every file that would "
                                   "have been replaced. The confirmation box "
                                   "shows these arguments, not that list. A "
                                   "replaced file is moved into .replaced/ "
                                   "beside it, never destroyed.",
                },
            },
            "required": ["input_path"],
            "additionalProperties": False,
        },
        gated=True,
    )


def calc_pack(
    registry: ToolRegistry,
    workspace: Path | str,
    *,
    log_dir: Path | str,
    scratch: Path | str,
    ask=None,
    show=None,
    survey_id: str = "",
    place: str = "survey",
    check_seconds: float | None = None,
    flagged: str = "ask",
) -> calc.Calculator:
    """Mount run_calculation, confined to ``workspace``. Returns the tool.

    Added (2026-10-07, calculation tool). The tool is registered with
    gated=False, because code that only reads asks nothing. With
    ``flagged`` "ask" (the default) it asks ``ask(lines)`` itself for code
    with a calculation flag, and with no ``ask`` such code does not run.
    With ``flagged`` "run" such code runs with no question
    (calc.Calculator). ``scratch`` is the calculation scratch folder and
    ``log_dir`` the folder of calc_log.jsonl; both are bound here and not
    in the schema, so the model cannot move them. The registry's
    new_turn() starts the cap of a turn again.

    CHANGED (2026-11-20, a calculation runs to its end): with
    ``check_seconds`` a run has no time limit, and the person gets a line
    at each check. The pack then also registers stop_calculation, with
    gated=False, so the agent can end a stalled run.
    """
    tool = calc.Calculator(workspace, scratch=scratch, log_dir=log_dir,
                           survey_id=survey_id, ask=ask, show=show,
                           place=place, check_seconds=check_seconds,
                           flagged=flagged)
    schema = tool.schema()
    registry.register(
        name=schema["name"],
        function=tool,
        description=schema["description"],
        parameters=schema["input_schema"],
        gated=False,
        on_turn=tool.new_turn,
    )
    stop = tool.stop_schema()
    if stop is not None:
        registry.register(
            name=stop["name"],
            function=lambda **_arguments: tool.stop_call().text,
            description=stop["description"],
            parameters=stop["input_schema"],
            gated=False,
        )
    return tool
