"""Parse GLD .do bytes from GitHub without retaining source files."""
from __future__ import annotations
import hashlib
import re
from collections import Counter
from pathlib import Path
from typing import Any
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "corpus" / "gld_blocks_current.jsonl"
OPEN_TAG = re.compile(r"^\s*\*\s*<_(?P<name>.+?)_>.*$")
OPEN_TAG_MISSING_FINAL_UNDERSCORE = re.compile(r"^\s*\*\s*<_(?P<name>.+?)>.*$")
OPEN_TAG_MISSING_LEADING_UNDERSCORE = re.compile(r"^\s*\*\s*<(?P<name>[A-Za-z][A-Za-z0-9_]*)_>\s*$")
OPEN_TAG_BARE = re.compile(r"^\s*\*\s*<(?P<name>[A-Za-z][A-Za-z0-9_]*)>\s*$")
CLOSE_TAG = re.compile(r"^\s*\*\s*</_(?P<name>.+?)_>\s*$")
MISSING_ANGLE_CLOSE = re.compile(r"^\s*\*\s*</_(?P<name>.+?)_\s*$")
NOTE_OPEN = re.compile(r"^\s*/\*\s*<_(?P<name>.+?_note)_>\s*$")
NOTE_CLOSE_REPEAT = re.compile(r"^\s*\*\s*<_(?P<name>.+?_note)_>\s*\*/\s*$")
NOTE_CLOSE_STAR_SLASH = re.compile(r"^\s*\*\s*</_(?P<name>.+?_note)_>\s*\*/\s*$")
STAR_NOTE_OPEN = re.compile(r"^\s*\*\s*<_(?P<name>.+?_note)_?>\s*$")
STAR_NOTE_CLOSE = re.compile(r"^\s*\*\s*</_(?P<name>.+?_note)_?>\s*$")
ASSEMBLY_FALLBACK_MARKER = re.compile(r"(?:datalibweb|program name)", re.I)
NOTE_CLOSE_MISSING_LEADING_ASTERISK_AND_UNDERSCORE = re.compile(r"^\s*<_(?P<name>.+?_note)>\s*\*/\s*$")
GENERIC_NOTE_OPEN = re.compile(r"^\s*\*\s*<_note_>\s*$")
GENERIC_NOTE_CLOSE = re.compile(r"^\s*\*\s*</_note_>\s*$")
NOTE_CLOSE_RELAXED = re.compile(r"^\s*\*?\s*</?_(?P<name>.+?_note(?:_note)*)(?:_?>?)\s*\*/\s*$")
NOTE_CLOSE_STANDARD = re.compile(r"^\s*</_(?P<name>.+?_note)_>\s*\*/\s*$")
NOTE_CLOSE_MISSING_UNDERSCORE = re.compile(r"^\s*</_(?P<name>.+?_note)>\s*\*/\s*$")
NOTE_CLOSE_MISSING_LEADING_ASTERISK = re.compile(r"^\s*<_(?P<name>.+?_note)_>\s*\*/\s*$")
NOTE_CLOSE_REPEAT_MISSING_UNDERSCORE = re.compile(r"^\s*\*\s*<_(?P<name>.+?_note)>\s*\*/\s*$")
ASSEMBLY_MARKER = re.compile(r"1\.3\s*(?::|-)?\s*(?:database assembly|merge household and people files)", re.I)
FILENAME = re.compile(r"^(?P<country>[A-Z]{3})_(?P<year>\d{4})_(?P<survey>.+?)_(?P<study_version>V\d+)_M_(?P<harmonization_version>V\d+)(?P<name_suffix>_A_GLD_ALL|_A_GLD|_ALL_GLD)\.do$", re.I)
def decode_source(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "latin-1"):
        try: return content.decode(encoding)
        except UnicodeDecodeError: pass
    raise ValueError("Source bytes cannot be decoded.")
def git_blob_sha(content: bytes) -> str: return hashlib.sha1(f"blob {len(content)}\0".encode() + content).hexdigest()
def tag_name(match: re.Match[str]) -> str: return " ".join(match.group("name").split())
def note_base(name: str) -> str: return re.sub(r"(?:_note)+$", "", name)
def document_metadata(filename: str, p: dict[str, Any]) -> dict[str, Any]:
    match = FILENAME.match(filename)
    if not match: raise ValueError(f"Unexpected GLD filename: {filename}")
    f = match.groupdict()
    suffix = f["name_suffix"].upper()
    filename_variants = {"_A_GLD_ALL": ("standard", None), "_A_GLD": ("accepted_variant", "missing_all_suffix"), "_ALL_GLD": ("accepted_variant", "all_before_gld_missing_a_marker")}
    filename_status, filename_variant = filename_variants[suffix]
    document_id = f"{f['country']}_{f['year']}_{f['survey']}_{f['study_version']}_M_{f['harmonization_version']}_A_GLD"
    return {"document_id": document_id, "filename_status": filename_status, "filename_variant": filename_variant, "country": f["country"], "year": int(f["year"]), "survey": f["survey"], "study_version": f["study_version"], "harmonization_version": f["harmonization_version"], "source_file": filename, "source_path": p["path"], "repository": p["repository"], "commit": p["repository_commit"], "git_blob_sha": p["git_blob_sha"], "source_permalink": p["source_permalink"], "raw_url": p["raw_url"], "sha256": p["sha256"]}
def recovery_rule(meta: dict[str, Any], kind: str, start: int, end: int, name: str) -> dict[str, Any]:
    rationale = {"mismatched_closing_tag": "A tagged block has a differently named closing tag.", "duplicate_closing_tag": "A matching close repeats after only blank lines or comments.", "missing_close_angle_bracket": "A matching close is missing only its final angle bracket.", "implicit_close_before_next_tag": "A code-containing block is immediately followed by a new opening tag without a close.", "documentation_note_missing_close_underscore": "A documentation-note close is missing only the underscore before its angle bracket.", "documentation_note_missing_leading_asterisk": "A documentation-note close is missing only its leading asterisk.", "documentation_note_missing_close_underscore_repeat": "A repeated documentation-note close is missing only its final underscore.", "documentation_note_star_marker": "A star-style documentation note uses a supported alternate opening or closing marker.", "reversed_closing_as_opening": "A closing marker is repeated around executable code, so the first marker is treated as a reversed opening.", "opening_tag_missing_final_underscore": "An opening marker is missing only the underscore before its final angle bracket.", "opening_tag_missing_leading_underscore": "An opening marker is missing only the underscore immediately after its opening angle bracket.", "missing_opening_marker": "A block opening is absent but neighboring tag boundaries and variable-specific code identify its extent.", "tag_inside_block_comment": "A tag-looking marker occurs inside a standalone multiline comment and is ignored.", "implicit_assembly_section": "A supported preamble identifies the assembly section before the first variable block.", "documentation_note_missing_leading_asterisk_and_underscore": "A documentation-note close is missing its leading asterisk and final underscore.", "generic_nested_documentation_note": "A generic note marker is nested inside an active variable block.", "documentation_note_implicit_close_before_parent": "A documentation note is followed immediately by its parent variable opening.", "documentation_note_relaxed_close": "A documentation-note close uses a supported incomplete delimiter form.", "opening_tag_missing_all_delimiters": "An opening marker omits both boundary underscores.", "malformed_opening_with_mismatched_close": "A malformed opening identifies the block while its closing marker uses a different name."}[kind]
    families = {"documentation_note_missing_close_underscore": "block_comment_tag", "documentation_note_missing_leading_asterisk": "block_comment_tag", "documentation_note_missing_close_underscore_repeat": "block_comment_tag", "documentation_note_star_marker": "block_comment_tag", "tag_inside_block_comment": "block_comment_tag", "missing_close_angle_bracket": "delimiter_omission", "opening_tag_missing_final_underscore": "delimiter_omission", "opening_tag_missing_leading_underscore": "delimiter_omission", "missing_opening_marker": "delimiter_omission", "duplicate_closing_tag": "duplicate_marker", "implicit_close_before_next_tag": "duplicate_marker", "mismatched_closing_tag": "inverted_marker", "reversed_closing_as_opening": "inverted_marker", "implicit_assembly_section": "assembly_section", "documentation_note_missing_leading_asterisk_and_underscore": "block_comment_tag", "generic_nested_documentation_note": "block_comment_tag", "documentation_note_implicit_close_before_parent": "block_comment_tag", "documentation_note_relaxed_close": "block_comment_tag", "opening_tag_missing_all_delimiters": "delimiter_omission", "malformed_opening_with_mismatched_close": "delimiter_omission"}
    value = f"{meta['source_path']}|{kind}|{start}|{end}|{name}"
    return {"rule_id": f"AUTO-{hashlib.sha1(value.encode()).hexdigest()[:12].upper()}", "rule_origin": "python", "rule_family": families.get(kind, "inverted_marker"), "recovery_type": kind, "rationale": rationale}
def add_issue(items: list[dict[str, Any]], meta: dict[str, Any], kind: str, line: int, **details: Any) -> None: items.append({"document_id": meta["document_id"], "source_file": meta["source_file"], "source_path": meta["source_path"], "issue_type": kind, "line": line, **details})
def parse_content(filename: str, content: bytes, provenance: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    meta, text = document_metadata(filename, provenance), decode_source(content)
    lines, records, issues, events = text.splitlines(keepends=True), [], [], []
    active = note_active = None; last_closed = None; assembly_line = first_block_line = None; comment_active = False; tags = Counter()
    def emit(active_block: dict[str, Any], end: int, kind: str | None = None) -> None:
        name, start = active_block["name"], active_block["start_line"]
        record = {**meta, "segment_id": f"{meta['document_id']}:{name}:{start}", "segment_type": "harmonization_block", "name": name, "start_line": start, "end_line": end, "raw_text": "".join(lines[start - 1:end]), "parse_status": "recovered_with_exception" if kind else "parsed"}
        if kind:
            rule = recovery_rule(meta, kind, start, end, name); record.update({"recovery_type": kind, "recovery_rule_id": rule["rule_id"], "recovery_rule_origin": "python", "recovery_rule_family": rule["rule_family"], "recovery_rationale": rule["rationale"]}); events.append({**rule, "decision": "auto_recovered", "source_file": filename, "source_path": meta["source_path"], "segment_id": record["segment_id"], "start_line": start, "end_line": end, "block_name": name})
        records.append(record)
    for number, line in enumerate(lines, 1):
        if assembly_line is None and ASSEMBLY_MARKER.search(line): assembly_line = number
        note_open = NOTE_OPEN.match(line) or STAR_NOTE_OPEN.match(line) or (GENERIC_NOTE_OPEN.match(line) if active else None)
        note_close = NOTE_CLOSE_REPEAT.match(line) or NOTE_CLOSE_STAR_SLASH.match(line) or NOTE_CLOSE_STANDARD.match(line) or NOTE_CLOSE_MISSING_UNDERSCORE.match(line) or NOTE_CLOSE_MISSING_LEADING_ASTERISK.match(line) or NOTE_CLOSE_REPEAT_MISSING_UNDERSCORE.match(line) or STAR_NOTE_CLOSE.match(line) or NOTE_CLOSE_MISSING_LEADING_ASTERISK_AND_UNDERSCORE.match(line) or GENERIC_NOTE_CLOSE.match(line) or NOTE_CLOSE_RELAXED.match(line)
        if note_active:
            repeated_generic_note_close = bool(note_active.get("marker_name") == "note" and GENERIC_NOTE_OPEN.match(line))
            implicit_note_close = False
            if not note_close and not repeated_generic_note_close:
                base_for_next = note_base(note_active["name"])
                next_variable = OPEN_TAG.match(line) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(line) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(line) or OPEN_TAG_BARE.match(line)
                implicit_note_close = bool(next_variable and tag_name(next_variable) == base_for_next)
            if (note_close and ((note_active.get("marker_name") == "note" and GENERIC_NOTE_CLOSE.match(line)) or tag_name(note_close) == note_active.get("marker_name", note_active["name"]))) or repeated_generic_note_close or implicit_note_close:
                base = note_base(note_active["name"])
                parent = note_active.get("parent") or (base if active and active["name"] == base else None) or (base if implicit_note_close else None)
                if parent is None and last_closed and last_closed["name"] == base: parent = base
                if parent is None:
                    for candidate in lines[number:]:
                        match = OPEN_TAG.match(candidate) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(candidate) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(candidate)
                        if match:
                            parent = base if tag_name(match) == base else None
                            break
                if implicit_note_close: note_kind = "documentation_note_implicit_close_before_parent"
                elif note_active.get("recovery"): note_kind = note_active["recovery"]
                elif NOTE_CLOSE_RELAXED.match(line) and not (NOTE_CLOSE_STAR_SLASH.match(line) or NOTE_CLOSE_MISSING_UNDERSCORE.match(line) or NOTE_CLOSE_MISSING_LEADING_ASTERISK.match(line) or NOTE_CLOSE_MISSING_LEADING_ASTERISK_AND_UNDERSCORE.match(line)): note_kind = "documentation_note_relaxed_close"
                elif NOTE_CLOSE_MISSING_LEADING_ASTERISK_AND_UNDERSCORE.match(line): note_kind = "documentation_note_missing_leading_asterisk_and_underscore"
                elif NOTE_CLOSE_STAR_SLASH.match(line): note_kind = "documentation_note_star_marker"
                elif NOTE_CLOSE_MISSING_UNDERSCORE.match(line): note_kind = "documentation_note_missing_close_underscore"
                elif NOTE_CLOSE_MISSING_LEADING_ASTERISK.match(line): note_kind = "documentation_note_missing_leading_asterisk"
                else: note_kind = None
                record = {**meta, "segment_id": f"{meta['document_id']}:{note_active['name']}:{note_active['start_line']}", "segment_type": "documentation_note", "name": note_active["name"], "parent_variable": parent, "start_line": note_active["start_line"], "end_line": number, "raw_text": "".join(lines[note_active['start_line'] - 1:number]), "parse_status": "recovered_with_exception" if note_kind else "parsed_note"}
                if note_kind:
                    rule = recovery_rule(meta, note_kind, note_active["start_line"], number, note_active["name"])
                    record.update({"recovery_type": note_kind, "recovery_rule_id": rule["rule_id"], "recovery_rule_origin": "python", "recovery_rule_family": rule["rule_family"], "recovery_rationale": rule["rationale"]})
                    events.append({**rule, "decision": "auto_recovered", "source_file": filename, "source_path": meta["source_path"], "segment_id": record["segment_id"], "start_line": note_active["start_line"], "end_line": number, "block_name": note_active["name"]})
                records.append(record)
                if parent is None: add_issue(issues, meta, "unlinked_documentation_note", number, name=note_active["name"])
                note_active = None
            if not implicit_note_close: continue
        if note_open:
            note_name = f"{active["name"]}_note" if GENERIC_NOTE_OPEN.match(line) else tag_name(note_open)
            has_close = False
            for candidate in lines[number:]:
                candidate_open = OPEN_TAG.match(candidate) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(candidate) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(candidate) or OPEN_TAG_BARE.match(candidate)
                if candidate_open and tag_name(candidate_open) == note_base(note_name):
                    has_close = True
                    break
                candidate_close = NOTE_CLOSE_REPEAT.match(candidate) or NOTE_CLOSE_STAR_SLASH.match(candidate) or NOTE_CLOSE_STANDARD.match(candidate) or NOTE_CLOSE_MISSING_UNDERSCORE.match(candidate) or NOTE_CLOSE_MISSING_LEADING_ASTERISK.match(candidate) or NOTE_CLOSE_REPEAT_MISSING_UNDERSCORE.match(candidate) or STAR_NOTE_CLOSE.match(candidate) or NOTE_CLOSE_MISSING_LEADING_ASTERISK_AND_UNDERSCORE.match(candidate) or GENERIC_NOTE_CLOSE.match(candidate) or NOTE_CLOSE_RELAXED.match(candidate)
                if (GENERIC_NOTE_OPEN.match(line) and (GENERIC_NOTE_CLOSE.match(candidate) or GENERIC_NOTE_OPEN.match(candidate))) or (candidate_close and tag_name(candidate_close) == note_name):
                    has_close = True
                    break
            if has_close: note_active = ({"name": f"{active["name"]}_note", "marker_name": "note", "parent": active["name"], "start_line": number, "recovery": "generic_nested_documentation_note"} if GENERIC_NOTE_OPEN.match(line) else {"name": note_name, "start_line": number, "recovery": "documentation_note_star_marker" if STAR_NOTE_OPEN.match(line) else None})
            else:
                next_nonblank = next((candidate for candidate in lines[number:] if candidate.strip()), "")
                redundant_note_marker = bool(active and note_base(note_name) == active["name"] and not next_nonblank.lstrip().startswith("*") and re.search(rf"\b{re.escape(active['name'])}\b", next_nonblank))
                if not redundant_note_marker: add_issue(issues, meta, "unclosed_documentation_note", number, name=note_name)
            continue
        if comment_active:
            comment_tag = CLOSE_TAG.match(line) or OPEN_TAG.match(line) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(line) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(line)
            if comment_tag:
                comment_name = tag_name(comment_tag)
                rule = recovery_rule(meta, "tag_inside_block_comment", number, number, comment_name)
                events.append({**rule, "decision": "ignored_tag_inside_block_comment", "source_file": filename, "source_path": meta["source_path"], "start_line": number, "end_line": number, "block_name": comment_name})
            if "*/" in line: comment_active = False
            continue
        if re.match(r"^\s*/\*", line):
            if "*/" not in line: comment_active = True
            continue
        opening, closing, malformed = OPEN_TAG.match(line) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(line) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(line) or OPEN_TAG_BARE.match(line), CLOSE_TAG.match(line), MISSING_ANGLE_CLOSE.match(line)
        if opening:
            name = tag_name(opening); tags[name] += 1; first_block_line = first_block_line or number
            if active:
                code = any(item.strip() and not item.lstrip().startswith("*") for item in lines[active["start_line"]:number - 1])
                if active["name"] == name and not code:
                    continue
                if active["name"] == name and code:
                    emit(active, number, "implicit_close_before_next_tag")
                    last_closed = {"name": name, "line": number, "segment_id": records[-1]["segment_id"]}
                    active = None
                    continue
                if code: emit(active, number - 1, "implicit_close_before_next_tag")
                else: add_issue(issues, meta, "unclosed_tag", active["start_line"], name=active["name"], next_tag_at=number)
            active = {"name": name, "start_line": number, "recovery": "opening_tag_missing_final_underscore" if OPEN_TAG.match(line) is None and OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(line) else ("opening_tag_missing_leading_underscore" if OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(line) else ("opening_tag_missing_all_delimiters" if OPEN_TAG_BARE.match(line) else None))}; continue
        if malformed and active and tag_name(malformed) == active["name"]:
            emit(active, number, "missing_close_angle_bracket"); last_closed = {"name": active["name"], "line": number, "segment_id": records[-1]["segment_id"]}; active = None; continue
        if not closing: continue
        name = tag_name(closing)
        if active is None:
            between = lines[last_closed["line"]:number - 1] if last_closed else []
            if last_closed and last_closed["name"] == name and all(not x.strip() or x.lstrip().startswith("*") for x in between):
                rule = recovery_rule(meta, "duplicate_closing_tag", last_closed["line"], number, name); events.append({**rule, "decision": "ignored_duplicate_closing_tag", "source_file": filename, "source_path": meta["source_path"], "segment_id": last_closed["segment_id"], "valid_close_line": last_closed["line"], "duplicate_close_line": number})
            else:
                matching_close = None
                for candidate_number in range(number + 1, len(lines) + 1):
                    candidate_close = CLOSE_TAG.match(lines[candidate_number - 1])
                    if candidate_close and tag_name(candidate_close) == name:
                        matching_close = candidate_number
                        break
                candidate_body = lines[number:matching_close - 1] if matching_close else []
                has_code = any(item.strip() and not item.lstrip().startswith("*") for item in candidate_body)
                if matching_close and has_code:
                    first_block_line = first_block_line or number
                    tags[name] += 1
                    active = {"name": name, "start_line": number, "recovery": "reversed_closing_as_opening"}
                    continue
                prior_body = lines[last_closed["line"]:number - 1] if last_closed else []
                next_opening = next((candidate_number for candidate_number in range(number + 1, len(lines) + 1) if OPEN_TAG.match(lines[candidate_number - 1]) or OPEN_TAG_MISSING_FINAL_UNDERSCORE.match(lines[candidate_number - 1]) or OPEN_TAG_MISSING_LEADING_UNDERSCORE.match(lines[candidate_number - 1])), None)
                code_lines = [(line_number, item) for line_number, item in enumerate(prior_body, last_closed["line"] + 1) if item.strip() and not item.lstrip().startswith("*")] if last_closed else []
                mentions_name = bool(re.search(rf"\b{re.escape(name)}\b", "".join(item for _, item in code_lines)))
                if last_closed and next_opening and code_lines and mentions_name:
                    inferred = {"name": name, "start_line": code_lines[0][0]}
                    tags[name] += 1
                    emit(inferred, number, "missing_opening_marker")
                    last_closed = {"name": name, "line": number, "segment_id": records[-1]["segment_id"]}
                    continue
                add_issue(issues, meta, "orphan_closing_tag", number, name=name)
            continue
        kind = "malformed_opening_with_mismatched_close" if active.get("recovery") and name != active["name"] else (active.get("recovery") or (None if name == active["name"] else "mismatched_closing_tag")); emit(active, number, kind); last_closed = {"name": active["name"], "line": number, "segment_id": records[-1]["segment_id"]}; active = None
    if active: add_issue(issues, meta, "unclosed_tag", active["start_line"], name=active["name"], next_tag_at=None)
    if note_active: add_issue(issues, meta, "unclosed_documentation_note", note_active["start_line"], name=note_active["name"])
    if assembly_line is None:
        preamble = "".join(lines[:first_block_line - 1]) if first_block_line else ""
        if first_block_line and ASSEMBLY_FALLBACK_MARKER.search(preamble):
            end = first_block_line - 1
            rule = recovery_rule(meta, "implicit_assembly_section", 1, end, "section_1_3")
            records.insert(0, {**meta, "segment_id": f"{meta['document_id']}:section_1_3:1", "segment_type": "assembly", "name": "section_1_3", "start_line": 1, "end_line": end, "raw_text": "".join(lines[:end]), "parse_status": "recovered_with_exception", "recovery_type": "implicit_assembly_section", "recovery_rule_id": rule["rule_id"], "recovery_rule_origin": "python", "recovery_rule_family": rule["rule_family"], "recovery_rationale": rule["rationale"]})
            events.append({**rule, "decision": "auto_recovered", "source_file": filename, "source_path": meta["source_path"], "segment_id": records[0]["segment_id"], "start_line": 1, "end_line": end, "block_name": "section_1_3"})
        else: add_issue(issues, meta, "assembly_marker_not_found", 1)
    elif first_block_line is None or first_block_line <= assembly_line: add_issue(issues, meta, "assembly_end_not_found", assembly_line)
    else:
        end = first_block_line - 1; records.insert(0, {**meta, "segment_id": f"{meta['document_id']}:section_1_3:{assembly_line}", "segment_type": "assembly", "name": "section_1_3", "start_line": assembly_line, "end_line": end, "raw_text": "".join(lines[assembly_line - 1:end]), "parse_status": "parsed"})
    note_records = [record for record in records if record["segment_type"] == "documentation_note"]
    variable_records = [record for record in records if record["segment_type"] == "harmonization_block"]
    resolved_note_names = set()
    for note in note_records:
        base = note_base(note["name"])
        exact = [record for record in variable_records if record["name"] == base]
        family = exact or [record for record in variable_records if all(token in record["name"].split("_") for token in base.split("_"))]
        if family:
            scope = "variable" if exact else "variable_family"
            annotation = {"name": note["name"], "raw_text": note["raw_text"], "start_line": note["start_line"], "end_line": note["end_line"], "documentation_scope": scope, "recovery_type": note.get("recovery_type")}
            for record in family: record.setdefault("documentation_notes", []).append(annotation)
            resolved_note_names.add(note["name"])
    records = [record for record in records if record["segment_type"] != "documentation_note"]
    issues = [issue for issue in issues if not (issue["issue_type"] == "unlinked_documentation_note" and issue.get("name") in resolved_note_names)]
    summary = {"document_id": meta["document_id"], "source_file": filename, "source_path": meta["source_path"], "source_lines": len(lines), "source_sha256_verified": hashlib.sha256(content).hexdigest() == meta["sha256"], "git_blob_sha_verified": git_blob_sha(content) == meta["git_blob_sha"], "complete_segments": len(records), "issues": len(issues), "automatic_events": len(events), "documentation_notes": sum(len(r.get("documentation_notes", [])) for r in records), "unique_tag_names": len(tags), "duplicate_tag_names": sorted(n for n,c in tags.items() if c > 1)}
    return records, issues, summary, events






































