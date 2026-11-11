'use strict';
const $ = id => document.getElementById(id);
let token = location.hash.slice(1) || sessionStorage.getItem('gld-chat-token') || '';
if (location.hash) { sessionStorage.setItem('gld-chat-token', token); history.replaceState(null, '', '/'); }
let chatId = null, taskId = null, approvalId = null, timer = null, polling = false, requestVersion = 0;
const md = window.markdownit({html: false, linkify: true, breaks: false});
const terminal = new Set(['completed', 'failed', 'stopped', 'interrupted']);
function error(text = '') { $('error').textContent = text; $('error').hidden = !text; }
async function api(path, body) {
  const response = await fetch('/api/' + path, {method: body === undefined ? 'GET' : 'POST',
    headers: {Authorization: 'Bearer ' + token, 'Content-Type': 'application/json'},
    ...(body === undefined ? {} : {body: JSON.stringify(body)})});
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Request not accepted.');
  return result;
}
function busy(value) {
  $('send').disabled = $('question').disabled = $('new').disabled = value;
  $('host-enabled').disabled = value;
  $('stop').hidden = !value;
  for (const button of $('chats').querySelectorAll('button')) button.disabled = value;
}
function renderMessages(messages) {
  $('messages').replaceChildren();
  for (const item of messages) {
    const article = document.createElement('article');
    article.className = item.role;
    const label = document.createElement('div');
    label.className = 'message-label'; label.textContent = item.role === 'user' ? 'You' : item.role === 'error' ? 'Task status' : 'GLD';
    const body = document.createElement('div');
    if (item.role === 'assistant') {
      body.innerHTML = DOMPurify.sanitize(md.render(item.text), {USE_PROFILES: {html: true}});
      for (const a of body.querySelectorAll('a')) { a.rel = 'noreferrer noopener'; a.target = '_blank'; }
    } else body.textContent = item.text;
    article.append(label, body); $('messages').append(article);
  }
  $('messages').scrollTop = $('messages').scrollHeight;
}
async function listChats() {
  const chats = await api('chats'); $('chats').replaceChildren();
  for (const chat of chats) {
    const button = document.createElement('button'); button.textContent = chat.title;
    button.className = chat.id === chatId ? 'selected' : ''; button.disabled = !!taskId;
    button.onclick = () => loadChat(chat.id).catch(e => error(e.message)); $('chats').append(button);
  }
}
async function loadChat(id) {
  const version = ++requestVersion;
  const chat = await api('chats/' + encodeURIComponent(id));
  if (version !== requestVersion) return;
  chatId = id; $('title').textContent = chat.title; renderMessages(chat.messages);
  await listChats();
}
function renderTask(task) {
  $('activity-title').textContent = task.status === 'stopping' ? 'Stopping after the current operation' : task.status;
  $('events').replaceChildren();
  for (const event of task.events.slice(-80)) {
    const row = document.createElement('li'), d = event.data;
    row.textContent = event.kind === 'tool' ? `${d.name}: ${d.status}` : event.kind === 'interim' ? d.text : event.kind === 'waiting' ? (d.request ? `Gateway request ${d.request}` : 'Gateway replied') : `Request ${d.request_no ?? ''}: ${d.status ?? 'finished'}`;
    $('events').append(row);
  }
  const pending = task.approval;
  $('approval').hidden = !pending || task.status === 'stopping';
  if (pending && pending.id !== approvalId) {
    approvalId = pending.id; $('approval-title').textContent = pending.action;
    $('approval-details').textContent = pending.lines.join('\n'); $('approval-prompt').textContent = pending.prompt;
    $('approval-answer').value = ''; $('approval-answer').focus();
  }
}
async function poll() {
  if (polling || !taskId) return;
  polling = true;
  try {
    const id = taskId, task = await api('tasks/' + encodeURIComponent(id));
    if (id !== taskId) return;
    renderTask(task);
    if (terminal.has(task.status)) {
      taskId = approvalId = null; clearInterval(timer); timer = null; busy(false);
      $('approval').hidden = true; await loadChat(task.chat_id);
      if (task.error) error(task.error);
    }
  } catch (e) { error(e.message); } finally { polling = false; }
}
function follow(task) { taskId = task.id; chatId = task.chat_id; busy(true); renderTask(task); clearInterval(timer); timer = setInterval(poll, 600); poll(); }
$('composer').onsubmit = async e => {
  e.preventDefault(); if (taskId) return; busy(true); error();
  try {
    const task = await api('messages', {text: $('question').value, chat_id: chatId, host_enabled: $('host-enabled').checked});
    $('question').value = ''; follow(task); await loadChat(task.chat_id);
  } catch (e) { busy(false); error(e.message); }
};
$('stop').onclick = async () => { try { renderTask(await api(`tasks/${taskId}/stop`, {})); } catch(e) { error(e.message); } };
async function answer(value) {
  if (!taskId || !approvalId) return;
  await api(`tasks/${taskId}/answer`, {approval_id: approvalId, answer: value});
  $('approval').hidden = true;
}
$('approval-form').onsubmit = e => { e.preventDefault(); answer($('approval-answer').value).catch(e => error(e.message)); };
$('deny').onclick = () => answer('').catch(e => error(e.message));
$('host-enabled').checked = false;
$('host-enabled').onchange = () => { if ($('host-enabled').checked) { $('host-enabled').checked = false; $('host-confirm').showModal(); } };
$('host-cancel').onclick = () => $('host-confirm').close();
$('host-accept').onclick = () => { $('host-enabled').checked = true; $('host-confirm').close(); };
$('new').onclick = () => { if(taskId) return; ++requestVersion; chatId = null; $('title').textContent = 'New chat'; renderMessages([]); $('events').replaceChildren(); error(); listChats().catch(e => error(e.message)); $('question').focus(); };
(async () => {
  try {
    const status = await api('status'); $('workspace').textContent = status.workspace;
    $('connection').textContent = `${status.model} / ${status.sign_in}`;
    await listChats();
    if (status.active) { const task = await api('tasks/' + status.active); follow(task); await loadChat(task.chat_id); }
  } catch(e) { error(e.message); }
})();
