"Telegram as another way in: one linked Telegram chat talks to one valmiki chat and gets its replies and asks."
import json, os, re, secrets, threading, time, urllib.request

__all__ = ['Telegram', 'telegram']

API = 'https://api.telegram.org/bot{}/{}'
YES, NO = {'yes', 'y', 'allow', 'ok'}, {'no', 'n', 'deny'}

class Telegram:
    "Long-polls the Bot API with `token`. `send` posts to Telegram; tests pass a fake."
    def __init__(self, store, hub, token, send=None):
        self.store, self.hub, self.token, self.stop_ = store, hub, token, threading.Event()
        self.send = send or (lambda chat, text: self.api('sendMessage', chat_id=chat, text=text[:4000]))
        hub.taps.append(self.tap)

    def api(self, method, **kw):
        "Call the Bot API; `kw` goes to Telegram, including getUpdates' own long-poll `timeout`."
        req = urllib.request.Request(API.format(self.token, method), data=json.dumps(kw).encode(), headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(req, timeout=kw.get('timeout', 0) + 15) as r: return json.loads(r.read())['result']

    def link_code(self):
        "A 6-digit code, good for 10 minutes, that links the Telegram chat it is sent from."
        code = f'{secrets.randbelow(10**6):06d}'
        self.store.set_pref('tg.code', f'{code}:{time.time() + 600}')
        return code

    def thread(self):
        "The valmiki chat Telegram talks to: made on first use with the first bot."
        if (th := self.store.pref('tg.thread')) and self.store.thread(th): return th
        th = self.store.add_thread(self.store.bots()[0]['id'], '📱 Telegram')['id']
        self.store.set_pref('tg.thread', th)
        return th

    def on(self, chat, text):
        "One message from Telegram: a link code from a new chat; an answer to a waiting ask; else a message to the chat."
        chat, text = str(chat), (text or '').strip()
        if chat != self.store.pref('tg.chat'):
            code, until = (self.store.pref('tg.code') or ':0').split(':')
            if code and text.split()[-1:] == [code] and time.time() < float(until):
                self.store.set_pref('tg.chat', chat); self.store.set_pref('tg.code', '')
                return self.send(chat, 'Linked. Your messages here now go to valmiki.')
            if code and re.search(r'\d{6}', text): self.store.set_pref('tg.code', '')   # a wrong guess spends the code; /start does not
            return self.send(chat, 'Open valmiki, Settings, Link Telegram, and send the code here.')
        th = self.thread()
        if (w := self.hub.waiting(th)) and text.lower() in YES | NO: return self.hub.answer(th, w[0]['id'], text.lower() in YES, 'from Telegram')
        if text: self.hub.send(th, text)

    def tap(self, thread, text):
        if (chat := self.store.pref('tg.chat')) and thread == self.store.pref('tg.thread'): self.send(chat, text)

    def loop(self):
        offset = 0
        while not self.stop_.is_set():
            try:
                for u in self.api('getUpdates', offset=offset, timeout=25):
                    offset = u['update_id'] + 1
                    if m := u.get('message'): self.on(m['chat']['id'], m.get('text', ''))
            except Exception as e: print('valmiki telegram:', e); self.stop_.wait(5)

    def start(self): threading.Thread(target=self.loop, daemon=True, name='valmiki-telegram').start(); return self
    def stop(self): self.stop_.set()

def telegram(store, hub, token=None):
    "A `Telegram` bridge for `$VALMIKI_TELEGRAM`, a BotFather token, or None without one."
    token = token or os.environ.get('VALMIKI_TELEGRAM', '')
    return Telegram(store, hub, token) if token else None
