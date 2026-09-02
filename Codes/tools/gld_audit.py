from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from gld_folders import (
    HARM_NAME,
    SurveyFolder,
    discover_surveys,
    matching_master,
    survey_context,
    unrecognised_children,
)
from safety import is_inside_workspace, resolve_inside_workspace
from stata_analysis import (
    analyze_stata_variable,
    find_hardcoded_paths,
    find_marker_problems,
    find_unresolved_placeholders,
    iter_stata_code_lines,
    read_do_file,
)


DEFAULT_CHECKS = (
    "folder_structure",
    "naming",
    "documentation",
    "variable_coding",
    "template_compliance",
    "hardcoded_paths",
    "classification_coding",
)
ALLOWED_CHECKS = frozenset(DEFAULT_CHECKS)


def run_gld_audit(
    *,
    workspace: Path,
    root: str = ".",
    checks: list[str] | None = None,
    variables: list[str] | None = None,
    max_surveys: int = 1_000,
    max_issues: int = 2_000,
    max_reports: int = 100,
) -> dict[str, Any]:
    """Run named, deterministic checks across GLD survey folders."""

    workspace = Path(workspace).resolve()
    selected = list(dict.fromkeys(checks or DEFAULT_CHECKS))
    unknown = sorted(set(selected) - ALLOWED_CHECKS)
    if unknown:
        raise ValueError(f"Unknown GLD checks: {unknown}")
    _validate_limit(max_surveys, 10_000, "max_surveys")
    _validate_limit(max_issues, 20_000, "max_issues")
    _validate_limit(max_reports, 10_000, "max_reports")
    variables = variables or ["weight"]

    audit_root = resolve_inside_workspace(workspace, root)
    if not audit_root.exists():
        raise FileNotFoundError(f"GLD root does not exist: {root}")
    if not audit_root.is_dir():
        raise NotADirectoryError(f"GLD root is not a directory: {root}")

    surveys, surveys_truncated = discover_surveys(audit_root, max_surveys)
    issues: list[dict[str, Any]] = []
    variable_reports: list[dict[str, Any]] = []
    classification_reports: list[dict[str, Any]] = []

    for survey in surveys:
        do_files = _survey_do_files(survey, workspace)
        if "folder_structure" in selected:
            issues.extend(_check_folder_structure(survey, workspace))
        if "naming" in selected:
            issues.extend(_check_naming(survey, workspace))
        if "documentation" in selected:
            issues.extend(_check_documentation(survey, workspace))
        if "variable_coding" in selected:
            reports = _variable_reports(do_files, variables, workspace)
            variable_reports.extend(reports)
            issues.extend(_variable_issues(reports))
        if "template_compliance" in selected:
            for do_file in do_files:
                issues.extend(_check_template(do_file, survey, workspace))
        if "hardcoded_paths" in selected:
            for do_file in do_files:
                issues.extend(_check_paths(do_file, survey, workspace))
        if "classification_coding" in selected:
            for do_file in do_files:
                report, report_issues = _classification_report(
                    do_file,
                    survey,
                    workspace,
                )
                classification_reports.append(report)
                issues.extend(report_issues)

    if not surveys:
        issues.append(
            _issue(
                check="folder_structure",
                severity="warning",
                code="no_survey_folders",
                survey=None,
                path=_relative(audit_root, workspace),
                message="No COUNTRY_YEAR_SURVEY folders with GLD child folders were found.",
            )
        )

    issues_truncated = len(issues) > max_issues
    reports_truncated = (
        max(len(variable_reports), len(classification_reports)) > max_reports
    )
    severity_counts = Counter(issue["severity"] for issue in issues)
    # The totals come before the lists so they survive when the registry cuts
    # a long result, and they count every issue found, not only the kept ones.
    return {
        "ok": True,
        "root": _relative(audit_root, workspace),
        "checks": selected,
        "surveys_scanned": len(surveys),
        "surveys_truncated": surveys_truncated,
        "summary": {
            "errors": severity_counts["error"],
            "warnings": severity_counts["warning"],
            "info": severity_counts["info"],
        },
        "issues_found": len(issues),
        "issues_truncated": issues_truncated,
        "reports_truncated": reports_truncated,
        "issues": issues[:max_issues],
        "variable_coding": variable_reports[:max_reports],
        "classification_coding": classification_reports[:max_reports],
    }


def audit_gld_variable_coding(
    *,
    workspace: Path,
    root: str = ".",
    variable: str,
    max_files: int = 2_000,
) -> dict[str, Any]:
    """Trace how a GLD variable is coded across harmonization do-files."""

    workspace = Path(workspace).resolve()
    _validate_limit(max_files, 20_000, "max_files")
    target = resolve_inside_workspace(workspace, root)
    do_files, truncated = _find_do_files(target, max_files, workspace)
    reports = _variable_reports(do_files, [variable], workspace)
    counts = Counter(report["status"] for report in reports)
    return {
        "ok": True,
        "root": _relative(target, workspace),
        "variable": variable,
        "files_scanned": len(do_files),
        "truncated": truncated,
        "summary": dict(sorted(counts.items())),
        "results": reports,
    }


def _check_folder_structure(
    survey: SurveyFolder,
    workspace: Path,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    if not survey.masters:
        issues.append(
            _survey_issue(
                "folder_structure",
                "error",
                "missing_master_folder",
                survey,
                survey.path,
                "Survey has no COUNTRY_YEAR_SURVEY_V##_M folder.",
                workspace,
            )
        )
    if not survey.harmonized:
        issues.append(
            _survey_issue(
                "folder_structure",
                "error",
                "missing_harmonized_folder",
                survey,
                survey.path,
                "Survey has no COUNTRY_YEAR_SURVEY_V##_M_V##_A_GLD folder.",
                workspace,
            )
        )

    raw_required = (
        "Data/Original",
        "Data/Stata",
        "Doc/Questionnaires",
        "Doc/Technical",
        "Programs",
    )
    harm_required = (
        "Data/Harmonized",
        "Data/Additional Data",
        "Doc/Questionnaires",
        "Doc/Technical",
        "Programs",
        "Work",
    )
    for master in survey.masters:
        issues.extend(_missing_directories(master, raw_required, survey, workspace))
        if (master / "Work").exists():
            issues.append(
                _survey_issue(
                    "folder_structure",
                    "warning",
                    "raw_work_folder",
                    survey,
                    master / "Work",
                    "The raw _M folder should not contain Work/.",
                    workspace,
                )
            )
    for harmonized in survey.harmonized:
        issues.extend(_missing_directories(harmonized, harm_required, survey, workspace))
    for child in unrecognised_children(survey):
        issues.append(
            _survey_issue(
                "folder_structure",
                "warning",
                "unrecognised_gld_child",
                survey,
                child,
                "Folder looks like a GLD child but does not follow _V##_M or "
                "_V##_M_V##_A_GLD, so the checks skip it.",
                workspace,
            )
        )
    return issues


def _missing_directories(
    base: Path,
    required: tuple[str, ...],
    survey: SurveyFolder,
    workspace: Path,
) -> list[dict[str, Any]]:
    return [
        _survey_issue(
            "folder_structure",
            "error",
            "missing_directory",
            survey,
            base / relative,
            f"Required GLD directory is missing: {relative}",
            workspace,
        )
        for relative in required
        if not _is_dir_inside(base / relative, workspace)
    ]


def _check_naming(survey: SurveyFolder, workspace: Path) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    if survey.country != survey.country.upper():
        issues.append(
            _survey_issue(
                "naming",
                "warning",
                "country_not_uppercase",
                survey,
                survey.path,
                "The country token should normally use uppercase ISO3 casing.",
                workspace,
            )
        )
    for harmonized in survey.harmonized:
        programs = harmonized / "Programs"
        if _is_dir_inside(programs, workspace):
            do_files = _files_inside(programs.glob("*.do"), workspace)
            if not do_files:
                issues.append(
                    _survey_issue(
                        "naming",
                        "warning",
                        "missing_harmonization_do_file",
                        survey,
                        programs,
                        "No harmonization do-file was found in Programs/.",
                        workspace,
                    )
                )
            expected = {f"{harmonized.name}.do", f"{harmonized.name}_ALL.do"}
            for do_file in do_files:
                if do_file.name not in expected:
                    issues.append(
                        _survey_issue(
                            "naming",
                            "warning",
                            "unexpected_do_file_name",
                            survey,
                            do_file,
                            f"Expected one of: {sorted(expected)}",
                            workspace,
                        )
                    )
        outputs = harmonized / "Data" / "Harmonized"
        if _is_dir_inside(outputs, workspace):
            expected_output = f"{harmonized.name}_ALL.dta"
            for output in _files_inside(outputs.glob("*.dta"), workspace):
                if output.name != expected_output:
                    issues.append(
                        _survey_issue(
                            "naming",
                            "warning",
                            "unexpected_output_name",
                            survey,
                            output,
                            f"Expected harmonized output name: {expected_output}",
                            workspace,
                        )
                    )
    return issues


def _check_documentation(
    survey: SurveyFolder,
    workspace: Path,
) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for folder in (*survey.masters, *survey.harmonized):
        technical = folder / "Doc" / "Technical"
        readmes = (
            _files_inside(
                technical.glob("Where is this data from - ReadMe.txt"), workspace
            )
            if _is_dir_inside(technical, workspace)
            else []
        )
        if len(readmes) != 1:
            issues.append(
                _survey_issue(
                    "documentation",
                    "error",
                    "provenance_readme_count",
                    survey,
                    technical,
                    f"Expected exactly one provenance readme; found {len(readmes)}.",
                    workspace,
                )
            )

    for harmonized in survey.harmonized:
        master = matching_master(harmonized, survey.masters)
        if master is None:
            continue
        for relative, code in (
            (Path("Doc/Questionnaires"), "questionnaire_document_mismatch"),
            (Path("Doc/Technical"), "technical_document_mismatch"),
        ):
            raw_files = _relative_file_set(master / relative, workspace)
            harmonized_files = _relative_file_set(harmonized / relative, workspace)
            missing = sorted(raw_files - harmonized_files)
            if missing:
                issues.append(
                    _survey_issue(
                        "documentation",
                        "warning",
                        code,
                        survey,
                        harmonized / relative,
                        "Documents from the raw Doc tree are missing in the harmonized copy.",
                        workspace,
                        evidence=missing[:100],
                    )
                )
        questionnaire_dir = master / "Doc" / "Questionnaires"
        if _is_dir_inside(questionnaire_dir, workspace) and not any(
            questionnaire_dir.iterdir()
        ):
            issues.append(
                _survey_issue(
                    "documentation",
                    "warning",
                    "empty_questionnaire_folder",
                    survey,
                    questionnaire_dir,
                    "The raw questionnaire folder is empty.",
                    workspace,
                )
            )
    return issues


def _variable_reports(
    do_files: list[Path],
    variables: list[str],
    workspace: Path,
) -> list[dict[str, Any]]:
    reports: list[dict[str, Any]] = []
    for do_file in do_files:
        text = read_do_file(do_file)
        survey = survey_context(do_file)
        for variable in variables:
            report = analyze_stata_variable(text, variable)
            report.update(
                {
                    "survey": survey,
                    "do_file": _relative(do_file, workspace),
                }
            )
            reports.append(report)
    return reports


def _variable_issues(reports: list[dict[str, Any]]) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    for report in reports:
        status = report["status"]
        if status in {"missing", "placeholder_only", "referenced_only"}:
            issues.append(
                _issue(
                    check="variable_coding",
                    severity="warning",
                    code=f"variable_{status}",
                    survey=report["survey"],
                    path=report["do_file"],
                    message=f"{report['variable']} status: {status}.",
                    evidence=report["operations"],
                )
            )
        if report["coding_outside_marker_lines"]:
            issues.append(
                _issue(
                    check="variable_coding",
                    severity="warning",
                    code="coding_outside_marker",
                    survey=report["survey"],
                    path=report["do_file"],
                    message=f"{report['variable']} is assigned outside its GLD marker block.",
                    evidence=report["coding_outside_marker_lines"],
                )
            )
    return issues


def _check_template(
    do_file: Path,
    survey: SurveyFolder,
    workspace: Path,
) -> list[dict[str, Any]]:
    text = read_do_file(do_file)
    issues: list[dict[str, Any]] = []
    marker_problems = find_marker_problems(text)
    if marker_problems:
        issues.append(
            _survey_issue(
                "template_compliance",
                "error",
                "marker_mismatch",
                survey,
                do_file,
                "GLD marker blocks are missing, unclosed, or mismatched.",
                workspace,
                evidence=marker_problems[:100],
            )
        )
    placeholders = find_unresolved_placeholders(text)
    if placeholders:
        issues.append(
            _survey_issue(
                "template_compliance",
                "warning",
                "unresolved_placeholder",
                survey,
                do_file,
                "The do-file contains unresolved template placeholders.",
                workspace,
                evidence=placeholders[:100],
            )
        )
    code = [line for _, line in iter_stata_code_lines(text) if line]
    if not any(re.match(r"^\s*save\b", line, re.IGNORECASE) for line in code):
        issues.append(
            _survey_issue(
                "template_compliance",
                "warning",
                "missing_save",
                survey,
                do_file,
                "No executable final save command was found.",
                workspace,
            )
        )
    return issues


def _check_paths(
    do_file: Path,
    survey: SurveyFolder,
    workspace: Path,
) -> list[dict[str, Any]]:
    matches = find_hardcoded_paths(read_do_file(do_file))
    if not matches:
        return []
    return [
        _survey_issue(
            "hardcoded_paths",
            "error",
            "machine_specific_path",
            survey,
            do_file,
            "Machine-specific path found; final GLD do-files should use the canonical server locals.",
            workspace,
            evidence=matches[:100],
        )
    ]


def _classification_report(
    do_file: Path,
    survey: SurveyFolder,
    workspace: Path,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    text = read_do_file(do_file)
    variables = {
        name: analyze_stata_variable(text, name)
        for name in (
            "isic_version",
            "industrycat_isic",
            "industrycat10",
            "isco_version",
            "occup_isco",
        )
    }
    executable = "\n".join(line for _, line in iter_stata_code_lines(text) if line)
    isic_version = _literal_assignment(executable, "isic_version")
    isco_version = _literal_assignment(executable, "isco_version")
    features = {
        "isic_zero_padding_present": bool(re.search(r"%04\.0f", executable)),
        "isic_two_digit_fallback_present": bool(
            re.search(r"industrycat_isic\s*=.*(?:substr\(.+?,\s*1\s*,\s*2\)|first2).*[\"']00[\"']", executable, re.I)
        ),
        "industry_employed_restriction": bool(
            re.search(r"replace\s+industrycat_isic\s*=\s*[\"']{2}\s+if\s+lstatus\s*!=\s*1", executable, re.I)
        ),
        "industrycat10_uses_industrycat_isic": bool(
            re.search(r"industrycat10\s*=.*industrycat_isic|substr\(\s*industrycat_isic", executable, re.I)
        ),
        "isco_trailing_zero_candidate_present": bool(
            re.search(r"occup_isco\s*=.*[\"']0{1,2}[\"']", executable, re.I)
        ),
        "occupation_employed_restriction": bool(
            re.search(r"replace\s+occup_isco\s*=\s*[\"']{2}\s+if\s+lstatus\s*!=\s*1", executable, re.I)
        ),
    }
    report = {
        "survey": survey.base,
        "do_file": _relative(do_file, workspace),
        "isic_version_value": isic_version,
        "isco_version_value": isco_version,
        "variables": variables,
        "features": features,
        "scope_note": (
            "This is a static code review. Version choice and detailed-code validity "
            "still require the helper-universe match sweep and source documentation."
        ),
    }

    issues: list[dict[str, Any]] = []
    for version_variable, value, allowed in (
        (
            "isic_version",
            isic_version,
            {"isic_2", "isic_3", "isic_3_1", "isic_4"},
        ),
        (
            "isco_version",
            isco_version,
            {"isco_1968", "isco_1988", "isco_2008"},
        ),
    ):
        status = variables[version_variable]["status"]
        if status in {"missing", "placeholder_only", "referenced_only"}:
            issues.append(
                _survey_issue(
                    "classification_coding",
                    "warning",
                    f"{version_variable}_{status}",
                    survey,
                    do_file,
                    f"{version_variable} status: {status}.",
                    workspace,
                )
            )
        elif value and value.lower() not in allowed:
            issues.append(
                _survey_issue(
                    "classification_coding",
                    "warning",
                    f"invalid_{version_variable}",
                    survey,
                    do_file,
                    f"Unexpected {version_variable} value: {value}",
                    workspace,
                )
            )
    for variable in ("industrycat_isic", "occup_isco"):
        result = variables[variable]
        if result["status"] in {"placeholder_only", "referenced_only"}:
            issues.append(
                _survey_issue(
                    "classification_coding",
                    "warning",
                    f"{variable}_{result['status']}",
                    survey,
                    do_file,
                    f"{variable} status: {result['status']}.",
                    workspace,
                    evidence=result["operations"],
                )
            )
        if result["coding_outside_marker_lines"]:
            issues.append(
                _survey_issue(
                    "classification_coding",
                    "warning",
                    "classification_outside_marker",
                    survey,
                    do_file,
                    f"{variable} is assigned outside its GLD marker block.",
                    workspace,
                    evidence=result["coding_outside_marker_lines"],
                )
            )
    return report, issues


def _find_do_files(
    root: Path,
    max_files: int,
    workspace: Path,
) -> tuple[list[Path], bool]:
    if root.is_file():
        if root.suffix.lower() != ".do":
            raise ValueError("root must be a directory or a .do file")
        return [root], False
    candidates = _files_inside(root.rglob("*.do"), workspace)
    # Prefer do-files under a harmonized folder, by the same name rule
    # discover_surveys applies. With none, every do-file under root is scanned.
    harmonization = [
        path
        for path in candidates
        if "Programs" in path.parts and any(HARM_NAME.match(part) for part in path.parts)
    ]
    selected = harmonization or candidates
    return selected[:max_files], len(selected) > max_files


def _survey_do_files(survey: SurveyFolder, workspace: Path) -> list[Path]:
    return sorted(
        path
        for harmonized in survey.harmonized
        for path in _files_inside((harmonized / "Programs").glob("*.do"), workspace)
    )


def _relative_file_set(path: Path, workspace: Path) -> set[str]:
    if not _is_dir_inside(path, workspace):
        return set()
    return {
        file.relative_to(path).as_posix()
        for file in _files_inside(path.rglob("*"), workspace)
    }


def _is_dir_inside(path: Path, workspace: Path) -> bool:
    """A folder the audit may look into: a directory whose real location is
    under the workspace. A symlink that points outside counts as absent."""
    return path.is_dir() and is_inside_workspace(path, workspace)


def _files_inside(paths: Iterable[Path], workspace: Path) -> list[Path]:
    """The regular files among ``paths`` whose real location is under the
    workspace, sorted. This is the one filter every walk goes through."""
    return sorted(
        path
        for path in paths
        if path.is_file() and is_inside_workspace(path, workspace)
    )


def _literal_assignment(text: str, variable: str) -> str | None:
    match = re.search(
        rf"(?:gen(?:erate)?|replace)\s+(?:str\w*\s+)?{re.escape(variable)}\s*=\s*[\"']([^\"']+)[\"']",
        text,
        re.IGNORECASE,
    )
    return match.group(1).strip() if match else None


def _survey_issue(
    check: str,
    severity: str,
    code: str,
    survey: SurveyFolder,
    path: Path,
    message: str,
    workspace: Path,
    evidence: Any = None,
) -> dict[str, Any]:
    return _issue(
        check=check,
        severity=severity,
        code=code,
        survey=survey.base,
        path=_relative(path, workspace),
        message=message,
        evidence=evidence,
    )


def _issue(
    *,
    check: str,
    severity: str,
    code: str,
    survey: str | None,
    path: str,
    message: str,
    evidence: Any = None,
) -> dict[str, Any]:
    issue = {
        "check": check,
        "severity": severity,
        "code": code,
        "survey": survey,
        "path": path,
        "message": message,
    }
    if evidence:
        issue["evidence"] = evidence
    return issue


def _relative(path: Path, workspace: Path) -> str:
    """Name a path for the report by where it sits under the workspace.

    The lexical location is tried first, so a symlink is named by its own
    position and never by its target. A path outside the workspace by both
    measures is refused, and the refusal carries no path.
    """
    for candidate in (path, path.resolve()):
        try:
            return candidate.relative_to(workspace).as_posix()
        except ValueError:
            continue
    raise ValueError(
        "A scanned path sits outside the workspace; the audit refuses to report it."
    )


def _validate_limit(value: int, maximum: int, name: str) -> None:
    if value < 1 or value > maximum:
        raise ValueError(f"{name} must be between 1 and {maximum}")
