import SwiftUI

struct MetaImageDetailSheet: View {
    let imageHash: String
    let initialImage: MetaMediaImage

    @Environment(MetaAdsDashboardViewModel.self) private var vm
    @Environment(\.dismiss) private var dismiss
    @State private var detail: MetaImagePerformance?
    @State private var isLoading = true

    var body: some View {
        NavigationStack {
            ZStack {
                Color.clBackground.ignoresSafeArea()

                ScrollView {
                    VStack(spacing: 16) {
                        imagePreview

                        if isLoading && detail == nil {
                            ProgressView().tint(Color.clCyan).padding(.top, 20)
                        } else if let d = detail {
                            if d.hasDirectPerformance {
                                performanceCard(d.performance)
                            } else if let note = d.dataNote {
                                noDataCard(note)
                            }

                            linkMethodCard(d)

                            if let creatives = d.creatives, creatives.count > 0 {
                                creativesCard(creatives)
                            }

                            if let ctx = d.accountContext {
                                accountContextCard(ctx, imageCount: d.accountImageCount)
                            }
                        }

                        Spacer().frame(height: 20)
                    }
                    .padding(.horizontal, 16)
                    .padding(.top, 12)
                }
            }
            .navigationTitle("Image Detail")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }
                }
            }
            .task {
                detail = await vm.loadImagePerformance(imageHash: imageHash)
                isLoading = false
            }
        }
    }

    // MARK: - Preview

    private var imagePreview: some View {
        let urlString = detail?.imageUrl ?? initialImage.url
        return ZStack {
            RoundedRectangle(cornerRadius: 16)
                .fill(Color.clSurface)

            RefreshableAsyncImage(
                initialURL: urlString,
                logTag: "META_IMAGE_DETAIL",
                refresh: {
                    // Prefer the performance endpoint (it returns a fresh presigned imageUrl);
                    // fall back to the gallery refresh.
                    if let fresh = await vm.loadImagePerformance(imageHash: imageHash)?.imageUrl {
                        return fresh
                    }
                    return await vm.refreshGalleryImageURL(imageHash: imageHash)
                }
            ) { img in
                img.resizable().scaledToFit()
            } placeholder: {
                if urlString == nil {
                    Image(systemName: "photo")
                        .font(.largeTitle)
                        .foregroundStyle(Color.clTextTertiary)
                } else {
                    ProgressView().tint(Color.clCyan)
                }
            }
            .padding(12)
        }
        .frame(height: 240)
    }

    // MARK: - Performance

    private func performanceCard(_ p: MetaImagePerfPerformance) -> some View {
        DashboardCard(title: "Performance", icon: "chart.bar") {
            LazyVGrid(columns: [GridItem(.flexible()), GridItem(.flexible())], spacing: 10) {
                perfCell("Spend", SynthFormat.currency(p.spend))
                perfCell("Leads", "\(p.leads)")
                perfCell("CPL", SynthFormat.currency(p.cpl))
                perfCell("CTR", String(format: "%.2f%%", p.ctr))
                perfCell("Impressions", SynthFormat.int(p.impressions))
                perfCell("Clicks", SynthFormat.int(p.clicks))
            }
        }
    }

    private func perfCell(_ label: String, _ value: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label.uppercased())
                .font(.system(size: 9, weight: .semibold))
                .foregroundStyle(Color.clTextTertiary)
            Text(value)
                .font(.subheadline).fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.clBackground)
        .clipShape(RoundedRectangle(cornerRadius: 10))
    }

    private func noDataCard(_ note: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Image(systemName: "info.circle")
                .foregroundStyle(Color.clWarning)
                .padding(.top, 2)
            Text(note)
                .font(.caption)
                .foregroundStyle(Color.clTextSecondary)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(12)
        .background(Color.clWarning.opacity(0.1))
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    private func linkMethodCard(_ d: MetaImagePerformance) -> some View {
        let pair: (String, String, Color) = {
            switch d.linkMethod {
            case "creative": return ("Creative link", "Linked via creative_id bridge", .clCyan)
            case "direct": return ("Direct link", "Ads reference image_hash directly", .clSuccess)
            case "both": return ("Dual link", "Linked via creative and direct hash", .clSuccess)
            default: return ("Orphaned", "No ads reference this image", .clTextTertiary)
            }
        }()
        return HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text(pair.0.uppercased())
                    .font(.system(size: 10, weight: .bold))
                    .foregroundStyle(pair.2)
                Text(pair.1)
                    .font(.caption2)
                    .foregroundStyle(Color.clTextSecondary)
            }
            Spacer()
            Text("\(d.adsLinked) ads")
                .font(.caption).fontWeight(.semibold)
                .foregroundStyle(Color.clTextPrimary)
        }
        .padding(12)
        .background(Color.clSurface)
        .clipShape(RoundedRectangle(cornerRadius: 12))
    }

    private func creativesCard(_ creatives: MetaImagePerfCreatives) -> some View {
        DashboardCard(title: "Creatives (\(creatives.count))", icon: "rectangle.stack") {
            VStack(spacing: 0) {
                ForEach(creatives.details) { c in
                    VStack(alignment: .leading, spacing: 4) {
                        if let h = c.headline, !h.isEmpty {
                            Text(h)
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                        } else if let n = c.name {
                            Text(n)
                                .font(.caption).fontWeight(.semibold)
                                .foregroundStyle(Color.clTextPrimary)
                        }
                        if let b = c.body, !b.isEmpty {
                            Text(b)
                                .font(.caption)
                                .foregroundStyle(Color.clTextSecondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        HStack(spacing: 6) {
                            if let cta = c.ctaType, !cta.isEmpty {
                                Text(cta.replacingOccurrences(of: "_", with: " "))
                                    .font(.system(size: 9, weight: .bold))
                                    .padding(.horizontal, 5).padding(.vertical, 2)
                                    .background(Color.clPrimary.opacity(0.15))
                                    .foregroundStyle(Color.clPrimary)
                                    .clipShape(Capsule())
                            }
                            if let url = c.linkUrl, !url.isEmpty {
                                Text(url)
                                    .font(.system(size: 10))
                                    .foregroundStyle(Color.clCyan)
                                    .lineLimit(1)
                            }
                        }
                    }
                    .padding(.vertical, 8)
                    if c.id != creatives.details.last?.id {
                        Divider().background(Color.clBorder)
                    }
                }
            }
        }
    }

    private func accountContextCard(_ ctx: MetaImagePerfAccountContext, imageCount: Int?) -> some View {
        DashboardCard(title: "Account Context", icon: "square.stack") {
            VStack(spacing: 10) {
                HStack(spacing: 12) {
                    MetricPill(label: "Total Spend", value: SynthFormat.currency(ctx.totalSpend))
                    MetricPill(label: "Total Leads", value: "\(ctx.totalLeads)")
                    MetricPill(label: "Avg CPL", value: SynthFormat.currency(ctx.avgCpl))
                    MetricPill(label: "Avg CTR", value: String(format: "%.2f%%", ctx.avgCtr))
                }
                HStack(spacing: 12) {
                    MetricPill(label: "Ads", value: "\(ctx.totalAds)")
                    if let n = imageCount {
                        MetricPill(label: "Images", value: "\(n)")
                    }
                    MetricPill(label: "Impr", value: SynthFormat.int(ctx.totalImpressions))
                    MetricPill(label: "Clicks", value: SynthFormat.int(ctx.totalClicks))
                }
            }
        }
    }
}
