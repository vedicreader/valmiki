"The server end to end on ramabana's scripted backend: a turn, an approval card, a schedule."
import time
import pytest
from starlette.testclient import TestClient
from ramabana.agent import Approvals
from ramabana.testing import fake_agent, ScriptedBackend, Step
from valmiki.app import mk_app
from valmiki.hub import Persist, mentions
from valmiki.store import Store, next_at, parse_every

def until(f, t=5):
    end = time.time() + t
    while time.time() < end:
        if (v := f()): return v
        time.sleep(.02)
    raise AssertionError('timed out')

@pytest.fixture
def env(tmp_path):
    bes = {}
    def mk(bot, session, cfg):
        a, _ = fake_agent(approvals=Approvals(mode='ask', no_listener='wait', timeout=None), cfg=cfg, session_id=session)
        be = bes[session] = ScriptedBackend(steps=[], token_delay=0)
        a._be = a._be_or_none = lambda job='turn': be
        return a
    app = mk_app(tmp_path, mk=mk, sched=False, push=False)
    c = TestClient(app)
    yield app, c, bes
    app.state.hub.close()

def test_pairing_gates_the_api(env):
    app, c, _ = env
    assert c.get('/api/bots').status_code == 401 and c.get('/').status_code == 200
    assert c.post('/api/pair', json={'token': 'nope'}).status_code == 401
    assert c.post('/api/pair', json={'token': app.state.token}).status_code == 200
    assert [b['name'] for b in c.get('/api/bots').json()] == ['Valmiki'], 'the cookie pairs the device and one assistant is seeded'
    assert c.get('/api/rooms').json() == [], 'no room of roles: the assistant starts its own helpers'

def test_a_turn_asks_on_the_page_and_schedules_its_own_work(env):
    app, c, bes = env
    hub, st = app.state.hub, app.state.store
    c.post('/api/pair', json={'token': app.state.token})
    th = c.post('/api/bots/valmiki/threads').json()['id']
    a = hub.agent(th)
    bes[th].tools, bes[th].steps = a.tools, [Step(tool=('schedule_task', {'prompt': 'summarise my inbox', 'every': 'daily@07:30'})), Step('Done, every morning.')]
    assert c.post(f'/api/threads/{th}/send', json={'text': 'check my mail each morning'}).json() == {'state': 'started'}
    ask = until(lambda: next(iter(c.get(f'/api/threads/{th}').json()['waiting']), None))
    assert ask['tool'] == 'schedule_task'
    assert c.post(f'/api/threads/{th}/asks/{ask["id"]}', json={'ok': True}).json() == {'answered': True}
    until(lambda: not hub.busy(th))
    got = c.get(f'/api/threads/{th}').json()
    assert [m['role'] for m in got['msgs']] == ['user', 'tool', 'ask', 'bot'], got['msgs']
    assert got['msgs'][2]['meta']['answer'] is True and got['title'] == 'check my mail each morning'
    assert 'scheduled s_' in got['msgs'][1]['meta']['result'] and got['msgs'][3]['text'] == 'Done, every morning.'
    assert [s['prompt'] for s in c.get('/api/schedules').json()] == ['summarise my inbox']

def test_schedule_specs(tmp_path):
    assert parse_every('15m') == 900 and parse_every('1d') == 86400 and parse_every('daily@7:05') == (7, 5, tuple(range(7)))
    assert parse_every('Mon, Fri@18:00') == (18, 0, (0, 4))
    for bad in ('sometimes', 'funday@09:00', 'mon@25:00'):
        with pytest.raises(ValueError): parse_every(bad)
    now = time.mktime((2026, 12, 2, 8, 0, 0, 0, 0, -1))  # a Wednesday
    assert next_at('daily@07:30', now) - now == 23.5 * 3600 and next_at('daily@09:00', now) - now == 3600
    assert next_at('wed@09:00', now) - now == 3600 and next_at('wed@07:00', now) - now == 7 * 86400 - 3600
    assert time.localtime(next_at('mon,fri@09:00', now))[:4] == (2026, 12, 4, 9)
    st = Store(tmp_path)
    b = st.add_bot('Ops Bot'); t = st.add_thread(b['id'])
    s = st.add_schedule(b['id'], t['id'], 'ping', '1h')
    assert b['id'] == 'ops-bot' and not st.due() and [x['id'] for x in st.due(time.time() + 3601)] == [s['id']]

def test_a_once_schedule_runs_one_time_and_is_then_gone(env):
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    at = time.mktime((2026, 12, 10, 18, 0, 0, 0, 0, -1))
    assert parse_every('once@2026-12-10 18:00') == at and parse_every('Once@2026-12-10T18:00') == at
    assert next_at('once@2026-12-10 18:00', at - 60) == at
    for bad in ('once@2026-13-01 09:00', 'once@tomorrow'):
        with pytest.raises(ValueError): parse_every(bad)
    with pytest.raises(ValueError, match='past'): next_at('once@2020-01-01 09:00')
    c.post('/api/pair', json={'token': app.state.token})
    assert c.post('/api/schedules', json={'bot': 'valmiki', 'prompt': 'x', 'every': 'once@2020-01-01 09:00'}).status_code == 400
    th = st.add_thread('valmiki')['id']
    hub.agent(th); bes[th].steps = [Step('Call the bank.')]
    when = time.localtime(time.time() + 3600)
    s = st.add_schedule('valmiki', th, 'remind me to call the bank', time.strftime('once@%Y-%m-%d %H:%M', when))
    assert app.state.sched.tick(time.time() + 3601) == [s['id']]
    until(lambda: not hub.busy(th))
    assert st.msgs(th)[-1]['text'] == 'Call the bank.' and st.schedules() == [], 'it fired once and was removed'

def test_a_background_helpers_calls_nest_under_its_start_after_that_call_returned(tmp_path):
    st = Store(tmp_path)
    th = st.add_thread(st.add_bot('Ops')['id'])['id']
    p = Persist(st, th)
    for e in [dict(type='TOOL_CALL_START', toolCallId='d1', toolCallName='delegate_async'),
              dict(type='TOOL_CALL_RESULT', toolCallId='d1', content='started run_x'),   # returns at once
              dict(type='TOOL_CALL_START', toolCallId='s1', toolCallName='web_search', parentMessageId='d1'),
              dict(type='TOOL_CALL_START', toolCallId='t1', toolCallName='view_file', parentMessageId='m1')]: p(e)
    assert [(m['text'], m['meta']['nested']) for m in st.msgs(th)] == [('delegate_async', False), ('web_search', True), ('view_file', False)]

def test_a_due_schedule_runs_as_a_turn_in_its_chat(env):
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    th = st.add_thread('valmiki')['id']
    hub.agent(th); bes[th].steps = [Step('Drink water.')]
    s = st.add_schedule('valmiki', th, 'remind me to drink water', '1h')
    assert app.state.sched.tick(time.time() + 3601) == [s['id']]
    until(lambda: not hub.busy(th))
    assert [(m['role'], m['text']) for m in st.msgs(th)] == [('user', '⏰ remind me to drink water'), ('bot', 'Drink water.')]
    assert st.due(time.time() + 60) == [] and st.due(time.time() + 3601), 'the next run moved an hour on'


def test_mentions_name_bots_by_id_name_or_all():
    bots = [dict(id='valmiki', name='Valmiki'), dict(id='scout', name='Scout'), dict(id='ops-bot', name='Ops Bot')]
    assert mentions('@Scout look this up, then @valmiki and @scout again', bots) == ['scout', 'valmiki']
    assert mentions('ping @OpsBot and @ops', bots) == ['ops-bot'] and mentions('hi @nobody', bots) == []
    assert mentions('@everyone stand up', bots) == ['valmiki', 'scout', 'ops-bot']

def test_a_room_hands_work_from_bot_to_bot_and_each_reads_the_others(env):
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    for b in ('Scout', 'Scribe'): st.add_bot(b)
    room = st.add_room('Desk', ['scout', 'scribe'])['id']
    for b, text in (('scout', 'Hampi is in Karnataka. @Scribe write this up.'), ('scribe', 'Written to hampi.md.')):
        hub.agent(room, b); bes[f'{room}~{b}'].steps = [Step(text)]
    hub.send(room, '@scout where is Hampi?')
    until(lambda: not hub.busy(room))
    rows = [(m['role'], m['meta'].get('bot'), m['text']) for m in st.msgs(room)]
    assert rows == [('user', None, '@scout where is Hampi?'), ('bot', 'scout', 'Hampi is in Karnataka. @Scribe write this up.'), ('bot', 'scribe', 'Written to hampi.md.')]
    assert st.unseen(room, 'scout')[-1]['text'] == 'Written to hampi.md.', 'scout will read what scribe said next time'

def test_web_push_reaches_a_subscription_endpoint(tmp_path):
    "pywebpush signs and encrypts for the endpoint the browser gave; a gone endpoint is dropped."
    import base64, os, threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric import ec
    from valmiki.push import web_push
    got = []
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            got.append((self.path, {k.lower(): v for k, v in self.headers.items()}, self.rfile.read(int(self.headers['Content-Length']))))
            self.send_response(201 if self.path == '/live' else 410); self.end_headers()
        def log_message(self, *a): pass
    srv = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b'=').decode()
    keys = lambda: {'p256dh': b64(ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint)), 'auth': b64(os.urandom(16))}
    st = Store(tmp_path)
    for path in ('/live', '/gone'): st.add_sub({'endpoint': f'http://127.0.0.1:{srv.server_port}{path}', 'keys': keys()})
    web_push(st, tmp_path)('🔎 Scout', 'asks: run_shell', 'vk_1')
    srv.shutdown()
    assert sorted(p for p, _, _ in got) == ['/gone', '/live'] and all(h['authorization'].startswith('vapid ') and h['content-encoding'] == 'aes128gcm' and h['ttl'] == '3600' and body for _, h, body in got)
    assert [s['endpoint'].rsplit('/', 1)[1] for s in st.subs()] == ['live'], 'a 410 drops the subscription'
