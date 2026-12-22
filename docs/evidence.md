# 型号相同，为什么体验仍可能不同？

[返回首页](../README.md) · [接入范围](install.md#diagnostics) · [指纹实验](../research/README.md)

用户可能观察到回答突然变短、忽略旧要求、停止检查，或同样任务的正确率下降。这些现象值得排查，但原因不唯一。这个面板先回答三个可以分开核对的问题。

1. **身份**。这次发送和完成响应各自声明了什么型号？两端是否有明确可比的档位？
2. **条件**。同一型号的推理档、历史可用范围、输出限制、工具设置发生过什么可见变化？
3. **结果**。响应是否完整？哪些测试没通过？后一个问题需要任务本身的标准，监控不会用文风代替正确率。

## 哪些机制有公开记录

资料分三类。产品公告和已合并代码可证实某项机制或特定历史事件。API 文档说明可能存在的字段，桌面端未必收到。社区报告提供排查方向，不能独立证明平台策略。

| 机制 | 公开资料 | 本机能验证什么 |
| --- | --- | --- |
| 同名模型的推理时间改变 | [ChatGPT 发布记录](https://help.openai.com/en/articles/6825453-chatgpt-release-notes) 在 2026 年 2 月 4 日披露了 GPT-5.2 Thinking 的 Standard、Light 调整，以及一次意外降低 Extended 思考时间后的恢复。 | 先核对声明的档位。即使档位相同，档位背后的秒数或预算变化仍可能不可见。历史案例不能推到当前 Codex。 |
| 单次推理深度、生成额度或结束条件变化 | [推理指南](https://developers.openai.com/api/docs/guides/reasoning) 说明推理与可见输出共用输出额度。[响应定义](https://github.com/openai/openai-python/blob/main/src/openai/types/responses/response.py#L61-L113) 区分未完成原因。 | 有回报时检查 `reasoning.effort`、`max_output_tokens` 和 `incomplete_details.reason`。单次推理计数为零不能证明整轮没思考。 |
| 历史压缩、上下文可用范围改变 | [压缩机制](https://developers.openai.com/api/docs/guides/compaction) 用压缩项接续较长对话。Codex [曾修复失败后留下部分摘要的问题](https://github.com/openai/codex/pull/53932)，也[调整过后台压缩的触发设置](https://github.com/openai/codex/pull/65473)。 | 本机可以观察声明的窗口和压缩完成事件。无法单凭次数或窗口推断某条约束已经丢失。 |
| 先前的推理项没进入下一次请求 | [推理上下文定义](https://github.com/openai/openai-python/blob/main/src/openai/types/shared/reasoning.py#L32-L70) 区分本轮与跨轮复用。Codex 的[异步压缩变更](https://github.com/openai/codex/pull/68315)显示本地保存的部分旧推理项可以从后续请求省略。 | 若响应附带 `input_transformations`，展示被移除的原因。它只描述推理项，不能证明某条用户消息被删除。 |
| 工具集合、输入、详略、格式或服务层级变化 | [缓存诊断表](https://developers.openai.com/api/docs/guides/prompt-caching/diagnostics) 列出多种比较原因。[速度说明](https://learn.chatgpt.com/docs/agent-configuration/speed)明确同一型号可以采用不同速度。 | 若有明确的诊断差异，标注原因和可核实的比较对象。速度快、价格低、缓存未命中都不能单独说明降级。 |
| 父子分支的设置不同 | [子代理配置](https://learn.chatgpt.com/docs/agent-configuration/subagents)允许单独配置角色。客户端也可能为其他类型的任务使用独立配置。 | 以发起该分支的主轮为型号参照，同时保留子分支自己的推理设置。后台任务和用户回答分开。 |
| 同一产品更新了训练或行为策略 | OpenAI 在[关于迎合行为的复盘](https://openai.com/index/expanding-on-sycophancy/)中解释过奖励信号的组合如何让模型行为变差。 | 配置标识变动可作排查线索。权重、系统指令、奖励和真实硬件没有可核实的逐请求明细。 |
| 量化、其他后端或算力策略有变化 | [模型替代研究](https://arxiv.org/abs/2504.04715)把部分可能改变输出分布的实现作为研究对象。 | 尚无依据从一次日常回答辨认精度、权重或计算量。论文提出可测试的假设，不能据此认定某服务实际采用了这些手段。 |

**关于 Codex 的社区线索。** [Issue 32724](https://github.com/openai/codex/issues/32724) 讨论了推理预算实验并指向一条公开发言。[Issue 51187](https://github.com/openai/codex/issues/51187) 引述上下文管理实验曾引起提前结束或回复旧消息。这里按二手材料处理，未独立核验原帖。两项讨论均不足以证明某一账号被定向降级。

## 怎样把证据归到正确的请求

| 环节 | 实现 | 避免的误判 |
| --- | --- | --- |
| 找到轮次 | 用会话、轮次和父子关系读取 `turn_context`。主轮一旦改变选择，各轮仍用自己的记录。 | 不把今天的菜单选择套到昨天的回答上。菜单本身没有被录屏或单独审计。 |
| 找到发送 | 结合可选钩子、发送记录和 `token_usage_record`。一轮可包含多次调用。 | 发送成功、记录了 token、某个型号出现在账号统计中，都不能代替响应声明。 |
| 找到回报 | 从可选诊断流或已有本机入站日志解析带编号的事件。仅在 `response.completed` 且状态为 `completed` 时接受有效的响应体或响应内头部型号。客户端和响应以相同编号的本机代号配对。 | 不按时间最近、当前窗口、输出风格或上一条成功记录补全。跨采集进程重复、声明矛盾或用途不明时保留未知。 |
| 区分工具调用和压缩 | 遇到缺少回执的压缩尝试时，检查完成响应中工具条目的类型和编号是否与本轮本地采样唯一吻合。忽略客户端自行添加、重复或来源不明的条目。 | 无法区分时把用量列入「用途未核实的计量」，不拿它判定降级。已确认为压缩的记录仍单独处理。 |
| 归属最终回答 | 只有完成事件内的消息编号与本机最终回答编号唯一吻合，才标出对应条目。 | 最后一次网络请求可能是后台整理。无法配对时只展示逐条记录。 |
| 判断档位 | 对照本机型号目录中的明确角色描述，选择为最高能力档、目标被列为面向较简单任务时才标「降智到 B」。 | 不按数字、后缀、速度、价格猜排序。若发送前已经换名，不能归因给服务端。没有方向证据时只显示不同或未知。 |

实现可从 [事件提取](../runtime/desktop/desktop_observe.py)、[配对和判断](../runtime/evidence.py)、[对话归属](../runtime/inside/reader.py) 和 [诊断统计](../runtime/inside/diagnosis.py) 顺序阅读。配对覆盖率只描述能看见的记录。未收到相应事件、缺少回报与得到相同声明是三种不同情况。

### 同名时，哪种证据最有用？

- **可核对的模型变化**。若缓存诊断明确给出 `cache_miss / model_changed`，且有实际的 `comparison_response_id`，监控再检查基线是否更早、属于同分支和同一采集进程、两次选择与请求及回报名相同、两次均已完成。符合才显示「服务端报告模型变化 · 降级未知」。未核实基线时只作备注。普通的 `previous_response_id` 代表对话衔接，不能代替比较对象。监控不会为取得诊断重写请求。
- **可核对的设置差异**。仅在同名同分支且设置明确时比较常规推理档位。遇到特殊运行模式只展示原值。对同轮相邻可比响应核对执行模式、先前推理项范围、推理档和输出上限。字段冲突时取消参数比较。
- **标识有变化**。只在明确限定到单条响应、覆盖完整、一次引擎调用且仅有一个引擎标识时采用引擎字段。引擎标识与配置指纹只在同轮、同一次采集、相邻同名记录均可归属时比较。中间有缺口就中断比较。两类标识均无可靠的公开型号对照表。
- **结束条件明确**。只将 `response.incomplete` 与对应状态中明确给出的原因解释为达到上限、推理截止、过滤或收到追加指令。找不到响应计量时只进入本次诊断的全局汇总。一次响应中止后，整轮仍可能继续完成。

即使所有字段都没变，隐藏预算或权重仍可能不同。若两个后端给出的可见记录完全一样，读取这些记录的本地工具无法逐次区分它们。重启也无法凭空产生缺失的字段。

## 看过哪些项目，采用了什么

已集成的四个项目、版本、原始许可和本地修改见[集成说明](integrations.md)。下表还列出评估过的其他方案。

| 项目或论文 | 做法 | 本项目的处理 |
| --- | --- | --- |
| [is-gpt-nerfed 的检查代码](https://github.com/kiyoakii/is-gpt-nerfed/blob/ff0d7c0c8fdc8713273b6570b1ada1838eaad84c/plugin/skills/is-gpt-nerfed/scripts/nerfed#L620-L672) | 本地对比型号、推理档和窗口，另有主动分叉探测 | 移植本地比较，增加分支、轮次、设置和响应配对限制。没有自动分叉或定时探测。 |
| [codex-monitor](https://github.com/falyx6851-byte/codex-monitor) · [codex-routing-detector](https://github.com/darkdarkcocoa/codex-routing-detector) | 解析本地用量或观察 CLI 的服务端响应 | 移植用量解析，复用入站解析和快照识别。将发送证据与完成回报分栏。 |
| [CodexDowngradedMonitor](https://github.com/mmdnaihuangbao/CodexDowngradedMonitor) | 多来源结合，含 Windows 进程内存扫描 | 只借鉴证据可能晚到的思路。此工具不扫描桌面应用内存。 |
| [codex_state_monitor](https://github.com/YueDongSun/codex_state_monitor) | 将特定响应头的长度用作启发式信号 | [Codex 的实现说明](https://github.com/openai/codex/pull/9332)涉及轮次路由状态。缺乏稳定的长度到能力映射，不采用。 |
| [ModelTrace](https://github.com/xqy2006/ModelTrace) · [llm-fingerprint-detector](https://github.com/ToseaAI/llm-fingerprint-detector) · [Dubias](https://github.com/Ikaleio/dubias) | 比较特定探测题的回答分布与候选库 | 集成 ModelTrace 的离线评分和参考库。即使归类成功，最接近的候选仍可能错。无法回溯刚才那条请求。 |
| [codex-juice-eval](https://github.com/Leeiio/codex-juice-eval) · [codex-candy-eval](https://github.com/haowang02/codex-candy-eval) | 模型自报或固定能力题 | 自报数值没有独立验证，单题错误有多种成因。这些结果都不触发降级。 |
| [SWAP](https://arxiv.org/abs/2611.35912) · [CoIn](https://aclanthology.org/2026.findings-emnlp.363/) | 受控的多次比较或有额外验证条件的推理审计 | 研究条件与普通被动对话不同。可帮助设计对照，不能充当本次响应的证书。 |

网上还有用固定推理计数峰值辨认档位的[特定版本报告](https://github.com/openai/codex/issues/30364)。未经跨版本、任务和已知设置的验证，固定阈值很容易把普通工具调用当成性能问题。项目展示原始用量和缺失数，不套用这些阈值。

## 如何复核一次异常

1. 看主轮、分支和请求序号。先确认出现问题的是最终回答、工具采样还是独立任务。
2. 看是否有有效回报，尤其注意同轮中途变化后又恢复的情况。
3. 看「推理与上下文」和对应行的参数。压缩、工具变化、推理项移除、达到上限可能同时存在。时间相邻不代表因果关系。
4. 如果只有文风或速度变化，记录可复现的任务错误，例如原先通过的测试、遗漏的约束或没完成的步骤。没有独立标签时继续保留未知。

[公开数据实验](../research/README.md)列出了两种被动文风规则的样本、负对照与漏检结果。发布版不根据这些分数给模型命名或判定降级。
