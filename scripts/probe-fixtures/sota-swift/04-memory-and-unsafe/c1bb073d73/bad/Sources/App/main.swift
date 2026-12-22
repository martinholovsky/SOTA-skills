struct Header { var offset: UInt32; var length: UInt32 }

func field(_ header: Header, _ packet: UnsafeRawPointer) -> UInt8 {
    packet.load(fromByteOffset: Int(header.offset), as: UInt8.self)
}

let packet = [UInt8](repeating: 1, count: 64)
packet.withUnsafeBytes { print(field(Header(offset: 72, length: 1), $0.baseAddress!)) }
