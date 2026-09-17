"""Match GLD concepts independently against published assembly datasets.

Workbook labels supplement the assembled metadata through exact source lineage.
Their provenance and uncertainty remain visible; neither source nor assembled
data is relabelled. Suggestions go into a separate workbook with its own reviews.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import build_profiles
import completeness
import python_profiles
import variable_applicability as applicability
import workbook_applicability
import workbook_metadata as label_metadata

REPORT_NAME = "assembled-applicability.json"
REPORT_MARKDOWN = "assembled-applicability.md"
LINEAGE_SHEET = "assembly_lineage"


def _report_directory(root: Path, identity: str) -> Path:
    if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", identity):
        return root / identity
    stem = re.sub(r"[^A-Za-z0-9_-]", "_", identity)[:48]
    return root / (stem + "_" + hashlib.sha256(identity.encode("utf-8")).hexdigest()[:12])


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_outputs(assembly: dict) -> list[dict]:
    """Bind all matching inputs to the completed assembly before any call."""
    import pyreadstat

    if not isinstance(assembly, dict) or assembly.get("status") != "assembled":
        raise ValueError("assembly has not successfully published its datasets")
    outputs = assembly.get("outputs")
    if not isinstance(outputs, list) or not outputs:
        raise ValueError("assembly published no datasets")
    checked, ids, names, parents = [], set(), set(), set()
    for output in outputs:
        if not isinstance(output, dict):
            raise ValueError("invalid assembly output record")
        identity = output.get("id")
        if (not isinstance(identity, str) or not identity or len(identity) > 255
                or identity in {".", ".."} or "/" in identity or "\\" in identity
                or any(ord(c) < 32 for c in identity)):
            raise ValueError("assembly output has an invalid id")
        path = Path(str(output.get("path") or ""))
        if not path.is_absolute() or path.suffix.lower() != ".dta" or not path.is_file():
            raise ValueError(f"{identity}: published dataset is missing or invalid")
        # Keep the active short path for IO. Resolving a Windows junction can
        # expand it back into the long path the caller intentionally avoided.
        canonical = path.resolve()
        if identity.casefold() in ids or path.name.casefold() in names:
            raise ValueError("assembly output ids and filenames must be unique")
        ids.add(identity.casefold())
        names.add(path.name.casefold())
        parents.add(canonical.parent)
        expected = output.get("sha256") or (output.get("fingerprint") or {}).get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", expected):
            raise ValueError(f"{identity}: assembly output has no valid content fingerprint")
        if _sha256(path) != expected.lower():
            raise ValueError(f"{identity}: assembled dataset changed after publication")
        _, meta = pyreadstat.read_dta(str(path), metadataonly=True)
        columns = list(meta.column_names)
        if (not columns or not meta.number_rows or
                columns != output.get("columns") or meta.number_rows != output.get("rows")):
            raise ValueError(f"{identity}: dataset rows/columns do not match the assembly record")
        sources = output.get("sources")
        if not isinstance(sources, list) or not sources or any(not isinstance(s, str) or not s for s in sources):
            raise ValueError(f"{identity}: assembly source inventory is missing")
        metadata_sources = output.get("metadata_sources", [])
        if (not isinstance(metadata_sources, list) or len(metadata_sources) != len(set(metadata_sources))
                or any(not isinstance(source, str) or not source for source in metadata_sources)
                or set(metadata_sources) & set(sources)):
            raise ValueError(f"{identity}: invalid covered metadata source inventory")
        lineage = output.get("lineage")
        if not isinstance(lineage, dict) or set(lineage) - set(columns):
            raise ValueError(f"{identity}: column lineage is missing or invalid")
        for column, origins in lineage.items():
            if not isinstance(origins, list):
                raise ValueError(f"{identity}/{column}: invalid source lineage")
            for origin in origins:
                if (not isinstance(origin, dict) or origin.get("dataset") not in sources + metadata_sources
                        or not isinstance(origin.get("variable"), str) or not origin["variable"]):
                    raise ValueError(f"{identity}/{column}: invalid source lineage")
                if origin["dataset"] in metadata_sources:
                    _validate_metadata_origin(assembly, output, column, origin, origins)
        actual_aliases = {origin["dataset"] for origins in lineage.values() for origin in origins} - set(sources)
        if actual_aliases != set(metadata_sources):
            raise ValueError(f"{identity}: covered metadata source inventory disagrees with lineage")
        checked.append({**output, "path": path, "sha256": expected.lower()})
    if len(parents) != 1:
        raise ValueError("assembled datasets must share one publication directory")
    if assembly.get("datasets_dir") and Path(assembly["datasets_dir"]).resolve() not in parents:
        raise ValueError("assembled dataset paths disagree with the publication directory")
    manifest = assembly.get("manifest_path")
    manifest_hash = assembly.get("manifest_sha256")
    if manifest_hash is not None:
        if not manifest or not Path(manifest).is_file() or _sha256(Path(manifest)) != manifest_hash:
            raise ValueError("assembly manifest changed after publication")
    return checked


def _validate_metadata_origin(assembly: dict, output: dict, column: str, origin: dict,
                              column_origins: list[dict]) -> None:
    """Only verified component mappings can add nonphysical label contributors."""
    fingerprints = assembly.get("source_fingerprints") or {}
    def valid_fingerprint(value):
        return (isinstance(value, dict)
                and re.fullmatch(r"[0-9a-fA-F]{64}", str(value.get("sha256") or ""))
                and type(value.get("size")) is int and value["size"] > 0)
    for decision in assembly.get("file_decisions") or []:
        target = decision.get("duplicate_of")
        if (decision.get("file") == origin["dataset"] and decision.get("disposition") == "exclude"
                and decision.get("exclusion_reason") == "duplicate" and target in output["sources"]
                and valid_fingerprint(fingerprints.get(target))
                and fingerprints.get(origin["dataset"]) == fingerprints[target]
                and any(raw["dataset"] == target and raw["variable"] == origin["variable"]
                        and raw.get("reshape_slot") == origin.get("reshape_slot") for raw in column_origins)):
            return
    for proof in assembly.get("coverage_checks") or []:
        if (not isinstance(proof, dict) or proof.get("status") != "covered"
                or proof.get("component") != origin["dataset"]
                or proof.get("combined") not in output["sources"]
                or proof.get("missing_rows") != 0
                or proof.get("matched_rows") != proof.get("component_rows")):
            continue
        proofs = proof.get("source_fingerprints") or {}
        for source in (proof["component"], proof["combined"]):
            recorded = fingerprints.get(source)
            if not valid_fingerprint(recorded) or proofs.get(source) != recorded:
                break
        else:
            for mapping in proof.get("columns") or []:
                if (mapping.get("status") == "covered" and mapping.get("component_variable") == origin["variable"]
                        and any(raw["dataset"] == proof["combined"]
                                and raw["variable"] == mapping.get("combined_variable")
                                and raw.get("reshape_slot") == origin.get("reshape_slot")
                                for raw in column_origins)):
                    return
    raise ValueError(f"{output['id']}/{column}: metadata contributor lacks current verified combined-file coverage or duplicate proof")


def _check_unchanged(outputs: list[dict]) -> None:
    for output in outputs:
        if _sha256(output["path"]) != output["sha256"]:
            raise ValueError(f"{output['id']}: assembled dataset changed during applicability")


def _label_issue(origins: list[dict]) -> str:
    # Missing optional label metadata does not establish a disagreement.
    labels = [str(origin.get("variable_label") or origin.get("label") or "").strip()
              for origin in origins if "variable_label" in origin or "label" in origin]
    nonempty = {label for label in labels if label}
    if len(nonempty) > 1:
        return "source variable labels disagree; check the question and population for each contributor"
    if nonempty and "" in labels:
        return "some contributing source variables have no label; equivalence needs review"
    return ""


def _completeness_profile(survey: Path, path: Path) -> dict:
    """Run the shared profiler with recovery disabled and the active path intact."""
    frame, meta = completeness.read_dataset(path)
    records = completeness.profile_variables(frame, meta)
    variables = []
    for record in records:
        entry = asdict(record)
        entry["value_kind"] = "string" if meta.readstat_variable_types.get(record.variable) == "string" else "numeric"
        entry["observed_count"] = len(record.observed_values)
        entry["unlabelled_count"] = len(record.unlabelled_values)
        entry["observed_values"] = record.observed_values[:50]
        entry["unlabelled_values"] = record.unlabelled_values[:50]
        variables.append(entry)
    counts = {"variables": len(records), "complete": 0, "labelled_in_dataset": 0,
              "closed_by_exact_source": 0, "partially_recovered": 0,
              "recovered_from_source_file": 0}
    for name, status in (("complete", completeness.STATUS_COMPLETE),
                         ("no_variable_label", completeness.STATUS_NO_VAR_LABEL),
                         ("no_value_labels", completeness.STATUS_NO_VALUE_LABELS),
                         ("partial_value_labels", completeness.STATUS_PARTIAL_VALUE_LABELS),
                         ("string_coded", completeness.STATUS_STRING_CODED)):
        counts[name] = sum(record.status == status for record in records)
    counts["constant"] = sum(record.is_constant for record in records)
    counts["labelled_in_dataset"] = counts["complete"]
    counts["unresolved"] = len(records) - counts["complete"]
    return {"survey": survey.name, "dataset": path.name,
            "checked_at_utc": datetime.now(timezone.utc).isoformat(),
            "complete": not counts["unresolved"], "counts": counts,
            "variables": variables, "label_scope": "published_assembly_only",
            "source_file_checked": None, "command_files_read": [],
            "ddi_files_read": [], "ddi_files_skipped": [], "sps_files_read": [],
            "sps_statements_skipped": 0, "label_conflicts": [], "candidate_documents": []}


def _overlay_labels(profile: dict, output: dict, snapshot: dict) -> dict:
    """Supplement missing labels without inventing agreement among contributors."""
    index = {(entry["dataset"], entry["variable"]): entry for entry in snapshot["entries"]}
    audit = {}
    for record in profile["variables"]:
        name = record["variable"]
        origins = output["lineage"].get(name, [])
        candidates = []
        issues = []
        for origin in origins:
            source = index.get((origin["dataset"], origin["variable"]))
            if source is None:
                issues.append("A contributing variable has no exact workbook identity.")
                continue
            candidates.append({**source, **({"reshape_slot": origin["reshape_slot"]}
                                            if "reshape_slot" in origin else {})})
        if not candidates:
            continue
        labels = {entry["variable_label"] for entry in candidates if entry["variable_label"]}
        raw_label = record.get("variable_label")
        if len(labels) > 1:
            issues.append("Contributing workbook variable labels conflict.")
        elif labels:
            label = next(iter(labels))
            if raw_label and raw_label != label:
                issues.append("Workbook variable label differs from the assembled dataset label.")
            elif not raw_label:
                record["variable_label"] = label
            if any(not entry["variable_label"] for entry in candidates):
                issues.append("Some contributors have no usable workbook variable label.")
        if any(entry.get("rejected") for entry in candidates):
            issues.append("A contributing workbook variable label was rejected.")
        category_origins = {}
        for entry in candidates:
            for category in entry["categories"]:
                category_origins.setdefault(category["code_identity"], []).append(category)
        value_labels = dict(record.get("value_labels") or record.get("string_value_labels") or {})
        # Each source variable's typed identity is authoritative; never infer a
        # string code's kind from its digits or normalize its leading zeros.
        kinds = {category["value_kind"] for values in category_origins.values() for category in values}
        if len(kinds) > 1:
            issues.append("Contributing workbook category types conflict.")
        elif kinds and record.get("value_kind") and kinds != {record["value_kind"]}:
            issues.append("Workbook category type differs from the assembled variable type.")
        else:
            kind = next(iter(kinds), None)
            raw_keys = {label_metadata.workbook_labels._identity.value_key(code, kind): code
                        for code in value_labels} if kind else {}
            for typed, categories in category_origins.items():
                label_set = {category["label"] for category in categories if category["label"]}
                if any(category.get("rejected") for category in categories):
                    issues.append("A contributing workbook category label was rejected.")
                if len(label_set) > 1:
                    issues.append("Contributing workbook category labels conflict.")
                    continue
                if not label_set:
                    continue
                label = next(iter(label_set))
                existing_key = raw_keys.get(typed)
                if existing_key is not None and value_labels[existing_key] != label:
                    issues.append("Workbook category label differs from the assembled dataset label.")
                    continue
                if existing_key is None:
                    value_labels[categories[0]["code"]] = label
                    if len(categories) < len(candidates):
                        issues.append("Some contributors have no workbook label for a supplemented category.")
        record["value_labels"] = value_labels
        uncertain = bool(issues or any(entry["uncertain"] for entry in candidates)
                         or any(category["uncertain"] for entry in candidates for category in entry["categories"]))
        metadata = {"scope": "workbook_overlay", "uncertain": uncertain,
                    "issues": sorted(set(issues)), "sources": candidates}
        record["label_metadata"] = metadata
        audit[name] = metadata
    profile["label_scope"] = "published_assembly_with_workbook_overlay"
    profile["workbook_metadata"] = label_metadata.metadata_reference(snapshot)
    profile["label_overlay"] = audit
    return audit


def _attach_lineage(result: dict, output: dict, overlay: dict | None = None) -> list[dict]:
    """Keep assembled identities primary, with every raw origin alongside."""
    acceptances = []
    result["scope"] = "assembled_output"
    result["assembly_output"] = {"id": output["id"], "dataset": output["path"].name,
                                 "sha256": output["sha256"], "sources": output["sources"],
                                 "metadata_sources": output.get("metadata_sources", [])}
    result["source_lineage"] = output["lineage"]
    for concept in result.get("concepts") or []:
        acceptance = concept.get("acceptance")
        if not isinstance(acceptance, dict):
            continue
        column = acceptance["variable"]
        origins = output["lineage"].get(column, [])
        acceptance["dataset"] = output["path"].name
        acceptance["assembled_output"] = output["id"]
        acceptance["source_contributors"] = [dict(origin) for origin in origins]
        acceptance["companion_lineage"] = {
            name: output["lineage"].get(name, []) for name in acceptance.get("companions") or []}
        issues = []
        relevant_metadata = {name: (overlay or {}).get(name) for name in
                             [column, *(acceptance.get("companions") or [])]
                             if (overlay or {}).get(name)}
        if relevant_metadata:
            acceptance["label_metadata"] = relevant_metadata
            for name, metadata in relevant_metadata.items():
                if metadata["uncertain"]:
                    issues.append(f"{name}: workbook labels are uncertain or conflicting")
        issue = _label_issue(origins)
        if not origins:
            issue = "no raw contributor is recorded for this assembled column; review its derivation"
        if issue:
            issues.append(issue)
        for name, companion_origins in acceptance["companion_lineage"].items():
            companion_issue = _label_issue(companion_origins)
            if not companion_origins:
                companion_issue = "no raw contributor is recorded; review its derivation"
            if companion_issue:
                issues.append(f"companion {name}: {companion_issue}")
        if issues:
            acceptance["lineage_review"] = "; ".join(issues)
            acceptance["certainty"] = "unsure"
            concept["status"] = "provisional"
        acceptances.append({"concept": concept["concept"], **acceptance})
    counts = result.get("counts") or {}
    counts["closed"] = sum(c.get("status") == "closed" for c in result.get("concepts") or [])
    counts["provisional"] = sum(c.get("status") == "provisional" for c in result.get("concepts") or [])
    result["counts"] = counts
    return acceptances


def _write_output_reports(result: dict, output: dict, directory: Path) -> dict[str, str]:
    paths = applicability.write_sidecars(result, directory)
    lines = ["# Assembled variable source lineage", "",
             f"Output: `{output['id']}` (`{output['path'].name}`).", "",
             "Matches name assembled columns. The raw contributors below are an audit trail, "
             "not separate raw-variable approvals. Matching uses published labels with the recorded workbook overlay; uncertain or conflicting labels require review.", ""]
    for concept in result.get("concepts") or []:
        entry = concept.get("acceptance")
        if not isinstance(entry, dict):
            continue
        origins = "; ".join(f"{o['dataset']} / {o['variable']}" for o in entry["source_contributors"])
        lines.append(f"- `{concept['concept']}` ← `{entry['variable']}`: {origins or 'no raw contributor recorded'}.")
        if entry.get("lineage_review"):
            lines.append(f"  Review: {entry['lineage_review']}.")
    lineage_path = directory / "assembly_lineage.md"
    applicability._write_atomic(lineage_path, "\n".join(lines) + "\n")
    return {**{key: str(value) for key, value in paths.items()}, "lineage": str(lineage_path)}


def _profile_workbook(survey: Path, metadata: Path, outputs: list[dict]) -> Path:
    project = metadata.parent / "assembled-varprofile"
    project.mkdir(parents=True, exist_ok=True)
    for name in build_profiles.COPIED:
        shutil.copytree(build_profiles.PROFILER_SOURCE / name, project / name, dirs_exist_ok=True)
    stub = re.sub(r"[^A-Za-z0-9_-]+", "_", survey.name).strip("_") + "_assembled"
    workbook = build_profiles.workbook_path(project, stub)
    reason = python_profiles.build_from_datasets(
        project_root=project, stata_dir=outputs[0]["path"].parent, stub=stub,
        workbook=workbook, files=[entry["path"].name for entry in outputs],
        log_path=project / "logs" / "assembled_profiles.log")
    if reason:
        raise RuntimeError(f"assembled workbook build failed: {reason}")
    return workbook


def _write_workbook(workbook: Path, acceptances: list[dict], outputs: list[dict], *, snapshot: dict | None = None) -> dict:
    """Preserve human reviews and publish proposals plus a lineage audit."""
    import openpyxl

    before = _sha256(workbook)
    staged = workbook.with_name(workbook.stem + ".applicability.xlsx")
    shutil.copy2(workbook, staged)
    try:
        current = {(entry["dataset"], entry["variable"]) for entry in acceptances}
        book = openpyxl.load_workbook(staged)
        retired = 0
        try:
            sheet = book[workbook_applicability.PROFILE_SHEET]
            headers = {cell.value: cell.column for cell in sheet[1]}
            for row in sheet.iter_rows(min_row=2):
                value = lambda name: row[headers[name] - 1].value
                key = (value("source_dataset"), value("variable"))
                if str(value("harmonizer_review_status") or "").casefold() == "machine_proposed" and key not in current:
                    row[headers["harmonizer_review_status"] - 1].value = "needs_review"
                    note = row[headers["harmonizer_note"] - 1]
                    note.value = "Current assembled applicability did not confirm the previous suggestion. " + str(note.value or "")
                    note.data_type = "s"
                    retired += 1
            if LINEAGE_SHEET in book:
                del book[LINEAGE_SHEET]
            audit = book.create_sheet(LINEAGE_SHEET)
            audit.append(["output_id", "assembled_dataset", "assembled_column", "source_dataset",
                          "source_variable", "source_variable_label", "review_note", "output_sha256",
                          "reshape_slot", "workbook_variable_label", "workbook_label_source",
                          "workbook_review_status", "workbook_label_uncertain", "label_workbook_sha256"])
            metadata_index = {(entry["dataset"], entry["variable"]): entry
                              for entry in (snapshot or {}).get("entries", [])}
            for output in outputs:
                for column in output["columns"]:
                    origins = output["lineage"].get(column, [])
                    for origin in origins or [{}]:
                        source_metadata = metadata_index.get((origin.get("dataset"), origin.get("variable")), {})
                        audit.append([output["id"], output["path"].name, column,
                                      origin.get("dataset", ""), origin.get("variable", ""),
                                      origin.get("variable_label", origin.get("label", "")),
                                      _label_issue(origins) if origins else "No raw contributor recorded",
                                      output["sha256"],
                                      json.dumps(origin["reshape_slot"], ensure_ascii=False)
                                      if "reshape_slot" in origin else "",
                                      source_metadata.get("variable_label"), source_metadata.get("label_source"),
                                      source_metadata.get("review_status"), source_metadata.get("uncertain"),
                                      ((snapshot or {}).get("fingerprint") or {}).get("sha256")])
            for row in audit:
                for cell in row:
                    if isinstance(cell.value, str):
                        cell.data_type = "s"
            audit.freeze_panes = "A2"
            audit.auto_filter.ref = audit.dimensions
            book.save(staged)
        finally:
            book.close()
        changes = workbook_applicability.apply(staged, acceptances)
        changes["workbook"] = str(workbook)
        changes["retired_machine"] = retired
        _check_unchanged(outputs)
        if _sha256(workbook) != before:
            raise ValueError("assembled workbook changed while applying proposals; newer reviews were kept")
        if snapshot is not None:
            label_metadata.assert_unchanged(snapshot)
        staged.replace(workbook)
        return changes
    finally:
        staged.unlink(missing_ok=True)


def _write_summary(summary: dict, metadata: Path, durable: Path) -> None:
    applicability._write_atomic(metadata / REPORT_NAME, json.dumps(summary, indent=2, default=str) + "\n")
    cell = lambda value: str(value).replace("|", "\\|").replace("\n", " ")
    lines = ["# GLD variable suggestions after assembly", "",
             f"Status: **{summary['status']}**.", "",
             "Each published output is checked independently. Matches are suggestions for review, "
             "not approved harmonization decisions. Published dataset labels and exact workbook labels "
             "were used without changing data. Uncertain or conflicting source labels make the suggestion uncertain.", "",
             "| Output | Status | GLD matched | Uncertain | No match |",
             "|---|---|---:|---:|---:|"]
    for entry in summary["outputs"]:
        counts = entry.get("counts") or {}
        shown = [counts.get(key, 0) if entry.get("status") == "complete" else "—"
                 for key in ("closed", "provisional", "open")]
        lines.append(f"| {cell(entry['id'])} | {cell(entry['status'])} | "
                     + " | ".join(str(value) for value in shown) + " |")
    if not summary["outputs"]:
        lines.append("| No current assembled output | Not checked | — | — | — |")
    lines.append("")
    if summary["workbook"]:
        relative = "../" + Path(summary["workbook"]).relative_to(durable.parent).as_posix()
        lines += [f"Separate assembled-data workbook: [Open workbook](<{relative}>).", "",
                  "The raw-data workbook was not changed. The assembly_lineage sheet records "
                  "the contributing raw files and columns. Existing human reviews in the "
                  "assembled workbook were preserved.", ""]
    else:
        lines += ["No assembled-data workbook is marked current for this matching pass. "
                  "Existing workbooks remain available for their review history.", ""]
    for entry in summary["outputs"]:
        reports = entry.get("reports") or {}
        if reports.get("md"):
            path = Path(reports["md"]).relative_to(durable).as_posix()
            lines.append(f"- {cell(entry['id'])}: [matching details](<{path}>).")
        if reports.get("lineage"):
            path = Path(reports["lineage"]).relative_to(durable).as_posix()
            lines.append(f"- {cell(entry['id'])}: [source lineage](<{path}>).")
    if summary["issues"]:
        lines += ["", "## Issues", ""]
        lines.extend(f"- {cell(issue)}" for issue in summary["issues"])
    applicability._write_atomic(metadata / REPORT_MARKDOWN, "\n".join(lines) + "\n")


def run(survey: Path, metadata_dir: Path, assembly_result: dict, adapter: Any,
        *, schema_root: Path | None = None,
        durable_metadata_dir: Path | None = None,
        workbook_metadata: dict | None = None) -> dict:
    """Profile and match each real assembly output, without touching raw books.

    A failed output or model call cannot masquerade as a current acceptance.
    Successful outputs can still produce a partial result and review workbook.
    """
    survey, metadata = Path(survey), Path(metadata_dir)
    durable = Path(durable_metadata_dir) if durable_metadata_dir is not None else metadata
    root = metadata / "assembled-applicability"
    root.mkdir(parents=True, exist_ok=True)
    summary: dict[str, Any] = {"status": "failed", "outputs": [], "workbook": None,
                               "changes": {}, "issues": []}
    try:
        # Previous final matches are invalidated even when this assembly failed.
        for directory in root.iterdir():
            if directory.is_dir():
                applicability.remove_stale_outputs(directory)
                (directory / "assembly_lineage.md").unlink(missing_ok=True)
        outputs = _validate_outputs(assembly_result)
        snapshot = (workbook_metadata if workbook_metadata is not None
                    else label_metadata.load_metadata(survey))
        label_metadata.assert_unchanged(snapshot)
        summary["label_workbook"] = label_metadata.metadata_reference(snapshot)
        summary["issues"].extend(snapshot.get("issues") or [])
        acceptances = []
        successes = 0
        for output in outputs:
            directory = _report_directory(root, output["id"])
            directory.mkdir(parents=True, exist_ok=True)
            entry: dict[str, Any] = {"id": output["id"], "dataset": output["path"].name,
                                     "sha256": output["sha256"], "status": "failed"}
            summary["outputs"].append(entry)
            try:
                _check_unchanged([output])
                label_metadata.assert_unchanged(snapshot)
                profile = _completeness_profile(survey, output["path"])
                overlay = (_overlay_labels(profile, output, snapshot)
                           if snapshot["status"] == "ready" else {})
                completeness.write_reports(profile, directory)
                result = applicability.run_applicability(
                    output["path"].parent, directory, adapter, schema_root=schema_root,
                    dataset_names=[output["path"].name])
                _check_unchanged([output])
                label_metadata.assert_unchanged(snapshot)
                result["label_workbook"] = label_metadata.metadata_reference(snapshot)
                result["label_overlay"] = overlay
                chosen = _attach_lineage(result, output, overlay)
                entry.update(result=result, counts=result.get("counts") or {},
                             reports=_write_output_reports(result, output, directory))
                if result.get("status") not in {"applicability_ready", "nothing_accepted"} or result.get("failures"):
                    raise ValueError(f"applicability ended with {result.get('status')}")
                entry["status"] = "complete"
                acceptances.extend(chosen)
                successes += 1
            except Exception as exc:
                entry["error"] = f"{type(exc).__name__}: {exc}"
                summary["issues"].append(f"{output['id']}: {entry['error']}")
        _check_unchanged(outputs)
        if not successes:
            raise ValueError("no assembled output completed applicability")
        label_metadata.assert_unchanged(snapshot)
        workbook = _profile_workbook(survey, metadata, outputs)
        label_metadata.assert_unchanged(snapshot)
        summary["changes"] = _write_workbook(workbook, acceptances, outputs, snapshot=snapshot)
        summary["workbook"] = str(workbook)
        summary["workbook_sha256"] = _sha256(workbook)
        summary["status"] = "complete" if successes == len(outputs) else "partial"
    except Exception as exc:
        summary["issues"].append(f"{type(exc).__name__}: {exc}")
        for entry in summary["outputs"]:
            directory = _report_directory(root, entry["id"])
            applicability.remove_stale_outputs(directory)
            (directory / "assembly_lineage.md").unlink(missing_ok=True)
            entry.pop("reports", None)
            entry.pop("result", None)
            entry["status"] = "invalidated"
    def durable_path(value: str) -> str:
        return str(durable.parent / Path(value).relative_to(metadata.parent))

    if summary["workbook"]:
        summary["workbook"] = durable_path(summary["workbook"])
    if summary["changes"].get("workbook"):
        summary["changes"]["workbook"] = durable_path(summary["changes"]["workbook"])
    for entry in summary["outputs"]:
        if entry.get("reports"):
            entry["reports"] = {kind: durable_path(value) for kind, value in entry["reports"].items()}
    _write_summary(summary, metadata, durable)
    return summary
