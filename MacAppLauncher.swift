import Cocoa

func workstationFolder() -> URL {
    let parent = Bundle.main.bundleURL.deletingLastPathComponent()
    if FileManager.default.fileExists(atPath: parent.appendingPathComponent("studio.py").path) { return parent }
    return parent.appendingPathComponent("H3Studio-Mac")
}
let workspace = workstationFolder()
func wake() { try? Data().write(to:workspace.appendingPathComponent("唤醒窗口.signal")) }
func isRunning() -> Bool {
    let check=Process()
    check.executableURL=URL(fileURLWithPath:"/usr/bin/pgrep")
    check.arguments=["-f","^\\.venv/bin/python -B -X utf8 studio.py$"]
    check.standardOutput=FileHandle.nullDevice
    do { try check.run(); check.waitUntilExit(); return check.terminationStatus==0 } catch { return false }
}
// Start Tk before initializing Cocoa, and retain the process for the app lifetime.
func startWorker() throws -> Process? {
    if isRunning() { wake(); return nil }
    let process=Process()
    process.executableURL=URL(fileURLWithPath:"/bin/bash")
    process.arguments=[workspace.appendingPathComponent("start.command").path]
    process.currentDirectoryURL=workspace
    var environment=ProcessInfo.processInfo.environment
    environment["XWY_NATIVE_LAUNCH"]="1"
    process.environment=environment
    let path=workspace.appendingPathComponent("启动日志.txt")
    if !FileManager.default.fileExists(atPath:path.path) { FileManager.default.createFile(atPath:path.path,contents:nil) }
    let log=try FileHandle(forWritingTo:path);log.seekToEndOfFile()
    process.standardOutput=log;process.standardError=log
    try process.run();return process
}
let worker=try startWorker()
final class Launcher:NSObject,NSApplicationDelegate {
    var worker:Process?
    func applicationDidFinishLaunching(_ notification:Notification) { wake() }
    func applicationShouldHandleReopen(_ sender:NSApplication,hasVisibleWindows:Bool)->Bool { wake();return true }
    func applicationWillTerminate(_ notification:Notification) { worker?.terminate() }
}
let app=NSApplication.shared
let delegate=Launcher();delegate.worker=worker
app.delegate=delegate
app.setActivationPolicy(.regular)
worker?.terminationHandler={_ in DispatchQueue.main.async { NSApp.terminate(nil) }}
app.run()
