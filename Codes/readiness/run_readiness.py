#!/usr/bin/env python3
r"""One command for the whole readiness pipeline.

    harmonization-readiness <survey folder>

The survey folder is the container that holds the raw and harmonized pair,
for example GEO_2024_LFS with GEO_2024_LFS_V01_M and
GEO_2024_LFS_V01_M_V01_A_GLD inside it. That is the same folder data-check takes.

Runs the checks on one survey, in order, and then opens the chat over the
results:

  1. data-check      compares the dataset copies, reports what needs converting
                     (--convert then offers to run the conversion: the plan is
                     shown, a person types yes, Stata converts, and data-check
                     re-runs so the fresh .dta files are verified at once)
  2. doc-review      first pulls mis-named files back OUT of the
                     Doc/Questionnaires and Doc/Technical subfolders (files
                     whose names do not follow the GFFS standard cannot be
                     trusted as filed), then classifies everything at the top
                     of Doc. It calls a model, so it costs money, and it
                     skips itself when no backend is set up.
  3. the chat        a conversation over everything the checks wrote, with
                     read-only tools that can open the survey's own files

Everything the run produces lands in ONE place inside the survey:

    <survey>/Work/harmonization-readiness/
        metadata/    data-check reports, and the chat's proposals log
        docreview/   doc-review outputs, when that step ran

If the survey folder has no Work folder yet, it is created. Nothing is ever
written into the Data folder.

Doc is the one exception, and it is worth knowing about. Before classifying,
doc-review moves mis-named files OUT of Doc/Questionnaires and Doc/Technical
to the top of Doc, because a file whose name does not follow the standard
cannot be trusted as filed. Every move is recorded in
docreview/unfiled_documents.json, so it can be undone. If the classifier then
fails, those files stay at the top of Doc and the run says so. --no-unfile
leaves Doc untouched.

All three steps run by default, so the whole thing is one command with no
flags to remember:

    harmonization-readiness C:\path\to\GEO_2024_LFS

Two switches turn a step off. --no-convert leaves Data/Stata alone.
--no-docs-live skips the document classifier, which is the step that costs
money: it calls a model once or more per document, through the bank gateway
when WB_TEAM_NAME is set, otherwise the Anthropic API when ANTHROPIC_API_KEY
is. With neither, that step skips itself and says so, and the chat simply has
no document reports to read. The conversion never writes anything until the
plan is shown and a person types yes.
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
sys.path.insert(0, str(HERE))
import gld_settings  # noqa: E402 - needs HERE on the path first
import ui  # noqa: E402
OUT_DIRNAME = "harmonization-readiness"

# import name -> pip name, for the self-install preflight. itsai is absent on
# purpose: it comes from the bank's internal index and pip cannot fetch it.
REQUIRED_PACKAGES = {
    "openai": "openai",
    "pandas": "pandas",
    "pyreadstat": "pyreadstat",
    "jsonschema": "jsonschema",
    "pypdf": "pypdf",
    "yaml": "pyyaml",
    "docx": "python-docx",
    "rich": "rich",
}


def ensure_dependencies(auto_install: bool = True) -> None:
    """Install whatever is missing, so the one command sets itself up.

    A fast import-spec check first; pip runs only when something is absent.
    The first run on a fresh machine installs everything and says so; every
    later run costs a few milliseconds here.
    """
    import importlib.util

    missing = [pip_name for module, pip_name in REQUIRED_PACKAGES.items()
               if importlib.util.find_spec(module) is None]
    if not missing:
        return
    if not auto_install:
        sys.exit("missing packages: " + " ".join(missing)
                 + f"\nInstall them with: pip install {' '.join(missing)}")
    print(f"=== first-run setup === installing: {', '.join(missing)}")
    result = subprocess.run(
        [sys.executable, "-m", "pip", "install", "--quiet", *missing]
    )
    if result.returncode != 0:
        sys.exit(f"pip could not install {' '.join(missing)} (exit "
                 f"{result.returncode}). Install them by hand and run again.")
    still = [pip_name for module, pip_name in REQUIRED_PACKAGES.items()
             if importlib.util.find_spec(module) is None]
    if still:
        sys.exit("packages installed but still not importable: "
                 + " ".join(still) + ". Open a fresh terminal and run again.")
    print("=== first-run setup === done\n")


def find_work_folder(survey: Path) -> Path:
    """The Work folder the outputs belong in, created when missing.

    By GLD convention Work lives in the harmonized *_A_GLD folder, so that is
    looked for first. A survey without one falls back to <survey>/Work, which
    keeps the command usable on a half-built folder.
    """
    harm = sorted(p for p in survey.iterdir()
                  if p.is_dir() and p.name.endswith("_A_GLD"))
    if harm:
        work = harm[-1] / "Work"
    else:
        work = survey / "Work"
    work.mkdir(parents=True, exist_ok=True)
    return work


def _verdict_summary(metadata_dir: Path) -> None:
    """One readiness box from the reports, when they exist."""
    import json as _json

    report = metadata_dir / "data_check.json"
    if not report.exists():
        return
    try:
        data = _json.loads(report.read_text())
    except ValueError:
        return
    counts = data.get("counts", {})
    can_begin = bool(data.get("harmonization_can_begin"))
    problems = (counts.get("names_disagreed", 0)
                + counts.get("names_not_checked", 0)
                + counts.get("conversions_needed", 0))
    verdict = "not_ready" if not can_begin else (
        "needs_human" if problems else "ready")
    ui.verdict_panel(verdict, [
        f"harmonization_can_begin: {'yes' if can_begin else 'no'}",
        f"disagreed: {counts.get('names_disagreed', 0)} · "
        f"not checked: {counts.get('names_not_checked', 0)} · "
        f"conversions outstanding: {counts.get('conversions_needed', 0)}",
        f"reports: {metadata_dir}",
    ])


def load_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _ago(iso: str | None) -> str:
    """A timestamp as a person reads one: '3 days ago (2026-08-29)'."""
    if not iso:
        return "at an unrecorded time"
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return f"on {iso}"
    if then.tzinfo is None:
        then = then.replace(tzinfo=timezone.utc)
    days = (datetime.now(timezone.utc) - then).days
    stamp = then.date().isoformat()
    if days <= 0:
        return f"today ({stamp})"
    if days == 1:
        return f"yesterday ({stamp})"
    return f"{days} days ago ({stamp})"


def conversion_prompt_state(plan, history) -> tuple[bool, list[str]]:
    """Whether the typed-yes conversion question is needed, and what to say.

    The question is skipped only when the plan proves there is nothing left
    to convert. A missing or unreadable plan asks, because asking twice is
    cheaper than converting twice. The history supplies the receipt: when a
    conversion last ran and what it converted.
    """
    if not isinstance(plan, dict):
        return True, ["the conversion plan could not be read; asking to be safe."]

    lines: list[str] = []
    runs = (history or {}).get("runs", []) if isinstance(history, dict) else []
    last = runs[-1] if runs else None
    held_back = plan.get("held_back", [])
    if held_back:
        lines.append(f"{len(held_back)} source file(s) are held back for a "
                     "person; see stata_input_preparation.md.")

    to_convert = plan.get("to_convert", [])
    if to_convert:
        if last:
            lines.append(f"a conversion last ran {_ago(last.get('at_utc'))}; "
                         f"{len(to_convert)} file(s) still need converting.")
        return True, lines

    already = plan.get("already_present", [])
    lines.insert(0, f"nothing to convert: {len(already)} source dataset(s) "
                    "already have their .dta.")
    if last:
        converted = last.get("converted", [])
        when = _ago(last.get("at_utc"))
        if converted:
            lines.append(f"the conversion log records {len(converted)} "
                         f"file(s) converted {when}; see "
                         "conversion_history.json.")
        else:
            lines.append(f"the conversion log last confirmed this {when}; "
                         "see conversion_history.json.")
    else:
        lines.append("no earlier conversion is recorded; the .dta files "
                     "were made outside this pipeline.")
    return False, lines


def _files_were_moved(docreview_dir: Path) -> bool:
    """True when the unfile step actually moved something this run."""
    record = load_json(docreview_dir / "unfiled_documents.json")
    moved = record.get("moved") if isinstance(record, dict) else None
    return bool(moved)


def run_step(title: str, cmd: list[str]) -> int:
    ui.step(title)
    print("   " + " ".join(str(part) for part in cmd))
    # The child writes to this same stream directly. Python buffers its own
    # prints when the output is a file or a pipe rather than a terminal, so
    # without this flush a saved log shows every heading after the output it
    # is supposed to introduce.
    sys.stdout.flush()
    result = subprocess.run([sys.executable, *cmd])
    if result.returncode != 0:
        print(f"   {title} exited with code {result.returncode}.")
    return result.returncode


def build_parser() -> argparse.ArgumentParser:
    """The command line, in one place so a test can read the defaults."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path, nargs="?", default=None,
                        help="the survey container folder, e.g. GEO_2024_LFS "
                             "(holding the *_M and *_A_GLD pair)")
    parser.add_argument("--configure", action="store_true",
                        help="run the one-time setup interview (team name, "
                             "Stata path, model) and exit")
    # The whole run is the default. One command, no flags to remember: the
    # conversion still shows its plan and waits for a typed yes, and
    # doc-review still skips itself when no model backend is there. The
    # off switches exist for a run that must cost nothing or touch nothing.
    parser.add_argument("--convert", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="after data-check, offer to convert what is "
                             "missing from Data/Stata (shows the plan, asks "
                             "for a typed yes, needs Stata via STATA_EXE). "
                             "On by default; --no-convert skips the step")
    parser.add_argument("--docs-live", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="run doc-review against the live classifier "
                             "(bank gateway when WB_TEAM_NAME is set, else "
                             "the Anthropic API when ANTHROPIC_API_KEY is "
                             "set). On by default, and it makes billable "
                             "model calls; --no-docs-live skips the step")
    parser.add_argument("--unfile", action=argparse.BooleanOptionalAction,
                        default=True,
                        help="before classifying, move mis-named files out of "
                             "Doc/Questionnaires and Doc/Technical to the top "
                             "of Doc, where the classifier can file them "
                             "properly. This is the only step that writes "
                             "inside Doc; every move is recorded and can be "
                             "undone. --no-unfile leaves Doc alone")
    parser.add_argument("--no-chat", action="store_true",
                        help="run the checks and stop; do not open the chat")
    parser.add_argument("--no-install", action="store_true",
                        help="fail on a missing package instead of installing it")
    parser.add_argument("--provider", choices=("company", "anthropic"),
                        default="company", help="which model answers the chat")
    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if args.configure:
        gld_settings.configure()
        return
    if args.survey_dir is None:
        parser.error("give the survey folder, or run --configure for setup")

    survey = args.survey_dir.resolve()
    if not survey.is_dir():
        sys.exit(f"not a folder: {survey}")

    ensure_dependencies(auto_install=not args.no_install)

    out_root = find_work_folder(survey) / OUT_DIRNAME
    metadata_dir = out_root / "metadata"
    docreview_dir = out_root / "docreview"
    metadata_dir.mkdir(parents=True, exist_ok=True)

    # -- step 1: data-check (no model, runs everywhere) --------------------
    code = run_step(
        "data-check",
        [str(CODES / "datacheck" / "data_check.py"), str(survey),
         "--metadata-dir", str(metadata_dir)],
    )
    if code != 0:
        print("data-check failed; the chat can still open whatever reports "
              "exist, but fix the failure first if this is unexpected.")

    # -- step 1b: conversion, gated on a typed yes -------------------------
    if args.convert:
        converter = CODES / "datacheck" / "ensure_stata_inputs.py"
        # The plan costs nothing and needs no Stata: it only decides what
        # would be converted and what already has its .dta. Its JSON is what
        # lets this step skip the question when the work is already done.
        plan_path = metadata_dir / "conversion_plan.json"
        run_step("conversion plan (dry run)",
                 [str(converter), str(survey), "--dry-run",
                  "--plan-json", str(plan_path)])
        needs_question, notes = conversion_prompt_state(
            load_json(plan_path),
            load_json(metadata_dir / "conversion_history.json"))
        for note in notes:
            print("   " + note)
        if not needs_question:
            print("   conversion question skipped: nothing left to convert.")
        else:
            try:
                answer = ui.ask("Type yes to run this conversion for real: ")
            except EOFError:
                answer = ""
            if answer.strip().lower() != "yes":
                print("conversion skipped: not confirmed.")
            else:
                stata_exe = gld_settings.get("STATA_EXE")
                if stata_exe and not Path(stata_exe).exists():
                    print(f"conversion skipped: STATA_EXE points at {stata_exe}, "
                          "which does not exist.")
                elif not stata_exe and not Path(
                    "/Applications/Stata/StataMP.app/Contents/MacOS/stata-mp"
                ).exists():
                    print("conversion skipped: Stata was not found. Point "
                          "STATA_EXE at your Stata executable, for example:\n"
                          '  $env:STATA_EXE = "C:\\Program Files\\Stata18\\'
                          'StataMP-64.exe"\nand run again.')
                else:
                    # The converter reads STATA_EXE from the environment; a
                    # value that lives only in the settings file must reach
                    # the subprocess too.
                    if stata_exe:
                        os.environ.setdefault("STATA_EXE", str(stata_exe))
                    code = run_step(
                        "conversion",
                        [str(converter), str(survey),
                         "--metadata-dir", str(metadata_dir)])
                    if code == 0:
                        # Re-check immediately: the converter proves only
                        # that Stata exited cleanly, and data-check comparing
                        # the new .dta against its source is what proves the
                        # conversion is CORRECT.
                        run_step(
                            "data-check (verifying the conversion)",
                            [str(CODES / "datacheck" / "data_check.py"),
                             str(survey), "--metadata-dir", str(metadata_dir)],
                        )

    # -- step 1b: variable label completeness (free, local, report only) ---
    ui.step("variable completeness")
    varcomplete = None
    varprofile_dir = str(CODES / "varprofile")
    sys.path.insert(0, varprofile_dir)
    try:
        import completeness as varcomplete  # noqa: PLC0415
    except Exception as exc:
        print(f"   skipped (environment): {type(exc).__name__}: {exc}")
    finally:
        # Keep the import from shadowing later pipeline steps.
        if varprofile_dir in sys.path:
            sys.path.remove(varprofile_dir)
    if varcomplete is not None:
        datasets = sorted(survey.rglob("Data/Stata/*.dta"))
        if not datasets:
            print("   skipped: no .dta in Data/Stata yet.")
        out_root = (metadata_dir / "variable_completeness"
                    if len(datasets) > 1 else metadata_dir)
        for dataset in datasets:
            try:
                summary = varcomplete.check(survey, dataset)
                target = varcomplete.output_dir_for(
                    dataset, survey, out_root, several=len(datasets) > 1)
                varcomplete.write_reports(summary, target)
                do_file = varcomplete.write_apply_labels_do(
                    summary, dataset, target)
            except Exception as exc:
                # A crash on one dataset is a failure to report, and it must
                # not hide the remaining datasets or read as a clean skip.
                print(f"   FAILED {dataset.name}: {type(exc).__name__}: {exc}")
                continue
            counts = summary["counts"]
            print(f"   {dataset.name}: {counts['complete']}/{counts['variables']}"
                  f" complete ({counts['closed_by_exact_source']} closed from"
                  f" exact sources), {counts['partially_recovered']} partially"
                  f" recovered, {counts['unresolved']} unresolved")
            if do_file:
                print(f"     proposed label recovery (NOT run): {do_file.name}")

    # -- step 2: doc-review (needs a model backend) ------------------------
    doc_dir = None
    for candidate in (*sorted(survey.glob("*_M/Doc")), survey / "Doc",
                      *sorted(survey.glob("*/Doc"))):
        if candidate.is_dir():
            doc_dir = candidate
            break

    # Which classifier backend can this machine reach? The bank gateway wins
    # when both are available, because at the bank the gateway is the allowed
    # path and the personal key is the exception.
    backend = None
    if gld_settings.get("WB_TEAM_NAME"):
        backend = "wb_gateway"
    elif os.environ.get("ANTHROPIC_API_KEY"):
        backend = "anthropic"

    ran_docs = False
    if doc_dir is None:
        print("\n=== doc-review === skipped: no Doc folder found in this survey.")
    elif not args.docs_live:
        print("\n=== doc-review === skipped: --no-docs-live was given.")
    elif backend is None:
        print("\n=== doc-review === skipped: no model backend on this "
              "machine. Run --configure to set your team name for the bank "
              "gateway, or set ANTHROPIC_API_KEY, and run again.")
    else:
        # Without an explicit config, run_read_path runs in FIXTURE mode,
        # which replays canned test answers. Real documents must never meet
        # canned answers, so --docs-live writes a live-mode config naming the
        # backend and the committed prompt, and passes it explicitly.
        docreview_dir.mkdir(parents=True, exist_ok=True)
        # Step 2a: unfile. Files already inside the GFFS destinations whose
        # names do not follow the standard are moved back to the top of Doc,
        # where intake sees them and the classifier files them properly.
        # Correctly named files and the ReadMe stay exactly where they are,
        # and the moves are recorded in unfiled_documents.json.
        unfiled = False
        if args.unfile:
            print("\nThe next step MOVES files inside this survey's Doc "
                  "folder: any file in Doc/Questionnaires or Doc/Technical "
                  "whose name does not follow the standard goes back to the "
                  "top of Doc, so the classifier can file it properly. Every "
                  "move is recorded. Use --no-unfile to leave Doc alone.")
            run_step(
                "doc-review: unfile mis-named documents",
                [str(CODES / "docreview" / "unfile.py"),
                 "--doc-dir", str(doc_dir), "--record-dir", str(docreview_dir)],
            )
            unfiled = _files_were_moved(docreview_dir)
        live_config = docreview_dir / "live_config.yaml"
        prompt_path = (CODES / "docreview" / "classifier_prompt.txt").resolve()
        # json.dumps, not bare f-string quoting: a JSON string is a valid
        # YAML double-quoted scalar WITH the backslashes escaped. A raw
        # Windows path inside YAML double quotes is an escape-sequence error
        # on exactly the platform the bank gateway runs on.
        # The answer cache is keyed by file hash plus model plus prompt, so a
        # document that has not changed is never paid for twice. Without a
        # path here the cache is off, and every run of the one command re-pays
        # for the whole folder.
        cache_path = docreview_dir / "classifier_answers.json"
        lines = [
            "mode: live",
            "prompt:",
            f"  path: {json.dumps(str(prompt_path))}",
            "cache:",
            "  enabled: true",
            f"  responses_path: {json.dumps(str(cache_path))}",
        ]
        if backend == "wb_gateway":
            gateway_model = gld_settings.get("MAIFACTORY_MODEL", "gpt-5.6-sol")
            lines += [
                "model:",
                "  provider: wb_gateway",
                f"  id: {json.dumps(gateway_model)}",
            ]
        live_config.write_text("\n".join(lines) + "\n")
        print(f"\n(doc-review backend: {backend}; this step makes billable "
              "model calls, one or more per document)")
        code = run_step(
            "doc-review",
            [str(CODES / "docreview" / "run_read_path.py"),
             "--doc-dir", str(doc_dir), "--out", str(docreview_dir),
             "--model-config", str(live_config)],
        )
        ran_docs = code == 0
        if code != 0 and unfiled:
            # The Doc folder was rearranged and the classifier then failed, so
            # the files sit at the top of Doc with nothing filed. Say it here
            # rather than letting the operator find it later.
            print("\nWARNING: documents were moved to the top of Doc before "
                  "the classifier failed, so nothing was filed. Every move is "
                  "listed in\n  "
                  f"{docreview_dir / 'unfiled_documents.json'}\n"
                  "Put them back by hand from that list, or fix the error "
                  "above and run again.")

    # -- end-of-run summary ------------------------------------------------
    _verdict_summary(metadata_dir)
    if doc_dir is not None and args.docs_live and not ran_docs:
        print("Note: the readiness verdict above covers the DATA only. "
              "Doc-review did not finish, so no document reports were "
              "written.")

    # -- step 3: the chat --------------------------------------------------
    if args.no_chat:
        print(f"\nDone. Reports are under {out_root}")
        return
    print("\n=== readiness chat ===")
    chat_provider = args.provider
    if (chat_provider == "company" and not gld_settings.get("WB_TEAM_NAME")
            and os.environ.get("ANTHROPIC_API_KEY")):
        # The default provider needs the bank sign-in. On a machine that only
        # has an Anthropic key, launching it anyway would fail after the
        # checks already ran, so the chat follows the backend that exists.
        print("(WB_TEAM_NAME is not set; the chat uses the anthropic provider)")
        chat_provider = "anthropic"
    chat_cmd = [
        sys.executable, str(HERE / "readiness_chat.py"),
        "--data", str(metadata_dir),
        "--survey", str(survey),
        "--provider", chat_provider,
    ]
    if ran_docs:
        chat_cmd += ["--docs", str(docreview_dir)]
    raise SystemExit(subprocess.run(chat_cmd).returncode)


if __name__ == "__main__":
    main()
