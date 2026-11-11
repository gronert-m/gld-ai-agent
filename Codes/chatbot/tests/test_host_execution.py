"""Host execution checks use temporary data, fake secrets and loopback only."""

import ast
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
import zipfile

CHATBOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(CHATBOT), str(CHATBOT / 'mac')]
from host_execution import EXCERPT_BYTES, HostExecution, SCHEMAS, child_environment
from host_tools import HostTools
from task_runtime import RunControl


def invoke(host, name, **arguments):
    return json.loads(host.execute(name, json.dumps(arguments)))


def shell_python(code):
    argv = [sys.executable, '-u', '-c', code]
    return subprocess.list2cmdline(argv) if os.name == 'nt' else shlex.join(argv)


def isolated_environment(root):
    values = {'PATH': os.defpath, 'HOME': str(root), 'TMPDIR': str(root),
              'AZURE_CLIENT_SECRET': 'fake-azure-secret', 'OPENAI_API_KEY': 'fake-gateway-key',
              'MAIFACTORY_TOKEN': 'fake-gateway-token'}
    if os.name == 'nt':
        values.update(SystemRoot=os.environ.get('SystemRoot', r'C:\Windows'),
                      TEMP=str(root), TMP=str(root), USERPROFILE=str(root))
    return patch.dict(os.environ, values, clear=True)


class HostPolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.state = self.root / 'state'
        self.env = isolated_environment(self.root)
        self.env.start()
        self.addCleanup(self.env.stop)

    def host(self, **kwargs):
        return HostExecution(self.root, self.state, **kwargs)

    def test_constructor_and_read_only_have_no_disk_side_effects(self):
        approve = Mock(return_value=True)
        host = self.host(mode='read_only', approve=approve)
        self.assertEqual(['runtime_info'], [s['name'] for s in host.schemas])
        self.assertTrue(invoke(host, 'runtime_info')['ok'])
        for name in ('run_host_python', 'run_shell', 'install_python_packages', 'launch_application'):
            self.assertEqual('read_only', invoke(host, name)['status'])
        self.assertFalse(self.state.exists())
        approve.assert_not_called()
        with self.assertRaises(ValueError):
            self.host(mode='invalid')

    def test_default_requires_exact_true_and_does_not_initialize_venv(self):
        for answer in (None, False, 'yes', 1):
            with self.subTest(answer=answer):
                approve = Mock(return_value=answer)
                host = self.host(approve=approve)
                result = invoke(host, 'run_host_python', code='print("hello")')
                self.assertEqual('denied', result['status'])
                self.assertFalse(self.state.exists())
                proposal = approve.call_args.args[0]
                self.assertIn('UNSANDBOXED', proposal['notice'])
                commands = proposal['arguments']['commands']
                self.assertEqual(3, len(commands))
                self.assertIn('--system-site-packages', commands[0]['argv'])
                self.assertEqual('print("hello")', commands[-1]['argv'][-1])
                self.assertEqual(str(self.root), commands[-1]['cwd'])

    def test_denial_is_final_for_identical_action(self):
        approve = Mock(return_value=False)
        host = self.host(approve=approve)
        for _ in range(2):
            self.assertEqual('denied', invoke(host, 'run_shell', command='echo test')['status'])
        self.assertEqual(1, approve.call_count)
        self.assertFalse(self.state.exists())

    def test_approval_copy_cannot_rewrite_executed_command(self):
        command = shell_python("from pathlib import Path; Path('approved.txt').write_text('exact')")

        def approve(proposal):
            self.assertEqual(command, proposal['arguments']['requested']['command'])
            proposal['arguments']['commands'][0]['argv'][-1] = 'this is not the approved command'
            return True

        result = invoke(self.host(approve=approve), 'run_shell', command=command)
        self.assertTrue(result['ok'], result)
        self.assertEqual('exact', (self.root / 'approved.txt').read_text())

    def test_auto_never_prompts(self):
        approve = Mock(side_effect=AssertionError('Unexpected approval'))
        result = invoke(self.host(mode='auto', approve=approve), 'run_shell', command=shell_python('print(123)'))
        self.assertEqual('123', result['stdout'].strip())
        approve.assert_not_called()

    def test_cancelled_before_or_during_approval_never_spawns(self):
        for early in (True, False):
            event = threading.Event()
            if early:
                event.set()
            def approve(_):
                event.set()
                return True
            host = self.host(approve=approve, cancelled=event.is_set)
            with patch('host_execution.subprocess.Popen') as spawn:
                result = invoke(host, 'run_shell', command='echo unused')
            self.assertEqual('cancelled', result['status'])
            spawn.assert_not_called()
            self.assertFalse(self.state.exists())

    def test_invalid_arguments_and_injection_fail_before_approval(self):
        approve = Mock(return_value=True)
        host = self.host(approve=approve)
        malformed = [('run_shell', '['), ('run_shell', '[]'), ('unknown', '{}'),
                     ('run_shell', '{}'), ('run_shell', '{"command": 1}'),
                     ('run_shell', '{"command":"echo ok", "env":{}}'),
                     ('runtime_info', '{"command":"echo no"}'),
                     ('launch_application', '{"application":"-a"}'),
                     ('launch_application', '{"application":"app","arguments":"-a"}')]
        for name, arguments in malformed:
            self.assertEqual('error', json.loads(host.execute(name, arguments))['status'], arguments)
        for timeout in (0, -1, True, None, '10', float('inf'), float('nan')):
            self.assertEqual('error', invoke(host, 'run_shell', command='echo unused', timeout=timeout)['status'])
        invalid_packages = ['--user', '-rfile.txt', '--target=/tmp/other', 'https://example.invalid/x.whl',
                            'name @ https://example.invalid/x.whl', 'git+https://example.invalid/repo',
                            './local', '/tmp/package', 'name; python_version>="3"',
                            'name\n--user', 'name && echo unsafe', 'name$(touch unsafe)',
                            'name==1 --user', 'name\x00', 'file.whl', 'file.tar.gz', 'file.zip']
        for package in invalid_packages:
            result = invoke(host, 'install_python_packages', packages=[package])
            self.assertEqual('error', result['status'], package)
        approve.assert_not_called()
        self.assertFalse(self.state.exists())

    def test_valid_package_specifiers_are_individual_argv_entries(self):
        approve = Mock(return_value=False)
        invoke(self.host(approve=approve), 'install_python_packages', packages=['example-pkg[extra]>=1.2,<3', 'other_pkg==2.0'])
        command = approve.call_args.args[0]['arguments']['commands'][-1]['argv']
        self.assertIn('--require-virtualenv', command)
        self.assertIn('--isolated', command)
        self.assertEqual(['example-pkg[extra]<3,>=1.2', 'other_pkg==2.0'], command[command.index('--') + 1:])
        self.assertTrue(command[0].startswith(str(self.state)))

    def test_environment_filter_preserves_os_and_proxy_values(self):
        normal = {'PATH': '/normal/bin', 'HOME': '/normal/home', 'SystemRoot': 'C:\\Windows',
                  'HTTPS_PROXY': 'http://proxy.invalid', 'no_proxy': '127.0.0.1', 'LANG': 'C.UTF-8',
                  'SSL_CERT_FILE': '/certs.pem', 'REQUESTS_CA_BUNDLE': '/bundle.pem'}
        secret = {'AZURE_CLIENT_SECRET': 'fake', 'azure_client_id': 'fake', 'OPENAI_API_KEY': 'fake',
                  'MAIFACTORY_ACCESS_TOKEN': 'fake', 'GLD_GATEWAY_AUTH': 'fake', 'WBA_TOKEN': 'fake',
                  'CUSTOM_PASSWORD': 'fake', 'AUTHORIZATION': 'fake', 'CHAT_ACCESS_TOKEN': 'fake',
                  'PYTHONPATH': '/redirect', 'PYTHONHOME': '/redirect', 'CUSTOM_APIKEY': 'fake'}
        self.assertEqual(normal, child_environment({**normal, **secret}))
        with patch.dict(os.environ, {'PIP_TARGET': '/do-not-touch', 'PIP_PREFIX': '/do-not-touch', 'PIP_USER': 'yes'}):
            env = self.host()._environment(installer=True)
        self.assertEqual({'PIP_CONFIG_FILE': os.devnull}, {k: v for k, v in env.items() if k.startswith('PIP_')})

    def test_shell_environment_does_not_receive_fake_gateway_secrets(self):
        code = "import os; print([k for k in os.environ if k.startswith(('AZURE_', 'OPENAI_', 'MAIFACTORY_'))])"
        result = invoke(self.host(mode='auto'), 'run_shell', command=shell_python(code))
        self.assertEqual('[]', result['stdout'].strip())

    def test_restart_operation_id_is_never_replayed(self):
        command = shell_python("from pathlib import Path; p=Path('counter'); p.write_text(p.read_text()+'x' if p.exists() else 'x')")
        first = json.loads(self.host(mode='auto').execute('run_shell', json.dumps({'command': command}), operation_id='task:call'))
        second = json.loads(self.host(mode='auto').execute('run_shell', json.dumps({'command': command}), operation_id='task:call'))
        self.assertTrue(first['ok'])
        self.assertEqual('uncertain', second['status'])
        self.assertEqual('x', (self.root / 'counter').read_text())

    def test_shell_cwd_is_real_not_a_false_sandbox(self):
        subdir = self.root / 'work'
        subdir.mkdir()
        result = invoke(self.host(mode='auto'), 'run_shell', cwd='work',
                        command=shell_python("from pathlib import Path; Path('../outside.txt').write_text('host'); print(Path.cwd())"))
        self.assertTrue(result['ok'], result)
        self.assertEqual(str(subdir), result['stdout'].strip())
        self.assertEqual('host', (self.root / 'outside.txt').read_text())

    @unittest.skipIf(os.name == 'nt', 'POSIX shell syntax')
    def test_general_shell_supports_pipes_and_redirection(self):
        result = invoke(self.host(mode='auto'), 'run_shell', command="printf 'first\\nsecond\\n' | sed -n '2p' > result.txt; cat result.txt")
        self.assertTrue(result['ok'], result)
        self.assertEqual('second\n', result['stdout'])

    def test_full_logs_survive_nonzero_exit_and_have_bounded_excerpts(self):
        code = f"import sys; print('a'*{EXCERPT_BYTES * 3}); print('problem', file=sys.stderr); sys.exit(7)"
        result = invoke(self.host(mode='auto'), 'run_shell', command=shell_python(code))
        self.assertEqual('failed', result['status'])
        self.assertEqual(7, result['returncode'])
        self.assertTrue(result['steps'][0]['stdout_truncated'])
        self.assertLess(len(result['stdout']), EXCERPT_BYTES + 100)
        self.assertEqual(EXCERPT_BYTES * 3 + len(os.linesep), Path(result['stdout_log']).stat().st_size)
        self.assertIn('problem', Path(result['stderr_log']).read_text())
        self.assertTrue((Path(result['log_directory']) / 'result.json').is_file())

    def test_spawn_error_retains_logs(self):
        with patch('host_execution.subprocess.Popen', side_effect=OSError('synthetic spawn error')):
            result = invoke(self.host(mode='auto'), 'run_shell', command='echo unused')
        self.assertEqual('error', result['status'])
        self.assertIn('synthetic spawn error', result['steps'][0]['error'])
        self.assertTrue(Path(result['stderr_log']).is_file())

    @unittest.skipIf(os.name == 'nt', 'POSIX signal fallback')
    def test_signal_failure_still_reaps_direct_child_and_reports_warning(self):
        with patch('host_execution.os.killpg', side_effect=PermissionError('synthetic signal refusal')):
            result = invoke(self.host(mode='auto'), 'run_shell',
                            command='exec ' + shell_python('import time; time.sleep(10)'), timeout=.2)
        self.assertEqual('timeout', result['status'])
        self.assertIsNotNone(result['returncode'])
        self.assertIn('descendants may still be running', result['steps'][0]['cancellation_warning'])

    def test_application_mac_argv_has_no_shell_interpolation(self):
        approve = Mock(return_value=False)
        args = ['file with spaces', '; touch injected', '$(touch injected)', '--flag']
        with patch('host_execution.sys.platform', 'darwin'):
            result = invoke(self.host(approve=approve), 'launch_application', application='Example App', arguments=args)
        self.assertEqual('denied', result['status'])
        argv = approve.call_args.args[0]['arguments']['commands'][0]['argv']
        self.assertEqual(['/usr/bin/open', '-a', 'Example App', '--args', *args], argv)
        self.assertFalse((self.root / 'injected').exists())

    def test_launcher_direct_argv_is_literal_and_returns_launch_not_completion(self):
        if os.name == 'nt':
            self.skipTest('POSIX direct executable fixture')
        arguments = ['; touch injected', '$(touch injected)', 'spaces stay together']
        code = "import json,sys; from pathlib import Path; Path('launched.json').write_text(json.dumps(sys.argv[1:]))"
        with patch('host_execution.sys.platform', 'linux'):
            result = invoke(self.host(mode='auto'), 'launch_application', application=sys.executable, arguments=['-c', code, *arguments])
        self.assertEqual('launched', result['status'], result)
        self.assertFalse(result['completion_verified'])
        deadline = time.monotonic() + 5
        target = self.root / 'launched.json'
        while not target.exists() and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(arguments, json.loads(target.read_text()))
        self.assertFalse((self.root / 'injected').exists())

    def test_incomplete_venv_is_not_automatically_recreated(self):
        host = self.host(mode='auto')
        host.venv.mkdir(parents=True)
        with patch('host_execution.subprocess.Popen') as spawn:
            result = invoke(host, 'run_host_python', code='print(1)')
        self.assertEqual('error', result['status'])
        self.assertIn('incomplete', result['error'])
        spawn.assert_not_called()


class HostPythonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.shared = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.shared.cleanup)
        cls.base = Path(cls.shared.name).resolve()
        cls.state = cls.base / 'state'
        with isolated_environment(cls.base):
            cls.bootstrap = invoke(HostExecution(cls.base, cls.state, mode='auto'), 'run_host_python', code='print("ready")')
        if not cls.bootstrap['ok']:
            raise AssertionError(cls.bootstrap)

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=self.base)
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = isolated_environment(self.root)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.host = HostExecution(self.root, self.state, mode='auto')

    def test_python_uses_persistent_venv_and_inherits_app_packages(self):
        result = invoke(self.host, 'run_host_python', code='import json, sys; print(json.dumps([sys.executable, sys.prefix, sys.path]))')
        self.assertTrue(result['ok'], result)
        executable, prefix, paths = json.loads(result['stdout'])
        self.assertEqual(str(self.host.python), executable)
        self.assertEqual(str(self.host.venv), prefix)
        import sysconfig
        app_packages = sysconfig.get_path('purelib')
        if Path(app_packages).is_dir():
            self.assertIn(app_packages, paths)
        inherited = next(self.host.venv.glob('lib/python*/site-packages/host-app-packages.pth'),
                         self.host.venv / 'Lib/site-packages/host-app-packages.pth')
        self.assertIn(app_packages, inherited.read_text())
        self.assertEqual(1, len(result['steps']))
        self.assertIn('include-system-site-packages = true', (self.host.venv / 'pyvenv.cfg').read_text())
        self.assertEqual(str(self.host.python), invoke(self.host, 'runtime_info')['analysis_python'])

    def test_python_network_loopback(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'loopback-ok')

            def log_message(self, *_):
                pass

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            code = f"import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:{server.server_port}/', timeout=3).read().decode())"
            result = invoke(self.host, 'run_host_python', code=code)
            self.assertTrue(result['ok'], result)
            self.assertEqual('loopback-ok', result['stdout'].strip())
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

    def test_timeout_kills_process_and_retains_prior_output(self):
        result = invoke(self.host, 'run_host_python', timeout=.3,
                        code="import time; print('before timeout', flush=True); time.sleep(10)")
        self.assertEqual('timeout', result['status'])
        self.assertIn('before timeout', Path(result['stdout_log']).read_text())
        self.assertIsNotNone(result['returncode'])
        self.assertFalse((self.host.state / 'analysis.lock').exists())

    @unittest.skipIf(os.name == 'nt', 'POSIX process-group cancellation')
    def test_cancel_kills_child_group_and_keeps_logs(self):
        child_code = "from pathlib import Path; import time; Path('ready').touch(); time.sleep(1); Path('survived').touch()"
        code = f"import subprocess,sys,time; print('before cancel', flush=True); subprocess.Popen([sys.executable,'-c',{child_code!r}]); time.sleep(10)"
        host = HostExecution(self.root, self.state, mode='auto', cancelled=lambda: (self.root / 'ready').exists())
        result = invoke(host, 'run_host_python', code=code, timeout=5)
        self.assertEqual('cancelled', result['status'], result)
        self.assertIn('before cancel', Path(result['stdout_log']).read_text())
        time.sleep(1.1)
        self.assertFalse((self.root / 'survived').exists())
        self.assertFalse((host.state / 'analysis.lock').exists())

    def test_cancellation_callback_error_stops_worker(self):
        calls = []
        def cancelled():
            calls.append(True)
            if len(calls) > 5:
                raise RuntimeError('cancellation monitor failed')
            return False
        host = HostExecution(self.root, self.state, mode='auto', cancelled=cancelled)
        result = invoke(host, 'run_host_python', code='import time; time.sleep(10)')
        self.assertEqual('error', result['status'])
        self.assertIsNotNone(result['returncode'])
        self.assertIn('monitor failed', result['steps'][-1]['error'])

    def test_no_default_deadline(self):
        original = self.host._run
        deadlines = []
        def record(command, job, index, deadline, **kwargs):
            deadlines.append(deadline)
            return original(command, job, index, deadline, **kwargs)
        with patch.object(self.host, '_run', side_effect=record):
            result = invoke(self.host, 'run_host_python', code='print("unlimited")')
        self.assertTrue(result['ok'])
        self.assertEqual([None], deadlines)

    def test_offline_package_install_and_followup_python_share_venv(self):
        wheel_dir = self.root / 'wheels'
        wheel_dir.mkdir()
        wheel = wheel_dir / 'host_test_dependency-1.0-py3-none-any.whl'
        info = 'host_test_dependency-1.0.dist-info/'
        files = {'host_test_dependency.py': "VALUE = 'installed locally'\n",
                 info + 'METADATA': 'Metadata-Version: 2.1\nName: host-test-dependency\nVersion: 1.0\n',
                 info + 'WHEEL': 'Wheel-Version: 1.0\nGenerator: host-test\nRoot-Is-Purelib: true\nTag: py3-none-any\n'}
        files[info + 'RECORD'] = ''.join(name + ',,\n' for name in [*files, info + 'RECORD'])
        with zipfile.ZipFile(wheel, 'w') as archive:
            for name, content in files.items():
                archive.writestr(name, content)
        original = self.host._run
        commands = []
        def offline(command, job, index, deadline, **kwargs):
            commands.append(command['argv'])
            argv = list(command['argv'])
            if 'pip' in argv:
                # Only the test transport substitutes a local wheel index.
                index_arg = argv.index('--index-url')
                argv[index_arg:index_arg + 2] = ['--no-index', '--find-links', str(wheel_dir)]
            return original({**command, 'argv': argv}, job, index, deadline, **kwargs)
        with patch.object(self.host, '_run', side_effect=offline):
            installed = invoke(self.host, 'install_python_packages', packages=['host-test-dependency==1.0'])
        self.assertTrue(installed['ok'], installed)
        self.assertEqual(str(self.host.python), commands[0][0])
        self.assertIn('--require-virtualenv', commands[0])
        result = invoke(HostExecution(self.root, self.state, mode='auto'), 'run_host_python',
                        code='import host_test_dependency; print(host_test_dependency.VALUE)')
        self.assertEqual('installed locally', result['stdout'].strip())
        base_probe = subprocess.run([sys.executable, '-I', '-c',
                                     "import importlib.util; print(importlib.util.find_spec('host_test_dependency') is None)"],
                                    capture_output=True, text=True, env=child_environment(), check=True)
        self.assertEqual('True', base_probe.stdout.strip())


class MacHostAdapterTests(unittest.TestCase):
    def test_adapter_uses_exact_approvals_and_cancel_control(self):
        with tempfile.TemporaryDirectory() as folder, isolated_environment(folder):
            root = Path(folder)
            approvals = Mock()
            approvals.request.return_value = False
            control = RunControl({'id': 'test-task'})
            host = HostTools(root, root / 'state', approvals=approvals, control=control)
            self.assertEqual('denied', invoke(host, 'run_shell', command='echo never')['status'])
            self.assertEqual('run_shell', approvals.request.call_args.args[0]['tool'])
            control.cancel_event.set()
            self.assertEqual('cancelled', invoke(host, 'run_shell', command='echo stopped')['status'])

    def test_adapter_derives_durable_operation_id_from_checkpoint(self):
        with tempfile.TemporaryDirectory() as folder:
            control = RunControl({'id': 'test-task', 'checkpoint': {'in_flight': {'call_id': 'call-1'}}})
            host = HostTools(folder, Path(folder) / 'state', control=control)
            with patch.object(HostExecution, 'execute', return_value='{}') as execute:
                host.execute('run_shell', '{"command":"echo test"}')
            execute.assert_called_once_with('run_shell', '{"command":"echo test"}', operation_id='test-task:call-1')

    def test_mac_opt_in_defaults_and_uncertain_resume_disable_host(self):
        # Parse app.py without importing it: app startup reads real local auth state.
        tree = ast.parse((CHATBOT / 'mac/app.py').read_text())
        chat = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == 'Chat')
        host_field = next(node for node in chat.body if isinstance(node, ast.AnnAssign) and node.target.id == 'host_execution_enabled')
        self.assertIs(False, ast.literal_eval(host_field.value))
        resume = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'resume_task')
        guarded = next(node for node in ast.walk(resume) if isinstance(node, ast.If) and 'in_flight' in ast.unparse(node.test))
        self.assertIn('host_execution_enabled=False', ast.unparse(guarded))
        self.assertIn('execution_enabled=False', ast.unparse(guarded))
        html = (CHATBOT / 'mac/static/index.html').read_text()
        self.assertIn('id="host-execution-enabled" type="checkbox" autocomplete="off"', html)
        self.assertIn('credentials on disk', html)
        js = (CHATBOT / 'mac/static/app.js').read_text()
        self.assertIn("$('host-execution-enabled').checked = false", js)
        self.assertEqual(5, len(SCHEMAS))

    @unittest.skipUnless(shutil.which('node'), 'Node is needed for UI behavior checks')
    def test_mac_consent_and_request_settings(self):
        code = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(process.argv[1], 'utf8');
const nodes = new Map();
const $ = id => {
  if (!nodes.has(id)) nodes.set(id, {checked:false, value:'', open:false,
    close(){this.open=false;}, textContent:'', title:''});
  return nodes.get(id);
};
const context = vm.createContext({$, busy:false, showDialog:id=>$(id).open=true,
  scopeSummary:()=>{}, activeGateway:'offline', chatId:'test', selectedFolders:new Set(),
  selectedAttachments:new Set(), selectedConnectors:new Set(), azureReady:false,
  availableModels:[], renderBrowserStatus:()=>{}, document:{querySelectorAll:()=>[]}});
const consent = source.slice(source.indexOf("$('host-execution-enabled').checked = false;"),
                             source.indexOf("$('subagents-enabled').checked ="));
vm.runInContext(consent, context);
assert.equal($('host-execution-enabled').checked, false);
$('write-mode').value='auto';
$('host-execution-enabled').checked=true;
$('host-execution-enabled').onchange();
assert.equal($('host-execution-enabled').checked, false);
assert.equal($('host-execution-confirm').open, true);
$('host-execution-cancel').onclick();
assert.equal($('host-execution-enabled').checked, false);
$('host-execution-accept').onclick();
assert.equal($('host-execution-enabled').checked, true);
assert.equal($('write-mode').value, 'ask');
$('write-mode').value='read_only';
$('host-execution-accept').onclick();
assert.equal($('write-mode').value, 'read_only');
for (const name of ['taskSettings', 'chatRequest']) {
  vm.runInContext(source.match(new RegExp('function '+name+'\\([^]*?\\n\\}'))[0], context);
}
assert.equal(vm.runInContext("chatRequest('hello').host_execution_enabled",context),true);
assert.equal(vm.runInContext("chatRequest('hello').write_mode",context),'read_only');
vm.runInContext(source.split('\n').find(line=>line.startsWith('function setBusy(')), context);
vm.runInContext('setBusy(true)', context);
assert.equal($('host-execution-enabled').disabled,true);
$('host-execution-enabled').checked=false;
$('host-execution-accept').onclick();
assert.equal($('host-execution-enabled').checked,false);
vm.runInContext('setBusy(false)', context);
assert.equal($('host-execution-enabled').disabled,false);
assert.equal(vm.runInContext("chatRequest('hello').host_execution_enabled",context),false);
"""
        node = shutil.which('node')
        with tempfile.TemporaryDirectory() as folder, isolated_environment(folder):
            completed = subprocess.run([node, '-e', code,
                                        str(CHATBOT / 'mac/static/app.js')],
                                       capture_output=True, text=True, check=False)
        self.assertEqual(0, completed.returncode, completed.stderr)


if __name__ == '__main__':
    unittest.main()
