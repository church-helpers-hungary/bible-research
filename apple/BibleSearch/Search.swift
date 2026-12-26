import SwiftUI

struct SearchScreen: View {
    @Environment(AppState.self) private var state

    var body: some View {
        @Bindable var state = state
        let r = state.results
        let started = r != nil || state.loading || state.error != nil
        // a reference or Strong's number is exact: no graph extras ("John" is also a name)
        let exact = r?.route == "reference" || r?.route == "lexicon"
        let names = state.names
        let answer = exact || state.searchMode == "text" ? nil : state.searchMode == "graph" ? names?.graph_answer : names?.answer
        let shownNames = exact || state.searchMode == "text" || (state.searchMode == "auto" && names?.route?.intent == "topic") ? [] : names?.names ?? []

        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 12) {
                    if !started {
                        Examples()
                    } else {
                        ModeBar(exact: exact, hasGraph: names?.graph_answer != nil || !(names?.names.isEmpty ?? true))
                        if let r, r.route == "lexicon", r.query.trimmingCharacters(in: .whitespaces).range(of: #"^[GHgh]\d+[A-Za-z]?$"#, options: .regularExpression) != nil {
                            WordCard(strong: r.query.trimmingCharacters(in: .whitespaces).uppercased(), osis: r.passages?.first?.anchor_osis ?? "")
                        }
                        NameCard(names: shownNames, answer: answer,
                                 suggestions: exact || state.searchMode == "text" || answer != nil ? [] : names?.suggestions ?? [])
                        if !exact && !state.loading && state.searchMode != "graph" { NamedPassages(items: r?.named_passages ?? []) }
                    }

                    if let e = state.error { Text(e).foregroundStyle(.red) }

                    if state.loading {
                        ProgressView().frame(maxWidth: .infinity).padding(.top, 30)
                    } else if let r {
                        let sermons = r.sermon_recommendations ?? []
                        if state.searchMode != "graph", !sermons.isEmpty {
                            Button(state.hu ? "\(sermons.count) kapcsolódó prédikáció" : "\(sermons.count) related sermon\(sermons.count > 1 ? "s" : "")", systemImage: "book.pages") {
                                state.sermons = sermons
                                state.show(.sermons)
                            }
                            .buttonStyle(.glass)
                            .controlSize(.small)
                        }
                        if state.technical, let d = r.debug { TechnicalDetails(response: r, d: d) }
                        let passages = r.passages ?? []
                        if passages.isEmpty {
                            Text(state.t("Nincs találat.", "Nothing found.")).foregroundStyle(.secondary).padding(.top, 20)
                        } else {
                            LazyVStack(alignment: .leading, spacing: 0) {
                                ForEach(passages) { p in
                                    PassageView(passage: p)
                                    Divider()
                                }
                            }
                        }
                    }
                }
                .readingColumn()
                .padding(.bottom, 30)
            }
            .navigationTitle(state.t("Biblia lexikon", "Bible Lexicon"))
            .searchable(text: $state.query, prompt: state.t("Kérdés, téma, igehely (Ján 3,16) vagy Strong-szám…", "A question, a topic, a reference (John 3:16) or a Strong’s number…"))
            .onSubmit(of: .search) { state.search(state.query) }
            .onChange(of: state.query) { _, q in if q.isEmpty { state.clearSearch() } }
            .appToolbar()
        }
    }
}

/// Example questions, grouped by what the search does with them; one tap searches.
private struct Examples: View {
    @Environment(AppState.self) private var state
    typealias Ex = (q: String, label: String?)

    var body: some View {
        VStack(alignment: .leading, spacing: 20) {
            ForEach(groups, id: \.0) { title, items in
                VStack(alignment: .leading, spacing: 8) {
                    Text(title.uppercased()).font(.caption.weight(.medium)).foregroundStyle(.secondary)
                    FlowLayout(spacing: 8, lineSpacing: 8) {
                        ForEach(items, id: \.q) { ex in
                            Button(ex.label ?? ex.q) { state.search(ex.q) }
                        }
                    }
                    .buttonStyle(.glass)
                    .controlSize(.small)
                }
            }
            Text("bge-m3 · STEPBible · Károli")
                .font(.caption2).foregroundStyle(.tertiary)
        }
        .padding(.top, 8)
    }

    private func ex(_ qs: String...) -> [Ex] { qs.map { ($0, nil) } }

    private var groups: [(String, [Ex])] {
        state.hu ? [
            ("Kérdések, témák", ex("Mi a szeretet lényege?", "Ne aggódjatok a holnap miatt", "Hogyan bocsássak meg?", "Mi a hit?", "Hogyan imádkozzunk?", "Reménység a szenvedésben", "Isten gondoskodik a szegényekről", "Félelem helyett bátorság", "Az alázat fontossága", "Jézus hegyi beszéde", "A tékozló fiú", "Isten országa olyan, mint…")),
            ("Kérdések prédikációkkal", ex("Miért engedi meg Isten a szenvedést?", "Mi a hit általi megigazulás?", "Jézus feltámadásának jelentősége", "A Szentlélek vezetése", "Hogyan lehet bizonyosságom az üdvösségről?", "Megtérés és bűnbánat", "Hogyan imádkozzak, ha nem kapok választ?", "Mi az egyház feladata a világban?", "Mi van a halál után?", "Hogyan győzhetem le a kísértést?")),
            ("Személyek, helyek", ex("Jakab", "Mózes", "Ruth", "Bétel", "Pál és Barnabás", "Jakab és János", "Mi történt Bételben?", "Péter eseményei")),
            ("Családi kapcsolatok", ex("Dávid fiai", "Ki volt Salamon anyja?", "Dávid feleségei", "Mózes testvérei", "Jákób lányai", "Ruth és Dávid kapcsolata", "Ábrahám és Mózes kapcsolata", "Jézus ősei", "Ábrahám leszármazottai")),
            ("Igehelyek", ex("Ján 3,16-18", "Zsolt 23", "1Kor 13", "Mt 5,1-12", "Róm 8,28", "Ézs 53", "1Móz 1")),
            ("Eredeti szavak (Strong-szám)", [("G26", "G26 agapé – szeretet"), ("G4102", "G4102 pisztisz – hit"), ("G5485", "G5485 kharisz – kegyelem"), ("H2617", "H2617 heszed – hűség"), ("H7965", "H7965 sálóm – béke")]),
        ] : [
            ("Questions, topics", ex("Love is patient and kind", "Do not worry about tomorrow", "How do I forgive?", "What is faith?", "How should we pray?", "Hope in suffering", "God cares for the poor", "Courage instead of fear", "Humility", "Sermon on the Mount", "The prodigal son", "The kingdom of God is like…")),
            ("Questions with sermons", ex("Why does God allow suffering?", "Justification by faith", "How can I be sure of my salvation?", "Christian perfection", "The meaning of the resurrection", "How to overcome temptation")),
            ("People, places", ex("James", "Moses", "Ruth", "Bethel", "Paul and Barnabas", "James and John", "Jesus and Peter")),
            ("Family", ex("sons of Jacob", "mother of Solomon", "David's wives", "Moses' siblings", "Ruth and David relationship", "ancestors of Jesus", "descendants of Abraham")),
            ("References", ex("John 3:16-18", "Ps 23", "1 Cor 13", "Matt 5:1-12", "Rom 8:28", "Isa 53", "Gen 1")),
            ("Original words (Strong’s)", [("G26", "G26 agapē – love"), ("G4102", "G4102 pistis – faith"), ("G5485", "G5485 charis – grace"), ("H2617", "H2617 hesed – loyal love"), ("H7965", "H7965 shalom – peace")]),
        ]
    }
}

/// What the router recognised, and a switch (auto / text / graph) to override it. Switching does
/// not search again: both answers are already loaded.
private struct ModeBar: View {
    @Environment(AppState.self) private var state
    var exact: Bool
    var hasGraph: Bool

    private let labels: [String: (String, String)] = [
        "topic": ("téma, igehely-keresés", "topic, passage search"), "name_lookup": ("személy vagy hely", "person or place"),
        "relation": ("családi kapcsolat", "family relation"), "pair": ("két név együtt", "two names together"),
        "events": ("események", "events"), "word_study": ("szójelentés", "word meaning"),
        "reference": ("igehely", "reference"), "lexicon": ("Strong-szám", "Strong’s number"),
    ]

    var body: some View {
        @Bindable var state = state
        let route = state.names?.route
        let recognised = exact ? state.results?.route : route?.intent
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                if let recognised {
                    Text("\(state.t("felismerve:", "recognised:")) \(Text(labels[recognised].map { state.hu ? $0.0 : $0.1 } ?? recognised).foregroundStyle(.primary))")
                    if state.technical, let route, !exact {
                        Text(String(format: "%.3f · Δ%.3f", route.score, route.margin)).font(.caption2.monospaced())
                    }
                }
                Spacer()
                if !exact {
                    Picker(state.t("Keresés módja", "Search mode"), selection: $state.searchMode) {
                        Text(state.t("automatikus", "auto")).tag("auto")
                        Text(state.t("szöveg", "text")).tag("text")
                        Text(state.t("gráf", "graph")).tag("graph")
                    }
                    .pickerStyle(.segmented)
                    .fixedSize()
                }
            }
            if state.searchMode == "graph" && !hasGraph && !exact {
                Text(state.t("A gráf ehhez a kérdéshez nem talált választ (nincs benne név, vagy ismert kapcsolat).", "The graph has no answer for this query (no name or known relation in it)."))
            }
        }
        .font(.caption)
        .foregroundStyle(.secondary)
        .padding(.top, 8)
    }
}

/// A Strong's number was searched: the word itself above the verses, one tap from its word study.
private struct WordCard: View {
    @Environment(AppState.self) private var state
    var strong: String
    var osis: String
    @State private var word: WordDetails?

    var body: some View {
        Group {
            if let word {
                Button { state.open(.word(strong: strong, osis: osis, pos: nil)) } label: {
                    GroupBox {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(alignment: .firstTextBaseline) {
                                Text(word.lemma).font(.title2).fontDesign(.serif)
                                Text(word.translit).italic().foregroundStyle(.secondary)
                                Spacer()
                                Text(word.strong).font(.caption.monospaced()).foregroundStyle(.secondary)
                            }
                            Text((state.hu ? word.gloss_hu : nil) ?? word.gloss_en)
                            Text(state.hu ? "\(word.total_occurrences) előfordulás · \(word.total_verses) versben · szótanulmány →" : "\(word.total_occurrences) occurrences · in \(word.total_verses) verses · word study →")
                                .font(.caption).foregroundStyle(.secondary)
                        }
                        .frame(maxWidth: .infinity, alignment: .leading)
                    }
                }
                .buttonStyle(.plain)
            }
        }
        .task(id: strong) { word = try? await API.word(strong, osis: nil, pos: nil) }
    }
}

/// The names in the query, above the results; the graph's exact answer, if there is one.
private struct NameCard: View {
    @Environment(AppState.self) private var state
    @Environment(\.colorScheme) private var scheme
    var names: [NameMatch]
    var answer: GraphAnswer?
    var suggestions: [EntityRef]

    var body: some View {
        let hu = state.hu
        // under an answer only the names that could mean several people are listed
        let shown = answer != nil ? names.filter { $0.candidates.count > 1 } : names
        VStack(alignment: .leading, spacing: 12) {
            if let answer { GraphAnswerView(answer: answer) }
            ForEach(suggestions) { c in
                Text("\(Text(hu ? "talán:" : "perhaps:").font(.caption).foregroundStyle(.secondary)) \(person(c))")
            }
            ForEach(shown, id: \.self) { n in
                if n.candidates.count == 1 {
                    Text(person(n.candidates[0]))
                } else {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("\(Text(n.word).font(.headline).fontDesign(.serif)) \(countLabel(n))").foregroundStyle(.secondary)
                        ForEach(n.candidates) { c in Text(person(c, title: false)) }
                        if n.more > 0 { Text("+ \(n.more)").font(.caption).foregroundStyle(.secondary) }
                    }
                    // boxed like the graph answer (GroupBox), in a cooler tint so the two read apart
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(14)
                    .background(Color.blue.opacity(scheme == .dark ? 0.16 : 0.07), in: RoundedRectangle(cornerRadius: 12, style: .continuous))
                }
            }
        }
        .font(.subheadline)
        .tint(.primary)
        .padding(.top, shown.isEmpty && answer == nil && suggestions.isEmpty ? 0 : 6)
    }

    private func person(_ c: EntityRef, title: Bool = true) -> AttributedString {
        let hu = state.hu
        var name = nameLinks([c], hu: hu, selected: state.selectedEntity)
        if title { name.font = .headline; name.inlinePresentationIntent = .stronglyEmphasized }
        var rest = AttributedString((((hu ? c.brief_hu : nil) ?? c.brief).map { "  " + $0 }) ?? "")
        rest.foregroundColor = .secondary
        var count = AttributedString(c.verse_count.map { "  \($0) \(hu ? "vers" : "verses")" } ?? "")
        count.font = .caption
        count.foregroundColor = .secondary
        return name + rest + count
    }

    private func countLabel(_ n: NameMatch) -> String {
        let total = n.candidates.count + n.more
        let kinds = Set(n.candidates.map { $0.kind ?? "other" })
        let k = kinds.count == 1 ? kinds.first! : "other"
        let hu: [String: String] = ["person": "személy", "place": "hely", "group": "csoport", "event": "esemény", "being": "lény", "other": "név"]
        let en: [String: (String, String)] = ["person": ("person", "people"), "place": ("place", "places"), "group": ("group", "groups"), "event": ("event", "events"), "being": ("being", "beings"), "other": ("name", "names")]
        if state.hu { return "\(total) \(hu[k] ?? "név") ezen a néven" }
        let w = en[k] ?? ("name", "names")
        return "\(total) \(total == 1 ? w.0 : w.1) with this name"
    }
}

/// An exact answer from the knowledge graph: "Dávid fiai", "Pál és Barnabás", "Ruth és Dávid kapcsolata".
struct GraphAnswerView: View {
    @Environment(AppState.self) private var state
    var answer: GraphAnswer
    @State private var allVerses = false
    @State private var allGens = false
    private let firstGens = 4

    var body: some View {
        let hu = state.hu
        GroupBox {
            VStack(alignment: .leading, spacing: 8) {
                if answer.type == "relation", let s = answer.subject {
                    let items = answer.items ?? []
                    Text("\(Text(nameLinks([s], hu: hu)).bold()) \(answer.title.map { hu ? $0[0] : $0[safe: 1] ?? $0[0] } ?? answer.rel ?? "") \(Text(items.isEmpty ? "" : "\(items.count)").font(.caption).foregroundStyle(.secondary))")
                        .font(.headline).fontDesign(.serif)
                    if let b = (hu ? s.brief_hu : nil) ?? s.brief { Text(b).font(.caption).foregroundStyle(.secondary) }

                    let gens = Dictionary(grouping: items.filter { $0.generation != nil }, by: { $0.generation! }).sorted { $0.key < $1.key }
                    if items.isEmpty {
                        Text(state.t("Erről nincs adat a gráfban.", "The graph has nothing on this.")).foregroundStyle(.secondary)
                    } else if (answer.rel == "ancestors" || answer.rel == "descendants") && !gens.isEmpty {
                        // ponytail: one row per generation; the web's mother-line family tree is not ported
                        Grid(alignment: .leadingFirstTextBaseline, verticalSpacing: 4) {
                            ForEach(allGens ? gens : Array(gens.prefix(firstGens)), id: \.key) { g, people in
                                GridRow {
                                    Text("\(g).").font(.caption.monospacedDigit()).foregroundStyle(.secondary).gridColumnAlignment(.trailing)
                                    Text(nameLinks(people, hu: hu, selected: state.selectedEntity))
                                }
                            }
                        }
                        if gens.count > firstGens {
                            Button(allGens ? state.t("kevesebb", "show fewer") : (hu ? "mutasd mind: \(items.count) személy" : "show all \(items.count) people")) { withAnimation { allGens.toggle() } }
                                .font(.caption).buttonStyle(.borderless)
                        }
                    } else if answer.rel == "events" {
                        Grid(alignment: .leadingFirstTextBaseline, verticalSpacing: 4) {
                            ForEach(items) { ev in
                                GridRow {
                                    Text(year(ev.start_year)).font(.caption.monospacedDigit()).foregroundStyle(.secondary)
                                    Text(nameLinks([ev], hu: hu) + AttributedString((ev.places ?? []).isEmpty ? "" : " · " + (ev.places ?? []).map { (hu ? $0.name_hu : nil) ?? $0.name_en ?? "" }.joined(separator: ", ")))
                                }
                            }
                        }
                    } else {
                        Text(nameLinks(items, hu: hu, selected: state.selectedEntity))
                    }
                } else if let a = answer.a, let b = answer.b {
                    Text("\(Text(nameLinks([a], hu: hu)).bold()) \(hu ? "és" : "and") \(Text(nameLinks([b], hu: hu)).bold())").font(.headline).fontDesign(.serif)
                    if let path = answer.path {
                        Text(path.enumerated().reduce(into: AttributedString(hu ? "Rokonság: " : "Family: ")) { s, x in
                            if x.offset > 0 { s += AttributedString(" → ") }
                            s += nameLinks([x.element.entity], hu: hu)
                            if let r = x.element.role { s += AttributedString(" (\(role(r)))") }
                        })
                    }
                    let verses = answer.verses ?? []
                    if let n = answer.verse_count, n > 0 {
                        Text(hu ? "Együtt említi \(n) vers:" : "Named together in \(n) verses:").font(.caption).foregroundStyle(.secondary)
                        ForEach(allVerses ? verses : Array(verses.prefix(4)), id: \.self) { v in
                            Text("\(Text(v.ref).font(.caption.bold())) \(Text(v.text).fontDesign(.serif).foregroundStyle(.secondary))")
                                .onTapGesture { state.openChapter(v.osis) }
                        }
                        if verses.count > 4 || n > verses.count {
                            Button(allVerses ? state.t("kevesebb", "fewer") : (hu ? "mind (\(min(verses.count, n))\(n > verses.count ? " / \(n)" : ""))" : "all (\(verses.count))")) { withAnimation { allVerses.toggle() } }
                                .font(.caption).buttonStyle(.borderless)
                        }
                    } else if answer.path == nil {
                        Text(state.t("Nincs olyan vers, amely mindkettőt név szerint említi.", "No verse names both.")).foregroundStyle(.secondary)
                    }
                }
                Text(state.t("A TUDÁSGRÁFBÓL · STEPBIBLE, THEOGRAPHIC", "FROM THE KNOWLEDGE GRAPH · STEPBIBLE, THEOGRAPHIC")).font(.caption2).foregroundStyle(.tertiary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .font(.subheadline)
        .tint(.primary)
    }

    private func year(_ y: Int?) -> String {
        guard let y else { return "" }
        return y < 0 ? state.t("Kr. e. \(-y)", "\(-y) BC") : state.t("Kr. u. \(y)", "AD \(y)")
    }

    private func role(_ r: String) -> String {
        let roles: [String: (String, String)] = ["son": ("fia", "son"), "daughter": ("lánya", "daughter"), "father": ("apja", "father"), "mother": ("anyja", "mother"), "husband": ("férje", "husband"), "wife": ("felesége", "wife"), "brother": ("testvére", "brother"), "sister": ("testvére", "sister")]
        return roles[r].map { state.hu ? $0.0 : $0.1 } ?? r
    }
}

/// A passage known by a name ("A Hegyi beszéd"); each range opens in the reader.
private struct NamedPassages: View {
    @Environment(AppState.self) private var state
    var items: [NamedPassage]

    var body: some View {
        ForEach(items) { p in
            VStack(alignment: .leading, spacing: 4) {
                Text("\(Text(p.name).font(.headline).fontDesign(.serif)) \(Text(state.t("nevezetes szakasz", "named passage")).font(.caption).foregroundStyle(.secondary))")
                FlowLayout {
                    ForEach(p.ranges, id: \.self) { r in
                        Button("\(r.ref) · \(r.verses) \(state.hu ? "vers" : r.verses == 1 ? "verse" : "verses")") {
                            let a = r.start.split(separator: ".").last.map(String.init) ?? ""
                            let b = r.end.split(separator: ".").last.map(String.init) ?? a
                            state.openChapter(r.start, marks: a == b ? a : "\(a)-\(b)")
                        }
                    }
                }
                .buttonStyle(.glass)
                .controlSize(.small)
            }
        }
    }
}

/// One quiet line of measured numbers, only in the detailed view.
private struct TechnicalDetails: View {
    @Environment(AppState.self) private var state
    var response: SearchResponse
    var d: SearchDebug

    var body: some View {
        let c = d.retrieval_counts ?? [:]
        let w = d.fusion_weights ?? [:]
        Text("""
        \(state.hu ? response.route_reason : "route: \(response.route)")
        \(response.model) (\(d.dimensions)-d) · \(state.t("beágyazás", "embedding")) \(Int(d.embed_time_ms)) ms\(d.embedder.map { " (\($0))" } ?? "") · Qdrant \(Int(d.qdrant_time_ms)) ms · \(state.t("adatbázis", "database")) \(Int(d.d1_time_ms)) ms\(d.cpu_time_ms.map { " · CPU \(Int($0)) ms" } ?? "")\(c["verse"].map { " · top \($0)/\(c["window"] ?? 0)/\(c["pericope"] ?? 0)" } ?? "")\(w.isEmpty ? "" : " · \(state.t("súlyok", "weights")) \(w["verse"] ?? 0)/\(w["window"] ?? 0)/\(w["pericope"] ?? 0)")
        """)
        .font(.caption2.monospaced())
        .foregroundStyle(.secondary)
    }
}

extension Array {
    subscript(safe i: Int) -> Element? { indices.contains(i) ? self[i] : nil }
}
