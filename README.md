<p align="center">
  <img src="docs/assets/overview.svg" width="100%" alt="Codex Model Monitor。示例中三次请求都选择 Model A，服务端依次回报 A、B、A。">
</p>

<div align="center">

**在 Codex 里按 <kbd>⌥</kbd> + <kbd>M</kbd>，核对每次请求选了什么、发了什么、服务端回报了什么。**

[**下载 ZIP**](https://github.com/San-Y108/codex-model-monitor/archive/refs/heads/main.zip)　·　[安装到 Mac](#install)　·　[读懂结果](#read)　·　[数据与隐私](#privacy)　·　[English](#english)

</div>

一次回答可能先读文件、再跑测试、最后写出结论。如果三次请求都选择 A，服务端依次回报 A、B、A，只看最后一条就会漏掉中间的 B。**输入框旁显示最新请求，右栏保留整轮记录。** 子代理沿分支单独查看，后台任务另列。

> [!IMPORTANT]
> **先看兼容性。** 实时面板目前适配 Apple Silicon Mac 上构建号为 **46709** 的 Codex 桌面应用。其他版本可以先试离线演示。工具能核对服务端声明，无法验证隐藏权重、实际算力上限或回答质量。

<a id="try"></a>
## 先试一下，双击即可

1. [下载源码压缩包](https://github.com/San-Y108/codex-model-monitor/archive/refs/heads/main.zip)，解压后双击根目录的 **`demo.html`**。演示只使用模拟数据，不读本机对话。
2. 点击 **本轮检测**，找到第 2 条回报。对比上方的「最新请求」，看中途切换如何保留下来。
3. 选择 **代码审查** 分支，点击「所属主对话」返回。切到「文档整理」，再看缺少回报时的状态。

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/badge-dark.png">
    <img src="docs/assets/badge-light.png" width="455" alt="模拟的输入框标签。主对话和三个子代理分别显示型号与状态。">
  </picture>
  <br><sub>输入框旁的简版标签。活动分支完成后自动收起，仍可在右栏回看。</sub>
</p>

<table>
<tr><th width="50%">主对话 · 找到中途变化</th><th width="50%">子代理 · 核对所属主轮</th></tr>
<tr>
<td align="center" valign="top"><img width="322" src="docs/assets/conversation.png" alt="浅色面板，最新请求为 A，本轮第 2 条曾回报较低档型号 B。"></td>
<td align="center" valign="top"><img width="322" src="docs/assets/subagent.png" alt="深色面板，单独查看代码审查子代理的请求与回报。"></td>
</tr>
</table>

全部截图都来自模拟数据。[查看推理与上下文面板](docs/assets/resources.png) · [了解四项开源集成](docs/integrations.md)

<a id="install"></a>
## 安装到 Mac

需要 **Apple Silicon、Xcode Command Line Tools、Homebrew Python 3.11+**，以及已产生本地对话记录的默认 `~/.codex` 目录。安装器仅支持全新安装，会保留已有的 `~/.codex/model-guard`。

### 1　确认桌面版本

在终端运行以下命令。前三项应分别显示 `com.openai.codex`、`46709` 和 Python 3.11 或更高版本。最后一项应返回开发工具路径。

```sh
plutil -extract CFBundleIdentifier raw /Applications/ChatGPT.app/Contents/Info.plist
plutil -extract CFBundleVersion raw /Applications/ChatGPT.app/Contents/Info.plist
/opt/homebrew/bin/python3 --version
xcode-select -p
```

### 2　启动本地面板

已下载 ZIP 的用户，在解压后的目录打开终端，跳过前两行。建议先阅读[安装器](tools/manage.py)和[权限说明](docs/install.md)。

```sh
git clone https://github.com/San-Y108/codex-model-monitor.git
cd codex-model-monitor
make test
make install
make start
make status
```

回到 Codex，打开一条本地对话，按 **⌥M**。如果有重名对话，或没有授予辅助功能权限，从列表中选择即可。换对话后再按一次。此时可以查看已有轮次、分支和本地计量。

### 3　按需接入服务端回报

> [!NOTE]
> 增强诊断默认关闭。它为当前 macOS 图形登录会话设置 `CODEX_CLI_PATH`，其他读取此变量的新进程也可能继承该设置。请先阅读[接入范围、日志影响与回退](docs/install.md#diagnostics)。

```sh
make enable
make status
```

保存工作后，等方便时用 **⌘Q** 完全退出 Codex，再从原图标打开。正常使用后按 **⌥M → 本轮检测**。看到「WebSocket 已收到事件」或「SSE 已收到事件」后，还要看**已配对数量**，才能知道这轮有没有取得服务端型号。

重新登录 macOS 后需要再次执行 `make start`，按需执行 `make enable`。如需记录发送尝试、重试和压缩归属，可[选装事件钩子](docs/install.md#hooks)。安装器不会自动修改 Codex 配置。

<a id="read"></a>
## 如何判断一次变化

先看**所属主轮**，再看**客户端请求**和**完成响应**。每轮独立取当时的选择。子代理按发起它的主轮核对，后续手动换模不改变旧轮的判断。

| 面板显示 | 可以确认什么 |
| --- | --- |
| **已配对 2 / 3** | 三条可归属计量中，两条有匹配的完成响应型号。剩余一条未知。 |
| **未回报 / 用途未核实** | 缺少有效回报，或暂时无法排除压缩请求。展开对应行查看原因。 |
| **分支设置不同** | 子代理与所属主轮的本地型号或推理档位不同。 |
| **名称一致 · 降级未知** | 客户端请求与服务端声明同名。底层引擎和计算预算仍未知。 |
| **型号不同 · 降级未知** | 名称有差异，现有证据不足以判断能力方向。 |
| **降智到 B** | 完成响应声明 B，本机目录明确把所选型号列为最高能力档、B 列为适用于较简单任务的型号。若发送前已经换名，详情会注明。 |
| **回报推理档较低** | 同型号、可比的推理档回报低于该分支设置。实际消耗和内部上限分开看。 |

### 同名时还能查什么？

- **模型变化。** 如果服务端明确给出 `model_changed`，并且能核实对应的历史响应，面板会提示变化。诊断返回 `unavailable` 时保留未知。
- **推理条件。** 「推理与上下文」展示可见的执行模式、推理用量、历史压缩、输出上限和中止原因。单次用量为零、回答变快、文风改变都不会直接触发降级判定。
- **离线指纹。** 已安装的面板可用 ModelTrace 对三份已有的指定数字题回答做本机比对。评分只适用于那些样本，不能反推另一条聊天的模型。普通监控不发测试题。

[逐条判定规则与官方资料](docs/evidence.md) · [开源组件、版本与许可](docs/integrations.md) · [文风检测的误报与漏检实验](research/README.md)

<a id="privacy"></a>
## 数据与隐私

面板只监听 `127.0.0.1`。快捷键与配套技能使用一次性入口。监控不需要额外 API Key，不会给对话添加提示词、切换模型、重发请求或中断任务。

工具会在本机读取对话标题、轮次和必要的消息内容。增强诊断处理的原始事件可能短暂包含正文，写入监控数据库的内容限于选定的诊断字段与本机代号。**不要上传监控目录、面板链接、原始日志或未经遮挡的真实截图。**

| 操作 | 命令 |
| --- | --- |
| 查看状态 | `make status` |
| 撤销后续启动的增强诊断 | `make disable` |
| 停用面板、快捷键及标签 | `make stop` |
| 停用后归档安装目录，保留私有备份 | `make archive` |

已经接入的进程会运行到应用正常退出。手工添加的钩子须单独移除。[数据位置、保留期限和卸载步骤](docs/install.md#privacy)

<details>
<summary><strong>开发与验证</strong></summary>

| 命令 | 用途 |
| --- | --- |
| `make test` | 用临时数据库和模拟流验证归属、回报合并、异常判断与打包 |
| `make build` | 在 macOS 编译原生组件，不安装或接管现有客户端 |
| `make demo` | 从当前面板生成 `build/demo.html`。发布前执行 `cp build/demo.html demo.html` 同步随包演示 |
| `make test-ui` | 核对面板、快捷键、一次性授权、离线演示和页面网络请求 |

[开发环境](docs/install.md#verify) · [采集器](runtime/desktop/desktop_observe.py) · [响应配对](runtime/evidence.py) · [本轮检测](runtime/passive.py) · [界面](runtime/inside)

</details>

<a id="english"></a>
## English

**Codex Model Monitor** is an independent local diagnostic tool for macOS. Press **Option + M** in Codex to compare the selected model, client requests and server-reported names across a turn and its subagents. Matching names cannot certify model weights or hidden compute budgets.

[Download the ZIP](https://github.com/San-Y108/codex-model-monitor/archive/refs/heads/main.zip), extract it and open **`demo.html`** in a browser for an offline tour with synthetic data. Live integration currently targets **Apple Silicon, desktop build 46709**. Review the [installation and rollback guide](docs/install.md) before enabling diagnostics.
