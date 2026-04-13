import Foundation

/// Simple file-based logger. Writes to Documents/debug.log so we can pull via devicectl.
enum DebugLog {
    private static let logURL: URL = {
        let docs = FileManager.default.urls(for: .documentDirectory, in: .userDomainMask).first!
        return docs.appendingPathComponent("debug.log")
    }()

    private static let queue = DispatchQueue(label: "debug.log.queue")
    private static let formatter: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "HH:mm:ss.SSS"
        return f
    }()

    static func write(_ message: String, tag: String = "APP") {
        queue.async {
            let timestamp = formatter.string(from: Date())
            let line = "[\(timestamp)] [\(tag)] \(message)\n"

            if let data = line.data(using: .utf8) {
                if FileManager.default.fileExists(atPath: logURL.path) {
                    if let handle = try? FileHandle(forWritingTo: logURL) {
                        handle.seekToEndOfFile()
                        handle.write(data)
                        try? handle.close()
                    }
                } else {
                    try? data.write(to: logURL)
                }
            }

            print(line, terminator: "")
        }
    }

    static func clear() {
        queue.async {
            try? FileManager.default.removeItem(at: logURL)
        }
    }
}
