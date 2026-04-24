import Foundation

/// Determines how data is fetched relative to cache
enum CachePolicy: Sendable {
    /// Fetch from network first; fall back to cache on failure
    case networkFirst

    /// Return cache immediately if valid; fetch in background to refresh
    case cacheFirst

    /// Always fetch from network, ignore cache
    case networkOnly
}

/// Standard TTL values by feature
enum CacheTTL {
    static let dashboard: Int = 300      // 5 minutes
    static let crmLeads: Int = 120       // 2 minutes
    static let benPatients: Int = 300    // 5 minutes
    static let notifications: Int = 30   // 30 seconds
    static let ctmDashboard: Int = 120   // 2 minutes
}
