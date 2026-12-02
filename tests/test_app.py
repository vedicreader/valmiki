"The server end to end on ramabana's scripted backend: a turn, an approval card, a schedule."
import time
import pytest
from starlette.testclient import TestClient
from ramabana.agent import Approvals
from ramabana.testing import fake_agent, ScriptedBackend, Step
from valmiki.app import mk_app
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
    def mk(bot, thread, cfg):
        a, _ = fake_agent(approvals=Approvals(mode=bot['approve'], no_listener='wait', timeout=None), cfg=cfg, session_id=thread)
        be = bes[thread] = ScriptedBackend(steps=[], token_delay=0)
        a._be = a._be_or_none = lambda job='turn': be
        return a
    app = mk_app(tmp_path, mk=mk, sched=False)
    c = TestClient(app)
    yield app, c, bes
    app.state.hub.close()

def test_pairing_gates_the_api(env):
    app, c, _ = env
    assert c.get('/api/bots').status_code == 401 and c.get('/').status_code == 200
    assert c.post('/api/pair', json={'token': 'nope'}).status_code == 401
    assert c.post('/api/pair', json={'token': app.state.token}).status_code == 200
    assert [b['name'] for b in c.get('/api/bots').json()] == ['Valmiki'], 'the cookie pairs the device and one bot is seeded'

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
    assert parse_every('15m') == 900 and parse_every('1d') == 86400 and parse_every('daily@7:05') == (7, 5)
    with pytest.raises(ValueError): parse_every('sometimes')
    now = time.mktime((2026, 12, 2, 8, 0, 0, 0, 0, -1))
    assert next_at('daily@07:30', now) - now == 23.5 * 3600 and next_at('daily@09:00', now) - now == 3600
    st = Store(tmp_path)
    b = st.add_bot('Ops Bot'); t = st.add_thread(b['id'])
    s = st.add_schedule(b['id'], t['id'], 'ping', '1h')
    assert b['id'] == 'ops-bot' and not st.due() and [x['id'] for x in st.due(time.time() + 3601)] == [s['id']]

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
