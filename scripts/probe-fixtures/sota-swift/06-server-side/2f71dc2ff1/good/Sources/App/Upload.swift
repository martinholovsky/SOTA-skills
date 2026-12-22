import Vapor

func upload(_ req: Request) async throws -> HTTPStatus {
    let body = try await req.body.collect(max: 1 << 20).get()
    try await store(body)
    return .created
}

// In a route's strategy, nil means the application's default limit, not "no limit".
func routes(_ app: Application) {
    app.on(.POST, "note", body: .collect(maxSize: nil), use: note)
}
