'use strict';
// Valmiki client: bots and rooms → chats → a live conversation over one SSE stream, with voice.
const $ = s => document.querySelector(s);
const h = (tag, { list, ...props } = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); if (list) e.setAttribute('list', list); e.append(...kids.flat().filter(k => k != null)); return e; };
const S = { bots: [], rooms: [], bot: null, room: null, thread: null, busy: false, speaker: '', imgs: [], live: {}, tools: {}, asks: {} };
// Inline stroke icons, 24px grid.
const I = {
  back: '<path d="M15 5l-7 7 7 7"/>', menu: '<path d="M4 7h16M4 12h16M4 17h11"/>', plus: '<path d="M12 5v14M5 12h14"/>',
  clock: '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l2.5 2M9 2.5h6"/>', sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
  phone: '<path d="M6.5 3.5h3l1.5 4.5-2 1.3a11 11 0 0 0 5.7 5.7l1.3-2 4.5 1.5v3a2 2 0 0 1-2 2A17 17 0 0 1 4.5 5.5a2 2 0 0 1 2-2z"/>',
  hangup: '<path d="M3 14.5c4.9-4.4 13.1-4.4 18 0l-1.6 2.6-3.6-1.4-.4-2.6a10 10 0 0 0-6.8 0l-.4 2.6-3.6 1.4z"/>',
  clip: '<path d="M20 11.5l-7.8 7.8a5 5 0 0 1-7.1-7.1l8.2-8.2a3.3 3.3 0 0 1 4.7 4.7l-8.1 8.1a1.6 1.6 0 0 1-2.3-2.3l7.4-7.4"/>',
  mic: '<rect x="9" y="3" width="6" height="11.5" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3"/>',
  send: '<path d="M12 19V5.5M6 11l6-6 6 6"/>', stop: '<rect x="7" y="7" width="10" height="10" rx="2.5" fill="currentColor"/>',
  speak: '<path d="M4 9.5h3.5L12 6v12l-4.5-3.5H4z"/><path d="M15.5 9.5a3.5 3.5 0 0 1 0 5M18 7a7 7 0 0 1 0 10"/>',
  trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13M10 11v5.5M14 11v5.5"/>',
  lock: '<rect x="5" y="10.5" width="14" height="10" rx="2.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5M12 14.5v2"/>',
  bot: '<rect x="4.5" y="8" width="15" height="11" rx="3.5"/><path d="M12 8V4.5M9.5 13h0M14.5 13h0"/><circle cx="12" cy="4" r="1"/>',
  room: '<circle cx="9" cy="9" r="3.2"/><circle cx="17" cy="10" r="2.5"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0M15 19a4 4 0 0 1 6 -3.5"/>',
  tasks: '<path d="M9 6h11M9 12h11M9 18h11"/><path d="M4 6l1 1 2-2M4 12l1 1 2-2M4 18l1 1 2-2"/>',
};
const ico = n => { const e = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); e.setAttribute('viewBox', '0 0 24 24'); e.setAttribute('aria-hidden', 'true'); e.setAttribute('class', 'i'); e.innerHTML = I[n]; return e; };
const store = { get: (k, d) => { try { return localStorage.getItem(k) ?? d; } catch { return d; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch {} } };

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
    .replace(/(^|[\s(])(https?:\/\/[^\s<)]+)/g, '$1<a href="$2" target="_blank" rel="noopener">$2</a>')
    .replace(/(^|\s)@([\w-]+)/g, '$1<span class="mention">@$2</span>');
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
    if (l.includes('|') && /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/.test(lines[i + 1] || '')) {
      flushP(); flushL();
      const cells = r => r.trim().replace(/^\||\|$/g, '').split('|').map(c => inline(c.trim())), rows = [];
      const head = cells(l); i++;
      while (i + 1 < lines.length && lines[i + 1].includes('|')) rows.push(cells(lines[++i]));
      out.push(`<div class="tbl"><table><thead><tr>${head.map(c => `<th>${c}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${r.map(c => `<td>${c}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`); continue;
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
const wide = matchMedia('(min-width: 1100px)');
function show(id) { $('#app').dataset.screen = id; for (const s of document.querySelectorAll('.screen')) s.hidden = s.id !== id && !(id === 'chat' && s.id === 'home' && wide.matches); mark(); }
wide.onchange = () => $('#app').dataset.screen && show($('#app').dataset.screen);
// Highlight the open bot or room in the list (visible beside the chat on wide screens).
function mark() { const k = S.thread && (S.room ? S.thread.id : S.bot?.id); for (const li of $('#bots').children) li.classList.toggle('cur', !!k && li.dataset.k === k); }
const ago = t => { const s = Date.now() / 1000 - t; return s < 60 ? 'now' : s < 3600 ? `${s / 60 | 0}m` : s < 86400 ? `${s / 3600 | 0}h` : `${s / 86400 | 0}d`; };
const SUGGEST = ['What can you help me with?', 'Plan my week', 'Explain something simply', 'Write and run a quick script'];
const botOf = id => S.bots.find(b => b.id === id);
const hue = id => [...(id || '')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
const av = (b, busy, cls = '') => h('span', { className: `av ${cls}${busy ? ' busy' : ''}`, textContent: b?.emoji || '🤖', style: `--h:${hue(b?.id)}` });

async function loadHome() {
  [S.bots, S.rooms] = await Promise.all([api('/bots'), api('/rooms')]);
  const roomLi = r => h('li', { onclick: () => openThread(r.id), tabIndex: 0, onkeydown: enter },
    h('span', { className: 'av-stack' }, r.members.slice(0, 3).map(id => av(botOf(id), false, 'mini'))),
    h('div', { className: 'li-body' }, h('b', { textContent: r.title }), h('small', { textContent: (r.last || '').replace(/[`*_#>]/g, '') || r.members.map(id => botOf(id)?.name).join(', ') })),
    h('span', { className: 'li-meta' }, r.busy ? h('i', { className: 'pulse' }) : null, ago(r.at)));
  const botLi0 = b => h('li', { onclick: () => openBot(b.id), tabIndex: 0, onkeydown: enter }, av(b, b.busy),
    h('div', { className: 'li-body' }, h('b', { textContent: b.name }), h('small', { textContent: firstLine(b.persona) || `${b.approve} · ${b.threads} chats` })),
    h('span', { className: 'li-meta' }, b.threads ? `${b.threads} chat${b.threads > 1 ? 's' : ''}` : ''));
  const key = (li, k) => (li.dataset.k = k, li), botLi = b => key(botLi0(b), b.id);
  $('#bots').replaceChildren(...[
    S.rooms.length ? h('li', { className: 'sect', textContent: 'Rooms' }) : null, ...S.rooms.map(r => key(roomLi(r), r.id)),
    h('li', { className: 'sect', textContent: 'Bots' }), ...S.bots.map(botLi),
    S.bots.length ? null : h('li', { className: 'empty', textContent: 'No bots yet. Add one with the + button.' })].filter(Boolean));
  mark();
}
const enter = e => e.key === 'Enter' && e.currentTarget.click();
const firstLine = s => { let l = (s || '').replace(/^You are [^,.]+[,.]\s*/, '').split(/(?<=\.)\s/)[0]; l = l.charAt(0).toUpperCase() + l.slice(1); return l.length > 90 ? l.slice(0, 89).trimEnd() + '…' : l; };

async function openBot(id) {
  const ts = await api(`/bots/${id}/threads`);
  await openThread((ts[0] || await post(`/bots/${id}/threads`)).id);
}

async function openThread(id) {
  const t = await api(`/threads/${id}`);
  if (!S.bots.length || t.members.some(b => !botOf(b)) || (t.bot && !botOf(t.bot))) await loadHome();
  S.room = t.members.length ? t.members.map(botOf).filter(Boolean) : null;
  S.bot = S.room ? S.room[0] : botOf(t.bot);
  S.thread = t; S.live = {}; S.tools = {}; S.asks = {};
  history.replaceState(null, '', '#thread=' + id);
  $('#chat-av').replaceChildren(...(S.room ? [h('span', { className: 'av-stack' }, S.room.slice(0, 3).map(b => av(b, false, 'mini')))] : [av(S.bot)]));
  $('#chat-name').textContent = S.room ? t.title : S.bot.name;
  sub(); mark();
  $('#chips').replaceChildren(...(S.room || []).map(b => h('button', { type: 'button', className: 'chip', style: `--h:${hue(b.id)}`, textContent: `${b.emoji} ${b.name}`, onclick: () => mention(b) })));
  $('#chips').hidden = !S.room;
  $('#msgs').replaceChildren(...(t.more ? [earlier(t.msgs[0].id)] : []), ...t.msgs.map(row));
  if (!t.msgs.length) $('#msgs').append(h('div', { className: 'empty' }, S.room ? h('span', { className: 'av-stack big' }, S.room.slice(0, 3).map(b => av(b, false, 'mini'))) : av(S.bot, false, 'big'),
    h('b', { textContent: S.room ? t.title : S.bot.name }), h('span', { textContent: S.room ? 'Talk to the room. @mention a bot to pick who answers.' : firstLine(S.bot.persona) || `Say hello to ${S.bot.name}.` }),
    h('div', { className: 'suggest' }, SUGGEST.map(s => h('button', { type: 'button', className: 'sug', textContent: s, onclick: () => { const i = $('#input'); i.value = s; i.focus(); grow(); } })))));
  for (const a of t.waiting) if (!S.asks[a.id]) $('#msgs').append(askCard({ ...a, event: 'raised' }));
  setBusy(t.busy);
  show('chat'); scroll(true);
}

// A button at the top that pages in the 200 messages before `before`, keeping the view still.
function earlier(before) {
  const b = h('button', { type: 'button', className: 'earlier', textContent: 'Show earlier messages', onclick: async () => {
    const m = $('#msgs'), h0 = m.scrollHeight, id = S.thread.id;
    b.disabled = true;
    try {
      const t = await api(`/threads/${id}?before=${before}`);
      if (S.thread?.id !== id) return;
      b.replaceWith(...(t.more ? [earlier(t.msgs[0].id)] : []), ...t.msgs.map(row));
      m.scrollTop += m.scrollHeight - h0;
    } catch (e) { b.disabled = false; err(e); }
  } });
  return b;
}

function sub() {
  const t = S.thread;
  $('#chat-sub').textContent = S.room ? S.room.map(b => b.name).join(', ') : `${t.title} · ${t.model_name || t.model || S.bot.model || 'default model'}`;
}
function home() { S.thread = null; S.room = null; history.replaceState(null, '', '#'); show('home'); loadHome(); }
function mention(b) { const i = $('#input'); i.value = `@${b.name} ` + i.value.replace(/^@\S+\s*/, ''); i.focus(); grow(); }

// ---------- messages ----------
function who(id) {
  const b = botOf(id);
  return S.room && b ? h('div', { className: 'who-tag', style: `--h:${hue(id)}`, textContent: b.name }) : null;
}
function botMsg(text, bot) {
  const e = h('div', { className: 'msg bot' + (S.room ? ' in-room' : ''), style: `--h:${hue(bot)}` }, S.room ? av(botOf(bot), false, 'msg-av') : null, who(bot), h('div', { className: 'body', innerHTML: md(text) }));
  e.raw = text; e.bot = bot;
  e.append(h('button', { type: 'button', className: 'say', title: 'Read aloud', ariaLabel: 'Read aloud', onclick: () => { Voice.stop(); Voice.say(e.raw, e.bot); } }, ico('speak')));
  return e;
}
function row(m) {
  if (m.role === 'user') return h('div', { className: 'msg user', innerHTML: inline(m.text).replace(/\n/g, '<br>') });
  if (m.role === 'bot') return botMsg(m.text, m.meta.bot || S.bot?.id);
  if (m.role === 'error') return h('div', { className: 'msg error', textContent: '⚠ ' + m.text });
  if (m.role === 'ask') return askCard({ ...m.meta, bot: m.meta.bot });
  if (m.role === 'tool') { const e = toolRow(m.text, m.meta.call, m.meta.nested, m.meta.bot); setArgs(e, m.meta.args); if (m.meta.done) done(e, m.meta.result); return e; }
  if (m.role === 'secret') return secretCard({ ...m.meta, purpose: m.text, msg: m.id });
  return h('div');
}

const rel = s => S.bots.reduce((acc, b) => b.root ? acc.split(b.root.replace(/\/$/, '') + '/').join('') : acc, s || '');
function brief(args) {
  try { const a = JSON.parse(args); return rel(Object.values(a).map(v => typeof v === 'string' ? v : JSON.stringify(v)).join(' ')).replace(/\s+/g, ' ').slice(0, 90); }
  catch { return ''; }
}
function toolRow(name, id, nested, bot) {
  const e = h('details', { className: 'tool run' + (nested ? ' nested' : '') },
    h('summary', {}, h('i', { className: 'st' }), S.room && bot ? h('span', { className: 'tool-who', textContent: botOf(bot)?.emoji || '' }) : null, h('b', { textContent: name }), h('span', { className: 'brief' })),
    h('pre', { className: 'args' }), h('pre', { className: 'res' }));
  if (id) S.tools[id] = e;
  return e;
}
function setArgs(e, args) { if (!args) return; e.querySelector('.brief').textContent = ' ' + brief(args); e.querySelector('.args').textContent = args; }
function done(e, res) {
  e.classList.replace('run', 'done'); e.querySelector('.res').textContent = rel(res || '');
  const pg = /^saved (\/p\/[\w-]+\/[\w-]+)$/.exec(res || '');   // save_page's result: a link to open the page
  if (pg && !e.querySelector('.page-link')) e.querySelector('summary').append(h('a', { className: 'page-link', href: pg[1], target: '_blank', rel: 'noopener', textContent: '↗ Open page', onclick: ev => ev.stopPropagation() }));
}

// A bot asks for a key: the value goes to the server once and never back to the chat or the model.
function secretCard(s) {
  const b = botOf(s.bot), v = h('input', { type: 'password', autocomplete: 'off', placeholder: s.name, ariaLabel: s.name });
  const e = h('div', { className: 'ask secret' + (s.saved ? ' answered' : '') },
    h('div', { className: 'ask-head' }, h('span', { className: 'ask-ico' }, ico('lock')), h('div', {}, h('small', { textContent: `${b?.name || 'Bot'} asks for a secret` }), h('b', { textContent: s.name }))),
    h('div', { className: 'ask-sum', textContent: `${s.purpose} It is sent only to ${s.origin}.` }));
  e.append(s.saved ? h('div', { className: 'verdict ok', textContent: '✓ Saved' }) : h('form', { className: 'btns', onsubmit: async ev => {
    ev.preventDefault();
    try { await post(`/bots/${s.bot}/secrets`, { name: s.name, origin: s.origin, value: v.value, msg: s.msg }); e.replaceWith(secretCard({ ...s, saved: true })); } catch (x) { alert(x.message); }
  } }, v, h('button', { className: 'yes', textContent: 'Save' })));
  return e;
}

function askCard(a) {
  const answered = a.event === 'answered' || a.answer != null, b = botOf(a.bot);
  const e = h('div', { className: 'ask' + (answered ? ' answered' : '') },
    h('div', { className: 'ask-head' }, h('span', { className: 'ask-ico' }, ico('lock')), h('div', {}, h('small', { textContent: answered ? 'Approval' : `${S.room && b ? b.name : S.bot?.name || 'Bot'} asks to run` }), h('b', { textContent: a.tool }))),
    h('div', { className: 'ask-sum', textContent: rel(a.summary || '') }),
    a.preview ? h('pre', { textContent: rel(a.preview) }) : null);
  if (answered) e.append(h('div', { className: 'verdict' + (a.answer ? ' ok' : ' no'), textContent: (a.answer ? '✓ Allowed' : '✗ Denied') + (a.note ? ` · ${a.note}` : '') }));
  else {
    const say = (ok, session) => post(`/threads/${S.thread.id}/asks/${a.id}`, { ok, session }).catch(err);
    e.append(h('div', { className: 'btns' },
      h('button', { type: 'button', className: 'yes', textContent: 'Allow', onclick: () => say(true) }),
      h('button', { type: 'button', className: 'no', textContent: 'Deny', onclick: () => say(false) }),
      h('button', { type: 'button', className: 'all', textContent: 'Allow all in this chat', onclick: () => say(true, true) })));
  }
  S.asks[a.id] = e;
  return e;
}

function scroll(force) {
  const m = $('#msgs'), near = m.scrollHeight - m.scrollTop - m.clientHeight < 160;
  if (force || near) requestAnimationFrame(() => m.scrollTop = m.scrollHeight);
}
function add(e) { e.classList.add('new'); $('#msgs .empty')?.remove(); $('#msgs').insertBefore(e, $('#msgs .typing')); scroll(); }
function err(e) { add(h('div', { className: 'msg error', textContent: '⚠ ' + (e.message || e) })); }

function typingText() { const b = botOf(S.speaker) || S.bot; return `${b?.emoji || ''} ${b?.name || 'Bot'} is working`; }
function setBusy(b) {
  S.busy = b; $('#stop').hidden = !b; if (!b) S.speaker = '';
  $('#input').placeholder = b ? 'Add to the running turn…' : S.room ? 'Message the room' : 'Message';
  $('#msgs .typing')?.remove();
  if (b) $('#msgs').append(h('div', { className: 'typing' }, h('span', { className: 'dots' }, h('i'), h('i'), h('i')), h('span', { className: 'typing-txt', textContent: typingText() })));
  scroll();
}

// ---------- events ----------
function onEvent(e) {
  if (e.type === 'TASKS' && $('#sheet').open && $('#sheet-body').dataset.k === 'tasks') tasksSheet();
  if (['BOTS', 'THREAD', 'BUSY'].includes(e.type) && (!S.thread || matchMedia('(min-width: 1100px)').matches)) { clearTimeout(S.homeT); S.homeT = setTimeout(loadHome, 250); }
  if (!S.thread || e.thread !== S.thread.id) return;
  const bot = e.bot || S.bot?.id;
  switch (e.type) {
    case 'USER_MESSAGE': add(row({ role: 'user', text: e.text, meta: {} })); break;
    case 'THREAD': api(`/threads/${e.thread}`).then(t => { S.thread.title = t.title; sub(); }); break;
    case 'SPEAKER': S.speaker = e.bot; const t = $('#msgs .typing-txt'); if (t) t.textContent = typingText(); break;
    case 'BUSY': setBusy(e.busy); if (!e.busy) { Call.turnDone(); openThread(e.thread); } break;
    case 'TEXT_MESSAGE_START': add(S.live[e.messageId] = botMsg('', bot)); break;
    case 'TEXT_MESSAGE_CONTENT': { const m = S.live[e.messageId]; if (m) { m.raw += e.delta; m.querySelector('.body').innerHTML = md(m.raw); scroll(); } break; }
    case 'TEXT_MESSAGE_END': { const m = S.live[e.messageId]; if (m && m.raw.trim() && (Voice.auto || Call.on)) Voice.say(m.raw, m.bot); break; }
    case 'TOOL_CALL_START': add(toolRow(e.toolCallName, e.toolCallId, e.parentMessageId in S.tools, bot)); break;
    case 'TOOL_CALL_ARGS': S.tools[e.toolCallId] && setArgs(S.tools[e.toolCallId], e.delta); break;
    case 'TOOL_CALL_RESULT': S.tools[e.toolCallId] && done(S.tools[e.toolCallId], e.content); break;
    case 'CUSTOM': if (e.name === 'ask') { const old = S.asks[e.value.id], card = askCard({ ...e.value, bot }); old ? old.replaceWith(card) : add(card); if (e.value.event === 'raised') { buzz(); Call.asked(); } } break;
    case 'SECRET': add(secretCard({ ...e, msg: e.id })); buzz(); break;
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

// ---------- voice: speak replies, listen for speech ----------
const Voice = {
  server: '', stt: '', auto: store.get('vk.speak') === '1', chain: Promise.resolve(), audio: null,
  clean: t => t.replace(/```[\s\S]*?```/g, ' (code) ').replace(/`([^`]+)`/g, '$1').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1')
    .replace(/https?:\/\/\S+/g, 'a link').replace(/[#*_>|]/g, '').replace(/\s+/g, ' ').trim(),
  pick(bot) {
    const vs = speechSynthesis.getVoices().filter(v => v.lang.startsWith((navigator.language || 'en').slice(0, 2)));
    return vs.length ? vs[hue(bot) % vs.length] : null;
  },
  say(text, bot) {
    const t = Voice.clean(text);
    if (!t) return Voice.chain;
    return Voice.chain = Voice.chain.then(() => Voice.server ? Voice.serverSay(t, bot) : Voice.browserSay(t, bot)).catch(() => {});
  },
  async serverSay(text, bot) {
    const r = await fetch('/api/tts', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ text, bot }) });
    if (!r.ok) return Voice.browserSay(text, bot);
    const url = URL.createObjectURL(await r.blob());
    await new Promise(ok => { Voice.audio = new Audio(url); Voice.audio.onended = Voice.audio.onerror = ok; Voice.audio.play().catch(ok); });
    URL.revokeObjectURL(url);
  },
  browserSay(text, bot) {
    if (!('speechSynthesis' in window)) return;
    return new Promise(ok => {
      const u = new SpeechSynthesisUtterance(text), v = Voice.pick(bot);
      if (v) u.voice = v;
      u.pitch = 0.9 + (hue(bot) % 5) * 0.05; u.onend = u.onerror = ok;
      speechSynthesis.speak(u);
    });
  },
  stop() { speechSynthesis?.cancel(); Voice.audio?.pause(); Voice.chain = Promise.resolve(); },
  canListen: () => !!(window.SpeechRecognition || window.webkitSpeechRecognition) || (!!Voice.stt && !!navigator.mediaDevices?.getUserMedia),
  // One utterance: browser recognition when there is one, else a recording sent to the server. `onPart` gets interim text.
  listen(onPart = () => {}) {
    const R = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (R) return new Promise((ok, no) => {
      const r = new R(); let final = '';
      r.lang = navigator.language || 'en-US'; r.interimResults = true; r.continuous = false;
      r.onresult = ev => { final = [...ev.results].map(x => x[0].transcript).join(''); onPart(final); };
      r.onerror = e => e.error === 'no-speech' ? ok('') : no(new Error(e.error));
      r.onend = () => ok(final.trim());
      Voice.rec = r; r.start();
    });
    return Voice.record();
  },
  async record() {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const rec = new MediaRecorder(stream), parts = [], ctx = new AudioContext(), an = ctx.createAnalyser();
    ctx.createMediaStreamSource(stream).connect(an);
    const buf = new Uint8Array(an.fftSize);
    let spoke = false, quiet = 0;
    const loud = () => { an.getByteTimeDomainData(buf); return Math.max(...buf.map(v => Math.abs(v - 128))) > 12; };
    const blob = await new Promise(ok => {
      rec.ondataavailable = e => parts.push(e.data);
      rec.onstop = () => ok(new Blob(parts, { type: rec.mimeType }));
      rec.start();
      Voice.rec = { stop: () => rec.state !== 'inactive' && rec.stop() };
      const tick = setInterval(() => {
        if (loud()) { spoke = true; quiet = 0; } else quiet += 100;
        if ((spoke && quiet > 1200) || quiet > 8000) { clearInterval(tick); Voice.rec.stop(); }
      }, 100);
      setTimeout(() => Voice.rec.stop(), 30000);
    });
    stream.getTracks().forEach(t => t.stop()); ctx.close();
    if (!spoke) return '';
    const r = await fetch('/api/stt', { method: 'POST', headers: { 'Content-Type': blob.type }, body: blob });
    return r.ok ? (await r.json()).text.trim() : '';
  },
  cancel() { Voice.rec?.stop?.(); },
};

// Hands-free: listen, send, wait for the reply to be spoken, listen again.
const Call = {
  on: false,
  set(state) { $('#call-state').textContent = state; $('#call').dataset.state = state; },
  async start() {
    if (!Voice.canListen()) return alert('This browser cannot listen. Set OPENAI_API_KEY on the server for transcription.');
    Call.on = true; $('#call').hidden = false; $('#call-who').textContent = S.room ? S.thread.title : `${S.bot.emoji} ${S.bot.name}`;
    Call.loop();
  },
  async loop() {
    while (Call.on && !S.busy) {
      Call.set('Listening…');
      let text = '';
      try { text = await Voice.listen(p => Call.set('“' + p + '”')); } catch (e) { Call.set('Mic error: ' + e.message); return; }
      if (!Call.on) return;
      if (!text) continue;
      Call.set('Thinking…');
      await post(`/threads/${S.thread.id}/send`, { text }).catch(err);
      return;
    }
  },
  asked() { if (Call.on) { Call.set('Waiting for your approval'); Voice.say('I need your approval on screen.', S.speaker || S.bot?.id); } },
  async turnDone() {
    if (!Call.on) return;
    Call.set('Speaking…');
    await Voice.chain;
    if (Call.on) Call.loop();
  },
  end() { Call.on = false; Voice.cancel(); Voice.stop(); $('#call').hidden = true; },
};

// ---------- composer ----------
async function send(ev) {
  ev.preventDefault();
  const text = $('#input').value.trim(), images = S.imgs;
  if (!text && !images.length) return;
  const thumbs = [...$('#thumbs').children];
  $('#input').value = ''; grow(); S.imgs = []; $('#thumbs').replaceChildren();
  Voice.stop();
  try { await post(`/threads/${S.thread.id}/send`, { text, images }); }
  catch (e) { err(e); if (!$('#input').value) { $('#input').value = text; S.imgs = images; $('#thumbs').replaceChildren(...thumbs); grow(); } }
}
function grow() { const t = $('#input'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, innerHeight * .4) + 'px'; $('#composer').classList.toggle('typed', !!t.value.trim() || S.imgs.length > 0); }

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
  for (const f of e.target.files) {
    const d = await shrink(f); S.imgs.push(d);
    const t = h('span', { className: 'thumb' }, h('img', { src: d }), h('button', { type: 'button', textContent: '×', onclick: () => { S.imgs.splice(S.imgs.indexOf(d), 1); t.remove(); grow(); } }));
    $('#thumbs').append(t);
  }
  e.target.value = ''; grow();
}

async function dictate() {
  const mic = $('#mic');
  if (mic.classList.contains('on')) return Voice.cancel();
  const base = $('#input').value ? $('#input').value + ' ' : '';
  mic.classList.add('on');
  try { const t = await Voice.listen(p => { $('#input').value = base + p; grow(); }); if (t) $('#input').value = base + t; grow(); }
  catch (e) { err(e); }
  finally { mic.classList.remove('on'); }
}

// ---------- sheets ----------
function sheet(...kids) { delete $('#sheet-body').dataset.k; $('#sheet-body').replaceChildren(...kids.flat().filter(k => k != null)); if (!$('#sheet').open) $('#sheet').showModal(); }
const close = () => $('#sheet').close();
const field = (label, input, hint) => h('label', {}, h('span', { className: 'lbl', textContent: label }), input, hint ? h('small', { className: 'hint', textContent: hint }) : null);
const acts = (...b) => h('div', { className: 'acts' }, ...b);
const btn = (text, onclick, cls = '') => h('button', { type: 'button', textContent: text, onclick, className: cls });
const toggle = (label, on, onchange, hint) => h('label', { className: 'switch' }, h('span', { className: 'lbl' }, label, hint ? h('small', { className: 'hint', textContent: hint }) : null), h('input', { type: 'checkbox', role: 'switch', checked: on, onchange: e => onchange(e.target.checked) }));

async function chatSheet() {
  if (S.room) return roomSheet(S.thread);
  const [ts, pages] = await Promise.all([api(`/bots/${S.bot.id}/threads`), api(`/bots/${S.bot.id}/pages`)]);
  sheet(h('h2', {}, av(S.bot, false, 'mini'), S.bot.name),
    pages.length ? h('div', { className: 'lbl', textContent: 'Pages' }) : null,
    pages.length ? h('ul', { className: 'sheet-list' }, pages.map(pg => h('li', { onclick: () => open(`/p/${S.bot.id}/${pg}`, '_blank') }, h('span', { className: 'grow', textContent: pg.replace(/-/g, ' ') }),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete page', ariaLabel: 'Delete page', onclick: async ev => { ev.stopPropagation(); if (confirm('Delete this page?')) { await fetch(`/p/${S.bot.id}/${pg}`, { method: 'DELETE', credentials: 'same-origin' }); chatSheet(); } } }, ico('trash'))))) : null,
    h('div', { className: 'lbl', textContent: 'Chats' }),
    h('ul', { className: 'sheet-list' }, ts.map(t => h('li', { className: t.id === S.thread.id ? 'cur' : '', onclick: () => { close(); openThread(t.id); } },
      t.busy ? h('i', { className: 'pulse' }) : null, h('span', { className: 'grow', textContent: t.title }), h('small', { className: 'li-meta', textContent: ago(t.at) }),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete chat', ariaLabel: 'Delete chat', onclick: async ev => { ev.stopPropagation(); if (confirm('Delete this chat?')) { await api(`/threads/${t.id}`, { method: 'DELETE' }); t.id === S.thread.id ? (close(), openBot(S.bot.id)) : chatSheet(); } } }, ico('trash'))))),
    acts(btn('Model…', modelSheet), btn('Schedules…', () => schedSheet(S.bot.id)), btn('Export', () => exportChat(S.thread)), btn('Bot settings…', () => botSheet(S.bot)), btn('New chat', async () => { close(); openThread((await post(`/bots/${S.bot.id}/threads`)).id); }, 'primary')));
}

// Download a chat as markdown.
function exportChat(t) { h('a', { href: `/api/threads/${t.id}/export`, download: `${(t.title || 'chat').replace(/[^\w -]+/g, '').trim() || 'chat'}.md` }).click(); }

let models = null;
async function modelList() {
  if (!models) models = await api('/models').catch(() => []);
  return h('datalist', { id: 'models' }, models.map(m => h('option', { value: m.value, label: `${m.label} · ${m.source || m.provider || ''}` })));
}

async function modelSheet() {
  const inp = h('input', { value: S.thread.model || '', placeholder: S.bot.model || 'bot default', list: 'models' });
  sheet(h('h2', { textContent: 'Model for this chat' }), await modelList(), field('Model', inp, 'Leave empty for the bot’s default.'),
    acts(btn('Cancel', close), btn('Switch', async () => { try { await api(`/threads/${S.thread.id}`, { method: 'PATCH', body: { model: inp.value.trim() } }); S.thread.model = inp.value.trim(); sub(); close(); } catch (e) { alert(e.message); } }, 'primary')));
}

let voiceInfo = { tts: '', voices: [] };
async function botSheet(b) {
  const isNew = !b; b = b || { name: '', emoji: '🤖', persona: '', model: '', root: '', approve: 'ask', web: 1, voice: '' };
  const f = {
    name: h('input', { value: b.name, required: true, placeholder: 'e.g. Ops' }), emoji: h('input', { value: b.emoji, maxLength: 4, className: 'emoji-in' }),
    persona: h('textarea', { value: b.persona, rows: 5, placeholder: 'You are Ops. You watch the servers and…' }),
    model: h('input', { value: b.model, list: 'models', placeholder: 'default: Claude Opus 5.6' }),
    root: h('input', { value: b.root, placeholder: 'its own folder under ~/.valmiki' }),
    approve: h('select', {}, ['ask', 'edits', 'judge', 'auto'].map(v => h('option', { value: v, textContent: { ask: 'Ask before every action', edits: 'File edits run, the rest ask', judge: 'A small model allows what fits your ask', auto: 'Run everything' }[v], selected: v === b.approve }))),
    mcp: h('textarea', { value: b.mcp || '', rows: 3, className: 'mono', placeholder: '{"github": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"]}}' }),
    voice: h('select', {}, h('option', { value: '', textContent: 'Default' }), voiceInfo.voices.map(v => h('option', { value: v, textContent: v, selected: v === b.voice }))),
    web: b.web,
  };
  const save = async () => {
    const body = { name: f.name.value.trim(), emoji: f.emoji.value.trim(), persona: f.persona.value, model: f.model.value.trim(), approve: f.approve.value, web: f.web ? 1 : 0, voice: f.voice.value, mcp: f.mcp.value.trim(), ...(f.root.value.trim() ? { root: f.root.value.trim() } : {}) };
    if (!body.name) return alert('A bot needs a name');
    let r; try { r = isNew ? await post('/bots', body) : await api(`/bots/${b.id}`, { method: 'PATCH', body }); } catch (e) { return alert(e.message); }
    close(); await loadHome();
    if (isNew) openBot(r.id); else if (S.thread) openThread(S.thread.id);
  };
  sheet(h('h2', { textContent: isNew ? 'New bot' : `${b.emoji} ${b.name}` }), await modelList(),
    h('div', { className: 'row2' }, field('Emoji', f.emoji), field('Name', f.name)), field('Persona', f.persona, 'Who the bot is, what it does, how it should answer.'),
    field('Model', f.model), field('Folder it works in', f.root), field('Approvals', f.approve),
    voiceInfo.tts ? field('Voice', f.voice, `Spoken by ${voiceInfo.tts}.`) : null,
    toggle('Web tools', !!b.web, v => f.web = v, 'Search and read the web.'),
    field('MCP servers', f.mcp, 'JSON: a name for each server, with a command and args, or a url.'),
    isNew ? null : acts(btn('Memory…', () => memorySheet(b)), btn('Secrets…', () => secretsSheet(b))),
    acts(isNew ? null : btn('Delete', async () => { if (confirm(`Delete ${b.name} and its chats?`)) { await api(`/bots/${b.id}`, { method: 'DELETE' }); close(); home(); } }, 'danger'),
      btn('Cancel', close), btn(isNew ? 'Create' : 'Save', save, 'primary')));
}

async function memorySheet(b) {
  const t = h('textarea', { value: (await api(`/bots/${b.id}/memory`)).text, rows: 14, className: 'mono', placeholder: 'Nothing remembered yet.' });
  sheet(h('h2', { textContent: `${b.emoji} ${b.name} remembers` }), field('Notes', t, 'One fact per line. Edit or delete lines; the bot reads this every turn.'),
    acts(btn('Download', () => h('a', { href: URL.createObjectURL(new Blob([t.value])), download: `${b.id}-memory.md` }).click()), btn('Cancel', close),
      btn('Save', async () => { await api(`/bots/${b.id}/memory`, { method: 'PUT', body: { text: t.value } }); close(); }, 'primary')));
}

async function secretsSheet(b) {
  const ss = await api(`/bots/${b.id}/secrets`);
  sheet(h('h2', { textContent: `${b.emoji} ${b.name} secrets` }),
    h('ul', { className: 'sheet-list' }, ss.length ? ss.map(s => h('li', {}, h('span', { className: 'grow' }, h('b', { textContent: s.name }), h('br'), h('small', { textContent: s.origin })),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete secret', ariaLabel: 'Delete secret', onclick: async () => { await api(`/bots/${b.id}/secrets/${s.name}`, { method: 'DELETE' }); secretsSheet(b); } }, ico('trash'))))
      : h('li', { className: 'muted none', textContent: 'None. A bot asks for one on a card when it needs it.' })),
    acts(btn('Close', close)));
}

const STATUS = { todo: 'To do', doing: 'In progress', review: 'In review', blocked: 'Blocked', done: 'Done' };
async function tasksSheet() {
  const ts = await api('/tasks'), owner = (v = '') => h('select', {}, h('option', { value: '', textContent: 'Me' }), S.bots.map(b => h('option', { value: b.id, textContent: `${b.emoji} ${b.name}`, selected: b.id === v })));
  const title = h('input', { placeholder: 'e.g. Draft the Q1 plan' }), body = h('textarea', { rows: 2, placeholder: 'Details' }), who = owner();
  const patch = (t, d) => api(`/tasks/${t.id}`, { method: 'PATCH', body: d }).then(tasksSheet, e => alert(e.message));
  const li = t => h('li', { onclick: () => { if (t.thread) { close(); openThread(t.thread); } } },
    h('span', { className: 'grow' }, h('b', { textContent: t.title }), h('br'), h('small', { textContent: [botOf(t.bot)?.name || 'You', t.note].filter(Boolean).join(' · ') })),
    h('select', { ariaLabel: 'Status', onclick: ev => ev.stopPropagation(), onchange: ev => patch(t, { status: ev.target.value }) }, Object.entries(STATUS).map(([v, l]) => h('option', { value: v, textContent: l, selected: v === t.status }))),
    h('button', { type: 'button', className: 'icon sm', title: 'Delete task', ariaLabel: 'Delete task', onclick: async ev => { ev.stopPropagation(); await api(`/tasks/${t.id}`, { method: 'DELETE' }); tasksSheet(); } }, ico('trash')));
  sheet(h('h2', { textContent: 'Tasks' }),
    ...Object.entries(STATUS).filter(([v]) => ts.some(t => t.status === v)).flatMap(([v, l]) => [h('div', { className: 'lbl', textContent: l }), h('ul', { className: 'sheet-list' }, ts.filter(t => t.status === v).map(li))]),
    ts.length ? null : h('p', { className: 'muted', textContent: 'No tasks yet. Pick a bot as owner and it starts at once.' }),
    field('New task', title), body, field('Owner', who),
    acts(btn('Close', close), btn('Add', async () => { try { await post('/tasks', { title: title.value, body: body.value, bot: who.value }); tasksSheet(); } catch (e) { alert(e.message); } }, 'primary')));
  $('#sheet-body').dataset.k = 'tasks';
}

async function roomSheet(r) {
  const isNew = !r, have = new Set(r ? r.members : S.bots.map(b => b.id));
  const title = h('input', { value: r ? r.title : '', placeholder: 'e.g. Trip planning' });
  const boxes = S.bots.map(b => h('label', { className: 'pick' }, h('input', { type: 'checkbox', value: b.id, checked: have.has(b.id) }), av(b, false, 'mini'), h('span', { textContent: b.name })));
  const save = async () => {
    const members = boxes.map(l => l.querySelector('input')).filter(i => i.checked).map(i => i.value);
    try {
      const out = isNew ? await post('/rooms', { title: title.value.trim() || 'Room', members }) : await api(`/threads/${r.id}`, { method: 'PATCH', body: { title: title.value.trim(), members } });
      close(); await loadHome(); openThread(out.id);
    } catch (e) { alert(e.message); }
  };
  sheet(h('h2', { textContent: isNew ? 'New room' : r.title }), field('Name', title),
    h('div', { className: 'lbl', textContent: 'Members · the first one leads and answers when nobody is @mentioned' }), h('div', { className: 'picks' }, boxes),
    acts(isNew ? null : btn('Delete room', async () => { if (confirm('Delete this room and its messages?')) { await api(`/threads/${r.id}`, { method: 'DELETE' }); close(); home(); } }, 'danger'),
      btn('Cancel', close), btn(isNew ? 'Create' : 'Save', save, 'primary')));
}

function newSheet() {
  sheet(h('h2', { textContent: 'New' }),
    h('div', { className: 'big-choice' },
      h('button', { type: 'button', onclick: () => botSheet() }, h('span', {}, ico('bot')), h('b', { textContent: 'Bot' }), h('small', { textContent: 'One agent with its own persona, model and folder' })),
      h('button', { type: 'button', onclick: () => roomSheet() }, h('span', {}, ico('room')), h('b', { textContent: 'Room' }), h('small', { textContent: 'Several bots in one chat, handing work to each other' }))),
    acts(btn('Cancel', close)));
}

async function schedSheet(bot) {
  const ss = await api('/schedules' + (bot ? `?bot=${bot}` : '')), name = id => botOf(id)?.name || id;
  const prompt = h('input', { placeholder: 'e.g. summarise new GitHub issues' }), every = h('input', { placeholder: '2h, daily@07:30, mon,fri@09:00, once@2026-12-24 09:00 or hook' });
  const watch = h('input', { type: 'url', placeholder: 'https://example.com/pricing' });
  const when = s => !s.on_ ? 'paused' : s.every === 'hook' ? 'webhook' : new Date(s.next * 1000).toLocaleString([], { dateStyle: 'short', timeStyle: 'short' });
  const copyHook = s => { const u = `${location.origin}/hook/${s.id}?k=${s.hook}`, show = () => window.prompt('POST to this URL to run the schedule:', u);   // no clipboard over plain HTTP
    navigator.clipboard ? navigator.clipboard.writeText(u).then(() => alert('Webhook URL copied. POST to it to run this schedule.'), show) : show(); };
  sheet(h('h2', { textContent: bot ? `Schedules · ${name(bot)}` : 'Schedules' }),
    h('ul', { className: 'sheet-list' }, ss.length ? ss.map(s => h('li', { onclick: () => { close(); openThread(s.thread); } },
      h('span', { className: 'grow' }, h('b', { textContent: `${bot ? '' : (botOf(s.bot)?.emoji || '') + ' ' + name(s.bot) + ' · '}${s.every}${s.watch ? ' · watches a page' : ''}` }), h('br'),
        h('small', { textContent: s.prompt }), h('br'), h('small', { className: 'muted', textContent: s.runs ? `${s.runs} run${s.runs > 1 ? 's' : ''}, last ${ago(s.last)} ago` : 'no runs yet' })),
      h('small', { className: 'li-meta', textContent: when(s) }),
      h('button', { type: 'button', className: 'icon sm', title: 'Copy webhook URL', ariaLabel: 'Copy webhook URL', textContent: '⚓', onclick: ev => { ev.stopPropagation(); copyHook(s); } }),
      h('input', { type: 'checkbox', role: 'switch', checked: !!s.on_, title: s.on_ ? 'Pause' : 'Resume', ariaLabel: s.on_ ? 'Pause schedule' : 'Resume schedule', onclick: ev => ev.stopPropagation(),
        onchange: async ev => { try { await api(`/schedules/${s.id}`, { method: 'PATCH', body: { on: ev.target.checked } }); } catch (e) { alert(e.message); } schedSheet(bot); } }),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete schedule', ariaLabel: 'Delete schedule', onclick: async ev => { ev.stopPropagation(); await api(`/schedules/${s.id}`, { method: 'DELETE' }); schedSheet(bot); } }, ico('trash')))) : h('li', { className: 'muted none', textContent: 'None yet. Ask a bot to remind you, or add one here.' })),
    bot ? field('Prompt', prompt) : null, bot ? field('Every', every, 'hook runs only when its webhook is called.') : null, bot ? field('Watch a page', watch, 'Optional. Runs only when this page changed.') : null,
    acts(btn('Close', close), bot ? btn('Add', async () => { try { await post('/schedules', { bot, prompt: prompt.value, every: every.value, watch: watch.value.trim(), thread: S.thread?.id }); schedSheet(bot); } catch (e) { alert(e.message); } }, 'primary') : null));
}

// ---------- settings: voice, notifications, theme ----------
const b64u = s => Uint8Array.from(atob((s + '='.repeat((4 - s.length % 4) % 4)).replace(/-/g, '+').replace(/_/g, '/')), c => c.charCodeAt(0));
async function pushState() {
  if (!('serviceWorker' in navigator) || !('PushManager' in window) || !isSecureContext) return 'unsupported';
  const { key } = await api('/push');
  if (!key) return 'off-server';
  const reg = await navigator.serviceWorker.ready;
  return (await reg.pushManager.getSubscription()) ? 'on' : 'off';
}
async function setPush(on) {
  const reg = await navigator.serviceWorker.ready, cur = await reg.pushManager.getSubscription();
  if (!on) { if (cur) { await api('/push/sub', { method: 'DELETE', body: cur.toJSON() }); await cur.unsubscribe(); } return; }
  if (await Notification.requestPermission() !== 'granted') throw new Error('Notifications are blocked for this site.');
  const { key } = await api('/push');
  const s = cur || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64u(key) });
  await post('/push/sub', s.toJSON());
}
function theme(v) { v === 'auto' ? document.documentElement.removeAttribute('data-theme') : document.documentElement.dataset.theme = v; store.set('vk.theme', v); }

async function settingsSheet() {
  const [ps, tg] = await Promise.all([pushState().catch(() => 'unsupported'), api('/telegram').catch(() => ({}))]);
  const why = { unsupported: 'Needs HTTPS and an installed app (on iOS, Add to Home Screen first).', 'off-server': 'Install valmiki[push] on the server.' }[ps];
  const th = h('select', { onchange: e => theme(e.target.value) }, ['auto', 'light', 'dark'].map(v => h('option', { value: v, textContent: v[0].toUpperCase() + v.slice(1), selected: v === store.get('vk.theme', 'auto') })));
  sheet(h('h2', { textContent: 'Settings' }),
    toggle('Read replies aloud', Voice.auto, v => { Voice.auto = v; store.set('vk.speak', v ? '1' : '0'); if (!v) Voice.stop(); },
      Voice.server ? `Voices from ${Voice.server} on the server.` : 'Voices from this device.'),
    ps === 'on' || ps === 'off' ? toggle('Notifications', ps === 'on', async v => { try { await setPush(v); } catch (e) { alert(e.message); settingsSheet(); } }, 'When a bot asks for approval or finishes while the app is closed.')
      : h('div', { className: 'muted' }, h('b', { textContent: 'Notifications · ' }), why),
    field('Theme', th),
    tg.on ? h('div', { className: 'muted' }, h('b', { textContent: 'Telegram · ' }), tg.linked ? 'linked. ' : 'not linked. ',
      tg.linked ? btn('Unlink', async () => { await api('/telegram/link', { method: 'DELETE' }); settingsSheet(); }) : btn('Link Telegram', async () => { const { code } = await post('/telegram/link'); alert(`Send ${code} to your valmiki bot in Telegram within 10 minutes.`); })) : null,
    acts(btn('Unpair this device', async () => { if (confirm('Unpair this device?')) { await post('/unpair').catch(() => {}); location.reload(); } }, 'danger'), btn('Done', close, 'primary')));
}

// ---------- pairing & boot ----------
async function pair(token) {
  const r = await fetch('/api/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
  if (!r.ok) { $('#pair-err').textContent = 'That token did not match.'; return false; }
  return true;
}

async function boot() {
  theme(store.get('vk.theme', 'auto'));
  const hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get('t')) { await pair(hash.get('t')); history.replaceState(null, '', location.pathname); }
  try { await loadHome(); } catch { return; }
  connect();
  api('/voice').then(v => { voiceInfo = v; Voice.server = v.tts; Voice.stt = v.stt; $('#mic').hidden = !Voice.canListen(); $('#call-btn').hidden = !Voice.canListen(); }).catch(() => {});
  const t = new URLSearchParams(location.hash.slice(1)).get('thread');
  t ? openThread(t).catch(home) : S.bots.length === 1 && !S.rooms.length ? openBot(S.bots[0].id).catch(home) : show('home');
}

for (const e of document.querySelectorAll('[data-i]')) e.prepend(ico(e.dataset.i));
$('#pair-form').onsubmit = async e => { e.preventDefault(); if (await pair($('#pair-token').value.trim())) boot(); };
$('#back').onclick = () => { Call.end(); home(); };
$('#threads-btn').onclick = chatSheet;
$('#chat-who').onclick = chatSheet;
$('#call-btn').onclick = () => Call.on ? Call.end() : Call.start();
$('#hangup').onclick = Call.end;
$('#add-bot').onclick = newSheet;
$('#sched-all').onclick = () => schedSheet();
$('#settings').onclick = settingsSheet;
$('#tasks-btn').onclick = tasksSheet;
$('#composer').onsubmit = send;
$('#input').oninput = grow;
$('#input').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) send(e); };
$('#file').onchange = attach;
$('#mic').onclick = dictate;
$('#stop').onclick = () => post(`/threads/${S.thread.id}/cancel`);
$('#sheet').onclick = e => { if (e.target === $('#sheet')) close(); };
if ('speechSynthesis' in window) speechSynthesis.onvoiceschanged = () => {};
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('sw.js');
boot();
