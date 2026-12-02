"Live agents per thread, their turns, and one event bus for every page."
import asyncio, base64, threading, time
from collections import OrderedDict
from .store import parse_every

__all__ = ['Bus', 'Hub', 'mk_bot_agent', 'bot_tools', 'Persist', 'decode_image']

MAX_LIVE = 8   # agents kept warm; the oldest idle one closes beyond this
CLIP = 4000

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

def mk_bot_agent(bot, thread, cfg):
    "A ramabana agent for `bot` in `thread`: the bot's folder, model, persona and approval mode; asks wait for a page."
    from ramabana.agent import mk_agent
    a, _ = mk_agent([bot['root']], model=bot['model'] or None, approve=bot['approve'] or 'ask', cfg=cfg, session_id=thread,
                    extra_sp=bot['persona'] or '', web=bool(bot['web']), python='off', no_listener='wait', timeout=None,
                    max_cost=bot['max_cost'], beat=False, history_name='valmiki')
    try: a.resume_session(thread)
    except (KeyError, RuntimeError): pass
    return a

def bot_tools(store, agent, bot, thread):
    "Tools that let a bot schedule its own work in this chat."
    def schedule_task(prompt: str, # the instruction to run each time, written to yourself
                      every: str,  # 15m, 2h, 1d, or daily@07:30 in the server's local time
                      ) -> str:
        "Run `prompt` in this chat on a schedule, as a new turn each time. Returns the schedule id."
        try: parse_every(every)
        except ValueError as e: return str(e)
        if not agent.approvals.request('schedule_task', {'prompt': prompt, 'every': every}, force=True): return 'refused'
        return f"scheduled {store.add_schedule(bot['id'], thread, prompt, every)['id']}"
    def list_schedules() -> str:
        "This bot's schedules: id, every, prompt."
        return '\n'.join(f"{s['id']} · {s['every']} · {s['prompt']}" for s in store.schedules(bot['id'])) or 'none'
    def cancel_schedule(id: str, # a schedule id from list_schedules
                        ) -> str:
        "Stop one of this bot's schedules."
        store.del_schedule(id)
        return 'cancelled'
    return schedule_task, list_schedules, cancel_schedule

def decode_image(s):
    "Bytes of a data URL or bare base64 string."
    return base64.b64decode(s.split(',', 1)[1] if s.startswith('data:') else s)

class Persist:
    "Keep one turn's AG-UI events as chat rows, in the order they started: bot text, tool calls, asks and errors."
    def __init__(self, store, thread): self.store, self.thread, self.text, self.tools, self.asks, self.last = store, thread, {}, {}, {}, ''

    def __call__(self, e):
        t, s, th = e['type'], self.store, self.thread
        if t == 'TEXT_MESSAGE_START': self.text[e['messageId']] = [s.add_msg(th, 'bot', ''), '']
        elif t == 'TEXT_MESSAGE_CONTENT' and (m := self.text.get(e['messageId'])): m[1] += e['delta']
        elif t == 'TEXT_MESSAGE_END' and (m := self.text.pop(e['messageId'], None)):
            if txt := m[1].strip(): self.last = txt; s.set_text(m[0], txt)
            else: s.del_msg(m[0])
        elif t == 'TOOL_CALL_START': self.tools[e['toolCallId']] = s.add_msg(th, 'tool', e['toolCallName'], call=e['toolCallId'], nested=e.get('parentMessageId') in self.tools)
        elif t == 'TOOL_CALL_ARGS' and (i := self.tools.get(e['toolCallId'])): s.set_meta(i, args=e['delta'][:CLIP])
        elif t == 'TOOL_CALL_RESULT' and (i := self.tools.pop(e['toolCallId'], None)): s.set_meta(i, result=str(e.get('content', ''))[:CLIP], done=True)
        elif t == 'CUSTOM' and e.get('name') == 'ask': self.ask(e['value'])
        elif t == 'RUN_ERROR': s.add_msg(th, 'error', e.get('message', 'failed'))

    def ask(self, v):
        if v['event'] == 'raised': self.asks[v['id']] = self.store.add_msg(self.thread, 'ask', v['summary'], **v)
        elif i := self.asks.pop(v['id'], None): self.store.set_meta(i, answer=v['answer'], note=v['note'], event='answered')

class Hub:
    "Owns one agent per live thread, runs turns in worker threads, and publishes every event on `bus`."
    def __init__(self, store, mk=mk_bot_agent, notify=None):
        self.store, self.mk, self.notify, self.bus = store, mk, notify or (lambda *a: None), Bus()
        self.live, self.runs, self.lock = OrderedDict(), {}, threading.RLock()

    def pub(self, thread, **ev): self.bus.pub({'thread': thread, **ev})

    def agent(self, thread):
        with self.lock:
            if (a := self.live.get(thread)) is not None: self.live.move_to_end(thread); return a
            th = self.store.thread(thread)
            bot = self.store.bot(th['bot'])
            a = self.mk(bot, thread, self.store.bot_dir(bot['id'])/'cfg')
            if th['model']: a.set_model(th['model'])
            for f in bot_tools(self.store, a, bot, thread): a.add_tool(f)
            self.live[thread] = a
            self._trim()
            return a

    def _trim(self):
        idle = [t for t in self.live if t not in self.runs]
        while len(self.live) > MAX_LIVE and idle: self.drop(idle.pop(0))

    def drop(self, thread):
        "Close `thread`'s agent; the next turn reopens it from its saved session."
        with self.lock: a = self.live.pop(thread, None)
        if a is not None: a.close()

    def busy(self, thread): return thread in self.runs

    def reset_bot(self, bot):
        "Close the idle agents of `bot`, so its next turns pick up a changed persona, model or mode."
        for t in [t for t in self.live if t not in self.runs and (th := self.store.thread(t)) and th['bot'] == bot]: self.drop(t)

    def send(self, thread, text, images=()):
        "Start a turn, or steer the running one. Returns 'started' or 'steered'."
        th = self.store.thread(thread)
        if th is None: raise KeyError(thread)
        mid = self.store.add_msg(thread, 'user', text, images=len(images))
        self.pub(thread, type='USER_MESSAGE', id=mid, text=text)
        if th['title'] == 'New chat': self.store.set_thread(thread, title=' '.join(text.split())[:60] or 'New chat'); self.pub(thread, type='THREAD')
        with self.lock:
            if thread in self.runs: self.agent(thread).steer(text); return 'steered'
            self.runs[thread] = w = threading.Thread(target=self._turn, args=(thread, text, list(images)), daemon=True, name=f'valmiki-{thread}')
        self.pub(thread, type='BUSY', busy=True)
        w.start()
        return 'started'

    def _turn(self, thread, text, images):
        keep, err = Persist(self.store, thread), ''
        try:
            a = self.agent(thread)
            for e in a.events(a.compose(text, image=images or None)):
                keep(e)
                self.pub(thread, **e)
                if e['type'] == 'CUSTOM' and e.get('name') == 'ask' and e['value']['event'] == 'raised': self._tell(thread, f"asks: {e['value']['summary']}")
                if e['type'] == 'RUN_ERROR': err = e.get('message', '')
        except Exception as e:
            err = f'{type(e).__name__}: {e}'
            self.store.add_msg(thread, 'error', err)
            self.pub(thread, type='RUN_ERROR', message=err)
        finally:
            with self.lock: self.runs.pop(thread, None)
            self.pub(thread, type='BUSY', busy=False)
            if not self.bus.subs: self._tell(thread, err or keep.last[:300] or 'done')

    def _tell(self, thread, text):
        th = self.store.thread(thread)
        bot = self.store.bot(th['bot']) if th else None
        try: self.notify(f"{bot['emoji']} {bot['name']}" if bot else 'valmiki', text, thread)
        except Exception: pass

    def cancel(self, thread):
        if thread in self.runs and (a := self.live.get(thread)) is not None: a.cancel()

    def answer(self, thread, ask, ok, note='', session=False):
        "Answer an approval card. `session` approves the rest of this thread's session."
        a = self.live.get(thread)
        return a is not None and a.approvals is not None and a.approvals.answer(ask, ok, note, session=session) is not None

    def waiting(self, thread):
        a = self.live.get(thread)
        return [x.dict() for x in a.approvals.waiting] if a is not None and a.approvals is not None else []

    def set_model(self, thread, name):
        self.store.set_thread(thread, model=name)
        if (a := self.live.get(thread)) is not None: a.set_model(name)

    def close(self):
        for t in list(self.live): self.drop(t)
