"""A measured append with two source samples and one shared execution input."""
from copy import deepcopy
import json
from pathlib import Path
import sys

import pandas as pd
import pyreadstat

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import execution_context
import assembly


def write_survey(root, *, versioned=False):
    survey = Path(root) / "TST_2026_LFS"
    data = survey / "Data/Stata"
    data.mkdir(parents=True)
    if versioned:
        (survey / "TST_2026_LFS_V01_M_V02_A_GLD/Work").mkdir(parents=True)
    paths = execution_context.default_paths(survey)
    paths["assembled"].parent.mkdir(parents=True)
    first = pd.DataFrame({"pid": [1, 2], "raw": [1, 2], "sample": [1, 1]})
    second = pd.DataFrame({"pid": [1, 2], "raw": [3, 4], "sample": [2, 2]})
    labels = {"pid": "Person identifier", "raw": "Survey answer", "sample": "Sample identifier"}
    for name, frame in (("men.dta", first), ("women.dta", second)):
        pyreadstat.write_dta(frame, str(data / name), column_labels=labels)
    combined = pd.concat([first, second], ignore_index=True)
    pyreadstat.write_dta(combined, str(paths["assembled"]), column_labels=labels)
    plan = {"status": "assembled", "master": "men.dta", "master_key": ["pid"],
            "append_key": ["sample", "pid"], "no_join": [], "incomplete": False,
            "steps": [{"n": 1, "operation": "append", "input": "women.dta", "key": [], "expected": "4 rows"}],
            "saved": str(paths["assembled"])}
    plan["stata"] = {"status": "saved", "final_run": {"ok": True, "plan_fingerprint": assembly.plan_fingerprint(plan),
                          "saved": str(paths["assembled"]), "final": {"rows": 4}}}
    paths["assembly_plan"].write_text(json.dumps(plan))
    return survey, data, paths, plan


def approval(variable, block, context, dependencies=()):
    return {"variable": variable, "logic": {"stata_block": block, "depends_on": list(dependencies)},
            "review": {"state": "approved"}, "provenance": {"input_revision": deepcopy(context.receipt)}}


def bind_assembly(survey, frame, source="raw.dta", row_key=("id",)):
    """Write a complete single-source prep receipt and return its current context."""
    survey = Path(survey)
    data = survey / "Data/Stata"
    data.mkdir(parents=True, exist_ok=True)
    raw = data / source
    if not raw.exists():
        pyreadstat.write_dta(frame, str(raw))
    paths = execution_context.default_paths(survey)
    paths["assembled"].parent.mkdir(parents=True, exist_ok=True)
    if not paths["assembled"].exists():
        pyreadstat.write_dta(frame, str(paths["assembled"]))
    plan = {"status": "assembled", "master": source, "master_key": list(row_key),
            "append_key": [], "steps": [], "no_join": [], "incomplete": False,
            "saved": str(paths["assembled"])}
    plan["stata"] = {"status": "saved", "final_run": {"ok": True,
                       "plan_fingerprint": assembly.plan_fingerprint(plan),
                       "saved": str(paths["assembled"]), "final": {"rows": len(frame)}}}
    paths["assembly_plan"].write_text(json.dumps(plan))
    return execution_context.load(survey)


def bind_card(card, context):
    """Supply a full production provenance envelope to a hand-built card."""
    card.setdefault("provenance", {"facts": {}, "case_derived": card.get("case", "A"), "attempts": [], "spend": {}})
    card["provenance"]["input_revision"] = deepcopy(context.receipt)
    return card
