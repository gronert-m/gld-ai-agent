const $ = id => document.getElementById(id);
let token = sessionStorage.getItem('folder-chat-token') || '', chatId = null, busy = false, currentMessages = [];
let approvalId = null, pollingApproval = false;
let allowedFolders = [], selectedFolders = new Set(['downloads']), proposedFolder = '';
let availableModels = [], azureReady = false, browserPage = null, browserRequest = 0;
let activeGateway = 'foundry', gatewayLabel = 'Azure Foundry', switchingGateway = false;
let currentContext = {}, diaryRequest = 0;
let cloudReady = false;
let activeTask = null, taskStream = null, taskMessages = [], taskRequest = 0;
let selectedAttachments = new Set();
let selectedConnectors = new Set();
let managedBrowserState = null, managedBrowserChat = null, managedBrowserRequest = 0, browserClosing = false, browserConnecting = false;
$('browser-enabled').checked = false;
$('browser-mode').value = 'isolated';
const isolatedBrowserConsent = $('browser-consent').textContent;
$('artifact-helpers-enabled').checked=localStorage.getItem('folder-chat-artifact-helpers')==='true';
$('artifact-helpers-enabled').onchange=()=>localStorage.setItem('folder-chat-artifact-helpers',String($('artifact-helpers-enabled').checked));
async function loadConnectors(){
  const result=await api('connectors');$('connector-list').replaceChildren();$('connector-status').textContent=result.notice||'';
  for(const connector of result.connectors){const label=el('label',undefined,'file-toggle'),input=el('input');input.type='checkbox';input.checked=selectedConnectors.has(connector.id);input.disabled=busy;
    input.onchange=()=>{if(input.checked)selectedConnectors.add(connector.id);else selectedConnectors.delete(connector.id);};label.append(input,document.createTextNode(connector.id+' · '+connector.url));$('connector-list').append(label);}
}
$('files-enabled').checked = localStorage.getItem('folder-chat-files') !== 'false';
$('execution-enabled').checked = localStorage.getItem('folder-chat-execution') !== 'false';
$('host-execution-enabled').checked = false;
$('host-execution-enabled').onchange = () => {
  if ($('host-execution-enabled').checked) {
    $('host-execution-enabled').checked = false;
    showDialog('host-execution-confirm');
  }
  scopeSummary();
};
$('host-execution-cancel').onclick = () => $('host-execution-confirm').close();
$('host-execution-accept').onclick = () => {
  if (busy) return;
  $('host-execution-enabled').checked = true;
  if ($('write-mode').value === 'auto') $('write-mode').value = 'ask';
  $('host-execution-confirm').close(); scopeSummary();
};
$('subagents-enabled').checked = localStorage.getItem('folder-chat-subagents') !== 'false';
for (const [id,key] of [['execution-enabled','execution'],['subagents-enabled','subagents']]) $(id).onchange = () => localStorage.setItem('folder-chat-' + key, String($(id).checked));
$('m365-enabled').checked = localStorage.getItem('folder-chat-m365') === 'true';
$('m365-read-only').checked = localStorage.getItem('folder-chat-m365-readonly') === 'true';
$('m365-enabled').onchange = () => localStorage.setItem('folder-chat-m365', String($('m365-enabled').checked));
$('m365-read-only').onchange = () => localStorage.setItem('folder-chat-m365-readonly', String($('m365-read-only').checked));
$('recall-enabled').checked = localStorage.getItem('folder-chat-recall') !== 'false';
$('recall-enabled').onchange = () => localStorage.setItem('folder-chat-recall', String($('recall-enabled').checked));
try { const saved = JSON.parse(localStorage.getItem('folder-chat-folders')); if (Array.isArray(saved)) selectedFolders = new Set(saved.filter(id => typeof id === 'string')); } catch {}
if (localStorage.getItem('folder-chat-folder-mode') === 'auto') $('folder-mode').value = 'auto';
const icons = () => window.lucide?.createIcons();
const showError = message => { $('alert').textContent = message; $('alert').hidden = !message; };
function el(tag, text, cls) { const n = document.createElement(tag); if (text !== undefined) n.textContent = text; if (cls) n.className = cls; return n; }
async function api(path, data) {
  const response = await fetch('/api/' + path, {method: data === undefined ? 'GET' : 'POST', headers:{'Authorization':'Bearer ' + token, 'Content-Type':'application/json'}, ...(data === undefined ? {} : {body:JSON.stringify(data)})});
  const result = await response.json();
  if (!response.ok) { const error = new Error(typeof result.detail === 'string' ? result.detail : 'Request could not be completed.'); error.result = result; throw error; }
  return result;
}
function showDialog(id) { if (!$(id).open) $(id).showModal(); }
document.querySelectorAll('[data-close]').forEach(b => b.onclick = () => $(b.dataset.close).close());
const toolsButton = el('button'); toolsButton.type = 'button'; toolsButton.className = 'icon';
toolsButton.id = 'tools-button'; toolsButton.title = 'Workspace settings'; toolsButton.setAttribute('aria-label', toolsButton.title);
const toolsIcon = el('i'); toolsIcon.setAttribute('data-lucide', 'sliders-horizontal'); toolsButton.append(toolsIcon);
document.querySelector('.composer-actions').insertBefore(toolsButton, $('send'));
const contextButton = el('button'); contextButton.type = 'button'; contextButton.className = 'icon';
contextButton.id = 'context-button'; contextButton.title = 'Conversation context'; contextButton.setAttribute('aria-label', contextButton.title);
const contextIcon = el('i'); contextIcon.setAttribute('data-lucide', 'gauge'); contextButton.append(contextIcon);
document.querySelector('.composer-actions').insertBefore(contextButton, toolsButton);
const attachButton=el('button',undefined,'icon');attachButton.type='button';attachButton.id='attach-button';attachButton.title='Attachments';attachButton.setAttribute('aria-label','Attachments');
const attachIcon=el('i');attachIcon.dataset.lucide='paperclip';attachButton.append(attachIcon);document.querySelector('.composer-actions').insertBefore(attachButton,contextButton);
async function loadAttachments(){
  $('attachment-list').replaceChildren();
  if(!chatId)return;
  const data=await api(`chats/${encodeURIComponent(chatId)}/attachments`);
  for(const file of data.attachments){const label=el('label',undefined,'file-toggle'),checkbox=el('input');checkbox.type='checkbox';checkbox.checked=selectedAttachments.has(file.attachment_id);checkbox.disabled=busy;
    checkbox.onchange=()=>{if(checkbox.checked)selectedAttachments.add(file.attachment_id);else selectedAttachments.delete(file.attachment_id);};
    label.append(checkbox,document.createTextNode(file.filename||file.path||file.name||file.attachment_id));$('attachment-list').append(label);}
}
attachButton.onclick=async()=>{if(busy)return;try{if(!chatId){chatId=(await api('chats/new',{})).chat_id;localStorage.setItem('folder-chat-active',chatId);await loadChats();}showDialog('attachments-dialog');await loadAttachments();}catch(e){showError(e.message);}};
$('attachment-upload').onchange=async()=>{
  const input=$('attachment-upload');input.disabled=true;
  try{for(const file of input.files){const response=await fetch(`/api/chats/${encodeURIComponent(chatId)}/attachments?filename=${encodeURIComponent(file.name)}`,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/octet-stream'},body:file});
    const result=await response.json();if(!response.ok)throw new Error(result.detail||'Upload failed.');selectedAttachments.add(result.attachment_id);}
    input.value='';await loadAttachments();$('attachment-status').textContent='Uploaded locally. Selected for the next message.';
  }catch(e){$('attachment-status').textContent=e.message;}finally{input.disabled=false;}
};
contextButton.onclick = () => { renderContext(currentContext); showDialog('context-dialog'); };
function renderContext(value = {}) {
  currentContext = value;
  const usage = value.last_usage || {};
  $('context-details').replaceChildren();
  for (const [label, text] of [
    ['Working input (token estimate)', value.input_budget ? `${value.estimated_tokens == null ? 'Not yet measured' : value.estimated_tokens.toLocaleString()} / ${value.input_budget.toLocaleString()} tokens` : 'Available after the first response'],
    ['Model context window', value.context_window ? `${value.context_window.toLocaleString()} tokens` : 'Not verified for this model'],
    ['Automatic compaction', value.compact_at ? `At approximately ${value.compact_at.toLocaleString()} input tokens` : 'Enabled'],
    ['Last model call (actual)', usage.input_tokens == null ? 'No usage recorded' : `${usage.input_tokens.toLocaleString()} input / ${usage.output_tokens.toLocaleString()} output tokens`],
    ['Recent exchanges kept intact', value.retained_turns || 0], ['Original transcript', 'Preserved locally']]) {
    $('context-details').append(el('dt', label), el('dd', text));
  }
  contextButton.title = value.input_budget ? `Context: ${Math.round(100 * (value.estimated_tokens || 0) / value.input_budget)}% used` : 'Conversation context';
  $('context-summary').textContent = value.summary || 'No summary yet.';
  $('context-history').replaceChildren();
  for (const item of [...(value.compactions || [])].reverse()) {
    $('context-history').append(el('p', `${new Date(item.at).toLocaleString()} · ${item.turns_summarized} exchanges summarized`, 'muted'));
  }
  if (!$('context-history').children.length) $('context-history').append(el('p', 'None yet.', 'muted'));
}
async function openArchivedChat(id, turn) {
  if (busy) return;
  const chat = (await api('chats')).find(c => c.id === id);
  if (!chat) throw new Error('Original conversation is unavailable.');
  chatId = id; messages(chat.messages); renderContext(chat.context); showError('');
  $('diary-dialog').close(); $('sidebar').classList.remove('open'); await loadChats();
  if (Number.isInteger(turn)) $('messages').children[turn]?.scrollIntoView({block:'center', behavior:'instant'});
}
async function loadDiary() {
  const request = ++diaryRequest;
  const params = new URLSearchParams({q:$('diary-query').value.trim()});
  if ($('diary-from').value) params.set('date_from', $('diary-from').value);
  if ($('diary-to').value) params.set('date_to', $('diary-to').value);
  $('diary-status').textContent = 'Loading...';
  try {
    const result = await api('diary?' + params); if (request !== diaryRequest) return; $('diary-entries').replaceChildren();
    let day = '';
    for (const entry of result.entries) {
      const label = entry.day || 'Date unknown';
      if (label !== day) { $('diary-entries').append(el('h3', label)); day = label; }
      const article = el('article', undefined, 'diary-entry');
      const button = el('button', entry.title, 'diary-open'); button.disabled = busy; button.title = 'Open original conversation';
      button.onclick = () => openArchivedChat(entry.chat_id, entry.turn).catch(e => $('diary-status').textContent = e.message);
      article.append(button, el('pre', entry.body)); $('diary-entries').append(article);
    }
    $('diary-status').textContent = `${result.entries.length}${result.entries.length === 50 ? ' (first 50)' : ''} ${result.entries.length === 1 ? 'entry' : 'entries'} · ${result.timezone}`;
  } catch(e) { if (request === diaryRequest) $('diary-status').textContent = e.message; }
}
$('diary-button').onclick = () => { showDialog('diary-dialog'); $('sidebar').classList.remove('open'); loadDiary(); };
$('diary-search').onsubmit = e => { e.preventDefault(); loadDiary(); };

const usageState = {local:null, billing:null, reading:false, mutation:'', pendingScope:'', scopeUnverified:false, request:0, timer:null, error:'', manualMessage:'', manualError:false};
const usageMetrics = [['Calls','calls'], ['Input tokens','input_tokens'], ['Output tokens','output_tokens'], ['Cached input tokens','cached_input_tokens'], ['Unknown calls','unknown_calls']];
const usageList = value => Array.isArray(value) ? value.filter(item => item && typeof item === 'object') : [];
function usageNumber(value) {
  if (typeof value !== 'number' && (typeof value !== 'string' || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim()))) return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}
function usageCount(value) {
  const number = usageNumber(value);
  return number === null ? 'Not available' : number.toLocaleString(undefined, {maximumFractionDigits:0});
}
function usageMoney(value, currency) {
  const number = usageNumber(value), code = typeof currency === 'string' ? currency.trim().toUpperCase() : '';
  if (number === null || !/^[A-Z]{3}$/.test(code)) return 'Not available';
  const amount = number !== 0 && Math.abs(number) < 0.00000001 ? number.toExponential(6)
    : new Intl.NumberFormat(undefined, {minimumFractionDigits:2, maximumFractionDigits:8}).format(value);
  return `${code} ${amount}`;
}
function usageDate(value) {
  if (typeof value !== 'string' || !value.trim()) return 'Not available';
  const date = new Date(value);
  return Number.isFinite(date.getTime()) ? date.toISOString().replace('T',' ').replace(/\.\d{3}Z$/, ' UTC') : 'Not available';
}
function usageTable(id, title, columns, rows, empty) {
  const target = $(id); target.replaceChildren();
  if (!rows.length) { target.append(el('p', empty, 'muted')); return; }
  const scroll = el('div', undefined, 'usage-table-scroll');
  scroll.tabIndex = 0; scroll.setAttribute('role','region'); scroll.setAttribute('aria-label',title);
  const table = el('table', undefined, 'usage-table'), head = el('thead'), heading = el('tr'), body = el('tbody');
  const caption = el('caption', title, 'sr-only');
  for (const label of columns) { const cell = el('th',label); cell.setAttribute('scope','col'); heading.append(cell); }
  head.append(heading);
  for (const values of rows) {
    const row = el('tr');
    values.forEach((value, index) => { const cell = el(index ? 'td' : 'th',value); if (!index) cell.setAttribute('scope','row'); row.append(cell); });
    body.append(row);
  }
  table.append(caption,head,body); scroll.append(table); target.append(scroll);
}
function usageAmounts(target, values, key = 'amount') {
  const amounts = usageList(values), row = el('div', undefined, 'usage-amounts');
  for (const item of amounts) row.append(el('strong',usageMoney(item[key],item.currency)));
  target.append(amounts.length ? row : el('p','Not available. No amounts were returned.','muted'));
}
function usageSnapshot(id, snapshot, totals, updatedAt, stale) {
  const target = $(id), value = snapshot || {};
  const statusLabels = {ok:'Available', unavailable:'Unavailable', error:'Error', not_configured:'Not configured'};
  const label = statusLabels[value.status] || 'Unavailable';
  target.replaceChildren(el('p',`Status: ${label}. ${value.message || ''}`));
  target.append(el('p',`Snapshot updated: ${usageDate(updatedAt)}`, 'usage-meta'));
  if ((stale || value.status !== 'ok') && (updatedAt || usageList(totals).length)) {
    target.append(el('p','Previous snapshot may be stale. Amounts below are not a current verified balance or spend update.','usage-warning'));
  }
  usageAmounts(target, totals, id === 'usage-credits' ? 'remaining' : 'amount');
}
function usageScope(billing) {
  const id = billing?.settings?.subscription_id || '';
  const subscription = usageList(billing?.subscriptions).find(item => item.id === id);
  return id ? `${subscription?.name || 'Subscription'} (${id})` : 'Unassigned';
}
function resetUsageManualForm() {
  $('usage-manual-form').reset();
  const now = new Date();
  $('usage-as-of').value = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0,16);
}
function renderUsage() {
  const local = usageState.local || {};
  // An unreadable ledger returns placeholder zeroes without a tracking start.
  const localAvailable = typeof local.started_at === 'string' && Number.isFinite(new Date(local.started_at).getTime());
  $('usage-load-status').textContent = usageState.reading ? 'Loading...' : '';
  $('usage-load-status').hidden = !usageState.reading;
  $('usage-error').textContent = usageState.error ? `${usageState.error} Any previous snapshot shown below may be stale; check its update time.` : '';
  $('usage-error').hidden = !usageState.error;
  $('usage-local-dates').textContent = `Tracking started: ${usageDate(local.started_at)}. Updated: ${usageDate(local.updated_at)}.`;
  const metrics = value => usageMetrics.map(([,key]) => usageCount(localAvailable ? value?.[key] : null));
  usageTable('usage-local-totals','Local token usage',['Period',...usageMetrics.map(([label]) => label)],
    [['Since tracker installation',...metrics(local.totals)], ['This month (UTC)',...metrics(local.this_month)]], 'No local usage available.');
  $('usage-local-notice').textContent = local.notice || 'Unknown calls have missing or incomplete token usage; known tokens are included, but missing tokens are not assumed to be zero. Cached input tokens are part of input tokens, not added again.';
  $('usage-local-notice').className = usageState.local && !localAvailable ? 'usage-warning' : 'muted';
  if (usageState.local && (!localAvailable || String(local.notice || '').includes('Warning:'))) $('usage-method').open = true;
  usageTable('usage-models','Local usage by model',['Model',...usageMetrics.map(([label]) => label)],
    (localAvailable ? usageList(local.models) : []).map(model => [model.model || 'Unknown model',...metrics(model)]), localAvailable ? 'No model usage recorded.' : 'Local model usage is not available.');

  // A pending scope change must never label the previous subscription's amounts as the new one.
  const billing = usageState.mutation === 'settings'
    ? {settings:{subscription_id:usageState.pendingScope}, subscriptions:usageState.billing?.subscriptions}
    : usageState.billing || {};
  const supportsBilling = billing.supported !== false;
  $('usage-azure-cost').hidden = $('usage-azure-credits').hidden = !supportsBilling;
  $('gateway-billing-note').hidden = supportsBilling;
  $('gateway-billing-note').textContent = billing.notice || '';
  const subscriptions = usageList(billing.subscriptions), selected = billing.settings?.subscription_id || '';
  const selector = $('usage-subscription'); selector.replaceChildren();
  if (!selected) { const option = el('option','Select a subscription'); option.value = ''; option.disabled = true; selector.append(option); }
  for (const subscription of subscriptions) {
    if (typeof subscription.id !== 'string' || !subscription.id) continue;
    const option = el('option',`${subscription.name || subscription.id}${subscription.offer ? ' - ' + subscription.offer : ''}`);
    option.value = subscription.id; selector.append(option);
  }
  if (selected && !subscriptions.some(item => item.id === selected)) { const option = el('option',selected); option.value = selected; selector.append(option); }
  selector.value = selected;
  selector.disabled = !!usageState.mutation || !!billing.refreshing || !subscriptions.length;
  $('usage-subscription-status').textContent = subscriptions.length
    ? `Scope: ${selected ? usageScope(billing) : 'No subscription selected'}.`
    : 'No accessible subscriptions are cached. Refresh Azure to find accessible subscriptions, or ask your administrator for billing permissions. This does not mean there are no credits.';
  $('usage-refresh').disabled = !!usageState.mutation || (!!billing.refreshing && !usageState.error && !billing.error);
  $('usage-billing-status').textContent = usageState.mutation === 'settings' ? 'Saving...' : billing.refreshing || usageState.mutation === 'refresh' ? 'Refreshing Azure...' : billing.last_attempt ? `Last checked: ${usageDate(billing.last_attempt)}` : '';
  $('usage-billing-error').textContent = billing.error ? `Azure refresh error: ${billing.error} Previous snapshots may be stale.` : '';
  $('usage-billing-error').hidden = !billing.error;
  const cost = billing.cost || {}, foundry = cost.foundry || {}, credits = billing.credits || {}, stale = !!billing.error || !!usageState.error;
  usageSnapshot('usage-cost',cost,cost.totals,cost.updated_at,stale);
  $('usage-cost').prepend(el('p',`UTC period: ${usageDate(cost.period?.start)} to ${usageDate(cost.period?.end)}`, 'usage-meta'));
  const services = usageList(cost.services), daily = usageList(cost.daily), lots = usageList(credits.lots);
  $('usage-service-details').hidden = !services.length;
  usageTable('usage-services','Azure spend by service',['Service','Spend'],services.map(item => [item.service || 'Unnamed service',usageMoney(item.amount,item.currency)]),'No service amounts available.');
  $('usage-daily-details').hidden = !daily.length;
  usageTable('usage-daily','Daily Azure spend',['Date (UTC)','Spend'],daily.map(item => [usageDate(item.date),usageMoney(item.amount,item.currency)]),'No daily amounts available.');
  usageSnapshot('usage-foundry',foundry,foundry.totals,foundry.updated_at,stale);
  $('usage-foundry').prepend(el('p',`Resource: ${foundry.resource_name || 'Not available'}`, 'usage-meta'),
    el('p',`UTC period: ${usageDate(foundry.period?.start)} to ${usageDate(foundry.period?.end)}`, 'usage-meta'));
  $('usage-credit-scope').textContent = `API credit scope: ${credits.scope_label || 'Not available'}.`;
  usageSnapshot('usage-credits',credits,credits.balances,credits.updated_at,stale);
  $('usage-lot-details').hidden = !lots.length;
  usageTable('usage-lots','Azure credit lots',['Credit lot','Remaining','Original','Status','Expires (UTC)'],lots.map(item => [item.name || 'Unnamed lot',usageMoney(item.remaining,item.currency),usageMoney(item.original,item.currency),item.status || 'Not available',usageDate(item.expires_at)]),'No credit lots available.');
  $('usage-manual-scope').textContent = `Manual record scope: ${usageScope(billing)}. Up to 10 latest records for this scope.`;
  usageTable('usage-manual-history','Manually recorded portal balances',['As of (UTC)','Remaining','Used','Source','Recorded (UTC)'],usageList(billing.manual).slice(0,10).map(item => [usageDate(item.as_of),usageMoney(item.remaining,item.currency),item.used == null ? 'Not recorded' : usageMoney(item.used,item.currency),item.source === 'sponsorship' ? 'Sponsorship' : item.source === 'azure_portal' ? 'Azure portal' : 'Not available',usageDate(item.recorded_at)]),'No manually recorded balances for this scope.');
  $('usage-manual-fields').disabled = !!usageState.mutation || !!billing.refreshing || usageState.scopeUnverified || !usageState.billing;
  $('usage-manual-status').textContent = usageState.manualMessage;
  $('usage-manual-status').className = usageState.manualError ? 'usage-warning' : 'muted';
}
function stopUsagePolling() {
  if (usageState.timer !== null) clearTimeout(usageState.timer);
  usageState.timer = null;
}
function scheduleUsagePolling() {
  stopUsagePolling();
  if ($('usage-dialog').open && usageState.billing?.refreshing && !usageState.billing.error && !usageState.error && !usageState.mutation) {
    usageState.timer = setTimeout(() => { usageState.timer = null; return loadUsage(); }, 2000);
  }
}
function validateUsageBilling(billing) {
  if (!billing || typeof billing !== 'object' || typeof billing.settings?.subscription_id !== 'string') throw new Error('The billing response could not be verified.');
  return billing;
}
function acceptUsageBilling(billing) {
  const previousScope = usageState.billing?.settings?.subscription_id;
  usageState.billing = validateUsageBilling(billing);
  usageState.scopeUnverified = false;
  if (previousScope !== billing.settings.subscription_id) {
    resetUsageManualForm(); usageState.manualMessage = ''; usageState.manualError = false;
  }
}
async function loadUsage() {
  if (!$('usage-dialog').open || usageState.mutation) return;
  stopUsagePolling();
  const request = ++usageState.request;
  usageState.reading = true; renderUsage();
  try {
    const result = await api('usage');
    if (request !== usageState.request || !$('usage-dialog').open) return;
    validateUsageBilling(result.billing);
    usageState.local = result.local || null; acceptUsageBilling(result.billing); usageState.error = '';
  } catch (error) {
    if (request !== usageState.request || !$('usage-dialog').open) return;
    usageState.error = `Cached usage could not be loaded: ${error.message}`;
  } finally {
    if (request === usageState.request && $('usage-dialog').open) {
      usageState.reading = false; renderUsage(); scheduleUsagePolling();
    }
  }
}
async function mutateUsage(kind, path, payload, verify) {
  if (usageState.mutation) return false;
  stopUsagePolling(); ++usageState.request;
  usageState.reading = false; usageState.mutation = kind; usageState.error = '';
  usageState.pendingScope = kind === 'settings' ? payload.subscription_id : '';
  renderUsage();
  try {
    const billing = validateUsageBilling(await api(path,payload));
    if (verify) verify(billing);
    acceptUsageBilling(billing);
    return true;
  } catch (error) {
    // A lost mutation response can leave the server on a different scope than the visible snapshot.
    if (kind === 'settings' || kind === 'refresh') usageState.scopeUnverified = true;
    usageState.error = `${kind === 'manual' ? 'Portal record was not verified' : kind === 'settings' ? 'Subscription selection was not verified' : 'Azure refresh could not be started'}: ${error.message}`;
    return false;
  } finally {
    usageState.mutation = ''; usageState.pendingScope = ''; renderUsage(); scheduleUsagePolling();
  }
}
$('usage-button').onclick = () => {
  showDialog('usage-dialog'); $('sidebar').classList.remove('open');
  if (!$('usage-as-of').value) resetUsageManualForm();
  renderUsage(); return loadUsage();
};
$('usage-dialog').addEventListener('close', () => { stopUsagePolling(); ++usageState.request; usageState.reading = false; });
$('usage-dialog').addEventListener('cancel', stopUsagePolling);
$('usage-refresh').onclick = () => {
  if ((usageState.billing?.refreshing && !usageState.error && !usageState.billing.error) || usageState.mutation) return;
  return mutateUsage('refresh','billing/refresh',{});
};
$('usage-subscription').onchange = () => {
  const subscription_id = $('usage-subscription').value;
  if (!subscription_id || usageState.mutation || usageState.billing?.refreshing || subscription_id === usageState.billing?.settings?.subscription_id) return;
  return mutateUsage('settings','billing/settings',{subscription_id}, billing => {
    if (billing.settings.subscription_id !== subscription_id) throw new Error('The returned subscription did not match the selection.');
  });
};
function usageManualPayload() {
  const remaining = usageNumber($('usage-remaining').value), usedText = $('usage-used').value.trim();
  const used = usedText === '' ? null : usageNumber(usedText), currency = $('usage-currency').value.trim().toUpperCase();
  const asOf = new Date($('usage-as-of').value), source = $('usage-source').value;
  if (remaining === null || remaining < 0) throw new Error('Enter a remaining balance of zero or more.');
  if (usedText !== '' && (used === null || used < 0)) throw new Error('Used must be blank or a number of zero or more.');
  if (!/^[A-Z]{3}$/.test(currency)) throw new Error('Enter a three-letter currency code.');
  if (!Number.isFinite(asOf.getTime())) throw new Error('Enter a valid as-of date and time.');
  if (!['sponsorship','azure_portal'].includes(source)) throw new Error('Choose a portal source.');
  return {remaining,used,currency,as_of:asOf.toISOString(),source};
}
$('usage-manual-form').onsubmit = async event => {
  event.preventDefault();
  const scope = usageState.billing?.settings?.subscription_id;
  if (usageState.mutation || usageState.billing?.refreshing || usageState.scopeUnverified || !usageState.billing) return;
  usageState.manualMessage = ''; usageState.manualError = false;
  try {
    const payload = usageManualPayload(), previousIds = new Set(usageList(usageState.billing.manual).map(item => item.id));
    const saved = await mutateUsage('manual','billing/manual',payload,billing => {
      const record = usageList(billing.manual).find(item => item.id && !previousIds.has(item.id) && item.subscription_id === scope
        && usageNumber(item.remaining) === payload.remaining && (payload.used === null ? item.used === null : usageNumber(item.used) === payload.used)
        && item.currency === payload.currency && usageDate(item.as_of) === usageDate(payload.as_of) && item.source === payload.source);
      if (billing.settings.subscription_id !== scope) usageState.scopeUnverified = true;
      if (billing.settings.subscription_id !== scope || !record) throw new Error('No matching saved record was returned for this scope. Check the portal history before submitting again.');
    });
    if (saved) { resetUsageManualForm(); usageState.manualMessage = 'Portal balance recorded. This is not API-verified.'; }
    else { usageState.manualMessage = 'Not confirmed. Your entries have been kept; check the error above before trying again.'; usageState.manualError = true; }
  } catch (error) { usageState.manualMessage = error.message; usageState.manualError = true; }
  renderUsage();
};

function cloudStatus(data) {
  cloudReady = !!data.connected;
  $('m365-state').textContent = data.message; $('m365-account').textContent = data.account || '';
  $('m365-setup').hidden = data.configured;
  $('m365-signin').hidden = !(data.pending && data.code);
  $('m365-code').textContent = data.code || '';
  if (data.url) { try { const u = new URL(data.url); if (u.protocol === 'https:' && /(^|\.)microsoft\.com$|(^|\.)microsoftonline\.com$/.test(u.hostname)) $('m365-signin-link').href = u.href; } catch {} }
  $('m365-connect').disabled = busy || data.pending || !data.configured;
  $('m365-disconnect').disabled = busy || data.pending || !data.connected;
  for (const id of ['m365-url','m365-add','m365-read-only']) $(id).disabled = busy || !data.connected;
  $('m365-enabled').disabled = busy || (!data.connected && !$('m365-enabled').checked);
  $('m365-documents').replaceChildren();
  for (const doc of data.documents || []) {
    const row = el('div', undefined, 'folder-row'); const label = el('span'); label.append(el('strong',doc.name));
    const remove = el('button'); remove.className = 'icon'; remove.title = `Remove access to ${doc.name}`; remove.setAttribute('aria-label', remove.title); remove.disabled = busy;
    const icon = el('i'); icon.setAttribute('data-lucide','x'); remove.append(icon);
    remove.onclick = async () => { try { await api(`m365/documents/${encodeURIComponent(doc.id)}/revoke`,{}); await status(); } catch(e) { $('m365-error').textContent = e.message; } };
    row.append(label,remove); $('m365-documents').append(row);
  }
  if (!(data.documents || []).length) $('m365-documents').append(el('p','No documents selected.','muted'));
  icons();
}
$('m365-button').onclick = () => { showDialog('m365-dialog'); $('sidebar').classList.remove('open'); status().catch(e=>$('m365-error').textContent=e.message); };
$('m365-connect').onclick = async () => { $('m365-error').textContent=''; try { await api('m365/connect',{}); await status(); } catch(e) { $('m365-error').textContent=e.message; } };
$('m365-disconnect').onclick = async () => { try { await api('m365/disconnect',{}); $('m365-enabled').checked=false; $('m365-enabled').onchange(); await status(); } catch(e) { $('m365-error').textContent=e.message; } };
$('m365-add-form').onsubmit = async e => { e.preventDefault(); if(busy)return; $('m365-error').textContent=''; $('m365-add').disabled=true; try { await api('m365/documents',{url:$('m365-url').value.trim()}); $('m365-url').value=''; await status(); } catch(error) { $('m365-error').textContent=error.message; } finally { $('m365-add').disabled=busy||!cloudReady; } };
function currentBrowserState() {
  return managedBrowserChat === chatId && managedBrowserState?.mode === $('browser-mode').value ? managedBrowserState : null;
}
function canDisconnectBrowser(state) {
  return state && (state.active || ['connecting', 'connected'].includes(state.connection_state));
}
function renderBrowserStatus() {
  const state = currentBrowserState(), chrome = $('browser-mode').value === 'chrome';
  const connecting = state?.connection_state === 'connecting';
  const connected = state?.connection_state === 'connected';
  $('browser-enabled').disabled = busy || browserClosing || (state?.installed === false && !$('browser-enabled').checked);
  $('browser-mode').disabled = busy || browserClosing || browserConnecting;
  $('browser-connect').hidden = $('browser-install').hidden = !chrome;
  $('browser-connect-hint').hidden = !chrome || (!!chatId && $('browser-enabled').checked);
  $('browser-connect-hint').textContent = chatId ? 'Enable browser access to connect.' : 'Open a conversation to connect Chrome.';
  $('browser-connect').disabled = busy || browserClosing || browserConnecting || !chatId || !$('browser-enabled').checked || state?.installed === false || connecting || connected;
  $('browser-close').disabled = busy || browserClosing || !chatId || !canDisconnectBrowser(state);
  $('browser-close').title = chrome && (connecting || connected) ? "Disconnect this chat's Chrome session" : "Close this chat's browser session";
  $('browser-close').setAttribute('aria-label', $('browser-close').title);
  $('browser-consent').textContent = chrome
    ? 'Selected tab text goes to the selected gateway. Signed-in actions can affect your accounts. Use the official extension to approve the connection and choose a tab. Page-changing actions always require approval.'
    : isolatedBrowserConsent;
  const consent = $('browser-enabled').checked ? 'Enabled for this page.' : chrome ? (connected ? 'Enable Browser to use it in chat.' : 'Browser use in chat is off.') : 'Off for this page.';
  const connection = connecting ? 'Connecting. Approve and select a tab in the official extension.' + (busy ? ' Use Stop task to cancel.' : '')
    : state?.connection_state === 'error' ? 'Connection error.'
    : connected ? (chrome ? 'Chrome connected.' : 'Session active.')
    : state?.active ? 'Another browser mode has an active session.' : '';
  const routineMessage = state?.message === 'Playwright MCP ready. Separate browser; approvals required for actions.';
  const message = routineMessage ? '' : state?.message || (state ? (state.installed === false ? 'Browser setup required.' : connection ? '' : 'No active session.') : 'Checking browser status...');
  $('browser-status').textContent = browserClosing ? 'Closing browser session...' : (chrome ? [connection, consent, message] : [consent, connection, message]).filter(Boolean).join(' ');
}
async function loadBrowserStatus() {
  if (browserClosing || browserConnecting) return;
  const id = chatId, mode = $('browser-mode').value, request = ++managedBrowserRequest;
  renderBrowserStatus();
  try {
    const params = new URLSearchParams();
    if (id) params.set('chat_id', id);
    params.set('mode', mode);
    const state = await api('browser?' + params);
    if (request !== managedBrowserRequest || id !== chatId || mode !== $('browser-mode').value) return;
    managedBrowserChat = id; managedBrowserState = state;
  } catch(e) {
    if (request !== managedBrowserRequest || id !== chatId || mode !== $('browser-mode').value) return;
    managedBrowserState = {...currentBrowserState(), mode, message:'Browser status unavailable: ' + e.message}; managedBrowserChat = id;
  }
  renderBrowserStatus();
}
$('browser-enabled').onchange = () => { renderBrowserStatus(); return loadBrowserStatus(); };
$('browser-mode').onchange = () => {
  ++managedBrowserRequest; managedBrowserState = null; managedBrowserChat = null;
  renderBrowserStatus(); return loadBrowserStatus();
};
$('browser-connect').onclick = async () => {
  const stateBeforeConnect = currentBrowserState();
  if (busy || browserClosing || browserConnecting || !chatId || !$('browser-enabled').checked || $('browser-mode').value !== 'chrome' || stateBeforeConnect?.installed === false || ['connecting', 'connected'].includes(stateBeforeConnect?.connection_state)) return;
  const id = chatId, mode = 'chrome', request = ++managedBrowserRequest;
  browserConnecting = true; managedBrowserChat = id;
  managedBrowserState = {...stateBeforeConnect, mode, active:false, connection_state:'connecting', message:''};
  renderBrowserStatus();
  try {
    const state = await api('browser/connect', {chat_id:id, mode});
    if (request === managedBrowserRequest && id === chatId && mode === $('browser-mode').value) managedBrowserState = state;
  } catch(e) {
    if (request === managedBrowserRequest && id === chatId && mode === $('browser-mode').value) managedBrowserState = {...managedBrowserState, connection_state:'error', message:'Could not connect Chrome: ' + e.message};
  } finally { browserConnecting = false; renderBrowserStatus(); }
};
$('browser-close').onclick = async () => {
  const state = currentBrowserState();
  if (busy || browserClosing || !chatId || !canDisconnectBrowser(state)) return;
  const id = chatId, mode = $('browser-mode').value;
  browserClosing = true; ++managedBrowserRequest; $('browser-enabled').checked = false; renderBrowserStatus();
  try {
    await api('browser/close', {chat_id:id});
    if (id === chatId && mode === $('browser-mode').value) managedBrowserState = {...state, active:false, connection_state:'idle', message:mode === 'chrome' && state.connection_state !== 'idle' ? 'Chrome disconnected.' : 'Session closed.'};
  } catch(e) {
    if (id === chatId && mode === $('browser-mode').value) managedBrowserState = {...state, message:'Could not close browser session: ' + e.message};
  } finally { browserClosing = false; renderBrowserStatus(); }
};
toolsButton.onclick = $('folders-button').onclick = $('scope-summary').onclick = () => { showDialog('tool-settings'); loadFolders().catch(e => $('folder-error').textContent = e.message); loadBrowserStatus(); };
function selectionChanged() { localStorage.setItem('folder-chat-folders', JSON.stringify([...selectedFolders])); $('write-mode').value = 'ask'; scopeSummary(); }
async function loadFolders() {
  const data = await api('workspaces'); allowedFolders = data.folders;
  selectedFolders = new Set([...selectedFolders].filter(id => allowedFolders.some(f => f.id === id)));
  $('allowed-folders').replaceChildren();
  for (const folder of allowedFolders) {
    const row = el('div', undefined, 'folder-row'), label = el('label'), box = el('input');
    box.type = 'checkbox'; box.checked = selectedFolders.has(folder.id); box.disabled = busy || $('folder-mode').value === 'auto';
    box.setAttribute('aria-label', `Use ${folder.path}`);
    box.onchange = () => { box.checked ? selectedFolders.add(folder.id) : selectedFolders.delete(folder.id); selectionChanged(); };
    const text = el('span'); text.append(el('strong', folder.name), el('small', folder.path)); label.append(box, text);
    const remove = el('button'); remove.className = 'icon'; remove.title = `Remove access to ${folder.path}`; remove.setAttribute('aria-label', remove.title); remove.disabled = busy;
    const icon = el('i'); icon.setAttribute('data-lucide', 'x'); remove.append(icon);
    remove.onclick = async () => { try { await api(`workspaces/${encodeURIComponent(folder.id)}/revoke`, {}); selectedFolders.delete(folder.id); selectionChanged(); await loadFolders(); } catch(e) { $('folder-error').textContent = e.message; } };
    row.append(label, remove); $('allowed-folders').append(row);
  }
  if (!allowedFolders.length) $('allowed-folders').append(el('p', 'No folders allowed.', 'muted'));
  for (const id of ['folder-shortcuts', 'browser-shortcuts']) {
    $(id).replaceChildren();
    for (const shortcut of data.shortcuts || []) {
      const button = el('button', shortcut.name); button.type = 'button'; button.title = shortcut.path; button.disabled = busy;
      button.onclick = () => browseFolders(shortcut.path); $(id).append(button);
    }
  }
  scopeSummary(); icons();
}
function proposeFolder(path) { if (busy || !path) return; proposedFolder = path; $('folder-consent-path').textContent = path; showDialog('folder-consent'); }
$('folder-add').onclick = () => proposeFolder($('folder-add-path').value.trim());
$('browse-folders').onclick = () => browseFolders($('folder-add-path').value.trim() || '~');
async function browseFolders(path, offset=0) {
  if (busy) return;
  const request = ++browserRequest;
  showDialog('folder-browser'); $('browser-error').textContent = ''; $('choose-folder').disabled = true;
  $('folder-up').disabled = $('folder-go').disabled = $('folder-more').disabled = true;
  if (!offset) $('browser-folders').replaceChildren(el('p', 'Loading...', 'muted'));
  try {
    const data = await api(`folders/browse?path=${encodeURIComponent(path)}&offset=${offset}`);
    if (request !== browserRequest) return;
    browserPage = data; $('browse-path').value = data.path;
    if (!offset) $('browser-folders').replaceChildren();
    for (const directory of data.directories) {
      const button = el('button'); button.className = 'directory'; button.title = directory.path;
      const icon = el('i'); icon.setAttribute('data-lucide', 'folder'); button.append(icon, el('span', directory.name));
      button.onclick = () => browseFolders(directory.path); $('browser-folders').append(button);
    }
    if (!$('browser-folders').children.length) $('browser-folders').append(el('p', 'No subfolders.', 'muted'));
    $('folder-up').disabled = !data.parent; $('choose-folder').disabled = !data.can_allow;
    $('folder-more').hidden = data.next_offset === null; icons();
  } catch(e) {
    if (request !== browserRequest) return;
    browserPage = null; $('browser-error').textContent = e.message; $('browser-folders').replaceChildren(); $('folder-more').hidden = true;
  } finally { if (request === browserRequest) $('folder-go').disabled = $('folder-more').disabled = false; }
}
$('folder-navigation').onsubmit = event => { event.preventDefault(); browseFolders($('browse-path').value.trim()); };
$('folder-up').onclick = () => { if (browserPage?.parent) browseFolders(browserPage.parent); };
$('folder-more').onclick = () => { if (browserPage && browserPage.next_offset !== null) browseFolders(browserPage.path, browserPage.next_offset); };
$('choose-folder').onclick = () => { if (browserPage?.can_allow) proposeFolder(browserPage.path); };
$('folder-cancel').onclick = () => $('folder-consent').close();
$('folder-accept').onclick = async () => {
  $('folder-accept').disabled = true; $('folder-error').textContent = '';
  try { const entry = await api('workspaces', {path:proposedFolder}); selectedFolders.add(entry.id); $('workspace').value = '.'; selectionChanged(); $('folder-add-path').value = ''; $('folder-browser').close(); await loadFolders(); }
  catch(e) { $('folder-error').textContent = e.message; $('browser-error').textContent = e.message; }
  finally { $('folder-consent').close(); $('folder-accept').disabled = false; }
};
function scopeSummary() {
  const mode = $('write-mode').value;
  const automatic = $('folder-mode').value === 'auto';
  const names = allowedFolders.filter(f => selectedFolders.has(f.id)).map(f => f.name);
  const scope = automatic ? 'Auto-select folders' : names.length > 2 ? `${names.length} folders` : names.join(', ') || 'No folders selected';
  $('scope-summary').textContent = $('files-enabled').checked ? `${scope}${!automatic && $('workspace').value.trim() && $('workspace').value.trim() !== '.' ? ' / ' + $('workspace').value.trim() : ''} · ${mode === 'auto' ? 'Automatic writes' : mode === 'read_only' ? 'Read only' : 'Ask before writes'}` : 'Local files off';
  $('workspace').disabled = busy || automatic;
  $('folder-mode').disabled = busy || !$('files-enabled').checked;
  $('auto-folder-scope').hidden = !automatic;
  document.querySelectorAll('#allowed-folders input').forEach(n => n.disabled = busy || automatic);
  $('privacy-note').textContent = automatic && $('files-enabled').checked
    ? 'Auto-select can read personal folders without asking. Selected text goes to the selected gateway and the model provider and may be retained.'
    : 'Files and history stay on this Mac. Selected text goes to the selected gateway and the model provider and may be retained.';
  if (automatic && $('files-enabled').checked) $('privacy-disclosure').open = true;
  $('mode-notice').textContent = mode === 'auto' ? 'Edits and code runs do not ask first. Folder limits and backups still apply.' : mode === 'read_only' ? 'Files cannot be edited. Enabled code tools run in temporary storage.' : 'Review each edit or code run before it starts.';
  if ($('host-execution-enabled').checked) {
    $('scope-summary').textContent += mode === 'read_only' ? ' · Host execution blocked' : ' · Unsandboxed host';
    $('mode-notice').textContent = mode === 'read_only' ? 'Host execution is blocked. Sandbox tools remain scratch-only.' : mode === 'auto' ? 'Host commands run without approval, with real OS-account access. No folder limits, automatic backups or rollback.' : 'Review exact host commands before execution. Real OS-account access; no folder limits or automatic backups.';
    $('privacy-note').textContent = 'Host commands can access OS-account files, credentials on disk and the network. Tool output goes to the selected gateway and model provider and may be retained.';
  }
}
$('folder-mode').onchange = () => {
  localStorage.setItem('folder-chat-folder-mode', $('folder-mode').value);
  $('write-mode').value = 'ask'; scopeSummary();
};
$('write-mode').onchange = () => {
  if ($('write-mode').value === 'auto') {
    $('write-mode').value = 'ask';
    $('auto-scope').textContent = $('folder-mode').value === 'auto' ? 'All personal folders and approved external locations.' : `Folders: ${allowedFolders.filter(f => selectedFolders.has(f.id)).map(f => f.path).join(', ')}; subfolder: ${$('workspace').value.trim() || '.'}`;
    $('auto-execution-notice').textContent = $('host-execution-enabled').checked
      ? 'Host execution is enabled. Commands, Python, package builds and app launches will run without individual approval, with real OS-account access to files (including credentials and app state) and network. Folder limits do not apply to host tools. No automatic backups or rollback.'
      : 'Requested file edits and sandbox execution will run without individual approval. File-tool overwrites retain backups. Sandbox code has no network and writes only to scratch space; publishing generated files still requires approval.';
    showDialog('auto-confirm');
  }
  scopeSummary();
};
$('auto-cancel').onclick = () => $('auto-confirm').close();
$('auto-accept').onclick = () => { $('write-mode').value = 'auto'; scopeSummary(); $('auto-confirm').close(); };
$('workspace').oninput = () => { $('write-mode').value = 'ask'; scopeSummary(); };
$('files-enabled').onchange = () => { localStorage.setItem('folder-chat-files',String($('files-enabled').checked)); $('write-mode').value = 'ask'; scopeSummary(); };
async function loadModels(refresh=false) {
  const catalog = await api(refresh ? 'models/refresh' : 'models', refresh ? {} : undefined);
  const previous = $('model-select').value || localStorage.getItem('folder-chat-model-' + activeGateway) || (activeGateway === 'foundry' ? localStorage.getItem('folder-chat-model') : '');
  availableModels = catalog.models;
  $('model-select').replaceChildren();
  if (availableModels.length) { const option = el('option', 'Auto'); option.value = 'auto'; $('model-select').append(option); }
  const deployed = el('optgroup'); deployed.label = activeGateway === 'foundry' ? 'Deployed in your project' : 'Gateway models';
  for (const model of availableModels) {
    const option = el('option', model.label || model.id); option.value = model.id; deployed.append(option);
  }
  if (availableModels.length) $('model-select').append(deployed);
  if (catalog.pending?.length && availableModels.length) {
    const pending = el('optgroup'); pending.label = 'Deployment needed';
    for (const model of catalog.pending) { const option = el('option', model.label); option.disabled = true; option.title = model.reason; option.value = 'pending:' + model.id; pending.append(option); }
    $('model-select').append(pending);
  }
  if (!availableModels.length) { const option = el('option', 'Connect gateway'); option.value = ''; $('model-select').append(option); }
  $('model-select').value = (previous === 'auto' && availableModels.length) || availableModels.some(m => m.id === previous) ? previous : catalog.default || '';
  $('model-select').disabled = busy || !availableModels.length;
  $('model-notice').textContent = catalog.notice || (previous && previous !== $('model-select').value ? 'Previous model unavailable. The project default is selected.' : '');
  $('model-notice').hidden = !$('model-notice').textContent;
}
$('model-select').onchange = () => { localStorage.setItem('folder-chat-model-' + activeGateway, $('model-select').value); };
$('refresh-models').onclick = async () => {
  $('refresh-models').disabled = true;
  try { await loadModels(true); } catch(e) { showError(e.message); }
  finally { $('refresh-models').disabled = busy || !azureReady; }
};
async function pollApprovals() {
  if (!token || pollingApproval) return;
  pollingApproval = true;
  try {
    const pending = await api('approvals'); const item = pending[0];
    if (!item) { approvalId = null; if ($('approval').open) $('approval').close(); return; }
    if (item.id !== approvalId) {
      approvalId = item.id; $('approval-error').textContent = ''; $('approval-notice')?.remove();
      $('approval-title').textContent = String(item.tool || '').startsWith('browser_') ? 'Review browser action' : 'Review action';
      if (item.notice) { const notice=el('p', item.notice); notice.id='approval-notice'; $('approval-detail').before(notice); }
      $('approval-detail').textContent = JSON.stringify({tool:item.tool, destination:item.destination, network:item.network, arguments:item.arguments, files:item.files, diff:item.diff, backup_required:item.backup_required}, null, 2);
      $('approve-write').disabled = $('deny-write').disabled = false;
      showDialog('approval');
    }
    $('approval-context').textContent = `${item.destination||item.workspace||'Requested operation'} · Expires in ${item.seconds_left}s`;
  } catch(e) { if (approvalId) $('approval-error').textContent = e.message; }
  finally { pollingApproval = false; }
}
async function decideWrite(approved) {
  if (!approvalId) return;
  $('approve-write').disabled = $('deny-write').disabled = true;
  try { await api('approvals/' + encodeURIComponent(approvalId), {approved}); approvalId = null; $('approval').close(); }
  catch(e) { $('approval-error').textContent = e.message; $('approve-write').disabled = $('deny-write').disabled = false; }
}
$('approve-write').onclick = () => decideWrite(true);
$('deny-write').onclick = () => decideWrite(false);
$('approval').addEventListener('cancel', event => { event.preventDefault(); decideWrite(false); });
$('open-sidebar').onclick = () => $('sidebar').classList.add('open');
$('close-sidebar').onclick = () => $('sidebar').classList.remove('open');
$('settings-button').onclick = $('azure-badge').onclick = () => { showDialog('settings'); $('sidebar').classList.remove('open'); };
$('copy-code').onclick = async () => { try { await navigator.clipboard.writeText(token); $('copy-code').textContent = 'Copied'; } catch { showError('Clipboard unavailable. The access code is in the app\'s .local/access-token file.'); } };
const applicationConnect = el('button', 'Use app credentials', 'primary');
applicationConnect.id = 'application-connect';
document.querySelector('#settings .button-row').prepend(applicationConnect);
$('connect').classList.remove('primary');
async function status() {
  const data = await api('status');
  const profile = data.gateway || {id:'foundry',label:'Azure Foundry',state:data.azure};
  const changed = profile.id !== activeGateway, connection = profile.state;
  if (changed) {
    chatId=null;activeTask=null;selectedAttachments.clear();selectedConnectors.clear();
    localStorage.removeItem('folder-chat-active');
    $('files-enabled').checked=$('m365-enabled').checked=$('browser-enabled').checked=false;
    $('write-mode').value='ask';$('task-status').hidden=true;
    azureReady=false;availableModels=[];$('model-select').replaceChildren();
    messages([]);renderContext({});
  }
  activeGateway=profile.id;gatewayLabel=profile.label;
  $('gateway-select').value=activeGateway;
  $('gateway-select').disabled=busy||connection.pending||switchingGateway;
  $('connect').hidden=$('default-connect').hidden=activeGateway!=='foundry';
  $('worldbank-connect').hidden=activeGateway!=='worldbank';
  $('worldbank-connect').disabled=busy||connection.pending;
  $('gateway-config').textContent=activeGateway==='worldbank'?'Uses the same GLD gateway settings as WBA.':'';
  if (data.microsoft365) cloudStatus(data.microsoft365);
  $('folder-path').textContent = data.root; $('agent-name').textContent = data.agent;
  const shortName=activeGateway==='foundry'?'Foundry':'MyFactory', stateName=connection.connected?'connected':connection.pending?'connecting':'disconnected';
  $('azure-badge').replaceChildren(el('span',shortName),el('span',stateName,'gateway-state'));
  $('azure-badge').title = `${shortName} ${stateName}. Open connection`;
  $('azure-badge').setAttribute('aria-label',`${shortName} ${stateName}`);
  $('azure-badge').classList.toggle('ready', connection.connected);
  $('connection-state').textContent = connection.message;
  applicationConnect.disabled = $('connect').disabled = $('default-connect').disabled = connection.pending || busy;
  $('device-code').hidden = !(connection.pending && connection.code);
  if (connection.code) { $('signin-code').textContent = connection.code; const url = new URL(connection.url); if (url.protocol === 'https:' && /(^|\.)microsoft\.com$|(^|\.)microsoftonline\.com$/.test(url.hostname)) $('signin-link').href = url.href; }
  $('remote-status').textContent = data.remote_url || 'Not configured. This address works on this Mac only.';
  if (connection.connected && !azureReady || changed) await loadModels();
  azureReady = connection.connected;
  $('model-select').disabled = busy || !azureReady || !availableModels.length;
  $('refresh-models').disabled = busy || !azureReady;
  if(changed) {scopeSummary();await loadChats();await loadConnectors();}
  return data;
}
async function connect(mode) { try { await api('connect', {mode}); await status(); } catch(e) { showError(e.message); } }
$('connect').onclick = () => connect('device'); $('default-connect').onclick = () => connect('default');
applicationConnect.onclick = () => connect('application');
$('worldbank-connect').onclick = () => connect('desktop');
$('gateway-select').onchange = async () => {
  if(busy||switchingGateway)return;
  switchingGateway=true;$('gateway-select').disabled=true;$('gateway-error').textContent='';
  try {await api('gateways/select',{gateway:$('gateway-select').value});await status();}
  catch(error){$('gateway-error').textContent=error.message;$('gateway-select').value=activeGateway;}
  finally{switchingGateway=false;$('gateway-select').disabled=busy;}
};
function messages(items) {
  window.FolderChatView?.clearCharts();
  currentMessages = items; $('messages').replaceChildren();
  if (!items.length) {
    const empty = el('div', undefined, 'empty'), mark = el('span', undefined, 'empty-mark'), symbol = el('i');
    mark.setAttribute('aria-hidden', 'true'); symbol.dataset.lucide = 'folder-open'; mark.append(symbol);
    empty.append(mark, el('h2', 'New conversation')); $('messages').append(empty);
  }
  for (const [messageIndex,m] of items.entries()) {
    const node = el('article', undefined, 'message ' + m.role);
    const modelLabel = availableModels.find(model => model.id === m.model)?.label || m.model || 'Folder Chat';
    node.append(el('div', m.role === 'user' ? 'You' : m.role === 'error' ? 'Connection notice' : (m.routing?.mode === 'auto' ? 'Auto · ' : '') + modelLabel, 'role'),
                m.role === 'assistant' && window.FolderChatView ? window.FolderChatView.reply(m.text) : el('div', m.text, 'text'));
    for (const event of m.tool_events || []) {
      if (event.tool === 'create_chart' && event.result?.ok) { const chart=window.FolderChatView?.chart(event.result.chart); if(chart)node.append(chart); }
      for (const artifact of event.result?.artifacts || []) {
        if (!artifact.artifact_id || !artifact.task_id) continue;
        const download=el('button',undefined,'artifact-download');
        const icon=el('i'); icon.dataset.lucide='download';
        download.append(icon,document.createTextNode(artifact.path));
        download.title='Download '+artifact.path;
        download.onclick=async()=>{
          download.disabled=true;
          try {
            const response=await fetch(`/api/tasks/${encodeURIComponent(artifact.task_id)}/artifacts/${encodeURIComponent(artifact.artifact_id)}`,{headers:{Authorization:'Bearer '+token}});
            if(!response.ok){const error=await response.json();throw new Error(error.detail||'Download unavailable.');}
            const url=URL.createObjectURL(await response.blob()),link=el('a');
            link.href=url;link.download=artifact.path.split('/').pop();link.click();
            setTimeout(()=>URL.revokeObjectURL(url),1000);
          }catch(e){showError(e.message);}finally{download.disabled=false;}
        };
        node.append(download);
      }
    }
    if (m.role !== 'user' && m.routing?.mode === 'auto') {
      const details = el('details', undefined, 'sources'); details.append(el('summary', `Model selection · ${m.model}`), el('p', m.routing.reason)); node.append(details);
    }
    if(m.verification){
      const checks=el('details',undefined,'sources');checks.append(el('summary','Verification: recorded checks'));
      for(const result of Object.values(m.verification.results||{})){
        if(!result.objective)continue;
        checks.append(el('p',result.objective));
        for(const check of result.current_checks||[])checks.append(el('p',`${check.check_id}: ${check.status.replaceAll('_',' ')}${check.detail?' - '+check.detail:''}`));
      }
      checks.append(el('p','These checks do not establish that the entire task is correct.'));
      node.append(checks);
    }
    if(m.role==='assistant'){
      const branch=el('button',undefined,'icon');branch.title='Branch from this response';branch.setAttribute('aria-label',branch.title);const icon=el('i');icon.dataset.lucide='git-branch';branch.append(icon);
      branch.onclick=async()=>{if(busy)return;try{const result=await api(`chats/${encodeURIComponent(chatId)}/branch`,{through_index:messageIndex});chatId=result.chat_id;selectedAttachments.clear();activeTask=null;$('task-status').hidden=true;localStorage.setItem('folder-chat-active',chatId);messages(result.messages);renderContext({});await loadChats();}catch(e){showError(e.message);}};node.append(branch);
    }
    if (m.tool_events?.length) { const details = el('details', undefined, 'sources'); details.append(el('summary', `${m.tool_events.length} tool call${m.tool_events.length === 1 ? '' : 's'}`)); for (const event of m.tool_events) { const row = el('div', undefined, 'source-ref'); row.append(el('strong', event.tool), el('pre', JSON.stringify(event.result, null, 2))); details.append(row); } node.append(details); }
    if (m.sources?.length) { const details = el('details', undefined, 'sources'); details.append(el('summary', 'Earlier source excerpts')); for (const s of m.sources) { const row = el('div', undefined, 'source-ref'); row.append(el('strong', `${s.path} · ${s.label}`), el('pre', s.body)); details.append(row); } node.append(details); }
    $('messages').append(node);
  }
  $('messages').scrollTop = $('messages').scrollHeight;
  icons();
}
let researchOffset = 0;
async function downloadOutput(artifact){
  const task=artifact.task_id||artifact.provenance?.task_id;
  const response=await fetch(`/api/tasks/${encodeURIComponent(task)}/artifacts/${encodeURIComponent(artifact.artifact_id)}`,{headers:{Authorization:'Bearer '+token}});
  if(!response.ok)throw new Error('File unavailable for current access.');
  const url=URL.createObjectURL(await response.blob()),link=el('a');link.href=url;link.download=artifact.path.split('/').pop();link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
}
async function loadOutputs(){
  $('outputs-list').replaceChildren();$('output-preview').textContent='';
  if(!chatId){$('outputs-status').textContent='No conversation selected.';return;}
  const id=chatId,data=await api(`chats/${encodeURIComponent(id)}/artifacts`);
  $('outputs-status').textContent=`${data.artifacts.length} saved versions`;
  for(const artifact of data.artifacts){
    const row=el('div',undefined,'output-row');row.append(el('strong',`${artifact.path} · v${artifact.revision}`),el('span',`${artifact.bytes.toLocaleString()} bytes`));
    const command=(icon,title,action)=>{const button=el('button',undefined,'icon'),symbol=el('i');symbol.dataset.lucide=icon;button.title=title;button.setAttribute('aria-label',title);button.append(symbol);button.onclick=async()=>{button.disabled=true;try{await action();}catch(e){$('outputs-status').textContent=e.message;}finally{button.disabled=false;}};row.append(button);};
    const route=`chats/${encodeURIComponent(id)}/artifacts/${encodeURIComponent(artifact.artifact_id)}`;
    command('eye','Preview '+artifact.path,async()=>{const result=await api(route+'/preview');$('output-preview').textContent=result.text??result.notice??JSON.stringify(result.artifact,null,2);});
    command('download','Download '+artifact.path,()=>downloadOutput(artifact));
    const previous=data.artifacts.filter(a=>a.path===artifact.path&&a.revision<artifact.revision).at(-1);
    if(previous)command('git-compare-arrows','Compare previous revision',async()=>{const result=await api(route+'/preview?compare='+encodeURIComponent(previous.artifact_id));$('output-preview').textContent=result.diff??result.notice;});
    command('history','Restore as a new saved revision',async()=>{await api(route+'/restore',{});await loadOutputs();});
    $('outputs-list').append(row);
  }
  icons();
}
$('outputs-button').onclick=()=>{showDialog('outputs-dialog');$('sidebar').classList.remove('open');loadOutputs().catch(e=>$('outputs-status').textContent=e.message);};
async function loadResearch(append=false) {
  $('research-more').disabled=true;
  if(!append){researchOffset=0;$('research-entries').replaceChildren();}
  if(!chatId){$('research-status').textContent='No conversation selected.';$('research-more').hidden=true;return;}
  const selectedChat=chatId;
  try{
    const data=await api(`chats/${encodeURIComponent(selectedChat)}/research`,{files_enabled:$('files-enabled').checked,folder_mode:$('folder-mode').value,workspace_ids:[...selectedFolders],workspace:$('workspace').value.trim()||'.',offset:researchOffset});
    if(selectedChat!==chatId)return;
    $('research-status').textContent=data.notice+(data.withheld?` ${data.withheld} changed or unavailable observations withheld.`:'');
    if(!append){
      for(const search of data.searches||[]){const row=el('details',undefined,'sources');row.append(el('summary','Search coverage'),el('pre',JSON.stringify(search,null,2)));$('research-entries').append(row);}
      if(data.model_notes){const notes=el('details',undefined,'sources');notes.append(el('summary','Unverified notes'),el('pre',JSON.stringify(data.model_notes,null,2)));$('research-entries').append(notes);}
    }
    for(const observation of data.observations||[]){
      const row=el('details',undefined,'sources');
      row.append(el('summary',observation.path||'Evidence'),el('p',`${observation.workspace||''} · ${observation.location||observation.kind||'File'}`));
      if(observation.snippet)row.append(el('p',observation.snippet));
      const metadata=el('details');metadata.append(el('summary','Source details'),el('pre',JSON.stringify(observation,null,2)));row.append(metadata);
      $('research-entries').append(row);
    }
    if(!append&&!data.observations?.length&&!data.searches?.length)$('research-entries').append(el('p','No saved evidence for these folders.'));
    researchOffset=data.next_offset;$('research-more').hidden=researchOffset==null;
  }catch(error){$('research-status').textContent=error.message;}
  finally{$('research-more').disabled=false;}
}
$('research-button').onclick=()=>{showDialog('research-dialog');$('sidebar').classList.remove('open');loadResearch();};
$('research-more').onclick=()=>loadResearch(true);
function taskSettings() {
  return {task_minutes:Number($('task-minutes').value),task_tool_calls:Number($('task-tool-calls').value)||0};
}
function chatRequest(question) {
  return {question,gateway:activeGateway,chat_id:chatId,model:$('model-select').value||null,files_enabled:$('files-enabled').checked,folder_mode:$('folder-mode').value,
    write_mode:$('write-mode').value,workspace:$('workspace').value.trim()||'.',workspace_ids:[...selectedFolders],gld_enabled:false,
    recall_enabled:$('recall-enabled').checked,visuals_enabled:true,m365_enabled:$('m365-enabled').checked,m365_read_only:$('m365-read-only').checked,
    execution_enabled:$('execution-enabled').checked,host_execution_enabled:$('host-execution-enabled').checked,subagents_enabled:$('subagents-enabled').checked,artifact_helpers_enabled:$('artifact-helpers-enabled').checked,browser_enabled:$('browser-enabled').checked,browser_mode:$('browser-mode').value,
    attachment_ids:[...selectedAttachments],connector_ids:[...selectedConnectors],...taskSettings()};
}
async function loadTaskList(){
  const tasks=await api('tasks');$('task-list').replaceChildren();
  for(const task of tasks){
    const row=el('div',undefined,'task-list-row'),open=el('button',`${task.title} (${task.status})`);
    open.onclick=async()=>{try{const detail=await api(`tasks/${encodeURIComponent(task.id)}`);if(detail.status==='waiting')return;$('tasks-dialog').close();
      detachTaskView();
      chatId=detail.chat_id;const chat=(await api('chats')).find(c=>c.id===chatId);if(chat){messages(chat.messages);renderContext(chat.context);}
      renderTask(detail);if(['queued','running','stopping'].includes(detail.status))await followTask(detail);
    }catch(e){showError(e.message);}};
    row.append(open);
    if(task.status==='waiting'){const remove=el('button',undefined,'icon');remove.title='Remove from queue';remove.setAttribute('aria-label',remove.title);const icon=el('i');icon.dataset.lucide='x';remove.append(icon);
      remove.onclick=async()=>{try{await api(`tasks/${encodeURIComponent(task.id)}/cancel`,{});await loadTaskList();}catch(e){$('queue-status').textContent=e.message;}};row.append(remove);}
    $('task-list').append(row);
  }
  icons();
}
$('tasks-button').onclick=()=>{showDialog('tasks-dialog');$('sidebar').classList.remove('open');loadTaskList().catch(e=>$('queue-status').textContent=e.message);};
$('queue-form').onsubmit=async event=>{
  event.preventDefault();const button=event.submitter;button.disabled=true;
  try{const task=await api('tasks?enqueue=true',chatRequest($('queue-text').value.trim()));$('queue-text').value='';$('queue-status').textContent=task.status==='waiting'?'Message queued.':'Task started.';await loadTaskList();
    if(task.status!=='waiting'){$('tasks-dialog').close();await followTask(task);}
  }catch(e){$('queue-status').textContent=e.message;}finally{button.disabled=false;}
};
function renderTask(task) {
  activeTask = task;
  const running = ['queued','running','stopping'].includes(task.status);
  $('task-status').hidden = false;
  const activities = (task.events || []).filter(e => e.label && !['delta','model_start'].includes(e.type));
  const latest = (task.events || []).filter(e => e.label).at(-1);
  $('task-label').textContent = task.notice || (running ? latest?.label || 'Working' : task.status === 'completed' ? 'Completed' : task.status);
  const toolCount=task.counts?.tool_calls||0,callCount=task.counts?.model_calls||0;
  $('task-counts').textContent = `${toolCount} tool${toolCount===1?'':'s'} · ${callCount} call${callCount===1?'':'s'}`;
  $('stop-task').hidden = !running; $('stop-task').disabled = task.status === 'stopping';
  $('steer-task').hidden = !['queued','running'].includes(task.status);
  $('resume-task').hidden = !['paused','cancelled','interrupted','failed'].includes(task.status);
  $('task-events').replaceChildren(...activities.slice(-12).map(e=>el('li',e.label)));
  if (task.chat_id) { chatId=task.chat_id; localStorage.setItem('folder-chat-active',chatId); }
  if (task.result?.messages && busy) {
    messages(task.result.messages); renderContext(task.result.context || {});
  } else if (task.partial_text && !task.result?.messages) {
    const existing = $('messages').querySelector('.task-partial');
    const node = existing || el('article',undefined,'message assistant task-partial');
    const wasAtEnd=$('messages').scrollHeight-$('messages').scrollTop-$('messages').clientHeight<100;
    node.replaceChildren(el('div','Folder Chat','role'),window.FolderChatView ? window.FolderChatView.reply(task.partial_text) : el('div',task.partial_text,'text'));
    if (!existing) $('messages').append(node);
    if(wasAtEnd)$('messages').scrollTop=$('messages').scrollHeight;
  } else if (running) {
    $('messages').querySelector('.task-partial')?.remove();
  }
  return running;
}
async function followTask(task) {
  const request=++taskRequest;
  taskStream?.abort(); taskStream=new AbortController();
  localStorage.setItem('folder-chat-task',task.id);
  setBusy(true); renderTask(task);
  try {
    const response=await fetch(`/api/tasks/${encodeURIComponent(task.id)}/events`,{headers:{'Authorization':'Bearer '+token},signal:taskStream.signal});
    if(!response.ok)throw new Error('Unable to reconnect to the task. It may still be running.');
    const reader=response.body.getReader(),decoder=new TextDecoder(); let buffer='';
    while(true){
      const {value,done}=await reader.read(); if(done)break;
      buffer+=decoder.decode(value,{stream:true});
      let boundary;
      while((boundary=buffer.indexOf('\n\n'))>=0){
        const event=buffer.slice(0,boundary);buffer=buffer.slice(boundary+2);
        const line=event.split('\n').find(l=>l.startsWith('data: '));
        if(!line)continue;
        const update=JSON.parse(line.slice(6));
        if(request!==taskRequest)return;
        if(update.type==='snapshot')renderTask(update.task);
      }
    }
  } catch(e) {
    if(e.name!=='AbortError')showError(e.message);
  } finally {
    if(request===taskRequest){
      const state=await api(`tasks/${encodeURIComponent(task.id)}`).catch(()=>null);
      if(request!==taskRequest)return;
      const running=state ? renderTask(state) : true;
      setBusy(running);
      if(running){setTimeout(()=>{if(request===taskRequest&&activeTask?.id===task.id)followTask(state||task).catch(e=>showError(e.message));},2000);}
      if(!running){
        localStorage.removeItem('folder-chat-task');
        if(state?.status==='completed')$('question').value='';
        await loadChats().catch(e=>showError(e.message));
        await status().catch(e=>showError(e.message));
        const tasks=await api('tasks').catch(()=>[]);
        const next=tasks.find(t=>t.chat_id===state?.chat_id&&['queued','running','stopping'].includes(t.status))||tasks.find(t=>t.status==='completed'&&t.chat_id===state?.chat_id&&t.id!==task.id&&t.updated_at>state?.updated_at);
        if(next&&next.id!==task.id){const detail=await api(`tasks/${encodeURIComponent(next.id)}`);if(request===taskRequest)await followTask(detail);}
      }
    }
  }
}
$('steer-task').onclick=()=>{$('steering-error').textContent='';$('steering-dialog').dataset.taskId=activeTask?.id||'';showDialog('steering-dialog');};
$('steering-form').onsubmit=async event=>{
  event.preventDefault();
  const button=event.submitter;button.disabled=true;
  try{await api(`tasks/${encodeURIComponent($('steering-dialog').dataset.taskId)}/steer`,{text:$('steering-text').value});$('steering-text').value='';$('steering-dialog').close();}
  catch(error){$('steering-error').textContent=error.message;}
  finally{button.disabled=false;}
};
$('stop-task').onclick=async()=>{if(!activeTask)return;try{renderTask(await api(`tasks/${encodeURIComponent(activeTask.id)}/cancel`,{}));}catch(e){showError(e.message);}};
$('resume-task').onclick=async()=>{if(!activeTask||busy)return;try{setBusy(true);showError('');await followTask(await api(`tasks/${encodeURIComponent(activeTask.id)}/resume`,{...taskSettings(),write_mode:$('write-mode').value==='read_only'?'read_only':'ask',files_enabled:$('files-enabled').checked,folder_mode:$('folder-mode').value,workspace:$('workspace').value.trim()||'.',workspace_ids:[...selectedFolders],recall_enabled:$('recall-enabled').checked,m365_enabled:$('m365-enabled').checked,m365_read_only:$('m365-read-only').checked,execution_enabled:$('execution-enabled').checked,host_execution_enabled:$('host-execution-enabled').checked,subagents_enabled:$('subagents-enabled').checked,browser_enabled:$('browser-enabled').checked,browser_mode:$('browser-mode').value}));}catch(e){setBusy(false);showError(e.message);}};
async function loadChats() {
  const chats = await api('chats'); $('chats').replaceChildren();
  for (const c of chats) { const b = el('button', c.title, c.id === chatId ? 'active' : ''); b.title = c.title; b.setAttribute('aria-current', String(c.id === chatId)); b.onclick = () => { detachTaskView(); if(chatId!==c.id)selectedAttachments.clear(); chatId = c.id; localStorage.setItem('folder-chat-active',chatId); messages(c.messages); renderContext(c.context); showError(''); $('sidebar').classList.remove('open'); restoreTaskForChat().catch(e=>showError(e.message)); loadChats().catch(e=>showError(e.message)); }; $('chats').append(b); }
}
let chatViewVersion=0;
function detachTaskView(){chatViewVersion++;taskRequest++;taskStream?.abort();taskStream=null;activeTask=null;localStorage.removeItem('folder-chat-task');$('task-status').hidden=true;setBusy(false);}
$('new-chat').onclick = () => { detachTaskView(); selectedAttachments.clear(); chatId = null; localStorage.removeItem('folder-chat-active'); showError(''); messages([]); renderContext({}); $('question').value = ''; $('question').focus(); $('sidebar').classList.remove('open'); loadChats().catch(e=>showError(e.message)); };
function setBusy(value) { busy = value; for (const id of ['send', 'question', 'files-enabled', 'connect', 'default-connect', 'application-connect', 'workspace', 'write-mode', 'folder-add', 'folder-add-path', 'browse-folders','execution-enabled','host-execution-enabled','subagents-enabled','artifact-helpers-enabled','gateway-select','worldbank-connect','attach-button','attachment-upload','task-minutes','task-tool-calls','recall-enabled']) $(id).disabled = value; document.querySelectorAll('#allowed-folders input, #allowed-folders button, #folder-shortcuts button, #browser-shortcuts button, #connector-list input, #attachment-list input').forEach(n => n.disabled = value); $('model-select').disabled = value || !azureReady || !availableModels.length; $('refresh-models').disabled = value || !azureReady; $('send').title = value ? 'Working...' : 'Send message'; scopeSummary(); renderBrowserStatus(); }
$('question').onkeydown = event => { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); $('composer').requestSubmit(); } };
$('composer').onsubmit = async event => {
  event.preventDefault(); if (busy) return; const question = $('question').value.trim(); if (!question) return;
  const view=chatViewVersion;
  setBusy(true); for (const id of ['recall-enabled','m365-connect','m365-disconnect','m365-enabled','m365-read-only','m365-add','m365-url']) $(id).disabled=true; showError(''); const previous = currentMessages;
  taskMessages=[...previous,{role:'user',text:question}]; messages(taskMessages);
  try { const task = await api('tasks', chatRequest(question)); if(view!==chatViewVersion)return; $('question').value=''; await followTask(task); }
  catch(e) { if(view!==chatViewVersion)return; if (e.result?.chat_id) { chatId=e.result.chat_id; messages(e.result.messages); renderContext(e.result.context || {}); $('question').value=''; } else messages(previous); showError(e.message); }
  finally { if(view===chatViewVersion){if(!activeTask||!['queued','running','stopping'].includes(activeTask.status))setBusy(false); $('recall-enabled').disabled = busy; await loadChats().catch(e=>showError(e.message)); await status().catch(e=>showError(e.message)); if(!busy)$('question').focus();} }
};
async function restoreTaskForChat(){
  const selected=chatId,view=chatViewVersion;
  const tasks=await api('tasks');if(view!==chatViewVersion||selected!==chatId)return;
  const task=tasks.find(t=>t.chat_id===selected&&['queued','running','stopping'].includes(t.status))||tasks.find(t=>t.chat_id===selected);
  if(!task){activeTask=null;$('task-status').hidden=true;setBusy(false);return;}
  const detail=await api(`tasks/${encodeURIComponent(task.id)}`);if(view!==chatViewVersion||selected!==chatId)return;renderTask(detail);
  if(['queued','running','stopping'].includes(detail.status))followTask(detail).catch(e=>showError(e.message));
}
async function restoreSession(){
  const tasks=await api('tasks');
  const running=tasks.find(t=>['queued','running','stopping'].includes(t.status));
  const saved=running?.chat_id || localStorage.getItem('folder-chat-active');
  const chat=(await api('chats')).find(c=>c.id===saved);
  if(chat){chatId=chat.id;messages(chat.messages);renderContext(chat.context);await loadChats();}
  if(running)followTask(await api(`tasks/${encodeURIComponent(running.id)}`)).catch(e=>showError(e.message));
  else if(chat)await restoreTaskForChat();
}
$('login').addEventListener('cancel',e=>e.preventDefault());
$('login-form').onsubmit=async e=>{e.preventDefault();token=$('access-code').value.trim();try{await status();sessionStorage.setItem('folder-chat-token',token);$('login').close();showError('');await loadChats();await loadFolders();await restoreSession();}catch{$('login-error').textContent='Access code not accepted.';}};
async function boot() {
  icons();
  if (!token) { try { const r=await fetch('/api/bootstrap',{headers:{'X-Local-Bootstrap':'1'}}); if(r.ok){token=(await r.json()).token;sessionStorage.setItem('folder-chat-token',token);} } catch {} }
  try { await status(); await loadChats(); await loadFolders(); await restoreSession(); } catch { showDialog('login'); }
  await loadConnectors().catch(e=>$('connector-status').textContent=e.message);
  await pollApprovals(); setInterval(pollApprovals, 1000);
  setInterval(()=>{if(token && $('tool-settings').open && !browserClosing)loadBrowserStatus();},3000);
  setInterval(async()=>{if(!token||busy)return;try{await status();}catch{showError('Local server is unavailable or access has expired.');}},3000);
}
boot();
