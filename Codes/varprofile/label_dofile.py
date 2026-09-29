"""The accepted variable labels, written as a Stata do-file.

harmonization-prep proposes VARIABLE labels from the survey's own
documents, and the label check recovers some labels exactly from source
files. apply_label_proposals, the agent's tool, offers them as one
numbered list. After one typed yes it writes the chosen labels into one
do-file in harmonization-prep's own folder, in the survey's durable Work
folder:

    Work/harmonization-prep/labels/variable_labels.do

The file has a comment for each dataset, then one ``label variable``
line for each accepted label. Nothing here opens a dataset, and the
do-file saves no dataset. A person opens the dataset in Stata and runs
its lines. This keeps the owner's rule: Stata changes the data, and
Python saves no dataset.

A model proposal is offered only for a variable that the label check
found with no label. The label check read the dataset, and its report
(variable_completeness.json) sits beside the proposal report. So a
stale proposal, or a proposal for a variable the dataset does not hold,
is never offered. An exact recovery comes from that same report, and
the label check makes one only for a variable with no label.

Category labels are never written. The model proposes none, and a
category with no label is counted and reported for a person.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

# At import time: the prep runner removes this folder from sys.path after
# its imports, so a name imported when a function first runs is not found.
import completeness  # noqa: E402 - the one Stata quoting rule
from propose_from_documents import _comment_safe  # noqa: E402

DOFILE_FOLDERS = ("harmonization-prep", "labels")
DOFILE_NAME = "variable_labels.do"

RECOVERED = "recovered (exact)"
SURE = "proposed (sure)"
UNSURE = "proposed (unsure)"
SHORT = {RECOVERED: "exact", SURE: "sure", UNSURE: "unsure"}

# A Stata name holds letters, digits and underscores, starts with a
# letter or an underscore, and has at most 32 characters. The name comes
# from a report file, so it is checked before it reaches Stata code.
STATA_NAME_MAX = 32


def dofile_path(work_folder: Path | str) -> Path:
    """The do-file inside the survey's durable Work folder."""
    return Path(work_folder).joinpath(*DOFILE_FOLDERS, DOFILE_NAME)


def _dataset_name(value: Any) -> str:
    """Join on the basename, accepting reports written on either platform."""
    return str(value or "").replace("\\", "/").rsplit("/", 1)[-1]


def _read_reports(paths: Iterable[Path | str]) -> list[dict]:
    reports = []
    for path in paths:
        try:
            report = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(report, dict) and _dataset_name(report.get("dataset")):
            reports.append(report)
    return reports


def _exact_source(entry: dict) -> str:
    """The source evidence of an exact variable label, or ""."""
    source = entry.get("variable_label_source")
    if source is None or source == "":
        source = entry.get("resolved_from")
    if (not isinstance(source, str) or not source.strip()
            or source.strip().casefold() == "unknown source"):
        return ""
    return source


def load_proposals(paths: Iterable[Path | str], *,
                   exact_paths: Iterable[Path | str] = ()) -> dict:
    """The variable labels of the reports, exact recoveries first.

    ``paths`` are model reports (document_label_proposals.json) and
    ``exact_paths`` are label check reports (variable_completeness.json).
    Returns variables[(dataset, variable)] = (label, mark), the datasets
    held back because two reports share a file name in different folders,
    and datasets[name] = the dataset path the reports give. An exact
    recovery needs source evidence. A model label never replaces an exact
    one. A category label is never read.
    """
    exact_reports = _read_reports(exact_paths)
    model_reports = _read_reports(paths)
    names_seen: dict[str, set[str]] = {}
    for report in (*exact_reports, *model_reports):
        full = str(report["dataset"]).replace("\\", "/")
        names_seen.setdefault(_dataset_name(full), set()).add(full)
    collided = {name for name, full in names_seen.items() if len(full) > 1}
    variables: dict[tuple[str, str], tuple[str, str]] = {}

    for report in exact_reports:
        dataset = _dataset_name(report["dataset"])
        if dataset in collided or not isinstance(report.get("variables"), list):
            continue
        for entry in report["variables"]:
            if not isinstance(entry, dict) or entry.get("resolution_kind") != "exact":
                continue
            name, label = entry.get("variable"), entry.get("proposed_variable_label")
            if (not isinstance(name, str) or not name or not _exact_source(entry)
                    or not isinstance(label, str) or not label.strip()):
                continue
            key = (dataset, name)
            if key in variables and variables[key][0] != label:
                raise ValueError(f"conflicting exact label recoveries for {key}")
            variables[key] = (label, RECOVERED)

    for report in model_reports:
        dataset = _dataset_name(report["dataset"])
        if dataset in collided:
            continue
        for bucket, mark in (("proposals_sure", SURE), ("proposals_unsure", UNSURE)):
            entries = report.get(bucket)
            if not isinstance(entries, list):
                continue
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("variable") or "")
                label = entry.get("proposed_variable_label")
                if name and label:
                    variables.setdefault((dataset, name), (str(label), mark))
    datasets = {name: sorted(full)[0] for name, full in names_seen.items()
                if name not in collided}
    return {"variables": variables, "collided_datasets": sorted(collided),
            "datasets": datasets}


def _unlabelled(exact_paths: Iterable[Path | str]) -> set[tuple[str, str]]:
    """(dataset, variable) for every variable the label check found with
    no variable label."""
    found = set()
    for report in _read_reports(exact_paths):
        for entry in report.get("variables") or []:
            if isinstance(entry, dict) and entry.get("needs_variable_label"):
                found.add((_dataset_name(report["dataset"]),
                           str(entry.get("variable") or "")))
    return found


def offer(model_paths: Iterable[Path | str],
          exact_paths: Iterable[Path | str]) -> tuple[list[dict], list[str]]:
    """The labels a person can accept, in a fixed order, and what was held back.

    Each item is {"key", "label", "mark", "dataset_path", "text"}. The
    order is by dataset and variable, so one set of reports gives the
    same numbers on every call. The second list says, in sentences, what
    is not offered and why.
    """
    exact_paths = list(exact_paths)
    proposals = load_proposals(model_paths, exact_paths=exact_paths)
    unlabelled = _unlabelled(exact_paths)
    held: list[str] = []
    for name in proposals["collided_datasets"]:
        held.append(f"{name}: two datasets in different folders share this "
                    "file name, so the labels of both are held back.")
    items: list[dict] = []
    not_found = 0
    for key in sorted(proposals["variables"]):
        label, mark = proposals["variables"][key]
        if mark != RECOVERED and key not in unlabelled:
            not_found += 1
            continue
        items.append({"key": key, "label": label, "mark": mark,
                      "dataset_path": proposals["datasets"].get(key[0], key[0]),
                      "text": f'{key[0]} {key[1]}: "{label}" ({SHORT[mark]})'})
    if not_found:
        held.append(f"{not_found} model proposal(s) are held back: no label "
                    "check report names the variable as having no label.")
    return items, held


def _stata_name(name: str) -> bool:
    return (0 < len(name) <= STATA_NAME_MAX and name.isidentifier()
            and name.isprintable())


def write(path: Path | str, items: list[dict]) -> dict:
    """Write the chosen labels into the do-file. Replace an earlier file.

    Returns {"path", "labels", "datasets", "held_back", "replaced"}.
    A label that cannot be written as Stata text, or a variable name that
    is not a Stata name, is held back and named. The file is written
    through a temporary name and moved into place, so an interrupted
    write never leaves half a file.
    """
    target = Path(path)
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        "* Variable labels accepted in the harmonization-prep agent.",
        f"* Written by apply_label_proposals on {stamp}. Nothing has run it.",
        "*",
        "* Each block names one dataset. Open that dataset with use, then",
        "* run the lines of its block. Each variable had no label when the",
        "* label check read the dataset. The comment after a line says where",
        "* the label came from: reviewed after a person's label decision,",
        "* recovered (exact) from a source file, or proposed (sure or unsure)",
        "* by a model from the survey documents.",
        "* This file saves no dataset.",
    ]
    held: list[str] = []
    written = 0
    datasets = 0
    by_dataset: dict[str, list[dict]] = {}
    for item in items:
        by_dataset.setdefault(item["key"][0], []).append(item)
    for dataset in sorted(by_dataset):
        block: list[str] = []
        for item in sorted(by_dataset[dataset], key=lambda i: i["key"]):
            name = str(item["key"][1])
            if not _stata_name(name):
                held.append(f"{dataset} {name!r}: not a Stata variable name")
                continue
            literal, notes = completeness._stata_literal(
                item["label"], completeness.STATA_VAR_LABEL_MAX)
            if literal == '""':
                held.append(f"{dataset} {name}: the label holds no character "
                            "Stata can write")
                continue
            block += [f"* ({note})" for note in notes]
            block.append(f"label variable {name} {literal}  "
                         f"// {item['mark']}")
            written += 1
        if block:
            datasets += 1
            where = _comment_safe(by_dataset[dataset][0]["dataset_path"], 200)
            lines += ["", f"* {where}", *block]
    replaced = target.exists()
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".part")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(temporary, target)
    return {"path": target, "labels": written, "datasets": datasets,
            "held_back": held, "replaced": replaced}


def proposed_labels(folder: Path | str) -> dict[str, dict[str, str]]:
    """{dataset file name: {variable: label}} of every label ``offer`` makes
    from the reports in ``folder``, the prep folder.

    The dataset classification and the key agent read these when the
    variable and categories profile and the labels ran. Each one is a
    label the file does not carry: a model proposal for a variable the
    label check found with no label, or an exact recovery from a source
    file. The callers show each one marked
    category_labels.PROPOSED_MARK. Nothing is written.
    """
    folder = Path(folder)
    if not folder.is_dir():
        return {}
    items, _ = offer(sorted(folder.rglob("document_label_proposals.json")),
                     sorted(folder.rglob("variable_completeness.json")))
    found: dict[str, dict[str, str]] = {}
    for item in items:
        dataset, variable = item["key"]
        found.setdefault(str(dataset), {})[str(variable)] = str(item["label"])
    return found
