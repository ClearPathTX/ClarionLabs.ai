import Foundation

extension Date {
    // MARK: - API Formatting

    /// Format as YYYY-MM-DD for API query params
    var apiDateString: String {
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd"
        formatter.locale = Locale(identifier: "en_US_POSIX")
        return formatter.string(from: self)
    }

    // MARK: - Display Formatting

    /// "Mar 15, 2026"
    var shortDisplay: String {
        formatted(date: .abbreviated, time: .omitted)
    }

    /// "Mar 15, 2026 at 3:30 PM"
    var fullDisplay: String {
        formatted(date: .abbreviated, time: .shortened)
    }

    /// "3:30 PM"
    var timeDisplay: String {
        formatted(date: .omitted, time: .shortened)
    }

    /// Relative: "2 hours ago", "Yesterday", etc.
    var relativeDisplay: String {
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .abbreviated
        return formatter.localizedString(for: self, relativeTo: Date())
    }

    // MARK: - Date Range Helpers

    static func daysAgo(_ days: Int) -> Date {
        Calendar.current.date(byAdding: .day, value: -days, to: Date()) ?? Date()
    }

    static func startOfDay(daysAgo: Int) -> Date {
        Calendar.current.startOfDay(for: Date.daysAgo(daysAgo))
    }

    /// Returns (startDate, endDate) strings for a "last N days" range
    static func dateRange(days: Int) -> (start: String, end: String) {
        let end = Date()
        let start = daysAgo(days)
        return (start.apiDateString, end.apiDateString)
    }
}
