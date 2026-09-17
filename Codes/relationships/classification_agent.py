"""Describe dataset relationships using retrieved metadata and documents only."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE.parent / "readiness", HERE.parent / "varprofile"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

import survey_tools
import workbook_metadata as labels

RESULT_JSON = "relationship-classification.json"
REPORT_MD = "relationship-classification.md"
JOURNAL_JSON = "relationship-classification-journal.json"
REQUEST_CAP = 16
SYSTEM = (HERE / "prompts" / "relationship-classifier.md").read_text(encoding="utf-8")
READ_TOOLS = frozenset({"list_files", "list_variable_profiles", "read_workbook_metadata",
                        "read_document", "search_document"})
SUBMIT_TOOL = "submit_relationship_classification"


class ClassificationError(ValueError):
    """A controlled, respondent-free validation explanation."""


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _schema():
    return json.loads((HERE / "schemas" / "relationship-classification.schema.json").read_text(encoding="utf-8"))


def _validate(schema, value):
    import jsonschema
    errors = sorted(jsonschema.Draft202012Validator(schema).iter_errors(value),
                    key=lambda e: "/".join(str(x) for x in e.absolute_path))
    if errors:
        error = errors[0]
        location = "/".join(str(x) for x in error.absolute_path) or "<root>"
        raise ClassificationError(f"Invalid {location} ({error.validator}).")


def _atomic(path, value):
    survey_tools._write_json_atomic(Path(path), value)


def _md(value):
    value = " ".join(str(value).split())
    for char in ("\\", "`", "*", "_", "[", "]", "<", ">", "|"):
        value = value.replace(char, "\\" + char)
    return value


def _display(value):
    return {"modular": "Modular", "rotation_panel": "Rotation or panel",
            "pooled_cross_section": "Pooled cross-section", "combination": "Combination",
            "uncertain": "Uncertain", "questionnaire_modules": "Questionnaire modules",
            "supplemental_lookup": "Supplemental lookup", "questionnaire_and_lookup": "Questionnaire modules and lookup",
            "not_applicable": "—"}.get(value, value)


def _relationship_pattern(group):
    types = {component["classification"] for component in group["components"]}
    if group["classification"] == "combination" and "modular" in types and types & {"pooled_cross_section", "rotation_panel"}:
        return "Merge/append relationship pattern: questionnaire modules and distinct sample or period components. This describes the file relationships, not an execution plan."
    if group["classification"] == "modular":
        return "Merge-type relationship: complementary questions or supplemental definitions."
    if group["classification"] == "pooled_cross_section":
        return "Append-type relationship: distinct cross-section samples."
    if group["classification"] == "rotation_panel":
        return "Repeated-person interview design; separate period files can have an append-type relationship."
    return ""


def _markdown(result):
    lines = ["# Dataset relationship classification", "", f"Status: {_md(result['status'])}", "",
             _md(result.get("reason", "")), "", "This report describes relationships for human review.", ""]
    report = result.get("classification")
    if not report:
        return "\n".join(lines)
    lines += [_md(report["summary"]), "", "## Dataset descriptions", "",
              "| Dataset | Description | Unit | Population | Period |", "|---|---|---|---|---|"]
    for dataset in report["datasets"]:
        lines.append("| " + " | ".join(_md(dataset[k]) for k in ("file", "description", "unit", "population", "period")) + " |")
    lines += ["", "## Relationship groups", "", "| Group | Files | Classification | Kind | Basis |", "|---|---|---|---|---|"]
    for group in report["relationships"]:
        lines.append("| " + " | ".join(_md(x) for x in (group["name"], ", ".join(group["files"]),
                     _display(group["classification"]), _display(group["modular_kind"]), group["basis"])) + " |")
    sources = {s["source_id"]: s for s in result.get("sources", [])}
    for group in report["relationships"]:
        lines += ["", "## " + _md(group["name"]), ""]
        if _relationship_pattern(group):
            lines += [_relationship_pattern(group), ""]
        for item in [group] + group["components"]:
            if item is not group:
                lines += ["Component: " + _md(_display(item["classification"])) + " (" + _md(", ".join(item["files"])) + ")",
                          "", _md(item["basis"]), ""]
            for evidence in item["evidence"]:
                source = sources.get(evidence["source_id"], {})
                lines += [f"- Evidence {_md(evidence['source_id'])}, {_md(source.get('locator', ''))}: “{_md(evidence['quote'])}” — {_md(evidence['explanation'])}"]
        for question in group["uncertainties"]:
            lines.append("- Uncertainty: " + _md(question))
        for question in group["questions_for_human"]:
            lines.append("- Question for human: " + _md(question))
    return "\n".join(lines) + "\n"


def invalidate(metadata_dir):
    """Replace any prior classification immediately, including on skipped runs."""
    folder = Path(metadata_dir)
    folder.mkdir(parents=True, exist_ok=True)
    result = {"status": "failed", "classification": None,
              "reason": "No current relationship classification has been completed.",
              "updated_utc": _now(), "submitted": False, "sources": []}
    _atomic(folder / RESULT_JSON, result)
    _atomic(folder / JOURNAL_JSON, {"entries": []})
    (folder / REPORT_MD).write_text(_markdown(result), encoding="utf-8")


def tool_schemas():
    def obj(properties, required=()):
        return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}
    string = {"type": "string", "minLength": 1, "maxLength": 4000}
    tools = [
        ("list_files", "List survey filenames to locate documentation; no data rows are read.", obj({"subfolder": string})),
        ("list_variable_profiles", "Read only a DTA header: variable names, types and original labels; no keys or value statistics.", obj({"dataset": string}, ["dataset"])),
        ("read_workbook_metadata", "Read exact workbook labels, category definitions, provenance and uncertainty from the current snapshot.", obj({"dataset": string, "variable": string}, ["dataset"])),
        ("read_document", "Read survey documentation text; use returned source_id and exact evidence_text passages as citations.", obj({"path": string, "pages": {"type": "string", "maxLength": 50}}, ["path"])),
        ("search_document", "Retrieve matching documentation passages; no dataset search or key search.", obj({"path": string, "phrase": string}, ["path", "phrase"])),
        (SUBMIT_TOOL, "Submit only relationship descriptions, classification, retrieved evidence and questions for humans.", obj({"classification": _schema()}, ["classification"]))]
    return [{"name": name, "description": description, "input_schema": schema} for name, description, schema in tools]


class ClassificationTools:
    """Independent narrow dispatcher; assembly and profiling executors are not mounted."""

    def __init__(self, survey_root, stata_dir, metadata_dir, workbook_metadata=None):
        self.survey = survey_tools.SurveyTools(Path(survey_root), metadata_dir=Path(metadata_dir))
        self.stata_dir = Path(stata_dir).resolve()
        self.metadata_dir = Path(metadata_dir)
        self.datasets = {p.name: p for p in sorted(self.stata_dir.iterdir())
                         if p.is_file() and p.suffix.lower() == ".dta"}
        if any(p.resolve().parent != self.stata_dir for p in self.datasets.values()):
            raise ClassificationError("Dataset links must remain inside the Stata folder.")
        self.inventory_stamp = self._inventory_stamp()
        self.header_snapshots = {}
        self.workbook_metadata = copy.deepcopy(workbook_metadata)
        self.sources = {}
        self.source_paths = {}
        self.submitted = None
        self.journal = []
        self.clock = time.monotonic
        self.deadline = None
        self.schemas = {t["name"]: t["input_schema"] for t in tool_schemas()}

    def _inventory_stamp(self):
        return {p.name: (p.stat().st_size, p.stat().st_mtime_ns)
                for p in sorted(self.stata_dir.iterdir()) if p.is_file() and p.suffix.lower() == ".dta"}

    def _check_snapshot(self):
        if self._inventory_stamp() != self.inventory_stamp:
            raise ClassificationError("Dataset inventory changed during classification; start again.")
        for name, fingerprint in self.header_snapshots.items():
            if self._header_fingerprint(self._read_header(name)) != fingerprint:
                raise ClassificationError("Retrieved dataset header metadata changed; start again.")
        if self.workbook_metadata is not None:
            try:
                labels.assert_unchanged(self.workbook_metadata)
            except Exception:
                raise ClassificationError("Workbook metadata changed or is blocked; start again.") from None
        for source_id, (path, stamp) in self.source_paths.items():
            if not path.is_file() or self._document_stamp(path) != stamp:
                raise ClassificationError("Retrieved documentation changed; start again.")

    @staticmethod
    def _document_stamp(path):
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    def _source(self, kind, locator, payload, path=None, stamp=None):
        source_id = f"S{len(self.sources) + 1:03d}"
        text = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)
        self.sources[source_id] = {"source_id": source_id, "kind": kind, "locator": locator, "evidence_text": text}
        if path is not None:
            self.source_paths[source_id] = (path, stamp)
        return {"status": "read", **self.sources[source_id]}

    def _dataset(self, name):
        if name not in self.datasets:
            raise ClassificationError("Use an exact filename from the dataset inventory.")
        return self.datasets[name]

    @staticmethod
    def _header_fingerprint(header):
        return hashlib.sha256(json.dumps(header, sort_keys=True, ensure_ascii=False,
                                         allow_nan=False).encode("utf-8")).hexdigest()

    def _read_header(self, name):
        """Read only the metadata exposed as evidence, never observation values."""
        import pyreadstat
        path = self._dataset(name)
        try:
            _, meta = pyreadstat.read_dta(str(path), metadataonly=True, disable_datetime_conversion=True)
        except UnicodeDecodeError:
            _, meta = pyreadstat.read_dta(str(path), metadataonly=True, disable_datetime_conversion=True, encoding="WINDOWS-1252")
        variables = [{"variable": str(column), "type": str((meta.readstat_variable_types or {}).get(column, "")),
                      "label": str((meta.column_names_to_labels or {}).get(column) or "")}
                     for column in meta.column_names]
        return {"dataset": name, "variables": variables}

    def _header(self, name):
        header = self._read_header(name)
        fingerprint = self._header_fingerprint(header)
        if name in self.header_snapshots and self.header_snapshots[name] != fingerprint:
            raise ClassificationError("Retrieved dataset header metadata changed; start again.")
        self.header_snapshots[name] = fingerprint
        return self._source("metadata", name, header)

    def _workbook(self, args):
        self._dataset(args["dataset"])
        self._check_snapshot()
        if self.workbook_metadata is None:
            return {"status": "missing", "reason": "No current workbook metadata snapshot was supplied."}
        lookup = (labels.lookup_variable(self.workbook_metadata, args["dataset"], args["variable"])
                  if args.get("variable") else labels.lookup_dataset(self.workbook_metadata, args["dataset"]))
        if lookup["status"] != "ready":
            return lookup
        lookup["workbook"] = labels.metadata_reference(self.workbook_metadata)
        return self._source("workbook", args["dataset"] + ("/" + args["variable"] if args.get("variable") else ""), lookup)

    def _document(self, name, args):
        path = self.survey._inside(args["path"])
        relative = path.relative_to(self.survey.root)
        if (path.is_relative_to(self.stata_dir)
                or any(part.lower() in {"data", "work"} for part in relative.parts)
                or path.suffix.lower() not in {".pdf", ".docx", ".txt", ".md"}
                or not path.is_file()):
            raise ClassificationError("Read a survey document outside Data and Work; tabular/generated files are not evidence documents.")
        before = self._document_stamp(path)
        locator = relative.as_posix()
        if name == "read_document":
            payload = self.survey.read_document(str(path), args.get("pages", ""))
            valid = payload.startswith("<document ")
            shown = re.search(r"\[\d+ pages; showing pages (\d+-\d+)", payload)
            if shown:
                locator += " (pages " + shown.group(1) + ")"
            elif path.suffix.lower() == ".pdf" and args.get("pages"):
                locator += " (requested pages " + args["pages"] + ")"
        else:
            payload = self.survey.search_document(str(path), args["phrase"])
            valid = ":\n" in payload and "..." in payload
            locator += " (search: " + args["phrase"] + ")"
        if not valid:
            return {"status": "unavailable", "reason": "No usable document text was retrieved; try another passage or record the uncertainty."}
        # Wrappers and query/filename headers are not documentary evidence.
        payload = payload.partition("\n")[2]
        if name == "read_document":
            payload = payload.removesuffix("</document>").rstrip()
            if payload.startswith("[") and " pages; showing pages " in payload.split("\n", 1)[0]:
                payload = payload.partition("\n")[2]
        if self._document_stamp(path) != before:
            raise ClassificationError("The document changed while reading; retrieve it again.")
        return self._source("document", locator, payload, path, before)

    def _evidence(self, item):
        docs = []
        for citation in item["evidence"]:
            source = self.sources.get(citation["source_id"])
            if source is None or citation["quote"] not in source["evidence_text"]:
                raise ClassificationError("Evidence must quote an exact passage returned by a successful evidence read in this session.")
            if (source["kind"] == "document"
                    and sum(character.isalpha() for character in citation["quote"]) >= 20):
                docs.append(citation)
        if item["classification"] not in {"uncertain", "combination"} and not item["evidence"]:
            raise ClassificationError("A supported classification requires retrieved evidence; use uncertain when evidence is missing.")
        if item["classification"] == "rotation_panel" and not docs:
            raise ClassificationError("Panel/rotation classification requires retrieved documentation establishing repeat interviews; filenames or repeated IDs do not suffice.")
        if item["classification"] == "modular":
            if item["modular_kind"] == "not_applicable":
                raise ClassificationError("Modular relationships must distinguish questionnaire modules from supplemental lookup information.")
        elif item["modular_kind"] != "not_applicable":
            raise ClassificationError("modular_kind applies only to modular relationships.")

    def _submit(self, report):
        _validate(_schema(), report)
        self._check_snapshot()
        names = [d["file"] for d in report["datasets"]]
        if len(names) != len(set(names)) or set(names) != set(self.datasets):
            raise ClassificationError("Dataset descriptions must account for the exact inventory once each.")
        groups = report["relationships"]
        membership = [name for group in groups for name in group["files"]]
        if len(membership) != len(set(membership)) or set(membership) != set(self.datasets):
            raise ClassificationError("Named relationship groups must account for the exact inventory once each.")
        if len({g["id"] for g in groups}) != len(groups) or len({g["name"] for g in groups}) != len(groups):
            raise ClassificationError("Relationship group IDs and names must be distinct.")
        for group in groups:
            self._evidence(group)
            if group["classification"] == "combination":
                components = group["components"]
                kinds = {c["classification"] for c in components}
                if len(components) < 2 or len(kinds) < 2:
                    raise ClassificationError("A combination requires at least two distinct relationship types; questionnaire modules plus lookup information remain modular.")
                if {f for c in components for f in c["files"]} != set(group["files"]):
                    raise ClassificationError("Combination components must cover exactly their group's files.")
                for component in components:
                    self._evidence(component)
            elif group["components"]:
                raise ClassificationError("Only combination groups have components.")
            if group["classification"] == "uncertain" and not (group["uncertainties"] or group["questions_for_human"]):
                raise ClassificationError("Uncertain relationships need an explicit uncertainty or question for a human.")
        self.submitted = copy.deepcopy(report)
        return {"status": self.classification_status(), "reason": "Relationship description recorded for human review; this stage is complete."}

    def classification_status(self):
        return "needs_review" if any(g["classification"] == "uncertain" or g["uncertainties"] or g["questions_for_human"]
                                     for g in self.submitted["relationships"]) else "classified"

    def dispatch(self, name, args):
        started = self.clock()
        ok = False
        try:
            if name not in READ_TOOLS | {SUBMIT_TOOL}:
                raise ClassificationError("Tool is not available in the description-only classification stage.")
            if self.submitted is not None:
                raise ClassificationError("Classification is already submitted; end this session.")
            _validate(self.schemas[name], args)
            if self.deadline is not None and self.clock() > self.deadline and name != SUBMIT_TOOL:
                raise ClassificationError("Reading budget is exhausted; submit an honest report with unresolved questions.")
            if name == SUBMIT_TOOL:
                payload = self._submit(args["classification"])
            elif name == "list_files":
                payload = {"status": "listed", "files": self.survey.list_files(args.get("subfolder", "."))}
            elif name == "list_variable_profiles":
                payload = self._header(args["dataset"])
            elif name == "read_workbook_metadata":
                payload = self._workbook(args)
            else:
                payload = self._document(name, args)
            ok = payload.get("status") not in {"missing", "unavailable"}
        except Exception as exc:
            reason = str(exc) if isinstance(exc, ClassificationError) else f"{type(exc).__name__}: the local read or validation could not complete."
            payload = {"status": "refused", "reason": reason}
        text = json.dumps(payload, ensure_ascii=False, allow_nan=False)
        # Avoid journaling rejected arguments or exception text that may carry rows.
        self.journal.append({"tool": name if name in self.schemas else "unavailable_tool", "ok": ok,
                             "seconds": round(self.clock() - started, 3), "response": payload})
        _atomic(self.metadata_dir / JOURNAL_JSON, {"entries": self.journal})
        return text


def _unresolved(tools, reason):
    return {"schema_version": 1, "summary": reason,
            "datasets": [{"file": name, "description": "Not established from available evidence", "unit": "unknown",
                          "population": "unknown", "period": "unknown"} for name in tools.datasets],
            "relationships": [{"id": "unresolved", "name": "Relationships awaiting evidence", "files": list(tools.datasets),
                               "classification": "uncertain", "modular_kind": "not_applicable", "components": [],
                               "basis": "A supported description was not submitted in this session.", "evidence": [],
                               "uncertainties": [reason], "questions_for_human": ["Which documents describe the files, samples and interview design?"]}]}


def run_session(survey_root, metadata_dir, provider="company", runner_factory=None, stata_dir=None,
                budget_seconds=600, request_cap=REQUEST_CAP, clock=time.monotonic, workbook_metadata=None):
    metadata_dir = Path(metadata_dir)
    invalidate(metadata_dir)
    result = {"status": "failed", "classification": None, "submitted": False, "reason": "No classification was submitted.",
              "started_utc": _now(), "requests": 0, "usage": {}, "sources": [],
              "caps": {"request_checkpoint": request_cap, "seconds_checkpoint": budget_seconds}}
    tools = runner = None
    try:
        import readiness_chat
        from survey_paths import find_stata_dir
        stata_dir = Path(stata_dir) if stata_dir is not None else find_stata_dir(Path(survey_root))
        if stata_dir is None or not stata_dir.is_dir():
            raise ClassificationError("No Stata dataset folder is available for classification.")
        tools = ClassificationTools(survey_root, stata_dir, metadata_dir, workbook_metadata)
        if not tools.datasets:
            raise ClassificationError("No Stata datasets are available for classification.")
        tools.clock = clock
        tools.deadline = clock() + budget_seconds
        tools._check_snapshot()
        schemas = tool_schemas()
        readiness_chat.assert_no_gated_tools(schemas)
        runner = (runner_factory or readiness_chat.build_runner)(provider, SYSTEM, schemas, tools.dispatch)
        text = (f"Survey: {Path(survey_root).name}\nExact dataset inventory:\n" + "\n".join(f"- {name}" for name in tools.datasets)
                + "\nRead current workbook labels and documentation. Describe and classify the named groups, then submit. Stop at questions for humans.")
        idle = 0
        for _ in range(max(0, request_cap)):
            if clock() > tools.deadline or runner.request_count() >= request_cap:
                result["reason"] = "The classification request/time budget ended before a supported report was submitted."
                break
            before = len(tools.journal)
            runner.run_turn(text)
            if tools.submitted is not None:
                tools._check_snapshot()
                result.update(status=tools.classification_status(), classification=tools.submitted, submitted=True,
                              reason="Dataset relationships have been described; review the evidence and any open questions.")
                break
            idle = idle + 1 if len(tools.journal) == before else 0
            if idle >= 2:
                result["reason"] = "The classifier stopped without submitting a supported report."
                break
            text = "Continue reading only the evidence needed, then submit the descriptive classification. Use uncertain and questions when evidence is missing."
        if result["classification"] is None:
            tools._check_snapshot()
            result["classification"] = _unresolved(tools, result["reason"])
    except Exception as exc:
        result.update(status="failed", classification=None, submitted=False,
                      reason=str(exc) if isinstance(exc, ClassificationError) else f"Classification could not complete ({type(exc).__name__}).")
    finally:
        result["finished_utc"] = _now()
        if tools is not None:
            result["sources"] = list(tools.sources.values())
            result["workbook_metadata"] = labels.metadata_reference(tools.workbook_metadata)
            result["journal"] = {"entries": len(tools.journal)}
        if runner is not None:
            try:
                result["requests"], result["usage"] = runner.request_count(), runner.usage()
            except Exception:
                result["usage"] = {}
        _atomic(metadata_dir / RESULT_JSON, result)
        (metadata_dir / REPORT_MD).write_text(_markdown(result), encoding="utf-8")
    return result
