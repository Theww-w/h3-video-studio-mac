import Cocoa

func workstationFolder() -> URL {
    let parent = Bundle.main.bundleURL.deletingLastPathComponent()
    if FileManager.default.fileExists(atPath: parent.appendingPathComponent("studio.py").path) { return parent }
    return parent.appendingPathComponent("H3Studio-Mac")
}


final class Launcher: NSObject, NSApplicationDelegate {
    var worker: Process?
    var started = false
    let folder = workstationFolder()
    func wake() {
        try? Data().write(to: folder.appendingPathComponent("唤醒窗口.signal"))
    }
    func applicationDidFinishLaunching(_ notification: Notification) {
        if started { return }; started = true
        wake()
        let check = Process()
        check.executableURL = URL(fileURLWithPath: "/usr/bin/pgrep")
        check.arguments = ["-f", "^\\.venv/bin/python -B -X utf8 studio.py$"]
        check.standardOutput = FileHandle.nullDevice
        try? check.run()
        check.waitUntilExit()
        if check.terminationStatus == 0 { return }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [folder.appendingPathComponent("start.command").path]
        process.currentDirectoryURL = folder
        var environment = ProcessInfo.processInfo.environment
        environment["XWY_NATIVE_LAUNCH"] = "1"
        process.environment = environment
        let logURL = folder.appendingPathComponent("启动日志.txt")
        if !FileManager.default.fileExists(atPath: logURL.path) { FileManager.default.createFile(atPath: logURL.path, contents: nil) }
        let log = try? FileHandle(forWritingTo: logURL)
        log?.seekToEndOfFile()
        process.standardOutput = log
        process.standardError = log
        process.terminationHandler = { _ in DispatchQueue.main.async { NSApp.terminate(nil) } }
        do { try process.run(); worker = process } catch {
            let alert = NSAlert(); alert.messageText = "小顽意启动失败"; alert.informativeText = error.localizedDescription; alert.runModal(); NSApp.terminate(nil)
        }
    }
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool { wake(); return true }
    func applicationWillTerminate(_ notification: Notification) { worker?.terminate() }
}
let workspace = workstationFolder()
let running = Process()
running.executableURL = URL(fileURLWithPath:"/usr/bin/pgrep")
running.arguments = ["-f","^\\.venv/bin/python -B -X utf8 studio.py$"]
running.standardOutput = FileHandle.nullDevice
try running.run()
running.waitUntilExit()
var bootstrap: Process?
if running.terminationStatus != 0 {
    let process = Process()
    process.executableURL = URL(fileURLWithPath: "/bin/bash")
    process.arguments = [workspace.appendingPathComponent("start.command").path]
    process.currentDirectoryURL = workspace
    let logURL = workspace.appendingPathComponent("启动日志.txt")
    let bootLog = try? FileHandle(forWritingTo:logURL)
    bootLog?.seekToEndOfFile()
    process.standardOutput = bootLog
    process.standardError = bootLog
    try process.run()
    bootstrap = process
}
try? Data().write(to:workspace.appendingPathComponent("唤醒窗口.signal"))
let app = NSApplication.shared
let delegate = Launcher()
delegate.worker = bootstrap
app.delegate = delegate
app.setActivationPolicy(.regular)
app.run()
