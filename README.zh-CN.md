# opencode-interrupt

[English](README.md) | 简体中文

给 OpenCode 输入框底栏加一个 Queue / Steer / Interrupt 投递选择器：Interrupt 能真正停掉当前轮，并让这轮没写完的 AI 输出不进模型上下文；同时允许每个会话单独选投递方式。

## 场景价值

- **纠正跑偏的 AI，不让它死抱着自己的错误思路。** 当前轮跑偏时，Queue 只能等它跑完；Steer 虽然能插话，但已生成的半截回复和推理还留在上下文里，模型很容易继续沿着原来的错误假设往下补。Interrupt 立刻停掉当前轮，并把这轮 AI 输出从模型上下文里拿掉，你的纠正直接进入下一轮，不用跟它没写完的草稿打架。
- **调试和长会话不被半截废话污染上下文。** 走错的分析、错误的猜想和作废的工具步骤既占上下文额度，又会干扰后面的回答。Interrupt 把这些 AI 输出从发给模型的内容里剔除，同时保留你发的消息、界面上的聊天记录和磁盘文件，不用为了清掉一次弯路专门开新会话。
- **明知不要的回复，少浪费 token 和工具调用。** Queue 会让它一路跑到结束，继续生成、继续调工具；Interrupt 立刻停下当前轮，再把你刚发的消息作为下一轮发出。如果只是中途想提醒一句，不想打断也不想丢掉它的回复，按 Ctrl+Enter 临时插话一次即可，下拉档位不变。
- **不同会话各用各的节奏。** 快速探索想法的问答、跑长任务的 agent、需要谨慎修改的代码会话，往往同时想要不同的投递方式。原生只有一个全局设置，来回切换既麻烦，又会连带改掉其他会话的行为。这里每个会话记住自己的选择，新会话从全局默认开始，没动过下拉的会话始终跟随 Desktop 原生设置。

![在 OpenCode 输入框底栏展开的 Interrupt 投递方式下拉](docs/dropdown.png)

## 两层规则

**全局默认：Desktop 设置。** **设置 › 通用 › 跟进行为**（Settings › General › Follow-up behavior）只有 Steer 和 Queue 两项。它作用于所有你没在下拉里选过模式的会话，包括新会话。那里没有 Interrupt，插件也不会往那里加。

**按会话覆盖：输入框底栏的下拉。** 下拉里有 Queue、Steer、Interrupt 三项。选一项只会给当前会话存下一个显式选择。其他会话和以后的会话不受影响，继续跟随全局默认。下拉上显示的永远是当前会话实际生效的档位：有显式选择就显示显式选择，没有就显示实时的全局设置。全局设置一改，没动过的会话立刻跟着变；显式选过档位的会话保持固定。

**实际生效的档位决定 Enter 做什么。** 会话里有正在跑的轮次时：

| 实际生效的档位 | Enter | Ctrl+Enter（临时一次，不改下拉） |
| --- | --- | --- |
| Queue | 排队 | 临时插话一次 |
| Steer | 插话 | 临时排队一次 |
| Interrupt | 立刻停掉当前轮，这一轮的 AI 输出不进模型上下文，然后把你这条消息作为下一轮发出去 | 临时插话一次，不打断、不丢弃 |

不管全局设置是 Steer 还是 Queue，上面两个键的行为都一样：会话忙时 Desktop 在 Enter 时发送全局跟进行为，在 Ctrl+Enter 时发送相反的那种，插件实时读取全局值，所以改设置不会让行为反转。Ctrl+Enter 永远不改下拉，也不改保存的档位。会话空闲时，无论哪一档，Enter 就是正常发送。

## 功能

- 输入框底栏（`composer.toolbar`，模型选择器旁边）有一个紧凑的下拉，三个选项：**Queue**、**Steer**、**Interrupt**，当前实际生效的档位带对勾，标签也显示这个档位。
- **真正的 Interrupt：** 立刻停掉当前轮，并让这一轮的 AI 输出（写到一半的文字、思考过程以及它的工具步骤）不进入模型上下文，同时保留你发的消息。聊天记录和磁盘上的文件不动。
- **按会话选择投递方式：** 每个会话独立选择 Queue、Steer 或 Interrupt，并按会话记住。不同会话可以同时表现不同，新会话从全局默认开始；不用 Interrupt 时这个选择也同样有用。
- 如果先用 Esc / Stop 停掉一轮，再在 Interrupt 模式下按 Enter，那一轮被中止的 AI 输出同样不会进入模型上下文。
- 下拉的外观跟随原生 Build 触发器（13 px 常规字重、28 px 高、原生箭头图标）。

## 安装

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

## 配置

不需要任何插件配置。插件直接从 Desktop 实时读取 **设置 › 通用 › 跟进行为**，没有需要手动同步的选项。

## 行为说明与边界

- **没动过的会话保持原生：** 没在下拉里选过模式的会话保持原生行为，跟随全局跟进行为设置；子代理也保持原生。
- **显式选过就固定该会话：** 给某个会话选过 Queue、Steer 或 Interrupt 后，这个会话投递时按插件的规则执行，不受全局设置影响。模式选择和丢弃列表按会话存在服务端 KV 里，重启服务后仍在，跨项目目录生效，也跟随 `session.move`。不会往 Desktop 设置里写任何东西。
- **磁盘与聊天记录保留：** Interrupt 不回滚磁盘上已改的文件，也不删除聊天记录；被打断的回复仍显示在界面上，标为已中断。只过滤发给模型的内容。
- **Ctrl+Enter 的推断方式：** 服务端 `prompt` 钩子只能看到 `delivery`（`steer` 或 `queue`），看不到按的是哪个键。会话忙时，Desktop 在直接按 Enter 时发送设置里的跟进行为，在 Ctrl+Enter 时发送相反的那种。窗口半边从 Desktop 实时读取全局跟进行为并上报给服务端半边，所以插件不需要重复的配置项。`Alt+Enter`（`queue-first`）发出的 `delivery` 和普通排队相同，不做特殊区分。
- **草稿页：** 未保存的草稿页（还没有 `sessionId`）不显示下拉，进入会话页后出现。
- **Queue / Steer 模式** 只调整 Enter 与 Ctrl+Enter 的投递方式，不改变正在运行的这一轮。

## 开发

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

## 许可证

MIT

版本记录见 [CHANGELOG.md](CHANGELOG.md)
