import AppKit

func invoke(_ url: URL, _ args: [String]) throws -> (Int32, String) {
    let task = Process(), pipe = Pipe()
    task.executableURL = url
    task.arguments = args
    task.standardInput = FileHandle.nullDevice
    task.standardOutput = pipe
    task.standardError = pipe
    try task.run()
    let data = pipe.fileHandleForReading.readDataToEndOfFile()
    task.waitUntilExit()
    return (task.terminationStatus, String(decoding: data, as: UTF8.self))
}

func perform(_ mode: String) throws -> (Int32, String) {
    let fm = FileManager.default
    let temp = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
    try fm.createDirectory(at: temp, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
    defer { try? fm.removeItem(at: temp) }
    guard let file = Bundle.main.url(forResource: "payload", withExtension: "tar.gz") else {
        return (1, "安装包不完整，请重新下载。")
    }
    let unpack = try invoke(URL(fileURLWithPath: "/usr/bin/tar"), ["-xzf", file.path, "-C", temp.path])
    if unpack.0 != 0 { return unpack }
    return try invoke(temp.appendingPathComponent("python/bin/python3"),
                      ["-ISB", temp.appendingPathComponent("tools/portable.py").path, mode])
}

if CommandLine.arguments.contains("--self-test") {
    let result = try perform("check")
    print(result.1)
    exit(result.0)
}

let app = NSApplication.shared
app.setActivationPolicy(.regular)
app.activate(ignoringOtherApps: true)
let alert = NSAlert()
let installed = FileManager.default.fileExists(atPath: NSHomeDirectory() + "/.codex/model-guard")
alert.messageText = "Codex Model Monitor"
alert.informativeText = """
在本机读取 Codex 对话记录，按 ⌥ M 查看模型回报。安装位置为 ~/.codex/model-guard，保留已有安装。

诊断会为当前登录会话设置 CODEX_CLI_PATH，下次启动 Codex 时读取本地诊断流。不会重启 Codex。仅启动面板会保留已有诊断设置。
"""
alert.addButton(withTitle: installed ? "启动并启用诊断" : "安装并启用诊断")
alert.addButton(withTitle: installed ? "仅启动面板" : "仅安装面板")
alert.addButton(withTitle: "取消")
if installed { alert.addButton(withTitle: "停止监控") }
let choice = alert.runModal().rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
guard [0,1,3].contains(choice) else { exit(0) }
let mode = ["enable","basic","","stop"][choice]
let progress = NSAlert()
progress.messageText = "正在检查本机环境…"
progress.informativeText = "请稍候，完成后会显示操作结果。"
progress.addButton(withTitle: "处理中").isEnabled = false
progress.window.center()
progress.window.makeKeyAndOrderFront(nil)
DispatchQueue.global().async {
    let result: (Int32,String)
    do { result = try perform(mode) } catch { result = (1,error.localizedDescription) }
    DispatchQueue.main.async {
        progress.window.orderOut(nil)
        let finish = NSAlert()
        finish.messageText = result.0 == 0 ? "操作完成" : "操作未完成"
        finish.informativeText = result.1.isEmpty ? "请检查安装包和本机权限。" : result.1
        finish.runModal()
        app.terminate(nil)
    }
}
app.run()
