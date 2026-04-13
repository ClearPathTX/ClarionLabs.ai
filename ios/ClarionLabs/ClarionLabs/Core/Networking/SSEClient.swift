import Foundation
import os

private let sseLog = Logger(subsystem: "com.clarionlabs.ios", category: "SSE")

/// Debug: write SSE logs to a file in tmp for easy retrieval
private func sseDebugLog(_ msg: String) {
    let path = NSTemporaryDirectory() + "sse_debug.log"
    let line = "\(Date()): \(msg)\n"
    if let data = line.data(using: .utf8) {
        if FileManager.default.fileExists(atPath: path) {
            if let handle = FileHandle(forWritingAtPath: path) {
                handle.seekToEndOfFile()
                handle.write(data)
                handle.closeFile()
            }
        } else {
            FileManager.default.createFile(atPath: path, contents: data)
        }
    }
}

/// Server-Sent Events client using URLSession.bytes for streaming.
/// Used exclusively for the AI Analyst's POST /analyst/chat/stream endpoint.
/// Supports automatic reconnection with exponential backoff on network failures.
final class SSEClient: Sendable {
    private let tokenStore: TokenStore
    private let maxRetries: Int
    private let baseRetryDelay: TimeInterval

    init(tokenStore: TokenStore, maxRetries: Int = 3, baseRetryDelay: TimeInterval = 1.0) {
        self.tokenStore = tokenStore
        self.maxRetries = maxRetries
        self.baseRetryDelay = baseRetryDelay
    }

    /// Stream SSE events from the analyst endpoint with automatic reconnection
    func stream(
        route: APIRouter,
        timeout: TimeInterval = 120
    ) -> AsyncThrowingStream<SSEEvent, Error> {
        AsyncThrowingStream { continuation in
            let task = Task {
                var retryCount = 0

                while !Task.isCancelled {
                    do {
                        var request = try route.asURLRequest()

                        // Inject auth headers
                        if let token = tokenStore.accessToken {
                            request.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
                        }
                        if let orgId = tokenStore.organizationId {
                            request.setValue(orgId, forHTTPHeaderField: "X-Organization-Id")
                        }
                        request.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                        request.timeoutInterval = timeout

                        sseDebugLog("[SSE] Connecting to: \(request.url?.absoluteString ?? "nil")")
                        sseDebugLog("[SSE] Auth header: \(request.value(forHTTPHeaderField: "Authorization")?.prefix(20) ?? "none")...")

                        let (bytes, response) = try await URLSession.shared.bytes(for: request)

                        guard let httpResponse = response as? HTTPURLResponse,
                              (200...299).contains(httpResponse.statusCode) else {
                            let statusCode = (response as? HTTPURLResponse)?.statusCode ?? 0
                            sseDebugLog("[SSE] Failed with status: \(statusCode)")
                            // Try to read error body for debugging
                            if let httpResponse = response as? HTTPURLResponse {
                                sseDebugLog("[SSE] Response headers: \(httpResponse.allHeaderFields)")
                            }
                            // Don't retry on auth errors or client errors
                            if statusCode == 401 || statusCode == 403 || (400..<500).contains(statusCode) {
                                continuation.finish(throwing: APIError.serverError(statusCode: statusCode, detail: "SSE connection failed with status \(statusCode)"))
                                return
                            }
                            throw APIError.serverError(statusCode: statusCode, detail: "SSE connection failed with status \(statusCode)")
                        }
                        sseDebugLog("[SSE] Connected successfully")

                        // Reset retry count on successful connection
                        retryCount = 0
                        var dataBuffer = ""

                        for try await line in bytes.lines {
                            if Task.isCancelled { break }

                            sseDebugLog("[SSE] Line (\(line.count) chars): '\(line.prefix(80))'")

                            if line.hasPrefix("data: ") {
                                let jsonString = String(line.dropFirst(6))
                                dataBuffer = jsonString
                                // Parse immediately — don't wait for trailing empty line
                                if let event = parseEvent(dataBuffer) {
                                    sseDebugLog("[SSE] Parsed event immediately")
                                    continuation.yield(event)
                                    dataBuffer = ""
                                    if case .done = event {
                                        continuation.finish()
                                        return
                                    }
                                } else {
                                    sseDebugLog("[SSE] Failed to parse: \(dataBuffer.prefix(80))")
                                }
                            } else if line.isEmpty && !dataBuffer.isEmpty {
                                // Empty line = end of event (standard SSE)
                                if let event = parseEvent(dataBuffer) {
                                    sseDebugLog("[SSE] Parsed event on empty line")
                                    continuation.yield(event)
                                    if case .done = event {
                                        continuation.finish()
                                        return
                                    }
                                }
                                dataBuffer = ""
                            }
                        }

                        // Stream ended normally
                        continuation.finish()
                        return
                    } catch is CancellationError {
                        continuation.finish()
                        return
                    } catch {
                        retryCount += 1
                        if retryCount > maxRetries || Task.isCancelled {
                            continuation.finish(throwing: error)
                            return
                        }

                        // Exponential backoff: 1s, 2s, 4s
                        let delay = baseRetryDelay * pow(2.0, Double(retryCount - 1))
                        sseDebugLog("[SSE] Connection lost, retrying in \(delay)s (attempt \(retryCount)/\(self.maxRetries))")
                        try? await Task.sleep(for: .seconds(delay))
                    }
                }

                continuation.finish()
            }

            continuation.onTermination = { _ in
                task.cancel()
            }
        }
    }

    private func parseEvent(_ json: String) -> SSEEvent? {
        guard let data = json.data(using: .utf8) else { return nil }

        do {
            let raw = try JSONDecoder().decode(RawSSEEvent.self, from: data)

            switch raw.type {
            case "tool_call":
                return .toolCall(
                    tool: raw.tool ?? "unknown",
                    status: raw.status ?? "executing",
                    parallel: raw.parallel ?? false
                )
            case "data_summary":
                return .dataSummary(raw: raw.data)
            case "content":
                return .content(text: raw.text ?? "")
            case "done":
                return .done
            case "error":
                return .error(message: raw.message ?? "Unknown error")
            default:
                return nil
            }
        } catch {
            // Try to parse as a simple content string
            return .content(text: json)
        }
    }
}

// MARK: - SSE Event Types

enum SSEEvent: Sendable {
    case toolCall(tool: String, status: String, parallel: Bool)
    case dataSummary(raw: [String: JSONValue]?)
    case content(text: String)
    case done
    case error(message: String)
}

/// Raw JSON structure from SSE data lines
private struct RawSSEEvent: Decodable {
    let type: String
    let tool: String?
    let status: String?
    let parallel: Bool?
    let data: [String: JSONValue]?
    let text: String?
    let message: String?
}

/// Type-safe, Sendable JSON value enum — replaces AnyCodable
enum JSONValue: Codable, Sendable, CustomStringConvertible {
    case null
    case bool(Bool)
    case int(Int)
    case double(Double)
    case string(String)
    case array([JSONValue])
    case object([String: JSONValue])

    var description: String {
        switch self {
        case .null: return "null"
        case .bool(let v): return "\(v)"
        case .int(let v): return "\(v)"
        case .double(let v): return "\(v)"
        case .string(let v): return v
        case .array(let v): return "\(v)"
        case .object(let v): return "\(v)"
        }
    }

    init(from decoder: Decoder) throws {
        let container = try decoder.singleValueContainer()
        if container.decodeNil() {
            self = .null
        } else if let bool = try? container.decode(Bool.self) {
            self = .bool(bool)
        } else if let int = try? container.decode(Int.self) {
            self = .int(int)
        } else if let double = try? container.decode(Double.self) {
            self = .double(double)
        } else if let string = try? container.decode(String.self) {
            self = .string(string)
        } else if let array = try? container.decode([JSONValue].self) {
            self = .array(array)
        } else if let dict = try? container.decode([String: JSONValue].self) {
            self = .object(dict)
        } else {
            throw DecodingError.dataCorruptedError(in: container, debugDescription: "Unsupported JSON type")
        }
    }

    func encode(to encoder: Encoder) throws {
        var container = encoder.singleValueContainer()
        switch self {
        case .null: try container.encodeNil()
        case .bool(let v): try container.encode(v)
        case .int(let v): try container.encode(v)
        case .double(let v): try container.encode(v)
        case .string(let v): try container.encode(v)
        case .array(let v): try container.encode(v)
        case .object(let v): try container.encode(v)
        }
    }
}

// MARK: - MultipartFormData (for image uploads)

struct MultipartFormData {
    private var boundary: String
    private var body = Data()

    init() {
        self.boundary = "Boundary-\(UUID().uuidString)"
    }

    var contentType: String {
        "multipart/form-data; boundary=\(boundary)"
    }

    mutating func addField(name: String, value: String) {
        body.append("--\(boundary)\r\n".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"\(name)\"\r\n\r\n".data(using: .utf8)!)
        body.append("\(value)\r\n".data(using: .utf8)!)
    }

    mutating func addFile(name: String, filename: String, mimeType: String, data: Data) {
        body.append("--\(boundary)\r\n".data(using: .utf8)!)
        body.append("Content-Disposition: form-data; name=\"\(name)\"; filename=\"\(filename)\"\r\n".data(using: .utf8)!)
        body.append("Content-Type: \(mimeType)\r\n\r\n".data(using: .utf8)!)
        body.append(data)
        body.append("\r\n".data(using: .utf8)!)
    }

    func finalize() -> Data {
        var result = body
        result.append("--\(boundary)--\r\n".data(using: .utf8)!)
        return result
    }
}
