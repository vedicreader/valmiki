"Bot secrets: encrypted at rest, never shown to the model, sent only to the origin each was saved for."
import time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

__all__ = ['fernet', 'origin_of', 'save', 'call']

class NoRedirect(urllib.request.HTTPRedirectHandler):
    "Return a redirect as is: following it could carry the secret to another origin."
    def redirect_request(self, *a, **kw): return None

OPEN = urllib.request.build_opener(NoRedirect).open

def fernet(home):
    "A Fernet over the owner-only key in `home/secret.key`, made on first use."
    from cryptography.fernet import Fernet
    p = Path(home)/'secret.key'
    if not p.exists(): p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(Fernet.generate_key()); p.chmod(0o600)
    return Fernet(p.read_bytes())

def origin_of(url):
    "`scheme://host[:port]` of `url`; https only, except http to this machine. ValueError otherwise."
    u = urllib.parse.urlsplit(str(url).strip())
    if not u.hostname or not (u.scheme == 'https' or (u.scheme == 'http' and u.hostname in ('localhost', '127.0.0.1'))):
        raise ValueError(f'{url!r} must be an https URL')
    return f'{u.scheme}://{u.netloc.lower()}'

def save(store, f, bot, name, origin, value):
    "Encrypt and keep `value` for `bot` under `name`, bound to `origin`."
    store.q("insert or replace into secrets values(?,?,?,?,?)", bot, name, origin_of(origin), f.encrypt(value.encode()), time.time())

def call(store, f, bot, name, url, method='GET', body='', header='Authorization', scheme='Bearer'):
    "Send a request with secret `name` in `header`; the URL must be on the secret's origin. Returns status and body, the secret masked."
    s = store.one('select * from secrets where bot=? and name=?', bot, name)
    if s is None: return f'no secret {name!r}; ask for it with request_secret'
    if origin_of(url) != s['origin']: return f"{name} may only go to {s['origin']}"
    return send(f.decrypt(s['value']).decode(), url, method, body, header, scheme)

def send(v, url, method, body, header='Authorization', scheme='Bearer'):
    "Send to a validated destination without following redirects. Mask the credential in the result."
    req = urllib.request.Request(url, data=body.encode() or None, method=method.upper(), headers={header: f'{scheme} {v}'.strip(), 'Content-Type': 'application/json'})
    try:
        with OPEN(req, timeout=30) as r: code, out = r.status, r.read(20000).decode(errors='replace')
    except urllib.error.HTTPError as e: code, out = e.code, e.read(4000).decode(errors='replace')
    return f'{code}\n{out}'.replace(v, '[SECRET]')
