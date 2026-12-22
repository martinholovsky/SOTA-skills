import Vapor

// Reads the caller for the log line and still never compares the owner.
func invoice(_ req: Request) async throws -> Invoice {
    let user = try req.auth.require(User.self)
    req.logger.info("invoice read", metadata: ["user": "\(user.id!)"])
    guard let invoice = try await Invoice.find(req.parameters.get("id"), on: req.db) else {
        throw Abort(.notFound)
    }
    return invoice
}
