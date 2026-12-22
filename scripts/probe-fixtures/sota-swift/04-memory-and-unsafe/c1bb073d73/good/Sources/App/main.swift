struct Header { var offset: UInt32; var length: UInt32 }

func field(_ header: Header, _ packet: [UInt8]) -> UInt8? {
    let offset = Int(header.offset)
    return packet.indices.contains(offset) ? packet[offset] : nil
}

print(field(Header(offset: 72, length: 1), [UInt8](repeating: 1, count: 64)) ?? "rejected")
