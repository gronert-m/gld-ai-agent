"""Private, local counts of returned provider usage, never prices or credit balances."""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import os
from pathlib import Path
import sqlite3
import stat
import threading
import uuid


NOTICE = ('Local returned token usage since tracking began; earlier history is not backfilled. '
          'These counts are not billed spend or an account credit balance. Months use UTC. '
          'Unknown calls have missing or unfinished usage; their known tokens are included, '
          'but missing tokens are not assumed to be zero. Cached input is part of input tokens.')
WARNING = 'Warning: local usage could not be fully recorded or read; totals may be incomplete.'
COUNTERS = ('calls', 'input_tokens', 'output_tokens', 'cached_input_tokens', 'unknown_calls')


def now():
    return datetime.now(timezone.utc).isoformat()


def field(value, key, default=None):
    return value.get(key, default) if isinstance(value, dict) else getattr(value, key, default)


def token_count(value):
    # Reject booleans, floats, negatives and values SQLite cannot safely aggregate.
    return value if type(value) is int and 0 <= value <= 10**15 else None


def _label(value):
    if not isinstance(value, str) or not value:
        return 'unknown'
    return ''.join(c for c in value[:200] if c.isprintable()) or 'unknown'


def _key(provider, response_id, attempt_id):
    has_id = isinstance(response_id, str) and bool(response_id.strip())
    identity = response_id if has_id else attempt_id
    # Hash the full ID so bounded storage cannot alias long provider IDs.
    digest = hashlib.sha256(identity.encode('utf-8')).hexdigest()
    return provider + (':response:' if has_id else ':attempt:') + digest


class UsageLedger:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.RLock()
        self._warning = False
        self._ready = False
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            directory = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                if os.fstat(directory).st_uid != os.geteuid():
                    raise OSError('Usage directory is not owned by this user.')
                os.fchmod(directory, 0o700)
            finally:
                os.close(directory)
            with self._connect(initialize=True) as db:
                db.execute('CREATE TABLE IF NOT EXISTS settings '
                           '(id INTEGER PRIMARY KEY CHECK(id=1), started_at TEXT NOT NULL, updated_at TEXT)')
                db.execute('INSERT OR IGNORE INTO settings VALUES (1, ?, NULL)', (now(),))
                db.execute('CREATE TABLE IF NOT EXISTS calls ('
                           'id TEXT PRIMARY KEY, at TEXT NOT NULL, provider TEXT NOT NULL, '
                           'model TEXT NOT NULL, purpose TEXT NOT NULL, '
                           'input_tokens INTEGER NOT NULL, output_tokens INTEGER NOT NULL, '
                           'cached_input_tokens INTEGER NOT NULL, unknown_calls INTEGER NOT NULL)')
                db.execute('CREATE INDEX IF NOT EXISTS calls_at ON calls(at)')
            self._ready = True
        except Exception:
            self.warn()

    @staticmethod
    @contextmanager
    def _private_file(path, create=False):
        fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK |
                     (os.O_CREAT if create else 0), 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_nlink != 1:
                raise OSError('Usage file must be private and regular.')
            os.fchmod(fd, 0o600)
            yield fd
        finally:
            os.close(fd)

    @contextmanager
    def _connect(self, initialize=False):
        with self.lock, self._private_file(Path(str(self.path) + '.lock'), create=True) as lock:
            # Serialize preflight and SQLite together, including across instances/processes.
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self._private_file(self.path, create=initialize):
                pass
            for suffix in ('-journal', '-wal', '-shm'):
                try:
                    with self._private_file(Path(str(self.path) + suffix)):
                        pass
                except FileNotFoundError:
                    pass
            db = sqlite3.connect(self.path, timeout=30, isolation_level=None)
            db.row_factory = sqlite3.Row
            try:
                db.execute('PRAGMA synchronous=FULL')
                db.execute('BEGIN IMMEDIATE')
                yield db
                db.commit()
            except BaseException:
                db.rollback()
                raise
            finally:
                db.close()

    def warn(self):
        # Do not store exception text: providers can include request data in errors.
        with self.lock:
            self._warning = True

    def record(self, *, model, usage=None, response_id=None, attempt_id=None,
               provider='openai', purpose='chat', final=True):
        """Record one attempt; repeated provider response IDs update, never add a call.

        Usage is Responses-shaped: input includes cached input. Partial streams set
        final=False even when an initial output_tokens=0 was explicitly returned.
        """
        try:
            if not self._ready:
                self.warn()
                return
            provider = provider if provider in {'claude', 'wb_gateway'} else 'openai'
            purpose = purpose if purpose in {'chat', 'context', 'helper', 'answer'} else 'chat'
            attempt_id = attempt_id if isinstance(attempt_id, str) and attempt_id else uuid.uuid4().hex
            key = _key(provider, response_id, attempt_id)
            incoming = token_count(field(usage, 'input_tokens'))
            outgoing = token_count(field(usage, 'output_tokens'))
            cached = token_count(field(field(usage, 'input_tokens_details'), 'cached_tokens', 0))
            unknown = not final or incoming is None or outgoing is None or cached is None
            if incoming is not None and cached is not None and cached > incoming:
                cached, unknown = None, True
            with self._connect() as db:
                at = now()
                db.execute('INSERT INTO calls VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) '
                           'ON CONFLICT(id) DO UPDATE SET '
                           'input_tokens=MAX(calls.input_tokens, excluded.input_tokens), '
                           'output_tokens=MAX(calls.output_tokens, excluded.output_tokens), '
                           'cached_input_tokens=MAX(calls.cached_input_tokens, excluded.cached_input_tokens), '
                           'unknown_calls=MIN(calls.unknown_calls, excluded.unknown_calls)',
                           (key, at, provider, _label(model), purpose,
                            incoming or 0, outgoing or 0, cached or 0, int(unknown)))
                db.execute('UPDATE settings SET updated_at=? WHERE id=1', (at,))
        except Exception:
            self.warn()

    def summary(self):
        result = {'started_at': None, 'updated_at': None,
                  'totals': dict.fromkeys(COUNTERS, 0),
                  'this_month': dict.fromkeys(COUNTERS, 0), 'models': [], 'notice': NOTICE}
        try:
            if not self._ready:
                raise RuntimeError('Usage ledger unavailable.')
            instant = datetime.fromisoformat(now()).astimezone(timezone.utc)
            start = instant.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
            end = start.replace(year=start.year + (start.month == 12), month=start.month % 12 + 1)
            columns = ('COUNT(*) AS calls, COALESCE(SUM(input_tokens), 0) AS input_tokens, '
                       'COALESCE(SUM(output_tokens), 0) AS output_tokens, '
                       'COALESCE(SUM(cached_input_tokens), 0) AS cached_input_tokens, '
                       'COALESCE(SUM(unknown_calls), 0) AS unknown_calls')
            with self._connect() as db:
                settings = dict(db.execute('SELECT started_at, updated_at FROM settings WHERE id=1').fetchone())
                totals = dict(db.execute('SELECT ' + columns + ' FROM calls').fetchone())
                month = dict(db.execute('SELECT ' + columns + ' FROM calls WHERE at>=? AND at<?',
                                        (start.isoformat(), end.isoformat())).fetchone())
                models = [dict(row) for row in db.execute('SELECT model, ' + columns +
                                                         ' FROM calls GROUP BY model ORDER BY model')]
            result.update(settings, totals=totals, this_month=month, models=models)
        except Exception:
            self.warn()
        with self.lock:
            if self._warning:
                result['notice'] += ' ' + WARNING
        return result


class UsageCapture:
    """Keep only usage metadata in memory and commit once per actual provider call."""
    def __init__(self, ledger, model, *, provider='openai', purpose='chat'):
        self.ledger, self.model = ledger, model
        self.provider, self.purpose = provider, purpose
        self.attempt_id = uuid.uuid4().hex
        self.response_id, self.usage, self.final = None, None, False

    def __enter__(self):
        return self

    def _warn(self):
        try:
            self.ledger.warn()
        except Exception:
            pass

    def observe(self, response, final=False):
        if self.ledger is None or response is None:
            return
        try:
            response_id = field(response, 'id')
            if isinstance(response_id, str) and response_id:
                self.response_id = response_id
            usage = field(response, 'usage')
            if usage is not None:
                self.usage = {
                    'input_tokens': token_count(field(usage, 'input_tokens')),
                    'output_tokens': token_count(field(usage, 'output_tokens')),
                    'input_tokens_details': {'cached_tokens': token_count(
                        field(field(usage, 'input_tokens_details'), 'cached_tokens', 0))}}
            self.final = self.final or final
        except Exception:
            self._warn()

    def __exit__(self, *_):
        if self.ledger is not None:
            try:
                self.ledger.record(model=self.model, usage=self.usage, response_id=self.response_id,
                                   attempt_id=self.attempt_id, provider=self.provider,
                                   purpose=self.purpose, final=self.final)
            except Exception:
                self._warn()
