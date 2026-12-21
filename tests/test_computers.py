import pytest
from ramabana.agent import Approvals
from valmiki import computers
from valmiki.tools import extra_tools
from valmiki.hub import Hub
from valmiki.store import Store


def test_opt_in_and_control(env, monkeypatch):
    app, client, _ = env
    store, hub = app.state.store, app.state.hub
    path = '/api/bots/valmiki/computer'
    assert client.get(path).status_code == 401
    client.post('/api/pair', json={'token': app.state.token})
    def offline(*args, **kwargs): raise computers.Unavailable('Docker unavailable')
    monkeypatch.setattr(computers, '_docker', offline)
    assert client.get(path).json()['mode'] == 'off'
    assert client.post(path, json={'action':'configure', 'mode':'../unsafe'}).status_code == 400
    assert client.post(path, json={'action':'take'}).status_code == 409
    def tools(bot, mode='auto'):
        agent = type('Agent', (), {'approvals': Approvals(mode=mode)})()
        return {t.__name__: t for t in extra_tools(store, hub, agent, store.bot(bot), '', None)}
    assert 'computer_shell' not in tools('valmiki')
    def configure(bot, mode):
        r = client.post(f'/api/bots/{bot}/computer', json={'action':'configure', 'mode':mode})
        assert r.status_code == 200
        return r.json()
    a, b = store.add_bot('A')['id'], store.add_bot('B')['id']
    assert configure(a, 'dedicated')['mode'] == 'dedicated'
    assert configure(b, 'shared')['mode'] == 'shared'
    assert configure('valmiki', 'shared')['mode'] == 'shared'
    assert tools(b, 'off')['computer_shell']('id') == 'refused'
    assert 'Docker unavailable' in tools(a)['computer_shell']('id')
    assert 'Invalid command' in tools(a)['computer_shell']('x\x00y')
    assert client.post(path, json={'action':'view'}).status_code == 409
    assert client.post(path, json={'action':'take'}).json()['manual']
    shared = tools(b)
    assert 'manual' in shared['computer_browser']('view')
    assert 'manual' in shared['computer_shell']('id')
    assert 'manual' not in tools(a)['computer_shell']('id')
    assert client.post(path, json={'action':'view'}).status_code == 503
    assert client.post(path, json={'action':'hand_back'}).json()['manual'] is False
    assert 'Docker unavailable' in shared['computer_browser']('view')
    configure(b, 'off')
    assert 'disabled' in shared['computer_shell']('id')
    assert 'computer_shell' not in tools(b)


def test_real_computer_agent_excludes_host_tools(tmp_path):
    store = Store(tmp_path)
    b = store.add_bot('Test')['id']
    hub = Hub(store)
    try:
        hub.computers.configure(b, 'dedicated')
        agent = hub.agent(store.add_thread(b)['id'])
        assert {tool.__name__ for tool in agent.tools} == set(computers.TOOLS)
    finally: hub.close()


def test_container_policy_and_browser_inputs():
    for kind in ('browser', 'shell'):
        args = computers.launch(kind)
        assert {'--user=1000:1000', '--network=none', '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--pull=never'} <= set(args)
        assert {'--env=HTTP_PROXY=', '--env=https_proxy=', '--env=ALL_PROXY='} <= set(args)
        for limit in ('memory', 'pids-limit', 'cpus'):
            assert any(x.startswith('--'+limit+'=') for x in args)
        assert not any(x.startswith(('-v', '-p', '--volume', '--mount', '--publish', '--privileged')) for x in args)
    for action, arg in [('evaluate', 'document.cookie'), ('click', [-1, 2]), ('press', 'Control+O'), ('type', 'a'*10000)]:
        with pytest.raises(ValueError): computers.validate(action, arg)
