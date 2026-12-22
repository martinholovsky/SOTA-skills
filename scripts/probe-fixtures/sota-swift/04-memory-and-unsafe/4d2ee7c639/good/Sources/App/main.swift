struct Header { var offset: UInt32; var length: UInt32 }

struct TooLong: Error {}

func payload(_ header: Header, _ packet: [UInt8]) throws -> [UInt8] {
    guard header.length <= 64, header.length <= packet.count else { throw TooLong() }
    return Array(packet.prefix(Int(header.length)))
}

do { print(try payload(Header(offset: 0, length: 4096), [UInt8](repeating: 1, count: 8192)).count) } catch { print("rejected") }
