"""The scripted model of the document map tests. No network, no model.

``scripted_adapter(answers)`` is the real repair loop of
docreview/model_adapter.ModelAdapter with a scripted client: each call takes
the next answer of the script. An answer is a dict (sent as JSON text), a
string (sent as is), or an exception (raised by the client, as a transport
failure is). The contract check is the real MapContracts of the mapper, so a
wrong page or a wrong quote gets the real repair message. The client keeps
every request, so a test can read what was sent.

``write_pdf(path, pages)`` writes a text PDF with one string for each page
(each line of a string is one line of the page).
"""
from __future__ import annotations

import dataclasses
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable

HERE = Path(__file__).resolve().parent
DOCMAP = HERE.parent
CODES = DOCMAP.parent
for _folder in (DOCMAP, CODES / "docreview", CODES / "harmonization",
                CODES / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import classifier_config  # noqa: E402
import docmap_mapper as mapper  # noqa: E402
import model_adapter  # noqa: E402


class ServerError(Exception):
    """A transport failure that the adapter retries once (status 500)."""

    status_code = 500


class ScriptedClient:
    def __init__(self, answers: Iterable[Any]) -> None:
        self.answers = list(answers)
        self.requests: list[dict[str, Any]] = []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request: Any) -> Any:
        self.requests.append(request)
        if not self.answers:
            raise AssertionError("the script has no answer left")
        answer = self.answers.pop(0)
        if isinstance(answer, BaseException):
            raise answer
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text=text)],
            usage=SimpleNamespace(input_tokens=1000, output_tokens=200,
                                  cache_read_input_tokens=0,
                                  cache_creation_input_tokens=0),
            stop_reason="end_turn")


class ScriptedMapAdapter(model_adapter.ModelAdapter):
    """The base adapter with the map packet as one text block."""

    def build_document_blocks(self, packet: Any) -> list[dict[str, Any]]:
        return [{"type": "text", "text": str(packet.get("text") or "")}]


def scripted_adapter(answers: Iterable[Any], *, limit: int = 60
                     ) -> ScriptedMapAdapter:
    config = dataclasses.replace(classifier_config.default_config(), mode="live")
    config = dataclasses.replace(
        config, retry=dataclasses.replace(
            config.retry, repair_attempts=mapper.REPAIRS,
            transient_attempts=mapper.SERVER_RETRIES, backoff_seconds=0.0))
    client = ScriptedClient(answers)
    adapter = ScriptedMapAdapter(
        config, mapper.MapContracts(), client=client, sleep=lambda _s: None,
        budget=model_adapter.CallBudget(limit),
        prompt_text=mapper.prompt_text())
    adapter.scripted = client
    return adapter


def _escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def write_pdf(path: Path, pages: list[str]) -> Path:
    """A PDF with one text page for each string (pypdf only, Helvetica, 9
    points). Each line of a string is one line of the page. A page with
    fewer than 200 characters reads as an image page
    (document_text.needs_image), so the tests pad the pages that need text."""
    from pypdf import PdfWriter  # noqa: PLC0415
    from pypdf.generic import DictionaryObject, NameObject, StreamObject  # noqa: PLC0415

    writer = PdfWriter()
    for text in pages:
        page = writer.add_blank_page(width=612, height=842)
        font = DictionaryObject({
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        })
        page[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject(
                {NameObject("/F1"): writer._add_object(font)})})
        body = " T* ".join(f"({_escape(line)}) Tj"
                           for line in str(text).splitlines())
        stream = StreamObject()
        stream.set_data(f"BT /F1 9 Tf 12 TL 40 800 Td {body} ET".encode("latin-1"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as handle:
        writer.write(handle)
    return path


def section(pages, anchor, *, filters=(), skip=None, min_age=None,
            period=None, universe=None, not_printed=()) -> dict[str, Any]:
    """One section entry of an answer."""
    return {"pages": [list(pair) for pair in pages],
            "anchor": {"page": anchor[0], "quote": anchor[1]},
            "filter": [{"page": page, "quote": quote} for page, quote in filters],
            "skip_rules": ({"page": skip[0], "quote": skip[1]} if skip else None),
            "min_age": ({"page": min_age[0], "quote": min_age[1],
                         "value": min_age[2]} if min_age else None),
            "reference_period": ({"page": period[0], "quote": period[1],
                                  "value": period[2]} if period else None),
            "universe": ({"page": universe[0], "quote": universe[1]}
                         if universe else None),
            "not_printed": list(not_printed)}


FILLER = ("Interviewer: read each question aloud and write the code of the "
          "answer in the box. Do not read the codes to the person. Ask "
          "every member of the household. Write one answer for each line, "
          "and check the line before you go on.")


def page(*lines: str) -> str:
    """A page text with enough characters to read as a text page."""
    return "\n".join([*lines, FILLER[:120], FILLER[120:]])


def make_survey(root: Path, name: str = "TST_2024_LFS", *,
                questionnaires: dict[str, list[str]] | None = None,
                technical: dict[str, list[str]] | None = None) -> Path:
    """A survey folder with PDFs in Doc/Questionnaires and Doc/Technical,
    and the Work folder of its adaptation folder."""
    survey = Path(root) / name
    doc = survey / f"{name}_V01_M" / "Doc"
    for folder, files in (("Questionnaires", questionnaires or {}),
                          ("Technical", technical or {})):
        (doc / folder).mkdir(parents=True, exist_ok=True)
        for file, pages in files.items():
            write_pdf(doc / folder / file, pages)
    (survey / f"{name}_V01_M_V01_A_GLD" / "Work").mkdir(parents=True,
                                                         exist_ok=True)
    return survey


def write_reviews(survey: Path, types: dict[str, str]) -> None:
    """A doc-check log that gives the type of each file by its sha256."""
    import hashlib  # noqa: PLC0415
    import prep_paths  # noqa: PLC0415

    folder = prep_paths.work_folder(survey) / "harmonization-readiness" / "docreview"
    folder.mkdir(parents=True, exist_ok=True)
    records = []
    for path, kind in types.items():
        sha = hashlib.sha256(Path(path).read_bytes()).hexdigest()
        records.append({"file_hash": sha, "document_type": kind,
                        "readability_status": "machine_readable"})
    (folder / "doc_actions_20261006.log").write_text(
        "\n".join(json.dumps(record) for record in records) + "\n",
        encoding="utf-8")
