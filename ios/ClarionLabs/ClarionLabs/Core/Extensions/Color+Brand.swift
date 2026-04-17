import SwiftUI

extension Color {
    // MARK: - Primary Brand Colors

    /// Primary blue (#0080FF)
    static let clPrimary = Color(red: 0/255, green: 128/255, blue: 255/255)

    /// Cyan accent (#00E6E6)
    static let clCyan = Color(red: 0/255, green: 230/255, blue: 230/255)

    /// ClearPath green (#6B9D3E)
    static let clGreen = Color(red: 107/255, green: 157/255, blue: 62/255)

    // MARK: - Navy Scale (Dark Theme Base)

    /// Navy 900 - Darkest (#060C13)
    static let clNavy900 = Color(red: 6/255, green: 12/255, blue: 19/255)

    /// Navy 800 (#0C1726)
    static let clNavy800 = Color(red: 12/255, green: 23/255, blue: 38/255)

    /// Navy 700 (#122339)
    static let clNavy700 = Color(red: 18/255, green: 35/255, blue: 57/255)

    /// Navy 600 (#182E4C)
    static let clNavy600 = Color(red: 24/255, green: 46/255, blue: 76/255)

    /// Navy 500 - Main (#1E3A5F)
    static let clNavy500 = Color(red: 30/255, green: 58/255, blue: 95/255)

    /// Navy 400 (#476F9F)
    static let clNavy400 = Color(red: 71/255, green: 111/255, blue: 159/255)

    /// Navy 300 (#7593B7)
    static let clNavy300 = Color(red: 117/255, green: 147/255, blue: 183/255)

    /// Navy 200 (#A3B7CF)
    static let clNavy200 = Color(red: 163/255, green: 183/255, blue: 207/255)

    /// Navy 100 (#D1DBE7)
    static let clNavy100 = Color(red: 209/255, green: 219/255, blue: 231/255)

    // MARK: - Backgrounds & Surfaces

    /// Background (#0A0E14)
    static let clBackground = Color(red: 10/255, green: 14/255, blue: 20/255)

    /// Surface (#151B23)
    static let clSurface = Color(red: 21/255, green: 27/255, blue: 35/255)

    /// Surface Light (#1E2631)
    static let clSurfaceLight = Color(red: 30/255, green: 38/255, blue: 49/255)

    /// Border (#30363D)
    static let clBorder = Color(red: 48/255, green: 54/255, blue: 61/255)

    // MARK: - Text Colors

    /// Primary text (#E6EDF3)
    static let clTextPrimary = Color(red: 230/255, green: 237/255, blue: 243/255)

    /// Secondary text (#8B949E)
    static let clTextSecondary = Color(red: 139/255, green: 148/255, blue: 158/255)

    /// Tertiary text (#6E7681)
    static let clTextTertiary = Color(red: 110/255, green: 118/255, blue: 129/255)

    // MARK: - Semantic Colors

    /// Success green
    static let clSuccess = clGreen

    /// Warning orange (#F59E0B)
    static let clWarning = Color(red: 245/255, green: 158/255, blue: 11/255)

    /// Error red (#EF4444)
    static let clError = Color(red: 239/255, green: 68/255, blue: 68/255)

    /// Info - same as primary
    static let clInfo = clPrimary

    // MARK: - Trend Colors

    static let clTrendUp = clGreen
    static let clTrendDown = clError
    static let clTrendFlat = clTextSecondary

    // MARK: - Legacy aliases (keep existing code working)

    static let clPrimaryLight = clCyan
    static let clPrimaryDark = clNavy500
    static let clCardBackground = clSurface
    static let clGroupedBackground = clBackground
    static let clSecondaryBackground = clSurfaceLight
}

// MARK: - Gradient Helpers

extension LinearGradient {
    /// Primary gradient: blue → cyan (135°)
    static let clPrimaryGradient = LinearGradient(
        colors: [Color.clPrimary, Color.clCyan],
        startPoint: .topLeading,
        endPoint: .bottomTrailing
    )

    /// Header gradient: navy → dark → navy
    static let clHeaderGradient = LinearGradient(
        colors: [Color.clNavy900.opacity(0.95), Color.clNavy800.opacity(0.95), Color.clNavy900.opacity(0.95)],
        startPoint: .leading,
        endPoint: .trailing
    )

    /// Surface gradient for cards
    static let clSurfaceGradient = LinearGradient(
        colors: [Color.clNavy700, Color.clNavy800, Color.clBackground],
        startPoint: .top,
        endPoint: .bottom
    )
}
