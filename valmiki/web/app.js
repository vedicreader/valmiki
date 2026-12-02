'use strict';
// Valmiki client: bots → threads → a live chat over one SSE stream.
const $ = s => document.querySelector(s);
const h = (tag, { list, ...props } = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); if (list) e.setAttribute('list', list); e.append(...kids.flat().filter(k => k != null)); return e; };
const S = { bots: [], bot: null, thread: null, busy: false, imgs: [], live: {}, tools: {}, asks: {} };

// ---------- api ----------
async function api(path, opts = {}) {
  const r = await fetch('/api' + path, { credentials: 'same-origin', headers: { 'Content-Type': 'application/json' }, ...opts,
    body: opts.body && JSON.stringify(opts.body) });
  if (r.status === 401) { show('pair'); throw new Error('unpaired'); }
  const j = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(j.error || r.statusText);
  return j;
}
const post = (p, body = {}) => api(p, { method: 'POST', body });

// ---------- markdown ----------
const esc = s => s.replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function inline(s) {
  return esc(s).replace(/`([^`]+)`/g, '<code>$1</code>')
    .replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>').replace(/(^|\W)\*([^*\n]+)\*(?=\W|$)/g, '$1<i>$2</i>')
    .replace(/\[([^\]]+)\]\((https?:[^)\s]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>');
}
function md(src) {
  const out = [], lines = src.split('\n');
  let list = null, para = [];
  const flushP = () => { if (para.length) out.push(`<p>${para.map(inline).join('<br>')}</p>`); para = []; };
  const flushL = () => { if (list) out.push(`<${list.t}>${list.items.map(i => `<li>${inline(i)}</li>`).join('')}</${list.t}>`); list = null; };
  for (let i = 0; i < lines.length; i++) {
    const l = lines[i], fence = l.match(/^```(\w*)/);
    if (fence) {
      flushP(); flushL();
      const code = []; while (++i < lines.length && !lines[i].startsWith('```')) code.push(lines[i]);
      out.push(`<pre><code>${esc(code.join('\n'))}</code></pre>`); continue;
    }
    const hd = l.match(/^(#{1,3})\s+(.*)/), li = l.match(/^\s*([-*]|\d+[.)])\s+(.*)/);
    if (hd) { flushP(); flushL(); out.push(`<h${hd[1].length}>${inline(hd[2])}</h${hd[1].length}>`); }
    else if (li) { flushP(); const t = /\d/.test(li[1]) ? 'ol' : 'ul'; if (!list || list.t !== t) { flushL(); list = { t, items: [] }; } list.items.push(li[2]); }
    else if (!l.trim()) { flushP(); flushL(); }
    else { flushL(); para.push(l); }
  }
  flushP(); flushL();
  return out.join('');
}

// ---------- screens ----------
function show(id) { for (const s of document.querySelectorAll('.screen')) s.hidden = s.id !== id; }
const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? 'now' : s < 3600 ? `${s / 60 | 0}m` : s < 86400 ? `${s / 3600 | 0}h` : `${s / 86400 | 0}d`; };

async function loadBots() {
  S.bots = await api('/bots');
  $('#bots').replaceChildren(...S.bots.map(b => h('li', { onclick: () => openBot(b.id) },
    h('span', { className: 'av' + (b.busy ? ' busy' : ''), textContent: b.emoji || '🤖' }),
    h('div', { className: 'li-body' }, h('b', { textContent: b.name }), h('small', { textContent: `${b.model || 'default model'} · ${b.approve} · ${b.threads} chats` }))
  )));
  if (!S.bots.length) $('#bots').append(h('p', { className: 'empty', textContent: 'No bots yet. Add one with ＋.' }));
}

async function openBot(id, thread) {
  S.bot = S.bots.find(b => b.id === id) || (await loadBots(), S.bots.find(b => b.id === id));
  if (!S.bot) return home();
  const ts = await api(`/bots/${id}/threads`);
  await openThread(thread || (ts[0] || await post(`/bots/${id}/threads`)).id);
}

async function openThread(id) {
  const t = await api(`/threads/${id}`);
  if (!S.bot || S.bot.id !== t.bot) { await loadBots(); S.bot = S.bots.find(b => b.id === t.bot); }
  S.thread = t; S.live = {}; S.tools = {}; S.asks = {};
  location.hash = 'thread=' + id;
  $('#chat-emoji').textContent = S.bot.emoji || '🤖';
  $('#chat-name').textContent = S.bot.name;
  sub();
  $('#msgs').replaceChildren(...t.msgs.map(row));
  if (!t.msgs.length) $('#msgs').append(h('p', { className: 'empty', textContent: `Say hello to ${S.bot.name}.` }));
  for (const a of t.waiting) if (!S.asks[a.id]) $('#msgs').append(askCard({ ...a, event: 'raised' }));
  setBusy(t.busy);
  show('chat'); scroll(true);
}

function sub() { const t = S.thread; $('#chat-sub').textContent = `${t.title} · ${t.model_name || t.model || S.bot.model || 'default model'}`; }
function home() { S.thread = null; history.replaceState(null, '', '#'); show('home'); loadBots(); }

// ---------- messages ----------
function row(m) {
  if (m.role === 'user') return h('div', { className: 'msg user', textContent: m.text });
  if (m.role === 'bot') return h('div', { className: 'msg bot', innerHTML: md(m.text) });
  if (m.role === 'error') return h('div', { className: 'msg error', textContent: '⚠ ' + m.text });
  if (m.role === 'ask') return askCard(m.meta);
  if (m.role === 'tool') { const e = toolRow(m.text, m.meta.call, m.meta.nested); setArgs(e, m.meta.args); if (m.meta.done) done(e, m.meta.result); return e; }
  return h('div');
}

const rel = s => S.bot?.root ? s.split(S.bot.root.replace(/\/$/, '') + '/').join('') : s;
function brief(args) {
  try { const a = JSON.parse(args); return rel(Object.values(a).map(v => typeof v === 'string' ? v : JSON.stringify(v)).join(' ')).replace(/\s+/g, ' ').slice(0, 90); }
  catch { return ''; }
}
function toolRow(name, id, nested) {
  const e = h('details', { className: 'tool run' + (nested ? ' nested' : '') }, h('summary', {}, h('b', { textContent: name }), h('span', { className: 'brief' })), h('pre', { className: 'args' }), h('pre', { className: 'res' }));
  if (id) S.tools[id] = e;
  return e;
}
function setArgs(e, args) { if (!args) return; e.querySelector('.brief').textContent = ' ' + brief(args); e.querySelector('.args').textContent = args; }
function done(e, res) { e.classList.replace('run', 'done'); e.querySelector('.res').textContent = res || ''; }

function askCard(a) {
  const answered = a.event === 'answered' || a.answer != null;
  const e = h('div', { className: 'ask' + (answered ? ' answered' : '') },
    h('b', { textContent: `🔐 ${a.tool}: ${rel(a.summary || '')}` }), a.preview ? h('pre', { textContent: rel(a.preview) }) : null);
  if (answered) e.append(h('div', { className: 'verdict', textContent: (a.answer ? '✓ allowed' : '✗ refused') + (a.note ? ` · ${a.note}` : '') }));
  else {
    const say = (ok, session) => post(`/threads/${S.thread.id}/asks/${a.id}`, { ok, session }).catch(err);
    e.append(h('div', { className: 'btns' },
      h('button', { className: 'yes', textContent: 'Allow', onclick: () => say(true) }),
      h('button', { className: 'all', textContent: 'Allow all this chat', onclick: () => say(true, true) }),
      h('button', { className: 'no', textContent: 'Deny', onclick: () => say(false) })));
  }
  S.asks[a.id] = e;
  return e;
}

function scroll(force) {
  const m = $('#msgs'), near = m.scrollHeight - m.scrollTop - m.clientHeight < 160;
  if (force || near) requestAnimationFrame(() => m.scrollTop = m.scrollHeight);
}
function add(e) { $('#msgs .empty')?.remove(); $('#msgs').insertBefore(e, $('#msgs .typing')); scroll(); }
function err(e) { add(h('div', { className: 'msg error', textContent: '⚠ ' + (e.message || e) })); }

function setBusy(b) {
  S.busy = b; $('#stop').hidden = !b;
  $('#input').placeholder = b ? 'Add to the running turn…' : 'Message';
  $('#msgs .typing')?.remove();
  if (b) $('#msgs').append(h('div', { className: 'typing', textContent: `${S.bot.name} is working` }));
  scroll();
}

// ---------- events ----------
function onEvent(e) {
  if (e.type === 'BOTS' || e.type === 'THREAD' || e.type === 'BUSY') { if (!S.thread) loadBots(); }
  if (!S.thread || e.thread !== S.thread.id) return;
  switch (e.type) {
    case 'USER_MESSAGE': add(row({ role: 'user', text: e.text })); break;
    case 'THREAD': api(`/threads/${e.thread}`).then(t => { S.thread.title = t.title; sub(); }); break;
    case 'BUSY': setBusy(e.busy); if (!e.busy) openThread(e.thread); break;
    case 'TEXT_MESSAGE_START': add(S.live[e.messageId] = h('div', { className: 'msg bot' })); S.live[e.messageId].raw = ''; break;
    case 'TEXT_MESSAGE_CONTENT': { const m = S.live[e.messageId]; if (m) { m.raw += e.delta; m.innerHTML = md(m.raw); scroll(); } break; }
    case 'TOOL_CALL_START': add(toolRow(e.toolCallName, e.toolCallId, e.parentMessageId in S.tools)); break;
    case 'TOOL_CALL_ARGS': S.tools[e.toolCallId] && setArgs(S.tools[e.toolCallId], e.delta); break;
    case 'TOOL_CALL_RESULT': S.tools[e.toolCallId] && done(S.tools[e.toolCallId], e.content); break;
    case 'CUSTOM': if (e.name === 'ask') { const old = S.asks[e.value.id], card = askCard(e.value); old ? old.replaceWith(card) : add(card); if (e.value.event === 'raised') buzz(); } break;
    case 'RUN_ERROR': err(e.message); break;
  }
}
function buzz() { navigator.vibrate?.(120); }

function connect() {
  const es = new EventSource('/api/events');
  es.onopen = () => { $('#conn').classList.add('on'); if (S.thread) openThread(S.thread.id); };
  es.onerror = () => $('#conn').classList.remove('on');
  es.onmessage = m => onEvent(JSON.parse(m.data));
}

// ---------- composer ----------
async function send(ev) {
  ev.preventDefault();
  const text = $('#input').value.trim(), images = S.imgs;
  if (!text && !images.length) return;
  $('#input').value = ''; grow(); S.imgs = []; $('#thumbs').replaceChildren();
  try { await post(`/threads/${S.thread.id}/send`, { text, images }); } catch (e) { err(e); }
}
function grow() { const t = $('#input'); t.style.height = 'auto'; t.style.height = t.scrollHeight + 'px'; }

function shrink(file, max = 1600) {
  return new Promise(ok => {
    const img = new Image();
    img.onload = () => {
      const k = Math.min(1, max / Math.max(img.width, img.height)), c = h('canvas', { width: img.width * k, height: img.height * k });
      c.getContext('2d').drawImage(img, 0, 0, c.width, c.height); ok(c.toDataURL('image/jpeg', .85)); URL.revokeObjectURL(img.src);
    };
    img.src = URL.createObjectURL(file);
  });
}
async function attach(e) {
  for (const f of e.target.files) { const d = await shrink(f); S.imgs.push(d); $('#thumbs').append(h('img', { src: d })); }
  e.target.value = '';
}

function dictation() {
  const R = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!R) return;
  const r = new R(); r.interimResults = true; r.continuous = false;
  let base = '';
  r.onresult = ev => { $('#input').value = base + [...ev.results].map(x => x[0].transcript).join(''); grow(); };
  r.onend = () => $('#mic').classList.remove('send');
  $('#mic').hidden = false;
  $('#mic').onclick = () => { base = $('#input').value ? $('#input').value + ' ' : ''; $('#mic').classList.add('send'); r.start(); };
}

// ---------- sheets ----------
function sheet(...kids) { $('#sheet-body').replaceChildren(...kids.flat().filter(k => k != null)); $('#sheet').showModal(); }
const close = () => $('#sheet').close();
const field = (label, input) => h('label', {}, label, input);
const acts = (...b) => h('div', { className: 'acts' }, ...b);
const btn = (text, onclick, cls = '') => h('button', { type: 'button', textContent: text, onclick, className: cls });

async function threadsSheet() {
  const ts = await api(`/bots/${S.bot.id}/threads`);
  sheet(h('h2', { textContent: `${S.bot.emoji} ${S.bot.name} · chats` }),
    h('ul', { className: 'sheet-list' }, ts.map(t => h('li', { className: t.id === S.thread.id ? 'cur' : '', onclick: () => { close(); openThread(t.id); } },
      h('span', { textContent: (t.busy ? '● ' : '') + t.title }), h('small', { className: 'li-meta', textContent: ago(t.at) }),
      h('button', { type: 'button', className: 'icon', textContent: '🗑', title: 'Delete', onclick: async ev => { ev.stopPropagation(); if (confirm('Delete this chat?')) { await api(`/threads/${t.id}`, { method: 'DELETE' }); t.id === S.thread.id ? (close(), openBot(S.bot.id)) : threadsSheet(); } } })))),
    acts(btn('Model…', modelSheet), btn('Schedules…', () => schedSheet(S.bot.id)), btn('New chat', async () => { close(); openThread((await post(`/bots/${S.bot.id}/threads`)).id); }, 'primary')));
}

let models = null;
async function modelList() {
  if (!models) models = await api('/models').catch(() => []);
  return h('datalist', { id: 'models' }, models.map(m => h('option', { value: m.value, label: `${m.label} · ${m.source || m.provider || ''}` })));
}

async function modelSheet() {
  const inp = h('input', { value: S.thread.model || '', placeholder: S.bot.model || 'bot default', list: 'models' });
  sheet(h('h2', { textContent: 'Model for this chat' }), await modelList(), field('model', inp),
    acts(btn('Cancel', close), btn('Switch', async () => { try { await api(`/threads/${S.thread.id}`, { method: 'PATCH', body: { model: inp.value.trim() } }); S.thread.model = inp.value.trim(); sub(); close(); } catch (e) { alert(e.message); } }, 'primary')));
}

async function botSheet(b) {
  const isNew = !b; b = b || { name: '', emoji: '🤖', persona: '', model: '', root: '', approve: 'ask', web: 1 };
  const f = {
    name: h('input', { value: b.name, required: true }), emoji: h('input', { value: b.emoji, maxLength: 4 }),
    persona: h('textarea', { value: b.persona, rows: 4, placeholder: 'Who the bot is and how it should work' }),
    model: h('input', { value: b.model, list: 'models', placeholder: 'ramabana default' }),
    root: h('input', { value: b.root, placeholder: 'its own folder under ~/.valmiki' }),
    approve: h('select', {}, ['ask', 'edits', 'auto'].map(v => h('option', { value: v, textContent: { ask: 'ask before every action', edits: 'file edits run, the rest ask', auto: 'run everything' }[v], selected: v === b.approve }))),
    web: h('input', { type: 'checkbox', checked: !!b.web }),
  };
  const save = async () => {
    const body = { name: f.name.value.trim(), emoji: f.emoji.value.trim(), persona: f.persona.value, model: f.model.value.trim(), approve: f.approve.value, web: f.web.checked ? 1 : 0, ...(f.root.value.trim() ? { root: f.root.value.trim() } : {}) };
    if (!body.name) return alert('A bot needs a name');
    const r = isNew ? await post('/bots', body) : await api(`/bots/${b.id}`, { method: 'PATCH', body });
    close(); await loadBots();
    if (isNew) openBot(r.id); else { S.bot = S.bots.find(x => x.id === r.id); $('#chat-name').textContent = S.bot.name; $('#chat-emoji').textContent = S.bot.emoji; sub(); }
  };
  sheet(h('h2', { textContent: isNew ? 'New bot' : `${b.emoji} ${b.name}` }), await modelList(),
    field('name', f.name), field('emoji', f.emoji), field('persona', f.persona), field('model', f.model),
    field('folder it works in', f.root), field('approvals', f.approve), h('label', { style: 'flex-direction:row;align-items:center;gap:8px' }, f.web, 'web tools'),
    acts(isNew ? null : btn('Delete bot', async () => { if (confirm(`Delete ${b.name} and its chats?`)) { await api(`/bots/${b.id}`, { method: 'DELETE' }); close(); home(); } }, 'danger'),
      btn('Cancel', close), btn(isNew ? 'Create' : 'Save', save, 'primary')));
}

async function schedSheet(bot) {
  const ss = await api('/schedules' + (bot ? `?bot=${bot}` : '')), name = id => (S.bots.find(b => b.id === id) || {}).name || id;
  const prompt = h('input', { placeholder: 'e.g. summarise new GitHub issues' }), every = h('input', { placeholder: '15m, 2h, 1d or daily@07:30' });
  sheet(h('h2', { textContent: '⏰ Schedules' }),
    h('ul', { className: 'sheet-list' }, ss.length ? ss.map(s => h('li', { onclick: () => { close(); openThread(s.thread); } },
      h('span', { textContent: `${bot ? '' : name(s.bot) + ' · '}${s.every} · ${s.prompt}` }), h('small', { className: 'li-meta', textContent: 'next ' + new Date(s.next * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' }) }),
      h('button', { type: 'button', className: 'icon', textContent: '🗑', onclick: async ev => { ev.stopPropagation(); await api(`/schedules/${s.id}`, { method: 'DELETE' }); schedSheet(bot); } }))) : h('li', { textContent: 'None yet. Bots can also schedule their own work when you ask.' })),
    bot ? field('prompt', prompt) : null, bot ? field('every', every) : null,
    acts(btn('Close', close), bot ? btn('Add', async () => { try { await post('/schedules', { bot, prompt: prompt.value, every: every.value, thread: S.thread?.id }); schedSheet(bot); } catch (e) { alert(e.message); } }, 'primary') : null));
}

// ---------- pairing & boot ----------
async function pair(token) {
  const r = await fetch('/api/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
  if (!r.ok) { $('#pair-err').textContent = 'That token did not match.'; return false; }
  return true;
}

async function boot() {
  const hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get('t')) { await pair(hash.get('t')); history.replaceState(null, '', location.pathname); }
  try { await loadBots(); } catch { return; }
  connect();
  const t = new URLSearchParams(location.hash.slice(1)).get('thread');
  t ? openThread(t).catch(home) : show('home');
}

$('#pair-form').onsubmit = async e => { e.preventDefault(); if (await pair($('#pair-token').value.trim())) boot(); };
$('#back').onclick = home;
$('#threads-btn').onclick = threadsSheet;
$('#chat-who').onclick = threadsSheet;
$('#bot-btn').onclick = () => botSheet(S.bot);
$('#add-bot').onclick = () => botSheet();
$('#sched-all').onclick = () => schedSheet();
$('#composer').onsubmit = send;
$('#input').oninput = grow;
$('#input').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) send(e); };
$('#file').onchange = attach;
$('#stop').onclick = () => post(`/threads/${S.thread.id}/cancel`);
$('#sheet').onclick = e => { if (e.target === $('#sheet')) close(); };
dictation();
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('sw.js');
boot();
