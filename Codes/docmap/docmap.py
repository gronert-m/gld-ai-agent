"""The document map command.

Added (2026-10-06, document map). harmonization-readiness runs the map step
after the doc check (readiness_blocks.ask_map). This command runs the same
step on its own:

    python3 Codes/docmap/docmap.py <survey>            the free outline
    python3 Codes/docmap/docmap.py <survey> --map      the paid map
    python3 Codes/docmap/docmap.py <survey> --recall   the recall checks

With no flag it builds and saves the free outline of each document and
prints the state of each map. It makes no model call. --map shows the same
billable box as readiness and asks for a typed yes. --recall prints the
recall of each map from the free checks of the finds (recall.jsonl).
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODES = HERE.parent
for _folder in (HERE, CODES / "readiness", CODES / "harmonization"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import docmap_mapper as mapper  # noqa: E402
import docmap_store as store  # noqa: E402
import docmap_use as use  # noqa: E402
import docmap_view as view  # noqa: E402


def _state_lines(plan: mapper.Plan) -> list[str]:
    lines = []
    for document in plan.documents:
        held = store.load(plan.folder, document.sha256) or {}
        outline = held.get("outline") or {}
        routing = ((held.get("features") or {}).get("skip_rules") or {})
        said = [f"{document.folder}/{document.file}",
                f"map {held.get('status', 'none')}",
                f"{(held.get('document') or {}).get('pages', 0)} pages"]
        if outline.get("id_shape"):
            said.append(f"ids {outline['id_shape']} on "
                        f"{len(outline.get('ids_by_page') or {})} pages")
        if routing.get("state") == "present":
            said.append(f"routing on {len(routing.get('pages') or [])} pages")
        elif routing.get("state") == "absent":
            said.append("no routing line found (hint)")
        if outline.get("image_pages"):
            said.append(f"{len(outline['image_pages'])} image pages")
        if document.codebook:
            # CHANGED (2026-10-17, codebook map): a codebook of a survey
            # with no questionnaire file.
            said.append("codebook, read by variable"
                        + ("" if document.model else " (free)"))
        elif not document.model:
            said.append("outline only")
        lines.append(", ".join(said))
    return lines


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("survey", type=Path)
    parser.add_argument("--map", action="store_true",
                        help="map the documents with the model (billable)")
    parser.add_argument("--recall", action="store_true",
                        help="print the recall checks of the maps")
    parser.add_argument("--show", action="store_true", help="show the saved question maps (free)")
    args = parser.parse_args(argv)
    import survey_paths  # noqa: PLC0415

    # A master or harmonized folder given as the survey: its parent is the
    # survey folder, as readiness reads it (survey_paths.survey_folder_of).
    survey = survey_paths.survey_folder_of(args.survey.resolve())
    folder = store.folder_for(survey)
    if args.recall:
        lines = use.recall_lines(folder)
        import child_screen
        screen = child_screen.Screen()
        view.show_lines(lines or ["No find has checked a map yet."], screen.line, screen.c)
        return 0
    if args.show:
        import child_screen
        screen = child_screen.Screen()
        for path in sorted(folder.glob("*.json")):
            held = store.load(folder, path.stem)
            if held:
                view.show_lines(view.map_lines(held), screen.line, screen.c)
        return 0
    plan = mapper.prepare(survey)
    for line in _state_lines(plan):
        print(line)
    print(f"Maps: {folder}")
    if not args.map:
        return 0
    if not plan.groups:
        print("No paid map is needed. Nothing is sent.")
        return 0
    import child_screen  # noqa: PLC0415

    screen = child_screen.Screen()
    view.show_lines(view.decision_lines(plan), screen.line, screen.c)
    screen.box(view.consent_title(plan), mapper.consent_lines(plan))
    answer = screen.ask("Type yes to run it (Enter skips): ")
    if not child_screen.is_yes(answer):
        print("No model call was made. The free outline is kept.")
        return 0
    adapter = mapper.build_adapter(plan.max_calls * (1 + mapper.SERVER_RETRIES))

    def hear(event, *, number, total, files, said):
        if event == "start":
            print(f"call {number} of {total}: {', '.join(files)}")
        elif said:
            print(f"  {event}: {said}")

    result = mapper.run_map(plan, adapter, on_group=hear)
    view.show_lines(view.plan_lines(plan), screen.line, screen.c)
    print(mapper.summary_line(plan, result))
    if result.stop_reason:
        print(f"The step stopped: {result.stop_reason}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
