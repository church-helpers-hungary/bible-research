import SwiftUI

/// Verses for reading. Tagged words carry a faint dotted line and open the panel (names in cyan);
/// the open word is marked. One verse per line or flowing text; with the interlinear lines or a
/// parallel translation every verse gets its own block.
struct VersesView: View {
    @Environment(AppState.self) private var state
    var verses: [PassageVerse]
    var translation: String
    var numbers = true
    var titles = false
    var marked: (PassageVerse) -> Color? = { $0.is_hit == true ? .yellow.opacity(0.28) : nil }
    var parallel: [String: String] = [:]
    var parallelID = ""
    var size: Font = .title3

    var body: some View {
        let block = state.interlinear || !parallel.isEmpty || (state.verseBreaks && verses.count > 1)
        Group {
            if block {
                VStack(alignment: .leading, spacing: state.interlinear ? 12 : 4) {
                    ForEach(Array(verses.enumerated()), id: \.element.id) { i, v in
                        if titles, let t = v.title, i == 0 || verses[i - 1].title != t { heading(t) }
                        if v.gap_before == true { Text("…").foregroundStyle(.tertiary) }
                        if state.interlinear {
                            InterlinearVerse(verse: v, translation: translation, number: numbers ? v.verse_num : nil)
                        } else {
                            verseText(v)
                        }
                        if let p = parallel[v.osis] {
                            let rtl = parallelID == "wlc"
                            Text("\(Text(labelOf(parallelID).uppercased()).font(.caption2).foregroundStyle(.tertiary)) \(p)")
                                .font(.body).foregroundStyle(.secondary)
                                .multilineTextAlignment(rtl ? .trailing : .leading)
                                .frame(maxWidth: .infinity, alignment: rtl ? .trailing : .leading)
                                .environment(\.layoutDirection, rtl ? .rightToLeft : .leftToRight)
                        }
                    }
                }
            } else {
                // flowing text: one paragraph per section heading
                VStack(alignment: .leading, spacing: 4) {
                    ForEach(sections, id: \.first!.id) { sec in
                        if titles, let t = sec[0].title { heading(t) }
                        sec.dropFirst().reduce(verseText(sec[0])) { Text("\($0) \(verseText($1))") }
                    }
                }
            }
        }
        .font(size)
        .fontDesign(.serif)
        .lineSpacing(5)
        .tint(.primary)
        .textRenderer(HighlightRenderer())
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// A marked verse (search hit, expected verse) gets its highlight drawn behind the glyphs only;
    /// a background colour on the text would run to the screen edge where a line wraps.
    private func verseText(_ v: PassageVerse) -> Text {
        let t = Text(line(v))
        return marked(v).map { t.customAttribute(Highlight(color: $0)) } ?? t
    }

    private var sections: [[PassageVerse]] {
        guard titles else { return verses.isEmpty ? [] : [verses] }
        return verses.reduce(into: [[PassageVerse]]()) { acc, v in
            if let last = acc.last?.last, last.title == v.title { acc[acc.count - 1].append(v) } else { acc.append([v]) }
        }
    }

    private func heading(_ t: String) -> some View {
        Text(t).font(.subheadline.weight(.semibold)).italic().foregroundStyle(.secondary).fontDesign(.default).padding(.top, 12)
    }

    private func line(_ v: PassageVerse) -> AttributedString {
        var s = AttributedString()
        if numbers && verses.count > 1 {
            var n = AttributedString("\(v.verse_num)\u{2009}")
            n.font = .caption2.weight(.medium)
            n.baselineOffset = 6
            n.foregroundColor = .secondary
            s += n
        }
        if let words = v.words, !words.isEmpty {
            for w in words {
                var a = AttributedString(w.surface)
                if let url = wordURL(w, osis: v.osis) {
                    a.link = url
                    a.underlineStyle = Text.LineStyle(pattern: .dot, color: w.entity != nil ? .cyan.opacity(0.7) : .gray.opacity(0.5))
                    let on = w.entity.map { $0 == state.selectedEntity } ?? (w.strong == state.selectedStrong)
                    if on { a.backgroundColor = .orange.opacity(0.3) }
                }
                s += a + AttributedString(" ")
            }
            s.characters.removeLast() // no space after the verse: the highlight ends with the text
        } else {
            s += AttributedString(v.text)
        }
        return s
    }
}

struct Highlight: TextAttribute { var color: Color }

/// Draws each highlighted run's own box (like the web's box-decoration-clone), then the text.
struct HighlightRenderer: TextRenderer {
    func draw(layout: Text.Layout, in ctx: inout GraphicsContext) {
        for line in layout {
            // neighbouring highlighted runs on one line (each word is its own run) become one box
            var boxes: [(rect: CGRect, color: Color)] = []
            for run in line {
                guard let h = run[Highlight.self] else { continue }
                let r = run.typographicBounds.rect
                if let last = boxes.last, last.color == h.color, r.minX - last.rect.maxX < 1 {
                    boxes[boxes.count - 1].rect = last.rect.union(r)
                } else {
                    boxes.append((r, h.color))
                }
            }
            for b in boxes { ctx.fill(Path(roundedRect: b.rect.insetBy(dx: -2, dy: -1), cornerRadius: 3), with: .color(b.color)) }
            for run in line { ctx.draw(run) }
        }
    }
}

/// One verse as stacked words: the translation's word, then (if asked) its English meaning and the
/// original Greek / Hebrew word. Words sharing one original word show the lower lines only once.
struct InterlinearVerse: View {
    @Environment(AppState.self) private var state
    @Environment(\.openURL) private var openURL
    var verse: PassageVerse
    var translation: String
    var number: Int?
    @State private var words: [WordToken]?

    var body: some View {
        let english = translation == "bsb" || translation == "kjv" // the English line would repeat the text
        Group {
            if let words, !words.isEmpty {
                FlowLayout(spacing: 10, lineSpacing: 8) {
                    if let number { Text("\(number)").font(.caption2).foregroundStyle(.secondary) }
                    ForEach(Array(words.enumerated()), id: \.offset) { i, w in
                        let sameAsNext = i < words.count - 1 && w.token_pos != nil && words[i + 1].token_pos == w.token_pos
                        let token = Token(surface: w.surface, strong: w.strong, pos: w.token_pos, entity: w.entity)
                        let on = w.entity.map { $0 == state.selectedEntity } ?? (w.strong != nil && w.strong == state.selectedStrong)
                        Button {
                            if let url = wordURL(token, osis: verse.osis) { openURL(url) }
                        } label: {
                            VStack(alignment: .leading, spacing: 1) {
                                Text(w.surface)
                                if state.glossLine && !english {
                                    Text(!sameAsNext ? w.en ?? " " : " ").font(.caption).italic().foregroundStyle(.secondary).fontDesign(.default)
                                }
                                if state.origLine {
                                    Text(!sameAsNext ? w.orig?.surface ?? " " : " ").font(.body).foregroundStyle(.orange)
                                }
                            }
                            .padding(2)
                            .background(on ? Color.orange.opacity(0.25) : .clear, in: .rect(cornerRadius: 4))
                        }
                        .buttonStyle(.plain)
                        .disabled(w.strong == nil && w.entity == nil)
                        .help(w.orig?.translit ?? "")
                    }
                }
            } else {
                Text(verse.text).foregroundStyle(words == nil ? .secondary : .primary)
            }
        }
        .task(id: verse.osis + translation) { words = try? await API.verseWords(verse.osis, translation: translation) }
    }
}

/// One search result: a verse, a verse with its neighbours, or a whole section. "More" widens it
/// step by step inside its chapter; then the chapter and the whole book open in the reader.
struct PassageView: View {
    @Environment(AppState.self) private var state
    var passage: Passage
    var expected: [String: Color] = [:]

    @State private var verses: [PassageVerse] = []
    @State private var widened = false
    @State private var chapterDone = false
    @State private var busy = false
    @State private var error: String?
    @State private var related: [RelatedPassage] = []
    @State private var openRelated: String?
    @State private var parallel: [String: String] = [:]
    @State private var copied = false

    private let step = 3 // verses added on each side per tap on "more"
    private var parts: [String] { passage.anchor_osis.split(separator: ".").map(String.init) }
    private var tr: String { state.tr }
    private var par: String { state.parallel != tr ? state.parallel : "" }
    private var sameChapter: Bool { passage.verses.allSatisfy { $0.osis.split(separator: ".")[1] == parts[1] } }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            VersesView(verses: verses.isEmpty ? passage.verses : verses, translation: tr, marked: mark,
                       parallel: parallel, parallelID: resolveParallel(par, book: parts[0]))
            relatedSection
            actions
            if let error { Text(error).font(.caption).foregroundStyle(.red) }
            if state.technical { technical }
        }
        .padding(.vertical, 18)
        .task(id: passage.id + tr) { await reset() }
        .task(id: verses.map(\.osis).joined() + par) {
            parallel = await API.parallelTexts(verses.map(\.osis), par: par)
        }
    }

    private func mark(_ v: PassageVerse) -> Color? {
        expected[v.osis] ?? ((verses.count > 1 && v.is_hit == true) ? .yellow.opacity(0.28) : nil)
    }

    private var header: some View {
        HStack(alignment: .firstTextBaseline) {
            Text(passage.ref).font(.subheadline.weight(.semibold))
            if let t = passage.title { Text(t).font(.subheadline).italic().foregroundStyle(.secondary).lineLimit(1) }
            Spacer()
            if verses.count > 1 {
                Button(state.t("Versenként új sor", "One verse per line"), systemImage: state.verseBreaks ? "text.justify.left" : "list.number") { state.verseBreaks.toggle() }
                    .labelStyle(.iconOnly)
            }
            Button(copied ? state.t("másolva", "copied") : state.t("másol", "copy"), systemImage: copied ? "checkmark" : "doc.on.doc", action: copy)
                .labelStyle(.iconOnly)
                .contentTransition(.symbolEffect(.replace))
        }
        .buttonStyle(.borderless)
        .foregroundStyle(.secondary)
    }

    // related passages (cross-references): one quiet line; a reference opens its text below
    @ViewBuilder private var relatedSection: some View {
        if !related.isEmpty {
            FlowLayout(spacing: 6, lineSpacing: 4) {
                Text(state.t("Kapcsolódó:", "Related:")).foregroundStyle(.secondary)
                ForEach(related) { r in
                    Button {
                        withAnimation { openRelated = openRelated == r.osis ? nil : r.osis }
                    } label: {
                        Text(r.ref + (state.technical ? " \(r.votes)" : "")).fontWeight(openRelated == r.osis ? .semibold : .regular)
                    }
                    .help((r.section ?? "") + " · \(r.votes) " + state.t("szavazat (OpenBible)", "votes (OpenBible)"))
                }
            }
            .font(.caption)
            .buttonStyle(.borderless)
            if let r = related.first(where: { $0.osis == openRelated }) {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(alignment: .firstTextBaseline) {
                        Text(r.ref).font(.caption.weight(.semibold))
                        if let s = r.section { Text(s).font(.caption).italic().foregroundStyle(.secondary) }
                        Button(state.t("a fejezet →", "chapter →")) { state.openChapter(r.osis) }.font(.caption).buttonStyle(.borderless)
                    }
                    VersesView(verses: r.verses, translation: tr, marked: { _ in nil }, size: .body)
                }
                .padding(.leading, 10)
                .overlay(alignment: .leading) { Rectangle().fill(.quaternary).frame(width: 2) }
            }
        }
    }

    // never more than two buttons: first one step, then that step plus the next
    private var actions: some View {
        HStack(spacing: 8) {
            if !widened && passage.truncated {
                Button(busy ? "…" : (state.hu ? "az egész szakasz (\(passage.total_verses) vers)" : "whole section (\(passage.total_verses) verses)"), action: showAll)
            } else if sameChapter && !chapterDone {
                Button(busy ? "…" : state.t("+ több vers", "+ more verses"), action: more)
                if widened { readChapter }
            } else {
                readChapter
                if widened { Button(state.t("a teljes könyv", "whole book")) { state.tab = .reader; state.readerPath = [.book(parts[0])] } }
            }
        }
        .buttonStyle(.glass)
        .controlSize(.small)
        .disabled(busy)
    }

    private var technical: some View {
        let ranks = passage.ranks.map { r in r.sorted { $0.key < $1.key }.map { " · \($0.key) #\($0.value)" }.joined() }
        let scores = ranks.map { " · RRF \(passage.score) · cos \(passage.vector_cosine ?? 0)\($0)" } ?? " · TF-IDF \(passage.score)"
        return Text("#\(passage.rank) · \(passage.view)\(passage.match.map { " · \($0)" } ?? "")" + scores)
            .font(.caption2.monospaced()).foregroundStyle(.secondary)
    }

    private var readChapter: some View {
        Button(state.hu ? "a fejezet olvasása (\(parts[1]).)" : "read chapter \(parts[1])") {
            state.openChapter("\(parts[0]).\(parts[1]).\(passage.verses.first?.verse_num ?? 1)")
        }
    }

    // a new result (or another translation) replaces what is shown
    private func reset() async {
        verses = passage.verses
        widened = false
        chapterDone = false
        error = nil
        if tr != passage.translation { await localize() }
        // a looked-up reference: every verse is a source; a search: the verses it found
        let hits = passage.verses.filter { passage.match == "reference" || $0.is_hit == true }.map(\.osis)
        related = (try? await API.related(hits.isEmpty ? [passage.anchor_osis] : hits, exclude: passage.verses.map(\.osis), translation: tr)) ?? []
    }

    // the same verses in the chosen translation
    private func localize() async {
        var got: [String: PassageVerse] = [:]
        for bc in Set(passage.verses.map { $0.osis.split(separator: ".").prefix(2).joined(separator: ".") }) {
            let p = bc.split(separator: ".")
            guard let ch = try? await API.chapter(String(p[0]), Int(p[1]) ?? 1, translation: tr) else { return } // keep the search translation
            for v in ch.verses { got[v.osis] = v }
        }
        verses = passage.verses.map { v in
            guard let o = got[v.osis] else { return v }
            var n = v
            (n.ref, n.text, n.words) = (o.ref, o.text, o.words ?? [])
            return n
        }
    }

    private var hits: Set<String> { Set(passage.verses.filter { $0.is_hit == true }.map(\.osis)) }

    private func showAll() {
        Task {
            busy = true
            defer { busy = false }
            do {
                let res = try await API.context(passage.anchor_osis, scope: "pericope", translation: tr)
                verses = res.verses.map { var v = $0; v.is_hit = hits.contains(v.osis); return v }
                widened = true
            } catch { self.error = error.localizedDescription }
        }
    }

    // a few verses before and after, inside the chapter, until the chapter is whole
    private func more() {
        Task {
            busy = true
            defer { busy = false }
            do {
                let ch = try await API.chapter(parts[0], Int(parts[1]) ?? 1, translation: tr)
                let nums = verses.map(\.verse_num)
                let lo = max(1, (nums.min() ?? 1) - step), hi = min(ch.verses.count, (nums.max() ?? 1) + step)
                verses = ch.verses.filter { (lo...hi).contains($0.verse_num) }.map { var v = $0; v.is_hit = hits.contains(v.osis); return v }
                chapterDone = lo == 1 && hi == ch.verses.count
                widened = true
            } catch { self.error = error.localizedDescription }
        }
    }

    private func copy() {
        let many = verses.count > 1
        copyToClipboard("\(passage.ref) (\(labelOf(tr)))\n" + verses.map { (many ? "\($0.verse_num) " : "") + $0.text }.joined(separator: state.verseBreaks ? "\n" : " "))
        copied = true
        Task { try? await Task.sleep(for: .seconds(2)); copied = false }
    }
}
