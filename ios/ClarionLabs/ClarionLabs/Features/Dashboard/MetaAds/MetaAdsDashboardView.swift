import SwiftUI

struct MetaAdsDashboardView: View {
    @Environment(APIClient.self) private var apiClient
    @State private var viewModel: MetaAdsDashboardViewModel?
    @State private var selectedTab: MetaAdsTab = .summary
    @State private var showAccountPicker = false

    // Tabs we have implemented
    private let availableTabs: [MetaAdsTab] = [.summary, .campaigns, .audience, .creative, .leads]

    var body: some View {
        ZStack {
            Color.clBackground.ignoresSafeArea()

            if let vm = viewModel {
                content(vm)
            } else {
                ProgressView().tint(Color.clCyan)
            }
        }
        .task {
            if viewModel == nil {
                let vm = MetaAdsDashboardViewModel(apiClient: apiClient)
                viewModel = vm
                await vm.loadAccounts()
                await vm.loadSummary()
            }
        }
    }

    @ViewBuilder
    private func content(_ vm: MetaAdsDashboardViewModel) -> some View {
        ScrollView(showsIndicators: false) {
            VStack(spacing: 16) {
                headerControls(vm)
                tabBar
                tabContent(vm)
                Spacer().frame(height: 20)
            }
            .padding(.horizontal, 16)
        }
        .refreshable {
            switch selectedTab {
            case .summary: await vm.loadSummary()
            case .campaigns: await vm.loadCampaigns()
            case .audience: await vm.loadAudience()
            case .creative: await vm.loadCreative()
            case .leads:
                await vm.loadLeadsStats()
                await vm.loadLeads(reset: true)
            default: break
            }
        }
        .sheet(isPresented: $showAccountPicker) {
            MetaAccountPickerSheet(
                accounts: vm.accounts,
                selected: Binding(get: { vm.selectedAccountId }, set: { vm.selectedAccountId = $0 }),
                onApply: { await vm.onFiltersChanged() }
            )
        }
        .environment(vm)
    }

    // MARK: - Header

    @ViewBuilder
    private func headerControls(_ vm: MetaAdsDashboardViewModel) -> some View {
        VStack(spacing: 10) {
            DateRangePicker(
                selectedPreset: Binding(get: { vm.selectedPreset }, set: { vm.selectedPreset = $0; Task { await vm.onFiltersChanged() } }),
                customStart: Binding(get: { vm.customStart }, set: { vm.customStart = $0; if vm.selectedPreset == .custom { Task { await vm.onFiltersChanged() } } }),
                customEnd: Binding(get: { vm.customEnd }, set: { vm.customEnd = $0; if vm.selectedPreset == .custom { Task { await vm.onFiltersChanged() } } })
            )

            Button {
                Haptics.selection()
                showAccountPicker = true
            } label: {
                HStack(spacing: 8) {
                    Image(systemName: "person.crop.square")
                        .font(.caption)
                        .foregroundStyle(Color.clCyan)
                    Text(vm.selectedAccountLabel)
                        .font(.caption)
                        .foregroundStyle(Color.clTextPrimary)
                    Spacer()
                    Image(systemName: "chevron.down")
                        .font(.caption2)
                        .foregroundStyle(Color.clTextTertiary)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(Color.clSurface)
                .clipShape(RoundedRectangle(cornerRadius: 10))
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .stroke(Color.clNavy500.opacity(0.3), lineWidth: 1)
                )
            }
        }
    }

    // MARK: - Tab bar

    private var tabBar: some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 8) {
                ForEach(availableTabs) { tab in
                    Button {
                        Haptics.selection()
                        selectedTab = tab
                    } label: {
                        HStack(spacing: 6) {
                            Image(systemName: tab.icon).font(.caption2)
                            Text(tab.label).font(.caption).fontWeight(selectedTab == tab ? .semibold : .regular)
                        }
                        .padding(.horizontal, 12)
                        .padding(.vertical, 7)
                        .background(selectedTab == tab ? Color.clPrimary : Color.clSurface)
                        .foregroundStyle(selectedTab == tab ? .white : Color.clTextPrimary)
                        .clipShape(Capsule())
                        .overlay(
                            Capsule().stroke(Color.clNavy500.opacity(selectedTab == tab ? 0 : 0.3), lineWidth: 1)
                        )
                    }
                }
            }
        }
    }

    // MARK: - Tab content

    @ViewBuilder
    private func tabContent(_ vm: MetaAdsDashboardViewModel) -> some View {
        switch selectedTab {
        case .summary: MetaSummaryTabView()
        case .campaigns: MetaCampaignsTabView()
        case .audience: MetaAudienceTabView()
        case .creative: MetaCreativeTabView()
        case .leads: MetaLeadsTabView()
        default:
            VStack(spacing: 8) {
                Image(systemName: "hammer").font(.title2).foregroundStyle(Color.clTextTertiary)
                Text("Coming soon").font(.caption).foregroundStyle(Color.clTextSecondary)
            }
            .frame(maxWidth: .infinity).padding(.top, 40)
        }
    }
}
