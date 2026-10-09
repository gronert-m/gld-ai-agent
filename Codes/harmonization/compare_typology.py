"""The typology of harmonize-compare at the raw level: one record for each
raw variable of the two years, with one match code and its change codes.

Added (2026-10-07, harmonize-compare, part A). Owner, 2026-10-06: "You
should probably create a typology on the nature of changes, same question
different var name, same questoin same var name, differentq uestion same
name, different question different name."

The match codes (one for each record):

| Code | Plain name | The record holds |
|---|---|---|
| SS | Same question, same name | one pair |
| SR | Same question, new name (a rename) | one pair and the mapping |
| NS | New question, same name (the name was reused) | one pair |
| NN | New question, new name (added) | a new-year variable only |
| DR | Dropped | a reference variable only |

The change codes of a kept question (SS or SR):

| Code | Plain name | Severity |
|---|---|---|
| C1 | The code list or the value labels changed | flag |
| C2 | The missing share moved | flag |
| C3 | The storage type or the unit changed | flag |
| C4 | A sharp change in the statistics | flag |
| C5 | The label words changed | note here; the plan makes it a flag on a used input |
| E | An expected change of an ID, time or weight input | note |

The skeptic's review (harmonize-compare-CHALLENGE.md) changed four rules of
the design, and this module follows the review:

* Point 3: a test for each code. A code with 2% or more in either year whose
  share moves by 5 percentage points or by a factor of 2 gives C4.
* Point 10: E excuses only the expected pattern. The year moves by the gap
  of the two years. The quarter code moves by one constant. The month keeps
  its codes. A weight keeps C3, and the total of the weights stays checked.
* Point 14: no noise gate, no sure and unsure, and no questionnaire test.
  The datasets pair only by the name stem.
* Point 7: the thresholds were checked on GEO 2021 against 2022 and GEO 2022
  against 2023 (CALIBRATION below). A swap of two codes that keeps the labels
  passes every test. The report says so.
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any

import compare_inventory as inventory

MATCH_CODES = ("SS", "SR", "NS", "NN", "DR")
FLAG_CODES = ("C1", "C2", "C3", "C4")


@dataclass(frozen=True)
class Thresholds:
    """The thresholds of the change codes. The owner's question 1 of the
    design: the recommended answer is yes, and the first runs tune them."""

    missing_pp: float = 5.0
    tvd: float = 0.10
    smd: float = 0.20
    tvd_2digit: float = 0.10
    new_code_share: float = 0.005
    lost_code_share: float = 0.01
    median_factor: float = 2.0
    code_floor: float = 0.02
    code_pp: float = 5.0
    code_factor: float = 2.0
    weight_total: float = 0.10

    def as_dict(self) -> dict[str, float]:
        return asdict(self)


# The skeptic's point 7: the thresholds are checked on other year pairs than
# the test pair GEO 2023 against 2024. Measured on 2026-10-07 with the rules
# of this module (scratch script compare-build/a/calibrate.py). The counts
# cover the same-name variables that E does not cover.
#
# | Pair | Flagged | 95th percentile: missing pp, TVD, SMD, 2-digit TVD |
# |---|---|---|
# | GEO 2021 and 2022 | 19 of 192 (9.9%) | 2.83, 0.083, 0.164, 0.063 |
# | GEO 2022 and 2023 | 15 of 158 (9.5%) | 1.95, 0.090, 0.267, 0.064 |
#
# The test for each code gives most flags (15 and 12). The total of the
# weights moved by 0.7% and 0.3%. The thresholds stay as the design proposed.
CALIBRATION = (
    "The thresholds were checked on GEO 2021 against GEO 2022 and GEO 2022 "
    "against GEO 2023, not on the pair that they test. They flag 19 of 192 "
    "and 15 of 158 of the stable same-name variables there (about 1 in 10). "
    "The 95th percentile of each statistic is below its threshold, except "
    "the SMD of 2022 against 2023 (0.27)."
)


# ---------------------------------------------------------------------------
# text normalization
# ---------------------------------------------------------------------------

YEAR = re.compile(r"(?<!\d)(19\d{2}|20\d{2}|2100)(?!\d)")


def normalize(text: str | None) -> str:
    """Case, spaces and punctuation removed, years from 1900 to 2100
    masked."""
    text = unicodedata.normalize("NFKC", str(text or "")).casefold()
    text = YEAR.sub(" year ", text)
    text = re.sub(r"[^0-9a-zÀ-￿]+", " ", text)
    return " ".join(text.split())


def same_label(one: str, two: str) -> bool | None:
    """True when the labels agree after normalization, or when one label is
    cut at 80 bytes and the other starts with it. None when either label is
    empty: the test does not run."""
    if not str(one or "").strip() or not str(two or "").strip():
        return None
    left, right = normalize(one), normalize(two)
    if left == right:
        return True
    for short, long_, raw in ((left, right, one), (right, left, two)):
        if len(str(raw).encode("utf-8")) >= 79 and long_.startswith(short):
            return True
    return False


def _number(code: str) -> float | None:
    try:
        return float(code)
    except (TypeError, ValueError):
        return None


def _code_list(codes) -> str:
    codes = [str(code) for code in codes]
    if len(codes) == 1:
        return codes[0]
    return ", ".join(codes[:-1]) + " and " + codes[-1]


def codes_text(codes) -> str:
    """ "code 7" or "codes 7 and 8"."""
    codes = list(codes)
    return ("code " if len(codes) == 1 else "codes ") + _code_list(codes)


def _pct(value: float) -> str:
    return f"{100 * value:.2f}%"


# ---------------------------------------------------------------------------
# one side of a record
# ---------------------------------------------------------------------------


@dataclass
class Side:
    """One raw variable in one year."""

    dataset: inventory.Dataset
    name: str
    facts: inventory.Facts | None
    root: Path

    @property
    def label(self) -> str:
        return self.dataset.labels.get(self.name, "")

    @property
    def storage(self) -> str:
        return self.dataset.storage.get(self.name, "number")

    @property
    def value_labels(self) -> dict[str, str]:
        return self.dataset.value_labels.get(self.name, {})

    def file(self) -> str:
        try:
            return self.dataset.path.relative_to(self.root).as_posix()
        except ValueError:
            return self.dataset.path.name


def side_kind(name: str, side: Side, classification: set[str]) -> str:
    """The kind of one side: identifier, classification, categorical,
    number or text."""
    facts = side.facts
    if inventory.is_identifier(name, facts):
        return "identifier"
    if facts is None or not facts.answers:
        return "text" if side.storage == "text" else "categorical"
    if name in classification and facts.shares_2digit is not None:
        return "classification"
    if facts.distinct <= inventory.MAX_SHOWN_CODES:
        return "categorical"
    return "text" if side.storage == "text" else "number"


def pair_kind(name: str, one: Side, two: Side, classification: set[str]) -> str:
    kinds = {side_kind(name, one, classification),
             side_kind(name, two, classification)}
    for kind in ("identifier", "text", "classification", "number"):
        if kind in kinds:
            return kind
    return "categorical"


def public_stats(side: Side, kind: str, *, total: bool = False) -> dict[str, Any]:
    """The aggregates that an output file may hold: the privacy gate of the
    fill. An identifier and a text column get counts only. Shares only for
    40 codes or fewer, and only for number codes or digit-like text."""
    facts = side.facts
    if facts is None:
        return {"kind": kind, "rows": side.dataset.rows}
    held: dict[str, Any] = {
        "kind": kind, "rows": facts.rows, "answers": facts.answers,
        "missing_share": round(facts.missing_share, 6),
        "distinct": facts.distinct}
    if kind in ("identifier", "text"):
        return held
    if facts.shares is not None and facts.distinct <= inventory.MAX_SHOWN_CODES \
            and (facts.storage == "number" or facts.digit_codes):
        held["shares"] = {code: round(share, 6) for code, share in sorted(
            facts.shares.items(), key=lambda item: _sort_key(item[0]))}
    if kind == "number" and facts.mean is not None:
        held.update(mean=round(facts.mean, 6), sd=round(facts.sd, 6),
                    median=round(facts.median, 6), minimum=facts.minimum,
                    maximum=facts.maximum)
    if kind == "classification" and facts.shares_2digit is not None \
            and len(facts.shares_2digit) <= 100:
        held["shares_2digit"] = {code: round(share, 6) for code, share in
                                 sorted(facts.shares_2digit.items(),
                                        key=lambda item: _sort_key(item[0]))}
    if total and facts.total is not None:
        held["total"] = round(facts.total, 2)
    return held


def _sort_key(code: str):
    number = _number(code)
    return (0, number, "") if number is not None else (1, 0.0, str(code))


# ---------------------------------------------------------------------------
# the statistics
# ---------------------------------------------------------------------------


def tvd(one: dict[str, float] | None, two: dict[str, float] | None) -> float | None:
    if one is None or two is None:
        return None
    codes = set(one) | set(two)
    return 0.5 * sum(abs(one.get(code, 0.0) - two.get(code, 0.0))
                     for code in codes)


def smd(one: inventory.Facts, two: inventory.Facts) -> float | None:
    if one.mean is None or two.mean is None:
        return None
    pooled = math.sqrt(((one.sd or 0.0) ** 2 + (two.sd or 0.0) ** 2) / 2)
    if pooled == 0:
        return 0.0 if one.mean == two.mean else float("inf")
    return abs(two.mean - one.mean) / pooled


def code_moves(one: dict[str, float], two: dict[str, float],
               limits: Thresholds) -> list[tuple[str, float, float]]:
    """The test for each code (the skeptic's point 3): a code with
    ``code_floor`` or more in either year whose share moves by ``code_pp``
    percentage points or by a factor of ``code_factor``."""
    held = []
    for code in sorted(set(one) | set(two), key=_sort_key):
        first, second = one.get(code, 0.0), two.get(code, 0.0)
        if max(first, second) < limits.code_floor:
            continue
        low = min(first, second)
        ratio = max(first, second) / low if low > 0 else float("inf")
        if abs(second - first) * 100 >= limits.code_pp or ratio >= limits.code_factor:
            held.append((code, first, second))
    return held


@dataclass
class Finding:
    code: str
    text: str
    values: dict[str, Any] = field(default_factory=dict)
    excused: str | None = None

    def as_dict(self) -> dict[str, Any]:
        held = {"code": self.code, "text": self.text}
        if self.values:
            held["values"] = self.values
        if self.excused:
            held["excused"] = self.excused
        return held


@dataclass
class Record:
    """One raw variable of one year, or one pair of the two years."""

    id: str
    match: str
    family: str
    reference: Side | None
    new: Side | None
    kind: str
    changes: list[Finding] = field(default_factory=list)
    notes: list[Finding] = field(default_factory=list)
    tests: dict[str, str] = field(default_factory=dict)
    move: dict[str, Any] = field(default_factory=dict)
    rename: dict[str, Any] | None = None
    rename_candidates: list[dict[str, Any]] = field(default_factory=list)
    used_by: list[str] = field(default_factory=list)
    expected: str | None = None
    moved: str | None = None
    stata_name: str | None = None

    @property
    def severity(self) -> str:
        # CHANGED (2026-10-07, check round 1): a rename (SR) is a flag, as
        # design 2.1 says. Owner, 2026-10-06: "If different name we have to
        # flag it".
        # CHANGED (2026-10-09, compare groups): a new source variable (NN)
        # is a flag too. It was "none". The owner approved the flag on
        # 2026-10-09 ("Yes, as shown"): the agents read a new variable in
        # the find, and code never pairs it with a GLD variable.
        if self.changes or self.match in ("SR", "NN"):
            return "flag"
        return "note" if self.notes else "none"

    @property
    def name(self) -> str:
        return (self.reference or self.new).name

    def flag_codes(self) -> list[str]:
        """The flag codes, each once, in the order found."""
        held: list[str] = []
        for item in self.changes:
            if item.code not in held:
                held.append(item.code)
        return held

    def label_changed(self) -> bool:
        """True when C5 stands: the label words changed and E did not
        excuse it."""
        return any(item.code == "C5" and not item.excused for item in self.notes)

    def as_dict(self) -> dict[str, Any]:
        def side(value: Side | None, stata: str | None = None) -> dict | None:
            if value is None:
                return None
            labels = value.value_labels
            held = {"dataset": value.dataset.family, "file": value.file(),
                    "name": value.name, "label": value.label,
                    "storage": value.storage}
            if stata and stata != value.name:
                held["stata_name"] = stata
            if labels and len(labels) <= 100:
                held["value_labels"] = dict(sorted(
                    labels.items(), key=lambda item: _sort_key(item[0])))
            held["stats"] = public_stats(value, self.kind,
                                         total=self.expected == "weight")
            return held

        held = {"id": self.id, "match": self.match,
                "severity": self.severity,
                "changes": [item.as_dict() for item in self.changes],
                "notes": [item.as_dict() for item in self.notes],
                "tests": self.tests,
                "reference": side(self.reference, self.stata_name),
                "new": side(self.new),
                "move": self.move, "rename": self.rename,
                "rename_candidates": self.rename_candidates,
                "used_by": self.used_by}
        if self.moved:
            held["moved"] = self.moved
        return held


def compare_pair(record: Record, limits: Thresholds, gap: int) -> None:
    """Run the tests of one pair and fill the record: its change codes, its
    notes, its tests and its match code (SS or NS for a same-name pair)."""
    one, two = record.reference, record.new
    a, b = one.facts, two.facts
    changes: list[Finding] = []
    notes: list[Finding] = []
    # label
    label = same_label(one.label, two.label)
    record.tests["name"] = "pass" if one.name == two.name else "new name"
    record.tests["label"] = ("not run" if label is None
                             else "pass" if label else "fail")
    if label is False:
        notes.append(Finding("C5", "The label words changed.",
                             {"reference": one.label, "new": two.label}))
    # codes
    labels_one, labels_two = one.value_labels, two.value_labels
    code_texts: list[str] = []
    code_values: dict[str, Any] = {}
    if labels_one or labels_two:
        added = sorted(set(labels_two) - set(labels_one), key=_sort_key)
        removed = sorted(set(labels_one) - set(labels_two), key=_sort_key)
        changed = sorted((code for code in set(labels_one) & set(labels_two)
                          if normalize(labels_one[code])
                          != normalize(labels_two[code])), key=_sort_key)
        if added:
            code_texts.append(f"Value labels added for {codes_text(added)}.")
            code_values["labels_added"] = added
        if removed:
            code_texts.append(f"Value labels removed for {codes_text(removed)}.")
            code_values["labels_removed"] = removed
        if changed:
            code_texts.append(f"The value labels of {codes_text(changed)} changed.")
            code_values["labels_changed"] = {
                code: [labels_one[code], labels_two[code]] for code in changed}
        if a is not None and b is not None and a.shares is not None \
                and b.shares is not None:
            new_codes = {code: share for code, share in b.shares.items()
                         if code not in a.shares and code not in labels_two
                         and share >= limits.new_code_share}
            if new_codes:
                shown = sorted(new_codes, key=_sort_key)
                code_texts.append(
                    f"New {codes_text(shown)} with no value label: "
                    + _code_list(_pct(new_codes[code]) for code in shown)
                    + " of the answers.")
                code_values["new_codes"] = {code: round(new_codes[code], 6)
                                            for code in shown}
            lost = {code: share for code, share in a.shares.items()
                    if code in labels_one and share >= limits.lost_code_share
                    and b.shares.get(code, 0.0) == 0.0}
            if lost:
                shown = sorted(lost, key=_sort_key)
                code_texts.append(
                    f"{codes_text(shown).capitalize()} had "
                    + _code_list(_pct(lost[code]) for code in shown)
                    + " of the answers and has none now.")
                code_values["lost_codes"] = {code: round(lost[code], 6)
                                             for code in shown}
        if code_texts:
            changes.append(Finding("C1", " ".join(code_texts), code_values))
        record.tests["codes"] = "fail" if code_texts else "pass"
    else:
        record.tests["codes"] = "none"
    # statistics
    stats_texts: list[Finding] = []
    move: dict[str, Any] = {}
    if one.storage != two.storage:
        stats_texts.append(Finding(
            "C3", f"The storage changed from {one.storage} to {two.storage}.",
            {"reference": one.storage, "new": two.storage}))
    if a is not None and b is not None:
        missing_pp = 100 * (b.missing_share - a.missing_share)
        move["missing_pp"] = round(missing_pp, 4)
        if abs(missing_pp) >= limits.missing_pp:
            stats_texts.append(Finding(
                "C2", f"The missing share moved from {_pct(a.missing_share)} "
                f"to {_pct(b.missing_share)}.",
                {"missing_pp": round(missing_pp, 4)}))
        kind = record.kind
        if kind == "number":
            value = smd(a, b)
            if value is not None:
                move["smd"] = round(value, 4) if math.isfinite(value) else None
                if value >= limits.smd:
                    stats_texts.append(Finding(
                        "C4", f"The mean moved from {a.mean:.4g} to {b.mean:.4g} "
                        f"(SMD {value:.3f}).", {"smd": round(value, 4)
                                                if math.isfinite(value) else None}))
            if a.median and b.median and (a.median > 0) == (b.median > 0):
                low, high = sorted((abs(a.median), abs(b.median)))
                ratio = high / low
                move["median_ratio"] = round(ratio, 4)
                if ratio >= limits.median_factor:
                    stats_texts.append(Finding(
                        "C3", f"The median moved from {a.median:.4g} to "
                        f"{b.median:.4g}.", {"median_ratio": round(ratio, 4)}))
        elif kind == "categorical":
            value = tvd(a.shares, b.shares)
            if value is not None:
                move["tvd"] = round(value, 4)
                if value >= limits.tvd:
                    stats_texts.append(Finding(
                        "C4", f"The code shares moved (TVD {value:.3f}).",
                        {"tvd": round(value, 4)}))
                moves = code_moves(a.shares, b.shares, limits)
                if moves:
                    show = (a.storage == "number" or a.digit_codes)
                    text = ("The share of code " + _code_list(
                        f"{code} moved from {_pct(first)} to {_pct(second)}"
                        for code, first, second in moves) + "."
                        if show else f"The share of {len(moves)} codes moved.")
                    stats_texts.append(Finding(
                        "C4", text, {"codes": {code: [round(first, 6),
                                                      round(second, 6)]
                                               for code, first, second in moves}}
                        if show else {}))
        elif kind == "classification":
            value = tvd(a.shares_2digit, b.shares_2digit)
            if value is not None:
                move["tvd_2digit"] = round(value, 4)
                if value >= limits.tvd_2digit:
                    stats_texts.append(Finding(
                        "C4", f"The 2-digit shares moved (TVD {value:.3f}).",
                        {"tvd_2digit": round(value, 4)}))
    record.tests["statistics"] = "fail" if stats_texts else "pass"
    changes.extend(stats_texts)
    record.move = move
    record.changes, record.notes = changes, notes
    _expected(record, limits, gap)
    if record.match not in ("SR",):
        record.match = _same_or_new(record)


def _same_or_new(record: Record) -> str:
    """NS when the label failed and the codes or the statistics failed too,
    or when the label test could not run and both others failed. Else SS.
    Codes that E excused do not count."""
    codes = set(record.flag_codes())
    label_failed = record.label_changed()
    codes_failed = "C1" in codes
    stats_failed = bool(codes & {"C2", "C3", "C4"})
    if label_failed and (codes_failed or stats_failed):
        return "NS"
    if record.tests.get("label") == "not run" and codes_failed and stats_failed:
        return "NS"
    return "SS"


def _code_numbers(shares: dict[str, float] | None) -> set[float] | None:
    if not shares:
        return None
    numbers = {_number(code) for code in shares}
    return None if None in numbers else numbers


def _expected(record: Record, limits: Thresholds, gap: int) -> None:
    """The rule E of the skeptic's point 10: excuse only the expected
    pattern of an ID, time or weight input."""
    pattern = record.expected
    if pattern is None:
        return
    a, b = record.reference.facts, record.new.facts
    excuse: tuple[str, ...] = ()
    text = ""
    if pattern == "id":
        excuse = ("C2", "C4")
        text = "An ID input or a merge key. Its distribution may move."
    elif pattern in ("year", "quarter", "month"):
        one = _code_numbers(a.shares if a else None)
        two = _code_numbers(b.shares if b else None)
        if one is not None and two is not None and one and two:
            if pattern == "year" and two == {code + gap for code in one}:
                excuse = ("C1", "C4", "C5")
                text = f"The year codes moved by {gap}, as the survey years do."
            elif pattern == "quarter":
                shift = min(two) - min(one)
                if len(one) == len(two) and two == {code + shift for code in one}:
                    excuse = ("C1", "C4", "C5")
                    text = (f"The quarter codes moved by one constant ({shift:g})."
                            if shift else "The quarter codes are the same.")
            elif pattern == "month" and one == two:
                excuse = ("C4",)
                text = "The month codes are the same."
    elif pattern == "weight":
        excuse = ("C2", "C4")
        text = "A weight input. Its storage, its median and its total stay checked."
    if not excuse:
        return
    kept = []
    for item in record.changes:
        if item.code in excuse:
            item.excused = "E"
            record.notes.append(item)
        else:
            kept.append(item)
    record.changes = kept
    if pattern == "weight" and a is not None and b is not None \
            and a.total and b.total:
        change = b.total / a.total - 1
        record.move["total_change"] = round(change, 4)
        text += f" The total moved by {100 * change:.1f}%."
        if abs(change) >= limits.weight_total:
            record.changes.append(Finding(
                "C4", f"The total of the weights moved by {100 * change:.1f}%.",
                {"total_change": round(change, 4)}))
    for item in record.notes:
        if item.code == "C5" and "C5" in excuse:
            item.excused = "E"
    record.notes.insert(0, Finding("E", text, {"pattern": pattern}))


# ---------------------------------------------------------------------------
# the whole comparison
# ---------------------------------------------------------------------------


@dataclass
class Comparison:
    """All the records of two years, and the dataset pairs."""

    pairs: list[tuple[inventory.Dataset, inventory.Dataset]]
    reference_only: list[inventory.Dataset]
    new_only: list[inventory.Dataset]
    records: list[Record]
    limits: Thresholds

    def counts(self) -> dict[str, int]:
        held = {code: 0 for code in MATCH_CODES}
        for record in self.records:
            held[record.match] += 1
        return held

    def for_reference(self, path: Path, name: str) -> Record | None:
        """The record of a reference name in a reference file. A name of an
        unpaired file that a paired file also holds has the record of the
        paired file."""
        fallback = None
        for record in self.records:
            side = record.reference
            if side is None or side.name != name:
                continue
            if side.dataset.path == path:
                return record
            if fallback is None and record.new is not None:
                fallback = record
        if fallback is not None:
            return fallback
        for record in self.records:
            if record.reference is not None and record.reference.name == name:
                return record
        return None


def _rename_ok(one: Side, two: Side, limits: Thresholds,
               classification: set[str], gap: int) -> tuple[bool, list[str]]:
    """A rename candidate: the same storage, the same non-empty label, the
    same value labels and no sharp move in the statistics."""
    passed = []
    if one.storage != two.storage:
        return False, passed
    passed.append("storage")
    if same_label(one.label, two.label) is not True:
        return False, passed
    passed.append("label")
    probe = Record(id="", match="SR", family="", reference=one, new=two,
                   kind=pair_kind(two.name, one, two, classification))
    compare_pair(probe, limits, gap)
    if probe.tests.get("codes") == "fail":
        return False, passed
    passed.append("codes")
    if probe.tests.get("statistics") == "fail":
        return False, passed
    passed.append("statistics")
    return True, passed


def build(reference: list[inventory.Dataset], new: list[inventory.Dataset],
          facts: dict[Path, dict[str, inventory.Facts]], *,
          classification: set[str], expected: dict[str, str], gap: int,
          roots: tuple[Path, Path], limits: Thresholds | None = None) -> Comparison:
    """Pair the datasets by name stem and build the records."""
    limits = limits or Thresholds()
    ref_root, new_root = roots
    by_family_new: dict[str, list[inventory.Dataset]] = {}
    for dataset in new:
        by_family_new.setdefault(dataset.family, []).append(dataset)
    by_family_ref: dict[str, list[inventory.Dataset]] = {}
    for dataset in reference:
        by_family_ref.setdefault(dataset.family, []).append(dataset)
    pairs = []
    for family_, held in by_family_ref.items():
        partner = by_family_new.get(family_, [])
        if len(held) == 1 and len(partner) == 1:
            pairs.append((held[0], partner[0]))
    paired_ref = {one.path for one, _ in pairs}
    paired_new = {two.path for _, two in pairs}
    reference_only = [item for item in reference if item.path not in paired_ref]
    new_only = [item for item in new if item.path not in paired_new]

    def side(dataset: inventory.Dataset, name: str, root: Path) -> Side:
        return Side(dataset, name, facts.get(dataset.path, {}).get(name), root)

    records: list[Record] = []
    left: list[Side] = []
    right: list[Side] = []
    for one, two in pairs:
        names_two = set(two.names)
        for name in one.names:
            if name in names_two:
                first, second = side(one, name, ref_root), side(two, name, new_root)
                record = Record(id=f"{one.family}:{name}", match="SS",
                                family=one.family, reference=first, new=second,
                                kind=pair_kind(name, first, second, classification),
                                expected=expected.get(name))
                compare_pair(record, limits, gap)
                records.append(record)
            else:
                left.append(side(one, name, ref_root))
        names_one = set(one.names)
        right.extend(side(two, name, new_root) for name in two.names
                     if name not in names_one)
    held_ref = {name for one, _ in pairs for name in one.names}
    held_new = {name for _, two in pairs for name in two.names}
    for dataset in reference_only:
        for name in dataset.names:
            if name not in held_ref:
                held_ref.add(name)
                left.append(side(dataset, name, ref_root))
    for dataset in new_only:
        for name in dataset.names:
            if name not in held_new:
                held_new.add(name)
                right.append(side(dataset, name, new_root))
    # The same name in another dataset: a moved question.
    right_names: dict[str, list[Side]] = {}
    for item in right:
        right_names.setdefault(item.name, []).append(item)
    left_names: dict[str, list[Side]] = {}
    for item in left:
        left_names.setdefault(item.name, []).append(item)
    moved = {name for name in left_names
             if len(left_names[name]) == 1 and len(right_names.get(name, [])) == 1}
    for name in sorted(moved):
        first, second = left_names[name][0], right_names[name][0]
        record = Record(id=f"{first.dataset.family}:{name}", match="SS",
                        family=first.dataset.family, reference=first, new=second,
                        kind=pair_kind(name, first, second, classification),
                        expected=expected.get(name),
                        moved=f"{first.dataset.path.name} to {second.dataset.path.name}")
        compare_pair(record, limits, gap)
        records.append(record)
    left = [item for item in left if item.name not in moved]
    right = [item for item in right if item.name not in moved]
    # The rename search: only among the names with no partner.
    candidates: dict[int, list[tuple[Side, list[str]]]] = {}
    back: dict[int, list[Side]] = {}
    for i, one in enumerate(left):
        for j, two in enumerate(right):
            ok, passed = _rename_ok(one, two, limits, classification, gap)
            if ok:
                candidates.setdefault(i, []).append((two, passed))
                back.setdefault(j, []).append(one)
    renamed_right: set[int] = set()
    for i, one in enumerate(left):
        found = candidates.get(i, [])
        if len(found) == 1:
            two, passed = found[0]
            j = right.index(two)
            if len(back.get(j, [])) == 1:
                record = Record(id=f"{one.dataset.family}:{one.name}", match="SR",
                                family=one.dataset.family, reference=one, new=two,
                                kind=pair_kind(two.name, one, two, classification),
                                expected=expected.get(one.name))
                compare_pair(record, limits, gap)
                record.match = "SR"
                record.rename = {"from": one.name, "to": two.name,
                                 "tests": passed}
                records.append(record)
                renamed_right.add(j)
                continue
        record = Record(id=f"{one.dataset.family}:{one.name}", match="DR",
                        family=one.dataset.family, reference=one, new=None,
                        kind=side_kind(one.name, one, classification))
        record.rename_candidates = [
            {"name": two.name, "dataset": two.dataset.family, "passed": passed}
            for two, passed in found]
        records.append(record)
    for j, two in enumerate(right):
        if j in renamed_right:
            continue
        records.append(Record(id=f"{two.dataset.family}:{two.name}", match="NN",
                              family=two.dataset.family, reference=None, new=two,
                              kind=side_kind(two.name, two, classification)))
    seen: dict[str, int] = {}
    for record in records:
        seen[record.id] = seen.get(record.id, 0) + 1
    for record in records:
        if seen[record.id] > 1 and record.match == "NN":
            record.id = f"new:{record.id}"
    return Comparison(pairs, reference_only, new_only, records, limits)
