"""Run Survey Scribe on many questionnaire PDFs through mAI Factory.

    python batch_survey_scribe.py <folder> --consent-recorded --out <folder>

The mailbox command survey-scribe starts this script. The folder is the
questionnaire compilation, one country folder, or one year folder. The
layout is <CCC>/<YEAR>/<file>.pdf. A PDF inside a survey-scribe folder
does not count.

The run is paid. The watcher adds --consent-recorded only when the request
records the consent kind survey-scribe. Without it, the script runs nothing.

Each PDF runs in its own process, with the code of run_survey_scribe.py.
The script writes the SVIS into <pdf folder>/survey-scribe/. It writes a
copy for the mailbox into <out>/<CCC>/<YEAR>/<pdf stem>/. The watcher
pushes the copies while the batch runs, so results arrive early.

The order is round-robin across countries, with the newest year first.
Many countries thus get one result early. One failure does not stop the
batch. After the deadline the script starts no new PDF.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
OUTPUT_NAME = "survey-scribe"
MARKER_SUFFIX = ".batch-status.json"
PDF_COPY_LIMIT_MB = 50
POLL_SECONDS = 2
# One PDF must not hold a worker for the whole night.
PDF_TIMEOUT_SECONDS = 45 * 60
# The batch stops before the watcher kills it, so the final table is written.
WATCHER_MARGIN_SECONDS = 10 * 60
GRACE_SECONDS = 10 * 60


@dataclass
class Item:
    pdf: Path
    country: str
    year: str
    key: str = ""
    done: bool = False
    record: dict = field(default_factory=dict)


# ---------------------------------------------------------------------
# Find the PDFs and put them in order.
# ---------------------------------------------------------------------

def _level(root: Path) -> str:
    if re.fullmatch(r"(19|20)\d\d.*", root.name):
        return "year"
    if re.fullmatch(r"[A-Z]{3}", root.name):
        return "country"
    return "compilation"


def find_pdfs(root: Path) -> list[Item]:
    """Return each questionnaire PDF under root, with its country and year."""
    level = _level(root)
    items = []
    for pdf in sorted(root.rglob("*")):
        if pdf.suffix.lower() != ".pdf" or not pdf.is_file() or pdf.name.startswith("~$"):
            continue
        parts = pdf.relative_to(root).parts
        if any(part.lower() == OUTPUT_NAME for part in parts[:-1]):
            continue
        if level == "year":
            country, year = root.parent.name, root.name
        elif level == "country":
            if len(parts) < 2:
                continue
            country, year = root.name, parts[0]
        else:
            if len(parts) < 3:
                continue
            country, year = parts[0], parts[1]
        items.append(Item(pdf=pdf, country=country, year=year))
    keys: set[str] = set()
    for item in items:
        base = f"{item.country}/{item.year}/{item.pdf.stem}"
        key, number = base, 2
        while key in keys:
            key, number = f"{base}-{number}", number + 1
        keys.add(key)
        item.key = key
    return items


def marker_path(pdf: Path) -> Path:
    return pdf.parent / OUTPUT_NAME / f"{pdf.stem}{MARKER_SUFFIX}"


def is_done(pdf: Path) -> bool:
    """True when the survey-scribe folder of the PDF holds an SVIS for it."""
    folder = pdf.parent / OUTPUT_NAME
    try:
        marker = json.loads(marker_path(pdf).read_text(encoding="utf-8"))
        svis = marker.get("svis")
        if marker.get("status") in ("success", "partial") and svis and (folder / svis).is_file():
            return True
    except (OSError, ValueError, AttributeError):
        pass
    # A run by hand writes no marker. With one PDF in the folder, its SVIS is that PDF's.
    pdfs = [p for p in pdf.parent.glob("*") if p.suffix.lower() == ".pdf" and p.is_file()]
    return len(pdfs) == 1 and folder.is_dir() and any(folder.glob("*_svis.json"))


def coverage_order(items: list[Item]) -> list[Item]:
    """Round-robin across countries; in each country the newest year comes first."""
    by_country: dict[str, list[Item]] = {}
    for item in items:
        by_country.setdefault(item.country, []).append(item)
    queues = []
    for country in sorted(by_country):
        group = sorted(by_country[country], key=lambda i: i.pdf.name.lower())
        group.sort(key=lambda i: i.year, reverse=True)
        queues.append(group)
    ordered = []
    depth = max((len(q) for q in queues), default=0)
    for index in range(depth):
        ordered += [q[index] for q in queues if index < len(q)]
    return ordered


# ---------------------------------------------------------------------
# One PDF, in a child process.
# ---------------------------------------------------------------------

def _load_runner():
    sys.path.insert(0, str(HERE))
    import run_survey_scribe as runner
    return runner


def prepare_models(folder: Path) -> bool:
    """Prepare the PDF model folder the way the runner does, with no keyboard.

    The model download is free. The recorded consent for the paid run also
    covers it, so the yes of the runner's download question comes from here.
    """
    runner = _load_runner()
    runner.input = lambda prompt="": (print(prompt + "yes (recorded consent)"), "yes")[1]
    try:
        return runner.prepare_models(folder)
    finally:
        del runner.input


def run_one(pdf: Path, result_path: Path, gld_code: Path,
            max_input_tokens: int, max_output_tokens: int) -> int:
    """Run Survey Scribe on one PDF and write a small record to result_path."""
    started = time.monotonic()
    record: dict = {"pdf": str(pdf), "status": "failed", "variables": 0,
                    "diagnostic_codes": [], "files": [], "svis": "", "error": ""}
    try:
        runner = _load_runner()
        wb_auth = runner.load_wb_auth(gld_code)
        team = wb_auth.require_team()
        base_url = wb_auth.gateway_base_url()
        model = wb_auth.company_model()
        print(f"Questionnaire: {pdf}")
        print(f"Model: {model}")
        capabilities = runner.ModelCapabilities(
            provider="custom",
            model=model,
            structured_output=True,
            strict_schema=True,
            max_input_tokens=max_input_tokens,
            max_output_tokens=max_output_tokens,
            supported_generation_settings=frozenset({"temperature", "max_output_tokens", "seed"}),
            evidence=runner.CapabilityEvidence.configuration_only,
            tested_sdk_version="application-managed",
        )
        provider = runner.MaiFactoryProvider(
            token=runner.BankToken(wb_auth), team=team, model=model,
            base_url=base_url, capabilities=capabilities)
        with runner.SurveyScribe(provider) as client:
            result = client.convert(pdf)
        status = getattr(result.status, "value", str(result.status))
        record["status"] = status
        record["diagnostic_codes"] = [str(getattr(d.code, "value", d.code)) for d in result.diagnostics]
        print(f"Status: {status}")
        for item in result.diagnostics:
            print(f"  {getattr(item.code, 'value', item.code)}: {item.message}")
        if result.output is not None:
            record["variables"] = len(getattr(result.output, "variables", None) or [])
            out = pdf.parent / OUTPUT_NAME
            out.mkdir(parents=True, exist_ok=True)
            written = runner.write_result(result, out, overwrite=True)
            files = [str(a.path) for a in written.artifacts]
            svis = out / f"{written.survey_id}_svis.json"
            if svis.is_file():
                record["svis"] = svis.name
                files.insert(0, str(svis))
            record["files"] = list(dict.fromkeys(files))
            print(f"The SVIS is in {out}.")
    except BaseException as error:  # noqa: BLE001 - the record must be written
        record["error"] = f"{type(error).__name__}: {error}"[:2000]
        traceback.print_exc()
    record["seconds"] = round(time.monotonic() - started, 1)
    result_path.parent.mkdir(parents=True, exist_ok=True)
    result_path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    if record["svis"]:
        marker_path(pdf).write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if record["svis"] else 1


# ---------------------------------------------------------------------
# The batch.
# ---------------------------------------------------------------------

def _deadline(text: str, now: datetime) -> datetime:
    hour, minute = (int(x) for x in text.split(":", 1))
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _kill(process: subprocess.Popen) -> None:
    """Stop the child and the processes it started."""
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)],
                       capture_output=True, stdin=subprocess.DEVNULL)
    else:
        process.kill()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        pass


def _write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


def _collect(item: Item, folder: Path, record: dict) -> None:
    """Copy the SVIS, sidecar and manifest into the mailbox folder, with status.json."""
    for name in record.get("files") or []:
        source = Path(name)
        if source.is_file():
            try:
                shutil.copy2(source, folder / source.name)
            except OSError as error:
                print(f"  could not copy {source.name}: {error}")
    _write_json(folder / "status.json", {
        "pdf": str(item.pdf), "status": record.get("status"),
        "variables": record.get("variables", 0), "seconds": record.get("seconds"),
        "diagnostic_codes": record.get("diagnostic_codes", []),
        "error": record.get("error", "")})


def run_batch(args, items: list[Item], child_command) -> list[Item]:
    """Run the queue with args.workers processes. child_command(item, result) is the argv."""
    now = datetime.now()
    no_new = _deadline(args.deadline, now)
    hard_stop = no_new + timedelta(seconds=GRACE_SECONDS)
    budget = os.environ.get("GLD_RUN_TIMEOUT_SECONDS")
    if budget and budget.isdigit():
        watcher_end = now + timedelta(seconds=int(budget) - WATCHER_MARGIN_SECONDS)
        hard_stop = min(hard_stop, watcher_end)
        no_new = min(no_new, hard_stop - timedelta(seconds=GRACE_SECONDS))
    print(f"New PDFs start until {no_new:%H:%M}. The batch stops at {hard_stop:%H:%M}.")
    queue = list(items)
    running: dict[str, tuple[Item, subprocess.Popen, float, Path]] = {}
    finished: list[Item] = []
    started_count = 0
    env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONDONTWRITEBYTECODE": "1"}
    env.setdefault("HF_HUB_OFFLINE", "1")

    def finish(item: Item, record: dict) -> None:
        item.record = record
        folder = args.out / item.key
        _collect(item, folder, record)
        finished.append(item)
        codes = ",".join(sorted(set(record.get("diagnostic_codes") or []))) or "-"
        print(f"[{len(finished)}] {item.key}: {record.get('status')}, "
              f"{record.get('variables', 0)} variables, {record.get('seconds')} s, codes {codes}"
              + (f", error {record['error'].splitlines()[0][:200]}" if record.get("error") else ""),
              flush=True)

    while queue or running:
        now = datetime.now()
        while (queue and len(running) < args.workers and now < no_new
               and (args.limit is None or started_count < args.limit)):
            item = queue.pop(0)
            folder = args.out / item.key
            folder.mkdir(parents=True, exist_ok=True)
            result = folder / "child_result.json"
            log = (folder / "run.log").open("w", encoding="utf-8")
            process = subprocess.Popen(child_command(item, result), stdout=log,
                                       stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                       env=env)
            log.close()
            started_count += 1
            running[item.key] = (item, process, time.monotonic(), result)
            print(f"start {started_count}: {item.key} ({item.pdf.stat().st_size / 1e6:.1f} MB)",
                  flush=True)
        if not running:
            break
        time.sleep(POLL_SECONDS)
        now = datetime.now()
        for key, (item, process, began, result) in list(running.items()):
            late = now >= hard_stop
            slow = time.monotonic() - began > PDF_TIMEOUT_SECONDS
            if process.poll() is None and not (late or slow):
                continue
            if process.poll() is None:
                _kill(process)
                reason = "stopped at the batch end time" if late else \
                    f"stopped after {PDF_TIMEOUT_SECONDS // 60} minutes"
                record = {"status": "stopped", "error": reason,
                          "seconds": round(time.monotonic() - began, 1)}
            else:
                try:
                    record = json.loads(result.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    record = {"status": "failed", "seconds": round(time.monotonic() - began, 1),
                              "error": f"the child process ended with exit code "
                                       f"{process.returncode} and wrote no record; see run.log"}
            del running[key]
            finish(item, record)
    for item in queue:
        item.record = {"status": "not started"}
    return finished


def copy_pdfs(items: list[Item], out: Path, total_mb: float) -> None:
    """Copy each finished PDF beside its SVIS, inside the size limits."""
    used = 0.0
    for item in items:
        size = item.pdf.stat().st_size / 1e6
        if size > PDF_COPY_LIMIT_MB:
            print(f"PDF not copied, {size:.0f} MB is over {PDF_COPY_LIMIT_MB} MB: {item.key}")
            continue
        if used + size > total_mb:
            print(f"PDF not copied, the copies of this request reached {total_mb:.0f} MB: {item.key}")
            continue
        # The copy goes to a name outside the folder that the watcher pushes
        # during the run, so a progress snapshot never holds half a PDF.
        scratch = out.parent / "pdf-copy.tmp"
        try:
            shutil.copy2(item.pdf, scratch)
            os.replace(scratch, out / item.key / item.pdf.name)
            used += size
        except OSError as error:
            print(f"PDF not copied: {item.key}: {error}")


def print_table(finished: list[Item], skipped: list[Item], waiting: int) -> None:
    print("")
    print("Batch table")
    print(f"{'#':>3}  {'country':7} {'year':9} {'status':11} {'vars':>5} {'seconds':>8}  file / codes")
    for number, item in enumerate(finished, 1):
        r = item.record
        codes = ",".join(sorted(set(r.get("diagnostic_codes") or []))) or "-"
        print(f"{number:>3}  {item.country:7} {item.year:9} {str(r.get('status')):11} "
              f"{r.get('variables', 0):>5} {str(r.get('seconds')):>8}  {item.pdf.name} / {codes}")
    counts: dict[str, int] = {}
    for item in finished:
        counts[str(item.record.get("status"))] = counts.get(str(item.record.get("status")), 0) + 1
    summary = ", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"
    print(f"Finished: {len(finished)} ({summary}). Skipped as done: {len(skipped)}. "
          f"Not started: {waiting}.")


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--consent-recorded", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--deadline", default="23:40")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--max-output-tokens", type=int, default=32768)
    parser.add_argument("--max-input-tokens", type=int, default=32_000)
    parser.add_argument("--redo", action="store_true")
    parser.add_argument("--pdf-copy-total-mb", type=float, default=100)
    parser.add_argument("--gld-code", type=Path,
                        default=Path(os.environ.get("GLD_CODE_DIR") or REPO_ROOT))
    parser.add_argument("--ocr-models", type=Path)
    parser.add_argument("--one", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--result", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)

    if args.one:
        return run_one(args.one, args.result, args.gld_code,
                       args.max_input_tokens, args.max_output_tokens)

    if not args.consent_recorded:
        print("This run is paid. The request records no consent for survey-scribe "
              "(--allow-billable survey-scribe). Nothing was run.")
        return 2
    if not args.folder.is_dir():
        print(f"{args.folder} is not a folder. Nothing was run.")
        return 2
    if args.workers < 1 or (args.limit is not None and args.limit < 1):
        print("--workers and --limit must be 1 or more. Nothing was run.")
        return 2
    try:
        _deadline(args.deadline, datetime.now())
    except ValueError:
        print(f"--deadline must be HH:MM, not {args.deadline!r}. Nothing was run.")
        return 2
    args.out = (args.out or Path.cwd() / "survey-scribe-batch").resolve()
    args.out.mkdir(parents=True, exist_ok=True)

    items = find_pdfs(args.folder)
    print(f"Questionnaire PDFs under {args.folder}: {len(items)}")
    for item in items:
        item.done = not args.redo and is_done(item.pdf)
        print(f"  {item.key}: {item.pdf.name}" + ("  (done, skipped)" if item.done else ""))
    skipped = [item for item in items if item.done]
    todo = coverage_order([item for item in items if not item.done])
    print(f"To run: {len(todo)}. Skipped as done: {len(skipped)}. Workers: {args.workers}. "
          f"Limit: {args.limit if args.limit is not None else 'none'}.")
    if not todo:
        print_table([], skipped, 0)
        return 0

    try:
        runner = _load_runner()
    except ImportError as error:
        print(f"The runner cannot start in {sys.executable}: {error}. "
              "Install survey-scribe in the .venv of this repository. Nothing was sent.")
        return 1
    # Survey Scribe 0.1.3 reads each PDF page with EasyOCR. Without it every
    # conversion fails, so the batch stops before the first PDF.
    if importlib.util.find_spec("easyocr") is None:
        print(f"easyocr is not installed for {sys.executable}. Each PDF conversion "
              "would fail with SOURCE_CONVERSION_FAILED. Install it with: "
              f'"{sys.executable}" -m pip install --user easyocr. Nothing was sent.')
        return 1
    models = args.ocr_models or runner.default_models_folder()
    models = Path(os.path.abspath(models.expanduser()))
    print(f"Python: {sys.executable}")
    if not prepare_models(models):
        print("The PDF models are not ready. Nothing was sent.")
        return 1
    os.environ["DOCLING_ARTIFACTS_PATH"] = str(models)

    def child_command(item: Item, result: Path) -> list[str]:
        return [sys.executable, str(Path(__file__).resolve()), str(args.folder),
                "--one", str(item.pdf), "--result", str(result),
                "--gld-code", str(args.gld_code),
                "--max-input-tokens", str(args.max_input_tokens),
                "--max-output-tokens", str(args.max_output_tokens)]

    finished = run_batch(args, todo, child_command)
    copy_pdfs([i for i in finished if i.record.get("svis")], args.out, args.pdf_copy_total_mb)
    print_table(finished, skipped, len(todo) - len(finished))
    return 0 if any(i.record.get("svis") for i in finished) else 1


if __name__ == "__main__":
    raise SystemExit(main())
