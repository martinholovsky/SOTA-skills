func firstByte() -> UInt8 {
    let bytes = [UInt8](repeating: 7, count: 4096)
    return bytes.withUnsafeBufferPointer { $0[0] }
}

print(firstByte())
