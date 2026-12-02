"Push a phone notification through ntfy when no page is open."
import os, urllib.request

__all__ = ['ntfy']

def ntfy(url=None):
    "A `notify(title, text, thread)` that posts to an ntfy topic URL, or None without `$VALMIKI_NTFY`."
    url = url or os.environ.get('VALMIKI_NTFY', '')
    if not url: return None
    base = os.environ.get('VALMIKI_URL', '')
    def notify(title, text, thread):
        hdrs = {'Title': title.encode('utf-8').decode('latin-1', 'ignore'), 'Tags': 'robot'}
        if base: hdrs['Click'] = f'{base.rstrip("/")}/#thread={thread}'
        urllib.request.urlopen(urllib.request.Request(url, data=text.encode(), headers=hdrs), timeout=10)
    return notify
