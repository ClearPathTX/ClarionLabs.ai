import SwiftUI

/// Renders markdown text with styled tables, headers, code blocks, lists, and prose —
/// matching the web app's ReactMarkdown + tailwind prose styling.
struct MarkdownView: View {
    let text: String

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(Array(parseBlocks(text).enumerated()), id: \.offset) { _, block in
                renderBlock(block)
            }
        }
    }

    // MARK: - Block Parser

    private enum Block {
        case heading(level: Int, text: String)
        case paragraph(text: String)
        case table(headers: [String], rows: [[String]])
        case codeBlock(language: String?, code: String)
        case bulletList(items: [String])
        case numberedList(items: [String])
        case blockquote(text: String)
        case horizontalRule
        case empty
    }

    private func parseBlocks(_ markdown: String) -> [Block] {
        var blocks: [Block] = []
        let lines = markdown.components(separatedBy: "\n")
        var i = 0

        while i < lines.count {
            let line = lines[i]
            let trimmed = line.trimmingCharacters(in: .whitespaces)

            // Empty line
            if trimmed.isEmpty {
                i += 1
                continue
            }

            // Horizontal rule
            if trimmed.allSatisfy({ $0 == "-" || $0 == " " }) && trimmed.filter({ $0 == "-" }).count >= 3 && !trimmed.contains("|") {
                blocks.append(.horizontalRule)
                i += 1
                continue
            }

            // Code block
            if trimmed.hasPrefix("```") {
                let lang = String(trimmed.dropFirst(3)).trimmingCharacters(in: .whitespaces)
                var codeLines: [String] = []
                i += 1
                while i < lines.count && !lines[i].trimmingCharacters(in: .whitespaces).hasPrefix("```") {
                    codeLines.append(lines[i])
                    i += 1
                }
                i += 1 // skip closing ```
                blocks.append(.codeBlock(language: lang.isEmpty ? nil : lang, code: codeLines.joined(separator: "\n")))
                continue
            }

            // Heading
            if trimmed.hasPrefix("#") {
                let level = trimmed.prefix(while: { $0 == "#" }).count
                if level <= 6 {
                    let text = String(trimmed.dropFirst(level)).trimmingCharacters(in: .whitespaces)
                    blocks.append(.heading(level: level, text: text))
                    i += 1
                    continue
                }
            }

            // Table detection — line contains | and next line is separator
            if trimmed.contains("|") && i + 1 < lines.count {
                let nextTrimmed = lines[i + 1].trimmingCharacters(in: .whitespaces)
                if nextTrimmed.contains("|") && nextTrimmed.contains("-") && isTableSeparator(nextTrimmed) {
                    // Parse table
                    let headers = parseTableRow(trimmed)
                    i += 2 // skip header + separator
                    var rows: [[String]] = []
                    while i < lines.count {
                        let rowLine = lines[i].trimmingCharacters(in: .whitespaces)
                        if rowLine.contains("|") && !rowLine.isEmpty {
                            rows.append(parseTableRow(rowLine))
                            i += 1
                        } else {
                            break
                        }
                    }
                    blocks.append(.table(headers: headers, rows: rows))
                    continue
                }
            }

            // Bullet list
            if trimmed.hasPrefix("- ") || trimmed.hasPrefix("* ") || trimmed.hasPrefix("• ") {
                var items: [String] = []
                while i < lines.count {
                    let listLine = lines[i].trimmingCharacters(in: .whitespaces)
                    if listLine.hasPrefix("- ") || listLine.hasPrefix("* ") || listLine.hasPrefix("• ") {
                        items.append(String(listLine.dropFirst(2)))
                        i += 1
                    } else if listLine.isEmpty {
                        i += 1
                        break
                    } else {
                        break
                    }
                }
                blocks.append(.bulletList(items: items))
                continue
            }

            // Numbered list
            if let _ = trimmed.firstMatch(of: /^\d+\.\s/) {
                var items: [String] = []
                while i < lines.count {
                    let listLine = lines[i].trimmingCharacters(in: .whitespaces)
                    if let match = listLine.firstMatch(of: /^\d+\.\s(.*)/) {
                        items.append(String(match.1))
                        i += 1
                    } else if listLine.isEmpty {
                        i += 1
                        break
                    } else {
                        break
                    }
                }
                blocks.append(.numberedList(items: items))
                continue
            }

            // Blockquote
            if trimmed.hasPrefix("> ") {
                var quoteLines: [String] = []
                while i < lines.count {
                    let qLine = lines[i].trimmingCharacters(in: .whitespaces)
                    if qLine.hasPrefix("> ") {
                        quoteLines.append(String(qLine.dropFirst(2)))
                        i += 1
                    } else {
                        break
                    }
                }
                blocks.append(.blockquote(text: quoteLines.joined(separator: "\n")))
                continue
            }

            // Paragraph — collect lines until empty line or special line
            var paraLines: [String] = []
            while i < lines.count {
                let pLine = lines[i]
                let pTrimmed = pLine.trimmingCharacters(in: .whitespaces)
                if pTrimmed.isEmpty || pTrimmed.hasPrefix("#") || pTrimmed.hasPrefix("```") ||
                   pTrimmed.hasPrefix("- ") || pTrimmed.hasPrefix("* ") || pTrimmed.hasPrefix("> ") ||
                   (pTrimmed.contains("|") && i + 1 < lines.count && isTableSeparator(lines[i + 1].trimmingCharacters(in: .whitespaces))) {
                    break
                }
                paraLines.append(pLine)
                i += 1
            }
            if !paraLines.isEmpty {
                blocks.append(.paragraph(text: paraLines.joined(separator: "\n")))
            }
        }

        return blocks
    }

    private func isTableSeparator(_ line: String) -> Bool {
        let stripped = line.replacingOccurrences(of: " ", with: "")
        return stripped.contains("|") && stripped.contains("-") &&
               stripped.allSatisfy({ $0 == "|" || $0 == "-" || $0 == ":" || $0 == " " })
    }

    private func parseTableRow(_ line: String) -> [String] {
        line.split(separator: "|", omittingEmptySubsequences: false)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
    }

    // MARK: - Block Renderers

    @ViewBuilder
    private func renderBlock(_ block: Block) -> some View {
        switch block {
        case .heading(let level, let text):
            renderHeading(level: level, text: text)
        case .paragraph(let text):
            renderInlineText(text)
                .padding(.vertical, 4)
        case .table(let headers, let rows):
            renderTable(headers: headers, rows: rows)
                .padding(.vertical, 8)
        case .codeBlock(_, let code):
            renderCodeBlock(code)
                .padding(.vertical, 6)
        case .bulletList(let items):
            renderBulletList(items)
                .padding(.vertical, 4)
        case .numberedList(let items):
            renderNumberedList(items)
                .padding(.vertical, 4)
        case .blockquote(let text):
            renderBlockquote(text)
                .padding(.vertical, 6)
        case .horizontalRule:
            Rectangle()
                .fill(Color.clCyan.opacity(0.2))
                .frame(height: 1)
                .padding(.vertical, 12)
        case .empty:
            EmptyView()
        }
    }

    // MARK: - Heading

    @ViewBuilder
    private func renderHeading(level: Int, text: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            renderInlineText(text)
                .font(headingFont(level))
                .fontWeight(.bold)
                .foregroundStyle(Color(red: 0.65, green: 0.93, blue: 1.0)) // cyan-300
                .padding(.top, level == 1 ? 16 : (level == 2 ? 12 : 8))
                .padding(.bottom, level == 1 ? 8 : (level == 2 ? 6 : 4))

            if level <= 2 {
                Rectangle()
                    .fill(Color.clCyan.opacity(level == 1 ? 0.3 : 0.2))
                    .frame(height: 1)
                    .padding(.bottom, 4)
            }
        }
    }

    private func headingFont(_ level: Int) -> Font {
        switch level {
        case 1: return .title2
        case 2: return .title3
        case 3: return .headline
        default: return .subheadline
        }
    }

    // MARK: - Inline Text (bold, italic, code, links)

    @ViewBuilder
    private func renderInlineText(_ text: String) -> some View {
        Text(LocalizedStringKey(text))
            .font(.body)
            .lineSpacing(4)
            .foregroundStyle(Color(red: 0.95, green: 0.96, blue: 0.98)) // gray-100
    }

    // MARK: - Table

    @ViewBuilder
    private func renderTable(headers: [String], rows: [[String]]) -> some View {
        VStack(spacing: 0) {
            // Header row
            HStack(spacing: 0) {
                ForEach(Array(headers.enumerated()), id: \.offset) { idx, header in
                    Text(header.uppercased())
                        .font(.caption2)
                        .fontWeight(.bold)
                        .tracking(0.5)
                        .foregroundStyle(Color(red: 0.65, green: 0.95, blue: 0.98)) // cyan-200
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 10)
                        .padding(.vertical, 8)
                        .background(Color.clear)

                    if idx < headers.count - 1 {
                        Rectangle()
                            .fill(Color.clCyan.opacity(0.4))
                            .frame(width: 1)
                    }
                }
            }
            .background(
                LinearGradient(
                    colors: [Color(red: 0.03, green: 0.57, blue: 0.7).opacity(0.9), Color(red: 0.02, green: 0.37, blue: 0.46).opacity(0.7)],
                    startPoint: .leading,
                    endPoint: .trailing
                )
            )

            // Separator
            Rectangle()
                .fill(Color.clCyan.opacity(0.5))
                .frame(height: 2)

            // Data rows
            ForEach(Array(rows.enumerated()), id: \.offset) { rowIdx, row in
                HStack(spacing: 0) {
                    ForEach(Array(row.enumerated()), id: \.offset) { colIdx, cell in
                        Text(LocalizedStringKey(cell))
                            .font(.system(size: 13))
                            .foregroundStyle(Color(red: 0.95, green: 0.96, blue: 0.98))
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 10)
                            .padding(.vertical, 8)

                        if colIdx < row.count - 1 {
                            Rectangle()
                                .fill(Color.clCyan.opacity(0.2))
                                .frame(width: 1)
                        }
                    }
                }
                .background(Color(red: 0.06, green: 0.09, blue: 0.16).opacity(0.5))

                if rowIdx < rows.count - 1 {
                    Rectangle()
                        .fill(Color.clCyan.opacity(0.3))
                        .frame(height: 1)
                }
            }
        }
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(Color.clCyan.opacity(0.4), lineWidth: 1)
        )
        .shadow(color: Color(red: 0, green: 0.3, blue: 0.3).opacity(0.3), radius: 8)
    }

    // MARK: - Code Block

    @ViewBuilder
    private func renderCodeBlock(_ code: String) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            Text(code)
                .font(.system(size: 13, design: .monospaced))
                .foregroundStyle(Color(red: 0.65, green: 0.93, blue: 1.0)) // cyan-300
                .padding(14)
        }
        .background(Color.clNavy800)
        .clipShape(RoundedRectangle(cornerRadius: 8))
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(Color.clCyan.opacity(0.3), lineWidth: 1)
        )
    }

    // MARK: - Lists

    @ViewBuilder
    private func renderBulletList(_ items: [String]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(items.enumerated()), id: \.offset) { _, item in
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Circle()
                        .fill(Color.clCyan.opacity(0.6))
                        .frame(width: 5, height: 5)
                        .padding(.top, 6)
                    renderInlineText(item)
                }
            }
        }
        .padding(.leading, 8)
    }

    @ViewBuilder
    private func renderNumberedList(_ items: [String]) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            ForEach(Array(items.enumerated()), id: \.offset) { idx, item in
                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text("\(idx + 1).")
                        .font(.system(size: 15))
                        .foregroundStyle(Color.clCyan.opacity(0.6))
                        .frame(width: 20, alignment: .trailing)
                    renderInlineText(item)
                }
            }
        }
        .padding(.leading, 4)
    }

    // MARK: - Blockquote

    @ViewBuilder
    private func renderBlockquote(_ text: String) -> some View {
        HStack(spacing: 0) {
            Rectangle()
                .fill(Color.clCyan)
                .frame(width: 3)

            renderInlineText(text)
                .italic()
                .foregroundStyle(Color(red: 0.75, green: 0.8, blue: 0.85)) // gray-300
                .padding(.leading, 12)
                .padding(.vertical, 4)
        }
    }
}
