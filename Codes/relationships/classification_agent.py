"""Describe dataset relationships with evidence and bounded local value checks."""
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
import dataset_review as review

RESULT_JSON = "relationship-classification.json"
REPORT_MD = "relationship-classification.md"
JOURNAL_JSON = "relationship-classification-journal.json"
REQUEST_CAP = 16
SYSTEM = (HERE / "prompts" / "relationship-classifier.md").read_text(encoding="utf-8")
READ_TOOLS = frozenset({"list_files", "list_variable_profiles", "read_workbook_metadata",
                        "read_document", "search_document"})
COMPARE_TOOL = "compare_shared_variables"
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
    if value is None:
        return "Not assessed"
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
    sources = {s["source_id"]: s for s in result.get("sources", [])}
    def citations(evidence):
        return [f"- Evidence {_md(c['source_id'])}, {_md(sources.get(c['source_id'], {}).get('locator', ''))}: “{_md(c['quote'])}” — {_md(c['explanation'])}"
                for c in evidence]
    inventory = {d["file"]: d for d in report.get("inventory", [])}
    lines += [_md(report["summary"]), "", "## Dataset inventory", "",
              "| Dataset | Type / contents | Unit | Population | Period | Variables | Observations |", "|---|---|---|---|---|---:|---:|"]
    population_warnings = []
    for dataset in report["datasets"]:
        fact = inventory.get(dataset["file"], {})
        lines.append("| " + " | ".join(_md(value) for value in [*(dataset[k] for k in ("file", "description", "unit", "population", "period")),
                     fact.get("variable_count", "Not assessed"), fact.get("rows", "Not assessed")]) + " |")
        if dataset.get("population_scope") == "employment_only":
            population_warnings.append(f"Population warning: {_md(dataset['file'])} describes employment-only respondents. Preserve the other population files.")
    if population_warnings:
        lines += ["", *population_warnings]
    overall = report.get("overall_judgment")
    lines += ["", "## Overall relationship judgment", ""]
    lines += [_md(_display(overall["classification"])) + ": " + _md(overall["basis"])] if overall else ["Not assessed in this historical report."]
    if overall:
        lines += ["", *citations(overall["evidence"])]
        lines += ["- Uncertainty: " + _md(item) for item in overall["uncertainties"]]
        lines += ["- Question for human: " + _md(item) for item in overall["questions_for_human"]]
    lines += ["", "## Revised, duplicate and precombined releases", ""]
    for release in report.get("release_relationships", []):
        lines += [f"- {_md(release['kind'].replace('_', ' '))}, {_md(release['certainty'])}: {_md(', '.join(release['files']))}. {_md(release['basis'])}"]
        lines.append("- Preferred release: " + _md(release.get("preferred_file") or "Not established") + ".")
        if release["kind"] in {"duplicate", "precombined"}:
            lines.append("- Release description only: original-component/duplicate value coverage remains unverified; preserve the originals.")
        lines += citations(release["evidence"])
        lines += ["- Question: " + _md(question) for question in release["questions_for_human"]]
    if not report.get("release_relationships"):
        lines.append("No supported special-release finding recorded; no duplicate or component coverage has been inferred.")
    lines += ["", "## Relationship groups", "", "| Group | Files | Classification | Kind | Basis |", "|---|---|---|---|---|"]
    for group in report["relationships"]:
        lines.append("| " + " | ".join(_md(x) for x in (group["name"], ", ".join(group["files"]),
                     _display(group["classification"]), _display(group["modular_kind"]), group["basis"])) + " |")
    for group in report["relationships"]:
        lines += ["", "## " + _md(group["name"]), ""]
        master = group.get("master_recommendation")
        if master:
            lines += ["Suggested starting file: " + _md(master["file"] or "Deferred") + ". Criterion: "
                      + _md(master["criterion"].replace("_", " ")) + ". " + _md(master["basis"]), "",
                      "This is an advisory starting file. Retain every declared sample and population.", ""]
            lines += citations(master["evidence"])
            if master.get("employment_topic_check"):
                lines += ["", _md(master["employment_topic_check"]), ""]
        if _relationship_pattern(group):
            lines += [_relationship_pattern(group), ""]
        for item in [group] + group["components"]:
            if item is not group:
                lines += ["Component: " + _md(_display(item["classification"])) + " (" + _md(", ".join(item["files"])) + ")",
                          "", _md(item["basis"]), ""]
            lines += citations(item["evidence"])
        for question in group["uncertainties"]:
            lines.append("- Uncertainty: " + _md(question))
        for question in group["questions_for_human"]:
            lines.append("- Question for human: " + _md(question))
    lines += ["", "## Shared-variable review", "", "| Master | Other file | Variable | Value check | Recommendation | Metadata differences | Weight-related |", "|---|---|---|---|---|---|---|"]
    for finding in report.get("shared_variable_findings", []):
        lines.append("| " + " | ".join(_md(value) for value in (finding["master"], finding["using"], finding["variable"],
                     finding["status"], finding["recommendation"].replace("_", " "), ", ".join(finding["metadata_conflicts"]),
                     "Possible weight: review definition" if finding["weight_related"] else "")) + " |")
    if not report.get("shared_variable_findings"):
        lines.append("No master-based shared-variable findings available. Observed values have not been assumed equal.")
    scope_notes = list(dict.fromkeys(f.get("scope_note", "") for f in report.get("shared_variable_findings", []) if f.get("scope_note")))
    lines += ["", *("- Scope: " + _md(note) for note in scope_notes)] if scope_notes else []
    if report.get("comparisons"):
        lines += ["", "## Scope of documented-identifier comparisons", "",
                  "| Master | Other file | Result | Matched | Master only | Other only |", "|---|---|---|---:|---:|---:|"]
        for comparison in report["comparisons"]:
            counts = comparison.get("counts", {})
            lines.append("| " + " | ".join(_md(value) for value in (comparison["master"], comparison["using"], comparison["status"],
                         counts.get("matched"), counts.get("master_only"), counts.get("using_only"))) + " |")
        lines += ["", "Retain-master suggestions apply only to the measured matched observations and stated metadata. They do not authorize excluding unmatched people or treating another population's weights as interchangeable.", ""]
        for comparison in report["comparisons"]:
            lines += ["Identifiers for " + _md(comparison["master"]) + " / " + _md(comparison["using"]) + ": "
                      + _md(", ".join(p["master"] + " ↔ " + p["using"] for p in comparison["identifiers"])), "",
                      *citations(comparison.get("identifier_evidence", [])), ""]
            counts = comparison.get("counts", {})
            lines += ["| Identifier diagnostics | Master | Other file |", "|---|---:|---:|",
                      "| Missing identifier rows | " + _md(counts.get("master_missing_keys")) + " | " + _md(counts.get("using_missing_keys")) + " |",
                      "| Duplicate identifier rows | " + _md(counts.get("master_duplicate_keys")) + " | " + _md(counts.get("using_duplicate_keys")) + " |", ""]
            lines += ["- Comparison issue: " + _md(issue) for issue in comparison.get("issues", [])]
            lines.append("")
        checked = [finding for finding in report.get("shared_variable_findings", []) if finding["counts"]]
        if checked:
            lines += ["| Master / other | Variable | Equal | Different | Both missing | Master missing | Other missing | Missing-code differences |", "|---|---|---:|---:|---:|---:|---:|---:|"]
            for finding in checked:
                counts = finding["counts"]
                lines.append("| " + " | ".join(_md(value) for value in [finding["master"] + " / " + finding["using"], finding["variable"],
                             *(counts.get(key) for key in ("equal_values", "different_values", "both_missing", "master_missing", "using_missing", "different_missing_codes"))]) + " |")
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
        (COMPARE_TOOL, "Compare shared non-identifier variables locally using only identifiers explicitly documented in retrieved passages. Return aggregate differences; no key search, merge output, or data edits.",
         obj({"master": string, "using": string, "identifiers": {"type": "array", "minItems": 1, "maxItems": 16,
              "items": obj({"master": string, "using": string}, ["master", "using"])},
              "evidence": _schema()["properties"]["overall_judgment"]["properties"]["evidence"]},
             ["master", "using", "identifiers", "evidence"])),
        (SUBMIT_TOOL, "Submit only relationship descriptions, classification, retrieved evidence and questions for humans.", obj({"classification": _schema()}, ["classification"]))]
    return [{"name": name, "description": description, "input_schema": schema} for name, description, schema in tools]


class ClassificationTools:
    """Narrow review dispatcher; no key search, transforms or assembly executors."""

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
        self.inventory_receipt = review.inventory(self.datasets)
        self.inventory = self.inventory_receipt.get("datasets", [])
        self.comparison_receipts = []
        self.inventory_source = self._source("inventory", "Current dataset headers",
            {"datasets": [{key: fact.get(key) for key in ("file", "status", "rows", "variable_count")} for fact in self.inventory],
             "issues": self.inventory_receipt.get("issues", [])})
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

    def _check_review_snapshots(self):
        """Comparison hashes are checked at submission/end, not ordinary reads."""
        try:
            review.assert_unchanged(self.inventory_receipt)
            for receipt in self.comparison_receipts:
                review.assert_unchanged(receipt)
        except Exception:
            self.comparison_receipts.clear()
            self.sources = {key: source for key, source in self.sources.items() if source["kind"] != "comparison"}
            self.submitted = None
            raise ClassificationError("Dataset metadata or compared values changed; start again.") from None

    @staticmethod
    def _public(receipt):
        public = {key: copy.deepcopy(value) for key, value in receipt.items() if not key.startswith("_")}
        # Local equality is evidence; only scoped final findings may advise retention.
        for variable in public.get("variables", []):
            variable.pop("recommendation", None)
        return public

    def _citations(self, evidence):
        documents = []
        for citation in evidence:
            source = self.sources.get(citation["source_id"])
            if source is None or citation["quote"] not in source["evidence_text"]:
                raise ClassificationError("Evidence must quote an exact passage returned by a successful evidence read in this session.")
            if source["kind"] == "document" and sum(c.isalpha() for c in citation["quote"]) >= 20:
                documents.append(citation)
        return documents

    def _compare(self, args):
        self._dataset(args["master"])
        self._dataset(args["using"])
        documents = self._citations(args["evidence"])
        if not documents or any(self.sources[c["source_id"]]["kind"] != "document" for c in args["evidence"]):
            raise ClassificationError("Value comparison requires retrieved documentation of the identifiers.")
        passages = "\n".join(c["quote"] for c in documents)
        names = {name for pair in args["identifiers"] for name in pair.values()}
        if any(not re.search(r"(?<!\w)" + re.escape(name) + r"(?!\w)", passages) for name in names):
            raise ClassificationError("Retrieved documentary passages must name every proposed identifier on both sides; no key guessing is allowed.")
        for receipt in self.comparison_receipts:
            if {receipt.get("master"), receipt.get("using")} == {args["master"], args["using"]}:
                review.assert_unchanged(receipt)
        receipt = review.compare_shared_variables(self.datasets, args["master"], args["using"], args["identifiers"])
        receipt["identifier_evidence"] = copy.deepcopy(args["evidence"])
        self.comparison_receipts.append(receipt)
        return self._source("comparison", args["master"] + " / " + args["using"], self._public(receipt))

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
        return {"dataset": name, "rows": getattr(meta, "number_rows", None),
                "variable_count": len(variables), "variables": variables}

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
        docs = self._citations(item["evidence"])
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
        self._check_review_snapshots()
        names = [d["file"] for d in report["datasets"]]
        if len(names) != len(set(names)) or set(names) != set(self.datasets):
            raise ClassificationError("Dataset descriptions must account for the exact inventory once each.")
        groups = report["relationships"]
        membership = [name for group in groups for name in group["files"]]
        if len(membership) != len(set(membership)) or set(membership) != set(self.datasets):
            raise ClassificationError("Named relationship groups must account for the exact inventory once each.")
        if len({g["id"] for g in groups}) != len(groups) or len({g["name"] for g in groups}) != len(groups):
            raise ClassificationError("Relationship group IDs and names must be distinct.")
        for dataset in report["datasets"]:
            self._citations(dataset["evidence"])
            if dataset["period_start"] is not None:
                try:
                    datetime.strptime(dataset["period_start"], "%Y-%m-%d")
                except ValueError:
                    raise ClassificationError("Period starts must be real calendar dates.") from None
                if not self._citations(dataset["evidence"]):
                    raise ClassificationError("Sortable observation periods require retrieved documentary evidence.")
        superseded = set()
        for release in report["release_relationships"]:
            if len(release["files"]) < 2 or not set(release["files"]) <= set(names):
                raise ClassificationError("Release relationships require at least two exact inventory files.")
            docs = self._citations(release["evidence"])
            if release["certainty"] == "documented" and not docs:
                raise ClassificationError("Revised, duplicate and precombined claims require retrieved documentary evidence; filenames are not proof.")
            if release["certainty"] == "unverified" and (release["preferred_file"] is not None or not release["questions_for_human"]):
                raise ClassificationError("Unverified release relationships cannot prefer a file and must pose a human question.")
            preferred = release["preferred_file"]
            if preferred is not None and preferred not in release["files"]:
                raise ClassificationError("A preferred release must belong to its exact file group.")
            if preferred and release["kind"] == "revised_version" and release["certainty"] == "documented":
                superseded.update(set(release["files"]) - {preferred})
        overall = report["overall_judgment"]
        self._citations(overall["evidence"])
        types = {c["classification"] for group in groups for c in (group["components"] if group["classification"] == "combination" else [group])}
        expected = "uncertain" if "uncertain" in types else next(iter(types)) if len(types) == 1 else "combination"
        if overall["classification"] != expected:
            raise ClassificationError("The overall judgment must reflect the recorded relationship groups and their uncertainty.")
        if expected == "uncertain" and not (overall["uncertainties"] or overall["questions_for_human"]):
            raise ClassificationError("An uncertain overall judgment needs a human question or uncertainty.")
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
            self._validate_master(group, report, superseded)
        self.submitted = copy.deepcopy(report)
        for release in self.submitted["release_relationships"]:
            release["coverage_status"] = "not_checked"
        self.submitted["inventory"] = copy.deepcopy(self.inventory)
        self.submitted["comparisons"] = [self._public(receipt) for receipt in self.comparison_receipts]
        self.submitted["shared_variable_findings"] = self._shared_findings(report)
        self.submitted["population_retention"] = {"files": names, "instruction": "Retain every declared population/sample; a master recommendation excludes no respondents."}
        for group in self.submitted["relationships"]:
            chosen = group["master_recommendation"]["file"]
            dataset = next((d for d in report["datasets"] if d["file"] == chosen), {})
            topics = dataset.get("topics", [])
            relevant = set(topics) & {"labor_force", "employment", "unemployment", "hours", "earnings", "industry", "occupation"}
            check = "Employment-topic coverage is not established for the suggested starting file."
            if relevant:
                check = "Reported employment-related topics: " + ", ".join(sorted(relevant)) + ". Confirm their adequacy for harmonization."
                if not dataset.get("evidence"):
                    check += " Content evidence is not cited at dataset level; suitability remains unverified."
            group["master_recommendation"]["employment_topic_check"] = check
        return {"status": self.classification_status(), "reason": "Relationship description recorded for human review; this stage is complete."}

    def _validate_master(self, group, report, superseded):
        recommendation = group["master_recommendation"]
        self._citations(recommendation["evidence"])
        descriptions = {d["file"]: d for d in report["datasets"]}
        eligible = [name for name in group["files"] if descriptions[name]["role"] not in {"supplemental_lookup", "unknown"} and name not in superseded]
        if set(recommendation["eligible_files"]) != set(eligible):
            raise ClassificationError("Master eligibility must include every known respondent file in the group except documented superseded releases; lookups are ineligible.")
        if recommendation["file"] is None:
            if recommendation["criterion"] != "deferred":
                raise ClassificationError("An absent master recommendation must be deferred.")
            return
        normalize = lambda text: " ".join(text.casefold().split())
        units = {normalize(descriptions[name]["unit"]) for name in eligible}
        populations = {normalize(descriptions[name]["population"]) for name in eligible}
        if (not eligible or len(units) != 1 or "unknown" in units
                or group["classification"] in {"uncertain", "combination"}
                or any(descriptions[name]["population_scope"] == "unknown" for name in eligible)
                or (group["classification"] == "modular" and (len(populations) != 1 or "unknown" in populations))):
            raise ClassificationError("Defer the master recommendation when units, population scopes or combined layouts are not comparable.")
        facts = {d["file"]: d for d in self.inventory}
        periods = {normalize(descriptions[name]["period"]) for name in eligible}
        starts = {descriptions[name]["period_start"] for name in eligible}
        temporal_pool = (group["classification"] == "pooled_cross_section" and
                         (len(periods) > 1 or len(starts) > 1 or any(descriptions[name]["role"] == "sample_period" and normalize(descriptions[name]["period"]) == "unknown" for name in eligible)))
        if group["classification"] == "rotation_panel" or temporal_pool:
            scores = {name: descriptions[name]["period_start"] for name in eligible}
            criterion, choose = "earliest_period", min
        else:
            column = "variable_count" if group["classification"] == "modular" else "rows"
            scores = {name: facts.get(name, {}).get(column) for name in eligible}
            criterion, choose = ("most_variables" if column == "variable_count" else "most_observations"), max
        if any(value is None for value in scores.values()):
            raise ClassificationError("Missing measured counts or documented periods require a deferred master recommendation.")
        best = choose(scores.values())
        tied = sorted(name for name in eligible if scores[name] == best)
        if len(tied) > 1:
            criterion = "filename_tiebreak"
        if recommendation["file"] != tied[0] or recommendation["criterion"] != criterion:
            raise ClassificationError("The recommendation must follow the measured group criterion and exact-filename tie break.")

    def _shared_findings(self, report):
        facts = {d["file"]: d for d in self.inventory}
        descriptions = {d["file"]: d for d in report["datasets"]}
        findings = []
        for group in report["relationships"]:
            master = group["master_recommendation"]["file"]
            if not master:
                continue
            left = {v["name"]: v for v in facts.get(master, {}).get("variables", [])}
            for using in group["files"]:
                if using == master:
                    continue
                right = {v["name"]: v for v in facts.get(using, {}).get("variables", [])}
                receipts = [r for r in self.comparison_receipts if r.get("master") == master and r.get("using") == using]
                receipt = receipts[-1] if receipts else {}
                measured = {v["name"]: v for v in receipt.get("variables", [])}
                identifiers = {name for pair in receipt.get("identifiers", []) for name in pair.values()}
                for name in sorted(set(left) & set(right) - identifiers):
                    a, b = left[name], right[name]
                    differences = [field for field in ("type", "storage_type", "label", "category_definitions", "format", "missing_handling") if a.get(field) != b.get(field)]
                    result = measured.get(name, {})
                    conflicts = sorted(set(differences) | set(result.get("metadata_conflicts", [])))
                    weight = bool(re.search(r"weight|multiplier|raising factor|\bwgt\b|\bw[0-9]*\b", " ".join(str(v) for v in (name, a.get("label", ""), b.get("label", ""))), re.I))
                    recommendation = result.get("recommendation", "unverified")
                    normalize = lambda value: " ".join(value.casefold().split())
                    unknown = {"", "unknown", "not established", "not assessed", "unspecified", "uncertain", "n/a", "na"}
                    population = normalize(descriptions[master]["population"])
                    period = normalize(descriptions[master]["period"])
                    same_scope = (group["classification"] == "modular"
                                  and population not in unknown and period not in unknown
                                  and population == normalize(descriptions[using]["population"])
                                  and period == normalize(descriptions[using]["period"])
                                  and descriptions[master]["population_scope"] != "unknown"
                                  and descriptions[master]["population_scope"] == descriptions[using]["population_scope"])
                    if conflicts or not same_scope:
                        recommendation = "review"
                    findings.append({"master": master, "using": using, "variable": name,
                                     "status": result.get("status", "unverified"), "recommendation": recommendation,
                                     "metadata_conflicts": conflicts, "counts": result.get("counts", {}),
                                     "weight_related": weight,
                                     "scope_note": "Preserve each sample/period file's values. Matching local identifiers or equal values do not establish the same people or interchangeable weights."
                                     if not same_scope else "Modular comparison; any retain-master suggestion is limited to measured matched rows and compatible metadata."})
        return findings

    def classification_status(self):
        report = self.submitted
        review_needed = any(g["classification"] == "uncertain" or g["uncertainties"] or g["questions_for_human"]
                            or g["master_recommendation"]["file"] is None for g in report["relationships"])
        review_needed |= any(d["population_scope"] == "employment_only" for d in report["datasets"])
        review_needed |= any(f["recommendation"] != "retain_master" for f in report.get("shared_variable_findings", []))
        review_needed |= any(r["certainty"] == "unverified" or r["questions_for_human"] for r in report["release_relationships"])
        review_needed |= any(r["kind"] in {"duplicate", "precombined"} for r in report["release_relationships"])
        review_needed |= any(d["role"] == "unknown" for d in report["datasets"])
        review_needed |= any(g["master_recommendation"]["employment_topic_check"].startswith("Employment-topic coverage is not") for g in report["relationships"])
        review_needed |= bool(report["overall_judgment"]["uncertainties"] or report["overall_judgment"]["questions_for_human"])
        return "needs_review" if review_needed else "classified"

    def dispatch(self, name, args):
        started = self.clock()
        ok = False
        try:
            if name not in READ_TOOLS | {COMPARE_TOOL, SUBMIT_TOOL}:
                raise ClassificationError("Tool is not available in the descriptive review stage.")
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
            elif name == COMPARE_TOOL:
                payload = self._compare(args)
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
    return {"schema_version": 2, "summary": reason,
            "datasets": [{"file": name, "description": "Not established from available evidence", "unit": "unknown",
                          "population": "unknown", "period": "unknown", "role": "unknown", "topics": ["unknown"],
                          "population_scope": "unknown", "period_start": None, "evidence": []} for name in tools.datasets],
            "overall_judgment": {"classification": "uncertain", "basis": reason, "evidence": [], "uncertainties": [reason], "questions_for_human": []},
            "release_relationships": [], "inventory": copy.deepcopy(tools.inventory), "comparisons": [], "shared_variable_findings": [],
            "relationships": [{"id": "unresolved", "name": "Relationships awaiting evidence", "files": list(tools.datasets),
                               "classification": "uncertain", "modular_kind": "not_applicable", "components": [],
                               "basis": "A supported description was not submitted in this session.", "evidence": [],
                               "master_recommendation": {"file": None, "criterion": "deferred", "eligible_files": [], "basis": reason, "evidence": []},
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
                + "\nLocally measured inventory evidence source:\n" + json.dumps(tools.inventory_source, ensure_ascii=False)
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
            try:
                tools._check_review_snapshots()
            except ClassificationError as exc:
                result.update(status="failed", classification=None, submitted=False, reason=str(exc))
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
