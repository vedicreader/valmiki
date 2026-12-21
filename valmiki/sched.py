"Run schedules as turns in their chats: on time, when a watched page changes, or from a webhook. Each run is logged."
import hashlib, threading, time, urllib.request

__all__ = ['Scheduler', 'page_hash']

def page_hash(url):
    "A hash of the page at `url`, or '' when it cannot be read."
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'valmiki'}), timeout=15) as r: return hashlib.sha256(r.read(2_000_000)).hexdigest()
    except Exception: return ''

class Scheduler:
    "A daemon thread that checks `store.due()` every `every` seconds and sends each prompt to its thread."
    def __init__(self, store, hub, every=20, fetch=page_hash): self.store, self.hub, self.every, self.fetch, self.stop_ = store, hub, every, fetch, threading.Event()

    def tick(self, now=None):
        "Start each due schedule whose thread is idle; a watch runs only when its page changed. Returns the ids started."
        out = []
        for s in self.store.due(now):
            if not self.runnable(s): self.store.del_schedule(s['id']); continue
            if self.hub.busy(s['thread']): continue
            self.store.bump(s['id'], s['every'])
            if s['watch']:
                h = self.fetch(s['watch'])
                if not h or h == s['seen']: continue
                self.store.set_seen(s['id'], h)
                if not s['seen']: continue   # the first look only learns the page
            self.run(s, 'watch' if s['watch'] else 'time', f"(The page at {s['watch']} changed.)" if s['watch'] else '')
            out.append(s['id'])
        return out

    def run(self, s, how, extra=''):
        "Send schedule `s` to its chat now, and log the run as `how`."
        self.store.add_run(s['id'], how)
        self.hub.send(s['thread'], f"⏰ {s['prompt']}" + (f'\n\n{extra}' if extra else ''), to=[s['bot']] if self.store.members(s['thread']) else None)

    def fire(self, id, payload=''):
        "Run schedule `id` from its webhook, with the request body as context. Returns False for a schedule that cannot run."
        s = self.store.schedule(id)
        if not s or not s['on_'] or not self.runnable(s): return False
        self.run(s, 'hook', f'Webhook payload:\n{payload[:4000]}' if payload else '')
        return True

    def runnable(self, s):
        "True while the schedule's chat and bot exist, and the bot is still in it."
        th = self.store.thread(s['thread'])
        return bool(th and self.store.bot(s['bot']) and (th['bot'] == s['bot'] or s['bot'] in self.store.members(th['id'])))

    def loop(self):
        while not self.stop_.wait(self.every):
            try: self.tick()
            except Exception as e: print('valmiki schedule:', e)

    def start(self): threading.Thread(target=self.loop, daemon=True, name='valmiki-sched').start(); return self
    def stop(self): self.stop_.set()
