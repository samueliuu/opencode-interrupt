# opencode-interrupt

[English](#english) · [简体中文](#简体中文)

## English

Queue / Steer / Interrupt delivery picker for the OpenCode composer, with a true Interrupt that stops the running turn and keeps its half-finished output out of context.

OpenCode Desktop lets you queue or steer a busy session, but there is no way to send a message that immediately stops the running turn without the interrupted reply leaking into the next turn's context. This plugin adds an **Interrupt** mode to the composer toolbar, alongside the native Queue and Steer behaviors.

![Interrupt delivery picker open in the OpenCode composer toolbar](docs/dropdown.png)

### Two things to know first

**Interrupt is not in Settings.** Desktop's **Settings › General › Follow-up behavior** only offers Steer and Queue. There is no Interrupt option there, and the plugin does not add one. Interrupt is picked only from the composer dropdown, and that choice is saved per session.

**The selected mode decides what Enter does.** While a turn is running:

| Selected mode | Enter | Ctrl+Enter (one-off, dropdown unchanged) |
| --- | --- | --- |
| Queue | Queue the message | Steer once |
| Steer | Steer the running turn | Queue once |
| Interrupt | Stop the running turn now, keep that turn's AI output out of the model context, and send your message as the next turn | Steer once, without interrupting or discarding |

When the session is idle, Enter just sends normally in every mode.

### Features

- A compact dropdown in the composer toolbar (`composer.toolbar`, next to the model picker) with three choices: **Queue**, **Steer**, **Interrupt**. The current mode carries a check mark.
- **Interrupt** stops the running turn immediately and keeps that turn's AI output (half-written text, reasoning and its tool steps) out of the model's context while keeping your messages. Chat history and files on disk are untouched.
- If you stop a turn first with Esc / Stop and then press Enter in Interrupt mode, that aborted turn's AI output is also kept out of the model's context.
- The dropdown follows the native Build trigger styling (13 px regular text, 28 px height, native chevron).

### Install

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

### Configuration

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

### Behavior notes and boundaries

- **Opt-in per session:** Only sessions where you explicitly pick a mode in the dropdown are affected. Untouched sessions and subagents keep stock behavior.
- **The dropdown is the source of truth for that session:** A session with an explicit mode uses the dropdown's rule at delivery time. Mode selections and discard lists are stored per session in server KV, so they survive server restarts, work across project directories, and follow `session.move`. Nothing is written into Desktop settings.
- **Disk and transcript are preserved:** Interrupt does not roll back files on disk and does not delete chat history; interrupted replies stay visible in the UI marked as interrupted. Only what is sent to the model is filtered.
- **Ctrl+Enter inference:** The server `prompt` hook only sees `delivery` (`steer` or `queue`), not which key was pressed. Desktop sends the Settings follow-up behavior on plain Enter and its opposite on Ctrl+Enter while busy. The plugin reads `options.followup` to tell them apart. `Alt+Enter` (`queue-first`) sends the same `delivery` as a plain queue and is not specially distinguished.
- **Draft tabs:** The dropdown is hidden on unsaved draft pages (no `sessionId` yet) and appears on session pages.
- **Queue / Steer modes** only rearrange Enter vs Ctrl+Enter delivery; they do not alter the running turn.

### Development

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

### License

MIT

## 简体中文

给 OpenCode 输入框底栏加一个 Queue / Steer / Interrupt 投递方式选择器；其中真正的 Interrupt 会立刻停掉当前轮，并让这一轮说到一半的 AI 输出不进入后续上下文。

OpenCode Desktop 本身可以在会话忙时排队（Queue）或插话（Steer），但没有一种方式能发一条消息立刻停掉当前轮，同时又不让被打断的半截回复漏进下一轮上下文。这个插件在输入框底栏加入 **Interrupt** 模式，和原生的 Queue、Steer 行为并列。

![在 OpenCode 输入框底栏展开的 Interrupt 投递方式下拉](docs/dropdown.png)

### 先看两件关键的事

**配置页里没有 Interrupt。** Desktop 的 **设置 › 通用 › 跟进行为**（Settings › General › Follow-up behavior）只有 Steer 和 Queue 两项，没有 Interrupt，插件也不会往那里加。Interrupt 只能在输入框底栏的下拉里选，选了只对当前会话生效、按会话保存。

**选完档位后，Enter 的行为会跟着变。** 会话里有正在跑的轮次时：

| 所选档位 | Enter | Ctrl+Enter（临时一次，不改下拉） |
| --- | --- | --- |
| Queue | 排队 | 临时插话一次 |
| Steer | 插话 | 临时排队一次 |
| Interrupt | 立刻停掉当前轮，这一轮的 AI 输出不进模型上下文，然后把你这条消息作为下一轮发出去 | 临时插话一次，不打断、不丢弃 |

会话空闲时，无论哪一档，Enter 就是正常发送。

### 功能

- 输入框底栏（`composer.toolbar`，模型选择器旁边）有一个紧凑的下拉，三个选项：**Queue**、**Steer**、**Interrupt**，当前项带对勾。
- **Interrupt** 立刻停掉当前轮，并让这一轮的 AI 输出（写到一半的文字、思考过程以及它的工具步骤）不进入模型上下文，同时保留你发的消息。聊天记录和磁盘上的文件不动。
- 如果先用 Esc / Stop 停掉一轮，再在 Interrupt 模式下按 Enter，那一轮被中止的 AI 输出同样不会进入模型上下文。
- 下拉的外观跟随原生 Build 触发器（13 px 常规字重、28 px 高、原生箭头图标）。

### 安装

需要 OpenCode Desktop 2.6.x（插件 contract 1.22+；在 2.6.7 上测试）。

从 GitHub 安装（推荐）：

```sh
opencode plugin add github:samueliuu/opencode-interrupt
```

或者写进 `opencode.json` / `opencode.jsonc`：

```json
{
  "plugins": ["github:samueliuu/opencode-interrupt"]
}
```

从本地文件夹加载（纯字符串形式使用默认选项）：

```json
{
  "plugins": ["C:/path/to/opencode-interrupt"]
}
```

首次在 Desktop 加载时，批准插件以及它的 `server-rpc` 能力授权提示。本地插件会在文件变动时热重载，所以有窗口正在使用它时，尽量不要改插件文件。

### 配置

`options.followup` 告诉插件：会话忙时，Desktop 在直接按 Enter 时用的是哪种投递方式。它必须和 **设置 › 通用 › 跟进行为**（Settings › General › Follow-up behavior）一致（默认 `"steer"`，与 OpenCode 的默认值相同）。

如果你把那个设置改成了 `queue`，就把插件选项也配成一致：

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

Desktop 不通过 GUI 或服务端 API 暴露 `followUpBehavior`，所以之后改了设置，也要同步改 `options.followup`。

### 行为说明与边界

- **按会话启用：** 只有你在下拉里明确选过模式的会话才会受影响。没动过的会话和子代理保持原生行为。
- **该会话以下拉为唯一真源：** 显式选过模式的会话，投递时按插件的规则执行。模式选择和丢弃列表按会话存在服务端 KV 里，重启服务后仍在，跨项目目录生效，也跟随 `session.move`。不会往 Desktop 设置里写任何东西。
- **磁盘与聊天记录保留：** Interrupt 不回滚磁盘上已改的文件，也不删除聊天记录；被打断的回复仍显示在界面上，标为已中断。只过滤发给模型的内容。
- **Ctrl+Enter 的推断方式：** 服务端 `prompt` 钩子只能看到 `delivery`（`steer` 或 `queue`），看不到按的是哪个键。会话忙时，Desktop 在直接按 Enter 时发送设置里的跟进行为，在 Ctrl+Enter 时发送相反的那种。插件读取 `options.followup` 来区分两者。`Alt+Enter`（`queue-first`）发出的 `delivery` 和普通排队相同，不做特殊区分。
- **草稿页：** 未保存的草稿页（还没有 `sessionId`）不显示下拉，进入会话页后出现。
- **Queue / Steer 模式** 只调整 Enter 与 Ctrl+Enter 的投递方式，不改变正在运行的这一轮。

### 开发

```
server.js        投递规则、打断、带工具结果配对清理的上下文过滤、getMode/setMode RPC 处理
rpc.js           JSON Schema RPC 定义
gui/plugin.toml  Desktop 清单（id、版本、contract、能力）
gui/init.js      底栏下拉（原生触发器行 + Menu.OpenAsync）
tests/e2e.py     隔离的线级端到端测试
```

运行测试：

```powershell
python tests/e2e.py
```

测试会在随机端口启动私有的 `opencode serve` 进程，使用临时 `OPENCODE_DB` 和本地 mock 模型服务，在线级检查实际行为（发给模型的精确消息、投递决定、上下文过滤、重启、`session.move`、跨目录状态）。同时核验用户共享数据库不会多出测试数据。

### 许可证

MIT
