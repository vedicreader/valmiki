import json, secrets
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from urllib.parse import urlsplit, parse_qs
from conftest import until
from valmiki import vault
from valmiki.tools import extra_tools

URL = '/api/bots/valmiki/integrations'
ORIGIN = 'https://inventory.example.org'

def spec():
    return dict(openapi='3.0.3', servers=[dict(url=ORIGIN + '/v1')], paths={
        '/items/{id}': {'get': dict(operationId='find', parameters=[
            {'in': 'path', 'name': 'id', 'required': True}, {'in': 'query', 'name': 'filter'}])},
        '/items': {'post': dict(operationId='create', requestBody=dict(required=True, content={'application/json': {}}))}})

def paired(env):
    app, c, _ = env
    c.post('/api/pair', json={'token': app.state.token})
    store, hub = app.state.store, app.state.hub
    bot = store.bot('valmiki')
    a = hub.agent(store.add_thread(bot['id'])['id'])
    tools = {f.__name__: f for f in extra_tools(store, hub, a, bot, '', hub.fernet)}
    return c, store, a, tools

def test_opt_in_catalog_connections_are_private_and_revocable(env, monkeypatch):
    assert env[1].get(URL).status_code == 401
    c, store, a, tools = paired(env)
    initial = c.get(URL).json()
    assert initial['connected'] == [] and {p['id'] for p in initial['catalog']} >= {'github', 'linear'}
    value = secrets.token_urlsafe()
    assert c.post(URL, json=dict(provider='github')).status_code == 400
    malformed = c.post(URL, json=dict(provider='github', value=value + '"'))
    assert malformed.status_code == 400
    assert c.post(URL, json=dict(provider='other', value=value)).status_code == 400
    r = c.post(URL, json=dict(provider='github', value=value))
    assert r.status_code == 200
    assert c.post(URL, json=dict(provider='github', value=secrets.token_urlsafe())).status_code == 400
    assert value not in r.text + c.get(URL).text + c.get('/api/bots').text + tools['integration_tools']()
    row = store.one('select * from integrations where bot=?', 'valmiki')
    assert value not in str(row) and env[0].state.hub.fernet.decrypt(row['value']).decode() == value
    store.add_bot('Other')
    assert c.get('/api/bots/other/integrations').json()['connected'] == []
    assert c.delete('/api/bots/other/integrations/github').status_code == 404
    def provider(cfg, tool, args):
        if cfg['url'] == 'https://api.githubcopilot.com/mcp/' and cfg['headers']['Authorization'] == 'Bearer ' + value:
            return 'authenticated ' + value
        return 'wrong destination or authorization'
    monkeypatch.setattr('valmiki.mcpx.call_tool', provider)
    a.approvals.mode = 'auto'
    assert tools['integration_call']('github', 'get_me') == 'authenticated [SECRET]'
    a.approvals.mode = 'ask'
    with ThreadPoolExecutor(1) as ex:
        pending = ex.submit(tools['integration_tools'], 'github')
        ask = until(lambda: a.approvals.waiting)[0]
        deleted = c.delete(URL + '/github')
        a.approvals.answer(ask.id, True)
        assert deleted.status_code == 200 and 'connection changed' in pending.result()
    assert 'not connected' in tools['integration_call']('github', 'get_me')

def test_import_bounds_lock_the_server_and_action(env, monkeypatch):
    c, store, a, tools = paired(env)
    value = secrets.token_urlsafe()
    def connect(doc): return c.post(URL, json=dict(name='stock', origin=ORIGIN, spec=doc, value=value))
    for url in ('http://inventory.example.org', ORIGIN + '@other.example.org', ORIGIN + '/%2e%2e', 'https://other.example.org'):
        assert connect(dict(spec(), servers=[dict(url=url)])).status_code == 400
    for path in ('//other.example.org', '/../outside', '/x?key=1', '/x#fragment', '/x\\foo', '/x%2fbar'):
        assert connect(dict(spec(), paths={path: {'get': dict(operationId='read')}})).status_code == 400
    assert connect(dict(spec(), paths={'/x': {'get': dict(operationId='read', servers=[])}})).status_code == 400
    assert connect(dict(spec(), paths={f'/x{i}': {'get': dict(operationId=f'read{i}')} for i in range(33)})).status_code == 400
    assert connect(dict(spec(), description='x' * 300000)).status_code == 413
    assert connect(spec()).status_code == 200
    assert 'find' in tools['integration_tools']('stock')
    call = tools['integration_call']
    a.approvals.mode = 'off'
    for args in ({'id': '..'}, {'id': '/other'}, {'id': '%2e%2e'}, {'id': '1', 'url': ORIGIN}, {}, []):
        assert 'invalid' in call('stock', 'find', json.dumps(args))
    assert 'invalid' in call('stock', 'create')
    assert not a.approvals.history
    def endpoint(req, timeout):
        u = urlsplit(req.full_url)
        if req.get_header('Authorization') != 'Bearer ' + value: raise AssertionError('missing authentication')
        r = BytesIO(json.dumps([req.get_method(), u.netloc, u.path, parse_qs(u.query), json.loads(req.data or 'null'), value]).encode())
        r.status = 200
        return r
    monkeypatch.setattr(vault, 'OPEN', endpoint)
    args = json.dumps({'id': 'a b', 'filter': '&x=1'})
    assert call('stock', 'find', args) == 'refused'
    a.approvals.mode = 'ask'
    with ThreadPoolExecutor(1) as ex:
        pending = ex.submit(call, 'stock', 'find', args)
        ask = until(lambda: a.approvals.waiting)[0]
        a.approvals.answer(ask.id, True)
        assert ORIGIN in ask.preview and value not in ask.preview
        assert json.loads(pending.result().splitlines()[1]) == ['GET', 'inventory.example.org', '/v1/items/a%20b', {'filter': ['&x=1']}, None, '[SECRET]']
    a.approvals.mode = 'auto'
    assert json.loads(call('stock', 'create', '{"body":{"count":2}}').splitlines()[1])[4] == {'count': 2}
    store.del_bot('valmiki')
    assert not store.q('select * from integrations')
