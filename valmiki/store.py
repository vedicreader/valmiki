"SQLite store for bots, threads, messages and schedules."
import json, re, sqlite3, threading, time, uuid
from pathlib import Path

__all__ = ['Store', 'uid', 'parse_every', 'next_at']

SCHEMA = '''
create table if not exists bots(id text primary key, name text, emoji text, persona text, model text, root text,
  approve text default 'ask', web int default 1, max_cost real, at real);
create table if not exists threads(id text primary key, bot text, title text, model text, at real);
create table if not exists msgs(id integer primary key, thread text, role text, text text, meta text, at real);
create table if not exists schedules(id text primary key, bot text, thread text, prompt text, every text, next real, on_ int default 1, at real);
create index if not exists msgs_thread on msgs(thread, id);
'''
BOT_COLS = ('name', 'emoji', 'persona', 'model', 'root', 'approve', 'web', 'max_cost')

def uid(pre=''): return pre + uuid.uuid4().hex[:10]

UNITS = dict(m=60, h=3600, d=86400)

def parse_every(s):
    "`'15m'`, `'2h'`, `'1d'` as seconds, or `'daily@07:30'` as `(h, m)`; raises ValueError otherwise."
    s = str(s).strip().lower()
    if m := re.fullmatch(r'(\d+)\s*([mhd])', s): return max(60, int(m[1]) * UNITS[m[2]])
    if m := re.fullmatch(r'daily@(\d{1,2}):(\d{2})', s): return int(m[1]), int(m[2])
    raise ValueError(f'every must look like 15m, 2h, 1d or daily@07:30, not {s!r}')

def next_at(every, now=None):
    "The next run time after `now` for an `every` spec."
    now, p = now or time.time(), parse_every(every)
    if isinstance(p, int): return now + p
    t = time.localtime(now)
    at = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, p[0], p[1], 0, 0, 0, -1))
    return at if at > now else at + 86400

def _row(c, r): return {k[0]: v for k, v in zip(c.description, r)}

class Store:
    "Thread-safe SQLite store under `home`."
    def __init__(self, home):
        self.home = Path(home); self.home.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.home/'valmiki.db', check_same_thread=False)
        self.db.row_factory, self.lock = _row, threading.Lock()
        with self.lock: self.db.executescript(SCHEMA)

    def q(self, sql, *a):
        with self.lock, self.db: return self.db.execute(sql, a).fetchall()

    def one(self, sql, *a): return next(iter(self.q(sql, *a)), None)

    # bots
    def bots(self): return self.q('select * from bots order by at')
    def bot(self, id): return self.one('select * from bots where id=?', id)
    def bot_dir(self, id): return self.home/'bots'/id

    def add_bot(self, name, emoji='🪶', persona='', model='', root='', approve='ask', web=1, max_cost=None):
        id = re.sub(r'[^a-z0-9]+', '-', name.lower()).strip('-') or uid()
        if self.bot(id): id = f'{id}-{uid()[:4]}'
        root = root or str(self.bot_dir(id)/'work')
        Path(root).expanduser().mkdir(parents=True, exist_ok=True)
        self.q('insert into bots values(?,?,?,?,?,?,?,?,?,?)', id, name, emoji, persona, model, root, approve, int(web), max_cost, time.time())
        return self.bot(id)

    def set_bot(self, id, **kw):
        kw = {k: v for k, v in kw.items() if k in BOT_COLS}
        if kw: self.q(f"update bots set {', '.join(f'{k}=?' for k in kw)} where id=?", *kw.values(), id)
        return self.bot(id)

    def del_bot(self, id):
        for t in self.threads(id): self.del_thread(t['id'])
        self.q('delete from bots where id=?', id)

    # threads
    def threads(self, bot): return self.q('select * from threads where bot=? order by at desc', bot)
    def thread(self, id): return self.one('select * from threads where id=?', id)

    def add_thread(self, bot, title='New chat'):
        id = uid('vk_')
        self.q('insert into threads values(?,?,?,?,?)', id, bot, title, '', time.time())
        return self.thread(id)

    def set_thread(self, id, **kw):
        kw = {k: v for k, v in kw.items() if k in ('title', 'model', 'at')}
        if kw: self.q(f"update threads set {', '.join(f'{k}=?' for k in kw)} where id=?", *kw.values(), id)
        return self.thread(id)

    def del_thread(self, id):
        for t in ('msgs', 'schedules'): self.q(f'delete from {t} where thread=?', id)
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

    def msgs(self, thread, after=0, n=200):
        rows = self.q("select * from msgs where thread=? and id>? and not (role='bot' and text='') order by id desc limit ?", thread, after, n)[::-1]
        return [{**r, 'meta': json.loads(r['meta'] or '{}')} for r in rows]

    def last_msg(self, thread): return self.one('select role, text, at from msgs where thread=? order by id desc limit 1', thread)

    # schedules
    def schedules(self, bot=None):
        return self.q('select * from schedules where bot=? order by at', bot) if bot else self.q('select * from schedules order by at')

    def add_schedule(self, bot, thread, prompt, every):
        id = uid('s_')
        self.q('insert into schedules values(?,?,?,?,?,?,?,?)', id, bot, thread, prompt, every, next_at(every), 1, time.time())
        return self.one('select * from schedules where id=?', id)

    def due(self, now=None): return self.q('select * from schedules where on_=1 and next<=?', now or time.time())
    def bump(self, id, every): self.q('update schedules set next=? where id=?', next_at(every), id)
    def del_schedule(self, id): self.q('delete from schedules where id=?', id)
