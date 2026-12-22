import Vapor

func routes(_ app: Application) throws {
    let account = app.grouped(UserToken.authenticator(), User.guardMiddleware())
    account.delete("account", use: AccountController().close)
}
