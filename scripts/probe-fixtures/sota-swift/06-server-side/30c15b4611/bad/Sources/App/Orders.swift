import Vapor

func orders(_ req: Request) async throws -> [Order] {
    do {
        return try await Order.query(on: req.db).all()
    } catch {
        throw Abort(.internalServerError, reason: "orders failed: \(String(reflecting: error))")
    }
}
