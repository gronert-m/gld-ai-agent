"""Free installation checks and the short first-run setup interview."""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "Codes/readiness"))
from gld import COMMANDS
import gld_settings

MODULES = ["openai", "pandas", "numpy", "pyreadstat", "jsonschema", "pypdf", "yaml",
           "docx", "rich", "openpyxl", "xlrd", "chardet", "charset_normalizer",
           "pytest", "azure.identity", "reportlab", "nesstar_converter"]


def package_checks():
    from packaging.requirements import Requirement
    problems, versions = [], {}
    for line in (HERE / "requirements.lock").read_text().splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        req = Requirement(line)
        if req.marker and not req.marker.evaluate():
            continue
        try:
            distribution = importlib.metadata.distribution(req.name)
            versions[req.name] = distribution.version
            if distribution.version not in req.specifier:
                problems.append(f"{req.name} has the wrong version")
            if not Path(distribution.locate_file("")).resolve().is_relative_to(Path(sys.prefix).resolve()):
                problems.append(f"{req.name} is inherited rather than installed in GLD")
            for dependency in distribution.requires or []:
                dependency = Requirement(dependency)
                if dependency.marker and not dependency.marker.evaluate({"extra": ""}):
                    continue
                if importlib.metadata.version(dependency.name) not in dependency.specifier:
                    problems.append(f"{req.name} has an incompatible dependency: {dependency.name}")
        except importlib.metadata.PackageNotFoundError:
            problems.append(f"{req.name} or one of its dependencies is missing")
    for name in MODULES + (["win32com.client"] if os.name == "nt" else []):
        try:
            importlib.import_module(name)
        except Exception as exc:
            problems.append(f"{name} cannot import ({type(exc).__name__})")
    try:
        versions["itsai (IT-managed)"] = importlib.metadata.version("itsai")
    except importlib.metadata.PackageNotFoundError:
        versions["itsai (IT-managed)"] = "not installed as a named distribution"
    return problems, versions


def smoke():
    problems, versions = package_checks()
    for command, relative in COMMANDS.items():
        try:
            done = subprocess.run([sys.executable, str(REPO / relative), "--help"],
                                  cwd=REPO, capture_output=True, stdin=subprocess.DEVNULL,
                                  timeout=60)
            if done.returncode:
                problems.append(f"{command} --help failed (exit {done.returncode})")
        except (OSError, subprocess.TimeoutExpired):
            problems.append(f"{command} --help could not finish")
    try:
        from jsonschema import Draft7Validator
        for folder in ("contract schema", "output schema"):
            paths = list((REPO / "Environment Prepping/GLD Schema" / folder).glob("*.json"))
            if not paths:
                problems.append(folder + " is absent")
            for path in paths:
                Draft7Validator.check_schema(json.loads(path.read_text(encoding="utf-8")))
    except Exception as exc:
        problems.append(f"Bundled schema check failed ({type(exc).__name__})")
    try:
        sys.path.insert(0, str(REPO / "Codes/harmonization"))
        import schema_catalog
        sources = json.loads((schema_catalog.ROOT / "schema-sources.json").read_text(encoding="utf-8"))
        for variable in sources["files"]:
            schema_catalog.load_guidance(variable, sources)
        templates = list((REPO / "Codes/harmonization/templates").glob("*.do"))
        if not templates:
            problems.append("The Stata template is absent")
        for name in ("Where is this data from - ReadMe.txt", "gffs_folder_schema.yaml"):
            if not (REPO / "Environment Prepping" / name).is_file():
                problems.append("A readiness reference file is absent: " + name)
    except Exception as exc:
        problems.append(f"Bundled guidance check failed ({type(exc).__name__})")
    return {"problems": problems, "versions": versions,
            "python": sys.version.split()[0], "model_calls": 0}


def settings():
    problems = []
    if not gld_settings.get("WB_TEAM_NAME") and not gld_settings.get("MAI_TEAM_NAME"):
        problems.append("Set the gateway team with gld configure.")
    stata = gld_settings.get("STATA_EXE")
    if not stata or not Path(stata).is_file():
        problems.append("Set the Stata executable with gld configure.")
    method = gld_settings.get("WB_AUTH_METHOD", "desktop")
    if method == "app":
        import wb_auth
        problems.extend(wb_auth.app_problems())
    elif method == "desktop":
        try:
            from itsai.platform.authentication import DesktopToken  # noqa: F401
        except Exception:
            problems.append("IT must make itsai available to the Python used for installation, or configure App sign-in.")
    else:
        problems.append("The gateway sign-in must be app or desktop; run gld configure.")
    return {"problems": problems, "model_calls": 0}


def configure(interactive=True, edit=False):
    values = {}

    def missing(key, question, default=""):
        current = gld_settings.get(key)
        if current and not edit:
            return
        default = current or default
        answer = input(f"{question} [{default}]: ").strip() if interactive else ""
        if answer or default:
            values[key] = answer or default

    print("GLD setup. " + ("Change a value, or press Enter to keep it. " if edit else
                           "Existing personal settings are kept. ") + "No paid calls.")
    if edit or (not gld_settings.get("WB_TEAM_NAME") and not gld_settings.get("MAI_TEAM_NAME")):
        missing("WB_TEAM_NAME", "Your bank gateway team")
    stata = gld_settings.get("STATA_EXE")
    if edit or not stata or not Path(stata).is_file():
        detected = stata if stata and Path(stata).is_file() else gld_settings.find_stata()
        answer = input(f"Stata executable [{detected}]: ").strip() if interactive else ""
        if answer or detected:
            values["STATA_EXE"] = (answer or detected).strip('"')
    missing("WB_AUTH_METHOD", "Gateway sign-in: desktop or app", "desktop")
    if "WB_AUTH_METHOD" in values:
        normalized = gld_settings.METHOD_WORDS.get(values["WB_AUTH_METHOD"].lower())
        if normalized:
            values["WB_AUTH_METHOD"] = normalized
        else:
            print("Gateway sign-in must be desktop or app. The previous setting is kept.")
            values.pop("WB_AUTH_METHOD")
    method = values.get("WB_AUTH_METHOD", gld_settings.get("WB_AUTH_METHOD", "desktop"))
    if method == "app":
        missing("WB_AUTH_SCOPE", "App gateway scope")
        default_file = gld_settings.config_path().parent / "credentials.env"
        if not default_file.is_file() and not all(os.environ.get(n) for n in (
                "AZURE_TENANT_ID", "AZURE_CLIENT_ID", "AZURE_CLIENT_SECRET")):
            missing("WB_CREDENTIALS_FILE", "Path to your existing App credentials file", str(default_file))
    if edit:
        missing("MAIFACTORY_MODEL", "Gateway model", "gpt-5.6-sol")
    elif not gld_settings.get("MAIFACTORY_MODEL"):
        values["MAIFACTORY_MODEL"] = "gpt-5.6-sol"
    if values:
        gld_settings.save(values)
    result = settings()
    for problem in result["problems"]:
        print("Needs setup: " + problem)
    print("Commands installed. " + ("Complete the setup above before a survey run." if result["problems"] else
                                    "Local setup is ready; gateway access is checked at first use."))
    return 2 if result["problems"] else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--smoke", action="store_true")
    group.add_argument("--settings", action="store_true")
    group.add_argument("--configure", action="store_true")
    parser.add_argument("--non-interactive", action="store_true")
    parser.add_argument("--edit", action="store_true")
    args = parser.parse_args()
    if args.configure:
        raise SystemExit(configure(not args.non_interactive, args.edit))
    print(json.dumps(smoke() if args.smoke else settings()))
