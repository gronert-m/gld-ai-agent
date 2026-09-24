"""The entry command of the harmonization block: one front door.

    python3 Codes/harmonization/harmonize.py <survey folder>
    python3 Codes/harmonization/harmonize.py <survey folder> --status

The bare command starts the autopilot of pilot.py. The pilot shows
the plan, asks for one typed yes, and drives the whole chain: each
step runs as a subprocess whose prompts reach the person. See
pilot.py for the rules.

With --status the command only reads the survey folder and shows the
chain status: what the folder holds, which chain steps are done,
which step is next, and the exact command that runs it. The status
screen starts no billable step. A step whose command makes paid
model calls is printed with the word "billable", and the owner runs
it himself.

The status screen has two parts:

* The discovery banner. It says what the folder holds, with one D1..
  handle per finding: the raw datasets, the questionnaires, the
  technical reports, the prep-2 artifacts, the question indexes, the
  benchmarks cache, the cards, and the template do-file.
* The chain status. One line per chain step, in order. Each line says
  done, pending, or blocked on which step. The first pending step
  prints its command, ready to paste. The benchmark step is optional:
  "not fetched" never blocks the chain.

When cards exist, the status screen offers one key. Enter opens the
review loop of review.py, which is free and offline. Any other input
exits after the status.

Discovery is read-only. No model call, no network call and no file
write happens in this module. The screen goes through the theme of
theme.py on a terminal, and --plain or GLD_PLAIN gives the plain form.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shlex
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
ROOT = CODES.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import benchmarks  # noqa: E402
import question_index  # noqa: E402
import revisions  # noqa: E402
import theme  # noqa: E402

# The modules the printed commands name, relative to the repo root.
# Every printed command is built from these paths, and a test parses
# each printed command against its module's own argparse.
PREP_MODULE = Path("Codes/readiness/run_harmonization_prep.py")
ENCODE_MODULE = Path("Codes/harmonization/question_index.py")
SECTION_MODULE = Path("Codes/harmonization/section_agent.py")
VARIABLE_MODULE = Path("Codes/harmonization/variable_agent.py")
FIDELITY_MODULE = Path("Codes/harmonization/fidelity.py")
REVIEW_MODULE = Path("Codes/harmonization/review.py")

# The GLD schema folder the section and variable commands read.
GLD_SCHEMA = Path("Environment Prepping") / "GLD Schema"

# The first schema section the candidates command names. The owner
# changes it to the section he works on.
FIRST_SECTION = "DEM"

OFFER = "[enter] opens the review loop (free, offline); any other key exits."

# A survey master folder, the same pattern survey_paths keeps.
_MASTER = re.compile(r"[A-Za-z]{3}_\d{4}_[A-Za-z0-9-]+_V\d+_M(?:_V\d+_A_GLD)?")

# The review states the loop treats as still waiting, as review.py
# defines them, repeated here so discovery stays import-light.
_PENDING_STATES = {"pending", "pending_review"}


def _durable(text: str) -> str:
    """The text with any Windows drive alias replaced by the durable
    path. Elsewhere the helper does nothing."""
    path = str(CODES / "readiness")
    if path not in sys.path:
        sys.path.insert(0, path)
    try:
        from short_paths import durable_text  # noqa: PLC0415
    except ImportError:
        return text
    return durable_text(text)


def _command(module: Path, *arguments: Any) -> str:
    # The interpreter that runs this process runs the child too. A
    # bare python3 does not exist on Windows, where a store decoy
    # prints "Python was not found" instead (measured 2026-09-25).
    parts = [sys.executable, str(module)] + [str(a) for a in arguments]
    return " ".join(shlex.quote(part) for part in parts)


def _step(name: str, *, done: bool, detail: str = "",
          command: str | None = None, billable: bool = False,
          optional: bool = False, sub: list[str] | None = None) -> dict:
    return {"name": name, "done": done, "detail": detail,
            "command": command, "billable": billable,
            "optional": optional, "sub": sub or [], "state": ""}


# ---------------------------------------------------------------------------
# discovery (read-only)
# ---------------------------------------------------------------------------


def _roots(survey: Path) -> list[Path]:
    """The survey folder and its master or harmonized folders."""
    held = [survey]
    try:
        held += sorted(p for p in survey.iterdir()
                       if p.is_dir() and _MASTER.fullmatch(p.name))
    except OSError:
        pass
    return held


def _files_under(survey: Path, *tail: str) -> list[Path]:
    """The files under the tail folder of every root, copies once.

    The GLD convention copies the Doc folder into the derived
    folder, so the same document sits under two roots. A file whose
    name and bytes match an earlier find counts once, and the first
    root's copy (the master) wins. Two different files that share a
    name both stay, because a name proves nothing.
    """
    found: list[Path] = []
    seen: dict[str, bytes] = {}
    for root in _roots(survey):
        folder = root.joinpath(*tail)
        if not folder.is_dir():
            continue
        try:
            batch = sorted(p for p in folder.iterdir()
                           if p.is_file() and not p.name.startswith("."))
        except OSError:
            continue
        for path in batch:
            digest = _content_digest(path)
            if path.name in seen and seen[path.name] == digest:
                continue
            seen[path.name] = digest
            found.append(path)
    return found


def _content_digest(path: Path) -> bytes:
    """A digest of the file bytes, or a marker when unreadable."""
    try:
        with open(path, "rb") as handle:
            digest = hashlib.sha256()
            for piece in iter(lambda: handle.read(1 << 20), b""):
                digest.update(piece)
        return digest.digest()
    except OSError:
        return b"unreadable:" + str(path).encode("utf-8", "replace")


def _pdfs_under(survey: Path, *tail: str) -> list[Path]:
    return [p for p in _files_under(survey, *tail)
            if p.suffix.lower() == ".pdf"]


def _questionnaire_documents(survey: Path) -> tuple[list[Path], bool]:
    """The questionnaire documents and whether doc-review filed them.

    The doc-review filed list wins when it names any file. Without it
    the PDFs under Doc/Questionnaires stand in.
    """
    try:
        filed = question_index.questionnaire_candidates(survey)
    except Exception:
        filed = None
    if filed:
        return filed, True
    return _pdfs_under(survey, "Doc", "Questionnaires"), False


def _encode_state(survey: Path,
                  documents: list[Path]) -> list[dict[str, Any]]:
    """One row per questionnaire document: encoded or pending."""
    try:
        indexes = question_index.load_indexes(survey)
    except Exception:
        indexes = {}
    complete = {slug: index for slug, index in indexes.items()
                if not index.get("unread_pages")}
    by_name = {Path(str(index.get("document") or "")).name: slug
               for slug, index in complete.items()}
    rows = []
    for path in documents:
        encoded = (path.name in by_name
                   or question_index.slugify(path.name) in complete)
        rows.append({"name": path.name, "path": path, "encoded": encoded})
    return rows


def _load_cards(cards_dir: Path) -> tuple[list[dict], str | None]:
    if not cards_dir.is_dir():
        return [], None
    try:
        return revisions.load_current(cards_dir), None
    except Exception as exc:
        return [], f"the cards could not be read: {exc}"


def _card_counts(cards: list[dict]) -> dict[str, int]:
    approved = sum(1 for c in cards
                   if (c.get("review") or {}).get("state") == "approved")
    flagged = sum(1 for c in cards
                  if (c.get("checker") or {}).get("verdict") == "flag")
    pending = len(cards) - approved
    return {"total": len(cards), "approved": approved,
            "flagged": flagged, "pending": pending}


def _first_candidate_variable(candidate_files: list[Path]) -> str:
    for path in candidate_files:
        try:
            artifact = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        entries = artifact.get("entries")
        if isinstance(entries, dict) and entries:
            return sorted(entries)[0]
    return "age"


def _benchmark_states(cache: Path, cards_dir: Path,
                      cards: list[dict]) -> dict[str, int]:
    """The D6 per-card counts. A failure never breaks the screen."""
    try:
        return benchmarks.card_states(cache, cards_dir,
                                      ROOT / GLD_SCHEMA, cards)
    except Exception:  # noqa: BLE001 - discovery stays read-only
        return {"declared": 0, "attached": 0}


def discover(survey: Path) -> dict[str, Any]:
    """Every fact the screen shows, from one read-only walk."""
    survey = Path(survey)
    work_harm = question_index.harmonization_folder(survey)
    documents, filed = _questionnaire_documents(survey)
    cards_dir = work_harm / "cards"
    cards, cards_problem = _load_cards(cards_dir)
    cache = work_harm / benchmarks.CACHE_NAME
    if not cache.is_file():
        beside = benchmarks.cache_path(survey)
        if beside.is_file():
            cache = beside
    prep = work_harm.parent / "harmonization-prep"
    try:
        candidate_files = sorted(work_harm.glob("candidates-*.json"))
    except OSError:
        candidate_files = []
    return {
        "survey": survey,
        "raw": _files_under(survey, "Data", "Original"),
        "documents": documents,
        "filed_by_doc_review": filed,
        "technical": _files_under(survey, "Doc", "Technical"),
        "classification": prep / "dataset-classification.json",
        "plan": prep / "assembly-plan.json",
        "manifest": (question_index.index_folder(survey)
                     / question_index.MANIFEST_NAME),
        "encode": _encode_state(survey, documents),
        "benchmarks_path": cache,
        "benchmarks_fetched": cache.is_file(),
        "benchmark_states": _benchmark_states(cache, cards_dir, cards),
        "candidate_files": candidate_files,
        "cards_dir": cards_dir,
        "cards": cards,
        "cards_problem": cards_problem,
        "card_counts": _card_counts(cards),
        "template_do": work_harm / f"{survey.name}_ALL.do",
    }


# ---------------------------------------------------------------------------
# the chain status
# ---------------------------------------------------------------------------


def chain_status(found: dict[str, Any],
                 survey_argument: str | None = None) -> list[dict]:
    """One entry per chain step, in order, with its command.

    Each entry carries name, state (done, pending, blocked on <step>,
    or the optional wording), the command that runs the step, and
    whether that command is billable. Only the first pending required
    step's command is printed; the rest stay data.
    """
    survey_arg = str(survey_argument or found["survey"])
    prep_command = _command(PREP_MODULE, survey_arg)
    schema = str(GLD_SCHEMA)

    steps = []
    steps.append(_step("prep-2 classification",
                       done=found["classification"].is_file(),
                       command=prep_command))
    steps.append(_step("prep-2 assembly", done=found["plan"].is_file(),
                       command=prep_command))

    rows = found["encode"]
    unencoded = [row for row in rows if not row["encoded"]]
    sub = [f"{row['name']}: "
           + ("encoded" if row["encoded"] else "pending")
           for row in rows]
    if not rows:
        encode_done = False
        encode_detail = ("no questionnaire PDF was found under "
                         "Doc/Questionnaires")
        encode_command = None
    else:
        encode_done = not unencoded
        encode_detail = (f"{len(rows) - len(unencoded)} of {len(rows)} "
                         "encoded")
        first = unencoded[0]["path"] if unencoded else rows[0]["path"]
        encode_command = _command(ENCODE_MODULE, survey_arg,
                                  "--document", first)
    steps.append(_step("encode questionnaires", done=encode_done,
                       detail=encode_detail, command=encode_command,
                       billable=True, sub=sub))

    steps.append(_step(
        "fetch benchmarks", done=found["benchmarks_fetched"],
        detail=("fetched" if found["benchmarks_fetched"]
                else "not fetched; optional, not a blocker"),
        optional=True))

    steps.append(_step(
        "section candidates", done=bool(found["candidate_files"]),
        command=_command(SECTION_MODULE, survey_arg, "candidates",
                         "--section", FIRST_SECTION,
                         "--gld-schema", schema),
        billable=True))

    counts = found["card_counts"]
    steps.append(_step(
        "variable coding (cards)", done=counts["total"] > 0,
        detail=(f"{counts['total']} cards ({counts['approved']} "
                f"approved, {counts['flagged']} flagged, "
                f"{counts['pending']} pending)"
                if counts["total"] else ""),
        command=_command(VARIABLE_MODULE, survey_arg,
                         _first_candidate_variable(
                             found["candidate_files"]),
                         "--gld-schema", schema,
                         "--candidates",
                         (found["candidate_files"][0]
                          if found["candidate_files"]
                          else found["cards_dir"].parent
                          / f"candidates-{FIRST_SECTION.lower()}.json")),
        billable=True))

    cards = found["cards"]
    unstamped = [c for c in cards
                 if "stata_agrees" not in (c.get("numbers") or {})]
    fidelity_section = str(unstamped[0].get("section")) if unstamped \
        else (str(cards[0].get("section")) if cards else FIRST_SECTION)
    steps.append(_step(
        "Stata fidelity", done=bool(cards) and not unstamped,
        detail=(f"{len(cards) - len(unstamped)} of {len(cards)} cards "
                "stamped" if cards else ""),
        command=_command(FIDELITY_MODULE, survey_arg,
                         "--section", fidelity_section)))

    steps.append(_step(
        "review", done=bool(cards) and counts["pending"] == 0,
        detail=(f"{counts['approved']} of {counts['total']} approved"
                if cards else ""),
        command=_command(REVIEW_MODULE, survey_arg)))

    first_pending = None
    for step in steps:
        if step["done"]:
            step["state"] = "done"
        elif step["optional"]:
            step["state"] = step["detail"] or "optional"
        elif first_pending is None:
            first_pending = step
            step["state"] = "pending"
        else:
            step["state"] = f"blocked on {first_pending['name']}"
    return steps


def next_step(steps: list[dict]) -> dict | None:
    """The first pending required step, or None when the chain is
    complete."""
    for step in steps:
        if step["state"] == "pending":
            return step
    return None


# ---------------------------------------------------------------------------
# the screen
# ---------------------------------------------------------------------------


def _names(paths: list[Path], limit: int = 5) -> str:
    names = [p.name for p in paths]
    if len(names) > limit:
        names = names[:limit] + [f"and {len(names) - limit} more"]
    return ", ".join(names)


def _benchmark_line(found: dict[str, Any]) -> str:
    """The D6 value: the fetch state, plus the per-card state when
    any current card declares benchmark rows."""
    if not found["benchmarks_fetched"]:
        return "not fetched (optional)"
    states = found.get("benchmark_states") or {}
    declared = int(states.get("declared") or 0)
    if not declared:
        return "fetched"
    attached = int(states.get("attached") or 0)
    line = f"fetched, on {attached} of {declared} declared cards"
    pending = declared - attached
    if pending:
        line += f" ({pending} pending sweep)"
    return line


def render(found: dict[str, Any], steps: list[dict]) -> str:
    """The whole screen as plain text. The theme adds chrome only."""
    counts = found["card_counts"]
    encode_rows = found["encode"]
    encoded = sum(1 for row in encode_rows if row["encoded"])
    filed_word = " (filed by doc-review)" if found["filed_by_doc_review"] \
        else ""
    banner = [
        ("raw datasets", (f"{len(found['raw'])}: {_names(found['raw'])}"
                          if found["raw"] else "none found under "
                          "Data/Original")),
        ("questionnaires", (f"{len(found['documents'])}{filed_word}: "
                            f"{_names(found['documents'])}"
                            if found["documents"] else "none found")),
        ("technical reports", (f"{len(found['technical'])}: "
                               f"{_names(found['technical'])}"
                               if found["technical"] else "none found")),
        ("prep-2 artifacts",
         "classification "
         + ("present" if found["classification"].is_file() else "absent")
         + "; assembly plan "
         + ("present" if found["plan"].is_file() else "absent")),
        ("question indexes", (f"{encoded} of {len(encode_rows)} encoded"
                              if encode_rows else "none")),
        ("benchmarks", _benchmark_line(found)),
        ("cards", (f"{counts['total']} ({counts['approved']} approved, "
                   f"{counts['flagged']} flagged, "
                   f"{counts['pending']} pending)"
                   if counts["total"] else "none yet")),
        ("template do-file", found["template_do"].name
         if found["template_do"].is_file() else "none yet"),
    ]
    lines = [f"survey: {found['survey'].name}", "", "discovery"]
    for position, (label, value) in enumerate(banner, 1):
        lines.append(f"  D{position}  {label:<18} {value}")
    if found["cards_problem"]:
        lines.append("  " + found["cards_problem"])
    lines += ["", "chain status"]
    for position, step in enumerate(steps, 1):
        lines.append(f"  {position}. {step['name']:<24} {step['state']}")
        if step["name"] == "encode questionnaires":
            for row in step["sub"]:
                lines.append(f"       {row}")
        elif step["detail"] and step["done"] and not step["optional"]:
            lines.append(f"       {step['detail']}")
    lines.append("")
    held = next_step(steps)
    if held is None:
        lines.append("the chain is complete.")
    elif held["command"] is None:
        lines.append(f"next: {held['name']}. {held['detail']}.")
    else:
        word = " (billable)" if held["billable"] else ""
        lines.append(f"next{word}: {held['command']}")
        if held["billable"]:
            lines.append("      this command makes paid model calls; "
                         "run it yourself.")
    return _durable("\n".join(lines))


_HANDLE = re.compile(r"^(  )(D\d+|\d+\.)(\s)")


def themed_screen(text: str, survey: Path) -> str:
    """The themed form: the box, the cyan rules and the cyan handles.

    Chrome only. Strip the ANSI codes, the box and the rules, and the
    plain text comes back line for line.
    """
    out = [theme.box("GLD HARMONIZATION · " + survey.name)]
    for line in text.split("\n"):
        if line in ("discovery", "chain status"):
            out.append(theme.rule(line))
            continue
        matched = _HANDLE.match(line)
        if matched:
            line = (matched.group(1) + theme._CYAN + matched.group(2)
                    + theme._RESET
                    + line[len(matched.group(1))
                           + len(matched.group(2)):])
        out.append(line)
    return "\n".join(out)


# ---------------------------------------------------------------------------
# the command
# ---------------------------------------------------------------------------


def _module_by_path(name: str, filename: str):
    import importlib.util  # noqa: PLC0415

    module = sys.modules.get(name)
    if module is None:
        spec = importlib.util.spec_from_file_location(
            name, HERE / filename)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    return module


def _review_module():
    return _module_by_path("harmonization_review", "review.py")


def _pilot_module():
    return _module_by_path("harmonization_pilot", "pilot.py")


def run(survey_dir: Path | str, *, plain: bool = False,
        stream: Any = None, ask: Callable | None = None,
        loop_factory: Callable | None = None) -> int:
    """The whole command: discover, show, offer the review loop.

    ``ask`` reads one line (the tests inject a scripted keyboard) and
    ``loop_factory`` builds the review loop (the tests inject one).
    The return value is the exit code.
    """
    stream = stream if stream is not None else sys.stdout
    survey = Path(survey_dir)
    if not survey.is_dir():
        print(_durable(f"the survey folder {survey} does not exist. "
                       "Check the path; nothing was written."),
              file=stream)
        return 1
    themed_on = (not plain and theme.stream_wants(stream)
                 and theme.enable_vt())
    found = discover(survey)
    steps = chain_status(found, survey_argument=str(survey_dir))
    text = render(found, steps)
    print(themed_screen(text, survey) if themed_on else text,
          file=stream)
    if not found["cards"]:
        return 0
    print(OFFER, file=stream)
    try:
        answer = str((ask or input)("harmonization > ") or "")
    except EOFError:
        return 0
    if answer.strip():
        return 0
    if loop_factory is not None:
        loop_factory().run()
        return 0
    review = _review_module()
    review.ReviewLoop(survey, cards_dir=found["cards_dir"],
                      ask=ask, stream=stream, plain=plain).run()
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder the run works on")
    parser.add_argument("--status", action="store_true",
                        help="show the read-only chain status and "
                             "exit; nothing runs")
    parser.add_argument("--plain", action="store_true",
                        help="show the unthemed, uncolored screen")
    parser.add_argument("--gld-schema", type=Path,
                        default=ROOT / GLD_SCHEMA,
                        help="the GLD Schema folder with the VAR "
                             "pages (default: the repository's own)")
    parser.add_argument("--headless", action="store_true",
                        help="a requested run with no keyboard: the "
                             "plan prints, no question is asked, and "
                             "the per-section review is skipped")
    parser.add_argument("--consent-recorded", action="store_true",
                        help="the request file recorded the billable "
                             "consent (--allow-billable "
                             "harmonization); without it a headless "
                             "run stops before the first billable "
                             "step")
    args = parser.parse_args(argv)
    if args.status:
        sys.exit(run(args.survey_dir, plain=args.plain))
    sys.exit(_pilot_module().run(args.survey_dir,
                                 gld_schema=args.gld_schema,
                                 headless=args.headless,
                                 consent_recorded=args.consent_recorded))


if __name__ == "__main__":
    main()
