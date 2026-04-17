import SwiftUI

// MARK: - SSEClient Environment Key

private struct SSEClientKey: EnvironmentKey {
    static let defaultValue: SSEClient? = nil
}

extension EnvironmentValues {
    var sseClient: SSEClient? {
        get { self[SSEClientKey.self] }
        set { self[SSEClientKey.self] = newValue }
    }
}
