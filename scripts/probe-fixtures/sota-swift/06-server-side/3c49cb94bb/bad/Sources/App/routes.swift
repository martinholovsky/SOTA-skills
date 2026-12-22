import Vapor

func routes(_ app: Application) throws {
    let account = app.grouped(UserToken.authenticator())
    account.delete("account", use: AccountController().close)
}
