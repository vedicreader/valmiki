"Live agents per chat, their turns, rooms of several bots, and one event bus for every page."
import asyncio, base64, binascii, re, threading, time
from collections import OrderedDict
from .computers import Computers, TOOLS
from .store import next_at, parse_every
from .tools import extra_tools, judge, explain_ask

__all__ = ['OPUS', 'turn_model', 'Bus', 'Hub', 'mk_bot_agent', 'bot_tools', 'remind_spec', 'Persist', 'decode_image', 'mentions', 'room_prompt', 'route_prompt']

OPUS = 'claude/claude-opus-5-6'   # Claude Code's model when nothing else names one
MAX_LIVE = 12   # agents kept warm; the oldest idle one closes beyond this
MAX_HOPS = 3    # bot-to-bot handoffs one room message may start
CLIP = 4000
REMIND_FORMS = ('once@YYYY-MM-DD HH:MM for one time, in 20m, in 2h or in 1d for one time from now, '
                'daily@HH:MM, weekdays@HH:MM, mon@HH:MM or mon,wed,fri@HH:MM to repeat, or 15m, 2h, 1d to repeat that often')

class Bus:
    "Fan events out from worker threads to every SSE page's asyncio queue."
    def __init__(self): self.subs, self.lock = set(), threading.Lock()

    def sub(self):
        s = (asyncio.get_running_loop(), asyncio.Queue())
        with self.lock: self.subs.add(s)
        return s

    def unsub(self, s):
        with self.lock: self.subs.discard(s)

    def pub(self, ev):
        with self.lock: subs = list(self.subs)
        for loop, q in subs:
            try: loop.call_soon_threadsafe(q.put_nowait, ev)
            except RuntimeError: self.unsub((loop, q))

def turn_model(bot):
    "The bot's model, else ramabana's `RAMABANA_MODEL` or config turn model, else Opus 5.6 through Claude Code."
    from ramabana.core import env, setting
    return bot['model'] or env('MODEL') or setting('jobs.turn') or OPUS

def mk_bot_agent(bot, session, cfg):
    "A ramabana agent for `bot` in `session`: the bot's folder, model, persona and approval mode; asks wait for a page."
    from ramabana.agent import mk_agent
    judged = bot['approve'] == 'judge'
    isolated = bot.get('computer', 'off') != 'off'
    opts = dict(only_tools=TOOLS, extensions=False, subagents=False, poll_every=0) if isolated else {}
    a, _ = mk_agent([bot['root']], model=turn_model(bot), approve='ask' if judged else bot['approve'] or 'ask', cfg=cfg, session_id=session,
                    extra_sp=bot['persona'] or '', web=not isolated and bool(bot['web']), python='off', no_listener='wait', timeout=None,
                    max_cost=bot['max_cost'], beat=False, history_name='valmiki', **opts)
    if judged: a.approvals.policy = judge(a)
    try: a.resume_session(session)
    except (KeyError, RuntimeError): pass
    return a

def stamp(t): return time.strftime('%a %Y-%m-%d %H:%M', time.localtime(t))

def remind_spec(when, now=None):
    "`when` as a schedule spec, with `in 20m` made a `once@`; a ValueError that shows the accepted forms and the server time otherwise."
    now, w = now or time.time(), ' '.join(str(when).lower().split())
    if m := re.fullmatch(r'in (\d+)\s*([mhd])', w): w = time.strftime('once@%Y-%m-%d %H:%M', time.localtime(now + int(m[1]) * {'m': 60, 'h': 3600, 'd': 86400}[m[2]]))
    try: p = parse_every(w)
    except ValueError: p = None
    why = f'{when!r} is not a reminder time' if p is None else f'{when!r} is in the past' if isinstance(p, float) and p <= now else ''
    if why: raise ValueError(f'{why}. Use {REMIND_FORMS}. It is now {stamp(now)}, server time.')
    return w

def bot_tools(store, agent, bot, thread):
    "Tools that let a bot schedule its own work and set reminders in this chat."
    def schedule_task(prompt: str, # the instruction to run each time, written to yourself
                      every: str,  # 15m, 2h, 1d, daily@07:30, weekdays@09:00, weekly (Monday 09:00), mon@09:00, mon,wed,fri@18:00, once@2026-12-10 18:00 for a one-time reminder, or hook to run only from its webhook; the server's local time
                      watch: str = '', # a URL: run only when that page changed since the last check
                      ) -> str:
        "Run `prompt` in this chat on a schedule, as a new turn each time; a `once@` schedule runs one time and is then removed. Every schedule also gets a webhook. For a plain reminder that needs no work, use remind. Returns the schedule id."
        if every.strip().lower() == 'email': return 'Create email routines through the paired schedules API to collect the provider secret.'
        try: next_at(every, watch=watch)
        except ValueError as e: return str(e)
        if not agent.approvals.request('schedule_task', {'prompt': prompt, 'every': every, 'watch': watch}, force=True): return 'refused'
        return f"scheduled {store.add_schedule(bot['id'], thread, prompt, every, watch)['id']}"
    def remind(when: str, # in 20m, once@2027-01-05 09:00, daily@07:30, weekdays@09:00, mon@09:00, mon,wed,fri@18:00; 15m, 2h or 1d repeat forever; the server's local time
               text: str, # what the user reads, such as "Call the bank"
               ) -> str:
        "Remind the user: at `when` valmiki posts `text` in this chat and sends a notification, with no model turn. Times are the server's local time, which you may not know: use `in 20m` for a time from now, or pass when='now' to get the date and time without setting anything. Returns the reminder id and when it fires."
        if str(when).strip().lower() == 'now': return f'It is now {stamp(time.time())}, server time. Nothing was set.'
        if not (text := ' '.join(str(text).split())[:500]): return 'text is empty: say what to remind the user of'
        try: s = store.add_schedule(bot['id'], thread, text, remind_spec(when), kind='remind')
        except ValueError as e: return str(e)
        return f"reminder {s['id']} fires {stamp(s['next'])} server time{'' if s['every'].startswith('once@') else ', then ' + s['every']}"
    def list_schedules() -> str:
        "This bot's schedules and reminders: id, every, next run, prompt or reminder text."
        return '\n'.join(sched_line(s) for s in store.schedules(bot['id'])) or 'none'
    def cancel_schedule(id: str, # a schedule or reminder id from list_schedules
                        ) -> str:
        "Stop one of this bot's schedules or reminders."
        if (store.schedule(id) or {}).get('bot') != bot['id']: return f'no schedule {id} of yours; see list_schedules'
        store.del_schedule(id)
        return 'cancelled'
    return schedule_task, list_schedules, cancel_schedule, remind

def sched_line(s):
    "A schedule as one line: id, spec, next run or paused, prompt; a reminder's text has a bell."
    when = 'paused' if not s['on_'] else 'on email' if s['every'] == 'email' else 'on its webhook' if s['every'] == 'hook' else time.strftime('%Y-%m-%d %H:%M', time.localtime(s['next']))
    return f"{s['id']} · {s['every']} · next {when} · {'🔔 ' if s.get('kind') == 'remind' else ''}{s['prompt']}"

def decode_image(s):
    "Bytes of a data URL or bare base64 string; ValueError when it is neither."
    try: return base64.b64decode(str(s).split(',', 1)[1] if str(s).startswith('data:') else str(s), validate=True)
    except (binascii.Error, IndexError) as e: raise ValueError(f'not a base64 image: {e}') from None

def mentions(text, bots):
    "Ids of `bots` that `text` @mentions by id or name, in order of first mention; `@all` or `@everyone` names every bot."
    if re.search(r'@(all|everyone)\b', text, re.I): return [b['id'] for b in bots]
    found = []
    for m in re.finditer(r'@([\w-]+)', text):
        w = m[1].lower()
        b = next((b for b in bots if w in (b['id'].lower(), b['name'].lower().replace(' ', ''), b['name'].lower().split()[0])), None)
        if b and b['id'] not in found: found.append(b['id'])
    return found

def room_prompt(title, bots, me, rows):
    "What bot `me` reads in a room: who is there, then each message since it last spoke, then how to answer."
    name = {b['id']: b['name'] for b in bots}
    lines = [f"{name.get(r['meta'].get('bot'), r['meta'].get('bot', 'a bot')) if r['role'] == 'bot' else 'User'}: {r['text']}" for r in rows]
    who = ', '.join(f"{b['name']}{' (lead)' if i == 0 else ''}" for i, b in enumerate(bots))
    return (f"[Room “{title}” with {who}. You are {name[me]}. Messages since you last spoke:]\n\n" + '\n\n'.join(lines) +
            f"\n\n[Reply to the room as {name[me]}. To hand part of the work to another member, write @Name and what you need from them.]")

def route_prompt(bots, text):
    "The question the router answers: which member should take `text`."
    return 'Members:\n' + '\n'.join(f"- {b['id']}: {(b['persona'] or b['name'])[:200]}" for b in bots) + f'\n\nMessage: {text}\n\nWhich member should answer it?'

class Persist:
    "Keep one turn's AG-UI events as chat rows, in the order they started: bot text, tool calls, asks and errors."
    def __init__(self, store, thread, bot=''):
        self.store, self.thread, self.bot = store, thread, bot
        self.text, self.tools, self.asks, self.last, self.message, self.calls = {}, {}, {}, '', None, set()

    def add(self, role, text, **meta): return self.store.add_msg(self.thread, role, text, bot=self.bot, **meta)

    def __call__(self, e):
        t, s = e['type'], self.store
        if t == 'TEXT_MESSAGE_START': self.text[e['messageId']] = [self.add('bot', ''), '']
        elif t == 'TEXT_MESSAGE_CONTENT' and (m := self.text.get(e['messageId'])): m[1] += e['delta']
        elif t == 'TEXT_MESSAGE_END' and (m := self.text.pop(e['messageId'], None)):
            if txt := m[1].strip(): self.last, self.message = txt, m[0]; s.set_text(m[0], txt)
            else: s.del_msg(m[0])
        elif t == 'TOOL_CALL_START':   # a background helper's calls arrive after the call that started it has returned
            self.tools[e['toolCallId']] = self.add('tool', e['toolCallName'], call=e['toolCallId'], nested=e.get('parentMessageId') in self.calls)
            self.calls.add(e['toolCallId'])
        elif t == 'TOOL_CALL_ARGS' and (i := self.tools.get(e['toolCallId'])): s.set_meta(i, args=e['delta'][:CLIP])
        elif t == 'TOOL_CALL_RESULT' and (i := self.tools.pop(e['toolCallId'], None)): s.set_meta(i, result=str(e.get('content', ''))[:CLIP], done=True)
        elif t == 'CUSTOM' and e.get('name') == 'ask': self.ask(e['value'])
        elif t == 'RUN_ERROR': self.message = self.add('error', e.get('message') or 'failed')

    def ask(self, v):
        if v['event'] == 'raised': self.asks[v['id']] = self.add('ask', v['summary'], **v)
        elif i := self.asks.pop(v['id'], None): self.store.set_meta(i, answer=v['answer'], note=v['note'], event='answered')

class Hub:
    "Owns one agent per bot per live chat, runs turns in worker threads, and publishes every event on `bus`."
    def __init__(self, store, mk=mk_bot_agent, notify=None, fernet=None):
        self.store, self.mk, self.notify, self.bus, self.fernet, self.taps = store, mk, notify or (lambda *a: None), Bus(), fernet, []   # taps: `fn(thread, text)` for replies and asks
        self.computers = Computers(store)
        self.live, self.runs, self.cur, self.lock = OrderedDict(), {}, {}, threading.RLock()
        self.pending, self.stopped = {}, set()   # messages no turn has read yet; chats whose turn the user stopped
        self.hooks = {}   # webhook turns waiting for their own result
        self.replies = {}   # one callback per active chat, including its unread follow-up

    def pub(self, thread, **ev): self.bus.pub({'thread': thread, **ev})

    @staticmethod
    def key(thread, bot, room): return f'{thread}~{bot}' if room else thread

    def agent(self, thread, bot=None):
        "The live agent of `bot` in `thread`, opened from its saved session when needed; `bot` defaults to the chat's own."
        th = self.store.thread(thread)
        room = bool(self.store.members(thread))
        bot = bot or th['bot']
        k = self.key(thread, bot, room)
        with self.lock:
            if (a := self.live.get(k)) is not None: self.live.move_to_end(k); return a
            b = self.store.bot(bot)
            a = self.mk(b, k, self.store.bot_dir(bot)/'cfg')
            if th['model'] and not room: a.set_model(th['model'])
            if b['computer'] == 'off':
                for f in bot_tools(self.store, a, b, thread): a.add_tool(f)
            for f in extra_tools(self.store, self, a, b, thread, self.fernet): a.add_tool(f)
            self.live[k] = a
            self._trim()
            return a

    def agents(self, thread): return [a for k, a in list(self.live.items()) if k == thread or k.startswith(thread + '~')]

    def _trim(self):
        idle = [k for k in self.live if k.split('~')[0] not in self.runs]
        while len(self.live) > MAX_LIVE and idle: self._close(idle.pop(0))

    def _close(self, k):
        with self.lock: a = self.live.pop(k, None)
        if a is not None: a.close()

    def drop(self, thread):
        "Close every agent of `thread`; the next turn reopens them from their saved sessions."
        for k in [k for k in self.live if k == thread or k.startswith(thread + '~')]: self._close(k)

    def busy(self, thread):
        with self.lock: return thread in self.runs

    def reset_bot(self, bot):
        "Close the idle agents of `bot`, so its next turns pick up a changed persona, model or mode."
        for k in [k for k in self.live if k.split('~')[0] not in self.runs]:
            th = self.store.thread(k.split('~')[0])
            if th and (th['bot'] == bot or k.endswith('~' + bot)): self._close(k)

    def send(self, thread, text, images=(), to=None, run=None, on_reply=None):
        "Start or steer a turn. `on_reply` receives the final bot text. A webhook queues behind a busy turn."
        th = self.store.thread(thread)
        if th is None: raise KeyError(thread)
        if run is not None and self.busy(thread):   # the scheduler holds lock across registration and send
            self.hooks.setdefault(thread, []).append((text, to, run))
            return 'queued'
        mid = self.store.add_msg(thread, 'user', text, images=len(images))
        self.pub(thread, type='USER_MESSAGE', id=mid, text=text)
        if th['title'] == 'New chat': self.store.set_thread(thread, title=' '.join(text.split())[:60] or 'New chat'); self.pub(thread, type='THREAD')
        with self.lock:
            if thread in self.runs:   # steer the turn, or keep it for the next one when no turn listens yet or any more
                if not ((a := self.cur.get(thread)) is not None and a.steer(text)): self.pending.setdefault(thread, []).append((text, list(images)))
                state = 'steered'
            else:
                self._start(thread, text, images, to, run)
                state = 'started'
            if on_reply: self.replies[thread] = on_reply
        return state

    def _start(self, thread, text, images=(), to=None, run=None):
        "Run one turn in a worker thread. Call with `lock` held."
        work = self._room if self.store.members(thread) else self._chat
        self.runs[thread] = w = threading.Thread(target=self._work, args=(work, thread, text, list(images), to, run), daemon=True, name=f'valmiki-{thread}')
        self.stopped.discard(thread)
        self.pub(thread, type='BUSY', busy=True)
        try: w.start()
        except Exception:
            self.runs.pop(thread, None)
            self.replies.pop(thread, None)
            self.pub(thread, type='BUSY', busy=False)
            raise

    def _unread(self, thread, a):
        "Messages sent during the turn that no turn read, taken once; none after the user stopped the turn."
        left = self.pending.pop(thread, []) + [(t, []) for t in (a.leftovers() if a is not None else [])]
        return [] if thread in self.stopped else left

    def _work(self, work, thread, text, images, to, run):
        "Run `work`, then the messages it never read as a next turn, else mark the chat idle and notify."
        last, err = '', ''
        try: last, err, message = work(thread, text, images, to)
        except Exception as e:
            err = f'{type(e).__name__}: {e}'
            message = self.store.add_msg(thread, 'error', err)
            self.pub(thread, type='RUN_ERROR', message=err)
        with self.lock:
            if run is not None:
                status = 'cancelled' if thread in self.stopped else 'failed' if err else 'completed'
                self.store.finish_run(run, status, err or last, message)
            self.runs.pop(thread, None)
            left = self._unread(thread, self.cur.pop(thread, None))
            if left and self.store.thread(thread): return self._start(thread, '\n\n'.join(t for t, _ in left), [i for _, im in left for i in im])
            reply = self.replies.pop(thread, None)
            while queued := self.hooks.get(thread):
                text, to, run = queued.pop(0)
                if not queued: self.hooks.pop(thread)
                if not self.store.one('select id from runs where id=? and thread=?', run, thread): continue
                try: self.send(thread, text, to=to, run=run)
                except Exception as e: self.store.finish_run(run, 'failed', str(e))
                else: break
            busy = self.busy(thread)
        if not busy: self.pub(thread, type='BUSY', busy=False)
        if busy and not reply: return
        self._tap(thread, err or last or 'done')
        if not self.bus.subs: self._tell(thread, err or last[:300] or 'done')
        if reply and last and not err: reply(last)

    def _chat(self, thread, text, images, to): return self._run(thread, None, text, images)

    def _run(self, thread, bot, prompt, images):
        "One turn of one bot. Returns `(last text, error, message id)`."
        a = self.agent(thread, bot)
        if self.store.thread(thread)['untrusted']:
            # Resumed sessions and room handoffs can still contain the email.
            a.approvals.mode, a.approvals.policy = 'ask', lambda *_: 'ask'
        with self.lock: self.cur[thread] = a
        keep, err, tag = Persist(self.store, thread, bot or ''), '', {'bot': bot} if bot else {}
        a.vk_ask = prompt   # what the auto-approval judge checks each call against
        if bot: self.pub(thread, type='SPEAKER', bot=bot)
        for e in a.events(a.compose(prompt, image=images or None)):
            ask = e.get('value') if e['type'] == 'CUSTOM' and e.get('name') == 'ask' else None
            if ask: e = {**e, 'value': {**ask, 'explanation': explain_ask(ask)}}
            keep(e)
            self.pub(thread, **e, **tag)
            if ask and ask['event'] == 'raised':
                explanation = e['value']['explanation']
                self._tell(thread, explanation, bot)
                self._tap(thread, f'🔒 {explanation}\nReply yes or no. Yes allows this action once. No blocks it.')
            if e['type'] == 'RUN_ERROR': err = e.get('message') or 'failed'
        with self.lock: self.pending.setdefault(thread, []).extend((t, []) for t in a.leftovers())   # a room's next bot uses another agent
        return keep.last, err, keep.message

    def route(self, thread, text, bots):
        "The bot that should take `text`: the lead's cheap classifier, else the lead."
        lead = bots[0]['id']
        if len(bots) == 1: return lead
        try:
            got = self.agent(thread, lead).classify(route_prompt(bots, text), [b['id'] for b in bots])
            return got if got in {b['id'] for b in bots} else lead
        except Exception: return lead

    def _room(self, thread, text, images, to):
        "Each addressed bot answers in turn and reads what came before; a bot's @mention hands work on, up to `MAX_HOPS` times."
        bots = [self.store.bot(b) for b in self.store.members(thread)]
        queue = [b for b in to or () if b in {x['id'] for x in bots}] or mentions(text, bots) or [self.route(thread, text, bots)]
        last, err, message, hops = '', '', None, 0
        title = self.store.thread(thread)['title']
        while queue:
            b = queue.pop(0)
            last, err, message = self._run(thread, b, room_prompt(title, bots, b, self.store.unseen(thread, b)), images)
            images = []
            if err: break
            nxt = [m for m in mentions(last, bots) if m != b and m not in queue]
            if nxt and hops < MAX_HOPS: hops += 1; queue += nxt
        return last, err, message

    def _tap(self, thread, text):
        for t in self.taps:
            try: t(thread, text)
            except Exception as e: print('valmiki tap:', type(e).__name__)

    def assign(self, task):
        "Start the task's owner on it in a chat of its own, and mark it doing."
        t = self.store.task(task)
        old = self.store.thread(t['thread']) if t['thread'] else None
        th = old['id'] if old and old['bot'] == t['bot'] else self.store.add_thread(t['bot'], f"📋 {t['title'][:56]}")['id']
        self.store.set_task(task, status='doing', thread=th)
        self.send(th, f"📋 Task {task}: {t['title']}\n\n{t['body']}\n\nWork on it. When it is done or stuck, call update_task with review, done or blocked and a one-line note.")
        return th

    def remind(self, thread, bot, text):
        "Post `text` as `bot`'s reminder in `thread` and notify every channel; no model runs. Returns the message id."
        mid = self.store.add_msg(thread, 'remind', text, bot=bot)
        self.pub(thread, type='REMIND', id=mid, bot=bot, text=text)
        self._tap(thread, f'🔔 {text}')
        self._tell(thread, f'🔔 {text}', bot)
        return mid

    def _tell(self, thread, text, bot=None):
        th = self.store.thread(thread)
        b = self.store.bot(bot or (th or {}).get('bot') or '')
        try: self.notify(f"{b['emoji']} {b['name']}" if b else (th or {}).get('title', 'valmiki'), text, thread)
        except Exception: pass

    def cancel(self, thread):
        "Stop the running turn; messages it never read are dropped, not run next."
        with self.lock:
            if thread not in self.runs: return
            self.stopped.add(thread); self.pending.pop(thread, None)
            self.replies.pop(thread, None)
            for _, _, run in self.hooks.pop(thread, []): self.store.finish_run(run, 'cancelled', 'Stopped before start')
            a = self.cur.get(thread)
        if a is not None: a.cancel()

    def answer(self, thread, ask, ok, note='', session=False):
        "Answer an approval card. `session` approves the rest of that bot's session in this chat."
        if session and (self.store.thread(thread) or {}).get('untrusted'): session = False
        return any(a.approvals is not None and a.approvals.answer(ask, ok, note, session=session) is not None for a in self.agents(thread))

    def waiting(self, thread):
        asks = [x.dict() for a in self.agents(thread) if a.approvals is not None for x in a.approvals.waiting]
        for ask in asks: ask['explanation'] = explain_ask(ask)
        return asks

    def model_name(self, thread):
        return next((a.model.name for a in self.agents(thread)), '')

    def set_model(self, thread, name):
        self.store.set_thread(thread, model=name)
        for a in self.agents(thread): a.set_model(name)

    def close(self):
        self.computers.close()
        for k in list(self.live): self._close(k)
