"""Make an answer key (an SVIS) for each questionnaire PDF with the SVIS harness and mAI Factory.

    python run_answer_key.py "C:/path/to/Questionnaire_compilation" --consent-recorded
        [--workers=2] [--deadline=23:40] [--limit=N] [--redo] [--out=FOLDER]

The mailbox command answer-key runs this file (watch_and_run.py). The
watcher adds --consent-recorded only when the request records the consent
"answer-key" (request_run.py --allow-billable answer-key). Without that flag
the file makes no model call and stops.

The survey slot is a folder. The questionnaire PDFs are under <CCC>/<YEAR>/
of that folder, for example AFG/2013/ALCS_2013-14_questionnaire.pdf. A PDF
under a folder named survey-scribe or answer-key is not a questionnaire, so
the file skips it. The order is round-robin across the countries, with the
newest year of each country first.

Each PDF writes <pdf folder>/answer-key/: the harness run folder
(harness-runs/<survey id>/<run id>/), the log of the run, and a copy of the
SVIS as <survey id>_svis.json. A PDF whose answer-key folder already holds
its SVIS is skipped, unless --redo is given. A run that stops at the deadline
stays "waiting", and the next request goes on with it.

The tool is the fork of Survey Scribe with the harness, as a wheel in
Codes/answer_key/wheels/. The file installs the wheel once with
pip --no-deps --no-index --target into a cache folder outside the repository
(~/.gld-answer-key/survey_scribe-<hash>), and uses that folder again while
the hash of the wheel is the same. Each run is a separate process with
PYTHONPATH set to the cache folder first. Thus the survey_scribe of the fork
loads before the installed survey-scribe 0.1.3, and the other packages come
from the installed Python.

The chat requests go to mAI Factory through gateway_completion.py (wb_auth).
--out gets, for each PDF, <CCC>/<YEAR>/<pdf stem>/answer-key/ with the SVIS,
the run record, the person queue, the gateway record, the run state and the
log. It gets no page image. One failed PDF does not stop the others.

Exit code 0 means that no PDF failed. Exit code 1 means that one PDF or more
failed, or that the setup failed. Exit code 2 means that the consent is
missing or an argument is wrong.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
WHEELS = HERE / "wheels"
COMPLETION = HERE / "gateway_completion.py"
ANSWER_KEY = "answer-key"
SKIP_PARTS = frozenset({"survey-scribe", ANSWER_KEY})
COUNTRY = re.compile(r"^[A-Z]{3}$")
YEAR = re.compile(r"^(19|20)\d{2}$")
RUN_ID = "key"
# The watcher stops the whole request at GLD_RUN_TIMEOUT_SECONDS. This file
# ends its runs this much earlier, so that the copy of the results gets out.
MARGIN_SECONDS = 5 * 60
# The harness checks its time limit between two tasks, and one task can take
# some minutes. The time limit of a run is this much before the hard stop.
WRAP_SECONDS = 4 * 60
# A run that cannot have this much time does not start.
MIN_RUN_SECONDS = 5 * 60
COPIED = (("run-record.json", "run-record.json"),
          ("state.json", "state.json"),
          ("queue/person-queue.json", "person-queue.json"),
          ("queue/person-queue.md", "person-queue.md"),
          ("exchange/gateway.json", "gateway.json"),
          # The comparison on the Mac reads the final rows and the page texts of the run.
          ("final/rows.json", "final/rows.json"),
          ("prepare/prepare.json", "prepare/prepare.json"))

_print_lock = threading.Lock()


def say(text: str = "") -> None:
    with _print_lock:
        print(text, flush=True)


@dataclass
class Item:
    country: str
    year: int
    pdf: Path
    survey_id: str
    result: dict = field(default_factory=dict)

    @property
    def folder(self) -> Path:
        return self.pdf.parent / ANSWER_KEY

    @property
    def svis_copy(self) -> Path:
        return self.folder / f"{self.survey_id}_svis.json"


def survey_id_for(country: str, year: int, pdf: Path) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", pdf.stem).strip("._-") or "questionnaire"
    return f"{country}_{year}_{stem}"[:128]


def find_pdfs(root: Path) -> list[Item]:
    """Return the questionnaire PDFs under <CCC>/<YEAR>/, round-robin, newest year first."""
    by_country: dict[str, list[Item]] = {}
    for path in sorted(root.rglob("*")):
        if path.suffix.lower() != ".pdf" or not path.is_file():
            continue
        parts = path.relative_to(root).parts
        if len(parts) < 3 or not COUNTRY.match(parts[0]) or not YEAR.match(parts[1]):
            continue
        if any(part.lower() in SKIP_PARTS for part in parts[:-1]):
            continue
        year = int(parts[1])
        by_country.setdefault(parts[0], []).append(
            Item(parts[0], year, path, survey_id_for(parts[0], year, path)))
    queues = [sorted(items, key=lambda i: (-i.year, str(i.pdf)))
              for _, items in sorted(by_country.items())]
    ordered: list[Item] = []
    while any(queues):
        for queue in queues:
            if queue:
                ordered.append(queue.pop(0))
    return ordered


def has_svis(item: Item) -> bool:
    folder = item.folder
    return folder.is_dir() and any(folder.rglob(f"{item.survey_id}_svis.json"))


def parse_deadline(text: str, now: datetime) -> datetime:
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", text.strip())
    if not match:
        raise ValueError(f"--deadline {text!r} is not HH:MM")
    return now.replace(hour=int(match.group(1)), minute=int(match.group(2)),
                       second=0, microsecond=0)


def end_time(deadline: datetime, now: datetime) -> datetime:
    """The deadline, or the end of the watcher budget less the margin, if that is earlier."""
    budget = os.environ.get("GLD_RUN_TIMEOUT_SECONDS", "")
    if budget.isdigit():
        deadline = min(deadline, now + timedelta(seconds=int(budget) - MARGIN_SECONDS))
    return deadline


def install_wheel(cache_root: Path, runner=subprocess.run) -> Path:
    """Install the wheel into <cache_root>/survey_scribe-<hash> once. Return that folder."""
    wheels = sorted(WHEELS.glob("survey_scribe-*.whl"))
    if not wheels:
        raise RuntimeError(f"no survey_scribe wheel in {WHEELS}")
    wheel = wheels[-1]
    digest = hashlib.sha256(wheel.read_bytes()).hexdigest()
    target = cache_root / f"survey_scribe-{digest[:16]}"
    marker = target / ".installed"
    if marker.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
        say(f"wheel: {wheel.name} is already in {target}")
        return target
    target.mkdir(parents=True, exist_ok=True)
    say(f"wheel: installing {wheel.name} ({digest[:16]}) into {target}")
    completed = runner([sys.executable, "-m", "pip", "install", "--no-deps",
                        "--no-index", "--no-compile", "--upgrade",
                        "--disable-pip-version-check", "--target", str(target),
                        str(wheel)],
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", stdin=subprocess.DEVNULL)
    if completed.returncode != 0:
        raise RuntimeError("pip could not install the wheel:\n"
                           + (completed.stdout or "") + (completed.stderr or ""))
    if not (target / "survey_scribe" / "harness" / "__init__.py").is_file():
        raise RuntimeError(f"the wheel did not put survey_scribe/harness into {target}")
    marker.write_text(digest + "\n", encoding="utf-8")
    return target


def child_env(package_dir: Path) -> dict[str, str]:
    env = dict(os.environ)
    old = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(package_dir) + (os.pathsep + old if old else "")
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def harness_command(item: Item, run_id: str, seconds: int) -> list[str]:
    return [sys.executable, "-m", "survey_scribe.harness", "run-gateway",
            "--pdf", str(item.pdf), "--survey-id", item.survey_id,
            "--country", item.country, "--year", str(item.year),
            "--survey-name", item.pdf.stem, "--out", str(item.folder),
            "--run-id", run_id,
            "--completion", f"{COMPLETION}:make_completion",
            "--time-limit", str(seconds), "--json"]


def run_one(item: Item, *, run_id: str, end: datetime, package_dir: Path,
            out: Path | None, runner, now) -> dict:
    """Run the harness on one PDF. Every error goes into the result; nothing is raised."""
    result: dict = {"pdf": str(item.pdf), "survey_id": item.survey_id,
                    "country": item.country, "year": item.year}
    left = (end - now()).total_seconds()
    if left < MIN_RUN_SECONDS:
        result["state"] = "not started"
        result["message"] = "the deadline is too near"
        say(f"{item.survey_id}: not started, the deadline is too near")
        return result
    run_dir = item.folder / "harness-runs" / item.survey_id / run_id
    log = item.folder / "answer-key.log"
    started = time.monotonic()
    say(f"{item.survey_id}: start ({item.pdf})")
    try:
        item.folder.mkdir(parents=True, exist_ok=True)
        command = harness_command(item, run_id, int(max(60, left - WRAP_SECONDS)))
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"\n=== {datetime.now().isoformat(timespec='seconds')} "
                         f"run {run_id} ===\n")
            handle.flush()
            completed = runner(command, stdout=handle, stderr=subprocess.STDOUT,
                               stdin=subprocess.DEVNULL, cwd=str(item.folder),
                               env=child_env(package_dir), timeout=left)
        result["exit_code"] = completed.returncode
        result.update(read_state(run_dir))
        if completed.returncode not in (0, 1) or (
                completed.returncode == 1 and result.get("state") != "failed"):
            # A setup error (for example a missing team name) stops the
            # harness before it writes a final state.
            result["state"] = "error"
            result["message"] = (f"the harness stopped with exit code "
                                 f"{completed.returncode}; see answer-key.log")
    except subprocess.TimeoutExpired:
        result["state"] = "stopped"
        result["message"] = "the run passed the deadline and was stopped"
        result.update({k: v for k, v in read_state(run_dir).items() if k != "state"})
    except Exception as error:  # noqa: BLE001 - one PDF never stops the batch
        result["state"] = "error"
        result["message"] = f"{type(error).__name__}: {error}"
    result["seconds"] = round(time.monotonic() - started, 1)
    svis = run_dir / "svis" / f"{item.survey_id}_svis.json"
    if svis.is_file():
        try:
            shutil.copy2(svis, item.svis_copy)
            result["svis"] = str(item.svis_copy)
        except OSError as error:
            result["message"] = f"the SVIS copy failed: {error}"
    if out is not None:
        copy_artifacts(item, run_dir, out)
    say(f"{item.survey_id}: {result.get('state')} after {result['seconds']} s"
        + (f" ({result['message']})" if result.get("message") else ""))
    return result


def read_state(run_dir: Path) -> dict:
    path = run_dir / "state.json"
    if not path.is_file():
        return {"state": "error", "message": f"the run wrote no {path.name}"}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        return {"state": "error", "message": f"{path.name} cannot be read: {error}"}
    found = {"state": data.get("state"), "phase": data.get("phase")}
    if data.get("message"):
        found["message"] = data["message"]
    return found


def copy_artifacts(item: Item, run_dir: Path, out: Path) -> None:
    target = out / item.country / str(item.year) / item.pdf.stem / ANSWER_KEY
    sources = [(run_dir / "svis" / f"{item.survey_id}_svis.json",
                f"{item.survey_id}_svis.json"),
               (item.folder / "answer-key.log", "answer-key.log")]
    sources += [(run_dir / rel, name) for rel, name in COPIED]
    sources += [(text, f"prepare/pages/{text.name}")
                for text in sorted((run_dir / "prepare" / "pages").glob("*.txt"))]
    for source, name in sources:
        if source.is_file():
            try:
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(source, target / name)
            except OSError as error:
                say(f"{item.survey_id}: the copy of {name} failed: {error}")


def main(argv: list[str] | None = None, *, runner=subprocess.run,
         now=datetime.now) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("root", help="the folder that holds <CCC>/<YEAR>/ with the PDFs")
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--deadline", default="23:40", help="HH:MM, local time")
    parser.add_argument("--limit", type=int, default=0, help="the largest number of PDFs to run")
    parser.add_argument("--redo", action="store_true",
                        help="run a PDF again with a new run id, also if it has an SVIS")
    parser.add_argument("--out", help="the folder for the copies that ride back")
    parser.add_argument("--consent-recorded", action="store_true",
                        help="the request records the consent answer-key")
    parser.add_argument("--cache", help="the cache folder of the wheel "
                        "(default ~/.gld-answer-key)")
    args = parser.parse_args(argv)
    if not args.consent_recorded:
        say("REFUSED: the answer key makes billable model calls. The request "
            "must record the consent answer-key (--allow-billable answer-key). "
            "No model call was made.")
        return 2
    if args.workers < 1 or args.limit < 0:
        say("REFUSED: --workers must be 1 or more, and --limit 0 or more.")
        return 2
    started = now()
    try:
        end = end_time(parse_deadline(args.deadline, started), started)
    except ValueError as error:
        say(f"REFUSED: {error}")
        return 2
    root = Path(args.root)
    out = Path(args.out) if args.out else None
    items = find_pdfs(root)
    say(f"found {len(items)} questionnaire PDFs under {root} in "
        f"{len({i.country for i in items})} countries")
    if not items:
        say("RESULT: no PDF under <CCC>/<YEAR>/ of the survey folder.")
        return 1
    todo, skipped = [], []
    for item in items:
        (skipped if has_svis(item) and not args.redo else todo).append(item)
    if args.limit:
        todo = todo[:args.limit]
    say(f"skipped {len(skipped)} PDFs that have an SVIS; {len(todo)} to run; "
        f"{args.workers} workers; the runs end at {end.strftime('%Y-%m-%d %H:%M')}")
    results: list[dict] = [{"pdf": str(i.pdf), "survey_id": i.survey_id,
                            "state": "skipped", "svis": str(i.svis_copy)}
                           for i in skipped]
    if todo and (end - started).total_seconds() < MIN_RUN_SECONDS:
        say("RESULT: the deadline is too near. No run started and no model call was made.")
        todo = []
    if todo:
        cache = Path(args.cache) if args.cache else Path.home() / ".gld-answer-key"
        try:
            package_dir = install_wheel(cache, runner)
        except Exception as error:  # noqa: BLE001 - the report is the result
            say(f"FAIL: {error}")
            return 1
        run_id = RUN_ID if not args.redo else f"{RUN_ID}-{started.strftime('%Y%m%dT%H%M%S')}"
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = [pool.submit(run_one, item, run_id=run_id, end=end,
                                   package_dir=package_dir, out=out,
                                   runner=runner, now=now) for item in todo]
            results += [future.result() for future in futures]
    counts: dict[str, int] = {}
    for result in results:
        counts[str(result.get("state"))] = counts.get(str(result.get("state")), 0) + 1
    if out is not None:
        out.mkdir(parents=True, exist_ok=True)
        (out / "summary.json").write_text(json.dumps(
            {"root": str(root), "ends_at": end.isoformat(timespec="minutes"),
             "counts": counts, "results": results}, indent=2) + "\n",
            encoding="utf-8")
    say("")
    say("RESULT: " + ", ".join(f"{n} {s}" for s, n in sorted(counts.items())))
    failed = sum(n for s, n in counts.items() if s in {"failed", "error", "None"})
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
