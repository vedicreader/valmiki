"`valmiki serve | pair | people | bot`."
import argparse, os, socket, sys
from pathlib import Path

__all__ = ['main']

def home_dir(h=None): return Path(h or os.environ.get('VALMIKI_HOME') or '~/.valmiki').expanduser()

def lan_ips():
    "This machine's non-loopback IPv4 addresses, Tailscale's 100.x first."
    ips = set()
    try: ips |= {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError: pass
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s: s.connect(('10.255.255.255', 1)); ips.add(s.getsockname()[0])
    except OSError: pass
    return sorted((i for i in ips if not i.startswith('127.')), key=lambda i: not i.startswith('100.'))

def pair_urls(token, host, port):
    hosts = lan_ips() if host in ('0.0.0.0', '::') else [host]
    return [f'http://{h}:{port}/#t={token}' for h in hosts]

def show_qr(url):
    try: import segno
    except ImportError: return
    segno.make(url, error='l').terminal(compact=True)

def serve(a):
    if sys.platform == 'darwin':
        import truststore
        truststore.inject_into_ssl()
    import uvicorn
    from .app import mk_app
    from .notify import ntfy
    app = mk_app(home_dir(a.home), notify=ntfy())
    urls = pair_urls(app.state.token, a.host, a.port)
    print(f'valmiki on http://{a.host}:{a.port} · home {home_dir(a.home)}')
    for u in urls: print('pair:', u)
    if urls and not a.no_qr: show_qr(urls[0])
    uvicorn.run(app, host=a.host, port=a.port, log_level='warning')

def family(a):
    "The store over `--home`, with the owner's token in it."
    from .app import token_for
    from .store import Store
    st = Store(home_dir(a.home))
    st.ensure_owner(token_for(home_dir(a.home)))
    return st

def person_token(st, a):
    "A token for a new person, or a new one for a person who is here when `--reset`."
    p = st.by_name(a.person)
    if p and not a.reset: sys.exit(f"{p['name']} is already here. Make a new link with: valmiki pair --reset --person '{p['name']}'")
    if a.reset and not p: sys.exit(f'nobody here is named {a.person}')
    if p: return st.reset_token(p['id'])
    try: return st.add_person(a.person, a.role, a.cloud)[1]
    except ValueError as e: sys.exit(str(e))

def pair(a):
    from .app import token_for
    st, home = family(a), home_dir(a.home)
    if a.person and (st.by_name(a.person) or {}).get('role') == 'owner': a.person = None
    if a.person: token = person_token(st, a)
    elif a.reset:
        (home/'token').unlink(missing_ok=True)
        st.ensure_owner(token := token_for(home))
        print("the owner's token is reset; pair the owner's devices again with:")
    else: token = token_for(home)
    urls = pair_urls(token, a.host, a.port)
    for u in urls: print(u)
    if urls and (a.person or a.reset): show_qr(urls[0])

def people(a):
    for p in family(a).people(): print(f"{p['emoji']} {p['name']:<16} {p['role']:<7} {p['cloud']}")

def bot(a):
    from .store import Store
    st = Store(home_dir(a.home))
    if a.starter:
        from .seeds import seed
        print('added', ', '.join(b['name'] for b in seed(st)) or 'nothing')
    if a.add: print(st.add_bot(a.add, emoji=a.emoji, persona=a.persona, model=a.model, root=a.root, approve=a.approve))
    for b in st.bots(): print(f"{b['emoji']} {b['id']:<16} {b['model'] or 'default':<20} {b['approve']:<6} {b['root']}")

def main(argv=None):
    p = argparse.ArgumentParser('valmiki', description=__doc__)
    p.add_argument('--home', help='data folder, default $VALMIKI_HOME or ~/.valmiki')
    sp = p.add_subparsers(dest='cmd')
    s = sp.add_parser('serve', help='run the server')
    s.add_argument('--host', default=os.environ.get('VALMIKI_HOST', '127.0.0.1'), help='0.0.0.0 or a VPN address to reach it from a phone')
    s.add_argument('--port', type=int, default=int(os.environ.get('VALMIKI_PORT', 8799)))
    s.add_argument('--no-qr', action='store_true')
    s = sp.add_parser('pair', help='print the pairing links')
    s.add_argument('--host', default='0.0.0.0'); s.add_argument('--port', type=int, default=8799)
    s.add_argument('--reset', action='store_true', help="make a new link for the owner, or for --person; their old devices stop working")
    s.add_argument('--person', metavar='NAME', help='add a family member and print their own pairing link')
    s.add_argument('--role', default='member', choices=['member', 'kid'], help='a kid uses local models only by default')
    s.add_argument('--cloud', default=None, choices=['allow', 'mask', 'local'], help='hosted models as is, with personal data masked, or local models only')
    sp.add_parser('people', help='list the people who can pair')
    s = sp.add_parser('bot', help='list bots, or add one')
    s.add_argument('--add', metavar='NAME'); s.add_argument('--emoji', default='🤖'); s.add_argument('--persona', default='')
    s.add_argument('--starter', action='store_true', help='add the Valmiki assistant if it is missing')
    s.add_argument('--model', default=''); s.add_argument('--root', default=''); s.add_argument('--approve', default='ask', choices=['ask', 'edits', 'judge', 'auto'])
    argv = sys.argv[1:] if argv is None else argv
    a = p.parse_args(argv)
    if not a.cmd: a = p.parse_args([*argv, 'serve'])
    {'pair': pair, 'people': people, 'bot': bot, 'serve': serve}[a.cmd](a)

if __name__ == '__main__': main()
