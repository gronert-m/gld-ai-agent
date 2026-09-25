"""The Stata fidelity run of build plan step 4.

Python iterates, Stata verifies, and the deliverable is the do-file.
The engine already computed every number a card shows. This module
proves those numbers in real batch Stata, once per section: the cards'
own Stata blocks run against the assembled dataset, Stata computes the
same statistics, and code compares them number for number. Each card's
``numbers.stata_agrees`` becomes a measured true or false, and a false
carries ``numbers.stata_diffs``, biggest difference first.

The do-file the run writes:

* ``use`` of the assembled dataset that prep-2's assembly saved;
* the blocks of the already approved upstream cards, in dependency
  order, because a section's variables may read variables that earlier
  sections created;
* the section's candidate blocks, same ordering rule;
* after each candidate block, one marker line per statistic:

      GLD_FIDELITY <variable> BEGIN            the block starts
      GLD_FIDELITY <variable> <statistic> <n>  one measured number

The statistics per card: the row count, the nonmissing and missing
counts, the missing split over the dot and the extended codes, one
count per category the engine observed plus one count of rows in none
of those categories, min and max for a numeric, and the weighted forms
when the card's numbers carry them. The none-of-those count catches a
code Stata produces that the engine never saw.

The file saves nothing. There is no save, no export and no outfile,
and the guard's lint refuses a save if one ever appears, because the
writer lints its own output and ``stata_exec.run_guarded`` lints it
again. Fidelity verifies; only prep-2's assembly saves datasets.

The run goes through ``stata_exec.run_guarded`` with the raw Data
folders and the assembled dataset read-only, behind one typed yes. The
step is free and local, so the question has no box: the mock (version
3, section 18) gives one bold question and two facts. Inside the
pilot the step asks nothing, draws its block counter from the Stata
log ("block 20 of 23, weight") and prints one result line. A log
whose run hit any r()
error is never interpreted: the refusal names the variable whose block
was running, from the BEGIN markers. A marker missing from a clean log
refuses rather than guesses.

No model call and no network call happens anywhere in this module.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "assembly"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import card as card_mod  # noqa: E402
import stata_exec  # noqa: E402
import stata_run  # noqa: E402

MARKER = "GLD_FIDELITY"
DO_NAME = "fidelity.do"

# The cards and the report live in the survey's Work folder, beside
# prep-2's own harmonization-prep folder.
CARDS_FOLDERS = ("harmonization", "cards")
REPORT_FOLDERS = ("harmonization", "fidelity")

# A real statistic compares within this closeness, the tolerance the
# engine agreement test proved. A count compares exactly.
FLOAT_REL_TOL = 1e-12
FLOAT_ABS_TOL = 1e-12

# One marker line of the log: the variable, the statistic, and the
# value. A BEGIN line has no value. The command echo in the log starts
# with ". display", so only the printed line matches from column one.
_MARK = re.compile(rf"^{MARKER} (\S+) (\S+)(?:\s+(\S+))?\s*$")
_R_CODE = re.compile(r"^r\((\d+)\);$")


def _durable(value: Any) -> str:
    """A path as text, never through a drive alias."""
    import short_paths  # noqa: PLC0415

    return short_paths.durable_text(value)


# ---------------------------------------------------------------------------
# the order the blocks run in
# ---------------------------------------------------------------------------


def ordered(cards: list[dict],
            satisfied: frozenset[str] | set[str] = frozenset()
            ) -> list[dict]:
    """The cards in an order every ``logic.depends_on`` allows.

    ``satisfied`` names variables an earlier group already created, so
    a candidate may depend on an approved upstream card. A dependency
    that no card and no ``satisfied`` name provides refuses with the
    names, and so does a cycle. The sort is stable: a card runs as
    early as its dependencies allow, in the given order.
    """
    by_name = {str(c["variable"]): c for c in cards}
    waiting = list(cards)
    placed: set[str] = set(satisfied)
    missing: list[str] = []
    for c in cards:
        for dep in (c.get("logic") or {}).get("depends_on") or []:
            if str(dep) not in by_name and str(dep) not in placed:
                missing.append(f"the card for {c['variable']} depends on "
                               f"{dep}, and no card in the run provides "
                               f"{dep}")
    if missing:
        raise ValueError("the fidelity run refuses: "
                         + "; ".join(missing))
    out: list[dict] = []
    while waiting:
        ready = [c for c in waiting
                 if all(str(d) in placed for d in
                        (c.get("logic") or {}).get("depends_on") or [])]
        if not ready:
            names = ", ".join(sorted(str(c["variable"]) for c in waiting))
            raise ValueError("the fidelity run refuses: the cards "
                             f"{names} depend on each other in a cycle, "
                             "so no run order exists")
        for c in ready:
            out.append(c)
            placed.add(str(c["variable"]))
            waiting.remove(c)
    return out


# ---------------------------------------------------------------------------
# the statistics: what is measured and what the engine expects
# ---------------------------------------------------------------------------


def _is_string(engine: dict) -> bool:
    """Read the measured output type, including digit-coded strings."""
    if engine.get("statistics_version") != 2 or engine.get("kind") not in (
            "numeric", "string"):
        raise ValueError("the fidelity run refuses legacy card statistics: "
                         "recompute this card with output statistics version 2; "
                         "its categories may describe raw responses")
    return engine["kind"] == "string"


def measurements(engine: dict) -> list[dict]:
    """The measured statistics of one card, in marker order.

    Each entry carries ``statistic`` (the marker token), ``engine``
    (the expected value), ``kind`` ("count" compares exactly, "real"
    within FLOAT tolerance) and, for a category, ``label`` (the words
    a diff shows) and ``code`` (the code text).
    """
    string_var = _is_string(engine)
    n = int(engine.get("n") or 0)
    missing = int(engine.get("missing") or 0)
    out: list[dict] = [
        {"statistic": "rows", "engine": int(engine["rows"]), "kind": "count",
         "label": "rows"},
        {"statistic": "n", "engine": n, "kind": "count", "label": "n"},
        {"statistic": "missing", "engine": missing, "kind": "count",
         "label": "missing"},
    ]
    if not string_var:
        codes = dict(engine.get("missing_codes") or {})
        dot = int(codes.get(".", 0))
        out.append({"statistic": "miss_dot", "engine": dot,
                    "kind": "count", "label": "missing ."})
        for token in sorted(codes):
            if token == ".":
                continue
            out.append({"statistic": f"miss_{token[1:]}",
                        "engine": int(codes[token]), "kind": "count",
                        "label": f"missing {token}"})
        out.append({"statistic": "miss_other", "engine": 0,
                    "kind": "count",
                    "label": "missing codes the engine never saw"})
    categories = list((engine.get("by_category") or {}).items())
    for at, (code, count) in enumerate(categories, 1):
        out.append({"statistic": f"cat{at}", "engine": int(count),
                    "kind": "count", "label": f"category {code}",
                    "code": str(code)})
    if categories:
        out.append({"statistic": "cat_other", "engine": 0,
                    "kind": "count",
                    "label": "rows in none of the observed categories"})
    if not string_var and engine.get("min") is not None:
        out.append({"statistic": "min", "engine": float(engine["min"]),
                    "kind": "real", "label": "min"})
        out.append({"statistic": "max", "engine": float(engine["max"]),
                    "kind": "real", "label": "max"})
    if not string_var and engine.get("mean") is not None:
        out.append({"statistic": "mean", "engine": float(engine["mean"]),
                    "kind": "real", "label": "mean"})
    weighted = engine.get("weighted") or {}
    if engine.get("weight") and weighted:
        out.append({"statistic": "wrows",
                    "engine": int(weighted.get("rows") or 0),
                    "kind": "count", "label": "weighted rows"})
        if weighted.get("mean") is not None:
            out.append({"statistic": "wmean",
                        "engine": float(weighted["mean"]),
                        "kind": "real", "label": "weighted mean"})
        if weighted.get("sum_weights") is not None:
            out.append({"statistic": "sum_weights",
                        "engine": float(weighted["sum_weights"]),
                        "kind": "real", "label": "sum of valid weights"})
    return out


def _code_literal(code: str, string_var: bool) -> str:
    """One category code as a Stata literal."""
    if not string_var:
        return code
    if '"' in code:
        raise ValueError("the fidelity run refuses: the category "
                         f"{code!r} holds a quote, which a Stata "
                         "condition cannot carry")
    return f'"{code}"'


def measurement_lines(variable: str, engine: dict) -> list[str]:
    """The Stata lines that print one card's markers.

    One ``quietly count`` or ``quietly summarize`` per statistic, then
    one display line in the fixed marker form. No data value reaches
    the log: every printed number is a count or a summary statistic.
    """
    string_var = _is_string(engine)
    lines: list[str] = []

    def count(statistic: str, condition: str | None) -> None:
        lines.append("quietly count" + (f" if {condition}"
                                        if condition else ""))
        lines.append(f'display "{MARKER} {variable} {statistic} " r(N)')

    marks = {m["statistic"]: m for m in measurements(engine)}
    count("rows", None)
    count("n", f"!mi({variable})")
    count("missing", f"mi({variable})")
    if not string_var:
        listed = [f".{name[5:]}" for name in marks
                  if name.startswith("miss_") and name != "miss_dot"
                  and name != "miss_other"]
        count("miss_dot", f"{variable} == .")
        for token in listed:
            count(f"miss_{token[1:]}", f"{variable} == {token}")
        other = f"mi({variable}) & {variable} != ."
        for token in listed:
            other += f" & {variable} != {token}"
        count("miss_other", other)
    categories = [(name, marks[name]["code"]) for name in marks
                  if name.startswith("cat") and name != "cat_other"]
    for name, code in categories:
        count(name, f"{variable} == {_code_literal(code, string_var)}")
    if categories:
        other = f"!mi({variable})"
        for _, code in categories:
            other += (f" & {variable} != "
                      f"{_code_literal(code, string_var)}")
        count("cat_other", other)
    if "min" in marks:
        lines.append(f"quietly summarize {variable}")
        lines.append(f'display "{MARKER} {variable} min " %20.0g r(min)')
        lines.append(f'display "{MARKER} {variable} max " %20.0g r(max)')
    if "mean" in marks:
        lines.append(f"quietly summarize {variable}")
        lines.append(f'display "{MARKER} {variable} mean " %20.0g r(mean)')
    if "wrows" in marks:
        weight = str(engine.get("weight"))
        lines.append(f"quietly summarize {variable} [aw={weight}]")
        lines.append(f'display "{MARKER} {variable} wrows " r(N)')
        if "wmean" in marks:
            lines.append(f'display "{MARKER} {variable} wmean " '
                         "%20.0g r(mean)")
        if "sum_weights" in marks:
            lines.append(f"quietly summarize {weight} if !mi({variable}) "
                         f"& !mi({weight}) & {weight} > 0")
            lines.append(f'display "{MARKER} {variable} sum_weights " '
                         "%20.0g r(sum)")
    return lines


# ---------------------------------------------------------------------------
# the do-file writer
# ---------------------------------------------------------------------------


def _block_lines(card: dict) -> list[str]:
    block = str((card.get("logic") or {}).get("stata_block") or "")
    return [line for line in block.splitlines() if line.strip()]


def fidelity_do_text(cards: list[dict], assembled_path: str | Path,
                     upstream: list[dict] | tuple = ()) -> str:
    """The whole fidelity do-file as text. Raises ValueError.

    ``cards`` are the section's candidates and ``upstream`` the
    already approved cards of earlier sections. An upstream card whose
    review state is not "approved" refuses, an impossible dependency
    order refuses (``ordered``), and a file the guard's lint flags,
    for example one whose block carries a save, refuses with the lines
    named. The file saves nothing by construction.
    """
    for c in upstream:
        state = (c.get("review") or {}).get("state")
        if state != "approved":
            raise ValueError("the fidelity run refuses: the upstream "
                             f"card {c.get('variable')} is not approved "
                             f"(state: {state}), and only approved "
                             "upstream blocks run")
    ordered_up = ordered(list(upstream))
    placed = {str(c["variable"]) for c in ordered_up}
    ordered_cand = ordered(list(cards), satisfied=placed)

    lines = ["* The fidelity run of harmonization step 4. Written by "
             "fidelity.py.",
             "* This file verifies and saves nothing. Only prep-2's "
             "assembly saves datasets.",
             f'use "{Path(assembled_path).as_posix()}", clear',
             ""]
    for c in ordered_up:
        lines.append(f'display "{MARKER} {c["variable"]} BEGIN"')
        lines += _block_lines(c)
        lines.append("")
    for c in ordered_cand:
        lines.append(f'display "{MARKER} {c["variable"]} BEGIN"')
        lines += _block_lines(c)
        lines += measurement_lines(str(c["variable"]),
                                   (c.get("numbers") or {}).get("engine")
                                   or {})
        lines.append("")
    text = "\n".join(lines).rstrip("\n") + "\n"

    flagged = stata_exec.lint(text)
    if flagged:
        said = "; ".join(f"line {f['line']}: {f['reason']}"
                         for f in flagged)
        raise ValueError("the guard's lint refuses the fidelity "
                         f"do-file: {said}")
    return text


def write_fidelity_do(cards: list[dict], assembled_path: str | Path,
                      out_dir: str | Path,
                      upstream: list[dict] | tuple = ()) -> dict:
    """Write the fidelity do-file into ``out_dir`` and describe it.

    Returns ``{"path", "text", "sha256", "blocks"}``. The text is the
    one ``fidelity_do_text`` builds, already linted.
    """
    text = fidelity_do_text(cards, assembled_path, upstream)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / DO_NAME
    path.write_text(text, encoding="utf-8")
    return {"path": str(path), "text": text,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "blocks": len(upstream) + len(cards)}


# ---------------------------------------------------------------------------
# the log
# ---------------------------------------------------------------------------


def parse_fidelity_log(text: str) -> dict[str, Any]:
    """The marker numbers of one fidelity log, and its errors.

    Returns ``{"numbers", "r_codes", "error_lines",
    "error_variable"}``. ``numbers`` maps a variable to its
    ``{statistic: value}``; a value Stata printed as the dot reads as
    None. ``error_variable`` is the variable whose block was running
    when the first r() error hit, from the BEGIN markers. Only marker
    lines and error lines are read, so no data value leaves the log.
    """
    numbers: dict[str, dict[str, float | None]] = {}
    running: str | None = None
    error_variable: str | None = None
    for raw in text.splitlines():
        line = raw.rstrip()
        match = _MARK.match(line)
        if match:
            variable, statistic, value = match.groups()
            if statistic == "BEGIN":
                running = variable
                continue
            if value is None:
                continue
            try:
                parsed = None if value == "." else float(value)
            except ValueError:
                continue
            numbers.setdefault(variable, {})[statistic] = parsed
            continue
        if _R_CODE.match(line.strip()) and error_variable is None:
            error_variable = running
    return {"numbers": numbers,
            "r_codes": stata_run.r_codes(text),
            "error_lines": stata_run.error_lines(text),
            "error_variable": error_variable}


def missing_markers(parsed: dict, cards: list[dict]) -> list[str]:
    """Every expected marker the log does not hold, as "variable
    statistic". A non-empty answer refuses the run: a missing marker
    is never guessed."""
    missing: list[str] = []
    for c in cards:
        variable = str(c["variable"])
        found = parsed.get("numbers", {}).get(variable, {})
        engine = (c.get("numbers") or {}).get("engine") or {}
        for m in measurements(engine):
            if m["statistic"] not in found:
                missing.append(f"{variable} {m['statistic']}")
    return missing


# ---------------------------------------------------------------------------
# the comparison
# ---------------------------------------------------------------------------


def compare(engine_numbers: dict, stata_numbers: dict) -> dict[str, Any]:
    """One card's numbers against Stata's, number for number.

    ``engine_numbers`` is the card's ``numbers.engine``;
    ``stata_numbers`` maps this variable's marker statistics to the
    values Stata printed. A count compares exactly and a real within
    the fixed tolerance. Returns ``{"agrees", "diffs"}`` with the
    diffs biggest difference first, each ``{statistic, engine,
    stata}``. A statistic the log never delivered raises ValueError:
    a missing number is refused, never guessed.
    """
    diffs: list[tuple[float, dict]] = []
    for m in measurements(engine_numbers):
        name = m["statistic"]
        if name not in stata_numbers:
            raise ValueError("the comparison refuses: the log holds no "
                             f"{name} marker, so that number cannot be "
                             "compared")
        stata_value = stata_numbers[name]
        engine_value = m["engine"]
        if stata_value is None:
            agree = False
            size = math.inf
        elif m["kind"] == "real":
            agree = math.isclose(float(engine_value), float(stata_value),
                                 rel_tol=FLOAT_REL_TOL,
                                 abs_tol=FLOAT_ABS_TOL)
            size = abs(float(engine_value) - float(stata_value))
        else:
            agree = float(engine_value) == float(stata_value)
            size = abs(float(engine_value) - float(stata_value))
        if not agree:
            shown = (stata_value if (stata_value is None
                                     or m["kind"] == "real")
                     else int(stata_value))
            diffs.append((size, {"statistic": m["label"],
                                 "engine": engine_value,
                                 "stata": shown}))
    diffs.sort(key=lambda pair: -pair[0])
    return {"agrees": not diffs, "diffs": [d for _, d in diffs]}


# ---------------------------------------------------------------------------
# the cards and the report on disk
# ---------------------------------------------------------------------------


def cards_folder(survey_root: str | Path) -> Path:
    work = stata_exec._work_path(Path(survey_root).resolve())
    return work.joinpath(*CARDS_FOLDERS)


def report_folder(survey_root: str | Path) -> Path:
    work = stata_exec._work_path(Path(survey_root).resolve())
    return work.joinpath(*REPORT_FOLDERS)


def load_cards(cards_dir: str | Path) -> list[dict]:
    """Every card in the folder, checked, sorted by file name.

    A card that does not fit the schema or its duties refuses with the
    file named, because a fidelity verdict stamped into a broken card
    would hide the break.
    """
    import revisions
    cards = revisions.load_current(cards_dir)
    for card in cards:
        try:
            card_mod.check_card(card)
        except ValueError as exc:
            raise ValueError(f"the current card {card.get('variable')} is invalid: {exc}") from exc
    return cards


def save_card(card: dict, cards_dir: str | Path) -> Path:
    """Publish a checked review update through the revision history."""
    import revisions
    card_mod.check_card(card)
    return revisions.save_current(card, cards_dir)


# ---------------------------------------------------------------------------
# the run
# ---------------------------------------------------------------------------


def _count(n: int, noun: str) -> str:
    return f"{n:,} {noun if n == 1 else noun + 's'}"


def statistics_count(cards: list[dict]) -> int:
    """The statistics that Stata computes for these cards."""
    return sum(len(measurements((c.get("numbers") or {}).get("engine")
                                or {})) for c in cards)


def panel_lines(survey_id: str, section: str, do_path: Path, sha256: str,
                upstream: list[dict] | tuple,
                candidates: list[dict]) -> list[str]:
    """The free question of the Stata check (the mock, section 18): the
    question, then two facts. The check is free and local, so it gets
    no box. The do-file, its sha256 and the log stay in the report."""
    import child_screen  # noqa: PLC0415

    name = child_screen.section_words(section)
    blocks = f"the {_count(len(candidates), name + ' block')}"
    if upstream:
        blocks = (f"{_count(len(upstream), 'approved block')} of earlier "
                  f"sections first, then {blocks}")
    return [
        f"Run the Stata check of section {name}?",
        f"It is free and local. Stata runs {blocks} and computes "
        f"{_count(statistics_count(candidates), 'statistic')}.",
        "The code compares each statistic with the card. Stata saves "
        f"nothing and stops after {stata_run.TIME_LIMIT_MINUTES} minutes "
        "at most.",
    ]


def _keyboard_confirm(lines: list[str],
                      heard: dict[str, Any] | None = None) -> bool:
    """The free question and its typed answer. ``heard`` gets the
    answer, so the screen can tell an Enter from a typed no."""
    import child_screen  # noqa: PLC0415

    screen = child_screen.Screen()
    screen.question(lines[0], lines[1:])
    answer = screen.ask("Type yes to run Stata (Enter skips): ")
    if heard is not None:
        heard["answer"] = answer
    return child_screen.is_yes(answer)


def _refused(sentence: str, kind: str | None = None,
             **details: Any) -> dict[str, Any]:
    return {"status": "refused", "refusal": sentence, "verdicts": {},
            "report": None, "refusal_kind": kind, **details}


class LogWatch:
    """The block counter of a running Stata check.

    It reads the new lines of the Stata log of this process and finds
    the printed BEGIN markers, so the screen can say "block 20 of 23,
    weight". It reads the marker lines only; no data value leaves the
    log. A log that Stata has not written yet reads as no block.
    """

    def __init__(self, scratch: Path, order: list[str],
                 started: float) -> None:
        self.scratch = Path(scratch)
        self.order = list(order)
        self.started = started
        self.path: Path | None = None
        self.offset = 0
        self.variable: str | None = None
        self._rest = ""

    def _find(self) -> Path | None:
        pattern = f"guarded_*_{os.getpid()}_*.log"
        try:
            held = [path for path in self.scratch.glob(pattern)
                    if path.stat().st_mtime >= self.started - 1]
        except OSError:
            return None
        return max(held, key=lambda path: path.stat().st_mtime,
                   default=None)

    def read(self) -> tuple[int, str | None]:
        """(the place of the running block, its variable), or (0, None)
        before the first block."""
        if self.path is None:
            self.path = self._find()
        if self.path is not None:
            try:
                with open(self.path, "r", encoding="utf-8",
                          errors="replace") as handle:
                    handle.seek(self.offset)
                    text = handle.read()
                    self.offset = handle.tell()
            except OSError:
                text = ""
            lines = (self._rest + text).split("\n")
            self._rest = lines.pop()
            for line in lines:
                held = _MARK.match(line.rstrip())
                if held and held.group(2) == "BEGIN":
                    self.variable = held.group(1)
        if self.variable in self.order:
            return self.order.index(self.variable) + 1, self.variable
        return 0, None


def _execution_cards(cards, survey_root):
    """Resolve only recorded lookup handles to their approved local files."""
    from copy import deepcopy
    import execution_context
    raw_dir = execution_context.survey_paths.find_stata_dir(Path(survey_root))
    result = deepcopy(list(cards))
    pattern = re.compile(r'(\busing\s+)("[^"\n]+"|[^\s,]+)', re.IGNORECASE)
    for card in result:
        receipt = (card.get("provenance") or {}).get("input_revision") or {}
        allowed = receipt.get("crosswalks") or {}
        def resolve(match):
            original = match.group(2).strip('"')
            name = original.replace("\\", "/").rsplit("/", 1)[-1]
            if name not in allowed or raw_dir is None:
                raise ValueError("the coding block uses a file outside its approved crosswalk inventory")
            path = raw_dir / name
            if original != name and Path(original).resolve() != path.resolve():
                raise ValueError("the coding block uses a different crosswalk path")
            if any(mark in str(path) for mark in ('"', '$', '`', "\n", "\r")):
                raise ValueError("the crosswalk path cannot be safely represented in Stata")
            return match.group(1) + '"' + path.resolve().as_posix() + '"'
        block = str(card["logic"]["stata_block"])
        # Only commands can reference lookup files; quoted label text is not code.
        card["logic"]["stata_block"] = "\n".join(
            pattern.sub(resolve, line) if re.match(r"^\s*merge\s", line, re.I) else line
            for line in block.splitlines())
    return result


def _current_inputs(cards, survey_root, cards_dir, assembled_path, upstream):
    import execution_context
    import revisions
    current = {card["variable"]: card for card in revisions.load_current(cards_dir)}
    # A coding receipt replays every current card, pending included
    # (the option-b ruling, 2026-09-24). A replayed variable that is
    # itself a candidate of this run needs no separate approval: its
    # block runs in this do-file.
    candidates = {str(card["variable"]) for card in cards}
    needed = {item["variable"] for card in cards
              for item in ((card.get("provenance") or {}).get("input_revision") or {}).get("upstream") or []}
    needed -= candidates
    supplied = {card["variable"]: card for card in upstream}
    if supplied and set(supplied) != needed:
        raise ValueError("fidelity upstream blocks differ from the Python coding input")
    selected = []
    for variable in needed:
        held = current.get(variable)
        if held is None or (held.get("review") or {}).get("state") != "approved":
            raise ValueError("a required upstream approval is no longer current")
        if variable in supplied and revisions.fingerprint(supplied[variable]) != revisions.fingerprint(held):
            raise ValueError("the supplied upstream card is not its current approved revision")
        selected.append(held)
    selected = ordered(selected)
    for card in [*selected, *cards]:
        state = revisions.current_status(cards_dir, card["variable"])
        if state and state.get("status") != "succeeded":
            raise ValueError("a newer coding attempt retired this card before fidelity")
        receipt = (card.get("provenance") or {}).get("input_revision")
        saved = current.get(card["variable"])
        if saved and (saved.get("logic") != card.get("logic")
                      or (saved.get("provenance") or {}).get("input_revision") != receipt):
            raise ValueError("the candidate coding block or input is not its current saved revision")
        execution_context.validate_receipt(receipt, survey_root, upstream=selected, assembled_path=assembled_path)
    return selected


def run_fidelity(cards: list[dict], survey_root: str | Path, *,
                 section: str, upstream: list[dict] | tuple = (),
                 assembled_path: str | Path | None = None,
                 cards_dir: str | Path | None = None,
                 stata_exe: str | None = None,
                 confirm=None, say=print,
                 timeout_seconds: float = stata_run.TIME_LIMIT_MINUTES * 60,
                 on_stata: Any = None
                 ) -> dict[str, Any]:
    """The fidelity run of one section, behind one typed yes.

    ``cards`` are the section's candidates and ``upstream`` the
    approved cards of earlier sections. The do-file is built and
    linted first, the panel shows what runs and the sha, and nothing
    is written before the yes. After the run each candidate card is
    stamped (``numbers.stata_agrees`` and, on false,
    ``numbers.stata_diffs``), written back through the card machinery,
    and the report lands at Work/harmonization/fidelity/<section>.json.

    Returns ``{"status", "verdicts", "diffs", "report", "do_sha256",
    "log", "refusal"}``. ``status`` is "ok", "declined" or "refused".
    A declined run runs nothing and writes nothing. A refusal also
    carries ``refusal_kind`` and its details, so the screen can print
    the sentence of the mock (section 14.4).

    ``on_stata(event, watch)`` hears the Stata run: "start" with a
    ``LogWatch`` just before Stata starts, and "end" after it stops.
    The screen draws the block counter from it.
    """
    survey_root = Path(survey_root).resolve()
    if not survey_root.is_dir():
        return _refused(f"the survey folder does not exist: "
                        f"{_durable(survey_root)}")
    if not cards:
        return _refused(f"the section {section} has no cards, so there "
                        "is nothing to verify", "no_cards")
    if assembled_path is None:
        assembled_path = (stata_run.durable_save_dir(survey_root)
                          / stata_run.DATA_NAME)
    assembled_path = Path(assembled_path)
    if not assembled_path.is_file():
        return _refused("the assembled dataset is missing: "
                        f"{_durable(assembled_path)}. Run prep-2's "
                        "assembly first.", "no_assembled")
    if cards_dir is None:
        cards_dir = cards_folder(survey_root)

    try:
        # Validate code/dependency structure before inspecting saved inputs.
        if upstream:
            fidelity_do_text(cards, assembled_path, upstream)
        upstream = _current_inputs(cards, survey_root, cards_dir, assembled_path, upstream)
        candidate_names = {card["variable"] for card in cards}
        replay = [card for card in upstream if card["variable"] not in candidate_names]
        text = fidelity_do_text(_execution_cards(cards, survey_root), assembled_path,
                                _execution_cards(replay, survey_root))
    except (OSError, ValueError) as exc:
        return _refused(str(exc))
    sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    scratch = stata_exec.scratch_folder(survey_root)
    do_path = scratch / DO_NAME

    lines = panel_lines(survey_root.name, section, do_path, sha256,
                        replay, cards)
    asked = confirm if confirm is not None else _keyboard_confirm
    if not asked(lines):
        return {"status": "declined", "refusal": None, "verdicts": {},
                "report": None,
                "sentence": ("not confirmed. Stata did not run and "
                             "nothing was written.")}

    exe = stata_exe or stata_exec.find_stata_exe()
    if not exe:
        return _refused("Stata is not installed here, so the fidelity "
                        "run cannot happen", "no_stata")
    try:
        _current_inputs(cards, survey_root, cards_dir, assembled_path, upstream)
    except (OSError, ValueError) as exc:
        return _refused(str(exc))
    scratch.mkdir(parents=True, exist_ok=True)
    do_path.write_text(text, encoding="utf-8")
    roots = stata_run.data_roots(survey_root, None) \
        + [assembled_path.parent.resolve()]
    order = [line.split()[2] for line in text.splitlines()
             if line.startswith(f'display "{MARKER} ')
             and line.rstrip().endswith('BEGIN"')]
    watch = LogWatch(scratch, order, time.time())
    if on_stata is not None:
        try:
            on_stata("start", watch)
        except Exception:  # noqa: BLE001 - a screen never stops Stata
            pass
    try:
        run = stata_exec.run_guarded(survey_root, text, exe,
                                     timeout_seconds=timeout_seconds,
                                     data_roots=roots)
    finally:
        if on_stata is not None:
            try:
                on_stata("end", watch)
            except Exception:  # noqa: BLE001 - a screen never stops Stata
                pass
    log = str(run.get("log_path") or "")
    if run.get("refused"):
        flagged = run.get("flagged_lines") or []
        reasons = "; ".join(str(f.get("reason")) for f in flagged)
        return _refused("the guard refused the fidelity do-file: "
                        + reasons, "guard", reasons=reasons)
    if run.get("error"):
        return _refused(str(run["error"]), "error")
    if run.get("timed_out"):
        return _refused("Stata hit the time limit and was stopped. The "
                        f"log is not interpreted. Log: {_durable(log)}",
                        "timed_out", log=_durable(log))

    log_text = ""
    if log:
        try:
            log_text = Path(log).read_text(encoding="utf-8",
                                           errors="replace")
        except OSError:
            log_text = ""
    parsed = parse_fidelity_log(log_text)
    if parsed["r_codes"]:
        where = parsed["error_variable"] or "the use of the assembled " \
            "dataset, before any block"
        codes = ", ".join(f"r({code})" for code in parsed["r_codes"])
        errors = "; ".join(parsed["error_lines"])
        return _refused(f"Stata hit {codes} while the block of {where} "
                        "was running. The log is not interpreted. "
                        f"{errors}. Log: {_durable(log)}", "r_code",
                        code=str(parsed["r_codes"][0]),
                        variable=parsed["error_variable"],
                        error_line=(parsed["error_lines"] or [""])[0],
                        log=_durable(log))
    absent = missing_markers(parsed, cards)
    if absent:
        return _refused("the log is missing the marker(s) "
                        + ", ".join(absent) + ", so the run is not "
                        f"interpreted. Log: {_durable(log)}", "markers",
                        missing=sorted({item.split()[0] for item in absent}),
                        log=_durable(log))

    try:
        _current_inputs(cards, survey_root, cards_dir, assembled_path, upstream)
    except (OSError, ValueError) as exc:
        return _refused(str(exc))
    verdicts: dict[str, bool] = {}
    diffs: dict[str, list[dict]] = {}
    rows = []
    for c in cards:
        variable = str(c["variable"])
        found = compare((c.get("numbers") or {}).get("engine") or {},
                        parsed["numbers"][variable])
        verdicts[variable] = found["agrees"]
        c["numbers"]["stata_agrees"] = found["agrees"]
        if found["diffs"]:
            diffs[variable] = found["diffs"]
            c["numbers"]["stata_diffs"] = found["diffs"]
        else:
            c["numbers"].pop("stata_diffs", None)
        save_card(c, cards_dir)
        rows.append({"variable": variable,
                     "stata_agrees": found["agrees"],
                     "diffs": found["diffs"]})

    report = {"survey": survey_root.name, "section": section,
              "at_utc": datetime.now(timezone.utc).isoformat(),
              "do_sha256": sha256, "do_file": _durable(do_path),
              "log": _durable(log), "variables": rows}
    folder = report_folder(survey_root)
    folder.mkdir(parents=True, exist_ok=True)
    report_path = folder / f"{section}.json"
    report_path.write_text(_durable(json.dumps(report, indent=2)) + "\n",
                           encoding="utf-8")

    agree = sum(1 for held in verdicts.values() if held)
    differ = len(verdicts) - agree
    say(f"{section}: {len(verdicts)} variable(s), {agree} agree"
        + (f", {differ} differ" if differ else ""))
    for variable, held in verdicts.items():
        if held:
            continue
        first = diffs[variable][0]
        say(f"  {variable}: Stata differs on {first['statistic']}: "
            f"engine {first['engine']}, Stata {first['stata']} "
            f"({len(diffs[variable])} difference(s))")

    return {"status": "ok", "refusal": None, "verdicts": verdicts,
            "diffs": diffs, "report": str(report_path),
            "do_sha256": sha256, "log": log,
            "statistics": statistics_count(cards)}


# ---------------------------------------------------------------------------
# the command line
# ---------------------------------------------------------------------------


_CHANGED_CARD = ("a required upstream approval is no longer current",
                 "the supplied upstream card is not its current approved "
                 "revision",
                 "a newer coding attempt retired this card before fidelity",
                 "the candidate coding block or input is not its current "
                 "saved revision")


def refusal_lines(result: dict[str, Any], screen: Any, *, section: str,
                  quiet: bool) -> None:
    """The lines of a refused Stata check, in the words of the mock
    (section 14.4). Inside the pilot the pilot prints the stop block
    after them, so the step prints the reason and its details only."""
    import child_screen  # noqa: PLC0415

    name = child_screen.section_words(section)
    kind = result.get("refusal_kind")
    refusal = str(result.get("refusal") or "")
    log = result.get("log")
    if kind == "r_code" and result.get("variable"):
        variable = result["variable"]
        screen.mark("fail", f"Stata stopped with error r({result['code']}) "
                            f"in the block of {variable}.", whole=True)
        if result.get("error_line"):
            screen.dim(str(result["error_line"]), 4)
        screen.line(f"Stata saved nothing, and the {name} cards have no "
                    "Stata result yet.", 4)
        if log:
            screen.dim("log: " + child_screen.display_path(log), 4)
        if not quiet:
            screen.line(f"The Stata code of the {variable} card must change "
                        "before this check can pass. Keep the log for the "
                        "fix.", 4)
        return
    if kind == "r_code":
        screen.mark("fail", "Stata could not open the assembled dataset: "
                            f"error r({result['code']}).", whole=True)
        screen.line("The next run prepares the data again.", 4)
        if log:
            screen.dim("log: " + child_screen.display_path(log), 4)
        return
    if kind == "guard":
        screen.mark("fail", "The safety check refused the Stata code before "
                            "Stata started.", whole=True)
        screen.line(f"{result.get('reasons')}. Stata did not run.", 4)
        return
    if kind == "timed_out":
        screen.mark("fail", f"Stata ran for {stata_run.TIME_LIMIT_MINUTES} "
                            "minutes, the time limit, and the run stopped "
                            "it.", whole=True)
        screen.line("The run did not read the log.", 4)
        if log:
            screen.dim("log: " + child_screen.display_path(log), 4)
        return
    if kind == "markers":
        missing = child_screen.and_words(result.get("missing") or [])
        screen.mark("fail", f"Stata ended, but its log has no result for "
                            f"{missing}.", whole=True)
        screen.line("The run did not read the log.", 4)
        if log:
            screen.dim("log: " + child_screen.display_path(log), 4)
        return
    if kind == "no_stata":
        screen.mark("fail", "Stata was not found on this machine.",
                    whole=True)
        screen.line("Set STATA_EXE with harmonization-readiness "
                    "--configure.", 4)
        return
    if kind == "no_cards":
        screen.mark("fail", f"{name} has no card yet, so the Stata check "
                            "has nothing to check.", whole=True)
        return
    if any(head in refusal for head in _CHANGED_CARD):
        screen.mark("fail", "A card changed after the Stata check started.",
                    whole=True)
        screen.line("The next run starts the check again.", 4)
        return
    held = child_screen.input_sentence(refusal)
    screen.mark("fail", f"The Stata check of {name} stopped.", whole=True)
    screen.line(held or (refusal[:1].upper() + refusal[1:]), 4)


def result_lines(result: dict[str, Any], screen: Any, *, section: str,
                 seconds: float | None) -> None:
    """The one result line of a Stata check that ran.

    "✓ Stata agrees on 9 of 9 migration cards · 45 statistics · 1:02",
    or the red line of the cards where Stata differs, with the first
    statistic of each (the mock, section 14.7).
    """
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    name = child_screen.section_words(section)
    verdicts = result.get("verdicts") or {}
    differ = [variable for variable, held in verdicts.items() if not held]
    statistics = result.get("statistics")
    parts = [_count(statistics, "statistic")] if statistics is not None \
        else []
    if seconds is not None:
        parts.append(progress.task_clock(seconds))
    if not differ:
        screen.mark("done", f"Stata agrees on {len(verdicts)} of "
                            f"{len(verdicts)} {name} cards", detail=parts)
        return
    shown = [f"{variable} ({(result.get('diffs') or {}).get(variable, [{}])[0].get('statistic', '?')})"
             for variable in differ[:5]]
    if len(differ) > 5:
        shown.append(f"and {len(differ) - 5} more")
    screen.mark("fail", f"Stata differs on {len(differ)} of {len(verdicts)} "
                        f"{name} cards: " + ", ".join(shown), whole=True)


def section_label(cards: list[dict], given: str) -> str | None:
    """The section label that the cards carry for ``given``, or None.

    The cards carry the section code ("SUR"). A person can also give the
    section name ("survey"), in any capitals. Both name the same
    section."""
    import child_screen  # noqa: PLC0415

    labels = sorted({str(card.get("section")) for card in cards
                     if card.get("section")})
    if given in labels:
        return given
    want = str(given or "").strip().casefold()
    for label in labels:
        if label.casefold() == want \
                or child_screen.section_words(label) == want:
            return label
    return None


def _known_section(given: str) -> bool:
    """True when ``given`` is a section code or a section name of GLD."""
    import progress  # noqa: PLC0415

    want = str(given or "").strip().casefold()
    return any(want in (code.casefold(), name.casefold())
               for code, name in progress.SECTION_NAMES.items())


def main() -> None:
    parser = argparse.ArgumentParser(
        description="The Stata check of one section's cards.")
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder")
    parser.add_argument("--section", required=True,
                        help="the section whose cards Stata checks")
    parser.add_argument("--yes", action="store_true",
                        help="the typed consent for a run with no "
                             "person")
    args = parser.parse_args()
    import child_screen  # noqa: PLC0415
    import progress  # noqa: PLC0415

    screen = child_screen.Screen()
    quiet = progress.quiet()
    name = child_screen.section_words(args.section)
    survey = args.survey_dir
    if not survey.is_dir():
        screen.mark("fail", f"The survey folder {survey} does not exist.",
                    whole=True)
        sys.exit(1)
    folder = cards_folder(survey)
    if not folder.is_dir():
        screen.mark("fail", "The folder of the cards is missing: "
                            f"{child_screen.display_path(_durable(folder))}.",
                    whole=True)
        screen.line("Code the variables first.", 4)
        sys.exit(1)
    try:
        cards = load_cards(folder)
    except ValueError as exc:
        screen.mark("fail", "The run cannot read a saved card.", whole=True)
        screen.dim(str(exc), 4)
        sys.exit(1)
    label = section_label(cards, args.section)
    if label is None:
        if _known_section(args.section):
            screen.mark("fail", f"{name} has no card yet, so the Stata check "
                                "has nothing to check.", whole=True)
        else:
            screen.mark("fail", f"No section has the name {args.section}.",
                        whole=True)
            labels = sorted({str(c.get("section")) for c in cards
                             if c.get("section")})
            if labels:
                screen.line("The cards name these sections: " + ", ".join(
                    f"{held} ({child_screen.section_words(held)})"
                    for held in labels) + ".", 4)
        sys.exit(1)
    # The section code and the section name both work (fix4).
    args.section = label
    candidates = [c for c in cards if str(c.get("section")) == label]

    def ask_yes(lines: list[str]) -> bool:
        if not quiet:
            screen.question(lines[0], lines[1:])
            screen.dim("You gave --yes, so Stata runs without a question.")
        return True

    heard: dict[str, Any] = {}

    def ask_person(lines: list[str]) -> bool:
        return _keyboard_confirm(lines, heard)

    confirm = ask_yes if args.yes else ask_person
    said = {"started": None}

    def task(live) -> list[str]:
        watch = said.get("watch")
        place, variable = watch.read() if watch is not None else (0, None)
        total = len(watch.order) if watch is not None else 0
        block = (f"block {place} of {total}, {variable}" if place
                 else "starting")
        return ["Stata", block,
                f"{live.clock()} of {stata_run.TIME_LIMIT_MINUTES}:00"]

    live = child_screen.Live(screen, task, survey=survey)

    def on_stata(event: str, watch: Any) -> None:
        if event == "start":
            said["watch"] = watch
            said["started"] = time.monotonic()
            if not quiet:
                screen.running(
                    f"Now running the Stata check for {name} "
                    f"({_count(len(candidates), 'card')}, "
                    f"{_count(statistics_count(candidates), 'statistic')}, "
                    "free)...")
            live.start()
        else:
            live.finish()

    result = run_fidelity(candidates, survey, section=args.section,
                          confirm=confirm, say=lambda _line: None,
                          on_stata=on_stata)
    live.finish()
    seconds = (time.monotonic() - said["started"]
               if said["started"] is not None else None)
    if result.get("status") == "refused":
        refusal_lines(result, screen, section=args.section, quiet=quiet)
        sys.exit(1)
    if result.get("status") == "declined":
        # An Enter (or the end of input) skips the question. The person
        # did not say no, so the line says so (the mock, screen 4.3).
        if child_screen.skipped(heard.get("answer")):
            screen.dim("You skipped it. Stata did not run.")
        else:
            screen.dim("You said no. Stata did not run.")
        sys.exit(1)
    result_lines(result, screen, section=args.section, seconds=seconds)
    if not quiet and result.get("report"):
        screen.dim("The report is here: " + child_screen.display_path(
            _durable(result["report"])))


if __name__ == "__main__":
    import child_screen  # noqa: E402

    child_screen.guarded(main)
