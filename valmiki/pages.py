"Render a bot's page as static HTML or plain text."
from html import escape
from html.parser import HTMLParser

# No source attributes or raw HTML reach the snapshot.
BLOCKS = frozenset('article section header footer main aside div p h1 h2 h3 h4 h5 h6 br hr pre blockquote ul ol li dl dt dd table caption thead tbody tfoot tr th td details summary'.split())
OMIT = ('title', 'script', 'style', 'template', 'noscript', 'iframe', 'object', 'svg', 'math')

TAGS = BLOCKS.union('span code b strong i em small sup sub s u mark'.split())

class Snapshot(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.omit, self.html, self.text = [], [], []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        if tag in OMIT: self.omit.append(tag)
        elif not self.omit and tag in TAGS:
            self.html.append(f'<{tag}>')
            if tag in BLOCKS: self.text.append(' ')

    def handle_endtag(self, tag):
        if self.omit:
            if tag == self.omit[-1]: self.omit.pop()
        elif tag in TAGS and tag not in ('br', 'hr'):
            self.html.append(f'</{tag}>')
            if tag in BLOCKS: self.text.append(' ')

    def handle_data(self, data):
        if not self.omit:
            self.html.append(escape(data, quote=False))
            self.text.append(data)
