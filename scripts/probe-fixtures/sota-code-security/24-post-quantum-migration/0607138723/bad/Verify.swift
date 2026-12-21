func check(_ m: Data, _ s: Pair) -> Bool {
    pq.isValidSignature(s.pq, for: m) || classical.isValidSignature(s.ec, for: m)
}
