![Updraft Python 版，适用于 macOS 和 Windows 的 AI 桌面操作助手，可读取屏幕并跨应用完成任务](docs/images/social-preview.png)

# Updraft

用语音或文字操作 Windows 和 macOS 应用。Updraft 读取当前窗口，预演或执行每一步，并保存可查看的操作记录。Python 版支持本地语音识别，也能向 MCP 客户端提供桌面工具。

[English](README.md) · [下载](https://github.com/Carl-Xiao128/updraft/releases/latest) · [Rust 版](https://github.com/Carl-Xiao128/updraft-rust) · [MIT 许可证](LICENSE)

<img src="docs/images/dry-run.png" width="470" alt="Updraft Python 版记录面板在演练模式下预览起草笔记的三个步骤。">

*演练模式中，记录面板展示一个示例请求。*

## 快速开始

按设备下载对应的安装包。[Python 版最新发布](https://github.com/Carl-Xiao128/updraft/releases/latest)

| 平台 | 安装包 | 启动 |
| --- | --- | --- |
| Apple 芯片 Mac | `Updraft-<版本>-macos-arm64.dmg` | 把 **Updraft** 拖到「应用程序」后打开。 |
| Windows x64 | `Updraft-<版本>-windows-x64.zip` | 解压后打开 `Updraft.exe`。 |

发布包未经签名。如果 macOS 拦截了你已经核实且信任的应用，可按 Apple 的说明打开。[Apple 支持](https://support.apple.com/zh-cn/102445)

配置模型之前，可以用演示模型试一条即时指令。演练模式会展示计划中的滚动操作，鼠标和键盘由你控制。

**macOS**

```bash
/Applications/Updraft.app/Contents/MacOS/Updraft run "scroll down" --mode dry-run --provider demo
```

**Windows**（先进入解压后的应用目录）

```powershell
.\updraft-cli.exe run "scroll down" --mode dry-run --provider demo
```

## 配置语音和模型

从菜单栏或系统托盘打开 **设置（密钥与权限）**。为 Live 选择 OpenAI 或 Gemini，并授予设置窗口列出的权限。在 macOS 上，修改权限后可点击 **重启 Updraft**。[macOS 设置和权限](docs/MACOS.md)

<img src="docs/images/setup.png" width="600" alt="Updraft Python 版设置窗口显示 OpenAI、Google 服务选项、空白密钥输入框和 macOS 权限。">

*演示设置窗口中的权限列表与空白密钥输入框。*

| 场景 | 操作方式 |
| --- | --- |
| 按住说话 | Windows 按住 **右 Ctrl**，macOS 按住 **右 Option**。Updraft 使用 faster-whisper 在本机转写。 |
| 输入请求 | 按 **F9**。滚动等即时指令可以跳过规划模型。 |
| Live 语音 | 在菜单中启用 **Live**，选择 OpenAI 或 Gemini，再选择持续监听或按住说话。也可以启用语音回复。 |
| 较长任务 | 可选择 Claude Code、Anthropic 或 OpenAI 作为规划模型。命令行还支持 OpenRouter、Ollama 和兼容 OpenAI 的端点。 |
| 停止 | **连按两次 Esc**，或移动鼠标、敲键盘接管。 |

**代操作**执行获准的步骤，**演练**展示计划，**引导**说明操作方法并在屏幕上标出位置。[模型与设置参考](docs/USAGE.zh-CN.md)

## 通过 MCP 使用桌面工具

如果从源码安装，可以把虚拟环境中的 Python 注册到 Claude Code。将下面的示例路径替换成你的项目绝对路径。

```bash
claude mcp add --scope user updraft -- /absolute/path/updraft/.venv/bin/python -m updraft.mcp_server
```

Windows 上，在 `--` 后使用 `C:\path\to\updraft\.venv\Scripts\python.exe -X utf8 -m updraft.mcp_server`。

先用 `look` 查看当前窗口的文字和编号控件，再用 `read_text` 读取字段或文档。执行 `click` 等操作时，可用 `expect` 检查操作后的界面内容。MCP 操作经过同一套安全检查。[MCP 工具参考](docs/USAGE.zh-CN.md#在-claude-code-里用)

## 屏幕、麦克风与操作权限

- 按住说话的录音在本机转写。规划请求可能包含请求文字、当前窗口内容及截图。首次向托管规划模型分享截图前，Updraft 会征得同意。
- Live 可以把麦克风音频、截图和可见控件信息发送给选定的服务。用 **Live 监听方式**选择发送麦克风音频的时机。
- 安全检查覆盖每条指令，默认会对有风险的操作请求确认，并阻止访问密码字段。记录面板和本地历史可用于回看操作。
- 配置和历史默认存放在 `~/.updraft`。密钥可存入系统凭据库，也可通过 [`.env.example`](.env.example) 列出的环境变量提供。[安全与数据说明](docs/USAGE.zh-CN.md#安全)

## 从源码安装

使用 **Python 3.11 或更新版本**。克隆仓库后，按系统运行对应命令。

```bash
git clone https://github.com/Carl-Xiao128/updraft.git
cd updraft
```

**macOS**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m updraft doctor --ask
.venv/bin/python -m updraft
```

**Windows**

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\updraft-cli.cmd doctor
.\Updraft.cmd
```

Windows 的 NVIDIA 用户可用 `".[dev,gpu]"` 安装语音识别加速组件。Windows 11 的按住说话和 macOS 的 OpenAI Live 已在真实桌面验证。Windows Live 及 Windows 发布包仍待实机验证。[开发与测试状态](docs/DEVELOPMENT.md)

## 开发

macOS 运行 `.venv/bin/python -m pytest tests -q`，Windows 运行 `.venv\Scripts\python.exe -m pytest tests -q`。单元测试使用模拟桌面和本地测试服务。报告问题时请附上操作系统、构建版本和复现步骤。[架构](docs/ARCHITECTURE.md) · [构建与发布](docs/DEVELOPMENT.md) · [提交问题](https://github.com/Carl-Xiao128/updraft/issues)

## 许可证与致谢

Updraft 源代码采用 [MIT 许可证](LICENSE)。依赖项遵循各自的许可证。[Qt for Python 许可证](https://doc.qt.io/qtforpython-6/licenses.html)

Updraft 的灵感来自 OpenAI Skydive 和 [Freefall](https://github.com/walidboulanouar/freefall)。

[GitHub 分享图](docs/images/social-preview.png)
