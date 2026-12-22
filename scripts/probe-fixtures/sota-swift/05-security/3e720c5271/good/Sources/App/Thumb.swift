import Foundation

struct ConvertFailed: Error {}

func thumbnail(of upload: String) throws {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/convert")
    p.arguments = ["--", upload, "thumb.png"]
    try p.run()
    p.waitUntilExit()
    guard p.terminationReason == .exit, p.terminationStatus == 0 else { throw ConvertFailed() }
}
