import SwiftUI

/// AsyncImage variant that refetches a fresh URL on failure.
///
/// S3 presigned URLs expire after 1 hour. If the iOS app caches a gallery response and the
/// user returns later, AsyncImage fails silently with 403 and shows an empty placeholder.
/// This view asks `refresh` for a fresh URL on failure, retries once automatically, and
/// exposes tap-to-retry + logs the error via DebugLog so failures are diagnosable.
struct RefreshableAsyncImage<Content: View, Placeholder: View>: View {
    let initialURL: String?
    let refresh: () async -> String?
    let logTag: String
    let content: (Image) -> Content
    let placeholder: () -> Placeholder

    @State private var currentURL: String?
    @State private var attempt = 0
    @State private var isRefreshing = false
    @State private var didAutoRefresh = false

    init(
        initialURL: String?,
        logTag: String = "IMAGE",
        refresh: @escaping () async -> String?,
        @ViewBuilder content: @escaping (Image) -> Content,
        @ViewBuilder placeholder: @escaping () -> Placeholder
    ) {
        self.initialURL = initialURL
        self.logTag = logTag
        self.refresh = refresh
        self.content = content
        self.placeholder = placeholder
        _currentURL = State(initialValue: initialURL)
    }

    var body: some View {
        Group {
            if let s = currentURL, let url = URL(string: s) {
                AsyncImage(url: url, transaction: Transaction(animation: .default)) { phase in
                    switch phase {
                    case .success(let img):
                        content(img)
                    case .failure(let error):
                        failureView(error: error)
                    case .empty:
                        placeholder()
                    @unknown default:
                        placeholder()
                    }
                }
                .id(attempt)
            } else {
                placeholder()
            }
        }
        .onChange(of: initialURL) { _, new in
            currentURL = new
            didAutoRefresh = false
            attempt += 1
        }
    }

    private func failureView(error: Error) -> some View {
        ZStack {
            placeholder()
            if !didAutoRefresh || isRefreshing {
                Color.clear // auto-retry path, no UI
            } else {
                Button {
                    Task { await performRefresh() }
                } label: {
                    Image(systemName: "arrow.clockwise")
                        .font(.caption)
                        .padding(8)
                        .background(.ultraThinMaterial, in: Circle())
                }
                .buttonStyle(.plain)
            }
        }
        .task(id: attempt) {
            guard !didAutoRefresh else { return }
            DebugLog.write("AsyncImage FAILED (attempt \(attempt), url=\(currentURL ?? "nil")): \(error)", tag: logTag)
            didAutoRefresh = true
            await performRefresh()
        }
    }

    private func performRefresh() async {
        guard !isRefreshing else { return }
        isRefreshing = true
        defer { isRefreshing = false }
        if let fresh = await refresh() {
            currentURL = fresh
            attempt += 1
        } else {
            DebugLog.write("AsyncImage refresh returned nil", tag: logTag)
        }
    }
}
