"""The reuse plan of harmonize-compare: one class for each GLD variable,
and the files plan.json, comparison.json and report.md.

Added (2026-10-07, harmonize-compare, part A). Owner, 2026-10-06: "if
nothing suspicious with the summary statistics form variable profile, it
looks stable, nothing sharp, then nothing is flagged. if there are different
variable names, but we can track what it was before in 2023, then we just
suggest a new name... Then if there is a totally new variable and totally
new logic, then we need to specify that."

The classes, in this order of precedence:

| Class | Rule |
|---|---|
| redo | A raw input of the block is dropped (DR) or its name now holds a new question (NS). Or the reference has no block (X1). |
| review | A value, condition or helper input has a flag (C1 to C4) or a changed label (C5). Or a literal-code test fails (L1, L2). Or the block has a name that the reader cannot place, or a macro (X2). Or the reference leaves the variable missing (X3). Or the block reads a converter name such as _v9 (X4). Or a helper comes from a redo block (H1). Or a partner variable is redo or review (P1). |
| reuse_renamed | An input was renamed (SR). The plan holds the mapping. |
| reuse | Else. |

Only the raw inputs that the reference logic uses drive the classes. The
comparison still covers every raw variable, for the report. A flag on a
context input (a sort or group key) does not count. A GLD input never
changes the class: the plan lists it in depends_on.

The 13 variables that code builds in every run get the class
built_by_code. The reuse question does not apply to them.

CHANGED (2026-10-07, harmonize-compare, part B): the card source of each
variable. A variable gets ``code`` (a reused card that the run builds) only
when all of these hold, and else ``agent`` with one sentence in ``why``:

* its class is reuse or reuse_renamed;
* it is not a variable that needs questionnaire evidence from its agent
  (schema_catalog.STRUCTURED_ROUTE_VARIABLES). The skeptic's point 6 asks the
  owner for this exception, and the owner has not given it;
* its block is in a closed form (compare_translate.translate): a constant,
  a copy, or a recode or a chain of one raw input, with a scope that reads
  only GLD variables. A variable that the reference leaves missing is never
  in a closed form;
* the fidelity gate (compare_gate) finds 99.9% or more of the reference rows
  equal when the draft runs on the reference data.

The draft of a code card holds the closed-language parts, the reference
lines and the gate record. It holds codes and fixed values of the block, and
no data row.

CHANGED (2026-10-26, compare readable page): a change code (C1 to C5) of
a helper input gives no review. A helper input is a column that the block
reads only in a universe (such as an age limit) or as a key
(compare_logic.Input.main). Its change shows once, in shared_changes. When
the reader cannot tell, the input is a main source and the rule of the
table holds. The literal-code tests L1 and L2 run as before, also on a
helper input, because they test the logic of the block.
Owner, 2026-10-26: "age is just not the important variable here ... We
should just show that for age, not for every GLD variable".

CHANGED (2026-10-27, from the comparison to the run): a new_opportunity or
better_source finding of the assessment that names a GLD variable sends the
variable to Fill with the new column among its assessed sources
(apply_assessment, new_columns). The entry holds new_source true and never
gets a code card. The same rule holds for the routes unavailable and
unresolved, which went to Find and Fill. Owner, 2026-10-26: "running
harmonized compare should give me like options to progress to create a
harmonization code for the target survey".
"""
from __future__ import annotations

import hashlib
import copy
import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping

import compare_gate as gate
import compare_inventory as inventory
import compare_logic
import compare_translate as translate
import compare_typology as typology
import schema_catalog

PLAN_SCHEMA = "gld-reuse-plan/1"
COMPARISON_SCHEMA = "gld-reuse-comparison/1"
REUSE_DIRNAME = "reuse"
CLASSES = ("reuse", "reuse_renamed", "review", "redo", "built_by_code")
BUILT_BY_CODE = (tuple(schema_catalog.CODE_BUILT)
                 + tuple(schema_catalog.CODE_COUNTED)
                 + tuple(schema_catalog.CODE_DERIVED)
                 + tuple(schema_catalog.CODE_INPUTS))
# The partners that share a class (the skeptic's point 11): the pairs that
# the checker checks together, and the version constant icls_v of lstatus.
# The other two version constants are built by code.
PARTNERS = tuple(schema_catalog.PAIRS.items()) + tuple(
    (version, partner) for version, partner in
    schema_catalog.VERSION_PARTNERS.items() if version not in BUILT_BY_CODE)
LIMITS_TEXT = (
    "Reuse copies the reference choices, faults included.",
    "A swap of two codes that keeps the labels passes every test. A sex "
    "variable at 52% and 48% gives a TVD of 0.04 when its codes swap.",
)
REPO = Path(__file__).resolve().parents[2]


def agent_variables() -> list[tuple[str, str]]:
    """The variables of the reuse plan with the code of their agent.

    CHANGED (2026-11-12, section 10): the plan holds no second-job variable,
    so the pages and the files of harmonize-compare stay as they are. The
    run gives a variable with no plan entry to its agent (find and fill), so
    the agent Secondary activity always runs its own find and fill."""
    return [(variable, agent.code) for agent in schema_catalog.AGENTS
            for variable in agent.variables
            if variable not in schema_catalog.SECOND_JOB]


def gld_names() -> set[str]:
    names = {variable for variable, _ in agent_variables()}
    for parent, children in schema_catalog.AUTOMATIC_AFTER.items():
        if parent in names:
            names.update(children)
    return names


def code_revision() -> str:
    try:
        done = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"],
                              capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout.strip() if done.returncode == 0 else ""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def reuse_folder(survey: inventory.Survey) -> Path:
    """<Work>/harmonization/reuse of the new year (question_index.
    harmonization_folder). Nothing is created here."""
    import plan_choices  # noqa: PLC0415

    selected = getattr(survey, "selected_gld", None)
    if selected is None and getattr(survey, "selected_master", None) is not None:
        selected = inventory.newest_gld(survey)
    if selected is not None:
        return Path(selected) / "Work" / "harmonization" / REUSE_DIRNAME
    return Path(plan_choices.plan_file(survey.container)).parent / REUSE_DIRNAME


# ---------------------------------------------------------------------------
# the run of the comparison
# ---------------------------------------------------------------------------


@dataclass
class Result:
    reference: inventory.Survey
    new: inventory.Survey
    gld: Path
    do_file: Path
    do_sha256: str
    ref_master: Path
    new_master: Path
    compared: tuple[str, str]
    comparison: typology.Comparison
    logic: compare_logic.Logic
    bridges: list[inventory.Bridge]
    variables: list[dict[str, Any]]
    assembly: list[dict[str, Any]]
    questionnaires: dict[str, Any]
    unloaded: list[str] = field(default_factory=list)
    # CHANGED (2026-10-07, part B): the fidelity gate of the code cards.
    gate: dict[str, Any] = field(default_factory=dict)
    assessment: dict[str, Any] | None = None
    assessment_inputs: dict[str, Any] | None = None
    assessment_documents: list[dict[str, Any]] = field(default_factory=list)
    # Added (2026-10-22, reuse review fix): the codes_of of run, which maps a
    # do-file name through the bridge to its compared record.
    # apply_assessment uses it, so an assessed reuse finds the same codes as
    # the comparison.
    codes_of: Any = field(default=None, repr=False, compare=False)
    # Added (2026-10-26, compare readable page): the free labels of the new
    # source columns, read once (new_labels).
    free_labels: Any = field(default=None, repr=False, compare=False)

    def counts(self) -> dict[str, int]:
        held = {name: 0 for name in CLASSES}
        for entry in self.variables:
            held[entry["class"]] += 1
        held["card_by_code"] = sum(1 for entry in self.variables
                                   if entry["card"]["source"] == "code")
        held["card_by_agent"] = sum(1 for entry in self.variables
                                    if entry["card"]["source"] == "agent")
        return held


def _compared_folder(ref: dict[str, list[Path]],
                     new: dict[str, list[Path]]) -> tuple[str, str]:
    """Data/Original when both years have it, else Data/Stata when both
    have it, else what each year has."""
    if ref["Original"] and new["Original"]:
        return "Original", "Original"
    if ref["Stata"] and new["Stata"]:
        return "Stata", "Stata"
    return ("Original" if ref["Original"] else "Stata",
            "Original" if new["Original"] else "Stata")


def _questionnaires(reference: inventory.Survey, new: inventory.Survey,
                    ref_master: Path, new_master: Path) -> dict[str, Any]:
    """The skeptic's point 2: the files are not evidence. The page warns
    when the new year holds the same files as other years."""
    def hashes(master: Path | None) -> frozenset[str]:
        return frozenset(inventory.file_sha256(path)
                         for path in inventory.questionnaire_files(master))

    mine = hashes(new_master)
    held: dict[str, Any] = {"files": len(mine), "same_as": []}
    if not mine:
        return held
    years: list[tuple[int, str]] = []
    if hashes(ref_master) == mine:
        years.append((reference.year, reference.label))
    try:
        siblings = sorted(new.container.parent.iterdir())
    except OSError:
        siblings = []
    for sibling in siblings:
        if sibling in (new.container, reference.container) \
                or not sibling.is_dir() or sibling.is_symlink():
            continue
        match = inventory.gld_folders.SURVEY_NAME.match(sibling.name)
        if not match or match.group("country").upper() != new.country \
                or match.group("survey") != new.survey:
            continue
        other = inventory.resolve_survey(sibling)
        if other is None:
            continue
        if hashes(inventory.newest_master(other)) == mine:
            years.append((other.year, other.label))
    held["same_as"] = [label for _, label in sorted(years)]
    return held


def run(reference: inventory.Survey, new: inventory.Survey, *,
        limits: typology.Thresholds | None = None) -> Result:
    """Compare the two years and give each GLD variable a class. Nothing is
    written here."""
    gld = inventory.newest_gld(reference)
    do_file = inventory.reference_do_file(gld) if gld else None
    if gld is None or do_file is None:
        raise inventory.CompareError(
            f"{reference.label} has no GLD do-file. It cannot be a reference.")
    ref_master = inventory.reference_master(reference, gld)
    new_master = inventory.newest_master(new)
    ref_files = inventory.raw_files(ref_master)
    new_files = inventory.raw_files(new_master)
    if not (new_files["Original"] or new_files["Stata"]):
        raise inventory.CompareError(
            f"{new.label} has no raw data in Data/Original or Data/Stata.")
    if not (ref_files["Original"] or ref_files["Stata"]):
        raise inventory.CompareError(
            f"{reference.label} has no raw data in Data/Original or "
            "Data/Stata.")
    ref_kind, new_kind = _compared_folder(ref_files, new_files)
    cache: dict[Path, inventory.Dataset] = {}

    def open_dataset(path: Path) -> inventory.Dataset:
        if path not in cache:
            cache[path] = inventory.read_dataset(path, path.parent.name)
        return cache[path]

    def must_open(path: Path) -> inventory.Dataset:
        try:
            return open_dataset(path)
        except Exception as error:  # noqa: BLE001 - one line for the person
            raise inventory.CompareError(
                f"Code cannot read {path.name}: {type(error).__name__}.") from None

    ref_sets = [must_open(path) for path in ref_files[ref_kind]]
    new_sets = [must_open(path) for path in new_files[new_kind]]
    text = compare_logic.read_do_text(do_file)
    logic = compare_logic.Logic(
        text, do_file, ref_master, open_dataset, gld_names(),
        fallback=[path for path in ref_files["Stata"]
                  if path.suffix.lower() == ".dta"])
    bridges = [inventory.bridge(dataset, ref_sets) for dataset in logic.datasets]
    by_source = {item.source.path: item for item in bridges}

    def to_compared(name: str) -> tuple[inventory.Dataset, str] | None:
        dataset = logic.raw.get(name)
        if dataset is None:
            return None
        held = by_source.get(dataset.path)
        if held is None or held.target is None:
            return None
        target = held.target_name(name)
        return (held.target, target) if target else None

    classification = set()
    for name in logic.classification_names():
        mapped = to_compared(name)
        if mapped:
            classification.add(mapped[1])
    expected = {}
    for name, pattern in logic.expected_roles().items():
        mapped = to_compared(name)
        if mapped:
            expected.setdefault(mapped[1], pattern)
    facts = {}
    for dataset in ref_sets + new_sets:
        try:
            facts[dataset.path] = inventory.read_facts(dataset)
        except Exception as error:  # noqa: BLE001 - one line for the person
            raise inventory.CompareError(
                f"Code cannot read the data of {dataset.path.name}: "
                f"{type(error).__name__}.") from None
    comparison = typology.build(
        ref_sets, new_sets, facts, classification=classification,
        expected=expected, gap=new.year - reference.year,
        roots=(reference.container.parent, new.container.parent), limits=limits)
    for record in comparison.records:
        if record.reference is None:
            continue
        for item in bridges:
            if item.target is not None and item.target.path \
                    == record.reference.dataset.path:
                for source, target in item.names.items():
                    if target == record.reference.name and source != target:
                        record.stata_name = source
    variables = _classes(logic, comparison, to_compared, reference, new)
    assembly = _assembly(logic, comparison, to_compared, reference, new)
    unloaded = [load.path_text for load in logic.loads
                if load.path is None and not load.tempfile]

    def codes_of(name: str) -> list[float] | None:
        """The codes of a raw input in the reference data, from its record.
        None when the record has no shares or a code is not a number."""
        mapped = to_compared(name)
        record = comparison.for_reference(mapped[0].path, mapped[1]) \
            if mapped else None
        facts = record.reference.facts if record is not None \
            and record.reference is not None else None
        if facts is None or facts.shares is None:
            return None
        found = []
        for code in facts.shares:
            number = typology._number(code)
            if number is None:
                return None
            found.append(number)
        return sorted(found)

    checked = _reuse_cards(variables, logic, reference, gld, do_file, codes_of)
    for entry in variables:
        entry.pop("entry_sha256", None)
        body = json.dumps(entry, sort_keys=True, default=str).encode("utf-8")
        entry["entry_sha256"] = hashlib.sha256(body).hexdigest()
    return Result(reference=reference, new=new, gld=gld, do_file=do_file,
                  do_sha256=inventory.file_sha256(do_file),
                  ref_master=ref_master, new_master=new_master,
                  compared=(ref_kind, new_kind), comparison=comparison,
                  logic=logic, bridges=bridges, variables=variables,
                  assembly=assembly,
                  questionnaires=_questionnaires(reference, new, ref_master,
                                                 new_master),
                  unloaded=unloaded, gate=checked, codes_of=codes_of)


# ---------------------------------------------------------------------------
# the classes
# ---------------------------------------------------------------------------


def _findings_of(variable: str, assessment: Mapping[str, Any]) -> dict[str, Any]:
    """The new-source and shared-setup findings that name ``variable``, for
    its decision ("new_sources", "shared_setup"). An empty dict when none.

    Added (2026-10-22, reuse review fix). The REUSE block of the card and
    the reuse_context of Fill read them from the decision. Before, only the
    compare page and report.md showed them."""
    held: dict[str, Any] = {}
    # CHANGED (2026-10-26, compare readable page): the question text that
    # the agent read ("label") goes with the finding.
    sources = [{"source": copy.deepcopy(row.get("source")),
                "disposition": row.get("disposition"), "reason": row.get("reason"),
                **({"label": row["label"]} if row.get("label") else {})}
               for row in assessment.get("new_source_review") or []
               if isinstance(row, Mapping) and variable in (row.get("affected_variables") or [])]
    setup = [{"kind": row.get("kind"), "description": row.get("description")}
             for row in assessment.get("shared_setup") or []
             if isinstance(row, Mapping) and variable in (row.get("affected_variables") or [])]
    if sources:
        held["new_sources"] = sources
    if setup:
        held["shared_setup"] = setup
    return held


def _better_source_flags(route: str, found: Mapping[str, Any]) -> list[str]:
    """A flag for each better_source finding on a reuse route (Added
    2026-10-22, reuse review fix). The route stays: the flag asks the person
    to check the source before the approval."""
    if route not in {"reuse", "reuse_renamed", "reuse_recoded"}:
        return []
    flags = []
    for row in found.get("new_sources") or []:
        source = row.get("source") if isinstance(row.get("source"), Mapping) else {}
        if row.get("disposition") == "better_source":
            flags.append(f"A new-source finding names a better source for this variable: "
                         f"{source.get('variable')} in {source.get('dataset')}. "
                         "Check it before you approve the reuse.")
    return flags


def _opened_flags(route: str, found: Mapping[str, Any]) -> list[str]:
    """The flag of a decision with no usable source (unavailable or
    unresolved) that a new-opportunity finding names, or [] (Added
    2026-10-26, compare readable page). Such a variable goes to Find and
    Fill, and not to an unresolved card with no Find. Owner, 2026-10-26, on
    the new source columns of TUR 2021: "we want to probably run a label and
    try to see whether this new source variable could code a new variable
    ... And then kind of flag that".

    CHANGED (2026-10-27, from the comparison to the run): the variable goes
    to Fill with the new column among its assessed sources (new_columns).
    When prep did not assemble the column, the run flags it and Find runs.
    The flag said "so Find and Fill check it"."""
    if route not in {"unavailable", "unresolved"}:
        return []
    names = []
    for row in found.get("new_sources") or []:
        source = row.get("source") if isinstance(row.get("source"), Mapping) else {}
        if row.get("disposition") == "new_opportunity" and source.get("variable"):
            names.append(str(source["variable"]))
    if not names:
        return []
    many = len(names) != 1
    return [f"The new source column{'s' if many else ''} {', '.join(names)} "
            f"may code this variable, so Fill gets "
            f"{'them' if many else 'it'} as a source."]


# Added (2026-10-27, from the comparison to the run): the dispositions of a
# finding that sends its variable to Fill with the new column.
NEW_SOURCE_DISPOSITIONS = ("new_opportunity", "better_source")


def new_columns(found: Mapping[str, Any]) -> list[dict[str, str]]:
    """The new source columns ({"dataset", "variable"}) of the new
    opportunity and better source findings that name a variable, each once,
    in the order of the findings. [] when none.

    Added (2026-10-27, from the comparison to the run). Such a variable
    goes to Fill with these columns among its assessed sources, and it never
    gets a code card (apply_assessment, reuse_cards.assessed_find). Owner,
    2026-10-26: "running harmonized compare should give me like options to
    progress to create a harmonization code for the target survey"."""
    held: list[dict[str, str]] = []
    for row in found.get("new_sources") or []:
        if not isinstance(row, Mapping) or row.get("disposition") not in NEW_SOURCE_DISPOSITIONS:
            continue
        source = row.get("source") if isinstance(row.get("source"), Mapping) else {}
        if not source.get("variable") or not source.get("dataset"):
            continue
        item = {"dataset": str(source["dataset"]), "variable": str(source["variable"])}
        if item not in held:
            held.append(item)
    return held


def _added_source_flags(decision: Mapping[str, Any]) -> list[str]:
    """The flags of a reuse or reuse_renamed decision that the old code
    cannot express (Added 2026-10-22, reuse review fix): an alignment with
    no reference (an added source), or a source that needs adjustments. Such
    a decision goes to Fill, which writes the construction. Before, the code
    card used the old block and ignored the added source."""
    if decision.get("route") not in {"reuse", "reuse_renamed"}:
        return []
    alignments = [row for row in decision.get("source_alignments") or []
                  if isinstance(row, Mapping)]
    added = [str(target.get("variable")) for row in alignments if row.get("reference") is None
             for target in row.get("target") or [] if isinstance(target, Mapping)]
    flags = []
    if added:
        flags.append(f"The decision adds the source{'s' if len(added) != 1 else ''} "
                     f"{', '.join(added)}, which the previous construction does not read. "
                     "Fill writes the construction.")
    if any(row.get("relationship") == "equivalent_with_adjustments" for row in alignments):
        flags.append("The decision says that a source needs adjustments. "
                     "Fill writes the construction.")
    return flags


def apply_assessment(result: Result, assessment: Mapping[str, Any], *,
                     packet: Mapping[str, Any] | None = None,
                     changed: Any = ()) -> Result:
    """Turn the agent's recommendations into paths through the existing cards.

    A semantic recommendation and an executable draft are separate facts.
    Unsupported translations go to Fill with the old code and known sources;
    they never become a claim that the survey information changed.

    CHANGED (2026-10-22, reuse review fix): ``changed`` holds the (key,
    label) of each input that changed after a saved assessment
    (compare_assessment.changed_inputs). A decision that rests on one gets a
    flag and no code card, so Fill checks it. The plan keeps only the inputs
    that the model saw, and each entry names the inputs that it cites
    ("cited_inputs"), so the run can flag a later change of one file.
    """
    result.assessment = copy.deepcopy(dict(assessment))
    import compare_assessment

    if packet is None:
        packet = compare_assessment.build_packet(result)
    roots = {"target": result.new.container.parent.resolve(),
             "reference": result.reference.container.parent.resolve()}
    files, where = [], {}
    result.assessment_documents = copy.deepcopy(packet.get("documents") or [])
    keep = set()
    for item in assessment.get("inputs") or []:
        try:
            keep.add(compare_assessment.input_key(item))
        except (KeyError, TypeError):
            continue  # A damaged record already gave the "no record" flag.
    for name in ("variables", "new_source_review", "shared_setup"):
        for row in assessment.get(name) or []:
            keep |= compare_assessment.cited_keys(row, packet)
    for item in packet.get("_input_files", []):
        key = compare_assessment.input_key(item)
        if key[0] == "document" and key not in keep:
            continue
        path = Path(item["path"]).resolve()
        side = item["side"]
        if side not in roots or not path.is_relative_to(roots[side]):
            raise inventory.CompareError(
                "A comparison input is outside both selected survey roots.")
        where[key] = {"side": side, "path": path.relative_to(roots[side]).as_posix()}
        files.append({**where[key], "sha256": item["sha256"]})
    result.assessment_inputs = {"files": files,
                                "input_revision": assessment["input_revision"]}
    decisions = {item["variable"]: item for item in assessment["variables"]}
    for entry in result.variables:
        if entry["class"] == "built_by_code":
            continue
        decision = decisions.get(entry["variable"])
        if decision is None:
            # A saved assessment can miss a variable that a changed do-file
            # added. That variable keeps its entry of the local comparison.
            continue
        entry["assessment"] = copy.deepcopy(dict(decision))
        cited = compare_assessment.cited_keys(decision, packet)
        entry["cited_inputs"] = [where[key] for key in sorted(cited, key=str) if key in where]
        moved = compare_assessment.change_flags(decision, changed, packet)
        route = decision["route"]
        found = _findings_of(entry["variable"], assessment)
        entry["assessment"].update(found)
        extra = _added_source_flags(decision)
        opened = _opened_flags(route, found)
        flags = [*moved, *extra, *_better_source_flags(route, found), *opened]
        if flags:
            entry["assessment"]["flags"] = list(dict.fromkeys(
                [*(decision.get("flags") or []), *flags]))
        # CHANGED (2026-10-27, from the comparison to the run): a new
        # opportunity or a better source that names the variable sends it to
        # Fill with the new column among its assessed sources. It never gets
        # a code card, and the entry holds new_source true. It went to Find
        # and Fill (an unavailable or unresolved route), or it kept its code
        # card with a flag (a reuse route).
        added = new_columns(found)
        run_route = "fill" if added else "find_fill" if opened else route
        entry["execution_route"] = "fill" if route.startswith("reuse") else run_route
        entry["reasons"] = [{"code": "assessment", "input": "",
                              "text": decision["reason"]}]
        entry["class"] = ("reuse_renamed" if route == "reuse_renamed" else
                          "reuse" if route in {"reuse", "reuse_recoded"} else
                          "redo" if run_route == "find_fill" else "review")
        entry["card"] = {"source": "agent", "draft": None,
                         "why": decision["reason"]}
        entry.pop("new_source", None)
        if added:
            entry["new_source"] = True
        entry["renames"] = []
        by_reference: dict[tuple[str, str], list[Mapping[str, Any]]] = {}
        for alignment in decision.get("source_alignments", []):
            reference = alignment.get("reference")
            if isinstance(reference, Mapping):
                by_reference.setdefault((reference["dataset"], reference["variable"]), []).append(alignment)
        complete = True
        for item in entry.get("inputs", []):
            record = next((record for record in result.comparison.records
                           if record.id == item.get("record") and record.reference is not None), None)
            identity = (record.reference.file(), record.reference.name) if record is not None else None
            alignments = by_reference.get(identity, [])
            targets = [target for match in alignments for target in match.get("target", [])
                       if match.get("relationship") in
                       {"equivalent", "equivalent_with_adjustments"}]
            # A split source cannot be substituted as one name in old code.
            if len(alignments) != 1 or len(targets) != 1:
                complete = False
                item["new_name"] = None
                continue
            target = targets[0]
            item["new_name"] = target["variable"]
            item["new_dataset"] = target["dataset"]
            if item.get("reference_name") != target["variable"]:
                entry["renames"].append({"from": item["reference_name"],
                                         "to": target["variable"], "by": "assessment"})
        # Only rename-only equivalence can go through the old translator.
        # Explicit code mappings are retained for Fill to express and check.
        if added or moved or extra or route not in {"reuse", "reuse_renamed"} \
                or not complete or any(item.get("kind") not in {"rename"}
                                       for item in decision.get("adjustments", [])):
            names = ", ".join(item["variable"] for item in added)
            entry["card"]["why"] = (
                f"Fill gets the new source column{'s' if len(added) != 1 else ''} "
                f"{names} with the assessed sources." if added else
                "Fill will use the assessed sources and reference construction."
                if entry["execution_route"] == "fill" else
                opened[0] if opened else decision["reason"])
            continue
        entry["_translate_assessment"] = True

    def codes_of(name: str) -> list[float] | None:
        matches = [record.reference.facts for record in result.comparison.records
                   if record.reference is not None and record.reference.name == name]
        if len(matches) != 1 or matches[0].shares is None:
            return None
        numbers = [typology._number(code) for code in matches[0].shares]
        return None if any(number is None for number in numbers) else sorted(numbers)

    candidates = [entry for entry in result.variables
                  if entry.pop("_translate_assessment", False)]
    # CHANGED (2026-10-22, reuse review fix): the codes_of of run, through
    # the bridge of the compared records. The local codes_of looked up the
    # do-file name in every reference record and needed one match, so a
    # renamed .dta column or a name in two reference files lost the code
    # card. It stays for a Result that run did not make.
    result.gate = _reuse_cards(candidates, result.logic, result.reference,
                               result.gld, result.do_file, result.codes_of or codes_of)
    for entry in result.variables:
        if entry.get("assessment"):
            if entry["card"]["source"] == "code":
                entry["execution_route"] = "code"
        entry.pop("entry_sha256", None)
        body = json.dumps(entry, sort_keys=True, default=str).encode("utf-8")
        entry["entry_sha256"] = hashlib.sha256(body).hexdigest()
    return result


QUESTION_CODE = re.compile(r"^[A-Za-z]{1,3}\d+[A-Za-z]?$")


def short(name: str) -> str:
    """The question code at the start of a long raw name, for the page:
    B26_Employed_at_local_unit gives B26, G3_1_Methods_used gives G3_1, and
    A1_5 stays A1_5. A name with no question code stays as it is."""
    parts = name.split("_")
    if not QUESTION_CODE.match(parts[0]):
        return name
    kept = [parts[0]]
    for part in parts[1:]:
        if not part.isdigit():
            break
        kept.append(part)
    return "_".join(kept)


# CHANGED (2026-10-07, check round 1): the text of a rename flag, for the
# reason in the plan and for the page line of a reuse_renamed variable.
def rename_text(renames: list[dict[str, Any]], new: inventory.Survey) -> str:
    """For example "The NSO renamed Sex to Gender in GEO 2024." Each pair
    of names shows once."""
    pairs: list[str] = []
    for item in renames:
        pair = f"{item['from']} to {item['to']}"
        if pair not in pairs:
            pairs.append(pair)
    return f"The NSO renamed {typology._code_list(pairs)} in {new.label}."


def _code_key(value: float) -> str:
    return inventory.canonical_code(value) or str(value)


def _literal_tests(variable: str, item: compare_logic.Input,
                   record: typology.Record, limits: typology.Thresholds,
                   new: inventory.Survey, reference: inventory.Survey
                   ) -> list[dict[str, str]]:
    """L1 and L2 on one input with literal codes."""
    held: list[dict[str, str]] = []
    one = record.reference.facts if record.reference else None
    two = record.new.facts if record.new else None
    if one is None or two is None or one.shares is None or two.shares is None:
        return held
    if not item.codes and not item.ranges:
        return held
    named = {_code_key(code) for code in item.codes}
    for code in one.shares:
        number = typology._number(code)
        if number is not None and any(low <= number <= high
                                      for low, high in item.ranges):
            named.add(code)
    label = record.new.name
    vanished = sorted((code for code in named
                       if one.shares.get(code, 0.0) >= limits.new_code_share
                       and two.shares.get(code, 0.0) == 0.0),
                      key=typology._sort_key)
    if vanished:
        held.append({"code": "L1", "input": label, "text": (
            f"The {reference.year} logic tests {short(label)} "
            f"{typology.codes_text(vanished)}, which {new.label} does not have.")})
    if item.role == "value" and not item.every_code:
        unmapped = sorted((code for code, share in two.shares.items()
                           if share >= limits.new_code_share
                           and code not in one.shares and code not in named
                           and not _in_ranges(code, item.ranges)),
                          key=typology._sort_key)
        if unmapped:
            held.append({"code": "L2", "input": label, "text": (
                f"{short(label)} has new {typology.codes_text(unmapped)} ("
                + typology._code_list(typology._pct(two.shares[code])
                                      for code in unmapped)
                + f"). The {reference.year} logic does not map "
                + ("it." if len(unmapped) == 1 else "them."))})
    return held


def _in_ranges(code: str, ranges: list) -> bool:
    number = typology._number(code)
    return number is not None and any(low <= number <= high
                                      for low, high in ranges)


def _first_text(record: typology.Record) -> str:
    return record.changes[0].text if record.changes else ""


def _classes(logic: compare_logic.Logic, comparison: typology.Comparison,
             to_compared, reference: inventory.Survey,
             new: inventory.Survey) -> list[dict[str, Any]]:
    limits = comparison.limits
    entries: list[dict[str, Any]] = []
    holds: dict[str, dict[str, Any]] = {}
    for variable, agent in agent_variables():
        logic_v = logic.variable(variable)
        entry: dict[str, Any] = {
            "variable": variable, "agent": agent, "class": "reuse",
            "reasons": [], "inputs": [], "depends_on": list(logic_v.gld),
            "renames": [], "lookups": list(logic_v.lookups),
            "helpers": logic_v.helpers}
        redo: list[dict[str, str]] = []
        review: list[dict[str, str]] = []
        renamed: list[dict[str, str]] = []
        for name, item in logic_v.inputs.items():
            mapped = to_compared(name)
            record = comparison.for_reference(mapped[0].path, mapped[1]) \
                if mapped else None
            source = mapped[1] if mapped else name
            held = {"name": source, "reference_name": name,
                    "new_name": None, "new_column": None, "role": item.role,
                    "main": item.main,
                    "record": None, "match": None, "changes": [],
                    "severity": None,
                    "literal_codes": sorted(_code_key(code) for code in item.codes),
                    "literal_ranges": [[low, high] for low, high in item.ranges]}
            if item.via:
                held["via"] = item.via
            entry["inputs"].append(held)
            if compare_logic.CONVERTER_NAME.match(name):
                review.append({"code": "X4", "input": source, "text": (
                    f"The block reads {name}, the converter name of {source}. "
                    "Check that the reference used the right question.")})
            if record is None:
                review.append({"code": "X2", "input": name, "text": (
                    f"The reader cannot find {name} in the compared "
                    f"{reference.label} files.")})
                continue
            if variable not in record.used_by:
                record.used_by.append(variable)
            held.update(record=record.id, match=record.match,
                        changes=record.flag_codes()
                        + (["C5"] if record.label_changed() else []),
                        severity=record.severity,
                        new_name=record.new.name if record.new else None)
            if record.match == "DR":
                redo.append({"code": "DR", "input": source, "text": (
                    f"{short(source)} is not in {new.label}.")})
                continue
            if record.match == "NS":
                redo.append({"code": "NS", "input": source, "text": (
                    f"{short(source)} holds a new question in {new.label}: "
                    "its label and its codes or statistics changed.")})
                continue
            if record.match == "SR":
                rename = {"from": record.reference.name,
                          "to": record.new.name, "by": "nso"}
                entry["renames"].append(rename)
                # CHANGED (2026-10-07, check round 1): a rename is a flag
                # with a reason (design 2.1 and 2.4). It does not change
                # the class.
                renamed.append({"code": "SR", "input": source,
                                "text": rename_text([rename], new)})
            if item.role == "context":
                continue
            # CHANGED (2026-10-26, compare readable page): a change of the
            # content of a helper input (a universe, such as an age limit, or
            # a key) gives no review. The page and the report show it once,
            # under "shared input changed" (shared_changes). The literal-code
            # tests still run, because they test the logic of this block.
            if item.main:
                for finding in record.changes:
                    review.append({"code": finding.code, "input": source,
                                   "text": f"{short(source)}: {finding.text}"})
                if record.label_changed():
                    review.append({"code": "C5", "input": source, "text": (
                        f"The label of {short(source)} changed its words.")})
            review.extend(_literal_tests(variable, item, record, limits, new,
                                         reference))
        if variable in BUILT_BY_CODE:
            entry["class"] = "built_by_code"
            entry["reasons"] = []
        else:
            if not logic_v.has_block:
                redo.append({"code": "X1", "input": "", "text": (
                    f"The {reference.year} do-file has no block for {variable}.")})
            if logic_v.unknown or logic_v.macros:
                shown = logic_v.unknown + [f"`{macro}'" for macro in logic_v.macros]
                review.append({"code": "X2", "input": "", "text": (
                    "The block has names that the reader cannot place: "
                    + typology._code_list(shown[:6]) + ".")})
            if logic_v.missing_only and logic_v.has_block:
                review.append({"code": "X3", "input": "", "text": (
                    f"The {reference.year} logic leaves {variable} missing. "
                    "The reference has no source to reuse.")})
            entry["reasons"] = redo + review + renamed
            entry["class"] = ("redo" if redo else "review" if review
                              else "reuse_renamed" if entry["renames"]
                              else "reuse")
        entry["helper_blocks"] = list(logic_v.helper_blocks)
        entry["reference_logic"] = _logic_record(logic_v, logic, reference)
        entries.append(entry)
        holds[variable] = entry
    _spread(holds)
    for entry in entries:
        entry.pop("helper_blocks", None)
        entry["card"] = _card(entry)
    return entries


def change_text(record: typology.Record | None, name: str) -> str:
    """The first change of a record as a fixed sentence, for example "The
    mean moved from 43.69 to 35.48 (SMD 0.405)." A record with only a
    changed label gives the C5 sentence."""
    if record is not None and record.changes:
        return record.changes[0].text
    return f"The label of {short(name)} changed its words."


def shared_changes(result: Result) -> list[dict[str, Any]]:
    """Each changed raw input that one or more agent variables use only as a
    helper (a universe, such as an age limit, or a key), once.

    Added (2026-10-26, compare readable page). Owner, 2026-10-26, on the
    TUR 2021 page: "age is just not the important variable here ... We
    should just show that for age, not for every GLD variable". Each item
    holds the record id, the source name, the change codes, the text of the
    first change, the variables whose main source the input is ("main")
    and the variables that use it only as a helper ("helper"). The
    variables that code builds in every run do not count."""
    records = {record.id: record for record in result.comparison.records}
    held: dict[str, dict[str, Any]] = {}
    for entry in result.variables:
        if entry["class"] == "built_by_code":
            continue
        for item in entry.get("inputs") or []:
            if not item.get("changes") or item.get("record") is None \
                    or item.get("match") not in ("SS", "SR"):
                continue
            slot = held.setdefault(item["record"], {
                "record": item["record"], "name": item["name"],
                "codes": list(item["changes"]), "main": [], "helper": []})
            group = slot["main"] if item.get("main", True) else slot["helper"]
            if entry["variable"] not in group:
                group.append(entry["variable"])
    shown = []
    for slot in held.values():
        if slot["helper"]:
            slot["text"] = change_text(records.get(slot["record"]), slot["name"])
            shown.append(slot)
    return shown


def new_labels(result: Any) -> dict[tuple[str, str], Any]:
    """The free label of each new source column of the new year, by (file,
    name): a column with no reference record (NN) or a new name (SR).

    Added (2026-10-26, compare readable page). The page, the report and
    the packet of the assessment read it; the labels are read once for one
    result (compare_labels.free_labels). It makes no model call."""
    held = getattr(result, "free_labels", None)
    if held is not None:
        return held
    import compare_labels  # noqa: PLC0415

    sides, columns = [], set()
    for record in result.comparison.records:
        if record.new is None:
            continue
        columns.add(record.new.name)
        if record.reference is None or record.reference.name != record.new.name:
            sides.append(record.new)
    new = getattr(result, "new", None)
    held = compare_labels.free_labels(
        sides, master=getattr(result, "new_master", None),
        survey=getattr(new, "container", None), columns=columns)
    try:
        result.free_labels = held
    except AttributeError:
        pass
    return held


QUOTE_LIMIT = 160


def reviewed_label(result: Any, row: Mapping[str, Any]) -> tuple[str, str] | None:
    """(label, note) of one new_source_review row of the assessment, or
    None (Added 2026-10-26, compare readable page).

    A free label comes first (new_labels), and the note names its source.
    Else the label of the agent, then a quote of at most 160 characters
    from the questionnaire evidence that it cites. The note of the agent's
    label names the first cited page, for example "questionnaire, page 9"."""
    source = row.get("source") if isinstance(row.get("source"), Mapping) else {}
    name = str(source.get("variable") or "")
    labels = new_labels(result)
    free = next((label for (file, column), label in labels.items()
                 if column == name and (file == source.get("dataset")
                                        or Path(file).name == Path(str(source.get("dataset") or "")).name)),
                None)
    if free is not None:
        return free.text, free.note()
    import compare_assessment  # noqa: PLC0415

    cited = [item for item in compare_assessment._walk_evidence(row)
             if isinstance(item, Mapping) and item.get("kind") == "questionnaire"]
    text = str(row.get("label") or "").strip()
    if not text:
        text = next((" ".join(str(item.get("quote")).split()) for item in cited
                     if item.get("quote")
                     and len(" ".join(str(item.get("quote")).split())) <= QUOTE_LIMIT), "")
    if not text:
        return None
    documents = {item.get("id"): item for item in getattr(result, "assessment_documents", None) or []}
    note = ""
    for item in cited:
        if item.get("page"):
            ref = str((documents.get(item.get("ref")) or {}).get("ref") or "")
            kind = ("questionnaire" if "/questionnaires/" in "/" + ref.casefold()
                    else "document")
            note = f"{kind}, page {item['page']}"
            break
    return text, note


def _spread(holds: dict[str, dict[str, Any]]) -> None:
    """A helper from a redo block makes the variable review (H1). A partner
    that is redo or review makes the other partner review (P1). Repeat until
    nothing changes."""
    changed = True
    while changed:
        changed = False
        for entry in holds.values():
            if entry["class"] in ("redo", "built_by_code"):
                continue
            for block in entry.get("helper_blocks", []):
                other = holds.get(block)
                if other is None or other["class"] != "redo" or any(
                        item["code"] == "H1" and block in item["text"]
                        for item in entry["reasons"]):
                    continue
                entry["reasons"].append({"code": "H1", "input": "", "text": (
                    f"It reads a helper of the {block} block, which is redo.")})
                if entry["class"] in ("reuse", "reuse_renamed"):
                    entry["class"] = "review"
                changed = True
        for one, two in PARTNERS:
            for this, that in ((one, two), (two, one)):
                first, second = holds.get(this), holds.get(that)
                if first is None or second is None:
                    continue
                if first["class"] in ("redo", "review") \
                        and second["class"] in ("reuse", "reuse_renamed"):
                    second["reasons"].append({"code": "P1", "input": "", "text": (
                        f"Its partner {this} is {first['class']}.")})
                    second["class"] = "review"
                    changed = True


def _card(entry: dict[str, Any]) -> dict[str, Any]:
    if entry["class"] == "built_by_code":
        return {"source": "built_by_code",
                "why": "Code builds this variable in every run.", "draft": None}
    if entry["class"] in ("review", "redo"):
        return {"source": "agent", "why": f"The class is {entry['class']}.",
                "draft": None}
    # CHANGED (2026-10-07, part B): _reuse_cards decides the reusable
    # variables. This text stays only when it does not run.
    return {"source": "agent", "why": (
        "Code does not build reused cards yet. The variable goes to its agent."),
        "draft": None}


# CHANGED (2026-10-07, harmonize-compare, part B): the code cards.
QUESTIONNAIRE_WHY = ("The variable needs questionnaire evidence from its "
                     "agent, so code builds no card for it.")


def _reuse_cards(variables: list[dict[str, Any]], logic: compare_logic.Logic,
                 reference: inventory.Survey, gld: Path, do_file: Path,
                 codes_of) -> dict[str, Any]:
    """Decide the card source of each reusable variable: translate its block,
    then run the fidelity gate on the drafts. It returns the gate record of
    the page and the report: the harmonized file, its row counts, whether it
    is older than the do-file, and the reason when the gate cannot run."""
    version = inventory.gld_version(gld)
    drafts: dict[str, dict[str, Any]] = {}
    for entry in variables:
        if entry["class"] not in ("reuse", "reuse_renamed"):
            continue
        variable = entry["variable"]
        if variable in schema_catalog.STRUCTURED_ROUTE_VARIABLES:
            entry["card"] = {"source": "agent", "why": QUESTIONNAIRE_WHY,
                             "draft": None}
            continue
        logic_v = logic.variable(variable)
        try:
            draft = translate.translate(
                variable, logic_v.lines, logic_v.later, raw_names=set(logic.raw),
                gld_names=gld_names(), codes_of=codes_of)
        except translate.NotTranslatable as error:
            text = str(error)
            entry["card"] = {"source": "agent", "why": (
                f"The block is not in a closed form: {text[:1].lower()}{text[1:]}."),
                "draft": None}
            continue
        source = draft.get("source")
        if source is not None:
            new_name = next((item.get("new_name") for item in entry["inputs"]
                             if item.get("reference_name") == source), None)
            if not new_name:
                entry["card"] = {"source": "agent", "why": (
                    f"The plan has no new name for {source}."), "draft": None}
                continue
            draft["new_source"] = new_name
        logic_record = entry.get("reference_logic") or {}
        draft["reference"] = translate.reference_text(
            reference.label, version, logic_record.get("lines"),
            logic_record.get("later_lines") or ())
        drafts[variable] = draft
    record: dict[str, Any] = {"harmonized": None, "rows": 0,
                              "harmonized_rows": 0, "older": False,
                              "problem": None, "refused": []}
    if not drafts:
        return record
    harmonized = gate.harmonized_file(gld, do_file)
    rows = None
    if harmonized is None:
        record["problem"] = (f"{reference.label} has no harmonized file named "
                             f"{do_file.stem}.dta.")
    else:
        record["harmonized"] = _relative(harmonized, reference.container.parent)
        wanted = set(drafts)
        for variable, draft in drafts.items():
            wanted |= set(draft.get("dependencies") or [])
            wanted |= set(schema_catalog.NEEDS.get(variable, ()))
        sources = {draft["source"] for draft in drafts.values()
                   if draft.get("source")}
        try:
            rows = gate.reference_rows(logic, do_file, harmonized, sources, wanted)
        except gate.GateError as error:
            record["problem"] = str(error)
        except Exception as error:  # noqa: BLE001 - the cards go to agents
            record["problem"] = (f"The gate cannot read the reference rows: "
                                 f"{type(error).__name__}.")
        if rows is not None:
            record.update(rows=rows.rows, harmonized_rows=rows.harmonized_rows,
                          older=rows.older)
    for entry in variables:
        draft = drafts.get(entry["variable"])
        if draft is None:
            continue
        if rows is None:
            entry["card"] = {"source": "agent", "why": (
                f"The fidelity gate cannot run: {record['problem']}"),
                "draft": draft, "gate": None}
            continue
        checked = gate.check(entry["variable"], draft, rows,
                             survey_id=reference.name,
                             reference=draft["reference"])
        if checked["status"] == "pass":
            entry["card"] = {"source": "code", "why": (
                f"Code builds the card from {draft['reference']}. In the "
                f"fidelity gate, {checked['text']}"),
                "draft": draft, "gate": checked}
        else:
            record["refused"].append(entry["variable"])
            entry["card"] = {"source": "agent", "why": (
                f"The fidelity gate refused the draft. {checked['text']}"),
                "draft": draft, "gate": checked}
    return record


def _logic_record(logic_v: compare_logic.VariableLogic,
                  logic: compare_logic.Logic,
                  reference: inventory.Survey) -> dict[str, Any]:
    spans = logic_v.blocks
    text = logic_v.text
    return {"kind": "do_file_block",
            "file": _relative(logic.path, reference.container.parent),
            "lines": [spans[0][0], spans[-1][1]] if spans else None,
            "later_lines": sorted({line.number for line in logic_v.later}),
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()
            if text else None,
            "text": text,
            "later_code": [{"line": line.number, "code": line.code}
                           for line in logic_v.later],
            "helper_code": [{"name": helper["name"], "lines": [
                {"line": line.number, "code": line.code} for line in logic.lines
                if line.number in helper.get("lines", [])]}
                for helper in logic_v.helpers]}


def _relative(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.name


def reference_root_text(root_ref: Path, root_new: Path) -> str:
    """The folder of the reference survey, relative to the folder of the
    target survey ("." when both sit in one folder). Another drive on
    Windows has no relative path, so it stays absolute.

    Added (2026-10-22, reuse review fix): an absolute path made the plan out
    of date after a move of the survey folders or on another computer."""
    try:
        return Path(os.path.relpath(root_ref.resolve(), root_new.resolve())).as_posix()
    except ValueError:
        return str(root_ref.resolve())


def _assembly(logic: compare_logic.Logic, comparison: typology.Comparison,
              to_compared, reference: inventory.Survey,
              new: inventory.Survey) -> list[dict[str, Any]]:
    """The lines before the first block that read a dropped input."""
    held = []
    for number, code, names in logic.assembly_lines():
        dropped = []
        for name in names:
            mapped = to_compared(name)
            record = comparison.for_reference(mapped[0].path, mapped[1]) \
                if mapped else None
            if record is not None and record.match == "DR":
                dropped.append(mapped[1])
        if dropped:
            held.append({"line": number, "reads": dropped, "code": "DR",
                         "text": (
                             f"Line {number} of the {reference.year} do-file, "
                             f"`{code}`, reads {typology._code_list(dropped)}. "
                             f"{new.label} has no "
                             f"{typology._code_list(dropped)}. Check the "
                             f"assembly of {new.label}.")})
    return held


# ---------------------------------------------------------------------------
# the files
# ---------------------------------------------------------------------------


def comparison_document(result: Result, made: str) -> dict[str, Any]:
    comparison = result.comparison
    root_ref = result.reference.container.parent
    root_new = result.new.container.parent
    datasets = []
    for one, two in comparison.pairs:
        datasets.append({"family": one.family, "paired_by": "stem",
                         "reference": _dataset(one, root_ref),
                         "new": _dataset(two, root_new)})
    for one in comparison.reference_only:
        datasets.append({"family": one.family, "paired_by": None,
                         "reference": _dataset(one, root_ref), "new": None})
    for two in comparison.new_only:
        datasets.append({"family": two.family, "paired_by": None,
                         "reference": None, "new": _dataset(two, root_new)})
    bridges = []
    for item in result.bridges:
        converter = {source: target for source, target in item.names.items()
                     if compare_logic.CONVERTER_NAME.match(source)}
        bridges.append({
            "file": _relative(item.source.path, root_ref),
            "target": _relative(item.target.path, root_ref) if item.target else None,
            "method": item.method, "converter_names": converter})
    return {
        "schema": COMPARISON_SCHEMA, "made": made,
        "reference": {"survey": result.reference.name,
                      "logic": "gld_do_file",
                      "version": inventory.gld_version(result.gld)},
        "new": {"survey": result.new.name},
        "compared_folders": {"reference": result.compared[0],
                             "new": result.compared[1]},
        "datasets": datasets, "bridges": bridges,
        "questionnaires": result.questionnaires,
        "thresholds": comparison.limits.as_dict(),
        "calibration": typology.CALIBRATION,
        "limits": list(LIMITS_TEXT),
        "counts": comparison.counts(),
        "records": [record.as_dict() for record in comparison.records],
    }


def _dataset(dataset: inventory.Dataset, root: Path) -> dict[str, Any]:
    return {"path": _relative(dataset.path, root), "sha256": dataset.sha256,
            "rows": dataset.rows, "variables": len(dataset.names)}


def plan_document(result: Result, made: str,
                  comparison_sha256: str) -> dict[str, Any]:
    root_ref = result.reference.container.parent
    root_new = result.new.container.parent
    compared_new = [two for _, two in result.comparison.pairs] \
        + list(result.comparison.new_only)
    new_files = [{"path": _relative(two.path, root_new), "sha256": two.sha256,
                  "rows": two.rows}
                 for two in sorted(compared_new, key=lambda item: item.path.name)]
    return {
        "schema": PLAN_SCHEMA, "made": made, "code_revision": code_revision(),
        "reference": {"survey": result.reference.name, "logic": "gld_do_file",
                      "path": _relative(result.do_file, root_ref),
                      "sha256": result.do_sha256,
                      "version": inventory.gld_version(result.gld),
                      **({"root": reference_root_text(root_ref, root_new)}
                         if result.assessment is not None else {})},
        "new": {"survey": result.new.name, "raw_files": new_files, "prep": None},
        "comparison_sha256": comparison_sha256,
        "counts": result.counts(),
        "assembly_notes": result.assembly,
        "variables": result.variables,
        **({"assessment": result.assessment,
            "assessment_inputs": result.assessment_inputs,
            "assessment_documents": result.assessment_documents,
            "target_source_inventory": {
                _relative(dataset.path, root_new): sorted(dataset.names)
                for dataset in compared_new}}
           if result.assessment is not None else {}),
    }


def write(result: Result, folder: Path, *, made: str | None = None,
          plan: bool = True) -> list[Path]:
    """Write the three files into ``folder``. Each file is written whole to a
    temporary name and then moved into place. ``plan=False`` leaves out
    plan.json (CHANGED 2026-10-22, reuse review fix: the --local result next
    to an assessed plan or for an older target)."""
    made = made or utc_now()
    folder.mkdir(parents=True, exist_ok=True)
    comparison = json.dumps(comparison_document(result, made), indent=1,
                            ensure_ascii=False, default=str) + "\n"
    comparison_bytes = comparison.encode("utf-8")
    plan_text = json.dumps(plan_document(result, made,
                                         hashlib.sha256(comparison_bytes).hexdigest()),
                           indent=1, ensure_ascii=False, default=str) + "\n"
    report = report_text(result, made)
    written = []
    for name, data in (("comparison.json", comparison_bytes),
                       *([("plan.json", plan_text.encode("utf-8"))] if plan else []),
                       ("report.md", report.encode("utf-8"))):
        path = folder / name
        temporary = folder / (name + ".tmp")
        temporary.write_bytes(data)
        temporary.replace(path)
        written.append(path)
    return written


# ---------------------------------------------------------------------------
# the report
# ---------------------------------------------------------------------------


def _cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ")


def headline(result: Result) -> list[str]:
    """The answer in two sentences, for the page and the report."""
    counts = result.counts()
    agents = sum(counts[name] for name in ("reuse", "reuse_renamed",
                                           "review", "redo"))
    reusable = counts["reuse"] + counts["reuse_renamed"]
    lines = [f"{result.new.label} can reuse {reusable} of the {agents} agent "
             f"variables of {result.reference.label}."]
    look = counts["review"] + counts["redo"]
    if look:
        lines.append(f"{look} variable{'s' if look != 1 else ''} need"
                     f"{'' if look != 1 else 's'} a look: {counts['redo']} redo "
                     f"and {counts['review']} review.")
    else:
        lines.append("No variable needs a look.")
    # CHANGED (2026-10-07, part B): the card sources.
    by_code, by_agent = counts["card_by_code"], counts["card_by_agent"]
    lines.append(f"Code builds {by_code} reused card{'s' if by_code != 1 else ''}. "
                 f"{by_agent} variable{'s go' if by_agent != 1 else ' goes'} "
                 "to their agents.")
    return lines


# CHANGED (2026-10-07, part B): the line of the run, on the page and in the
# report. It replaced "The harmonization run does not read the plan yet."
RUN_LINE = ("The harmonization run builds the code cards from this plan. "
            "You approve each one with [a].")


def gate_lines(result: Result) -> list[str]:
    """The flag lines of the fidelity gate, for the page and the report."""
    record = result.gate or {}
    held: list[str] = []
    if record.get("problem"):
        held.append(f"The fidelity gate cannot run: {record['problem']} Each "
                    "reusable variable goes to its agent.")
    elif record.get("older"):
        held.append(f"The {result.reference.label} harmonized file is older "
                    "than its do-file. The gate still decides.")
    return held


# CHANGED (2026-10-09, compare groups): raw_line, the line "Raw variables:
# ..." of the page, is gone. The source groups of the page replace it.


def questionnaire_line(result: Result) -> str | None:
    held = result.questionnaires
    if not held.get("same_as"):
        return None
    years = typology._code_list(held["same_as"])
    count = held["files"]
    return (f"The {result.new.label} folder holds the same questionnaire "
            f"file{'s' if count != 1 else ''} as {years}. The files may be "
            "old copies, so the command does not use them as evidence.")


def assessment_report(result: Result, made: str) -> str:
    assessment = result.assessment or {}
    out = [f"# Reuse assessment: {result.reference.label} to {result.new.label}",
           "", f"Made {made}.", "", str(assessment.get("recommendation", "")),
           "", "Each recommendation still needs execution on the current data and "
           "your approval of the variable card. No variable is approved by this assessment.",
           "", "| GLD variable | Recommendation | Next step | Reason |",
           "|---|---|---|---|"]
    for entry in result.variables:
        decision = entry.get("assessment") or {}
        out.append("| " + " | ".join(_cell(item) for item in (
            entry["variable"], decision.get("route", "built by code"),
            entry.get("execution_route", "code"), decision.get("reason", "Code builds this variable."))) + " |")
    out += ["", "## Shared setup", ""]
    for item in assessment.get("shared_setup", []):
        out.append(f"- {_cell(item.get('description', ''))}")
    if not assessment.get("shared_setup"):
        out.append("No shared change identified.")
    # CHANGED (2026-10-26, compare readable page): the label of each new
    # column (reviewed_label).
    out += ["", "## New source columns", "",
            "| Source | Label | Assessment | Affected GLD variables | Reason |",
            "|---|---|---|---|---|"]
    for item in assessment.get("new_source_review", []):
        source = item.get("source") or {}
        reason = " ".join([str(item.get("reason", ""))]
                          + [f"Flag: {flag}" for flag in item.get("flags") or []])
        label = reviewed_label(result, item)
        shown = (f"\"{label[0]}\"" + (f" ({label[1]})" if label[1] else "")
                 if label else "no label")
        out.append("| " + " | ".join(_cell(value) for value in (
            f"{source.get('dataset')}: {source.get('variable')}", shown,
            item.get("disposition", ""),
            ", ".join(item.get("affected_variables", [])), reason)) + " |")
    out += ["", "## Evidence and required edits", ""]
    for entry in result.variables:
        decision = entry.get("assessment")
        if not decision:
            continue
        out += [f"### {entry['variable']}", "", decision["reason"], ""]
        for alignment in decision.get("source_alignments", []):
            reference = alignment.get("reference") or {}
            targets = ", ".join(f"{target['dataset']}: {target['variable']}"
                                for target in alignment.get("target", [])) or "not identified"
            out.append(f"- {reference.get('variable', 'New source')} → {targets}: "
                       f"{alignment.get('relationship', '')}.")
        for change in decision.get("adjustments", []):
            out.append(f"- Change: {change.get('description', '')}")
        for gap in decision.get("gaps", []):
            out.append(f"- Gap: {gap}")
        # CHANGED (2026-10-22, reuse review fix): the flags of the checks of
        # evidence, which no longer refuse the decision.
        for flag in decision.get("flags") or []:
            out.append(f"- Flag: {flag}")
        out += ["", f"Execution: {entry['card']['why']}", ""]
    return "\n".join(out) + "\n"


def report_text(result: Result, made: str) -> str:
    if result.assessment is not None:
        return assessment_report(result, made)
    ref, new = result.reference, result.new
    version = inventory.gld_version(result.gld)
    out: list[str] = []
    out.append(f"# harmonize-compare: {ref.label} ({version} do-file) and "
               f"{new.label}")
    out.append("")
    out.append(f"Made {made}. The command made no model call and no network "
               "call. This report holds aggregates only.")
    out.append("")
    out.append("## 1. The answer")
    out.append("")
    out.extend(headline(result))
    out.append("")
    counts = result.counts()
    out.append("| Class | Variables | Meaning |")
    out.append("|---|---|---|")
    meanings = {
        "reuse": "The inputs are stable. The reference logic fits.",
        "reuse_renamed": "The inputs are stable under new names.",
        "review": "An input has a flag, or the logic needs a check.",
        "redo": "An input is gone or holds a new question.",
        "built_by_code": "Code builds it in every run.",
    }
    for name in CLASSES:
        out.append(f"| {name} | {counts[name]} | {meanings[name]} |")
    out.append("")
    out.append(RUN_LINE)
    out.append("")
    out.append("## 2. The variables to redo or review")
    out.append("")
    look = [entry for entry in result.variables
            if entry["class"] in ("redo", "review")]
    if look:
        out.append("| Variable | Agent | Class | Reasons |")
        out.append("|---|---|---|---|")
        order = {variable: index for index, (variable, _)
                 in enumerate(agent_variables())}
        for entry in sorted(look, key=lambda item: (item["class"] != "redo",
                                                     order[item["variable"]])):
            reasons = "<br>".join(f"{item['code']}: {_cell(item['text'])}"
                                  for item in entry["reasons"])
            out.append(f"| {entry['variable']} | {entry['agent']} | "
                       f"{entry['class']} | {reasons} |")
    else:
        out.append("None.")
    out.append("")
    # CHANGED (2026-10-07, part B): the card of each reusable variable.
    out.append("## 2a. The cards of the reusable variables")
    out.append("")
    out.extend(_card_rows(result))
    out.append("")
    # CHANGED (2026-10-26, compare readable page): each changed helper
    # input once, with the variables that read it.
    out.append("## 2b. The shared input changes")
    out.append("")
    shared = shared_changes(result)
    if shared:
        out.append("These changes give no review, because the variables under "
                   "\"Helper of\" use the source variable only in a universe, "
                   "such as an age limit, or as a key.")
        out.append("")
        out.append("| Source variable | What changed | Main source of | Helper of |")
        out.append("|---|---|---|---|")
        for item in shared:
            out.append(f"| {_cell(item['name'])} | {_cell(item['text'])} | "
                       f"{', '.join(item['main']) or '-'} | "
                       f"{len(item['helper'])}: {', '.join(item['helper'])} |")
    else:
        out.append("None.")
    out.append("")
    out.append("## 3. The renames")
    out.append("")
    renames = [record for record in result.comparison.records
               if record.match == "SR"]
    if renames:
        out.append("| Reference name | New name | Tests passed | Used by |")
        out.append("|---|---|---|---|")
        for record in renames:
            out.append(f"| {record.reference.name} | {record.new.name} | "
                       f"{', '.join(record.rename['tests'])} | "
                       f"{', '.join(record.used_by) or '-'} |")
    else:
        out.append("None. Code accepts a rename only when the storage, the "
                   "label, the value labels and the statistics agree.")
    out.append("")
    out.append("## 4. The flagged raw variables")
    out.append("")
    flagged = [record for record in result.comparison.records
               if record.match in ("SS", "SR", "NS") and record.changes]
    used = [record for record in flagged if record.used_by]
    other = [record for record in flagged if not record.used_by]
    out.append("### 4.1 The ones that the reference logic uses")
    out.append("")
    out.extend(_flag_rows(used) or ["None."])
    out.append("")
    out.append("### 4.2 The others")
    out.append("")
    out.append("These flags change no class, because no block reads them.")
    out.append("")
    out.extend(_flag_rows(other) or ["None."])
    out.append("")
    dropped = [record for record in result.comparison.records
               if record.match == "DR"]
    added = [record for record in result.comparison.records
             if record.match == "NN"]
    reused = [record for record in result.comparison.records
              if record.match == "NS"]
    out.append("### 4.3 Dropped, added and reused names")
    out.append("")
    out.append(f"Dropped ({len(dropped)}): "
               + (", ".join(_with_users(record) for record in dropped) or "none")
               + ".")
    out.append("")
    # CHANGED (2026-10-09, compare groups): each added variable with its
    # label, one line each, and its flag. The line gave the names only. The
    # owner approved the list of new source variables with their labels and
    # their flag on 2026-10-09 ("List them, agents decide", "Yes, as shown").
    if added:
        out.append(f"Added ({len(added)}):")
        out.append("")
        # CHANGED (2026-10-26, compare readable page): the free label of
        # the data, the label review of prep or a codebook (new_labels).
        labels = new_labels(result)
        for record in added:
            label = labels.get((record.new.file(), record.new.name))
            note = label.note() if label else ""
            out.append(f"- {record.new.name}: "
                       + (f"\"{_cell(label.text)}\"" + (f" ({note})" if note else "")
                          if label else "no label"))
        out.append("")
        out.append("Each added variable is a flag. The agents read it in the "
                   "find. Code pairs it with no GLD variable.")
    else:
        out.append("Added (0): none.")
    out.append("")
    out.append(f"Names reused for a new question ({len(reused)}): "
               + (", ".join(_with_users(record) for record in reused) or "none")
               + ".")
    out.append("")
    out.append("## 5. The notes")
    out.append("")
    labels = [record for record in result.comparison.records
              if record.label_changed()]
    out.append(f"Labels that changed their words ({len(labels)}):")
    out.append("")
    if labels:
        for record in labels:
            note = next(item for item in record.notes if item.code == "C5")
            out.append(f"- {record.id}: \"{_cell(note.values.get('reference'))}\" "
                       f"became \"{_cell(note.values.get('new'))}\".")
    else:
        out.append("- None.")
    out.append("")
    expected = [record for record in result.comparison.records
                if any(item.code == "E" for item in record.notes)]
    out.append(f"Expected changes (E) of the ID, time and weight inputs "
               f"({len(expected)}):")
    out.append("")
    for record in expected:
        note = next(item for item in record.notes if item.code == "E")
        excused = sorted({item.code for item in record.notes if item.excused})
        tail = f" It excuses {', '.join(excused)}." if excused else ""
        out.append(f"- {record.id}: {note.text}{tail}")
    if not expected:
        out.append("- None.")
    out.append("")
    converter = [(item, source, target) for item in result.bridges
                 for source, target in item.names.items()
                 if compare_logic.CONVERTER_NAME.match(source)
                 and source in _used_names(result)]
    out.append("The converter names that the logic reads:")
    out.append("")
    if converter:
        for item, source, target in converter:
            out.append(f"- `{source}` in {item.source.path.name} is `{target}`.")
    else:
        out.append("- None.")
    out.append("")
    out.append("## 6. The assembly notes")
    out.append("")
    if result.assembly:
        for note in result.assembly:
            out.append(f"- {note['text']}")
    else:
        out.append("None.")
    if result.logic.fallback:
        out.append("")
        out.append("The do-file loads no file of the raw master, so the raw "
                   "names come from the top-level .dta files of Data/Stata.")
    if result.unloaded:
        out.append("")
        out.append("The do-file loads files that the raw master does not hold: "
                   + ", ".join(f"`{item}`" for item in result.unloaded) + ".")
    out.append("")
    out.append("## 7. The limits")
    out.append("")
    for line in LIMITS_TEXT:
        out.append(f"- {line}")
    line = questionnaire_line(result)
    if line:
        out.append(f"- {line}")
    out.append("- " + typology.CALIBRATION)
    out.append("")
    out.append("## 8. The method")
    out.append("")
    out.append(f"- The reference logic: `{_relative(result.do_file, ref.container.parent)}`, "
               f"sha256 `{result.do_sha256}`.")
    out.append(f"- The compared files: Data/{result.compared[0]} of "
               f"{ref.label} and Data/{result.compared[1]} of {new.label}.")
    for one, two in result.comparison.pairs:
        out.append(f"- Pair `{one.path.name}` ({one.rows} rows) and "
                   f"`{two.path.name}` ({two.rows} rows), by name stem.")
    for one in result.comparison.reference_only:
        out.append(f"- `{one.path.name}` ({one.rows} rows) has no partner in "
                   f"{new.label}.")
    for two in result.comparison.new_only:
        out.append(f"- `{two.path.name}` ({two.rows} rows) has no partner in "
                   f"{ref.label}.")
    for item in result.bridges:
        target = item.target.path.name if item.target else "no compared file"
        out.append(f"- The do-file loads `{item.source.path.name}`. It maps to "
                   f"`{target}` {item.method}.")
    limits = result.comparison.limits
    out.append(f"- The thresholds: missing share {limits.missing_pp:g} pp; "
               f"TVD {limits.tvd:g}; SMD {limits.smd:g}; 2-digit TVD "
               f"{limits.tvd_2digit:g}; a new code {100 * limits.new_code_share:g}% "
               f"of the answers; a lost code {100 * limits.lost_code_share:g}%; "
               f"the median by a factor of {limits.median_factor:g}; one code "
               f"with {100 * limits.code_floor:g}% or more that moves "
               f"{limits.code_pp:g} pp or by a factor of {limits.code_factor:g}; "
               f"the total of the weights {100 * limits.weight_total:g}%.")
    revision = code_revision()
    if revision:
        out.append(f"- The code revision: `{revision}`.")
    out.append("")
    return "\n".join(out)


def _card_rows(result: Result) -> list[str]:
    """The card source of each reusable variable, with the reference lines
    and the gate record, or the reason that it goes to its agent."""
    rows: list[str] = []
    rows.extend(gate_lines(result))
    record = result.gate or {}
    if record.get("harmonized"):
        rows.append(f"The gate compared {record['rows']:,} of "
                    f"{record['harmonized_rows']:,} rows of "
                    f"`{record['harmonized']}`.")
    if rows:
        rows.append("")
    reusable = [entry for entry in result.variables
                if entry["class"] in ("reuse", "reuse_renamed")]
    if not reusable:
        return rows + ["None."]
    rows.append("| Variable | Agent | Card | Form | Why |")
    rows.append("|---|---|---|---|---|")
    for entry in reusable:
        card = entry["card"]
        draft = card.get("draft") or {}
        rows.append(f"| {entry['variable']} | {entry['agent']} | "
                    f"{card['source']} | {draft.get('form', '-')} | "
                    f"{_cell(card['why'])} |")
    return rows


def _used_names(result: Result) -> set[str]:
    return {item["reference_name"] for entry in result.variables
            for item in entry["inputs"]}


def _with_users(record: typology.Record) -> str:
    name = record.name
    return f"{name} (used by {', '.join(record.used_by)})" if record.used_by \
        else name


def _flag_rows(records: list[typology.Record]) -> list[str]:
    if not records:
        return []
    rows = ["| Record | Match | Codes | What changed | Used by |",
            "|---|---|---|---|---|"]
    for record in records:
        rows.append(f"| {record.id} | {record.match} | "
                    f"{', '.join(record.flag_codes())} | "
                    f"{_cell(' '.join(item.text for item in record.changes))} | "
                    f"{', '.join(record.used_by) or '-'} |")
    return rows
