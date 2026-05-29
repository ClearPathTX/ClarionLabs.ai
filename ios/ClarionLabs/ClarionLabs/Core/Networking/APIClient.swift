import Foundation

/// Central API client. All requests flow through here for auth injection,
/// error mapping, and automatic token refresh on 401.
@Observable
final class APIClient: @unchecked Sendable {
    private let session: URLSession
    private let interceptor: AuthInterceptor
    private let tokenStore: TokenStore
    private let decoder: JSONDecoder

    /// Callback fired when auth is permanently lost (refresh failed)
    var onAuthFailure: (@Sendable () -> Void)?

    /// In-memory response cache keyed by route path + params
    private let responseCache = ResponseCache()

    init(tokenStore: TokenStore) {
        let config = URLSessionConfiguration.default
        config.timeoutIntervalForRequest = 30
        config.timeoutIntervalForResource = 120
        self.session = URLSession(configuration: config)
        self.tokenStore = tokenStore
        self.interceptor = AuthInterceptor(tokenStore: tokenStore)
        self.decoder = JSON.sharedDecoder
    }

    // MARK: - Public API

    /// Execute a request and decode the response
    func request<T: Decodable & Sendable>(_ route: APIRouter) async throws -> T {
        let data = try await executeWithRetry(route)
        do {
            return try decoder.decode(T.self, from: data)
        } catch {
            throw APIError.decodingError(underlying: error)
        }
    }

    /// Execute a request with in-memory caching. Returns cached data if still valid,
    /// otherwise fetches from network and caches the result.
    func cachedRequest<T: Decodable & Sendable & Encodable>(
        _ route: APIRouter,
        ttl: Int = CacheTTL.dashboard,
        policy: CachePolicy = .cacheFirst
    ) async throws -> T {
        let cacheKey = route.cacheKey

        switch policy {
        case .cacheFirst:
            if let cached: T = responseCache.get(key: cacheKey) {
                // Refresh in background
                Task { [weak self] in
                    guard let self else { return }
                    if let data = try? await self.executeWithRetry(route),
                       let value = try? self.decoder.decode(T.self, from: data) {
                        self.responseCache.set(key: cacheKey, value: value, ttl: ttl)
                    }
                }
                return cached
            }
            let result: T = try await request(route)
            responseCache.set(key: cacheKey, value: result, ttl: ttl)
            return result

        case .networkFirst:
            do {
                let result: T = try await request(route)
                responseCache.set(key: cacheKey, value: result, ttl: ttl)
                return result
            } catch {
                if let cached: T = responseCache.get(key: cacheKey) { return cached }
                throw error
            }

        case .networkOnly:
            return try await request(route)
        }
    }

    /// Invalidate cached responses with a key prefix
    func invalidateCache(prefix: String) {
        responseCache.invalidate(prefix: prefix)
    }

    /// Execute a request and return raw data (for PDF/CSV exports)
    func requestData(_ route: APIRouter) async throws -> Data {
        return try await executeWithRetry(route)
    }

    /// Execute a request expecting no response body (204)
    func requestVoid(_ route: APIRouter) async throws {
        _ = try await executeWithRetry(route)
    }

    // MARK: - Private

    /// Retry policy for idempotent GET requests.
    ///
    /// POST/PUT/PATCH/DELETE are never retried automatically — callers know
    /// whether their mutation is safe to retry and should do it explicitly.
    private enum RetryPolicy {
        static let maxAttempts = 3
        /// Base delay in seconds. Doubled each attempt, with ±25% jitter.
        static let baseDelay: Double = 0.4
    }

    private func executeWithRetry(_ route: APIRouter) async throws -> Data {
        let isIdempotent = route.method == .GET

        var attempt = 0
        while true {
            // If SwiftUI cancelled our parent task (tab switch, view disappear),
            // abort the retry loop immediately instead of spinning through it.
            if Task.isCancelled { throw APIError.cancelled }

            attempt += 1
            do {
                return try await executeOnce(route)
            } catch let error as APIError {
                // Cancellation is never retried and never surfaced.
                if error.isCancellation { throw error }

                // Only retry idempotent GETs on transient failures, and only
                // while we have attempts left. Everything else rethrows.
                guard
                    isIdempotent,
                    error.isRetryable,
                    attempt < RetryPolicy.maxAttempts
                else {
                    throw error
                }

                let delay = Self.backoffDelay(for: attempt)
                DebugLog.write(
                    "retryable \(error) on \(route) — attempt \(attempt)/\(RetryPolicy.maxAttempts), sleeping \(String(format: "%.2f", delay))s",
                    tag: "API_CLIENT"
                )
                // Use a real throwing sleep so Task cancellation during backoff
                // unwinds the retry loop cleanly instead of silently continuing.
                do {
                    try await Task.sleep(nanoseconds: UInt64(delay * 1_000_000_000))
                } catch {
                    throw APIError.cancelled
                }
            }
        }
    }

    private func executeOnce(_ route: APIRouter) async throws -> Data {
        var urlRequest = try route.asURLRequest()
        urlRequest = await interceptor.intercept(urlRequest)

        let (data, response) = try await performRequest(urlRequest)

        guard let httpResponse = response as? HTTPURLResponse else {
            throw APIError.networkError(underlying: URLError(.badServerResponse))
        }

        // Success
        if (200...299).contains(httpResponse.statusCode) {
            return data
        }

        // 401 — attempt token refresh and retry once
        if httpResponse.statusCode == 401 {
            do {
                let newToken = try await interceptor.handleUnauthorized()
                urlRequest.setValue("Bearer \(newToken)", forHTTPHeaderField: "Authorization")
                let (retryData, retryResponse) = try await performRequest(urlRequest)

                guard let retryHttp = retryResponse as? HTTPURLResponse else {
                    throw APIError.networkError(underlying: URLError(.badServerResponse))
                }

                if (200...299).contains(retryHttp.statusCode) {
                    return retryData
                }

                throw mapError(statusCode: retryHttp.statusCode, data: retryData)
            } catch let error as APIError where error.isAuthError {
                onAuthFailure?()
                throw error
            }
        }

        throw mapError(statusCode: httpResponse.statusCode, data: data)
    }

    /// Exponential backoff with ±25% jitter.
    private static func backoffDelay(for attempt: Int) -> Double {
        let exponential = RetryPolicy.baseDelay * pow(2.0, Double(attempt - 1))
        let jitter = Double.random(in: 0.75...1.25)
        return exponential * jitter
    }

    private func performRequest(_ request: URLRequest) async throws -> (Data, URLResponse) {
        do {
            return try await session.data(for: request)
        } catch let urlError as URLError where urlError.code == .cancelled {
            // SwiftUI cancelled our parent `.task` — this is not a real failure.
            throw APIError.cancelled
        } catch {
            throw APIError.networkError(underlying: error)
        }
    }

    private func mapError(statusCode: Int, data: Data) -> APIError {
        let errorResponse = try? decoder.decode(APIErrorResponse.self, from: data)
        let detail = errorResponse?.displayMessage

        switch statusCode {
        case 400:
            return .validationError(detail: detail ?? "Invalid request.")
        case 401:
            return .unauthorized
        case 402:
            return .paymentRequired(detail: detail)
        case 403:
            if detail?.lowercased().contains("email") == true && detail?.lowercased().contains("verified") == true {
                return .emailNotVerified
            }
            return .forbidden(detail: detail)
        case 404:
            return .notFound
        case 423:
            return .accountLocked
        case 429:
            return .tooManyRequests
        case 500...599:
            return .serverError(statusCode: statusCode, detail: detail)
        default:
            return .unknown(statusCode: statusCode)
        }
    }
}

// MARK: - In-Memory Response Cache (bounded LRU)

/// Bounded LRU cache for decoded API responses. Caps both entry count and
/// total bytes so a long-running session can't grow unbounded.
///
/// Eviction is FIFO by insertion (not true access-LRU) — write-order is the
/// simplest correct policy for our workload (we mostly cache list responses
/// once and re-read until TTL).
final class ResponseCache: @unchecked Sendable {
    private struct Entry {
        let data: Data
        let createdAt: Date
        let ttl: Int

        var isExpired: Bool { Date().timeIntervalSince(createdAt) > Double(ttl) }
        var byteCount: Int { data.count }
    }

    /// Hard ceilings — picked so a worst-case session caps near 16MB / 200 entries.
    /// Adjust here if a feature legitimately needs more.
    static let maxEntries = 200
    static let maxBytes = 16 * 1024 * 1024 // 16 MB

    private var store: [String: Entry] = [:]
    private var insertionOrder: [String] = []
    private var totalBytes: Int = 0
    private let lock = NSLock()

    func get<T: Decodable>(key: String) -> T? {
        lock.lock()
        defer { lock.unlock() }

        guard let entry = store[key], !entry.isExpired else {
            removeUnlocked(key: key)
            return nil
        }

        return try? JSON.sharedDecoder.decode(T.self, from: entry.data)
    }

    func set<T: Encodable>(key: String, value: T, ttl: Int) {
        guard let data = try? JSON.sharedEncoder.encode(value) else { return }

        lock.lock()
        defer { lock.unlock() }

        // Single-entry replace: dedupe before insertion order updates so a hot
        // key doesn't fragment the queue.
        removeUnlocked(key: key)

        store[key] = Entry(data: data, createdAt: Date(), ttl: ttl)
        insertionOrder.append(key)
        totalBytes += data.count

        // Evict from the front until under both caps. Run in this order so a
        // single large insertion can't strand smaller older entries.
        while totalBytes > Self.maxBytes || insertionOrder.count > Self.maxEntries {
            guard let oldest = insertionOrder.first else { break }
            removeUnlocked(key: oldest)
        }
    }

    func invalidate(prefix: String) {
        lock.lock()
        defer { lock.unlock() }
        let keysToRemove = store.keys.filter { $0.hasPrefix(prefix) }
        for key in keysToRemove {
            removeUnlocked(key: key)
        }
    }

    /// Must be called with `lock` held.
    private func removeUnlocked(key: String) {
        if let entry = store.removeValue(forKey: key) {
            totalBytes -= entry.byteCount
            if totalBytes < 0 { totalBytes = 0 }
        }
        if let index = insertionOrder.firstIndex(of: key) {
            insertionOrder.remove(at: index)
        }
    }
}

// MARK: - Shared JSON Coders

/// Single shared JSONEncoder/JSONDecoder used across APIClient, ResponseCache,
/// CacheManager, and SSEClient. Avoids per-decode formatter allocation and
/// keeps date-handling consistent for every codepath.
enum JSON {
    static let sharedEncoder: JSONEncoder = {
        let e = JSONEncoder()
        e.keyEncodingStrategy = .convertToSnakeCase
        return e
    }()

    static let sharedDecoder: JSONDecoder = {
        let d = JSONDecoder()
        d.keyDecodingStrategy = .convertFromSnakeCase
        d.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let dateString = try container.decode(String.self)
            if let date = DateParsing.parse(dateString) { return date }
            throw DecodingError.dataCorruptedError(
                in: container,
                debugDescription: "Cannot decode date: \(dateString)"
            )
        }
        return d
    }()
}

/// Date parsing fast path. Postgres `TIMESTAMP WITHOUT TIME ZONE` is by far
/// the most common shape returned by our backend, so we check it first and
/// fall back to ISO8601 + date-only only when the fast path misses.
enum DateParsing {
    /// Reused across every decode — formatter instantiation is expensive.
    private static let naiveFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return f
    }()

    private static let naiveFractionalFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS"
        return f
    }()

    private static let naiveFractionalMillisFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = TimeZone(identifier: "UTC")
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSS"
        return f
    }()

    private static let dateOnlyFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    // ISO8601DateFormatter isn't Sendable, so guard the static instances.
    // The underlying formatter is documented as thread-safe for parsing, so
    // the `nonisolated(unsafe)` annotation is honest.
    nonisolated(unsafe) private static let isoFormatter: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    nonisolated(unsafe) private static let isoFractionalFormatter: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    static func parse(_ string: String) -> Date? {
        // Branch on shape, not by trial-and-error parse attempts. Postgres
        // naive timestamps are the hot path — keep them first and cheap.
        let count = string.count

        // YYYY-MM-DDTHH:MM:SS  — 19 chars
        if count == 19, let date = naiveFormatter.date(from: string) {
            return date
        }
        // YYYY-MM-DD  — 10 chars
        if count == 10, let date = dateOnlyFormatter.date(from: string) {
            return date
        }
        // Naive + microseconds  — 26 chars
        if count == 26, let date = naiveFractionalFormatter.date(from: string) {
            return date
        }
        // Naive + milliseconds  — 23 chars
        if count == 23, let date = naiveFractionalMillisFormatter.date(from: string) {
            return date
        }

        // ISO8601 variants — only attempt when we see a TZ indicator. A naive
        // Postgres timestamp has neither Z nor a trailing offset, so this
        // never fires for the common case.
        let hasTZIndicator = string.hasSuffix("Z")
            || string.range(of: "[+-]\\d{2}:?\\d{2}$", options: .regularExpression) != nil
        if hasTZIndicator {
            if let date = isoFractionalFormatter.date(from: string) { return date }
            if let date = isoFormatter.date(from: string) { return date }
        }

        // Last-resort sweep — atypical-length variants land here.
        if let date = naiveFormatter.date(from: string) { return date }
        if let date = naiveFractionalFormatter.date(from: string) { return date }
        if let date = naiveFractionalMillisFormatter.date(from: string) { return date }
        if let date = dateOnlyFormatter.date(from: string) { return date }
        if let date = isoFractionalFormatter.date(from: string) { return date }
        if let date = isoFormatter.date(from: string) { return date }
        return nil
    }
}

// MARK: - Cache Key Generation

extension APIRouter {
    /// Deterministic cache key from the route's URL
    var cacheKey: String {
        guard let request = try? asURLRequest() else { return "\(self)" }
        return request.url?.absoluteString ?? "\(self)"
    }
}
