import Foundation

func thumbnail(of upload: String) throws {
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/bin/sh")
    p.arguments = ["-c", "convert \(upload) thumb.png"]
    try p.run()
    p.waitUntilExit()
}
