"""The diagnostic channel cannot become a shell or arbitrary GitHub writer."""
import base64
import io
import json
import subprocess
import sys
import urllib.error
from datetime import timedelta
from pathlib import Path
from unittest import mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import diagnostic_mailbox as mailbox


def test_request_rejects_commands_paths_and_extra_fields():
    good = mailbox.new_request("PC-LAPTOP", "20260915-run", 20)
    for change in ({"operation": "powershell"}, {"command": "whoami"},
                   {"run_id": "../../secret"}, {"run_id": "C:\\secret"},
                   {"machine": "PC;Invoke-Expression"}, {"sample_seconds": True},
                   {"sample_seconds": 31}, {"id": "../x"}):
        with pytest.raises(ValueError):
            mailbox.validate_request(dict(good, **change))


def test_expiry_is_bounded_but_old_requests_can_be_validated_for_cleanup():
    now = mailbox.utcnow()
    old = mailbox.new_request("PC", now=now - timedelta(hours=1))
    mailbox.validate_request(old, now=now)
    with pytest.raises(ValueError):
        mailbox.validate_request(dict(old, expires_at=mailbox.stamp(now)), now=now)
    future = mailbox.new_request("PC", now=now + timedelta(hours=1))
    with pytest.raises(ValueError):
        mailbox.validate_request(future, now=now)
    with pytest.raises(ValueError):
        mailbox.validate_request(dict(old, created_at="2026-01-01T00:00:00"), now=now)


@pytest.mark.parametrize("remote", ["https://github.com/person/project.git", "git@github.com:person/project.git", "ssh://git@github.com/person/project.git"])
def test_origin_parsing_and_branch_are_read_only(remote):
    with mock.patch.object(mailbox, "git_read", side_effect=[remote, "harmonization-prep"]) as git:
        assert mailbox.repository_settings(Path(".")) == ("person/project", "harmonization-prep")
    assert [call.args[1][0] for call in git.call_args_list] == ["remote", "symbolic-ref"]


@pytest.mark.parametrize("remote", ["https://github.com.evil.test/a/b", "https://token@github.com/a/b", "https://elsewhere/a/b", "../local"])
def test_origin_rejects_external_hosts_and_embedded_secrets(remote):
    with mock.patch.object(mailbox, "git_read", return_value=remote):
        with pytest.raises(mailbox.MailboxError):
            mailbox.repository_settings(Path("."))


def test_explicit_mailbox_branch_is_validated_and_not_checked_out():
    with mock.patch.object(mailbox, "repository_settings", return_value=("a/b", "feature")), \
         mock.patch.object(mailbox, "github_token", return_value="secret"), \
         mock.patch.object(mailbox, "git_read") as git:
        client = mailbox.GitHubMailbox.from_repo(Path("."), "harmonization-prep")
    assert client.branch == "harmonization-prep"
    git.assert_called_once_with(Path("."), ["check-ref-format", "--branch", "harmonization-prep"])


def test_api_never_sends_credentials_to_a_redirect_or_arbitrary_path():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._open = mock.Mock()
    for path in ("runs/requests/x.json", "runs/diagnostics/requests/../../x", "https://evil.test"):
        with pytest.raises(mailbox.MailboxError):
            client._api("PUT", path, {})
    client._open.assert_not_called()
    assert mailbox.NoRedirect().redirect_request(None, None, 301, "", {}, "https://evil.test") is None


def test_api_error_omits_server_body_and_credentials():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._open = mock.Mock(side_effect=urllib.error.HTTPError("https://api.github.com", 403,
                                                            "SECRET", {}, io.BytesIO(b"SECRET")))
    with pytest.raises(mailbox.MailboxError, match="HTTP 403") as error:
        client.get(f"{mailbox.REQUESTS}/{'a' * 32}.json")
    assert "SECRET" not in str(error.value)


def test_oversized_document_is_refused_before_write():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._api = mock.Mock()
    with pytest.raises(mailbox.MailboxError):
        client.put_new(f"{mailbox.REQUESTS}/{'a' * 32}.json", {"console": "x" * 160_001})
    client._api.assert_not_called()


def test_lost_write_response_reads_back_instead_of_duplicate_or_overwrite():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    document = {"id": "a" * 32}
    client._api = mock.Mock(side_effect=mailbox.MailboxError("connection lost"))
    client.get = mock.Mock(return_value=(document, "sha"))
    client.put_new(f"{mailbox.REQUESTS}/{'a' * 32}.json", document)
    assert client._api.call_count == 1
    client.get.return_value = ({"other": True}, "sha")
    with pytest.raises(mailbox.MailboxError, match="different content"):
        client.put_new(f"{mailbox.REQUESTS}/{'a' * 32}.json", document)


def test_conflicting_branch_write_can_retry_without_overwriting_a_file():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._api = mock.Mock(side_effect=[mailbox.MailboxError("HTTP 409"), {}])
    client.get = mock.Mock(return_value=None)
    client.put_new(f"{mailbox.REQUESTS}/{'a' * 32}.json", {"id": "a" * 32})
    assert client._api.call_count == 2
    assert "sha" not in client._api.call_args.args[2]


def test_delete_refuses_changed_sha_and_handles_ambiguous_success():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._api = mock.Mock(side_effect=mailbox.MailboxError("HTTP 409"))
    client.get_sha = mock.Mock(return_value="new-sha")
    with pytest.raises(mailbox.MailboxError, match="changed during cleanup"):
        client.delete(f"{mailbox.REQUESTS}/{'a' * 32}.json", "old-sha")
    client.get_sha.return_value = None
    client.delete(f"{mailbox.REQUESTS}/{'a' * 32}.json", "old-sha")


def test_cleanup_withdraws_request_before_deleting_answer():
    client = mock.Mock()
    client.get_sha.return_value = "sha"
    mailbox.cleanup(client, "a" * 32)
    assert [call.args[0] for call in client.delete.call_args_list] == [
        f"{mailbox.REQUESTS}/{'a' * 32}.json", f"{mailbox.RESULTS}/{'a' * 32}.json"]


def test_credentials_are_noninteractive_and_never_printed(capsys):
    with mock.patch.object(subprocess, "run", return_value=mock.Mock(
        returncode=0, stdout="username=person\npassword=TOPSECRET\n")) as run:
        assert mailbox.github_token(Path("."), "a/b") == "TOPSECRET"
    assert run.call_args.kwargs["env"]["GIT_TERMINAL_PROMPT"] == "0"
    assert run.call_args.kwargs["env"]["GCM_INTERACTIVE"] == "never"
    assert "TOPSECRET" not in capsys.readouterr().out


def test_file_download_cannot_bypass_decoded_size_limit():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._api = mock.Mock(return_value={"type": "file", "encoding": "base64", "size": 1,
                                        "sha": "x", "content": base64.b64encode(b"x" * 160_001).decode()})
    with pytest.raises(mailbox.MailboxError):
        client.get(f"{mailbox.REQUESTS}/{'a' * 32}.json")


def test_missing_branch_cannot_look_like_empty_queue():
    client = mailbox.GitHubMailbox("a/b", "missing", "SECRET")
    good_repo = io.BytesIO(json.dumps({"private": True, "permissions": {"push": True}}).encode())
    client._open = mock.Mock(side_effect=[good_repo, urllib.error.HTTPError("url", 404, "hidden", {}, None)])
    with pytest.raises(mailbox.MailboxError, match="branch is inaccessible"):
        client.check_access()


@pytest.mark.parametrize("metadata", [{"private": False, "permissions": {"push": True}},
                                       {"private": True, "permissions": {"push": False}}])
def test_public_repo_or_read_only_access_is_refused(metadata):
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._open = mock.Mock(return_value=io.BytesIO(json.dumps(metadata).encode()))
    with pytest.raises(mailbox.MailboxError, match="write access to a private repository"):
        client.check_access()


def test_malformed_json_can_be_explicitly_cleaned_up_by_sha():
    client = mailbox.GitHubMailbox("a/b", "prep", "SECRET")
    client._api = mock.Mock(return_value={"type": "file", "encoding": "base64", "sha": "sha",
                                        "size": 1, "content": base64.b64encode(b"{").decode()})
    with pytest.raises(mailbox.InvalidDocumentError):
        client.get(f"{mailbox.REQUESTS}/{'a' * 32}.json")
    client.delete = mock.Mock()
    mailbox.cleanup(client, "a" * 32)
    assert client.delete.call_count == 2
