"""Explicit, UNSANDBOXED execution under the user's real OS account.

HostExecution(root, state, approve=None, mode='ask', cancelled=None) exposes
Responses-style ``schemas`` and ``execute(name, JSON_args) -> JSON string``.
``approve(proposal)`` must return literal True for each exact action in ask mode;
auto skips that callback, read_only exposes only runtime_info and rejects all
execution. ``cancelled() -> bool`` is polled during execution. Callers must opt
in separately; constructing this adapter is not a sandbox fallback.

root is the default cwd, NOT a security boundary. Code, shell commands, package
builds and applications can access everything the OS account can, including
credential files, app state and network. Filtering inherited gateway secrets
prevents accidental injection, not deliberate credential access by host code.
Shell/Python writes have no automatic backups. Do not pass credentials in args.

state/host-execution holds the per-app analysis venv and persistent full logs.
The venv inherits system packages and the app interpreter's site-packages; pip
only targets that venv, never the app's installed dependencies. This is package
isolation, not a security boundary. General host shell/code remain unrestricted.

No execution is automatically retried. Pass a stable, host-owned operation_id
keyword to execute for restart-safe at-most-once dispatch; a repeated ID returns
uncertain without execution, even after a crash. Callers must also checkpoint
in-flight model calls and never replay interrupted operations. Logs are retained
for inspection, including timeout/cancellation; the caller owns their retention.
POSIX cancellation targets the process group; Windows uses taskkill /T /F.
Detached/reparented processes and launched GUI apps may outlive cancellation.
"""

import copy
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time


WARNING = (
    'UNSANDBOXED host execution uses your real OS account, not selected-folder '
    'permissions. It can read or change accessible files (including credentials '
    'and app state), use the network, install code and launch applications. '
    'Gateway secrets are filtered from the inherited environment, but this does '
    'not prevent code from finding credentials on disk. No automatic backups or rollback.'
)
EXCERPT_BYTES = 64 * 1024
MODES = {'ask', 'auto', 'read_only'}


def _schema(name, description, properties, required=()):
    return {'type': 'function', 'name': name, 'description': description,
            'strict': False, 'parameters': {'type': 'object', 'properties': properties,
                                          'required': list(required), 'additionalProperties': False}}


_CWD = {'type': 'string', 'description': 'Working directory, absolute or relative to root. NOT confined to root.'}
_TIMEOUT = {'type': 'number', 'exclusiveMinimum': 0,
            'description': 'Optional total execution timeout in seconds, including venv setup. Omit for no time limit.'}
SCHEMAS = [
    _schema('run_host_python', 'UNSANDBOXED Python with network and real OS-account access. '
            'Uses the persistent analysis venv. Ask mode approves exact code and setup commands.',
            {'code': {'type': 'string', 'minLength': 1}, 'cwd': _CWD, 'timeout': _TIMEOUT}, ['code']),
    _schema('run_shell', 'UNSANDBOXED general shell command with network and real OS-account access. '
            'Runs with /bin/sh -c on POSIX or cmd.exe /d /s /c on Windows. '
            'No automatic retries, backups or rollback. Use install_python_packages for analysis dependencies.',
            {'command': {'type': 'string', 'minLength': 1}, 'cwd': _CWD, 'timeout': _TIMEOUT}, ['command']),
    _schema('install_python_packages', 'Install approved package names/version specifiers into the app analysis venv, '
            'never base dependencies. Uses PyPI; package builds execute unsandboxed code. '
            'No pip flags, URLs, paths, markers or requirements files. No automatic retry.',
            {'packages': {'type': 'array', 'minItems': 1, 'items': {'type': 'string'}},
             'timeout': _TIMEOUT}, ['packages']),
    _schema('launch_application', 'Launch an application via literal argv, without shell interpolation. '
            'macOS accepts an app name/path; other systems require an executable. '
            'A launch acknowledgement does not verify app completion. Apps may outlive task cancellation.',
            {'application': {'type': 'string', 'minLength': 1},
             'arguments': {'type': 'array', 'items': {'type': 'string'}}, 'cwd': _CWD}, ['application']),
    _schema('runtime_info', 'Read host mode, paths and runtime metadata without running commands or reading credentials.', {}),
]


def child_environment(source=None):
    """Preserve OS/proxy settings without injecting app/gateway authentication."""
    source = os.environ if source is None else source
    prefixes = ('AZURE_', 'OPENAI_', 'ANTHROPIC_', 'MAIFACTORY_', 'FOUNDRY_',
                'GLD_GATEWAY_', 'WBA_', 'WB_AUTH_')
    secrets = re.compile(r'TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|CREDENTIAL|AUTHORIZATION|PRIVATE_KEY', re.I)
    return {key: value for key, value in source.items()
            if not key.upper().startswith(prefixes) and not secrets.search(key)
            and key.upper() not in {'PYTHONHOME', 'PYTHONPATH', 'PYTHONSTARTUP', 'PYTHONUSERBASE'}}


def _text(value, label, empty=False):
    if not isinstance(value, str) or '\0' in value or (not empty and not value.strip()):
        raise ValueError(label + ' must be a nonempty string without NUL bytes.')
    return value


def _packages(values):
    if not isinstance(values, list) or not values:
        raise ValueError('packages must be a nonempty list of package names/specifiers.')
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement
    result = []
    for value in values:
        _text(value, 'package')
        if any(c in value for c in '\r\n') or value.lstrip().startswith('-'):
            raise ValueError('Package flags and multiline requirements are not allowed.')
        requirement = Requirement(value)
        if requirement.url or requirement.marker:
            raise ValueError('Only package names, extras and version specifiers are allowed; no URLs or markers.')
        if requirement.name.lower().endswith(('.whl', '.zip', '.tar.gz', '.tgz', '.tar.bz2')):
            raise ValueError('Package archives/paths are not allowed; use an index package name.')
        result.append(str(requirement))
    return result


def _excerpt(path):
    with path.open('rb') as stream:
        size = os.fstat(stream.fileno()).st_size
        if size <= EXCERPT_BYTES:
            data = stream.read(EXCERPT_BYTES)
        else:
            data = stream.read(EXCERPT_BYTES // 2)
            stream.seek(-EXCERPT_BYTES // 2, os.SEEK_END)
            data += b'\n... [excerpt; full output in log] ...\n' + stream.read(EXCERPT_BYTES // 2)
    return data.decode('utf-8', errors='replace'), size, size > EXCERPT_BYTES


class HostExecution:
    files_enabled = False

    def __init__(self, root, state, approve=None, mode='ask', cancelled=None):
        if mode not in MODES:
            raise ValueError('mode must be ask, auto or read_only.')
        self.root = Path(root).expanduser().resolve(strict=True)
        if not self.root.is_dir():
            raise ValueError('root must be an existing directory.')
        self.state = Path(state).expanduser().resolve() / 'host-execution'
        self.mode, self.approve = mode, approve
        self.cancelled = cancelled or (lambda: False)
        self.venv = self.state / 'analysis-venv'
        self.python = self.venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')
        self.base_python = Path(sys.executable).absolute()
        self.events = []
        self.approval_wait_seconds = 0
        self.denied = set()

    @property
    def schemas(self):
        return copy.deepcopy([s for s in SCHEMAS if self.mode != 'read_only' or s['name'] == 'runtime_info'])

    def runtime_info(self):
        return {'ok': True, 'status': 'completed', 'host_mode': True, 'sandboxed': False,
                'mode': self.mode, 'warning': WARNING, 'root': str(self.root),
                'platform': sys.platform, 'python_version': sys.version.split()[0],
                'app_python': str(self.base_python), 'analysis_python': str(self.python),
                'analysis_environment_ready': self._venv_ready(), 'state': str(self.state),
                'default_timeout': None, 'logs': str(self.state / 'logs')}

    def _venv_ready(self):
        return self.python.is_file() and (self.venv / '.host-ready').is_file()

    def _environment(self, installer=False):
        env = child_environment()
        if self._venv_ready():
            env['VIRTUAL_ENV'] = str(self.venv)
            env['PATH'] = str(self.python.parent) + os.pathsep + env.get('PATH', os.defpath)
        env['PYTHONNOUSERSITE'] = '1'
        if installer:
            env = {k: v for k, v in env.items() if not k.upper().startswith('PIP_')}
            env['PIP_CONFIG_FILE'] = os.devnull
        return env

    def _cwd(self, value=None):
        path = self.root if value is None else Path(_text(value, 'cwd')).expanduser()
        if not path.is_absolute():
            path = self.root / path
        path = path.resolve(strict=True)
        if not path.is_dir():
            raise ValueError('cwd must be an existing directory.')
        return str(path)

    def _setup(self):
        if self._venv_ready():
            return []
        if self.venv.exists():
            raise ValueError('Analysis venv is incomplete. Inspect the previous logs and environment; setup is not automatically replayed.')
        # venv's system-site-packages does not inherit an enclosing app venv.
        # Add its library paths after the analysis venv's own site-packages.
        inherited = sorted({sysconfig.get_path(key) for key in ('purelib', 'platlib')})
        code = ('import json, pathlib, sysconfig\n'
                f'paths = json.loads({json.dumps(inherited)!r})\n'
                "target = pathlib.Path(sysconfig.get_path('purelib')) / 'host-app-packages.pth'\n"
                "target.write_text(''.join(p + '\\n' for p in paths), encoding='utf-8')\n")
        return [[str(self.base_python), '-I', '-m', 'venv', '--system-site-packages', str(self.venv)],
                [str(self.python), '-I', '-c', code]]

    def _plan(self, name, args):
        spec = next((s for s in SCHEMAS if s['name'] == name), None)
        if spec is None:
            raise ValueError('Unknown host tool: ' + str(name))
        if not isinstance(args, dict) or set(args) - set(spec['parameters']['properties']):
            raise ValueError('Tool arguments must be an object containing only advertised fields.')
        if any(key not in args for key in spec['parameters']['required']):
            raise ValueError('Missing required tool argument.')
        timeout = args.get('timeout')
        if 'timeout' in args and (isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                                  or not math.isfinite(timeout) or timeout <= 0):
            raise ValueError('timeout must be a finite positive number; omit it for no limit.')
        cwd = self._cwd(args.get('cwd'))
        setup, detach = [], False
        if name == 'runtime_info':
            return None
        if name == 'run_shell':
            command = _text(args['command'], 'command')
            shell = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'cmd.exe')
            argv = [shell, '/d', '/s', '/c', command] if os.name == 'nt' else ['/bin/sh', '-c', command]
        elif name == 'run_host_python':
            argv = [str(self.python), '-u', '-c', _text(args['code'], 'code')]
            setup = self._setup()
        elif name == 'install_python_packages':
            packages = _packages(args['packages'])
            setup = self._setup()
            argv = [str(self.python), '-I', '-m', 'pip', '--isolated', '--disable-pip-version-check',
                    '--no-input', '--require-virtualenv', 'install', '--index-url', 'https://pypi.org/simple', '--', *packages]
        else:
            application = _text(args['application'], 'application')
            arguments = args.get('arguments', [])
            if not isinstance(arguments, list):
                raise ValueError('arguments must be a list of literal strings.')
            arguments = [_text(arg, 'application argument', empty=True) for arg in arguments]
            if application.startswith('-'):
                raise ValueError('Application must not be an option.')
            if sys.platform == 'darwin':
                argv = ['/usr/bin/open', '-a', application, '--args', *arguments]
            else:
                executable = shutil.which(application, path=self._environment().get('PATH'))
                if os.path.dirname(application):
                    candidate = Path(application).expanduser()
                    executable = str(candidate if candidate.is_absolute() else Path(cwd) / candidate)
                if not executable:
                    raise ValueError('Application executable was not found.')
                if os.name == 'nt' and Path(executable).suffix.lower() not in {'.exe', '.com'}:
                    raise ValueError('Windows application launch requires an .exe or .com, not a shell script.')
                argv, detach = [executable, *arguments], True
        commands = [{'argv': cmd, 'cwd': cwd, 'command': subprocess.list2cmdline(cmd) if os.name == 'nt' else shlex.join(cmd)}
                    for cmd in [*setup, argv]]
        return {'commands': commands, 'setup_count': len(setup), 'timeout': timeout, 'detach': detach}

    def execute(self, name, arguments, *, operation_id=None):
        """Return JSON; durable IDs are caller-owned, never model-controlled args."""
        result = None
        try:
            if not isinstance(arguments, str):
                raise ValueError('arguments must be a JSON string.')
            args = json.loads(arguments)
            if self.mode not in MODES:
                raise ValueError('Invalid host approval mode.')
            if self.mode == 'read_only' and name != 'runtime_info':
                result = {'ok': False, 'status': 'read_only', 'error': 'Host execution is disabled in read_only mode.'}
            elif self.cancelled():
                result = {'ok': False, 'status': 'cancelled', 'error': 'Cancelled before execution.'}
            else:
                plan = self._plan(name, args)
                if plan is None:
                    result = self.runtime_info()
                else:
                    proposal = {'tool': name, 'notice': WARNING, 'network': 'OS-account network access',
                                'destination': plan['commands'][-1]['cwd'],
                                'arguments': {'requested': args, **copy.deepcopy(plan)}}
                    fingerprint = hashlib.sha256(json.dumps({'tool': name, 'args': args}, sort_keys=True).encode()).hexdigest()
                    approved = self.mode == 'auto'
                    if fingerprint in self.denied:
                        approved = False
                    elif self.mode == 'ask' and self.approve is not None:
                        start = time.monotonic()
                        try:
                            approved = self.approve(copy.deepcopy(proposal)) is True
                        finally:
                            self.approval_wait_seconds += time.monotonic() - start
                    if not approved:
                        self.denied.add(fingerprint)
                        result = {'ok': False, 'status': 'denied', 'error': 'Exact host action was not approved. Do not retry or route around denial.'}
                    elif self.cancelled():
                        result = {'ok': False, 'status': 'cancelled', 'error': 'Cancelled before execution.'}
                    else:
                        result = self._execute_plan(name, plan, proposal, operation_id)
        except Exception as error:
            result = {'ok': False, 'status': 'error', 'error': str(error)}
        self.events.append({'tool': name, 'result': result})
        return json.dumps(result, ensure_ascii=False)

    def _execute_plan(self, name, plan, proposal, operation_id):
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        if operation_id is not None:
            _text(operation_id, 'operation_id')
            operations = self.state / 'operations'
            operations.mkdir(exist_ok=True, mode=0o700)
            marker = operations / hashlib.sha256(operation_id.encode()).hexdigest()
            try:
                with marker.open('x', encoding='utf-8') as stream:
                    json.dump({'tool': name, 'operation_id': operation_id}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
            except FileExistsError:
                return {'ok': False, 'status': 'uncertain', 'error': 'Operation ID already dispatched. Never replay; inspect logs and outcomes.'}
        logs = self.state / 'logs'
        logs.mkdir(exist_ok=True, mode=0o700)
        job = Path(tempfile.mkdtemp(prefix='run-', dir=logs))
        (job / 'proposal.json').write_text(json.dumps({**proposal, 'operation_id': operation_id}, indent=2), encoding='utf-8')
        result = {'ok': False, 'status': 'error', 'log_directory': str(job), 'steps': []}
        lock = None
        deadline = None if plan['timeout'] is None else time.monotonic() + plan['timeout']
        try:
            if name in {'run_host_python', 'install_python_packages'}:
                lock = self.state / 'analysis.lock'
                try:
                    with lock.open('x', encoding='utf-8') as stream:
                        stream.write(str(job))
                except FileExistsError:
                    lock = None
                    raise RuntimeError('Analysis environment is busy or an earlier app process stopped. Inspect analysis.lock; do not replay automatically.')
                if plan['setup_count'] and self.venv.exists():
                    raise RuntimeError('Analysis environment changed after approval. Nothing was replayed; request a fresh plan.')
            for index, command in enumerate(plan['commands']):
                step = self._run(command, job, index, deadline,
                                 installer=index < plan['setup_count'] or name == 'install_python_packages',
                                 detach=plan['detach'])
                result['steps'].append(step)
                result.update({key: step[key] for key in ('status', 'returncode', 'stdout', 'stderr', 'stdout_log', 'stderr_log')})
                if step['status'] not in {'completed', 'launched'}:
                    break
                if plan['setup_count'] and index == plan['setup_count'] - 1:
                    (self.venv / '.host-ready').write_text('ready\n', encoding='ascii')
            result['ok'] = result['status'] in {'completed', 'launched'}
            if name == 'launch_application' and result['ok']:
                result['status'] = 'launched'
                result['completion_verified'] = False
                result['notice'] = 'Launch dispatched. Application completion is not verified; it may outlive this task.'
            if result['status'] in {'cancelled', 'timeout', 'error', 'failed'}:
                result['notice'] = 'Side effects may already have occurred. Inspect logs and targets; do not automatically replay.'
        except Exception as error:
            result.update(ok=False, status='error', error=str(error))
        finally:
            if lock is not None:
                lock.unlink()
            (job / 'result.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
        return result

    def _stop(self, process):
        warning = None
        try:
            if os.name == 'nt':
                taskkill = str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32' / 'taskkill.exe')
                stopped = subprocess.run([taskkill, '/PID', str(process.pid), '/T', '/F'], stdin=subprocess.DEVNULL,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=child_environment(), check=False)
                if stopped.returncode:
                    warning = 'Windows process-tree termination failed; descendants may still be running.'
            else:
                os.killpg(process.pid, signal.SIGTERM)
                time.sleep(.2)
                os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        except OSError as error:
            warning = 'Process-group termination failed; descendants may still be running: ' + str(error)
        if process.poll() is None:
            process.kill()
        process.wait()
        return warning

    def _run(self, command, job, index, deadline, installer=False, detach=False):
        stdout, stderr = job / f'{index}-stdout.log', job / f'{index}-stderr.log'
        process, status, error, cancellation_warning = None, 'error', None, None
        start = time.monotonic()
        with stdout.open('wb') as out, stderr.open('wb') as err:
            try:
                if self.cancelled():
                    status = 'cancelled'
                elif deadline is not None and time.monotonic() >= deadline:
                    status = 'timeout'
                else:
                    options = {'creationflags': subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == 'nt' else {'start_new_session': True}
                    process = subprocess.Popen(command['argv'], cwd=command['cwd'], env=self._environment(installer),
                                               stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                               shell=False, close_fds=True, **options)
                    while True:
                        if self.cancelled():
                            status = 'cancelled'
                            cancellation_warning = self._stop(process)
                            break
                        if process.poll() is not None:
                            status = 'completed' if process.returncode == 0 else 'failed'
                            break
                        if detach:
                            status = 'launched'
                            break
                        if deadline is not None and time.monotonic() >= deadline:
                            status = 'timeout'
                            cancellation_warning = self._stop(process)
                            break
                        time.sleep(.05)
            except Exception as exc:
                error = str(exc)
            finally:
                if process is not None:
                    if status == 'launched':
                        threading.Thread(target=process.wait, daemon=True).start()
                    elif process.poll() is None:
                        cancellation_warning = self._stop(process)
        result = {'status': status, 'returncode': process.returncode if process else None,
                  'pid': process.pid if process else None, 'seconds': time.monotonic() - start,
                  'argv': command['argv'], 'cwd': command['cwd']}
        for key, path in (('stdout', stdout), ('stderr', stderr)):
            excerpt, size, truncated = _excerpt(path)
            result.update({key: excerpt, key + '_log': str(path), key + '_bytes': size, key + '_truncated': truncated})
        if error:
            result['error'] = error
        if cancellation_warning:
            result['cancellation_warning'] = cancellation_warning
        return result
