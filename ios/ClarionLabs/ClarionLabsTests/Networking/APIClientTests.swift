import Testing
@testable import ClarionLabs

@Suite("APIClient Tests")
struct APIClientTests {

    @Test("Maps 200 response to decoded model")
    func successfulDecode() async throws {
        // TODO: Implement with MockURLProtocol
    }

    @Test("Maps 401 to unauthorized error")
    func unauthorizedError() async throws {
        // TODO: Implement with MockURLProtocol
    }

    @Test("Maps 403 with email verification detail to emailNotVerified")
    func emailNotVerifiedError() async throws {
        // TODO: Implement with MockURLProtocol
    }

    @Test("Maps network failure to networkError")
    func networkFailure() async throws {
        // TODO: Implement with MockURLProtocol
    }
}
