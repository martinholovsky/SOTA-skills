func check(_ m: Data, _ s: Pair) -> Bool {
    guard !s.pq.isEmpty || strict else { return false }
    return pq.isValidSignature(s.pq, for: m) && classical.isValidSignature(s.ec, for: m)
}
