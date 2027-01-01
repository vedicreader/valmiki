"Reminders: the bot's remind tool, and firing with no model turn."
import time
from valmiki.hub import Hub, bot_tools
from valmiki.sched import Scheduler
from valmiki.store import Store

def no_model(*a, **k): raise AssertionError('a reminder must not start a model turn')

def setup(home, busy=False):
    "A store with one bot and chat, a hub that fails on any model use, and a recorded notifier."
    st = Store(home)
    b = st.bot('ops') or st.add_bot('Ops', emoji='🔔')
    th = (st.threads(b['id']) or [st.add_thread(b['id'])])[0]['id']
    told, tapped = [], []
    hub = Hub(st, mk=no_model, notify=lambda *a: told.append(a))
    hub.send, hub.taps = no_model, [lambda *a: tapped.append(a)]
    if busy: hub.runs[th] = object()
    return st, b, th, hub, told, tapped

def tools(st, b, th): return dict((f.__name__, f) for f in bot_tools(st, None, b, th))

def test_remind_accepts_the_schedule_grammar_and_explains_a_bad_time(tmp_path):
    st, b, th, *_ = setup(tmp_path)
    remind = tools(st, b, th)['remind']
    soon = time.strftime('once@%Y-%m-%d %H:%M', time.localtime(time.time() + 3600))
    for when in ('in 20m', soon, 'daily@07:30', 'mon,wed,fri@18:00', '2h'):
        assert remind(when, 'Call the bank').startswith('reminder s_'), when
    for when in ('tomorrow', 'hook', 'email', 'daily@25:00', 'once@2020-01-01 09:00', 'in 0m'):
        out = remind(when, 'x')
        assert 'once@YYYY-MM-DD HH:MM' in out and 'It is now' in out, when
    assert 'in the past' in remind('once@2020-01-01 09:00', 'x')
    assert 'It is now' in remind('now', 'x') and 'empty' in remind('daily@07:30', '  ')
    ss = st.schedules()
    assert len(ss) == 5 and {s['kind'] for s in ss} == {'remind'} and ss[0]['every'].startswith('once@'), 'in 20m is stored as one time'
    assert 0 < ss[0]['next'] - time.time() <= 1200

def test_a_due_reminder_posts_and_notifies_with_no_model_turn_and_then_is_gone(tmp_path):
    st, b, th, hub, told, tapped = setup(tmp_path, busy=True)
    remind = tools(st, b, th)['remind']
    remind(time.strftime('once@%Y-%m-%d %H:%M', time.localtime(time.time() + 3600)), 'Call the bank')
    s, = st.schedules()
    assert Scheduler(st, hub).tick(time.time() + 3601) == [s['id']], 'a reminder fires while a turn runs'
    m, = st.msgs(th)
    assert (m['role'], m['text'], m['meta']['bot']) == ('remind', 'Call the bank', b['id'])
    assert told == [('🔔 Ops', '🔔 Call the bank', th)] and tapped == [(th, '🔔 Call the bank')]
    assert st.schedules() == [], 'a once@ reminder removes itself'
    run, = st.runs()
    assert run['status'] == 'completed' and run['message'] == m['id'] and '> 🔔 Call the bank' in st.export(th)

def test_a_repeating_reminder_fires_once_per_time_even_across_a_restart(tmp_path):
    st, b, th, hub, told, _ = setup(tmp_path)
    tools(st, b, th)['remind']('daily@07:30', 'Drink water')
    s, = st.schedules()
    st.q('update schedules set next=? where id=?', time.time() - 60, s['id'])
    assert Scheduler(st, hub).tick() == [s['id']] and Scheduler(st, hub).tick() == []
    st2, _, _, hub2, told2, _ = setup(tmp_path)
    assert Scheduler(st2, hub2).tick() == [] and told2 == [] and len(told) == 1
    assert st2.schedule(s['id'])['next'] > time.time() and len(st2.msgs(th)) == 1

def test_a_bot_lists_and_cancels_its_reminders(tmp_path):
    st, b, th, *_ = setup(tmp_path)
    t = tools(st, b, th)
    id = t['remind']('weekdays@09:00', 'Stand up').split()[1]
    assert f'{id} · weekdays@09:00' in t['list_schedules']() and '🔔 Stand up' in t['list_schedules']()
    assert t['cancel_schedule'](id) == 'cancelled' and t['list_schedules']() == 'none'
