"Tools valmiki gives a bot beside its schedules: pages, tasks, secrets, MCP servers, and the auto-approval judge."
import json, re
from urllib.parse import urlsplit
from ramabana.agent import mask_secrets
from . import computers, integrations, mcpx, vault

__all__ = ['slug', 'FORCED', 'judge', 'extra_tools', 'explain_ask']

FORCED = {'schedule_task', 'call_api', 'mcp_call', 'integration_call', *computers.TOOLS}   #: valmiki's own tools that always pass the approval gate
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,40}')

def slug(name): return re.sub(r'[^a-z0-9]+', '-', str(name).lower()).strip('-')[:60] or 'page'

def explain_ask(ask):
    "Describe the action without copying request bodies, commands or connected tool inputs."
    tool = ask['tool']
    def label(value): return ' '.join(mask_secrets(str(value)).split())[:160]
    if tool in computers.TOOLS:
        return 'Allow this action on the offline bot computer? Other bots on a shared computer can see changes. Review the action in Valmiki first.'
    if tool in FORCED:
        try: args = json.loads(ask['preview'])
        except (ValueError, TypeError, KeyError): args = {}
        if not isinstance(args, dict): args = {}
        if tool == 'schedule_task':
            when = label(args.get('every', '')).replace('@', ' at ')
            prompt = label(args.get('prompt', ''))
            watch = ' It will also check a web page for changes.' if args.get('watch') else ''
            if when and prompt: return f'Allow the bot to run “{prompt}” automatically ({when})?{watch} Check the timing before approving.'
            return 'Allow a task to run automatically? Review the instructions and timing in Valmiki first.'
        if tool == 'call_api':
            try: host = urlsplit(str(args.get('url', ''))).hostname
            except ValueError: host = None
            method = str(args.get('method', '')).upper()
            action = f'{method} request' if method in ('POST', 'PUT', 'PATCH', 'DELETE') else 'request'
            return f'Allow a {action} to {label(host) if host else "an external service"} using your saved credentials? This can change or delete data. Review the request in Valmiki first.'
        server, name = label(args.get('server', '')), label(args.get('tool', ''))
        if tool == 'integration_call' and args.get('url'):
            server = f"{server} ({label(args.get('method'))} {label(urlsplit(args['url']).hostname)})"
        target = f'“{name}” on {server}' if name and server else 'a connected tool'
        return f'Allow the bot to run {target}? This shares the inputs with that service and can change its data. Review the inputs in Valmiki first.'
    if tool in ('run_shell', 'run_shell_bg', 'run_python'):
        return 'Allow the bot to run a command on your computer? It can change files or send data. Review the command in Valmiki first.'
    if tool in ('edit_file', 'replace_text', 'edit_cell', 'add_cell', 'create_file'):
        return 'Allow the bot to change a file? This can overwrite existing work. Review the file and changes in Valmiki first.'
    if tool.startswith('git_'):
        return 'Allow the bot to change your project or its history? Review the Git action in Valmiki first.'
    if tool == 'ask user': return label(ask['summary']) + ' Review the details in Valmiki before answering.'
    return f'Allow the bot to use “{label(tool)}”? Review the details in Valmiki first. Deny if you did not request this action.'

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
    "The bot's page, task, secret and MCP tools in `thread`; `f` encrypts secrets. Tasks are the chat's person's; keys and connected apps are only for the owner's chats."
    b, gate = bot['id'], lambda name, args: bool(agent.approvals.request(name, args, force=True))
    person = store.person_of(thread)

    if bot.get('computer', 'off') != 'off': return hub.computers.tools(b, gate)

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
        "Put a task on the board of the person in this chat. Returns its id."
        if owner and not store.bot(owner): return f'no bot {owner!r}'
        t = store.add_task(title, body, owner, person=person)
        if owner: hub.assign(t['id'])
        hub.pub('', type='TASKS')
        return t['id']

    def update_task(id: str, # a task id from list_tasks
                    status: str, # todo, doing, review, blocked or done
                    note: str = '', # one line on what changed
                    ) -> str:
        "Move a task on the board and say why."
        if (store.task(id) or {}).get('person') != person: return f'no task {id}'
        try: store.set_task(id, status=status, note=note)
        except ValueError as e: return str(e)
        hub.pub('', type='TASKS')
        return f'{id} is {status}'

    def list_tasks() -> str:
        "Every task on this person's board: id, status, owner, title, last note."
        return '\n'.join(f"{t['id']} · {t['status']} · {t['bot'] or 'user'} · {t['title']}{' · ' + t['note'] if t['note'] else ''}" for t in store.tasks(person)) or 'none'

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

    if (store.person(person) or {}).get('role') != 'owner': return [save_page, add_task, update_task, list_tasks]
    tools = [save_page, add_task, update_task, list_tasks, request_secret, call_api, *integrations.tools(store, f, b, gate)]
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
