---
name: model-monitor
description: 按用户要求显示或关闭 Codex 输入框旁的简版模型标签，或在当前对话的右侧面板查看各轮请求模型、子代理和服务端回报。
---

# 模型监控

## 输入框旁的简版

当用户指定“简版”“输入框旁”或“小标签”时，只控制本机标签。按请求执行以下一条命令，无需打开右栏。

- 显示或恢复用 `/opt/homebrew/bin/python3 -I -B -S ~/.codex/model-guard/compact/control.py start`
- 隐藏或关闭用 `/opt/homebrew/bin/python3 -I -B -S ~/.codex/model-guard/compact/control.py stop`
- 查看状态用 `/opt/homebrew/bin/python3 -I -B -S ~/.codex/model-guard/compact/control.py status`

`shown-*` 表示正在显示。`background` 表示等待 Codex 回到前台。`pointer` 表示鼠标靠近时暂时隐藏。`no-unique-match` 或 `no-composer` 表示正在等待明确匹配。对于 `access-unavailable`，说明当前缺少已有的辅助功能访问权限，不更改权限。请求名和服务端回报同名也无法证明能力等级。

## 详细记录

用户要求打开详细监控或仅调用 `$model-monitor` 时，使用当前 Codex 窗口的 `open_in_codex`。借助当前会话的环境变量定位对话，保持现有模型和正常任务不变。无需另启客户端、代理或测试会话。

在一次 `functions.exec` 内构建并直接传递本机地址。地址含有效期约一分钟的一次性授权片段，避免单独运行脚本、回显地址或输出原始工具结果。

```js
const p=await tools.exec_command({cmd:"/opt/homebrew/bin/python3 -I -B -S ~/.codex/skills/model-monitor/scripts/target.py"});
const url=p.output.trim();
if(p.exit_code!==0 || !/^http:\/\/127\.0\.0\.1:\d+\/\?view=shortcut#hk\.[\w-]{43}$/.test(url)){
  text("监控入口暂不可用");
}else{
  const result=await tools.mcp__codex_app__open_in_codex({placement:"right",target:{type:"browser",url}});
  let state="";
  try{state=JSON.parse(result.content[0].text).status}catch{}
  text(["opened","queued","focused","already_open"].includes(state)?state:"未确认显示状态");
}
```

如返回 `queued`，告知用户回到同一窗口的这条对话时会尝试打开。请勿切换用户焦点或用外部窗口代替。只有逐条匹配的服务端回报才能用来描述该请求的服务端声明。客户端记录本身无法证明后端引擎身份。
