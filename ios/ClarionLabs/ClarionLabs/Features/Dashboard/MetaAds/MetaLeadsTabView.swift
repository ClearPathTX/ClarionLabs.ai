import SwiftUI

struct MetaLeadsTabView: View {
    @Environment(MetaAdsDashboardViewModel.self) private var vm

    private let statusOptions: [(String?, String)] = [
        (nil, "All"),
        ("new", "New"),
        ("contacted", "Contacted"),
        ("in_progress", "In Progress"),
        ("connected", "Connected"),
        ("vob", "VOB"),
        ("qualified", "Qualified"),
        ("admitted", "Admitted"),
        ("callback", "Callback"),
        ("not_qualified", "Not Qualified"),
        ("lost", "Lost"),
        ("do_not_call", "DNC"),
    ]

    var body: some View {
        VStack(spacing: 16) {
            if let stats = vm.leadsStats {
                statsCard(stats)
            }

            searchAndFilterBar

            if vm.isLoadingLeads && vm.leads.isEmpty {
                DashboardSkeleton()
            } else if vm.leads.isEmpty {
                emptyState
            } else {
                leadsList
            }
        }
        .task {
            await vm.loadLeadsStats()
            if vm.leads.isEmpty { await vm.loadLeads(reset: true) }
        }
    }

    // MARK: - Stats

    private func statsCard(_ stats: MetaLeadStats) -> some View {
        DashboardCard(title: "Lead Stats", icon: "chart.pie") {
            VStack(spacing: 10) {
                HStack(spacing: 12) {
                    statTile(label: "Total", value: "\(stats.total)", color: .clPrimary)
                    statTile(label: "Today", value: "\(stats.today ?? 0)", color: .clCyan)
                    if let byStatus = stats.byStatus {
                        let newCount = byStatus["new"] ?? 0
                        statTile(label: "New", value: "\(newCount)", color: .clSuccess)
                        let qualifiedCount = byStatus["qualified"] ?? 0
                        statTile(label: "Qualified", value: "\(qualifiedCount)", color: .clWarning)
                    }
                }
                if let byStatus = stats.byStatus, !byStatus.isEmpty {
                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            ForEach(byStatus.sorted(by: { $0.value > $1.value }), id: \.key) { status, count in
                                HStack(spacing: 4) {
                                    Text(status.replacingOccurrences(of: "_", with: " ").capitalized)
                                        .font(.system(size: 10))
                                    Text("\(count)")
                                        .font(.system(size: 10, weight: .bold))
                                }
                                .padding(.horizontal, 8).padding(.vertical, 4)
                                .background(Color.clBackground)
                                .foregroundStyle(Color.clTextSecondary)
                                .clipShape(Capsule())
                            }
                        }
                    }
                }
            }
        }
    }

    private func statTile(label: String, value: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label.uppercased())
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(Color.clTextTertiary)
            Text(value)
                .font(.title3).fontWeight(.bold)
                .foregroundStyle(color)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(10)
        .background(Color.clBackground)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    // MARK: - Search & filter

    private var searchAndFilterBar: some View {
        VStack(spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass")
                    .font(.caption)
                    .foregroundStyle(Color.clTextTertiary)
                TextField("Search name, phone, state…", text: Binding(
                    get: { vm.leadSearchText },
                    set: { vm.leadSearchText = $0 }
                ))
                .font(.caption)
                .foregroundStyle(Color.clTextPrimary)
                .submitLabel(.search)
                .onSubmit { Task { await vm.onLeadFiltersChanged() } }
                if !vm.leadSearchText.isEmpty {
                    Button {
                        vm.leadSearchText = ""
                        Task { await vm.onLeadFiltersChanged() }
                    } label: {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundStyle(Color.clTextTertiary)
                    }
                }
            }
            .padding(.horizontal, 10).padding(.vertical, 8)
            .background(Color.clSurface)
            .clipShape(RoundedRectangle(cornerRadius: 10))
            .overlay(
                RoundedRectangle(cornerRadius: 10)
                    .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
            )

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(statusOptions, id: \.1) { (value, label) in
                        Button {
                            Haptics.selection()
                            vm.leadStatusFilter = value
                            Task { await vm.onLeadFiltersChanged() }
                        } label: {
                            Text(label)
                                .font(.caption)
                                .fontWeight(vm.leadStatusFilter == value ? .semibold : .regular)
                                .padding(.horizontal, 10).padding(.vertical, 5)
                                .background(vm.leadStatusFilter == value ? Color.clPrimary : Color.clSurface)
                                .foregroundStyle(vm.leadStatusFilter == value ? .white : Color.clTextPrimary)
                                .clipShape(Capsule())
                                .overlay(
                                    Capsule().stroke(Color.clNavy500.opacity(vm.leadStatusFilter == value ? 0 : 0.3), lineWidth: 1)
                                )
                        }
                    }
                }
            }
        }
    }

    // MARK: - List

    private var leadsList: some View {
        DashboardCard(title: "Leads (\(vm.leadsTotal))", icon: "person.crop.rectangle.stack") {
            VStack(spacing: 0) {
                ForEach(vm.leads) { lead in
                    NavigationLink {
                        MetaLeadDetailView(leadId: lead.id)
                    } label: {
                        MetaLeadRow(lead: lead)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    if lead.id != vm.leads.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }

                if vm.leadsPage < vm.leadsTotalPages {
                    Button {
                        Task { await vm.loadMoreLeads() }
                    } label: {
                        HStack(spacing: 6) {
                            if vm.isLoadingMoreLeads {
                                ProgressView().controlSize(.small).tint(Color.clCyan)
                            } else {
                                Image(systemName: "arrow.down.circle").font(.caption)
                            }
                            Text(vm.isLoadingMoreLeads ? "Loading…" : "Load More")
                                .font(.caption)
                                .fontWeight(.medium)
                        }
                        .foregroundStyle(Color.clCyan)
                        .padding(.vertical, 12)
                        .frame(maxWidth: .infinity)
                    }
                    .buttonStyle(.plain)
                    .disabled(vm.isLoadingMoreLeads)
                }
            }
        }
    }

    // MARK: - Empty

    private var emptyState: some View {
        VStack(spacing: 10) {
            Image(systemName: "person.crop.rectangle.badge.xmark")
                .font(.largeTitle)
                .foregroundStyle(Color.clTextTertiary)
            Text("No leads match the current filter")
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
        }
        .frame(maxWidth: .infinity)
        .padding(.top, 40)
    }
}
