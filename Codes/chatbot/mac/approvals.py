"""One-use, expiring approvals for exact server-owned tool proposals."""
import copy
import secrets
import threading
import time


class Approvals:
    def __init__(self):
        self.lock = threading.Lock()
        self.pending = {}

    def request(self, proposal, timeout=180, control=None):
        key = secrets.token_urlsafe(24)
        entry = {'proposal': copy.deepcopy(proposal), 'event': threading.Event(),
                 'decision': None, 'expires': time.monotonic() + timeout}
        with self.lock:
            self.pending[key] = entry
        try:
            while not entry['event'].wait(min(.2, max(0, entry['expires'] - time.monotonic()))):
                if control is not None:
                    control.check()
                if time.monotonic() >= entry['expires']:
                    break
            return entry['decision'] is True and time.monotonic() < entry['expires']
        finally:
            with self.lock:
                self.pending.pop(key, None)

    def list(self):
        with self.lock:
            return [{'id': key, **copy.deepcopy(item['proposal']),
                     'seconds_left': max(0, int(item['expires'] - time.monotonic()))}
                    for key, item in self.pending.items()
                    if item['decision'] is None and time.monotonic() < item['expires']]

    def decide(self, key, approved):
        with self.lock:
            item = self.pending.get(key)
            if not item or item['decision'] is not None or time.monotonic() >= item['expires']:
                raise ValueError('Approval expired or already used. Nothing was approved.')
            item['decision'] = approved
            item['event'].set()


class TaskApprovals:
    def __init__(self, approvals, control):
        self.approvals, self.control = approvals, control

    def request(self, proposal, timeout=180):
        self.control.emit('approval', {'label': 'Waiting for your approval', 'tool': proposal.get('tool')})
        start = time.monotonic()
        try:
            return self.approvals.request(proposal, timeout, self.control)
        finally:
            self.control.wait_seconds += time.monotonic() - start
