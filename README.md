# opencode-interrupt

English | [简体中文](README.zh-CN.md)

Queue / Steer / Interrupt delivery picker for the OpenCode composer, with a true Interrupt that stops the running turn and keeps its half-finished output out of the model context, and a separate mode per conversation.

## What it's good for

- **Course-correcting AI without anchoring it on its wrong reasoning.** When a turn goes off track, Queue makes you wait for it to finish, and Steer adds your message while the half-written reply and its reasoning stay in context, pulling the model back to its old assumption. Interrupt stops the turn at once and keeps that aborted AI output out of the model context, so your correction lands without the model patching or defending its abandoned draft.
- **Debugging and long sessions without context pollution.** Dead-end analysis, wrong hypotheses and abandoned tool steps burn context budget and drag down later answers. Interrupt keeps the interrupted turn's AI output (text, reasoning and tool steps) out of what the model sees, while keeping your messages, the visible chat history and files on disk — so you can clean up a bad detour in place instead of starting a new session.
- **Stopping token and tool waste immediately.** When you already know you don't want the answer being generated, Queue lets it run all the way to the end, burning tokens and calling tools along the way. Interrupt halts the current turn right now and sends your message as the next turn. If you only want to nudge it once without stopping or discarding anything, Ctrl+Enter steers once without changing the dropdown.
- **Giving different conversations different habits.** A fast exploration chat, a long-running build agent and a careful review session often want different delivery behavior at the same time. With only one global Steer/Queue setting you keep flipping Settings back and forth and changing behavior in conversations you didn't mean to touch. Here each conversation remembers its own pick, new conversations start from the global default, and conversations you never touch simply follow Desktop's native setting.

![Interrupt delivery picker open in the OpenCode composer toolbar](docs/dropdown.png)

## Two layers

**Global default: Desktop's Settings.** **Settings › General › Follow-up behavior** offers only Steer and Queue. It applies to every conversation you have not picked a mode for in the dropdown, including new conversations. There is no Interrupt option there, and the plugin does not add one.

**Per-conversation override: the composer dropdown.** The dropdown offers Queue, Steer and Interrupt. Picking one stores an explicit choice for that conversation only. Other conversations and future conversations are unaffected and keep following the global default. The dropdown label always shows the effective mode for the conversation: the explicit pick if there is one, otherwise the live global setting. When the global setting changes, untouched conversations follow it immediately; conversations with an explicit pick stay pinned.

**The effective mode decides what Enter does.** While a turn is running:

| Effective mode | Enter | Ctrl+Enter (one-off, dropdown unchanged) |
| --- | --- | --- |
| Queue | Queue the message | Steer once |
| Steer | Steer the running turn | Queue once |
| Interrupt | Stop the running turn now, keep that turn's AI output out of the model context, and send your message as the next turn | Steer once, without interrupting or discarding |

These keys work the same whichever global setting is active: Desktop sends the global follow-up behavior on Enter and the opposite on Ctrl+Enter, and the plugin reads the global value live, so nothing inverts when you change Settings. Ctrl+Enter never changes the dropdown or the stored mode. When the session is idle, Enter just sends normally in every mode.

## Features

- A compact dropdown in the composer toolbar (`composer.toolbar`, next to the model picker) with three choices: **Queue**, **Steer**, **Interrupt**. The current effective mode carries a check mark, and the label shows that effective mode.
- **True Interrupt:** stops the running turn immediately and keeps that turn's AI output (half-written text, reasoning and its tool steps) out of the model's context while keeping your messages. Chat history and files on disk are untouched.
- **Per-conversation delivery choice:** each conversation independently picks Queue, Steer, or Interrupt and remembers it. Different conversations can behave differently at the same time, new conversations start from the global default, and the per-conversation choice works on its own even without Interrupt.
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

From a local folder:

```json
{
  "plugins": ["C:/path/to/opencode-interrupt"]
}
```

On first load in Desktop, approve the plugin and its `server-rpc` capability prompt. Local plugins hot-reload on file changes, so avoid editing plugin files while a live window depends on them.

## Configuration

No plugin configuration is needed. The plugin reads **Settings › General › Follow-up behavior** live from Desktop, so there is nothing to keep in sync.

## Behavior notes and boundaries

- **Untouched conversations stay native:** Conversations where you never pick a mode in the dropdown keep stock behavior and follow the global follow-up setting. Subagents stay native too.
- **An explicit pick pins that conversation:** Once you pick Queue, Steer or Interrupt for a conversation, it uses the dropdown's rule at delivery time regardless of the global setting. Mode selections and discard lists are stored per session in server KV, so they survive server restarts, work across project directories, and follow `session.move`. Nothing is written into Desktop settings.
- **Disk and transcript are preserved:** Interrupt does not roll back files on disk and does not delete chat history; interrupted replies stay visible in the UI marked as interrupted. Only what is sent to the model is filtered.
- **Ctrl+Enter inference:** The server `prompt` hook only sees `delivery` (`steer` or `queue`), not which key was pressed. Desktop sends the Settings follow-up behavior on plain Enter and its opposite on Ctrl+Enter while busy. The window half reads the live global follow-up value from Desktop and reports it to the server half, so the plugin needs no duplicated option. `Alt+Enter` (`queue-first`) sends the same `delivery` as a plain queue and is not specially distinguished.
- **Draft tabs:** The dropdown is hidden on unsaved draft pages (no `sessionId` yet) and appears on session pages.
- **Queue / Steer modes** only rearrange Enter vs Ctrl+Enter delivery; they do not alter the running turn.

## Development

```
server.js             prompt delivery rules, interrupt, context filter with tool-result pairing cleanup, getMode/setMode/setFollowup RPC handlers
rpc.js                JSON Schema RPC definition
gui/plugin.toml       Desktop manifest (id, version, contract, capabilities)
gui/init.js           toolbar dropdown, live global follow-up sync (Composer.Delivery)
tests/e2e.py          isolated wire-level E2E suite
tests/gui.test.cjs    window-half unit tests (Node built-in test runner)
```

Run the tests:

```powershell
python tests/e2e.py
node --test tests/gui.test.cjs
```

The suite starts private `opencode serve` processes on random ports with a temporary `OPENCODE_DB`, a local mock model server, and checks behavior on the wire (the exact messages sent to the model, delivery decisions, context filtering, restarts, `session.move`, cross-directory state). It also verifies the user's shared database gains no test rows.

## License

MIT

Release history: [CHANGELOG.md](CHANGELOG.md)
