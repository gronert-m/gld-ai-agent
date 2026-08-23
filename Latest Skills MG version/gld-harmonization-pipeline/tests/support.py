"""Fixtures shared by the Steps 3-6 pipeline tests.

The point of this module is that a test can build a *real* harmonization cheaply. The
suite this replaces submitted ``"sources": []`` for every target and ``"blocks": []`` and
then asserted exit 0, so the most thorough test in the repository certified that a
completely empty harmonization passes all six steps (TASKS.md T11). The builders here
produce a small but genuine payload -- real raw sources, a real recode table with the
template's own canonical labels, real Stata blocks, and a harmonized dataset whose
industry and occupation categories are consistent with the ISIC and ISCO versions a human
approved in Step 2 -- so a green run means something.

Nothing here talks to a model or to the network: ``block_network`` makes that a
guarantee rather than a hope.
"""

from __future__ import annotations

import json
import os
import socket
import stat
import sys
import unittest
from pathlib import Path
from typing import Any, Iterable

TESTS = Path(__file__).resolve().parent
SKILL = TESTS.parent
REPO = SKILL.parent
FIXTURES = TESTS / "fixtures"

if str(SKILL / "scripts") not in sys.path:
    sys.path.insert(0, str(SKILL / "scripts"))

from gld_pipeline.common import load_json, sha256_json  # noqa: E402

TEMPLATE = FIXTURES / "GLD_Harmonization_Template.pinned.do"
FAKE_STATA = FIXTURES / "fake_stata.py"
OFFLINE_GUARD = FIXTURES / "offline"

#: Targets the official template derives for itself; validate_mapping.py rejects a mapping
#: that claims them.
TEMPLATE_DERIVED = {
    "educat5", "educat4",
    "industrycat4", "industrycat4_2", "industrycat4_year", "industrycat4_2_year",
    "occup_skill", "occup_skill_2", "occup_skill_year", "occup_skill_2_year",
    "laborincome",
}

SEED = load_json(REPO / "gld-schema" / "gld_schema_seed.yaml")
#: --require-complete demands exactly these targets, in exactly this order.
REQUIRED_TARGETS = [
    str(target) for target in SEED["variable_order"] if str(target) not in TEMPLATE_DERIVED
]

SURVEY = {"countrycode": "TST", "year": 2025, "survey": "DEMO"}
PREFIX = "TST_2025_DEMO"
ROOT_NAME = f"{PREFIX}_V01_M_V01_A_GLD"


# --------------------------------------------------------------------------- #
# Hermetic tests                                                              #
# --------------------------------------------------------------------------- #

def block_network(test: unittest.TestCase) -> None:
    """Refuse every outbound connection, in this process and in child interpreters.

    Step 5 fetches ILOSTAT and WDI benchmarks and downloads the ISIC/ISCO universe lists;
    ``validate_mapping.py`` fetches the live GLD template whenever ``--template-file`` is
    absent. All of it runs in subprocesses, so the guard travels by ``PYTHONPATH`` into
    ``fixtures/offline/sitecustomize.py``. Registered with ``addCleanup``, so the process
    is left exactly as it was found.
    """
    previous = os.environ.get("PYTHONPATH")
    os.environ["PYTHONPATH"] = os.pathsep.join(
        [str(OFFLINE_GUARD)] + ([previous] if previous else [])
    )
    saved = (
        socket.socket.connect, socket.socket.connect_ex,
        socket.create_connection, socket.getaddrinfo,
    )

    def restore() -> None:
        (socket.socket.connect, socket.socket.connect_ex,
         socket.create_connection, socket.getaddrinfo) = saved
        if previous is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = previous

    test.addCleanup(restore)

    def blocked(*args: object, **kwargs: object) -> None:
        raise OSError(
            "The GLD pipeline test suite blocks network access. A test reached for an "
            "external service instead of a fixture."
        )

    socket.socket.connect = blocked  # type: ignore[method-assign]
    socket.socket.connect_ex = blocked  # type: ignore[method-assign]
    socket.create_connection = blocked  # type: ignore[assignment]
    socket.getaddrinfo = blocked  # type: ignore[assignment]


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


# --------------------------------------------------------------------------- #
# The approved Step 2 decisions                                               #
# --------------------------------------------------------------------------- #

def approved_decisions(
    *, icls: str | None = "ICLS-19", isic: str | None = "isic_4",
    isco: str | None = "isco_2008", education: str = "educat7",
    weight_variable: str | None = "hhwgt",
) -> dict[str, Any]:
    """A Step 2 sidecar that actually decides something.

    Every value here is one Step 3 is bound to (stages._bind_identification_decisions):
    the ICLS version, the two classification versions, the education ceiling and the raw
    weight variable. Passing ``None`` models a family a human left unresolved.
    """
    decisions: dict[str, Any] = {
        "schema_version": "gld-identification-draft-1",
        "survey": dict(SURVEY),
        "survey_structure": {
            "structure": "cross-sectional",
            "population_universe": "resident private households",
            "evidence_status": "supported",
        },
        "ids": {"household": {"chosen_variables": ["hh_id"]}, "person": {"chosen_variables": ["hh_id", "p_id"]}},
        "weights": {"weights": []},
        "geo_significance": {},
        "education": {"highest_safe_target": education},
        "migration": {},
        "ind_occ_class": {
            "industry": {"chosen_variable": "p_ind", "recommended_version": isic, "confidence": "high"},
            "occupation": {"chosen_variable": "p_occ", "recommended_version": isco, "confidence": "high"},
        },
        "lstatus": {
            "icls_decision": {
                "version": icls,
                "encoded_concept": "current activity, one-hour criterion",
                "variables": ["p_act"],
                "wording": "Did you work for pay for at least one hour last week?",
                "confidence": "high",
                "note": "Own-use production is separable, so the ICLS-19 boundary is reproducible.",
            }
        },
        "user_review_items": [],
    }
    if weight_variable:
        decisions["weights"]["weights"] = [{
            "raw_variable": weight_variable, "target": "weight",
            "logic": "documentation", "purpose": "cross_sectional", "confidence": "high",
        }]
    if icls is None:
        decisions["lstatus"]["icls_decision"]["version"] = "unclear"
    if isic is None:
        decisions["ind_occ_class"]["industry"]["recommended_version"] = None
    if isco is None:
        decisions["ind_occ_class"]["occupation"]["recommended_version"] = None
    return decisions


#: The raw variables the fixture survey collected. `age` collides with a GLD target on
#: purpose, so the collision declaration in the block payload is exercised for real.
SOURCE_VARIABLES = ["hh_id", "p_id", "hhwgt", "urb", "age", "p_sex", "p_act", "p_ind", "p_occ"]


#: Raw value labels the Step 1 metadata read off the source file, for the coded raw
#: variables behind ``urban``, ``male`` and ``lstatus``. C3/W2-F: without these the
#: value-map coverage check has nothing to check and reports not-applicable on every
#: target of the one end-to-end run in the repo, which is how ``unmapped_raw_values``
#: kept its zero readers. ``age`` and the identifiers are deliberately unlabelled --
#: they are continuous or free-form, and a value-labelled ``age`` would be a fiction.
SOURCE_VALUE_LABELS: dict[str, dict[str, str]] = {
    "urb": {"1": "Urban area", "2": "Rural area"},
    "p_sex": {"1": "Male", "2": "Female"},
    "p_act": {"1": "Worked last week", "2": "Looked for work", "3": "Neither"},
}


def source_data_schema(
    variables: Iterable[str] = SOURCE_VARIABLES, *,
    n_obs: int | None = None,
    value_labels: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """The Step 1 source-data schema, in the shape the contract actually publishes.

    C3. This used to emit ``{"unit": ..., "variables": [{"name", "label"}]}`` and nothing
    else, which is not the contract
    (``gld-metadata-comparison/references/source_data_schema_contract.md``): the real
    artifact carries ``unit_id``, ``source.n_obs`` written from ``int(len(df))``, and
    ``value_labels`` per variable. Two Wave 2 checks read exactly those fields, so on the
    repo's own end-to-end fixture both were inert -- ``source_n_conservation`` reported
    ``not_applicable`` for want of ``n_obs`` and W2-F's value-map coverage reported
    ``not_applicable`` for want of ``value_labels``.

    ``n_obs`` defaults to the row count the fixture harmonization actually produces
    (``len(PEOPLE)``), so the conservation ledger row reads ``passed`` rather than
    matching by luck. Pass it explicitly to model a source the harmonization lost rows
    from.
    """
    labels = SOURCE_VALUE_LABELS if value_labels is None else value_labels
    return {
        "schema_version": "source-data-schema-draft-1",
        "survey": {"countrycode": "TST", "year": "2025", "survey": "DEMO"},
        "units": [{
            "unit_id": "person",
            "authoritative_file": f"{PREFIX}_person.dta",
            "source": {"kind": "data", "n_obs": len(PEOPLE) if n_obs is None else n_obs},
            "variables": [
                {
                    "name": name,
                    "label": f"raw {name}",
                    "value_labels": dict(labels.get(name, {})),
                }
                for name in variables
            ],
        }],
    }


def reviewed_survey(
    base: Path, *, decisions: dict[str, Any] | None = None,
    source_variables: Iterable[str] = SOURCE_VARIABLES,
    questionnaire: bool = False,
) -> Path:
    """A survey root whose Step 1 and Step 2 reviews are approved by a human."""
    root = base / PREFIX / ROOT_NAME
    work1 = root / "Work" / "1 - Metadata Comparison"
    work2 = root / "Work" / "2 - Identification"
    work1.mkdir(parents=True, exist_ok=True)
    work2.mkdir(parents=True, exist_ok=True)
    (work1 / f"{PREFIX}_Metadata_Comparison.md").write_text(
        "# Metadata Comparison\n\n## 6. Review Approval\n\n"
        "- Status: approve\n- Reviewer: Pipeline Test\n"
        "- Explanation: Reviewed for the pipeline test suite.\n",
        encoding="utf-8",
    )
    write_json(work1 / f"{PREFIX}_Metadata_Comparison.json", {
        "meta": {"country": "TST", "year": "2025", "survey": "DEMO"}, "units": [],
    })
    write_json(work1 / f"{PREFIX}_source_data_schema.json", source_data_schema(source_variables))
    if questionnaire:
        write_json(work1 / f"{PREFIX}_Questionnaire_Dictionary.json", {"variables": []})
        (work1 / f"{PREFIX}_questionnaire_alignment.csv").write_text(
            "variable,status\nq1,matched\n", encoding="utf-8"
        )
    (work2 / f"{PREFIX}_Identification_Report.md").write_text(
        "# Identification Report\n\n## Review Approval\n\n"
        "- Status: approve\n- Reviewer: Pipeline Test\n"
        "- Explanation: Reviewed for the pipeline test suite.\n",
        encoding="utf-8",
    )
    write_json(
        work2 / f"{PREFIX}_Identification_Decisions.json",
        decisions if decisions is not None else approved_decisions(),
    )
    return root


# --------------------------------------------------------------------------- #
# The executor                                                                #
# --------------------------------------------------------------------------- #

#: age, lstatus, weight for fourteen people in seven two-person households.
#: The distribution is not decoration. Step 5's bivariate family requires every labour
#: status to be present in each working-age band, adults to be mostly in the labour force,
#: youth to be mostly out of it, and seniors to participate less than adults; the weights
#: vary because an invariant weight is itself a Step 5 finding. A fixture that ignored all
#: of that would be the empty harmonization again, one layer down.
PEOPLE = [
    # youth 15-24: one employed, one unemployed, two out of the labour force
    (17, 3, 100.0), (19, 3, 100.0), (22, 1, 100.0), (24, 2, 100.0),
    # adults 25-54: four employed, one unemployed, one out of the labour force
    (27, 1, 130.0), (33, 1, 130.0), (38, 1, 130.0), (45, 1, 130.0), (50, 2, 130.0), (54, 3, 130.0),
    # seniors 55-70: one employed, one unemployed, two out of the labour force
    (57, 1, 160.0), (61, 2, 160.0), (65, 3, 160.0), (70, 3, 160.0),
]

#: Raw ISIC Rev.4 and ISCO-08 codes handed to the employed, in order.
EMPLOYED_CODES = [("1010", 3, "2211", 2), ("4520", 6, "7112", 7)]


def harmonized_columns() -> dict[str, list[object]]:
    """The dataset a real run of this harmonization would leave behind.

    ``industrycat10`` and ``occup`` are the ISIC Rev.4 and ISCO-08 categories for the
    codes in ``industrycat_isic`` and ``occup_isco``: ISIC division 10 is Manufacturing
    (industrycat10 3) under Rev.4 and Mining (2) under the Rev.3 division bands, so this
    dataset passes the Step 3 semantic gate and the Step 5 bivariate check only if both
    honour the version a human approved in Step 2 (TASKS.md T1).
    """
    columns: dict[str, list[object]] = {
        "countrycode": [], "survname": [], "survey": [], "icls_v": [],
        "isco_version": [], "isic_version": [], "year": [], "vermast": [], "veralt": [],
        "hhid": [], "pid": [], "weight": [], "urban": [], "age": [], "male": [],
        "lstatus": [], "industrycat_isic": [], "industrycat10": [],
        "occup_isco": [], "occup": [],
    }
    employed = 0
    for index, (age, lstatus, weight) in enumerate(PEOPLE):
        household = index // 2 + 1
        columns["countrycode"].append("TST")
        columns["survname"].append("DEMO")
        columns["survey"].append("LFS")
        columns["icls_v"].append("ICLS-19")
        columns["isco_version"].append("isco_2008")
        columns["isic_version"].append("isic_4")
        columns["year"].append(2025)
        columns["vermast"].append("V01")
        columns["veralt"].append("V01")
        columns["hhid"].append(f"H{household:03d}")
        columns["pid"].append(f"H{household:03d}P{index % 2 + 1}")
        columns["weight"].append(weight)
        columns["urban"].append(household % 2)
        columns["age"].append(age)
        columns["male"].append(index % 2)
        columns["lstatus"].append(lstatus)
        if lstatus == 1:
            isic, icat10, isco, occup = EMPLOYED_CODES[employed % len(EMPLOYED_CODES)]
            employed += 1
        else:
            isic, icat10, isco, occup = "", None, "", None
        columns["industrycat_isic"].append(isic)
        columns["industrycat10"].append(icat10)
        columns["occup_isco"].append(isco)
        columns["occup"].append(occup)
    order = {target: position for position, target in enumerate(SEED["variable_order"])}
    return {name: columns[name] for name in sorted(columns, key=lambda name: order[name])}


def weightless_columns() -> dict[str, list[object]]:
    """The same real harmonization, except the survey weight never reached the dataset.

    This exists to keep an end-to-end proof that Wave 1's content-block channel is NOT an
    execution failure. That proof used to ride on the empty mapping -- every target
    declared, nothing behind any of them -- which reached Step 5 only because Step 3
    accepted a mapping that builds nothing from anything. W2-G now rejects that mapping at
    Step 3, so the run stops before Step 5 and the decoupling would have gone unproven end
    to end.

    The stop is re-homed here rather than deleted, on a mapping that is real in every other
    respect: real sources, real recode tables, real Stata blocks, a dataset the semantic
    gate can judge. The only defect is the one being tested -- ``survey_weight_usable`` has
    no ``weight`` column to judge, opts in to the content-block channel, and clears
    ``advance_to_step_6`` with ``execution_failed`` false. It is a better fixture than the
    one it replaces: the block is now the *only* thing wrong with the run.
    """
    columns = harmonized_columns()
    columns.pop("weight")
    return columns


def run_spec(
    base: Path, *, log: str = "clean", exit_code: int = 0,
    columns: dict[str, list[object]] | None = None,
    require_in_program: Iterable[str] = (),
    extra_datasets: Iterable[str] = (),
) -> Path:
    path = base / "stata_run_spec.json"
    write_json(path, {
        "log": log, "exit_code": exit_code,
        "columns": columns if columns is not None else harmonized_columns(),
        "require_in_program": list(require_in_program),
        "extra_datasets": list(extra_datasets),
    })
    return path


def stata_command(base: Path, spec: Path, *, named_stata: bool = True) -> Path:
    """Write the argv spec, optionally through a shim whose argv[0] names Stata.

    ``stages._validate_stata_log`` returns early unless ``"stata"`` appears in the
    filename of ``argv[0]``, and both original suites passed ``sys.executable``, so the
    log gate never ran in any test (TASKS.md T12). The shim puts a Stata-named argv[0] in
    front of the same interpreter so the gate runs on a real log.
    """
    interpreter = [sys.executable, str(FAKE_STATA.resolve())]
    if named_stata and os.name != "nt":
        shim = base / "fake_stata_cli"
        shim.write_text(
            "#!/bin/sh\n"
            f'exec "{sys.executable}" "{FAKE_STATA.resolve()}" "$@"\n',
            encoding="utf-8",
        )
        shim.chmod(shim.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        interpreter = [str(shim)]
    command = base / "stata_command.json"
    write_json(command, {"argv": interpreter + ["{program}", "{survey_root}", str(spec.resolve())]})
    return command


def arguments(root: Path, command: Path, base: Path, *, template: Path | None = TEMPLATE) -> Any:
    import argparse

    (base / "empty-corpus").mkdir(parents=True, exist_ok=True)
    return argparse.Namespace(
        survey_root=str(root),
        stata_command_json=str(command),
        template_file=str(template) if template else None,
        production_program=None,
        corpus_root=str(base / "empty-corpus"),
        archive_root=str(base / "unused-archive"),
        series_root=str(base),
    )


# --------------------------------------------------------------------------- #
# The Step 3 response                                                         #
# --------------------------------------------------------------------------- #

BLOCK_LABELS = {
    "countrycode": "1. Survey ID", "survname": "1. Survey ID", "survey": "1. Survey ID",
    "icls_v": "1. Survey ID", "isic_version": "1. Survey ID",
    "isco_version": "1. Survey ID", "year": "1. Survey ID",
    "vermast": "1. Survey ID", "veralt": "1. Survey ID",
    "hhid": "2. Household characteristics", "pid": "2. Household characteristics",
    "weight": "2. Household characteristics", "urban": "3. Geography",
    "age": "4. Demography", "male": "4. Demography",
    "lstatus": "8. Labour", "industrycat_isic": "8. Labour", "industrycat10": "8. Labour",
    "occup_isco": "8. Labour", "occup": "8. Labour",
}

#: Lines the promoted program must carry for the executor to agree to run.
PROGRAM_EVIDENCE = [
    'gen icls_v = "ICLS-19"',
    'gen isic_version = "isic_4"',
    "replace industrycat10 = 3 if inrange(real(substr(industrycat_isic,1,2)),10,33)",
    "rename age age_raw",
]

REAL_ROWS: dict[str, dict[str, Any]] = {
    "icls_v": {"sources": [], "universe": "whole sample",
               "note": "Constant: the ICLS standard approved in Step 2."},
    "isic_version": {"sources": [], "universe": "whole sample",
                     "note": "Constant: the industry classification approved in Step 2."},
    "isco_version": {"sources": [], "universe": "whole sample",
                     "note": "Constant: the occupation classification approved in Step 2."},
    "countrycode": {"sources": [], "universe": "whole sample"},
    "survname": {"sources": [], "universe": "whole sample"},
    "survey": {"sources": [], "universe": "whole sample"},
    "year": {"sources": [], "universe": "whole sample"},
    "vermast": {"sources": [], "universe": "whole sample",
                "note": "Written by the immutable template block from the setup locals."},
    "veralt": {"sources": [], "universe": "whole sample",
               "note": "Written by the immutable template block from the setup locals."},
    "hhid": {"sources": ["hh_id"], "universe": "whole sample"},
    "pid": {"sources": ["hh_id", "p_id"], "universe": "whole sample"},
    "weight": {"sources": ["hhwgt"], "universe": "whole sample",
               "transformation": "Used as collected; no rescaling."},
    "urban": {"sources": ["urb"], "universe": "whole sample", "value_map": [
        {"from": 1, "to": 1, "label": "Urban area", "target_label": "Urban"},
        {"from": 2, "to": 0, "label": "Rural area", "target_label": "Rural"},
    ]},
    "age": {"sources": ["age"], "universe": "whole sample",
            "note": "The raw variable is also called age and is renamed age_raw before assignment."},
    "male": {"sources": ["p_sex"], "universe": "whole sample", "value_map": [
        {"from": 1, "to": 1, "label": "Male", "target_label": "Male"},
        {"from": 2, "to": 0, "label": "Female", "target_label": "Female"},
    ]},
    "lstatus": {"sources": ["p_act"], "universe": "age >= minlaborage", "value_map": [
        {"from": 1, "to": 1, "label": "Worked last week", "target_label": "Employed"},
        {"from": 2, "to": 2, "label": "Looked for work", "target_label": "Unemployed"},
        {"from": 3, "to": 3, "label": "Neither", "target_label": "Non-LF"},
    ]},
    "industrycat_isic": {"sources": ["p_ind"], "universe": "lstatus == 1",
                         "transformation": "Raw four-digit ISIC Rev.4 code kept verbatim."},
    "industrycat10": {"sources": ["industrycat_isic"], "universe": "lstatus == 1", "value_map": [
        {"from": "ISIC Rev.4 divisions 10-33", "to": 3, "label": "Manufacturing",
         "target_label": "Manufacturing"},
        {"from": "ISIC Rev.4 divisions 45-47", "to": 6, "label": "Wholesale and retail trade",
         "target_label": "Commerce"},
    ]},
    "occup_isco": {"sources": ["p_occ"], "universe": "lstatus == 1",
                   "transformation": "Raw four-digit ISCO-08 code kept verbatim."},
    "occup": {"sources": ["occup_isco"], "universe": "lstatus == 1", "value_map": [
        {"from": "ISCO-08 major group 2", "to": 2, "label": "Professionals",
         "target_label": "Professionals"},
        {"from": "ISCO-08 major group 7", "to": 7, "label": "Craft and related trades",
         "target_label": "Craft workers"},
    ]},
}

REAL_BLOCKS: dict[str, str] = {
    "icls_v": 'gen icls_v = "ICLS-19"\nlabel var icls_v "ICLS standard"',
    "isic_version": 'gen isic_version = "isic_4"\nlabel var isic_version "ISIC version"',
    "isco_version": 'gen isco_version = "isco_2008"\nlabel var isco_version "ISCO version"',
    "countrycode": 'gen str3 countrycode = "TST"\nlabel var countrycode "Country code"',
    "survname": 'gen survname = "DEMO"\nlabel var survname "Survey acronym"',
    "survey": 'gen survey = "LFS"\nlabel var survey "Survey type"',
    "year": "gen int year = 2025\nlabel var year \"Year of survey\"",
    "hhid": 'egen hhid = concat(hh_id)\nlabel var hhid "Household id"',
    "pid": 'egen pid = concat(hh_id p_id)\nlabel var pid "Individual id"',
    "weight": "gen weight = hhwgt\nlabel var weight \"Survey weight\"",
    "urban": "gen byte urban = (urb == 1)\nlabel var urban \"Urban location\"",
    "age": "rename age age_raw\ngen byte age = age_raw\nlabel var age \"Individual age\"",
    "male": "gen byte male = (p_sex == 1)\nlabel var male \"Sex\"",
    "lstatus": (
        "gen byte lstatus = .\n"
        "replace lstatus = 1 if p_act == 1\n"
        "replace lstatus = 2 if p_act == 2\n"
        "replace lstatus = 3 if p_act == 3\n"
        'label var lstatus "Labor status"'
    ),
    "industrycat_isic": 'gen industrycat_isic = string(p_ind, "%04.0f")\nlabel var industrycat_isic "ISIC code"',
    "industrycat10": (
        "gen byte industrycat10 = .\n"
        "replace industrycat10 = 3 if inrange(real(substr(industrycat_isic,1,2)),10,33)\n"
        "replace industrycat10 = 6 if inrange(real(substr(industrycat_isic,1,2)),45,47)\n"
        'label var industrycat10 "1 digit industry classification"'
    ),
    "occup_isco": 'gen occup_isco = string(p_occ, "%04.0f")\nlabel var occup_isco "ISCO code"',
    "occup": (
        "gen byte occup = .\n"
        "replace occup = real(substr(occup_isco,1,1))\n"
        'label var occup "1 digit occupational classification"'
    ),
}


def real_mapping_variables(overrides: dict[str, dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Every agent-owned target, in canonical order, with real content where there is any.

    A target the survey does not carry keeps ``sources: []`` -- that is a claim, and a
    true one here. The sixteen targets in ``REAL_ROWS`` carry the raw variables, the
    recode tables and the derivation lineage a reviewer would actually check.
    """
    rows = dict(REAL_ROWS)
    for target, patch in (overrides or {}).items():
        rows[target] = {**rows.get(target, {}), **patch}
    variables = []
    for target in REQUIRED_TARGETS:
        real = rows.get(target)
        row: dict[str, Any] = {
            "target": target,
            "block": BLOCK_LABELS.get(target, "canonical GLD target"),
            "sources": [],
            "universe": "not carried by this questionnaire",
            "confidence": "high",
        }
        if real is None:
            row["note"] = "The questionnaire carries no item for this concept."
        else:
            row.update(real)
        variables.append(row)
    return variables


def real_blocks(overrides: dict[str, str] | None = None) -> list[dict[str, Any]]:
    blocks = {**REAL_BLOCKS, **(overrides or {})}
    rows: list[dict[str, Any]] = []
    for target in REQUIRED_TARGETS:
        if target not in blocks:
            continue
        row: dict[str, Any] = {"target": target, "code": blocks[target]}
        if target == "age":
            # `age` is both a raw variable and a GLD target in this survey.
            row["source_name_collision"] = {"action": "rename", "new_source_name": "age_raw"}
        rows.append(row)
    return rows


def empty_mapping_variables() -> list[dict[str, Any]]:
    """The mapping the replaced e2e submitted: every target, nothing behind any of them."""
    return [
        {
            "target": target, "block": "canonical GLD target", "sources": [],
            "universe": "not applicable in execution fixture", "confidence": "high",
        }
        for target in REQUIRED_TARGETS
    ]


def provenance(task: dict[str, Any], *, attempt: int = 1, template: Path | None = TEMPLATE) -> dict[str, Any]:
    """The T8 provenance block, computed from the packet the runner actually wrote."""
    from gld_pipeline.common import sha256_file

    return {
        "producer": "gld-harmonization-pipeline-tests",
        "model_id": None,
        "instruction_set_sha256": sha256_json(task["instructions"]),
        "input_set_sha256": sha256_json(task["inputs"]),
        "response_schema_id": Path(task["response_schema"]).stem,
        "template_sha256": sha256_file(template) if template else None,
        "run_id": task["task_id"],
        "attempt": attempt,
    }


def step3_response(
    task: dict[str, Any], *, variables: list[dict[str, Any]] | None = None,
    blocks: list[dict[str, Any]] | None = None, education_target: str = "educat7",
    survey: dict[str, Any] | None = None, task_id: str | None = None,
    attempt: int = 1, template: Path | None = TEMPLATE,
) -> dict[str, Any]:
    identity = survey if survey is not None else SURVEY
    return {
        "schema_version": "gld-step3-agent-response-1.0",
        "task_id": task_id if task_id is not None else task["task_id"],
        "mapping": {
            "schema_version": "gld-harmonization-mapping-draft-1",
            "survey": dict(identity),
            "variables": real_mapping_variables() if variables is None else variables,
            "user_review_items": [],
        },
        "block_payload": {
            "schema_version": "gld-harmonization-blocks-draft-1",
            "survey": dict(identity),
            "setup": {
                "server": "", "country": identity["countrycode"], "year": str(identity["year"]),
                "survey": identity["survey"], "vermast": "V01", "veralt": "V01",
            },
            "education_target": education_target,
            "blocks": real_blocks() if blocks is None else blocks,
        },
        "provenance": provenance(task, attempt=attempt, template=template),
    }


# --------------------------------------------------------------------------- #
# Driving the runner                                                          #
# --------------------------------------------------------------------------- #

def pending_task(root: Path, stage: str = "step3") -> dict[str, Any]:
    """The task packet the runner is waiting on, as the runner itself recorded it.

    Read from the pipeline state's ``active_task`` rather than by globbing: a survey that
    has been re-tasked carries several packets, and picking one by filename order answers
    an older question than the one the runner is asking now.
    """
    task_dir = root / "Work" / "Pipeline" / "Agent Tasks"
    state_path = root / "Work" / "Pipeline" / f"{PREFIX}_Pipeline_State.json"
    if state_path.is_file():
        active = load_json(state_path).get("active_task")
        if active and Path(active).name.startswith(f"{stage}_"):
            return load_json(Path(active))
    candidates = [
        item for item in task_dir.glob(f"{stage}_*.json")
        if not item.name.endswith("_response.json") and not item.name.endswith("_rejection.json")
    ]
    return load_json(max(candidates, key=lambda item: item.stat().st_mtime))


def answer(task: dict[str, Any], response: dict[str, Any]) -> Path:
    path = Path(task["response_path"])
    write_json(path, response)
    return path
