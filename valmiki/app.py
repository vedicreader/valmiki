"The HTTP API, the SSE stream and the PWA, on Starlette."
import asyncio, contextlib, hmac, json, re, secrets
from urllib.parse import quote
from pathlib import Path
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, PlainTextResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from .hub import Hub, decode_image
from .sched import Scheduler
from .seeds import seed
from .store import Store, next_at
from . import voice

__all__ = ['mk_app', 'token_for', 'fanout']

WEB = Path(__file__).parent/'web'
OPEN = ('/', '/app.js', '/app.css', '/manifest.webmanifest', '/sw.js', '/icon.svg', '/api/pair', '/api/health')
COOKIE = 'vk'
APPROVE = ('ask', 'edits', 'auto')

def token_for(home):
    "The pairing token in `home/token`, made on first use."
    p = Path(home)/'token'
    if not p.exists(): p.parent.mkdir(parents=True, exist_ok=True); p.write_text(secrets.token_urlsafe(24)); p.chmod(0o600)
    return p.read_text().strip()

def authed(req, token):
    got = req.cookies.get(COOKIE) or req.headers.get('authorization', '').removeprefix('Bearer ').strip() or req.query_params.get('t', '')
    return hmac.compare_digest(got.encode(), token.encode())

class Auth:
    "ASGI gate: every path but the page shell needs the pairing token."
    def __init__(self, app, token): self.app, self.token = app, token
    async def __call__(self, scope, recv, send):
        if scope['type'] != 'http' or scope['path'] in OPEN or authed(Request(scope), self.token): return await self.app(scope, recv, send)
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

def md_name(title):
    "A Content-Disposition naming the download after the chat title: ASCII fallback, UTF-8 in full."
    ascii_ = re.sub(r'[^\w .-]+', '_', title.encode('ascii', 'replace').decode()).strip(' ._') or 'chat'
    return f"attachment; filename=\"{ascii_}.md\"; filename*=UTF-8''{quote((title.strip() or 'chat') + '.md', safe='')}"

def thread_row(store, hub, t):
    last = store.last_msg(t['id'])
    return {**t, 'members': store.members(t['id']), 'busy': hub.busy(t['id']), 'last': (last or {}).get('text', '')[:120]}

def mk_routes(store, hub, token, push_key=None):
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
        if d.get('approve', 'ask') not in APPROVE: return err(f"approve must be one of {', '.join(APPROVE)}")
        b = store.add_bot(**{k: d[k] for k in ('name', 'emoji', 'persona', 'model', 'root', 'approve', 'web', 'max_cost', 'voice') if k in d})
        hub.pub('', type='BOTS')
        return ok(b)

    async def edit_bot(req):
        id = req.path_params['bot']
        if not store.bot(id): return err('no such bot', 404)
        if req.method == 'DELETE':
            for t in store.threads(id): hub.drop(t['id'])
            store.del_bot(id)
        else:
            d = await body(req)
            if d.get('approve', 'ask') not in APPROVE: return err(f"approve must be one of {', '.join(APPROVE)}")
            store.set_bot(id, **d); hub.reset_bot(id)
        hub.pub('', type='BOTS')
        return ok(store.bot(id) or {})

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
        if (t := store.thread(id)) is None: return err('no such thread', 404)
        return PlainTextResponse(store.export(id), media_type='text/markdown; charset=utf-8', headers={'Content-Disposition': md_name(t['title'])})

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

    async def add_schedule(req):
        d = await body(req)
        bot, prompt, th = str(d.get('bot', '')), str(d.get('prompt', '')).strip(), d.get('thread')
        if not store.bot(bot): return err('no such bot', 404)
        if not prompt: return err('a schedule needs a prompt')
        try: next_at(d.get('every', ''))
        except ValueError as e: return err(str(e))
        if th and not ((t := store.thread(th)) and (t['bot'] == bot or bot in store.members(th))): return err(f'{bot} is not in that chat')
        return ok(store.add_schedule(bot, th or store.add_thread(bot, f"⏰ {prompt[:50]}")['id'], prompt, d['every']))

    async def edit_schedule(req):
        id = req.path_params['id']
        if req.method == 'DELETE': store.del_schedule(id); return ok()
        if store.schedule(id) is None: return err('no such schedule', 404)
        try: return ok(store.set_schedule_on(id, bool((await body(req)).get('on'))))
        except ValueError as e: return err(str(e))

    async def models(req):
        from ramabana.core import available_models
        try: return ok(await asyncio.to_thread(available_models, False, 3600))
        except Exception as e: return err(str(e), 500)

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
            R('/api/bots/{bot}/threads', threads), R('/api/bots/{bot}/threads', add_thread, methods=['POST']),
            R('/api/rooms', rooms), R('/api/rooms', add_room, methods=['POST']),
            R('/api/voice', voice_info), R('/api/tts', tts, methods=['POST']), R('/api/stt', stt, methods=['POST']),
            R('/api/push', push_info), R('/api/push/sub', push_sub, methods=['POST', 'DELETE']),
            R('/api/threads/{thread}', thread, methods=['GET', 'PATCH', 'DELETE']), R('/api/threads/{thread}/send', send, methods=['POST']),
            R('/api/threads/{thread}/cancel', cancel, methods=['POST']), R('/api/threads/{thread}/export', export), R('/api/threads/{thread}/asks/{ask}', answer, methods=['POST']),
            R('/api/schedules', schedules), R('/api/schedules', add_schedule, methods=['POST']), R('/api/schedules/{id}', edit_schedule, methods=['PATCH', 'DELETE']),
            R('/api/models', models), R('/api/events', events), Mount('/', StaticFiles(directory=WEB))]

def mk_app(home, mk=None, notify=None, sched=True, push=True):
    "The app over `home`: store, hub, scheduler, pairing token and Web Push. Seeds the assistant on first run."
    from .push import vapid_keys, web_push
    store = Store(home)
    if not store.bots(): seed(store)
    wp = web_push(store, home) if push else None
    hub = Hub(store, **({'mk': mk} if mk else {}), notify=fanout(notify, wp))
    sc = Scheduler(store, hub)
    token = token_for(home)
    @contextlib.asynccontextmanager
    async def life(app):
        if sched: sc.start()
        try: yield
        finally: sc.stop(); hub.close()
    app = Starlette(routes=mk_routes(store, hub, token, vapid_keys(home)[0] if wp else None), middleware=[Middleware(Auth, token=token)], lifespan=life)
    app.state.store, app.state.hub, app.state.token, app.state.sched = store, hub, token, sc
    return app
