import AsyncHTTPClient
import Vapor

struct PreviewInput: Content { var source: String }

let sources = ["news": "https://news.example.com/latest", "docs": "https://docs.example.com/latest"]

func preview(_ req: Request) async throws -> HTTPStatus {
    let input = try req.content.decode(PreviewInput.self)
    guard let target = sources[input.source] else { throw Abort(.badRequest) }
    let upstream = HTTPClientRequest(url: target)
    let response = try await HTTPClient.shared.execute(upstream, timeout: .seconds(5))
    return HTTPStatus(statusCode: Int(response.status.code))
}
