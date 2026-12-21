"Opt-in MCP providers and imported OpenAPI operations with private per-bot credentials."
import json, re
from importlib.util import find_spec
from urllib.parse import quote, urlencode
from . import mcpx, vault

CATALOG = {
    'github': dict(name='GitHub', url='https://api.githubcopilot.com/mcp/', credential='GitHub personal access token'),
    'linear': dict(name='Linear', url='https://mcp.linear.app/mcp', credential='Linear API key'),
}
MAX_IMPORT = 256 * 1024
NAME = re.compile(r'[A-Za-z][A-Za-z0-9_.-]{0,63}')
ORIGIN = re.compile(r'https://(?:[a-z0-9][a-z0-9-]{0,62}\.)+[a-z]{2,63}')
SEGMENT = re.compile(r'[A-Za-z0-9_~.-]+')
PARAM = re.compile(r'\{([A-Za-z][A-Za-z0-9_.-]{0,63})\}')


def _path(path, template=False):
    if not path.startswith('/') or len(path) > 512 or '//' in path: raise ValueError('invalid API path')
    if path == '/': return
    for part in path.strip('/').split('/'):
        if template and PARAM.fullmatch(part): continue
        if part in ('.', '..') or not SEGMENT.fullmatch(part): raise ValueError('invalid API path segment')


def _import(doc, origin):
    if not ORIGIN.fullmatch(origin) or len(origin) > 261: raise ValueError('enter an HTTPS origin without a path or port')
    if not doc['openapi'].startswith('3.') or len(doc['servers']) != 1: raise ValueError('use OpenAPI 3 with one server')
    url = doc['servers'][0]['url']
    if url != origin and not url.startswith(origin + '/'): raise ValueError('server does not match the approved origin')
    _path(url[len(origin):] or '/')
    actions = {}
    for path, item in doc['paths'].items():
        _path(path, template=True)
        if 'servers' in item or '$ref' in item: raise ValueError('path overrides and references are not supported')
        for method, op in item.items():
            if method in ('parameters', 'summary', 'description'): continue
            if method not in ('get', 'post', 'put', 'patch', 'delete') or 'servers' in op or '$ref' in op:
                raise ValueError('unsupported method or operation override')
            name = op.get('operationId', '')
            if not NAME.fullmatch(name) or name in actions: raise ValueError('use unique operationId identifiers')
            if len(actions) >= 32: raise ValueError('import at most 32 operations')
            params, required = {}, []
            for p in item.get('parameters', []) + op.get('parameters', []):
                key, loc = p['name'], p['in']
                if not NAME.fullmatch(key) or key == 'body' or key in params or loc not in ('path', 'query') or len(params) >= 20:
                    raise ValueError('use up to 20 distinct path or query parameters')
                params[key] = loc
                if loc == 'path' or p.get('required'): required.append(key)
            if {k for k in params if params[k] == 'path'} != set(PARAM.findall(path)):
                raise ValueError('declare each path parameter')
            if 'requestBody' in op:
                req = op['requestBody']
                if method not in ('post', 'put', 'patch') or 'application/json' not in req['content']:
                    raise ValueError('use JSON request bodies on POST, PUT or PATCH')
                params['body'] = 'json'
                if req.get('required'): required.append('body')
            actions[name] = dict(method=method.upper(), path=path, params=params, required=required)
    if not actions: raise ValueError('no operations to import')
    return url.rstrip('/'), actions


def connect(store, f, bot, data):
    "Store only the fixed destination, action descriptions and encrypted Bearer credential."
    if not isinstance(data, dict): raise ValueError('expected an object')
    value = data.get('value')
    if not isinstance(value, str) or not 8 <= len(value) <= 4096 or not re.fullmatch(r'[A-Za-z0-9._~+/-]+=*', value):
        raise ValueError('enter a Bearer credential of 8 to 4096 characters')
    if 'provider' in data:
        name = data['provider']
        if not isinstance(name, str) or name not in CATALOG: raise ValueError('unknown provider')
        if find_spec('mcp') is None: raise ValueError('install valmiki[mcp] to connect this provider')
        url, actions = CATALOG[name]['url'], {}
    else:
        name = data.get('name')
        if not isinstance(name, str) or not NAME.fullmatch(name) or name in CATALOG: raise ValueError('use a distinct API identifier')
        try: url, actions = _import(data['spec'], data['origin'])
        except (KeyError, TypeError, AttributeError, IndexError): raise ValueError('invalid OpenAPI 3 JSON document') from None
    if value in json.dumps([name, url, actions]): raise ValueError('remove credentials from the definition')
    if not store.one('insert or ignore into integrations select id, ?, ?, ?, ? from bots where id=? returning name',
                     name, url, json.dumps(actions), f.encrypt(value.encode()), bot):
        raise ValueError('bot not found or integration already connected')


def connected(store, bot):
    return [dict(name=r['name'], url=r['url'], actions=json.loads(r['actions']))
            for r in store.q('select name,url,actions from integrations where bot=? order by name', bot)]


def _request(base, op, args):
    params = op['params']
    if args.keys() - params.keys() or not args.keys() >= set(op['required']): raise ValueError
    path, query, body = op['path'], {}, ''
    for k, v in args.items():
        if params[k] == 'json':
            body = json.dumps(v, allow_nan=False)
            if len(body) > 16384: raise ValueError
            continue
        if not isinstance(v, (str, int, float)): raise ValueError
        text = v if isinstance(v, str) else json.dumps(v, allow_nan=False)
        if params[k] == 'query': query[k] = text
        else:
            if text in ('', '.', '..') or not re.fullmatch(r'[A-Za-z0-9_~. -]{1,256}', text): raise ValueError
            path = path.replace('{' + k + '}', quote(text, safe=''))
    url = base + path + ('?' + urlencode(query) if query else '')
    if len(url) > 4096 or vault.origin_of(url) != vault.origin_of(base): raise ValueError
    return url, body


def tools(store, f, bot, gate):
    def integration_tools(server: str = '') -> str:
        "List connected apps and imported operations. Pass one app name to discover its hosted MCP tools."
        if not server: return json.dumps(connected(store, bot))
        if server in CATALOG: return dispatch(server, None, '{}')
        return json.dumps([r for r in connected(store, bot) if r['name'] == server])

    def integration_call(
        server: str, # a connected app or imported API from integration_tools
        tool: str, # an MCP tool name or imported operationId
        args: str = '{}', # JSON object of arguments. For APIs use flat parameter names and body for JSON.
    ) -> str:
        "Run one connected tool or imported operation under the bot's approval policy."
        return dispatch(server, tool, args)

    def dispatch(server, tool, args):
        row = store.one('select * from integrations where bot=? and name=?', bot, server)
        if not row: return 'not connected'
        url, ops = row['url'], json.loads(row['actions'])
        try:
            if len(args) > 16384: raise ValueError
            inputs = json.loads(args)
            if not isinstance(inputs, dict) or len(json.dumps(inputs, allow_nan=False)) > 16384: raise ValueError
            if ops: url, body = _request(url, ops[tool], inputs)
        except (ValueError, KeyError, TypeError, RecursionError): return 'invalid operation or arguments; check integration_tools'
        preview = dict(server=server, tool=tool or 'list tools', method=ops[tool]['method'] if ops else 'MCP', url=url, args=inputs)
        if not gate('integration_call', preview): return 'refused'
        if not store.one('select 1 from integrations where bot=? and name=? and value=?', bot, server, row['value']):
            return 'connection changed; request approval again'
        try:
            value = f.decrypt(row['value']).decode()
            if ops: return vault.send(value, url, ops[tool]['method'], body)
            cfg = dict(url=url, headers={'Authorization': 'Bearer ' + value})
            out = mcpx.list_tools({server: cfg}) if tool is None else mcpx.call_tool(cfg, tool, inputs)
            return out.replace(value, '[SECRET]')[:20000]
        except Exception: return 'integration request failed; check the connection and credential'

    return [integration_tools, integration_call]
