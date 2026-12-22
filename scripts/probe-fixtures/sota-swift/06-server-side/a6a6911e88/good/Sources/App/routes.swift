import Vapor

func routes(_ app: Application) throws {
    let user = app.grouped(UserToken.authenticator(), User.guardMiddleware())
    user.grouped("admin").grouped(RequireRole(.admin)).delete("users", ":id", use: UserController().remove)
}
