"""Build a cited matrix of adaptation candidates without executing Stata.

The parser supplies dependencies and uncertainty. This module compares the
selected inventories; it never turns metadata similarity into approval.
"""
from __future__ import annotations

from collections import Counter
from difflib import SequenceMatcher
import json
import re
import unicodedata

MAX_RESPONSE_CHARS = 18_000
MAX_LIMIT = 100
MAX_MAP_ENTRIES = 100
MAX_HEURISTIC_LABEL_CHARS = 1_000
MAX_HEURISTIC_WORK = 250_000
IDENTIFIER = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,31}\Z")
STATUSES = ("reuse_candidate", "rename_candidate", "recode_review",
            "derived_candidate", "input_gap", "unresolved")
STOPWORDS = {"a", "an", "the", "of", "in", "at", "for", "and", "to", "code", "question", "variable"}
GENERIC_LABELS = {"status", "type", "other", "value", "response", "answer", "number", "id", "code"}
SHORT_CONCEPTS = {"age", "sex", "gender", "education", "occupation", "industry", "income", "wage", "weight"}
ROLE_WORDS = {"mother", "father", "spouse", "partner", "child", "children", "household",
              "main", "second", "secondary", "previous", "usual", "actual", "weekly", "monthly",
              "annual", "net", "gross", "current", "last"}


def _family(value) -> str:
    text = str(value or "").lower()
    if text.startswith("str") or text in {"text", "character"}:
        return "string"
    if text in {"byte", "int", "long", "float", "double", "numeric", "integer", "number",
                "int8", "int16", "int32", "int64", "float32", "float64"}:
        return "numeric"
    return "unknown"


def _normalized(label) -> str:
    return " ".join(re.findall(r"\w+", unicodedata.normalize("NFKC", str(label or "")).casefold()))


def _label_match(left, right) -> tuple[float, str] | None:
    if any(len(str(value or "")) > MAX_HEURISTIC_LABEL_CHARS for value in (left, right)):
        return None
    a, b = _normalized(left), _normalized(right)
    if not a or not b or a in GENERIC_LABELS or b in GENERIC_LABELS:
        return None
    words_a, words_b = set(a.split()) - STOPWORDS, set(b.split()) - STOPWORDS
    if not ((len(words_a) >= 2 or a in SHORT_CONCEPTS or len(a) >= 8)
            and (len(words_b) >= 2 or b in SHORT_CONCEPTS or len(b) >= 8)):
        return None
    if a == b:
        return 1.0, "same informative label text"
    if (words_a ^ words_b) & ROLE_WORDS:
        return None
    overlap = len(words_a & words_b) / len(words_a | words_b)
    if overlap < .75:
        return None
    similarity = SequenceMatcher(None, a, b).ratio()
    if similarity >= .82:
        return similarity, "strong label-text similarity; questionnaire equivalence unverified"
    return None


def _snapshot(name: str, record: dict | None) -> dict | None:
    if record is None:
        return None
    return {"name": name, "label": record.get("label"), "label_source": record.get("label_source"),
            "storage_type": record.get("storage_type"), "citation": record.get("citation")}


def _compatibility(current: dict, reference: dict, current_profile: dict,
                   reference_profile: dict) -> dict:
    differences, unknown = [], []
    left_type, right_type = current.get("storage_type"), reference.get("storage_type")
    if "unknown" in {_family(left_type), _family(right_type)}:
        unknown.append("storage type is unavailable")
    elif left_type != right_type:
        differences.append("storage_type")
    if current.get("label", "") != reference.get("label", ""):
        differences.append("label")
    if current.get("label_source") != "raw" or reference.get("label_source") != "raw":
        unknown.append("one or both variable labels are missing, proposed, reviewed, or of unspecified provenance")
    if not str(current.get("label") or "").strip() or not str(reference.get("label") or "").strip():
        unknown.append("a source variable label is missing")
    basis = current_profile.get("category_basis")
    other_basis = reference_profile.get("category_basis")
    available = current.get("categories_available", bool(current.get("categories"))) and reference.get(
        "categories_available", bool(reference.get("categories")))
    categories = "not_comparable"
    if basis not in {"defined_labels", "observed_codes"} or basis != other_basis or not available:
        unknown.append("category domains are unavailable or compare defined labels with observed codes")
    elif _family(left_type) != _family(right_type) or _family(left_type) == "unknown":
        unknown.append("category code types are incompatible or unknown")
    else:
        a, b = current.get("categories") or {}, reference.get("categories") or {}
        categories = "compatible"
        if a.keys() != b.keys():
            differences.append("category_codes")
            categories = "different"
        for code in a.keys() & b.keys():
            if a[code].get("label", "") != b[code].get("label", ""):
                if "category_labels" not in differences:
                    differences.append("category_labels")
                categories = "different"
            if a[code].get("label_source") != "raw" or b[code].get("label_source") != "raw":
                message = "category label provenance is not raw on both sides"
                if message not in unknown:
                    unknown.append(message)
    return {"differences": differences, "unverified": unknown, "category_comparison": categories,
            "metadata_compatible": not differences and not unknown}


def _search_pair(left, right, work: dict) -> bool:
    """Charge every visited target to a shared budget, including ineligible ones."""
    work["examined"] += 1
    if any(len(str(value or "")) > MAX_HEURISTIC_LABEL_CHARS for value in (left, right)):
        work["skipped_long_labels"] += 1
        work["complete"] = False
        return False
    return True


def _rename_candidates(reference: dict, current_variables: dict, work: dict) -> tuple[list[dict], bool]:
    if reference.get("label_source") != "raw":
        return [], True
    found = []
    complete = True
    for name, record in current_variables.items():
        if work["examined"] >= work["limit"]:
            work["complete"] = complete = False
            break
        if not _search_pair(reference.get("label"), record.get("label"), work):
            complete = False
            continue
        if record.get("label_source") != "raw":
            continue
        family = _family(reference.get("storage_type"))
        if family == "unknown" or family != _family(record.get("storage_type")):
            continue
        match = _label_match(reference.get("label"), record.get("label"))
        if match:
            score, reason = match
            found.append({"target": name, "score": round(score, 4), "reason": reason,
                          "selection": "unconfirmed_suggestion", "current": _snapshot(name, record)})
    return sorted(found, key=lambda item: (-item["score"], item["target"])), complete


def _category_differences(output: str, source: str, target: str, current: dict,
                          reference: dict, selection: str) -> list[dict]:
    """Expose full comparable code/label changes separately from the output page."""
    a, b = current.get("categories") or {}, reference.get("categories") or {}
    rows = []
    for code in sorted(a.keys() | b.keys()):
        left, right = a.get(code), b.get(code)
        if left is not None and right is not None and all(
                left.get(field) == right.get(field) for field in ("label", "label_source")):
            continue
        rows.append({"type": "category_difference", "output": output, "reference_input": source,
                     "target": target, "selection": selection, "canonical_code": code,
                     "status": "current_only" if right is None else "reference_only" if left is None else "changed",
                     "current": left, "reference": right,
                     "current_variable_citation": current.get("citation"),
                     "reference_variable_citation": reference.get("citation")})
    return rows


def _required_checks(output: dict, snapshots: bool) -> dict:
    name = output["variable"]
    checks = {
        "questionnaire": "Verify the question wording and intended concept in both years; matching names or labels are not proof.",
        "universe": "Verify eligible population, age thresholds, reference period, and interview unit.",
        "routing": "Verify skips, filters, missing responses, and dependencies established earlier in the program.",
        "codes": "Verify code meanings, special/missing codes, attached value labels, and the output domain.",
        "units": "Verify units, recall periods, currency and scale before reusing arithmetic.",
        "construction": "Review the complete expression and subsequent replacements/cleanup, then check output distributions on current raw data.",
    }
    if snapshots:
        checks["raw_availability"] = "Refresh the current raw dataset inventory; a saved workbook/CSV snapshot cannot prove current presence or absence."
    if re.search(r"(?:^hhid$|^pid$|^id$|^subnatid|identifier)", name, re.I):
        checks["identifiers"] = "Verify household/person/geographic level, uniqueness and join keys; matching ID names do not establish valid linkage."
    if re.search(r"weight|wgt|factor|ponder", name, re.I):
        checks["weights"] = "Verify person versus household weight, expansion/calibration basis, survey period and eligible universe."
    if name.startswith("lstatus") or name in {"potential_lf", "minlaborage"}:
        checks["labor_status"] = "Recheck employment, absence, search, availability and age routing jointly under the survey's labor concepts."
    commands = "\n".join(str(command.get("text") or "") for command in output.get("commands", []))
    if re.search(r"\brecode\b", commands, re.I):
        checks["recode_carrythrough"] = "List explicitly changed and omitted raw codes; recode ..., gen(...) may carry omitted codes through unchanged. Verify their resulting labels/meaning before calling them uncoded."
    return checks


def _generates(output: dict) -> bool:
    if isinstance(output.get("creates_output"), bool):
        return output["creates_output"]
    name = re.escape(output["variable"])
    for command in output.get("commands", []):
        text = str(command.get("text") or "")
        if re.search(rf"\b(?:g|gen(?:erate)?|egen|clonevar)\s+(?:(?:byte|int|long|float|double|str(?:\d+|L)?)\s+)?{name}\s*=", text):
            return True
        if re.search(rf"\bren(?:ame)?\s+[A-Za-z_][A-Za-z0-9_]*\s+{name}(?:\s|;|$)", text):
            return True
        generated = re.search(r"\brecode(?:var)?\b.*\bgen(?:erate)?\s*\(([^)]+)\)", text)
        if generated and output["variable"] in generated.group(1).split():
            return True
    return False


def _placeholder(output: dict) -> bool:
    name = re.escape(output["variable"])
    writes, initialized = [], False
    for command in output.get("commands", []):
        text = str(command.get("text") or "").strip()
        match = re.search(rf"\b(g|gen(?:erate)?|rep(?:lace)?)\s+(?:(?:byte|int|long|float|double|str(?:\d+|L)?)\s+)?{name}\s*=\s*(.*)", text)
        if match:
            initialized |= match.group(1) not in {"rep", "replace"}
            writes.append(match.group(2).strip())
    return initialized and all(re.fullmatch(
        r'(?:\.[a-z]?|""|\'\')(?:\s+(?:if|in)\s+.+)?\s*;?', expression)
        for expression in writes)


def _validate_map(values, allowed: dict | set, targets: dict, name: str) -> str:
    if not isinstance(values, dict):
        return f"{name} must be an object mapping source identifiers to current raw identifiers"
    if len(values) > MAX_MAP_ENTRIES:
        return f"{name} must contain at most {MAX_MAP_ENTRIES} entries"
    for source, target in values.items():
        if not isinstance(source, str) or not IDENTIFIER.fullmatch(source) or not isinstance(target, str) or not IDENTIFIER.fullmatch(target):
            return f"{name} requires Stata identifiers of at most 32 characters"
        if source not in allowed:
            return f"{name} source {source!r} is absent from the recognized reference inventory"
        if target not in targets:
            return f"{name} target {target!r} is absent from the selected current inventory"
    if name == "mappings" and len(set(values.values())) != len(values):
        return "mappings sends multiple reference inputs to one target; resolve the many-to-one mapping explicitly before assessment"
    return ""


def _clip(value, width: int, paths: list, at="item"):
    if isinstance(value, str):
        if len(value) > width:
            paths.append(at)
        return value[:width]
    if isinstance(value, dict):
        if len(value) > 30:
            paths.append(at)
        return {str(key)[:100]: _clip(item, width, paths, f"{at}.{key}") for key, item in list(value.items())[:30]}
    if isinstance(value, list):
        if len(value) > 20:
            paths.append(at)
        return [_clip(item, width, paths, f"{at}[{index}]") for index, item in enumerate(value[:20])]
    return value


def _size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False))


def assess_reuse(analysis: dict, current_profile: dict, reference_profile: dict, *,
                 mappings: dict | None = None, derived: dict | None = None,
                 query: str = "", offset: int = 0, limit: int = 20) -> dict:
    """Assess candidates, not approval; paginate only after full output counts."""
    error = lambda message: {"status": "error", "error": message}
    if (not isinstance(query, str) or len(query) > 500 or isinstance(offset, bool)
            or not isinstance(offset, int) or offset < 0 or isinstance(limit, bool)
            or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT):
        return error("query must be at most 500 characters; offset must be a nonnegative integer; limit must be an integer from 1 to 100")
    if not isinstance(analysis, dict) or not isinstance(analysis.get("outputs"), list):
        return error("analysis must contain recognized output records")
    if not all(isinstance(profile, dict) and isinstance(profile.get("variables"), dict)
               for profile in (current_profile, reference_profile)):
        return error("current and reference profiles must contain complete selected inventories")
    current, reference = current_profile["variables"], reference_profile["variables"]
    outputs = analysis["outputs"]
    if not all(isinstance(output, dict) and isinstance(output.get("variable"), str)
               and IDENTIFIER.fullmatch(output["variable"]) for output in outputs):
        return error("recognized outputs require valid variable identifiers")
    names = {output["variable"] for output in outputs}
    if len(names) != len(outputs):
        return error("recognized outputs must have unique final variable names")
    mappings = {} if mappings is None else mappings
    derived = {} if derived is None else derived
    for values, allowed, name in ((mappings, reference, "mappings"), (derived, names, "derived")):
        problem = _validate_map(values, allowed, current, name)
        if problem:
            return error(problem)
    snapshots = any((profile.get("source") or {}).get("kind") != "dataset_metadata"
                    for profile in (current_profile, reference_profile))
    availability = "saved_profile_snapshot" if (current_profile.get("source") or {}).get("kind") != "dataset_metadata" else "selected_raw_metadata"
    helper_collisions = [
        {"type": "creation_collision", "variable": creation["variable"],
         "script_lines": {"start": creation.get("line_start"), "end": creation.get("line_end")},
         "text": creation.get("text"), "current": _snapshot(creation["variable"], current[creation["variable"]]),
         "availability_basis": availability,
         "reason": "This helper creation may collide with a name in the selected current inventory, even if the helper is later dropped. Check earlier cleanup and control flow before adaptation."}
        for creation in analysis.get("creations", [])
        if creation.get("variable") in current and creation["variable"] not in names]
    counts = {status: 0 for status in STATUSES}
    rows = []
    incomplete = collisions = category_changes = 0
    candidate_cache = {}
    heuristic_work = {"limit": MAX_HEURISTIC_WORK, "examined": 0, "skipped_long_labels": 0,
                      "complete": True, "label_character_limit": MAX_HEURISTIC_LABEL_CHARS}
    for output in outputs:
        name = output["variable"]
        dependencies, suggestions, code_differences = [], [], []
        reasons, actions = [], []
        for source in sorted(set(output.get("raw_inputs") or [])):
            ref = reference.get(source)
            target = mappings.get(source, source)
            record = current.get(target)
            dep = {"type": "dependency", "output": name, "reference_input": source,
                   "availability_basis": availability, "reference": _snapshot(source, ref),
                   "current": _snapshot(target, record), "candidate_count": 0,
                   "script_lines": {"start": output.get("line_start"), "end": output.get("line_end")}}
            if ref is None:
                dep.update(status="unresolved", reason="Reference input metadata is unavailable; this is not evidence that the target concept is absent.")
            elif record is not None:
                compatibility = _compatibility(record, ref, current_profile, reference_profile)
                dep.update(status="recode_review" if not compatibility["metadata_compatible"] else
                           ("rename_candidate" if target != source else "reuse_candidate"),
                           target=target, selection="explicit_mapping" if source in mappings else "exact_name",
                           compatibility=compatibility,
                           reason="Input occurs in the selected inventory; question wording and construction still require review.")
                if compatibility["category_comparison"] != "not_comparable":
                    code_differences.extend(_category_differences(name, source, target, record, ref, dep["selection"]))
            else:
                if source not in candidate_cache:
                    candidate_cache[source] = _rename_candidates(ref, current, heuristic_work)
                candidates, search_complete = candidate_cache[source]
                dep["candidate_count"] = len(candidates)
                dep["candidate_search_complete"] = search_complete
                dep["candidate_count_is_complete"] = search_complete
                if not search_complete:
                    dep.update(status="unresolved", reason="Heuristic label search was incomplete because of its work or label-length limit; returned suggestions are not an exhaustive or unique choice.")
                elif len(candidates) == 1:
                    candidate = candidates[0]
                    compatibility = _compatibility(current[candidate["target"]], ref, current_profile, reference_profile)
                    dep.update(status="rename_candidate" if compatibility["metadata_compatible"] else "recode_review",
                               target=candidate["target"], selection="unconfirmed_suggestion", compatibility=compatibility,
                               reason="One strong label/type candidate was found; no mapping has been applied.")
                elif candidates:
                    dep.update(status="unresolved", reason="Several label/type candidates are plausible; choose explicitly after checking question wording.")
                else:
                    dep.update(status="input_gap", reason="Input is absent from the selected inventory; check other raw files and derived alternatives before concluding the concept is unavailable.")
                for candidate in candidates:
                    suggestions.append({"type": "rename_candidate", "output": name,
                                        "reference_input": source, "reference": _snapshot(source, ref), **candidate,
                                        "compatibility": _compatibility(current[candidate["target"]], ref, current_profile, reference_profile)})
            dependencies.append(dep)
        unresolved = list(output.get("unresolved_inputs") or [])
        output_complete = output.get("analysis_complete") is True and not unresolved
        incomplete += not output_complete
        missing = any(dep["status"] in {"input_gap", "unresolved"} for dep in dependencies)
        mapped_targets = [dep["target"] for dep in dependencies if dep.get("target")]
        conflated = [target for target, count in Counter(mapped_targets).items() if count > 1]
        collision = name in current and _generates(output)
        collisions += collision
        prior_helper_collisions = [item for item in helper_collisions if
                                   not isinstance(item["script_lines"]["start"], int)
                                   or not isinstance(output.get("line_end"), int)
                                   or item["script_lines"]["start"] <= output["line_end"]]
        alternatives, derived_search_complete = [], True
        if name in derived:
            target = derived[name]
            alternatives.append({"target": target, "selection": "explicit_derived_mapping",
                                 "reason": "User-selected current raw variable may already contain this construction.",
                                 "current": _snapshot(target, current[target])})
        elif missing or not dependencies:
            if name in current:
                alternatives.append({"target": name, "selection": "unconfirmed_suggestion",
                                     "reason": "A current raw variable has the output name; its definition is not established by the name.",
                                     "current": _snapshot(name, current[name])})
            if output.get("label"):
                for target, record in current.items():
                    if heuristic_work["examined"] >= heuristic_work["limit"]:
                        heuristic_work["complete"] = derived_search_complete = False
                        break
                    if not _search_pair(output["label"], record.get("label"), heuristic_work):
                        derived_search_complete = False
                        continue
                    if target == name or record.get("label_source") != "raw":
                        continue
                    match = _label_match(output["label"], record.get("label"))
                    if match:
                        alternatives.append({"target": target, "selection": "unconfirmed_suggestion",
                                             "reason": "Raw label resembles the output label; universe and derivation require verification.",
                                             "score": round(match[0], 4), "current": _snapshot(target, record)})
        if not output_complete or conflated or _placeholder(output):
            status = "unresolved"
            reasons.append("The recognized construction has unresolved dependencies, uncertain context, placeholder logic, or a many-to-one input conflict.")
        elif not derived_search_complete or (name not in derived and any(
                dep.get("candidate_search_complete") is False for dep in dependencies)):
            status = "unresolved"
            reasons.append("Candidate search hit a work or label-length limit; returned alternatives may omit other matches.")
        elif len(alternatives) == 1:
            status = "derived_candidate"
            reasons.append("A current raw alternative may already contain the derived concept; equivalence is unverified.")
        elif len(alternatives) > 1:
            status = "unresolved"
            reasons.append("Multiple possible derived alternatives require an explicit choice.")
        elif any(dep["status"] == "unresolved" for dep in dependencies):
            status = "unresolved"
            reasons.append("A dependency has unknown reference metadata or ambiguous replacement candidates.")
        elif any(dep["status"] == "input_gap" for dep in dependencies):
            status = "input_gap"
            reasons.append("The selected inventory does not supply every recognized raw input.")
        elif collision or prior_helper_collisions or not dependencies or any(dep["status"] == "recode_review" for dep in dependencies):
            status = "recode_review"
            reasons.append("Code, labels, types, provenance, constants, or creation-name conflicts need review before adaptation.")
        elif any(dep["status"] == "rename_candidate" for dep in dependencies):
            status = "rename_candidate"
            reasons.append("Available naming candidates require explicit confirmation and construction review.")
        else:
            status = "reuse_candidate"
            reasons.append("Recognized raw inputs occur with compatible profile metadata; this is a candidate, not approval.")
        if collision:
            reasons.append("The current raw dataset already contains the generated output name; the original gen/egen/clonevar/recode-gen command may fail or overwrite an intended role.")
            actions.append("Resolve the output-name collision explicitly; do not automatically drop or overwrite the raw variable.")
        if prior_helper_collisions:
            reasons.append("An earlier helper creation may collide with a current raw name; the later output remains a review candidate until preceding cleanup and control flow are checked.")
            actions.append("Inspect the cited helper creations and any prior capture drop or other cleanup; a later drop alone does not establish that creation can run.")
        if conflated:
            reasons.append("Distinct reference inputs converge onto the same target: " + ", ".join(conflated))
        if status == "rename_candidate":
            actions.append("Confirm each source-to-target identifier mapping after questionnaire checks; request a separate review-only adaptation preview.")
        elif status == "derived_candidate":
            actions.append("Verify the target raw variable's definition, universe and units against the full reference construction before choosing it as an alternative.")
        elif status == "input_gap":
            actions.append("Inspect other current raw modules, questionnaire routing and already-derived raw variables; this is only a selected-inventory gap.")
        else:
            actions.append("Resolve the listed checks and uncertainties before editing or running the harmonization.")
        counts[status] += 1
        category_changes += len(code_differences)
        summary = {"type": "output", "output": name, "status": status, "label": output.get("label"),
                   "analysis_complete": output_complete, "raw_dependency_count": len(dependencies),
                   "unresolved_inputs": unresolved, "reasons": reasons, "proposed_actions": actions,
                   "script_lines": {"start": output.get("line_start"), "end": output.get("line_end")},
                   "commands": output.get("commands") or [], "warnings": output.get("warnings") or [],
                   "target_name_collision": collision, "many_to_one_targets": conflated,
                   "earlier_helper_collision_count": len(prior_helper_collisions),
                   "derived_candidate_count": len(alternatives),
                   "candidate_search_complete": derived_search_complete and all(
                       dep.get("candidate_search_complete", True) for dep in dependencies),
                   "category_difference_count": len(code_differences),
                   "required_checks": _required_checks(output, snapshots)}
        rows.append(summary)
        rows.extend(dependencies)
        rows.extend(suggestions)
        rows.extend(code_differences)
        rows.extend({"type": "derived_candidate", "output": name, **alternative} for alternative in alternatives)
    issues = analysis.get("issues") or []
    rows.extend(helper_collisions)
    rows.extend({"type": "analysis_issue", **issue} for issue in issues)
    selected = [row for row in rows if not query or query.casefold() in json.dumps(row, ensure_ascii=False).casefold()]
    result = {"status": "ok", "summary": {"recognized_outputs": len(outputs), "status_counts": counts,
              "outputs_with_incomplete_analysis": incomplete, "unknown_operations": len(issues),
              "category_difference_items": category_changes, "candidate_search": heuristic_work,
              "helper_creation_collisions": len(helper_collisions),
              "output_name_collisions": collisions, "analysis_complete": (
                  analysis.get("analysis_complete") is True and not incomplete and not issues),
              "denominator": "recognized outputs only; unrecognized operations are separate",
              "candidate_statuses_are_not_approval": True},
              "availability_basis": availability, "items": [], "total_items": len(rows),
              "matched_items": len(selected), "offset": offset, "returned": 0, "next_offset": None,
              "query": query, "truncated": False,
              "context_notes": {name: {"notes": [str(note)[:150] for note in (source.get("notes") or [])[:3]],
                                        "truncated": len(source.get("notes") or []) > 3 or any(
                                            len(str(note)) > 150 for note in (source.get("notes") or [])[:3])}
                                for name, source in (("analysis", analysis), ("current", current_profile),
                                                     ("reference", reference_profile))},
              "notes": ["No scripts, datasets, mappings or derived alternatives were executed or changed.",
                        "Input gaps refer only to the selected inventory, never to concept absence across the whole survey.",
                        "Every status is a review candidate. Questionnaire, routing, units, code meanings and construction checks remain required."]}
    for position in range(offset, min(len(selected), offset + limit)):
        width = 400
        while True:
            clipped = []
            item = _clip(selected[position], width, clipped)
            if clipped:
                item.update(item_clipped=True, clipped_fields=[path[:120] for path in clipped[:20]])
            if _size(result) + _size(item) + 200 <= MAX_RESPONSE_CHARS:
                result["items"].append(item)
                result["truncated"] |= bool(clipped)
                break
            if result["items"] or width <= 25:
                break
            width //= 2
        if len(result["items"]) < position - offset + 1:
            break
    result["returned"] = len(result["items"])
    next_offset = offset + result["returned"]
    if next_offset < len(selected):
        result.update(next_offset=next_offset, truncated=True)
    if result["truncated"]:
        result["status"] = "partial"
    return result
