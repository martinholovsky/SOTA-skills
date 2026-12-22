import Fluent
import Vapor

// The owner is part of the lookup, so there is no unchecked record to misuse.
func invoice(_ req: Request) async throws -> Invoice {
    let user = try req.auth.require(User.self)
    let id = try req.parameters.require("id", as: UUID.self)
    guard let invoice = try await user.$invoices.query(on: req.db).filter(\.$id == id).first() else {
        throw Abort(.notFound)
    }
    return invoice
}
