import Foundation

let root = URL(fileURLWithPath: "/srv/files")

// Resolves the path and never compares it with the root: still a traversal.
func download(_ name: String) throws -> Data {
    try Data(contentsOf: root.appendingPathComponent(name).resolvingSymlinksInPath())
}
