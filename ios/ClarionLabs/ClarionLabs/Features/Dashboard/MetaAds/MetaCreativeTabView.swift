import SwiftUI

struct MetaCreativeTabView: View {
    @Environment(MetaAdsDashboardViewModel.self) private var vm
    @State private var selectedImage: MetaMediaImage?

    var body: some View {
        VStack(spacing: 20) {
            if vm.isLoadingCreative && vm.ctaPerformance.isEmpty && vm.qualityRankings.isEmpty {
                DashboardSkeleton()
            } else {
                if !vm.dayOfWeekHeatmap.isEmpty {
                    dayOfWeekHeatmapCard
                }
                if !vm.ctaPerformance.isEmpty {
                    ctaCard
                }
                if !vm.qualityRankings.isEmpty {
                    qualityRankingsCard
                }
                if let gallery = vm.mediaGallery, !gallery.images.isEmpty {
                    mediaGalleryCard(gallery)
                }
            }
        }
        .task { await vm.loadCreative() }
        .sheet(item: $selectedImage) { img in
            MetaImageDetailSheet(imageHash: img.imageHash, initialImage: img)
                .environment(vm)
        }
    }

    // MARK: - Day of week × creative type heatmap

    private var dayOfWeekHeatmapCard: some View {
        let rows = vm.dayOfWeekHeatmap
        let creativeTypes = Array(Set(rows.map(\.creativeType))).sorted()
        let days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
        let cpls = rows.map(\.cpl).filter { $0 > 0 }
        let maxCPL = cpls.max() ?? 1
        let minCPL = cpls.min() ?? 0
        func cpl(_ type: String, _ day: String) -> Double? {
            rows.first { $0.creativeType == type && $0.day == day }?.cpl
        }

        return DashboardCard(title: "Day × Creative Type CPL", icon: "calendar") {
            VStack(spacing: 6) {
                HStack(spacing: 4) {
                    Text("").frame(width: 70, alignment: .leading)
                    ForEach(days, id: \.self) { d in
                        Text(d)
                            .font(.system(size: 9, weight: .semibold))
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(maxWidth: .infinity)
                    }
                }
                ForEach(creativeTypes, id: \.self) { type in
                    HStack(spacing: 4) {
                        Text(type.capitalized)
                            .font(.caption).fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .frame(width: 70, alignment: .leading)
                            .lineLimit(1)
                        ForEach(days, id: \.self) { d in
                            heatCell(cpl(type, d), min: minCPL, max: maxCPL)
                        }
                    }
                }
            }
        }
    }

    private func heatCell(_ cpl: Double?, min: Double, max: Double) -> some View {
        let v = cpl ?? 0
        let intensity: Double = {
            if v <= 0 { return 0 }
            if max == min { return 0.5 }
            return (v - min) / (max - min)
        }()
        let bg = v <= 0 ? Color.clNavy500.opacity(0.3) : Color.clError.opacity(0.15 + intensity * 0.65)
        return ZStack {
            RoundedRectangle(cornerRadius: 4).fill(bg)
            Text(v > 0 ? "$\(Int(v))" : "—")
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(v > 0 ? Color.clTextPrimary : Color.clTextTertiary)
        }
        .frame(height: 26)
        .frame(maxWidth: .infinity)
    }

    // MARK: - CTA

    private var ctaCard: some View {
        let sorted = vm.ctaPerformance.sorted { $0.leads > $1.leads }
        let maxLeads = Double(sorted.first?.leads ?? 1)
        return DashboardCard(title: "CTA Performance", icon: "hand.point.right") {
            VStack(spacing: 10) {
                ForEach(sorted) { c in
                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text(c.ctaType.replacingOccurrences(of: "_", with: " ").capitalized)
                                .font(.caption).fontWeight(.medium)
                                .foregroundStyle(Color.clTextPrimary)
                            Text("\(c.usageCount) ads")
                                .font(.system(size: 9))
                                .foregroundStyle(Color.clTextTertiary)
                            Spacer()
                            Text("\(c.leads) · \(SynthFormat.currency(c.cpl)) CPL")
                                .font(.caption2)
                                .foregroundStyle(Color.clTextSecondary)
                        }
                        GeometryReader { geo in
                            let w = maxLeads > 0 ? Double(c.leads) / maxLeads * geo.size.width : 0
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3).fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 3).fill(LinearGradient.clPrimaryGradient).frame(width: max(2, w))
                            }
                        }
                        .frame(height: 6)
                        HStack {
                            Text(String(format: "CTR %.2f%%", c.ctr))
                                .font(.system(size: 10))
                                .foregroundStyle(Color.clTextTertiary)
                            Spacer()
                        }
                    }
                }
            }
        }
    }

    // MARK: - Quality Rankings

    private var qualityRankingsCard: some View {
        return DashboardCard(title: "Quality Rankings", icon: "checkmark.seal") {
            VStack(spacing: 8) {
                ForEach(vm.qualityRankings) { r in
                    HStack(spacing: 10) {
                        Circle()
                            .fill(qualityColor(r.ranking))
                            .frame(width: 10, height: 10)
                        Text(r.ranking.capitalized)
                            .font(.caption).fontWeight(.medium)
                            .foregroundStyle(Color.clTextPrimary)
                            .frame(width: 100, alignment: .leading)
                        GeometryReader { geo in
                            let w = geo.size.width * r.percentage / 100
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3).fill(Color.clNavy500.opacity(0.3))
                                RoundedRectangle(cornerRadius: 3).fill(qualityColor(r.ranking)).frame(width: max(2, w))
                            }
                        }
                        .frame(height: 8)
                        Text("\(r.adCount) · \(String(format: "%.1f", r.percentage))%")
                            .font(.caption2)
                            .foregroundStyle(Color.clTextSecondary)
                            .frame(width: 80, alignment: .trailing)
                    }
                }
            }
        }
    }

    private func qualityColor(_ ranking: String) -> Color {
        switch ranking.lowercased() {
        case let s where s.contains("above") || s.contains("excellent"): return .clSuccess
        case let s where s.contains("average") || s.contains("good"): return .clCyan
        case let s where s.contains("below") || s.contains("poor"): return .clError
        default: return .clTextTertiary
        }
    }

    // MARK: - Media Gallery

    private func mediaGalleryCard(_ gallery: MetaMediaGalleryResponse) -> some View {
        let accountName = vm.accounts.first(where: { $0.accountId == gallery.accountId })?.name
        let titleSuffix = accountName.map { " — \($0)" } ?? ""
        return DashboardCard(title: "Media Gallery\(titleSuffix) (\(gallery.totalImages) total, \(gallery.images.count) shown)", icon: "photo.on.rectangle.angled") {
            let cols = [GridItem(.flexible(), spacing: 8), GridItem(.flexible(), spacing: 8), GridItem(.flexible(), spacing: 8)]
            LazyVGrid(columns: cols, spacing: 8) {
                ForEach(gallery.images) { img in
                    Button {
                        Haptics.selection()
                        selectedImage = img
                    } label: {
                        ZStack {
                            RoundedRectangle(cornerRadius: 8)
                                .fill(Color.clNavy500.opacity(0.3))
                            RefreshableAsyncImage(
                                initialURL: img.url,
                                logTag: "META_GALLERY",
                                refresh: { await vm.refreshGalleryImageURL(imageHash: img.imageHash) }
                            ) { image in
                                image.resizable().scaledToFill()
                            } placeholder: {
                                Image(systemName: "photo")
                                    .font(.caption)
                                    .foregroundStyle(Color.clTextTertiary)
                            }
                            .clipShape(RoundedRectangle(cornerRadius: 8))
                        }
                        .aspectRatio(1, contentMode: .fit)
                    }
                    .buttonStyle(.plain)
                }
            }
        }
    }
}
