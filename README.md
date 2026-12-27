# opencode-interrupt

Queue / Steer / Interrupt delivery picker for the OpenCode composer, with a true Interrupt that stops the running turn and keeps its half-finished output out of context.

OpenCode Desktop lets you queue or steer a busy session, but there is no way to send a message that immediately stops the running turn without the interrupted reply leaking into the next turn's context. This plugin adds an **Interrupt** mode to the composer toolbar, alongside the native Queue and Steer behaviors.

## Features

- A compact dropdown in the composer toolbar (`composer.toolbar`, next to the model picker) with three choices: **Queue**, **Steer**, **Interrupt**. The current mode carries a check mark.
- `Enter` follows the selected mode; `Ctrl+Enter` does the opposite once without changing the dropdown.
  - **Queue** — Enter queues; Ctrl+Enter steers once.
  - **Steer** — Enter steers; Ctrl+Enter queues once.
  - **Interrupt** — Enter stops the current turn immediately and keeps that turn's AI output (half-written text, reasoning and its tool steps) out of the model's context while keeping your messages. Ctrl+Enter does a one-off Steer without interrupting or discarding.
- If you stop a turn first with Esc / Stop and then press Enter in Interrupt mode, that aborted turn's AI output is also kept out of the model's context.
- The dropdown follows the native Build trigger styling (13 px regular text, 28 px height, native chevron).

## Install

Requires OpenCode Desktop 2.6.x (plugin contract 1.22+; tested on 2.6.7).

From GitHub (recommended):

```sh
opencode plugin add github:samueliuu/opencode-interrupt
```

Or add it to `opencode.json` / `opencode.jsonc`:

```json
{
  "plugins": ["github:samueliuu/opencode-interrupt"]
}
```

From a local folder (plain string form uses the default options):

```json
{
  "plugins": ["C:/path/to/opencode-interrupt"]
}
```

On first load in Desktop, approve the plugin and its `server-rpc` capability prompt. Local plugins hot-reload on file changes, so avoid editing plugin files while a live window depends on them.

## Configuration

`options.followup` tells the plugin which delivery Desktop uses on plain Enter while a session is busy. It must match **Settings › General › Follow-up behavior** (default `"steer"`, which matches OpenCode's default).

If you changed that setting to `queue`, configure the plugin option to match:

```json
{
  "plugins": [
    {
      "package": "github:samueliuu/opencode-interrupt",
      "options": { "followup": "queue" }
    }
  ]
}
```

Desktop does not expose `followUpBehavior` through its GUI or server APIs, so if you change the setting later, update `options.followup` too.

## Behavior notes and boundaries

- **Opt-in per session:** Only sessions where you explicitly pick a mode in the dropdown are affected. Untouched sessions and subagents keep stock behavior.
- **The dropdown is the source of truth for that session:** A session with an explicit mode uses the dropdown's rule at delivery time. Mode selections and discard lists are stored per session in server KV, so they survive server restarts, work across project directories, and follow `session.move`. Nothing is written into Desktop settings.
- **Disk and transcript are preserved:** Interrupt does not roll back files on disk and does not delete chat history; interrupted replies stay visible in the UI marked as interrupted. Only what is sent to the model is filtered.
- **Ctrl+Enter inference:** The server `prompt` hook only sees `delivery` (`steer` or `queue`), not which key was pressed. Desktop sends the Settings follow-up behavior on plain Enter and its opposite on Ctrl+Enter while busy. The plugin reads `options.followup` to tell them apart. `Alt+Enter` (`queue-first`) sends the same `delivery` as a plain queue and is not specially distinguished.
- **Draft tabs:** The dropdown is hidden on unsaved draft pages (no `sessionId` yet) and appears on session pages.
- **Queue / Steer modes** only rearrange Enter vs Ctrl+Enter delivery; they do not alter the running turn.

## Development

```
server.js        prompt delivery rules, interrupt, context filter with tool-result pairing cleanup, getMode/setMode RPC handlers
rpc.js           JSON Schema RPC definition
gui/plugin.toml  Desktop manifest (id, version, contract, capabilities)
gui/init.js      toolbar dropdown (native trigger row + Menu.OpenAsync)
tests/e2e.py     isolated wire-level E2E suite
```

Run the tests:

```powershell
python tests/e2e.py
```

The suite starts private `opencode serve` processes on random ports with a temporary `OPENCODE_DB`, a local mock model server, and checks behavior on the wire (the exact messages sent to the model, delivery decisions, context filtering, restarts, `session.move`, cross-directory state). It also verifies the user's shared database gains no test rows.

## License

MIT
