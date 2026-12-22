import Foundation

func importProfile(_ upload: Data) -> Any? {
    NSKeyedUnarchiver.unarchiveObject(with: upload)
}
