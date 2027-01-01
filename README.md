# valmiki

A self-hosted chat of bots for your phone. An open alternative to Grok-style bot apps.

Each bot is a [ramabana](https://github.com/vedicreader/ramabana) agent on your own machine.
It has a name, a persona, a model and a folder to work in.
You chat with it like a contact in a messenger.
It reads, writes, runs commands and searches the web, and asks you before each action.
Run the server at home or on a VM. Reach it from your phone over a VPN.

## What you get

- One assistant, Valmiki, on first run. The page opens straight into its latest chat.
  - Valmiki decides what a task needs. You never pick a bot or a role.
  - It writes and runs code in its folder, researches the web with links, saves long writing as markdown, and schedules work with `schedule_task`.
  - For a task with separate parts, it starts ramabana sub-agents and writes each one a role and a brief.
  - Its approval mode is `edits`: file edits in its folder run, and shell commands ask first.
- Rooms, when you add bots of your own: several bots in one chat. `@Name` picks who answers, and `@all` asks everyone. With no mention, the lead's cheap classifier picks a bot. When a bot writes `@Name`, it hands work to that bot, at most 3 times per message. Each bot reads what the others said since it last spoke.
- A roster of bots. Each bot has its own persona, model, folder, voice and approval mode.
- Many chats per bot. Each chat is one ramabana session, resumed after a restart.
- Live replies. Text, tool calls and sub-agent calls stream over one SSE connection.
- Approval cards in the chat: **Allow**, **Allow all this chat**, **Deny**.
- Messages sent during a turn steer the running turn. One the turn never reads gets a turn of its own right after.
- Stop a turn from the phone.
- Long chats page in: *Show earlier messages* loads 200 more at a time.
- Export a chat as markdown from the chat menu.
- Pictures from the camera or gallery go to the model.
- Voice:
  - 🔊 reads any reply aloud. *Read replies aloud* in Settings does it for every reply.
  - Each bot gets its own browser voice, or its own OpenAI voice when the server has a key.
  - 📞 call mode is hands-free: it listens, sends, speaks the reply, and listens again.
  - 🎙 dictates into the composer. It uses the browser's speech recognition, or server transcription where the browser has none (iOS home-screen apps).
- Model switch per chat, from the models ramabana can reach on the server.
- Schedules: `15m`, `2h`, `1d`, `daily@07:30`, `mon@09:00`, `mon,wed,fri@18:00`, or `once@2026-12-10 18:00`, in the server's local time. A `once@` schedule runs one time and is then removed. You add them, or a bot adds them with its `schedule_task` tool. Pause and resume them from the schedules sheet; a bot can list and cancel only its own.
- Schedules also start from outside. Each one has a webhook (⚓ copies its URL), and `hook` makes one that only its webhook runs. Give a schedule a page to watch, and it runs only when that page changed. The schedules screen shows each one's runs.
- Pages: a bot saves a live page, such as a dashboard or a report, with `save_page`, and a schedule can keep it fresh. It opens from the chat at `/p/<bot>/<page>`, sandboxed so its scripts can never act as your device.
- Memory: Bot settings → Memory shows what a bot remembers, one fact per line, to edit, delete or download.
- Tasks: a board you and the bots share (the Tasks button on the home screen). Give a task an owner and that bot starts on it in a chat of its own, then moves it to review, done or blocked.
- Secrets: a bot asks for an API key on a card with `request_secret`. You type it there; the server keeps it encrypted, and `call_api` sends it only to the origin it was saved for. The model never sees it.
- MCP servers per bot, in Bot settings, as JSON: `{"name": {"command": "npx", "args": [...]}}` or `{"name": {"url": "https://..."}}` (`valmiki[mcp]`).
- A fourth approval mode, *a small model allows what fits your ask*: a cheap model checks each gated action against your last message. What fits runs; the rest asks you.
- Telegram (`VALMIKI_TELEGRAM`): chat with valmiki from Telegram. Settings → Link Telegram gives a code to send there. Replies and approval asks come back; answer an ask with yes or no.
- Notifications when a bot asks for approval or finishes while no page is open: Web Push (`valmiki[push]`, needs HTTPS), or [ntfy](https://ntfy.sh).
- An installable PWA, plus an Android and iOS shell in `mobile/`.

## Run the server

```sh
uv tool install 'valmiki[all]'   # or pick: search, qr, push, mcp
valmiki serve                    # listens on 127.0.0.1; see "Reach it from your phone"
```

On a Mac, Valmiki.app runs the server and keeps it running: `brew install --cask vedicreader/tap/valmiki`. See `mac/README.md`.

From a checkout:

```sh
git clone https://github.com/vedicreader/valmiki && cd valmiki
uv sync --all-extras          # or pick: search, qr, push
uv run valmiki serve --host 0.0.0.0
```

It prints a pairing link with a token, and a QR code when `segno` is installed (`valmiki[qr]`).
Open the link on your phone. The page stores a cookie and the device is paired.

Ramabana needs one model provider on the server: a Claude Code login, a Codex login, a Copilot sign-in, an API key, or a local model.
A bot with no model runs Claude Opus 5.6 (`claude/claude-opus-5-6`) through Claude Code, unless `RAMABANA_MODEL` or ramabana's config names another.
`uv run --with 'ramabana[cli]' ramabana --doctor` shows what the server can reach. `GET /api/models` lists the same models.

| command | does |
|---|---|
| `valmiki serve [--host H] [--port 8799]` | run the server |
| `valmiki pair [--reset]` | print the owner's pairing links, or make a new owner token |
| `valmiki pair --person NAME [--role member\|kid] [--cloud allow\|mask\|local]` | add a person and print their own pairing link |
| `valmiki pair --reset --person NAME` | make a new link for one person; their old devices stop working |
| `valmiki people` | list the people who can pair |
| `valmiki bot` | list bots |
| `valmiki bot --starter` | add the Valmiki assistant when no bot has that name |
| `valmiki bot --add NAME --model sonnet --root ~/code/app --approve edits` | add a bot |

| env | meaning |
|---|---|
| `VALMIKI_HOME` | data folder, default `~/.valmiki` |
| `VALMIKI_HOST`, `VALMIKI_PORT` | defaults for `serve` |
| `VALMIKI_TELEGRAM` | a BotFather token, to chat from Telegram |
| `VALMIKI_NTFY` | an ntfy topic URL, such as `https://ntfy.sh/my-secret-topic` |
| `VALMIKI_URL` | the URL the phone uses, so a notification opens the chat |
| `VALMIKI_TTS` | `openai`, `elevenlabs` or `browser`. The default is the first provider that has a key, else `browser` |
| `OPENAI_API_KEY` | server voices (`gpt-4o-mini-tts`) and transcription (`gpt-4o-mini-transcribe`) |
| `ELEVENLABS_API_KEY`, `ELEVENLABS_VOICE` | ElevenLabs voices |
| `VALMIKI_TTS_MODEL`, `VALMIKI_STT_MODEL` | override those models |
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

## Family

One server can serve a whole family. Each person has a pairing link of their own.

- The first pairing token belongs to the owner. An install from before people keeps working: its chats and tasks become the owner's.
- The owner adds a person in Settings, People, or with `valmiki pair --person NAME`. This shows a link and a QR code. Open it on that person's device.
- Each person sees only their own chats, rooms, tasks and routines. The owner does not see the chats of other people.
- The owner manages the bots, secrets, connected apps, tool servers, computers and the Telegram link. Members and kids use the bots.
- Only the owner's chats get keys, connected apps and tool servers. This keeps the owner's accounts out of other people's chats.
- A member or the owner can share a page. A kid cannot.
- Each person has a cloud policy. `allow` uses hosted models as is. `mask` removes personal data from what a hosted model gets. `local` runs every turn on a local model, and refuses a hosted one. A kid starts on `local`.
- A new link for one person signs out only that person. Remove a person to delete their chats and tasks.
- A bot's memory is shared by all people who use that bot. Do not tell a shared bot things that other people must not know. Memory per person can come later.
- Web Push goes to the devices of the person who owns the chat. An ntfy topic gets only the owner's chats.

## Bots and safety

- A bot writes only inside its folder. Reads stay there too.
- `ask` puts every action to you. `edits` runs file edits and asks for the rest. `judge` lets a small model allow what fits your ask and asks for the rest. `auto` runs everything.
- A webhook URL holds its schedule's own key; anyone with it can start that schedule, so keep it private. Delete the schedule to revoke it.
- Python in the server process is off for bots. Shell commands go through the approval gate.
- Secrets are masked in tool output before the model or the page sees them.
- The owner's pairing token is in `~/.valmiki/token` (mode 600). The server keeps only a SHA-256 digest of each token. `valmiki pair --reset` revokes the owner's devices.

## How it works

```
phone (PWA / Capacitor) ──HTTP + one SSE stream──▶ valmiki (Starlette)
                                                     ├─ Store: sqlite — bots, threads, messages, schedules
                                                     ├─ Hub: one ramabana Agent per live chat
                                                     │    └─ agent.events() → AG-UI events → Bus → every page
                                                     └─ Scheduler: due schedules → new turns
```

- `valmiki/store.py`: SQLite tables (bots, chats and rooms, messages, schedules, push subscriptions) and schedule specs.
- `valmiki/hub.py`: one agent per bot per chat, turns in worker threads, room routing and handoffs, the event bus, chat rows from events, and the bots' schedule tools.
- `valmiki/seeds.py`: the assistant a first run adds.
- `valmiki/voice.py`: server text-to-speech and transcription.
- `valmiki/push.py`: VAPID keys and Web Push.
- `valmiki/app.py`: the API, pairing, SSE and the page.
- `valmiki/web/`: the PWA. Plain JS, no build step.
- `mobile/`: the Capacitor shell.

Ramabana does the agent work. Its `Agent.events()` yields AG-UI events, and from ramabana 0.2.122 the approval asks arrive in the same stream as `CUSTOM` `ask` events.
Each bot's ramabana config lives in `~/.valmiki/bots/<bot>/cfg`: history, saved approval rules, skills.

## API

All routes but the page and `/api/pair` need a person's token: the cookie, `Authorization: Bearer`, or `?t=`.

| route | does |
|---|---|
| `POST /api/pair {token}` | set the device cookie |
| `GET /api/me` | who is signed in: name, emoji, role and cloud policy |
| `GET/POST /api/people {name, role}`, `PATCH/DELETE /api/people/{id}`, `POST /api/people/{id}/token` | the owner manages people; a new person or token comes with its pairing link |
| `GET/POST /api/bots`, `PATCH/DELETE /api/bots/{bot}` | bots |
| `GET/POST /api/bots/{bot}/threads` | chats of a bot |
| `GET/POST /api/rooms {title, members}` | rooms; `PATCH /api/threads/{id} {members}` edits one |
| `GET/PATCH/DELETE /api/threads/{id}` | messages (`?before=id` pages back, `more` says older ones exist), waiting asks; rename or switch model |
| `GET /api/threads/{id}/export` | the chat as markdown |
| `POST /api/threads/{id}/send {text, images, to}` | start a turn, or steer the running one; `to` picks room bots |
| `POST /api/threads/{id}/cancel` | stop the turn |
| `POST /api/threads/{id}/asks/{ask} {ok, note, session}` | answer an approval |
| `GET/POST /api/schedules`, `PATCH/DELETE /api/schedules/{id} {on}` | schedules; `on` pauses or resumes one |
| `GET /api/models` | models ramabana can reach |
| `GET /api/voice`, `POST /api/tts {text, bot}`, `POST /api/stt` (audio body) | voice |
| `GET /api/push`, `POST/DELETE /api/push/sub` | Web Push key and subscriptions |
| `GET /api/events` | SSE: AG-UI events tagged with `thread` (and `bot` in rooms), plus `USER_MESSAGE`, `SPEAKER`, `BUSY`, `THREAD`, `BOTS` |

## Tests

```sh
uv run pytest
```

The tests run on ramabana's scripted backend: pairing, a turn with an approval, a bot scheduling its own work, a schedule firing, a room handoff from bot to bot, @mention parsing, a message sent while a turn starts, paused schedules, paging and export, bad input getting a 4xx, and family profiles: private chats, owner-only routes, token resets and cloud policies. The Web Push test sends to a local endpoint, so it exercises pywebpush's real signing and encryption.

## Not yet

- Signed store builds of the mobile shell.
- A live test of the OpenAI and ElevenLabs voice calls. They need keys this was not built with.

## License

Apache-2.0
