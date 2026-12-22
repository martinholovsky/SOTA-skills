import Vapor

func greet(_ req: Request) async throws -> View {
    let name = try req.query.get(String.self, at: "name")
    return try await req.view.render("greet", ["name": name])
}
