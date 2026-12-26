import SwiftUI

struct ReaderRoot: View {
    @Environment(AppState.self) private var state

    var body: some View {
        @Bindable var state = state
        NavigationStack(path: $state.readerPath) {
            List {
                ForEach([("OT", "Ószövetség", "Old Testament"), ("NT", "Újszövetség", "New Testament")], id: \.0) { id, hu, en in
                    Section(state.t(hu, en)) {
                        ForEach(BOOKS.filter { $0.testament == id }) { b in
                            NavigationLink(state.hu ? b.name_hu : b.name_en, value: ReaderRoute.book(b.osis))
                        }
                    }
                }
            }
            .navigationTitle(state.t("Biblia", "Bible"))
            .navigationDestination(for: ReaderRoute.self) { route in
                switch route {
                case .book(let b): BookView(book: b)
                case .chapter(let b, let c, let marks): ChapterView(book: b, chapter: c, marks: marks)
                }
            }
            .appToolbar()
        }
    }
}

/// The whole book: every chapter, one tap each.
private struct BookView: View {
    @Environment(AppState.self) private var state
    var book: String
    @State private var data: BookResponse?
    @State private var error: String?

    var body: some View {
        ScrollView {
            VStack(alignment: .leading) {
                if let error { Text(error).foregroundStyle(.red) }
                if let data {
                    Text("\(data.chapters) \(state.t("fejezet", "chapters"))").foregroundStyle(.secondary)
                    LazyVGrid(columns: [GridItem(.adaptive(minimum: 52), spacing: 8)], spacing: 8) {
                        ForEach(Array(data.verse_counts.enumerated()), id: \.offset) { i, n in
                            NavigationLink(value: ReaderRoute.chapter(book, i + 1, marks: nil)) {
                                Text("\(i + 1)").monospacedDigit().frame(maxWidth: .infinity)
                            }
                            .buttonStyle(.bordered)
                            .help("\(n) \(state.t("vers", "verses"))")
                        }
                    }
                } else if error == nil {
                    ProgressView().frame(maxWidth: .infinity)
                }
            }
            .readingColumn()
        }
        .navigationTitle(bookName(book, hu: state.hu))
        .appToolbar()
        .task(id: book + state.tr) {
            do { data = try await API.book(book, translation: state.tr) } catch { self.error = error.localizedDescription }
        }
    }
}

/// One chapter, for reading. Tagged words open the panel; marked verses (from a search) are highlighted.
private struct ChapterView: View {
    @Environment(AppState.self) private var state
    var book: String
    var chapter: Int
    var marks: String?
    @State private var data: ChapterResponse?
    @State private var error: String?
    @State private var parallel: [String: String] = [:]

    private var marked: Set<Int> {
        var out = Set<Int>()
        for part in (marks ?? "").split(separator: ",") {
            let ab = part.split(separator: "-").compactMap { Int($0) }
            if let a = ab.first { out.formUnion(a...(ab.count > 1 ? max(a, ab[1]) : a)) }
        }
        return out
    }
    private var par: String { state.parallel != state.tr ? state.parallel : "" }

    var body: some View {
        @Bindable var state = state
        ScrollViewReader { proxy in
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    if let error { Text(error).foregroundStyle(.red) }
                    if let data {
                        VersesView(verses: data.verses, translation: state.tr, titles: true,
                                   marked: { marked.contains($0.verse_num) ? .yellow.opacity(0.28) : nil },
                                   parallel: parallel, parallelID: resolveParallel(par, book: book))
                        HStack {
                            if chapter > 1 { Button("← \(chapter - 1).") { go(chapter - 1) } }
                            Spacer()
                            if chapter < data.chapters { Button("\(chapter + 1). →") { go(chapter + 1) } }
                        }
                        .buttonStyle(.glass)
                        .padding(.vertical)
                    } else if error == nil {
                        ProgressView().frame(maxWidth: .infinity)
                    }
                }
                .readingColumn()
            }
            .onChange(of: data?.verses.first?.osis) {
                // the first marked verse in view (one verse per line gives each verse its own row)
                if let first = marked.min(), let v = data?.verses.first(where: { $0.verse_num == first }) { proxy.scrollTo(v.id, anchor: .center) }
            }
        }
        .navigationTitle("\(bookName(book, hu: state.hu)) \(chapter)")
        .toolbar {
            ToolbarItem {
                Picker(state.t("Fordítás", "Translation"), selection: Binding(get: { state.tr }, set: { state.translationPref[state.lang] = $0 })) {
                    ForEach(state.readingTranslations.filter { $0.lang == state.lang }) { Text($0.label).tag($0.id) }
                }
                .pickerStyle(.menu)
            }
            ToolbarItem {
                Toggle(state.t("Versenként új sor", "One verse per line"), systemImage: "text.justify.left", isOn: $state.verseBreaks)
            }
        }
        .appToolbar()
        .task(id: "\(book)/\(chapter)/\(state.tr)") {
            error = nil
            do { data = try await API.chapter(book, chapter, translation: state.tr) } catch { data = nil; self.error = error.localizedDescription }
        }
        .task(id: "\(book)/\(chapter)/\(par)/\(data == nil)") {
            parallel = await API.parallelTexts(data?.verses.map(\.osis) ?? [], par: par)
        }
    }

    private func go(_ c: Int) {
        state.readerPath[state.readerPath.count - 1] = .chapter(book, c, marks: nil)
    }
}

// MARK: sample questions

/// The reviewed benchmark questions. Picking one runs that search and shows the expected verses
/// next to what came back (primary in green, related in blue).
struct SamplesView: View {
    @Environment(AppState.self) private var state
    @State private var filter = ""
    @State private var lang = "all"
    @State private var scope = "all"

    private var filtered: [EvalQuestion] {
        EVAL_QUESTIONS.filter { q in
            (lang == "all" || q.lang == lang) && (scope == "all" || q.scope == scope)
                && (filter.isEmpty || q.query.localizedCaseInsensitiveContains(filter) || q.id.localizedCaseInsensitiveContains(filter)
                    || q.expected_verses.contains { $0.localizedCaseInsensitiveContains(filter) })
        }
    }

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(filtered) { q in
                        NavigationLink(value: q) {
                            HStack(alignment: .firstTextBaseline) {
                                Text(q.id).font(.caption.monospaced()).foregroundStyle(.secondary)
                                Text(q.query)
                                Spacer()
                                Text(q.lang.uppercased()).font(.caption2).foregroundStyle(.tertiary)
                            }
                        }
                    }
                } footer: {
                    Text(state.hu ? "\(EVAL_QUESTIONS.count) ellenőrzött kérdés az elvárt versekkel. Válassz egyet: lefut a keresés, és a találatok mellett látod, mit vártunk."
                                  : "\(EVAL_QUESTIONS.count) reviewed questions with their expected verses. Pick one: the search runs and the results are shown next to what was expected.")
                }
            }
            .overlay { if filtered.isEmpty { ContentUnavailableView.search } }
            .searchable(text: $filter, prompt: state.t("szűrés…", "filter…"))
            .navigationTitle(state.t("Mintakérdések", "Sample questions"))
            .navigationDestination(for: EvalQuestion.self) { q in SampleRun(question: q, list: filtered) }
            .toolbar {
                ToolbarItem {
                    Menu(state.t("Szűrők", "Filters"), systemImage: "line.3.horizontal.decrease") {
                        Picker(state.t("Nyelv", "Language"), selection: $lang) {
                            Text(state.t("minden nyelv", "all languages")).tag("all")
                            Text("HU").tag("hu")
                            Text("EN").tag("en")
                        }
                        Picker(state.t("Típus", "Type"), selection: $scope) {
                            Text(state.t("minden típus", "all types")).tag("all")
                            Text("narrow").tag("narrow")
                            Text("broad").tag("broad")
                        }
                    }
                }
            }
            .appToolbar()
        }
    }
}

private struct SampleRun: View {
    @Environment(AppState.self) private var state
    @State var question: EvalQuestion
    var list: [EvalQuestion]
    @State private var response: SearchResponse?
    @State private var error: String?

    var body: some View {
        let primary = Set(question.primary_verses ?? question.expected_verses)
        let related = Set(question.related_verses ?? [])
        let colors = Dictionary(uniqueKeysWithValues: primary.map { ($0, Color.green.opacity(0.25)) } + related.subtracting(primary).map { ($0, Color.blue.opacity(0.2)) })
        ScrollView {
            VStack(alignment: .leading, spacing: 10) {
                Text(question.query).font(.title2).fontDesign(.serif)
                Text("\(Text(state.t("elvárt:", "expected:")).foregroundStyle(.secondary)) \(Text(primary.sorted().joined(separator: ", ")).foregroundStyle(.green)) \(Text(related.subtracting(primary).sorted().joined(separator: ", ")).foregroundStyle(.blue))")
                    .font(.caption)
                if let error { Text(error).foregroundStyle(.red) }
                if let r = response {
                    if state.technical, let d = r.debug { Text("\(r.model) · Qdrant \(Int(d.qdrant_time_ms)) ms").font(.caption2.monospaced()).foregroundStyle(.secondary) }
                    LazyVStack(alignment: .leading, spacing: 0) {
                        ForEach(r.passages ?? []) { p in
                            PassageView(passage: p, expected: colors)
                            Divider()
                        }
                    }
                } else if error == nil {
                    ProgressView().frame(maxWidth: .infinity).padding(.top, 30)
                }
            }
            .readingColumn()
        }
        .navigationTitle(question.id)
        .toolbar {
            ToolbarItemGroup {
                Button(state.t("Előző", "Previous"), systemImage: "chevron.up") { step(-1) }
                Button(state.t("Következő", "Next"), systemImage: "chevron.down") { step(1) }
            }
        }
        .task(id: question.id) {
            response = nil
            error = nil
            do { response = try await API.search(question.query, lang: question.lang, fusion: state.fusion) } catch { self.error = error.localizedDescription }
        }
    }

    private func step(_ d: Int) {
        guard !list.isEmpty else { return }
        let i = list.firstIndex(of: question) ?? 0
        question = list[(i + d + list.count) % list.count]
    }
}
