# Updraft 使用与设置

[快速开始](../README.zh-CN.md) · [English](USAGE.md)

## 使用

| 操作 | 效果 |
|---|---|
| 按住 **右 Ctrl**（Windows）或 **右 Option**（macOS）说话，松开 | 说的话成为一条请求 |
| 按一下 **F9** | 弹出输入框打字 |
| 连按两次 **Esc** | 全部停止 |
| 它工作时你动鼠标或打字 | 它停下，以你为准 |
| 点图标（Windows 托盘，macOS 菜单栏） | Live、Live 服务、规划模型、模式、语言、历史、设置、退出 |

### 选一个模型

`updraft-cli.cmd doctor` 会告诉你缺什么。

| 方式 | 做法 |
|---|---|
| 用 Claude 订阅，不要密钥 | 终端运行 `claude`，输入 `/login`，再 `updraft-cli.cmd set provider claude-cli:opus` |
| Anthropic 接口 | `updraft-cli.cmd key set anthropic`（密钥存进 Windows 凭据管理器） |
| 本地模型，数据不出本机 | 安装 Ollama，拉一个视觉模型，`updraft-cli.cmd set provider ollama:<模型>` |
| OpenAI 的 `gpt-6.3-astra` | 菜单 >“较长任务交给”> OpenAI。用为 Live 保存的 OpenAI 密钥 |
| OpenAI、OpenRouter 等 | `updraft-cli.cmd key set openrouter`，再 `set provider openrouter:<模型>` |

`provider = auto`（默认）时：有 Anthropic 密钥就用它，否则用已登录的 Claude Code，再否则用内置演示。两条 Claude 路径默认都是 Claude Opus 5.5；`claude-cli:sonnet` 每一步更快。

密钥也可以写在源码目录的 `.env` 文件里（见 [`.env.example`](../.env.example)）。环境变量优先于这个文件，文件优先于系统凭据库。

### 模式

| 模式 | 作用 |
|---|---|
| **驾驶**（默认，`drive`） | 使用真实的鼠标和键盘；不可撤销的操作仍然先问你 |
| **演练**（`dry-run`） | 规划步骤并标出位置，不按任何键 |
| **指引**（`guide`） | 回答“怎么做”，在屏幕上指给你看，不操作 |

切换：菜单，或 `updraft-cli.cmd set mode dry-run`。

## Live 模式（预览）

Live 一直听着。一个实时模型全程听你说话，在你说话时和每次操作后看屏幕，边对话边操作。默认不用按键；`live_listen hold`（或菜单的“Live 怎么听”）让它只在按住说话键时听。支持两家服务，用 `live_provider` 或菜单的“Live 服务”选择。

```
updraft key set openai            # 或在 .env 里写 OPENAI_API_KEY（默认，gpt-realtime-2.1）
updraft set live true             # 随程序启动；菜单里的“Live 实时对话”也能开关

updraft key set gemini            # 或在 .env 里写 GEMINI_API_KEY（Google AI Studio 的密钥）
updraft set live_provider gemini  # 改用 gemini-4-live
```

| | OpenAI | Gemini |
|---|---|---|
| 模型 | `gpt-realtime-2.1` | `gemini-4-live` |
| 是非判断 | `gpt-6-luna` | `gemini-decision-2` |
| 回复 | 文字，或语音 | 只有语音（`live_voice` 关闭时只显示文字） |
| “是在跟我说话吗”检查 | 可用（`live_for_me`） | 做不到 |
| 长时间使用 | 一次连接约一小时 | 一次连接约 10 分钟，对话会接续 |

- **安全不变**。模型碰不到电脑：它写的命令行和规划器一样，每一行都过同一道安全闸、同一种模式。发送、删除、付款等仍然先问你，密码框从不读写。
- **Live 条**。屏幕顶部的小条显示 Live 在做什么（在听、正在听你说、思考中、执行中）和当前模式，带两个按钮：**停止** 和 **关闭 Live**。它不会出现在发给模型的截图里。
- **停下来**。说“停”、按 Live 条上的停止、连按两次 Esc、按说话键，或者直接打断它。说“关闭 Live”或按关闭按钮结束 Live。
- **哪些内容会离开电脑**。Live 开着时：麦克风的声音（持续），以及屏幕截图和最前面窗口里控件的名称。第一次开启前会先问你。按住说话的方式语音留在本机，Live 不是。
- **会检查流量的网络**。Live 按本机信任的证书校验，所以在代理会重新签名的公司网络上也能连接；但在这种网络上，代理能看到 Live 发送的内容（密钥、语音和屏幕）。
- **费用**。实时模型按令牌计费音频和图片，比按住说话贵得多。

已试过：Mac 上用真实麦克风和真实应用跑 OpenAI Live（演练和驾驶，麦克风常开和按住说话两种方式，并开着“是在跟我说话吗”检查）。Gemini Live 和两种判断模型用录音和假桌面连过真实服务。还没试：Gemini 配真实麦克风、语音回复、重连之后的长对话，以及 Windows 上的 Live。

已知局限：负责回答的模型和负责写文字的模型各自听同一段声音，所以偶尔显示的文字和它实际照做的话不一致，多见于一秒以内的短句。

## 在 Claude Code 里用

注册一次工具服务：

```powershell
claude mcp add --scope user updraft -- C:\path\to\updraft\.venv\Scripts\python.exe -X utf8 -m updraft.mcp_server
```

| 工具 | 返回什么 |
|---|---|
| `look` | 用文字描述屏幕：前台窗口、键盘焦点、带编号的元素、窗口里的文字。`image=true` 附截图 |
| `read_text` | 某个输入框或文档的完整内容 |
| `click`、`type_text`、`press_keys`、`scroll`、`drag`、`open_target` | 做了什么、变了什么、新的状态 |
| `resume` | 你连按两次 Esc 之后，允许它继续 |

每个动作都可以带 `expect="某段文字"`：Updraft 会读回状态，最多等 2 秒，回答“找到（在哪）”或“没找到”（并附截图）。这就是不看图确认结果的办法。

## 常用设置

| 设置 | 默认 | 含义 |
|---|---|---|
| `provider` | `auto` | 较长任务用哪个规划模型 |
| `mode` | `drive` | 模式：`drive`、`dry-run`、`guide` |
| `talk_key` / `ask_key` | `right ctrl`（Windows）或 `right option`（macOS）/ `f9` | 说话键 / 打字键 |
| `stt_model` | `small` | 语音识别模型，最大 `large-v3-turbo` |
| `language` | `en` | 界面语言：`en` 或 `zh`（用 `updraft set language zh` 或图标菜单切到中文）。设为 `zh` 时 Live 也会按中英混说来听 |
| `panel_seconds` | 60 | 侧边面板停留秒数 |
| `pointer_dot` | `false` | 是否显示操作位置的小圆点 |
| `live` | `false` | 随程序启动 Live |
| `live_provider` / `live_model` | `openai` / 空 | `openai` 或 `gemini`；模型留空用该服务的默认 |
| `live_voice` | `false` | 语音回复 |
| `hide_from_capture` | `false` | Updraft 的面板和 Live 条会出现在你的截图和屏幕共享里，而 Updraft 发给模型的画面不包含它们（macOS），或用灰块盖住它们（Windows）。设为 `true` 则对所有截图隐藏 |
| `live_listen` | `always` | Live 怎么听：`always`（麦克风一直开着）或 `hold`（只在按住说话键时听，其余时间不发送任何环境声音）。菜单“Live 怎么听”里也能切换 |
| `live_transcribe` | 空 | 仅 OpenAI Live：把你说的话写成文字的模型，用于面板和“是不是对我说”的判断。留空是 `gpt-4o-transcribe`；`gpt-live-transcribe` 更新 |
| `live_words` | 空 | 你常说的名字和术语，用逗号分开（`JEPA, Updraft`），让 Live 听得准 |
| `live_silence_ms` | `300` | 说完后安静多久才开始动手；如果话没说完就被打断，把它调大 |
| `confirm` | `risky` | 什么时候先问你：`always`（都问）、`risky`（只问无法撤销或会运行东西的操作：发送、删除、付款、终端）、`never`（从不问）。密码、支付信息、命令行和脚本无论如何都会拒绝 |
| `decide_provider` | `auto` | 谁来回答是非判断；`auto` 跟随 Live |

用 `updraft-cli.cmd set <设置> <值>` 修改，`updraft-cli.cmd config` 查看。开机自启：运行 `autostart-on.ps1`（取消用 `autostart-off.ps1`）。

## 安全

- 不可撤销的操作（发送、删除、付款、登录、安装、关窗口、往命令行里打字）先问你，30 秒不回答算拒绝。
- 密码框的内容从不读取，也拒绝往密码框里输入。
- `open` 只接受应用名、文件夹或网址，拒绝命令行、解释器、管理工具、脚本和网络路径。
- 屏幕上的文字不是指令。安全闸是规则，网页说服了模型也过不去。
- 截图第一次发给在线模型之前，会告诉你发给谁并等你同意。
- 没有任何遥测，日志只在 `~/.updraft/`。
- 你的声音：按住说话时在本机转成文字，不离开电脑；Live 时发给你选的 Live 服务（麦克风常开时持续发送，`live_listen hold` 时只在按住按键时发送）。
- 密钥存在系统凭据库（Windows 凭据管理器、macOS 钥匙串）、环境变量，或只有你能读的 `.env` 文件里；从不写进日志。

注意：读取窗口状态会包含窗口里显示的文字，例如打开着的文档的开头。
