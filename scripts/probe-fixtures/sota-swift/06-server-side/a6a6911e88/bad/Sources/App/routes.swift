import Vapor

func routes(_ app: Application) throws {
    let user = app.grouped(UserToken.authenticator(), User.guardMiddleware())
    user.grouped("admin").delete("users", ":id", use: UserController().remove)
}
