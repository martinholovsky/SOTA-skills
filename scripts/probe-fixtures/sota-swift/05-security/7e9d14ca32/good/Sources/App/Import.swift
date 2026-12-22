import Foundation

func importProfile(_ upload: Data) throws -> NSString? {
    try NSKeyedUnarchiver.unarchivedObject(ofClass: NSString.self, from: upload)
}
