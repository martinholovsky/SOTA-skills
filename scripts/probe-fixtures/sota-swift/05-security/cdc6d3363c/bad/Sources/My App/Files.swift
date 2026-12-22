import Foundation

let root = URL(fileURLWithPath: "/srv/files")

func download(_ name: String) throws -> Data {
    try Data(contentsOf: root.appendingPathComponent(name))
}
