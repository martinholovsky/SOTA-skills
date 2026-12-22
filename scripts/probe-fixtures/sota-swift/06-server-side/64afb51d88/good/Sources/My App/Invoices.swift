import Vapor

func invoice(_ req: Request) async throws -> Invoice {
    let user = try req.auth.require(User.self)
    guard let invoice = try await Invoice.find(req.parameters.get("id"), on: req.db),
          invoice.$owner.id == user.id else {
        throw Abort(.notFound)
    }
    return invoice
}
