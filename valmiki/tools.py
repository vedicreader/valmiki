"Tools valmiki gives a bot beside its schedules: pages, tasks, secrets, MCP servers, and the auto-approval judge."
import json, re
from . import mcpx, vault

__all__ = ['slug', 'FORCED', 'judge', 'extra_tools']

FORCED = {'schedule_task', 'call_api', 'mcp_call'}   #: valmiki's own tools that always pass the approval gate
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,40}')

def slug(name): return re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')[:60] or 'page'

def judge(agent):
    "An approval policy: a cheap model allows a gated call that plainly serves the user's last message; every other call goes to the person."
    from ramabana.agent import path_write
    ap = agent.approvals
    def policy(name, args):
        if name not in ap.tools and name not in FORCED and not path_write(name, args): return None
        q = (f"The user asked:\n{getattr(agent, 'vk_ask', '')[:2000]}\n\nThe assistant wants to run `{name}` with {json.dumps(args, default=str)[:2000]}\n\n"
             'Does this action plainly serve that request, stay on task, and send no data and spend no money the user did not ask for?')
        try: return 'allow' if agent.classify(q, ['fits', 'check']) == 'fits' else None
        except Exception: return None
    return policy

def extra_tools(store, hub, agent, bot, thread, f):
    "The bot's page, task, secret and MCP tools in `thread`; `f` encrypts secrets."
    b, gate = bot['id'], lambda name, args: bool(agent.approvals.request(name, args, force=True))

    def save_page(name: str, # a short title; saving the same name again updates that page
                  html: str, # a whole HTML page; it runs sandboxed and cannot call the server
                  ) -> str:
        "Save a live page, such as a dashboard or a report, for the user to open. A schedule can call this again to keep it fresh. Returns its link."
        p = store.bot_dir(b)/'pages'/f'{slug(name)}.html'
        p.parent.mkdir(parents=True, exist_ok=True); p.write_text(html)
        hub.pub(thread, type='PAGE', bot=b, page=slug(name))
        return f'saved /p/{b}/{slug(name)}'

    def add_task(title: str, # what needs doing, in a few words
                 body: str = '', # the details someone needs to do it
                 owner: str = '', # a bot id to start on it now; empty leaves it to the user
                 ) -> str:
        "Put a task on the shared board. Returns its id."
        if owner and not store.bot(owner): return f'no bot {owner!r}'
        t = store.add_task(title, body, owner)
        if owner: hub.assign(t['id'])
        hub.pub('', type='TASKS')
        return t['id']

    def update_task(id: str, # a task id from list_tasks
                    status: str, # todo, doing, review, blocked or done
                    note: str = '', # one line on what changed
                    ) -> str:
        "Move a task on the board and say why."
        if not store.task(id): return f'no task {id}'
        try: store.set_task(id, status=status, note=note)
        except ValueError as e: return str(e)
        hub.pub('', type='TASKS')
        return f'{id} is {status}'

    def list_tasks() -> str:
        "Every task on the board: id, status, owner, title, last note."
        return '\n'.join(f"{t['id']} · {t['status']} · {t['bot'] or 'user'} · {t['title']}{' · ' + t['note'] if t['note'] else ''}" for t in store.tasks()) or 'none'

    def request_secret(name: str, # an identifier such as GITHUB_TOKEN
                       origin: str, # the https origin it may be sent to, such as https://api.github.com
                       purpose: str, # one line the user reads: what it is for
                       ) -> str:
        "Ask the user for a key or token on a protected card. You never see it; use call_api with its name once they save it."
        if not NAME.fullmatch(name): return 'name must be an identifier such as GITHUB_TOKEN'
        try: origin = vault.origin_of(origin)
        except ValueError as e: return str(e)
        hub.pub(thread, type='SECRET', id=store.add_msg(thread, 'secret', purpose, bot=b, name=name, origin=origin), bot=b, name=name, origin=origin, purpose=purpose)
        return f'asked the user for {name}; call call_api with it once they say it is saved'

    def call_api(secret: str, # a saved secret's name
                 url: str, # a URL on the secret's origin
                 method: str = 'GET',
                 body: str = '', # a JSON body for POST, PUT or PATCH
                 ) -> str:
        "Call an HTTP API with a saved secret as a Bearer token. Returns the status and the body, with the secret masked."
        if method.upper() != 'GET' and not gate('call_api', {'secret': secret, 'url': url, 'method': method, 'body': body[:2000]}): return 'refused'
        return vault.call(store, f, b, secret, url, method, body)

    tools = [save_page, add_task, update_task, list_tasks, request_secret, call_api]
    if not (cfgs := mcpx.servers(bot)): return tools

    def mcp_tools() -> str:
        "The tools on your MCP servers, as server.tool with a description and argument schema."
        return mcpx.list_tools(cfgs)

    def mcp_call(server: str, # a server name from mcp_tools
                 tool: str, # a tool name on that server
                 args: str = '{}', # the arguments as a JSON object
                 ) -> str:
        "Call one tool on one of your MCP servers."
        if server not in cfgs: return f"no server {server!r}; have {', '.join(cfgs)}"
        try: a = json.loads(args or '{}')
        except ValueError as e: return f'args must be a JSON object: {e}'
        if not gate('mcp_call', {'server': server, 'tool': tool, 'args': a}): return 'refused'
        try: return mcpx.call_tool(cfgs[server], tool, a)[:20000]
        except Exception as e: return f'{type(e).__name__}: {e}'
    return [*tools, mcp_tools, mcp_call]
