"""The card review loop of design note step 7.

The loop is driven entirely by the card files on disk, under
Work/harmonization/cards. It works offline: it makes no model call
and no network call, so it adds no billable step and needs no
consent. The one model-shaped action, the spawn of a variable agent
after a typed note, goes through a seam: a callable injected by the
caller. The simulator and the tests inject scripted fakes; the real
wiring can come later.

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
  review.history.
* ``u`` undoes the last approval or skip of this session, one level.
* ``p`` opens the cited questionnaire page of the card's first SOURCE
  row with the platform opener. The row's question reference carries
  the document slug, so the key opens the right PDF's page. An old
  card without a slug falls back to the single encoded document, and
  the key says so when several documents are encoded. No viewer
  dependency: when opening fails, the loop prints the path.

The --section flag reviews one section's cards only, with the same
keys, the same stamps, and the same template write at the end when
approvals exist. The autopilot calls the loop this way, once per
section. Without the flag the loop reviews every section, as before.

Within a section the order is: flagged cards first, then cards with
transforms, then clean. Card numbers (the template bearings) come
from one stable order: the sections in SECTION_ORDER, unknown
sections after them alphabetically, and the variables alphabetically
inside a section.

Every stamp goes through ``revisions.save_current`` with its
allow-list, so review writes stay revision-safe. This module pokes no
JSON directly.

The screens carry the styled theme of theme.py on a terminal. The
theme is chrome at print time only: a pipe, a log, GLD_PLAIN, the
--plain flag, and a console that refuses VT processing all get the
plain form, byte for byte. The theme decision lands once, at loop
start, so VT processing is enabled at most once per session.
"""
from __future__ import annotations

import argparse
from copy import deepcopy
from datetime import datetime, timezone
import getpass
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import card as card_mod  # noqa: E402
import revisions  # noqa: E402
import theme  # noqa: E402

# The template order of the GLD blocks. A section outside this list
# sorts after these, alphabetically.
SECTION_ORDER = ("survey", "geography", "demography", "education",
                 "training", "labor", "migration")

# The review states the loop treats as still waiting.
PENDING_STATES = {"pending", "pending_review"}

KEY_HINT = "keys: a approve, s <note> spawn, k skip, u undo, p page."


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _state(card: dict) -> str:
    return str((card.get("review") or {}).get("state") or "pending")


def _is_pending(card: dict) -> bool:
    return _state(card) in PENDING_STATES


def _is_flagged(card: dict) -> bool:
    return (card.get("checker") or {}).get("verdict") == "flag"


def _section_rank(name: str) -> tuple:
    try:
        return (0, SECTION_ORDER.index(name), "")
    except ValueError:
        return (1, 0, name)


def order_cards(cards: list[dict]) -> list[dict]:
    """The stable template order that assigns the card numbers."""
    return sorted(cards, key=lambda c: (_section_rank(str(c.get("section"))),
                                        str(c.get("variable"))))


def template_places(cards: list[dict]) -> dict[str, dict]:
    """One place per variable: the section bearing, the survey-wide
    card number, and the shared variable-to-number map the UNIVERSE
    dependency tail reads."""
    ordered = order_cards(cards)
    numbers = {card["variable"]: index
               for index, card in enumerate(ordered, 1)}
    sections: dict[str, list[dict]] = {}
    for card in ordered:
        sections.setdefault(str(card.get("section")), []).append(card)
    places: dict[str, dict] = {}
    for section, held in sections.items():
        for position, card in enumerate(held, 1):
            places[card["variable"]] = {
                "section": section, "n": position, "of": len(held),
                "card": numbers[card["variable"]], "cards": numbers}
    return places


def review_order(cards: list[dict]) -> list[dict]:
    """Flagged first, then cards with transforms, then clean; the
    template order inside each group."""
    flagged = [c for c in cards if _is_flagged(c)]
    transforms = [c for c in cards if not _is_flagged(c)
                  and (c.get("transforms") or [])]
    clean = [c for c in cards if not _is_flagged(c)
             and not (c.get("transforms") or [])]
    return flagged + transforms + clean


def _grouped(cards: list[dict]) -> list[tuple[str, list[dict]]]:
    ordered = order_cards(cards)
    sections: dict[str, list[dict]] = {}
    for card in ordered:
        sections.setdefault(str(card.get("section")), []).append(card)
    return list(sections.items())


def resume_banner(cards: list[dict], places: dict[str, dict],
                  stale: int = 0) -> str | None:
    """The one-line resume state, or None when there is nothing to
    say. ``stale`` counts the cards whose upstream receipt no longer
    matches a current upstream card."""
    parts = []
    for section, held in _grouped(cards):
        approved = sum(1 for c in held if _state(c) == "approved")
        skipped = sum(1 for c in held if _state(c) == "skipped")
        pending = [c for c in held if _is_pending(c)]
        if approved == 0 and skipped == 0:
            continue
        of = len(held)
        if not pending and skipped == 0:
            parts.append(f"{section} {approved} of {of} approved")
        elif not pending:
            parts.append(f"{section} {approved} of {of} approved "
                         f"({skipped} skipped)")
        else:
            first = review_order(pending)[0]
            at = places[first["variable"]]["n"]
            parts.append(f"{section} at card {at} of {of} "
                         f"({approved} approved, {skipped} skipped)")
    if stale:
        word = "card" if stale == 1 else "cards"
        parts.append(f"{stale} {word} with a changed upstream input")
    return "; ".join(parts) if parts else None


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
    ``say`` prints one line (the default colorizes for a terminal
    through ``card.colorize``), ``spawn`` is the variable-agent seam
    (a callable taking the whole card and the note, returning the
    refreshed card), and ``opener`` opens a questionnaire page file.
    ``actor`` is the name the approval stamp records.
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
                 section: str | None = None) -> None:
        self.survey = Path(survey_root)
        # ``section`` filters the session to one section's cards.
        # Without it the loop reviews every section, as before.
        self._section = str(section) if section else None
        # The benchmark sweep runs when a section opens. ``gld_schema``
        # is the VAR-page folder; the default is the repository's own
        # GLD Schema. ``sweep`` is the seam the tests inject; the
        # default calls benchmarks.sweep_section.
        self._gld_schema = (Path(gld_schema) if gld_schema
                            else Path(__file__).resolve().parents[2]
                            / "Environment Prepping" / "GLD Schema")
        self._sweep = sweep
        if cards_dir is None:
            import fidelity  # noqa: PLC0415

            cards_dir = fidelity.cards_folder(self.survey)
        self.cards_dir = Path(cards_dir)
        self._ask = ask or input
        self._stream = stream if stream is not None else sys.stdout
        self._say = say or self._print
        self._spawn = spawn
        self._opener = opener or open_with_platform
        self.actor = str(actor or "").strip() or getpass.getuser()
        self._legend = legend
        # --plain gives exactly the unthemed, uncolored form. The
        # theme decision itself lands once, at loop start, in run().
        self._plain = bool(plain)
        self._themed = False
        self._last: tuple[str, str] | None = None
        self._cards: dict[str, dict] = {}
        self._places: dict[str, dict] = {}
        self.total = 0

    # ------------------------------------------------------------------
    # output
    # ------------------------------------------------------------------

    def _print(self, text: str = "") -> None:
        if self._plain:
            print(text, file=self._stream)
        elif self._themed:
            print(theme.themed(text, self._stream), file=self._stream)
        else:
            print(card_mod.colorize(text, self._stream), file=self._stream)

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

    def run(self) -> dict[str, Any]:
        # The one theme decision of the session. theme.enable_vt runs
        # at most once, here. A console that refuses VT processing
        # drops the whole session to the plain form, colors included.
        if not self._plain and theme.stream_wants(self._stream):
            self._themed = theme.enable_vt()
            self._plain = not self._themed
        cards = revisions.load_current(self.cards_dir)
        if not cards:
            self._say(f"no cards to review under {self.cards_dir}")
            return {"approved": 0, "skipped": 0, "stopped": False}
        self._cards = {card["variable"]: card for card in cards}
        self._places = template_places(cards)
        self.total = len(cards)
        stale = sum(1 for card in cards
                    if self._stale_upstreams(card))
        banner = resume_banner(cards, self._places, stale)
        if self._themed:
            state = "resuming" if banner else "starting"
            print(theme.box("GLD HARMONIZATION · "
                            f"{self.survey.name} · {state}"),
                  file=self._stream)
        if banner:
            self._say(banner)
        grouped = _grouped(cards)
        if self._section is not None:
            grouped = [(name, held) for name, held in grouped
                       if name == self._section]
            if not grouped:
                self._say(f"no cards in section {self._section} "
                          f"under {self.cards_dir}")
                return {"approved": 0, "skipped": 0, "stopped": False}
        stopped = False
        for section, held in grouped:
            if not any(_is_pending(c) or _state(c) == "skipped"
                       for c in held):
                continue
            if not self._run_section(section, held):
                stopped = True
                break
        approved = sum(1 for c in self._cards.values()
                       if _state(c) == "approved")
        if approved:
            if not self._write_template(approved):
                stopped = True
        return {"approved": approved,
                "skipped": sum(1 for c in self._cards.values()
                               if _state(c) == "skipped"),
                "stopped": stopped}

    def _write_template(self, approved: int) -> bool:
        """The run's end writes the GLD template do-file from the
        approved cards. The person runs the file in Stata; the loop
        never runs Stata."""
        import template_builder  # noqa: PLC0415

        try:
            current = revisions.load_current(self.cards_dir)
            for card in current:
                if _state(card) == "approved":
                    self._validate_binding_inputs(card, current=current)
        except (OSError, ValueError) as exc:
            stale = self.cards_dir.parent / f"{self.survey.name}_ALL.do"
            stale.unlink(missing_ok=True)
            self._say("template not written: an approved card no longer "
                      f"matches its coding inputs ({exc}). Recompute the "
                      "named variable with the current inputs, then review "
                      "it again.")
            return False
        path = template_builder.write_do(self.survey,
                                         cards_dir=self.cards_dir)
        self._say(f"template: {template_builder._durable(path)} "
                  f"({approved} of {self.total} variables)")
        return True

    def _sweep_benchmarks(self, section: str, held: list[dict]) -> None:
        """The code sweep at section opening: fill the benchmark holes
        and refresh the stale blocks. A sweep error prints one warning
        line and never blocks the review."""
        try:
            if self._sweep is not None:
                report = self._sweep(section)
            else:
                import benchmarks  # noqa: PLC0415

                report = benchmarks.sweep_section(
                    self.survey, self._gld_schema, section,
                    cards_dir=self.cards_dir)
        except Exception as exc:  # noqa: BLE001 - the loop continues
            self._say(f"warning: the benchmark sweep failed: {exc}")
            return
        attached = list(report.get("attached") or [])
        refreshed = list(report.get("refreshed") or [])
        if not attached and not refreshed:
            return
        self._say(f"benchmarks: {len(attached)} attached, "
                  f"{len(refreshed)} refreshed")
        changed = set(attached) | set(refreshed)
        try:
            fresh = {card["variable"]: card
                     for card in revisions.load_current(self.cards_dir)}
        except (OSError, ValueError):
            return
        for card in held:
            name = str(card.get("variable"))
            if name in changed and name in fresh:
                card.clear()
                card.update(fresh[name])

    def _run_section(self, section: str, held: list[dict]) -> bool:
        """One section. Returns False when the input ended."""
        self._sweep_benchmarks(section, held)
        self._say("")
        self._say(f"reviewing section {section} ({len(held)} cards)")
        flagged = [c["variable"] for c in held if _is_flagged(c)]
        if not flagged:
            self._say("section checker: no flags")
        else:
            word = "flag" if len(flagged) == 1 else "flags"
            self._say(f"section checker: {len(flagged)} {word} "
                      f"({', '.join(flagged)})")
        self._say("review order: flagged first, then transforms, "
                  "then clean.")
        if self._themed:
            done = sum(1 for c in held if not _is_pending(c))
            survey_done = sum(1 for c in self._cards.values()
                              if not _is_pending(c))
            line = theme.bar(done, len(held), survey_done, self.total)
            if line:
                print(line, file=self._stream)
        queue = review_order([c for c in held if _is_pending(c)])
        if not self._drain(queue):
            return False
        skipped = [c for c in held if _state(c) == "skipped"]
        if skipped:
            names = ", ".join(c["variable"] for c in skipped)
            try:
                answer = str(self._ask(
                    f"{len(skipped)} skipped ({names}): review them "
                    "now? [y]es [n]o ") or "").strip().casefold()
            except EOFError:
                return False
            if answer.startswith("y"):
                if not self._drain(list(skipped)):
                    return False
        approved = sum(1 for c in held if _state(c) == "approved")
        still = sum(1 for c in held if _state(c) == "skipped")
        self._say(f"section {section} complete: {approved} approved, "
                  f"{still} skipped")
        return True

    def _drain(self, queue: list[dict]) -> bool:
        while queue:
            card = queue.pop(0)
            if not _is_pending(card) and _state(card) != "skipped":
                continue
            outcome = self._review_card(card)
            if outcome == "stop":
                return False
            if outcome == "undo":
                undone = self._undo()
                queue.insert(0, card)
                if undone is not None:
                    queue.insert(0, undone)
        return True

    # ------------------------------------------------------------------
    # one card
    # ------------------------------------------------------------------

    def _place(self, card: dict) -> dict:
        return self._places[card["variable"]]

    def _stale_upstreams(self, card: dict) -> list[str]:
        try:
            return revisions.stale_upstreams(card, self.cards_dir)
        except (OSError, ValueError):
            return []

    def _shown_card(self, card: dict) -> dict:
        """The card as the screen shows it. A stale upstream receipt
        adds one flag line through the checker flag machinery, so the
        FLAG key row appears. The flag is display only; the stamps
        write the card itself, never this copy."""
        stale = self._stale_upstreams(card)
        if not stale:
            return card
        shown = deepcopy(card)
        checker = shown.setdefault("checker", {})
        checker["verdict"] = "flag"
        flags = checker.setdefault("flags", [])
        for variable in stale:
            flags.append({"kind": "upstream",
                          "text": f"{variable} changed after this "
                                  "card was coded",
                          "suggestion": None})
        return shown

    def _review_card(self, card: dict) -> str:
        self._say("")
        self._say(card_mod.render_card(self._shown_card(card),
                                       self.legend(),
                                       self._place(card)))
        while True:
            try:
                answer = str(self._ask(f"{card['variable']} > ") or "")
            except EOFError:
                self._say("input ended; the review stops here.")
                return "stop"
            answer = answer.strip()
            if not answer:
                self._say(KEY_HINT)
                continue
            key = answer[0].casefold()
            if key == "a":
                if not self._approve(card):
                    return "stop"
                return "done"
            if key == "k":
                self._skip(card)
                return "done"
            if key == "u":
                if self._last is None:
                    self._say("nothing to undo in this session.")
                    continue
                return "undo"
            if key == "s":
                note = answer[1:].strip()
                if not note:
                    self._say("type the note after s, like: "
                              "s exclude unpaid family work")
                    continue
                self._spawn_round(card, note)
                continue
            if key == "p":
                self._open_page(card)
                continue
            self._say(KEY_HINT)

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

    def _validate_binding_inputs(self, card: dict, *,
                                 current: list[dict] | None = None) -> None:
        """Refuse a card whose versioned coding inputs are absent or stale.

        This is the same execution-context gate used by fidelity and the
        section audit. Cards carrying binding fields must have a complete,
        current page-and-contract pair; older cards retain their existing
        versioned-receipt compatibility.
        """

        import execution_context  # noqa: PLC0415

        held = current if current is not None \
            else revisions.load_current(self.cards_dir)
        by_variable = {str(item.get("variable")): item for item in held}
        saved = by_variable.get(str(card.get("variable")))
        if saved is None:
            raise ValueError(f"{card.get('variable')} has no current card")
        if revisions.fingerprint(saved) != revisions.fingerprint(card):
            raise ValueError(f"{card.get('variable')} changed after this "
                             "review screen was opened")
        card_mod.check_card(saved)
        approved = [item for item in held if _state(item) == "approved"]
        execution_context.validate_receipt(
            (saved.get("provenance") or {}).get("input_revision"),
            self.survey, upstream=approved,
            contract_validation=saved.get("contract_validation"))

    def _approve(self, card: dict) -> bool:
        try:
            self._validate_binding_inputs(card)
        except (OSError, ValueError) as exc:
            self._say(f"approval refused for {card.get('variable')}: {exc}. "
                      f"Recompute {card.get('variable')} with the current "
                      "inputs, then review it again.")
            return False
        self._stamp(card, state="approved", approved_by=self.actor,
                    approved_at=_utc())
        self._last = (card["variable"], "approved")
        place = self._place(card)
        self._say(f"approved -> template  ({place['section']} "
                  f"{place['n']} of {place['of']}; survey "
                  f"{place['card']} of {self.total})")
        return True

    def _skip(self, card: dict) -> None:
        self._stamp(card, state="skipped")
        self._last = (card["variable"], "skipped")
        self._say("skipped -> returns at the end of this section")

    def _undo(self) -> dict | None:
        variable, was = self._last or (None, None)
        self._last = None
        card = self._cards.get(variable)
        if card is None:
            return None
        self._stamp(card, state="pending", approved_by=None,
                    approved_at=None)
        self._say(f"undone: {variable} was {was} and is pending again")
        return card

    # ------------------------------------------------------------------
    # the spawn seam and its summary
    # ------------------------------------------------------------------

    def _spawn_round(self, card: dict, note: str) -> None:
        if self._spawn is None:
            self._say("no variable agent is wired into this session; "
                      "the card is unchanged.")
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
            for flag in (fresh.get("checker") or {}).get("flags") or []:
                self._say(f"FLAG ({flag.get('kind') or 'flag'}): "
                          f"{flag.get('text')}")

    # ------------------------------------------------------------------
    # the questionnaire page
    # ------------------------------------------------------------------

    def _pages_dir(self) -> Path:
        return self.cards_dir.parent / "pages"

    def _open_page(self, card: dict) -> None:
        sources = (card.get("mapping") or {}).get("sources") or []
        question = (sources[0].get("question") or {}) if sources else {}
        page = question.get("page")
        if not isinstance(page, int) or page < 1:
            self._say("this card cites no questionnaire page.")
            return
        slug = self._cited_slug(question)
        if slug is None:
            indexes = self._indexes()
            if len(indexes) > 1:
                self._say("this card cites no document, and "
                          f"{len(indexes)} questionnaires are encoded "
                          f"({', '.join(sorted(indexes))}); the page "
                          "was not opened.")
                return
        path = self._page_file(page, slug)
        if path is None:
            self._say(f"the questionnaire page {page} is not available "
                      f"under {self._pages_dir()}")
            return
        try:
            self._opener(path)
        except Exception:
            self._say(f"could not open the page; the file is at {path}")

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


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("survey_dir", type=Path,
                        help="the survey folder whose cards are reviewed")
    parser.add_argument("--actor", default=None,
                        help="the name the approval stamps record")
    parser.add_argument("--plain", action="store_true",
                        help="show the unthemed, uncolored screens")
    parser.add_argument("--section", default=None,
                        help="review only this section's cards")
    args = parser.parse_args()
    ReviewLoop(args.survey_dir, actor=args.actor, plain=args.plain,
               section=args.section).run()


if __name__ == "__main__":
    main()
