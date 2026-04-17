import Foundation

/// Typed API error enum covering all backend error scenarios
enum APIError: LocalizedError, Sendable {
    case unauthorized
    case forbidden(detail: String?)
    case notFound
    case validationError(detail: String)
    case paymentRequired(detail: String?)
    case accountLocked
    case tooManyRequests
    case emailNotVerified
    case serverError(statusCode: Int, detail: String?)
    case timeout
    case networkError(underlying: Error)
    case decodingError(underlying: Error)
    case invalidURL
    case unknown(statusCode: Int)
    /// Request was cancelled — usually because SwiftUI cancelled the parent
    /// `.task` (e.g. tab switch, view disappear) or because a newer request
    /// superseded the in-flight one. Never a real failure, and must never
    /// be retried or surfaced to the user.
    case cancelled

    var errorDescription: String? {
        switch self {
        case .unauthorized:
            return "Session expired. Please log in again."
        case .forbidden(let detail):
            return detail ?? "You don't have permission to perform this action."
        case .notFound:
            return "The requested resource was not found."
        case .validationError(let detail):
            return detail
        case .paymentRequired(let detail):
            return detail ?? "Your free trial has expired. Please upgrade your plan."
        case .accountLocked:
            return "Your account has been temporarily locked due to too many failed login attempts."
        case .tooManyRequests:
            return "Too many requests. Please try again later."
        case .emailNotVerified:
            return "Please verify your email before logging in."
        case .serverError(_, let detail):
            return detail ?? "An unexpected server error occurred. Please try again."
        case .timeout:
            return "Request timed out. Please try again."
        case .networkError:
            return "Unable to connect. Please check your internet connection."
        case .decodingError:
            return "Failed to process server response."
        case .invalidURL:
            return "Invalid request URL."
        case .unknown(let statusCode):
            return "Unexpected error (code: \(statusCode))."
        case .cancelled:
            // Intentionally no user-visible description — see `isCancellation`.
            return nil
        }
    }

    var isAuthError: Bool {
        switch self {
        case .unauthorized, .emailNotVerified:
            return true
        default:
            return false
        }
    }

    /// True when the request was cancelled (tab switch, debounce supersede,
    /// view disappear). Callers should early-return and not surface to the user.
    var isCancellation: Bool {
        if case .cancelled = self { return true }
        return false
    }

    var isRetryable: Bool {
        switch self {
        case .networkError, .timeout:
            return true
        case .serverError(let code, _) where code >= 500:
            return true
        case .tooManyRequests:
            return true
        default:
            return false
        }
    }
}

/// Backend error response shape
struct APIErrorResponse: Decodable, Sendable {
    let detail: String?
    let message: String?

    var displayMessage: String {
        detail ?? message ?? "An unknown error occurred."
    }
}
