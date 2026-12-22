import AsyncHTTPClient
import Vapor

struct PreviewInput: Content { var url: String }

func preview(_ req: Request) async throws -> HTTPStatus {
    let input = try req.content.decode(PreviewInput.self)
    let upstream = HTTPClientRequest(url: input.url)
    let response = try await HTTPClient.shared.execute(upstream, timeout: .seconds(5))
    return HTTPStatus(statusCode: Int(response.status.code))
}
