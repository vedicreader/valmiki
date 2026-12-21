"Offline Docker workspaces and browser sessions for opted-in bots."
import json, re, subprocess, threading

IMAGE = 'valmiki-computer:1'
TOOLS = ('computer_shell', 'computer_browser')


class Unavailable(RuntimeError): pass
class Conflict(RuntimeError): pass


def launch(kind):
    command = ['python', '-I', '/browser.py'] if kind == 'browser' else ['sleep', '3600']
    # Docker can inject credentials from the client's configured proxies.
    proxies = [f'--env={name}=' for p in ('HTTP_PROXY', 'HTTPS_PROXY', 'FTP_PROXY', 'NO_PROXY', 'ALL_PROXY') for name in (p, p.lower())]
    return ['run', '--detach', '--rm', '--init', '--pull=never', '--network=none', '--user=1000:1000',
            '--read-only', '--cap-drop=ALL', '--security-opt=no-new-privileges', '--log-driver=none',
            '--pids-limit=192', '--memory=1g', '--memory-swap=1g', '--cpus=1', '--shm-size=256m',
            '--tmpfs=/tmp:rw,nosuid,nodev,size=256m,mode=1777', '--workdir=/tmp', '--env=HOME=/tmp', *proxies, IMAGE, *command]


def _docker(*args, data='', timeout=20):
    try:
        p = subprocess.run(['docker', *args], input=data.encode(), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=timeout, check=True)
    except (OSError, subprocess.SubprocessError):
        raise Unavailable(f'Docker unavailable or action failed. Check Docker and the local {IMAGE} image.') from None
    return p.stdout.decode(errors='replace').strip()


def validate(action, arg):
    if action == 'view' and arg is None: return
    if action == 'press' and arg in ('Tab', 'Enter', 'Backspace', 'Escape', 'ArrowUp', 'ArrowDown', 'PageUp', 'PageDown'): return
    if action in ('type', 'open') and isinstance(arg, str) and 0 < len(arg) <= (4096 if action == 'type' else 64000): return
    if action == 'click' and isinstance(arg, list) and len(arg) == 2 and all(type(v) is int and 0 <= v < lim for v, lim in zip(arg, (1024, 720))): return
    raise ValueError('Invalid browser action or input')


class Computers:
    "One shared workspace and one per dedicated bot. Only full IDs returned by Docker are used."
    def __init__(self, store):
        self.store, self.lock = store, threading.RLock()
        self.ids, self.manual, self.revisions = {}, set(), {}
        self.closed = False

    def _key(self, bot):
        mode = (self.store.bot(bot) or {}).get('computer')
        if mode == 'shared': return '*'
        if mode == 'dedicated': return bot
        raise Conflict('Computer disabled')

    def _drop(self, key):
        self.manual.discard(key)
        for kind in list(self.ids.get(key, {})): self._remove(key, kind)
        self.ids.pop(key, None)

    def _remove(self, key, kind):
        cid = self.ids[key].pop(kind)
        try: _docker('rm', '-f', cid, timeout=5)
        except Unavailable: pass  # Both entry points also exit after one hour.

    def close(self):
        with self.lock:
            self.closed = True
            for key in list(self.ids): self._drop(key)

    def configure(self, bot, mode):
        if mode not in ('off', 'dedicated', 'shared'): raise ValueError('Invalid computer mode')
        with self.lock:
            old = self.store.bot(bot)['computer']
            if old == mode: return
            self.store.q('update bots set computer=? where id=?', mode, bot)
            self.revisions[bot] = self.revisions.get(bot, 0) + 1
            if old == 'dedicated': self._drop(bot)
            if old == 'shared' and not self.store.one("select id from bots where computer='shared'"): self._drop('*')

    def status(self, bot):
        with self.lock:
            mode = self.store.bot(bot)['computer']
            result = dict(mode=mode, manual=False, image=IMAGE)
            if mode == 'off': return result
            key = self._key(bot)
            result['manual'] = key in self.manual
            try:
                _docker('image', 'inspect', '--format={{.Id}}', IMAGE, timeout=4)
                result['ready'] = True
            except Unavailable as e: result.update(ready=False, error=str(e))
            return result

    def _exec(self, key, kind, data):
        if self.closed: raise Conflict('Computer stopped')
        ids = self.ids.setdefault(key, {})
        if kind not in ids:
            cid = _docker(*launch(kind))
            if not re.fullmatch('[0-9a-f]{64}', cid): raise Unavailable('Docker returned no container ID')
            ids[kind] = cid
        cmd = ['python', '-I', '/browser.py', 'client'] if kind == 'browser' else ['python', '-I', '/browser.py', 'shell']
        try: return _docker('exec', '-i', ids[kind], *cmd, data=data)
        except Unavailable:
            self._remove(key, kind)
            raise

    def _browser(self, key, action, arg, screen):
        validate(action, arg)
        reply = self._exec(key, 'browser', json.dumps([action, arg, screen]))
        try: result = json.loads(reply)
        except ValueError: result = None
        if not isinstance(result, dict) or not isinstance(result.get('image' if screen else 'text'), str):
            self._remove(key, 'browser')
            raise Unavailable('Browser action failed. Browser reset.')
        return result

    def control(self, bot, action, arg=None):
        with self.lock:
            key = self._key(bot)
            if action == 'take': self.manual.add(key)
            elif action == 'hand_back': self.manual.discard(key)
            elif key not in self.manual: raise Conflict('Take manual control first')
            else: return self._browser(key, action, arg, True)
            return self.status(bot)

    def tools(self, bot, gate):
        revision = self.revisions.get(bot, 0)
        def run(name, args):
            try:
                with self.lock:
                    key = self._key(bot)
                    if key in self.manual: raise Conflict('Computer under manual control')
                if not gate(name, args): return 'refused'
                with self.lock:
                    if self._key(bot) != key or self.revisions.get(bot, 0) != revision: raise Conflict('Computer configuration changed')
                    if key in self.manual: raise Conflict('Computer under manual control')
                    if name == 'computer_shell': return self._exec(key, 'shell', args['command'])
                    return self._browser(key, args['action'], args['arg'], False)['text']
            except (Unavailable, Conflict, ValueError) as e: return str(e)

        def computer_shell(command: str) -> str:
            "Run a command in the offline Docker workspace under /tmp. Never use a host shell."
            if not isinstance(command, str) or '\x00' in command or not 0 < len(command) <= 16000: return 'Invalid command'
            return run('computer_shell', {'command': command})

        def computer_browser(action: str, value: str = '', x: int = 0, y: int = 0) -> str:
            "Operate the offline 1024x720 browser: open HTML in value, view, click x/y, type value or press a navigation key. Returns visible text."
            arg = [x, y] if action == 'click' else None if action == 'view' else value
            return run('computer_browser', {'action': action, 'arg': arg})
        return [computer_shell, computer_browser]
