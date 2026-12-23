<p align="center">
  <img src="docs/assets/overview.svg" width="100%" alt="Codex Model Monitor。示例中三次请求都选择 Model A，服务端依次回报 A、B、A。">
</p>

<p align="center">
  <a href="https://github.com/SJTU-Agent/codex-model-monitor/releases/latest/download/CodexModelMonitor-macOS-arm64.zip"><img src="docs/assets/download-mac.svg" width="320" alt="下载 macOS 版 · Apple Silicon"></a>
  <a href="https://github.com/SJTU-Agent/codex-model-monitor/releases/latest/download/CodexModelMonitor-Windows-x64.exe"><img src="docs/assets/download-windows.svg" width="320" alt="下载 Windows 版 · x64 EXE"></a>
  <br>
  <sub>macOS 13+ · Apple Silicon　｜　Windows 10 / 11 · x64　｜　均内置 Python，无需终端</sub>
  <br>
  <a href="https://github.com/SJTU-Agent/codex-model-monitor/releases/latest">版本说明与 SHA-256 校验</a> · <a href="#install">安装指南</a>
</p>

<div align="center">

**逐条核对模型选择、请求记录和服务端回报。Mac 按 ⌥ M，Windows 从开始菜单打开。**

[**下载源码 ZIP**](https://github.com/SJTU-Agent/codex-model-monitor/archive/refs/heads/main.zip)　·　[读懂结果](#read)　·　[数据与隐私](#privacy)　·　[English](#english)

</div>

一次回答可能先读文件、再跑测试、最后写出结论。如果三次请求都选择 A，服务端依次回报 A、B、A，只看最后一条就会漏掉中间的 B。**面板保留整轮记录，Mac 输入框旁还会显示最新请求。** 子代理沿分支单独查看，后台任务另列。

> [!IMPORTANT]
> **两个版本能看到什么？** Windows 读取已有的本机记录，Mac 可另行启用 WS/SSE 诊断。只有与请求配对的回报才能证明服务端声明了哪个模型。未回报时保留未知，无法验证隐藏权重、实际算力上限或回答质量。

<a id="try"></a>
## 先试一下，双击即可

1. [下载源码压缩包](https://github.com/SJTU-Agent/codex-model-monitor/archive/refs/heads/main.zip)，解压后双击根目录的 **`demo.html`**。演示只使用模拟数据，不读本机对话。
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
## 选择安装方式

| 平台 | 如何打开 | 可用数据 |
| --- | --- | --- |
| [Windows x64](#windows) | 桌面或开始菜单 → 默认浏览器 | 本机请求记录、子代理分支、已有日志中能配对的 WS/SSE 回报 |
| [Mac Apple Silicon](#mac) | Codex 前台按 ⌥ M | 本机记录、输入框标签、可选的增强诊断 |

<a id="windows"></a>
## 安装到 Windows

1. [下载 Windows x64 安装包](https://github.com/SJTU-Agent/codex-model-monitor/releases/latest/download/CodexModelMonitor-Windows-x64.exe)，双击 EXE 并点击 **Install**。安装器仅为当前用户安装，完成后在默认浏览器打开本机面板。
2. 选择要查看的对话。用「切换对话」查看其他会话，或点「跟随最近活动」。关闭页面后，服务约三分钟无请求即退出。再次使用时从桌面或开始菜单打开 **Codex Model Monitor**。
3. 在 Windows 设置的「应用」中选择 **Codex Model Monitor → 卸载**。卸载前先关闭面板并等待服务退出。

Windows 版需要本机 Codex 的 `state_*.sqlite`、`thread_history_*.sqlite` 和会话记录。默认读取 `%USERPROFILE%\.codex`，也支持指向本机绝对路径的 `CODEX_HOME`。缺少兼容数据表时会提示。仅在 WSL 中保存的会话不会自动导入。

**Windows 版未签名，系统可能提示未知发布者。** 请核对下载来源和 SHA-256。此版不修改 Codex 启动设置，不主动接入 WebSocket，不包含 Mac 的快捷键、悬浮标签和事件钩子。若本机日志没有逐请求回报，面板会显示「未回报」。安装与模拟数据测试在 Windows CI 中执行，尚未验证真实 Windows Codex 会话。

<a id="mac"></a>
## 安装到 Mac

实机验证过的 Mac 构建为 46709，其他版本按数据库和 CLI 能力检查。

### 双击安装 · 无需终端

在 Apple Silicon Mac（macOS 13+）上使用已安装到 `/Applications/ChatGPT.app` 的 Codex，先完成一次普通本地对话。

1. [下载安装包](https://github.com/SJTU-Agent/codex-model-monitor/releases/latest/download/CodexModelMonitor-macOS-arm64.zip)，解压 **`CodexModelMonitor-macOS-arm64.zip`**，双击 **CodexModelMonitor.app**。这个安装包内置 Python 和原生助手。页面顶部的源码 ZIP 用于开发与离线演示。
2. 点 **安装并启用诊断**，或者点 **仅安装面板**。安装器不会退出 Codex，也不会覆盖旧安装。
3. 在 Codex 中按 **⌥ M**。增强诊断需等下次正常启动 Codex 后才生效。完成一轮对话，查看「本轮检测」里的**已配对数量**。

安装包仅做本地签名，未经 Apple 公证。系统可能阻止首次打开。请先核验来源和校验值，详见[安装、权限与停用](docs/install.md)。重新登录后可以再次双击启动或停止。**诊断设置成功不代表已收到服务端回报。**

### 1　从源码安装前的准备

从源码构建需要 Xcode Command Line Tools 和 Homebrew Python 3.11+。默认目录为 `~/.codex`。面板使用本地会话数据库，增强诊断另行检查 CLI。如果数据库不兼容，请保留现有 Codex 版本，等待适配。

### 2　启动本地面板

已下载 ZIP 的用户，在解压后的目录打开终端，跳过前两行。建议先阅读[安装器](tools/manage.py)和[权限说明](docs/install.md)。

```sh
git clone https://github.com/SJTU-Agent/codex-model-monitor.git
cd codex-model-monitor
make test
make install
make start
make status
```

回到 Codex，打开一条本地对话，按 **⌥M**。如果有重名对话，或没有授予辅助功能权限，从列表中选择即可。换对话后再按一次。此时可以查看已有轮次、分支和本地计量。

### 3　按需接入服务端回报

> [!NOTE]
> 源码安装后增强诊断默认关闭。它为当前 macOS 图形登录会话设置 `CODEX_CLI_PATH`，其他读取此变量的新进程也可能继承该设置。请先阅读[接入范围、日志影响与回退](docs/install.md#diagnostics)。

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

| Mac 管理操作 | 命令 |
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
| `./windows/build.ps1` | 在 Windows 上用 Python 3 和 Inno Setup 6 构建 EXE。请在全新工作目录运行。构建流程见 [Windows CI](.github/workflows/windows.yml) |
| `make test` | 用临时数据库和模拟流验证归属、回报合并、异常判断与打包 |
| `make package` | 下载并校验固定版本的 Python 运行时，生成双击安装包与 SHA-256 校验文件 |
| `make build` | 在 macOS 编译原生组件，不安装或接管现有客户端 |
| `make demo` | 从当前面板生成 `build/demo.html`。发布前执行 `cp build/demo.html demo.html` 同步随包演示 |
| `make test-ui` | 核对面板、快捷键、一次性授权、离线演示和页面网络请求 |

[开发环境](docs/install.md#verify) · [采集器](runtime/desktop/desktop_observe.py) · [响应配对](runtime/evidence.py) · [本轮检测](runtime/passive.py) · [界面](runtime/inside)

</details>

<a id="english"></a>
## English

**Codex Model Monitor** is an independent local diagnostic tool for macOS and Windows. On Windows x64, open the local log viewer from the Start menu. It reads existing records without enabling capture. On macOS, press **Option + M** in Codex to compare the selected model, client requests and server-reported names across a turn and its subagents. Matching names cannot certify model weights or hidden compute budgets.

[Download the source ZIP](https://github.com/SJTU-Agent/codex-model-monitor/archive/refs/heads/main.zip), extract it and open **`demo.html`** in a browser for an offline tour with synthetic data. The Apple Silicon installer checks local capabilities. Build 46709 was tested on hardware. Other builds require verification with a paired response. Review the [installation and rollback guide](docs/install.md) before enabling diagnostics.
