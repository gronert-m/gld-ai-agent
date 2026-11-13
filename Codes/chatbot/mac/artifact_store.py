"""Owner-bound durable artifacts; no runner/app integration or network access.

Construct from authenticated server-owned owner_id/conversation_id, never model
arguments. HTTP handlers must authorize that pair before calling read_artifact;
serve returned bytes, not filesystem paths. register_runner_artifact consumes a
live ExecutionTools reader before it is closed. source_scopes must be the complete
trusted transitive input-scope IDs (not worker metadata). scope_check(scope_id)
must consult CURRENT grants; absent a checker, scoped artifacts fail closed.

IDs identify immutable revisions of a relative output path. Blobs are private
0600 files, directories 0700; immutability is enforced by the API and hashes,
not against a hostile process with the server's UID. SQLite FULL transactions
and a process lock serialize quota/revision allocation. A crash before manifest
commit leaves only an orphan, removed under the lock on the next operation.
Committed versions are never evicted. Quotas are unlimited by default (None).
Legacy default quotas migrate once; explicitly configured finite quotas persist.

stage_inputs requires explicit IDs and yields independent 0400 verified copies.
The future runner must grant these copies read-only in its sandbox, never grant
the store itself, and recheck grants immediately before launching execution.
Revocation cannot retract bytes already delivered to an authorized caller.
"""

from contextlib import contextmanager
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import stat
import tempfile
import time


DEFAULT_QUOTA_BYTES = None
_LEGACY_QUOTA_BYTES = 1024 ** 3
_CHUNK_BYTES = 1024 * 1024
_ID = re.compile(r'art_[0-9a-f]{32}_v[1-9][0-9]*\Z')


class ArtifactError(ValueError):
    pass


class ArtifactIntegrityError(ArtifactError):
    pass


class ArtifactQuotaError(ArtifactError):
    pass


class ArtifactScopeError(ArtifactError):
    pass


def _identity(value):
    if not isinstance(value, str) or not value or '\0' in value:
        raise ArtifactError('Owner and conversation IDs must be nonempty strings.')
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _relative(value):
    if (not isinstance(value, str) or not value or '\\' in value
            or any(ord(c) < 32 or ord(c) == 127 for c in value)
            or any(p in ('', '.', '..') for p in value.split('/'))
            or value.startswith('/') or re.match(r'^[A-Za-z]:', value)):
        raise ArtifactError('A non-traversing relative artifact path is required.')
    return value


@contextmanager
def _directory(path, *, create=False):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ArtifactError('An absolute non-traversing directory is required.')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            if create:
                try:
                    os.mkdir(part, mode=0o700, dir_fd=fd)
                    os.fsync(fd)
                except FileExistsError:
                    pass
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _regular(fd, *, mode=None):
    info = os.fstat(fd)
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or (mode is not None and stat.S_IMODE(info.st_mode) != mode)):
        raise ArtifactIntegrityError('Unsafe artifact-store file.')
    return info


def _stamp(info):
    return info.st_size, info.st_mtime_ns, info.st_ctime_ns, info.st_nlink


def _stream_chunks(source, *, max_bytes=None):
    """Read bounded chunks without owning/closing the caller's binary source."""
    reader = getattr(source, 'read', None)
    if callable(reader):
        def chunks():
            while True:
                chunk = reader(_CHUNK_BYTES)
                if not isinstance(chunk, bytes):
                    raise ArtifactError('A binary stream or iterable of bytes is required.')
                if not chunk:
                    break
                yield chunk
        iterator = chunks()
    else:
        try:
            iterator = iter(source)
        except TypeError as error:
            raise ArtifactError('A binary stream or iterable of bytes is required.') from error
    total = 0
    for chunk in iterator:
        if not isinstance(chunk, bytes):
            raise ArtifactError('A binary stream or iterable of bytes is required.')
        total += len(chunk)
        if max_bytes is not None and total > max_bytes:
            raise ArtifactIntegrityError('Stream exceeds its declared size or configured limit.')
        for offset in range(0, len(chunk), _CHUNK_BYTES):
            yield chunk[offset:offset + _CHUNK_BYTES]


def _copy_stream(source, output=None, *, max_bytes=None, check=None):
    digest, size = hashlib.sha256(), 0
    for chunk in _stream_chunks(source, max_bytes=max_bytes):
        if check:
            check()
        if output is not None:
            output.write(chunk)
        digest.update(chunk)
        size += len(chunk)
    if check:
        check()
    return size, digest.hexdigest()


class ArtifactStore:
    def __init__(self, state, owner_id, conversation_id, *, quota_bytes=None, scope_check=None,
                 _legacy_default_quota_bytes=_LEGACY_QUOTA_BYTES):
        if quota_bytes is not None and (type(quota_bytes) is not int or quota_bytes < 0):
            raise ArtifactError('quota_bytes must be None (unlimited) or a nonnegative integer.')
        self.owner_id, self.conversation_id = owner_id, conversation_id
        self.scope_check = scope_check
        state = Path(state)
        self.directory = state / 'artifacts' / _identity(owner_id) / _identity(conversation_id)
        # Walk without resolve(): resolving would silently accept ancestor symlinks.
        for folder in (state, state / 'artifacts', self.directory.parent, self.directory,
                       self.directory / 'blobs'):
            with _directory(folder, create=True) as fd:
                if folder != state:
                    info = os.fstat(fd)
                    if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                        raise ArtifactIntegrityError('Store directories must be private and owned by this user.')
                os.fsync(fd)
        with self._locked(initialize=True) as (db, root, blobs):
            db.execute('CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), '
                       'quota INTEGER NOT NULL, quota_origin TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS artifacts (artifact_id TEXT PRIMARY KEY, path TEXT NOT NULL, '
                       'revision INTEGER NOT NULL, bytes INTEGER NOT NULL, sha256 TEXT NOT NULL, '
                       'metadata TEXT NOT NULL, UNIQUE(path, revision))')
            columns = {row[1] for row in db.execute('PRAGMA table_info(settings)')}
            legacy = 'quota_origin' not in columns
            if legacy:
                db.execute("ALTER TABLE settings ADD COLUMN quota_origin TEXT NOT NULL DEFAULT 'explicit'")
            row = db.execute('SELECT quota FROM settings WHERE id=1').fetchone()
            if row is None:
                db.execute('INSERT INTO settings VALUES (1, ?, ?)',
                           (-1 if quota_bytes is None else quota_bytes,
                            'default' if quota_bytes is None else 'explicit'))
            elif legacy and row[0] == _legacy_default_quota_bytes and quota_bytes is None:
                # Old manifests cannot distinguish an explicit value equal to
                # the former default. Passing that value on reopen preserves it.
                db.execute("UPDATE settings SET quota=-1, quota_origin='default' WHERE id=1")
            elif quota_bytes is not None and quota_bytes != row[0]:
                raise ArtifactError('Existing conversation quota differs; it cannot be silently changed.')
            self._recover(db, blobs)

    @contextmanager
    def _locked(self, *, initialize=False):
        with _directory(self.directory) as root, _directory(self.directory / 'blobs') as blobs:
            for fd in (root, blobs):
                info = os.fstat(fd)
                if info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) != 0o700:
                    raise ArtifactIntegrityError('Store directory permissions changed.')
            lock = os.open('store.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK,
                           0o600, dir_fd=root)
            try:
                _regular(lock, mode=0o600)
                fcntl.flock(lock, fcntl.LOCK_EX)
                # SQLite opens its own files; preflight all possible sidecars in
                # our private directory before handing it the trusted DB path.
                for name in ('manifest.sqlite3', 'manifest.sqlite3-journal',
                             'manifest.sqlite3-wal', 'manifest.sqlite3-shm'):
                    flags = os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK
                    if name == 'manifest.sqlite3' and initialize:
                        flags |= os.O_CREAT
                    try:
                        fd = os.open(name, flags, 0o600, dir_fd=root)
                    except FileNotFoundError:
                        if name == 'manifest.sqlite3':
                            raise ArtifactIntegrityError('Manifest is missing.') from None
                        continue
                    try:
                        _regular(fd, mode=0o600)
                    finally:
                        os.close(fd)
                db = sqlite3.connect(str(self.directory / 'manifest.sqlite3'), timeout=30,
                                     isolation_level=None)
                try:
                    db.execute('PRAGMA journal_mode=DELETE')
                    db.execute('PRAGMA synchronous=FULL')
                    db.execute('BEGIN IMMEDIATE')
                    if not initialize:
                        self._recover(db, blobs)
                    yield db, root, blobs
                    db.commit()
                    os.fsync(root)
                except BaseException:
                    db.rollback()
                    raise
                finally:
                    db.close()
            finally:
                os.close(lock)

    def _recover(self, db, blobs):
        committed = {row[0] for row in db.execute('SELECT artifact_id FROM artifacts')}
        for name in os.listdir(blobs):
            if name not in committed:
                # Never follow an orphan link, and do not remove unknown files.
                if not _ID.fullmatch(name):
                    raise ArtifactIntegrityError('Unexpected entry in blob directory.')
                os.unlink(name, dir_fd=blobs)
        os.fsync(blobs)

    def _authorize(self, scopes):
        for scope in scopes:
            if self.scope_check is None or not self.scope_check(scope):
                raise ArtifactScopeError('An artifact source scope is no longer authorized.')

    def _write_blob(self, blobs, artifact_id, data):
        fd = os.open(artifact_id, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=blobs)
        try:
            with os.fdopen(fd, 'wb') as output:
                result = _copy_stream(data, output)
                output.flush()
                os.fsync(output.fileno())
        except BaseException:
            os.unlink(artifact_id, dir_fd=blobs)
            raise
        os.fsync(blobs)
        return result

    def register_artifact(self, metadata, data, *, source_scopes, provenance=None):
        """Register runner-verified bytes, rechecking declared size and SHA-256.

        metadata requires path, bytes, sha256; optional runner artifact_id,
        job_id, task_id are retained as provenance, not used as storage paths.
        Each call creates a revision; failures never replace earlier versions.
        """
        if not isinstance(data, bytes):
            raise ArtifactError('Provide artifact metadata and immutable bytes.')
        return self.register_artifact_stream(metadata, io.BytesIO(data),
                                             source_scopes=source_scopes, provenance=provenance)

    def register_artifact_stream(self, metadata, source, *, source_scopes, provenance=None):
        """Register a binary stream/byte iterable, verifying exact size and hash.

        Does not close source. Metadata has the same contract as register_artifact.
        Failed or interrupted copies never commit a revision or consume quota.
        """
        if not isinstance(metadata, dict):
            raise ArtifactError('Provide artifact metadata.')
        path = _relative(metadata.get('path'))
        size, digest = metadata.get('bytes'), metadata.get('sha256')
        if (type(size) is not int or size < 0 or not isinstance(digest, str)
                or not re.fullmatch(r'[0-9a-f]{64}', digest)):
            raise ArtifactIntegrityError('Artifact requires a nonnegative size and SHA-256.')
        if (not isinstance(source_scopes, (list, tuple, set, frozenset))
                or any(not isinstance(s, str) or not s or '\0' in s for s in source_scopes)):
            raise ArtifactError('Explicit source scope IDs are required.')
        scopes = sorted(set(source_scopes))
        if provenance is not None and not isinstance(provenance, dict):
            raise ArtifactError('Provenance must be a JSON object.')
        provenance = json.loads(json.dumps(provenance or {}, allow_nan=False))
        provenance['runner'] = {k: metadata[k] for k in ('artifact_id', 'job_id', 'task_id') if k in metadata}
        with self._locked() as (db, root, blobs):
            self._authorize(scopes)
            quota = db.execute('SELECT quota FROM settings WHERE id=1').fetchone()[0]
            used = db.execute('SELECT COALESCE(SUM(bytes),0) FROM artifacts').fetchone()[0]
            if quota >= 0 and used + size > quota:
                raise ArtifactQuotaError('Conversation artifact quota exceeded; previous versions were kept.')
            revision = db.execute('SELECT COALESCE(MAX(revision),0)+1 FROM artifacts WHERE path=?', (path,)).fetchone()[0]
            artifact_id = 'art_' + secrets.token_hex(16) + '_v' + str(revision)
            record = {'artifact_id': artifact_id, 'revision': revision, 'path': path,
                      'basename': path.rsplit('/', 1)[-1], 'bytes': size, 'sha256': digest,
                      'source_scopes': scopes, 'provenance': provenance, 'created_at': time.time(),
                      'owner_id': self.owner_id, 'conversation_id': self.conversation_id}
            encoded = json.dumps(record, ensure_ascii=False, allow_nan=False)
            written = False
            try:
                actual = self._write_blob(blobs, artifact_id, _stream_chunks(source, max_bytes=size))
                written = True
                if actual != (size, digest):
                    raise ArtifactIntegrityError('Runner artifact size or hash does not match.')
                self._authorize(scopes)
                db.execute('INSERT INTO artifacts VALUES (?, ?, ?, ?, ?, ?)',
                           (artifact_id, path, revision, size, digest, encoded))
            except BaseException:
                if written:
                    os.unlink(artifact_id, dir_fd=blobs)
                    os.fsync(blobs)
                raise
        return record

    def register_runner_artifact(self, runner, artifact_id, *, task_id, source_scopes, provenance=None):
        """Call before runner.close(); never trust artifact_directory from output."""
        if callable(getattr(type(runner), 'open_artifact', None)):
            with runner.open_artifact(artifact_id, task_id=task_id) as (metadata, source):
                return self.register_artifact_stream(metadata, source, source_scopes=source_scopes,
                                                     provenance=provenance)
        metadata, data = runner.read_artifact(artifact_id, task_id=task_id)
        return self.register_artifact(metadata, data, source_scopes=source_scopes, provenance=provenance)

    def _record(self, db, artifact_id):
        if not isinstance(artifact_id, str) or not _ID.fullmatch(artifact_id):
            raise ArtifactError('Invalid artifact ID.')
        row = db.execute('SELECT metadata, path, revision, bytes, sha256 FROM artifacts WHERE artifact_id=?',
                         (artifact_id,)).fetchone()
        if row is None:
            raise ArtifactError('Artifact is unavailable for this owner/conversation.')
        record = json.loads(row[0])
        try:
            path = _relative(record['path'])
            scopes = record['source_scopes']
            if (record['artifact_id'] != artifact_id or record['basename'] != path.rsplit('/', 1)[-1]
                    or (path, record['revision'], record['bytes'], record['sha256']) != row[1:]
                    or type(record['bytes']) is not int or record['bytes'] < 0
                    or type(record['revision']) is not int or record['revision'] < 1
                    or not artifact_id.endswith('_v' + str(record['revision']))
                    or not isinstance(record['sha256'], str)
                    or not re.fullmatch(r'[0-9a-f]{64}', record['sha256'])
                    or not isinstance(scopes, list)
                    or any(not isinstance(s, str) or not s or '\0' in s for s in scopes)):
                raise ArtifactIntegrityError('Invalid manifest metadata.')
        except (KeyError, TypeError, ArtifactError) as error:
            raise ArtifactIntegrityError('Invalid manifest metadata.') from error
        if record['owner_id'] != self.owner_id or record['conversation_id'] != self.conversation_id:
            raise ArtifactIntegrityError('Manifest owner mismatch.')
        self._authorize(record['source_scopes'])
        return record

    def read_artifact(self, artifact_id):
        """Return (metadata, verified bytes), suitable for an authorized download."""
        with self.open_artifact(artifact_id) as (record, source):
            return record, source.read()

    @contextmanager
    def open_artifact(self, artifact_id, *, check=None):
        """Yield (metadata, seekable binary snapshot), verified before release.

        Keep this context open for the entire download. The private disk-backed
        copy avoids buffering large blobs and protects against changes after
        validation. It is removed on exit, including early download termination.
        """
        with tempfile.TemporaryFile(mode='w+b') as snapshot:
            record = self._verify_artifact(artifact_id, snapshot, check=check)
            snapshot.seek(0)
            yield record, snapshot

    def verify_artifact(self, artifact_id):
        """Verify current scopes and all bytes without retaining the payload."""
        return self._verify_artifact(artifact_id)

    def _verify_artifact(self, artifact_id, output=None, *, check=None):
        with self._locked() as (db, root, blobs):
            record = self._record(db, artifact_id)
            fd = os.open(artifact_id, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=blobs)
            with os.fdopen(fd, 'rb') as source:
                before = _regular(source.fileno(), mode=0o600)
                quota = db.execute('SELECT quota FROM settings WHERE id=1').fetchone()[0]
                if before.st_size != record['bytes'] or (quota >= 0 and before.st_size > quota):
                    raise ArtifactIntegrityError('Stored artifact size changed.')
                size, digest = _copy_stream(source, output, max_bytes=before.st_size, check=check)
                after = _regular(source.fileno(), mode=0o600)
            if (_stamp(before) != _stamp(after) or size != record['bytes']
                    or digest != record['sha256']):
                raise ArtifactIntegrityError('Stored artifact bytes changed; nothing released.')
            self._authorize(record['source_scopes'])
            return record

    def artifact_metadata(self, artifact_id):
        with self._locked() as (db, root, blobs):
            return self._record(db, artifact_id)

    def list_artifacts(self):
        """Return authorized versions only; revoked scopes do not expose metadata."""
        with self._locked() as (db, root, blobs):
            result = []
            for (artifact_id,) in db.execute('SELECT artifact_id FROM artifacts ORDER BY path, revision'):
                try:
                    result.append(self._record(db, artifact_id))
                except ArtifactScopeError:
                    pass
            return result

    def usage(self):
        with self._locked() as (db, root, blobs):
            used, count = db.execute('SELECT COALESCE(SUM(bytes),0), COUNT(*) FROM artifacts').fetchone()
            quota = db.execute('SELECT quota FROM settings WHERE id=1').fetchone()[0]
            return {'bytes': used, 'count': count, 'quota_bytes': None if quota == -1 else quota}

    @contextmanager
    def stage_inputs(self, artifact_ids, staging_parent, *, check=None):
        """Yield explicit verified copies, then remove them even on execution error.

        staging_parent is an existing trusted absolute directory outside the
        store. Returned records include staged_path; collisions use ID subdirs.
        An empty selection stages nothing. No implicit latest-version selection.
        """
        if (not isinstance(artifact_ids, (list, tuple))
                or any(not isinstance(i, str) for i in artifact_ids)
                or len(set(artifact_ids)) != len(artifact_ids)):
            raise ArtifactError('Select an explicit list of distinct artifact IDs.')
        if Path(staging_parent).is_relative_to(self.directory):
            raise ArtifactError('Execution staging must be outside the artifact store.')
        with _directory(staging_parent) as parent:
            name = 'artifact-inputs-' + secrets.token_hex(16)
            os.mkdir(name, 0o700, dir_fd=parent)
            stage = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)
            created, result = [], []
            try:
                for artifact_id in artifact_ids:
                    if check:
                        check()
                    record = self.artifact_metadata(artifact_id)
                    os.mkdir(artifact_id, 0o700, dir_fd=stage)
                    child = os.open(artifact_id, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=stage)
                    created.append((artifact_id, child, record['basename']))
                    fd = os.open(record['basename'], os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                                 0o600, dir_fd=child)
                    with os.fdopen(fd, 'wb') as output:
                        self._verify_artifact(artifact_id, output, check=check)
                        output.flush()
                        os.fsync(output.fileno())
                        os.fchmod(output.fileno(), 0o400)
                    fd = os.open(record['basename'], os.O_RDONLY | os.O_NOFOLLOW, dir_fd=child)
                    with os.fdopen(fd, 'rb') as source:
                        _regular(source.fileno(), mode=0o400)
                        if _copy_stream(source, max_bytes=record['bytes'], check=check) != (record['bytes'], record['sha256']):
                            raise ArtifactIntegrityError('Staging copy verification failed.')
                    result.append({**record, 'staged_path': str(Path(staging_parent) / name / artifact_id / record['basename'])})
                for record in result:
                    self._authorize(record['source_scopes'])
                yield result
            finally:
                for artifact_id, child, basename in reversed(created):
                    try:
                        try:
                            os.unlink(basename, dir_fd=child)
                        except FileNotFoundError:
                            pass
                    finally:
                        os.close(child)
                    os.rmdir(artifact_id, dir_fd=stage)
                os.close(stage)
                os.rmdir(name, dir_fd=parent)
