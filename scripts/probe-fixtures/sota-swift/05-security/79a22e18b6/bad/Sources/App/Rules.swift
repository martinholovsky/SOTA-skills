import Foundation
import JavaScriptCore

func price(formula: String, context: JSContext) -> Double? {
    context.evaluateScript(formula)?.toDouble()
}

func matching(_ rows: NSArray, name: String) -> [Any] {
    rows.filtered(using: NSPredicate(format: "name == '\(name)'"))
}
