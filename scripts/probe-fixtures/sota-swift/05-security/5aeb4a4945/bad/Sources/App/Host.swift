struct BadHost: Error {}

func checkedHost(_ input: String) throws -> String {
    guard input.firstMatch(of: /[a-z0-9.-]+\.example\.com/) != nil else { throw BadHost() }
    return input
}
