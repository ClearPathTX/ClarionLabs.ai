import UIKit

/// Convenience wrappers for haptic feedback
enum Haptics {
    /// Light tap — for selections, toggles
    static func light() {
        UIImpactFeedbackGenerator(style: .light).impactOccurred()
    }

    /// Medium tap — for confirmations, status changes
    static func medium() {
        UIImpactFeedbackGenerator(style: .medium).impactOccurred()
    }

    /// Heavy tap — for important actions
    static func heavy() {
        UIImpactFeedbackGenerator(style: .heavy).impactOccurred()
    }

    /// Success — checkmark-style feedback
    static func success() {
        UINotificationFeedbackGenerator().notificationOccurred(.success)
    }

    /// Error — shake-style feedback
    static func error() {
        UINotificationFeedbackGenerator().notificationOccurred(.error)
    }

    /// Warning — alert-style feedback
    static func warning() {
        UINotificationFeedbackGenerator().notificationOccurred(.warning)
    }

    /// Selection changed — very light tap
    static func selection() {
        UISelectionFeedbackGenerator().selectionChanged()
    }
}
