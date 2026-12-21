"MCP servers a bot can use: each a command (stdio) or a URL (streamable HTTP), connected per call."
import asyncio, json
from concurrent.futures import ThreadPoolExecutor

__all__ = ['servers', 'list_tools', 'call_tool']

def servers(bot):
    "The bot's servers as `{name: {'command', 'args', 'env'} or {'url', 'headers'}}`; {} when none or not JSON."
    try: d = json.loads(bot.get('mcp') or '{}')
    except ValueError: return {}
    return {k: v for k, v in d.items() if isinstance(v, dict) and ('command' in v or 'url' in v)} if isinstance(d, dict) else {}

async def _with(cfg, fn):
    "Run `fn(session)` on a fresh session with `cfg`."
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.client.streamable_http import streamablehttp_client
    cm = (streamablehttp_client(cfg['url'], headers=cfg.get('headers')) if 'url' in cfg else
          stdio_client(StdioServerParameters(command=cfg['command'], args=cfg.get('args', []), env=cfg.get('env'))))
    async with cm as io, ClientSession(io[0], io[1]) as s:
        await s.initialize()
        return await fn(s)

def _run(coro, timeout=120):
    "Run `coro` on its own loop in a worker thread, so a caller's loop does not matter."
    ex = ThreadPoolExecutor(1)
    try: return ex.submit(asyncio.run, coro).result(timeout)
    finally: ex.shutdown(wait=False)   # a hung server must not hold the turn past `timeout`

def list_tools(cfgs):
    "Each server's tools as `server.tool: description` and its argument schema, one block per tool."
    out = []
    for name, cfg in cfgs.items():
        try: ts = _run(_with(cfg, lambda s: s.list_tools())).tools
        except Exception as e: out.append(f'{name}: unreachable ({type(e).__name__}: {e})'); continue
        out += [f"{name}.{t.name}: {t.description or ''}\n  args: {json.dumps(t.inputSchema.get('properties', {}))}" for t in ts]
    return '\n'.join(out) or 'no MCP servers'

def call_tool(cfg, tool, args):
    "The text a server's `tool` returns for `args`."
    r = _run(_with(cfg, lambda s: s.call_tool(tool, args)))
    text = '\n'.join(getattr(c, 'text', '') or f'[{c.type}]' for c in r.content)
    return ('error: ' if r.isError else '') + text
