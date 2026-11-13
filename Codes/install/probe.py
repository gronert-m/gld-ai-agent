"""Free installation checks and the short first-run setup interview."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import importlib
import importlib.metadata
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import uuid

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO / "Codes/readiness"))
from gld import COMMANDS
import gld_settings

MODULES = ["openai", "pandas", "numpy", "pyreadstat", "jsonschema", "pypdf", "yaml",
           "docx", "rich", "openpyxl", "xlrd", "chardet", "charset_normalizer",
           "pytest", "azure.identity", "reportlab", "nesstar_converter",
           "prompt_toolkit", "fastapi", "uvicorn", "statsmodels.api", "scipy",
           "sklearn", "matplotlib", "duckdb"]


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


@contextmanager
def _runtime_modules(repo):
    """Load this release's readers without reusing a different tree's cache."""
    repo = Path(repo).resolve()
    previous_modules = set(sys.modules)
    name = "_gld_runtime_probe_" + uuid.uuid4().hex
    package = types.ModuleType(name)
    package.__path__ = [str(repo)]
    sys.modules[name] = package
    previous_path = sys.path[:]
    # Older tool modules use sibling imports. The classifier and template
    # loaders use the private package so another module named contracts (or
    # another checkout's cached tables) cannot satisfy this release's check.
    sys.path[:0] = [str(repo / "Codes/tools"), str(repo / "Codes/readiness")]
    try:
        yield lambda relative: importlib.import_module(name + "." + relative)
    finally:
        sys.path[:] = previous_path
        for key, module in list(sys.modules.items()):
            path = getattr(module, "__file__", None)
            local_import = (key not in previous_modules and path
                            and Path(path).resolve().is_relative_to(repo))
            if local_import or key == name or key.startswith(name + "."):
                del sys.modules[key]


def _document_assets(repo, load, failed):
    """Exercise live document-classifier startup without building a transport.

    Fixture mode skips prompt attribution, so command help and fixture tests
    cannot detect a release missing the prompt-version ledger. Use the same
    live config loader and prompt renderer as a survey run, with only a
    synthetic file context and a zero-call budget.
    """
    try:
        config_module = load("Codes.docreview.classifier_config")
        contracts_module = load("Codes.docreview.contracts")
        model_module = load("Codes.docreview.model_adapter")
    except Exception as exc:
        failed("Document classifier imports", exc)
        return

    config = contracts = None
    try:
        with tempfile.TemporaryDirectory(prefix="gld-runtime-probe-") as scratch:
            path = Path(scratch) / "classifier.yaml"
            # JSON is also valid YAML and safely quotes paths on Windows.
            path.write_text(json.dumps({
                "mode": "live",
                "prompt": {"path": str(repo / "Codes/docreview/classifier_prompt.txt")},
                "model": {"provider": "wb_gateway"},
            }), encoding="utf-8")
            config = config_module.load_classifier_config(path)
    except Exception as exc:
        failed("Document classifier live configuration", exc)
    try:
        contracts = contracts_module.load_contracts(repo / "Environment Prepping")
    except Exception as exc:
        failed("Document classifier contracts", exc)
    if config is not None and contracts is not None:
        try:
            # The base adapter has no live transport. Never use the gateway
            # adapter, response provider or classify() in this local check.
            adapter = model_module.ModelAdapter(config, contracts, budget=model_module.CallBudget(0))
            stable, context = adapter.render_prompt({
                "current_file_name": "installation-check.txt", "extension": ".txt",
                "readability_status": "readable", "handover_mode": "text",
                "survey_identifier_determined": False,
            })
            if not stable.strip() or not context.strip():
                raise ValueError("the rendered classifier prompt is empty")
        except Exception as exc:
            failed("Document classifier prompt rendering", exc)


def runtime_assets(repo=None):
    """Read bundled runtime resources using production loaders; never call a model."""
    repo = Path(repo if repo is not None else REPO).resolve()
    problems = []

    def failed(stage, exc):
        detail = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
        problems.append(f"{stage} failed ({type(exc).__name__}): {detail}")

    with _runtime_modules(repo) as load:
        _document_assets(repo, load, failed)
        try:
            from jsonschema.validators import validator_for
            dataset = load("Codes.assembly.dataset_classification")
            vocabulary = dataset.load_vocabulary()
            if not vocabulary["words"] or not vocabulary["gld_concepts"]:
                raise ValueError("classification_vocabulary.yaml has no classification words or GLD concepts")
            if not dataset.load_prompt(vocabulary).strip():
                raise ValueError("prompts/dataset-classification.md is empty")
            schema = dataset.load_schema()
            validator_for(schema).check_schema(schema)
        except Exception as exc:
            failed("Dataset classifier vocabulary / prompt / schema", exc)
        try:
            keys = load("Codes.assembly.key_columns")
            if not keys.currency_names():
                raise ValueError("currency_names.yaml has no currencies")
            keys._currency_pattern()
        except Exception as exc:
            failed("Assembly currency_names.yaml", exc)
        for module_name, prompt_reader, schema_reader in (
                ("Codes.docmap.docmap_mapper", "prompt_text", "answer_schema"),
                ("Codes.questionnaire_index.question_index", "load_prompt", "load_schema")):
            try:
                module = load(module_name)
                if not getattr(module, prompt_reader)().strip():
                    raise ValueError(f"{module.PROMPT_PATH.name} is empty")
                schema = getattr(module, schema_reader)()
                validator_for(schema).check_schema(schema)
            except Exception as exc:
                failed(module_name + " prompt / schema", exc)
        for relative in ("Codes/docmap/schemas/document_map.schema.json",
                         "Codes/varprofile/schemas/reviewed-labels.schema.json",
                         "Codes/varprofile/schemas/questionnaire-label-proposals.schema.json",
                         "Codes/harmonization/schemas/reuse-assessment.schema.json"):
            try:
                schema = json.loads((repo / relative).read_text(encoding="utf-8"))
                validator_for(schema).check_schema(schema)
            except Exception as exc:
                failed(relative, exc)
        try:
            prompt = repo / "Codes/harmonization/prompts/reuse-assessment.md"
            if not prompt.read_text(encoding="utf-8").strip():
                raise ValueError("reuse-assessment.md is empty")
        except Exception as exc:
            failed("Reuse assessment prompt", exc)
        try:
            wba = load("wba.wba")
            entries = wba._skill_index()
            if not entries:
                raise ValueError("no skills/*/SKILL.md files were found")
            wba.gld_skill()
            for name, _description in entries:
                path = repo / "skills" / name / "SKILL.md"
                if not path.read_text(encoding="utf-8").strip():
                    raise ValueError(f"skills/{name}/SKILL.md is empty")
                if not wba.gld_skill(name).startswith(f'<skill name="{name}">'):
                    raise ValueError(f"skills/{name}/SKILL.md cannot be loaded")
        except Exception as exc:
            failed("WBA skill catalog", exc)
        try:
            tables = load("Codes.tools.classifications")
            for classification in ("isic", "isco"):
                try:
                    tables.code_lists(classification)
                except Exception as exc:
                    failed(f"Classification resource {classification}_codes.txt", exc)
            for name, entry in tables.CROSSWALK_FILES.items():
                try:
                    tables.crosswalk_links(name)
                except Exception as exc:
                    failed(f"Classification crosswalk {entry.file}", exc)
        except Exception as exc:
            failed("Classification resource loader", exc)
        try:
            templates = load("Codes.harmonization.template_adapter")
            templates.Template.from_path().check_catalog()
        except Exception as exc:
            failed("GLD template GLD_Harmonization_Template.do / template-source.json", exc)
    return problems


def smoke():
    problems, versions = package_checks()
    problems.extend(runtime_assets())
    try:
        checked = subprocess.run([sys.executable, str(REPO / "Codes/chatbot/check.py")],
                                 capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
        if checked.returncode:
            problems.append("Browser chat offline checks failed")
    except (OSError, subprocess.TimeoutExpired):
        problems.append("Browser chat offline checks could not finish")
    for script in ("check_files.py", "check_analysis.py"):
        try:
            checked = subprocess.run([sys.executable, str(REPO / "Codes/chatbot" / script)],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
            if checked.returncode:
                problems.append(f"{script} failed")
        except (OSError, subprocess.TimeoutExpired):
            problems.append(f"{script} could not finish")
    if sys.platform == "darwin":
        try:
            checked = subprocess.run([sys.executable, str(REPO / "Codes/chatbot/check_mac.py")],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
            if checked.returncode:
                problems.append("Mac chat offline checks failed")
        except (OSError, subprocess.TimeoutExpired):
            problems.append("Mac chat offline checks could not finish")
        try:
            checked = subprocess.run([sys.executable, str(REPO / "Codes/chatbot/check_sandbox.py")],
                                     capture_output=True, stdin=subprocess.DEVNULL, timeout=90)
            if checked.returncode:
                problems.append("Mac analysis sandbox boundary checks failed")
        except (OSError, subprocess.TimeoutExpired):
            problems.append("Mac analysis sandbox boundary checks could not finish")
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
        with _runtime_modules(REPO) as load:
            catalog = load("Codes.harmonization.schema_catalog")
            sources = json.loads((catalog.ROOT / "schema-sources.json").read_text(encoding="utf-8"))
            for variable in sources["files"]:
                catalog.load_guidance(variable, sources)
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
