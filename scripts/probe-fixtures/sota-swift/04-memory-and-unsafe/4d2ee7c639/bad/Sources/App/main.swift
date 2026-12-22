import Foundation

struct Header { var offset: UInt32; var length: UInt32 }

func payload(_ header: Header, _ packet: [UInt8]) -> [UInt8] {
    let out = UnsafeMutablePointer<UInt8>.allocate(capacity: 64)
    defer { out.deallocate() }
    memcpy(out, packet, Int(header.length))
    return Array(UnsafeBufferPointer(start: out, count: 64))
}

print(payload(Header(offset: 0, length: 4096), [UInt8](repeating: 1, count: 8192)).count)
