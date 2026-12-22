import Vapor

func greet(_ req: Request) throws -> Response {
    let name = try req.query.get(String.self, at: "name")
    return Response(headers: ["content-type": "text/html"], body: .init(string: "<h1>Hello \(name)</h1>"))
}
