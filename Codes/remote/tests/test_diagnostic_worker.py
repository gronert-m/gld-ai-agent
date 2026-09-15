"""Mailbox lifecycle checks without credentials, network, or pipeline runs."""
from __future__ import annotations

import copy
from datetime import timedelta
import hashlib
import json
from pathlib import Path
import sys
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import diagnostic_mailbox as mailbox
import request_diagnostic as reader
import watch_diagnostics as worker


class MemoryMailbox:
    """A SHA-checked store with controllable ambiguous writes and deletions."""

    def __init__(self):
        self.documents = {}
        self.calls = []
        self.failed_puts = 0
        self.accept_failed_put = False
        self.failed_deletes = set()

    def check_access(self):
        self.calls.append(("check_access",))

    def get_sha(self, path):
        self.calls.append(("get_sha", path))
        found = self.documents.get(path)
        return found[1] if found else None

    def seed(self, path, document):
        raw = json.dumps(document, sort_keys=True).encode()
        self.documents[path] = (copy.deepcopy(document), hashlib.sha1(raw).hexdigest())

    def list_files(self, folder):
        self.calls.append(("list", folder))
        return sorted(path for path in self.documents if path.startswith(folder + "/"))

    def get(self, path):
        self.calls.append(("get", path))
        return copy.deepcopy(self.documents.get(path))

    def put_new(self, path, document):
        self.calls.append(("put", path))
        if self.failed_puts:
            self.failed_puts -= 1
            if self.accept_failed_put:
                self.seed(path, document)
            raise mailbox.MailboxError("temporary publication failure")
        if path in self.documents:
            if self.documents[path][0] != document:
                raise mailbox.MailboxError("different content already exists")
            return
        self.seed(path, document)

    def delete(self, path, sha):
        self.calls.append(("delete", path))
        if path in self.failed_deletes:
            raise mailbox.MailboxError("temporary cleanup failure")
        if path not in self.documents:
            return
        if self.documents[path][1] != sha:
            raise mailbox.MailboxError("revision changed")
        del self.documents[path]


def request_path(request):
    return f"{mailbox.REQUESTS}/{request['id']}.json"


def result_path(request):
    return f"{mailbox.RESULTS}/{request['id']}.json"


def seed_request(client, number=1, *, now=None, **changes):
    document = mailbox.new_request("WINDOWS-LAPTOP", "prep-123", 0, now=now)
    document["id"] = f"{number:032x}"
    document.update(changes)
    client.seed(request_path(document), document)
    return document


def seed_response(client, request, *, exit_code=0, console="collected console"):
    current = client.get(request_path(request))
    response = dict(version=1, id=request["id"], request=request,
                    request_sha=current[1] if current else "request-sha",
                    finished_at=mailbox.stamp(mailbox.utcnow()),
                    snapshot={"exit_code": exit_code, "console": console})
    client.seed(result_path(request), response)
    return response


def collector_mock():
    return mock.Mock(return_value={"exit_code": 0, "console": "fresh console"})


def test_malformed_file_does_not_poison_later_requests(tmp_path):
    client = MemoryMailbox()
    bad = seed_request(client, 1)
    good = seed_request(client, 2)
    real_get = client.get

    def get(path):
        if path == request_path(bad):
            raise mailbox.InvalidDocumentError("bad JSON")
        return real_get(path)

    client.get = get
    collect = collector_mock()
    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1
    assert result_path(good) in client.documents
    assert collect.call_count == 1
    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1
    assert collect.call_count == 1


def test_malformed_answer_is_skipped_without_resampling_or_blocking_others(tmp_path):
    client = MemoryMailbox()
    bad = seed_request(client, 1)
    good = seed_request(client, 2)
    seed_response(client, bad)
    real_get = client.get

    def get(path):
        if path == result_path(bad):
            raise mailbox.InvalidDocumentError("oversized answer")
        return real_get(path)

    client.get = get
    collect = collector_mock()
    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1
    assert result_path(good) in client.documents
    assert collect.call_count == 1


def test_one_tick_samples_only_the_oldest_pending_request(tmp_path):
    client = MemoryMailbox()
    now = mailbox.utcnow()
    newest = seed_request(client, 1, now=now)
    oldest = seed_request(client, 2, now=now - timedelta(seconds=30))
    seed_request(client, 3, now=now - timedelta(seconds=10))
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "windows-laptop", collector=collect) == 0

    collect.assert_called_once_with(tmp_path, run_id="prep-123", sample_seconds=0)
    assert result_path(oldest) in client.documents
    assert result_path(newest) not in client.documents
    assert len([path for path in client.documents if path.startswith(mailbox.RESULTS)]) == 1


def test_existing_response_is_not_sampled_again(tmp_path):
    client = MemoryMailbox()
    request = seed_request(client)
    response = seed_response(client, request)
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 0

    collect.assert_not_called()
    assert client.get(result_path(request))[0] == response


@pytest.mark.parametrize("accept_before_failure", [False, True])
def test_failed_publication_is_retried_without_recollecting(tmp_path, accept_before_failure):
    client = MemoryMailbox()
    request = seed_request(client)
    client.failed_puts = 1
    client.accept_failed_put = accept_before_failure
    collect = collector_mock()

    with pytest.raises(mailbox.MailboxError, match="publication failure"):
        worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect)
    cache = tmp_path / "runs" / ".diagnostics" / f"{request['id']}.json"
    assert cache.is_file()
    saved = json.loads(cache.read_text())

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 0

    collect.assert_called_once()
    assert client.get(result_path(request))[0] == saved


@pytest.mark.parametrize("change", ["withdraw", "expire", "revise"])
def test_request_is_rechecked_after_collection(tmp_path, change):
    client = MemoryMailbox()
    clock = [mailbox.utcnow()]
    request = seed_request(client, now=clock[0])

    def collect(*args, **kwargs):
        if change == "withdraw":
            del client.documents[request_path(request)]
        elif change == "expire":
            clock[0] += timedelta(seconds=mailbox.TTL_SECONDS + 1)
        else:
            revised = dict(request, run_id="another-run")
            client.seed(request_path(request), revised)
        return {"exit_code": 0, "console": "finished after request changed"}

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect,
                       now=lambda: clock[0]) == 0

    assert result_path(request) not in client.documents
    assert not list((tmp_path / "runs" / ".diagnostics").glob("*.json"))


def test_expiry_cleans_request_response_and_local_retry_cache(tmp_path):
    client = MemoryMailbox()
    request = seed_request(client, now=mailbox.utcnow() - timedelta(minutes=16))
    response = seed_response(client, request)
    spool = tmp_path / "runs" / ".diagnostics"
    spool.mkdir(parents=True)
    (spool / f"{request['id']}.json").write_text(json.dumps(response))
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 0

    collect.assert_not_called()
    assert not client.documents
    assert not list(spool.iterdir())
    assert [path for operation, path in client.calls if operation == "delete"] == [
        request_path(request), result_path(request)]


def test_orphan_response_is_removed_on_a_healthy_tick(tmp_path):
    client = MemoryMailbox()
    request = seed_request(client)
    seed_response(client, request)
    del client.documents[request_path(request)]
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 0

    assert not client.documents
    collect.assert_not_called()


def test_other_machine_requests_and_expired_answers_are_left_alone(tmp_path):
    client = MemoryMailbox()
    seed_request(client, 1, machine="OTHER-PC")
    expired = seed_request(client, 2, machine="OTHER-PC",
                           now=mailbox.utcnow() - timedelta(minutes=16))
    seed_response(client, expired)
    before = copy.deepcopy(client.documents)
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 0

    assert client.documents == before
    collect.assert_not_called()


@pytest.mark.parametrize("changes", [
    {"command": "powershell"},
    {"run_id": "../../private"},
    {"sample_seconds": 31},
    {"sample_seconds": True},
])
def test_invalid_request_never_reaches_collector(tmp_path, changes):
    client = MemoryMailbox()
    seed_request(client, **changes)
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1

    collect.assert_not_called()
    assert not any(operation == "put" for operation, _ in client.calls)


def test_mismatched_response_does_not_trigger_a_new_sample(tmp_path):
    client = MemoryMailbox()
    request = seed_request(client)
    response = seed_response(client, request)
    response["request_sha"] = "different-revision"
    client.seed(result_path(request), response)
    collect = collector_mock()

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1

    collect.assert_not_called()
    assert client.get(result_path(request))[0] == response


def test_busy_pipeline_lock_does_not_block_diagnostics_or_invoke_commands(tmp_path):
    import diagnostic_snapshot

    client = MemoryMailbox()
    request = seed_request(client)
    pipeline_lock = tmp_path / "runs" / ".watcher.lock"
    pipeline_lock.parent.mkdir()
    pipeline_lock.write_text("pipeline is busy")
    collect = collector_mock()
    with mock.patch.object(worker.GitHubMailbox, "from_repo", return_value=client), \
            mock.patch.object(worker.platform, "node", return_value="WINDOWS-LAPTOP"), \
            mock.patch.object(diagnostic_snapshot, "collect_snapshot", collect), \
            mock.patch("subprocess.run", side_effect=AssertionError("unexpected external command")):
        assert worker.main(["--repo", str(tmp_path)]) == 0

    assert pipeline_lock.read_text() == "pipeline is busy"
    assert result_path(request) in client.documents
    collect.assert_called_once()


def test_independent_diagnostics_lock_prevents_overlapping_ticks(tmp_path):
    lock = worker.acquire_lock(tmp_path / "runs" / ".diagnostics.lock")
    assert lock is not None
    try:
        with mock.patch.object(worker.GitHubMailbox, "from_repo") as connect:
            assert worker.main(["--repo", str(tmp_path)]) == 0
        connect.assert_not_called()
    finally:
        lock.close()


def test_collector_exception_returns_bounded_failure_without_exception_contents(tmp_path):
    client = MemoryMailbox()
    request = seed_request(client)
    collect = mock.Mock(side_effect=RuntimeError("credential=do-not-publish"))

    assert worker.tick(client, tmp_path, "WINDOWS-LAPTOP", collector=collect) == 1

    snapshot = client.get(result_path(request))[0]["snapshot"]
    assert snapshot["exit_code"] == 1
    assert "RuntimeError" in snapshot["console"]
    assert "do-not-publish" not in snapshot["console"]


def test_reader_prints_result_before_deleting_request_then_response(capsys):
    client = MemoryMailbox()
    request = seed_request(client)
    seed_response(client, request)

    assert reader.receive(client, request["id"], "windows-laptop", 0) == 0

    assert "collected console" in capsys.readouterr().out
    assert not client.documents
    assert [path for operation, path in client.calls if operation == "delete"] == [
        request_path(request), result_path(request)]


@pytest.mark.parametrize("folder", [mailbox.REQUESTS, mailbox.RESULTS])
def test_reader_retains_visible_output_when_cleanup_fails(capsys, folder):
    client = MemoryMailbox()
    request = seed_request(client)
    seed_response(client, request)
    client.failed_deletes.add(f"{folder}/{request['id']}.json")

    assert reader.receive(client, request["id"], "WINDOWS-LAPTOP", 0) == 1

    output = capsys.readouterr()
    assert "collected console" in output.out
    assert "cleanup failed" in output.err
    assert f"--cleanup {request['id']}" in output.err
    assert result_path(request) in client.documents
    assert "Temporary request and response removed" not in output.out


def test_reader_rejects_changed_request_without_deleting_evidence():
    client = MemoryMailbox()
    request = seed_request(client)
    seed_response(client, request)
    client.seed(request_path(request), dict(request, run_id="different-run"))

    with pytest.raises(mailbox.MailboxError, match="request changed"):
        reader.receive(client, request["id"], "WINDOWS-LAPTOP", 0)

    assert not any(operation == "delete" for operation, _ in client.calls)


def test_reader_returns_nonzero_for_a_failed_snapshot_and_still_cleans(capsys):
    client = MemoryMailbox()
    request = seed_request(client)
    seed_response(client, request, exit_code=1, console="read-only Git query failed")

    assert reader.receive(client, request["id"], "WINDOWS-LAPTOP", 0) == 1

    assert "read-only Git query failed" in capsys.readouterr().out
    assert not client.documents


def test_wait_deadline_is_bounded_and_timeout_keeps_request_for_later(capsys):
    client = MemoryMailbox()
    request = seed_request(client)
    clock = [10.0]
    pauses = []

    def sleep(seconds):
        pauses.append(seconds)
        clock[0] += seconds

    assert reader.receive(client, request["id"], "WINDOWS-LAPTOP", 7,
                          clock=lambda: clock[0], sleep=sleep) == 2

    assert pauses == [5, 2]
    assert request_path(request) in client.documents
    assert f"--read {request['id']}" in capsys.readouterr().out
