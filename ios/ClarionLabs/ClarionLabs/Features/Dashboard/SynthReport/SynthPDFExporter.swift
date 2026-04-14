import SwiftUI
import PDFKit

/// Renders a SwiftUI view to a multi-page PDF using ImageRenderer (iOS 16+).
/// Used by SynthReport export — user taps export → we render the current tab
/// off-screen at fixed width, slice it into letter-sized pages, and hand the
/// resulting PDF to ShareLink.
@MainActor
enum SynthPDFExporter {
    /// US Letter portrait at 72 dpi.
    static let pageWidth: CGFloat = 612
    static let pageHeight: CGFloat = 792
    static let pageMargin: CGFloat = 24

    /// Render a SwiftUI view to a PDF file in the temporary directory.
    /// Returns the URL on success, nil on failure. Fixed-width rendering at 612pt
    /// so the single-column dashboard layout matches the letter-page width.
    static func export<V: View>(
        view: V,
        filename: String
    ) -> URL? {
        let renderWidth = pageWidth - (pageMargin * 2)
        let renderer = ImageRenderer(content:
            view
                .environment(\.colorScheme, .dark)
                .frame(width: renderWidth, alignment: .top)
                .padding(pageMargin)
                .background(Color.black)
        )
        renderer.scale = 2.0

        guard let uiImage = renderer.uiImage else { return nil }

        let imageSize = uiImage.size
        let targetWidth = pageWidth
        let scale = targetWidth / imageSize.width
        let scaledHeight = imageSize.height * scale

        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("\(filename)-\(Int(Date().timeIntervalSince1970)).pdf")

        let pageRect = CGRect(x: 0, y: 0, width: pageWidth, height: pageHeight)
        UIGraphicsBeginPDFContextToFile(url.path, pageRect, nil)

        // Slice the tall rendered image into letter-height pages.
        var yOffset: CGFloat = 0
        let pageCount = Int(ceil(scaledHeight / pageHeight))
        for _ in 0..<pageCount {
            UIGraphicsBeginPDFPage()
            uiImage.draw(in: CGRect(
                x: 0,
                y: -yOffset,
                width: targetWidth,
                height: scaledHeight
            ))
            yOffset += pageHeight
        }

        UIGraphicsEndPDFContext()
        return url
    }
}

// MARK: - Share sheet helper

/// Bridges `UIActivityViewController` so we can share PDFs. `ShareLink` is
/// nicer but doesn't handle a transient URL that appears after async work.
struct SynthShareSheet: UIViewControllerRepresentable {
    let items: [Any]

    func makeUIViewController(context: Context) -> UIActivityViewController {
        UIActivityViewController(activityItems: items, applicationActivities: nil)
    }

    func updateUIViewController(_ uiViewController: UIActivityViewController, context: Context) {}
}
