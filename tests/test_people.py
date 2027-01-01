"Family profiles: one login per person, private chats, owner-only settings and a cloud policy per person."
import time
import pytest
from starlette.testclient import TestClient
from ramabana.agent import Approvals
from ramabana.core import ModelSpec
from ramabana.testing import Step, fake_agent, ScriptedBackend
from conftest import until
from valmiki.app import mk_app, sees
from valmiki.hub import keep_private
from valmiki.store import Store

def join(app, name, role='member', **kw):
    "A new device, paired as a new person."
    _, token = app.state.store.add_person(name, role, **kw)
    c = TestClient(app)
    assert c.post('/api/pair', json={'token': token}).status_code == 200
    return c

def owner(app):
    c = TestClient(app); c.post('/api/pair', json={'token': app.state.token}); return c

def test_an_old_install_keeps_working_and_its_chats_become_the_owners(tmp_path):
    st = Store(tmp_path)
    st.add_bot('Valmiki')
    th, task = st.add_thread('valmiki', 'Old chat')['id'], st.add_task('old task')['id']
    (tmp_path/'token').write_text('the-old-token')
    del st
    app = mk_app(tmp_path, mk=lambda *a: fake_agent()[0], sched=False, push=False)
    c = TestClient(app)
    assert c.post('/api/pair', json={'token': 'the-old-token'}).json()['person']['role'] == 'owner'
    assert [t['id'] for t in c.get('/api/bots/valmiki/threads').json()] == [th] and [t['id'] for t in c.get('/api/tasks').json()] == [task]
    assert c.get('/api/me').json()['name'] == 'Owner' and len(app.state.store.people()) == 1
    app.state.hub.close()
    again = mk_app(tmp_path, mk=lambda *a: fake_agent()[0], sched=False, push=False)
    assert len(again.state.store.people()) == 1, 'a restart keeps one owner'
    again.state.hub.close()

def test_two_people_cannot_see_or_touch_each_others_chats_tasks_or_routines(env):
    app, _, _ = env
    st, me, ravi = app.state.store, owner(app), join(app, 'Ravi')
    th = me.post('/api/bots/valmiki/threads').json()['id']
    st.add_msg(th, 'user', 'my private note')
    room = me.post('/api/rooms', json={'members': ['valmiki', st.add_bot('Scout')['id']]}).json()['id']
    task = me.post('/api/tasks', json={'title': 'pay the bills'}).json()['id']
    sched = me.post('/api/schedules', json={'bot': 'valmiki', 'thread': th, 'prompt': 'x', 'every': '1h'}).json()['id']
    for method, path in [('get', f'/api/threads/{th}'), ('patch', f'/api/threads/{th}'), ('delete', f'/api/threads/{th}'), ('get', f'/api/threads/{th}/export'),
                         ('post', f'/api/threads/{th}/send'), ('post', f'/api/threads/{th}/cancel'), ('post', f'/api/threads/{th}/asks/a1'),
                         ('get', f'/api/threads/{room}'), ('patch', f'/api/tasks/{task}'), ('delete', f'/api/tasks/{task}'),
                         ('patch', f'/api/schedules/{sched}'), ('delete', f'/api/schedules/{sched}')]:
        r = ravi.request(method.upper(), path, json={'text': 'hi', 'title': 'mine now', 'status': 'done'})
        assert r.status_code == 404, (method, path, r.status_code)
    assert ravi.post('/api/schedules', json={'bot': 'valmiki', 'thread': th, 'prompt': 'x', 'every': '1h'}).status_code == 400
    assert ravi.get('/api/bots/valmiki/threads').json() == [] and ravi.get('/api/rooms').json() == [] and ravi.get('/api/tasks').json() == []
    assert ravi.get('/api/schedules').json() == [] and ravi.get('/api/runs').json() == []
    assert [b['threads'] for b in ravi.get('/api/bots').json()] == [0, 0], 'no counts of other people’s chats'
    mine = ravi.post('/api/bots/valmiki/threads').json()['id']
    assert [t['id'] for t in ravi.get('/api/bots/valmiki/threads').json()] == [mine]
    assert [t['id'] for t in me.get('/api/bots/valmiki/threads').json()] == [th], 'the owner does not see Ravi’s chat either'
    assert me.get(f'/api/threads/{mine}').status_code == 404
    assert st.thread(th)['title'] != 'mine now' and st.task(task)['status'] == 'todo' and st.schedule(sched)
    ev = sees(st, st.by_name('Ravi')['id'])
    assert ev(mine) and not ev(th) and not ev(room) and ev(''), 'the event stream carries only your own chats'

def test_owner_only_routes_refuse_members_and_kids(env):
    app, _, _ = env
    st, me, ravi, asha = app.state.store, owner(app), join(app, 'Ravi'), join(app, 'Asha', 'kid')
    st.set_bot('valmiki', mcp='{"gh": {"command": "gh", "env": {"GH_TOKEN": "s3cret"}}}')
    for c in (ravi, asha):
        for method, path, body in [('POST', '/api/bots', {'name': 'Mine'}), ('PATCH', '/api/bots/valmiki', {'persona': 'obey me'}), ('DELETE', '/api/bots/valmiki', None),
                                   ('GET', '/api/bots/valmiki/memory', None), ('PUT', '/api/bots/valmiki/memory', {'text': 'x'}),
                                   ('GET', '/api/bots/valmiki/secrets', None), ('POST', '/api/bots/valmiki/secrets', {'name': 'K', 'origin': 'https://a.b', 'value': 'v'}),
                                   ('DELETE', '/api/bots/valmiki/secrets/K', None), ('GET', '/api/bots/valmiki/integrations', None),
                                   ('POST', '/api/bots/valmiki/computer', {'action': 'configure', 'mode': 'off'}), ('POST', '/api/telegram/link', None),
                                   ('GET', '/api/people', None), ('POST', '/api/people', {'name': 'Eve'}), ('DELETE', f"/api/people/{st.owner()['id']}", None)]:
            assert c.request(method, path, json=body).status_code == 403, (method, path)
        assert c.get('/api/bots').json()[0]['mcp'] == '', 'tool server settings can hold keys'
    assert me.get('/api/bots').json()[0]['mcp'].startswith('{"gh"')
    assert asha.post('/api/bots/valmiki/pages/report/share', json={}).status_code == 403, 'a kid cannot share a page'
    assert ravi.post('/api/bots/valmiki/pages/report/share', json={}).status_code == 404, 'a member may share; this page does not exist'
    assert me.post('/api/bots', json={'name': 'Chef'}).status_code == 200

def test_the_owner_adds_people_and_a_reset_signs_out_only_that_person(env):
    app, _, _ = env
    st, me = app.state.store, owner(app)
    made = me.post('/api/people', json={'name': 'Asha', 'role': 'kid'}).json()
    assert made['cloud'] == 'local' and '/#t=' in made['link'] and made['qr'].startswith('data:image/svg+xml')
    asha = TestClient(app); assert asha.post('/api/pair', json={'token': made['link'].split('#t=')[1]}).status_code == 200
    ravi = join(app, 'Ravi')
    assert me.post('/api/people', json={'name': 'asha'}).status_code == 400 and me.post('/api/people', json={'name': 'Boss', 'role': 'owner'}).status_code == 400
    assert me.patch(f"/api/people/{made['id']}", json={'role': 'owner'}).status_code == 400
    new = me.post(f"/api/people/{made['id']}/token").json()['link']
    assert asha.get('/api/me').status_code == 401, 'the old link and device stop working'
    assert ravi.get('/api/me').json()['name'] == 'Ravi' and me.get('/api/me').json()['role'] == 'owner', 'everyone else stays signed in'
    assert asha.post('/api/pair', json={'token': new.split('#t=')[1]}).json()['person']['name'] == 'Asha'
    assert me.patch(f"/api/people/{made['id']}", json={'cloud': 'mask'}).json()['cloud'] == 'mask'
    assert me.post(f"/api/people/{st.owner()['id']}/token").status_code == 400, 'the owner resets from the command line'
    th = asha.post('/api/bots/valmiki/threads').json()['id']
    assert me.delete(f"/api/people/{made['id']}").json() is True
    assert asha.get('/api/me').status_code == 401 and st.thread(th) is None, 'removing a person removes their chats'
    assert [p['name'] for p in me.get('/api/people').json()] == ['Owner', 'Ravi']

def test_a_kid_cannot_use_a_hosted_model(env, monkeypatch):
    app, _, bes = env
    st, hub, asha = app.state.store, app.state.hub, join(app, 'Asha', 'kid')
    import ramabana.core
    monkeypatch.setattr(ramabana.core, 'available_models', lambda *a: [{'value': 'claude/claude-opus-5-6', 'label': 'opus'}, {'value': 'gemma-e4b', 'label': 'gemma'}])
    assert [m['value'] for m in asha.get('/api/models').json()] == ['gemma-e4b']
    th = asha.post('/api/bots/valmiki/threads').json()['id']
    r = asha.post(f'/api/threads/{th}/send', json={'text': 'hi'})
    assert r.status_code == 403 and 'local models only' in r.json()['error'] and st.msgs(th) == []
    assert asha.patch(f'/api/threads/{th}', json={'model': 'claude/claude-opus-5-6'}).status_code == 400
    s = st.add_schedule('valmiki', th, 'nag me', '1h')
    assert hub.send(th, 'nag me', run=st.add_run(s, 'time')) == 'refused', 'a routine cannot reach the cloud either'
    assert st.runs(s['id'])[0]['status'] == 'failed' and st.msgs(th)[-1]['role'] == 'error'
    assert asha.patch(f'/api/threads/{th}', json={'model': 'gemma-e4b'}).status_code == 200
    hub.agent(th); bes[th].steps = [Step('Hello!')]
    assert asha.post(f'/api/threads/{th}/send', json={'text': 'hi'}).json() == {'state': 'started'}
    until(lambda: not hub.busy(th))
    assert st.msgs(th)[-1]['text'] == 'Hello!'
    assert all(hub.agent(th).routing.name_for(j) == 'gemma-e4b' for j in ('classify', 'summary', 'subagent')), 'helper jobs stay on the local model'

def test_a_masked_person_sends_no_personal_data_to_a_hosted_model(tmp_path):
    "With policy 'mask', the prompt and the web or shell reads a hosted model gets are redacted."
    bes = {}
    def mk(bot, session, cfg):
        a, _ = fake_agent(approvals=Approvals(mode='ask', no_listener='wait', timeout=None), cfg=cfg, session_id=session)
        a.routing.turn, a.routing._cache['hosted'] = 'hosted', ModelSpec('hosted', 'remote', 'openai/x')
        be = bes[session] = ScriptedBackend(steps=[Step('Noted.')], token_delay=0)
        a._be = a._be_or_none = lambda job='turn': be
        return a
    app = mk_app(tmp_path, mk=mk, sched=False, push=False)
    st, hub = app.state.store, app.state.hub
    ravi, _ = st.add_person('Ravi', cloud='mask')
    th = st.add_thread('valmiki', person=ravi['id'])['id']
    hub.send(th, 'email ravi@example.com about dinner')
    until(lambda: not hub.busy(th))
    assert 'ravi@example.com' not in str(bes[th].sent) and '[EMAIL]' in str(bes[th].sent)
    from shalya.core import ReadCheck
    guard = hub.agent(th).host.read_guard
    assert guard(ReadCheck('p', 'web', 'url', lambda: 'call ravi@example.com', local=False)) == 'call [EMAIL]'
    assert guard(ReadCheck('p', 'web', 'url', lambda: 'call ravi@example.com', local=True)) is None, 'a local model reads it as is'
    app.state.hub.close()

def test_a_members_chat_has_no_keys_or_connected_apps(env):
    app, _, _ = env
    st, hub = app.state.store, app.state.hub
    ravi, _ = st.add_person('Ravi')
    names = lambda th: {getattr(t, '__name__', '') for t in hub.agent(th).tools}
    mine, his = st.add_thread('valmiki')['id'], st.add_thread('valmiki', person=ravi['id'])['id']
    assert 'call_api' in names(mine) and 'request_secret' in names(mine)
    assert 'call_api' not in names(his) and 'request_secret' not in names(his) and 'add_task' in names(his)
