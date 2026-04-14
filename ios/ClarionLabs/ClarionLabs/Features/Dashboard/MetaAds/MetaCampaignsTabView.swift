import SwiftUI

struct MetaCampaignsTabView: View {
    @Environment(MetaAdsDashboardViewModel.self) private var vm

    var body: some View {
        VStack(spacing: 20) {
            if vm.isLoadingCampaigns && vm.allCampaigns.isEmpty {
                DashboardSkeleton()
            } else {
                if !vm.pacingData.isEmpty {
                    pacingCard
                }
                if !vm.allCampaigns.isEmpty {
                    allCampaignsCard
                }
                if !vm.topAdsLeads.isEmpty {
                    topAdsCard(title: "Top Ads by Leads", icon: "flame", ads: vm.topAdsLeads, metric: .leads)
                }
                if !vm.topAdsEfficiency.isEmpty {
                    topAdsCard(title: "Top Ads by Efficiency", icon: "bolt.fill", ads: vm.topAdsEfficiency, metric: .efficiency)
                }
            }
        }
        .task { await vm.loadCampaigns() }
    }

    // MARK: - Pacing

    private var pacingCard: some View {
        DashboardCard(title: "Campaign Pacing", icon: "speedometer") {
            VStack(spacing: 0) {
                ForEach(vm.pacingData) { p in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(p.campaignName)
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            pacingBadge(p.pacingStatus)
                        }
                        HStack(spacing: 6) {
                            Text("\(SynthFormat.currency(p.todaySpend)) / \(SynthFormat.currency(p.budgetAmount)) \(p.budgetType)")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                            Spacer()
                            Text(p.dataLabel)
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clTextTertiary)
                        }
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(pacingColor(p.pacingStatus))
                                    .frame(width: max(2, geo.size.width * min(1.0, p.pacingPct / 100.0)))
                                if p.expectedPct > 0, p.expectedPct <= 100 {
                                    Rectangle()
                                        .fill(Color.clTextPrimary.opacity(0.6))
                                        .frame(width: 1.5, height: 10)
                                        .offset(x: geo.size.width * (p.expectedPct / 100.0))
                                }
                            }
                        }
                        .frame(height: 10)
                        HStack(spacing: 12) {
                            Text(String(format: "Pacing %.0f%%", p.pacingPct))
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundStyle(pacingColor(p.pacingStatus))
                            if p.deliveryRate > 0 {
                                Text(String(format: "Delivery %.0f%%", p.deliveryRate))
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            Spacer()
                        }
                    }
                    .padding(.vertical, 10)
                    if p.id != vm.pacingData.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    private func pacingBadge(_ status: String) -> some View {
        let label: String = {
            switch status {
            case "on_track": return "ON TRACK"
            case "underpacing": return "UNDER"
            case "overpacing": return "OVER"
            case "no_budget": return "NO BUDGET"
            case "paused": return "PAUSED"
            default: return status.uppercased()
            }
        }()
        let color = pacingColor(status)
        return Text(label)
            .font(.system(size: 9, weight: .bold))
            .padding(.horizontal, 5).padding(.vertical, 2)
            .background(color.opacity(0.18))
            .foregroundStyle(color)
            .clipShape(Capsule())
    }

    private func pacingColor(_ status: String) -> Color {
        switch status {
        case "on_track": return .clSuccess
        case "underpacing": return .clWarning
        case "overpacing": return .clError
        case "paused", "no_budget": return .clTextTertiary
        default: return .clCyan
        }
    }

    // MARK: - All campaigns

    private var allCampaignsCard: some View {
        DashboardCard(title: "All Campaigns (\(vm.allCampaigns.count))", icon: "megaphone") {
            VStack(spacing: 0) {
                ForEach(vm.allCampaigns) { c in
                    VStack(alignment: .leading, spacing: 6) {
                        HStack {
                            Text(c.campaignName ?? "Unknown")
                                .font(.subheadline)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            if let s = c.status {
                                Text(s.uppercased())
                                    .font(.system(size: 9, weight: .bold))
                                    .padding(.horizontal, 5).padding(.vertical, 2)
                                    .background((s.uppercased() == "ACTIVE" ? Color.clSuccess : Color.clTextTertiary).opacity(0.18))
                                    .foregroundStyle(s.uppercased() == "ACTIVE" ? Color.clSuccess : Color.clTextTertiary)
                                    .clipShape(Capsule())
                            }
                        }
                        HStack(spacing: 12) {
                            MetricPill(label: "Spend", value: SynthFormat.currency(c.spend))
                            MetricPill(label: "Leads", value: "\(c.leads ?? 0)")
                            MetricPill(label: "CPL", value: SynthFormat.currency(c.cpl))
                            MetricPill(label: "CTR", value: String(format: "%.2f%%", c.ctr ?? 0))
                            MetricPill(label: "Impr", value: SynthFormat.int(c.impressions))
                        }
                    }
                    .padding(.vertical, 10)
                    if c.id != vm.allCampaigns.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Top ads

    enum AdMetric { case leads, efficiency }

    private func topAdsCard(title: String, icon: String, ads: [MetaAd], metric: AdMetric) -> some View {
        DashboardCard(title: title, icon: icon) {
            VStack(spacing: 0) {
                ForEach(ads) { ad in
                    HStack(spacing: 10) {
                        if let thumb = ad.thumbnailUrl, let url = URL(string: thumb) {
                            AsyncImage(url: url) { img in
                                img.resizable().scaledToFill()
                            } placeholder: {
                                Color.clNavy500.opacity(0.3)
                            }
                            .frame(width: 44, height: 44)
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        } else {
                            RoundedRectangle(cornerRadius: 8)
                                .fill(Color.clNavy500.opacity(0.3))
                                .frame(width: 44, height: 44)
                                .overlay(
                                    Image(systemName: ad.mediaType == "video" ? "video" : "photo")
                                        .font(.caption)
                                        .foregroundStyle(Color.clTextTertiary)
                                )
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            Text(ad.adName ?? "Unknown")
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Text(ad.campaignName ?? "")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextTertiary)
                                .lineLimit(1)
                        }

                        Spacer()

                        VStack(alignment: .trailing, spacing: 2) {
                            if metric == .leads {
                                Text("\(ad.leads ?? 0) leads")
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(Color.clCyan)
                                Text("\(SynthFormat.currency(ad.cpl)) CPL")
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextSecondary)
                            } else {
                                Text("\(SynthFormat.currency(ad.cpl)) CPL")
                                    .font(.caption)
                                    .fontWeight(.semibold)
                                    .foregroundStyle(Color.clCyan)
                                Text("\(ad.leads ?? 0) leads · \(SynthFormat.currency(ad.spend))")
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextSecondary)
                            }
                        }
                    }
                    .padding(.vertical, 8)
                    if ad.id != ads.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }
}
