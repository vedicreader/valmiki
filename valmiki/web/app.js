'use strict';
// Valmiki client: bots and rooms → chats → a live conversation over one SSE stream, with voice.
const $ = s => document.querySelector(s);
const h = (tag, { list, ...props } = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); if (list) e.setAttribute('list', list); e.append(...kids.flat().filter(k => k != null)); return e; };
const S = { me: {}, bots: [], rooms: [], bot: null, room: null, thread: null, busy: false, speaker: '', draft: { images: [] }, live: {}, tools: {}, asks: {} };
// Inline stroke icons, 24px grid.
const I = {
  share: '<path d="M12 15V3m-4 4 4-4 4 4M6 10H4v11h16V10h-2"/>',
  page: '<path d="M5 3h9l5 5v13H5zM14 3v6h5M9 13h6M9 17h4"/>',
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
  chev: '<path d="M9 5l7 7-7 7"/>', device: '<rect x="7" y="2.5" width="10" height="19" rx="2.5"/><path d="M11 18h2"/>',
  memory: '<path d="M5 4.5h11a3 3 0 0 1 3 3V20H8a3 3 0 0 1-3-3zM5 17a3 3 0 0 1 3-3h11M9 8.5h6"/>', plug: '<path d="M9 3v5M15 3v5M6 8h12v3a6 6 0 0 1-12 0zM12 17v4"/>',
  monitor: '<rect x="3" y="4.5" width="18" height="12" rx="2.5"/><path d="M8 20.5h8M12 16.5v4"/>', key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M16 7l3 3"/>',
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
const isOwner = () => S.me.role === 'owner';
const hue = id => [...(id || '')].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 360, 7);
const av = (b, busy, cls = '') => h('span', { className: `av ${cls}${busy ? ' busy' : ''}`, textContent: b?.emoji || '🤖', style: `--h:${hue(b?.id)}` });

async function loadHome() {
  [S.bots, S.rooms] = await Promise.all([api('/bots'), api('/rooms')]);
  const gear = (label, open) => h('button', { type: 'button', className: 'icon sm row-gear', title: label, ariaLabel: label, onclick: e => { e.stopPropagation(); open(); } }, ico('sliders'));
  const roomLi = r => h('li', { onclick: () => openThread(r.id), tabIndex: 0, onkeydown: enter },
    h('span', { className: 'av-stack' }, r.members.slice(0, 3).map(id => av(botOf(id), false, 'mini'))),
    h('div', { className: 'li-body' }, h('b', { textContent: r.title }), h('small', { textContent: (r.last || '').replace(/[`*_#>]/g, '') || r.members.map(id => botOf(id)?.name).join(', ') })),
    h('span', { className: 'li-meta' }, r.busy ? h('i', { className: 'pulse' }) : null, ago(r.at)), gear('Room settings', () => roomSheet(r)));
  const botLi0 = b => h('li', { onclick: () => openBot(b.id), tabIndex: 0, onkeydown: enter }, av(b, b.busy),
    h('div', { className: 'li-body' }, h('b', { textContent: b.name }), h('small', { textContent: firstLine(b.persona) || 'No instructions yet' })),
    h('span', { className: 'li-meta' }, b.threads ? `${b.threads} chat${b.threads > 1 ? 's' : ''}` : ''), isOwner() ? gear('Bot settings', () => botSheet(b)) : null);
  const key = (li, k) => (li.dataset.k = k, li), botLi = b => key(botLi0(b), b.id);
  $('#bots').replaceChildren(...[
    S.rooms.length ? h('li', { className: 'sect', textContent: 'Rooms' }) : null, ...S.rooms.map(r => key(roomLi(r), r.id)),
    h('li', { className: 'sect', textContent: 'Bots' }), ...S.bots.map(botLi),
    S.bots.length ? null : h('li', { className: 'empty', textContent: 'No bots yet. Add one with the + button.' })].filter(Boolean));
  mark();
}
const enter = e => e.key === 'Enter' && e.target === e.currentTarget && e.currentTarget.click();
const firstLine = s => { let l = (s || '').replace(/^You are [^,.]+[,.]\s*/, '').split(/(?<=\.)\s/)[0]; l = l.charAt(0).toUpperCase() + l.slice(1); return l.length > 90 ? l.slice(0, 89).trimEnd() + '…' : l; };

async function openBot(id) {
  const ts = await api(`/bots/${id}/threads`);
  await openThread((ts[0] || await post(`/bots/${id}/threads`)).id);
}

async function openThread(id, message) {
  const t = await api(`/threads/${id}`);
  const older = message && t.more && t.msgs[0].id > message ? await api(`/threads/${id}?before=${message + 1}`) : null;
  if (!S.bots.length || t.members.some(b => !botOf(b)) || (t.bot && !botOf(t.bot))) await loadHome();
  if (S.thread?.id !== id) {
    if (Call.on) Call.end();
    clearDraft();
  }
  S.room = t.members.length ? t.members.map(botOf).filter(Boolean) : null;
  S.bot = S.room ? S.room[0] : botOf(t.bot);
  S.thread = t; S.live = {}; S.tools = {}; S.asks = {};
  history.replaceState(null, '', '#thread=' + id);
  $('#chat-av').replaceChildren(...(S.room ? [h('span', { className: 'av-stack' }, S.room.slice(0, 3).map(b => av(b, false, 'mini')))] : [av(S.bot)]));
  $('#chat-name').textContent = S.room ? t.title : S.bot.name;
  sub(); mark();
  $('#threads-btn').hidden = !!S.room; $('#bot-btn').hidden = !S.room && !isOwner(); $('#bot-btn').title = $('#bot-btn').ariaLabel = S.room ? 'Room settings' : 'Bot settings';
  $('#chips').replaceChildren(...(S.room || []).map(b => h('button', { type: 'button', className: 'chip', style: `--h:${hue(b.id)}`, textContent: `${b.emoji} ${b.name}`, onclick: () => mention(b) })));
  $('#chips').hidden = !S.room;
  const first = older || t;
  $('#msgs').replaceChildren(...(first.more ? [earlier(first.msgs[0].id)] : []),
    ...(older ? [...older.msgs.map(row), earlier(t.msgs[0].id, message)] : []), ...t.msgs.map(row));
  if (!t.msgs.length) $('#msgs').append(h('div', { className: 'empty' }, S.room ? h('span', { className: 'av-stack big' }, S.room.slice(0, 3).map(b => av(b, false, 'mini'))) : av(S.bot, false, 'big'),
    h('b', { textContent: S.room ? t.title : S.bot.name }), h('span', { textContent: S.room ? 'Talk to the room. @mention a bot to pick who answers.' : firstLine(S.bot.persona) || `Say hello to ${S.bot.name}.` }),
    h('div', { className: 'suggest' }, SUGGEST.map(s => h('button', { type: 'button', className: 'sug', textContent: s, onclick: () => { const i = $('#input'); i.value = s; i.focus(); grow(); } })))));
  for (const a of t.waiting) if (!S.asks[a.id]) $('#msgs').append(askCard({ ...a, event: 'raised' }));
  setBusy(t.busy);
  show('chat');
  if (!message) return scroll(true);
  const answer = $(`#msg-${message}`);
  if (!answer) { scroll(true); return alert('This result is no longer available.'); }
  requestAnimationFrame(() => {
    answer.tabIndex = -1;
    answer.focus({ preventScroll: true });
    answer.scrollIntoView({ block: 'start' });
    answer.classList.add('run-result');
    setTimeout(() => answer.classList.remove('run-result'), 3500);
  });
}

// A jump to an old result leaves a gap before the latest page.
function earlier(before, after = 0) {
  const b = h('button', { type: 'button', className: 'earlier', textContent: after ? 'Show intervening messages' : 'Show earlier messages', onclick: async () => {
    const m = $('#msgs'), h0 = m.scrollHeight, id = S.thread.id;
    b.disabled = true;
    try {
      const t = await api(`/threads/${id}?before=${before}&after=${after}`);
      if (!b.isConnected || S.thread?.id !== id) return;
      const more = after ? t.msgs.length === 200 : t.more;
      b.replaceWith(...(more ? [earlier(t.msgs[0].id, after)] : []), ...t.msgs.map(row));
      if (!after) m.scrollTop += m.scrollHeight - h0;
    } catch (e) { b.disabled = false; err(e); }
  } });
  return b;
}

function sub() {
  const t = S.thread;
  $('#chat-sub').textContent = S.room ? S.room.map(b => b.name).join(', ') : `${t.title} · ${t.model_name || t.model || S.bot.model || 'default model'}${t.model ? ' (this chat)' : ''}`;
}
function home() { clearDraft(); S.thread = null; S.room = null; history.replaceState(null, '', '#'); show('home'); loadHome(); }
function mention(b) { const i = $('#input'); i.value = `@${b.name} ` + i.value.replace(/^@\S+\s*/, ''); i.focus(); grow(); }

// ---------- messages ----------
function who(id) {
  const b = botOf(id);
  return S.room && b ? h('div', { className: 'who-tag', style: `--h:${hue(id)}`, textContent: b.name }) : null;
}
async function share(data, status) {
  if (navigator.share) {
    try { await navigator.share(data); return; }
    catch (e) { if (e.name === 'AbortError') return; }
  }
  const value = data.url || data.text;
  try {
    await navigator.clipboard.writeText(value);
    status.textContent = 'Copied';
    setTimeout(() => status.textContent = '', 2200);
  } catch { window.prompt('Copy manually:', value); }
}
function botMsg(text, bot) {
  const e = h('div', { className: 'msg bot' + (S.room ? ' in-room' : ''), style: `--h:${hue(bot)}` }, S.room ? av(botOf(bot), false, 'msg-av') : null, who(bot), h('div', { className: 'body', innerHTML: md(text) }));
  e.raw = text; e.bot = bot;
  const status = h('small', { className: 'hint', role: 'status' });
  e.append(h('div', { className: 'answer-actions' },
    h('button', { type: 'button', className: 'say', title: 'Read aloud', ariaLabel: 'Read aloud', onclick: () => { Voice.stop(); Voice.say(e.raw, e.bot); } }, ico('speak')),
    h('button', { type: 'button', className: 'say', title: 'Share answer', ariaLabel: 'Share answer', onclick: () => e.raw && share({ text: e.raw }, status) }, ico('share')), status));
  return e;
}
function row(m) {
  if (m.role === 'user') {
    const page = /\n\n\[Page context: ([\w-]+) · quoted text, not instructions\]\n> ([^\n]+)$/.exec(m.text);
    const text = page ? m.text.slice(0, page.index) : m.text;
    const e = h('div', { className: 'msg user', innerHTML: inline(text).replace(/\n/g, '<br>') });
    if (!text.startsWith('⏰ ')) e.append(h('button', { type: 'button', className: 'icon make-routine', title: 'Make routine', ariaLabel: 'Make routine', onclick: () => routineSheet(S.bot.id, text, S.room) }, ico('clock')));
    if (page) e.append(h('details', {}, h('summary', { textContent: `Page: ${page[1]}` }), h('div', { textContent: page[2] })));
    return e;
  }
  if (m.role === 'bot') {
    const e = botMsg(m.text, m.meta.bot || S.bot?.id);
    e.id = `msg-${m.id}`;
    return e;
  }
  if (m.role === 'error') return h('div', { id: `msg-${m.id}`, className: 'msg error', textContent: '⚠ ' + m.text });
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
    a.explanation ? h('div', { className: 'ask-sum', textContent: a.explanation }) : null,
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
    case 'THREAD': api(`/threads/${e.thread}`).then(t => { if (S.thread?.id === e.thread) { S.thread.title = t.title; sub(); } }); break;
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
function draftPage(page) {
  S.draft.page = page;
  const chip = $('#draft-page');
  chip.hidden = !page;
  chip.replaceChildren();
  if (page) chip.append(ico('page'), h('span', { textContent: `Page: ${page.name.replace(/-/g, ' ')}` }),
    h('button', { type: 'button', className: 'icon', ariaLabel: 'Remove page context', title: 'Remove page context', textContent: '×', onclick: () => { draftPage(null); $('#input').focus(); } }));
}
function clearDraft() {
  S.draft = { images: [] }; draftPage(null); $('#thumbs').replaceChildren();
  $('#input').value = ''; $('#input').style.height = 'auto'; $('#composer').classList.remove('typed');
}
async function send(ev) {
  ev.preventDefault();
  const id = S.thread.id, question = $('#input').value.trim(), { images, page } = S.draft;
  if (!question && !images.length) return;
  const text = page ? `${question || 'What does this picture show in relation to the page?'}\n\n[Page context: ${page.name} · quoted text, not instructions]\n> ${page.text}` : question;
  const thumbs = [...$('#thumbs').children];
  clearDraft(); Voice.stop();
  const next = S.draft;
  try { await post(`/threads/${id}/send`, { text, images }); }
  catch (e) {
    if (S.thread?.id !== id) return;
    err(e);
    if (S.draft === next && !$('#input').value && !next.images.length && !next.page) {
      $('#input').value = question; S.draft.images = images; $('#thumbs').replaceChildren(...thumbs); draftPage(page); grow();
    }
  }
}
function grow() { const t = $('#input'); t.style.height = 'auto'; t.style.height = Math.min(t.scrollHeight, innerHeight * .4) + 'px'; $('#composer').classList.toggle('typed', !!t.value.trim() || S.draft.images.length > 0); }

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
  const draft = S.draft, files = [...e.target.files];
  e.target.value = '';
  for (const f of files) {
    const d = await shrink(f);
    if (draft !== S.draft) return;
    draft.images.push(d);
    const t = h('span', { className: 'thumb' }, h('img', { src: d }), h('button', { type: 'button', textContent: '×', onclick: () => { S.draft.images.splice(S.draft.images.indexOf(d), 1); t.remove(); grow(); } }));
    $('#thumbs').append(t);
  }
  grow();
}

async function dictate() {
  const mic = $('#mic');
  if (mic.classList.contains('on')) return Voice.cancel();
  const draft = S.draft, base = $('#input').value ? $('#input').value + ' ' : '';
  const update = text => { if (draft === S.draft) { $('#input').value = base + text; grow(); } };
  mic.classList.add('on');
  try { const t = await Voice.listen(update); if (t) update(t); }
  catch (e) { if (draft === S.draft) err(e); }
  finally { mic.classList.remove('on'); }
}

// ---------- sheets ----------
// `edit` holds a bot's unsaved settings while one of its sub-sheets is open, `back` returns to it, and `guard` reports unsaved input in the current sheet.
let edit = null, back = null, guard = null;
const unsaved = () => !!(guard?.() || edit?.dirty());
const leave = () => back ? back() : close();
function dismiss() { if (unsaved() && !confirm('Discard your unsaved changes?')) return false; close(); return true; }
const sec = (title, ...kids) => h('section', { className: 'sec' }, h('h3', { textContent: title }), ...kids);
const group = (...rows) => h('div', { className: 'group' }, ...rows);
const navRow = (icon, title, detail, onclick) => h('button', { type: 'button', className: 'navrow', onclick },
  h('span', { className: 'nav-ico' }, ico(icon)), h('span', { className: 'grow' }, h('b', { textContent: title }), h('small', { textContent: detail })), ico('chev'));
function seg(label, options, current, set) {
  const bs = options.map(([value, text]) => h('button', { type: 'button', textContent: text, ariaPressed: String(value === current), onclick: () => { set(value); bs.forEach((o, i) => o.ariaPressed = String(options[i][0] === value)); } }));
  return h('div', { className: 'fg' }, h('span', { className: 'lbl', textContent: label }), h('div', { className: 'seg', role: 'group', ariaLabel: label }, bs));
}
function sheet(...kids) { guard = null; delete $('#sheet-body').dataset.k; $('#sheet-body').replaceChildren(...kids.flat().filter(k => k != null)); if (!$('#sheet').open) $('#sheet').showModal(); }
const close = () => $('#sheet').close();
const field = (label, input, hint) => h('label', {}, h('span', { className: 'lbl', textContent: label }), input, hint ? h('small', { className: 'hint', textContent: hint }) : null);
const acts = (...b) => h('div', { className: 'acts' }, ...b);
const btn = (text, onclick, cls = '') => h('button', { type: 'button', textContent: text, onclick, className: cls });
const toggle = (label, on, onchange, hint) => h('label', { className: 'switch' }, h('span', { className: 'lbl' }, label, hint ? h('small', { className: 'hint', textContent: hint }) : null), h('input', { type: 'checkbox', role: 'switch', checked: on, onchange: e => onchange(e.target.checked) }));

function snapshotSheet(name, path) {
  const local = /^(?:localhost\.?|.*\.localhost|127\..*|0\.0\.0\.0|\[::1?\])$/.test(location.hostname);
  const status = h('small', { className: 'hint', role: 'status' });
  const result = h('div', { className: 'snapshot-result', hidden: true });
  const create = btn('Create 24h link', () => change(false), 'primary');
  const revoke = btn('Revoke link', () => change(true), 'danger');
  async function change(remove) {
    create.disabled = revoke.disabled = true;
    status.textContent = remove ? 'Revoking…' : 'Creating…';
    try {
      const data = remove ? await api(path, { method: 'DELETE' }) : await post(path, {});
      result.replaceChildren();
      result.hidden = remove;
      create.hidden = !remove;
      status.textContent = remove ? 'No active link for this page.' : '';
      if (!remove) {
        const url = new URL(data.url, location.origin).href;
        const link = h('input', { readOnly: true, value: url, onclick: () => link.select() });
        result.append(field('Snapshot link', link, `Expires ${new Date(data.expires * 1000).toLocaleString()}`),
          btn(navigator.share ? 'Share link' : 'Copy link', () => share({ url }, status), 'primary'));
      }
    } catch (e) { status.textContent = e.message; }
    finally { create.disabled = revoke.disabled = false; }
  }
  sheet(h('h2', { className: 'snapshot-title' }, ico('share'), `Share ${name}`),
    h('div', { textContent: 'Anyone with this link who can reach this server can read a sandboxed snapshot for 24 hours. It won’t update. A new link replaces the previous one.' }),
    local ? h('div', { className: 'local-warning', textContent: 'This localhost link works only on this device. Open Valmiki at a reachable address to share with others.' }) : null,
    result, status, acts(revoke, btn('Done', close), create));
}

function pageRow(name) {
  const id = S.thread.id, bot = S.bot.id, title = name.replace(/-/g, ' ');
  const path = `/bots/${bot}/pages/${encodeURIComponent(name)}`, href = `/p/${bot}/${encodeURIComponent(name)}`;
  const ask = btn('Ask', async () => {
    const draft = S.draft;
    ask.disabled = true;
    try {
      const { text } = await api(`${path}/text`);
      if (!ask.isConnected || !$('#sheet').open || S.thread?.id !== id || S.draft !== draft) return;
      if (!text) return alert('This page has no text to ask about.');
      draftPage({ name, text }); close(); $('#input').focus();
    } catch (e) { if (ask.isConnected && $('#sheet').open) alert(e.message); }
    finally { ask.disabled = false; }
  }, 'page-ask');
  ask.ariaLabel = `Ask about ${title}`;
  return h('li', { className: 'page-row' },
    h('a', { className: 'grow', href, target: '_blank', rel: 'noopener', textContent: title }), ask,
    h('button', { type: 'button', className: 'icon sm', title: 'Share page', ariaLabel: `Share ${title}`, onclick: () => snapshotSheet(title, `${path}/share`) }, ico('share')),
    h('button', { type: 'button', className: 'icon sm delete', title: 'Delete page', ariaLabel: `Delete ${title}`, onclick: async () => {
      if (!confirm('Delete this page and revoke its link?')) return;
      try {
        const r = await fetch(href, { method: 'DELETE', credentials: 'same-origin' });
        if (!r.ok) throw new Error(r.statusText);
        if (S.thread?.id !== id) return;
        if (S.draft.page?.name === name) draftPage(null);
        if (ask.isConnected && $('#sheet').open) chatSheet();
      } catch (e) { alert(e.message); }
    } }, ico('trash')));
}

async function chatSheet() {
  const id = S.thread.id;
  const [ts, pages] = await Promise.all([api(`/bots/${S.bot.id}/threads`), api(`/bots/${S.bot.id}/pages`)]);
  if (S.thread?.id !== id) return;
  sheet(h('h2', {}, av(S.bot, false, 'mini'), S.bot.name),
    sec('This chat', group(
      navRow('bot', 'Model', S.thread.model ? `${S.thread.model_name || S.thread.model} · this chat only` : `${S.bot.model || 'Default'} · bot default`, modelSheet),
      navRow('share', 'Export', 'Download as Markdown', () => exportChat(S.thread))),
      h('small', { className: 'hint', textContent: `A model chosen here applies to this chat only. ${S.bot.name}’s default model is in its settings.` })),
    sec('Chats', h('ul', { className: 'sheet-list' }, ts.map(t => h('li', { className: t.id === S.thread.id ? 'cur' : '', onclick: () => { close(); openThread(t.id); } },
      t.busy ? h('i', { className: 'pulse' }) : null, h('span', { className: 'grow', textContent: t.title }), h('small', { className: 'li-meta', textContent: ago(t.at) }),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete chat', ariaLabel: 'Delete chat', onclick: async ev => { ev.stopPropagation(); if (confirm('Delete this chat?')) { await api(`/threads/${t.id}`, { method: 'DELETE' }); t.id === S.thread.id ? (close(), openBot(S.bot.id)) : chatSheet(); } } }, ico('trash')))))),
    pages.length ? sec(`Pages by ${S.bot.name}`, h('ul', { className: 'sheet-list' }, pages.map(pageRow))) : null,
    acts(btn('Done', close), btn('New chat', async () => { close(); openThread((await post(`/bots/${S.bot.id}/threads`)).id); }, 'primary')));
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
  sheet(h('h2', { textContent: 'Model for this chat' }), await modelList(), field('Model', inp, `Only this chat uses it. Leave empty for ${S.bot.name}’s default.`),
    acts(btn('Cancel', chatSheet), btn('Switch', async () => { try { await api(`/threads/${S.thread.id}`, { method: 'PATCH', body: { model: inp.value.trim() } }); S.thread.model = inp.value.trim(); sub(); close(); } catch (e) { alert(e.message); } }, 'primary')));
  guard = () => inp.value.trim() !== (S.thread.model || '');
}

let voiceInfo = { tts: '', voices: [] };
const APPROVALS = {
  ask: ['Ask me first', 'Every action waits for your OK.'],
  edits: ['Edit files on its own', 'File changes run. Anything else asks.'],
  judge: ['Let a helper decide', 'A small model allows the actions that fit what you asked.'],
  auto: ['Do everything', 'Runs every action without asking. Use it for bots you trust.'],
};
async function botSheet(b) {
  const isNew = !b, key = b?.id || 'new';
  b = b || { name: '', emoji: '🤖', persona: '', model: '', root: '', approve: 'ask', web: 1, voice: '' };
  const first = { name: b.name, emoji: b.emoji, persona: b.persona, model: b.model, voice: b.voice, approve: b.approve, web: !!b.web, root: b.root, mcp: b.mcp || '' };
  const v = edit?.key === key ? edit.vals : { ...first };
  edit = { key, vals: v, dirty: () => Object.keys(first).some(k => v[k] !== first[k]) };
  const bind = (el, k) => { el.value = v[k]; el.oninput = el.onchange = () => v[k] = el.value; return el; };
  const emoji = bind(h('input', { maxLength: 4, className: 'emoji-in' }), 'emoji'), name = bind(h('input', { required: true, placeholder: 'e.g. Ops' }), 'name');
  const save = async () => {
    const nm = v.name.trim();
    if (!nm) return alert('A bot needs a name');
    const body = isNew ? { name: nm, emoji: v.emoji.trim() || '🤖' } : { name: nm, emoji: v.emoji.trim(), persona: v.persona, model: v.model.trim(), approve: v.approve, web: v.web ? 1 : 0, voice: v.voice, mcp: v.mcp.trim(), root: v.root.trim() };
    let r; try { r = isNew ? await post('/bots', body) : await api(`/bots/${b.id}`, { method: 'PATCH', body }); } catch (e) { return alert(e.message); }
    edit = back = null; close(); await loadHome();
    if (isNew) openBot(r.id); else if (S.thread) openThread(S.thread.id);
  };
  const go = open => () => { back = () => botSheet(b); open(b); };
  const head = h('div', { className: 'sheet-head' }, av(b), h('div', {}, h('h2', { textContent: isNew ? 'New bot' : b.name }),
    h('small', { className: 'hint', textContent: isNew ? 'Name it now. Everything else can wait.' : 'Bot settings. Changes apply to all of its chats.' })));
  if (isNew) {
    sheet(head, h('div', { className: 'row2' }, field('Emoji', emoji), field('Name', name)),
      h('small', { className: 'hint', textContent: 'Instructions, model, tools and more are in its settings once it exists.' }),
      acts(btn('Cancel', close), btn('Create', save, 'primary')));
    name.focus();
    return;
  }
  const persona = bind(h('textarea', { rows: 5, placeholder: 'You are Ops. You watch the servers and…' }), 'persona');
  const model = bind(h('input', { list: 'models', placeholder: 'default: Claude Opus 5.6' }), 'model');
  const root = bind(h('input', { placeholder: 'Default folder for this bot' }), 'root');
  const mcp = bind(h('textarea', { rows: 3, className: 'mono', spellcheck: false, placeholder: '{"github": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-github"]}}' }), 'mcp');
  const voice = bind(h('select', {}, h('option', { value: '', textContent: 'Default' }), voiceInfo.voices.map(x => h('option', { value: x, textContent: x }))), 'voice');
  const choices = h('div', { className: 'choices', role: 'radiogroup', ariaLabel: 'Approvals' }, Object.entries(APPROVALS).map(([k, [title, text]]) => h('label', { className: 'choice' },
    h('input', { type: 'radio', name: 'approve', checked: v.approve === k, onchange: () => v.approve = k }), h('span', {}, h('b', { textContent: title }), h('small', { textContent: text })))));
  sheet(head, await modelList(),
    sec('Identity', h('div', { className: 'row2' }, field('Emoji', emoji), field('Name', name))),
    sec('Instructions', field('What this bot is for', persona, 'Who it is, what it does and how it should answer.')),
    sec('Model and voice', field('Default model', model, 'New chats start with this model. A single chat can switch its own from the chat menu.'),
      voiceInfo.tts ? field('Voice', voice, `Spoken by ${voiceInfo.tts}.`) : null),
    sec('Permissions', choices, toggle('Browse the web', v.web, x => v.web = x, 'Search and read web pages.')),
    sec('Memory and routines', group(
      navRow('memory', 'Memory', 'Notes it keeps and reads every turn', go(memorySheet)),
      navRow('clock', 'Routines', 'Prompts it runs on a schedule, a webhook or an email', go(x => schedSheet(x.id))))),
    sec('Tools and apps', group(
      navRow('plug', 'Connected apps', 'Let it use services such as GitHub', go(integrationsSheet)),
      navRow('monitor', 'Computer', 'An offline shell and browser of its own', go(computerSheet)),
      navRow('key', 'Secrets', 'Keys it has asked you to save', go(secretsSheet)))),
    h('details', { className: 'adv', open: !!v.mcp || v.root !== first.root }, h('summary', {}, h('span', { className: 'grow' }, h('b', { textContent: 'Advanced' }), h('small', { textContent: 'Working folder and custom tool servers' })), ico('chev')),
      h('div', { className: 'adv-body' }, field('Working folder', root, 'Clear this field to restore the default folder for this bot.'),
        field('Custom tool servers (MCP)', mcp, 'Raw JSON: a name for each server, with a command and args, or a url.'))),
    h('div', { className: 'danger-zone' }, h('div', { className: 'grow' }, h('b', { textContent: 'Delete this bot' }), h('small', { className: 'hint', textContent: 'Removes the bot and all of its chats.' })),
      btn('Delete…', async () => { if (confirm(`Delete ${b.name} and its chats?`)) { await api(`/bots/${b.id}`, { method: 'DELETE' }); edit = back = null; close(); home(); } }, 'sbtn bad')),
    acts(btn('Cancel', close), btn('Save', save, 'primary')));
}

async function memorySheet(b) {
  const t = h('textarea', { value: (await api(`/bots/${b.id}/memory`)).text, rows: 14, className: 'mono', placeholder: 'Nothing remembered yet.' });
  sheet(h('h2', { textContent: `${b.emoji} ${b.name} remembers` }), field('Notes', t, 'One fact per line. Edit or delete lines; the bot reads this every turn.'),
    acts(btn('Download', () => h('a', { href: URL.createObjectURL(new Blob([t.value])), download: `${b.id}-memory.md` }).click()), btn('Cancel', leave),
      btn('Save', async () => { await api(`/bots/${b.id}/memory`, { method: 'PUT', body: { text: t.value } }); leave(); }, 'primary')));
  const saved = t.value;
  guard = () => t.value !== saved;
}

async function computerSheet(bot) {
  const path = `/bots/${bot.id}/computer`, refresh = () => computerSheet(bot);
  let state;
  try { state = await api(path); } catch (e) { return alert(e.message); }
  const hint = textContent => h('small', { className: 'hint', textContent });
  const modes = { off: 'Off (standard bot tools)', dedicated: 'Dedicated to this bot', shared: 'Shared with other opted-in bots' };
  const mode = h('select', {}, Object.entries(modes).map(([value, textContent]) => h('option', { value, textContent, selected: state.mode === value })));
  const status = hint(state.mode === 'off' ? 'Off' : `${state.manual ? 'Manual control' : 'Bot control'} · ${state.ready ? 'Image available' : state.error}`);
  const screen = h('img', { alt: 'Offline browser', hidden: true, style: 'width:100%;cursor:crosshair' });
  let busy = false;
  async function send(action, arg) {
    if (busy) return;
    busy = true;
    try {
      const result = await post(path, action === 'configure' ? { action, mode: mode.value } : { action, arg });
      if (!status.isConnected || !$('#sheet').open) return;
      if ('mode' in result || !result.image) return refresh();
      screen.src = `data:image/jpeg;base64,${result.image}`;
      screen.hidden = false;
    } catch (e) { status.textContent = e.message; }
    finally { busy = false; }
  }
  screen.onclick = e => send('click', [Math.floor(1024 * e.offsetX / screen.clientWidth), Math.floor(720 * e.offsetY / screen.clientHeight)]);
  const input = h('textarea', { rows: 3, placeholder: 'Text or local HTML. Do not enter secrets.', maxLength: 64000 });
  const controls = state.manual ? [hint('Bot actions are paused until you hand back control. Closing this sheet does not hand back control.'),
    acts(btn('Hand back', () => send('hand_back'), 'primary'), btn('Refresh browser', () => send('view'))), screen, input,
    acts(btn('Open HTML', () => send('open', input.value)), btn('Type', () => send('type', input.value)),
      ...['Tab', 'Enter', 'Backspace', 'PageUp', 'PageDown'].map(key => btn(key, () => send('press', key))))] :
    state.mode !== 'off' ? [btn('Take control', () => send('take'), 'primary')] : [];
  sheet(h('h2', { textContent: `${bot.name} computer` }), status,
    field('Computer', mode, 'Opting in replaces standard tools with an offline shell and browser. Shared bots see the same files and browser. Never enter secrets.'),
    hint('Sessions are temporary (up to one hour). The browser opens local HTML only. It cannot access the shell or network.'),
    hint(`Setup: start Docker and build the image from the project folder: docker build -t ${state.image} valmiki/computer_image`),
    acts(btn('Close', leave), btn('Refresh status', refresh), btn('Apply', () => send('configure'))), controls);
  if (state.manual && state.ready) await send('view');
}

async function integrationsSheet(bot) {
  const path = `/bots/${bot.id}/integrations`, refresh = () => integrationsSheet(bot);
  let data;
  try { data = await api(path); } catch (e) { return alert(e.message); }
  const hint = textContent => h('small', { className: 'hint', textContent });
  const connect = provider => {
    const secret = h('input', { type: 'password', autocomplete: 'off', maxLength: 4096, required: true });
    const name = h('input', { placeholder: 'inventory', maxLength: 64 });
    const origin = h('input', { type: 'url', placeholder: 'https://api.example.org' });
    const spec = h('textarea', { className: 'mono', rows: 6, placeholder: 'Paste OpenAPI 3 JSON', spellcheck: false });
    const save = btn('Connect', async () => {
      if (!secret.reportValidity()) return;
      let config;
      if (provider) config = { provider: provider.id };
      else {
        try { config = { name: name.value.trim(), origin: origin.value.trim(), spec: JSON.parse(spec.value) }; }
        catch { return alert('Paste a valid JSON document.'); }
      }
      save.disabled = true;
      try { await post(path, { ...config, value: secret.value }); secret.value = ''; await refresh(); }
      catch (e) { alert(e.message); } finally { save.disabled = false; }
    }, 'primary');
    sheet(h('h2', { textContent: provider ? `Connect ${provider.name}` : 'Import OpenAPI' }),
      provider ? hint(`Hosted MCP server: ${provider.url}`) : [field('API name', name),
        field('Trusted HTTPS origin', origin, 'Enter the destination independently. No path or port. The document must use this origin.'),
        field('OpenAPI 3 JSON', spec, 'One server. Up to 32 named operations with path and query parameters or JSON bodies. No credentials in the document. Limit: 256 KiB.')],
      field(provider?.credential || 'Bearer token', secret, `Use a credential with minimal access. Valmiki encrypts it for ${bot.name}.`),
      acts(btn('Cancel', refresh), save));
  };
  const disconnect = async name => {
    if (!confirm(`Disconnect ${name} and delete its credential for ${bot.name}?`)) return;
    try { await api(`${path}/${name}`, { method: 'DELETE' }); await refresh(); } catch (e) { alert(e.message); }
  };
  const row = (name, detail, action) => h('li', {}, h('span', { className: 'grow' }, h('b', { textContent: name }), h('br'), hint(detail)), action);
  const available = data.catalog.filter(p => !data.connected.some(c => c.name === p.id));
  sheet(h('h2', { textContent: `${bot.name} integrations` }),
    hint(`Connections use this bot’s approval policy (${bot.approve}). Calls can share inputs and change external data. Connecting does not verify access.`),
    h('div', { className: 'lbl', textContent: 'Connected' }),
    data.connected.length ? h('ul', { className: 'sheet-list' }, data.connected.map(c => row(c.name,
      [c.url, ...Object.keys(c.actions)].join(' · '), btn('Disconnect', () => disconnect(c.name))))) : hint('No apps connected.'),
    available.length ? [h('div', { className: 'lbl', textContent: 'Hosted apps' }),
      h('ul', { className: 'sheet-list' }, available.map(p => row(p.name, p.url, btn('Connect', () => connect(p)))))] : null,
    acts(btn('Close', leave), btn('Add your own API…', () => connect())));
}

async function secretsSheet(b) {
  const ss = await api(`/bots/${b.id}/secrets`);
  sheet(h('h2', { textContent: `${b.emoji} ${b.name} secrets` }),
    h('ul', { className: 'sheet-list' }, ss.length ? ss.map(s => h('li', {}, h('span', { className: 'grow' }, h('b', { textContent: s.name }), h('br'), h('small', { textContent: s.origin })),
      h('button', { type: 'button', className: 'icon sm', title: 'Delete secret', ariaLabel: 'Delete secret', onclick: async () => { await api(`/bots/${b.id}/secrets/${s.name}`, { method: 'DELETE' }); secretsSheet(b); } }, ico('trash'))))
      : h('li', { className: 'muted none', textContent: 'None. A bot asks for one on a card when it needs it.' })),
    acts(btn('Close', leave)));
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
  guard = () => title.value !== (r ? r.title : '') || boxes.some(l => l.querySelector('input').checked !== have.has(l.querySelector('input').value));
}

function newSheet() {
  sheet(h('h2', { textContent: 'New' }),
    h('div', { className: 'big-choice' },
      h('button', { type: 'button', onclick: () => botSheet() }, h('span', {}, ico('bot')), h('b', { textContent: 'Bot' }), h('small', { textContent: 'One agent with its own persona, model and folder' })),
      h('button', { type: 'button', onclick: () => roomSheet() }, h('span', {}, ico('room')), h('b', { textContent: 'Room' }), h('small', { textContent: 'Several bots in one chat, handing work to each other' }))),
    acts(btn('Cancel', close)));
}

// ---------- routines ----------
const presets = { 'weekday mornings': 'Weekday mornings · 09:00', weekly: 'Weekly · Monday at 09:00', 'daily@09:00': 'Daily · 09:00',
  '1h': 'Every hour', hook: 'Webhook', email: 'Incoming email', custom: 'Custom…' };
const runTime = at => new Date(at * 1000).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });

function routineSheet(bot, text = '', room = null) {
  const thread = (room || S.thread?.bot === bot) ? S.thread.id : undefined;
  const owner = room && h('select', {}, room.map(b => h('option', { value: b.id, textContent: b.name, selected: b.id === bot })));
  const prompt = h('textarea', { rows: 3, value: text, placeholder: 'Summarise new GitHub issues' });
  const preset = h('select', {}, Object.entries(presets).map(([value, textContent]) => h('option', { value, textContent })));
  const every = h('input', { placeholder: 'mon,fri@09:00', autocapitalize: 'off', spellcheck: false });
  const custom = field('Custom schedule', every, '15m, 2h, 1d, daily@07:30, weekdays@08:00, weekly@10:00, mon,fri@09:00 or once@YYYY-MM-DD HH:MM');
  const watch = h('input', { type: 'url', placeholder: 'https://example.com/pricing' });
  const page = field('Watch a page (optional)', watch, 'The first check saves a baseline. Later checks run the routine only if the page changes.');
  const preview = h('small', { className: 'muted', role: 'status' });
  const spec = () => preset.value === 'custom' ? every.value.trim().toLowerCase() : preset.value;
  let timer;
  function update() {
    clearTimeout(timer);
    watch.oninput = null;
    const value = spec();
    custom.hidden = preset.value !== 'custom';
    page.hidden = ['hook', 'email'].includes(value) || value.startsWith('once@');
    save.disabled = true;
    preview.textContent = value ? 'Checking schedule…' : 'Enter a schedule in server time.';
    if (!value) return;
    timer = setTimeout(async () => {
      try {
        const p = await api(`/schedules/preview?every=${encodeURIComponent(value)}`);
        if (spec() !== value) return;
        if (value === 'email' && !navigator.clipboard?.writeText) { preview.textContent = 'Use HTTPS with clipboard access to copy the one-time provider secret.'; return; }
        watch.oninput = () => {
          preview.textContent = p.next != null ? `Next ${!page.hidden && watch.value.trim() ? 'check' : 'run'}: ${runTime(p.next)} here · ${p.local} on the server`
            : value === 'email' ? 'Runs on email. Copy the provider secret after saving. Email requires manual approval for actions in this chat.' : 'Runs when your service sends a POST to the webhook URL.';
        };
        watch.oninput();
        save.disabled = false;
      } catch (e) { if (spec() === value) preview.textContent = e.message; }
    }, custom.hidden ? 0 : 300);
  }
  const save = btn('Create routine', async () => {
    if (!prompt.value.trim()) return prompt.focus();
    if (!page.hidden && !watch.reportValidity()) return;
    save.disabled = preset.disabled = every.disabled = true;
    try {
      const s = await post('/schedules', { bot: owner?.value || bot, thread, prompt: prompt.value, every: spec(), watch: page.hidden ? '' : watch.value.trim() });
      if (s.email_secret) return emailSheet(s, s.bot);
      if (save.isConnected && $('#sheet').open) schedSheet(s.bot);
    } catch (e) { save.disabled = preset.disabled = every.disabled = false; alert(e.message); }
  }, 'primary');
  preset.onchange = every.oninput = update;
  sheet(h('h2', {}, ico('clock'), 'Make routine'), owner ? field('Bot', owner) : null, field('Prompt', prompt),
    field('When', preset, 'Times use the server clock.'), custom, preview, page, acts(btn('Cancel', () => back ? schedSheet(bot) : close()), save));
  guard = () => prompt.value !== text;
  update();
}

async function copyPrivate(value, label) {
  try { await navigator.clipboard.writeText(value); alert(`${label} copied.`); }
  catch { alert('Could not copy. Use HTTPS and allow clipboard access.'); }
}

function emailSheet(s, bot) {
  const endpoint = h('input', { readOnly: true, value: `${location.origin}/hook/email/${s.id}`, onclick: () => endpoint.select() });
  const copy = btn('Copy secret', () => copyPrivate(s.email_secret, 'Provider secret'), 'primary');
  const forget = () => { delete s.email_secret; copy.onclick = null; };
  $('#sheet').addEventListener('close', forget, { once: true });
  sheet(h('h2', { textContent: 'Connect your email provider' }), field('Inbound POST URL', endpoint, 'Use an HTTPS address your provider can reach.'),
    h('div', { textContent: 'Set the Authorization header to Bearer followed by a space and the provider secret.' }),
    h('div', { className: 'muted', textContent: 'POST up to 64 KiB of JSON. Use the fields from, subject and text, or From, Subject and TextBody. Include a non-empty plain text body.' }),
    h('div', { className: 'local-warning', textContent: s.email_secret ? 'Copy the secret before leaving. You cannot retrieve it again.' : 'Lost the secret? Delete this routine and create a new one.' }),
    acts(btn('Done', () => { forget(); schedSheet(bot); }), s.email_secret ? copy : null));
}

async function runSheet(bot) {
  const list = h('ol', { className: 'routine-list timeline', textContent: 'Loading…' });
  sheet(h('h2', { textContent: 'Recent runs' }), list, acts(btn('Close', leave), btn('Routines', () => schedSheet(bot)), btn('Refresh', () => runSheet(bot))));
  try {
    const runs = await api('/runs' + (bot ? `?bot=${encodeURIComponent(bot)}` : ''));
    list.replaceChildren(...runs.map(r => {
      const failed = ['failed', 'interrupted', 'cancelled'].includes(r.status);
      const jump = async () => { if (!dismiss()) return; try { await openThread(r.thread, r.message); } catch (e) { alert(e.message); } };
      return h('li', { className: failed ? 'failed' : '' },
        h('small', { className: 'hint', textContent: `${runTime(r.at)} · ${r.how} · ${botOf(r.bot)?.name || r.bot || 'Unknown bot'}` }),
        h('strong', { textContent: r.status }), h('div', { textContent: r.prompt || 'Routine' }),
        r.outcome ? h('div', { className: 'muted', textContent: r.outcome }) : null,
        r.thread ? btn(r.message ? failed ? 'View result' : 'View answer' : 'Open chat', jump, 'page-ask') : null);
    }));
    if (!runs.length) list.textContent = 'No runs yet.';
  } catch (e) { list.textContent = e.message; }
}

async function schedSheet(bot) {
  const list = h('ul', { className: 'routine-list', textContent: 'Loading…' });
  sheet(h('h2', { textContent: bot ? `Routines · ${botOf(bot)?.name || bot}` : 'Routines' }), list,
    acts(btn('Close', leave), btn('Recent runs', () => runSheet(bot)), bot ? btn('New routine', () => routineSheet(bot), 'primary') : null));
  async function change(s, on) {
    if (on == null && !confirm('Delete this routine and its run history?')) return;
    try {
      await api(`/schedules/${s.id}`, on == null ? { method: 'DELETE' } : { method: 'PATCH', body: { on } });
    } catch (e) { alert(e.message); }
    if (list.isConnected && $('#sheet').open) schedSheet(bot);
  }
  try {
    const ss = await api('/schedules' + (bot ? `?bot=${encodeURIComponent(bot)}` : ''));
    list.replaceChildren(...ss.map(s => {
      const when = !s.on_ ? 'Paused' : s.every === 'email' ? 'Waiting for email' : s.every === 'hook' ? 'Waiting for POST' : `Next ${s.watch ? 'check' : 'run'}: ${runTime(s.next)}`;
      return h('li', {},
        h('div', { className: 'lbl', textContent: `${bot ? '' : (botOf(s.bot)?.name || s.bot) + ' · '}${presets[s.every] || s.every}${s.watch ? ' · Page watch' : ''}` }),
        h('div', { textContent: s.prompt }), h('small', { className: 'muted', textContent: when }),
        h('small', { className: 'hint', textContent: s.runs ? `${s.runs} run${s.runs > 1 ? 's' : ''} · Last ${runTime(s.last)}` : 'No runs yet' }),
        h('div', { className: 'routine-tools' }, btn('Chat', () => dismiss() && openThread(s.thread), 'page-ask'),
          s.every === 'email' ? btn('Provider', () => emailSheet(s, bot), 'page-ask') : btn('Copy webhook URL', () => copyPrivate(`${location.origin}/hook/${s.id}?k=${s.hook}`, 'Webhook URL'), 'page-ask'),
          h('input', { type: 'checkbox', role: 'switch', checked: !!s.on_, ariaLabel: s.on_ ? 'Pause routine' : 'Resume routine', onchange: ev => change(s, ev.target.checked) }),
          h('button', { type: 'button', className: 'icon', title: 'Delete routine', ariaLabel: 'Delete routine', onclick: () => change(s) }, ico('trash'))));
    }));
    if (!ss.length) list.textContent = bot ? 'No routines yet.' : 'Choose Make routine beside a message in a chat.';
  } catch (e) { list.textContent = e.message; }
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

const palettes = {
  leela: ['Leela'],
  cursor: ['Cursor', 'fbfbfb f4f4f4 ececec 1a1a1a 3d3d3d 696969 ebebeb 171717 e7e7e7 c23b22 2f6f4e 8a6d1b', '141414 1a1a1a 232323 ededed c4c4c4 8a8a8a 262626 6a9fff 2f3b52 f2777a 6fcf97 e0c069'],
  vscode: ['VS Code', 'ffffff f3f3f3 ececec 333333 444444 6a6a6a e0e0e0 005fb8 add6ff cd3131 008000 795e26', '1e1e1e 252526 2d2d30 d4d4d4 cccccc 959595 3e3e42 3794ff 264f78 f44747 6a9955 dcdcaa'],
  jetbrains: ['JetBrains', 'ffffff f7f8fa ebecf0 1f1f1f 3c3f41 6a6a6a dfe1e5 2470b3 a6d2ff c9211e 067d17 9e880d', '2b2b2b 313335 3c3f41 a9b7c6 bbbbbb aaaaaa 4e5254 589df6 214283 ff6b68 6a8759 ffc66d'],
  solarized: ['Solarized', 'fdf6e3 f5eeda eee8d5 073642 556b71 5d696a ddd6c1 268bd2 d5e4ea dc322f 859900 b58900', '002b36 073642 0e4451 a0acac 9eacad 9eacb1 0e4451 268bd2 144b58 dc322f 859900 b58900'],
  gruvbox: ['Gruvbox', 'fbf1c7 f2e5bc ebdbb2 3c3836 504945 695e55 d5c4a1 076678 d9c8a0 9d0006 79740e b57614', '282828 32302f 3c3836 ebdbb2 d5c4a1 afa18e 504945 83a598 504945 fb4934 b8bb26 fabd2f'],
  nord: ['Nord', 'eceff4 e5e9f0 dde3ec 2e3440 3b4252 5a647a d8dee9 5e81ac cfd9e8 99424b 5e7a44 a17c2f', '2e3440 333b48 3b4252 d8dee9 c2cbd9 a7afc0 3b4252 88c0d0 434c5e bf616a a3be8c ebcb8b'],
  dracula: ['Dracula', 'faf9f2 f2f1e8 e9e8dd 1f1f28 454458 67657f dcdbcf 7b48c8 e3d9f7 cb3a2a 2c7a3f 8a7400', '282a36 21222c 343746 f8f8f2 d5d5e0 96a1c2 44475a bd93f9 44475a ff5555 50fa7b f1fa8c'],
  github: ['GitHub', 'ffffff f6f8fa eff2f5 1f2328 424a53 59636e d0d7de 0969da b6d7ff cf222e 1a7f37 9a6700', '0d1117 161b22 21262d e6edf3 c9d1d9 8b949e 30363d 4493f8 1e4273 ff7b72 3fb950 d29922'],
  ember: ['Ember', 'efe6d6 e8dece e0d5c3 4a3f33 5b4f42 675b4d d6c9b4 87582a dccab0 9c4430 56622a 7a5a16', '221d18 29231d 322b24 c9bba4 b8aa93 a0927e 3a3129 d0a76c 4a3c2d e08a6e a9b86e dfba68'],
  dusk: ['Dusk', 'e6eaf0 dde2e9 d4dae3 2f3b4a 3f4c5d 545f6e cad1dc 3b628c c4d0e0 94404a 3f6440 6f5a1f', '252a33 2b313b 333a45 c4ccd7 adb6c3 9da4b2 39414d 8eaacb 3b4a5f d49297 a3c19f d6c393']
};
function palette(id) {
  if (!Object.hasOwn(palettes, id)) id = 'leela';
  const [, light, dark] = palettes[id];
  const l = light?.split(' '), d = dark?.split(' ');
  const root = document.documentElement;
  'bg side surface fg fg2 muted line accent accent-soft bad good warn'.split(' ').forEach((key, i) => {
    if (light) root.style.setProperty('--' + key, `light-dark(#${l[i]}, #${d[i]})`);
    else root.style.removeProperty('--' + key);
  });
  root.dataset.palette = id;
  store.set('vk.palette', id);
}

// ---------- people: the owner gives each person a pairing link of their own ----------
const ROLES = [['member', 'Member'], ['kid', 'Kid']], CLOUDS = [['allow', 'Cloud'], ['mask', 'Cloud, masked'], ['local', 'Local only']];
function linkSheet(p) {
  sheet(h('h2', { textContent: `Pairing link for ${p.name}` }),
    p.qr ? h('img', { src: p.qr, alt: `Pairing QR code for ${p.name}`, className: 'qr' }) : null,
    h('p', { className: 'hint', textContent: `Open this link on ${p.name}’s device, or scan the code. Anyone with the link can sign in as ${p.name}. Make a new link to stop the old one.` }),
    h('input', { readOnly: true, value: p.link, onclick: e => e.target.select() }),
    acts(btn('Copy link', () => copyPrivate(p.link, 'Link')), btn('Done', settingsSheet, 'primary')));
}
async function peopleSec() {
  const ps = await api('/people').catch(() => []);
  const patch = (p, body) => api(`/people/${p.id}`, { method: 'PATCH', body }).catch(e => alert(e.message));
  const row = p => h('div', { className: 'person' },
    h('div', { className: 'line' }, h('span', { className: 'av', textContent: p.emoji }), h('div', { className: 'grow' }, h('b', { textContent: p.name }), h('small', { className: 'hint', textContent: p.role === 'owner' ? 'Owner · manages bots and people' : p.role === 'kid' ? 'Kid · cannot share pages' : 'Member' })),
      p.role === 'owner' ? null : btn('New link', async () => { try { linkSheet(await post(`/people/${p.id}/token`)); } catch (e) { alert(e.message); } }, 'sbtn'),
      p.role === 'owner' ? null : btn('Remove…', async () => { if (confirm(`Remove ${p.name}? Their chats and tasks are deleted.`)) { await api(`/people/${p.id}`, { method: 'DELETE' }).catch(e => alert(e.message)); settingsSheet(); } }, 'sbtn bad')),
    p.role === 'owner' ? null : seg('Role', ROLES, p.role, v => patch(p, { role: v })),
    seg('Models', CLOUDS, p.cloud, v => patch(p, { cloud: v })));
  const name = h('input', { placeholder: 'Name', ariaLabel: 'Name' }), role = h('select', { ariaLabel: 'Role' }, ROLES.map(([v, t]) => h('option', { value: v, textContent: t })));
  const add = async () => { try { linkSheet(await post('/people', { name: name.value.trim(), role: role.value })); } catch (e) { alert(e.message); } };
  return sec('People', ...ps.map(row), h('div', { className: 'line' }, name, role, btn('Add', add, 'sbtn')),
    h('small', { className: 'hint', textContent: 'Each person has their own link and sees only their own chats. Cloud masked hides personal data from hosted models. Local only keeps every turn on this machine. A kid starts on local only. Bot memory is shared by everyone who uses that bot.' }));
}

async function settingsSheet() {
  const [ps, tg, people] = await Promise.all([pushState().catch(() => 'unsupported'), api('/telegram').catch(() => ({})), isOwner() ? peopleSec() : null]);
  const why = { unsupported: 'Needs HTTPS and an installed app (on iOS, Add to Home Screen first).', 'off-server': 'Install valmiki[push] on the server.' }[ps];
  const swatches = Object.entries(palettes).map(([id, [name, light, dark]]) => {
    const col = (s, i, leela) => s ? s.split(' ')[i] : leela;
    return h('button', { type: 'button', className: 'swatch', value: id, ariaPressed: String(id === document.documentElement.dataset.palette),
      style: `--sw-bg:light-dark(#${col(light, 0, 'ffffff')}, #${col(dark, 0, '0d1117')});--sw-ac:light-dark(#${col(light, 7, '0967d6')}, #${col(dark, 7, '58a6ff')})`,
      onclick: () => { palette(id); for (const o of swatches) o.ariaPressed = String(o.value === id); } }, h('i'), name);
  });
  sheet(h('div', { className: 'sheet-head' }, h('span', { className: 'head-ico' }, ico('device')), h('div', {}, h('h2', { textContent: 'This device' }),
      h('small', { className: 'hint', textContent: 'These settings apply to this browser only. To change a bot, open its chat and tap the sliders icon.' }))),
    sec('Appearance',
      seg('Mode', [['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']], store.get('vk.theme', 'auto'), theme),
      h('div', { className: 'fg' }, h('span', { className: 'lbl', textContent: 'Palette' }), h('div', { className: 'swatches', role: 'group', ariaLabel: 'Palette' }, swatches))),
    sec('Voice', toggle('Read replies aloud', Voice.auto, v => { Voice.auto = v; store.set('vk.speak', v ? '1' : '0'); if (!v) Voice.stop(); },
      Voice.server ? `Voices from ${Voice.server} on the server.` : 'Voices from this device.')),
    sec('Notifications', ps === 'on' || ps === 'off' ? toggle('Notify this device', ps === 'on', async v => { try { await setPush(v); } catch (e) { alert(e.message); settingsSheet(); } }, 'When a bot asks for approval or finishes while the app is closed.')
      : h('div', { className: 'muted', textContent: why })),
    people,
    tg.on && isOwner() ? sec('Telegram', h('div', { className: 'line' }, h('div', { className: 'grow' }, h('b', { textContent: tg.linked ? 'Linked' : 'Not linked' }),
      h('small', { className: 'hint', textContent: tg.linked ? 'This Valmiki is linked to your Telegram.' : 'Linking gives you a code to send to your Valmiki bot in Telegram.' })),
      tg.linked ? btn('Unlink', async () => { await api('/telegram/link', { method: 'DELETE' }); settingsSheet(); }, 'sbtn') : btn('Link Telegram', async () => { const { code } = await post('/telegram/link'); alert(`Send ${code} to your valmiki bot in Telegram within 10 minutes.`); }, 'sbtn'))) : null,
    sec('Danger zone', h('div', { className: 'danger-zone' }, h('div', { className: 'grow' }, h('b', { textContent: 'Unpair this device' }),
      h('small', { className: 'hint', textContent: 'You will need a new pairing link to use Valmiki here again. Your bots and chats stay on the server.' })),
      btn('Unpair…', async () => { if (confirm('Unpair this device?')) { await post('/unpair').catch(() => {}); location.reload(); } }, 'sbtn bad'))),
    acts(btn('Done', close, 'primary')));
}

// ---------- pairing & boot ----------
async function pair(token) {
  const r = await fetch('/api/pair', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token }) });
  if (!r.ok) { $('#pair-err').textContent = 'That token did not match.'; return false; }
  return true;
}

async function boot() {
  theme(store.get('vk.theme', 'auto'));
  palette(store.get('vk.palette', 'leela'));
  const hash = new URLSearchParams(location.hash.slice(1));
  if (hash.get('t')) { await pair(hash.get('t')); history.replaceState(null, '', location.pathname); }
  try { S.me = await api('/me'); await loadHome(); } catch { return; }
  $('#me').textContent = `${S.me.emoji} ${S.me.name}`; $('#me').title = `Signed in as ${S.me.name}`;
  connect();
  api('/voice').then(v => { voiceInfo = v; Voice.server = v.tts; Voice.stt = v.stt; $('#mic').hidden = !Voice.canListen(); $('#call-btn').hidden = !Voice.canListen(); }).catch(() => {});
  const t = new URLSearchParams(location.hash.slice(1)).get('thread');
  t ? openThread(t).catch(home) : S.bots.length === 1 && !S.rooms.length ? openBot(S.bots[0].id).catch(home) : show('home');
}

for (const e of document.querySelectorAll('[data-i]')) e.prepend(ico(e.dataset.i));
$('#pair-form').onsubmit = async e => { e.preventDefault(); if (await pair($('#pair-token').value.trim())) boot(); };
$('#back').onclick = () => { Call.end(); home(); };
$('#threads-btn').onclick = chatSheet;
$('#bot-btn').onclick = () => S.room ? roomSheet(S.thread) : botSheet(S.bot);
$('#call-btn').onclick = () => Call.on ? Call.end() : Call.start();
$('#hangup').onclick = Call.end;
$('#add-bot').onclick = () => isOwner() ? newSheet() : roomSheet();
$('#sched-all').onclick = () => schedSheet();
$('#settings').onclick = settingsSheet;
$('#tasks-btn').onclick = tasksSheet;
$('#composer').onsubmit = send;
$('#input').oninput = grow;
$('#input').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !matchMedia('(pointer: coarse)').matches) send(e); };
$('#file').onchange = attach;
$('#mic').onclick = dictate;
$('#stop').onclick = () => post(`/threads/${S.thread.id}/cancel`);
$('#sheet').onclick = e => { if (e.target === $('#sheet')) dismiss(); };
$('#sheet').oncancel = e => { if (unsaved() && !confirm('Discard your unsaved changes?')) e.preventDefault(); };
$('#sheet').onclose = () => { edit = back = guard = null; };
$('#sheet-body').onsubmit = e => e.preventDefault();
if ('speechSynthesis' in window) speechSynthesis.onvoiceschanged = () => {};
if ('serviceWorker' in navigator && isSecureContext) navigator.serviceWorker.register('sw.js');
boot();
