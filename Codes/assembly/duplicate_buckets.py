"""Local evidence, bucket rulings and fixed actions for duplicate groups.

The model never edits rows.  This module measures duplicate groups, gives
groups with the same measured pattern one opaque bucket, and converts an
accepted bucket ruling into row actions.  Reports contain opaque tokens and
derived comparisons only; raw values are returned only by ``open_group``.
"""
from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

SCHEMA_VERSION = 2
TYPES = ("exact_copy", "rotation_panel", "same_person",
         "different_people", "different_people_twins", "unclear")
CONFIDENCE = ("sure", "unsure")
PROTECTED = frozenset({"different_people", "different_people_twins", "unclear"})

_NAME = re.compile(r"(^|_)(name|firstname|lastname|surname|given)(_|$)", re.I)
_AGE = re.compile(r"(^|_)(age|years_old)(_|$)", re.I)
_SEX = re.compile(r"(^|_)(sex|gender)(_|$)", re.I)
_REL = re.compile(r"(^|_)(relation|relationship|relhead|rel_hh)(_|$)", re.I)
_PERIOD = re.compile(r"(^|_)(wave|round|visit|month|quarter|period)(_|$)", re.I)
_DATE = re.compile(r"(^|_)(date|interview_date|intdate)(_|$)", re.I)


def _plain(value: Any) -> Any:
    """A stable JSON value. Missing values share one representation."""
    try:
        if value is None or bool(math.isnan(value)):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):
        value = value.item()
    return value if isinstance(value, (str, int, float, bool)) else str(value)


def _digest(value: Any, length: int = 16) -> str:
    blob = json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(blob).hexdigest()[:length]


def _same(left: Any, right: Any) -> str:
    a, b = _plain(left), _plain(right)
    if a is None or b is None:
        return "unavailable"
    return "agree" if a == b else "differ"


def _normalized_name(value: Any) -> str:
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return " ".join(re.sub(r"[^\w]+", " ", text, flags=re.UNICODE).split())


def _name_match(left, right, columns: list[str]) -> str:
    if not columns:
        return "unavailable"
    a = " ".join(str(_plain(left[column]) or "") for column in columns).strip()
    b = " ".join(str(_plain(right[column]) or "") for column in columns).strip()
    if not a or not b:
        return "unavailable"
    if a == b:
        return "exact"
    clean_a, clean_b = _normalized_name(a), _normalized_name(b)
    if clean_a == clean_b:
        return "normalized"
    return ("fuzzy" if SequenceMatcher(None, clean_a, clean_b).ratio() >= 0.9
            else "conflicting")


def propose_roles(columns: list[tuple[str, str]]) -> dict[str, list[str]]:
    """Propose evidence roles from names and labels; location has no role."""
    roles = {name: [] for name in
             ("name", "age", "sex", "relationship", "period", "date")}
    tests = (("name", _NAME), ("age", _AGE), ("sex", _SEX),
             ("relationship", _REL), ("period", _PERIOD), ("date", _DATE))
    for column, label in columns:
        text = f"{column} {label or ''}".replace(" ", "_")
        for role, pattern in tests:
            if pattern.search(text):
                roles[role].append(str(column))
    return roles


def _group_ids(frame, key: list[str]):
    return frame.groupby(key, dropna=False, sort=False).ngroup()


def _row_digest(row, columns: list[str]) -> str:
    return _digest([_plain(row[column]) for column in columns], 64)


def _pair_signature(left, right, roles: dict[str, list[str]],
                    other: list[str]) -> dict[str, Any]:
    traits = {}
    for role in ("age", "sex", "relationship", "period", "date"):
        values = [_same(left[c], right[c]) for c in roles.get(role, [])]
        traits[role] = ("differ" if "differ" in values else
                        "agree" if values and all(v == "agree" for v in values)
                        else "unavailable")
    comparable = equal = 0
    left_more = right_more = 0
    for column in other:
        a, b = _plain(left[column]), _plain(right[column])
        if a is None and b is not None:
            right_more += 1
        elif b is None and a is not None:
            left_more += 1
        elif a is not None and b is not None:
            comparable += 1
            equal += int(a == b)
    traits["name"] = _name_match(left, right, roles.get("name", []))
    share = None if not comparable else round(equal / comparable, 1)
    return {"traits": traits, "other_agreement_band": share,
            "comparable_answers": comparable,
            "agreeing_answers": equal,
            "differing_answers": comparable - equal,
            "asymmetric_missing": ("left_more" if left_more > right_more else
                                   "right_more" if right_more > left_more else
                                   "balanced")}


def build(frame, key: list[str], columns: list[tuple[str, str]],
          dataset: str, roles: dict[str, list[str]] | None = None) -> dict:
    """Measure groups and return a value-free bucket inventory."""
    if not key or any(column not in frame.columns for column in key):
        raise ValueError("the duplicate key is missing or names an absent column")
    roles = {name: list(values) for name, values in
             (roles or propose_roles(columns)).items()}
    present = set(map(str, frame.columns))
    for role, names in roles.items():
        bad = [name for name in names if name not in present]
        if bad:
            raise ValueError(f"the {role} role names absent columns: {', '.join(bad)}")
    data_columns = [str(column) for column in frame.columns]
    work = frame.copy().reset_index(drop=True)
    work["__source_row__"] = range(1, len(work) + 1)
    exact = work.duplicated(subset=data_columns, keep="first")
    exact_group_ids = _group_ids(work.loc[exact | work.duplicated(
        subset=data_columns, keep=False)], key) if exact.any() else []
    survivors = work.loc[~exact].copy()
    gids = _group_ids(survivors, key)
    counts = gids.value_counts()
    duplicate_gids = set(counts[counts > 1].index)
    used = {column for names in roles.values() for column in names} | set(key)
    other = [column for column in data_columns if column not in used]
    groups: list[dict[str, Any]] = []
    by_signature: dict[str, list[dict]] = {}
    for gid in sorted(duplicate_gids):
        part = survivors.loc[gids == gid]
        pairs = []
        for a, b in itertools.combinations(range(len(part)), 2):
            pairs.append(_pair_signature(part.iloc[a], part.iloc[b], roles, other))
        signatures = {_digest(pair) for pair in pairs}
        signature = ({"kind": "mixed", "pair_patterns": len(signatures),
                      "rows": len(part)} if len(signatures) > 1 else
                     {"kind": "uniform", **(pairs[0] if pairs else {})})
        complete = [_complete_count(row, data_columns)
                    for _, row in part.iterrows()]
        signature["unique_completeness_winner"] = (
            complete.count(max(complete)) == 1 if complete else False)
        group_token = "g-" + _digest([dataset, [_plain(part.iloc[0][c]) for c in key]])
        entry = {"group_token": group_token, "rows": int(len(part)),
                 "source_rows": [int(v) for v in part["__source_row__"]],
                 "signature": signature}
        groups.append(entry)
        bucket_key = _digest([signature, group_token] if signature["kind"] == "mixed"
                             else signature)
        by_signature.setdefault(bucket_key, []).append(entry)
    buckets = []
    for number, signature_key in enumerate(sorted(by_signature), 1):
        members = by_signature[signature_key]
        buckets.append({"bucket_id": f"B{number}",
                        "groups": len(members),
                        "rows": sum(group["rows"] for group in members),
                        "group_tokens": [group["group_token"] for group in members],
                        "signature": members[0]["signature"],
                        "ruling": None})
    return {"schema_version": SCHEMA_VERSION, "dataset": dataset,
            "key": list(key), "rows": int(len(work)),
            "exact_copy_rows": [int(v) for v in work.loc[exact, "__source_row__"]],
            "exact_copies": int(exact.sum()),
            "exact_copy_groups": (int(len(set(exact_group_ids)))
                                  if len(exact_group_ids) else 0),
            "roles": roles,
            "groups": groups, "buckets": buckets,
            "opened_groups": [], "actions": [],
            "storage_key_unique": False, "identity_review_complete": False}


def public_inventory(scan: dict) -> dict:
    """The durable and model-safe portion of a scan."""
    return {name: scan.get(name) for name in
            ("schema_version", "dataset", "key", "rows", "exact_copies",
             "exact_copy_groups", "roles", "buckets", "storage_key_unique",
             "identity_review_complete", "technical_key")}


def open_group(frame, scan: dict, group_token: str, columns: list[str],
               *, group_limit: int = 12) -> dict:
    """Return selected raw values for one explicitly opened group."""
    group = next((item for item in scan["groups"]
                  if item["group_token"] == group_token), None)
    if group is None:
        raise ValueError("the group token is not in this dataset")
    opened = scan.setdefault("opened_groups", [])
    if group_token not in opened and len(opened) >= group_limit:
        raise ValueError(f"the dataset limit of {group_limit} opened groups is spent")
    present = set(map(str, frame.columns))
    bad = [column for column in columns if column not in present]
    if bad:
        raise ValueError("absent columns: " + ", ".join(bad))
    if len(columns) > 12:
        raise ValueError("open at most 12 columns")
    if group_token not in opened:
        opened.append(group_token)
    rows = frame.iloc[[number - 1 for number in group["source_rows"]]]
    return {"group_token": group_token, "columns": columns,
            "rows": [{column: _plain(row[column]) for column in columns}
                     for _, row in rows.iterrows()]}


def _bucket(scan: dict, bucket_id: str) -> dict:
    found = next((item for item in scan["buckets"]
                  if item["bucket_id"] == bucket_id), None)
    if found is None:
        raise ValueError("the bucket is not in this dataset")
    return found


def rule_bucket(frame, scan: dict, bucket_id: str, kind: str,
                confidence: str, reason: str,
                period_columns: list[str] | None = None) -> dict:
    """Validate and accept one bucket ruling. No row is changed here."""
    if kind not in TYPES:
        raise ValueError("type must be one of " + ", ".join(TYPES))
    if confidence not in CONFIDENCE:
        raise ValueError("confidence must be sure or unsure")
    if not str(reason or "").strip():
        raise ValueError("give a reason")
    bucket = _bucket(scan, bucket_id)
    periods = list(period_columns or [])
    if kind == "exact_copy":
        raise ValueError("exact copies were already certified and removed by code; this bucket contains rows that differ")
    if kind == "rotation_panel":
        if not periods:
            raise ValueError("rotation_panel needs at least one period column")
        bad = [column for column in periods if column not in frame.columns]
        if bad:
            raise ValueError("absent period columns: " + ", ".join(bad))
        for token in bucket["group_tokens"]:
            group = next(item for item in scan["groups"]
                         if item["group_token"] == token)
            part = frame.iloc[[number - 1 for number in group["source_rows"]]]
            if part.duplicated(subset=periods, keep=False).any():
                raise ValueError("the proposed period columns still repeat inside "
                                 f"group {token}")
    effective = kind
    note = ""
    if confidence == "unsure" and kind in {"same_person", "exact_copy"}:
        effective = "unclear"
        note = "An unsure ruling cannot delete rows; code changed the action to unclear."
    bucket["ruling"] = {"type": effective, "model_type": kind,
                        "confidence": confidence,
                        "reason": " ".join(str(reason).split())[:600],
                        "period_columns": periods,
                        **({"safety_note": note} if note else {})}
    return dict(bucket["ruling"])


def _complete_count(row, columns: list[str]) -> int:
    return sum(_plain(row[column]) not in (None, "") for column in columns)


def finalize(frame, scan: dict) -> dict:
    """Turn complete rulings into protected, stable row actions."""
    open_buckets = [item["bucket_id"] for item in scan["buckets"]
                    if not item.get("ruling")]
    if open_buckets:
        raise ValueError("unruled buckets: " + ", ".join(open_buckets))
    columns = [str(column) for column in frame.columns]
    actions = {number: {"source_row": number, "keep": 1, "dup_seq": 1,
                        "bucket_id": "", "group_token": "",
                        "type": "ordinary"}
               for number in range(1, len(frame) + 1)}
    for number in scan.get("exact_copy_rows") or []:
        actions[number].update(keep=0, type="exact_copy")
    groups = {group["group_token"]: group for group in scan["groups"]}
    for bucket in scan["buckets"]:
        ruling = bucket["ruling"]
        kind = ruling["type"]
        for token in bucket["group_tokens"]:
            group = groups[token]
            source_rows = list(group["source_rows"])
            if kind == "same_person":
                scored = []
                for number in source_rows:
                    row = frame.iloc[number - 1]
                    scored.append((_complete_count(row, columns),
                                   _row_digest(row, columns), number))
                best = max(score for score, _, _ in scored)
                winners = [(digest, number) for score, digest, number in scored
                           if score == best]
                if len(winners) > 1 and scan.get("roles", {}).get("date"):
                    date_column = scan["roles"]["date"][0]
                    dated = [(_plain(frame.iloc[number - 1][date_column]), number)
                             for _, number in winners]
                    available = [(value, number) for value, number in dated
                                 if value is not None]
                    if available:
                        latest = max(value for value, _ in available)
                        later = [(str(number), number) for value, number in available
                                 if value == latest]
                        winners = later
                if len(winners) != 1:
                    ruling["type"] = kind = "unclear"
                    ruling["safety_note"] = (
                        "No unique completeness winner existed; code kept every row.")
                else:
                    winner = winners[0][1]
                    for number in source_rows:
                        actions[number]["keep"] = int(number == winner)
            kept = [number for number in source_rows if actions[number]["keep"]]
            ranked = sorted(kept, key=lambda number:
                            _row_digest(frame.iloc[number - 1], columns))
            for sequence, number in enumerate(ranked, 1):
                actions[number].update(dup_seq=sequence,
                                       bucket_id=bucket["bucket_id"],
                                       group_token=token, type=kind)
            if kind in PROTECTED and len(kept) != len(source_rows):
                raise AssertionError(f"protected bucket {bucket['bucket_id']} lost rows")
    rows = [actions[number] for number in sorted(actions)]
    kept = [row for row in rows if row["keep"]]
    scan["actions"] = rows
    scan["rows_after"] = len(kept)
    scan["rows_dropped"] = len(rows) - len(kept)
    kept_numbers = [row["source_row"] for row in kept]
    kept_frame = frame.iloc[[number - 1 for number in kept_numbers]]
    base_repeats = (kept_frame.duplicated(subset=scan["key"], keep=False).any()
                    if len(kept_frame) else False)
    scan["technical_key"] = ([*scan["key"], "dup_seq"]
                             if base_repeats else list(scan["key"]))
    scan["storage_key_unique"] = True
    scan["identity_review_complete"] = all(
        bucket["ruling"]["type"] != "unclear" for bucket in scan["buckets"])
    scan["resolution_revision"] = _digest(public_inventory(scan), 64)
    return scan


def apply(frame, scan: dict):
    """Apply a finalized action map in memory, preserving source order."""
    if not scan.get("actions"):
        raise ValueError("the bucket resolution has no finalized actions")
    import pandas as pd  # noqa: PLC0415
    action = pd.DataFrame(scan["actions"]).set_index("source_row")
    out = frame.copy().reset_index(drop=True)
    out.index = range(1, len(out) + 1)
    if set(out.index) != set(action.index):
        raise ValueError("the action map does not match every source row")
    out = out.loc[action["keep"].astype(bool)].copy()
    if "dup_seq" in (scan.get("technical_key") or []):
        out["dup_seq"] = action.loc[out.index, "dup_seq"].astype("int64")
    return out.reset_index(drop=True)
