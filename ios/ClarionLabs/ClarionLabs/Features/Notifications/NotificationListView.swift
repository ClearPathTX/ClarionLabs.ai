import SwiftUI
import os

private let notificationsLog = Logger(subsystem: "com.clarionlabs.ios", category: "Notifications")

@MainActor @Observable
final class NotificationListViewModel {
    var notifications: [AppNotification] = []
    var isLoading = false
    var error: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) { self.apiClient = apiClient }

    func load() async {
        isLoading = true
        do {
            notifications = try await apiClient.request(.notifications(limit: 50, unreadOnly: nil, notificationType: nil))
        } catch {
            self.error = error.localizedDescription
        }
        isLoading = false
    }

    func markRead(_ id: Int) async {
        do {
            try await apiClient.requestVoid(.markNotificationRead(notificationId: id))
            if let idx = notifications.firstIndex(where: { $0.id == id }) {
                notifications[idx].isRead = true
            }
        } catch {
            notificationsLog.error("Failed to mark read: \(error.localizedDescription, privacy: .public)")
        }
    }

    func markAllRead() async {
        do {
            try await apiClient.requestVoid(.markAllNotificationsRead)
            for i in notifications.indices {
                notifications[i].isRead = true
            }
        } catch {
            notificationsLog.error("Failed to mark all read: \(error.localizedDescription, privacy: .public)")
        }
    }
}

struct NotificationListView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: NotificationListViewModel?
    let focusId: Int?

    init(focusId: Int? = nil) {
        self.focusId = focusId
    }

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                if vm.isLoading && vm.notifications.isEmpty {
                    NotificationListSkeleton()
                } else if vm.notifications.isEmpty {
                    EmptyStateView(icon: "bell.slash", title: "No Notifications", subtitle: "You're all caught up")
                } else {
                    list(vm)
                }
            }
        }
        .navigationTitle("Notifications")
        .navigationBarTitleDisplayMode(.inline)
        .toolbarColorScheme(.dark, for: .navigationBar)
        .toolbar {
            if let vm = viewModel, vm.notifications.contains(where: { !($0.isRead ?? true) }) {
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Mark All Read") {
                        Task { await vm.markAllRead() }
                    }
                    .font(.caption)
                    .foregroundStyle(Color.clCyan)
                }
            }
        }
        .task {
            if viewModel == nil {
                let vm = NotificationListViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.load()
                if let focusId {
                    await vm.markRead(focusId)
                }
            }
        }
    }

    @ViewBuilder
    private func list(_ vm: NotificationListViewModel) -> some View {
        ScrollViewReader { proxy in
            List {
                ForEach(vm.notifications) { notification in
                    NotificationRow(notification: notification, isFocused: notification.id == focusId)
                        .id(notification.id)
                        .listRowBackground(notification.isRead == true ? Color.clSurface : Color.clNavy700)
                        .listRowSeparatorTint(Color.clBorder)
                        .onTapGesture {
                            Task { await vm.markRead(notification.id) }
                        }
                }
            }
            .listStyle(.plain)
            .scrollContentBackground(.hidden)
            .refreshable { await vm.load() }
            .task(id: vm.notifications.count) {
                guard let focusId, vm.notifications.contains(where: { $0.id == focusId }) else { return }
                withAnimation { proxy.scrollTo(focusId, anchor: .center) }
            }
        }
    }
}

struct NotificationRow: View {
    let notification: AppNotification
    var isFocused: Bool = false

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: iconFor(notification.notificationType))
                .font(.title3)
                .foregroundStyle(isFocused ? Color.clCyan : (notification.isRead == true ? Color.clTextTertiary : Color.clCyan))
                .frame(width: 32)

            VStack(alignment: .leading, spacing: 4) {
                Text(notification.title ?? "Notification")
                    .font(.subheadline)
                    .fontWeight(notification.isRead == true ? .regular : .semibold)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(1)

                if let body = notification.message {
                    Text(body)
                        .font(.caption)
                        .foregroundStyle(Color.clTextSecondary)
                        .lineLimit(2)
                }

                if let date = notification.createdAt {
                    Text(date.formatted(.relative(presentation: .named)))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }

            Spacer()

            if notification.isRead != true {
                Circle()
                    .fill(Color.clCyan)
                    .frame(width: 8, height: 8)
            }
        }
        .padding(.vertical, 4)
        .accessibilityElement(children: .combine)
        .accessibilityLabel(accessibilityDescription)
        .accessibilityHint(notification.isRead == true ? "" : "Unread. Double tap to mark as read.")
    }

    private var accessibilityDescription: String {
        var parts: [String] = []
        if notification.isRead != true { parts.append("Unread") }
        if let title = notification.title { parts.append(title) }
        if let message = notification.message { parts.append(message) }
        if let date = notification.createdAt { parts.append(date.formatted(.relative(presentation: .named))) }
        return parts.joined(separator: ". ")
    }

    private func iconFor(_ type: String?) -> String {
        switch type?.lowercased() {
        case "lead": return "person.fill.badge.plus"
        case "call": return "phone.fill"
        case "task": return "checklist"
        case "alert": return "exclamationmark.triangle.fill"
        case "sync": return "arrow.triangle.2.circlepath"
        default: return "bell.fill"
        }
    }
}
