import Vapor

func orders(_ req: Request) async throws -> [Order] {
    do {
        return try await Order.query(on: req.db).all()
    } catch {
        req.logger.error("orders failed", metadata: ["error": "\(String(reflecting: error))"])
        throw Abort(.internalServerError, reason: "Something went wrong. Reference: \(req.id)")
    }
}
