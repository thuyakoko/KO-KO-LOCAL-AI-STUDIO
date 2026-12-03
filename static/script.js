'use strict';
const $ = (selector) => document.querySelector(selector);
const names = {'deepseek-r1:7b': 'DeepSeek R1 · 7B', 'llama3.2:latest': 'Llama 3.2'};
const STORAGE = 'ollama-studio-chats-v1';
let chats = [], currentId = null, controller = null, busy = false, timer, paintTimer;
try {
  const saved = JSON.parse(localStorage.getItem(STORAGE) || '[]');
  if (Array.isArray(saved)) chats = saved.filter(c => c && typeof c.id === 'string' && typeof c.title === 'string' && Array.isArray(c.messages)).map(c => ({...c, messages: c.messages.filter(m => m && ['user', 'assistant'].includes(m.role) && typeof m.content === 'string')}));
  document.body.classList.toggle('dark', localStorage.getItem('ollama-theme') === 'dark');
} catch { /* A blocked or full browser store should not prevent chatting. */ }
function toast(text) { $('#toast').textContent = text; $('#toast').classList.add('show'); clearTimeout(timer); timer = setTimeout(() => $('#toast').classList.remove('show'), 2600); }
function save() { try { localStorage.setItem(STORAGE, JSON.stringify(chats)); } catch { toast('Browser storage is full or unavailable. This chat may not be saved.'); } }
function current() { return chats.find(c => c.id === currentId); }
function setSidebar(open) { document.body.classList.toggle('sidebar-open', open); $('#menu').setAttribute('aria-expanded', String(open)); }
function selectChat(id) { if (busy) return; currentId = id; const c = current(); if (c && names[c.model]) $('#model').value = c.model; updateModel(); render(); renderHistory(); setSidebar(false); $('#prompt').focus(); }
function newChat() { if (busy) return; currentId = null; $('#prompt').value = ''; resize(); render(); renderHistory(); setSidebar(false); $('#prompt').focus(); }
function renderHistory() {
  const query = $('#search').value.toLowerCase(); $('#history').replaceChildren();
  const filtered = chats.filter(c => `${c.title} ${c.messages.map(m => m.content).join(' ')}`.toLowerCase().includes(query));
  if (!filtered.length) { const p = document.createElement('p'); p.className = 'history-empty'; p.textContent = query ? 'No matching conversations.' : 'A fresh space for your next idea. Your conversations will appear here.'; $('#history').append(p); }
  for (const c of filtered) {
    const row = document.createElement('div'); row.className = 'history-row' + (c.id === currentId ? ' active' : '');
    const open = document.createElement('button'); open.className = 'history-open'; open.textContent = '◷  ' + c.title; open.title = c.title; open.disabled = busy; open.onclick = () => selectChat(c.id);
    const del = document.createElement('button'); del.className = 'history-delete'; del.textContent = '×'; del.setAttribute('aria-label', `Delete ${c.title}`); del.disabled = busy; del.onclick = () => { if (!confirm('Delete this conversation from this browser?')) return; chats = chats.filter(item => item.id !== c.id); if (currentId === c.id) newChat(); save(); renderHistory(); };
    row.append(open, del); $('#history').append(row);
  }
}
async function copy(text) { try { await navigator.clipboard.writeText(text); toast('Copied to clipboard'); } catch { toast('Copy is unavailable. Select the text and copy it manually.'); } }
function copyButton(text, label = 'Copy') { const b = document.createElement('button'); b.className = 'copy-button'; b.textContent = label; b.onclick = () => copy(typeof text === 'function' ? text() : text); return b; }
function splitThinking(m) {
  let content = m.content, thoughts = m.thinking || '';
  content = content.replace(/<think>([\s\S]*?)(?:<\/think>|$)/g, (_, text) => { thoughts += text; return ''; });
  return {content, thoughts};
}
function formatMarkdown(target, text, highlight = true) {
  target.innerHTML = DOMPurify.sanitize(marked.parse(text, {breaks: true, gfm: true}), {FORBID_TAGS: ['img', 'style', 'input', 'button', 'form'], FORBID_ATTR: ['style']});
  target.querySelectorAll('a').forEach(a => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  target.querySelectorAll('pre > code').forEach(code => {
    const raw = code.textContent; const lang = (code.className.match(/language-([\w+-]+)/) || [])[1] || 'code';
    if (highlight && raw.length < 40000 && hljs.getLanguage(lang)) hljs.highlightElement(code);
    const pre = code.parentElement, wrapper = document.createElement('div'), header = document.createElement('div'), label = document.createElement('span');
    wrapper.className = 'code-block'; header.className = 'code-header'; label.textContent = lang; header.append(label, copyButton(raw, '⧉  Copy code')); pre.replaceWith(wrapper); wrapper.append(header, pre);
  });
  target.querySelectorAll('table').forEach(table => { const wrap = document.createElement('div'); wrap.className = 'table-wrap'; table.replaceWith(wrap); wrap.append(table); });
}
function renderMessage(m, index) {
  const el = document.createElement('article'); el.className = 'message ' + m.role;
  if (m.role === 'assistant') { const label = document.createElement('div'); label.className = 'message-label'; const avatar = document.createElement('span'); avatar.className = 'avatar'; avatar.textContent = '✦'; label.append(avatar, document.createTextNode((names[m.model] || 'Assistant') + (m.mode ? ' · ' + (m.mode === 'online' ? 'Online' : 'Offline') : ''))); el.append(label); }
  const {content, thoughts} = splitThinking(m);
  if (thoughts) { const details = document.createElement('details'); details.className = 'thinking'; const summary = document.createElement('summary'); summary.textContent = m.pending ? 'Thinking…' : 'Model reasoning'; const pre = document.createElement('pre'); pre.textContent = thoughts; details.append(summary, pre); el.append(details); }
  const body = document.createElement('div'); body.className = 'message-body';
  if (m.role === 'user') body.textContent = m.content; else formatMarkdown(body, content, !m.pending);
  el.append(body);
  if (m.pending && !content) { const p = document.createElement('div'); p.className = 'pending'; p.textContent = m.status || (thoughts ? 'Working through your question…' : 'Warming up the model…'); el.append(p); }
  if (m.error || m.stopped) { const status = document.createElement('div'); status.className = 'status-text' + (m.error ? ' error-text' : ''); status.textContent = m.error || 'Response stopped'; el.append(status); }
  if (m.sources?.length || m.reference_note) { const refs = document.createElement('div'); refs.className = 'grammar-sources'; const title = document.createElement('strong'); title.textContent = 'Grammar references retrieved'; refs.append(title); for (const source of m.sources || []) { const line = document.createElement('div'); line.textContent = `[${source.id}] ${source.book} · PDF page ${source.page}`; refs.append(line); } if (m.reference_note) { const note = document.createElement('div'); note.textContent = m.reference_note; refs.append(note); } el.append(refs); }
  if (m.web) { const refs = document.createElement('div'); refs.className = 'grammar-sources web-sources'; const heading = document.createElement('strong'); heading.textContent = 'Web sources · ' + (m.web.sources?.length ? 'retrieved references' : 'not verified'); refs.append(heading); const stamp = document.createElement('div'); stamp.textContent = 'Search checked: ' + displayTime(m.web.retrieved_at); refs.append(stamp); if (m.web.note) { const note = document.createElement('p'); note.className = 'error-text'; note.textContent = m.web.note; refs.append(note); } for (const source of m.web.sources || []) { const line = document.createElement('div'); const link = document.createElement('a'); try { const url = new URL(source.url); if (!['http:', 'https:'].includes(url.protocol)) continue; link.href = url.href; } catch { continue; } link.target = '_blank'; link.rel = 'noopener noreferrer'; link.textContent = `[${source.id}] ${source.title}`; line.append(link); const date = document.createElement('small'); date.textContent = source.published_at ? 'Publication date (provider): ' + displayTime(source.published_at) : 'Publication date: not supplied'; line.append(date); refs.append(line); } const query = document.createElement('details'); const summary = document.createElement('summary'); summary.textContent = 'Search query'; const text = document.createElement('p'); text.textContent = m.web.query; query.append(summary, text); refs.append(query); el.append(refs); }
  const actions = document.createElement('div'); actions.className = 'message-actions';
  if (content) actions.append(copyButton(m.role === 'user' ? m.content : content, '⧉  Copy text'));
  if (m.role === 'assistant' && !busy && index === current().messages.length - 1) { const retry = document.createElement('button'); retry.className = 'copy-button'; retry.textContent = '↻  Regenerate'; retry.onclick = () => { current().messages.pop(); save(); generate(); }; actions.append(retry); }
  el.append(actions); return el;
}
function render() { const messages = current()?.messages || []; $('#welcome').hidden = messages.length > 0; $('#messages').replaceChildren(...messages.map(renderMessage)); }
function scrollBottom() { $('#scroll-area').scrollTop = $('#scroll-area').scrollHeight; }
function paintLast() {
  const area = $('#scroll-area'), nearBottom = area.scrollHeight - area.scrollTop - area.clientHeight < 120;
  const list = current().messages, m = list[list.length - 1]; const old = $('#messages').lastElementChild;
  if (old) old.replaceWith(renderMessage(m, list.length - 1));
  if (nearBottom) scrollBottom();
}
let runStarted = 0, runClock;
function showRunTime() {
  const seconds = Math.floor((performance.now() - runStarted) / 1000);
  $('#run-state').textContent = 'Running · ' + Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0');
}
function setBusy(value) {
  clearInterval(runClock);
  if (value) {
    runStarted = performance.now();
    showRunTime();
    runClock = setInterval(showRunTime, 1000);
  } else {
    $('#run-state').textContent = 'Chat idle';
  }
  busy = value; for (const id of ['#web-topic', '#freshness', '#local-currency']) $(id).disabled = value; $('#model').disabled = value; $('#new-chat').disabled = value; $('#send').textContent = value ? '■' : '↑'; $('#send').setAttribute('aria-label', value ? 'Stop generating' : 'Send message'); $('#prompt').disabled = value; renderHistory(); }
function updateModel() { $('#composer-model').textContent = names[$('#model').value]; if (current()) { current().model = $('#model').value; save(); } }
async function refreshModels() {
  $('#connection').textContent = 'Checking Ko Ko AI…'; $('#connection').classList.remove('online'); $('#refresh').disabled = true;
  try { const res = await fetch('/models'); const data = await res.json(); if (!res.ok) throw new Error(data.detail || 'Cannot reach Ollama.');
    const missing = data.models.filter(m => !m.installed);
    for (const m of data.models) { const option = [...$('#model').options].find(o => o.value === m.id); if (option) option.textContent = names[m.id] + (m.installed ? '' : ' · not installed'); }
    $('#connection').textContent = 'Ko Ko AI Connected'; $('#connection').classList.add('online');
    $('#notice').hidden = missing.length === 0; $('#notice').textContent = missing.map(m => `To use ${names[m.id]}, run: ollama pull ${m.id}`).join(' • ');
  } catch (e) { $('#connection').textContent = 'Ko Ko AI Offline'; $('#notice').hidden = false; $('#notice').textContent = e.message; }
  finally { $('#refresh').disabled = false; }
}
async function generate() {
  const c = current(); if (!c || busy) return;
  const messages = c.messages.filter(m => !m.error && !m.stopped && m.content.trim()).map(m => ({role: m.role, content: m.role === 'assistant' ? splitThinking(m).content : m.content})).filter(m => m.content.trim()).slice(-30);
  const response = {role: 'assistant', content: '', thinking: '', model: $('#model').value, mode: null, pending: true}; c.messages.push(response);
  controller = new AbortController(); setBusy(true); render(); scrollBottom(); let done = false;
  try {
    const res = await fetch('/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({model: response.model, messages, grammar_mode: 'auto', mode: 'auto', language: 'english', local_currency: $('#local-currency').value, timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, web_topic: $('#web-topic').value, freshness: $('#freshness').value}), signal: controller.signal});
    if (!res.ok) { const data = await res.json(); throw new Error(typeof data.detail === 'string' ? data.detail : 'This request is too large or invalid. Start a new chat or shorten your message.'); }
    const reader = res.body.getReader(), decoder = new TextDecoder(); let buffer = '';
    function receive(line) { if (!line.trim()) return; const data = JSON.parse(line); if (data.mode) { response.mode = data.mode; showNetwork(data.mode); } if (data.error) throw new Error(data.error); if (data.web) response.web = data.web; if (data.status) response.status = data.status; if (data.sources) response.sources = data.sources; if (data.reference_note) response.reference_note = data.reference_note; response.content += data.content || ''; response.thinking += data.thinking || ''; done ||= !!data.done; if (!paintTimer) paintTimer = setTimeout(() => { paintTimer = null; paintLast(); }, 90); }
    while (true) { const chunk = await reader.read(); if (chunk.done) { buffer += decoder.decode(); if (buffer.trim()) receive(buffer); break; } buffer += decoder.decode(chunk.value, {stream: true}); const lines = buffer.split('\n'); buffer = lines.pop(); lines.forEach(receive); }
    if (!done) throw new Error('The connection ended early. Please regenerate the response.');
    if (!response.content.trim() && !response.thinking.trim()) throw new Error('The model returned an empty response. Please try again.');
  } catch (e) { if (e.name === 'AbortError') response.stopped = true; else response.error = e.message || 'Unable to connect. Please try again.'; }
  finally { clearTimeout(paintTimer); paintTimer = null; response.pending = false; controller = null; setBusy(false); save(); paintLast(); $('#prompt').focus(); }
}
function send() { if (busy) { controller?.abort(); return; } const text = $('#prompt').value.trim(); if (!text) return;
  if (!current()) { const c = {id: crypto.randomUUID(), title: text.slice(0, 65), model: $('#model').value, messages: []}; chats.unshift(c); currentId = c.id; }
  current().messages.push({role: 'user', content: text}); $('#prompt').value = ''; resize(); save(); generate();
}
function resize() { $('#prompt').style.height = 'auto'; $('#prompt').style.height = Math.min($('#prompt').scrollHeight, 180) + 'px'; }
$('#composer').onsubmit = e => { e.preventDefault(); send(); };
$('#prompt').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } };
$('#prompt').oninput = resize;
$('#new-chat').onclick = newChat;
$('#search').oninput = renderHistory;
$('#model').onchange = updateModel;
$('#refresh').onclick = refreshModels;
$('#menu').onclick = () => setSidebar(!document.body.classList.contains('sidebar-open'));
$('#overlay').onclick = () => setSidebar(false);
$('#theme').onclick = () => { document.body.classList.toggle('dark'); try { localStorage.setItem('ollama-theme', document.body.classList.contains('dark') ? 'dark' : 'light'); } catch {} };
document.querySelectorAll('[data-prompt]').forEach(b => b.onclick = () => { $('#prompt').value = b.dataset.prompt; resize(); $('#prompt').focus(); });
document.addEventListener('keydown', e => { if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); newChat(); } if (e.key === 'Escape') setSidebar(false); });
// Interrupted requests cannot resume after a page reload.
chats.forEach(c => c.messages.forEach(m => { if (m.pending) { m.pending = false; m.stopped = true; } }));
renderHistory(); render(); refreshModels();

function displayTime(value) { const date = new Date(value); if (Number.isNaN(date.getTime())) return String(value || 'Unknown'); return new Intl.DateTimeFormat('en-GB', {dateStyle:'medium', timeStyle:'short', timeZone:'Asia/Bangkok'}).format(date) + ' (Bangkok, UTC+7)'; }
let networkCheckRunning = false;
function showNetwork(mode) {
  const badge = $('#network-mode');
  badge.textContent = mode === 'online' ? '● Online' : mode === 'offline' ? '○ Offline' : 'Status unavailable';
  badge.dataset.mode = mode;
  $('#catalog-link').hidden = mode !== 'online';
  badge.title = mode === 'online' ? 'Internet reachable · web references enabled automatically' : mode === 'offline' ? 'Internet unavailable · local model answers' : 'Cannot reach the app server. Check that the app is running.';
  $('#online-options').hidden = mode !== 'online';
}
async function refreshNetwork() {
  if (networkCheckRunning || document.hidden) return;
  networkCheckRunning = true;
  try {
    const res = await fetch('/connectivity', {cache: 'no-store', signal: AbortSignal.timeout(8000)});
    if (!res.ok) throw new Error('Status unavailable');
    const data = await res.json();
    if (!['online', 'offline'].includes(data.mode)) throw new Error('Invalid status');
    showNetwork(data.mode);
  } catch { showNetwork('unknown'); }
  finally { networkCheckRunning = false; }
}
refreshNetwork();
setInterval(refreshNetwork, 15000);
window.addEventListener('online', refreshNetwork);
window.addEventListener('offline', refreshNetwork);
window.addEventListener('focus', refreshNetwork);
document.addEventListener('visibilitychange', refreshNetwork);

try { const savedCurrency = localStorage.getItem('ollama-local-currency') || 'auto'; if ([...$('#local-currency').options].some(o => o.value === savedCurrency)) $('#local-currency').value = savedCurrency; } catch {}
$('#local-currency').onchange = () => { try { localStorage.setItem('ollama-local-currency', $('#local-currency').value); } catch {} };
