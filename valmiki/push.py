"Web Push to installed pages, with VAPID keys kept in the data folder. Needs `valmiki[push]`."
import base64, json
from pathlib import Path

__all__ = ['vapid_keys', 'web_push']

def _b64(b): return base64.urlsafe_b64encode(b).rstrip(b'=').decode()

def vapid_keys(home):
    "`(public key for the page, private key PEM)`, made once into `home/vapid.json`."
    p = Path(home)/'vapid.json'
    if not p.exists():
        from cryptography.hazmat.primitives import serialization as ser
        from cryptography.hazmat.primitives.asymmetric import ec
        k = ec.generate_private_key(ec.SECP256R1())
        pem = k.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()).decode()
        pub = _b64(k.public_key().public_bytes(ser.Encoding.X962, ser.PublicFormat.UncompressedPoint))
        p.write_text(json.dumps({'public': pub, 'private': pem})); p.chmod(0o600)
    d = json.loads(p.read_text())
    return d['public'], d['private']

def web_push(store, home, sub_email='mailto:valmiki@localhost'):
    "A `notify(title, text, thread)` that pushes to the devices of the chat's person, or None without pywebpush. Gone subscriptions are dropped."
    try: from pywebpush import webpush, WebPushException
    except ImportError: return None
    _, pem = vapid_keys(home)
    from py_vapid import Vapid
    key = Vapid.from_pem(pem.encode())
    def notify(title, text, thread):
        for s in store.subs(store.person_of(thread)):
            try: webpush(s, json.dumps({'title': title, 'body': text, 'thread': thread}), vapid_private_key=key, vapid_claims={'sub': sub_email}, ttl=3600, timeout=10)
            except WebPushException as e:
                if getattr(e.response, 'status_code', 0) in (404, 410): store.del_sub(s['endpoint'])
    return notify
