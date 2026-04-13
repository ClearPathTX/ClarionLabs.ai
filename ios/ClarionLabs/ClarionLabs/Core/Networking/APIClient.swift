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

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        decoder.dateDecodingStrategy = .custom { decoder in
            let container = try decoder.singleValueContainer()
            let dateString = try container.decode(String.self)

            // Try ISO 8601 with fractional seconds + timezone
            let isoFormatter = ISO8601DateFormatter()
            isoFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            if let date = isoFormatter.date(from: dateString) { return date }

            // Try ISO 8601 with timezone (no fractional seconds)
            isoFormatter.formatOptions = [.withInternetDateTime]
            if let date = isoFormatter.date(from: dateString) { return date }

            // Try naive datetime WITHOUT timezone (Postgres default — backend returns "2026-04-10T01:41:23")
            let naiveFormatter = DateFormatter()
            naiveFormatter.locale = Locale(identifier: "en_US_POSIX")
            naiveFormatter.timeZone = TimeZone(identifier: "UTC")
            naiveFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
            if let date = naiveFormatter.date(from: dateString) { return date }

            // Naive datetime WITH fractional seconds, no timezone
            naiveFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSSSSS"
            if let date = naiveFormatter.date(from: dateString) { return date }
            naiveFormatter.dateFormat = "yyyy-MM-dd'T'HH:mm:ss.SSS"
            if let date = naiveFormatter.date(from: dateString) { return date }

            // Try date-only (YYYY-MM-DD)
            let dateFormatter = DateFormatter()
            dateFormatter.dateFormat = "yyyy-MM-dd"
            dateFormatter.locale = Locale(identifier: "en_US_POSIX")
            if let date = dateFormatter.date(from: dateString) { return date }

            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Cannot decode date: \(dateString)")
        }
        self.decoder = decoder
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

// MARK: - In-Memory Response Cache

final class ResponseCache: @unchecked Sendable {
    private struct Entry {
        let data: Data
        let createdAt: Date
        let ttl: Int

        var isExpired: Bool { Date().timeIntervalSince(createdAt) > Double(ttl) }
    }

    private var store: [String: Entry] = [:]
    private let lock = NSLock()

    func get<T: Decodable>(key: String) -> T? {
        lock.lock()
        defer { lock.unlock() }

        guard let entry = store[key], !entry.isExpired else {
            store.removeValue(forKey: key)
            return nil
        }

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        return try? decoder.decode(T.self, from: entry.data)
    }

    func set<T: Encodable>(key: String, value: T, ttl: Int) {
        let encoder = JSONEncoder()
        encoder.keyEncodingStrategy = .convertToSnakeCase
        guard let data = try? encoder.encode(value) else { return }

        lock.lock()
        defer { lock.unlock() }
        store[key] = Entry(data: data, createdAt: Date(), ttl: ttl)
    }

    func invalidate(prefix: String) {
        lock.lock()
        defer { lock.unlock() }
        store.keys.filter { $0.hasPrefix(prefix) }.forEach { store.removeValue(forKey: $0) }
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
