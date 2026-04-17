import XCTest
@testable import ClarionLabs

final class ResponseCacheTests: XCTestCase {

    func testSetAndGet() {
        let cache = ResponseCache()
        cache.set(key: "test_key", value: ["name": "ClarionLabs"], ttl: 60)

        let result: [String: String]? = cache.get(key: "test_key")
        XCTAssertEqual(result?["name"], "ClarionLabs")
    }

    func testExpiredEntryReturnsNil() {
        let cache = ResponseCache()
        cache.set(key: "expired", value: "hello", ttl: 0) // 0 second TTL = immediately expired

        // Wait a tiny bit for expiry
        Thread.sleep(forTimeInterval: 0.01)

        let result: String? = cache.get(key: "expired")
        XCTAssertNil(result)
    }

    func testMissingKeyReturnsNil() {
        let cache = ResponseCache()
        let result: String? = cache.get(key: "nonexistent")
        XCTAssertNil(result)
    }

    func testInvalidateByPrefix() {
        let cache = ResponseCache()
        cache.set(key: "crm/leads/1", value: "lead1", ttl: 60)
        cache.set(key: "crm/leads/2", value: "lead2", ttl: 60)
        cache.set(key: "meta/kpis", value: "kpis", ttl: 60)

        cache.invalidate(prefix: "crm/")

        let lead1: String? = cache.get(key: "crm/leads/1")
        let lead2: String? = cache.get(key: "crm/leads/2")
        let kpis: String? = cache.get(key: "meta/kpis")

        XCTAssertNil(lead1)
        XCTAssertNil(lead2)
        XCTAssertEqual(kpis, "kpis")
    }

    func testOverwriteExistingKey() {
        let cache = ResponseCache()
        cache.set(key: "key", value: "v1", ttl: 60)
        cache.set(key: "key", value: "v2", ttl: 60)

        let result: String? = cache.get(key: "key")
        XCTAssertEqual(result, "v2")
    }

    func testThreadSafety() {
        let cache = ResponseCache()
        let expectation = expectation(description: "concurrent access")
        expectation.expectedFulfillmentCount = 100

        for i in 0..<100 {
            DispatchQueue.global().async {
                cache.set(key: "key_\(i)", value: i, ttl: 60)
                let _: Int? = cache.get(key: "key_\(i)")
                expectation.fulfill()
            }
        }

        wait(for: [expectation], timeout: 5)
    }
}
