import SwiftUI

/// CRM Kanban board — horizontally scrolling status columns with lead cards.
/// Matches the 6-column pipeline from the web app.
struct CRMKanbanView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: CRMKanbanViewModel?

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                kanbanBoard(vm)
            } else {
                ProgressView()
                    .tint(Color.clCyan)
            }
        }
        .task {
            if viewModel == nil {
                let vm = CRMKanbanViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.load()
            }
        }
    }

    @ViewBuilder
    private func kanbanBoard(_ vm: CRMKanbanViewModel) -> some View {
        VStack(spacing: 0) {
            if vm.isLoading && vm.allLeads.isEmpty {
                KanbanBoardSkeleton()
            } else {
                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(alignment: .top, spacing: 12) {
                        ForEach(KanbanColumn.allCases) { column in
                            kanbanColumn(column, leads: vm.leads(for: column), vm: vm)
                        }
                    }
                    .padding(.horizontal, 16)
                    .padding(.vertical, 12)
                }
                .refreshable { await vm.load() }
            }

            if let error = vm.error {
                errorBanner(error, vm: vm)
            }
        }
    }

    // MARK: - Column

    @ViewBuilder
    private func kanbanColumn(_ column: KanbanColumn, leads: [LeadListItem], vm: CRMKanbanViewModel) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            // Header
            HStack(spacing: 8) {
                Circle()
                    .fill(column.color)
                    .frame(width: 8, height: 8)
                Text(column.title)
                    .font(.caption)
                    .fontWeight(.bold)
                    .foregroundStyle(Color.clTextPrimary)
                    .textCase(.uppercase)
                Text("\(leads.count)")
                    .font(.caption2)
                    .fontWeight(.bold)
                    .foregroundStyle(column.color)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(column.color.opacity(0.15))
                    .clipShape(Capsule())
                Spacer()
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            .background(column.color.opacity(0.08))
            .clipShape(RoundedRectangle(cornerRadius: 8))

            // Cards
            ScrollView(.vertical, showsIndicators: false) {
                LazyVStack(spacing: 8) {
                    ForEach(leads) { lead in
                        NavigationLink {
                            CRMLeadDetailView(leadId: lead.id)
                        } label: {
                            kanbanCard(lead, column: column, vm: vm)
                        }
                        .buttonStyle(.plain)
                    }

                    if leads.isEmpty {
                        Text("No leads")
                            .font(.caption)
                            .foregroundStyle(Color.clTextTertiary)
                            .frame(maxWidth: .infinity)
                            .padding(.vertical, 20)
                    }
                }
            }
        }
        .frame(width: 260)
    }

    // MARK: - Card

    @ViewBuilder
    private func kanbanCard(_ lead: LeadListItem, column: KanbanColumn, vm: CRMKanbanViewModel) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            // Name + hotlist
            HStack {
                Text(lead.displayName)
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .foregroundStyle(Color.clTextPrimary)
                    .lineLimit(1)
                Spacer()
                if lead.isHotlist == true {
                    Image(systemName: "flame.fill")
                        .font(.caption)
                        .foregroundStyle(.orange)
                }
            }

            // Campaign
            if let campaign = lead.campaignName {
                Text(campaign)
                    .font(.caption)
                    .foregroundStyle(Color.clTextSecondary)
                    .lineLimit(1)
            }

            // Bottom row: badges + date
            HStack(spacing: 6) {
                if lead.vobVerified == true {
                    miniTag("VOB", color: .purple)
                }
                if lead.admitted == true {
                    miniTag("ADM", color: .green)
                }
                Spacer()
                if let date = lead.leadCreatedAt {
                    Text(date.formatted(.dateTime.month(.abbreviated).day()))
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
            }
        }
        .padding(10)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(column.color.opacity(0.2), lineWidth: 1)
        )
        .contextMenu {
            ForEach(KanbanColumn.allCases.filter { $0.status != lead.status }) { target in
                Button {
                    Task { await vm.moveLead(lead, to: target) }
                } label: {
                    Label("Move to \(target.title)", systemImage: target.icon)
                }
            }
        }
        .accessibilityElement(children: .combine)
        .accessibilityLabel("\(lead.displayName), \(column.title) column\(lead.campaignName.map { ", \($0)" } ?? "")")
        .accessibilityHint("Long press to move to another status")
    }

    @ViewBuilder
    private func miniTag(_ text: String, color: Color) -> some View {
        Text(text)
            .font(.system(size: 9, weight: .bold))
            .foregroundStyle(color)
            .padding(.horizontal, 5)
            .padding(.vertical, 2)
            .background(color.opacity(0.15))
            .clipShape(RoundedRectangle(cornerRadius: 4))
    }

    @ViewBuilder
    private func errorBanner(_ error: String, vm: CRMKanbanViewModel) -> some View {
        HStack {
            Image(systemName: "exclamationmark.triangle")
                .foregroundStyle(Color.clError)
            Text(error)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
                .lineLimit(1)
            Spacer()
            Button("Retry") { Task { await vm.load() } }
                .font(.caption)
                .foregroundStyle(Color.clCyan)
        }
        .padding(10)
        .background(Color.clError.opacity(0.1))
    }
}

// MARK: - Kanban ViewModel

@MainActor @Observable
final class CRMKanbanViewModel {
    var allLeads: [LeadListItem] = []
    var isLoading = false
    var error: String?

    private let apiClient: APIClient

    init(apiClient: APIClient) {
        self.apiClient = apiClient
    }

    func load() async {
        isLoading = true
        error = nil
        do {
            // Fetch all leads (no status filter) — same approach as web
            let response: LeadsListResponse = try await apiClient.request(
                .crmLeads(
                    page: 1,
                    pageSize: AppConstants.Pagination.kanbanBulkPageSize,
                    status: nil,
                    search: nil,
                    sortBy: "lead_created_at",
                    sortOrder: "desc",
                    dateFrom: nil,
                    dateTo: nil,
                    assignedTo: nil,
                    vobVerified: nil,
                    admitted: nil,
                    campaignId: nil,
                    leadSource: nil,
                    includeDeleted: nil
                )
            )
            allLeads = response.leads
        } catch {
            self.error = error.localizedDescription
        }
        isLoading = false
    }

    func leads(for column: KanbanColumn) -> [LeadListItem] {
        allLeads.filter { ($0.status ?? "new").lowercased() == column.status }
    }

    func moveLead(_ lead: LeadListItem, to target: KanbanColumn) async {
        // Optimistic update
        if let idx = allLeads.firstIndex(where: { $0.id == lead.id }) {
            allLeads[idx].status = target.status
        }
        Haptics.medium()

        do {
            let _: LeadDetail = try await apiClient.request(
                .crmUpdateLead(leadId: lead.id, body: LeadUpdateRequest(status: target.status))
            )
        } catch {
            // Revert on failure
            if let idx = allLeads.firstIndex(where: { $0.id == lead.id }) {
                allLeads[idx].status = lead.status
            }
            self.error = "Failed to update status"
        }
    }
}

// MARK: - Kanban Column Enum

enum KanbanColumn: String, CaseIterable, Identifiable, Sendable {
    case new, contacted, vob, qualified, admitted, lost

    var id: String { rawValue }
    var status: String { rawValue }

    var title: String {
        switch self {
        case .new: return "New"
        case .contacted: return "Contacted"
        case .vob: return "VOB"
        case .qualified: return "Qualified"
        case .admitted: return "Admitted"
        case .lost: return "Lost"
        }
    }

    var color: Color {
        switch self {
        case .new: return .blue
        case .contacted: return .cyan
        case .vob: return .purple
        case .qualified: return .orange
        case .admitted: return .green
        case .lost: return .red
        }
    }

    var icon: String {
        switch self {
        case .new: return "sparkles"
        case .contacted: return "phone.arrow.up.right"
        case .vob: return "checkmark.shield"
        case .qualified: return "star"
        case .admitted: return "heart.fill"
        case .lost: return "xmark.circle"
        }
    }
}
