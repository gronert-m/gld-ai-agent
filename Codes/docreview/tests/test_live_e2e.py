"""End-to-end LIVE path, with a fake client standing in for the network.

Everything in this file is real except the HTTP client: the real handover builds
packets from the real fixture PDFs, the real ``LiveModelProvider`` drives the
real ``ModelAdapter``, the real prompt is rendered, and the real frozen schema
validates every answer. Only ``client.messages.create`` is a stand-in, so the
whole file runs offline and instantly.

That is deliberate. A test whose provider is a stub proves the orchestrator
calls something; this proves the request was actually built, that it carried the
document, that it was built ONCE per readable file, and that the unreadable ones
cost nothing at all.

What is pinned here:

  * one model call per READABLE file, none for the unreadable ones;
  * no sampling parameter at any depth of any request (temperature/top_p/top_k
    400 on current models, and the config has no knob for them);
  * the folder year is never in a request - the year check only works because
    the model reports the year the DOCUMENT states about itself;
  * a document_year_mismatch routes ONE file to a human and lets the batch
    finish and file the rest;
  * data_layout, questionnaire_support and the un-pinned `other` hatch produce
    the right names in the right folders, all the way onto disk;
  * the cost guard refuses before the first packet and the first call;
  * a packet that cannot be built is recorded and skipped, never sent.

NO NETWORK. If anything here ever needs an API key, that is a bug in the test.
"""
from __future__ import annotations

import dataclasses
import json
import re
import shutil
import tempfile
import threading
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()
_support.ensure_clean_fixtures()

import classifier_config
import classify
import handover
import intake
import model_adapter
import readability
import response_provider
import run_full
import run_read_path
from contracts import load_contracts
from vendored import sha256_file


RUN_ID = "LIVE"
TS = "1970-01-01T00:00:00Z"
UNREADABLE_FIXTURES = ("broken.pdf", "encrypted.pdf", "empty.pdf", "notes.xyz")
FORBIDDEN_REQUEST_KEYS = ("temperature", "top_p", "top_k")

# The per-document file context is a JSON blob in the USER message; the stable
# prefix (schema + taxonomy) goes in `system`. Routing on the user message only
# keeps the match unambiguous.
NAME_RE = re.compile(r'"current_file_name":\s*"([^"]+)"')


# ---------------------------------------------------------------------------
# the fake client: the only stand-in in this file
# ---------------------------------------------------------------------------
class FakeBlock:
    def __init__(self, text: str) -> None:
        self.type = "text"
        self.text = text


class FakeUsage:
    input_tokens = 1000
    output_tokens = 200
    cache_read_input_tokens = 0
    cache_creation_input_tokens = 0


class FakeResponse:
    def __init__(self, text: str) -> None:
        self.content = [FakeBlock(text)]
        self.stop_reason = "end_turn"
        self.usage = FakeUsage()
        self.stop_details = None


class _FakeMessages:
    def __init__(self, owner: "RecordingClient") -> None:
        self._owner = owner

    def create(self, **kwargs):
        return self._owner._create(**kwargs)


class RecordingClient:
    """Answers per document, records every request, and never touches a network.

    It reads the file name out of the request it was given rather than being
    handed a script, so a request built for the wrong document, or built twice
    for the same one, shows up in ``calls`` instead of passing quietly.
    """

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[dict] = []
        self.names: list[str] = []
        self._lock = threading.Lock()
        self.messages = _FakeMessages(self)

    @staticmethod
    def user_text(request: dict) -> str:
        chunks: list[str] = []
        for message in request.get("messages", []):
            content = message.get("content")
            if isinstance(content, str):
                chunks.append(content)
                continue
            for block in content or []:
                if isinstance(block, dict) and block.get("type") == "text":
                    chunks.append(str(block.get("text", "")))
        return "\n".join(chunks)

    def _create(self, **request):
        found = NAME_RE.findall(self.user_text(request))
        if not found:
            raise AssertionError("the request carried no file context")
        name = found[0]
        if name not in self.answers:
            raise AssertionError(f"a request was built for an unexpected file: {name!r}")
        with self._lock:
            self.calls.append(request)
            self.names.append(name)
        return FakeResponse(json.dumps(self.answers[name]))


class ScriptedClient(RecordingClient):
    """Like RecordingClient, but a named file can have scripted raw replies.

    ``scripts[name]`` is a list of raw strings served in order; once it is
    exhausted the last one repeats. Everything else answers from ``answers``.
    """

    def __init__(self, answers: dict, scripts: dict[str, list[str]]) -> None:
        super().__init__(answers)
        self.scripts = {name: list(replies) for name, replies in scripts.items()}
        self.attempts: dict[str, int] = {}

    def _create(self, **request):
        found = NAME_RE.findall(self.user_text(request))
        if not found:
            raise AssertionError("the request carried no file context")
        name = found[0]
        with self._lock:
            self.calls.append(request)
            self.names.append(name)
            index = self.attempts.get(name, 0)
            self.attempts[name] = index + 1
        script = self.scripts.get(name)
        if script:
            return FakeResponse(script[min(index, len(script) - 1)])
        if name not in self.answers:
            raise AssertionError(f"a request was built for an unexpected file: {name!r}")
        return FakeResponse(json.dumps(self.answers[name]))


class ExplodingClient:
    """Any call at all is a failure. Used where nothing may be sent."""

    def __init__(self) -> None:
        self.messages = _FakeMessages(self)

    def _create(self, **request):
        raise AssertionError(f"a model call was made when none was allowed: {request!r}")


def live_config(**overrides):
    config = dataclasses.replace(classifier_config.default_config(), mode="live")
    return dataclasses.replace(config, **overrides) if overrides else config


def live_stack(answers, config=None, contracts=None, client=None):
    """A live provider wired to the real adapter and a fake client."""
    config = config or live_config()
    contracts = contracts or load_contracts()
    client = RecordingClient(answers) if client is None else client
    adapter = model_adapter.ModelAdapter(
        config, contracts, client=client, sleep=lambda _seconds: None
    )
    provider = response_provider.LiveModelProvider(config, contracts=contracts, adapter=adapter)
    return provider, client, config


def answer(name, type_code, destination, descriptor, certainty="sure", **extra):
    """One schema-valid classifier answer."""
    obj = {
        "current_file_name": name,
        "readability_status": "machine_readable",
        "survey_identifier_determined": True,
        "survey_identifier": "GEO_2024_LFS",
        "type_code": type_code,
        "destination": destination,
        "descriptor": descriptor,
        "certainty": certainty,
        "evidence": [
            {"decision": "type_code", "location": "page 1", "finding": "Read from the document."}
        ],
    }
    obj.update(extra)
    return obj


def forbidden_keys_anywhere(value, path="request") -> list[str]:
    """Every forbidden key found at ANY depth, with the path that reached it."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            if key in FORBIDDEN_REQUEST_KEYS:
                found.append(f"{path}.{key}")
            found.extend(forbidden_keys_anywhere(child, f"{path}.{key}"))
    elif isinstance(value, (list, tuple)):
        for index, child in enumerate(value):
            found.extend(forbidden_keys_anywhere(child, f"{path}[{index}]"))
    return found


def hash_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def clean_answers() -> dict:
    return classify.load_responses(_support.CLEAN_RESPONSES)


# ---------------------------------------------------------------------------
# the live run, through the real stack
# ---------------------------------------------------------------------------
class TestLiveRunThroughTheRealStack(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        provider, client, config = live_stack(
            classify.load_responses(_support.RESPONSES), contracts=cls.c
        )
        cls.client = client
        cls.config = config
        cls.result = run_read_path.run_read_path(
            _support.DOC_DIR, None, cls.c, RUN_ID, TS, config=config, provider=provider,
        )

    def test_one_model_call_per_readable_file_and_no_repeats(self):
        # 13 intake files, 4 unreadable, so exactly 9 documents and 9 calls.
        self.assertEqual(len(self.client.calls), 9)
        self.assertEqual(len(set(self.client.names)), 9)
        self.assertEqual(self.result.summary["files_sent_to_model"], 9)
        self.assertEqual(
            self.result.summary["provider_telemetry"]["documents_called"], 9
        )

    def test_unreadable_files_never_reach_the_model(self):
        for name in UNREADABLE_FIXTURES:
            self.assertNotIn(name, self.client.names)

    def test_a_scan_is_sent_to_the_model_rather_than_written_off(self):
        # image_scan is not an unreadable status any more: a multimodal model
        # reads a scan. Stopping it here would bounce every scanned instrument
        # to a human, which is the opposite of the point.
        row = next(r for r in self.result.rows if r["original_filename"] == "scanned_form.pdf")
        self.assertEqual(row["readability_status"], "image_scan")
        self.assertIn("scanned_form.pdf", self.client.names)

    def test_every_request_actually_carried_the_document(self):
        for request in self.client.calls:
            blocks = [
                block
                for message in request["messages"]
                for block in (message.get("content") or [])
                if isinstance(block, dict) and block.get("type") in ("document", "image")
            ]
            self.assertEqual(len(blocks), 1, "one document per request")
            self.assertEqual(blocks[0]["source"]["media_type"], "application/pdf")
            self.assertTrue(blocks[0]["source"]["data"])

    def test_the_request_names_the_pinned_model_and_asks_for_the_schema(self):
        for request in self.client.calls:
            self.assertEqual(request["model"], self.config.model.id)
            self.assertIn("output_config", request)

    def test_no_sampling_parameter_at_any_depth_of_any_request(self):
        # Correction 3: temperature / top_p / top_k 400 on current models, so
        # they must not appear anywhere, at any nesting level, ever.
        for request in self.client.calls:
            self.assertEqual(forbidden_keys_anywhere(request), [])
            blob = json.dumps(request, default=str)
            for key in FORBIDDEN_REQUEST_KEYS:
                self.assertNotIn(f'"{key}"', blob)

    def test_the_folder_year_is_never_shown_to_the_model(self):
        # The year check exists only because the model cannot copy the folder's
        # year: it must report the year the document states about itself.
        for request in self.client.calls:
            blob = json.dumps(request, default=str)
            self.assertNotIn("folder_year", blob)
            self.assertNotIn("file_hash", blob)

    def test_the_live_run_reaches_exactly_the_fixture_run_s_verdicts(self):
        # The seam changed where the answer comes from. Given the same answers,
        # every downstream decision must be identical.
        fixture_run = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS
        )
        keys = (
            "original_filename", "proposed_filename", "type", "destination",
            "certainty", "recommended_action", "blocking_conditions",
        )
        live_rows = [{k: r[k] for k in keys} for r in self.result.rows]
        fixture_rows = [{k: r[k] for k in keys} for r in fixture_run.rows]
        self.assertEqual(live_rows, fixture_rows)
        self.assertEqual(self.result.render.markdown, fixture_run.render.markdown)

    def test_the_live_audit_records_which_model_answered(self):
        entries = self.result.render.audit_entries
        self.assertTrue(entries)
        for entry in entries:
            stamped = entry["classifier"]
            self.assertEqual(stamped["mode"], "live")
            self.assertEqual(stamped["model_id"], self.config.model.id)
            self.assertEqual(stamped["prompt_version"], self.config.prompt.version)
            self.assertNotIn("api_key", json.dumps(stamped).lower())

    def test_live_mode_cannot_fall_back_to_the_canned_answers(self):
        # A live run that quietly served fixtures would print a live banner over
        # canned verdicts. The factory must build a live provider even when a
        # --responses path is handed to it.
        provider = response_provider.coerce_provider(
            str(_support.RESPONSES), live_config(), self.c
        )
        self.assertIsInstance(provider, response_provider.LiveModelProvider)


# ---------------------------------------------------------------------------
# document_year_mismatch on a batch that must NOT halt
# ---------------------------------------------------------------------------
class TestYearMismatchDoesNotStopTheBatch(unittest.TestCase):
    """The wrong-round trap: one 2019 form in a 2024 folder.

    Run on the CLEAN fixture on purpose. The 13-file fixture halts for unrelated
    reasons, so "the batch was not halted" can only be proved on a batch that
    would otherwise finish - and here it finishes and files the other document.
    """

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    # CHANGED (2026-10-27, check audit): the two tests below were
    # test_the_contract_says_route_to_human_not_block_batch and
    # test_one_wrong_year_routes_that_file_and_the_rest_still_files. The
    # contract flags a year mismatch now: the file is filed under the folder
    # year, and the row carries the flag for the screen. Nothing halts. The
    # owner: "checks flag, never block".
    def test_the_contract_says_flag_not_block_batch(self):
        self.assertEqual(
            self.c.blocking_action("document_year_mismatch"), "flag"
        )

    def test_one_wrong_year_is_a_flag_and_every_file_files(self):
        answers = clean_answers()
        answers["GEO_2024_LFS_household_questionnaire.pdf"]["document_year_stated"] = 2019
        answers["GEO_2024_LFS_annual_report.pdf"]["document_year_stated"] = 2024

        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            provider, client, config = live_stack(answers, contracts=self.c)

            bundle = run_full.run_full(
                doc, None, self.c, RUN_ID, TS, live=True, config=config, provider=provider,
            )
            result = bundle["result"]
            # The judged rows: after the live move, the refreshed result
            # no longer lists the filed file.
            rows = {r["original_filename"]: r for r in bundle["filed_rows"]}

            # Both readable files were classified; the year is not a short-circuit.
            self.assertEqual(sorted(client.names), [
                "GEO_2024_LFS_annual_report.pdf",
                "GEO_2024_LFS_household_questionnaire.pdf",
            ])

            mismatched = rows["GEO_2024_LFS_household_questionnaire.pdf"]
            self.assertNotIn("document_year_mismatch", mismatched["blocking_conditions"])
            self.assertIn("document_year_mismatch", mismatched["flags"])
            self.assertEqual(2019, mismatched["document_year_stated"])
            self.assertEqual(mismatched["recommended_action"], "auto_file")

            # Nothing halted, and both files filed.
            self.assertFalse(result.summary["halted"])
            self.assertNotIn("document_year_mismatch", result.summary["batch_conditions"])
            self.assertEqual(rows["GEO_2024_LFS_annual_report.pdf"]["recommended_action"],
                             "auto_file")
            self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())

            # The questionnaire is filed under the year of the folder.
            self.assertFalse((doc / "GEO_2024_LFS_household_questionnaire.pdf").exists())
            self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_Q-Household.pdf").is_file())

    def test_a_matching_year_raises_nothing(self):
        answers = clean_answers()
        for obj in answers.values():
            obj["document_year_stated"] = 2024
        provider, _client, config = live_stack(answers, contracts=self.c)
        result = run_read_path.run_read_path(
            _support.CLEAN_DOC, None, self.c, RUN_ID, TS, config=config, provider=provider,
        )
        for row in result.rows:
            self.assertNotIn("document_year_mismatch", row["blocking_conditions"])
        self.assertFalse(result.summary["halted"])

    def test_an_absent_year_raises_nothing(self):
        answers = clean_answers()  # no document_year_stated at all
        provider, _client, config = live_stack(answers, contracts=self.c)
        result = run_read_path.run_read_path(
            _support.CLEAN_DOC, None, self.c, RUN_ID, TS, config=config, provider=provider,
        )
        for row in result.rows:
            self.assertNotIn("document_year_mismatch", row["blocking_conditions"])


# ---------------------------------------------------------------------------
# the new taxonomy types, end to end and onto disk
# ---------------------------------------------------------------------------
class TestNewTypesEndToEnd(unittest.TestCase):
    """data_layout, questionnaire_support, and the un-pinned `other` hatch."""

    EXTRAS = {
        "variable_layout.pdf": "GEO_2024_LFS_isic_codes.pdf",
        "show_cards.pdf": "GEO_2024_LFS_occupation_codes.pdf",
        "field_notes.pdf": "mystery_document.pdf",
    }

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def build_survey(self, base: Path) -> Path:
        survey = _support.copy_clean_survey(base)
        doc = survey / "Doc"
        for new_name, source in self.EXTRAS.items():
            shutil.copyfile(_support.DOC_DIR / source, doc / new_name)
        return doc

    def answers_with(self, other_destination: str) -> dict:
        answers = clean_answers()
        answers["variable_layout.pdf"] = answer(
            "variable_layout.pdf", "data_layout", "Questionnaires", "Main"
        )
        answers["show_cards.pdf"] = answer(
            "show_cards.pdf", "questionnaire_support", "Questionnaires", "ShowCards"
        )
        answers["field_notes.pdf"] = answer(
            "field_notes.pdf", "other", other_destination, "FieldNotes"
        )
        return answers

    def run_live(self, doc: Path, answers: dict, live: bool = True):
        provider, client, config = live_stack(answers, contracts=self.c)
        bundle = run_full.run_full(
            doc, None, self.c, RUN_ID, TS, live=live, config=config, provider=provider,
        )
        return bundle, client

    def test_the_two_new_types_are_named_and_filed_into_questionnaires(self):
        with tempfile.TemporaryDirectory() as base:
            doc = self.build_survey(Path(base))
            bundle, client = self.run_live(doc, self.answers_with("Questionnaires"))
            rows = {r["original_filename"]: r for r in bundle["filed_rows"]}

            layout = rows["variable_layout.pdf"]
            self.assertEqual(layout["type"], "data_layout")
            self.assertEqual(layout["proposed_filename"], "GEO_2024_LFS_DataLayout-Main.pdf")
            self.assertEqual(layout["destination"], "Doc/Questionnaires")
            self.assertEqual(layout["recommended_action"], "auto_file")

            support = rows["show_cards.pdf"]
            self.assertEqual(support["type"], "questionnaire_support")
            self.assertEqual(support["proposed_filename"], "GEO_2024_LFS_QSup-ShowCards.pdf")
            self.assertEqual(support["destination"], "Doc/Questionnaires")
            self.assertEqual(support["recommended_action"], "auto_file")

            # Neither may borrow the Q- prefix: that one is reserved for the
            # questionnaire people actually answer.
            for row in (layout, support):
                self.assertNotIn("_Q-", row["proposed_filename"])

            # And they are really on disk, in Doc/Questionnaires.
            self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_DataLayout-Main.pdf").is_file())
            self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_QSup-ShowCards.pdf").is_file())
            self.assertFalse((doc / "Technical" / "GEO_2024_LFS_DataLayout-Main.pdf").exists())
            self.assertFalse((doc / "Technical" / "GEO_2024_LFS_QSup-ShowCards.pdf").exists())
            self.assertEqual(len(client.names), 5)

    def test_an_other_file_is_not_forced_into_technical(self):
        with tempfile.TemporaryDirectory() as base:
            doc = self.build_survey(Path(base))
            bundle, _client = self.run_live(doc, self.answers_with("Questionnaires"))
            row = {r["original_filename"]: r for r in bundle["filed_rows"]}["field_notes.pdf"]

            self.assertEqual(row["type"], "other")
            self.assertEqual(row["destination"], "Doc/Questionnaires")
            # `other` names are numbered deterministically by the batch step.
            self.assertEqual(row["proposed_filename"], "GEO_2024_LFS_Other-01.pdf")
            self.assertTrue((doc / "Questionnaires" / "GEO_2024_LFS_Other-01.pdf").is_file())
            self.assertFalse((doc / "Technical" / "GEO_2024_LFS_Other-01.pdf").exists())

    def test_an_other_file_still_goes_to_technical_when_the_model_says_so(self):
        # The hatch is open in BOTH directions; the model's read decides.
        with tempfile.TemporaryDirectory() as base:
            doc = self.build_survey(Path(base))
            bundle, _client = self.run_live(doc, self.answers_with("Technical"))
            row = {r["original_filename"]: r for r in bundle["filed_rows"]}["field_notes.pdf"]
            self.assertEqual(row["destination"], "Doc/Technical")
            self.assertTrue((doc / "Technical" / "GEO_2024_LFS_Other-01.pdf").is_file())
            self.assertFalse((doc / "Questionnaires" / "GEO_2024_LFS_Other-01.pdf").exists())


# ---------------------------------------------------------------------------
# the cost guard
# ---------------------------------------------------------------------------
class TestCostGuardRefusesBeforeSpending(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def config_with_limit(self, limit: int):
        return live_config(cost=classifier_config.CostSettings(max_files_per_run=limit))

    def test_the_full_path_refuses_and_sends_nothing_and_moves_nothing(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            # Three more readable files, so five would be sent against a limit of 2.
            for name in ("a.pdf", "b.pdf", "c.pdf"):
                shutil.copyfile(_support.DOC_DIR / "mystery_document.pdf", doc / name)
            before = hash_tree(survey)

            config = self.config_with_limit(2)
            provider, client, _config = live_stack(
                {}, config=config, contracts=self.c, client=ExplodingClient()
            )
            with self.assertRaises(run_read_path.CostGuardExceeded) as ctx:
                run_full.run_full(
                    doc, None, self.c, RUN_ID, TS, live=True, config=config, provider=provider,
                )

            message = str(ctx.exception)
            self.assertIn("5 files", message)
            self.assertIn("max_files_per_run is 2", message)
            # Nothing sent (the client would have raised), nothing moved.
            self.assertEqual(before, hash_tree(survey))
            self.assertIsInstance(client, ExplodingClient)

    def test_no_packet_is_even_built_when_the_run_is_refused(self):
        built: list[str] = []
        real_build_packet = handover.build_packet

        def counting_build_packet(*args, **kwargs):
            built.append(str(args[0]))
            return real_build_packet(*args, **kwargs)

        config = self.config_with_limit(2)
        provider, _client, _config = live_stack(
            {}, config=config, contracts=self.c, client=ExplodingClient()
        )
        handover.build_packet = counting_build_packet
        try:
            with self.assertRaises(run_read_path.CostGuardExceeded):
                run_read_path.run_read_path(
                    _support.DOC_DIR, None, self.c, RUN_ID, TS,
                    config=config, provider=provider,
                )
        finally:
            handover.build_packet = real_build_packet
        self.assertEqual(built, [], "the refusal must cost not even a packet build")

    def test_the_run_proceeds_at_the_limit(self):
        config = self.config_with_limit(9)
        provider, client, _config = live_stack(
            classify.load_responses(_support.RESPONSES), config=config, contracts=self.c
        )
        result = run_read_path.run_read_path(
            _support.DOC_DIR, None, self.c, RUN_ID, TS, config=config, provider=provider,
        )
        self.assertEqual(result.summary["files_sent_to_model"], 9)
        self.assertEqual(len(client.calls), 9)


# ---------------------------------------------------------------------------
# unbuildable packets
# ---------------------------------------------------------------------------
class TestUnbuildablePacketsAreSkipped(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.config = live_config()

    def test_a_file_with_no_substantive_content_is_recorded_and_never_sent(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            # Readable as text, but nothing a model could classify.
            (doc / "codes.csv").write_text("a,b\n", encoding="utf-8")

            provider, client, config = live_stack(clean_answers(), contracts=self.c)
            result = run_read_path.run_read_path(
                doc, None, self.c, RUN_ID, TS, config=config, provider=provider,
            )

            self.assertNotIn("codes.csv", client.names)
            self.assertIn("codes.csv", result.summary["skipped_before_classifier"])
            row = next(r for r in result.rows if r["original_filename"] == "codes.csv")
            self.assertEqual(row["recommended_action"], "needs_human")
            self.assertIn("file_unreadable", row["blocking_conditions"])
            self.assertIn("No document could be handed", row["evidence_summary"])

            # The other files were still classified: one bad file is not a stop.
            self.assertEqual(sorted(client.names), [
                "GEO_2024_LFS_annual_report.pdf",
                "GEO_2024_LFS_household_questionnaire.pdf",
            ])

    def test_a_file_that_vanishes_before_handover_is_recorded_not_sent(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            manifest = intake.scan(doc, self.c.readme_filename())
            ratings = {rec.name: readability.rate(rec.path) for rec in manifest.files}
            (doc / "GEO_2024_LFS_annual_report.pdf").unlink()

            packets, skipped = run_read_path.build_packets(
                manifest, ratings, self.c, self.config
            )
            self.assertNotIn("GEO_2024_LFS_annual_report.pdf", packets)
            self.assertIn("GEO_2024_LFS_annual_report.pdf", skipped)
            self.assertIn("not found", skipped["GEO_2024_LFS_annual_report.pdf"])
            # And the file that is still there is still handed over.
            self.assertIn("GEO_2024_LFS_household_questionnaire.pdf", packets)

    def test_the_provider_refuses_an_unbuildable_packet_if_one_ever_reaches_it(self):
        # Belt and braces: the orchestrator filters these out, and the provider
        # refuses them anyway rather than buying a call on empty content.
        provider, client, _config = live_stack({}, contracts=self.c, client=ExplodingClient())
        with tempfile.TemporaryDirectory() as base:
            stub = Path(base) / "codes.csv"
            stub.write_text("a,b\n", encoding="utf-8")
            packet = handover.build_packet(
                str(stub), "machine_readable", "GEO_2024_LFS", "master", self.config
            )
        self.assertFalse(packet["buildable"])
        self.assertEqual(packet["current_file_name"], "codes.csv")
        with self.assertRaises(response_provider.UnbuildablePacketError):
            provider.get(packet)
        self.assertIsInstance(client, ExplodingClient)

    def test_an_unreadable_file_short_circuits_ahead_of_the_provider(self):
        provider, _client, _config = live_stack(
            {}, contracts=self.c, client=ExplodingClient()
        )
        for status in ("encrypted", "corrupted", "empty", "unsupported"):
            with self.subTest(status=status):
                result = classify.classify("x.pdf", status, provider, self.c)
                self.assertTrue(result.unreadable)
                self.assertIn("file_unreadable", result.blocking_flags)


# ---------------------------------------------------------------------------
# a bad answer from the model
# ---------------------------------------------------------------------------
class TestAnInvalidAnswerStopsTheBatch(unittest.TestCase):
    """The rule the whole seam rests on: never fabricate a passing object.

    A well-formed but WRONG answer is a verdict. A reply that will not parse or
    will not validate is a transport-shaped failure, so it is retried once - and
    if the repair cap is exhausted the LAST INVALID object comes back, the
    existing schema_validation_failed fires, and its contract action sends
    that file to a person. The file with the bad answer is not filed.
    CHANGED (2026-10-28, stale texts): this said that the contract action
    stops the batch and that nothing is filed, the rule before 2026-10-27.
    The class keeps its old name, so its test ids do not change.
    """

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def smuggled_filename_answer(self, name: str) -> str:
        # additionalProperties is false, so a proposed filename fails the schema.
        obj = dict(clean_answers()[name], proposed_file_name="GEO_2024_LFS_Q-Household.pdf")
        return json.dumps(obj)

    # CHANGED (2026-10-27, check audit): the test was
    # test_an_answer_that_never_validates_halts_the_batch_and_files_nothing.
    # schema_validation_failed stopped the batch. The code validates each
    # file on its own, so only the file with the bad answer waits for a
    # person now, and the file that was fine is filed. Nothing is
    # fabricated: the bad file has no proposed name. The owner: "checks
    # flag, never block".
    def test_an_answer_that_never_validates_holds_only_its_file(self):
        bad = "GEO_2024_LFS_household_questionnaire.pdf"
        client = ScriptedClient(
            clean_answers(),
            {bad: [self.smuggled_filename_answer(bad), self.smuggled_filename_answer(bad)]},
        )
        provider, _client, config = live_stack(
            clean_answers(), contracts=self.c, client=client
        )
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            before = hash_tree(survey)

            bundle = run_full.run_full(
                doc, None, self.c, RUN_ID, TS, live=True, config=config, provider=provider,
            )
            result = bundle["result"]
            row = next(r for r in result.rows if r["original_filename"] == bad)

            self.assertIn("schema_validation_failed", row["blocking_conditions"])
            self.assertEqual(row["recommended_action"], "needs_human")
            self.assertEqual(row["proposed_filename"], "")
            self.assertFalse(result.summary["halted"])
            self.assertNotIn("schema_validation_failed", result.summary["batch_conditions"])

            # The repair cap was one extra call, and then it stopped.
            self.assertEqual(client.attempts[bad], config.retry.repair_total_calls)
            self.assertEqual(client.attempts["GEO_2024_LFS_annual_report.pdf"], 1)

            # The file that was fine is filed, and the bad one stays put.
            self.assertFalse(bundle["filing"].halted)
            self.assertNotEqual(before, hash_tree(survey))
            self.assertTrue((doc / "Technical" / "GEO_2024_LFS_AR-Main.pdf").is_file())
            self.assertTrue((doc / bad).is_file())

    def test_one_bad_reply_is_repaired_and_the_batch_carries_on(self):
        # A single malformed reply is a wobble, not a verdict: it costs one extra
        # call and nothing else changes.
        wobbly = "GEO_2024_LFS_household_questionnaire.pdf"
        client = ScriptedClient(
            clean_answers(),
            {wobbly: ["not json at all", json.dumps(clean_answers()[wobbly])]},
        )
        provider, _client, config = live_stack(
            clean_answers(), contracts=self.c, client=client
        )
        result = run_read_path.run_read_path(
            _support.CLEAN_DOC, None, self.c, RUN_ID, TS, config=config, provider=provider,
        )
        row = next(r for r in result.rows if r["original_filename"] == wobbly)

        self.assertEqual(client.attempts[wobbly], 2)
        self.assertNotIn("schema_validation_failed", row["blocking_conditions"])
        self.assertEqual(row["proposed_filename"], "GEO_2024_LFS_Q-Household.pdf")
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertFalse(result.summary["halted"])


if __name__ == "__main__":
    unittest.main()
