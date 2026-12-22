import Foundation

let root = URL(fileURLWithPath: "/srv/files").resolvingSymlinksInPath()

struct OutsideRoot: Error {}

func download(_ name: String) throws -> Data {
    let file = root.appendingPathComponent(name).resolvingSymlinksInPath()
    guard file.path.hasPrefix(root.path + "/") else { throw OutsideRoot() }
    return try Data(contentsOf: file)
}
