"Run due schedules as turns in their chats."
import threading, time

__all__ = ['Scheduler']

class Scheduler:
    "A daemon thread that checks `store.due()` every `every` seconds and sends each prompt to its thread."
    def __init__(self, store, hub, every=20): self.store, self.hub, self.every, self.stop_ = store, hub, every, threading.Event()

    def tick(self, now=None):
        "Start each due schedule whose thread is idle; returns the ids started."
        out = []
        for s in self.store.due(now):
            if self.store.thread(s['thread']) is None: self.store.del_schedule(s['id']); continue
            if self.hub.busy(s['thread']): continue
            self.store.bump(s['id'], s['every'])
            self.hub.send(s['thread'], f"⏰ {s['prompt']}", to=[s['bot']] if self.store.members(s['thread']) else None)
            out.append(s['id'])
        return out

    def run(self):
        while not self.stop_.wait(self.every):
            try: self.tick()
            except Exception as e: print('valmiki schedule:', e)

    def start(self): threading.Thread(target=self.run, daemon=True, name='valmiki-sched').start(); return self
    def stop(self): self.stop_.set()
