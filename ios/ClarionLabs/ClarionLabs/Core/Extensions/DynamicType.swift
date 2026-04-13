import SwiftUI

/// Dynamic Type support extensions.
/// Most SwiftUI `.font(.body)` etc. already scale. This file handles
/// edge cases: fixed-size fonts that should scale, minimum touch targets,
/// and scaled spacing.

extension View {
    /// Ensure minimum 44pt touch target for accessibility
    func accessibleTapTarget() -> some View {
        self.frame(minWidth: 44, minHeight: 44)
    }

    /// Apply dynamic type body font with optional weight
    func dynamicBody(_ weight: Font.Weight = .regular) -> some View {
        self.font(.body.weight(weight))
    }
}

/// Accessibility-aware view modifier that limits line count at very large sizes
struct DynamicTypeLineLimit: ViewModifier {
    @Environment(\.dynamicTypeSize) var typeSize

    let normalLimit: Int?
    let accessibilityLimit: Int?

    func body(content: Content) -> some View {
        content
            .lineLimit(typeSize.isAccessibilitySize ? accessibilityLimit : normalLimit)
    }
}

extension View {
    func dynamicLineLimit(normal: Int? = nil, accessibility: Int? = nil) -> some View {
        modifier(DynamicTypeLineLimit(normalLimit: normal, accessibilityLimit: accessibility))
    }
}
