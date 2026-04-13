import Foundation
import SwiftData

/// SwiftData model for offline caching of API responses
@Model
final class CachedResponse {
    @Attribute(.unique)
    var key: String

    var data: Data
    var cachedAt: Date
    var ttlSeconds: Int

    init(key: String, data: Data, cachedAt: Date = Date(), ttlSeconds: Int = CacheTTL.dashboard) {
        self.key = key
        self.data = data
        self.cachedAt = cachedAt
        self.ttlSeconds = ttlSeconds
    }

    var isExpired: Bool {
        Date().timeIntervalSince(cachedAt) > Double(ttlSeconds)
    }
}
