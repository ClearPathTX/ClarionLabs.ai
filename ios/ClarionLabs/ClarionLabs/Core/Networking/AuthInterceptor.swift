import Foundation

/// Thread-safe actor that handles token injection and automatic refresh on 401.
/// When multiple requests hit 401 simultaneously, only one refresh fires;
/// others suspend and resume with the new token.
actor AuthInterceptor {
    private let tokenStore: TokenStore
    private var isRefreshing = false
    private var pendingContinuations: [CheckedContinuation<String, Error>] = []
    private let refreshTimeout: TimeInterval = 15

    init(tokenStore: TokenStore) {
        self.tokenStore = tokenStore
    }

    /// Inject auth headers into a request
    func intercept(_ request: URLRequest) -> URLRequest {
        var request = request
        if let token = tokenStore.accessToken {
            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        }
        if let orgId = tokenStore.organizationId {
            request.setValue(orgId, forHTTPHeaderField: "X-Organization-Id")
        }
        return request
    }

    /// Handle a 401 by refreshing the token. Returns the new access token.
    /// If a refresh is already in progress, suspends until it completes (with timeout).
    func handleUnauthorized() async throws -> String {
        // If already refreshing, wait for the result
        if isRefreshing {
            return try await withCheckedThrowingContinuation { continuation in
                pendingContinuations.append(continuation)
            }
        }

        isRefreshing = true

        do {
            // Race the refresh against a timeout
            let newToken = try await withThrowingTaskGroup(of: String.self) { group in
                group.addTask {
                    try await self.performTokenRefresh()
                }
                group.addTask {
                    try await Task.sleep(for: .seconds(self.refreshTimeout))
                    throw APIError.timeout
                }

                // First to finish wins — cancel the other
                let result = try await group.next()!
                group.cancelAll()
                return result
            }

            isRefreshing = false

            // Resume all waiting requests with the new token
            let continuations = pendingContinuations
            pendingContinuations.removeAll()
            for continuation in continuations {
                continuation.resume(returning: newToken)
            }

            return newToken
        } catch {
            isRefreshing = false

            // Resume all waiting requests with the error
            let continuations = pendingContinuations
            pendingContinuations.removeAll()
            for continuation in continuations {
                continuation.resume(throwing: error)
            }

            throw error
        }
    }

    private func performTokenRefresh() async throws -> String {
        guard let refreshToken = tokenStore.refreshToken else {
            throw APIError.unauthorized
        }

        let route = APIRouter.refreshToken(refreshToken: refreshToken)
        let request = try route.asURLRequest()

        let (data, response) = try await URLSession.shared.data(for: request)

        guard let httpResponse = response as? HTTPURLResponse else {
            throw APIError.networkError(underlying: URLError(.badServerResponse))
        }

        guard httpResponse.statusCode == 200 else {
            // Refresh failed — clear tokens, user must re-login
            tokenStore.clearAll()
            throw APIError.unauthorized
        }

        let decoder = JSONDecoder()
        decoder.keyDecodingStrategy = .convertFromSnakeCase
        let tokenResponse = try decoder.decode(TokenResponse.self, from: data)

        // Store new tokens
        tokenStore.accessToken = tokenResponse.accessToken
        if let newRefresh = tokenResponse.refreshToken {
            tokenStore.refreshToken = newRefresh
        }

        return tokenResponse.accessToken
    }
}
