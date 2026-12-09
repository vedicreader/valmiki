# Valmiki for Mac

Valmiki.app is a SwiftUI window and a menu bar mark on the valmiki server. The app starts the server and stops it when you quit. It is for macOS 26 on Apple Silicon.

The app runs until you quit it. When you close the window, the app, its menu bar mark and the server keep running. Schedules still fire, and a paired phone still reaches the server. To open the window again, click the Dock icon or choose Open Valmiki in the menu of the mark. To stop the app and the server, choose Valmiki > Quit (Command-Q) or Quit Valmiki in the menu of the mark.

## First launch

The app needs uv. The Homebrew cask installs it. For a copy of the app from the zip, run `brew install uv`.

On the first launch, uv downloads Python and the packages in `Resources/Pin/uv.lock` one time, into `~/Library/Application Support/valmiki`. The window shows each line that uv writes. Later launches skip this step until the lock changes.

The server keeps its data in `~/.valmiki`: the bots, the chats and the pairing token. `valmiki serve` in Terminal uses the same folder. The window pairs itself with the token in that folder.

## Settings

| setting | default | meaning |
|---|---|---|
| Address | `127.0.0.1` | The address that the server listens on. `127.0.0.1` keeps it on this Mac. |
| Port | `8799` | A fixed port. A paired phone keeps this address. |
| Data folder | `~/.valmiki` | The bots, the chats and the pairing token. |

Apply saves the settings and starts the server again.

If the port is busy, the window says which kind of program holds it. Another valmiki server, such as `valmiki serve` in Terminal, answers `/api/health`. Stop it, or choose another port.

## Pair a phone

A phone cannot reach `127.0.0.1`. Install Tailscale on the Mac and the phone, and set Address to the Mac's Tailscale address. Then choose Copy Phone Link in the menu of the mark, and open the link on the phone. Do not use `0.0.0.0` on a shared network: anyone on it can reach a bot that runs commands.

Open at Login in the menu of the mark starts the app when you log in, so a schedule set for 9:00 runs after a restart. It works only for a copy of the app in an Applications folder.

## Build

```sh
make test     # the Swift tests; they do not open a window
make app      # the bundle in build/Valmiki.app, signed with SIGN_ID (default "Apple Development")
make verify   # checks the bundle and its signature, without opening it
make run      # opens the app
make install  # copies the app to ~/Applications
make lock     # locks Resources/Pin again after a change to the valmiki pin
```

`make release`, `make publish` and `make cask` sign with Developer ID, notarize, publish the GitHub release `mac-v<version>` and update the cask in `../../homebrew-tap`. Notarization reads `~/.config/valmiki/notary.json`, or Sanketa's `~/.config/sanketa/notary.json`.

The pin names valmiki by its git commit, because valmiki is not on PyPI. A release from PyPI needs a new pin in `Resources/Pin/pyproject.toml` and `make lock`.
