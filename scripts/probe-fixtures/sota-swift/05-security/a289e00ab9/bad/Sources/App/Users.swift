import SQLKit
import Vapor

func findUser(_ req: Request, sql: any SQLDatabase) async throws -> [SQLRow] {
    let email = try req.query.get(String.self, at: "email")
    return try await sql.raw("SELECT id FROM users WHERE email = '\(unsafeRaw: email)'").all()
}
