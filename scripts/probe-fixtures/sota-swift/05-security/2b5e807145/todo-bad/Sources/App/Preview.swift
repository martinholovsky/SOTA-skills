import AsyncHTTPClient
import Vapor

struct PreviewInput: Content { var url: String }

// The caller's URL reaches the client through a local name.
func preview(_ req: Request) async throws -> HTTPStatus {
    let target = try req.content.decode(PreviewInput.self).url
    let response = try await HTTPClient.shared.execute(HTTPClientRequest(url: target), timeout: .seconds(5))
    return HTTPStatus(statusCode: Int(response.status.code))
}
