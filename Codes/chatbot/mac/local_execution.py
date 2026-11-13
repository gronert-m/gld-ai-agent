"""Opt-in, fail-closed macOS execution tools. Never import this into a worker.

Integration: construct ExecutionTools with the current user-selected scope entries,
excluded app directory, state directory, approval mode/service, and turn control;
add it to ToolBundle only when execution is explicitly enabled. Check ``available``
and show ``unavailable_reason`` when false. Never retry outside the sandbox. Pass
``limits=ExecutionLimits(...)`` from trusted server configuration, not tool args.
Workload limits default to None (no application-imposed cap). Optional per-call
``duration_seconds`` sets a positive finite wall-time budget within any configured
host maximum. CPU retains its separate optional host maximum. ``allow_publish=False``
removes AND rejects publication, without disabling scratch computation.
For restart-safe dispatch use execute(name, json_args, operation_id=stable_call_id)
with a durably saved RunControl. In-flight replay returns uncertain, never reruns.
Call ``close()`` after consuming artifacts (not before delivering their downloads).

Workers receive read-only, no-follow snapshots, not direct access to originals.
The optional ``inputs=[{'workspace': id, 'path': relative_path}]`` argument selects
individual files/subfolders; its default is [], so computation scans no user data.
``json.loads(os.environ['LOCAL_EXECUTION_INPUTS'])`` gives their scope IDs/paths.
The working directory is a fresh scratch folder. Artifact paths are relative to
the returned artifact_directory; metadata does NOT authorize publishing.
``publish_execution_artifact(artifact_id, workspace, destination)`` always requires
exact approval (even in auto mode), is unavailable in read_only mode, uses
WorkspaceTools' journal/no-replace publisher and never broadens worker grants.

Download integration: retain the ExecutionTools instance in an owner/task-scoped
server registry; use ``with open_artifact(id, task_id=owner_task_id)`` to get
``(metadata, verified_seekable_stream)``. Keep the context open until streaming
finishes. ``read_artifact`` remains a bytes-returning compatibility API for small
payloads. Authorize the HTTP caller's task access first. Never accept
filesystem paths or reconstruct FileResponse paths from model output. Serve the
verified stream as attachment/application-octet-stream with nosniff, using
a sanitized basename for Content-Disposition. Artifacts persist until close();
the server must call close() on expiry/deletion, not automatically at turn end.
Input snapshots/probes are discarded immediately after the worker exits. Returned
input paths are execution-time provenance, not persistent files. Jobs without
artifacts are deleted immediately and return artifact_directory=None. Only plain
artifact bytes and necessary directories are retained (not other scratch files,
links, worker-supplied extended attributes or resource forks). ExecutionLimits.retained_bytes
and retained_entries optionally bound aggregate retention per instance.
Exceeding either rejects the NEW job's artifacts with status retention_limit;
previous artifacts are never evicted. Active input/scratch limits are separate.
Do not reuse retained instances for publication after selected grants change.
Propagate/restore ``denied_absolute`` alongside native writer restrictions; it is
a shared set of absolute Paths and blocks retries with different artifact IDs.

Security boundary: Seatbelt deny-default policy, isolated interpreter, clean env,
closed inherited FDs, no network/Mach services, no process-fork or hard links.
Installed analysis packages are explicitly selected below; .pth/sitecustomize do
not run. Shells, package managers, subprocess-based libraries and GUI libraries
are intentionally unavailable. OS runtime files are the only non-input reads.
Seatbelt is Apple's private/deprecated interface: re-probe after OS changes. An
unavailable sandbox or monitor means NO tools, not a weaker fallback.

Limits: optional CPU/file hard rlimits plus external wall/output/RSS/scratch-budget
monitoring. macOS RLIMIT_AS/RSS are not relied on. RSS/disk sampling can overshoot
between polls; this is not a VM, disk quota, defense against kernel exploits or
isolation from a malicious *host* process with the same UID. Selected ordinary
data may itself be confidential; this cannot infer secrets in arbitrary documents.
Snapshots omit hidden entries, Library, app/state paths, links and special files.
Large snapshots fail explicitly at configurable resource budgets, never truncate.
Core dumps remain disabled; inherited OS limits still apply. Stdout/stderr are spooled to disk; model
results contain bounded excerpts and full-log artifact IDs when excerpts truncate.

Optional durable integration: pass artifact_store=ArtifactStore(...) and a
control.data['id'] task ID. The host authenticates the store's owner/conversation;
matching control.data owner_id/conversation_id, when present, are checked too.
artifact_scopes is an optional list of JSON strings encoding every current
{'id': ..., 'path': ...} grant, not IDs alone. Omitted records are derived with
json.dumps(scope, sort_keys=True). The store's live scope_check must validate
both ID and path against the current registry (including authorized auto grants).
Host-only extra_artifact_scopes accepts additional opaque scope tokens, separately
from folder ID/path records. The store scope_check must authorize each token.
Every output inherits all current extras and all input provenance; reuse requires
the exact extra tokens to remain selected. Tokens should be context fingerprints,
never credentials or raw attachment/connector content.
Durable metadata includes provenance.task_id and top-level task_id/job_id.
Downloads require the originating task ID; explicit inputs=[{'artifact_id': id}]
and publication may select earlier tasks' artifacts within this same store.
Artifact input records in LOCAL_EXECUTION_INPUTS have a file path, artifact_id,
basename, bytes and sha256; workspace input paths remain directories. Durable
result artifact_directory is None: use open_artifact, never reconstruct paths.
close() releases scratch retention only, not durable versions. Existing quotas,
approvals and sandbox restrictions still apply. Registration failure reports
artifact_store_error with any already committed artifacts; none are evicted.
"""

from contextlib import contextmanager, ExitStack
import copy
import ctypes
from dataclasses import asdict, dataclass, replace
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import secrets
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time


SANDBOX = '/usr/bin/sandbox-exec'
APP_DIRECTORY = Path(__file__).resolve().parent
OUTPUT_EXCERPT_BYTES = 64 * 1024
ANALYSIS_PACKAGES = (
    'numpy', 'pandas', 'scipy', 'matplotlib', 'seaborn', 'polars', 'pyarrow',
    'duckdb', '_duckdb', 'statsmodels', 'patsy', 'sklearn', 'joblib', 'threadpoolctl', 'mpl_toolkits',
    'PIL', 'pypdf', 'docx', 'pptx', 'openpyxl', 'xlsxwriter', 'lxml',
    'dateutil', 'pytz', 'tzdata', 'six', 'et_xmlfile', 'typing_extensions',
    'packaging', 'pyparsing', 'cycler', 'kiwisolver', 'contourpy', 'fontTools',
)
TERMINAL_PROGRAMS = {
    name: path for name, path in (
        ('cat', '/bin/cat'), ('echo', '/bin/echo'), ('ls', '/bin/ls'),
        ('wc', '/usr/bin/wc'), ('head', '/usr/bin/head'), ('tail', '/usr/bin/tail'),
        ('sort', '/usr/bin/sort'), ('uniq', '/usr/bin/uniq'), ('cut', '/usr/bin/cut'),
        ('tr', '/usr/bin/tr'), ('awk', '/usr/bin/awk'), ('sed', '/usr/bin/sed'),
    ) if Path(path).is_file()
}


@dataclass(frozen=True)
class ExecutionLimits:
    wall_seconds: float | None = None
    cpu_seconds: int | None = None
    memory_bytes: int | None = None
    output_bytes: int | None = None
    file_bytes: int | None = None
    scratch_bytes: int | None = None
    retained_bytes: int | None = None
    retained_entries: int | None = None
    input_bytes: int | None = None
    input_files: int | None = None
    scratch_entries: int | None = None
    artifact_count: int | None = None
    argument_bytes: int | None = None
    snapshot_seconds: float | None = None
    approval_seconds: float = 180
    poll_seconds: float = 0.05

    def __post_init__(self):
        for name, value in asdict(self).items():
            if value is None and name not in {'poll_seconds', 'approval_seconds'}:
                continue
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
                raise ValueError('Execution limits must be None or finite positive numbers: ' + name)
            if not name.endswith('seconds') and type(value) is not int:
                raise ValueError('Byte/count limits must be integers: ' + name)
        if (self.cpu_seconds is not None and type(self.cpu_seconds) is not int) or self.poll_seconds > 1:
            raise ValueError('CPU seconds must be an integer; polling must be at most one second.')


def _exceeds(value, limit):
    return limit is not None and value > limit


def _deadline(seconds):
    return None if seconds is None else time.monotonic() + seconds


class ExecutionCancelled(Exception):
    pass


def _spec(name, description, properties, required):
    return {'type': 'function', 'name': name, 'description': description,
            'strict': False, 'parameters': {'type': 'object', 'properties': properties,
                                          'required': required, 'additionalProperties': False}}


INPUTS = {'type': 'array', 'description': 'Optional individual files or subfolders to snapshot; default [] reads no source files.',
          'items': {'type': 'object', 'additionalProperties': False,
                    'properties': {'workspace': {'type': 'string'}, 'path': {'type': 'string'}},
                    'required': ['workspace', 'path']}}
DURATION = {'type': 'number', 'exclusiveMinimum': 0,
            'description': 'Optional explicit wall-time budget in seconds, up to any configured host limit. Omit for no additional deadline. Other configured host budgets still apply.'}
SCHEMAS = [
    _spec('run_python', 'Run Python in an OS sandbox with no network, credentials, subprocesses or source writes. '
          'Read selected data via json.loads(os.environ["LOCAL_EXECUTION_INPUTS"]) (scope id/path records). '
          'Write artifacts relative to the scratch working directory. Exact code requires approval in ask mode.',
          {'code': {'type': 'string', 'minLength': 1}, 'inputs': INPUTS, 'duration_seconds': DURATION}, ['code']),
    _spec('run_terminal', 'Run an argv array, never a shell string, in the same scratch-only OS sandbox. '
          'Supported commands: python, python3, ' + ', '.join(TERMINAL_PROGRAMS) + '. '
          'Input snapshots are at ../inputs/scope-N/<relative path>, N in first-mentioned workspace order. '
          'No installers, network, subprocesses or source writes. Exact args require approval in ask mode.',
          {'argv': {'type': 'array', 'minItems': 1, 'items': {'type': 'string'}}, 'inputs': INPUTS,
           'duration_seconds': DURATION}, ['argv']),
]
PUBLISH_SCHEMA = _spec('publish_execution_artifact',
    'Publish one registered execution artifact to a new file in a selected workspace. '
    'Always requests exact approval, including artifact hash and destination. Never overwrites.',
    {'artifact_id': {'type': 'string'}, 'workspace': {'type': 'string'}, 'destination': {'type': 'string'}},
    ['artifact_id', 'workspace', 'destination'])


@contextmanager
def _directory(path, blocked=()):
    """Open every component without following links, including the granted root."""
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('An absolute, non-traversing directory is required.')
    fd = os.open('/', os.O_RDONLY | os.O_DIRECTORY)
    try:
        for part in path.parts[1:]:
            child = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = child
            info = os.fstat(fd)
            if (info.st_dev, info.st_ino) in blocked:
                raise ValueError('Protected directory is unavailable.')
        yield fd
    finally:
        os.close(fd)


def _within(path, roots):
    return any(path.is_relative_to(root) for root in roots)


def _quote(value):
    # SBPL strings accept JSON's quoting for these printable, ASCII-only paths.
    value = str(value)
    if any(ord(c) < 32 or ord(c) > 126 for c in value):
        raise ValueError('Sandbox paths must use printable ASCII on this backend.')
    return json.dumps(value)


class _MemoryMonitor:
    """Read only this job's resident-byte count via Apple's PROC_PIDTASKINFO."""
    def __init__(self):
        self.lib = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
        self.lib.proc_pidinfo.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                                        ctypes.c_void_p, ctypes.c_int]
        self.lib.proc_pidinfo.restype = ctypes.c_int
        self.rss(os.getpid())

    def rss(self, pid):
        # proc_taskinfo: six uint64_t followed by twelve int32_t (96 bytes).
        buffer = ctypes.create_string_buffer(96)
        if self.lib.proc_pidinfo(pid, 4, 0, buffer, 96) != 96:
            raise OSError('Cannot verify the execution memory monitor.')
        return ctypes.c_uint64.from_buffer(buffer, 8).value


def _runtime():
    python = Path(sys.executable).resolve(strict=True)
    stdlib = Path(sysconfig.get_path('stdlib')).resolve(strict=True)
    paths = [str(stdlib), str(stdlib / 'lib-dynload')]
    files, directories = {python}, set()
    # Do not grant the interpreter prefix, user home, venv or entire site-packages.
    for child in stdlib.iterdir():
        if child.name.startswith('.') or child.name in {'site-packages', 'ensurepip', 'venv', '__pycache__'}:
            continue
        if child.is_symlink():
            continue
        (directories if child.is_dir() else files).add(child)
    for name in ('libpython' + sysconfig.get_python_version() + '.dylib',):
        candidate = Path(sys.base_prefix) / 'lib' / name
        if candidate.is_file():
            files.add(candidate.resolve())
    for site in sorted({sysconfig.get_path('purelib'), sysconfig.get_path('platlib')}):
        folder = Path(site).resolve()
        if not folder.is_dir():
            continue
        paths.append(str(folder))
        for child in folder.iterdir():
            package = child.name.split('.')[0]
            if package not in ANALYSIS_PACKAGES or child.is_symlink():
                continue
            if child.is_dir() and child.name == package:
                directories.add(child)
            elif child.is_file() and (child.suffix == '.py' or child.suffix == '.so'):
                files.add(child)
    files.update(Path(p) for p in TERMINAL_PROGRAMS.values())
    return {'python': str(python), 'paths': paths,
            'files': sorted(map(str, files)), 'directories': sorted(map(str, directories))}


# This bootstrap is passed with -I -S, inside Seatbelt, before any user code. It
# imports only stdlib, applies irreversible hard limits, then verifies the actual
# policy using synthetic canaries. No untrusted code runs if a check fails.
_BOOTSTRAP = r'''
import errno, json, os, resource, socket, sys
config = json.load(sys.stdin)
limits = config['limits']
for key, value in ((resource.RLIMIT_CPU, limits['cpu_seconds']),
                   (resource.RLIMIT_FSIZE, limits['file_bytes']),
                   (resource.RLIMIT_CORE, 0)):
    if value is None:
        continue
    try:
        resource.setrlimit(key, (value, value))
    except (ValueError, OSError):
        raise RuntimeError('Cannot enforce resource limit ' + str(key)) from None
sys.path[:] = config['runtime_paths']
os.umask(0o077)

def denied(function):
    try:
        function()
    except OSError as error:
        if error.errno in (errno.EPERM, errno.EACCES):
            return
        raise RuntimeError('Confinement probe was inconclusive: errno ' + str(error.errno)) from None
    raise RuntimeError('OS confinement probe failed')

def read(path):
    with open(path, 'rb') as source:
        source.read(1)

def write(path):
    with open(path, 'ab') as destination:
        destination.write(b'!')

try:
    import ctypes
    libc = ctypes.CDLL(None, use_errno=True)
    # Native libraries may inspect this clean child process. Verify that the
    # parent process remains inaccessible before running any user code.
    for operation in (38, 49):
        buffer = ctypes.create_string_buffer(4096)
        length = ctypes.c_size_t(len(buffer))
        mib = (ctypes.c_int * 3)(1, operation, os.getppid())
        if libc.sysctl(mib, 3, buffer, ctypes.byref(length), None, 0) != -1:
            raise RuntimeError('Process inspection is not confined')
        if ctypes.get_errno() not in (errno.EPERM, errno.EACCES):
            raise RuntimeError('Process inspection probe was inconclusive')
    for path in config['denied_reads']:
        denied(lambda path=path: read(path))
    for path in config['denied_writes']:
        denied(lambda path=path: write(path))
    denied(lambda: os.link(config['canary'], 'hardlink-escape'))
    for family, kind, address in (
        (socket.AF_INET, socket.SOCK_STREAM, ('127.0.0.1', 9)),
        (socket.AF_INET6, socket.SOCK_STREAM, ('::1', 9)),
        (socket.AF_UNIX, socket.SOCK_STREAM, config['unix_socket']),
    ):
        def connect():
            with socket.socket(family, kind) as connection:
                connection.settimeout(0.5)
                connection.connect(address)
        denied(connect)
    def udp():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as connection:
            connection.sendto(b'probe', ('127.0.0.1', 9))
    denied(udp)
    def fork():
        child = os.fork()
        if child == 0:
            os._exit(0)
        os.waitpid(child, 0)
    denied(fork)
    if open(config['canary'], encoding='utf-8').read() != 'synthetic-input':
        raise RuntimeError('Read-only input unavailable')
    with open('scratch-probe', 'w', encoding='utf-8') as output:
        output.write('synthetic-output')
    os.unlink('scratch-probe')
    os.unlink('escape')
    if set(os.environ) != set(config['environment_keys']):
        raise RuntimeError('Unexpected inherited environment')
except Exception:
    os.write(config['ready_fd'], b'failed')
    os.close(config['ready_fd'])
    raise
os.write(config['ready_fd'], config['token'].encode('ascii'))
os.close(config['ready_fd'])
if config['kind'] == 'probe':
    print('verified')
elif config['kind'] == 'python':
    sys.argv = ['<local-execution>']
    exec(compile(config['code'], '<local-execution>', 'exec'),
         {'__name__': '__main__', '__builtins__': __builtins__})
else:
    os.execve(config['argv'][0], config['argv'], dict(os.environ))
'''


class ExecutionTools:
    def __init__(self, scopes, excluded, state, mode='ask', approvals=None, control=None, *, limits=None,
                 artifact_store=None, artifact_scopes=None, allow_publish=True,
                 extra_artifact_scopes=()):
        if mode not in {'ask', 'auto', 'read_only'}:
            raise ValueError('Invalid execution mode.')
        self.mode, self.approvals, self.control = mode, approvals, control
        self.allow_publish = bool(allow_publish)
        self.limits = limits or ExecutionLimits()
        if not isinstance(self.limits, ExecutionLimits):
            raise ValueError('Use ExecutionLimits for trusted resource configuration.')
        self.events, self.schemas = [], []
        self.approval_wait_seconds = 0
        self.available, self.files_enabled = False, False
        self.unavailable_reason = None
        self._jobs, self._denied, self._artifact_records = {}, set(), {}
        self._retained_bytes = self._retained_entries = 0
        self.denied_absolute = set()
        self._lock = threading.Lock()
        self._closed = False
        self.task_id = (getattr(control, 'data', {}) or {}).get('id')
        self.artifact_store = artifact_store
        self.artifact_scopes = None
        if (not isinstance(extra_artifact_scopes, (list, tuple))
                or any(not isinstance(s, str) or not s or '\0' in s for s in extra_artifact_scopes)
                or len(set(extra_artifact_scopes)) != len(extra_artifact_scopes)):
            raise ValueError('extra_artifact_scopes must contain unique nonempty scope tokens.')
        self.extra_artifact_scopes = tuple(sorted(extra_artifact_scopes))
        for token in self.extra_artifact_scopes:
            try:
                decoded = json.loads(token)
            except ValueError:
                continue
            if isinstance(decoded, dict) and set(decoded) == {'id', 'path'}:
                raise ValueError('Folder ID/path grants belong in artifact_scopes, not extra_artifact_scopes.')
        self._artifact_owner = None
        self.state = Path(state).absolute()
        protected = excluded if isinstance(excluded, (list, tuple, set)) else [excluded]
        self._protected = tuple(Path(p).resolve() for p in [*protected, state, APP_DIRECTORY, Path.home() / 'Library'])
        self.scopes = self._validate_scopes(scopes)
        if artifact_store is not None:
            from artifact_store import ArtifactStore

            if not isinstance(artifact_store, ArtifactStore) or not isinstance(self.task_id, str) or not self.task_id:
                raise ValueError('Durable execution requires an ArtifactStore and a nonempty task ID.')
            self._artifact_owner = (artifact_store.owner_id, artifact_store.conversation_id)
            context = getattr(control, 'data', {}) or {}
            for key, expected in zip(('owner_id', 'conversation_id'), self._artifact_owner):
                if key in context and context[key] != expected:
                    raise ValueError('Artifact store owner/conversation does not match the task.')
            records = artifact_scopes if artifact_scopes is not None else [
                json.dumps(scope, sort_keys=True) for scope in self.scopes]
            if not isinstance(records, list) or any(not isinstance(s, str) for s in records):
                raise ValueError('artifact_scopes must be a list of JSON scope records.')
            self.artifact_scopes = tuple(sorted(records))
            self._check_artifact_scopes(authorize=False)
            self._protected += (artifact_store.directory,)
        elif artifact_scopes is not None or self.extra_artifact_scopes:
            raise ValueError('Artifact scope configuration requires artifact_store.')
        try:
            if sys.platform != 'darwin' or not Path(SANDBOX).is_file():
                raise RuntimeError('macOS sandbox-exec is required.')
            if os.geteuid() == 0 or os.getuid() != os.geteuid() or os.getgid() != os.getegid():
                raise RuntimeError('Privileged/set-ID servers cannot enable local execution.')
            self._runtime = _runtime()
            self._monitor = _MemoryMonitor()
            with tempfile.TemporaryDirectory(prefix='foundry-probe-', dir='/private/tmp') as base:
                job = self._prepare(Path(base))
                result = self._launch(job, 'probe', {}, ExecutionLimits(wall_seconds=10))
                if not result['ok'] or not result['verified']:
                    raise RuntimeError('OS confinement could not be verified (' + result['status'] + ').')
            self.available = True
            self.files_enabled = bool(self.scopes)
            self.schemas = copy.deepcopy(SCHEMAS)
            if self.limits.wall_seconds is not None:
                for schema in self.schemas:
                    schema['parameters']['properties']['duration_seconds']['maximum'] = self.limits.wall_seconds
            if self.artifact_store is not None:
                for schema in self.schemas:
                    inputs = schema['parameters']['properties']['inputs']
                    inputs['items'] = {'oneOf': [inputs['items'], {
                        'type': 'object', 'additionalProperties': False,
                        'properties': {'artifact_id': {'type': 'string', 'minLength': 1}},
                        'required': ['artifact_id']}]}
                    inputs['description'] += ' Or select explicit previous artifact_id records from this conversation.'
            if self.allow_publish and self.mode != 'read_only' and self.scopes:
                self.schemas.append(copy.deepcopy(PUBLISH_SCHEMA))
        except Exception as error:
            self.unavailable_reason = 'Local execution unavailable: ' + str(error)[:300] + ' No unconfined fallback.'

    def _validate_scopes(self, scopes):
        if not isinstance(scopes, (list, tuple)):
            raise ValueError('Scopes must be user-selected folder records.')
        result, ids = [], set()
        for entry in scopes:
            if not isinstance(entry, dict) or not isinstance(entry.get('id'), str) or not entry['id'] or entry['id'] in ids:
                raise ValueError('Each scope needs a unique string id and an absolute path.')
            path = Path(entry['path'])
            if (not path.is_absolute() or '..' in path.parts or any(p.startswith('.') for p in path.parts)
                    or any(p.casefold() == 'library' for p in path.parts) or _within(path, self._protected)
                    or str(path) in {'/', '/Users', '/Volumes', '/private', '/private/tmp', '/tmp', '/var'}
                    or _within(path, map(Path, ('/System', '/Library', '/usr', '/bin', '/sbin', '/dev', '/etc')))):
                raise ValueError('Choose a data folder outside hidden, system, app and state directories.')
            with _directory(path, self._protected_ids()):
                pass
            _quote(path)
            ids.add(entry['id'])
            result.append({'id': entry['id'], 'path': str(path)})
        return result

    def _check_artifact_scopes(self, *, authorize=True):
        store = self.artifact_store
        if store is None or (store.owner_id, store.conversation_id) != self._artifact_owner:
            raise ValueError('Artifact store owner/conversation changed.')
        expected = {(s['id'], s['path']) for s in self.scopes}
        decoded = []
        for value in self.artifact_scopes:
            scope = json.loads(value)
            if (not isinstance(scope, dict) or set(scope) != {'id', 'path'}
                    or not all(isinstance(v, str) for v in scope.values())):
                raise ValueError('Artifact provenance requires full ID/path scope records.')
            decoded.append((scope['id'], scope['path']))
        if len(set(decoded)) != len(decoded) or set(decoded) != expected:
            raise ValueError('Artifact provenance must cover every current scope exactly once.')
        if authorize:
            for value in (*self.artifact_scopes, *self.extra_artifact_scopes):
                if store.scope_check is None or not store.scope_check(value):
                    raise ValueError('An artifact source scope is no longer authorized.')

    def _durable_metadata(self, artifact_id, *, originating_task=False):
        self._check_artifact_scopes()
        record = self.artifact_store.artifact_metadata(artifact_id)
        if (record['owner_id'], record['conversation_id']) != self._artifact_owner:
            raise ValueError('Artifact belongs to another owner/conversation.')
        current = {(s['id'], s['path']) for s in self.scopes}
        for value in record['source_scopes']:
            if value in self.extra_artifact_scopes:
                continue
            scope = json.loads(value)
            if (not isinstance(scope, dict) or set(scope) != {'id', 'path'}
                    or not all(isinstance(v, str) for v in scope.values())
                    or (scope['id'], scope['path']) not in current):
                raise ValueError('Artifact source ID/path is not currently selected.')
        task = record['provenance'].get('task_id')
        if not isinstance(task, str) or not task or (originating_task and task != self.task_id):
            raise ValueError('Artifact is unavailable for this task.')
        return {**record, 'task_id': task, 'job_id': record['provenance'].get('runner', {}).get('job_id')}

    @contextmanager
    def _stage_artifact_inputs(self, job, requests, snapshot, deadline):
        from gld_bridge import household_guard, row_values_guard

        ids = [r['artifact_id'] for r in requests if 'artifact_id' in r]
        if not ids:
            yield []
            return
        records = [self._durable_metadata(i) for i in ids]
        total = sum(r['bytes'] for r in records)
        entries = len(ids) * 2 + 1
        if (_exceeds(snapshot['bytes'] + total, self.limits.input_bytes)
                or _exceeds(snapshot['entries'] + entries, self.limits.input_files)):
            raise ValueError('Artifact inputs exceed the aggregate input snapshot budget.')
        if any(_exceeds(r['bytes'], self.limits.file_bytes) for r in records):
            raise ValueError('Artifact input exceeds the configured file byte budget.')
        def check_snapshot():
            self._check_control()
            if _exceeds(time.monotonic(), deadline):
                raise ValueError('Artifact input snapshot exceeded its time budget.')
        with self.artifact_store.stage_inputs(ids, job['inputs'], check=check_snapshot) as staged:
            inputs = []
            for record in staged:
                self._check_control()
                if _exceeds(time.monotonic(), deadline):
                    raise ValueError('Artifact input snapshot exceeded its time budget.')
                path = Path(record['staged_path'])
                with _directory(path.parent) as parent:
                    fd = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                    with os.fdopen(fd, 'rb') as source:
                        info = os.fstat(source.fileno())
                        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size != record['bytes']:
                            raise ValueError('Artifact staging changed.')
                        first = source.read(max(household_guard.FIRST_BYTES, row_values_guard.FIRST_BYTES))
                        if household_guard.named(record['basename']) or household_guard.starts_with_header(
                                first[:household_guard.FIRST_BYTES]):
                            raise household_guard.Refused()
                        if row_values_guard.starts_with_record(first):
                            raise row_values_guard.Refused()
                self._durable_metadata(record['artifact_id'])
                inputs.append({k: record[k] for k in ('artifact_id', 'basename', 'bytes', 'sha256', 'source_scopes')})
                inputs[-1]['path'] = str(path)
            snapshot['bytes'] += total
            snapshot['entries'] += entries
            yield inputs

    def _protected_ids(self):
        result = set()
        for path in self._protected:
            try:
                info = path.stat()
                result.add((info.st_dev, info.st_ino))
            except FileNotFoundError:
                pass
        return result

    def _check_control(self):
        if self.control is None:
            return
        if getattr(self.control, 'cancelled', False):
            raise ExecutionCancelled('Execution cancelled.')
        try:
            check = getattr(self.control, 'check', None)
            if check is not None:
                check()
        except Exception:
            raise ExecutionCancelled('Execution cancelled.') from None

    def _emit(self, kind, payload):
        emit = getattr(self.control, 'emit', None)
        if emit is not None:
            emit(kind, {'task_id': self.task_id, **payload})

    @staticmethod
    def _kill_process(process):
        if process.poll() is not None:
            return
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except PermissionError:
            # Darwin can return EPERM for an already-exited group.
            if process.poll() is None:
                process.kill()

    def _prepare(self, base):
        os.chmod(base, 0o700)
        for name in ('inputs', 'work', 'blocked'):
            (base / name).mkdir(mode=0o700)
        canary = base / 'inputs' / 'canary.txt'
        canary.write_text('synthetic-input', encoding='utf-8')
        secret = base / 'blocked' / 'secret.txt'
        secret.write_text('synthetic-secret', encoding='utf-8')
        hidden = base / 'inputs' / '.env'
        hidden.write_text('synthetic-secret', encoding='utf-8')
        (base / 'work' / 'escape').symlink_to(secret)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as endpoint:
            endpoint.bind(str(base / 'blocked' / 'socket'))
        return {'base': base, 'work': base / 'work', 'inputs': base / 'inputs',
                'canary': canary, 'secret': secret, 'hidden': hidden}

    def _profile(self, job):
        literals = self._runtime['files'] + self._runtime['paths'] + [str(job['canary'])]
        subpaths = self._runtime['directories'] + [str(job['inputs']), str(job['work']),
                   '/usr/lib', '/System/Library/Frameworks/Accelerate.framework',
                   '/System/Library/Frameworks/CoreFoundation.framework',
                   '/usr/share/zoneinfo', '/private/var/db/timezone/zoneinfo']
        selectors_ = [f'(literal {_quote(p)})' for p in literals]
        selectors_ += [f'(subpath {_quote(p)})' for p in subpaths]
        ancestors = set()
        for path in literals + subpaths:
            ancestors.update(str(p) for p in Path(path).parents)
        # No blanket file-read-metadata, sysctl, Mach, device, or process allowance.
        return '\n'.join([
            '(version 1)', '(deny default)', '(import "dyld-support.sb")',
            '(deny network* process-fork file-link process-info* mach-lookup mach-register mach-task-name)',
            '(deny sysctl-read (sysctl-name "kern.procargs" "kern.procargs2"))',
            '(allow signal (target self))',
            '(allow process-info-setcontrol (target self))',
            # CoreFoundation/libdispatch needs its own unique PID during native
            # analysis imports. Other processes remain denied and are probed above.
            '(allow process-info-pidinfo (target self))',
            '(allow process-exec ' + ' '.join(f'(literal {_quote(p)})' for p in self._runtime['files']
                                             if p == self._runtime['python'] or p in TERMINAL_PROGRAMS.values()) + ')',
            '(allow file-read* file-map-executable ' + ' '.join(selectors_) + ')',
            '(allow file-read-metadata ' + ' '.join(f'(literal {_quote(p)})' for p in sorted(ancestors)) + ')',
            '(allow file-read* (literal "/dev/null") (literal "/dev/urandom") (literal "/dev/random"))',
            '(allow file-write* (subpath ' + _quote(job['work']) + '))',
            '(deny file-write-unlink (literal ' + _quote(job['work']) + '))',
            '(deny file-read* file-write* (regex #"/(\\.env[^/]*|\\.ssh|\\.aws|\\.azure|\\.local)(/|$)"))',
            '(allow sysctl-read (sysctl-name "hw.ncpu" "hw.logicalcpu" "hw.physicalcpu" "hw.memsize" '
            '"hw.pagesize" "hw.cachelinesize" "hw.machine" "hw.model" "hw.optional.arm64" '
            '"hw.optional.neon" "hw.optional.arm.FEAT_DotProd" "hw.optional.arm.FEAT_I8MM" '
            '"kern.osrelease" "kern.ostype" "kern.osversion" "kern.version" "kern.hostname"))',
        ])

    def _snapshot(self, job, requests):
        from gld_bridge import household_guard, row_values_guard

        total, count, skipped = 0, 0, 0
        deadline = _deadline(self.limits.snapshot_seconds)
        inputs = []
        protected_ids = self._protected_ids()

        def check_budget():
            self._check_control()
            if _exceeds(time.monotonic(), deadline):
                raise ValueError('Input snapshot exceeded its time budget.')

        def copy_entry(fd, name, original, destination, explicit=False):
            nonlocal total, count, skipped
            check_budget()
            count += 1
            if _exceeds(count, self.limits.input_files):
                raise ValueError('Input snapshot exceeded its entry budget.')
            if name.startswith('.') or name.casefold() == 'library' or _within(original, self._protected):
                if explicit:
                    raise ValueError('Protected input is unavailable.')
                skipped += 1
                return
            if household_guard.named(name):
                if explicit:
                    raise household_guard.Refused()
                skipped += 1
                return
            # A file below approved-values holds one value for each row of a
            # survey, so the snapshot leaves it out. The folder itself passes.
            if row_values_guard.in_folder(original):
                if explicit:
                    raise row_values_guard.Refused()
                skipped += 1
                return
            info = os.stat(name, dir_fd=fd, follow_symlinks=False)
            if (info.st_dev, info.st_ino) in protected_ids:
                if explicit:
                    raise ValueError('Protected input is unavailable.')
                skipped += 1
                return
            if stat.S_ISDIR(info.st_mode):
                child = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                try:
                    if (os.fstat(child).st_dev, os.fstat(child).st_ino) != (info.st_dev, info.st_ino):
                        raise ValueError('Input folder changed during snapshot.')
                    destination.mkdir(mode=0o700, exist_ok=True)
                    visit(child, original, destination)
                finally:
                    os.close(child)
            elif stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                child = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                with os.fdopen(child, 'rb') as reader:
                    before = os.fstat(reader.fileno())
                    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_ino != info.st_ino:
                        raise ValueError('Input file changed during snapshot.')
                    # The existing guard's header matcher runs on the SAME no-follow
                    # descriptor we will copy; no pathname reopen/race bypass.
                    first = reader.read(max(household_guard.FIRST_BYTES, row_values_guard.FIRST_BYTES))
                    if household_guard.starts_with_header(first[:household_guard.FIRST_BYTES]):
                        if explicit:
                            raise household_guard.Refused()
                        skipped += 1
                        return
                    # A copy of a values file with another name has its first line.
                    if row_values_guard.starts_with_record(first):
                        if explicit:
                            raise row_values_guard.Refused()
                        skipped += 1
                        return
                    reader.seek(0)
                    if _exceeds(total + before.st_size, self.limits.input_bytes):
                        raise ValueError('Input snapshot exceeded its byte budget.')
                    with destination.open('xb') as output:
                        while chunk := reader.read(1024 * 1024):
                            check_budget()
                            total += len(chunk)
                            if _exceeds(total, self.limits.input_bytes):
                                raise ValueError('Input snapshot exceeded its byte budget.')
                            output.write(chunk)
                    after = os.fstat(reader.fileno())
                    if (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_nlink) != (
                            after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink):
                        raise ValueError('Input file changed during snapshot.')
            else:
                if explicit:
                    raise ValueError('Input must be a non-linked regular file or folder.')
                skipped += 1

        def visit(fd, original, target):
            with os.scandir(fd) as entries:
                for entry in entries:
                    copy_entry(fd, entry.name, original / entry.name, target / entry.name)

        scopes = {s['id']: s for s in self.scopes}
        selected = {}
        for request in requests:
            paths = selected.setdefault(request['workspace'], set())
            paths.add(Path(request['path']))
        for index, (workspace, paths) in enumerate(selected.items()):
            original = Path(scopes[workspace]['path'])
            target = job['inputs'] / ('scope-' + str(index))
            target.mkdir(mode=0o700)
            with _directory(original, protected_ids) as fd:
                before = os.fstat(fd)
                # Parent selections subsume their children; preserve root-relative paths.
                for relative in sorted(paths):
                    if any(relative != parent and relative.is_relative_to(parent) for parent in paths):
                        continue
                    if relative == Path('.'):
                        visit(fd, original, target)
                    else:
                        with _directory(original / relative.parent, protected_ids) as parent:
                            (target / relative.parent).mkdir(mode=0o700, parents=True, exist_ok=True)
                            copy_entry(parent, relative.name, original / relative, target / relative, explicit=True)
                with _directory(original, protected_ids) as current:
                    if (before.st_dev, before.st_ino) != (os.fstat(current).st_dev, os.fstat(current).st_ino):
                        raise ValueError('Selected folder changed during snapshot.')
            inputs.append({'id': workspace, 'path': str(target), 'selected_paths': sorted(map(str, paths))})
        return inputs, {'bytes': total, 'entries': count, 'skipped': skipped}

    @staticmethod
    def _environment(job, inputs):
        return {'PATH': '/usr/bin:/bin', 'HOME': str(job['work']), 'TMPDIR': str(job['work']) + '/',
                'TMP': str(job['work']), 'TEMP': str(job['work']), 'LANG': 'en_US.UTF-8',
                'LC_ALL': 'en_US.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1',
                'OPENBLAS_NUM_THREADS': '1', 'OMP_NUM_THREADS': '1', 'VECLIB_MAXIMUM_THREADS': '1',
                'MPLBACKEND': 'Agg', 'MPLCONFIGDIR': str(job['work'] / 'matplotlib-cache'),
                'LOCAL_EXECUTION_INPUTS': json.dumps(inputs)}

    def _launch(self, job, kind, arguments, limits, inputs=()):
        environment = self._environment(job, list(inputs))
        ready_read, ready_write = os.pipe()
        token = secrets.token_hex(24)
        config = {'kind': kind, **arguments, 'limits': asdict(limits),
                  'runtime_paths': self._runtime['paths'], 'canary': str(job['canary']),
                  'denied_reads': [str(job['secret']), str(job['hidden']), str(job['work'] / 'escape')],
                  'denied_writes': [str(job['secret']), str(job['canary'])],
                  'unix_socket': str(job['base'] / 'blocked' / 'socket'),
                  'ready_fd': ready_write, 'token': token, 'environment_keys': sorted(environment)}
        started, peak_rss, output_size = time.monotonic(), 0, 0
        last_progress = started
        last_usage, size, entries = started, 0, 0
        outputs = {'stdout': bytearray(), 'stderr': bytearray(), 'ready': bytearray()}
        log_files = ExitStack()
        logs = {}
        output_logs, excerpt_truncated = {}, False
        process, status = None, 'completed'
        cancellation = ExitStack()
        try:
            self._check_control()
            for name in ('stdout', 'stderr'):
                logs[name] = log_files.enter_context(tempfile.TemporaryFile(mode='w+b', dir=job['base']))
            process = subprocess.Popen(
                [SANDBOX, '-p', self._profile(job), self._runtime['python'], '-I', '-S', '-B', '-u', '-c', _BOOTSTRAP],
                cwd=job['work'], env=environment, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, close_fds=True, pass_fds=(ready_write,), start_new_session=True)
            os.close(ready_write)
            ready_write = None
            abort = getattr(self.control, 'abort_on_cancel', None)
            if abort is not None:
                try:
                    cancellation.enter_context(abort(lambda: self._kill_process(process)))
                except Exception:
                    self._check_control()
                    raise
            payload = memoryview(json.dumps(config).encode('utf-8'))
            with selectors.DefaultSelector() as selector:
                for stream, name in ((process.stdout, 'stdout'), (process.stderr, 'stderr'), (ready_read, 'ready')):
                    os.set_blocking(stream if isinstance(stream, int) else stream.fileno(), False)
                    selector.register(stream, selectors.EVENT_READ, name)
                os.set_blocking(process.stdin.fileno(), False)
                selector.register(process.stdin, selectors.EVENT_WRITE, 'stdin')
                while selector.get_map() or process.poll() is None:
                    self._check_control()
                    if _exceeds(time.monotonic() - started, limits.wall_seconds):
                        status = 'timeout'
                        break
                    if process.poll() is None:
                        try:
                            rss = self._monitor.rss(process.pid)
                        except OSError:
                            # Exec/exit can briefly make task info unavailable before
                            # waitpid observes completion. A live unmonitorable job
                            # is killed, never allowed to continue without a budget.
                            try:
                                process.wait(timeout=min(limits.poll_seconds, 0.05))
                            except subprocess.TimeoutExpired:
                                status = 'monitor_unavailable'
                                break
                        else:
                            peak_rss = max(peak_rss, rss)
                            if _exceeds(rss, limits.memory_bytes):
                                status = 'memory_limit'
                                break
                    if (limits.scratch_bytes is not None or limits.scratch_entries is not None
                            or time.monotonic() - last_usage >= 1):
                        size, entries = self._scratch_usage(job['work'], limits, check=self._check_control)
                        last_usage = time.monotonic()
                    if kind != 'probe' and time.monotonic() - last_progress >= 1:
                        last_progress = time.monotonic()
                        self._emit('execution_progress', {
                            'elapsed_seconds': round(last_progress - started, 1),
                            'wall_limit_seconds': limits.wall_seconds,
                            'scratch_bytes': size, 'peak_memory_bytes': peak_rss})
                    if _exceeds(size, limits.scratch_bytes) or _exceeds(entries, limits.scratch_entries):
                        status = 'scratch_limit'
                        break
                    for key, _ in selector.select(limits.poll_seconds):
                        stream, name = key.fileobj, key.data
                        fd = stream if isinstance(stream, int) else stream.fileno()
                        if name == 'stdin':
                            try:
                                sent = os.write(fd, payload[:65536])
                                payload = payload[sent:]
                            except BrokenPipeError:
                                payload = b''
                            if not payload:
                                selector.unregister(stream)
                                stream.close()
                            continue
                        chunk = os.read(fd, 65536)
                        if not chunk:
                            selector.unregister(stream)
                            continue
                        if name == 'ready':
                            outputs[name].extend(chunk[:64 - len(outputs[name])])
                        else:
                            room = len(chunk) if limits.output_bytes is None else max(0, limits.output_bytes - output_size)
                            kept = chunk[:room]
                            logs[name].write(kept)
                            excerpt_room = max(0, OUTPUT_EXCERPT_BYTES - len(outputs[name]))
                            outputs[name].extend(kept[:excerpt_room])
                            excerpt_truncated |= len(kept) > excerpt_room
                            output_size += len(chunk)
                            if _exceeds(output_size, limits.output_bytes):
                                status = 'output_limit'
                    if status != 'completed':
                        break
                self._check_control()
        except ExecutionCancelled:
            status = 'cancelled'
        finally:
            if process is not None:
                try:
                    self._kill_process(process)
                    process.wait()
                finally:
                    for stream in (process.stdin, process.stdout, process.stderr):
                        stream.close()
            try:
                cancellation.close()
                os.close(ready_read)
                if ready_write is not None:
                    os.close(ready_write)
                # Full transcripts live on disk; only excerpts enter model context.
                # The worker has exited before any host-created log enters scratch.
                for name, source in logs.items():
                    if source.tell() <= OUTPUT_EXCERPT_BYTES or status == 'cancelled':
                        continue
                    source.seek(0)
                    path = 'execution-' + name + '-' + secrets.token_hex(8) + '.log'
                    fd = os.open(job['work'] / path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                    with os.fdopen(fd, 'wb') as output:
                        while chunk := source.read(1024 * 1024):
                            self._check_control()
                            output.write(chunk)
                    output_logs[name] = path
            finally:
                log_files.close()
        verified = outputs['ready'].decode('ascii', errors='replace') == token
        returncode = process.returncode if process else None
        if status == 'completed' and not verified:
            status = 'confinement_unverified'
        elif status == 'completed' and returncode != 0:
            status = 'cpu_limit' if returncode == -signal.SIGXCPU else 'failed'
        return {'ok': status == 'completed' and returncode == 0, 'status': status, 'verified': verified,
                'returncode': returncode, 'stdout': outputs['stdout'].decode('utf-8', errors='replace'),
                'stderr': outputs['stderr'].decode('utf-8', errors='replace'),
                'output_truncated': excerpt_truncated or _exceeds(output_size, limits.output_bytes),
                'output_bytes': output_size, 'output_logs': output_logs, 'peak_memory_bytes': peak_rss,
                'elapsed_seconds': round(time.monotonic() - started, 3)}

    @staticmethod
    def _scratch_usage(folder, limits, *, check=lambda: None):
        size = count = 0

        def visit(fd):
            nonlocal size, count
            with os.scandir(fd) as entries:
                for entry in entries:
                    check()
                    count += 1
                    try:
                        info = entry.stat(follow_symlinks=False)
                        if stat.S_ISREG(info.st_mode):
                            size += info.st_size
                        elif stat.S_ISDIR(info.st_mode):
                            child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                            try:
                                visit(child)
                            finally:
                                os.close(child)
                    except OSError as error:
                        if error.errno not in {errno.ENOENT, errno.ENOTDIR, errno.ELOOP}:
                            raise
                    if _exceeds(size, limits.scratch_bytes) or _exceeds(count, limits.scratch_entries):
                        return
        with _directory(folder) as fd:
            visit(fd)
        return size, count

    def _arguments(self, name, arguments):
        if not isinstance(arguments, dict):
            raise ValueError('Tool arguments must be an object.')
        if _exceeds(len(json.dumps(arguments).encode()), self.limits.argument_bytes):
            raise ValueError('Execution arguments exceed the configured byte budget.')
        self._validate_inputs(arguments.get('inputs', []))
        duration = arguments.get('duration_seconds')
        if 'duration_seconds' in arguments and (isinstance(duration, bool) or not isinstance(duration, (int, float))
                or not math.isfinite(duration) or duration <= 0 or _exceeds(duration, self.limits.wall_seconds)):
            raise ValueError('Duration must be positive and within the host wall-time limit.')
        if name == 'run_python':
            if (set(arguments) - {'code', 'inputs', 'duration_seconds'} or not isinstance(arguments.get('code'), str)
                    or not arguments['code'].strip()):
                raise ValueError('Provide nonempty Python code only.')
            return 'python', {'code': arguments['code']}
        if name != 'run_terminal' or set(arguments) - {'argv', 'inputs', 'duration_seconds'} or 'argv' not in arguments:
            raise ValueError('Execution tool is not enabled or arguments are invalid.')
        argv = arguments['argv']
        if not isinstance(argv, list) or not argv or any(not isinstance(a, str) or '\x00' in a for a in argv):
            raise ValueError('Provide an argv array, not a shell command string.')
        command = argv[0]
        if command in {'python', 'python3', self._runtime['python']}:
            if '-m' in argv and any(a in {'pip', 'ensurepip', 'venv'} or a.startswith('pip.') for a in argv[1:]):
                raise ValueError('Package installation is unavailable.')
            # A second isolated interpreter would lose the explicit library paths.
            # Run its CLI in the already verified interpreter via stdlib runpy.
            code = ('import runpy, sys\nsys.argv = ' + repr(argv[1:]) + '\n'
                    'if not sys.argv: raise ValueError("Interactive Python is unavailable")\n'
                    'if sys.argv[0] == "-c":\n'
                    '    code = sys.argv[1]; sys.argv = sys.argv[1:]; exec(compile(code, "<terminal>", "exec"))\n'
                    'elif sys.argv[0] == "-m":\n'
                    '    module = sys.argv[1]; sys.argv = sys.argv[1:]; runpy.run_module(module, run_name="__main__", alter_sys=True)\n'
                    'elif not sys.argv[0].startswith("-"):\n'
                    '    runpy.run_path(sys.argv[0], run_name="__main__")\n'
                    'else: raise ValueError("Use python -c, -m, or a script path")\n')
            return 'python', {'code': code}
        executable = TERMINAL_PROGRAMS.get(command)
        if executable is None and command in TERMINAL_PROGRAMS.values():
            executable = command
        if executable is None:
            raise ValueError('Command is unavailable. Shells, installers and network tools are not enabled.')
        return 'terminal', {'argv': [executable, *argv[1:]]}

    def _validate_inputs(self, requests):
        if not isinstance(requests, list):
            raise ValueError('inputs must be an array of workspace/path records.')
        scopes = {s['id']: Path(s['path']) for s in self.scopes}
        artifact_ids = set()
        for request in requests:
            if isinstance(request, dict) and set(request) == {'artifact_id'}:
                artifact_id = request['artifact_id']
                if (self.artifact_store is None or not isinstance(artifact_id, str) or not artifact_id
                        or artifact_id in artifact_ids):
                    raise ValueError('Artifact inputs require a durable store and distinct explicit IDs.')
                artifact_ids.add(artifact_id)
                self._durable_metadata(artifact_id)
                continue
            if (not isinstance(request, dict) or set(request) != {'workspace', 'path'}
                    or not isinstance(request['workspace'], str) or request['workspace'] not in scopes
                    or not isinstance(request['path'], str) or not request['path']):
                raise ValueError('Each input needs a selected workspace and relative path.')
            value = request['path']
            relative = Path(value)
            if (relative.is_absolute() or '\\' in value or ':' in value or '\x00' in value
                    or (value != '.' and any(p in {'', '.', '..'} or p.startswith('.')
                                            or p.casefold() == 'library' for p in value.split('/')))
                    or _within(scopes[request['workspace']] / relative, self._protected)):
                raise ValueError('Input paths cannot traverse, link to, or include protected directories.')

    def _approve(self, name, arguments, *, always_ask=False, details=None):
        fingerprint = hashlib.sha256(json.dumps([name, arguments, details], sort_keys=True).encode()).hexdigest()
        if fingerprint in self._denied:
            return False
        if self.mode != 'ask' and not always_ask:
            return True
        if self.approvals is None:
            return False
        proposal = {'tool': name, 'arguments': copy.deepcopy(arguments), 'mode': self.mode,
                    'scopes': copy.deepcopy(self.scopes), 'limits': asdict(self.limits),
                    'network': False, 'source_writes': False, 'writes': 'new scratch job only'}
        if details:
            proposal.update(copy.deepcopy(details))
        completed, outcome = threading.Event(), []

        def request():
            try:
                outcome.append(self.approvals.request(proposal, timeout=self.limits.approval_seconds) is True)
            except Exception:
                outcome.append(False)
            finally:
                completed.set()

        start = time.monotonic()
        threading.Thread(target=request, daemon=True, name='execution-approval').start()
        try:
            while not completed.wait(self.limits.poll_seconds):
                self._check_control()
                if time.monotonic() - start >= self.limits.approval_seconds:
                    self._denied.add(fingerprint)
                    return False
            self._check_control()
            approved = bool(outcome and outcome[0])
            if not approved:
                self._denied.add(fingerprint)
            return approved
        finally:
            self.approval_wait_seconds += time.monotonic() - start

    def _artifacts(self, job):
        from gld_bridge import household_guard, row_values_guard

        artifacts, skipped, count = [], 0, 0
        # Called only after the process is reaped; fd-relative opens still refuse
        # symlinks/special files rather than trusting names supplied by the worker.
        def visit(fd, prefix):
            nonlocal skipped, count
            with os.scandir(fd) as entries:
                for entry in entries:
                    count += 1
                    self._check_control()
                    if _exceeds(count, self.limits.scratch_entries):
                        skipped += 1
                        return
                    info = entry.stat(follow_symlinks=False)
                    relative = prefix / entry.name
                    if stat.S_ISDIR(info.st_mode):
                        child = os.open(entry.name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
                        try:
                            visit(child, relative)
                        finally:
                            os.close(child)
                    elif (stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                          and not household_guard.named(entry.name)
                          and not _exceeds(info.st_size, self.limits.file_bytes)
                          and not _exceeds(len(artifacts) + 1, self.limits.artifact_count)):
                        child = os.open(entry.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
                        with os.fdopen(child, 'rb') as source:
                            checked = os.fstat(source.fileno())
                            if not stat.S_ISREG(checked.st_mode) or checked.st_nlink != 1 or checked.st_ino != info.st_ino:
                                raise ValueError('Artifact changed during inspection.')
                            first = source.read(max(household_guard.FIRST_BYTES, row_values_guard.FIRST_BYTES))
                            if (household_guard.starts_with_header(first[:household_guard.FIRST_BYTES])
                                    or row_values_guard.starts_with_record(first)):
                                skipped += 1
                                continue
                            source.seek(0)
                            digest = hashlib.sha256()
                            while chunk := source.read(1024 * 1024):
                                self._check_control()
                                digest.update(chunk)
                        artifacts.append({'path': str(relative), 'bytes': checked.st_size, 'sha256': digest.hexdigest()})
                    else:
                        skipped += 1
        with _directory(job['work']) as fd:
            visit(fd, Path())
        return sorted(artifacts, key=lambda item: item['path']), skipped

    def _artifact(self, artifact_id, task_id):
        if (self._closed or not isinstance(artifact_id, str) or artifact_id not in self._artifact_records
                or task_id != self.task_id):
            raise ValueError('Artifact is unavailable for this task.')
        return self._artifact_records[artifact_id]

    def _retain_artifacts(self, job, artifacts):
        """Keep only verified data forks in a fresh tree after the worker is reaped."""
        retained = job['base'] / 'retained'
        retained.mkdir(mode=0o700)
        for artifact in artifacts:
            relative = Path(artifact['path'])
            destination = retained / relative
            destination.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            with _directory(job['work'] / relative.parent) as parent:
                fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                with os.fdopen(fd, 'rb') as source:
                    before = os.fstat(source.fileno())
                    if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                            or before.st_size != artifact['bytes']):
                        raise ValueError('Artifact changed before retention.')
                    output_fd = os.open(destination, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    digest, remaining = hashlib.sha256(), before.st_size
                    with os.fdopen(output_fd, 'wb') as output:
                        while remaining:
                            self._check_control()
                            chunk = source.read(min(1024 * 1024, remaining))
                            if not chunk:
                                raise ValueError('Artifact changed before retention.')
                            remaining -= len(chunk)
                            digest.update(chunk)
                            output.write(chunk)
                    after = os.fstat(source.fileno())
                    if (source.read(1) or digest.hexdigest() != artifact['sha256']
                            or (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_nlink) != (
                                after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink)):
                        raise ValueError('Artifact changed before retention.')
        shutil.rmtree(job['work'])
        retained.rename(job['work'])

    def artifact_metadata(self, artifact_id, *, task_id=None):
        """Trusted HTTP integration only. Authorize caller ownership before calling."""
        with self._lock:
            if self.artifact_store is not None:
                if self._closed or task_id != self.task_id:
                    raise ValueError('Artifact is unavailable for this task.')
                return self._durable_metadata(artifact_id, originating_task=True)
            return dict(self._artifact(artifact_id, task_id)['metadata'])

    @contextmanager
    def _open_artifact(self, artifact_id, task_id, *, allow_previous=False, _retained=False):
        from gld_bridge import household_guard, row_values_guard

        if self.artifact_store is not None and not _retained:
            if self._closed or task_id != self.task_id:
                raise ValueError('Artifact is unavailable for this task.')
            metadata = self._durable_metadata(artifact_id, originating_task=not allow_previous)
            if _exceeds(metadata['bytes'], self.limits.file_bytes):
                raise ValueError('Artifact exceeds the configured file byte budget.')
            self._check_control()
            with self.artifact_store.open_artifact(artifact_id, check=self._check_control) as (current, source):
                if any(current[k] != metadata[k] for k in current):
                    raise ValueError('Artifact metadata changed.')
                self._durable_metadata(artifact_id, originating_task=not allow_previous)
                self._check_control()
                first = source.read(max(household_guard.FIRST_BYTES, row_values_guard.FIRST_BYTES))
                if household_guard.named(metadata['basename']) or household_guard.starts_with_header(
                        first[:household_guard.FIRST_BYTES]):
                    raise household_guard.Refused()
                if row_values_guard.starts_with_record(first):
                    raise row_values_guard.Refused()
                source.seek(0)
                yield metadata, source
            return
        record = self._artifact(artifact_id, task_id)
        metadata = record['metadata']
        relative = Path(metadata['path'])
        with tempfile.TemporaryFile(mode='w+b') as snapshot, _directory(record['directory'] / relative.parent) as parent:
            fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
            with os.fdopen(fd, 'rb') as source:
                before = os.fstat(source.fileno())
                if (not stat.S_ISREG(before.st_mode) or before.st_nlink != 1
                        or before.st_size != metadata['bytes'] or _exceeds(before.st_size, self.limits.file_bytes)):
                    raise ValueError('Artifact changed or is not a safe regular file.')
                first = source.read(max(household_guard.FIRST_BYTES, row_values_guard.FIRST_BYTES))
                if household_guard.named(relative.name) or household_guard.starts_with_header(
                        first[:household_guard.FIRST_BYTES]):
                    raise household_guard.Refused()
                if row_values_guard.starts_with_record(first):
                    raise row_values_guard.Refused()
                source.seek(0)
                digest, remaining = hashlib.sha256(), before.st_size
                while remaining:
                    self._check_control()
                    chunk = source.read(min(1024 * 1024, remaining))
                    if not chunk:
                        raise ValueError('Artifact changed since execution. Nothing released.')
                    snapshot.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
                after = os.fstat(source.fileno())
                if (source.read(1) or (before.st_size, before.st_mtime_ns, before.st_ctime_ns, before.st_nlink) != (
                        after.st_size, after.st_mtime_ns, after.st_ctime_ns, after.st_nlink)
                        or digest.hexdigest() != metadata['sha256']):
                    raise ValueError('Artifact changed since execution. Nothing released.')
            snapshot.seek(0)
            yield dict(metadata), snapshot

    def _read_artifact(self, artifact_id, task_id, **kwargs):
        with self._open_artifact(artifact_id, task_id, **kwargs) as (metadata, source):
            return metadata, source.read()

    @contextmanager
    def open_artifact(self, artifact_id, *, task_id=None):
        """Yield verified metadata/stream under the task ACL; never expose a path."""
        with ExitStack() as snapshot:
            with self._lock:
                opened = snapshot.enter_context(self._open_artifact(artifact_id, task_id))
            yield opened

    def read_artifact(self, artifact_id, *, task_id=None):
        """Compatibility bytes API; large downloads should use open_artifact."""
        with self._lock:
            return self._read_artifact(artifact_id, task_id)

    def _publish_artifact(self, arguments):
        from workspace_tools import WorkspaceTools

        if not self.allow_publish or self.mode == 'read_only':
            raise ValueError('Artifact publication is disabled in read_only mode.')
        if (not isinstance(arguments, dict) or set(arguments) != {'artifact_id', 'workspace', 'destination'}
                or any(not isinstance(v, str) or not v for v in arguments.values())):
            raise ValueError('Provide artifact_id, selected workspace, and relative destination.')
        scopes = {s['id']: Path(s['path']) for s in self.scopes}
        if arguments['workspace'] not in scopes:
            raise ValueError('Publication workspace is not selected.')
        self._validate_inputs([{'workspace': arguments['workspace'], 'path': arguments['destination']}])
        root = scopes[arguments['workspace']]
        with _directory(root, self._protected_ids()):
            pass
        workspace = WorkspaceTools(root, APP_DIRECTORY, self.state, mode='ask', approvals=self.approvals)
        workspace.protected.extend(self._protected)
        workspace.denied_absolute = self.denied_absolute
        destination = arguments['destination']

        def check_destination():
            target = workspace.scoped_path(destination)
            # Compare directory containment in both directions, matching native
            # writes. Fold case conservatively on macOS so APFS aliases cannot
            # turn a denied destination into a new approval request.
            compared = Path(str(target).casefold()) if sys.platform == 'darwin' else target
            for denied in self.denied_absolute:
                denied = Path(str(denied).casefold()) if sys.platform == 'darwin' else Path(denied)
                if compared.is_relative_to(denied) or denied.is_relative_to(compared):
                    raise ValueError('A write involving this destination was denied; it cannot be retried.')
            parent = target.parent
            # Check existing ancestors by inode as well as by spelling (APFS is
            # commonly case-insensitive). Missing destination parents are created
            # only by the safe publisher after approval.
            while True:
                try:
                    with _directory(parent, self._protected_ids()):
                        break
                except FileNotFoundError:
                    if parent == root:
                        raise
                    parent = parent.parent
            return target

        target = check_destination()
        expected, _ = workspace.snapshot(destination)
        if expected['exists']:
            raise ValueError('Destination already exists. Publication never overwrites.')
        with self._open_artifact(arguments['artifact_id'], self.task_id, allow_previous=True) as (metadata, _):
            pass
        action_id = secrets.token_hex(16)
        journal = {'id': action_id, 'tool': 'publish_execution_artifact', 'task_id': self.task_id,
                   'artifact': metadata, 'paths': [destination]}
        workspace.record({**journal, 'phase': 'proposed'})
        try:
            if not self._approve('publish_execution_artifact', arguments, always_ask=True,
                                 details={'artifact': metadata, 'workspace': str(root), 'files': {destination: expected},
                                          'source_writes': True, 'writes': 'one new approved destination; no overwrite'}):
                self.denied_absolute.add(target)
                workspace.record({**journal, 'phase': 'denied_or_expired'})
                return {'ok': False, 'status': 'denied', 'error': 'Publication denied or approval expired. Nothing published.'}
            self._check_control()
            # Revalidate both ends after the approval wait. WorkspaceTools.publish
            # uses no-follow directory FDs and atomic no-replace linking.
            with _directory(root, self._protected_ids()):
                pass
            check_destination()
            with self._open_artifact(arguments['artifact_id'], self.task_id, allow_previous=True) as (current, source):
                if current != metadata or workspace.snapshot(destination)[0] != expected:
                    raise ValueError('Publication inputs changed; request fresh approval.')
                workspace.record({**journal, 'phase': 'authorized'})
                if callable(getattr(workspace, 'publish_stream', None)):
                    workspace.publish_stream(destination, source, expected, check=self._check_control)
                else:
                    workspace.publish(destination, source.read(), expected)
            result = {'ok': True, 'status': 'published', 'artifact_id': arguments['artifact_id'],
                      'workspace': arguments['workspace'], 'path': destination,
                      'sha256': metadata['sha256'], 'bytes': metadata['bytes'], 'action_id': action_id,
                      'approval': 'exact'}
            workspace.record({**journal, 'phase': 'completed', 'result': result})
            self._emit('execution_artifact_published', result)
            return result
        except Exception as error:
            workspace.record({**journal, 'phase': 'failed', 'error': type(error).__name__})
            raise

    def _run(self, name, arguments):
        with self._lock:
            if self._closed or not self.available:
                return {'ok': False, 'status': 'unavailable', 'error': self.unavailable_reason or 'Execution tools are closed.'}
            self._check_control()
            # Freeze mutable caller args before approval and derive the payload once.
            arguments = copy.deepcopy(arguments)
            if name == 'publish_execution_artifact':
                return self._publish_artifact(arguments)
            kind, payload = self._arguments(name, arguments)
            if self.artifact_store is not None:
                self._check_artifact_scopes()
            if not self._approve(name, arguments):
                return {'ok': False, 'status': 'denied', 'error': 'Execution denied or approval expired. Nothing executed.'}
            self._check_control()
            if self.artifact_store is not None:
                self._check_artifact_scopes()
            base = Path(tempfile.mkdtemp(prefix='foundry-execution-', dir='/private/tmp'))
            try:
                job = self._prepare(base)
                self._emit('execution_start', {'label': 'Running confined local analysis', 'tool': name})
                requests = arguments.get('inputs', [])
                deadline = _deadline(self.limits.snapshot_seconds)
                inputs, snapshot = self._snapshot(job, [r for r in requests if 'workspace' in r])
                with self._stage_artifact_inputs(job, requests, snapshot, deadline) as artifact_inputs:
                    inputs.extend(artifact_inputs)
                    if self.artifact_store is not None:
                        self._check_artifact_scopes()
                        for record in artifact_inputs:
                            self._durable_metadata(record['artifact_id'])
                        if _exceeds(time.monotonic(), deadline):
                            raise ValueError('Input snapshot exceeded its time budget.')
                    self._check_control()
                    job_limits = replace(self.limits, wall_seconds=arguments.get(
                        'duration_seconds', self.limits.wall_seconds))
                    result = self._launch(job, kind, payload, job_limits, inputs)
                # No user input copies or probe state survive worker completion.
                for child in base.iterdir():
                    if child != job['work']:
                        if child.is_dir() and not child.is_symlink():
                            shutil.rmtree(child)
                        else:
                            child.unlink()
                if result['status'] in {'confinement_unverified', 'monitor_unavailable'}:
                    self.available, self.files_enabled, self.schemas = False, False, []
                    self.unavailable_reason = 'Local execution unavailable: confinement or resource monitoring failed. No unconfined fallback.'
                    result['error'] = self.unavailable_reason
                job_id = secrets.token_hex(16)
                artifacts, skipped = ([], 0) if result['status'] == 'cancelled' else self._artifacts(job)
                new_bytes = sum(artifact['bytes'] for artifact in artifacts)
                directories = {parent for artifact in artifacts for parent in Path(artifact['path']).parents}
                new_entries = len(artifacts) + len(directories) + 1 if artifacts else 0
                discarded = 0
                if (_exceeds(self._retained_bytes + new_bytes, self.limits.retained_bytes)
                        or _exceeds(self._retained_entries + new_entries, self.limits.retained_entries)):
                    discarded, artifacts = len(artifacts), []
                    result = {**result, 'ok': False, 'execution_status': result['status'],
                              'status': 'retention_limit',
                              'error': 'Aggregate artifact retention budget exceeded. New artifacts discarded; previous artifacts kept.'}
                artifact_directory = None
                if artifacts:
                    self._retain_artifacts(job, artifacts)
                    artifact_directory = str(job['work'])
                    for artifact in artifacts:
                        artifact.update(artifact_id=secrets.token_hex(16), job_id=job_id, task_id=self.task_id)
                        self._artifact_records[artifact['artifact_id']] = {
                            'directory': job['work'], 'metadata': dict(artifact)}
                    self._jobs[job_id] = base
                    self._retained_bytes += new_bytes
                    self._retained_entries += new_entries
                else:
                    shutil.rmtree(base)
                if self.artifact_store is not None:
                    committed = []
                    try:
                        if artifacts and not result.get('verified'):
                            raise ValueError('Unverified execution cannot register durable artifacts.')
                        self._check_artifact_scopes()
                        sources = set(self.artifact_scopes) | set(self.extra_artifact_scopes)
                        for record in artifact_inputs:
                            sources.update(record['source_scopes'])
                        for artifact in artifacts:
                            self._check_control()
                            self._check_artifact_scopes()
                            with self._open_artifact(artifact['artifact_id'], self.task_id, _retained=True) as (metadata, source):
                                def chunks():
                                    while True:
                                        self._check_control()
                                        self._check_artifact_scopes()
                                        chunk = source.read(1024 * 1024)
                                        if not chunk:
                                            break
                                        yield chunk

                                stored = self.artifact_store.register_artifact_stream(
                                    metadata, chunks(), source_scopes=sorted(sources), provenance={
                                        'task_id': self.task_id, 'tool': name,
                                        'input_artifact_ids': [r['artifact_id'] for r in artifact_inputs],
                                        'workspace_inputs': [r for r in requests if 'workspace' in r],
                                        'execution_status': result['status']})
                            committed.append({**stored, 'task_id': self.task_id, 'job_id': job_id})
                    except ExecutionCancelled:
                        raise
                    except Exception as error:
                        result = {**result, 'ok': False, 'execution_status': result['status'],
                                  'status': 'artifact_store_error', 'error': str(error)[:300]}
                    artifacts = committed
                    artifact_directory = None
                self._emit('execution_end', {'label': 'Local analysis finished', 'status': result['status'],
                                             'job_id': job_id, 'artifacts': artifacts})
                if 'output_logs' in result:
                    by_path = {artifact['path']: artifact for artifact in artifacts}
                    result['output_logs'] = {stream: by_path.get(path, {'path': path, 'retained': False})
                                             for stream, path in result['output_logs'].items()}
                return {**result, 'job_id': job_id, 'artifact_directory': artifact_directory,
                        'artifacts': artifacts, 'artifacts_skipped': skipped, 'artifacts_discarded': discarded,
                        'inputs': inputs, 'inputs_discarded': True, 'snapshot': snapshot,
                        'retention': {'bytes': self._retained_bytes, 'byte_limit': self.limits.retained_bytes,
                                      'entries': self._retained_entries, 'entry_limit': self.limits.retained_entries}}
            except BaseException:
                # Registration is the retention commit; a later event failure must
                # not remove files already accounted for or invalidate older IDs.
                if base not in self._jobs.values() and base.exists():
                    try:
                        shutil.rmtree(base)
                    except OSError:
                        self._jobs[secrets.token_hex(16)] = base
                        self.available, self.files_enabled, self.schemas = False, False, []
                        self.unavailable_reason = 'Local execution unavailable: scratch cleanup failed. Further execution is disabled.'
                        raise
                raise

    def run_python(self, code, inputs=None, *, duration_seconds=None):
        arguments = {'code': code}
        if inputs is not None:
            arguments['inputs'] = inputs
        if duration_seconds is not None:
            arguments['duration_seconds'] = duration_seconds
        return json.loads(self.execute('run_python', json.dumps(arguments)))

    def run_terminal(self, argv, inputs=None, *, duration_seconds=None):
        arguments = {'argv': argv}
        if inputs is not None:
            arguments['inputs'] = inputs
        if duration_seconds is not None:
            arguments['duration_seconds'] = duration_seconds
        return json.loads(self.execute('run_terminal', json.dumps(arguments)))

    def publish_execution_artifact(self, artifact_id, workspace, destination):
        return json.loads(self.execute('publish_execution_artifact', json.dumps(
            {'artifact_id': artifact_id, 'workspace': workspace, 'destination': destination})))

    def execute(self, name, arguments, *, operation_id=None):
        """Host-only replay key; persist through RunControl.save before side effects.

        Reuse the same key after restart. A running record is uncertain, never
        retried automatically. Host must reconcile artifacts before a new key.
        The host must supply a durable control when using this optional API.
        """
        record = None
        try:
            if not isinstance(arguments, str) or _exceeds(len(arguments.encode()), self.limits.argument_bytes):
                raise ValueError('Invalid or oversized execution arguments.')
            self._check_control()
            if self.artifact_store is not None:
                self._check_artifact_scopes()
            if operation_id is not None:
                if not isinstance(operation_id, str) or not 1 <= len(operation_id) <= 160:
                    raise ValueError('Invalid host operation ID.')
                control = self.control
                while getattr(control, 'parent', None) is not None:
                    control = control.parent
                if not getattr(control, 'data', {}).get('id'):
                    raise ValueError('Replay protection requires durable task control.')
                if self.artifact_store is None:
                    raise ValueError('Replay protection requires durable artifact storage.')
                digest = hashlib.sha256(json.dumps([name, json.loads(arguments), self.scopes,
                                                  self.extra_artifact_scopes],
                                                  sort_keys=True).encode()).hexdigest()
                with control.condition:
                    records = control.data.setdefault('execution_operations', {})
                    previous = records.get(operation_id)
                    if previous is not None:
                        if previous['digest'] != digest:
                            raise ValueError('Operation ID belongs to a different request or scope.')
                        if 'result' in previous:
                            for artifact in previous['result'].get('artifacts', []):
                                if self.artifact_store is not None:
                                    self._durable_metadata(artifact['artifact_id'])
                            return json.dumps(previous['result'])
                        return json.dumps({'ok': False, 'status': 'uncertain',
                                           'error': 'Operation may have run; reconcile before retrying.'})
                    record = {'digest': digest, 'status': 'running'}
                    records[operation_id] = record
                    control.save()
            result = self._run(name, json.loads(arguments))
        except ExecutionCancelled:
            result = {'ok': False, 'status': 'cancelled', 'error': 'Execution cancelled.'}
        except Exception as error:
            result = {'ok': False, 'status': 'error', 'error': str(error)[:300]}
        if record is not None:
            with control.condition:
                record.update(status=result.get('status', 'error'), result=copy.deepcopy(result))
                control.save()
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)

    def close(self):
        with self._lock:
            for base in self._jobs.values():
                shutil.rmtree(base)
            self._jobs.clear()
            self._artifact_records.clear()
            self._retained_bytes = self._retained_entries = 0
            self._closed, self.available, self.files_enabled, self.schemas = True, False, False, []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()
