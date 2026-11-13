import hmac
import hashlib
import copy
import json
import os
from pathlib import Path
import secrets
import threading
import time
import tempfile
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from contextlib import asynccontextmanager, ExitStack
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, StreamingResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.concurrency import run_in_threadpool
from starlette.background import BackgroundTask

AGENT = ENDPOINT = ''  # This distribution uses the GLD gateway only.
from app_settings import setting
from gateways import Gateways, PROFILES
from library import Library
from file_tools import FileTools
from workspace_tools import WorkspaceTools
from approvals import Approvals, TaskApprovals
from workspaces import WorkspaceRegistry, MultiWorkspaceTools
from context_memory import utc_now, context_status
from diary import (Diary, ChatTools, TIMEZONE, permitted, RECALL_VERSION,
                   migrate_recall, recall_requirements)
from microsoft365 import Microsoft365, MicrosoftTools, settings as m365_settings
from presentation_tools import PresentationTools, ToolBundle
from task_runtime import ChatGate, TaskStore, TaskStopped
from research_agents import ResearchAgents, ArtifactTaskAgents, attach_control, restore_restrictions, tool_restrictions
from research_notebook import ResearchNotebookTools
from artifact_store import ArtifactStore
from verification import MultiVerificationTools
from conversation_files import AttachmentStore, branch_conversation
from connector_tools import ConnectorTools, load_connectors
from browser_tools import BrowserError, BrowserRegistry, BrowserTools, runtime_status
from azure_billing import AzureBilling, BillingError
from usage_ledger import UsageLedger
import studio_chat
import studio_page
from studio_boards import BoardError, BoardStore, MAX_BYTES as STUDIO_BOARD_BYTES, check_name as studio_board_name

BASE = Path(__file__).resolve().parent
STATE = Path(setting('CHAT_STATE_DIR', str(BASE / '.local'))).expanduser()
STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
os.chmod(STATE, 0o700)
token_path = STATE / 'access-token'
if not token_path.exists():
    with open(token_path, 'x', opener=lambda p, f: os.open(p, f, 0o600)) as f:
        f.write(secrets.token_urlsafe(32))
TOKEN = token_path.read_text().strip()
REMOTE = setting('CHAT_REMOTE_HOST').lower().strip()
HOSTS = ['127.0.0.1', 'localhost', 'testserver'] + ([REMOTE] if REMOTE else [])
library = Library(str(Path(setting('FILES_ROOT', str(Path.home() / 'Downloads'))).expanduser()), STATE, BASE)
local_usage = UsageLedger(STATE / 'usage.sqlite3')
gateways = Gateways(STATE)
# Retain the internal name for older integrations; this is the selected runtime.
foundry = gateways.get()
previews = {}
preview_lock = threading.Lock()
chat_lock = ChatGate()
history_lock = threading.RLock()
history_path = STATE / 'chats.json'
approvals = Approvals()
microsoft365 = Microsoft365(STATE)
task_stores = {}
execution_sessions = {}
execution_lock = threading.Lock()
browser_registries = {}
billing_services = {}
usage_ledgers = {STATE: local_usage}
billing_lock = threading.Lock()
# Schema Studio: the page copy, the board folder and the chat turns of this process.
STUDIO_PAGE = Path(os.environ.get('STUDIO_PAGE', str(BASE / 'studio' / 'schema-studio.html')))
studio_boards = BoardStore(os.environ.get('STUDIO_BOARDS_DIR', str(BASE / 'studio-boards')))
studio_turns = studio_chat.StudioTurns()
DEFAULT_CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
               "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")


def billing_service():
    with billing_lock:
        if STATE not in billing_services:
            billing_services[STATE] = AzureBilling(STATE / 'billing.json', lambda: getattr(gateways.get('foundry'), 'credential', None), ENDPOINT)
        return billing_services[STATE]


def usage_ledger():
    with billing_lock:
        key = STATE if gateway_id() == 'foundry' else (STATE, gateway_id())
        if key not in usage_ledgers:
            filename = 'usage.sqlite3' if gateway_id() == 'foundry' else 'usage-worldbank.sqlite3'
            usage_ledgers[key] = UsageLedger(STATE / filename)
        return usage_ledgers[key]


def browser_registry():
    if STATE not in browser_registries:
        browser_registries[STATE] = BrowserRegistry(BASE, STATE)
    return browser_registries[STATE]


def retire_execution_sessions():
    with execution_lock:
        for key, entry in list(execution_sessions.items()):
            if time.monotonic() - entry['created'] < 86400:
                continue
            try:
                active = task_store().read(entry['task_id'])['status'] in {'queued', 'running', 'stopping'}
            except ValueError:
                active = False
            if not active:
                entry['tools'].close()
                del execution_sessions[key]


def task_store():
    directory = STATE / 'tasks'
    if directory not in task_stores:
        task_stores[directory] = TaskStore(directory)
    return task_stores[directory]


def read_chats():
    if not history_path.exists():
        return {}
    records = json.loads(history_path.read_text())
    for record in records.values():
        migrate_recall(record)
    return records


def write_chats(chats):
    with history_lock:
        for record in chats.values():
            migrate_recall(record)
        temp = STATE / 'chats.tmp'
        with open(temp, 'w', opener=lambda p, f: os.open(p, f, 0o600)) as f:
            json.dump(chats, f)
        temp.replace(history_path)


def write_chat(key, record):
    # A completed turn may have an old snapshot of other concurrently active chats.
    with history_lock:
        latest = read_chats()
        latest[key] = record
        write_chats(latest)


def gateway_id():
    return getattr(foundry, 'gateway_id', 'foundry')


def gateway_records(records=None):
    return {key: value for key, value in (read_chats() if records is None else records).items()
            if value.get('gateway', 'foundry') == gateway_id()}


def require_chat_gateway(record):
    if record.get('gateway', 'foundry') != gateway_id():
        raise HTTPException(409, 'This conversation belongs to another gateway. Switch back or start a new conversation.')


def conversation_diary(records=None):
    filename = 'diary.sqlite3' if gateway_id() == 'foundry' else 'diary-worldbank.sqlite3'
    diary = Diary(STATE / filename)
    diary.sync(gateway_records(records), prune=True)
    return diary


LEGACY_TASK_NOTICE = 'Legacy task context was quarantined. Start a new message; no saved calls will be replayed.'


def quarantine_legacy_task(data, records):
    if data.get('recall_quarantined'):
        return True
    chat = records.get(data.get('chat_id'), {})
    if (data.get('recall_version') == RECALL_VERSION or not chat.get('legacy_recall_quarantined')
            or not (data.get('started_chat') or data.get('checkpoint'))):
        return False
    data.update(checkpoint={}, recall_quarantined=True, notice=LEGACY_TASK_NOTICE)
    if data.get('status') != 'completed':
        data['status'] = 'interrupted'
    return True


def migrate_legacy_recall():
    """Startup-only persistence; normal reads also enforce quarantine in memory."""
    with chat_lock:
        records = read_chats()
        if history_path.exists():
            write_chats(records)
        conversation_diary(records)
        store = task_store()
        with store.lock:
            for path in store.directory.glob('*.json'):
                # Active controls are guarded at run_chat; never race a worker's save.
                if path.stem in store.controls:
                    continue
                data = store.read(path.stem)
                if quarantine_legacy_task(data, records):
                    store._write(data)


def scope_records(scopes):
    return [json.dumps({'id': item['id'], 'path': item['path']}, sort_keys=True) for item in scopes]


def current_scope_checker(scopes, folder_mode, extras=()):
    permitted = set(scope_records(scopes))
    def allowed(encoded):
        try:
            if encoded in extras:
                access=json.loads(encoded.removeprefix('derived-access:'))
                for attachment_id in access['attachment_ids']:
                    with AttachmentStore(STATE.resolve(),'local-owner',access['chat_id']).open_attachment(attachment_id):
                        pass
                if access['connector_ids'] and connector_fingerprint(access['connector_ids']) != access['connector_fingerprint']:
                    return False
                if access['cloud_scopes'] and (not microsoft365.state['connected'] or
                        not set(access['cloud_scopes']).issubset(d['id'] for d in microsoft365.documents())):
                    return False
                return True
            scope = json.loads(encoded)
            if json.dumps(scope, sort_keys=True) not in permitted:
                return False
            registry = workspace_registry()
            current = registry.automatic() if folder_mode == 'auto' else registry.entries()
            for grant in current:
                if grant['id'] == scope['id']:
                    root = registry.validate(grant['path'])
                    source = registry.validate(scope['path'])
                    return source.is_relative_to(root)
        except (ValueError, OSError, KeyError, TypeError):
            return False
        return False
    return allowed


def connector_fingerprint(ids):
    config=load_connectors(STATE/'connectors.json') if ids else {}
    if len(set(ids)) != len(ids) or any(key not in config for key in ids):
        raise ValueError('Unknown or duplicate selected connector.')
    records=[(key,config[key].url,config[key].token_env) for key in sorted(ids)]
    return hashlib.sha256(json.dumps(records).encode()).hexdigest()


def derived_scopes(chat_id, attachment_ids=(), connector_ids=(), cloud_scopes=(), browser_enabled=False, browser_mode='isolated'):
    if not any((attachment_ids,connector_ids,cloud_scopes,browser_enabled)):
        return []
    context = {'chat_id':chat_id,'attachment_ids':sorted(attachment_ids),'connector_ids':sorted(connector_ids),
               'cloud_scopes':sorted(cloud_scopes),'connector_fingerprint':connector_fingerprint(connector_ids)}
    if browser_enabled:
        context['browser_access'] = chat_id
        if browser_mode != 'isolated':
            context['browser_mode'] = browser_mode
    return ['derived-access:' + json.dumps(context,sort_keys=True)]


def conversation_artifacts(chat_id, scopes=None, folder_mode=None, extras=()):
    if scopes is None:
        record = read_chats().get(chat_id)
        if record is None:
            raise ValueError('Conversation unavailable.')
        access = json.loads(record.get('context', '{}'))
        scopes, folder_mode = access.get('scopes', []), access.get('folder_mode', 'selected')
        extras = derived_scopes(chat_id,access.get('attachment_ids',[]),access.get('connector_ids',[]),access.get('cloud_scopes',[]),access.get('browser_enabled',False),access.get('browser_mode') or 'isolated')
    return ArtifactStore(STATE.resolve(), 'local-owner', chat_id,
                         scope_check=current_scope_checker(scopes, folder_mode, extras))


def seed_branch_context(record, scopes, cloud_scopes):
    migrate_recall(record)
    if not record.get('branch_provenance') or record.get('branch_seeded'):
        return
    turns, pending = [], None
    for item in record['messages']:
        if item['role']=='user':
            pending=item
        elif item['role']=='assistant' and pending:
            access = recall_requirements(pending, item)
            if access is not None and permitted(access[0], scopes, access[1], cloud_scopes):
                turns.append({'question':pending['text'],'answer':item['text']})
            pending=None
        elif item['role'] == 'error':
            pending = None
    record.setdefault('working_context',{})['turns']=turns[-12:]
    record['branch_seeded']=True


@asynccontextmanager
async def lifespan(app):
    migrate_legacy_recall()
    threading.Thread(target=foundry.connect, args=('configured',), daemon=True).start()
    stopping = threading.Event()
    def cleanup():
        while not stopping.wait(60):
            retire_execution_sessions()
            for registry in list(browser_registries.values()):
                registry.cleanup()
    threading.Thread(target=cleanup, daemon=True, name='artifact-cleanup').start()
    try:
        yield
    finally:
        stopping.set()
        for registry in list(browser_registries.values()):
            registry.cleanup(all_sessions=True)


app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=HOSTS)


@app.middleware('http')
async def protection(request: Request, call_next):
    host = request.url.hostname
    if host not in HOSTS:
        return JSONResponse({'detail': 'Host not allowed'}, status_code=400)
    origin = request.headers.get('origin')
    if origin and origin != f'{request.url.scheme}://{request.url.netloc}':
        # Serve terminates TLS, so the exact configured remote HTTPS origin is also valid.
        if not (REMOTE and origin == f'https://{REMOTE}' and host == REMOTE):
            return JSONResponse({'detail': 'Origin not allowed'}, status_code=403)
    if request.url.path.startswith('/api/') and request.headers.get('sec-fetch-site') == 'cross-site':
        return JSONResponse({'detail': 'Cross-site access denied'}, status_code=403)
    if request.url.path.startswith('/api/') and request.url.path != '/api/bootstrap':
        supplied = request.headers.get('authorization', '').removeprefix('Bearer ')
        if not hmac.compare_digest(supplied, TOKEN):
            return JSONResponse({'detail': 'Enter the access code from your Mac'}, status_code=401)
    length = request.headers.get('content-length', '0')
    unbounded_body = request.method == 'POST' and (request.url.path in {'/api/chat', '/api/tasks'} or
                      request.url.path.endswith(('/attachments', '/steer', '/resume')))
    body_limit = (studio_body_limit(request.method, request.url.path) if request.url.path.startswith('/api/studio/') else
                  None if unbounded_body else 24000)
    if not length.isdigit() or (body_limit is not None and int(length) > body_limit):
        return JSONResponse({'detail': 'Request too large'}, status_code=413)
    result = await call_next(request)
    headers = {'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff',
               'Referrer-Policy': 'no-referrer', 'X-Frame-Options': 'DENY'}
    # The /studio page sets its own policy with a script nonce. Every other path gets the default policy.
    if not (request.url.path == '/studio' and 'content-security-policy' in result.headers):
        headers['Content-Security-Policy'] = DEFAULT_CSP
    result.headers.update(headers)
    return result


def studio_body_limit(method, path):
    if method == 'POST' and path == '/api/studio/turns':
        return 1048576
    if method == 'POST' and path.startswith('/api/studio/turns/') and path.endswith('/tool-results'):
        return 40000
    if method == 'PUT' and path.startswith('/api/studio/boards/'):
        return STUDIO_BOARD_BYTES + 1024
    return 24000


@app.get('/api/bootstrap')
def bootstrap(request: Request):
    # Never give the local pairing code to reverse proxies, remote hosts, or cross-origin pages.
    local = request.client and request.client.host in {'127.0.0.1', '::1', 'testclient'}
    forwarded = any(h in request.headers for h in ('forwarded', 'x-forwarded-for', 'x-forwarded-host', 'x-forwarded-proto', 'tailscale-user-login'))
    if not local or request.url.hostname not in {'127.0.0.1', 'localhost', 'testserver'} or forwarded or request.headers.get('x-local-bootstrap') != '1':
        raise HTTPException(403, 'Use the access code from your Mac')
    return {'token': TOKEN}


@app.get('/api/status')
def status():
    return {'root': str(library.root), 'index': library.status(), 'azure': foundry.state,
            'gateway': {**PROFILES[gateway_id()], 'state': foundry.state},
            'agent': AGENT if gateway_id() == 'foundry' else 'Local agent runtime',
            'remote_url': f'https://{REMOTE}' if REMOTE else None,
            'microsoft365': microsoft365.status()}


@app.get('/api/gateways')
def gateway_catalog():
    return {'active': gateway_id(), 'gateways': list(PROFILES.values())}


class GatewaySelection(BaseModel):
    gateway: Literal['foundry', 'worldbank']


@app.post('/api/gateways/select')
def select_gateway(body: GatewaySelection):
    global foundry
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Wait for the current task before switching gateways.')
    try:
        if foundry.state.get('pending') or any(t['status'] in {'queued', 'running', 'stopping'} for t in task_store().list()):
            raise HTTPException(409, 'Finish or stop queued tasks and sign-in before switching gateways.')
        foundry = gateways.select(body.gateway)
        previews.clear()
        return gateway_catalog()
    except (ValueError, OSError):
        raise HTTPException(409, 'The gateway selection could not be saved.') from None
    finally:
        chat_lock.release()


@app.get('/api/models')
def models():
    return foundry.model_catalog()


@app.get('/api/usage')
def usage_status():
    billing = billing_service().status() if gateway_id() == 'foundry' else {
        'supported': False, 'notice': 'MyFactory billing and credit balances are not exposed by this integration.'}
    return {'local': usage_ledger().summary(), 'billing': billing}


class BillingSettings(BaseModel):
    subscription_id: str = Field(max_length=36)


class ManualCreditBalance(BaseModel):
    remaining: Decimal = Field(ge=0, le=10**15, allow_inf_nan=False)
    used: Decimal | None = Field(default=None, ge=0, le=10**15, allow_inf_nan=False)
    currency: str = Field(pattern=r'^[A-Z]{3}$')
    as_of: datetime
    source: Literal['azure_portal', 'sponsorship']

    @field_validator('as_of')
    @classmethod
    def observed_in_past(cls, value):
        if value.tzinfo is None or value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError('Use an observation time with a timezone, not in the future.')
        return value


def billing_action(action, *args):
    if gateway_id() != 'foundry':
        raise HTTPException(409, 'Azure billing is available only with the Foundry gateway selected.')
    try:
        return action(*args)
    except BillingError as error:
        raise HTTPException(409, str(error)) from error
    except OSError:
        raise HTTPException(503, 'Local billing records could not be saved. Check storage permissions.') from None


@app.post('/api/billing/refresh')
def refresh_billing():
    return billing_action(billing_service().refresh)


@app.post('/api/billing/settings')
def configure_billing(body: BillingSettings):
    return billing_action(billing_service().configure, body.subscription_id)


@app.post('/api/billing/manual')
def record_credit_balance(body: ManualCreditBalance):
    return billing_action(billing_service().record_manual, body.remaining, body.used,
                          body.currency, body.as_of.isoformat(), body.source)


@app.get('/api/connectors')
def connectors():
    if not (STATE/'connectors.json').exists():
        return {'connectors':[],'notice':'No remote connectors configured.'}
    try:
        return {'connectors':[{'id':c.prefix,'url':c.url} for c in load_connectors(STATE/'connectors.json').values()]}
    except ValueError:
        raise HTTPException(400,'Connector configuration is invalid. Check the local connectors.json file.') from None


@app.post('/api/models/refresh')
def refresh_models():
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Wait for the current response before refreshing models.')
    try:
        return foundry.model_catalog(refresh=True)
    except RuntimeError as error:
        raise HTTPException(409, str(error)) from error
    finally:
        chat_lock.release()


def workspace_registry():
    return WorkspaceRegistry(STATE, library.root, BASE)


def require_index_access():
    registry = workspace_registry()
    for entry in registry.entries():
        try:
            if library.root.is_relative_to(registry.validate(entry['path'])):
                return
        except (OSError, ValueError):
            continue
    raise HTTPException(403, 'The indexed folder is no longer allowed.')


class FolderGrant(BaseModel):
    path: str = Field(min_length=1, max_length=2000)


@app.get('/api/workspaces')
def list_workspaces():
    return {'folders': workspace_registry().entries(), 'home': str(Path.home()),
            'shortcuts': workspace_registry().shortcuts()}


@app.get('/api/folders/browse')
def browse_folders(path: str = '~', offset: int = 0):
    try:
        return workspace_registry().browse(path, offset)
    except (ValueError, OSError) as error:
        raise HTTPException(400, str(error)) from error


def change_workspace(action):
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Wait for the current response before changing folder access.')
    try:
        return action()
    except (ValueError, OSError) as error:
        raise HTTPException(400, str(error)) from error
    finally:
        chat_lock.release()


@app.post('/api/workspaces')
def allow_workspace(body: FolderGrant):
    return change_workspace(lambda: workspace_registry().add(body.path))


@app.post('/api/workspaces/{workspace_id}/revoke')
def revoke_workspace(workspace_id: str):
    return change_workspace(lambda: (workspace_registry().revoke(workspace_id), {'revoked': True})[1])


@app.post('/api/index')
def start_index():
    require_index_access()
    threading.Thread(target=library.index, daemon=True).start()
    return {'started': True}


@app.get('/api/files')
def files():
    require_index_access()
    return library.files()


@app.post('/api/index/stop')
def stop_index():
    library.stop.set()
    return {'stopping': True}


class Connect(BaseModel):
    mode: str = 'device'


class CloudDocument(BaseModel):
    url: str = Field(min_length=1, max_length=4000)


@app.post('/api/m365/connect')
def connect_m365():
    def start():
        if microsoft365.state.get('pending'):
            raise ValueError('A Microsoft 365 sign-in is already running.')
        m365_settings()
        microsoft365.state.update(pending=True)
        threading.Thread(target=microsoft365.connect, daemon=True).start()
        return {'started': True}
    return change_workspace(start)


@app.post('/api/m365/disconnect')
def disconnect_m365():
    return change_workspace(lambda: (microsoft365.disconnect(), {'disconnected': True})[1])


@app.post('/api/m365/documents')
def allow_cloud_document(body: CloudDocument):
    try:
        return change_workspace(lambda: microsoft365.add_document(body.url))
    except RuntimeError as error:
        raise HTTPException(400, str(error)) from error


@app.post('/api/m365/documents/{document_id}/revoke')
def revoke_cloud_document(document_id: str):
    return change_workspace(lambda: (microsoft365.revoke(document_id), {'revoked': True})[1])


@app.post('/api/connect')
def connect(body: Connect):
    if body.mode not in PROFILES[gateway_id()]['modes']:
        raise HTTPException(400, 'Unknown sign-in mode')
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Wait for the current task before reconnecting.')
    try:
        if foundry.state.get('pending') or any(t['status'] in {'queued', 'running', 'stopping'} for t in task_store().list()):
            raise HTTPException(409, 'Wait for tasks or sign-in to finish before reconnecting.')
        foundry.state.update(connected=False, pending=True)
        threading.Thread(target=foundry.connect, args=(body.mode,), daemon=True).start()
    finally:
        chat_lock.release()
    return {'started': True}


class Search(BaseModel):
    question: str = Field(min_length=1, max_length=4000)


@app.post('/api/preview')
def preview(body: Search):
    require_index_access()
    selected_gateway = gateway_id()
    sources = library.search(body.question)
    key = secrets.token_urlsafe(20)
    with preview_lock:
        for k in list(previews):
            if previews[k]['expires'] < time.monotonic():
                del previews[k]
        if len(previews) >= 100:
            previews.pop(next(iter(previews)))
        previews[key] = {'question': body.question, 'sources': sources, 'expires': time.monotonic() + 600,
                         'gateway': selected_gateway}
    return {'preview_id': key, 'sources': sources}


class Ask(BaseModel):
    preview_id: str = Field(max_length=100)
    selected: list[int] = Field(max_length=6)
    chat_id: str | None = Field(default=None, max_length=100)


class Chat(BaseModel):
    gateway: Literal['worldbank'] = 'worldbank'
    question: str = Field(min_length=1)
    chat_id: str | None = Field(default=None, max_length=100)
    files_enabled: bool = True
    write_mode: Literal['ask', 'auto', 'read_only'] = 'ask'
    workspace: str = Field(default='.', min_length=1, max_length=2000)
    gld_enabled: bool = False
    workspace_ids: list[str] | None = None
    model: str | None = Field(default=None, min_length=1, max_length=200)
    folder_mode: Literal['selected', 'auto'] = 'selected'
    recall_enabled: bool = False
    visuals_enabled: bool = False
    m365_enabled: bool = False
    m365_read_only: bool = False
    execution_enabled: bool = False
    host_execution_enabled: bool = False
    subagents_enabled: bool = False
    attachment_ids: list[str] = Field(default_factory=list)
    connector_ids: list[str] = Field(default_factory=list)
    browser_enabled: bool = False
    browser_mode: Literal['isolated', 'chrome'] = 'isolated'
    artifact_helpers_enabled: bool = False
    task_minutes: int = Field(default=0, ge=0)
    task_tool_calls: int = Field(default=0, ge=0)


class Decision(BaseModel):
    approved: bool


@app.get('/api/browser')
def browser_status(chat_id: str | None = None, mode: Literal['isolated', 'chrome'] = 'isolated'):
    return browser_registry().status(chat_id, mode)


class CloseBrowser(BaseModel):
    chat_id: str = Field(min_length=1, max_length=100)


class ConnectBrowser(CloseBrowser):
    mode: Literal['isolated', 'chrome'] = 'chrome'


@app.post('/api/browser/connect')
def connect_browser(body: ConnectBrowser):
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Stop the running task before connecting Chrome.')
    try:
        if body.chat_id not in read_chats():
            raise HTTPException(404, 'Start or select a conversation before connecting Chrome.')
        status = runtime_status(BASE)
        if not status['installed']:
            raise HTTPException(409, status['message'])
        return browser_registry().connect(body.chat_id, body.mode)
    except BrowserError as error:
        raise HTTPException(409, str(error)) from error
    finally:
        chat_lock.release()


@app.post('/api/browser/close')
def close_browser(body: CloseBrowser):
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Stop the running task before closing its browser.')
    try:
        browser_registry().close(body.chat_id)
        return {'closed': True}
    finally:
        chat_lock.release()


@app.get('/api/approvals')
def pending_approvals():
    return approvals.list()


@app.post('/api/approvals/{approval_id}')
def decide_approval(approval_id: str, body: Decision):
    try:
        approvals.decide(approval_id, body.approved)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error
    return {'recorded': True}


@app.post('/api/chat')
def direct_chat(body: Chat):
    return run_chat(body)


class ResearchAccess(BaseModel):
    files_enabled: bool = True
    folder_mode: Literal['selected', 'auto'] = 'selected'
    workspace_ids: list[str] = Field(default_factory=lambda: ['downloads'])
    workspace: str = Field(default='.', min_length=1, max_length=2000)
    offset: int = Field(default=0, ge=0, le=1000000)


@app.post('/api/chats/{chat_id}/research')
def inspect_research(chat_id: str, body: ResearchAccess):
    if chat_id not in read_chats():
        raise HTTPException(404, 'Conversation not found.')
    if not body.files_enabled:
        return {'observations': [], 'searches': [], 'model_notes': None, 'notice': 'File access is off.'}
    try:
        scopes = (workspace_registry().automatic() if body.folder_mode == 'auto' else
                  workspace_registry().selected(body.workspace_ids, body.workspace))
        workspace = MultiWorkspaceTools(scopes, BASE, STATE, mode='read_only')
        return ResearchNotebookTools(workspace, STATE, chat_id).read_research_notebook(offset=body.offset)
    except (ValueError, OSError) as error:
        raise HTTPException(400, str(error)) from error


def run_chat(body: Chat, control=None):
    if body.gateway != gateway_id():
        raise HTTPException(409, 'The selected gateway changed. Refresh the connection before sending this message.')
    if not foundry.state['connected']:
        raise HTTPException(409, 'Open Connection and connect using application credentials or Microsoft sign-in.')
    key = (control.data.get('chat_id') if control else None) or body.chat_id or secrets.token_urlsafe(16)
    if not chat_lock.acquire_chat(key):
        raise HTTPException(409, 'This conversation is still running, or connection settings are changing.')
    runtime = foundry.for_turn() if hasattr(foundry, 'for_turn') else foundry
    execution = None
    attachment_tools = None
    connector_tools = None
    try:
        if body.gateway != gateway_id():
            raise HTTPException(409, 'The gateway changed before this turn started. Refresh and try again.')
        records = read_chats()
        if control:
            if quarantine_legacy_task(control.data, records):
                control.save()
                raise HTTPException(409, LEGACY_TASK_NOTICE)
            control.data['recall_version'] = RECALL_VERSION
        pending_new = bool(control and control.data.get('config',{}).get('_new_chat') and not control.data.get('started_chat'))
        if body.chat_id and body.chat_id not in records and not pending_new:
            raise HTTPException(404, 'Conversation not found')
        if body.browser_enabled and not runtime_status(BASE)['installed']:
            raise HTTPException(409, runtime_status(BASE)['message'])
        if not body.browser_enabled:
            browser_registry().close(key)
        record = records.setdefault(key, {'title': body.question[:70], 'conversation': None, 'messages': [], 'gateway': gateway_id()})
        require_chat_gateway(record)
        if control and control.data.get('config', {}).get('_gateway', 'foundry') != gateway_id():
            raise HTTPException(409, 'This task belongs to another gateway. Switch back before resuming.')
        if not record['messages']:
            record['title'] = body.question[:70]
        resuming = bool(control and control.data.get('started_chat'))
        if resuming and record.get('active_task_id') != control.data['id']:
            raise HTTPException(409, 'This conversation changed after the task stopped. Start a new message to continue safely.')
        if resuming and any(m.get('task_id') == control.data['id'] and m['role'] == 'assistant' for m in record['messages']):
            return {'chat_id': key, 'messages': record['messages'], 'context': context_status(record.get('working_context', {}))}
        previous_model = next((m.get('model') for m in reversed(record['messages']) if m['role'] == 'assistant'), None)
        try:
            routing = runtime.choose_model(body.model, body.question, previous_model)
            selected_model = routing['model']
        except ValueError as error:
            raise HTTPException(400, str(error)) from error
        try:
            if not body.files_enabled:
                scopes = []
            elif body.folder_mode == 'auto':
                scopes = workspace_registry().automatic()
            else:
                scopes = workspace_registry().selected(body.workspace_ids if body.workspace_ids is not None else ['downloads'], body.workspace)
        except (ValueError, OSError) as error:
            raise HTTPException(400, str(error)) from error
        task_approvals = TaskApprovals(approvals, control) if control else approvals
        scope_check = current_scope_checker(scopes, body.folder_mode)
        by_id = {scope['id']: encoded for scope, encoded in zip(scopes, scope_records(scopes))}
        tools = MultiWorkspaceTools(scopes, BASE, STATE, mode=body.write_mode, approvals=task_approvals,
                               gld_enabled=body.gld_enabled,
                               scope_check=lambda workspace: scope_check(by_id[workspace])) if body.files_enabled else None
        workspace_tools = tools
        verification = None
        if workspace_tools:
            from journal_tools import journal_tools
            tools = ToolBundle(tools, journal_tools(workspace_tools, STATE, control))
            tools = ToolBundle(tools, ResearchNotebookTools(workspace_tools, STATE, key, control))
            verification = MultiVerificationTools(workspace_tools, STATE / 'verification.sqlite3',
                control.data['id'] if control else secrets.token_hex(16),
                scope_check=lambda workspace: scope_check(by_id[workspace]))
            tools = ToolBundle(tools, verification)
        if body.attachment_ids:
            try:
                attachment_tools = AttachmentStore(STATE.resolve(), 'local-owner', key).build_tools(body.attachment_ids)
            except (ValueError,OSError) as error:
                raise HTTPException(400,'Attachment selection is unavailable. Select distinct files uploaded to this conversation.') from error
            tools = ToolBundle(tools, attachment_tools)
        cloud_scopes = []
        cloud_tools = None
        if body.m365_enabled:
            if not microsoft365.state['connected'] or not microsoft365.documents():
                raise HTTPException(409, 'Connect Microsoft 365 and allow a document, or turn off Microsoft 365 access.')
            cloud_scopes = sorted(e['id'] for e in microsoft365.documents())
            cloud_tools = MicrosoftTools(microsoft365, task_approvals, read_only=body.m365_read_only)
        try:
            extras = derived_scopes(key, body.attachment_ids, body.connector_ids, cloud_scopes, body.browser_enabled, body.browser_mode)
        except (ValueError,OSError) as error:
            raise HTTPException(400,'Connector selection or configuration is unavailable.') from error
        with history_lock:
            diary = conversation_diary()
        if body.recall_enabled:
            tools = ChatTools(tools, diary, gateway_records(records), scopes, key, cloud_scopes)
        if body.visuals_enabled or cloud_tools:
            tools = ToolBundle(tools, cloud_tools, PresentationTools() if body.visuals_enabled else None)
        if body.host_execution_enabled:
            from host_tools import HostTools
            tools = ToolBundle(tools, HostTools(scopes[0]['path'] if scopes else Path.home(), STATE,
                                               mode=body.write_mode, approvals=task_approvals, control=control))
        if body.files_enabled and body.execution_enabled:
            from local_execution import ExecutionTools, ExecutionLimits
            execution = ExecutionTools(scopes, BASE, STATE, mode=body.write_mode,
                                       approvals=task_approvals, control=control,
                                       limits=ExecutionLimits(),
                                       **({'artifact_store': conversation_artifacts(key, scopes, body.folder_mode, extras),
                                           'artifact_scopes': scope_records(scopes),'extra_artifact_scopes':extras} if control else {}))
            if execution.available:
                tools = ToolBundle(tools, execution)
                if control:
                    with execution_lock:
                        execution_sessions[secrets.token_hex(16)] = {
                            'tools': execution, 'task_id': control.data['id'], 'created': time.monotonic()}
            else:
                notice = {'tool': 'local_execution_status', 'result': {'error': execution.unavailable_reason}}
                tools.events.append(notice)
                if control:
                    control.emit('execution_unavailable', {'label': execution.unavailable_reason})
        if body.files_enabled and body.subagents_enabled:
            tools = ToolBundle(tools, ResearchAgents(runtime, selected_model,
                lambda: MultiWorkspaceTools(scopes, BASE, STATE, mode='read_only', gld_enabled=body.gld_enabled), control))
        if body.files_enabled and body.execution_enabled and body.artifact_helpers_enabled and control and execution.available:
            helper_scopes = [{'id':s['id'],'path':s['path']} for s in scopes]
            def helper_provider(**kwargs):
                provider=copy.copy(runtime)
                provider.lock=threading.Lock()
                def close():
                    if getattr(provider,'claude',None) is not getattr(foundry,'claude',None) and provider.claude:
                        provider.claude.close()
                provider.close=close
                return provider
            def helper_execution(control, scopes, helper_id):
                worker = ExecutionTools(scopes,BASE,STATE,mode=body.write_mode,approvals=TaskApprovals(approvals,control),
                    control=control,limits=ExecutionLimits(),allow_publish=False,
                    artifact_store=conversation_artifacts(key,scopes,body.folder_mode,extras),
                    artifact_scopes=scope_records(scopes),extra_artifact_scopes=extras)
                restore_restrictions(worker,tool_restrictions(tools))
                return worker
            checker=current_scope_checker(scopes,body.folder_mode)
            tools=ToolBundle(tools,ArtifactTaskAgents(provider_factory=helper_provider,
                files_factory=lambda control,scopes,helper_id: MultiWorkspaceTools(scopes,BASE,STATE,mode='read_only'),
                execution_factory=helper_execution,model=selected_model,scopes=helper_scopes,control=control,
                scope_check=lambda selected: all(checker(s) for s in scope_records(selected))))
        if body.connector_ids:
            try:
                connector_tools=ConnectorTools(STATE/'connectors.json',body.connector_ids,approvals=task_approvals,control=control,
                                              reserved_names=[s['name'] for s in tools.schemas] if tools else [])
                connector_tools.list_tools()
            except (ValueError,OSError) as error:
                raise HTTPException(409,'Remote connector unavailable or discovery not approved.') from error
            tools=ToolBundle(tools,connector_tools)
        if body.browser_enabled:
            tools = ToolBundle(tools, BrowserTools(browser_registry(), key, task_approvals, control,
                read_only=bool(control and control.checkpoint.get('in_flight')), mode=body.browser_mode))
        attach_control(tools, control)
        if control:
            restore_restrictions(tools, control.checkpoint.get('restrictions', {}))
        # Permissions never come from a summary. Scope changes discard active context, not the archive.
        context = json.dumps({'runtime': 'local-context-v2', 'scopes': scopes,
                              'model': 'auto' if routing['mode'] == 'auto' else selected_model,
                              'folder_mode': body.folder_mode,
                              'recall': body.recall_enabled,
                              'cloud_scopes': cloud_scopes, 'm365_read_only': body.m365_read_only,
                              'attachment_ids': sorted(body.attachment_ids),
                              'connector_ids': sorted(body.connector_ids),
                              'connector_fingerprint': connector_fingerprint(body.connector_ids),
                              'browser_enabled': body.browser_enabled,
                              'browser_mode': body.browser_mode if body.browser_enabled else None,
                              'host_execution_enabled': body.host_execution_enabled,
                              'mode': body.write_mode, 'gld': body.gld_enabled}, sort_keys=True)
        try:
            previous_access = json.loads(record.get('context', 'null'))
        except (ValueError, TypeError):
            previous_access = None
        current_access = json.loads(context)
        current_access.pop('model', None)
        if resuming:
            previous_scope = dict(control.data.get('access', {}))
            fresh_scope = dict(current_access)
            previous_scope.setdefault('host_execution_enabled', False)
            if not fresh_scope['host_execution_enabled']:
                previous_scope['host_execution_enabled'] = False
            # Resume never reuses a prior write approval, and may be more restrictive.
            for access in (previous_scope, fresh_scope):
                access.pop('mode', None)
                access.pop('m365_read_only', None)
            if previous_scope != fresh_scope:
                raise HTTPException(409, 'Task access changed. Restore its selected folders or start a new request.')
        if isinstance(previous_access, dict):
            previous_access.pop('model', None)
        # Model changes can reuse text history; access-policy changes still reset it.
        if previous_access != current_access and not resuming:
            record['conversation'] = None
            record['working_context'] = {}
        elif record.get('context') != context:
            record['conversation'] = None
        record['context'] = context
        seed_branch_context(record,scopes,cloud_scopes)
        def remember(conversation):
            record['conversation'] = conversation
            write_chat(key, record)
        if not resuming:
            record['active_task_id'] = control.data['id'] if control else None
            record['messages'].append({'role': 'user', 'text': body.question, 'recall_version': RECALL_VERSION,
                                   'workspace': body.workspace, 'write_mode': body.write_mode,
                                   'files_enabled': body.files_enabled, 'gld_enabled': body.gld_enabled,
                                   'folders': scopes, 'model': selected_model, 'routing': routing,
                                   'folder_mode': body.folder_mode, 'recall_enabled': body.recall_enabled, 'at': utc_now()})
            record['messages'][-1]['cloud_scopes'] = cloud_scopes
            if body.browser_enabled:
                record['messages'][-1]['browser_access'] = key
            if body.attachment_ids:
                record['messages'][-1]['attachment_access'] = {'conversation_id':key,'attachment_ids':body.attachment_ids}
            if body.connector_ids:
                record['messages'][-1]['connector_ids'] = body.connector_ids
        if control:
            control.data.update(started_chat=True, access=current_access)
            record['active_task_id'] = control.data['id']
            control.set_chat(key)
            if tools and control.checkpoint.get('tool_events'):
                tools.events = list(control.checkpoint['tool_events'])
        write_chat(key, record)
        try:
            reply = runtime.chat(record['conversation'], body.question, tools, remember, model=selected_model,
                                 context_state=record.setdefault('working_context', {}), save_context=lambda: write_chat(key, record),
                                 **({'control': control} if control else {}))
        except TaskStopped:
            browser_registry().close(key)
            write_chat(key, record)
            raise
        except Exception as error:
            code = getattr(error, 'status_code', None)
            message = str(error) if isinstance(error, RuntimeError) else f'Model gateway request failed{f" (HTTP {code})" if code else ""}. Check model access, availability, and local-tool configuration.'
            record['messages'].append({'role': 'error', 'text': message, 'model': selected_model,
                                      'routing': routing, 'tool_events': tools.events if tools else [], 'at': utc_now()})
            write_chat(key, record)
            return JSONResponse({'detail': message, 'chat_id': key, 'messages': record['messages'],
                                 'context': context_status(record.get('working_context', {}))}, status_code=502)
        record['messages'].append({'role': 'assistant', 'text': reply, 'model': selected_model, 'routing': routing,
                                   'tool_events': tools.events if tools else [], 'at': utc_now(),
                                   'task_id': control.data['id'] if control else None,
                                   'context_usage': context_status(record['working_context'])['last_usage']})
        turn_access={'recall_version':RECALL_VERSION,'folders':scopes,'files_enabled':body.files_enabled,'cloud_scopes':cloud_scopes,
                     'connector_ids':body.connector_ids}
        if body.browser_enabled:
            turn_access['browser_access'] = key
        if body.attachment_ids:
            turn_access['attachment_access']={'conversation_id':key,'attachment_ids':body.attachment_ids}
        record['messages'][-1].update(copy.deepcopy(turn_access))
        if verification:
            checks = verification.inspect_verification()
            if any(result.get('objective') for result in checks['results'].values()):
                record['messages'][-1]['verification'] = checks
        if control:
            earlier = sum(1 for m in record['messages'] if m.get('steering_task') == control.data['id'])
            for guidance in control.data.get('steering_history', [])[earlier:]:
                record['messages'].insert(len(record['messages']) - 1, {
                    'role': 'user', 'text': guidance, 'steering_task': control.data['id'], 'at': utc_now(),
                    **copy.deepcopy(turn_access)})
        write_chat(key, record)
        with history_lock:
            diary.sync(gateway_records(), prune=True)
        return {'chat_id': key, 'messages': record['messages'], 'context': context_status(record['working_context'])}
    finally:
        if connector_tools:
            connector_tools.close()
        if attachment_tools:
            attachment_tools.close()
        if execution and not control:
            execution.close()
        if getattr(runtime, 'claude', None) is not getattr(foundry, 'claude', None) and getattr(runtime, 'claude', None):
            runtime.claude.close()
        chat_lock.release_chat(key)


def selected_access(body):
    scopes = [] if not body.files_enabled else (workspace_registry().automatic() if body.folder_mode == 'auto' else
        workspace_registry().selected(body.workspace_ids if body.workspace_ids is not None else ['downloads'], body.workspace))
    cloud = sorted(d['id'] for d in microsoft365.documents()) if body.m365_enabled else []
    return {'scopes':scopes, 'cloud':cloud, 'connectors':connector_fingerprint(body.connector_ids),
            'gateway': gateway_id(),
            'browser_enabled':body.browser_enabled, 'browser_mode':body.browser_mode if body.browser_enabled else None,
            'host_execution_enabled':body.host_execution_enabled}


@app.post('/api/tasks')
def start_task(body: Chat, enqueue: bool = False):
    if body.gateway != gateway_id():
        raise HTTPException(409, 'The selected gateway changed. Refresh before starting a task.')
    if not foundry.state['connected']:
        raise HTTPException(409, 'Connect the selected gateway before starting a task.')
    try:
        config = body.model_dump()
        config['_gateway'] = gateway_id()
        config['chat_id'] = body.chat_id or secrets.token_urlsafe(16)
        config['_new_chat'] = body.chat_id is None
        expected = selected_access(body)
        def run(control):
            if selected_access(body) != expected:
                raise ValueError('Folder or cloud access changed while queued. Review and resume this message.')
            return run_chat(body, control)
        return task_store().submit(config, run,
                                   {'minutes': body.task_minutes, 'tool_calls': body.task_tool_calls}, enqueue=enqueue)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@app.get('/api/tasks')
def tasks():
    return [t for t in task_store().list() if t.get('gateway', 'foundry') == gateway_id()]


@app.get('/api/tasks/{task_id}')
def task_details(task_id: str):
    try:
        store = task_store()
        return store.public(store.read(task_id))
    except ValueError as error:
        raise HTTPException(404, str(error)) from error


@app.get('/api/tasks/{task_id}/artifacts/{artifact_id}')
def download_task_artifact(task_id: str, artifact_id: str):
    resources = ExitStack()

    def streamed(metadata, source):
        from urllib.parse import quote
        def chunks():
            try:
                while block := source.read(1024 * 1024):
                    yield block
            finally:
                resources.close()
        return StreamingResponse(chunks(), media_type='application/octet-stream', headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(Path(metadata['path']).name, safe=''),
            'Content-Length': str(metadata['bytes']),
            'X-Content-Type-Options': 'nosniff'}, background=BackgroundTask(resources.close))

    try:
        task = task_store().read(task_id)
        if artifact_id.startswith('art_'):
            metadata, source = resources.enter_context(conversation_artifacts(task['chat_id']).open_artifact(artifact_id))
            if metadata['provenance'].get('task_id') != task_id:
                raise ValueError('Artifact belongs to a different task.')
            return streamed(metadata, source)
        with execution_lock:
            owners = [e['tools'] for e in execution_sessions.values() if e['task_id'] == task_id]
        for owner in owners:
            try:
                if callable(getattr(owner, 'open_artifact', None)):
                    metadata, source = resources.enter_context(owner.open_artifact(artifact_id, task_id=task_id))
                    return streamed(metadata, source)
                metadata, data = owner.read_artifact(artifact_id, task_id=task_id)
            except ValueError:
                continue
            from urllib.parse import quote
            name = Path(metadata['path']).name
            return Response(data, media_type='application/octet-stream', headers={
                'Content-Disposition': "attachment; filename*=UTF-8''" + quote(name, safe=''),
                'X-Content-Type-Options': 'nosniff'})
    except (ValueError, OSError, KeyError):
        pass
    resources.close()
    raise HTTPException(404, 'Generated file unavailable, changed, or its source folders are no longer allowed. Older temporary outputs may have expired.')


@app.get('/api/chats/{chat_id}/artifacts')
def list_chat_artifacts(chat_id: str):
    try:
        store = conversation_artifacts(chat_id)
        return {'artifacts': store.list_artifacts(), 'usage': store.usage()}
    except (ValueError, OSError) as error:
        raise HTTPException(404, 'Conversation artifacts unavailable for current folder access.') from error


@app.get('/api/chats/{chat_id}/artifacts/{artifact_id}/preview')
def preview_chat_artifact(chat_id: str, artifact_id: str, compare: str | None = None):
    from artifact_views import preview_artifact, diff_artifacts
    try:
        store = conversation_artifacts(chat_id)
        return diff_artifacts(store, compare, artifact_id) if compare else preview_artifact(store, artifact_id)
    except (ValueError, OSError) as error:
        raise HTTPException(404, 'Artifact unavailable for current access.') from error


@app.post('/api/chats/{chat_id}/artifacts/{artifact_id}/restore')
def restore_chat_artifact(chat_id: str, artifact_id: str):
    from artifact_views import restore_revision
    try:
        return restore_revision(conversation_artifacts(chat_id), artifact_id)
    except (ValueError, OSError) as error:
        raise HTTPException(409, 'Revision could not be restored; previous files are unchanged.') from error


@app.get('/api/tasks/{task_id}/events')
def task_events(task_id: str, after: int = 0):
    try:
        store = task_store()
        store.read(task_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error
    return StreamingResponse(store.events(task_id, after), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})


@app.post('/api/tasks/{task_id}/cancel')
def cancel_task(task_id: str):
    try:
        return task_store().cancel(task_id)
    except ValueError as error:
        raise HTTPException(404, str(error)) from error


class ResumeTask(BaseModel):
    task_minutes: int = Field(default=0, ge=0)
    task_tool_calls: int = Field(default=0, ge=0)
    write_mode: Literal['ask', 'read_only'] = 'ask'
    files_enabled: bool | None = None
    folder_mode: Literal['selected', 'auto'] | None = None
    workspace: str | None = Field(default=None, min_length=1, max_length=2000)
    workspace_ids: list[str] | None = None
    recall_enabled: bool | None = None
    m365_enabled: bool | None = None
    m365_read_only: bool | None = None
    execution_enabled: bool | None = None
    host_execution_enabled: bool | None = None
    subagents_enabled: bool | None = None
    attachment_ids: list[str] | None = None
    connector_ids: list[str] | None = None
    browser_enabled: bool | None = None
    browser_mode: Literal['isolated', 'chrome'] | None = None
    artifact_helpers_enabled: bool | None = None


class Steering(BaseModel):
    text: str = Field(min_length=1)


@app.post('/api/tasks/{task_id}/steer')
def steer_task(task_id: str, body: Steering):
    store = task_store()
    with store.lock:
        control = store.controls.get(task_id)
        if control is None:
            raise HTTPException(409, 'Task is no longer running.')
        try:
            control.steer(body.text)
        except ValueError as error:
            raise HTTPException(409, str(error)) from error
    return {'recorded': True}


@app.post('/api/tasks/{task_id}/resume')
def resume_task(task_id: str, body: ResumeTask):
    try:
        store = task_store()
        with store.lock:
            saved = store.read(task_id)
            if quarantine_legacy_task(saved, read_chats()):
                if task_id not in store.controls:
                    store._write(saved)
                raise HTTPException(409, LEGACY_TASK_NOTICE)
        config = saved['config']
        if config.get('_gateway', 'foundry') != gateway_id():
            raise HTTPException(409, 'Switch to this task\'s original gateway before resuming.')
        config.update(body.model_dump(exclude_none=True))
        config.update(task_minutes=body.task_minutes, task_tool_calls=body.task_tool_calls,
                      write_mode=body.write_mode, chat_id=saved.get('chat_id'))
        if saved.get('checkpoint', {}).get('in_flight'):
            config.update(write_mode='read_only', m365_read_only=True, execution_enabled=False, host_execution_enabled=False)
        chat = Chat(**config)
        return store.submit(config, lambda control: run_chat(chat, control),
                            {'minutes': body.task_minutes, 'tool_calls': body.task_tool_calls}, resume=task_id)
    except ValueError as error:
        raise HTTPException(409, str(error)) from error


@app.get('/api/chats')
def chats():
    # Atomic history replacement permits reads while a chat awaits an approval.
    return [{'id': k, 'title': v['title'], 'messages': v['messages'],
             'context': context_status(v.get('working_context', {}))} for k, v in gateway_records().items()][::-1]


@app.post('/api/chats/new')
def create_chat():
    key = secrets.token_urlsafe(16)
    if not chat_lock.acquire_chat(key):
        raise HTTPException(409, 'Wait for the connection settings to finish changing.')
    try:
        write_chat(key, {'title':'New conversation','conversation':None,'messages':[], 'gateway': gateway_id()})
        return {'chat_id':key}
    finally:
        chat_lock.release_chat(key)


class BranchRequest(BaseModel):
    through_index: int = Field(ge=0)


@app.post('/api/chats/{chat_id}/branch')
def branch_chat(chat_id: str, body: BranchRequest):
    if not chat_lock.acquire_chat(chat_id):
        raise HTTPException(409, 'Wait for this conversation to finish before branching.')
    try:
        records, key = read_chats(), secrets.token_urlsafe(16)
        if chat_id not in records:
            raise HTTPException(404, 'Conversation not found.')
        require_chat_gateway(records[chat_id])
        records[key] = branch_conversation(records[chat_id], body.through_index, owner_id='local-owner', source_chat_id=chat_id, new_chat_id=key)
        records[key]['gateway'] = gateway_id()
        records[key]['title'] = 'Branch: ' + str(records[key]['title'])[:65]
        write_chat(key, records[key])
        return {'chat_id':key,'messages':records[key]['messages']}
    except ValueError as error:
        raise HTTPException(400,str(error)) from error
    finally:
        chat_lock.release_chat(chat_id)


@app.get('/api/chats/{chat_id}/attachments')
def list_attachments(chat_id: str):
    if chat_id not in read_chats():
        raise HTTPException(404,'Conversation not found.')
    store = AttachmentStore(STATE.resolve(),'local-owner',chat_id)
    return {'attachments':store.list(),'usage':store.usage()}


@app.post('/api/chats/{chat_id}/attachments')
async def upload_attachment(chat_id: str, request: Request, filename: str):
    if chat_id not in read_chats():
        raise HTTPException(404,'Conversation not found.')
    try:
        with tempfile.TemporaryFile(mode='w+b', dir=STATE) as payload:
            async for chunk in request.stream():
                await run_in_threadpool(payload.write, chunk)
            payload.seek(0)
            return await run_in_threadpool(AttachmentStore(STATE.resolve(),'local-owner',chat_id).upload_stream,
                                          filename, payload)
    except (ValueError,OSError) as error:
        raise HTTPException(400,str(error)) from error


@app.get('/api/diary')
def diary_entries(q: str = '', date_from: str | None = None, date_to: str | None = None):
    try:
        return {'entries': conversation_diary().search(q, date_from, date_to, limit=50), 'timezone': TIMEZONE}
    except (ValueError, TypeError) as error:
        raise HTTPException(400, 'Invalid diary search or dates.') from error


@app.post('/api/ask')
def ask(body: Ask):
    require_index_access()
    if not foundry.state['connected']:
        raise HTTPException(409, 'Connect the selected gateway before sending a question.')
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Another response is still running.')
    try:
        with preview_lock:
            draft = previews.get(body.preview_id)
            if not draft or draft['expires'] < time.monotonic():
                raise HTTPException(409, 'Preview expired. Search again before sending.')
            if draft.get('gateway', 'foundry') != gateway_id():
                raise HTTPException(409, 'Gateway changed. Review these sources again before sending.')
            ids = {s['id'] for s in draft['sources']}
            if not set(body.selected).issubset(ids):
                raise HTTPException(400, 'Invalid source selection')
            previews.pop(body.preview_id)
        sources = [s for s in draft['sources'] if s['id'] in body.selected]
        # A refresh, edit, or removal invalidates reviewed snippets rather than sending stale data.
        current = library.search(draft['question'])
        for source in sources:
            if source not in current:
                raise HTTPException(409, 'A source changed. Refresh the index and review again.')
        records = read_chats()
        if body.chat_id and body.chat_id not in records:
            raise HTTPException(404, 'Conversation not found')
        key = body.chat_id or secrets.token_urlsafe(16)
        record = records.setdefault(key, {'title': draft['question'][:70], 'conversation': None, 'messages': [], 'gateway': gateway_id()})
        require_chat_gateway(record)
        excerpt_scope = hashlib.sha256(json.dumps([str(library.root),sources],sort_keys=True).encode()).hexdigest()
        if record.get('excerpt_scope') != excerpt_scope or record.get('context') is not None:
            record['conversation'] = None
        record['excerpt_scope'] = excerpt_scope
        record['active_task_id'] = None
        write_chats(records)

        def remember(conversation):
            record['conversation'] = conversation
            write_chats(records)

        try:
            reply = foundry.answer(record['conversation'], draft['question'], sources, remember)
        except RuntimeError as e:
            raise HTTPException(502, str(e)) from e
        except Exception as e:
            status_code = getattr(e, 'status_code', None)
            raise HTTPException(502, f'Model gateway request failed{f" (HTTP {status_code})" if status_code else ""}. Check project access, model availability, and tool_choice=none support. No automatic retry was made.') from e
        record['context'] = None
        record['messages'].extend([{'role': 'user', 'text': draft['question'], 'at': utc_now(),
                                    'recall_version': RECALL_VERSION,
                                    'folders': [{'path': str(library.root)}] if sources else [], 'files_enabled': bool(sources)},
                                   {'role': 'assistant', 'text': reply, 'sources': sources, 'at': utc_now(),
                                    'recall_version': RECALL_VERSION,
                                    'folders': [{'path': str(library.root)}] if sources else [], 'files_enabled': bool(sources)}])
        write_chats(records)
        return {'chat_id': key, 'messages': record['messages']}
    finally:
        chat_lock.release()


# Schema Studio. The page defines and runs the board tools. Folder Chat runs the model calls
# through the selected gateway and its runtime, with no chat record, diary or local tools.

def studio_gateway():
    profile = PROFILES[gateway_id()]
    return {'id': profile['id'], 'label': profile['label']}


def studio_connected(runtime):
    return bool(runtime.state.get('connected')) and getattr(runtime, 'client', None) is not None


async def studio_read(request, limit):
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise HTTPException(413, 'Request too large')
    return bytes(body)


async def studio_json(request, limit=24000, empty=None):
    body = await studio_read(request, limit)
    if not body and empty is not None:
        return empty
    try:
        return json.loads(body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise HTTPException(400, 'The request body is not valid JSON.') from None


def studio_turn(turn_id):
    turn = studio_turns.get(turn_id)
    if turn is None:
        raise HTTPException(404, 'The turn does not exist.')
    return turn


@app.get('/api/studio/status')
def studio_status():
    runtime = foundry
    return {'gateway': studio_gateway(), 'connected': studio_connected(runtime),
            'message': str(runtime.state.get('message', '')), 'model': getattr(runtime, 'model', None),
            'busy': chat_lock.locked(), 'boards_dir': str(studio_boards.directory),
            'limits': {'max_tool_calls': studio_chat.MAX_TOOL_CALLS,
                       'tool_result_bytes': studio_chat.TOOL_RESULT_BYTES, 'board_bytes': STUDIO_BOARD_BYTES}}


@app.post('/api/studio/turns')
async def start_studio_turn(request: Request):
    body = await studio_json(request, 1048576)
    try:
        turn = studio_chat.parse_turn(body)
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return await run_in_threadpool(begin_studio_turn, turn)


def begin_studio_turn(turn):
    runtime = foundry
    if turn['gateway'] != gateway_id():
        raise HTTPException(409, 'The selected gateway changed. Reload Schema Studio.')
    if not studio_connected(runtime) or not getattr(runtime, 'model', None):
        raise HTTPException(409, 'Connect the gateway in Folder Chat first.')
    if not chat_lock.acquire(blocking=False):
        raise HTTPException(409, 'Another answer is running in Folder Chat. Try again when it is done.')
    try:
        # A gateway switch needs chat_lock. Under the lock, the runtime cannot change.
        if runtime is not foundry or turn['gateway'] != gateway_id():
            raise HTTPException(409, 'The selected gateway changed. Reload Schema Studio.')
        gateway = studio_gateway()
        started = studio_turns.start(runtime, gateway, turn, chat_lock.release)
    except BaseException:
        chat_lock.release()
        raise
    return {'turn_id': started.id, 'gateway': gateway, 'model': started.model}


@app.get('/api/studio/turns/{turn_id}/events')
def studio_turn_events(turn_id: str, after: str = '0'):
    turn = studio_turn(turn_id)
    if not after.isdigit() or len(after) > 12:
        raise HTTPException(400, 'Give after as a whole number.')
    return StreamingResponse(turn.events(), media_type='text/event-stream', headers={'X-Accel-Buffering': 'no'})


@app.post('/api/studio/turns/{turn_id}/tool-results')
async def studio_tool_result(turn_id: str, request: Request):
    turn = studio_turn(turn_id)
    body = await studio_json(request, 40000)
    if (not isinstance(body, dict) or not isinstance(body.get('id'), str) or not isinstance(body.get('ok'), bool)
            or not isinstance(body.get('output'), str) or len(body['output']) > studio_chat.TOOL_OUTPUT_CHARS):
        raise HTTPException(400, 'Give id, ok and output, with an output of at most 24576 characters.')
    try:
        turn.post_result(body['id'], body['ok'], body['output'])
    except LookupError as error:
        raise HTTPException(409, str(error)) from None
    return {'accepted': True}


@app.post('/api/studio/turns/{turn_id}/cancel')
async def cancel_studio_turn(turn_id: str, request: Request):
    turn = studio_turn(turn_id)
    body = await studio_json(request, empty={})
    reason = body.get('reason') if isinstance(body, dict) else ''
    if reason is not None and (not isinstance(reason, str) or len(reason) > 300):
        raise HTTPException(400, 'Give the reason as text of at most 300 characters, or null.')
    return {'status': await run_in_threadpool(stop_studio_turn, turn, (reason or '').strip() or None)}


def stop_studio_turn(turn, reason):
    turn.cancel(reason)
    with turn.condition:
        turn.condition.wait_for(lambda: turn.status in studio_chat.FINAL, timeout=5)
        return turn.status


def studio_board_action(action, *args):
    try:
        return action(*args)
    except BoardError as error:
        raise HTTPException(error.status, error.detail) from None
    except OSError:
        raise HTTPException(500, 'Folder Chat could not use the board folder.') from None


@app.get('/api/studio/boards')
def list_studio_boards():
    return studio_board_action(studio_boards.list)


@app.get('/api/studio/boards/{file:path}')
def read_studio_board(file: str):
    return Response(content=studio_board_action(studio_boards.read, file), media_type='application/json')


@app.put('/api/studio/boards/{file:path}')
async def write_studio_board(file: str, request: Request):
    studio_board_action(studio_board_name, file)
    body = await studio_read(request, STUDIO_BOARD_BYTES + 1024)
    if len(body) > STUDIO_BOARD_BYTES:
        raise HTTPException(413, 'The board file is larger than 4 MiB.')
    return await run_in_threadpool(studio_board_action, studio_boards.write, file, body)


@app.get('/studio')
def studio():
    try:
        source = STUDIO_PAGE.read_text(encoding='utf-8')
    except FileNotFoundError:
        return PlainTextResponse(studio_page.MISSING, status_code=404)
    except (OSError, UnicodeDecodeError):
        return PlainTextResponse(studio_page.DAMAGED, status_code=500)
    nonce = secrets.token_urlsafe(16)
    try:
        html = studio_page.document(source, nonce)
    except ValueError:
        return PlainTextResponse(studio_page.DAMAGED, status_code=500)
    return HTMLResponse(html, headers={'Content-Security-Policy': studio_page.csp(nonce)})


@app.get('/')
def home():
    return FileResponse(BASE / 'static' / 'index.html')


app.mount('/static', StaticFiles(directory=BASE / 'static'), name='static')


if __name__ == '__main__':
    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=int(setting('PORT', '8765')), proxy_headers=False, access_log=False)
