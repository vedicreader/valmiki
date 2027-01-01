"SQLite store for bots, threads, messages, schedules, runs, tasks, secrets and settings."
import hashlib, json, re, secrets, sqlite3, threading, time, uuid
from pathlib import Path

__all__ = ['Store', 'uid', 'parse_every', 'next_at']

RUNS = '''create table if not exists runs(id integer primary key autoincrement, schedule text, how text, at real,
  bot text, thread text, prompt text, message integer, status text default 'unknown', outcome text default '', finished real)'''
SCHEMA = '''
create table if not exists bots(id text primary key, name text, emoji text, persona text, model text, root text,
  approve text default 'ask', web int default 1, max_cost real, at real, voice text default '');
create table if not exists threads(id text primary key, bot text, title text, model text, at real, members text default '');
create table if not exists subs(endpoint text primary key, data text, at real);
create table if not exists msgs(id integer primary key, thread text, role text, text text, meta text, at real);
create table if not exists schedules(id text primary key, bot text, thread text, prompt text, every text, next real, on_ int default 1, at real);
create table if not exists tasks(id text primary key, title text, body text, bot text, status text, thread text, note text, at real);
create table if not exists secrets(bot text, name text, origin text, value blob, at real, primary key(bot, name));
create table if not exists integrations(bot text, name text, url text, actions text, value blob, primary key(bot, name));
create table if not exists page_shares(bot text, page text, id text unique, expires real, html text, primary key(bot, page));
create table if not exists prefs(k text primary key, v text);
create index if not exists msgs_thread on msgs(thread, id);
'''
BOT_COLS = ('name', 'emoji', 'persona', 'model', 'root', 'approve', 'web', 'max_cost', 'voice', 'mcp')
#: columns added after the first release, as `(table, column, sql type)`
ADDED = (('bots', 'voice', "text default ''"), ('threads', 'members', "text default ''"), ('bots', 'mcp', "text default ''"),
         ('bots', 'computer', "text not null default 'off'"),
         ('schedules', 'hook', "text default ''"), ('schedules', 'watch', "text default ''"), ('schedules', 'seen', "text default ''"),
         ('schedules', 'email_digest', 'blob'), ('threads', 'untrusted', 'int default 0'), ('schedules', 'kind', "text default ''"))
ROOM = ''   #: the `bot` of a room thread; its bots are in `members`
STATUS = ('todo', 'doing', 'review', 'blocked', 'done')   #: a task's states, in board order
HOOK, NEVER = 'hook', float(2**53)   #: the `every` of a schedule that only a webhook starts, and its next run

def uid(pre=''): return pre + uuid.uuid4().hex[:10]

UNITS = dict(m=60, h=3600, d=86400)
DAYS = ('mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun')
SPECS = '15m, 2h, 1d, daily@07:30, weekday mornings, weekdays@09:00, weekly, mon@09:00, mon,wed,fri@18:00, once@2026-12-10 18:00, hook or email'

def is_once(every): return str(every).strip().lower().startswith('once@')

def parse_every(s):
    "`'hook'` or `'email'` as None; `'15m'`, `'2h'`, `'1d'` as seconds; `'daily@07:30'` or `'mon,fri@18:00'` as `(h, m, weekdays)`, Monday 0; `'once@2026-12-10 18:00'` as a float epoch; raises ValueError otherwise."
    s = str(s).strip().lower()
    if s in (HOOK, 'email'): return None
    if s in ('weekday mornings', 'weekdays'): s = 'weekdays@09:00'
    if s == 'weekly': s = 'weekly@09:00'
    if m := re.fullmatch(r'(\d+)\s*([mhd])', s): return max(60, int(m[1]) * UNITS[m[2]])
    if m := re.fullmatch(r'once@(\d{4}-\d{2}-\d{2})[ t](\d{1,2}:\d{2})', s):
        try: t = time.strptime(f'{m[1]} {m[2]}', '%Y-%m-%d %H:%M')
        except ValueError: raise ValueError(f'every must look like {SPECS}, not {s!r}') from None
        return time.mktime(t[:8] + (-1,))
    if (m := re.fullmatch(r'([a-z, ]+)@(\d{1,2}):(\d{2})', s)) and int(m[2]) < 24 and int(m[3]) < 60:
        names = [d.strip() for d in m[1].split(',')]
        if names == ['daily']: return int(m[2]), int(m[3]), tuple(range(7))
        if names == ['weekdays']: return int(m[2]), int(m[3]), tuple(range(5))
        if names == ['weekly']: return int(m[2]), int(m[3]), (0,)
        if set(names) <= set(DAYS): return int(m[2]), int(m[3]), tuple(sorted({DAYS.index(d) for d in names}))
    raise ValueError(f'every must look like {SPECS}, not {s!r}')

def next_at(every, now=None, *, watch=''):
    "The next run time after `now` for an `every` spec, in the server's local time."
    now, p = now or time.time(), parse_every(every)
    if watch:
        if not watch.startswith(('http://', 'https://')): raise ValueError('watch must be an http or https URL')
        if str(every).strip().lower() == 'email': raise ValueError('an email schedule cannot watch a page')
        if is_once(every): raise ValueError('a once@ schedule cannot watch a page')
    if p is None: return NEVER
    if isinstance(p, float):
        if p <= now: raise ValueError(f'{every} is in the past; it is now {time.strftime("%Y-%m-%d %H:%M", time.localtime(now))}')
        return p
    if isinstance(p, int): return now + p
    t = time.localtime(now)
    for d in range(8):
        at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + d, p[0], p[1], 0, 0, 0, -1))
        if at > now and time.localtime(at).tm_wday in p[2]: return at

VERDICT = {True: 'allowed', False: 'denied', None: 'unanswered'}

def md_row(m, bot='Bot'):
    "One message as markdown; `bot` names the bot that wrote it."
    if m['role'] == 'user': return f"**You:** {m['text']}"
    if m['role'] == 'bot': return f"**{bot}:** {m['text']}"
    if m['role'] == 'tool': return f"> 🔧 `{m['text']}`"
    if m['role'] == 'remind': return f"> 🔔 {m['text']}"
    if m['role'] == 'ask': return f"> 🔒 {m['text']} · {VERDICT.get(m['meta'].get('answer'), 'answered')}"
    return f"> ⚠ {m['text']}"

def _row(c, r): return {k[0]: v for k, v in zip(c.description, r)}

class Store:
    "Thread-safe SQLite store under `home`."
    def __init__(self, home):
        self.home = Path(home); self.home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.home/'valmiki.db', check_same_thread=False)
        self.db.row_factory, self.lock = _row, threading.Lock()
        with self.lock, self.db:
            self.db.executescript(SCHEMA)
            self.db.execute('begin immediate')
            self.db.execute(RUNS)
            schema = self.db.execute("select sql from sqlite_master where name='runs' and type='table'").fetchone()['sql']
            if 'autoincrement' not in schema.lower():
                cols = ','.join(r['name'] for r in self.db.execute('pragma table_info(runs)'))
                self.db.execute('alter table runs rename to old_runs')
                self.db.execute(RUNS)
                self.db.execute(f'insert into runs({cols}) select {cols} from old_runs')
                self.db.execute('drop table old_runs')
            self.db.execute('create index if not exists runs_schedule on runs(schedule, id)')
            for t, c, typ in ADDED:
                if c not in {r['name'] for r in self.db.execute(f'pragma table_info({t})')}: self.db.execute(f'alter table {t} add column {c} {typ}')
            self.db.execute("update schedules set hook=lower(hex(randomblob(16))) where hook='' and every!='email'")   # schedules from before webhooks
            self.db.execute('''update runs set (bot,thread,prompt)=(select bot,thread,prompt from schedules where id=runs.schedule)
                               where thread is null and schedule in (select id from schedules)''')

    def q(self, sql, *a):
        with self.lock, self.db: return self.db.execute(sql, a).fetchall()

    def one(self, sql, *a): return next(iter(self.q(sql, *a)), None)

    # bots
    def bots(self): return self.q('select * from bots order by at')
    def bot(self, id): return self.one('select * from bots where id=?', id)
    def bot_dir(self, id): return self.home/'bots'/id

    def memory_path(self, id):
        "The bot's notes: ramabana's `<cfg>/memory/<sha1 of its folder>/MEMORY.md`, as `Agent.memory_path` makes it."
        root = str(Path(self.bot(id)['root']).expanduser().resolve())
        return self.bot_dir(id)/'cfg'/'memory'/hashlib.sha1(root.encode()).hexdigest()[:12]/'MEMORY.md'

    def _default_root(self, id):
        root = self.bot_dir(id)/'work'
        root.mkdir(parents=True, exist_ok=True)
        return str(root)

    def add_bot(self, name, emoji='🪶', persona='', model='', root='', approve='ask', web=1, max_cost=None, voice=''):
        id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or uid()
        if self.bot(id): id = f'{id}-{uid()[:4]}'
        if root: Path(root).expanduser().mkdir(parents=True, exist_ok=True)
        else: root = self._default_root(id)
        self.q('insert into bots(id,name,emoji,persona,model,root,approve,web,max_cost,at,voice) values(?,?,?,?,?,?,?,?,?,?,?)',
               id, name, emoji, persona, model, root, approve, int(web), max_cost, time.time(), voice)
        return self.bot(id)

    def set_bot(self, id, **kw):
        kw = {k: v for k, v in kw.items() if k in BOT_COLS}
        if 'root' in kw and not kw['root']: kw['root'] = self._default_root(id)
        if kw: self.q(f"update bots set {', '.join(f'{k}=?' for k in kw)} where id=?", *kw.values(), id)
        return self.bot(id)

    def del_bot(self, id):
        for t in self.threads(id): self.del_thread(t['id'])
        for r in self.rooms(): self.set_thread(r['id'], members=[b for b in json.loads(r['members'] or '[]') if b != id])
        for s in self.schedules(id): self.del_schedule(s['id'])
        self.q('delete from runs where bot=?', id)
        self.q('delete from secrets where bot=?', id)
        self.q('delete from integrations where bot=?', id)
        self.q('delete from page_shares where bot=?', id)
        self.q('delete from bots where id=?', id)

    def share_page(self, bot, page, id, expires, html):
        self.q('delete from page_shares where expires<=?', time.time())
        self.q('insert or replace into page_shares values(?,?,?,?,?)', bot, page, id, expires, html)

    def revoke_page(self, bot, page): self.q('delete from page_shares where bot=? and page=?', bot, page)
    def shared_page(self, id): return self.one('select html from page_shares where id=? and expires>?', id, time.time())

    # threads
    def threads(self, bot): return self.q('select * from threads where bot=? order by at desc', bot)
    def thread(self, id): return self.one('select * from threads where id=?', id)

    def add_thread(self, bot, title='New chat', members=()):
        id = uid('vk_')
        self.q('insert into threads(id,bot,title,model,at,members) values(?,?,?,?,?,?)', id, bot, title, '', time.time(), json.dumps(list(members)) if members else '')
        return self.thread(id)

    # rooms: threads with several bots
    def rooms(self): return self.q('select * from threads where bot=? order by at desc', ROOM)
    def add_room(self, title, members): return self.add_thread(ROOM, title, members)
    def members(self, thread):
        "The bot ids of a room, in order; the first leads. Empty for a one-bot chat."
        t = self.thread(thread)
        return [b for b in json.loads(t['members'] or '[]') if self.bot(b)] if t and t['bot'] == ROOM else []

    def set_thread(self, id, **kw):
        if 'members' in kw: kw['members'] = json.dumps(list(kw['members']))
        kw = {k: v for k, v in kw.items() if k in ('title', 'model', 'at', 'members')}
        if kw: self.q(f"update threads set {', '.join(f'{k}=?' for k in kw)} where id=?", *kw.values(), id)
        return self.thread(id)

    def del_thread(self, id):
        for s in self.q('select id from schedules where thread=?', id): self.del_schedule(s['id'])
        self.q('delete from runs where thread=?', id)
        self.q('delete from msgs where thread=?', id)
        self.q('delete from threads where id=?', id)

    # messages
    def add_msg(self, thread, role, text, **meta):
        with self.lock, self.db:
            c = self.db.execute('insert into msgs(thread,role,text,meta,at) values(?,?,?,?,?)', (thread, role, text, json.dumps(meta), time.time()))
            self.db.execute('update threads set at=? where id=?', (time.time(), thread))
            return c.lastrowid

    def set_meta(self, id, **meta):
        r = self.one('select meta from msgs where id=?', id)
        if r: self.q('update msgs set meta=? where id=?', json.dumps({**json.loads(r['meta'] or '{}'), **meta}), id)

    def set_text(self, id, text): self.q('update msgs set text=? where id=?', text, id)
    def del_msg(self, id): self.q('delete from msgs where id=?', id)

    def msgs(self, thread, after=0, n=200, before=None):
        "Up to the newest `n` rows of `thread` with `after < id < before`, oldest first."
        rows = self.q("select * from msgs where thread=? and id>? and id<? and not (role='bot' and text='') order by id desc limit ?",
                      thread, after, before or 2**62, n)[::-1]
        return [{**r, 'meta': json.loads(r['meta'] or '{}')} for r in rows]

    def first_msg_id(self, thread): return (self.one('select min(id) m from msgs where thread=?', thread) or {}).get('m')

    def export(self, thread):
        "The chat as markdown: who said what, with tool calls, asks and errors as quotes."
        t, names = self.thread(thread), {b['id']: b['name'] for b in self.bots()}
        return f"# {t['title']}\n\n" + '\n\n'.join(md_row(m, names.get(m['meta'].get('bot') or t['bot'], 'Bot')) for m in self.msgs(thread, n=2**31)) + '\n'

    def last_msg(self, thread): return self.one("select role, text, at from msgs where thread=? and role in ('user','bot') and text!='' order by id desc limit 1", thread)

    def unseen(self, thread, bot):
        "The room's user and bot messages since `bot` last spoke, oldest first."
        rows = self.q("select * from msgs where thread=? and role in ('user','bot') and text!='' order by id", thread)
        rows = [{**r, 'meta': json.loads(r['meta'] or '{}')} for r in rows]
        last = max((i for i, r in enumerate(rows) if r['role'] == 'bot' and r['meta'].get('bot') == bot), default=-1)
        return rows[last + 1:]

    # web push subscriptions
    def subs(self): return [json.loads(r['data']) for r in self.q('select data from subs')]
    def add_sub(self, sub): self.q('insert or replace into subs values(?,?,?)', sub['endpoint'], json.dumps(sub), time.time())
    def del_sub(self, endpoint): self.q('delete from subs where endpoint=?', endpoint)

    # schedules
    SCHED = '''select id,bot,thread,prompt,every,next,on_,at,hook,watch,seen,kind,
               (select count(*) from runs where schedule=s.id) runs, (select max(at) from runs where schedule=s.id) last from schedules s'''

    def schedules(self, bot=None):
        return self.q(f'{self.SCHED} where bot=? order by at', bot) if bot else self.q(f'{self.SCHED} order by at')

    def add_schedule(self, bot, thread, prompt, every, watch='', kind=''):
        "Schedule `prompt` in `thread`; `kind='remind'` posts it as a reminder with no model turn. An email schedule returns its provider secret once."
        id, every = uid('s_'), str(every).strip().lower()
        secret = secrets.token_urlsafe(32) if every == 'email' else None
        self.q('insert into schedules(id,bot,thread,prompt,every,next,on_,at,hook,watch,email_digest,kind) values(?,?,?,?,?,?,?,?,?,?,?,?)',
               id, bot, thread, prompt, every, next_at(every, watch=watch), 1, time.time(), '' if secret else uuid.uuid4().hex, watch,
               hashlib.sha256(secret.encode()).digest() if secret else None, kind)
        s = self.schedule(id)
        if secret: s['email_secret'] = secret
        return s

    def schedule(self, id): return self.one(f'{self.SCHED} where id=?', id)
    def set_seen(self, id, seen): self.q('update schedules set seen=? where id=?', seen, id)

    def add_run(self, s, how):
        return self.one("insert into runs(schedule,bot,thread,prompt,how,status,at) values(?,?,?,?,?,'running',?) returning id",
                        s['id'], s['bot'], s['thread'], s['prompt'], how, time.time())['id']

    def finish_run(self, id, status, outcome, message=None):
        self.q("update runs set status=?,outcome=?,message=?,finished=? where id=? and status='running'", status, outcome[:500], message, time.time(), id)

    def runs(self, id=None, n=20, bot=None):
        rows = self.q('''select * from runs where (? is null or schedule=?) and (? is null or bot=?) order by id desc limit ?''',
                      id, id, bot, bot, n)
        for r in rows:
            th, mid = r['thread'], r['message']
            r['thread_url'] = f'/#thread={th}' if th else None
            r['result_url'] = f'/api/threads/{th}?after={mid-1}&before={mid+1}' if mid else None
        return rows

    def set_schedule_on(self, id, on):
        "Pause or resume a schedule; resuming moves its next run on from now. A past `once@` cannot resume."
        s = self.schedule(id)
        if s and on: self.q('update schedules set on_=1, next=? where id=?', next_at(s['every']), id)
        elif s: self.q('update schedules set on_=0 where id=?', id)
        return self.schedule(id)

    def due(self, now=None): return self.q('select * from schedules where on_=1 and next<=?', now or time.time())
    def bump(self, id, every):
        "Move a schedule to its next run, or delete it when it runs once."
        if is_once(every): self.q('delete from schedules where id=?', id)
        else: self.q('update schedules set next=? where id=?', next_at(every), id)
    def del_schedule(self, id):
        self.q('delete from runs where schedule=?', id); self.q('delete from schedules where id=?', id)

    # tasks: a board you and the bots share
    def tasks(self): return self.q('select * from tasks order by at desc')
    def task(self, id): return self.one('select * from tasks where id=?', id)

    def add_task(self, title, body='', bot='', thread=''):
        id = uid('t_')
        self.q('insert into tasks values(?,?,?,?,?,?,?,?)', id, title, body, bot, 'todo', thread, '', time.time())
        return self.task(id)

    def set_task(self, id, **kw):
        if kw.get('status', 'todo') not in STATUS: raise ValueError(f"status must be one of {', '.join(STATUS)}")
        kw = {k: v for k, v in kw.items() if k in ('title', 'body', 'bot', 'status', 'thread', 'note')}
        if kw: self.q(f"update tasks set {', '.join(f'{k}=?' for k in kw)}, at=? where id=?", *kw.values(), time.time(), id)
        return self.task(id)

    def del_task(self, id): self.q('delete from tasks where id=?', id)

    # settings
    def pref(self, k, d=''): return (self.one('select v from prefs where k=?', k) or {}).get('v', d)
    def set_pref(self, k, v): self.q('insert or replace into prefs values(?,?)', k, v)
