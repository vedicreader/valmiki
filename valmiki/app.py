"The HTTP API, the SSE stream and the PWA, on Starlette."
import asyncio, contextlib, hashlib, hmac, json, os, re, secrets, time
from pathlib import Path
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from .hub import OPUS, Hub, decode_image
from .pages import Snapshot
from .sched import Scheduler
from .seeds import seed
from .store import NEVER, STATUS, Store, next_at
from .telegram import telegram
from .tools import slug
from . import computers, integrations, mcpx, vault, voice

__all__ = ['mk_app', 'token_for', 'fanout']

WEB = Path(__file__).parent/'web'
OPEN = ('/', '/app.js', '/app.css', '/manifest.webmanifest', '/sw.js', '/icon.svg', '/api/pair', '/api/health')
COOKIE = 'vk'
APPROVE = ('ask', 'edits', 'judge', 'auto')
PAGE_CSP = "sandbox allow-scripts allow-popups allow-forms; default-src 'self' 'unsafe-inline' data: blob: https:"   #: a bot's page runs scripts but never as the paired device

MAX_PAGE = 2 * 1024 * 1024
SHARE_HEADERS = {'Content-Security-Policy': "sandbox; default-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
                 'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff', 'X-Robots-Tag': 'noindex, nofollow'}

def token_for(home):
    "The pairing token in `home/token`, made on first use."
    p = Path(home)/'token'
    if not p.exists(): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(secrets.token_urlsafe(24)); p.chmod(0o600)
    return p.read_text().strip()

def authed(req, token):
    got = req.cookies.get(COOKIE) or req.headers.get('authorization', '').removeprefix('Bearer ').strip() or req.query_params.get('t', '')
    return hmac.compare_digest(got.encode(), token.encode())

class Auth:
    "Require pairing except for the shell, webhooks and public snapshot reads."
    def __init__(self, app, token): self.app, self.token = app, token
    async def __call__(self, scope, recv, send):
        if scope['type'] != 'http' or scope['path'] in OPEN or scope['path'].startswith('/hook/'): return await self.app(scope, recv, send)
        public = scope['method'] in ('GET', 'HEAD') and re.fullmatch(r'/api/shared/[0-9a-f]{64}', scope['path'])
        if public or authed(Request(scope), self.token): return await self.app(scope, recv, send)
        await JSONResponse({'error': 'pair this device first'}, 401)(scope, recv, send)

def ok(x=True): return JSONResponse(x)
def err(msg, code=400): return JSONResponse({'error': msg}, code)

def fanout(*fns):
    "One `notify` that calls each of `fns` that is not None."
    fns = [f for f in fns if f]
    def notify(*a):
        for f in fns:
            try: f(*a)
            except Exception as e: print('valmiki notify:', e)
    return notify if fns else None

def num(req, k, d=0):
    "Query param `k` as an int, `d` when absent or not a number."
    try: return int(req.query_params.get(k, d))
    except ValueError: return d

def thread_row(store, hub, t):
    last = store.last_msg(t['id'])
    return {**t, 'members': store.members(t['id']), 'busy': hub.busy(t['id']), 'last': (last or {}).get('text', '')[:120]}

def bot_problem(d):
    "Why a bot's fields are bad, or ''."
    if d.get('approve', 'ask') not in APPROVE: return f"approve must be one of {', '.join(APPROVE)}"
    if d.get('mcp') and not mcpx.servers(d): return 'mcp must be a JSON object of servers, each with a command or a url'
    return ''

def mk_routes(store, hub, token, push_key=None, sched=None, tg=None):
    "Every route, as closures over `store` and `hub`."
    async def body(req):
        try: return await req.json()
        except Exception: return {}

    def page(req): return FileResponse(WEB/'index.html')
    def health(req): return ok({'ok': True})

    async def pair(req):
        d = await body(req)
        if not hmac.compare_digest(str(d.get('token', '')).encode(), token.encode()): return err('wrong token', 401)
        r = ok({'paired': True})
        r.set_cookie(COOKIE, token, max_age=400*86400, httponly=True, samesite='lax', secure=req.url.scheme == 'https')
        return r

    def unpair(req):
        r = ok({'paired': False}); r.delete_cookie(COOKIE); return r

    def bots(req):
        return ok([{**b, 'threads': len(store.threads(b['id'])), 'busy': any(hub.busy(t['id']) for t in store.threads(b['id']))} for b in store.bots()])

    async def add_bot(req):
        d = await body(req)
        if not str(d.get('name', '')).strip(): return err('a bot needs a name')
        if why := bot_problem(d): return err(why)
        b = store.add_bot(**{k: d[k] for k in ('name', 'emoji', 'persona', 'model', 'root', 'approve', 'web', 'max_cost', 'voice') if k in d})
        if d.get('mcp'): b = store.set_bot(b['id'], mcp=d['mcp'])
        hub.pub('', type='BOTS')
        return ok(b)

    async def edit_bot(req):
        id = req.path_params['bot']
        if not store.bot(id): return err('no such bot', 404)
        if req.method == 'DELETE':
            for t in store.threads(id): hub.drop(t['id'])
            await asyncio.to_thread(hub.computers.configure, id, 'off')
            store.del_bot(id)
        else:
            d = await body(req)
            if why := bot_problem(d): return err(why)
            store.set_bot(id, **d); hub.reset_bot(id)
        hub.pub('', type='BOTS')
        return ok(store.bot(id) or {})

    async def computer(req):
        b, manager = req.path_params['bot'], hub.computers
        if req.method == 'POST' and req.headers.get('content-type', '').split(';')[0] != 'application/json': return err('JSON required', 415)
        data = await body(req) if req.method == 'POST' else {}
        if not isinstance(data, dict): return err('Expected a JSON object')
        def handle():
            if not store.bot(b): return err('no such bot', 404)
            try:
                if req.method == 'GET': result = manager.status(b)
                elif data.get('action') == 'configure':
                    with hub.lock:
                        if any((store.thread(t) or {}).get('bot') == b or b in store.members(t) for t in hub.runs):
                            return err('Wait for the bot to finish first', 409)
                        manager.configure(b, data.get('mode'))
                        hub.reset_bot(b)
                    result = manager.status(b)
                else: result = manager.control(b, data.get('action'), data.get('arg'))
            except computers.Conflict as e: return err(str(e), 409)
            except computers.Unavailable as e: return err(str(e), 503)
            except ValueError as e: return err(str(e))
            return JSONResponse(result, headers={'Cache-Control':'no-store'})
        return await asyncio.to_thread(handle)

    def threads(req): return ok([thread_row(store, hub, t) for t in store.threads(req.path_params['bot'])])

    def add_thread(req):
        if not store.bot(b := req.path_params['bot']): return err('no such bot', 404)
        return ok(store.add_thread(b))

    def rooms(req): return ok([thread_row(store, hub, t) for t in store.rooms()])

    async def add_room(req):
        d = await body(req)
        members = [b for b in d.get('members', []) if store.bot(b)]
        if len(members) < 2: return err('a room needs two bots or more')
        r = store.add_room(str(d.get('title') or 'Room').strip(), members)
        hub.pub('', type='BOTS')
        return ok(thread_row(store, hub, r))

    async def thread(req):
        id = req.path_params['thread']
        if (t := store.thread(id)) is None: return err('no such thread', 404)
        if req.method == 'DELETE': hub.cancel(id); hub.drop(id); store.del_thread(id); return ok()
        if req.method == 'PATCH':
            d = await body(req)
            if 'members' in d and t['bot'] == '' and hub.busy(id): return err('wait for the turn to finish, or stop it, before changing members', 409)
            if 'title' in d: store.set_thread(id, title=d['title'])
            if 'members' in d and t['bot'] == '':
                store.set_thread(id, members=[b for b in d['members'] if store.bot(b)]); hub.drop(id)
            if 'model' in d:
                try: hub.set_model(id, d['model'])
                except Exception as e: return err(str(e))
            return ok(store.thread(id))
        ms = store.msgs(id, num(req, 'after'), before=num(req, 'before') or None)
        more = bool(ms) and ms[0]['id'] > (store.first_msg_id(id) or 0)
        return ok({**thread_row(store, hub, t), 'model_name': hub.model_name(id), 'msgs': ms, 'more': more, 'waiting': hub.waiting(id)})

    def export(req):
        id = req.path_params['thread']
        if store.thread(id) is None: return err('no such thread', 404)
        return PlainTextResponse(store.export(id), media_type='text/markdown; charset=utf-8', headers={'Content-Disposition': f'attachment; filename="{id}.md"'})

    async def send(req):
        d, id = await body(req), req.path_params['thread']
        text = str(d.get('text', '')).strip()
        try: imgs = [decode_image(s) for s in d.get('images') or []]
        except ValueError as e: return err(str(e))
        if not text and not imgs: return err('empty message')
        try: return ok({'state': await asyncio.to_thread(hub.send, id, text or 'What is in this picture?', imgs, d.get('to') or None)})
        except KeyError: return err('no such thread', 404)

    def cancel(req): hub.cancel(req.path_params['thread']); return ok()

    async def answer(req):
        d = await body(req)
        done = hub.answer(req.path_params['thread'], req.path_params['ask'], bool(d.get('ok')), d.get('note', ''), bool(d.get('session')))
        return ok({'answered': done})

    def schedules(req): return ok(store.schedules(req.query_params.get('bot')))

    def preview(req):
        every = req.query_params.get('every', '').strip().lower()
        try:
            at = next_at(every)
            local = None if at == NEVER else time.strftime('%Y-%m-%d %H:%M', time.localtime(at))
        except (ValueError, OverflowError, OSError) as e: return err(str(e))
        return ok({'every': every, 'next': None if at == NEVER else at, 'local': local})

    async def add_schedule(req):
        d = await body(req)
        bot, prompt, th = str(d.get('bot', '')), str(d.get('prompt', '')).strip(), d.get('thread')
        if not store.bot(bot): return err('no such bot', 404)
        if not prompt: return err('a schedule needs a prompt')
        w = str(d.get('watch') or '')
        try: next_at(d.get('every', ''), watch=w)
        except ValueError as e: return err(str(e))
        if th and not ((t := store.thread(th)) and (t['bot'] == bot or bot in store.members(th))): return err(f'{bot} is not in that chat')
        s = store.add_schedule(bot, th or store.add_thread(bot, f"⏰ {prompt[:50]}")['id'], prompt, d['every'], w)
        return JSONResponse(s, headers={'Cache-Control': 'no-store'})

    def runs(req): return ok(store.runs(req.path_params.get('id'), max(1, min(100, num(req, 'n', 20))), req.query_params.get('bot')))

    async def email(req):
        id = req.path_params['id']
        auth = req.headers.get('authorization', '')
        row = store.one("select email_digest from schedules where id=? and every='email'", id)
        if not row or not auth.startswith('Bearer ') or not hmac.compare_digest(hashlib.sha256(auth[7:].encode()).digest(), row['email_digest']):
            return err('invalid provider credentials', 401)
        raw = bytearray()
        async for chunk in req.stream():
            if len(raw) + len(chunk) > 65536: return err('email exceeds 64 KiB', 413)
            raw.extend(chunk)
        try: d = json.loads(raw)
        except (ValueError, RecursionError): return err('invalid email JSON')
        if not isinstance(d, dict): return err('expected an email object')
        sender, subject, text = d.get('From', d.get('from', '')), d.get('Subject', d.get('subject', '')), d.get('TextBody', d.get('text', ''))
        if not all(isinstance(v, str) for v in (sender, subject, text)) or not text.strip(): return err('expected plain text email')
        payload = json.dumps({'from': sender[:256], 'subject': subject[:256], 'text': text[:4000]})
        if not sched.fire(id, payload, email=True): return err('schedule paused or chat unavailable', 409)
        return ok({'started': True})

    async def hook(req):
        s = store.schedule(req.path_params['id'])
        if not s or not s['hook'] or not hmac.compare_digest(req.query_params.get('k', '').encode(), s['hook'].encode()): return err('no such hook', 404)
        if not sched.fire(s['id'], (await req.body()).decode(errors='replace')): return err('schedule paused or chat unavailable', 409)
        return ok({'started': True})

    # pages a bot saved, served sandboxed
    def pages(req): return ok(sorted(p.stem for p in (store.bot_dir(req.path_params['bot'])/'pages').glob('*.html')) if store.bot(req.path_params['bot']) else [])

    def page_file(req):
        p = store.bot_dir(req.path_params['bot'])/'pages'/f"{slug(req.path_params['page'])}.html"
        if not store.bot(req.path_params['bot']) or not p.exists(): return err('no such page', 404)
        if req.method == 'DELETE':
            p.unlink()
            store.revoke_page(req.path_params['bot'], p.stem)
            return ok()
        return Response(p.read_bytes(), media_type='text/html; charset=utf-8', headers={'Content-Security-Policy': PAGE_CSP, 'Cache-Control': 'no-store'})

    def snapshot(req):
        bot, page = req.path_params['bot'], req.path_params['page']
        if not store.bot(bot) or slug(page) != page: return err('no such page', 404)
        if req.method == 'DELETE':
            store.revoke_page(bot, page)
            return ok()
        if req.method == 'POST' and req.headers.get('content-type', '').partition(';')[0].lower() != 'application/json':
            return err('share with application/json')
        p = store.home.resolve()/'bots'/bot/'pages'/f'{page}.html'
        try:
            if not p.is_file() or p.resolve() != p: return err('no such page', 404)
            info = p.stat()
            with p.open('rb') as f:
                if info.st_nlink != 1 or not os.path.samestat(info, os.fstat(f.fileno())): return err('no such page', 404)
                source = f.read(MAX_PAGE + 1)
        except OSError: return err('no such page', 404)
        if len(source) > MAX_PAGE: return err('page exceeds 2 MiB', 413)
        snap = Snapshot(source.decode(errors='replace'))
        if req.method != 'POST':
            return JSONResponse({'text': ' '.join(''.join(snap.text).split())[:12000]}, headers={'Cache-Control': 'no-store'})
        link, expires = secrets.token_hex(32), time.time() + 86400
        store.share_page(bot, page, hashlib.sha256(link.encode()).hexdigest(), expires, ''.join(snap.html))
        return JSONResponse({'url': f'/api/shared/{link}', 'expires': expires}, headers={'Cache-Control': 'no-store'})

    def shared(req):
        row = store.shared_page(hashlib.sha256(req.path_params['link'].encode()).hexdigest())
        if not row: return err('no such share', 404)
        return Response(row['html'], media_type='text/html', headers=SHARE_HEADERS)

    async def memory(req):
        if not store.bot(id := req.path_params['bot']): return err('no such bot', 404)
        p = store.memory_path(id)
        if req.method == 'PUT':
            p.parent.mkdir(parents=True, exist_ok=True); p.write_text(str((await body(req)).get('text', '')).strip() + '\n')
        return ok({'text': p.read_text() if p.exists() else ''})

    # the shared task board
    def tasks(req): return ok(store.tasks())

    async def add_task(req):
        d = await body(req)
        if not (title := str(d.get('title', '')).strip()): return err('a task needs a title')
        if (b := d.get('bot', '')) and not store.bot(b): return err('no such bot', 404)
        t = store.add_task(title, str(d.get('body', '')), b)
        if b: await asyncio.to_thread(hub.assign, t['id'])
        hub.pub('', type='TASKS')
        return ok(store.task(t['id']))

    async def edit_task(req):
        if not store.task(id := req.path_params['id']): return err('no such task', 404)
        if req.method == 'DELETE': store.del_task(id)
        else:
            d = await body(req)
            try: store.set_task(id, **d)
            except ValueError as e: return err(str(e))
            if d.get('bot') and store.bot(d['bot']) and store.task(id)['status'] == 'todo': await asyncio.to_thread(hub.assign, id)
        hub.pub('', type='TASKS')
        return ok(store.task(id) or {})

    async def connections(req):
        b = req.path_params['bot']
        if not store.bot(b): return err('no such bot', 404)
        if req.method == 'GET':
            catalog = [dict(id=k, **v) for k, v in integrations.CATALOG.items()]
            return ok(dict(catalog=catalog, connected=integrations.connected(store, b)))
        if req.method == 'DELETE':
            if not store.one('delete from integrations where bot=? and name=? returning name', b, req.path_params['name']):
                return err('not connected', 404)
            return ok()
        raw = bytearray()
        async for chunk in req.stream():
            if len(raw) + len(chunk) > integrations.MAX_IMPORT: return err('import exceeds 256 KiB', 413)
            raw.extend(chunk)
        try: data = json.loads(raw)
        except (ValueError, RecursionError): return err('invalid JSON')
        try: integrations.connect(store, hub.fernet, b, data)
        except ValueError as e: return err(str(e))
        return ok()

    # secrets: names and origins out, values only in
    def secrets_(req): return ok(store.q('select name, origin, at from secrets where bot=? order by name', req.path_params['bot']))

    async def save_secret(req):
        d, b = await body(req), req.path_params['bot']
        if not store.bot(b): return err('no such bot', 404)
        if not (v := str(d.get('value', ''))): return err('empty secret')
        try: vault.save(store, hub.fernet, b, str(d.get('name', '')), str(d.get('origin', '')), v)
        except ValueError as e: return err(str(e))
        if (m := d.get('msg')): store.set_meta(int(m), saved=True)
        return ok({'saved': True})

    def del_secret(req): store.q('delete from secrets where bot=? and name=?', req.path_params['bot'], req.path_params['name']); return ok()

    def tg_info(req): return ok({'on': tg is not None, 'linked': bool(store.pref('tg.chat'))})
    def tg_link(req):
        if tg is None: return err('set VALMIKI_TELEGRAM to a BotFather token first', 409)
        if req.method == 'DELETE': store.set_pref('tg.chat', ''); return ok()
        return ok({'code': tg.link_code()})

    async def edit_schedule(req):
        id = req.path_params['id']
        if req.method == 'DELETE': store.del_schedule(id); return ok()
        if store.schedule(id) is None: return err('no such schedule', 404)
        try: return ok(store.set_schedule_on(id, bool((await body(req)).get('on'))))
        except ValueError as e: return err(str(e))

    async def models(req):
        from ramabana.core import available_models
        try: rows = await asyncio.to_thread(available_models, False, 3600)
        except Exception as e: return err(str(e), 500)
        return ok(rows if any(r['value'] == OPUS for r in rows) else [{'value': OPUS, 'label': 'claude-opus-5-6', 'provider': 'claude', 'source': 'Claude Code', 'name': 'Claude Opus 5.6'}, *rows])

    def voice_info(req): return ok({'tts': voice.tts_provider(), 'stt': voice.stt_provider(), 'voices': voice.VOICES})

    async def tts(req):
        d = await body(req)
        b = store.bot(d.get('bot', '')) or {}
        try: audio, mime = await asyncio.to_thread(voice.speak, str(d.get('text', '')), b.get('voice', ''))
        except Exception as e: return err(str(e), 503)
        return Response(audio, media_type=mime, headers={'Cache-Control': 'no-store'})

    async def stt(req):
        try: return ok({'text': await asyncio.to_thread(voice.transcribe, await req.body(), req.headers.get('content-type', 'audio/webm'))})
        except Exception as e: return err(str(e), 503)

    def push_info(req): return ok({'key': push_key})

    async def push_sub(req):
        d = await body(req)
        if not d.get('endpoint'): return err('no endpoint')
        (store.del_sub(d['endpoint']) if req.method == 'DELETE' else store.add_sub(d))
        return ok()

    async def events(req):
        s = hub.bus.sub()
        async def gen():
            try:
                yield 'retry: 2000\n\n'
                while True:
                    try: e = await asyncio.wait_for(s[1].get(), 15)
                    except asyncio.TimeoutError: yield ': ping\n\n'; continue
                    yield f'data: {json.dumps(e, ensure_ascii=False, default=str)}\n\n'
            finally: hub.bus.unsub(s)
        return StreamingResponse(gen(), media_type='text/event-stream', headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no'})

    R = Route
    return [R('/', page), R('/api/health', health), R('/api/pair', pair, methods=['POST']), R('/api/unpair', unpair, methods=['POST']),
            R('/api/bots', bots), R('/api/bots', add_bot, methods=['POST']), R('/api/bots/{bot}', edit_bot, methods=['PATCH', 'DELETE']),
            R('/api/bots/{bot}/computer', computer, methods=['GET', 'POST']),
            R('/api/bots/{bot}/threads', threads), R('/api/bots/{bot}/threads', add_thread, methods=['POST']),
            R('/api/rooms', rooms), R('/api/rooms', add_room, methods=['POST']),
            R('/api/voice', voice_info), R('/api/tts', tts, methods=['POST']), R('/api/stt', stt, methods=['POST']),
            R('/api/push', push_info), R('/api/push/sub', push_sub, methods=['POST', 'DELETE']),
            R('/api/threads/{thread}', thread, methods=['GET', 'PATCH', 'DELETE']), R('/api/threads/{thread}/send', send, methods=['POST']),
            R('/api/threads/{thread}/cancel', cancel, methods=['POST']), R('/api/threads/{thread}/export', export), R('/api/threads/{thread}/asks/{ask}', answer, methods=['POST']),
            R('/api/schedules', schedules), R('/api/schedules', add_schedule, methods=['POST']), R('/api/schedules/{id}', edit_schedule, methods=['PATCH', 'DELETE']),
            R('/api/schedules/preview', preview), R('/api/runs', runs), R('/api/schedules/{id}/runs', runs),
            R('/hook/{id}', hook, methods=['POST']), R('/hook/email/{id}', email, methods=['POST']),
            R('/api/bots/{bot}/pages', pages), R('/p/{bot}/{page}', page_file, methods=['GET', 'DELETE']), R('/api/bots/{bot}/memory', memory, methods=['GET', 'PUT']),
            R('/api/bots/{bot}/pages/{page}/text', snapshot), R('/api/bots/{bot}/pages/{page}/share', snapshot, methods=['POST', 'DELETE']),
            R('/api/shared/{link}', shared),
            R('/api/tasks', tasks), R('/api/tasks', add_task, methods=['POST']), R('/api/tasks/{id}', edit_task, methods=['PATCH', 'DELETE']),
            R('/api/bots/{bot}/integrations', connections, methods=['GET', 'POST']), R('/api/bots/{bot}/integrations/{name}', connections, methods=['DELETE']),
            R('/api/bots/{bot}/secrets', secrets_), R('/api/bots/{bot}/secrets', save_secret, methods=['POST']), R('/api/bots/{bot}/secrets/{name}', del_secret, methods=['DELETE']),
            R('/api/telegram', tg_info), R('/api/telegram/link', tg_link, methods=['POST', 'DELETE']),
            R('/api/models', models), R('/api/events', events), Mount('/', StaticFiles(directory=WEB))]

def mk_app(home, mk=None, notify=None, sched=True, push=True, tg=None):
    "The app over `home`: store, hub, scheduler, pairing token, Web Push and Telegram. Seeds the assistant on first run."
    from .push import vapid_keys, web_push
    store = Store(home)
    store.q("update runs set status='interrupted',outcome='Server restarted' where status='running'")
    if not store.bots(): seed(store)
    wp = web_push(store, home) if push else None
    hub = Hub(store, **({'mk': mk} if mk else {}), notify=fanout(notify, wp), fernet=vault.fernet(home))
    sc, tg = Scheduler(store, hub), tg(store, hub) if tg else telegram(store, hub)
    token = token_for(home)
    @contextlib.asynccontextmanager
    async def life(app):
        if sched: sc.start()
        if tg and sched: tg.start()
        try: yield
        finally: sc.stop(); tg and tg.stop(); hub.close()
    app = Starlette(routes=mk_routes(store, hub, token, vapid_keys(home)[0] if wp else None, sc, tg), middleware=[Middleware(Auth, token=token)], lifespan=life)
    app.state.store, app.state.hub, app.state.token, app.state.sched, app.state.tg = store, hub, token, sc, tg
    return app
