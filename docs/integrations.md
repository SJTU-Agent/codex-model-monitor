# 四项开源集成与判定边界

[返回首页](../README.md) · [判定依据](evidence.md) · [安装与隐私](install.md)

在 Codex 对话里按 **⌥M → 本轮检测**。前三个组件随面板读取本机记录，第四个只在手动比对数字样本时运行。日常对话无需测试题。服务端没有披露的数据仍会标为未知。

## 使用与复核

| 想查什么 | 点哪里 | 可核对的内容 |
| --- | --- | --- |
| 当前回答有没有换型号 | 本轮检测 → 原响应核对 | 核对每条可归属记录。若第 2 条回报低档，第 3 条恢复，卡片保留第 2 条的提醒，最新请求仍显示第 3 条。 |
| 子代理有没有沿用本轮选择 | 本轮检测 → 回看设置与分支 | 找到主轮与子轮的型号或档位差异，点记录跳到当轮。用「所属主对话」回到原主轮。 |
| 同一档位是否变更了计算预算 | 本轮检测 → 推理预算，另见推理与上下文 | 可见已记录的推理用量、回报的较低推理档及明确的截止原因。只有用量时，无法倒推出服务端的分配上限。 |
| 已有的数字测试回答像哪个候选 | 本轮检测 → 离线指纹比对 | 用本机候选库比较三份特定测试回答。结论只适用于这些样本，不会改写本轮判定。 |

**如何理解 0 / N**　当前有 N 条可归属计量，没有一条能与有效的完成响应型号唯一配对。可先检查诊断连接。已有日志如果包含原始入站事件，面板也会尝试核对。只有发送记录时，仍然无法确认后端的声明。连接成功也不保证服务端一定提供型号、引擎或推理上限。

**为什么出现「待归属」**　长对话产生压缩请求后，如果没有对应的响应编号，面板会把无法排除压缩的记录单列。之前的计量仍可在「本轮检测」中看到，包括本地型号、有效回报数和本组推理用量。只有能唯一归到对话采样的记录才会触发判定。冲突的记录计入覆盖率分母，不能算作已配对。

## 代码、版本与许可

上游链接固定到本次集成使用的版本。原始 MIT 许可保留在 [runtime/licenses](../runtime/licenses)，随本机工具安装。

| 来源 | 采用的部分 | 本地改动 |
| --- | --- | --- |
| [is-gpt-nerfed · ff0d7c0c](https://github.com/kiyoakii/is-gpt-nerfed/blob/ff0d7c0c8fdc8713273b6570b1ada1838eaad84c/plugin/skills/is-gpt-nerfed/scripts/nerfed#L550-L677) · [许可](../runtime/licenses/is-gpt-nerfed.txt) | 轮次间的型号、推理档位、窗口与本地目录可见性检查 | [passive.py](../runtime/passive.py) 在同分支相邻轮次的边界内检查设置记录。分开标记有设置记录、未见记录和日志缺失，独立比较子轮与所属主轮。 |
| [codex-monitor · 8c74ca63](https://github.com/falyx6851-byte/codex-monitor/blob/8c74ca639c7e391bc000feec8377f3a6c55120ee/lib/session-parser.js#L41-L117) · [许可](../runtime/licenses/codex-monitor.txt) | 用量字段归一化，兼容嵌套字段 | 将字段读取移植到 Python。缺失值保留未知。按响应编号去重，有冲突的副本不累加。 |
| [codex-routing-detector · 250b0917](https://github.com/darkdarkcocoa/codex-routing-detector/blob/250b0917b22a3537514754e04669c9a3e1ca9741/codex_routing_detector.py#L219-L255) · [许可](../runtime/licenses/codex-routing-detector.txt) | WebSocket 帧解析、JSON 解码、带日期快照识别 | [trace_codec.py](../runtime/trace_codec.py) 限定来源和入站方向，支持结构化事件与 SSE。拒绝重复字段、额外载荷和模糊配对。没有启动独立的 Codex 测试进程。 |
| [ModelTrace · c7faf6b1](https://github.com/xqy2006/ModelTrace/blob/c7faf6b1e152a28a06702c094ec2b6bcf1de0fc0/codex-plugin/modeltrace-guard/scripts/fingerprint-core.mjs#L3449-L3530) · [参考库](https://github.com/xqy2006/ModelTrace/blob/c7faf6b1e152a28a06702c094ec2b6bcf1de0fc0/codex-plugin/modeltrace-guard/assets/unified_bank.json) · [许可](../runtime/licenses/modeltrace.txt) | 保留上游评分模块和 23 个型号的参考库 | [checks.js](../runtime/inside/checks.js) 按需加载本地文件，限定为三份有效且互不相同的回答。只展示评分器接受的候选。没有接入自动发题、复测、暂停或改派。 |

## 哪些信息能相互印证

1. **本轮基准**取该轮的 `turn_context`。子代理按主轮关系归属。选择发生变化时，旧轮保留旧设置。回看时最多读取 25 个会话节点、每个节点最近 64 轮，总计最多 128 轮。未能核对的范围在面板注明。
2. **客户端信息**包含钩子、用量和请求日志。只有会话与轮次编号都相符，才采用请求档位日志。同一请求可能重复出现，面板展示所见档位。Codex 的[用量记录定义](https://github.com/openai/codex/blob/57b32ed83238b3c8fdad56b4049dc4e7534ce341/codex-rs/protocol/src/protocol.rs#L2683-L2697)和[调用处](https://github.com/openai/codex/blob/57b32ed83238b3c8fdad56b4049dc4e7534ce341/codex-rs/core/src/session/turn.rs#L3499-L3551)可用于复核字段来源。三者一致仍不能独立验证服务端。
3. **服务端回报**要求原响应编号唯一配对，响应完成且没有冲突。预热、后台、压缩和用途不明的记录不能触发型号降级。只有本机目录能明确区分能力最高档与面向简单任务的目标型号时，才标「降智到某型号」。此标签反映已披露的产品档位。客户端在发送前就改变型号时，对应请求会单独说明。
4. **同名与同档**仍可能伴随配置变化。明确的改派、可比的较低推理档、引擎标识变化以及推理截止都可以单独呈现。响应速度、文风、推理 token 变少不能单独证明暗减预算。

## 离线指纹的使用限制

展开「查看样本对应的题目」。面板采用独立数字题，复用了原项目的评分函数，没有运行原项目的整套对话采样流程。每格粘贴一份按所示题目独立生成的 JSON 数组，每份含 320 个整数，每个整数在 1 至 355 之间。**单份回答内可以有重复数字，三份回答必须互不相同。** 不要粘贴聊天全文、身份证件或任何访问凭据。

点「在本机比对」时，面板从本机服务读取两个静态文件，在当前页面计算。工具不提交样本，不写进监控数据库。关闭比对页会清空输入框。若所属轮次已经切换、型号未收录或分数不足，面板会说明无法判断的原因。

库中型号、样本生成条件和训练任务都可能影响结果。候选名没有服务端签名，也无法说明另一次普通对话的后台身份。日常文本的负对照与漏检见[公开数据实验](../research/README.md)。

## 如何核验集成

`make test` 覆盖分支差异、计量去重、错误来源、冲突、迟到回报和中途切换等条件。`make test-ui` 验证历史跳转、指纹输入、候选判断和面板网络请求。测试只验证程序在已知输入下的行为，不提供真实服务上的检出率。

可用 `git hash-object` 对照两个未改动的上游文件。下面是此版本的 Git 对象标识。

| 文件 | Git blob |
| --- | --- |
| `runtime/inside/modeltrace-core.mjs` | `b805da6a1ec0885ccc1cb792a8fbb606dcd0ea85` |
| `runtime/inside/modeltrace-bank.json` | `5f5109f6f265f2278ba6eddd2b2e9822457429aa` |
