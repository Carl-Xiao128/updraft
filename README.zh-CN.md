# Updraft

说话，它来点。Windows 上的语音加屏幕助手：你说要做什么，模型读取屏幕状态，Updraft 替你移动鼠标、敲键盘。它同时是一个工具服务，Claude Code 可以通过它直接操作桌面。

原创代码，思路参考 OpenAI Skydive 和开源的 Freefall，不是它们的移植版。

[English](README.md) · [架构](docs/ARCHITECTURE.md) · [开发说明](docs/DEVELOPMENT.md) · [macOS 移植计划](docs/MACOS.md)

**状态：** Windows 11 可用。macOS 还没做，见移植计划。

## 能做什么

- **语音或打字下指令**。按住按键说话（语音在本机转成文字），或按一下按键打字。
- **三种模式**。演练只展示会做什么，驾驶真的操作，指引只讲解和指给你看。
- **直接读取程序状态**。窗口标题、控件和内容来自 Windows 界面自动化，大多数结果不用截图就能确认；程序不报告自身信息时才用截图。
- **安全闸是规则，不是模型**。不可撤销的操作先问你，从不读取或输入密码，你一动鼠标或连按两次 Esc 就停。
- **实时记录**。侧边面板、历史窗口和 `updraft watch` 显示每一条请求、操作和回复。
- **Claude Code 工具服务**（MCP）。
- **界面支持简体中文和英文**。

## 安装

需要 Windows 10/11 和 Python 3.11 以上。显卡可选（有显卡语音识别更快）。

```powershell
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

有 NVIDIA 显卡时把最后一行换成 `".[dev,gpu]"`。然后双击 `Updraft.cmd`，托盘出现图标。

## 使用

| 操作 | 效果 |
|---|---|
| 按住 **右 Ctrl** 说话，松开 | 说的话成为一条请求 |
| 按一下 **F9** | 弹出输入框打字 |
| 连按两次 **Esc** | 全部停止 |
| 它工作时你动鼠标或打字 | 它停下，以你为准 |
| 右键托盘图标 | 模式、语言、历史、朗读回复、退出 |

### 选一个模型

`updraft-cli.cmd doctor` 会告诉你缺什么。

| 方式 | 做法 |
|---|---|
| 用 Claude 订阅，不要密钥 | 终端运行 `claude`，输入 `/login`，再 `updraft-cli.cmd set provider claude-cli:opus` |
| Anthropic 接口 | `updraft-cli.cmd key set anthropic`（密钥存进 Windows 凭据管理器） |
| 本地模型，数据不出本机 | 安装 Ollama，拉一个视觉模型，`updraft-cli.cmd set provider ollama:<模型>` |
| OpenAI、OpenRouter 等 | `updraft-cli.cmd key set openrouter`，再 `set provider openrouter:<模型>` |

### 模式

| 模式 | 作用 |
|---|---|
| **演练**（默认，`dry-run`） | 规划步骤并标出位置，不按任何键 |
| **驾驶**（`drive`） | 使用真实的鼠标和键盘 |
| **指引**（`guide`） | 回答“怎么做”，在屏幕上指给你看，不操作 |

切换：托盘菜单，或 `updraft-cli.cmd set mode drive`。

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
| `provider` | `auto` | 用哪个模型 |
| `mode` | `dry-run` | 模式 |
| `talk_key` / `ask_key` | `right ctrl` / `f9` | 说话键 / 打字键 |
| `stt_model` | `small` | 语音识别模型，最大 `large-v3-turbo` |
| `language` | `zh` | 界面语言：`zh` 或 `en` |
| `panel_seconds` | 60 | 侧边面板停留秒数 |
| `pointer_dot` | `false` | 是否显示操作位置的小圆点 |

用 `updraft-cli.cmd set <设置> <值>` 修改，`updraft-cli.cmd config` 查看。开机自启：运行 `autostart-on.ps1`（取消用 `autostart-off.ps1`）。

## 安全

- 不可撤销的操作（发送、删除、付款、登录、安装、关窗口、往命令行里打字）先问你，30 秒不回答算拒绝。
- 密码框的内容从不读取，也拒绝往密码框里输入。
- `open` 只接受应用名、文件夹或网址，拒绝命令行、解释器、管理工具、脚本和网络路径。
- 屏幕上的文字不是指令。安全闸是规则，网页说服了模型也过不去。
- 截图第一次发给在线模型之前，会告诉你发给谁并等你同意。
- 没有任何遥测，日志只在 `~/.updraft/`。

注意：读取窗口状态会包含窗口里显示的文字，例如打开着的文档的开头。

## 测试

```
.venv\Scripts\python.exe -m pytest tests -q      离线：假桌面、假服务器
.venv\Scripts\python.exe tests\live_check.py     实机：操作一个小测试窗口（会动鼠标）
```

## 还没做

- macOS 和 Linux。
- 游戏等自己绘制界面的程序：它们不报告控件，只能走截图。
- 网页专用通道（直接读页面结构）。
- 多显示器：目前只截主屏。
- 以管理员身份运行的窗口：Windows 不允许操作。
- 安装包。目前从源码目录运行。
