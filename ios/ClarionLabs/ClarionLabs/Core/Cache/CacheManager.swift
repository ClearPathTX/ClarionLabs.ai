import Foundation
import SwiftData

/// Thread-safe cache manager backed by SwiftData.
/// Provides get/set with TTL, prefix invalidation, and full clear.
@ModelActor
actor CacheManager {

    // MARK: - Read

    func get<T: Decodable>(key: String) -> T? {
        let descriptor = FetchDescriptor<CachedResponse>(
            predicate: #Predicate { $0.key == key }
        )

        guard let cached = try? modelContext.fetch(descriptor).first else { return nil }

        // Don't return expired entries
        guard !cached.isExpired else {
            modelContext.delete(cached)
            try? modelContext.save()
            return nil
        }

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(T.self, from: cached.data)
    }

    // MARK: - Write

    func set<T: Encodable>(key: String, value: T, ttl: Int = CacheTTL.dashboard) {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        guard let data = try? encoder.encode(value) else { return }

        // Upsert
        let descriptor = FetchDescriptor<CachedResponse>(
            predicate: #Predicate { $0.key == key }
        )

        if let existing = try? modelContext.fetch(descriptor).first {
            existing.data = data
            existing.cachedAt = Date()
            existing.ttlSeconds = ttl
        } else {
            let cached = CachedResponse(key: key, data: data, ttlSeconds: ttl)
            modelContext.insert(cached)
        }

        try? modelContext.save()
    }

    // MARK: - Invalidation

    func invalidate(prefix: String) {
        let descriptor = FetchDescriptor<CachedResponse>()
        guard let items = try? modelContext.fetch(descriptor) else { return }

        for item in items where item.key.hasPrefix(prefix) {
            modelContext.delete(item)
        }
        try? modelContext.save()
    }

    func clearAll() {
        let descriptor = FetchDescriptor<CachedResponse>()
        guard let items = try? modelContext.fetch(descriptor) else { return }

        for item in items {
            modelContext.delete(item)
        }
        try? modelContext.save()
    }

    /// Remove all expired entries
    func pruneExpired() {
        let descriptor = FetchDescriptor<CachedResponse>()
        guard let items = try? modelContext.fetch(descriptor) else { return }

        for item in items where item.isExpired {
            modelContext.delete(item)
        }
        try? modelContext.save()
    }
}
