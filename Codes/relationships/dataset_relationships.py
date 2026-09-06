#!/usr/bin/env python3
"""How a survey's datasets relate: consider or dismiss, merge, append.

The stage after labels. Three questions, in order, each building on the
last:

  1. Which datasets belong in the GLD at all? A dataset is CONSIDERED
     when at least one variable has a GLD shape (see gld_signals; shape
     speaks every language). It is SUPERSEDED when another dataset holds
     the same people and the same variables and more. It is proposed
     DISMISSED only on positive evidence: no GLD-shaped variable and no
     link into the considered set.
  2. How do the considered datasets fit together? Datasets that share an
     identifier whose VALUES actually overlap form a merge set. Two sets
     (or files) with the same variables and disjoint people are an
     append.
  3. What links them, and what stands in the way: the key variables, a
     key named differently in one file, a key typed differently, and the
     rows that match nothing.

Everything here is a PROPOSAL, judged from the data alone, free and
local. Nothing is written into the survey; the do-file this stage emits
is a proposal with its save commented out, like the label do-files.

    python3 dataset_relationships.py <survey folder> --out <folder>
"""
from __future__ import annotations

import argparse
import json
import sys
import warnings
from pathlib import Path
from typing import Any

import pandas as pd

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(CODES / "varprofile"))
sys.path.insert(0, str(CODES / "readiness"))

import gld_signals  # noqa: E402

# A pair of datasets is TWINS when their variable sets overlap this much.
TWIN_VARIABLE_OVERLAP = 0.90
# Two id columns link when this share of the smaller side's values appears
# in the other. Person-to-person merges sit near 1.0; the bar is low
# because a partial link is still a link, and the orphans are reported.
LINK_VALUE_OVERLAP = 0.50
# Twins with id overlap above this hold the same people (supersede);
# below it they hold different people (append).
SAME_PEOPLE_OVERLAP = 0.50

DO_NAME = "DatasetAssembly_PROPOSED.do"


def read_frame(path: Path) -> pd.DataFrame:
    """One dataset, values only. The declared encoding first, then
    WINDOWS-1252, the same order the completeness check reads with."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        try:
            return pd.read_stata(path, convert_categoricals=False)
        except UnicodeDecodeError:
            import pyreadstat  # noqa: PLC0415

            frame, _ = pyreadstat.read_dta(str(path), encoding="WINDOWS-1252",
                                           apply_value_formats=False)
            return frame


# --- stage 1: consider, supersede, dismiss --------------------------------

def profile_datasets(stata_dir: Path) -> list[dict[str, Any]]:
    """One record per .dta: its signals, its id columns, its id values."""
    records: list[dict[str, Any]] = []
    for path in sorted(stata_dir.glob("*.dta")):
        try:
            frame = read_frame(path)
        except Exception as exc:  # noqa: BLE001 - one bad file is a row, not a stop
            records.append({"name": path.name, "error": f"{type(exc).__name__}: {exc}",
                            "rows": 0, "columns": [], "substantive": [],
                            "link_vars": {}, "dtypes": {}})
            continue
        signals = gld_signals.dataset_signals(frame)
        substantive = [s for s in signals
                       if s.gld_target != gld_signals.LINKING_TARGET]
        link_vars: dict[str, set] = {}
        for s in signals:
            if s.gld_target == gld_signals.LINKING_TARGET:
                link_vars[s.variable] = set(frame[s.variable].dropna().astype(str))
        records.append({
            "name": path.name,
            "rows": int(len(frame)),
            "columns": [str(c) for c in frame.columns],
            "substantive": substantive,
            "link_vars": link_vars,
            "dtypes": {str(c): str(frame[c].dtype) for c in frame.columns},
            "missing_cells": int(frame.isna().sum().sum()),
        })
    return records


def _variable_overlap(a: list[str], b: list[str]) -> float:
    one, two = {v.lower() for v in a}, {v.lower() for v in b}
    if not one or not two:
        return 0.0
    return len(one & two) / len(one | two)


def _containment(a: list[str], b: list[str]) -> float:
    """How much the smaller variable set sits inside the larger.

    The twin measure. A file that is another file minus one variable is
    exactly the delivered-twice case, and jaccard under-counts it: four
    shared of five total reads 0.80 and misses the 0.90 bar, while every
    variable of the smaller file being in the larger is the whole story.
    """
    one, two = {v.lower() for v in a}, {v.lower() for v in b}
    if not one or not two:
        return 0.0
    return len(one & two) / min(len(one), len(two))


def _id_overlap(a: dict[str, set], b: dict[str, set]) -> float | None:
    """The best value overlap across id columns the two datasets share.

    None when they share no comparable id column at all. That case is
    NOT zero: zero means a shared column PROVED the people differ, None
    means nothing here can prove anything, and a caller that treats the
    two alike supersedes one half of a year with the other, which is how
    the first version of this file behaved.
    """
    best = None
    for name, values in a.items():
        for other, theirs in b.items():
            if name.lower() != other.lower() or not values or not theirs:
                continue
            overlap = len(values & theirs) / min(len(values), len(theirs))
            best = overlap if best is None else max(best, overlap)
    return best


def decide_verdicts(records: list[dict[str, Any]]) -> None:
    """Stage 1, written onto the records: verdict and why.

    The order of the rules is the order of caution. Substantive shape
    keeps a dataset outright. Twins holding the same people yield to the
    richer twin. A dataset with no shape of its own but a real link into
    a considered dataset is kept as auxiliary, because a file that merges
    cleanly into the survey belongs to it (a family-size file with one id
    and one count is exactly this). Only what is left is proposed for
    dismissal, and the reason is stated.
    """
    for rec in records:
        if rec.get("error"):
            rec["verdict"], rec["why"] = "UNREADABLE", rec["error"]
        elif rec["substantive"]:
            rec["verdict"] = "CONSIDER"
            first = rec["substantive"][0]
            rec["why"] = (f"{len(rec['substantive'])} GLD-shaped variable(s); "
                          f"first: {first.variable}, {first.why}")
        else:
            rec["verdict"], rec["why"] = "DISMISS", ""

    considered = [r for r in records if r["verdict"] == "CONSIDER"]

    # twins with the same people: the richer one stays
    for rec in considered:
        if rec["verdict"] != "CONSIDER":
            continue
        for other in considered:
            if other is rec or other["verdict"] != "CONSIDER":
                continue
            if _containment(rec["columns"], other["columns"]) < TWIN_VARIABLE_OVERLAP:
                continue
            ids = _id_overlap(rec["link_vars"], other["link_vars"])
            if ids is not None:
                same_people = ids >= SAME_PEOPLE_OVERLAP
            else:
                # No shared id column, so nothing PROVES anything. Twins
                # delivered twice share their row count; two halves of a
                # year rarely do to within 2%.
                same_people = (abs(rec["rows"] - other["rows"])
                               <= 0.02 * max(rec["rows"], other["rows"]))
            if not same_people:
                continue
            better = sorted(
                [rec, other],
                key=lambda r: (-len(r["columns"]), -r["rows"],
                               r.get("missing_cells", 0), r["name"]))[0]
            worse = other if better is rec else rec
            worse["verdict"] = "SUPERSEDED"
            worse["superseded_by"] = better["name"]
            worse["why"] = (
                f"{better['name']} holds the same people "
                f"({_containment(rec['columns'], other['columns']):.0%} "
                f"of the smaller file's variables are in it) with "
                f"{len(better['columns'])} variables to {len(worse['columns'])} "
                f"and {better['rows']:,} rows to {worse['rows']:,}. "
                "Keep the fuller one.")

    # no shape of its own, but a real link into the considered set
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    for rec in records:
        if rec["verdict"] != "DISMISS":
            continue
        for other in considered:
            overlap = _id_overlap(rec["link_vars"], other["link_vars"])
            if overlap is not None and overlap >= LINK_VALUE_OVERLAP:
                rec["verdict"] = "CONSIDER"
                rec["linked"] = True
                rec["why"] = (f"no GLD-shaped variable of its own, but its id "
                              f"matches {overlap:.0%} of {other['name']}: an "
                              "auxiliary file of the same survey")
                break
        else:
            names = ", ".join(list(rec["link_vars"]) or ["none"])
            rec["why"] = ("no variable has a GLD shape (no weight, age, "
                          "sex-like code or stratum) and no id links "
                          f"it to a considered dataset (id-shaped: {names}). "
                          "A lookup table or an extract, not a source.")


# --- stage 2: merge sets and appends --------------------------------------

def build_relationships(records: list[dict[str, Any]]) -> dict[str, Any]:
    """Merge sets from measured id links, then appends between them."""
    considered = [r for r in records if r["verdict"] == "CONSIDER"]
    links: list[dict[str, Any]] = []
    for i, rec in enumerate(considered):
        for other in considered[i + 1:]:
            best, on, rename = 0.0, None, None
            for name, mine in rec["link_vars"].items():
                for other_name, theirs in other["link_vars"].items():
                    if not mine or not theirs:
                        continue
                    core = name.lower().rstrip("0123456789_")
                    other_core = other_name.lower().rstrip("0123456789_")
                    exact = name.lower() == other_name.lower()
                    if not exact and core != other_core:
                        continue
                    overlap = len(mine & theirs) / min(len(mine), len(theirs))
                    # An exact name wins over a near-name at equal overlap.
                    if overlap > best or (overlap == best and exact and rename):
                        best = overlap
                        if exact:
                            on, rename = name, None
                        elif other_name.lower() == core:
                            # rec spells it with the suffix: pid2 loses its
                            # digit, never the other way around
                            on = other_name
                            rename = {"in": rec["name"], "from": name,
                                      "to": other_name}
                        else:
                            on = name
                            rename = {"in": other["name"], "from": other_name,
                                      "to": name}
            if on and best >= LINK_VALUE_OVERLAP:
                link = {"a": rec["name"], "b": other["name"],
                        "on": on, "overlap": round(best, 4)}
                if rename:
                    # The link is real, the values prove it, and one file
                    # simply spells the key differently. Recorded on the
                    # link so stage 3 turns it into the rename to make.
                    link["rename"] = rename
                links.append(link)

    # connected components over the measured links
    sets: list[set[str]] = []
    for link in links:
        home = [s for s in sets if link["a"] in s or link["b"] in s]
        if not home:
            sets.append({link["a"], link["b"]})
        else:
            merged = set().union(*home, {link["a"], link["b"]})
            sets = [s for s in sets if s not in home] + [merged]
    for rec in considered:
        if not any(rec["name"] in s for s in sets):
            sets.append({rec["name"]})
    # Letters go to the sets that actually merge, in order, so the first
    # thing a person sees is SET A and not SET F. A dataset standing alone
    # keeps its own name; it does not need a letter to be talked about.
    sets.sort(key=lambda s: (len(s) < 2, sorted(s)[0]))

    named = []
    letter = ord("A")
    for group in sets:
        label = chr(letter) if len(group) > 1 else sorted(group)[0]
        if len(group) > 1:
            letter += 1
        named.append({"set": label, "members": sorted(group),
                      "links": [l for l in links
                                if l["a"] in group or l["b"] in group]})

    # appends: two sets (compared by their fullest member) with the same
    # variables and different people
    appends: list[dict[str, Any]] = []
    by_name = {r["name"]: r for r in considered}
    for i, one in enumerate(named):
        for two in named[i + 1:]:
            big1 = max((by_name[m] for m in one["members"]),
                       key=lambda r: len(r["columns"]))
            big2 = max((by_name[m] for m in two["members"]),
                       key=lambda r: len(r["columns"]))
            shared = _variable_overlap(big1["columns"], big2["columns"])
            if shared < TWIN_VARIABLE_OVERLAP:
                continue
            ids = _id_overlap(big1["link_vars"], big2["link_vars"])
            entry = {
                "sets": [one["set"], two["set"]],
                "shared_variables": round(shared, 4),
                "rows": big1["rows"] + big2["rows"],
            }
            if ids is None:
                # Same variables and different row counts LOOKS like two
                # halves of a year, but without a shared id nothing here
                # proves the people differ; one file could contain the
                # other. Said on the proposal, decided by a person.
                entry["caveat"] = ("no shared id proves these hold different "
                                   "people; one could contain the other. "
                                   "A person confirms before appending.")
            elif ids >= SAME_PEOPLE_OVERLAP:
                continue  # the same people twice is a supersede question
            appends.append(entry)
    return {"merge_sets": named, "appends": appends, "links": links}


# --- stage 3: keys and what stands in the way -----------------------------

def find_issues(records: list[dict[str, Any]],
                relationships: dict[str, Any]) -> list[str]:
    """What a person or the do-file has to settle before the assembly."""
    issues: list[str] = []
    by_name = {r["name"]: r for r in records}

    for link in relationships["links"]:
        if link["overlap"] < 1.0:
            a, b = by_name[link["a"]], by_name[link["b"]]
            smaller = min(len(a["link_vars"].get(link["on"], ())),
                          len(b["link_vars"].get(link["on"], ()))) or 1
            orphans = round((1 - link["overlap"]) * smaller)
            issues.append(
                f"{link['a']} and {link['b']} match on {link['on']} for "
                f"{link['overlap']:.1%} of ids; about {orphans} id(s) on the "
                "smaller side match nothing. Merge and list the orphans.")
        a, b = by_name[link["a"]], by_name[link["b"]]
        ta = a["dtypes"].get(link["on"], "")
        tb = b["dtypes"].get(link["on"], "")
        text_a, text_b = ta.startswith(("object", "str")), tb.startswith(("object", "str"))
        if text_a != text_b:
            issues.append(
                f"{link['on']} is text in one of {link['a']} / {link['b']} and "
                "numeric in the other. Convert before merging; text is the "
                "safe direction (leading zeros survive).")

    # a key spelled differently in one file, proven by the values
    for link in relationships["links"]:
        rename = link.get("rename")
        if rename:
            issues.append(
                f"{rename['in']} names its id {rename['from']} where "
                f"{link['a'] if rename['in'] != link['a'] else link['b']} "
                f"says {rename['to']}, and {link['overlap']:.0%} of the "
                f"values match. Rename {rename['from']} to {rename['to']} "
                "before the merge.")
    return issues


# --- the whole analysis ---------------------------------------------------

def analyze(stata_dir: Path) -> dict[str, Any]:
    records = profile_datasets(Path(stata_dir))
    decide_verdicts(records)
    relationships = build_relationships(records)
    issues = find_issues(records, relationships)
    return {
        "datasets": [{
            "name": r["name"], "rows": r["rows"],
            "variables": len(r["columns"]),
            "gld_shaped": len(r["substantive"]),
            "signals": [{"variable": s.variable, "gld_target": s.gld_target,
                         "why": s.why} for s in r["substantive"]],
            "verdict": r["verdict"],
            "why": r["why"],
            **({"superseded_by": r["superseded_by"]}
               if r.get("superseded_by") else {}),
            **({"linked": True} if r.get("linked") else {}),
        } for r in records],
        "merge_sets": relationships["merge_sets"],
        "appends": relationships["appends"],
        "links": relationships["links"],
        "issues": issues,
    }


# --- the do-file proposal -------------------------------------------------

def write_assembly_do(result: dict[str, Any], out_dir: Path,
                      stata_dir: Path) -> Path | None:
    """DatasetAssembly_PROPOSED.do: the merges and appends, as Stata code.

    A PROPOSAL, like the label do-files: the save at the end is commented
    out, nothing runs it, and every decision above it is stated as a
    comment a person can disagree with. Written only when there is an
    assembly to propose, because an empty proposal is noise with a
    filename.
    """
    sets = [g for g in result["merge_sets"] if len(g["members"]) > 1]
    if not sets and not result["appends"]:
        return None
    considered = {d["name"] for d in result["datasets"]
                  if d["verdict"] == "CONSIDER"}
    lines = [
        "* DatasetAssembly_PROPOSED.do",
        "* Written by the dataset-relationships check. A PROPOSAL: read it,",
        "* disagree with it, run it only when you agree. The save at the end",
        "* is commented out on purpose. Nothing has been written anywhere.",
        "*",
        "* Verdicts this assembly rests on:",
    ]
    for d in result["datasets"]:
        if d["verdict"] != "CONSIDER":
            lines.append(f"*   {d['name']}: {d['verdict']}. {d['why']}")
    lines += ["", "version 16.0", "clear all",
              f'cd "{Path(stata_dir).resolve()}"', ""]

    produced: dict[str, str] = {}
    for group in sets:
        members = list(group["members"])
        lines.append(f"* ---- merge set {group['set']} "
                     f"({len(members)} datasets) ----")
        # A member that spells the key differently gets a renamed copy in a
        # tempfile FIRST, so the merge chain below stays one straight run.
        source: dict[str, str] = {m: f'"{m}"' for m in members}
        fixed = 0
        for link in group["links"]:
            rename = link.get("rename")
            if not rename or rename["in"] not in source:
                continue
            fixed += 1
            handle = f"fixed_{group['set']}_{fixed}"
            lines += [f"* {rename['in']} spells the key {rename['from']}:",
                      f'use "{rename["in"]}", clear',
                      f"rename {rename['from']} {rename['to']}",
                      f"tempfile {handle}",
                      f'save "`{handle}\'"']
            source[rename["in"]] = f'"`{handle}\'"'
        first, *rest = members
        lines.append(f"use {source[first]}, clear")
        for member in rest:
            link = next((l for l in group["links"]
                         if member in (l["a"], l["b"])), None)
            key = (link.get("rename") or {}).get("to") or \
                (link["on"] if link else "/* no measured key */")
            lines.append(f"merge 1:1 {key} using {source[member]}, nogenerate")
        produced[group["set"]] = f"assembled_{group['set']}"
        lines.append(f'tempfile {produced[group["set"]]}')
        lines.append(f'save "`{produced[group["set"]]}\'"')
        lines.append("")

    for append in result["appends"]:
        one, two = append["sets"]
        for name in (one, two):
            if name not in produced:
                group = next(g for g in result["merge_sets"] if g["set"] == name)
                produced[name] = group["members"][0]
        lines.append(f"* ---- append set {one} + set {two} ----")
        first, second = produced[one], produced[two]

        def ref(name: str) -> str:
            return f'"`{name}\'"' if name.startswith("assembled_") else f'"{name}"'

        lines.append(f"use {ref(first)}, clear")
        lines.append(f"append using {ref(second)}")
        lines.append("")

    if result["issues"]:
        lines.append("* ---- settle these BEFORE running ----")
        lines += [f"*   {issue}" for issue in result["issues"]]
        lines.append("")
    lines += ["* When you agree with all of the above:",
              '* save "assembled_survey.dta", replace', ""]
    path = Path(out_dir) / DO_NAME
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


# --- the reports ----------------------------------------------------------

def _ui():
    try:
        import ui  # noqa: PLC0415

        return ui
    except Exception:
        return None


VERDICT_STYLES = {"CONSIDER": "green", "SUPERSEDED": "dim",
                  "DISMISS": "yellow", "UNREADABLE": "bold red"}


def terminal_report(result: dict[str, Any]) -> None:
    """The three stages on one screen, notes numbered once across it."""
    ui = _ui()

    def say(text: str, style: str = "") -> None:
        if ui:
            ui.styled(text, style)
        else:
            print(text)

    datasets = result["datasets"]
    considered = sum(1 for d in datasets if d["verdict"] == "CONSIDER")
    notes: list[str] = []

    say("Stage 1 of 3: which datasets belong in the GLD", "bold")
    say(f"{len(datasets)} datasets: {considered} considered, "
        f"{sum(1 for d in datasets if d['verdict'] == 'SUPERSEDED')} superseded, "
        f"{sum(1 for d in datasets if d['verdict'] == 'DISMISS')} proposed for dismissal")
    cells = []
    for d in datasets:
        mark = ""
        if d["why"]:
            notes.append(f"{d['name']}: {d['why']}")
            mark = f"[{len(notes)}]"
        shaped = f"{d['gld_shaped']} of {d['variables']}"
        cells.append([(d["name"], "bold"), f"{d['rows']:,}", shaped,
                      (d["verdict"], VERDICT_STYLES.get(d["verdict"], "")), mark])
    if ui:
        ui.flat_table(["dataset", "rows", "gld-shaped", "verdict", "note"],
                      cells, justify={"rows": "right", "gld-shaped": "right",
                                      "note": "right"})
    else:
        for row in cells:
            print("  " + "  ".join(str(c[0] if isinstance(c, tuple) else c)
                                   for c in row))

    say("", "")
    say("Stage 2 of 3: how the considered datasets fit together", "bold")
    multi = [g for g in result["merge_sets"] if len(g["members"]) > 1]
    single = [g for g in result["merge_sets"] if len(g["members"]) == 1]
    if not multi and not result["appends"]:
        say("  nothing to relate: each considered dataset stands alone.")
    for group in multi:
        say(f"  MERGE SET {group['set']}", "cyan")
        for member in group["members"]:
            data = next(d for d in datasets if d["name"] == member)
            say(f"    {member}  ({data['rows']:,} rows)")
    for append in result["appends"]:
        say(f"  then APPEND {append['sets'][0]} + {append['sets'][1]}"
            f"  ==>  {append['rows']:,} rows", "cyan")
        if append.get("caveat"):
            notes.append(f"append {append['sets'][0]} + {append['sets'][1]}: "
                         + append["caveat"])
            say(f"    [{len(notes)}] {append['caveat']}", "yellow")
    if single and (multi or result["appends"]):
        names = ", ".join(g["members"][0] for g in single)
        say(f"  standing alone: {names}", "dim")

    say("", "")
    say("Stage 3 of 3: what links them", "bold")
    if not result["links"]:
        say("  no measured links.")
    for link in result["links"]:
        say(f"  {link['a']} + {link['b']}  on {link['on']}  "
            f"({link['overlap']:.1%} of ids match)")
    for issue in result["issues"]:
        notes.append(issue)
        say(f"  [{len(notes)}] {issue}", "yellow")
    if notes and ui:
        ui.footnotes(f"Notes ({len(notes)})", notes)


def write_reports(result: dict[str, Any], out_dir: Path) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dataset_relationships.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8")
    lines = ["# Dataset relationships", "",
             "| dataset | rows | gld-shaped | verdict | why |", "|---|---:|---:|---|---|"]
    for d in result["datasets"]:
        lines.append(f"| {d['name']} | {d['rows']:,} | {d['gld_shaped']} of "
                     f"{d['variables']} | {d['verdict']} | {d['why']} |")
    lines += ["", "## Merge sets", ""]
    for group in result["merge_sets"]:
        lines.append(f"* set {group['set']}: " + ", ".join(group["members"]))
    lines += ["", "## Appends", ""]
    for append in result["appends"]:
        lines.append(f"* set {append['sets'][0]} + set {append['sets'][1]}")
    lines += ["", "## Issues", ""]
    lines += [f"* {issue}" for issue in result["issues"]] or ["* none"]
    (out_dir / "dataset_relationships.md").write_text(
        "\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    candidates = sorted(Path(args.survey_dir).rglob("Data/Stata"))
    stata_dir = next((c for c in candidates
                      if c.is_dir() and any(c.glob("*.dta"))), None)
    if stata_dir is None:
        print("no .dta files under Data/Stata; nothing to relate.")
        return 0
    result = analyze(stata_dir)
    write_reports(result, args.out)
    try:
        import runlog  # noqa: PLC0415

        counts = {d["verdict"]: 0 for d in result["datasets"]}
        for d in result["datasets"]:
            counts[d["verdict"]] += 1
        runlog.RunLog(args.out, "data",
                      Path(args.survey_dir).name).record(
            "run", check="Dataset relationships",
            files=len(result["datasets"]),
            considered=counts.get("CONSIDER"),
            superseded=counts.get("SUPERSEDED"),
            dismissed=counts.get("DISMISS"),
            unreadable=counts.get("UNREADABLE"),
            issues=len(result["issues"]) or None)
    except Exception:  # noqa: BLE001 - a log must never stop the check
        pass
    do_path = write_assembly_do(result, args.out, stata_dir)
    terminal_report(result)
    print(f"\nSee {args.out / 'dataset_relationships.md'}")
    if do_path:
        print(f"Proposed assembly: {do_path} (a proposal; its save is "
              "commented out)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
