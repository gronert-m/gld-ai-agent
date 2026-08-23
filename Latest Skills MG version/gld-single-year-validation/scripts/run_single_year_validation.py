from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable

import pandas as pd

from gld_validation import (
    checks_benchmark,
    checks_conservation,
    checks_contract,
    checks_declared,
    checks_distribution,
    checks_missingness,
)
from gld_validation.checks_bivariate import run_bivariate_checks
from gld_validation.checks_external import get_check_events, get_check_failures, run_external_checks
from gld_validation.checks_format import run_format_checks
from gld_validation.checks_identity import run_identity_checks
from gld_validation.checks_contract import run_contract_checks
from gld_validation.checks_logic import run_logic_checks
from gld_validation.checks_wage import run_wage_checks
from gld_validation.checks_weight import run_weight_checks
from gld_validation.external import get_access_events, reset_access_events
from gld_validation.io import derive_run_metadata, ensure_work_folder, find_harmonized_file, read_harmonized_data, resolve_survey_root, survey_prefix
from gld_validation.results import CheckRecord, Issue, build_check_ledger, summarize_run
from gld_validation.schema import load_simple_yaml

CHECK_COLUMNS = ["check_id", "family", "description", "status", "disposition", "variables", "finding_count", "severity", "message", "source", "context_notes", "content_block"]
ISSUE_COLUMNS = ["block", "check_id", "variable", "severity", "message", "observed", "expected", "denominator", "source", "context_notes"]
ACCESS_COLUMNS = ["source", "series", "status", "detail"]

#: The Wave-2 output-side families, in run order. Every one of these modules exposes the
#: SAME three names, which is the shared contract the four owning agents build against:
#:
#:     run_<family>_checks(df, survey_root, metadata, rules) -> list[Issue]
#:     reset_check_events() -> None
#:     get_check_events() -> list[{"check_id": ..., "status": ...}]
#:
#: The family NAME here must equal the ``family`` on that check's rule in
#: validation_rules.json: ``_run_family`` files a crash under this name and
#: ``build_check_ledger`` looks the failure up by the rule's family, so a mismatch would
#: make a crashed check silently report ``passed``.
#: The entry point is named, not bound, so it is resolved at call time and a test that
#: patches the module function actually reaches the runner.
OUTPUT_SIDE_FAMILIES = (
    ("benchmark", checks_benchmark, "run_benchmark_checks"),
    ("conservation", checks_conservation, "run_conservation_checks"),
    ("declared", checks_declared, "run_declared_checks"),
    ("distribution", checks_distribution, "run_distribution_checks"),
    ("missingness", checks_missingness, "run_missingness_checks"),
)

#: Input-side families that ALSO declare ledger statuses for themselves. Same channel as
#: OUTPUT_SIDE_FAMILIES -- reset before the run, merged into ``status_overrides`` after --
#: but these run earlier and take different arguments, so they are listed separately and
#: invoked by their existing calls rather than through the generic loop.
#:
#: C2: ``checks_contract`` is here because ``hours_over_168``'s rule declares
#: ``requires_any: [whours, whours_year]`` while its body needs BOTH halves of a pair. On a
#: survey with ``whours`` and no ``whours_2`` the rule was applicable, produced no finding,
#: and the ledger therefore reported ``passed`` for a body that never executed.
SELF_DECLARING_FAMILIES = (
    ("contract_logic", checks_contract),
)

#: Registered rules whose module has not landed yet. A rule with no module behind it would
#: otherwise be recorded ``passed`` -- claiming a check ran when nothing did -- because the
#: ledger reports ``passed`` for any applicable rule that produced no finding.
#: DELETE the entry when the module joins OUTPUT_SIDE_FAMILIES above.
#:
#: EMPTY IS NOT THE SAME AS GONE. Unpinning a rule is TWO moves: delete the entry here AND
#: make the arriving module declare its own status through ``CheckEvents``. Deleting this
#: entry alone makes the row read ``passed`` -- the exact lie the pin exists to prevent
#: (``results.build_check_ledger:136-138``). ``missingness_profile`` was unpinned that way
#: in Wave 2b: ``checks_missingness`` records ``not_applicable`` for itself. The constant
#: and this docstring stay as the pattern for the next rule registered ahead of its module.
PENDING_MODULES: dict[str, str] = {}


def _atomic_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def _atomic_csv(frame: pd.DataFrame, path: Path) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    frame.to_csv(temporary, index=False)
    temporary.replace(path)


def _frame(rows: list[dict[str, Any]], columns: list[str]) -> pd.DataFrame:
    frame = pd.DataFrame(rows)
    for column in columns:
        if column not in frame.columns:
            frame[column] = pd.Series(dtype="object")
    return frame[columns]


def _load_rules(path: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    return list(payload["rules"]), payload


def _run_family(name: str, function: Callable[[], list[Issue]], issues: list[Issue], failures: dict[str, str]) -> None:
    try:
        issues.extend(function())
    except Exception as exc:
        failures[name] = f"{type(exc).__name__}: {exc}"


def _report_markdown(summary: dict[str, Any], records: list[CheckRecord], issues: list[Issue], access_events: list[dict[str, str]]) -> str:
    metadata = summary.get("metadata", {})
    lines = [
        "# GLD Single-Year Validation Report",
        "",
        "## Run outcome",
        "",
        f"- Status: `{summary['status']}`",
        f"- Advance to Step 6: `{'yes' if summary['advance_to_step_6'] else 'no'}`",
        f"- Content block: `{'yes' if summary.get('content_block') else 'no'}`"
        + (
            f" ({', '.join(summary.get('content_blocking_checks', []))})"
            if summary.get("content_block")
            else ""
        ),
        f"- Survey: `{metadata.get('countrycode')}_{metadata.get('year')}_{metadata.get('survname') or metadata.get('survey')}`",
        f"- Input: `{metadata.get('data_file', 'unavailable')}`",
        f"- Registered checks: {summary['check_count']}",
        f"- Findings: {summary['issue_count']}",
        "",
        "## Check status summary",
        "",
        "| Status | Count |",
        "|---|---:|",
    ]
    for status in ["passed", "flagged", "not_applicable", "not_accessible", "failed"]:
        lines.append(f"| {status} | {summary.get('status_counts', {}).get(status, 0)} |")

    failed = [record for record in records if record.status == "failed"]
    if failed:
        lines.extend(["", "## Execution failures", "", "| Check | Message |", "|---|---|"])
        for record in failed:
            lines.append(f"| `{record.check_id}` | {record.message} |")

    lines.extend(["", "## Analytical findings", ""])
    if not issues:
        lines.append("No analytical findings were recorded.")
    else:
        lines.extend(["| Block | Check | Variable | Severity | Finding |", "|---|---|---|---|---|"])
        for finding in issues:
            message = finding.message.replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {finding.block} | `{finding.check_id}` | `{finding.variable}` | {finding.severity} | {message} |")

    grouped_statistics = [
        finding for finding in issues
        if isinstance(finding.expected, dict)
        and finding.expected.get("medians")
        and finding.expected.get("sample_sizes")
    ]
    if grouped_statistics:
        lines.extend(["", "## Grouped wage statistics", ""])
        for finding in grouped_statistics:
            evidence = finding.expected
            medians = evidence["medians"]
            sample_sizes = evidence["sample_sizes"]
            group_labels = evidence.get("group_labels", {})
            lines.extend([
                f"### `{finding.check_id}`",
                "",
                "| Group | Median hourly wage | Sample size |",
                "|---|---:|---:|",
            ])
            for group, median in medians.items():
                label = group_labels.get(group, group_labels.get(str(group), group))
                sample_size = sample_sizes.get(group, sample_sizes.get(str(group)))
                lines.append(f"| {label} | {float(median):.2f} | {int(sample_size)} |")
            lines.append("")
    inaccessible = [event for event in access_events if event.get("status") == "not_accessible"]
    lines.extend(["", "## External data access", ""])
    if not access_events:
        lines.append("No external source was attempted.")
    elif not inaccessible:
        lines.append("All attempted external series were accessible.")
    else:
        lines.extend(["| Source | Series | Status | Detail |", "|---|---|---|---|"])
        for event in inaccessible:
            detail = event.get("detail", "").replace("|", "\\|").replace("\n", " ")
            lines.append(f"| {event.get('source')} | `{event.get('series')}` | not_accessible | {detail} |")

    lines.extend(["", "## Output inventory", ""])
    for label, path in summary.get("outputs", {}).items():
        lines.append(f"- {label}: `{path}`")
    lines.append("")
    return "\n".join(lines)


def _paths(work: Path, prefix: str) -> dict[str, Path]:
    stem = f"{prefix}_Single_Year_Validation"
    return {
        "checks_csv": work / f"{stem}_Checks.csv",
        "findings_csv": work / f"{stem}_Findings.csv",
        "external_csv": work / f"{stem}_External_Access.csv",
        "workbook": work / f"{stem}.xlsx",
        "summary_json": work / f"{stem}_Summary.json",
        "report_md": work / f"{stem}_Report.md",
    }


def _write_outputs(work: Path, prefix: str, metadata: dict[str, Any], rules_payload: dict[str, Any], rules: list[dict[str, Any]], issues: list[Issue], columns: set[str], failures: dict[str, str], inaccessible: set[str], access_events: list[dict[str, str]], status_overrides: dict[str, str] | None = None) -> tuple[dict[str, Any], list[CheckRecord]]:
    paths = _paths(work, prefix)
    provisional = build_check_ledger(rules, issues, columns, failures, inaccessible, status_overrides)
    findings_df = _frame([item.to_dict() for item in issues], ISSUE_COLUMNS)
    access_df = _frame(access_events, ACCESS_COLUMNS)
    output_failure: str | None = None

    try:
        checks_df = _frame([item.to_dict() for item in provisional], CHECK_COLUMNS)
        temporary = paths["workbook"].with_name(paths["workbook"].stem + ".tmp.xlsx")
        with pd.ExcelWriter(temporary, engine="openpyxl") as writer:
            checks_df.to_excel(writer, index=False, sheet_name="checks")
            findings_df.to_excel(writer, index=False, sheet_name="findings")
            access_df.to_excel(writer, index=False, sheet_name="external_access")
        temporary.replace(paths["workbook"])
    except Exception as exc:
        output_failure = f"{type(exc).__name__}: {exc}"
        failures["output"] = output_failure

    records = build_check_ledger(rules, issues, columns, failures, inaccessible, status_overrides)
    checks_df = _frame([item.to_dict() for item in records], CHECK_COLUMNS)
    _atomic_csv(checks_df, paths["checks_csv"])
    _atomic_csv(findings_df, paths["findings_csv"])
    _atomic_csv(access_df, paths["external_csv"])

    summary = summarize_run(records, issues)
    summary.update({
        "schema_version": "gld-single-year-validation-output-1.0",
        "metadata": metadata,
        "execution_failures": failures,
        "rules_schema_version": rules_payload.get("schema_version"),
        "outputs": {key: str(path) for key, path in paths.items() if key != "workbook" or path.exists()},
    })
    _atomic_text(paths["summary_json"], json.dumps(summary, indent=2, default=str) + "\n")
    _atomic_text(paths["report_md"], _report_markdown(summary, records, issues, access_events))
    return summary, records


def run(args: argparse.Namespace) -> dict[str, Any]:
    survey_root = resolve_survey_root(args.survey_root)
    work = ensure_work_folder(survey_root)
    rules, rules_payload = _load_rules(Path(args.rules).resolve())
    failures: dict[str, str] = {}
    issues: list[Issue] = []
    metadata: dict[str, Any] = {"survey_root": str(survey_root), "folder_name": survey_root.name}
    columns: set[str] = set()
    schema: dict[str, Any] = {}
    df = pd.DataFrame()
    data_file: Path | None = None

    try:
        schema = load_simple_yaml(Path(args.schema).resolve())
        data_file = find_harmonized_file(survey_root)
        df = read_harmonized_data(data_file)
        columns = set(df.columns)
        metadata = derive_run_metadata(df, survey_root, data_file)
    except Exception as exc:
        failures["input"] = f"{type(exc).__name__}: {exc}"
        # Every registered family, including the ones whose module has not landed yet, so
        # an input-contract failure marks their checks NOT EXECUTED rather than passed.
        for family in ["weight", "identity", "format", "logic", "contract_logic", "bivariate", "wage",
                       "benchmark", "conservation", "declared", "distribution", "missingness", "external"]:
            failures[family] = "Not executed because the input contract failed."

    prefix = survey_prefix(metadata, survey_root)
    access_events: list[dict[str, str]] = []
    inaccessible: set[str] = set()
    status_overrides: dict[str, str] = dict(PENDING_MODULES)

    if not failures:
        assert data_file is not None
        # The weight family runs FIRST and depends on nothing but ``df``. It is
        # deliberately not part of the external family: ``run_external_checks`` returns []
        # when countrycode or year is missing, before it reaches any of its own data
        # integrity slots, so a guard placed there is skipped on exactly the malformed
        # surveys that need it most.
        for _family, module in SELF_DECLARING_FAMILIES:
            module.reset_check_events()
        _run_family("weight", lambda: run_weight_checks(df), issues, failures)
        _run_family("identity", lambda: run_identity_checks(df, survey_root, data_file), issues, failures)
        _run_family("format", lambda: run_format_checks(df, schema), issues, failures)
        _run_family("logic", lambda: run_logic_checks(df), issues, failures)
        _run_family("contract_logic", lambda: run_contract_checks(df, schema), issues, failures)
        _run_family("bivariate", lambda: run_bivariate_checks(df), issues, failures)
        _run_family("wage", lambda: run_wage_checks(df), issues, failures)
        reset_access_events()
        # The Wave-2 output-side families compare the finished data against artifacts from
        # EARLIER in the same run, which is the only way to catch a dataset that is
        # internally consistent and still wrong. They run AFTER reset_access_events() so
        # the benchmark family's external access attempts survive into the External Access
        # CSV, and BEFORE the external family so they never depend on network state.
        for _, module, _entry in OUTPUT_SIDE_FAMILIES:
            module.reset_check_events()
        for family, module, entry in OUTPUT_SIDE_FAMILIES:
            _run_family(
                family,
                lambda module=module, entry=entry: getattr(module, entry)(
                    df, survey_root, metadata, rules
                ),
                issues,
                failures,
            )
        _run_family("external", lambda: run_external_checks(df, metadata), issues, failures)
        failures.update(get_check_failures())
        access_events = get_access_events()
        status_overrides.update({
            str(event["check_id"]): str(event["status"])
            for event in get_check_events()
        })
        for _, module, _entry in OUTPUT_SIDE_FAMILIES:
            status_overrides.update({
                str(event["check_id"]): str(event["status"])
                for event in module.get_check_events()
            })
        # C2. Same channel, same precedence: ``status_overrides`` is consulted only after a
        # real crash and a real finding have been ruled out, so a self-declared
        # ``not_applicable`` can never mask a flag or a failure
        # (``results.build_check_ledger:114-124``).
        for _family, module in SELF_DECLARING_FAMILIES:
            status_overrides.update({
                str(event["check_id"]): str(event["status"])
                for event in module.get_check_events()
            })

    applicability_columns = set(columns)
    if metadata.get("countrycode") is None:
        applicability_columns.discard("countrycode")
    if metadata.get("year") is None:
        applicability_columns.discard("year")

    summary, _ = _write_outputs(work, prefix, metadata, rules_payload, rules, issues, applicability_columns, failures, inaccessible, access_events, status_overrides)
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run GLD single-year harmonized validation.")
    root = Path(__file__).resolve().parents[1]
    parser.add_argument("--survey-root", required=True, help="Path to CCC_YYYY_SURVEY_V##_M_V##_A_GLD folder.")
    parser.add_argument("--schema", default=str(Path(__file__).resolve().parents[2] / "gld-schema" / "gld_schema_seed.yaml"), help="Path to the canonical GLD schema.")
    parser.add_argument("--rules", default=str(root / "references" / "validation_rules.json"), help="Path to the Step 5 validation registry.")
    return parser


def main() -> None:
    summary = run(build_parser().parse_args())
    print(json.dumps(summary, indent=2))
    # Exit 2 covers BOTH an execution failure and a content block. It stays 2 on purpose:
    # the pipeline runner accepts only {0, 2} from this step, so a new exit code would be
    # re-labelled as a subprocess failure -- an execution fault -- which is exactly the
    # mislabel the content-block channel exists to prevent.
    if summary.get("execution_failed") or summary.get("content_block"):
        raise SystemExit(2)


if __name__ == "__main__":
    main()

