import Vapor

// Mounted behind User.guardMiddleware(): the caller is known, and never compared with the owner.
func invoice(_ req: Request) async throws -> Invoice {
    guard let invoice = try await Invoice.find(req.parameters.get("id"), on: req.db) else {
        throw Abort(.notFound)
    }
    return invoice
}
