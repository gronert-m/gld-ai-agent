"""The card review loop of design note step 7.

The loop is driven entirely by the card files on disk, under
Work/harmonization/cards. It works offline: it makes no model call
and no network call, so it adds no billable step and needs no
consent. The one model-shaped action, the spawn of a variable agent
after a typed note, goes through a seam: a callable injected by the
caller. The simulator and the tests inject scripted fakes. The run has
no spawn connected yet, so the s key saves the note on the card and
says so.

The keys, from the approved screens and the owner's 2026-09-23
rulings:

* ``a`` approves. The stamp (review.state, approved_by, approved_at)
  lands in the card file immediately, through the card revision
  machinery, so a kill between two cards loses nothing.
* ``k`` skips. The card returns at the end of its section, where the
  loop offers the skipped cards once.
* ``s <note>`` spawns the variable agent through the seam with the
  whole card plus the note. The answer comes back as a SUMMARY, not a
  reprinted card: the note, the changed logic lines, the refreshed
  NUMBERS line, and "flag cleared" or the remaining flags. The person
  approves from that summary. The note and the outcome land in
  review.history. Without a seam, the note lands in review.history
  through the same stamp, and the screen says that spawn is not
  connected yet.
* ``u`` undoes the last approval or skip of this session, one level.
* ``p`` opens the cited questionnaire page of the card's first SOURCE
  row with the platform opener. The row's question reference carries
  the document slug, so the key opens the right PDF's page. An old
  card without a slug uses the one encoded questionnaire that holds
  the cited question id. No viewer dependency: when opening fails,
  the loop prints the path.

The --section flag reviews one section's cards only, with the same
keys, the same stamps, and the same template write at the end when
approvals exist. The pilot calls the loop this way, once per section,
with --no-sweep, because the pilot compared the benchmark rates just
before the review. A review by hand still compares them first.

Within a section the order is: the cards that the loop opened again,
then the flagged cards, then the cards with transforms, then the clean
cards. A card counts as flagged when its checker says flag, or when a
card that it uses changed after the run coded it. Card numbers (the
template bearings) come from one stable order: the sections in
SECTION_ORDER (a section code such as LAB counts as its name),
unknown sections after them alphabetically, and the variables
alphabetically inside a section.

The counts on the screen are the counts of the run (the mock of
2026-09-25, screens 7 and 9). A section holds the variables of its
source list, the saved result of the source search. Without a source
list, it holds the VAR pages of the GLD Schema folder that the run
names (GLD_SCHEMA_DIR or ``gld_schema``). The variables of its cards
are always in it. This is the rule of progress.Tasks, so the review
says "total 23 of 176" where the pilot says "approved 23 of 176
variables". A review by hand with no named schema folder counts the
source lists and the cards only, and invents no number.

An approved card that got a new flag after its approval opens again
(decision 3 of the mock). A new flag is a checker flag that the card
did not have when the person approved it, or a card that it uses whose
coding changed after the approval. A Stata stamp, a checker verdict or
an approval on the card that it uses is no change: the loop compares
the coding members only (revisions.coding_fingerprint) and dates the
change by the attempt that brought the new coding. The loop stamps the card
pending, keeps the old approval in review.history, and shows the card
first in the review of its section. A caller that opens the review
only when a card waits (the pilot) can call ``reopen_new_flags`` first.

Every stamp goes through ``revisions.save_current`` with its
allow-list, so review writes stay revision-safe. This module pokes no
JSON directly.

The screens follow the mock. On a terminal that takes VT processing
the screen is styled: the section rule, the bar line above each card,
the glyphs, the colors and the dim second key line. A pipe, a log,
GLD_PLAIN, GLD_THEME=plain, the --plain flag and a console that
refuses VT processing get the plain form: the same words, no color, no
glyph, no bar and no live line. The theme decision lands once, at loop
start. Inside the pilot (GLD_PILOT=1) the loop prints no box, no
resume banner and no template line, because the pilot prints its own.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import getpass
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import card as card_mod  # noqa: E402
import progress  # noqa: E402
import revisions  # noqa: E402
import theme  # noqa: E402

# The template order of the GLD blocks. A section outside this list
# sorts after these, alphabetically.
SECTION_ORDER = ("survey", "geography", "demography", "education",
                 "training", "labor", "migration")

# The review states the loop treats as still waiting.
PENDING_STATES = {"pending", "pending_review"}

# The answers of the review, in the words of the mock (section 9.2).
KEY_HINT = "Press a, k, u or p, or type s and a note."
NOTE_HINT = ("Type the note after s, for example: s exclude unpaid "
             "family work")
NOTHING_TO_UNDO = ("There is nothing to undo. The review can undo only "
                   "your last answer.")
INPUT_ENDED = ("The input ended, so the review stops here. Each answer "
               "so far is saved.")
SPAWN_NOT_CONNECTED = "Spawn is not connected yet."
SPAWN_SAVED = "The review saved your note on the card."
SPAWN_NEXT = "Skip the card with k, and change it by hand."

# The review order, in the words of the section frame.
ORDER_WORDS = ("flags", "transforms", "clean")

# The rare key under the approve row.
UNDO_KEY = "[u]ndo last"

# The widest line of the section states in the banner of a review by
# hand. Seven sections fit on two lines.
BANNER_WIDTH = 80

# A source list is Work/harmonization/candidates-<section>.json, with
# the section spelling of section_state.section_slug.
_SECTION_SLUG = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,63}")

# One block label line of a rendered card, as card._label draws it.
_LABEL = re.compile(r"^  (WHAT|SOURCE|UNIVERSE|LOGIC|MAP|NUMBERS|BENCHMARK"
                    r"|TRANSFORM|AGENT NOTES|CHECKER)(?= )")

# A table rule line: dashes and spaces only, at least two dashes.
_TABLE_RULE = re.compile(r"^\s+-[-\s]*-\s*$")


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _moment(text: Any) -> datetime | None:
    """One ISO time as an aware UTC datetime, or None."""
    raw = str(text or "").strip()
    if not raw:
        return None
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        held = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if held.tzinfo is None:
        held = held.replace(tzinfo=timezone.utc)
    return held.astimezone(timezone.utc)


def _state(card: dict) -> str:
    return str((card.get("review") or {}).get("state") or "pending")


def _is_pending(card: dict) -> bool:
    return _state(card) in PENDING_STATES


def _is_flagged(card: dict) -> bool:
    return (card.get("checker") or {}).get("verdict") == "flag"


def _flag_key(flag: dict) -> tuple[str, str]:
    return (str(flag.get("kind") or ""), str(flag.get("text") or ""))


def section_name(label: Any) -> str:
    """The section name a person reads. A schema code (SUR, LAB) and a
    name in any case give the name of SECTION_ORDER; another label
    stays as it is."""
    text = str(label if label is not None else "").strip()
    named = progress.SECTION_NAMES.get(text.upper())
    if named:
        return named
    if text.casefold() in SECTION_ORDER:
        return text.casefold()
    return text


def _section_rank(name: str) -> tuple:
    held = section_name(name)
    try:
        return (0, SECTION_ORDER.index(held), "")
    except ValueError:
        return (1, 0, held)


def order_cards(cards: list[dict]) -> list[dict]:
    """The stable template order that assigns the card numbers."""
    return sorted(cards, key=lambda c: (_section_rank(str(c.get("section"))),
                                        str(c.get("variable"))))


def names_text(names: list[str]) -> str:
    """Up to five names in full. More names show as the first two and a
    count, for example "weight_m, weight_q and 14 more"."""
    names = [str(name) for name in names]
    if len(names) <= 5:
        return ", ".join(names)
    return f"{', '.join(names[:2])} and {len(names) - 2} more"


def _and(names: list[str]) -> str:
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


def _schema_sections(gld_schema: Path | str | None) -> dict[str, set[str]]:
    """The GLD variables of each section of a GLD Schema folder, from
    its VAR page names. Empty without a folder."""
    if gld_schema is None:
        return {}
    root = Path(gld_schema)
    held: dict[str, set[str]] = {}
    try:
        folders = sorted(root.iterdir())
    except OSError:
        return {}
    for folder in folders:
        try:
            if (not folder.is_dir() or folder.name.startswith(".")
                    or not any(folder.glob("VAR-*.md"))):
                continue
        except OSError:
            continue
        held.setdefault(section_name(folder.name), set()).update(
            progress.schema_variables(root, folder.name))
    return held


def _source_lists(work: Path | str | None) -> dict[str, set[str]]:
    """The variables that each saved source list names. A file that
    cannot be read is left out."""
    if work is None:
        return {}
    held: dict[str, set[str]] = {}
    try:
        files = sorted(Path(work).glob("candidates-*.json"))
    except OSError:
        return {}
    for path in files:
        slug = path.stem[len("candidates-"):]
        if not _SECTION_SLUG.fullmatch(slug):
            continue
        entries = progress.source_entries(path)
        if entries is None:
            continue
        held.setdefault(section_name(slug), set()).update(
            str(name) for name in entries)
    return held


def run_variables(cards: list[dict], work: Path | str | None = None,
                  gld_schema: Path | str | None = None
                  ) -> dict[str, list[str]]:
    """The GLD variables of the run, section by section, in template
    order.

    A section holds the variables of its source list in ``work``, or,
    without one, the VAR pages of ``gld_schema``. The variables of its
    cards are always in it. Without ``work`` and ``gld_schema`` the
    cards alone decide.
    """
    schema = _schema_sections(gld_schema)
    lists = _source_lists(work)
    held: dict[str, set[str]] = {}
    for name, names in schema.items():
        held[name] = set(lists.get(name, names))
    for name, names in lists.items():
        held.setdefault(name, set()).update(names)
    for card in cards:
        held.setdefault(section_name(card.get("section")), set()).add(
            str(card.get("variable")))
    return {name: sorted(held[name])
            for name in sorted(held, key=_section_rank)}


def template_places(cards: list[dict],
                    variables: dict[str, list[str]] | None = None
                    ) -> dict[str, dict]:
    """One place per variable: the section bearing, the survey-wide
    card number, and the shared variable-to-number map the UNIVERSE
    dependency tail reads.

    ``variables`` is the run's list of ``run_variables``. Without it
    the cards alone are numbered, in the same order. The dependency map
    holds only the variables that have a card, so a dependency without
    a card shows its bare name.
    """
    if variables is None:
        variables = run_variables(cards)
    numbers: dict[str, int] = {}
    number = 0
    for held in variables.values():
        for variable in held:
            number += 1
            numbers.setdefault(variable, number)
    with_card = {str(card.get("variable")) for card in cards}
    known = {name: numbers[name] for name in with_card if name in numbers}
    places: dict[str, dict] = {}
    for section, held in variables.items():
        for position, variable in enumerate(held, 1):
            places.setdefault(variable, {
                "section": section, "n": position, "of": len(held),
                "card": numbers[variable], "cards": known})
    return places


def review_order(cards: list[dict],
                 flagged: Callable[[dict], bool] | None = None
                 ) -> list[dict]:
    """Flagged first, then cards with transforms, then clean; the
    template order inside each group. ``flagged`` decides which card
    counts as flagged; the default reads the checker verdict."""
    is_flagged = flagged or _is_flagged
    marked = [c for c in cards if is_flagged(c)]
    transforms = [c for c in cards if not is_flagged(c)
                  and (c.get("transforms") or [])]
    clean = [c for c in cards if not is_flagged(c)
             and not (c.get("transforms") or [])]
    return marked + transforms + clean


class _Live:
    """One live line on a styled screen. The session enabled VT
    processing already, so this line never asks the console again
    (progress.LiveLine would). The line rewrites in place each second,
    is cut to the window width minus 1, and clears at the end."""

    def __init__(self, stream: Any, render: Callable[[], str]) -> None:
        self._stream = stream
        self._render = render
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def _write(self, text: str) -> None:
        try:
            self._stream.write(text)
            self._stream.flush()
        except (OSError, ValueError):
            pass

    def _draw(self) -> None:
        width = max(shutil.get_terminal_size((100, 24)).columns - 1, 20)
        try:
            text = self._render()
        except Exception:  # noqa: BLE001 - a clock never stops a review
            return
        with self._lock:
            self._write("\r\x1b[J" + progress.cut(text, width))

    def start(self) -> "_Live":
        self._draw()
        self._thread = threading.Thread(target=self._tick, daemon=True)
        self._thread.start()
        return self

    def _tick(self) -> None:
        while not self._stop.wait(1.0):
            self._draw()

    def finish(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        with self._lock:
            self._write("\r\x1b[J")


def open_with_platform(path: Path) -> None:
    """The platform opener: os.startfile on Windows, open on macOS,
    xdg-open elsewhere. No viewer dependency."""
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.run(["open", str(path)], check=True)
    else:
        subprocess.run(["xdg-open", str(path)], check=True)


class ReviewLoop:
    """One review session over the current cards of one survey.

    ``ask`` reads one line (the tests inject a scripted keyboard),
    ``say`` takes one message (the tests collect the plain lines; the
    default prints to ``stream``), ``spawn`` is the variable-agent seam
    (a callable taking the whole card and the note, returning the
    refreshed card), and ``opener`` opens a questionnaire page file.
    ``actor`` is the name the approval stamp records. ``no_sweep``
    skips the comparison with the benchmark rates. ``quiet`` is the
    form inside the pilot; the default reads GLD_PILOT.
    """

    def __init__(self, survey_root: Path | str, *,
                 cards_dir: Path | str | None = None,
                 ask: Callable | None = None,
                 say: Callable | None = None,
                 spawn: Callable | None = None,
                 opener: Callable | None = None,
                 actor: str | None = None,
                 legend: dict | None = None,
                 stream: Any = None,
                 plain: bool = False,
                 gld_schema: Path | str | None = None,
                 sweep: Callable | None = None,
                 section: str | None = None,
                 no_sweep: bool = False,
                 quiet: bool | None = None) -> None:
        self.survey = Path(survey_root)
        # ``section`` filters the session to one section's cards.
        # Without it the loop reviews every section.
        self._section = str(section) if section else None
        # The counts read the schema folder that the run names: the
        # argument, or GLD_SCHEMA_DIR from the pilot. The comparison
        # with the benchmark rates reads the pages of the same folder,
        # or the repository's own.
        named = (str(gld_schema) if gld_schema else
                 os.environ.get(progress.ENV_SCHEMA, "").strip())
        self._count_schema = Path(named) if named else None
        self._gld_schema = (Path(gld_schema) if gld_schema
                            else progress.schema_folder())
        self._sweep = sweep
        self._no_sweep = bool(no_sweep)
        self._quiet = progress.quiet() if quiet is None else bool(quiet)
        if cards_dir is None:
            import fidelity  # noqa: PLC0415

            cards_dir = fidelity.cards_folder(self.survey)
        self.cards_dir = Path(cards_dir)
        self._ask = ask or input
        self._stream = stream if stream is not None else sys.stdout
        self._hook = say
        self._spawn = spawn
        self._opener = opener or open_with_platform
        self.actor = str(actor or "").strip() or getpass.getuser()
        self._legend = legend
        # --plain gives exactly the plain form. The theme decision
        # itself lands once, at loop start, in run().
        self._plain = bool(plain)
        self._styled = False
        self._glyphs = "plain"
        self._marks = theme.GLYPH_SETS["plain"]
        self._last: tuple[str, str] | None = None
        self._cards: dict[str, dict] = {}
        self._places: dict[str, dict] = {}
        self._variables: dict[str, list[str]] = {}
        # The cards that this session opened again, with the kind of
        # the new flag: "upstream", "benchmark" or "flag".
        self._reopened: dict[str, str] = {}
        self._announced: set[str] = set()
        self.total = 0

    # ------------------------------------------------------------------
    # output
    # ------------------------------------------------------------------

    def _decide_theme(self) -> None:
        """The one theme decision of the session. theme.enable_vt runs
        at most once, here. A console that refuses VT processing drops
        the whole session to the plain form."""
        styled = False
        if (self._hook is None and not self._plain
                and theme.stream_wants(self._stream)):
            styled = theme.enable_vt()
        self._styled = styled
        self._glyphs = theme.glyph_set(self._stream) if styled else "plain"
        self._marks = theme.GLYPH_SETS[self._glyphs]

    def _say(self, text: str = "") -> None:
        """One message: one line, or a whole card."""
        if self._hook is not None:
            self._hook(text)
            return
        try:
            print(text, file=self._stream, flush=True)
        except (OSError, ValueError):
            pass

    def _c(self, color: str, text: str) -> str:
        return theme.paint(color, text) if self._styled else str(text)

    @property
    def _sep(self) -> str:
        """The separator between two parts of one line."""
        return (" " + self._c("dim", "·") + " ") if self._styled else ", "

    @property
    def _sep_text(self) -> str:
        """The separator inside a line that is dim as a whole."""
        return " · " if self._styled else ", "

    def _line(self, text: str = "", indent: int = 2) -> None:
        if not text:
            self._say("")
            return
        pad = indent if self._styled else max(indent - 2, 0)
        self._say(" " * pad + str(text))

    def _dim(self, text: str, indent: int = 2) -> None:
        self._line(self._c("dim", text), indent)

    def _mark(self, kind: str, text: str, *, whole: bool = False,
              indent: int = 2) -> None:
        """One status line: done (green), flag (yellow) or fail (red).
        The plain form writes the mark word in a column of six."""
        color = {"done": "g", "flag": "y", "fail": "r"}[kind]
        glyph = self._marks[kind]
        if self._styled:
            body = (self._c(color, f"{glyph} {text}") if whole
                    else self._c(color, glyph) + " " + text)
            self._line(body, indent)
            return
        self._line(f"{glyph:<6}{text}", indent)

    def _rule(self, title: str) -> None:
        self._say("")
        self._say(theme.rule(title) if self._styled
                  else theme.plain_rule(title))

    def _shown(self, path: Path | str) -> str:
        """A path from the folder that holds Work, as the mock prints
        it. A path outside a Work folder prints in full."""
        parts = Path(path).parts
        if "Work" in parts:
            at = len(parts) - 1 - list(reversed(parts)).index("Work")
            return str(Path(*parts[at:]))
        return str(path)

    # ------------------------------------------------------------------
    # the session
    # ------------------------------------------------------------------

    def legend(self) -> dict:
        if self._legend is not None:
            return self._legend
        context = self.cards_dir.parent / "survey_context.json"
        self._legend = {}
        try:
            datasets = (json.loads(context.read_text(encoding="utf-8"))
                        .get("datasets") or {})
            # survey_context maps handle to filename; the renderer
            # wants filename to handle.
            self._legend = {name: handle
                            for handle, name in datasets.items()}
        except Exception:
            pass
        return self._legend

    def _legend_line(self) -> str | None:
        """The dataset legend of the section frame, for example
        "D1 persons.dta · D2 jobs.dta"."""
        legend = self.legend()
        if not legend:
            return None

        def rank(pair: tuple[str, str]) -> tuple:
            digits = re.sub(r"\D", "", str(pair[0]))
            return (int(digits) if digits else 0, str(pair[0]))

        pairs = sorted(((str(handle), str(name))
                        for name, handle in legend.items()), key=rank)
        return self._sep_text.join(f"{handle} {name}"
                                   for handle, name in pairs)

    def run(self) -> dict[str, Any]:
        self._decide_theme()
        try:
            cards = revisions.load_current(self.cards_dir)
        except (OSError, ValueError) as exc:
            self._mark("fail", "The review cannot read the saved cards in "
                               f"{self._shown(self.cards_dir)}.", whole=True)
            self._dim(str(exc), 4)
            self._line("Nothing changed. Check the file that the error "
                       "names, then open the review again.", 4)
            return {"approved": 0, "skipped": 0, "stopped": True,
                    "failed": True}
        if not cards:
            self._dim("There is no card to review. The folder "
                      f"{self._shown(self.cards_dir)} is empty.")
            return {"approved": 0, "skipped": 0, "stopped": False}
        self._cards = {card["variable"]: card for card in cards}
        self._variables = run_variables(cards, self.cards_dir.parent,
                                        self._count_schema)
        self._places = template_places(cards, self._variables)
        self.total = sum(len(held) for held in self._variables.values())
        grouped = self._grouped(cards)
        if self._section is not None:
            wanted = section_name(self._section)
            grouped = [(name, held) for name, held in grouped
                       if name == wanted]
            if not grouped:
                self._dim(f"{wanted} has no card to review yet.")
                return {"approved": 0, "skipped": 0, "stopped": False}
        for _, held in grouped:
            self._reopen(held)
        if not self._quiet:
            self._opening(grouped)
        stopped = False
        for name, held in grouped:
            if not any(_is_pending(c) or _state(c) == "skipped"
                       for c in held):
                continue
            if not self._run_section(name, held):
                stopped = True
                break
        approved = sum(1 for c in self._cards.values()
                       if _state(c) == "approved")
        if approved:
            self._write_template(approved)
        return {"approved": approved,
                "skipped": sum(1 for c in self._cards.values()
                               if _state(c) == "skipped"),
                "stopped": stopped}

    def _grouped(self, cards: list[dict]) -> list[tuple[str, list[dict]]]:
        held: dict[str, list[dict]] = {}
        for card in order_cards(cards):
            held.setdefault(section_name(card.get("section")),
                            []).append(card)
        return list(held.items())

    def _counts(self, name: str) -> tuple[int, int, int, int, int]:
        """(approved in the section, variables of the section, approved
        in the run, variables of the run, the run share in percent).

        An approved card that the pilot marked for coding again (a stale
        card, GLD_STALE) does not count as approved, as in the plan and
        the run line of the pilot (progress.Tasks)."""
        variables = self._variables.get(name) or []
        approved = sum(1 for variable in variables
                       if self._counts_as_approved(
                           self._cards.get(variable, {})))
        total = sum(1 for card in self._cards.values()
                    if self._counts_as_approved(card))
        share = (100 * total) // self.total if self.total else 0
        return approved, len(variables), total, self.total, share

    def _counts_as_approved(self, card: dict) -> bool:
        if _state(card) != "approved":
            return False
        import progress  # noqa: PLC0415

        mark = progress.stale_marks()["cards"].get(
            str(card.get("variable") or ""))
        return mark is None or progress.card_mark(card) != mark

    def _write_template(self, approved: int) -> None:
        """The run's end writes the GLD template do-file from the
        approved cards. The person runs the file in Stata; the loop
        never runs Stata. Inside the pilot the pilot prints the line."""
        import template_builder  # noqa: PLC0415

        path = template_builder.write_do(self.survey,
                                         cards_dir=self.cards_dir)
        if self._quiet:
            return
        self._dim(f"template: {self._shown(path)} ({approved:,} of "
                  f"{progress.count(self.total, 'variable')})")

    # ------------------------------------------------------------------
    # the opening of a review by hand
    # ------------------------------------------------------------------

    def _opening(self, grouped: list[tuple[str, list[dict]]]) -> None:
        """The box, the section states and one yellow line for each
        kind of card that needs the person (the mock, screen 17)."""
        resuming = bool(self._reopened) or any(
            _state(card) in ("approved", "skipped")
            for card in self._cards.values())
        title = (f"GLD HARMONIZATION · {self.survey.name} · "
                 + ("resuming" if resuming else "starting"))
        self._say(theme.box(title) if self._styled
                  else theme.plain_box(title))
        if resuming:
            for line in self._state_lines():
                self._line(line)
        covered = [card for _, held in grouped for card in held]
        changed = [card["variable"] for card in covered
                   if (_is_pending(card) or _state(card) == "skipped")
                   and self._stale_upstreams(card)]
        if changed:
            count = len(changed)
            head = (f"{count} cards use a card that changed after the run "
                    "coded them" if count > 1 else
                    "1 card uses a card that changed after the run coded it")
            self._mark("flag", f"{head}: {names_text(changed)}.", whole=True)
            self._line(self._come_back(count), 4)
        flagged = [name for name, kind in self._reopened.items()
                   if kind != "upstream"]
        if flagged:
            self._mark("flag", self._new_flag_head(flagged) + ".",
                       whole=True)
            self._line(self._come_back(len(flagged)), 4)
        self._announced |= set(self._reopened)

    @staticmethod
    def _come_back(count: int) -> str:
        return ("They come back first in the review of their section."
                if count > 1 else
                "It comes back first in the review of its section.")

    def _new_flag_head(self, names: list[str]) -> str:
        kinds = {self._reopened.get(name) for name in names}
        word = "benchmark flag" if kinds == {"benchmark"} else "flag"
        if len(names) == 1:
            return f"1 approved card has a new {word}: {names[0]}"
        return (f"{len(names)} approved cards have a new {word}: "
                f"{names_text(names)}")

    def _state_lines(self) -> list[str]:
        """The state of each section of the run, packed into lines of
        at most BANNER_WIDTH columns."""
        parts: list[str] = []
        current = False
        for name, variables in self._variables.items():
            held = [self._cards[v] for v in variables if v in self._cards]
            of = len(variables)
            approved = sum(1 for c in held if _state(c) == "approved")
            skipped = sum(1 for c in held if _state(c) == "skipped")
            waiting = any(_is_pending(c) for c in held)
            glyph = ""
            if held and approved == of:
                glyph = self._c("g", self._marks["done"])
            elif not current and (waiting or skipped):
                glyph = self._c("c", self._marks["live"])
                current = True
            text = name + (" " + glyph if glyph else "") \
                + f" {approved:,}/{of:,}"
            if skipped:
                text += " " + self._c("y", f"({skipped:,} skipped)")
            if not held:
                text += " " + self._c("dim", "(not coded)")
            elif len(held) < of:
                text += " " + self._c("r", f"({of - len(held):,} no card)")
            parts.append(text)
        lines: list[str] = []
        line = ""
        for part in parts:
            wide = (progress.visible_length(line) + 3
                    + progress.visible_length(part))
            if line and wide > BANNER_WIDTH - 2:
                lines.append(line)
                line = part
            else:
                line = f"{line}   {part}" if line else part
        if line:
            lines.append(line)
        return lines

    # ------------------------------------------------------------------
    # one section
    # ------------------------------------------------------------------

    def _run_section(self, name: str, held: list[dict]) -> bool:
        """One section. Returns False when the input ended."""
        label = str(held[0].get("section") or name)
        self._frame_head(name)
        if not self._no_sweep:
            self._compare(name, label, held)
            # The comparison can add a benchmark flag to an approved
            # card, so the check runs again after it.
            self._reopen(held)
        queue = self._queue(held)
        self._frame(name, held, queue)
        if queue and not self._drain(queue):
            return False
        skipped = [c for c in held if _state(c) == "skipped"]
        if skipped:
            shown = False
            if not queue:
                self._bar(name)
                shown = True
            self._say("")
            count = len(skipped)
            question = (f"{count} skipped card{'s' if count > 1 else ''} "
                        f"({names_text([c['variable'] for c in skipped])})."
                        f" Review {'them' if count > 1 else 'it'} now? "
                        "[y]es [n]o")
            answer = self._ask_line(self._prompt(question), indent=2)
            if answer is None:
                self._dim(INPUT_ENDED)
                return False
            if answer.strip().casefold().startswith("y"):
                if not self._drain(list(skipped), bar=not shown):
                    return False
        self._section_end(name, held)
        return True

    def _queue(self, held: list[dict]) -> list[dict]:
        """The pending cards of a section in review order. The cards
        that this session opened again come first."""
        pending = [c for c in held if _is_pending(c)]
        again = [c for c in pending if c["variable"] in self._reopened]
        rest = [c for c in pending if c["variable"] not in self._reopened]
        return (review_order(again, self._shown_flagged)
                + review_order(rest, self._shown_flagged))

    def _frame_head(self, name: str) -> None:
        """The head of the section frame: the rule with the position of
        the section in the run, and the dataset legend."""
        names = list(self._variables)
        index = names.index(name) + 1 if name in names else 1
        self._rule(f"section {index} of {len(names) or 1}: {name}"
                   f"{self._sep_text}your review")
        legend = self._legend_line()
        if legend:
            self._dim(legend)

    def _frame(self, name: str, held: list[dict],
               queue: list[dict]) -> None:
        """The rest of the section frame of the mock: the cards that
        opened again, the flags and the review order."""
        fresh = [c["variable"] for c in held
                 if c["variable"] in self._reopened
                 and c["variable"] not in self._announced]
        if fresh:
            self._mark("flag", self._new_flag_head(fresh) + ".", whole=True)
            self._line("They come first in this review." if len(fresh) > 1
                       else "It comes first in this review.", 4)
            self._announced |= set(fresh)
        if not queue:
            return
        arrow = f" {self._marks['arrow']} " if self._styled else ", "
        order = "review order: " + arrow.join(ORDER_WORDS)
        flagged = [c["variable"] for c in queue if self._shown_flagged(c)]
        if flagged:
            count = len(flagged)
            self._mark("flag", f"{count} flag{'s' if count > 1 else ''}: "
                               f"{names_text(flagged)}", whole=True)
            self._dim(order)
        else:
            self._dim(f"0 flags{self._sep_text}{order}")
        self._say("")

    def _bar(self, name: str) -> None:
        """The bar line above a card: the approved share of the
        section, then the run total. The plain form has no bar line;
        each answer line carries the counts."""
        if not self._styled:
            return
        approved, of, total, total_of, share = self._counts(name)
        self._line(self._c("c", progress.bar(approved, of, plain=False))
                   + f"  {name} {approved:,} of {of:,} approved"
                   + self._sep + f"total {total:,} of {total_of:,} "
                   f"({share}%)")

    def _section_end(self, name: str, held: list[dict]) -> None:
        if self._quiet:
            # The pilot prints the section stop after the review.
            self._say("")
            return
        approved, of, _, _, _ = self._counts(name)
        skipped = sum(1 for c in held if _state(c) == "skipped")
        text = f"{name}: {approved:,} of {of:,} approved"
        tail = (self._sep + self._c("y", f"{skipped:,} skipped")
                if skipped else "")
        self._say("")
        if of and approved == of:
            self._mark("done", text + tail)
        else:
            self._line(text + tail)

    def _drain(self, queue: list[dict], *, bar: bool = True) -> bool:
        while queue:
            card = queue.pop(0)
            if not _is_pending(card) and _state(card) != "skipped":
                continue
            outcome = self._review_card(card, bar=bar)
            bar = True
            if outcome == "stop":
                return False
            if outcome == "undo":
                undone = self._undo()
                queue.insert(0, card)
                if undone is not None:
                    queue.insert(0, undone)
        return True

    # ------------------------------------------------------------------
    # the comparison with the benchmark rates (a review by hand)
    # ------------------------------------------------------------------

    def _compare(self, name: str, label: str, held: list[dict]) -> None:
        """The comparison at section opening: fill the benchmark holes
        and refresh the stale blocks. An error prints one warning and
        never blocks the review."""
        live = None
        if self._styled:
            started = time.monotonic()

            def render() -> str:
                return (f"  {self._c('c', self._marks['live'])} comparing "
                        f"the {name} cards with the benchmark rates "
                        f"{self._c('dim', '·')} "
                        f"{progress.task_clock(time.monotonic() - started)}")

            live = _Live(self._stream, render).start()
        try:
            if self._sweep is not None:
                report = self._sweep(label)
            else:
                import benchmarks  # noqa: PLC0415

                report = benchmarks.sweep_section(
                    self.survey, self._gld_schema, label,
                    cards_dir=self.cards_dir)
        except Exception as exc:  # noqa: BLE001 - the review continues
            if live is not None:
                live.finish()
            self._mark("flag", f"benchmarks: the comparison failed. The "
                               f"{name} cards keep the benchmark rows that "
                               "they had.", whole=True)
            self._dim(f"The error: {exc}", 4)
            self._dim("The next review compares them again.", 4)
            return
        if live is not None:
            live.finish()
        report = report or {}
        changed = (set(report.get("attached") or [])
                   | set(report.get("refreshed") or []))
        if changed:
            try:
                fresh = {card["variable"]: card
                         for card in revisions.load_current(self.cards_dir)}
            except (OSError, ValueError):
                fresh = {}
            for card in held:
                variable = str(card.get("variable"))
                if variable in changed and variable in fresh:
                    card.clear()
                    card.update(fresh[variable])
        self._benchmark_line(name, held, report)

    def _benchmark_line(self, name: str, held: list[dict],
                        report: dict) -> None:
        """The line of the comparison, in the words of the pilot. A
        section whose cards declare no benchmark rate prints nothing."""
        import benchmarks  # noqa: PLC0415

        try:
            declared = [card for card in held if benchmarks.declared_rows(
                str(card.get("variable") or ""), self._gld_schema)]
        except Exception:  # noqa: BLE001 - the line is left out
            return
        if not declared:
            return
        cache = self.cards_dir.parent / benchmarks.CACHE_NAME
        if not cache.is_file():
            cache = benchmarks.cache_path(self.survey)
        try:
            states = benchmarks.card_states(cache, self.cards_dir,
                                            self._gld_schema, declared)
            band = benchmarks.BAND
            if cache.is_file():
                band = (benchmarks.read_cache(cache) or {}).get("band", band)
        except Exception:  # noqa: BLE001 - the line is left out
            return
        compared = int(states.get("attached") or 0)
        head = (f"benchmarks: {compared} of {len(declared)} {name} cards "
                "compared")
        if not cache.is_file():
            self._mark("flag", head + self._sep
                       + "the run has no benchmark rates")
            return
        needs: set[str] = set()
        for status in (report.get("skipped") or {}).values():
            text = str(status)
            if text.startswith("missing_columns:"):
                needs.update(part.strip() for part in
                             text.split(":", 1)[1].split(",")
                             if part.strip())
        if compared < len(declared):
            tail = f"{len(declared) - compared} not compared yet"
            if needs:
                tail += f": they need {_and(sorted(needs))}"
            self._mark("flag", head + self._sep + tail)
            if needs:
                verb = "has" if len(needs) == 1 else "have"
                self._dim(f"{_and(sorted(needs))} {verb} no card yet. The "
                          "next review compares them after those cards "
                          "exist.", 4)
            return
        breaches = [card for card in declared if any(
            isinstance(flag, dict) and flag.get("kind") == "benchmark"
            for flag in (card.get("checker") or {}).get("flags") or [])]
        shown = f"{float(band):g}"
        if breaches:
            verb = "has" if len(breaches) == 1 else "have"
            self._mark("flag", head + self._sep
                       + f"{len(breaches)} {verb} a rate more than {shown} "
                       "points from the benchmark")
            return
        self._mark("done", head + self._sep
                   + f"each rate is within {shown} points of the benchmark")

    # ------------------------------------------------------------------
    # the cards that opened again (decision 3 of the mock)
    # ------------------------------------------------------------------

    def _status(self, variable: str) -> dict | None:
        try:
            return revisions.current_status(self.cards_dir, variable)
        except (OSError, ValueError):
            return None

    def _approval_flags(self, card: dict) -> set[tuple[str, str]] | None:
        """The checker flags that the card had when the person approved
        it: the earliest saved revision with the same approval stamp.
        None when no such revision is saved."""
        stamp = (card.get("review") or {}).get("approved_at")
        try:
            _, root = revisions._paths(self.cards_dir, card["variable"])
            attempts = sorted(root.glob("*/attempt.json"))
        except (OSError, ValueError, KeyError):
            return None
        best: tuple[datetime, dict] | None = None
        latest = datetime.max.replace(tzinfo=timezone.utc)
        for path in attempts:
            try:
                attempt = json.loads(path.read_text(encoding="utf-8"))
                if attempt.get("status") != "succeeded":
                    continue
                held = json.loads((path.parent / "card.json")
                                  .read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            review = held.get("review") or {}
            if (review.get("state") != "approved"
                    or review.get("approved_at") != stamp):
                continue
            moment = _moment(attempt.get("finished_at")) or latest
            if best is None or moment < best[0]:
                best = (moment, held)
        if best is None:
            return None
        return {_flag_key(flag)
                for flag in (best[1].get("checker") or {}).get("flags") or []
                if isinstance(flag, dict)}

    def _new_flag(self, card: dict) -> tuple[str, str] | None:
        """(kind, reason) when an approved card got a new flag after its
        approval, else None. A card that the disk cannot date stays
        approved."""
        approved_at = _moment((card.get("review") or {}).get("approved_at"))
        if approved_at is None:
            return None
        for variable in self._stale_upstreams(card):
            changed = self._coding_changed_at(variable)
            if changed is not None and changed > approved_at:
                return ("upstream", f"{variable} changed after the approval")
        flags = [flag for flag in
                 (card.get("checker") or {}).get("flags") or []
                 if isinstance(flag, dict)]
        if not flags:
            return None
        before = self._approval_flags(card)
        if before is None:
            return None
        new = [flag for flag in flags if _flag_key(flag) not in before]
        if not new:
            return None
        if all(str(flag.get("kind")) == "benchmark" for flag in new):
            return ("benchmark", "a new benchmark flag")
        return ("flag", "a new flag")

    def _reopen(self, held: list[dict]) -> list[str]:
        """Open again each approved card of ``held`` that got a new
        flag. The old approval stays in review.history."""
        opened: list[str] = []
        for card in held:
            if _state(card) != "approved":
                continue
            found = self._new_flag(card)
            if found is None:
                continue
            kind, reason = found
            review = card.get("review") or {}
            history = list(review.get("history") or [])
            history.append({"reopened_at": _utc(), "was": "approved",
                            "approved_by": review.get("approved_by"),
                            "approved_at": review.get("approved_at"),
                            "reason": reason})
            self._stamp(card, state="pending", approved_by=None,
                        approved_at=None, history=history)
            self._reopened[card["variable"]] = kind
            opened.append(card["variable"])
        return opened

    # ------------------------------------------------------------------
    # one card
    # ------------------------------------------------------------------

    def _place(self, card: dict) -> dict:
        return self._places[card["variable"]]

    def _stale_upstreams(self, card: dict) -> list[str]:
        """The cards that ``card`` uses whose coding changed after the
        run coded ``card``.

        revisions.stale_upstreams compares a hash of the whole upstream
        card, so a Stata stamp, a checker verdict or an approval on the
        upstream card also changes the hash. Those stamps leave the
        coding as it was, so they are no change here. The loop compares
        the coding of the revision that the receipt names with the
        coding of the current card. A retired or missing upstream card
        stays a change, and so does a receipt whose revision the disk
        does not hold.
        """
        try:
            stale = revisions.stale_upstreams(card, self.cards_dir)
        except (OSError, ValueError):
            return []
        recorded = card.get("upstream") or {}
        return [variable for variable in stale
                if not self._same_coding(variable, recorded.get(variable))]

    def _same_coding(self, variable: str, digest: Any) -> bool:
        """True when the current card of ``variable`` has the coding of
        the revision whose hash is ``digest``."""
        status = self._status(variable)
        if status and status.get("status") != "succeeded":
            return False
        try:
            path, _ = revisions._paths(self.cards_dir, variable)
            now = revisions._read(path)
        except (OSError, ValueError):
            return False
        before = self._revision_card(variable, digest)
        if before is None:
            return False
        return (revisions.coding_fingerprint(before)
                == revisions.coding_fingerprint(now))

    def _revision_card(self, variable: str, digest: Any) -> dict | None:
        """The saved card of ``variable`` whose hash is ``digest``, or
        None. A new attempt keeps the card it replaces in
        preserved-<hash>/card.json, and each attempt keeps its own
        result in <attempt>/card.json. The hash of the file must match."""
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}",
                                                           digest):
            return None
        try:
            _, root = revisions._paths(self.cards_dir, variable)
        except ValueError:
            return None
        places = [root / f"preserved-{digest}" / "card.json"]
        for path in sorted(root.glob("*/attempt.json")):
            try:
                attempt = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if (isinstance(attempt, dict)
                    and attempt.get("card_sha256") == digest):
                places.append(path.parent / "card.json")
        for place in places:
            try:
                held = revisions._read(place)
            except (OSError, ValueError):
                continue
            if revisions.fingerprint(held) == digest:
                return held
        return None

    def _coding_changed_at(self, variable: str) -> datetime | None:
        """The moment the current coding of ``variable`` first appeared:
        the finish of the earliest attempt in the last run of saved
        attempts with that coding. A Stata stamp or a review stamp is
        an attempt with the same coding, so it never moves the moment.
        A retired card dates by its newest attempt. None when the disk
        cannot date the coding."""
        status = self._status(variable) or {}
        try:
            path, root = revisions._paths(self.cards_dir, variable)
        except ValueError:
            return None
        if status.get("status") != "succeeded" or not path.exists():
            return _moment(status.get("finished_at")
                           or status.get("started_at"))
        try:
            now = revisions.coding_fingerprint(revisions._read(path))
        except (OSError, ValueError):
            return None
        seen: list[tuple[datetime, str]] = []
        for attempt_path in root.glob("*/attempt.json"):
            try:
                attempt = json.loads(attempt_path.read_text(encoding="utf-8"))
                if attempt.get("status") != "succeeded":
                    continue
                moment = _moment(attempt.get("finished_at"))
                if moment is None:
                    continue
                held = revisions._read(attempt_path.parent / "card.json")
            except (OSError, ValueError, AttributeError):
                continue
            seen.append((moment, revisions.coding_fingerprint(held)))
        seen.sort(key=lambda item: item[0])
        changed: datetime | None = None
        for moment, coding in reversed(seen):
            if coding != now:
                break
            changed = moment
        return changed

    def _shown_flagged(self, card: dict) -> bool:
        return _is_flagged(card) or bool(self._stale_upstreams(card))

    def _shown_card(self, card: dict) -> dict:
        """The card as the screen shows it. A card that it uses and
        that changed after the run coded it adds one flag line through
        the checker flag machinery, so the FLAG key row appears. The
        flag is display only; the stamps write the card itself, never
        this copy."""
        stale = self._stale_upstreams(card)
        if not stale:
            return card
        shown = deepcopy(card)
        checker = shown.setdefault("checker", {})
        checker["verdict"] = "flag"
        flags = checker.setdefault("flags", [])
        for variable in stale:
            flags.append({"kind": "upstream",
                          "text": f"{variable} changed after the run coded "
                                  "this card",
                          "suggestion": f"approve if the new {variable} "
                                        "card does not change this card; "
                                        "otherwise skip it"})
        return shown

    @staticmethod
    def _cited_page(card: dict) -> int | None:
        sources = (card.get("mapping") or {}).get("sources") or []
        first = sources[0] if sources and isinstance(sources[0], dict) \
            else {}
        page = (first.get("question") or {}).get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            return None
        return page

    def _second_keys(self, card: dict) -> list[str]:
        page = self._cited_page(card)
        return [UNDO_KEY, f"[p] open page {page}" if page
                else "[p] open the cited page"]

    def _card_text(self, shown: dict, place: dict) -> str:
        """The card and its two key lines, in the form of the screen."""
        text = card_mod.render_card(shown, self.legend(), place)
        keys = self._second_keys(shown)
        if not self._styled:
            return text + "\n  " + "   ".join(keys)
        return self._style_card(text, shown, place, keys)

    def _style_card(self, text: str, card: dict, place: dict,
                    keys: list[str]) -> str:
        """The plain card in the styled form of the mock: the header
        with the dim position and the bold name, the cyan labels, the
        yellow flags with their glyph, the green "Stata agrees", the
        dim table rules and notes, the bold note labels, a cyan rule
        above the key row, and the dim second key line."""
        c = self._c
        lines = text.split("\n")
        where = f"{place['section']} {place['n']} of {place['of']}:"
        head = f"-- {where} {card['variable']} "
        first = lines[0]
        if first.startswith(head):
            out = [c("c", "--") + " " + c("dim", where) + " "
                   + c("b", card["variable"]) + " "
                   + c("c", first[len(head):])]
        else:
            out = [c("c", first)]
        abouts = [about for about, _ in card_mod.note_texts(card)]
        glyph = self._marks["flag"]
        hook = "↳" if self._glyphs == "unicode" else self._marks["arrow"]
        block = None
        for line in lines[1:-1]:
            if not line:
                out.append("")
                continue
            found = _LABEL.match(line)
            if found:
                block = found.group(1)
                label = "  " + c("c", block)
                rest = line[2 + len(block):]
            else:
                label = ""
                rest = line
            content = rest.lstrip(" ")
            pad = rest[:len(rest) - len(content)]
            if block == "CHECKER" and content.startswith("FLAG ("):
                out.append(c("y", ("  CHECKER" if found else "") + pad
                              + glyph + " " + content))
                continue
            if block == "CHECKER" and content.startswith("suggestion:"):
                out.append(c("y", pad + hook + " " + content))
                continue
            if block == "CHECKER" and content == card_mod.CHECKER_NOT_RUN:
                out.append(label + pad + c("dim", content))
                continue
            if "?? unmapped" in line or "⚠" in line:
                out.append(c("y", line))
                continue
            if _TABLE_RULE.match(line):
                out.append(c("dim", line))
                continue
            if block == "NUMBERS":
                content = (content
                           .replace("Stata agrees", c("g", "Stata agrees"))
                           .replace("Stata differs", c("r", "Stata differs")))
            elif block == "UNIVERSE" and found:
                at = content.rfind("(uses ")
                if at >= 0 and content.endswith(")"):
                    content = content[:at] + c("dim", content[at:])
            elif (block == "AGENT NOTES" and abouts
                  and content.startswith(abouts[0] + ":")):
                about = abouts.pop(0)
                content = c("b", about + ":") + content[len(about) + 1:]
            elif (block in ("MAP", "BENCHMARK") and content.startswith("(")
                  and content.endswith(")")):
                content = c("dim", content)
            out.append(label + pad + content)
        row = re.sub(r"\[(a|s|k)\]", lambda m: c("b", m.group(0)),
                     lines[-1])
        row = re.sub(r"\(this [^)]*\)", lambda m: c("y", m.group(0)), row)
        out.append(theme.rule())
        out.append(row)
        out.append("  " + c("dim", " · ".join(keys)))
        return "\n".join(out)

    def _prompt(self, text: str) -> str:
        """A key prompt: bold with ▶ on a terminal, "text > " plain."""
        if self._styled:
            return self._c("b", f"{text} {self._marks['live']}") + " "
        return f"{text} > "

    def _ask_line(self, prompt: str, *, indent: int = 0) -> str | None:
        """One answer, or None at the end of input."""
        pad = " " * (indent if self._styled else max(indent - 2, 0))
        try:
            return str(self._ask(pad + prompt) or "")
        except EOFError:
            return None

    def _review_card(self, card: dict, *, bar: bool = True) -> str:
        place = self._place(card)
        if bar:
            self._say("")
            self._bar(place["section"])
        self._say(self._card_text(self._shown_card(card), place))
        prompt = self._prompt(card["variable"])
        while True:
            answer = self._ask_line(prompt)
            if answer is None:
                self._dim(INPUT_ENDED)
                return "stop"
            answer = answer.strip()
            if not answer:
                self._dim(KEY_HINT)
                continue
            key = answer[0].casefold()
            if key == "a":
                self._approve(card)
                return "done"
            if key == "k":
                self._skip(card)
                return "done"
            if key == "u":
                if self._last is None:
                    self._dim(NOTHING_TO_UNDO)
                    continue
                return "undo"
            if key == "s":
                note = answer[1:].strip()
                if not note:
                    self._dim(NOTE_HINT)
                    continue
                self._spawn_round(card, note)
                continue
            if key == "p":
                self._open_page(card)
                continue
            self._dim(KEY_HINT)

    # ------------------------------------------------------------------
    # the stamps (all through revisions.save_current)
    # ------------------------------------------------------------------

    def _stamp(self, card: dict, **updates: Any) -> None:
        fresh = deepcopy(card)
        fresh["review"] = {**fresh.get("review", {}), **updates}
        revisions.save_current(fresh, self.cards_dir)
        card.clear()
        card.update(fresh)
        self._cards[card["variable"]] = card

    def _counts_text(self, name: str, *, approved_word: bool) -> str:
        approved, of, total, total_of, share = self._counts(name)
        word = " approved" if approved_word else ""
        return (f"{name} {approved:,} of {of:,}{word} · total {total:,} of "
                f"{total_of:,} ({share}%)")

    def _plain_counts(self, name: str) -> str:
        approved, of, total, total_of, _ = self._counts(name)
        return f"({name} {approved:,} of {of:,}; total {total:,} of {total_of:,})"

    def _approve(self, card: dict) -> None:
        self._stamp(card, state="approved", approved_by=self.actor,
                    approved_at=_utc())
        self._last = (card["variable"], "approved")
        name = self._place(card)["section"]
        if self._styled:
            self._line(self._c("g", self._marks["done"]) + " approved "
                       + self._marks["arrow"] + " template   "
                       + self._c("dim", self._counts_text(
                           name, approved_word=False)))
            return
        self._line(f"approved -> template  {self._plain_counts(name)}")

    def _skip(self, card: dict) -> None:
        self._stamp(card, state="skipped")
        self._last = (card["variable"], "skipped")
        name = self._place(card)["section"]
        approved, of, _, _, _ = self._counts(name)
        if self._styled:
            self._line(self._c("y", "skipped") + " " + self._c(
                "dim", f"· it returns at the end of {name} · {name} "
                       f"{approved:,} of {of:,} approved"))
            return
        self._line(f"skipped, it returns at the end of {name}, {name} "
                   f"{approved:,} of {of:,} approved")

    def _undo(self) -> dict | None:
        variable, _ = self._last or (None, None)
        self._last = None
        card = self._cards.get(variable)
        if card is None:
            return None
        self._stamp(card, state="pending", approved_by=None,
                    approved_at=None)
        name = self._place(card)["section"]
        if self._styled:
            self._line(f"undone: {variable} is pending again   "
                       + self._c("dim", self._counts_text(
                           name, approved_word=True)))
        else:
            self._line(f"undone: {variable} is pending again  "
                       f"{self._plain_counts(name)}")
        return card

    # ------------------------------------------------------------------
    # the spawn seam and its summary
    # ------------------------------------------------------------------

    def _spawn_round(self, card: dict, note: str) -> None:
        if self._spawn is None:
            # Spawn is not connected in this version (decision 7 of the
            # mock). The note lands in review.history through the
            # stamp, so the person's words are kept on the card.
            review = card.get("review") or {}
            history = list(review.get("history") or [])
            history.append({"round": len(history) + 1, "note": note,
                            "outcome": "spawn is not connected; the note "
                                       "is saved",
                            "at": _utc()})
            self._stamp(card, history=history)
            self._line(self._c("y", SPAWN_NOT_CONNECTED) + " " + SPAWN_SAVED)
            self._line(SPAWN_NEXT)
            return
        before = deepcopy(card)
        fresh = self._spawn(deepcopy(card), note)
        was_flagged = _is_flagged(before)
        now_flagged = _is_flagged(fresh)
        if was_flagged and not now_flagged:
            outcome = "flag cleared"
        elif now_flagged:
            kinds = ", ".join(str(f.get("kind") or "flag") for f in
                              (fresh.get("checker") or {}).get("flags") or [])
            outcome = f"flags remain ({kinds})"
        else:
            outcome = "no flag was open"
        history = list((before.get("review") or {}).get("history") or [])
        history.append({"round": len(history) + 1, "note": note,
                        "outcome": outcome, "at": _utc()})
        fresh["review"] = {"state": "pending", "history": history,
                           "approved_by": None, "approved_at": None}
        existing = revisions.current_status(self.cards_dir,
                                            card["variable"])
        attempt = revisions.begin(
            self.cards_dir, card["variable"],
            existing.get("input_revision") if existing else None)
        revisions.succeed(self.cards_dir, attempt, fresh)
        card.clear()
        card.update(fresh)
        self._cards[card["variable"]] = card
        # The summary the person approves from. The full card is NOT
        # reprinted (the owner's reversal, 2026-09-23).
        self._say(f"re-run after your note: {note}")
        changed = [line for line in card_mod._logic_lines(fresh)
                   if line not in card_mod._logic_lines(before)]
        if changed:
            self._say("changed logic:")
            for line in changed:
                self._say("   " + line)
        else:
            self._say("the logic is unchanged.")
        self._say(card_mod._label("NUMBERS")
                  + card_mod._numbers_lines(fresh)[0])
        if outcome == "flag cleared":
            self._say("flag cleared")
        elif now_flagged:
            for line in card_mod._checker_lines(fresh):
                if line.startswith("FLAG ("):
                    self._say(line)

    # ------------------------------------------------------------------
    # the questionnaire page
    # ------------------------------------------------------------------

    def _pages_dir(self) -> Path:
        return self.cards_dir.parent / "pages"

    def _open_page(self, card: dict) -> None:
        sources = (card.get("mapping") or {}).get("sources") or []
        question = (sources[0].get("question") or {}) if sources else {}
        page = question.get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            self._dim("This card cites no questionnaire page.")
            return
        slug = self._cited_slug(question)
        indexes: dict | None = None
        if slug is None:
            indexes = self._indexes()
            if len(indexes) > 1:
                cited = str(question.get("id") or "")
                holders = sorted(
                    name for name, index in indexes.items()
                    if any(isinstance(entry, dict)
                           and str(entry.get("id")) == cited
                           for entry in (index or {}).get("entries") or []))
                if len(holders) > 1:
                    self._dim(f"This card cites page {page}, and "
                              f"{len(holders)} questionnaires hold question "
                              f"{cited}. The page did not open.")
                    return
                if not holders:
                    self._dim(f"This card cites page {page}, and no encoded "
                              f"questionnaire holds question {cited}. The "
                              "page did not open.")
                    return
                slug = holders[0]
        path = self._page_file(page, slug)
        if path is None:
            self._dim(f"The run cannot find page {page} of the "
                      "questionnaire. The page files are in "
                      f"{self._shown(self._pages_dir())}.")
            return
        try:
            self._opener(path)
        except Exception:
            self._dim(f"The page did not open. The file is "
                      f"{self._shown(path)}.")
            return
        self._dim(f"Page {page} of {self._document_name(slug, indexes)} "
                  "opens in your PDF viewer.")

    def _document_name(self, slug: str | None, indexes: dict | None) -> str:
        """The file name of the questionnaire that holds the page, or
        "the questionnaire" when no encoded questionnaire names it."""
        if indexes is None:
            indexes = self._indexes()
        index = None
        if slug is not None:
            index = indexes.get(slug)
        elif len(indexes) == 1:
            index = next(iter(indexes.values()))
        document = str((index or {}).get("document") or "")
        return Path(document).name if document else "the questionnaire"

    @staticmethod
    def _cited_slug(question: dict) -> str | None:
        """The document slug the card's question reference carries: the
        document field, or the <slug>:<id> prefix. An old card carries
        neither and answers None."""
        slug = str(question.get("document") or "").strip()
        if slug:
            return slug
        cited = str(question.get("id") or "")
        if ":" in cited:
            return cited.split(":", 1)[0]
        return None

    def _indexes(self) -> dict:
        import question_index  # noqa: PLC0415

        try:
            return question_index.load_indexes(self.cards_dir.parent)
        except Exception:
            return {}

    def _page_file(self, page: int, slug: str | None = None) -> Path | None:
        """The encoder's one-page PDF under Work/harmonization/pages,
        written from the questionnaire on first use. With a slug the
        file belongs to that document; an old card without one falls
        back to the single encoded document."""
        if slug is None:
            legacy = self._pages_dir() / f"questionnaire-page-{page:03d}.pdf"
            if legacy.is_file():
                return legacy
        else:
            path = self._pages_dir() / f"{slug}-page-{page:03d}.pdf"
            if path.is_file():
                return path
        try:
            import base64  # noqa: PLC0415

            import question_index  # noqa: PLC0415
            from pypdf import PdfReader  # noqa: PLC0415

            indexes = self._indexes()
            slug, index = question_index.pick_index(indexes, slug)
            path = self._pages_dir() / f"{slug}-page-{page:03d}.pdf"
            if path.is_file():
                return path
            document = Path(str((index or {}).get("document") or ""))
            reader = PdfReader(str(document))
            part = question_index.page_parts(reader, [page])[0]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(base64.b64decode(part["base64"]))
            return path
        except Exception:
            return None


def reopen_new_flags(survey_root: Path | str, *,
                     cards_dir: Path | str | None = None,
                     section: str | None = None) -> list[str]:
    """Open again each approved card that got a new flag after its
    approval (decision 3 of the mock), and return the variables.

    The review does this itself when it opens. A caller that decides
    whether to open the review at all (the pilot opens it only when a
    card waits) calls this first, so a section whose cards were all
    approved still comes back when one of them gets a new flag.
    ``section`` is a code or a name; without it every section counts.
    It prints nothing and makes no model call.
    """
    loop = ReviewLoop(survey_root, cards_dir=cards_dir,
                      say=lambda _text: None, section=section,
                      no_sweep=True, quiet=True)
    cards = revisions.load_current(loop.cards_dir)
    loop._cards = {card["variable"]: card for card in cards}
    wanted = section_name(section) if section else None
    opened: list[str] = []
    for name, held in loop._grouped(cards):
        if wanted is None or name == wanted:
            opened += loop._reopen(held)
    return opened


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose cards are reviewed")
    parser.add_argument("--actor", default=None,
                        help="the name the approval stamps record")
    parser.add_argument("--plain", action="store_true",
                        help="show the plain screens: no color, no glyph "
                             "and no bar")
    parser.add_argument("--section", default=None,
                        help="review only this section's cards")
    parser.add_argument("--no-sweep", action="store_true",
                        help="do not compare the benchmark rates again; "
                             "the run compared them just before the "
                             "review")
    args = parser.parse_args(argv)
    try:
        summary = ReviewLoop(args.survey_dir, actor=args.actor,
                             plain=args.plain, section=args.section,
                             no_sweep=args.no_sweep).run()
    except KeyboardInterrupt:
        # Each answer is saved when it is typed. The pilot prints the
        # stop block; a Ctrl-C prints no traceback.
        sys.exit(130)
    if (summary or {}).get("failed"):
        sys.exit(1)


if __name__ == "__main__":
    main()
