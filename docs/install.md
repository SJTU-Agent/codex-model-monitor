# 安装、权限和回退

[返回首页](../README.md) · [判定依据](evidence.md) · [公开数据实验](../research/README.md)

## 双击安装包

解压 `CodexModelMonitor-macOS-arm64.zip`，打开 **CodexModelMonitor.app**，选择安装并启用诊断，或仅安装面板。保留这个应用，重新登录后双击它可以再次启动或停止监控。重复打开只管理本安装器建立的目录，不更新程序。独立安装和源码安装均保留原状。安装器不会自动注册事件钩子或修改应用包。

安装器需要 macOS 13 或以上、Apple Silicon 和默认的本地 Codex 数据目录。首次使用不需要 Homebrew、Xcode 或额外 API 密钥。本地签名不含 Apple 开发者身份，未经公证。请核对来源和随包 SHA-256，遵循 [Apple 的应用安全提示](https://support.apple.com/zh-cn/102445)。如有疑虑，使用下方源码流程。

### 如何确认版本兼容

| 检查 | 结果 |
| --- | --- |
| 桌面应用与本地记录 | 核对应用标识和主程序，按数字选最新的 `state_*.sqlite` 和 `thread_history_*.sqlite`，只读检查会话、分支和轮次的必要列。缺失时停止安装，不回读旧库 |
| 可选诊断 | 检查内置 CLI 的文件布局、参数和 WS 或 SSE 日志标识。缺少接口时面板仍可用。启动时只接入已识别的调用方和参数组合 |
| 实际回报 | 正常退出并重新打开 Codex，完成一轮新对话，再按 **⌥ M → 本轮检测**。只有已配对的响应才能说明相应请求的服务端回报 |

构建号 46709 仅用于启用该版本特有的工具工作目录和 Git 集成补偿。其他版本保留原参数。静态检查通过仍可能遇到启动路径、事件格式或服务器字段变化。若更新后启动异常，请先在安装器中停止监控，再从原图标启动 Codex。

## 源码安装要求

如果你只想看面板，运行 `make demo`，用浏览器打开 `build/demo.html`。下面的安装步骤仅用于接入 Mac 上已有的 Codex 对话。

| 检查项 | 本版要求 |
| --- | --- |
| 系统 | Apple Silicon macOS，已安装 Xcode Command Line Tools |
| Python | Homebrew Python 3.11+，存在 `/opt/homebrew/bin/python3` |
| 桌面应用 | `/Applications/ChatGPT.app`，标识 `com.openai.codex`，主程序 `ChatGPT` |
| 本地数据 | 使用默认的 `~/.codex` 目录，已产生本地对话记录 |
| 目录 | `~/.codex/model-guard` 尚不存在。安装器不会合并或覆盖旧版本 |

```sh
xcode-select -p
/opt/homebrew/bin/python3 --version
plutil -extract CFBundleIdentifier raw /Applications/ChatGPT.app/Contents/Info.plist
plutil -extract CFBundleVersion raw /Applications/ChatGPT.app/Contents/Info.plist
```

构建号便于报告问题，不需要与开发机一致。

## 第一步，安装本地面板

在仓库目录以自己的普通用户身份执行。建议先检查 [安装脚本](../tools/manage.py) 和 [启动适配器](../auto/entry.m)。

```sh
make test
make install
make start
make status
```

- `make install` 在新目录编译并本地签名三个原生小程序，为响应配对和面板授权各生成一个随机密钥。不会自动启动客户端、编辑 `config.toml`、增加系统登录项或申请管理权限。
- `make start` 将本机回环监听器加载到当前图形登录会话，启动快捷键助手，并尝试显示输入框旁的小标签。面板服务由本机请求唤醒，空闲后自行退出。
- 当 Codex 在前台时按 **Option + M**。如果没有唯一的对话匹配结果，面板会让你选择。快捷键仅在目标应用位于前台时注册。切换到其他对话后再次按键即可重新定位。
- 输入框旁的小标签是可穿透点击的原生窗口。它依靠 macOS 辅助功能识别窗口标题和输入框的位置。未授权时，可在「系统设置 → 隐私与安全性 → 辅助功能」检查 `compact/ComposerBadge` 和 `hotkey/MonitorKey`。只向自己检查、编译的程序授权。权限不足时可以使用对话选择列表。
- 如果助手显示 `no-host`，等桌面应用正常运行后再执行 `make start`。`background` 表示应用不在前台。`pointer` 表示鼠标靠近时标签暂时隐藏。`no-unique-match` 表示无法唯一匹配标题。

本机功能依赖历史数据库。云端对话、临时会话、尚未产生历史的空白对话、已归档的会话和其他机器的运行记录都可能不可见。

<a id="hooks"></a>
## 第二步，可选的发送与重试记录

不安装钩子时，面板仍能读取本机已有的轮次和计量记录。双击安装的用户如手工配置下方钩子，请将示例中的 `/opt/homebrew/bin/python3` 换成 `"$HOME/.codex/model-guard/python/bin/python3"`。要区分发送尝试、重试和子代理启动，可在看过 [guard.py](../runtime/guard.py) 后使用下列事件。

以下片段适用于用户层采用 TOML 且没有这些重复定义的情况。先检查现有的 `~/.codex/hooks.json`、`~/.codex/config.toml` 与项目钩子。保留自己的设置，只合并缺少的项。

```toml
[[hooks.PreModelRequest]]
[[hooks.PreModelRequest.hooks]]
type = "command"
command = '/opt/homebrew/bin/python3 -I -S -B "$HOME/.codex/model-guard/guard.py"'
timeout = 5

[[hooks.SubagentStart]]
[[hooks.SubagentStart.hooks]]
type = "command"
command = '/opt/homebrew/bin/python3 -I -S -B "$HOME/.codex/model-guard/guard.py"'
timeout = 5
```

按 [Codex 钩子说明](https://learn.chatgpt.com/docs/hooks) 在 CLI 里使用 `/hooks` 检查并信任你已审阅的定义。避免在多个位置重复注册。钩子进程有启动开销，不执行模型请求，也不向对话输出任何指令。它记录的型号属于客户端。代码能处理可选的 `PostModelRequest`，示例没有启用它，部分失败尝试可能无法和响应配对。

长对话如果经常出现「用途未核实」，可在支持该事件的客户端选装异步结束记录。它用 [PostModelRequest 的响应编号与请求种类](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/hooks/src/events/model_request.rs) 区分采样和压缩。这里的型号沿用[请求侧信息](https://github.com/openai/codex/blob/rust-v0.179.0/codex-rs/core/src/hook_runtime/sampling.rs#L79-L111)，不能代替服务端完成事件。它无法补回旧请求的编号。安装器不改动现有钩子或信任设置。

```toml
[[hooks.PostModelRequest]]
[[hooks.PostModelRequest.hooks]]
type = "command"
command = '/opt/homebrew/bin/python3 -I -S -B "$HOME/.codex/model-guard/guard.py"'
timeout = 5
async = true
```

<a id="diagnostics"></a>
## 第三步，可选的服务端响应诊断

启用前先了解影响范围。程序为当前 macOS 图形登录会话设置 `CODEX_CLI_PATH`。同一用户随后打开的其他程序也可能继承这个变量。已有不同的路径覆盖时会拒绝启用。适配器会检查调用程序、应用标识、工作目录和参数，普通调用转交给应用自带的 CLI。

```sh
make enable
make status
```

等合适的时候用 **⌘Q** 完全退出应用，从原来的图标重新打开。无需重启电脑，也不用专用启动器。只关闭窗口不能让旧进程继承设置。重新登录 macOS 后，再运行 `make start`，按需要执行 `make enable`。

增强模式通过原有命令行进程的诊断输出观察 WebSocket / SSE 事件。保持原来的模型设置、服务地址和对话通道。它不安装证书，也不代理流量。诊断输出改为本机管道，拥塞时允许漏记，原有的部分错误日志可能不再出现。预检失败时尽量回到正常启动路径。

**如何验收**

1. 在原来的对话中按 **⌥M**，点诊断状态。「原图标已设置」只说明启动环境已登记。
2. 「等首个事件」代表采集器已有心跳。等下一次正常使用产生响应，无需专门发测试题。
3. 看到「WebSocket 已收到事件」或「SSE 已收到事件」后，检查这一轮的配对数。即使面板显示「实时」，它也可能只在刷新本机历史。
4. 展开一条已配对记录，检查回报来源。事件不含声明、前后冲突、任务用途不明时保留未知。已经结束的连接无法补抓。

> 代码与合成流经过测试。构建版本、账号和客户端诊断策略会影响实际可见字段。这里没有宣称任何线上配对率。

## 附加入口

用快捷键打开已安装的面板，点「本轮检测」可查看本地设置、响应配对和推理用量。点「回看设置与分支」只查询当前对话及其分支。点「离线指纹比对」可手动比对已有的数字测试回答。四个开源组件的本地版本和许可随安装程序一起复制，无需安装其他插件或连接外部服务。[集成说明](integrations.md)

习惯在对话中使用技能时，可将 [skills/model-monitor](../skills/model-monitor) 复制到个人技能目录的同名子目录。保留原有版本，确认环境支持 `open_in_codex` 后再使用。技能和快捷键共享一次性授权机制。升级时请同时更新技能中的脚本与说明。平时用快捷键即可。

<a id="privacy"></a>
## 隐私、停用和迁移

| 位置 | 作用 |
| --- | --- |
| `~/.codex/state_*.sqlite`、`thread_history_*.sqlite`、`logs_*.sqlite`、`sessions/` | 读取已有的会话归属、计量、日志和本地最终回答 |
| `~/.codex/.codex-global-state.sqlite`、`models_cache.json` | 快捷键核对窗口和本地会话的绑定，按型号目录中的明确角色说明比较档位 |
| `~/.codex/model-guard/monitor.sqlite` | 客户端事件、型号、时间和本机代号 |
| `~/.codex/model-guard/reports-v2.sqlite` | 可选响应诊断的有限字段与采集器状态 |
| `join.key`、`inside/private.json`、`hotkey/claims/` | 本机配对和访问凭据。不要上传、截图、复制到其他设备或贴到 Issue |

本地核对工具调用时只保留条目编号的本机代号，不将工具参数或结果写入监控库。新监控记录约保留三天，清理依赖新轮次或正在运行的采集器。原始诊断事件可能在内存中包含正文。行为特征在本机提取。工具不会把对话发给判题模型。原应用的历史、系统日志、浏览器存储和用户备份有独立的保留策略。快捷入口只允许使用一次，约一分钟失效，换取的只读面板会话最长 12 小时。

- `make disable` 撤销本次登录会话的原图标接入。已运行的诊断进程会持续到原应用正常退出。
- `make stop` 同时停用接入、快捷键、标签和本机面板服务。若手工注册了钩子，请单独移除本项目的定义。
- 要迁移或卸载，先执行 `make stop`，移除自己添加的钩子和可选技能，等应用完全退出后执行 `make archive`。它只归档由此安装器创建的目录，保留带时间标记的私有备份。确认新版本可用且不再需要历史记录后再自行清理备份。
- 对于此前独立安装的版本，管理脚本会拒绝接管。请按该安装版本的原有说明停用，避免留下指向缺失脚本的钩子。

<a id="verify"></a>
## 开发核验

```sh
make test
make build
make test-ui
```

`make test` 使用临时数据库和模拟事件。构建需要 macOS 的 Swift、Clang 与 codesign，产物放在 `build/`，不触发安装。面板集成测试需要 Node.js、能用 `require('playwright')` 解析的 Playwright 和安装在 `/Applications` 的 Google Chrome。测试使用独立的无头浏览器，只访问模拟页面或临时本机服务。

离线测试验证事件解析、配对、状态归属、界面与授权逻辑。它们不会登录真实账号，不会打开新的 Codex 桌面端，也不验证真实线上模型的身份。


### 生成双击安装包

在 Apple Silicon Mac 上运行 `make package`。首次构建下载固定版本的 [python-build-standalone](https://github.com/astral-sh/python-build-standalone/releases/tag/20261215) 和许可证，校验 SHA-256 后打包。输出目录为 `build/portable/`，仅分发 ZIP 和对应的 `.sha256`。应用包含三个本地编译的助手、白名单中的运行文件、Python 3.13 和第三方许可。每台机器的本地密钥和面板端口在安装时生成。
