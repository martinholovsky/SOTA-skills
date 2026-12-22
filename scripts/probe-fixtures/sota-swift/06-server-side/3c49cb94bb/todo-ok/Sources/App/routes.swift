import Vapor

func routes(_ app: Application) throws {
    let tokens = app.grouped(UserToken.authenticator())
    let account = tokens.grouped(User.guardMiddleware())
    account.delete("account", use: AccountController().close)
}
