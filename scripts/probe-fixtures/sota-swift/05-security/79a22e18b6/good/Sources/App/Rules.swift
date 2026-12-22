import Foundation
import JavaScriptCore

enum Formula: String { case net, gross }

func price(formula: String, amount: Double) -> Double? {
    switch Formula(rawValue: formula) {
    case .net: return amount
    case .gross: return amount * 1.2
    case nil: return nil
    }
}

func version(_ context: JSContext) -> String? {
    context.evaluateScript("engine.version")?.toString()
}

func matching(_ rows: NSArray, name: String) -> [Any] {
    rows.filtered(using: NSPredicate(format: "name == %@", name))
}
