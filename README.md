# valmiki

A self-hosted chat of bots for your phone. An open alternative to Grok-style bot apps.

Each bot is a [ramabana](https://github.com/vedicreader/ramabana) agent on your own machine.
It has a name, a persona, a model and a folder to work in.
You chat with it like a contact in a messenger.
It reads, writes, runs commands and searches the web, and asks you before each action.
Run the server at home or on a VM. Reach it from your phone over a VPN.

## What you get

- A roster of bots. Each bot has its own persona, model, folder and approval mode.
- Many chats per bot. Each chat is one ramabana session, resumed after a restart.
- Live replies. Text, tool calls and sub-agent calls stream over one SSE connection.
- Approval cards in the chat: **Allow**, **Allow all this chat**, **Deny**.
- Messages sent during a turn steer the running turn.
- Stop a turn from the phone.
- Pictures from the camera or gallery go to the model.
- Dictation with the browser's speech recognition, where the browser has it.
- Model switch per chat, from the models ramabana can reach on the server.
- Schedules: `15m`, `2h`, `1d` or `daily@07:30`. You add them, or a bot adds them with its `schedule_task` tool.
- Phone notifications through [ntfy](https://ntfy.sh) when no page is open.
- An installable PWA, plus an Android and iOS shell in `mobile/`.

## Run the server

```sh
git clone https://github.com/vedicreader/valmiki && cd valmiki
uv sync
uv run valmiki serve --host 0.0.0.0
```

It prints a pairing link with a token, and a QR code when `segno` is installed (`valmiki[qr]`).
Open the link on your phone. The page stores a cookie and the device is paired.

Ramabana needs one model provider on the server: a Claude Code login, a Codex login, a Copilot sign-in, an API key, or a local model.
`uv run ramabana --doctor` shows what the server can reach.

| command | does |
|---|---|
| `valmiki serve [--host H] [--port 8799]` | run the server |
| `valmiki pair [--reset]` | print the pairing links, or make a new token |
| `valmiki bot` | list bots |
| `valmiki bot --add NAME --model sonnet --root ~/code/app --approve edits` | add a bot |

| env | meaning |
|---|---|
| `VALMIKI_HOME` | data folder, default `~/.valmiki` |
| `VALMIKI_HOST`, `VALMIKI_PORT` | defaults for `serve` |
| `VALMIKI_NTFY` | an ntfy topic URL, such as `https://ntfy.sh/my-secret-topic` |
| `VALMIKI_URL` | the URL the phone uses, so a notification opens the chat |
| `RAMABANA_MODEL` and the rest | ramabana's own model settings apply to every bot |

## Reach it from your phone

Keep the server off the public internet. Use a VPN.

**Tailscale (simplest).** Install Tailscale on the server and the phone.

```sh
uv run valmiki serve                  # stays on 127.0.0.1
tailscale serve --bg 8799             # https://<machine>.<tailnet>.ts.net
```

HTTPS lets the phone install the PWA with offline caching.
Open `https://<machine>.<tailnet>.ts.net/#t=<token>` once to pair.

**WireGuard or any VPN.** Bind to the VPN address: `valmiki serve --host 10.0.0.1`.
Plain HTTP works for chat. The PWA install and service worker need HTTPS, so put Caddy or `tailscale serve` in front for those.

### Install on the phone

- **Android, Chrome:** menu → *Install app*.
- **iOS, Safari:** Share → *Add to Home Screen*.

### Native shell (Android and iOS)

`mobile/` is a [Capacitor](https://capacitorjs.com) app. It asks once for the pairing link, remembers the server, and opens it full screen.
It allows plain HTTP to VPN addresses, and asks for camera and microphone access.

```sh
cd mobile
npm install
npm run add:android    # or add:ios on a Mac
npx cap open android   # build and run from Android Studio or Xcode
```

## Bots and safety

- A bot writes only inside its folder. Reads stay there too.
- `ask` puts every action to you. `edits` runs file edits and asks for the rest. `auto` runs everything.
- Python in the server process is off for bots. Shell commands go through the approval gate.
- Secrets are masked in tool output before the model or the page sees them.
- The pairing token is in `~/.valmiki/token` (mode 600). `valmiki pair --reset` revokes every paired device.

## How it works

```
phone (PWA / Capacitor) ──HTTP + one SSE stream──▶ valmiki (Starlette)
                                                     ├─ Store: sqlite — bots, threads, messages, schedules
                                                     ├─ Hub: one ramabana Agent per live chat
                                                     │    └─ agent.events() → AG-UI events → Bus → every page
                                                     └─ Scheduler: due schedules → new turns
```

- `valmiki/store.py`: SQLite tables and schedule specs.
- `valmiki/hub.py`: agents per chat, turns in worker threads, the event bus, chat rows from events, the bots' schedule tools.
- `valmiki/app.py`: the API, pairing, SSE and the page.
- `valmiki/web/`: the PWA. Plain JS, no build step.
- `mobile/`: the Capacitor shell.

Ramabana does the agent work. Its `Agent.events()` yields AG-UI events, and from ramabana 0.2.122 the approval asks arrive in the same stream as `CUSTOM` `ask` events.
Each bot's ramabana config lives in `~/.valmiki/bots/<bot>/cfg`: history, saved approval rules, skills.

## API

All routes but the page and `/api/pair` need the token: the cookie, `Authorization: Bearer`, or `?t=`.

| route | does |
|---|---|
| `POST /api/pair {token}` | set the device cookie |
| `GET/POST /api/bots`, `PATCH/DELETE /api/bots/{bot}` | bots |
| `GET/POST /api/bots/{bot}/threads` | chats of a bot |
| `GET/PATCH/DELETE /api/threads/{id}` | messages, waiting asks; rename or switch model |
| `POST /api/threads/{id}/send {text, images}` | start a turn, or steer the running one |
| `POST /api/threads/{id}/cancel` | stop the turn |
| `POST /api/threads/{id}/asks/{ask} {ok, note, session}` | answer an approval |
| `GET/POST /api/schedules`, `DELETE /api/schedules/{id}` | schedules |
| `GET /api/models` | models ramabana can reach |
| `GET /api/events` | SSE: AG-UI events tagged with `thread`, plus `USER_MESSAGE`, `BUSY`, `THREAD`, `BOTS` |

## Tests

```sh
uv run pytest
```

The tests run on ramabana's scripted backend: a turn, an approval, a bot scheduling its own work, and a schedule firing.

## Not yet

- Rooms with several bots, and routing a message to the right bot.
- Web Push without ntfy.
- Voice replies.
- Signed store builds of the mobile shell.

## License

Apache-2.0
