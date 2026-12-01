"""Show why Survey Scribe cannot convert a questionnaire PDF on this laptop.

    python survey_scribe_check.py "C:/path/to/questionnaire.pdf"
    python survey_scribe_check.py "C:/path/to/folder"

The mailbox command survey-scribe-check runs this file (watch_and_run.py).
A folder gives the first PDF in it, in name order. The check prints:

1. the Python that runs it, and the versions of the PDF packages;
2. the PDF model folder and each file that Survey Scribe expects there;
3. the import of torch, with its traceback if it fails;
4. one conversion of the PDF with the Docling converter of Survey Scribe,
   in this process, with the page and block counts or the full traceback.

Survey Scribe runs the conversion in a separate worker process. That
worker reports only SOURCE_CONVERSION_FAILED and hides the cause. This
check runs the same converter in its own process, so the traceback shows.

The check is free. It makes no model call and no network call, because
HF_HUB_OFFLINE=1 is set and Survey Scribe blocks the network during the
conversion. It reads the PDF and the model folder and writes no file.
Exit code 0 means that the conversion works. Exit code 1 means that it
does not.
"""
from __future__ import annotations

import argparse
import importlib
import importlib.metadata
import os
import platform
import sys
import threading
import time
import traceback
from pathlib import Path

PACKAGES = ("survey-scribe", "docling", "docling-core", "torch", "easyocr",
            "huggingface_hub", "pypdfium2")
# The OCR zips of survey-scribe 0.1.3 (survey_scribe/sources/ocr.py). The
# check reads the list from the package when it can.
OCR_ZIPS = (("craft_mlt_25k.zip", 77_251_756), ("english_g2.zip", 14_040_947))
DOCLING_FOLDERS = ("docling-project--docling-layout-heron",
                   "docling-project--docling-models")
DEFAULT_SECONDS = 30 * 60
# The watcher stops the whole run at GLD_RUN_TIMEOUT_SECONDS. The check
# keeps this margin, so its own report always gets out.
MARGIN_SECONDS = 5 * 60
MAX_LISTED_FILES = 40


def say(text: str = "") -> None:
    print(text, flush=True)


def find_pdf(target: Path) -> Path | None:
    """The PDF itself, or the first PDF under a folder in name order."""
    if target.is_file():
        return target
    if not target.is_dir():
        return None
    for root, folders, files in os.walk(target):
        folders.sort()
        for name in sorted(files):
            if name.lower().endswith(".pdf"):
                return Path(root) / name
    return None


def models_folder() -> Path:
    """The rule of run_survey_scribe.py when OCR_MODELS is empty."""
    chosen = os.environ.get("DOCLING_ARTIFACTS_PATH")
    return Path(chosen) if chosen else Path.home() / "survey-scribe-models"


def time_limit() -> int:
    budget = os.environ.get("GLD_RUN_TIMEOUT_SECONDS", "")
    if budget.isdigit():
        return max(60, min(DEFAULT_SECONDS, int(budget) - MARGIN_SECONDS))
    return DEFAULT_SECONDS


def print_python() -> None:
    say("== Python ==")
    say(f"executable: {sys.executable}")
    say(f"version: {sys.version}")
    say(f"platform: {platform.platform()}")
    for name in PACKAGES:
        try:
            version = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            version = "not installed"
        say(f"{name}: {version}")


def ocr_zips() -> list[tuple[str, int]]:
    try:
        ocr = importlib.import_module("survey_scribe.sources.ocr")
        return [(a.filename, a.size) for a in ocr.APPROVED_OCR_ARTIFACTS]
    except Exception:  # noqa: BLE001 - the fixed list is the fallback
        return list(OCR_ZIPS)


def print_models(folder: Path) -> bool:
    """Print each expected model file. Return True if none is missing."""
    say("")
    say("== PDF model folder ==")
    source = ("DOCLING_ARTIFACTS_PATH" if os.environ.get("DOCLING_ARTIFACTS_PATH")
              else "the default in the home folder")
    say(f"folder: {folder} (from {source})")
    if not folder.is_dir():
        say("MISSING: the folder does not exist")
        return False
    complete = True
    for name, size in ocr_zips():
        path = folder / name
        if path.is_file():
            got = path.stat().st_size
            mark = "present" if got == size else "WRONG SIZE"
            complete &= got == size
            say(f"{mark}: {name} ({got} bytes, expected {size})")
        else:
            complete = False
            say(f"MISSING: {name} (expected {size} bytes)")
        pth = folder / f"{Path(name).stem}.pth"
        if pth.is_file():
            say(f"present: {pth.name} ({pth.stat().st_size} bytes)")
        else:
            complete = False
            say(f"MISSING: {pth.name}")
    for name in DOCLING_FOLDERS:
        path = folder / name
        if not path.is_dir():
            complete = False
            say(f"MISSING: {name}/")
            continue
        files = sorted(p for p in path.rglob("*")
                       if p.is_file() and ".cache" not in p.relative_to(path).parts)
        if not files:
            complete = False
        say(f"{'present' if files else 'EMPTY'}: {name}/ ({len(files)} files)")
        for item in files[:MAX_LISTED_FILES]:
            say(f"    {item.relative_to(path).as_posix()} "
                f"({item.stat().st_size} bytes)")
        if len(files) > MAX_LISTED_FILES:
            say(f"    ... and {len(files) - MAX_LISTED_FILES} more files")
    return complete


def check_torch() -> bool:
    say("")
    say("== torch import ==")
    try:
        torch = importlib.import_module("torch")
    except BaseException:  # noqa: BLE001 - a DLL error is an OSError
        say("FAIL: import torch failed:")
        say(traceback.format_exc().rstrip())
        return False
    say(f"OK: torch {getattr(torch, '__version__', '?')} from "
        f"{getattr(torch, '__file__', '?')}")
    return True


def convert(pdf: Path, folder: Path, seconds: int) -> bool:
    """Run the Docling converter of Survey Scribe on the PDF in this process."""
    say("")
    say("== conversion ==")
    say(f"PDF: {pdf} ({pdf.stat().st_size} bytes)")
    os.environ["DOCLING_ARTIFACTS_PATH"] = str(folder)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    try:
        docling = importlib.import_module("survey_scribe.sources.docling")
    except BaseException:  # noqa: BLE001 - report every failure
        say("FAIL: import survey_scribe.sources.docling failed:")
        say(traceback.format_exc().rstrip())
        return False
    outcome: dict = {}

    def work() -> None:
        try:
            blocked = getattr(docling, "_blocked_network", None)
            if blocked is None:
                outcome["result"] = docling.DoclingConverter()(str(pdf), str(folder))
            else:
                with blocked():
                    outcome["result"] = docling.DoclingConverter()(str(pdf), str(folder))
        except BaseException:  # noqa: BLE001 - the traceback is the result
            outcome["error"] = traceback.format_exc()

    say(f"The conversion runs in this process with a limit of {seconds} s.")
    started = time.monotonic()
    worker = threading.Thread(target=work, daemon=True)
    worker.start()
    worker.join(seconds)
    took = time.monotonic() - started
    if worker.is_alive():
        say(f"FAIL: the conversion did not end in {seconds} s.")
        return False
    if "error" in outcome:
        say(f"FAIL: the conversion stopped after {took:.1f} s:")
        say(outcome["error"].rstrip())
        return False
    result = outcome["result"]
    blocks = getattr(result, "blocks", ())
    tables = sum(1 for b in blocks if getattr(b, "table_rows", ()))
    say(f"OK: the conversion took {took:.1f} s.")
    say(f"pages: {getattr(result, 'page_count', '?')}")
    say(f"blocks: {len(blocks)} ({tables} tables)")
    coverage = getattr(result, "coverage", None)
    if coverage is not None:
        say(f"failed pages: {list(coverage.failed_units) or 'none'}")
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", help="a questionnaire PDF, or a folder "
                        "that holds one")
    args = parser.parse_args(argv)
    print_python()
    folder = models_folder()
    print_models(folder)
    check_torch()
    pdf = find_pdf(Path(args.target))
    if pdf is None:
        say("")
        say(f"FAIL: no PDF at {args.target}")
        return 1
    works = convert(pdf, folder, time_limit())
    say("")
    say("RESULT: the conversion works." if works
        else "RESULT: the conversion does not work.")
    return 0 if works else 1


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    # A conversion that did not end holds a thread. os._exit does not wait
    # for it.
    os._exit(code)
