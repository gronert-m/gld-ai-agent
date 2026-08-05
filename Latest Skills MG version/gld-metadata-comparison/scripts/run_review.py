"""Orchestrator for the GLD metadata-comparison review.

Discovers data files and documentation under a GLD master folder, pairs them
by quarter/unit, runs the cross-format equivalence and data-vs-documentation
comparisons, and writes ONE consolidated report (Markdown + JSON) to the
review output folder.

Deterministic: same inputs + same config always produce the same report body
(apart from the generation date, which is recorded explicitly).

Usage
-----
python run_review.py \
    --master-dir "<...>/CCC_YYYY_SURV/CCC_YYYY_SURV_V01_M" \
    --out-dir    "<...>/CCC_YYYY_SURV_V01_M_V01_A_GLD/Work/1 - Metadata Comparison" \
    --country CCC --year YYYY --survey SURV
"""

from __future__ import annotations

import argparse
import csv
import glob
import json
import os
from datetime import date

from common import load_config, quarter_key
try:
    from read_data import read_data, load_dataframe  # noqa: F401
except ModuleNotFoundError as error:
    raise SystemExit(
        f"Missing Python dependency '{error.name}'. "
        "Install gld-metadata-comparison/requirements.txt before running."
    ) from error
from parse_ddi import parse_ddi_xml
from parse_questionnaire import build_questionnaire_dictionary
from check_equivalence import check_equivalence
from compare import compare, compare_against_questionnaire, _finding, DISAGREE
from build_report import write_report

TOOL_VERSION = "0.4.0"
SOURCE_SCHEMA_VERSION = "source-data-schema-draft-1"
DATA_EXTS = (".dta", ".sav", ".csv")
QUESTIONNAIRE_EXTS = (".pdf",)
FORMAT_PRIORITY = {".dta": 0, ".sav": 1, ".csv": 2}


def discover(master_dir):
    data_files, doc_xml, questionnaires = [], [], []
    for root, _dirs, files in os.walk(os.path.join(master_dir, "Data")):
        for f in files:
            if os.path.splitext(f)[1].lower() in DATA_EXTS:
                data_files.append(os.path.join(root, f))
    tech = os.path.join(master_dir, "Doc", "Technical")
    if os.path.isdir(tech):
        doc_xml = sorted(glob.glob(os.path.join(tech, "*.xml")))
    qdir = os.path.join(master_dir, "Doc", "Questionnaires")
    if os.path.isdir(qdir):
        for ext in QUESTIONNAIRE_EXTS:
            questionnaires += glob.glob(os.path.join(qdir, f"*{ext}"))
    return sorted(data_files), doc_xml, sorted(questionnaires)


def _group_by_key(paths):
    groups = {}
    for p in paths:
        key = quarter_key(os.path.basename(p)) or os.path.splitext(os.path.basename(p))[0]
        groups.setdefault(key, []).append(p)
    return groups


def _authoritative(paths):
    return sorted(paths, key=lambda p: FORMAT_PRIORITY.get(os.path.splitext(p)[1].lower(), 9))[0]


def _profile(data_meta):
    vs = data_meta["variables"]
    return {
        "n_obs": data_meta["source"].get("n_obs"),
        "n_vars": len(vs),
        "n_labelled": sum(1 for v in vs if v["label"]),
        "n_value_labelled": sum(1 for v in vs if v["value_labels"]),
        "n_households": data_meta["source"].get("n_households"),
        "format": data_meta["source"].get("format"),
    }


def run(master_dir, out_dir, country, year, survey, config_path):
    config = load_config(config_path)
    data_files, doc_xml, questionnaires = discover(master_dir)
    os.makedirs(out_dir, exist_ok=True)

    # Documentation hierarchy: DDI > questionnaire > none.
    if doc_xml:
        tier = "ddi"
    elif questionnaires:
        tier = "questionnaire"
    else:
        tier = "scarce"

    data_groups = _group_by_key(data_files)
    data_meta_cache = {}
    source_data_schema = _build_source_data_schema(
        data_groups, data_meta_cache, config, country, year, survey)
    source_schema_path = _save_source_data_schema(
        source_data_schema, out_dir, country, year, survey)

    # Cross-format equivalence always runs (per data group).
    equivalence = {}
    for key, group in data_groups.items():
        print(f"[equivalence] {key} ({len(group)} files)...", flush=True)
        equivalence.update(check_equivalence(group, config))

    if tier == "ddi":
        review = _run_ddi(data_groups, doc_xml, equivalence, config, data_meta_cache)
        doc_source = "DDI codebook(s): " + ", ".join(os.path.basename(p) for p in doc_xml)
        questionnaire_info = None
    elif tier == "questionnaire":
        review, questionnaire_info = _run_questionnaire(
            data_groups, questionnaires, equivalence, out_dir, config, data_meta_cache)
        doc_source = "Questionnaire(s): " + ", ".join(os.path.basename(p) for p in questionnaires)
    else:
        review = _run_scarce(data_groups, equivalence, config, data_meta_cache)
        doc_source = "None machine-readable"
        questionnaire_info = None

    units = review["units"]
    overall = _overall(units, tier)

    full = {
        "meta": {
            "country": country, "year": year, "survey": survey,
            "generated": date.today().isoformat(),
            "tool_version": TOOL_VERSION,
            "config_path": os.path.abspath(config_path),
            "thresholds": config.get("thresholds", {}),
            "doc_tier": tier,
            "doc_source": doc_source,
        },
        "inputs": {
            "data_files": [os.path.basename(p) for p in data_files],
            "doc_files": [os.path.basename(p) for p in (doc_xml + questionnaires)],
            "pairing": review["pairing"],
            "source_data_schema": os.path.basename(source_schema_path),
        },
        "equivalence": equivalence,
        "units": units,
        "questionnaire": questionnaire_info,
        "overall_verdict": overall,
    }

    stem = f"{country}_{year}_{survey}_Metadata_Comparison"
    md_path, json_path = write_report(full, out_dir, stem)
    return md_path, json_path, overall


def _data_meta_for_key(key, group, config, cache):
    if key not in cache:
        cache[key] = read_data(_authoritative(group), config)
    return cache[key]


def _build_source_data_schema(data_groups, cache, config, country, year, survey):
    units = []
    for key, group in sorted(data_groups.items()):
        print(f"[schema] {key}...", flush=True)
        data_meta = _data_meta_for_key(key, group, config, cache)
        units.append({
            "unit_id": key,
            "authoritative_file": os.path.basename(_authoritative(group)),
            "data_files": [os.path.basename(p) for p in group],
            "source": data_meta["source"],
            "variables": data_meta["variables"],
        })
    return {
        "schema_version": SOURCE_SCHEMA_VERSION,
        "survey": {"countrycode": country, "year": year, "survey": survey},
        "units": units,
    }


def _save_source_data_schema(source_data_schema, out_dir, country, year, survey):
    fname = f"{country}_{year}_{survey}_source_data_schema.json"
    path = os.path.join(out_dir, fname)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(source_data_schema, fh, ensure_ascii=False, indent=2)
    return path


def _overall(units, tier):
    if any(u["n_disagree"] for u in units):
        return "DISAGREEMENTS"
    if tier != "ddi" and any(u["verdict"] == "MANUAL REVIEW" for u in units):
        return "MANUAL REVIEW REQUIRED"
    return "PASS"


def _unit_record(key, findings, profile, extra=None):
    n_dis = sum(1 for f in findings if f["status"] == "disagree")
    n_flag = sum(1 for f in findings if f["status"] == "flag")
    verdict = "PASS" if n_dis == 0 else "DISAGREEMENTS"
    rec = {"quarter_key": key, "verdict": verdict,
           "n_disagree": n_dis, "n_flag": n_flag,
           "findings": findings, "profile": profile}
    if extra:
        rec.update(extra)
    return rec


# --------------------------------------------------------------------------- #
# Tier: DDI (rich)
# --------------------------------------------------------------------------- #
def _pair_ddi_groups(data_groups, doc_xml):
    doc_groups = {
        quarter_key(os.path.basename(path)) or os.path.basename(path): path
        for path in doc_xml
    }
    pairing_method = "filename_or_quarter_key"
    if (len(data_groups) == 1 and len(doc_groups) == 1
            and not (set(data_groups) & set(doc_groups))):
        data_key = next(iter(data_groups))
        doc_groups = {data_key: next(iter(doc_groups.values()))}
        pairing_method = "singleton_fallback"
    return doc_groups, pairing_method


def _run_ddi(data_groups, doc_xml, equivalence, config, data_meta_cache):
    doc_groups, pairing_method = _pair_ddi_groups(data_groups, doc_xml)
    all_keys = sorted(set(data_groups) | set(doc_groups))
    pairing = [{
        "key": key,
        "data": [os.path.basename(p) for p in data_groups.get(key, [])],
        "doc": os.path.basename(doc_groups[key]) if key in doc_groups else "",
        "pairing_method": pairing_method if (
            key in data_groups and key in doc_groups) else "unpaired",
    } for key in all_keys]

    units = []
    for key in all_keys:
        findings = []
        d_group = data_groups.get(key)
        x_path = doc_groups.get(key)
        if d_group and not x_path:
            findings.append(_finding("presence", "(unit)",
                                     "data present", "no documentation for this unit", DISAGREE))
        if x_path and not d_group:
            findings.append(_finding("presence", "(unit)",
                                     "no data for this unit", "documentation present", DISAGREE))
        eq = equivalence.get(key)
        if eq and eq["status"] == "FAIL":
            findings.append(_finding("equivalence", "(unit)",
                                     "formats differ (see section 2)", "should be identical", DISAGREE))
        profile = None
        if d_group and x_path:
            print(f"[compare] {key}...", flush=True)
            data_meta = _data_meta_for_key(key, d_group, config, data_meta_cache)
            doc_meta = parse_ddi_xml(x_path)
            result = compare(data_meta, doc_meta, config)
            findings += result["findings"]
            profile = _profile(data_meta)
        units.append(_unit_record(key, findings, profile))
    return {"units": units, "pairing": pairing}


# --------------------------------------------------------------------------- #
# Tier: questionnaire (no DDI, questionnaire present)
# --------------------------------------------------------------------------- #
def _run_questionnaire(data_groups, questionnaires, equivalence, out_dir, config, data_meta_cache):
    print("[questionnaire] parsing...", flush=True)
    qdict = build_questionnaire_dictionary(questionnaires, config)
    dict_file = _save_questionnaire_dictionary(qdict, out_dir)

    pairing = []
    units = []
    for key, group in sorted(data_groups.items()):
        print(f"[questionnaire-compare] {key}...", flush=True)
        data_meta = _data_meta_for_key(key, group, config, data_meta_cache)
        qres = compare_against_questionnaire(data_meta, qdict, config)
        findings = list(qres["findings"])
        eq = equivalence.get(key)
        if eq and eq["status"] == "FAIL":
            findings.append(_finding("equivalence", "(unit)",
                                     "formats differ (see section 2)", "should be identical", DISAGREE))
        profile = _profile(data_meta)
        profile["n_matched"] = qres["summary"]["n_matched"]
        profile["pct_matched"] = qres["summary"]["pct_matched"]
        align_file = _save_alignment(key, qres["alignment"], out_dir)
        rec = _unit_record(key, findings, profile,
                           extra={"alignment_summary": qres["summary"],
                                  "alignment_file": os.path.basename(align_file)})
        units.append(rec)
        pairing.append({"key": key,
                        "data": [os.path.basename(p) for p in group],
                        "doc": "questionnaire dictionary"})

    info = {"dict_file": os.path.basename(dict_file),
            "n_vars": qdict["source"]["n_vars"],
            "files": qdict["source"]["path"],
            "n_questionnaires": qdict["source"].get("n_questionnaires"),
            "structure": qdict["source"].get("structure")}
    return {"units": units, "pairing": pairing}, info


def _save_questionnaire_dictionary(qdict, out_dir):
    json_path = os.path.join(out_dir, "Questionnaire_Dictionary.json")
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(qdict, fh, ensure_ascii=False, indent=2)
    md_path = os.path.join(out_dir, "Questionnaire_Dictionary.md")
    with open(md_path, "w", encoding="utf-8") as fh:
        fh.write("# Questionnaire variable dictionary\n\n")
        fh.write(f"Extracted from: {qdict['source']['path']}\n\n")
        fh.write("| Code | Label | Options |\n| --- | --- | --- |\n")
        for v in qdict["variables"]:
            opts = "; ".join(f"{k}={val}" for k, val in v["value_labels"].items())
            fh.write(f"| {v['name']} | {v['label'].replace(chr(124), '/')} | {opts.replace(chr(124), '/')} |\n")
    return json_path


def _save_alignment(key, alignment, out_dir):
    path = os.path.join(out_dir, f"{key}_questionnaire_alignment.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as fh:
        wr = csv.writer(fh)
        wr.writerow(["variable", "status", "q_code", "data_label", "q_label",
                     "data_range", "q_options", "n_valid"])
        for r in alignment:
            wr.writerow([r["variable"], r["status"], r["q_code"] or "",
                         r["data_label"], r.get("q_label", ""),
                         r["data_range"],
                         "; ".join(f"{k}={v}" for k, v in r.get("q_options", {}).items()),
                         r["n_valid"]])
    return path


# --------------------------------------------------------------------------- #
# Tier: scarce (no machine-readable documentation)
# --------------------------------------------------------------------------- #
def _run_scarce(data_groups, equivalence, config, data_meta_cache):
    pairing = []
    units = []
    for key, group in sorted(data_groups.items()):
        data_meta = _data_meta_for_key(key, group, config, data_meta_cache)
        findings = [_finding("data_profile", "(unit)",
                             "data present", "no machine-readable documentation",
                             "flag")]
        rec = _unit_record(key, findings, _profile(data_meta))
        rec["verdict"] = "MANUAL REVIEW"
        units.append(rec)
        pairing.append({"key": key,
                        "data": [os.path.basename(p) for p in group], "doc": ""})
    return {"units": units, "pairing": pairing}



def main():
    ap = argparse.ArgumentParser(description="Run the GLD metadata-comparison review.")
    ap.add_argument("--master-dir", required=True, help="The *_V01_M master folder.")
    ap.add_argument("--out-dir", required=True, help="Output folder for the report.")
    ap.add_argument("--country", required=True)
    ap.add_argument("--year", required=True)
    ap.add_argument("--survey", required=True)
    ap.add_argument("--config", default=None)
    args = ap.parse_args()

    config_path = args.config or os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.default.toml")

    md_path, json_path, overall = run(
        args.master_dir, args.out_dir, args.country, args.year, args.survey, config_path)
    print(f"Overall verdict: {overall}")
    print(f"Report: {md_path}")
    print(f"Sidecar: {json_path}")


if __name__ == "__main__":
    main()




