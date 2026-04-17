import SwiftUI

struct CRMFilterSheet: View {
    @Bindable var viewModel: CRMLeadListViewModel
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                List {
                    if viewModel.selectedTab == .google {
                        googleFilters
                    } else {
                        metaFilters
                    }

                    dateRangeSection

                    Section {
                        Button("Clear All Filters") {
                            Task {
                                await viewModel.clearFilters()
                                dismiss()
                            }
                        }
                        .foregroundStyle(Color.clError)
                        .listRowBackground(Color.clSurface)
                    }
                }
                .scrollContentBackground(.hidden)
            }
            .navigationTitle("Filters")
            .navigationBarTitleDisplayMode(.inline)
            .toolbarColorScheme(.dark, for: .navigationBar)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button("Cancel") { dismiss() }
                        .foregroundStyle(Color.clTextSecondary)
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button("Apply") {
                        Task {
                            await viewModel.applyFilters()
                            dismiss()
                        }
                    }
                    .fontWeight(.semibold)
                    .foregroundStyle(Color.clCyan)
                }
            }
        }
        .presentationDetents([.medium, .large])
    }

    // MARK: - Google Filters

    @ViewBuilder
    private var googleFilters: some View {
        Section("Status") {
            Picker("Status", selection: Binding(
                get: { viewModel.statusFilter ?? "" },
                set: { viewModel.statusFilter = $0.isEmpty ? nil : $0 }
            )) {
                Text("All").tag("")
                ForEach(leadStatuses, id: \.self) { status in
                    Text(status.capitalized).tag(status)
                }
            }
            .listRowBackground(Color.clSurface)
        }

        Section("VOB Verified") {
            Picker("VOB", selection: Binding(
                get: { vobPickerValue },
                set: { viewModel.vobFilter = $0 == 0 ? nil : ($0 == 1 ? true : false) }
            )) {
                Text("All").tag(0)
                Text("Verified").tag(1)
                Text("Not Verified").tag(2)
            }
            .pickerStyle(.segmented)
            .listRowBackground(Color.clSurface)
        }

        Section("Admitted") {
            Picker("Admitted", selection: Binding(
                get: { admittedPickerValue },
                set: { viewModel.admittedFilter = $0 == 0 ? nil : ($0 == 1 ? true : false) }
            )) {
                Text("All").tag(0)
                Text("Admitted").tag(1)
                Text("Not Admitted").tag(2)
            }
            .pickerStyle(.segmented)
            .listRowBackground(Color.clSurface)
        }

        if !viewModel.availableSources.isEmpty {
            Section("Lead Source") {
                Picker("Source", selection: Binding(
                    get: { viewModel.leadSourceFilter ?? "" },
                    set: { viewModel.leadSourceFilter = $0.isEmpty ? nil : $0 }
                )) {
                    Text("All").tag("")
                    ForEach(viewModel.availableSources, id: \.self) { source in
                        Text(source.capitalized).tag(source)
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }

        let campaigns = viewModel.availableCampaigns
        if !campaigns.isEmpty {
            Section(header: Text("Campaign"), footer: Text("From currently loaded leads")
                .font(.caption2)
                .foregroundStyle(Color.clTextTertiary)) {
                Picker("Campaign", selection: Binding(
                    get: { viewModel.campaignFilter ?? -1 },
                    set: { viewModel.campaignFilter = $0 == -1 ? nil : $0 }
                )) {
                    Text("All").tag(-1)
                    ForEach(campaigns, id: \.id) { campaign in
                        Text(campaign.name).tag(campaign.id)
                    }
                }
                .listRowBackground(Color.clSurface)
            }
        }
    }

    private var vobPickerValue: Int {
        switch viewModel.vobFilter {
        case nil: return 0
        case true: return 1
        case false: return 2
        default: return 0
        }
    }

    private var admittedPickerValue: Int {
        switch viewModel.admittedFilter {
        case nil: return 0
        case true: return 1
        case false: return 2
        default: return 0
        }
    }

    // MARK: - Meta Filters

    @ViewBuilder
    private var metaFilters: some View {
        Section("Status") {
            Picker("Status", selection: Binding(
                get: { viewModel.metaStatusFilter ?? "" },
                set: { viewModel.metaStatusFilter = $0.isEmpty ? nil : $0 }
            )) {
                Text("All").tag("")
                ForEach(metaLeadStatuses, id: \.self) { status in
                    Text(status.replacingOccurrences(of: "_", with: " ").capitalized).tag(status)
                }
            }
            .listRowBackground(Color.clSurface)
        }

        Section("State") {
            TextField("Filter by state (e.g. FL, CA)", text: Binding(
                get: { viewModel.metaStateFilter ?? "" },
                set: { viewModel.metaStateFilter = $0.isEmpty ? nil : $0 }
            ))
            .foregroundStyle(Color.clTextPrimary)
            .listRowBackground(Color.clSurface)
        }
    }

    // MARK: - Date Range

    @ViewBuilder
    private var dateRangeSection: some View {
        Section("Date Range") {
            Picker("Range", selection: $viewModel.dateRange) {
                ForEach(DateRangeOption.allCases, id: \.self) { option in
                    Text(option.rawValue).tag(option)
                }
            }
            .listRowBackground(Color.clSurface)
        }
    }
}
