import SwiftUI
import Charts

struct MetaAudienceTabView: View {
    @Environment(MetaAdsDashboardViewModel.self) private var vm
    @State private var selectedState: MetaStatePerformance?

    var body: some View {
        VStack(spacing: 20) {
            if vm.isLoadingAudience && vm.ageBreakdown.isEmpty {
                DashboardSkeleton()
            } else {
                if !vm.ageBreakdown.isEmpty {
                    demographicBars(title: "Age", icon: "person.crop.circle", data: vm.ageBreakdown)
                }
                if !vm.genderBreakdown.isEmpty {
                    demographicBars(title: "Gender", icon: "person.2", data: vm.genderBreakdown)
                }
                if !vm.ageGenderHeatmap.isEmpty {
                    ageGenderHeatmapCard
                }
                if !vm.platformBreakdown.isEmpty {
                    demographicBars(title: "Platform", icon: "square.stack.3d.up", data: vm.platformBreakdown)
                }
                if !vm.interestBreakdown.isEmpty {
                    demographicBars(title: "Interest Targeting", icon: "target", data: Array(vm.interestBreakdown.prefix(10)))
                }
                if !vm.locationBreakdown.isEmpty {
                    demographicBars(title: "Location Targeting", icon: "mappin.and.ellipse", data: Array(vm.locationBreakdown.prefix(10)))
                }
                if !vm.states.isEmpty {
                    statesCard
                }
                if !vm.radiusBands.isEmpty {
                    radiusBandsCard
                }
                if !vm.dmaMarkets.isEmpty {
                    dmaCard
                }
            }
        }
        .task { await vm.loadAudience() }
        .sheet(item: $selectedState) { state in
            MetaStateDetailSheet(state: state, cities: vm.cities)
        }
    }

    // MARK: - Demographic bars (shared for age/gender/platform/interest/location)

    private func demographicBars(title: String, icon: String, data: [MetaDemographic]) -> some View {
        let maxLeads = Double(data.map(\.leads).max() ?? 1)
        return DashboardCard(title: title, icon: icon) {
            VStack(spacing: 8) {
                ForEach(data) { entry in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(entry.segment)
                                .font(.caption)
                                .fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            Spacer()
                            Text("\(entry.leads) · \(SynthFormat.currency(entry.cpl)) CPL")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextSecondary)
                        }
                        GeometryReader { geo in
                            let w = maxLeads > 0 ? (Double(entry.leads) / maxLeads) * geo.size.width : 0
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(LinearGradient.clPrimaryGradient)
                                    .frame(width: max(2, w))
                            }
                        }
                        .frame(height: 8)
                        HStack {
                            Text("\(SynthFormat.currency(entry.spend)) spend")
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                            Spacer()
                            Text("\(String(format: "%.1f", entry.percentage))%")
                                .font(.system(size: 10, weight: .semibold))
                                .foregroundStyle(Color.clCyan)
                        }
                    }
                }
            }
        }
    }

    // MARK: - Age × Gender heatmap

    private var ageGenderHeatmapCard: some View {
        let rows = vm.ageGenderHeatmap
        let allCPLs = rows.flatMap { [$0.maleCpl, $0.femaleCpl] }.filter { $0 > 0 }
        let maxCPL = allCPLs.max() ?? 1
        let minCPL = allCPLs.min() ?? 0

        return DashboardCard(title: "Age × Gender CPL", icon: "grid") {
            VStack(spacing: 6) {
                // Header
                HStack(spacing: 8) {
                    Text("")
                        .frame(width: 60, alignment: .leading)
                    Text("Male")
                        .font(.caption2).fontWeight(.semibold)
                        .foregroundStyle(Color.clTextSecondary)
                        .frame(maxWidth: .infinity)
                    Text("Female")
                        .font(.caption2).fontWeight(.semibold)
                        .foregroundStyle(Color.clTextSecondary)
                        .frame(maxWidth: .infinity)
                }
                ForEach(rows) { row in
                    HStack(spacing: 8) {
                        Text(row.ageGroup)
                            .font(.caption).fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .frame(width: 60, alignment: .leading)
                        heatCell(row.maleCpl, min: minCPL, max: maxCPL)
                        heatCell(row.femaleCpl, min: minCPL, max: maxCPL)
                    }
                }
                // Legend
                HStack(spacing: 4) {
                    Text("Low CPL").font(.system(size: 9)).foregroundStyle(Color.clTextTertiary)
                    ForEach([0.2, 0.4, 0.6, 0.8, 1.0], id: \.self) { intensity in
                        RoundedRectangle(cornerRadius: 2)
                            .fill(Color.clError.opacity(intensity))
                            .frame(width: 14, height: 10)
                    }
                    Text("High CPL").font(.system(size: 9)).foregroundStyle(Color.clTextTertiary)
                }
                .padding(.top, 4)
            }
        }
    }

    private func heatCell(_ cpl: Double, min: Double, max: Double) -> some View {
        let intensity: Double = {
            if cpl <= 0 { return 0 }
            if max == min { return 0.5 }
            return (cpl - min) / (max - min)
        }()
        let bg = cpl <= 0 ? Color.clNavy500.opacity(0.3) : Color.clError.opacity(0.15 + intensity * 0.65)
        return ZStack {
            RoundedRectangle(cornerRadius: 6).fill(bg)
            Text(cpl > 0 ? SynthFormat.currency(cpl) : "—")
                .font(.system(size: 10, weight: .semibold))
                .foregroundStyle(cpl > 0 ? Color.clTextPrimary : Color.clTextTertiary)
        }
        .frame(height: 28)
        .frame(maxWidth: .infinity)
    }

    // MARK: - States

    private var statesCard: some View {
        let sorted = vm.states.sorted { $0.leads > $1.leads }
        let maxLeads = Double(sorted.first?.leads ?? 1)
        return DashboardCard(title: "States (\(sorted.count))", icon: "map") {
            VStack(spacing: 0) {
                ForEach(sorted) { s in
                    Button {
                        Haptics.selection()
                        selectedState = s
                    } label: {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text("\(s.stateCode) · \(s.stateName)")
                                    .font(.caption).fontWeight(.medium)
                                    .foregroundStyle(Color.clTextPrimary)
                                Spacer()
                                Text("\(s.leads) leads")
                                    .font(.caption).fontWeight(.semibold)
                                    .foregroundStyle(Color.clCyan)
                                Image(systemName: "chevron.right")
                                    .font(.caption2)
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            GeometryReader { geo in
                                let w = maxLeads > 0 ? Double(s.leads) / maxLeads * geo.size.width : 0
                                ZStack(alignment: .leading) {
                                    RoundedRectangle(cornerRadius: 3).fill(Color.clNavy500.opacity(0.3))
                                    RoundedRectangle(cornerRadius: 3).fill(LinearGradient.clPrimaryGradient).frame(width: max(2, w))
                                }
                            }
                            .frame(height: 6)
                            HStack(spacing: 10) {
                                Text(SynthFormat.currency(s.spend))
                                Text("·")
                                Text("\(SynthFormat.currency(s.cpl)) CPL")
                                Text("·")
                                Text("\(String(format: "%.1f", s.percentage))%")
                            }
                            .font(.system(size: 10))
                            .foregroundStyle(Color.clTextTertiary)
                        }
                        .padding(.vertical, 8)
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    if s.id != sorted.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    // MARK: - Radius bands

    private var radiusBandsCard: some View {
        let maxLeads = Double(vm.radiusBands.map(\.leads).max() ?? 1)
        return DashboardCard(title: "Radius Bands", icon: "scope") {
            VStack(spacing: 8) {
                ForEach(vm.radiusBands) { b in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(b.band)
                                .font(.caption).fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(b.cityCount) cities")
                                .font(.system(size: 9))
                                .padding(.horizontal, 5).padding(.vertical, 1)
                                .background(Color.clPrimary.opacity(0.15))
                                .foregroundStyle(Color.clPrimary)
                                .clipShape(Capsule())
                            Spacer()
                            Text("\(b.leads) · \(SynthFormat.currency(b.cpl)) CPL")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextSecondary)
                        }
                        GeometryReader { geo in
                            let w = maxLeads > 0 ? Double(b.leads) / maxLeads * geo.size.width : 0
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3).fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 3).fill(LinearGradient.clPrimaryGradient).frame(width: max(2, w))
                            }
                        }
                        .frame(height: 6)
                    }
                }
            }
        }
    }

    // MARK: - DMA

    private var dmaCard: some View {
        let sorted = vm.dmaMarkets.sorted { $0.leads > $1.leads }
        return DashboardCard(title: "DMA Markets\(sorted.first?.isEstimated == true ? " (est.)" : "")", icon: "tv") {
            VStack(spacing: 0) {
                ForEach(sorted.prefix(15)) { d in
                    VStack(alignment: .leading, spacing: 2) {
                        HStack {
                            Text(d.dmaName)
                                .font(.caption).fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                                .lineLimit(1)
                            if d.cityCount > 0 {
                                Text("\(d.cityCount) cities")
                                    .font(.system(size: 9))
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            Spacer()
                            Text("\(d.leads)")
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clCyan)
                        }
                        HStack(spacing: 10) {
                            Text(SynthFormat.currency(d.spend))
                            Text("·")
                            Text("\(SynthFormat.currency(d.cpl)) CPL")
                            Text("·")
                            Text("\(String(format: "%.1f", d.percentage))%")
                        }
                        .font(.system(size: 10))
                        .foregroundStyle(Color.clTextTertiary)
                    }
                    .padding(.vertical, 8)
                    if d.id != sorted.prefix(15).last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }
}
