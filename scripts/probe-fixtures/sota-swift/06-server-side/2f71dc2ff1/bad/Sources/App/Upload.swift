import Vapor

func upload(_ req: Request) async throws -> HTTPStatus {
    let body = try await req.body.collect(max: nil).get()
    try await store(body)
    return .created
}
