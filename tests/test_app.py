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

def test_a_message_sent_while_a_chat_wakes_up_waits_for_the_turn_and_is_answered(env):
    "A cold agent takes a while to open; a message sent meanwhile is kept for the next turn, never run beside the first."
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    th, mk, seen = st.add_thread('valmiki')['id'], hub.mk, []
    def slow(bot, session, cfg):
        time.sleep(.3); a = mk(bot, session, cfg)
        bes[session].steps = [Step('Done.')]
        return a
    hub.mk = slow
    hub.bus.pub = lambda e: seen.append(e)
    assert hub.send(th, 'one') == 'started' and hub.send(th, 'two') == 'steered'
    until(lambda: not hub.busy(th) and any(e.get('type') == 'BUSY' and not e['busy'] for e in seen))
    assert [m['role'] for m in st.msgs(th)] == ['user', 'user', 'bot', 'bot'], 'each message got a turn of its own'
    assert [e['busy'] for e in seen if e.get('type') == 'BUSY'] == [True, True, False], 'the second turn started only after the first ended'

def test_stopping_a_turn_drops_what_it_never_read(env):
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    th = st.add_thread('valmiki')['id']
    hub.agent(th); bes[th].steps = [Step('Slow.', pause=.3), Step('Never.')]
    hub.send(th, 'one'); hub.send(th, 'two'); hub.cancel(th)
    until(lambda: not hub.busy(th))
    assert 'Never.' not in [m['text'] for m in st.msgs(th)]

def test_a_bot_cancels_only_its_own_schedules(tmp_path):
    from valmiki.hub import bot_tools
    st = Store(tmp_path)
    a, b = st.add_bot('A'), st.add_bot('B')
    sa, sb = (st.add_schedule(x['id'], st.add_thread(x['id'])['id'], 'p', '1h') for x in (a, b))
    _, ls, cancel = bot_tools(st, None, a, '')
    assert 'no schedule' in cancel(sb['id']) and st.schedule(sb['id'])
    assert cancel(sa['id']) == 'cancelled' and st.schedule(sa['id']) is None
    assert ls() == 'none'

def test_deleting_a_bot_removes_its_room_schedules_and_a_schedule_for_a_bot_gone_from_the_room_is_dropped(env):
    app, c, bes = env
    st, sc = app.state.store, app.state.sched
    for b in ('Scout', 'Scribe', 'Ops'): st.add_bot(b)
    room = st.add_room('Desk', ['scout', 'scribe', 'ops'])['id']
    s1, s2 = st.add_schedule('scout', room, 'x', '1h'), st.add_schedule('ops', room, 'y', '1h')
    c.post('/api/pair', json={'token': app.state.token})
    assert c.delete('/api/bots/scout').status_code == 200 and st.schedule(s1['id']) is None
    assert c.patch(f'/api/threads/{room}', json={'members': ['scribe']}).status_code == 200
    assert sc.tick(time.time() + 3601) == [] and st.schedule(s2['id']) is None

def test_schedules_pause_resume_and_validate(env):
    app, c, _ = env
    c.post('/api/pair', json={'token': app.state.token})
    assert c.post('/api/schedules', json={'bot': 'nobody', 'prompt': 'x', 'every': '1h'}).status_code == 404
    assert c.post('/api/schedules', json={'bot': 'valmiki', 'prompt': '', 'every': '1h'}).status_code == 400
    other = app.state.store.add_thread(app.state.store.add_bot('Ops')['id'])['id']
    assert c.post('/api/schedules', json={'bot': 'valmiki', 'prompt': 'x', 'every': '1h', 'thread': other}).status_code == 400
    s = c.post('/api/schedules', json={'bot': 'valmiki', 'prompt': 'stretch', 'every': '1h'}).json()
    assert c.patch(f"/api/schedules/{s['id']}", json={'on': False}).json()['on_'] == 0
    assert app.state.store.due(time.time() + 7200) == [], 'a paused schedule never fires'
    assert c.patch(f"/api/schedules/{s['id']}", json={'on': True}).json()['on_'] == 1 and app.state.store.due(time.time() + 3601)
    assert c.patch('/api/schedules/s_nope', json={'on': True}).status_code == 404

def test_api_rejects_bad_input_with_4xx(env):
    app, c, _ = env
    c.post('/api/pair', json={'token': app.state.token})
    th = c.post('/api/bots/valmiki/threads').json()['id']
    assert c.patch('/api/bots/valmiki', json={'approve': 'yolo'}).status_code == 400
    assert c.patch('/api/bots/nobody', json={'name': 'x'}).status_code == 404
    assert c.post('/api/bots', json={'name': 'X', 'approve': 'yolo'}).status_code == 400
    assert c.post(f'/api/threads/{th}/send', json={'text': 'hi', 'images': ['data:image/png;base64,***']}).status_code == 400
    assert c.get(f'/api/threads/{th}?after=abc').status_code == 200

def test_older_messages_page_in_and_a_chat_exports_as_markdown(env):
    app, c, _ = env
    st = app.state.store
    c.post('/api/pair', json={'token': app.state.token})
    th = st.add_thread('valmiki', 'Notes')['id']
    for i in range(205): st.add_msg(th, 'user' if i % 2 == 0 else 'bot', f'm{i}', **({} if i % 2 == 0 else {'bot': 'valmiki'}))
    got = c.get(f'/api/threads/{th}').json()
    assert len(got['msgs']) == 200 and got['more'] and got['msgs'][-1]['text'] == 'm204'
    old = c.get(f"/api/threads/{th}?before={got['msgs'][0]['id']}").json()
    assert [m['text'] for m in old['msgs']] == [f'm{i}' for i in range(5)] and not old['more']
    md = c.get(f'/api/threads/{th}/export')
    assert md.headers['content-type'].startswith('text/markdown') and md.text.startswith('# Notes\n\n**You:** m0\n\n**Valmiki:** m1')

def test_what_an_earlier_room_bot_never_read_runs_next(env):
    "In a room each bot has its own agent; a message steered to one that hands off is drained and answered."
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    for b in ('Scout', 'Scribe'): st.add_bot(b)
    room = st.add_room('Desk', ['scout', 'scribe'])['id']
    for b, text in (('scout', 'Found it. @Scribe write it up.'), ('scribe', 'Written.')):
        hub.agent(room, b); bes[f'{room}~{b}'].steps = [Step(text)]
    scout, left = hub.agent(room, 'scout'), [['and the dates too']]
    scout.leftovers = lambda: left.pop() if left else []
    hub.send(room, '@scout where is Hampi?')
    until(lambda: not hub.busy(room))
    assert not left and [m['meta'].get('bot') for m in st.msgs(room) if m['role'] == 'bot'][:3] == ['scout', 'scribe', 'scout']

def test_a_busy_room_refuses_a_members_change_without_renaming(env):
    app, c, _ = env
    st, hub = app.state.store, app.state.hub
    for b in ('Scout', 'Scribe'): st.add_bot(b)
    room = st.add_room('Desk', ['scout', 'scribe'])['id']
    c.post('/api/pair', json={'token': app.state.token})
    hub.runs[room] = None
    try: assert c.patch(f'/api/threads/{room}', json={'title': 'New', 'members': ['scout']}).status_code == 409
    finally: hub.runs.pop(room)
    assert st.thread(room)['title'] == 'Desk'

def test_a_message_sent_after_stop_while_the_turn_winds_down_is_answered(env):
    "Stop drops what the stopped turn never read, not what the user sends after it."
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    th = st.add_thread('valmiki')['id']
    hub.agent(th); bes[th].steps = [Step('Slow.', pause=.3), Step('Next.')]
    hub.send(th, 'one'); until(lambda: hub.cur.get(th) is not None); hub.cancel(th)
    assert hub.busy(th) and hub.send(th, 'two') == 'steered'
    until(lambda: not hub.busy(th) and st.msgs(th)[-1]['role'] == 'bot')
    assert [m['text'] for m in st.msgs(th) if m['role'] == 'user'] == ['one', 'two'] and st.msgs(th)[-1]['text'].endswith('Next.'), 'the message sent after Stop got its own turn'

def test_a_picture_sent_during_a_turn_waits_for_the_next_turn(env):
    "Steering carries only text, so a message with pictures runs next instead of losing them."
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    th = st.add_thread('valmiki')['id']
    hub.agent(th); bes[th].steps = [Step('Slow.', pause=.3), Step('Seen.')]
    hub.send(th, 'one')
    until(lambda: hub.cur.get(th) is not None)
    assert hub.send(th, 'look', [b'png']) == 'steered' and hub.pending[th] == [('look', [b'png'])]

def test_stopping_a_room_stops_the_bots_still_queued(env):
    app, c, bes = env
    st, hub = app.state.store, app.state.hub
    for b in ('Scout', 'Scribe'): st.add_bot(b)
    room = st.add_room('Desk', ['scout', 'scribe'])['id']
    for b in ('scout', 'scribe'): hub.agent(room, b); bes[f'{room}~{b}'].steps = [Step(f'{b} here.', pause=.3)]
    hub.send(room, '@scout @scribe hi')
    until(lambda: hub.cur.get(room) is not None); hub.cancel(room)
    until(lambda: not hub.busy(room))
    assert 'scribe' not in [m['meta'].get('bot') for m in st.msgs(room)]

def test_no_earlier_button_when_only_empty_rows_are_older(env):
    app, c, _ = env
    st = app.state.store
    c.post('/api/pair', json={'token': app.state.token})
    th = st.add_thread('valmiki', 'Trip: Hampi/Goa')['id']
    st.add_msg(th, 'bot', ''); st.add_msg(th, 'user', 'hi')
    assert not c.get(f'/api/threads/{th}').json()['more']
    assert 'Trip_ Hampi_Goa.md' in c.get(f'/api/threads/{th}/export').headers['content-disposition']
