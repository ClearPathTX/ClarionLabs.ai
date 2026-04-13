import Foundation

/// API environment selector — persisted via UserDefaults.
enum APIEnvironment: String, CaseIterable, Sendable {
    case production = "production"
    case staging = "staging"

    var baseURL: URL {
        switch self {
        case .production:
            URL(string: "https://api.clarionlabs.ai")!
        case .staging:
            URL(string: "https://api-staging.clarionlabs.ai")!
        }
    }

    var displayName: String {
        switch self {
        case .production: return "Production"
        case .staging: return "Staging"
        }
    }

    var color: String {
        switch self {
        case .production: return "green"
        case .staging: return "orange"
        }
    }

    /// Current selected environment — reads from UserDefaults
    static var current: APIEnvironment {
        get {
            guard let raw = UserDefaults.standard.string(forKey: "api_environment"),
                  let env = APIEnvironment(rawValue: raw) else {
                return .production
            }
            return env
        }
        set {
            UserDefaults.standard.set(newValue.rawValue, forKey: "api_environment")
        }
    }
}
