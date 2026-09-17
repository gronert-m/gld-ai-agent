"""Understand survey files and propose a measured, named assembly plan.

The agent reads metadata and documents, while local tools measure datasets.
It cannot run code, change raw files, or decide GLD mappings. Execution is a
separate pipeline step that revalidates the plan and its source fingerprints.
"""
from __future__ import annotations

import copy
import hashlib
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "readiness"))

import assembly_agent as legacy
import assembly_plan
import assembly_tools
from assembly_contract import input_schema, validate

REQUEST_CAP = 40
PREVIEW_CAP = 3
PROVIDER_RETRIES = 2
PLAN_JSON = "relationship-plan.json"
PLAN_MD = "relationship-plan.md"
AGENT_JSON = "relationship-agent.json"
JOURNAL_JSON = "relationship-agent-journal.json"

READ_TOOLS = frozenset({"list_variable_profiles", "key_profile", "test_merge",
                        "append_check", "list_files", "read_document",
                        "search_document", "profile_dataset", "compare_datasets"})
PLAN_TOOLS = frozenset({"preview_assembly_plan", "submit_assembly_plan"})

SYSTEM = (HERE / "prompts" / "assembly-planner.md").read_text(encoding="utf-8")
LOCAL_TOOLS = frozenset({"test_record_identity", "test_activity_reshape",
                         "check_combined_file", "read_workbook_metadata"})



def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def fingerprint(plan: dict) -> str:
    return hashlib.sha256(json.dumps(plan, sort_keys=True, allow_nan=False,
                                    ensure_ascii=False).encode("utf-8")).hexdigest()


def preview_plan(stata_dir: Path, plan: dict) -> dict:
    """Use the sibling loaded while prep's temporary module path was present."""
    result = assembly_plan.preview_plan(plan, stata_dir)
    validate("assembly-result", result)
    return result


def _atomic(path: Path, value: Any) -> None:
    legacy.survey_tools_mod._write_json_atomic(path, value)


def _markdown(value: Any) -> str:
    text = " ".join(str(value).split())
    for char in ("\\", "`", "*", "_", "[", "]", "<", ">", "|"):
        text = text.replace(char, "\\" + char)
    return text


def _plan_markdown(plan: dict | None, preview: dict | None, status: str,
                   reason: str) -> str:
    lines = ["# Dataset relationship plan", "", f"Status: {_markdown(status)}", "",
             _markdown(reason), "", "This is a proposed plan. It does not mean that datasets have been assembled.", ""]
    if plan is not None:
        lines += ["## File roles", "", "| File | Module | Unit | Population | Period | Decision | Evidence |",
                  "|---|---|---|---|---|---|---|"]
        for entry in plan.get("files") or []:
            if isinstance(entry, dict):
                lines.append("| " + " | ".join(_markdown(entry.get(k, "")) for k in
                    ("file", "module", "observation_unit", "population", "period", "disposition", "evidence")) + " |")
        lines += ["", "## Named groups", "", "| Group | Operation | Inputs | Keys / check | Unit | Evidence |", "|---|---|---|---|---|---|"]
        for group in plan.get("groups") or []:
            if isinstance(group, dict):
                keys = (f"{', '.join(group.get('left_key') or [])} → "
                        f"{', '.join(group.get('right_key') or [])}; {group.get('cardinality', '')}"
                        if group.get("operation") == "merge" else
                        (f"Person/time: {', '.join(group.get('id_keys') or [])}; activity: {', '.join(group.get('activity_key') or [])}"
                         if group.get("operation") == "reshape" else
                         "Unique rows: " + ", ".join(group.get("row_key") or [])))
                lines.append("| " + " | ".join(_markdown(value) for value in
                    (f"{group.get('id', '')}: {group.get('label', '')}", group.get("operation", ""),
                     ", ".join(str(n) for n in group.get("inputs") or []),
                     keys, group.get("observation_unit", ""), group.get("evidence", ""))) + " |")
        lines += ["", "Outputs: " + ", ".join(_markdown(n) for n in plan.get("outputs") or []), ""]
    checks = (preview or {}).get("groups") or []
    if checks:
        lines += ["## Local checks", "", "| Group | Rows after step | Matched | Left only | Right only |", "|---|---:|---:|---:|---:|"]
        for check in checks:
            lines.append("| " + " | ".join(_markdown(check.get(k, "—")) for k in
                         ("id", "rows", "matched", "left_only", "right_only")) + " |")
        lines += ["", "Append rows include every input row. Merge counts include unmatched rows.",
                  "Actual publication is recorded separately in `assembly/assembly-manifest.json`.", ""]
    issues = list((plan or {}).get("issues") or []) + list((preview or {}).get("issues") or [])
    if issues:
        lines += ["## Issues to resolve", ""]
        for issue in issues:
            if isinstance(issue, dict):
                lines.append(f"- {_markdown(issue.get('severity', 'review'))}: {_markdown(issue.get('message', issue))}")
            else:
                lines.append("- " + _markdown(issue))
    return "\n".join(lines) + "\n"


class RelationshipTools(legacy.AssemblyTools):
    """Read-only evidence tools plus a previewed-plan submission contract."""

    def __init__(self, survey_root: Path, stata_dir: Path, metadata_dir: Path,
                 workbook_metadata: dict | None = None):
        super().__init__(survey_root, stata_dir, metadata_dir=metadata_dir)
        self.journal_path = Path(metadata_dir) / JOURNAL_JSON
        self.last_plan: dict | None = None
        self.last_preview: dict | None = None
        self.preview_hash: str | None = None
        self.submitted: dict | None = None
        self.preview_count = 0
        self.workbook_metadata = workbook_metadata

    def _scrubbed_profile(self, text: str, arg: str) -> Any:
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            return "Profile summary is incomplete or invalid; no profile values were shared."
        if not isinstance(parsed, list) or not all(isinstance(item, dict) for item in parsed):
            return "Profile summary has an unsupported shape; no profile values were shared."
        clean = super()._scrubbed_profile(text, arg)
        for entry in clean if isinstance(clean, list) else [clean]:
            if isinstance(entry, dict) and entry.get("error"):
                entry["error"] = "Local profile read failed."
        return clean

    def _scrubbed_compare(self, text: str, arg_a: str, arg_b: str) -> Any:
        try:
            parsed = json.loads(text)
        except (ValueError, TypeError):
            return "Comparison summary is incomplete or invalid; no comparison values were shared."
        if not isinstance(parsed, list) or not parsed or not all(isinstance(item, dict) for item in parsed):
            return "Comparison summary has an unsupported shape; no comparison values were shared."
        return super()._scrubbed_compare(text, arg_a, arg_b)

    def _document_blocked(self, raw: str) -> str | None:
        # Resolve first, so ../ and symlinks cannot turn a document into a data read.
        target = self.survey._inside(raw)
        relative = target.relative_to(self.survey.root)
        if any(part.lower() in {"data", "work"} for part in relative.parts):
            return "Read survey documentation from its documentation folder; data and generated reports are not document inputs."
        if target.suffix.lower() not in {".pdf", ".doc", ".docx", ".txt", ".md", ".rtf"}:
            return "This file type is not an allowed survey document."
        return None

    def _preview(self, plan: dict) -> dict:
        if self.preview_count >= PREVIEW_CAP:
            return {"status": "blocked", "issues": [{"severity": "blocking", "message": "Whole-plan preview limit reached."}]}
        validate("assembly-plan", plan)
        self._check_workbook()
        self.preview_count += 1
        self.last_plan = copy.deepcopy(plan)
        self.preview_hash = None
        self.last_preview = preview_plan(self.stata_dir, plan)
        self._check_workbook()
        self.last_preview["workbook_metadata"] = self._workbook_reference()
        if self.workbook_metadata is not None:
            labels = self._workbook_module()
            issues = labels.coverage_issues(self.workbook_metadata, plan.get("coverage_checks", []))
            issues += labels.assembly_issues(self.workbook_metadata, self.last_preview)
            self.last_preview.setdefault("issues", []).extend(issues)
            if any(issue["severity"] == "blocking" for issue in issues):
                self.last_preview["status"] = "blocked"
        if self.last_preview.get("status") == "ready":
            self.preview_hash = fingerprint(plan)
        print(f"   Relationships: plan preview {self.preview_count}/{PREVIEW_CAP}: "
              f"{self.last_preview.get('status', 'failed')}", flush=True)
        self._save_plan("previewed" if self.preview_hash else "blocked", "The complete plan was measured locally.")
        return self.last_preview

    def _submit(self, plan: dict) -> dict:
        self._check_workbook()
        if self.preview_hash is None or fingerprint(plan) != self.preview_hash:
            return {"status": "refused", "reason": "Submit exactly a plan with a ready preview; preview any edits first."}
        self.submitted = copy.deepcopy(plan)
        self._save_plan("plan_ready", "Plan submitted after a ready preview; execution still rechecks sources.")
        return {"status": "plan_ready", "plan_sha256": self.preview_hash,
                "outputs": plan.get("outputs", [])}

    def _save_plan(self, status: str, reason: str) -> None:
        if self.metadata_dir is None:
            return
        _atomic(self.metadata_dir / PLAN_JSON, self.last_plan)
        (self.metadata_dir / PLAN_MD).write_text(
            _plan_markdown(self.last_plan, self.last_preview, status, reason), encoding="utf-8")

    @staticmethod
    def _workbook_module():
        import sys
        varprofile = str(HERE.parent / "varprofile")
        if varprofile not in sys.path:
            sys.path.insert(0, varprofile)
        import workbook_metadata
        return workbook_metadata

    def _check_workbook(self):
        if self.workbook_metadata is not None:
            self._workbook_module().assert_unchanged(self.workbook_metadata)

    def _workbook_reference(self):
        if self.workbook_metadata is None:
            return {"status": "missing"}
        return self._workbook_module().metadata_reference(self.workbook_metadata)

    def _local_tool(self, name: str, args: dict) -> dict:
        if name == "test_record_identity":
            validate("identity-input", args)
            return assembly_tools.check_identity(self.stata_dir, **args)
        if name == "test_activity_reshape":
            validate("reshape-input", args)
            return assembly_tools.test_reshape(self.stata_dir, **args)
        if name == "check_combined_file":
            validate("coverage-check", args.get("check"))
            result = assembly_tools.check_combined_coverage(self.stata_dir, args["check"])
            if self.workbook_metadata is not None:
                issues = self._workbook_module().coverage_issues(self.workbook_metadata, [args["check"]])
                result.setdefault("issues", []).extend(issues)
                if any(issue["severity"] == "blocking" for issue in issues):
                    result["status"] = "blocked"
            return result
        validate("workbook-input", args)
        self._check_workbook()
        if self.workbook_metadata is None:
            return {"status": "missing", "entries": [], "issues": ["No profile workbook was supplied."]}
        module = self._workbook_module()
        lookup = (module.lookup_variable(self.workbook_metadata, args["dataset"], args["variable"])
                  if args.get("variable") else module.lookup_dataset(self.workbook_metadata, args["dataset"]))
        entries = ([lookup] if args.get("variable") and lookup.get("status") == "ready"
                   else lookup.get("variables", []))
        return {"status": lookup.get("status", self.workbook_metadata["status"]), "entries": entries,
                "workbook": module.metadata_reference(self.workbook_metadata)}

    def list_variable_profiles(self, dataset: str) -> dict:
        """Expose raw labels here; workbook proposals have their own provenance tool."""
        name = self._resolve(dataset)
        meta = self._meta(name)
        variables = []
        for column in meta["columns"][:legacy.MAX_PROFILE_VARIABLES]:
            mapping = meta["value_labels"].get(column) or {}
            pairs = [f"{code} = {label}" for code, label in sorted(mapping.items(), key=lambda row: str(row[0]))]
            variables.append({"name": column, "label": str(meta["labels"].get(column) or ""),
                              "type": "text" if str(meta["types"].get(column, "")).lower().startswith("str") else "numeric",
                              "value_labels": pairs[:legacy.MAX_VALUE_LABEL_PAIRS], "value_labels_total": len(pairs)})
        return {"dataset": name, "rows": meta["rows"], "variable_count": len(meta["columns"]),
                "shown": len(variables), "variables": variables}

    def dispatch(self, name: str, args: dict) -> str:
        started = self.clock()
        ok = True
        args = args or {}
        try:
            if name not in READ_TOOLS | PLAN_TOOLS | LOCAL_TOOLS:
                raise ValueError("tool is not mounted")
            if self.submitted is not None:
                return "The plan is already submitted; end this session."
            if self.deadline is not None and self.clock() > self.deadline and name != "submit_assembly_plan":
                raise TimeoutError("planning time limit reached")
            if name in LOCAL_TOOLS:
                payload = self._local_tool(name, args)
                text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
                ok = payload.get("status") in {"checked", "ready", "covered"}
            elif name in PLAN_TOOLS:
                plan = args.get("plan")
                if not isinstance(plan, dict):
                    raise ValueError("plan must be an object")
                payload = self._preview(plan) if name == "preview_assembly_plan" else self._submit(plan)
                # The engine's contract is metadata-only; never stringify arbitrary objects.
                text = json.dumps(payload, ensure_ascii=False)
                ok = payload.get("status") in {"ready", "plan_ready"}
            else:
                self._call_names = {str(v).lower() for v in args.values() if isinstance(v, str)}
                self._call_names |= {Path(str(v)).name.lower() for v in args.values() if isinstance(v, str)}
                payload, _ = self._route(name, args)
                if isinstance(payload, str) and name not in {"list_files", "read_document", "search_document"}:
                    # Reader exceptions can contain cell contents. Only our fixed refusal
                    # messages are safe to carry through the structured-tool boundary.
                    allowed = ("Profile summary", "Comparison summary")
                    payload = payload if payload.startswith(allowed) else "Local check could not produce a summary; check file/column names and limits."
                    ok = False
                if isinstance(payload, list) and name == "profile_dataset":
                    text = "[\n" + ",\n".join(legacy.render_payload(name, item, self._known | self._call_names,
                                              self.class_counts) for item in payload) + "\n]"
                else:
                    text = legacy.render_payload(name, payload, self._known | self._call_names, self.class_counts)
        except Exception as exc:
            ok = False
            # Exception text from a data reader can contain respondent values.
            text = f"Tool {name} could not complete ({type(exc).__name__}); no data values were shared."
            if name == "preview_assembly_plan":
                self.last_preview = {"status": "failed", "issues": [{"severity": "blocking", "message": text}]}
                self.preview_hash = None
                self._save_plan("blocked", text)
        self._journal(name, args, ok, None, text, self.clock() - started)
        return text


def tool_schemas() -> list[dict]:
    tools = [copy.deepcopy(tool) for tool in legacy.tool_schemas() if tool["name"] in READ_TOOLS]
    for tool in tools:
        if tool["name"] == "list_variable_profiles":
            tool["description"] = "Read source-file variable names, types and original labels. Use read_workbook_metadata for proposed labels with their source and review status."
        if tool["name"] == "append_check":
            tool["description"] += " Advisory only: this does not prove disjoint samples or authorize an append."
    def obj(properties: dict, required: list[str]) -> dict:
        return {"type": "object", "properties": properties, "required": required, "additionalProperties": False}
    plan = input_schema("assembly-plan")
    for name, contract, description in (
        ("test_record_identity", "identity-input", "Test a real person/person-period or activity key locally. Returns missing/duplicate counts, never identities."),
        ("test_activity_reshape", "reshape-input", "Test lossless activity-to-person reshaping locally. All activities are kept; varying undeclared fields block. Returns counts and output column names."),
        ("read_workbook_metadata", "workbook-input", "Read exact dataset/variable labels from the raw profile workbook, with category codes, provenance and uncertainty. Does not alter data or workbook.")):
        tools.append({"name": name, "description": description, "input_schema": input_schema(contract)})
    tools.append({"name": "check_combined_file", "description": "Check each individual file against a candidate combined export: respondent coverage, mapped nonmissing values, types and label definitions. Only aggregates leave the machine.",
                  "input_schema": obj({"check": input_schema("coverage-check")}, ["check"])})
    for name, description in (
        ("preview_assembly_plan", "Measure a named plan locally, including nested merge/append groups. Returns aggregate counts and blocking/review issues; does not save datasets."),
        ("submit_assembly_plan", "Submit exactly a plan whose latest preview is ready. This records a proposal; the pipeline separately validates sources and executes it.")):
        tools.append({"name": name, "description": description, "input_schema": obj({"plan": plan}, ["plan"])})
    return tools


def run_session(survey_root: Path, metadata_dir: Path, provider: str = "company",
                runner_factory=None, stata_dir: Path | None = None,
                budget_seconds: float = 1800, request_cap: int = REQUEST_CAP,
                clock=time.monotonic, workbook_metadata: dict | None = None) -> dict:
    import readiness_chat
    from survey_paths import find_stata_dir

    metadata_dir = Path(metadata_dir)
    metadata_dir.mkdir(parents=True, exist_ok=True)
    result = {"status": "blocked", "plan": None, "preview": None, "requests": 0,
              "usage": {}, "reason": "No plan was submitted.", "started_utc": _now(),
              "caps": {"request_checkpoint": request_cap, "seconds_checkpoint": budget_seconds,
                       "whole_plan_previews": PREVIEW_CAP, "pair_tests": legacy.TEST_MERGE_CAP},
              "journal": {}}
    tools = runner = None

    def finish() -> dict:
        result["finished_utc"] = _now()
        if tools is not None:
            result["plan"] = tools.submitted or tools.last_plan
            result["preview"] = tools.last_preview
            result["journal"] = tools.journal_summary()
            result["workbook_metadata"] = tools._workbook_reference()
            issues = list((tools.last_plan or {}).get("issues") or [])
            issues += list((tools.last_preview or {}).get("issues") or [])
            seen = set()
            result["issues"] = []
            for issue in issues:
                key = json.dumps(issue, sort_keys=True)
                if key not in seen:
                    result["issues"].append(issue)
                    seen.add(key)
            tools._save_plan(result["status"], result["reason"])
        if runner is not None:
            result["requests"] = runner.request_count()
            result["usage"] = runner.usage()
        _atomic(metadata_dir / AGENT_JSON, result)
        return result

    # Invalidate every run even when the backend or the first request fails.
    _atomic(metadata_dir / PLAN_JSON, None)
    _atomic(metadata_dir / JOURNAL_JSON, {"entries": []})
    (metadata_dir / PLAN_MD).write_text(_plan_markdown(None, None, "blocked", result["reason"]), encoding="utf-8")
    stata_dir = Path(stata_dir) if stata_dir is not None else find_stata_dir(Path(survey_root))
    if stata_dir is None or not list(stata_dir.glob("*.dta")):
        result["reason"] = "No Stata datasets are available for relationship planning."
        return finish()
    tools = RelationshipTools(Path(survey_root), stata_dir, metadata_dir, workbook_metadata)
    tools.clock = clock
    tools.deadline = clock() + budget_seconds
    schemas = tool_schemas()
    readiness_chat.assert_no_gated_tools(schemas)
    try:
        tools._check_workbook()
        runner = (runner_factory or readiness_chat.build_runner)(provider, SYSTEM, schemas, tools.dispatch)
    except Exception as exc:
        result.update(status="agent_failed", reason=f"Relationship planner could not start ({type(exc).__name__}).")
        return finish()
    manifest = "\n".join(f"- {name}" for name in tools.datasets)
    text = (f"Survey: {Path(survey_root).name}\nFiles, in filename order (not ranked):\n{manifest}\n\n"
            "Understand each file's module, unit, population and period; then preview and submit a named plan. "
            "Keep distinct samples/waves and disconnected outputs. Missing evidence must remain an explicit issue.")
    print(f"   Relationships: understanding {len(tools.datasets)} files and their coverage.", flush=True)
    wrapup = False
    idle_turns = 0
    turns = 0
    while tools.submitted is None:
        spent = (clock() > tools.deadline or runner.request_count() >= request_cap
                 or turns >= max(1, request_cap))
        if spent:
            if wrapup:
                result["reason"] = "Planning reached its request/time checkpoint before a ready plan was submitted."
                break
            wrapup = True
            text = "The planning checkpoint is reached. Submit an unchanged ready preview if available; otherwise stop and leave the unresolved plan for review."
        error = None
        journal_before = len(tools.journal)
        for _ in range(PROVIDER_RETRIES + 1):
            try:
                turns += 1
                reply = runner.run_turn(text)
                error = None
                break
            except Exception as exc:
                error = type(exc).__name__
        if error is not None:
            result.update(status="agent_failed", reason=f"The provider failed after bounded retries ({error}); any preview is retained for review.")
            break
        if tools.submitted is not None:
            result.update(status="plan_ready", reason="The submitted plan passed its local preview; execution will recheck the source files.")
            break
        if wrapup:
            result["reason"] = "Planning stopped without a submitted ready plan; review the saved plan and issues."
            break
        idle_turns = idle_turns + 1 if len(tools.journal) == journal_before else 0
        if idle_turns >= 2:
            result["reason"] = "The planner ended twice without taking a tool action or submitting a ready plan; review the saved issues."
            break
        text = ("Continue investigating roles and group relationships. Preview the complete plan, then submit that exact "
                "plan only if the preview is ready. Do not force unresolved relationships.")
    return finish()
