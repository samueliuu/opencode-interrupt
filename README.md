# opencode-interrupt

[English](#english) · [简体中文](#简体中文)

## English

Queue / Steer / Interrupt delivery picker for the OpenCode composer, with a true Interrupt that stops the running turn and keeps its half-finished output out of context.

OpenCode Desktop lets you queue or steer a busy session, but there is no way to send a message that immediately stops the running turn without the interrupted reply leaking into the next turn's context. This plugin adds an **Interrupt** mode to the composer toolbar, alongside the native Queue and Steer behaviors.

The plugin gives you two things:

- **A true Interrupt third mode.** It stops the running turn now and keeps that turn's half-finished AI output (half-written text, reasoning and its tool steps) out of the model's context, while chat history and files on disk stay untouched.
- **A delivery choice per conversation.** Native OpenCode only has one global Steer/Queue setting. This plugin lets each conversation independently pick Queue, Steer, or Interrupt and remembers that choice for the conversation. Different conversations can use different behaviors at the same time, and new conversations start from the global default. This per-conversation choice is useful even if you never use Interrupt.

![Interrupt delivery picker open in the OpenCode composer toolbar](docs/dropdown.png)

### Two layers

**Global default: Desktop's Settings.** **Settings › General › Follow-up behavior** offers only Steer and Queue. It applies to every conversation you have not picked a mode for in the dropdown, including new conversations. There is no Interrupt option there, and the plugin does not add one.

**Per-conversation override: the composer dropdown.** The dropdown offers Queue, Steer and Interrupt. Picking one stores an explicit choice for that conversation only. Other conversations and future conversations are unaffected and keep following the global default. The dropdown label always shows the effective mode for the conversation: the explicit pick if there is one, otherwise the live global setting. When the global setting changes, untouched conversations follow it immediately; conversations with an explicit pick stay pinned.

**The effective mode decides what Enter does.** While a turn is running:

| Effective mode | Enter | Ctrl+Enter (one-off, dropdown unchanged) |
| --- | --- | --- |
| Queue | Queue the message | Steer once |
| Steer | Steer the running turn | Queue once |
| Interrupt | Stop the running turn now, keep that turn's AI output out of the model context, and send your message as the next turn | Steer once, without interrupting or discarding |

These keys work the same whichever global setting is active: Desktop sends the global follow-up behavior on Enter and the opposite on Ctrl+Enter, and the plugin reads the global value live, so nothing inverts when you change Settings. Ctrl+Enter never changes the dropdown or the stored mode. When the session is idle, Enter just sends normally in every mode.

### Features

- A compact dropdown in the composer toolbar (`composer.toolbar`, next to the model picker) with three choices: **Queue**, **Steer**, **Interrupt**. The current effective mode carries a check mark, and the label shows that effective mode.
- **True Interrupt:** stops the running turn immediately and keeps that turn's AI output (half-written text, reasoning and its tool steps) out of the model's context while keeping your messages. Chat history and files on disk are untouched.
- **Per-conversation delivery choice:** each conversation independently picks Queue, Steer, or Interrupt and remembers it. Different conversations can behave differently at the same time, new conversations start from the global default, and the per-conversation choice works on its own even without Interrupt.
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

From a local folder:

```json
{
  "plugins": ["C:/path/to/opencode-interrupt"]
}
```

On first load in Desktop, approve the plugin and its `server-rpc` capability prompt. Local plugins hot-reload on file changes, so avoid editing plugin files while a live window depends on them.

### Configuration

No plugin configuration is needed. The plugin reads **Settings › General › Follow-up behavior** live from Desktop, so there is nothing to keep in sync.

### Behavior notes and boundaries

- **Untouched conversations stay native:** Conversations where you never pick a mode in the dropdown keep stock behavior and follow the global follow-up setting. Subagents stay native too.
- **An explicit pick pins that conversation:** Once you pick Queue, Steer or Interrupt for a conversation, it uses the dropdown's rule at delivery time regardless of the global setting. Mode selections and discard lists are stored per session in server KV, so they survive server restarts, work across project directories, and follow `session.move`. Nothing is written into Desktop settings.
- **Disk and transcript are preserved:** Interrupt does not roll back files on disk and does not delete chat history; interrupted replies stay visible in the UI marked as interrupted. Only what is sent to the model is filtered.
- **Ctrl+Enter inference:** The server `prompt` hook only sees `delivery` (`steer` or `queue`), not which key was pressed. Desktop sends the Settings follow-up behavior on plain Enter and its opposite on Ctrl+Enter while busy. The window half reads the live global follow-up value from Desktop and reports it to the server half, so the plugin needs no duplicated option. `Alt+Enter` (`queue-first`) sends the same `delivery` as a plain queue and is not specially distinguished.
- **Draft tabs:** The dropdown is hidden on unsaved draft pages (no `sessionId` yet) and appears on session pages.
- **Queue / Steer modes** only rearrange Enter vs Ctrl+Enter delivery; they do not alter the running turn.

### Development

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

### License

MIT

## 简体中文

给 OpenCode 输入框底栏加一个 Queue / Steer / Interrupt 投递方式选择器；其中真正的 Interrupt 会立刻停掉当前轮，并让这一轮说到一半的 AI 输出不进入后续上下文。

OpenCode Desktop 本身可以在会话忙时排队（Queue）或插话（Steer），但没有一种方式能发一条消息立刻停掉当前轮，同时又不让被打断的半截回复漏进下一轮上下文。这个插件在输入框底栏加入 **Interrupt** 模式，和原生的 Queue、Steer 行为并列。

这个插件给你两样东西：

- **真正能打断的第三种模式 Interrupt。** 它立刻停掉当前轮，并让这一轮说到一半的 AI 输出（写到一半的文字、思考过程以及它的工具步骤）不进入模型上下文，同时聊天记录和磁盘上的文件保持不动。
- **每个会话各自选择投递方式。** 原生 OpenCode 只有一个全局的 Steer / Queue 设置；这个插件让每个会话都能独立选择 Queue、Steer 或 Interrupt，并按会话记住这个选择。不同会话可以同时用不同的方式，新会话从全局默认值开始。就算你不用 Interrupt，按会话选投递方式本身也有用。

![在 OpenCode 输入框底栏展开的 Interrupt 投递方式下拉](docs/dropdown.png)

### 两层规则

**全局默认：Desktop 设置。** **设置 › 通用 › 跟进行为**（Settings › General › Follow-up behavior）只有 Steer 和 Queue 两项。它作用于所有你没在下拉里选过模式的会话，包括新会话。那里没有 Interrupt，插件也不会往那里加。

**按会话覆盖：输入框底栏的下拉。** 下拉里有 Queue、Steer、Interrupt 三项。选一项只会给当前会话存下一个显式选择。其他会话和以后的会话不受影响，继续跟随全局默认。下拉上显示的永远是当前会话实际生效的档位：有显式选择就显示显式选择，没有就显示实时的全局设置。全局设置一改，没动过的会话立刻跟着变；显式选过档位的会话保持固定。

**实际生效的档位决定 Enter 做什么。** 会话里有正在跑的轮次时：

| 实际生效的档位 | Enter | Ctrl+Enter（临时一次，不改下拉） |
| --- | --- | --- |
| Queue | 排队 | 临时插话一次 |
| Steer | 插话 | 临时排队一次 |
| Interrupt | 立刻停掉当前轮，这一轮的 AI 输出不进模型上下文，然后把你这条消息作为下一轮发出去 | 临时插话一次，不打断、不丢弃 |

不管全局设置是 Steer 还是 Queue，上面两个键的行为都一样：会话忙时 Desktop 在 Enter 时发送全局跟进行为，在 Ctrl+Enter 时发送相反的那种，插件实时读取全局值，所以改设置不会让行为反转。Ctrl+Enter 永远不改下拉，也不改保存的档位。会话空闲时，无论哪一档，Enter 就是正常发送。

### 功能

- 输入框底栏（`composer.toolbar`，模型选择器旁边）有一个紧凑的下拉，三个选项：**Queue**、**Steer**、**Interrupt**，当前实际生效的档位带对勾，标签也显示这个档位。
- **真正的 Interrupt：** 立刻停掉当前轮，并让这一轮的 AI 输出（写到一半的文字、思考过程以及它的工具步骤）不进入模型上下文，同时保留你发的消息。聊天记录和磁盘上的文件不动。
- **按会话选择投递方式：** 每个会话独立选择 Queue、Steer 或 Interrupt，并按会话记住。不同会话可以同时表现不同，新会话从全局默认开始；不用 Interrupt 时这个选择也同样有用。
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

从本地文件夹加载：

```json
{
  "plugins": ["C:/path/to/opencode-interrupt"]
}
```

首次在 Desktop 加载时，批准插件以及它的 `server-rpc` 能力授权提示。本地插件会在文件变动时热重载，所以有窗口正在使用它时，尽量不要改插件文件。

### 配置

不需要任何插件配置。插件直接从 Desktop 实时读取 **设置 › 通用 › 跟进行为**，没有需要手动同步的选项。

### 行为说明与边界

- **没动过的会话保持原生：** 没在下拉里选过模式的会话保持原生行为，跟随全局跟进行为设置；子代理也保持原生。
- **显式选过就固定该会话：** 给某个会话选过 Queue、Steer 或 Interrupt 后，这个会话投递时按插件的规则执行，不受全局设置影响。模式选择和丢弃列表按会话存在服务端 KV 里，重启服务后仍在，跨项目目录生效，也跟随 `session.move`。不会往 Desktop 设置里写任何东西。
- **磁盘与聊天记录保留：** Interrupt 不回滚磁盘上已改的文件，也不删除聊天记录；被打断的回复仍显示在界面上，标为已中断。只过滤发给模型的内容。
- **Ctrl+Enter 的推断方式：** 服务端 `prompt` 钩子只能看到 `delivery`（`steer` 或 `queue`），看不到按的是哪个键。会话忙时，Desktop 在直接按 Enter 时发送设置里的跟进行为，在 Ctrl+Enter 时发送相反的那种。窗口半边从 Desktop 实时读取全局跟进行为并上报给服务端半边，所以插件不需要重复的配置项。`Alt+Enter`（`queue-first`）发出的 `delivery` 和普通排队相同，不做特殊区分。
- **草稿页：** 未保存的草稿页（还没有 `sessionId`）不显示下拉，进入会话页后出现。
- **Queue / Steer 模式** 只调整 Enter 与 Ctrl+Enter 的投递方式，不改变正在运行的这一轮。

### 开发

```
server.js           投递规则、打断、带工具结果配对清理的上下文过滤、getMode/setMode/setFollowup RPC 处理
rpc.js               JSON Schema RPC 定义
gui/plugin.toml      Desktop 清单（id、版本、contract、能力）
gui/init.js          底栏下拉、实时同步全局跟进行为（Composer.Delivery）
tests/e2e.py         隔离的线级端到端测试
tests/gui.test.cjs   窗口半边单元测试（Node 内置测试运行器）
```

运行测试：

```powershell
python tests/e2e.py
node --test tests/gui.test.cjs
```

测试会在随机端口启动私有的 `opencode serve` 进程，使用临时 `OPENCODE_DB` 和本地 mock 模型服务，在线级检查实际行为（发给模型的精确消息、投递决定、上下文过滤、重启、`session.move`、跨目录状态）。同时核验用户共享数据库不会多出测试数据。

### 许可证

MIT
