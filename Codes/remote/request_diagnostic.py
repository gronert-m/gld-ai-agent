#!/usr/bin/env python3
"""Request a bounded Windows snapshot, read its answer, then remove both files.

Example: python Codes/remote/request_diagnostic.py --machine PC-NAME --run-id RUN
The separate GLD diagnostics task must be installed on that Windows laptop.
Current files are removed after reading; Git history remains visible.
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from diagnostic_mailbox import (
    GitHubMailbox, MailboxError, REQUESTS, RESULTS, cleanup, new_request,
    parse_time, utcnow, valid_id,
)
from watch_diagnostics import validate_response


def read_result(client, diagnostic_id, machine):
    found = client.get(f"{RESULTS}/{diagnostic_id}.json")
    if found is None:
        return None
    response, _ = found
    request = validate_response(response)
    if request["id"] != diagnostic_id or request["machine"].casefold() != machine.casefold():
        raise MailboxError("diagnostic response targets a different request or machine")
    current = client.get(f"{REQUESTS}/{diagnostic_id}.json")
    if current and (current[1] != response["request_sha"] or current[0] != request):
        raise MailboxError("request changed after the diagnostic sample; response retained")
    return response


def receive(client, diagnostic_id, machine, wait_seconds, *, clock=time.monotonic,
            sleep=time.sleep):
    deadline = clock() + wait_seconds
    while True:
        response = read_result(client, diagnostic_id, machine)
        if response is not None:
            request = response["request"]
            print(f"Diagnostic from {request['machine']}, sampled at {response['finished_at']}:")
            if parse_time(request["expires_at"]) <= utcnow():
                print("This response has expired; treat it as a past observation.")
            print(response["snapshot"]["console"], flush=True)
            try:
                cleanup(client, diagnostic_id)
            except MailboxError:
                print(f"Output retrieved, but cleanup failed. Retry --cleanup {diagnostic_id}. "
                      "Files remain until cleanup succeeds; Git history remains.", file=sys.stderr)
                return 1
            print("Temporary request and response removed. Their Git history remains.")
            return 0 if response["snapshot"]["exit_code"] == 0 else 1
        if clock() >= deadline:
            print(f"No response yet. Resume with --read {diagnostic_id} --machine {machine}. "
                  "The listener may be offline or not installed. The request expires after "
                  "15 minutes; a later healthy listener tick removes expired files.")
            return 2
        sleep(min(5, max(0, deadline - clock())))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--machine", required=True)
    parser.add_argument("--branch", help="Mailbox branch; defaults to this checkout's branch")
    parser.add_argument("--run-id")
    parser.add_argument("--sample-seconds", type=int, default=20, choices=range(31))
    parser.add_argument("--wait-seconds", type=int, default=120)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--read", metavar="DIAGNOSTIC_ID")
    group.add_argument("--cleanup", metavar="DIAGNOSTIC_ID")
    args = parser.parse_args(argv)
    if not 0 <= args.wait_seconds <= 300:
        parser.error("--wait-seconds must be from 0 to 300")
    diagnostic_id = args.read or args.cleanup
    if diagnostic_id and not valid_id(diagnostic_id):
        parser.error("invalid diagnostic id")
    try:
        # Validate before credentials, network access, or any remote write.
        request = new_request(args.machine, args.run_id, args.sample_seconds)
        client = GitHubMailbox.from_repo(args.repo.resolve(), branch=args.branch)
        print(f"Mailbox: {client.repository}, branch {client.branch}.", flush=True)
        client.check_access()
        if args.cleanup:
            cleanup(client, args.cleanup)
            print("Temporary files removed. Their Git history remains.")
            return 0
        if not args.read:
            diagnostic_id = request["id"]
            client.put_new(f"{REQUESTS}/{diagnostic_id}.json", request)
            print(f"Queued diagnostic {diagnostic_id} for {args.machine}. "
                  "Waiting for the independent diagnostic listener.", flush=True)
        return receive(client, diagnostic_id, args.machine, args.wait_seconds)
    except (MailboxError, OSError, ValueError) as exc:
        print(f"Diagnostic request failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
