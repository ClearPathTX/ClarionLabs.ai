import Foundation
@testable import ClarionLabs

/// Mock API client for unit testing ViewModels
final class MockTokenStore: @unchecked Sendable {
    var accessToken: String? = "mock_token"
    var refreshToken: String? = "mock_refresh"
    var organizationId: String? = "org-123"
    var userId: String? = "1"
}
