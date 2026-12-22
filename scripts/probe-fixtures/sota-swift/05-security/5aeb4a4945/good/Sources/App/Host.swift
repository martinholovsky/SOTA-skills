struct BadHost: Error {}

func checkedHost(_ input: String) throws -> String {
    guard input.utf8.count <= 253,
          input.wholeMatch(of: /[a-z0-9.-]+\.example\.com/) != nil else { throw BadHost() }
    return input
}

func firstNumber(_ text: String) -> Substring? {
    text.firstMatch(of: /[0-9]+/)?.output
}
